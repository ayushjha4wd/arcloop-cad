"""DFM + standards checks that run Arcloop's rule banks directly on the CAD
model's manufacturing features (no drawing OCR needed) and on generated drawings."""
from __future__ import annotations

import ast
from typing import Any

from .library.standards import dfm_rules, standard_rules

_ALLOWED = (ast.Expression, ast.BoolOp, ast.BinOp, ast.UnaryOp, ast.Compare, ast.Name, ast.Load, ast.Constant,
            ast.And, ast.Or, ast.Not, ast.Gt, ast.GtE, ast.Lt, ast.LtE, ast.Eq, ast.NotEq, ast.Is, ast.IsNot,
            ast.In, ast.NotIn, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.Pow, ast.USub, ast.List,
            ast.Tuple, ast.Call, ast.Subscript, ast.Attribute, ast.IfExp)
_FUNCS = {"abs": abs, "min": min, "max": max, "len": len, "bool": bool, "float": float, "int": int,
          "round": round, "str": str, "any": any, "all": all}


class _Unknown(Exception):
    pass


class _Names(dict):
    def __missing__(self, key):
        return None


def safe_eval(expr: str, names: dict[str, Any]) -> bool:
    expr = (expr.replace("&&", " and ").replace("||", " or ").replace("null", "None")
            .replace("true", "True").replace("false", "False"))
    tree = ast.parse(expr, mode="eval")
    for n in ast.walk(tree):
        if not isinstance(n, _ALLOWED):
            raise _Unknown(type(n).__name__)
        if isinstance(n, ast.Call) and not (isinstance(n.func, ast.Name) and n.func.id in _FUNCS):
            if not (isinstance(n.func, ast.Attribute) and n.func.attr in ("get", "lower", "upper", "startswith")):
                raise _Unknown("call")
        if isinstance(n, ast.Attribute) and n.attr.startswith("_"):
            raise _Unknown("private")
    env = _Names({**_FUNCS, "sqrt": __import__("math").sqrt, "None": None, "True": True, "False": False, **names})
    return bool(eval(compile(tree, "<rule>", "eval"), {"__builtins__": {}}, env))  # noqa: S307 — AST-whitelisted


TURN_PROCS = {"ALL", "TURNING", "CNC_TURNING", "GROOVING", "GRINDING", "CYLINDRICAL_GRINDING", "MILLING",
              "END_MILLING", "SLOT_MILLING", "BORING", "DRILLING"}
MILL_PROCS = {"ALL", "MILLING", "END_MILLING", "FACE_MILLING", "PROFILE_MILLING", "POCKET_MILLING", "SLOT_MILLING",
              "DRILLING", "TAPPING", "BORING", "REAMING", "COUNTERBORING", "COUNTERSINKING", "CNC_MILLING"}


def run_dfm(doc, process: str | None = None, batch_qty: int = 1) -> dict:
    feats = doc.mfg_features()
    procs_part = ({p.strip().upper() for p in process.split(",")} | {"ALL"}) if process else (
        TURN_PROCS if doc.shaft_segments() else MILL_PROCS)
    flags: list[dict] = []
    evaluated = skipped = applicable = 0
    for r in dfm_rules():
        ft = str(r.get("feature_type", "")).lower()
        cond = (r.get("logic") or {}).get("condition")
        if not cond:
            continue
        if not ({p.upper() for p in r.get("process", ["ALL"])} & procs_part):
            continue
        for f in feats:
            if f["feature_type"] != ft:
                continue
            names = {k: v for k, v in f.items() if k not in ("source", "unit")}
            names.update({"batch_qty": batch_qty, "material": doc.material.lower()})
            names.setdefault("material_class", _material_class(doc.material))
            applicable += 1
            try:
                hit = safe_eval(cond, names)
                evaluated += 1
            except Exception:
                skipped += 1     # rule needs attributes the model doesn't define (drawing-OCR-only rules)
                continue
            if hit:
                flags.append({"rule_id": r["rule_id"], "name": r.get("name"), "severity": r.get("severity", "YELLOW"),
                              "feature": f.get("source"), "feature_type": ft, "description": r.get("description"),
                              "suggestion": r.get("suggestion"), "ref": f"DFM:{r['rule_id']}",
                              "values": {k: v for k, v in f.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}})
    flags += _native_checks(doc)
    grouped: dict[str, dict] = {}
    for f in flags:
        g = grouped.setdefault(f["rule_id"], {**f, "features": []})
        g["features"].append(f.get("feature"))
    flags = list(grouped.values())
    sev = {"RED": 10, "YELLOW": 3, "GREEN": 0, "BLUE": 0, "INFO": 0}
    score = max(0, 100 - sum(sev.get(f["severity"], 2) for f in flags))
    return {"flags": flags, "red": sum(f["severity"] == "RED" for f in flags),
            "yellow": sum(f["severity"] == "YELLOW" for f in flags), "rules_evaluated": evaluated,
            "rules_not_applicable": skipped, "features_checked": len(feats), "manufacturability_score": score,
            "rule_bank_size": len(dfm_rules()), "processes": sorted(procs_part)}


