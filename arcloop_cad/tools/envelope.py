"""L2 — tool envelope, registry and invoke wrapper (FROZEN, see docs/ORCHESTRATOR_CONTEXT.md).

Mirrors Arcloop/ArcPilot's envelope: every tool returns exactly one ToolResult.
"""
from __future__ import annotations

import inspect
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, ValidationError, create_model

ErrorCode = Literal["NOT_FOUND", "INVALID_ARGS", "UNAVAILABLE", "LIMIT", "NEEDS_USER_INPUT", "INTERNAL"]
Category = Literal["model", "library", "intent", "simulate", "draft", "dfm", "cam", "workflow", "view"]


class ToolError(BaseModel):
    code: ErrorCode
    message: str


class Artifact(BaseModel):
    id: str
    kind: str          # stl | step | dxf | svg | gcode | json | html
    path: str
    title: str = ""


class ToolResult(BaseModel):
    ok: bool
    call_id: str
    tool: str
    data: Any = None
    refs: list[str] = []
    summary: str = ""
    artifact: Artifact | None = None
    error: ToolError | None = None
    ms: float = 0.0


class ToolFailure(Exception):
    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


@dataclass
class ToolOutput:
    data: Any = None
    refs: list[str] = field(default_factory=list)
    summary: str = ""
    artifact: tuple[str, str, str] | None = None   # (kind, path, title)


@dataclass
class ToolContext:
    """Per-session state handed to every tool."""
    document: Any = None                    # kernel.Document
    workdir: Path = Path("./arcloop_out")
    log: list[ToolResult] = field(default_factory=list)
    artifacts: list[Artifact] = field(default_factory=list)
    max_calls: int = 200
    _n: int = 0
    _a: int = 0
    events: list[dict] = field(default_factory=list)
    extras: dict = field(default_factory=dict)      # additive session state (active sketch, assembly, prefs)

    def next_call_id(self) -> str:
        self._n += 1
        return f"c{self._n}"

    def add_artifact(self, kind: str, path: str, title: str) -> Artifact:
        self._a += 1
        a = Artifact(id=f"a{self._a}", kind=kind, path=str(path), title=title)
        self.artifacts.append(a)
        return a

    def out(self, name: str) -> Path:
        self.workdir.mkdir(parents=True, exist_ok=True)
        return self.workdir / name


@dataclass
class ToolSpec:
    name: str
    fn: Callable
    category: str
    description: str
    args_model: type[BaseModel]
    side_effect: bool
    aliases: tuple[str, ...]
    examples: tuple[str, ...]

    def json_schema(self) -> dict:
        return {
            "name": self.name,
            "description": f"[{self.category}] {self.description}",
            "input_schema": self.args_model.model_json_schema(),
        }


class ToolRegistry:
    def __init__(self) -> None:
        self.tools: dict[str, ToolSpec] = {}

    # -- registration -----------------------------------------------------
    def tool(self, category: str, *, side_effect: bool = False, aliases: tuple[str, ...] = (),
             examples: tuple[str, ...] = ()):
        def deco(fn: Callable) -> Callable:
            sig = inspect.signature(fn)
            fields: dict[str, Any] = {}
            for pname, p in list(sig.parameters.items())[1:]:     # first param = ctx
                ann = p.annotation if p.annotation is not inspect._empty else Any
                default = ... if p.default is inspect._empty else p.default
                fields[pname] = (ann, default)
            model = create_model(f"{fn.__name__}_args", **fields)  # type: ignore[call-overload]
            doc = inspect.getdoc(fn) or fn.__name__
            self.tools[fn.__name__] = ToolSpec(fn.__name__, fn, category, doc, model,
                                               side_effect, aliases, examples)
            return fn
        return deco

    def schemas(self, categories: list[str] | None = None) -> list[dict]:
        return [t.json_schema() for t in self.tools.values()
                if categories is None or t.category in categories]

    def resolve(self, name: str) -> ToolSpec | None:
        if name in self.tools:
            return self.tools[name]
        for t in self.tools.values():
            if name in t.aliases:
                return t
        return None

    # -- invocation -------------------------------------------------------
    def invoke(self, ctx: ToolContext, name: str, args: dict | None = None) -> ToolResult:
        call_id = ctx.next_call_id()
        t0 = time.perf_counter()
        spec = self.resolve(name)

        def fail(code: ErrorCode, msg: str) -> ToolResult:
            r = ToolResult(ok=False, call_id=call_id, tool=name, error=ToolError(code=code, message=msg),
                           ms=(time.perf_counter() - t0) * 1000)
            ctx.log.append(r)
            ctx.events.append({"type": "tool_result", "result": r.model_dump()})
            return r

        if spec is None:
            return fail("NOT_FOUND", f"unknown tool '{name}'")
        if ctx._n > ctx.max_calls:
            return fail("LIMIT", "per-run tool call cap reached")
        ctx.events.append({"type": "tool_call", "call_id": call_id, "tool": spec.name, "args": args or {}})
        try:
            parsed = spec.args_model(**(args or {}))
        except ValidationError as e:
            return fail("INVALID_ARGS", e.errors()[0]["loc"].__str__() + ": " + e.errors()[0]["msg"])
        try:
            out = spec.fn(ctx, **parsed.model_dump())
        except ToolFailure as e:
            return fail(e.code, e.message)
        except Exception as e:  # noqa: BLE001 — envelope never leaks a stack trace to the agent
            traceback.print_exc()
            return fail("INTERNAL", f"{type(e).__name__}: {e}")
        if not isinstance(out, ToolOutput):
            out = ToolOutput(data=out)
        if not out.summary:
            out.summary = _auto_summary(out.data)
        art = ctx.add_artifact(*out.artifact) if out.artifact else None
        refs = list(out.refs) + [f"CALC:{call_id}"] + ([f"ART:{art.id}"] if art else [])
        r = ToolResult(ok=True, call_id=call_id, tool=spec.name, data=out.data, refs=refs,
                       summary=out.summary, artifact=art, ms=(time.perf_counter() - t0) * 1000)
        ctx.log.append(r)
        ctx.events.append({"type": "tool_result", "result": r.model_dump()})
        return r


def _auto_summary(data: Any) -> str:
    if isinstance(data, dict):
        items = [(k, v) for k, v in data.items() if isinstance(v, (int, float, str, bool)) and not k.startswith("_")]
        return ", ".join(f"{k}={v}" for k, v in items[:5])
    if isinstance(data, list):
        return f"{len(data)} item(s)"
    return ""


registry = ToolRegistry()
tool = registry.tool
