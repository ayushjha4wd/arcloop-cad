"""Arcloop standard design library: DFM rule banks (GEN/ABE/REL/SP), drawing
standards (ASME Y14.5, ISO 1101/129-1, KSC, MED), ISO 286 fits, ISO metric
threads, deep-groove bearings. Data loaded from `library_data/` (bundled into
the desktop build)."""
from __future__ import annotations

import json
import math
import os
from functools import lru_cache
from pathlib import Path

ROOT = Path(os.environ.get("ARCLOOP_LIBRARY", Path(__file__).resolve().parents[2] / "library_data"))


@lru_cache(maxsize=1)
def dfm_rules() -> list[dict]:
    out = []
    for sub in ("general", "absolute", "relative", "process_specific"):
        for f in sorted((ROOT / "rules" / sub).glob("*")):
            if f.suffix.lower() == ".json":
                d = json.loads(f.read_text(encoding="utf-8"))
                out += d["rules"] if isinstance(d, dict) else d
    return out


@lru_cache(maxsize=1)
def standard_rules() -> list[dict]:
    out = []
    for f in sorted((ROOT / "rules" / "standards").rglob("*.json")):
        if f.name.startswith("_"):
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(d, dict) and "rules" in d:
            for r in d["rules"]:
                r.setdefault("standard", d.get("standard"))
                out.append(r)
    return out


def search(query: str, limit: int = 15) -> list[dict]:
    q = [w for w in query.lower().split() if len(w) > 2]
    scored = []
    for r in standard_rules() + dfm_rules():
        text = json.dumps(r).lower()
        s = sum(text.count(w) for w in q)
        if s:
            scored.append((s, r))
    scored.sort(key=lambda t: -t[0])
    return [{"id": r.get("id") or r.get("rule_id"), "standard": r.get("standard") or r.get("category"),
             "clause": r.get("clause"), "text": r.get("requirement") or r.get("description"),
             "suggestion": r.get("suggestion")} for _, r in scored[:limit]]


def rule(rule_id: str) -> dict | None:
    for r in standard_rules() + dfm_rules():
        if (r.get("id") or r.get("rule_id")) == rule_id:
            return r
    return None


# --------------------------------------------------------------------------- ISO 286
_IT_FACTORS = {5: 7, 6: 10, 7: 16, 8: 25, 9: 40, 10: 64, 11: 100, 12: 160}
_STEPS = [3, 6, 10, 18, 30, 50, 80, 120, 180, 250, 315, 400, 500]


def _geo_mean(d: float) -> float:
    lo = 0
    for hi in _STEPS:
        if d <= hi:
            return math.sqrt(max(lo, 1) * hi)
        lo = hi
    return math.sqrt(400 * 500)


def it_grade(d: float, it: int) -> float:
    """Standard tolerance in µm (ISO 286-1 formula, rounded)."""
    D = _geo_mean(d)
    i = 0.45 * D ** (1 / 3) + 0.001 * D
    return round(_IT_FACTORS[it] * i, 0)


def _fund_dev_shaft(letter: str, d: float, it: int) -> tuple[float, float]:
    """returns (es, ei) in µm for shaft letter."""
    D = _geo_mean(d)
    T = it_grade(d, it)
    if letter == "h":
        return 0, -T
    if letter == "g":
        es = -round(2.5 * D ** 0.34); return es, es - T
    if letter == "f":
        es = -round(5.5 * D ** 0.41); return es, es - T
    if letter == "e":
        es = -round(11 * D ** 0.41); return es, es - T
    if letter == "js":
        return T / 2, -T / 2
    if letter == "k":
        ei = round(0.6 * D ** (1 / 3)) if 4 <= it <= 7 else 0; return ei + T, ei
    if letter == "m":
        ei = round(it_grade(d, 7) - it_grade(d, 6)); return ei + T, ei
    if letter == "n":
        ei = round(5 * D ** 0.34); return ei + T, ei
    if letter == "p":
        ei = round(it_grade(d, 7) + 5); return ei + T, ei
    if letter == "s":
        ei = round(it_grade(d, 8) + 0.4 * D); return ei + T, ei
    raise KeyError(letter)


def iso_fit(d: float, hole: str = "H7", shaft: str = "g6") -> dict:
    hl, hit = hole[0], int(hole[1:])
    sl, sit = shaft.rstrip("0123456789"), int(shaft.lstrip("abcdefghijklmnopqrstuvwxyz"))
    if hl != "H":
        raise KeyError("hole-basis system only (H)")
    EI, ES = 0.0, it_grade(d, hit)
    es, ei = _fund_dev_shaft(sl, d, sit)
    cmax, cmin = ES - ei, EI - es
    kind = "clearance" if cmin >= 0 else "interference" if cmax <= 0 else "transition"
    return {"nominal": d, "hole": hole, "shaft": shaft, "hole_dev_um": [EI, ES], "shaft_dev_um": [ei, es],
            "max_clearance_um": cmax, "min_clearance_um": cmin, "fit": kind,
            "hole_limits": [round(d + EI / 1000, 4), round(d + ES / 1000, 4)],
            "shaft_limits": [round(d + ei / 1000, 4), round(d + es / 1000, 4)],
            "standard": "ISO 286-1/2 (formula-based, check tables for release)"}


