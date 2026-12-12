"""Arcloop CAD application server (local). The UI, command line, agent chat,
MCP server and desktop shell all talk to this one process; every action goes
through the L2 registry so the agent and the human use identical tools."""
from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ..kernel.backends import get_backend
from ..kernel.document import Document
from ..orchestrator.agent import CADAgent
from ..orchestrator.workflow import TEMPLATES, Workflow, run_workflow
from ..tools.envelope import registry

STATIC = Path(__file__).parent / "static"
WORKDIR = Path(os.environ.get("ARCLOOP_WORKDIR", Path.home() / "ArcloopCAD"))
app = FastAPI(title="Arcloop CAD", version="0.1.0")
agent = CADAgent(WORKDIR / "out")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class Msg(BaseModel):
    message: str


class ToolCall(BaseModel):
    name: str
    args: dict = {}


def _state() -> dict:
    doc = agent.ctx.document
    out: dict = {"document": doc.to_dict() if doc else None, "kernel": get_backend().name,
                 "runtime": agent.runtime.name if agent.runtime else "offline (deterministic)"}
    if doc and any(f.type != "sketch" for f in doc.features):
        try:
            if hasattr(doc.backend, "topology"):
                from ..tools.model_tools import _topology
                t = _topology(agent.ctx)
                out["mesh"] = {"vertices": t["vertices"].round(4).ravel().tolist(), "faces": t["faces"].ravel().tolist(),
                               "face_id": t["face_id"], "edges": [e["pts"] for e in t["edges"]],
                               "face_refs": t["face_refs"], "edge_refs": [{k: v for k, v in e.items() if k != "pts"} for e in t["edges"]]}
            else:
                v, f = doc.mesh(0.08)
                out["mesh"] = {"vertices": v.round(4).ravel().tolist(), "faces": f.ravel().tolist()}
            out["properties"] = doc.properties()
        except Exception as e:  # noqa: BLE001
            out["mesh_error"] = str(e)
        if doc.meta.get("_drawing_obj") is not None:
            out["drawing_svg"] = doc.meta["_drawing_obj"].to_svg()
        fields = doc.meta.get("_fields")
        if fields:
            out["fields"] = list(fields)
    sk = agent.ctx.extras.get("sketch")
    if sk is not None:
        from ..tools.sketch_tools import _state as sk_state
        out["sketch"] = sk_state(sk, solve=False) | {"editing": agent.ctx.extras.get("sketch_edit"), "frame": sk.frame()}
    asm = agent.ctx.extras.get("assembly")
    if asm is not None and asm.components:
        try:
            out["assembly"] = {"name": asm.name, "components": asm.meshes(0.1),
                               "mates": [{k: v for k, v in m.items() if k not in ("a", "b")} | {
                                   "a": m["a"].get("comp"), "b": m.get("b", {}).get("comp")} for m in asm.mates]}
        except Exception as e:  # noqa: BLE001
            out["assembly_error"] = str(e)
    out["prefs"] = agent.ctx.extras.get("prefs", {"units": "mm", "tolerance": 0.08, "theme": "dark"})
    return out


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return (STATIC / "index.html").read_text(encoding="utf-8")


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "tools": len(registry.tools), "kernel": get_backend().name}


@app.get("/api/tools")
def tools() -> list[dict]:
    return [{**t.json_schema(), "category": t.category, "aliases": list(t.aliases), "side_effect": t.side_effect}
            for t in registry.tools.values()]


@app.get("/api/workflows")
def workflows() -> list[str]:
    return list(TEMPLATES)


@app.get("/api/state")
def state() -> dict:
    return _state()


@app.post("/api/agent")
def chat(m: Msg) -> dict:
    t = agent.handle(m.message)
    calls = [e["result"] for e in t.events if e.get("type") == "tool_result"][-60:]
    return {"route": t.route, "answer": t.answer, "verification": t.verification, "artifacts": t.artifacts,
            "workflow": t.workflow, "calls": calls, "state": _state()}


