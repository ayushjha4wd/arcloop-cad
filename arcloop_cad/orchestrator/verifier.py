"""L1 verifier (deterministic, FROZEN): refs resolve, numbers are grounded,
required checks ran. Mirrors ArcPilot's guard."""
from __future__ import annotations

import json
import re

from ..tools.envelope import ToolContext

_REF = re.compile(r"\[\[([A-Z]+):([\w.\-]+)\]\]")
_NUM = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?![\w.])")
_EXEMPT = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 100}


def _numbers_in(obj) -> set[float]:
    s = json.dumps(obj, default=str)
    out = set()
    for m in _NUM.findall(s):
        try:
            out.add(float(m))
        except ValueError:
            pass
    return out


def verify(answer: str, ctx: ToolContext, user_text: str = "", required: list[str] | None = None) -> dict:
    known_refs = {ref for r in ctx.log if r.ok for ref in r.refs}
    known_refs |= {f"CALC:{r.call_id}" for r in ctx.log}
    bad_refs = [f"{k}:{v}" for k, v in _REF.findall(answer)
                if f"{k}:{v}" not in known_refs and k not in ("STD", "DFM", "MAT", "FEAT")]
    evidence = set()
    for r in ctx.log:
        if r.ok:
            evidence |= _numbers_in(r.data)
            evidence |= _numbers_in(r.summary)
    evidence |= _numbers_in(user_text)
    ungrounded = []
    for m in _NUM.findall(_REF.sub("", answer)):
        v = float(m)
        if v in _EXEMPT or abs(v) < 1e-12:
            continue
        if not any(abs(v - e) <= max(0.005 * abs(e), 0.0101) or abs(round(e, 1) - v) < 1e-9 or abs(round(e) - v) < 1e-9
                   for e in evidence):
            ungrounded.append(m)
    missing = [c for c in (required or []) if not any(r.ok and r.tool == c for r in ctx.log)]
    ok = not bad_refs and not ungrounded and not missing
    return {"ok": ok, "bad_refs": bad_refs, "ungrounded_numbers": sorted(set(ungrounded))[:20],
            "missing_checks": missing, "tool_calls": len(ctx.log), "failed_calls": sum(not r.ok for r in ctx.log)}
