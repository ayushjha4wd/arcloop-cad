"""Custom command language (the CAD command line) — deterministic, no LLM.

    box 100 60 20                 positional args in tool-signature order
    hole x=10 y=0 diameter=8 through=true
    shaft 20x15 40x20 30x15       length x diameter segments
    fit 25 H7 k6
    gdt position 0.1 A B C
    edit f1 length=120
    /dfm   /drawing   /gcode   /report     slash = same as bare tool name
    run design_shaft_e2e "27000 rpm shaft"
"""
from __future__ import annotations

import json
import shlex
from typing import Any

from ..tools.envelope import registry


def _coerce(v: str) -> Any:
    lv = v.lower()
    if lv in ("true", "yes", "on"):
        return True
    if lv in ("false", "no", "off"):
        return False
    if lv in ("none", "null"):
        return None
    try:
        return int(v)
    except ValueError:
        pass
    try:
        return float(v)
    except ValueError:
        pass
    if v[:1] in "[{":
        try:
            return json.loads(v)
        except json.JSONDecodeError:
            if v.startswith("[") and v.endswith("]"):
                inner = v[1:-1].strip()
                return [_coerce(x.strip().strip("'\"")) for x in inner.split(",")] if inner else []
    return v


def parse_command(line: str) -> tuple[str, dict] | None:
    line = line.strip()
    if not line:
        return None
    if line.startswith("/"):
        line = line[1:]
    import re as _re
    line = _re.sub(r"\[[^\]]*\]", lambda m: m.group(0).replace(" ", ""), line)   # keep lists as one token
    try:
        toks = shlex.split(line.replace("\\", "\\\\"))   # keep Windows path backslashes
    except ValueError:
        return None
    name, rest = toks[0].lower(), toks[1:]
    spec = registry.resolve(name)
    if spec is None:
        return None
    fields = list(spec.args_model.model_fields)
    args: dict[str, Any] = {}
    pos: list[str] = []
    for t in rest:
        if "=" in t and not t.startswith("["):
            k, v = t.split("=", 1)
            args[k] = _coerce(v)
        else:
            pos.append(t)
    # special grammars
    if spec.name == "shaft" and pos:
        args["segments"] = [{"length": float(a), "diameter": float(b)} for a, b in (p.lower().split("x") for p in pos)]
        pos = []
    if spec.name == "add_gdt_frame" and pos:
        args.setdefault("symbol", pos[0])
        args.setdefault("tolerance", float(pos[1]))
        args.setdefault("datums", [p.upper() for p in pos[2:]])
        pos = []
    if spec.name == "edit_parameter" and pos:
        args = {"feature": pos[0], "params": {k: v for k, v in args.items()}}
        pos = []
    if spec.name in ("extrude", "revolve") and pos and "points" not in args:
        pts = [[float(c) for c in p.split(",")] for p in pos if "," in p]
        rest_pos = [p for p in pos if "," not in p]
        args["points"] = pts
        pos = rest_pos
    if spec.name == "sketch_constrain" and pos:
        args.setdefault("type", pos[0])
        ids = [p for p in pos[1:] if _re.fullmatch(r"[plack]\d+", p)]
        nums = [p for p in pos[1:] if p not in ids]
        args.setdefault("refs", ids)
        if nums and "value" not in args:
            args["value"] = _coerce(nums[0]) if len(nums) == 1 else [_coerce(n) for n in nums]
        pos = []
    if spec.name == "new_document":
        pos = [p for p in pos if p.lower() not in ("part", "document", "doc")]
    free = [f for f in fields if f not in args]
    for f, v in zip(free, pos):
        args[f] = _coerce(v)
    return spec.name, args


def help_text() -> str:
    lines = []
    for cat in ("model", "library", "intent", "simulate", "dfm", "draft", "cam", "workflow"):
        ts = [t for t in registry.tools.values() if t.category == cat]
        lines.append(f"[{cat}] " + ", ".join(sorted(t.name for t in ts)))
    return "\n".join(lines)