@app.post("/api/tool")
def call_tool(c: ToolCall) -> dict:
    r = registry.invoke(agent.ctx, c.name, c.args)
    return {"result": json.loads(r.model_dump_json()), "state": _state()}


@app.post("/api/workflow")
def call_workflow(wf: dict) -> dict:
    out = run_workflow(agent.ctx, Workflow.from_dict(wf))
    return {"complete": out["complete"], "stopped": out["stopped"],
            "results": {k: json.loads(v.model_dump_json()) for k, v in out["results"].items()}, "state": _state()}


@app.get("/api/field/{name}")
def field(name: str) -> dict:
    doc = agent.ctx.document
    f = (doc.meta.get("_fields") or {}).get(name) if doc else None
    if not f:
        raise HTTPException(404)
    return f


@app.get("/api/log")
def log() -> list[dict]:
    return [json.loads(r.model_dump_json(exclude={"data"})) for r in agent.ctx.log[-300:]]


@app.get("/api/result/{call_id}")
def result(call_id: str) -> dict:
    for r in reversed(agent.ctx.log):
        if r.call_id == call_id:
            return json.loads(r.model_dump_json())
    raise HTTPException(404)


@app.get("/api/artifact/{aid}")
def artifact(aid: str):
    for a in agent.ctx.artifacts:
        if a.id == aid:
            p = Path(a.path)
            if p.suffix in (".nc", ".json", ".dxf", ".step", ".stl"):
                return FileResponse(p, filename=p.name)
            return FileResponse(p)
    raise HTTPException(404)


@app.get("/api/artifact/{aid}/text", response_class=PlainTextResponse)
def artifact_text(aid: str) -> str:
    for a in agent.ctx.artifacts:
        if a.id == aid:
            return Path(a.path).read_text(errors="replace")[:400000]
    raise HTTPException(404)


@app.get("/api/artifacts")
def artifacts() -> list[dict]:
    return [a.model_dump() for a in agent.ctx.artifacts]


@app.post("/api/open")
async def open_doc(file: UploadFile) -> dict:
    data = json.loads((await file.read()).decode())
    agent.ctx.document = Document.from_dict(data)
    return _state()


@app.post("/api/import")
async def import_upload(file: UploadFile) -> dict:
    d = WORKDIR / "imports"
    d.mkdir(parents=True, exist_ok=True)
    p = d / Path(file.filename).name
    p.write_bytes(await file.read())
    if p.suffix.lower() == ".json":
        agent.ctx.document = Document.from_dict(json.loads(p.read_text()))
        return {"result": {"ok": True, "tool": "open_document", "summary": f"opened {p.name}"}, "state": _state()}
    r = registry.invoke(agent.ctx, "import_file", {"path": str(p)})
    return {"result": json.loads(r.model_dump_json()), "state": _state()}


@app.post("/api/prefs")
def set_prefs(prefs: dict) -> dict:
    cur = agent.ctx.extras.setdefault("prefs", {"units": "mm", "tolerance": 0.08, "theme": "dark"})
    cur.update(prefs)
    return cur


@app.get("/api/save")
def save():
    doc = agent.ctx.document
    if not doc:
        raise HTTPException(400, "no document")
    p = doc.save(agent.ctx.out(f"{doc.name}.arcloop.json"))
    return FileResponse(p, filename=p.name)


def main() -> None:
    import uvicorn
    port = int(os.environ.get("ARCLOOP_PORT", "8765"))
    WORKDIR.mkdir(parents=True, exist_ok=True)
    try:   # windowed/frozen builds may have no console, or a non-UTF-8 one
        print(f"Arcloop CAD -> http://127.0.0.1:{port}  (kernel={get_backend().name}, tools={len(registry.tools)})", flush=True)
    except Exception:
        pass
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
