"""L1 deterministic orchestrator (FROZEN): router → planner → executor → verifier → reporter."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..intent import interpret
from ..tools.envelope import ToolContext, registry
from .commands import help_text, parse_command
from .nl import parse_nl
from .runtime.base import pick_runtime
from .verifier import verify
from .workflow import TEMPLATES, Workflow, run_workflow


@dataclass
class Turn:
    route: str
    answer: str
    events: list[dict] = field(default_factory=list)
    artifacts: list[dict] = field(default_factory=list)
    verification: dict = field(default_factory=dict)
    workflow: dict | None = None


class CADAgent:
    def __init__(self, workdir: str | Path = "./arcloop_out", runtime: str | None = None) -> None:
        self.ctx = ToolContext(workdir=Path(workdir))
        self.runtime = pick_runtime(runtime)

    # ------------------------------------------------------------------ router
    def route(self, msg: str) -> tuple[str, object]:
        m = msg.strip()
        if m in ("help", "/help", "?"):
            return "help", None
        if m.startswith("run "):
            parts = m[4:].split(" ", 1)
            if parts[0] in TEMPLATES:
                return "template", TEMPLATES[parts[0]](parts[1] if len(parts) > 1 else "", interpret(parts[1] if len(parts) > 1 else ""))
        cmd = parse_command(m)
        if cmd:
            return "command", cmd
        spec = interpret(m)
        design_words = any(w in m.lower() for w in ("design", "develop", "create a", "make a", "build a", "generate a"))
        if spec["part_type"] == "shaft" and "rpm" in spec["requirements"] and design_words:
            return "template", TEMPLATES["design_shaft_e2e"](m, spec)
        if spec["part_type"] in ("plate", "bracket", "flange", "block") and spec["requirements"].get("envelope_mm") \
                and len(spec["deliverables"]) >= 3:
            return "template", TEMPLATES["prismatic_from_brief"](m, spec)
        if self.ctx.document is not None and any(w in m.lower() for w in ("manufacturable", "make it manufacturable", "full check", "everything")):
            return "template", TEMPLATES["analyze_and_manufacture"](m, spec)
        if self.runtime is not None:
            return "llm", spec
        wf = parse_nl(m)
        if wf:
            from .workflow import ToolStep
            base = {"box", "plate", "cylinder", "sphere", "extrude", "revolve", "shaft"}
            if (wf.steps[0].tool in base and self.ctx.document is not None and self.ctx.document.features
                    and any(w in m.lower() for w in ("make", "create", "new", "start", "model a"))):
                mat = spec["constraints"].get("material", self.ctx.document.material)
                wf.steps.insert(0, ToolStep("s0", "new_document",
                                            {"name": (spec["part_type"] or "Part").title(), "material": mat}))
            return "nl", wf
        return "unknown", spec

    # ------------------------------------------------------------------ turn
    def handle(self, msg: str, on_event=None) -> Turn:
        start = len(self.ctx.log)
        a0 = len(self.ctx.artifacts)
        kind, payload = self.route(msg)
        wf: Workflow | None = None
        required: list[str] = []
        if kind == "help":
            return Turn("help", help_text())
        if kind == "command":
            name, args = payload
            r = registry.invoke(self.ctx, name, args)
            answer = (f"{r.tool} → {r.summary or 'ok'} [[CALC:{r.call_id}]]" if r.ok
                      else f"{r.tool} failed ({r.error.code}): {r.error.message}")
        elif kind in ("template", "nl"):
            wf = payload
            required = wf.required_checks
            out = run_workflow(self.ctx, wf, on_event)
            answer = self._summarize(out, wf)
        elif kind == "llm":
            schemas = registry.schemas()
            if self.runtime.name == "gemini":
                wf = self.runtime.plan(msg, schemas, self._context())
                out = run_workflow(self.ctx, wf, on_event) if wf else None
                answer = self._summarize(out, wf) if wf else "The planner could not produce a valid workflow."
            else:
                answer = self.runtime.chat([{"role": "user", "content": msg}], schemas,
                                           lambda n, a: registry.invoke(self.ctx, n, a))
        else:
            answer = ("I couldn't map that to a CAD tool. Try a command (`box 100 60 20`), a request like "
                      "'design a shaft for 27000 rpm', or `help` for the tool list.")
        ver = verify(answer, self._sub(start), msg, required)
        if kind == "llm" and not ver["ok"] and ver["ungrounded_numbers"]:
            answer += ("\n\n⚠ Verifier: these numbers are not grounded in tool results: "
                       + ", ".join(ver["ungrounded_numbers"]))
        return Turn(kind, answer, list(self.ctx.events[-200:]),
                    [a.model_dump() for a in self.ctx.artifacts[a0:]], ver, wf.to_dict() if wf else None)

    def _sub(self, start: int) -> ToolContext:
        c = ToolContext(document=self.ctx.document, workdir=self.ctx.workdir)
        c.log = self.ctx.log[start:]
        return c

    def _context(self) -> dict:
        d = self.ctx.document
        return d.to_dict() if d else {}

    def _summarize(self, out: dict, wf: Workflow) -> str:
        res = out["results"]
        lines = [f"**Workflow `{wf.name}`** — {len(res)} tool calls" + ("" if out["complete"] else " (incomplete)")]
        for sid, r in res.items():
            mark = "✓" if r.ok else "✗"
            lines.append(f"{mark} {r.tool}: {r.summary or (r.error.message if r.error else '')} [[CALC:{r.call_id}]]")
        if out["stopped"]:
            lines.append(f"Stopped at `{out['stopped']['step']}`: {out['stopped']['reason']}")
        if out["missing_checks"]:
            lines.append("Missing required checks: " + ", ".join(out["missing_checks"]))
        syn = next((r for r in res.values() if r.tool == "synthesize_shaft" and r.ok), None)
        if syn:
            for a in syn.data.get("assumptions", []):
                lines.append(f"Assumption: {a}")
        return "\n".join(lines)