FIT_ADVICE = {
    "bearing_inner_rotating": ("H7", "k6", "rotating inner ring, normal load"),
    "bearing_inner_heavy": ("H7", "m6", "rotating inner ring, heavy load"),
    "bearing_housing": ("H7", "h6", "stationary outer ring"),
    "sliding": ("H7", "g6", "precise sliding/locating fit"),
    "running": ("H8", "f7", "running fit, plain bearings"),
    "location": ("H7", "h6", "location clearance"),
    "press": ("H7", "p6", "press fit, permanent assembly"),
    "gear_hub": ("H7", "k6", "keyed hub transition fit"),
}

# --------------------------------------------------------------------------- threads
ISO_METRIC_COARSE = {3: 0.5, 4: 0.7, 5: 0.8, 6: 1.0, 8: 1.25, 10: 1.5, 12: 1.75, 14: 2.0, 16: 2.0, 20: 2.5,
                     24: 3.0, 30: 3.5, 36: 4.0, 42: 4.5, 48: 5.0}


def thread(size: int, fine: float | None = None) -> dict:
    P = fine or ISO_METRIC_COARSE[size]
    H = 0.866025 * P
    return {"designation": f"M{size}" + (f"x{P}" if fine else ""), "pitch": P, "major": size,
            "pitch_dia": round(size - 0.649519 * P, 3), "minor_ext": round(size - 1.226869 * P, 3),
            "tap_drill": round(size - P, 2), "stress_area_mm2": round(math.pi / 4 * (size - 0.9382 * P) ** 2, 2),
            "thread_depth_ext": round(0.61343 * P, 3), "H": round(H, 3), "standard": "ISO 261/262/724"}


# --------------------------------------------------------------------------- bearings (deep groove)
BEARINGS = [  # d, D, B, C(kN), C0(kN), limiting speed (rpm, grease/oil)
    ("6000", 10, 26, 8, 4.75, 1.96, 38000, 45000), ("6200", 10, 30, 9, 5.4, 2.36, 32000, 38000),
    ("6001", 12, 28, 8, 5.4, 2.36, 34000, 40000), ("6201", 12, 32, 10, 7.28, 3.1, 30000, 36000),
    ("6002", 15, 32, 9, 5.85, 2.85, 28000, 34000), ("6202", 15, 35, 11, 8.06, 3.75, 26000, 32000),
    ("6003", 17, 35, 10, 6.37, 3.25, 26000, 30000), ("6203", 17, 40, 12, 9.95, 4.75, 22000, 28000),
    ("6004", 20, 42, 12, 9.95, 5.0, 22000, 26000), ("6204", 20, 47, 14, 13.5, 6.55, 19000, 24000),
    ("6005", 25, 47, 12, 11.9, 6.55, 18000, 22000), ("6205", 25, 52, 15, 14.8, 7.8, 17000, 20000),
    ("6006", 30, 55, 13, 13.8, 8.3, 15000, 18000), ("6206", 30, 62, 16, 20.3, 11.2, 14000, 17000),
    ("6007", 35, 62, 14, 16.8, 10.2, 13000, 16000), ("6207", 35, 72, 17, 27.0, 15.3, 12000, 15000),
    ("6008", 40, 68, 15, 17.8, 11.6, 12000, 14000), ("6208", 40, 80, 18, 32.5, 19.0, 11000, 13000),
    ("6009", 45, 75, 16, 22.1, 14.6, 11000, 13000), ("6209", 45, 85, 19, 35.1, 21.6, 10000, 12000),
    ("6010", 50, 80, 16, 22.9, 16.0, 10000, 12000), ("6210", 50, 90, 20, 37.1, 23.2, 9000, 11000),
]


def select_bearing(bore: float, radial_n: float, rpm: float, life_h: float = 20000) -> list[dict]:
    """ISO 281 basic rating life L10h = (C/P)^3 * 1e6 / (60 n)."""
    out = []
    for name, d, D, B, C, C0, n_g, n_o in BEARINGS:
        if abs(d - bore) > 0.01:
            continue
        P = max(radial_n, 1) / 1000
        L10h = (C / P) ** 3 * 1e6 / (60 * rpm)
        out.append({"designation": name, "d": d, "D": D, "B": B, "C_kN": C, "C0_kN": C0,
                    "speed_limit_grease": n_g, "speed_limit_oil": n_o, "L10h": round(L10h),
                    "ok_life": L10h >= life_h, "ok_speed": rpm <= n_o,
                    "lubrication": "grease" if rpm <= n_g else "oil" if rpm <= n_o else "exceeds"})
    return out


def bearing_bores() -> list[int]:
    return sorted({b[1] for b in BEARINGS})