def _material_class(key: str) -> str:
    k = key.upper()
    if k.startswith("AL"):
        return "aluminum"
    if k.startswith("TI"):
        return "titanium"
    if k in ("POM",):
        return "plastic"
    return "metal" if not k.startswith(("AISI", "EN", "SS", "CI")) else "steel"


def _native_checks(doc) -> list[dict]:
    out = []
    segs = doc.shaft_segments()
    fillets = [f.params["radius"] for f in doc.features if f.type == "fillet"]
    if segs:
        L = segs[-1]["x1"]
        dmin = min(s["diameter"] for s in segs)
        if L / dmin > 20:
            out.append({"rule_id": "ARC-SH-01", "name": "Slender shaft (L/d > 20)", "severity": "YELLOW",
                        "feature": "shaft", "feature_type": "shaft", "ref": "DFM:ARC-SH-01",
                        "description": f"L/d = {L / dmin:.1f}; chatter and deflection during turning",
                        "suggestion": "Use steady rest / tailstock, or increase diameter"})
        for a, b in zip(segs[:-1], segs[1:]):
            step = abs(a["diameter"] - b["diameter"]) / 2
            if step > 0 and not fillets and not doc.meta.get("fillet_r"):
                out.append({"rule_id": "ARC-SH-02", "name": "Sharp shoulder (no fillet radius)", "severity": "RED",
                            "feature": "shaft", "feature_type": "shaft", "ref": "DFM:ARC-SH-02",
                            "description": f"Step Ø{a['diameter']:g}/Ø{b['diameter']:g} at x={a['x1']:g} has no fillet → Kt > 2.5",
                            "suggestion": "Specify fillet r ≥ 0.05·d (smaller than bearing chamfer)"})
            if 0 < step < 0.5:
                out.append({"rule_id": "ARC-SH-03", "name": "Very small step", "severity": "YELLOW",
                            "feature": "shaft", "feature_type": "shaft", "ref": "DFM:ARC-SH-03",
                            "description": f"Radial step {step:.2f} mm at x={a['x1']:g} — hard to locate a bearing",
                            "suggestion": "Make shoulder height ≥ bearing abutment (ISO 15)"})
    for f in doc.features:
        if f.type == "keyway":
            if f.params["depth"] > 0.6 * f.params["width"]:
                out.append({"rule_id": "ARC-KW-01", "name": "Deep keyway", "severity": "YELLOW", "feature": f.id,
                            "feature_type": "keyway", "ref": "DFM:ARC-KW-01",
                            "description": "Keyway depth exceeds DIN 6885 proportion", "suggestion": "Use DIN 6885 t1 depth"})
    return out


def check_standards(drawing_summary: dict, standard: str = "ASME") -> dict:
    """Evaluate drawing-standard rules (ASME Y14.5 / ISO 1101 …) on a generated drawing."""
    items = []
    for d in drawing_summary.get("datums", []):
        items.append({"feature_type": "datum", "label": d})
    for g in drawing_summary.get("gdt_frames", []):
        items.append({"feature_type": "gdt", "symbol": g["symbol"], "tolerance": g["tol"], "datums": g["datums"],
                      "label": g["id"]})
    items.append({"feature_type": "title_block", "label": drawing_summary.get("title"),
                  "general_tolerance": drawing_summary.get("general_tolerance"), "standard": drawing_summary.get("standard")})
    hits, evaluated = [], 0
    for r in standard_rules():
        if standard and not str(r.get("standard", "")).upper().startswith(standard.upper()):
            continue
        cond = r.get("condition")
        if not cond:
            continue
        for it in items:
            if it["feature_type"] != r.get("feature_type"):
                continue
            try:
                ok = safe_eval(cond, {"it": it})
                evaluated += 1
            except Exception:
                continue
            if ok:
                hits.append({"id": r["id"], "clause": r.get("clause"), "severity": r.get("severity"),
                             "requirement": r.get("requirement"), "item": it.get("label"), "ref": f"STD:{r['id']}",
                             "suggestion": r.get("suggestion")})
    # structural completeness checks
    if not drawing_summary.get("datums"):
        hits.append({"id": "ARC-STD-01", "severity": "MAJOR", "requirement": "GD&T frames reference datums that are not defined",
                     "ref": "STD:ARC-STD-01"})
    for g in drawing_summary.get("gdt_frames", []):
        for dref in g["datums"]:
            for letter in dref.replace("-", " ").split():
                if letter not in drawing_summary.get("datums", []):
                    hits.append({"id": "ARC-STD-02", "severity": "MAJOR", "item": g["id"],
                                 "requirement": f"Datum {letter} referenced but not identified", "ref": "STD:ARC-STD-02"})
    return {"violations": hits, "rules_evaluated": evaluated, "standard": standard, "pass": not hits}
