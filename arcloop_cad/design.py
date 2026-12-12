"""Design synthesis: requirements → parametric model, iterated against the
solvers until all checks pass (generative sizing loop)."""
from __future__ import annotations

import math

from .kernel.document import Document
from .library.materials import material
from .library.standards import bearing_bores, iso_fit, select_bearing
from .sim.shaft import analyze_shaft, torque_nmm

KEY_DIN6885 = [(6, 8, 2, 1.2), (8, 10, 3, 1.8), (10, 12, 4, 2.5), (12, 17, 5, 3.0), (17, 22, 6, 3.5), (22, 30, 8, 4.0),
               (30, 38, 10, 5.0), (38, 44, 12, 5.0), (44, 50, 14, 5.5), (50, 58, 16, 6.0), (58, 65, 18, 7.0)]
CIRCLIP_DIN471 = {10: (9.6, 1.1), 12: (11.5, 1.1), 15: (14.3, 1.1), 17: (16.2, 1.1), 20: (19.0, 1.3), 25: (23.9, 1.3),
                  30: (28.6, 1.6), 35: (33.0, 1.6), 40: (37.5, 1.85), 45: (42.5, 1.85), 50: (47.0, 2.15)}


def key_for(d: float) -> tuple[float, float]:
    for lo, hi, b, t1 in KEY_DIN6885:
        if lo < d <= hi:
            return b, t1
    return max(2, round(d / 4)), round(d / 8, 1)


def _round_up(d: float, step: float = 1.0) -> float:
    return math.ceil(d / step) * step


def layout_shaft(d_drive, d_b, d_r, span, rotor_w, drive_len, h_sh) -> tuple[list[dict], dict]:
    bw = 12 if d_b <= 12 else 14 if d_b <= 20 else 16
    collar = 4.0
    segs = [
        {"length": drive_len, "diameter": d_drive, "role": "drive end (coupling)"},
        {"length": bw + 2, "diameter": d_b, "role": "bearing journal 1"},
        {"length": max(3.0, (span - bw - rotor_w) / 2 - collar), "diameter": d_b + 2 * h_sh, "role": "shoulder"},
        {"length": rotor_w, "diameter": d_r, "role": "rotor seat"},
        {"length": collar, "diameter": d_r + 2 * max(2, h_sh), "role": "rotor collar"},
        {"length": max(3.0, (span - bw - rotor_w) / 2 - collar), "diameter": d_b + 2 * h_sh, "role": "shoulder"},
        {"length": bw + 4, "diameter": d_b, "role": "bearing journal 2 + circlip"},
    ]
    # rotor seat must be ≥ neighbouring shoulder to let rotor slide on from the right? Rotor slides from the
    # right over journal 2 & shoulder; so shoulder (right) must be ≤ d_r.
    segs[5]["diameter"] = min(segs[5]["diameter"], d_r)
    if segs[5]["diameter"] <= d_b:
        segs[5]["diameter"] = d_b + 1
        segs[3]["diameter"] = max(segs[3]["diameter"], d_b + 1)
    x = 0.0
    for s in segs:
        s["x0"], s["x1"] = x, x + s["length"]
        x += s["length"]
    b1 = segs[1]["x0"] + bw / 2 + 1
    b2 = segs[6]["x0"] + bw / 2
    info = {"bearing_x": [round(b1, 2), round(b2, 2)], "rotor_x": round((segs[3]["x0"] + segs[3]["x1"]) / 2, 2),
            "bearing_width": bw, "length": x}
    return segs, info


def design_shaft(spec: dict, max_iter: int = 25) -> dict:
    R = spec["requirements"]
    mat = material(spec["constraints"].get("material", "AISI_4140"))
    rpm = R.get("rpm", 3000)
    P = R.get("power_kw") or (R.get("torque_nm", 10) * 2 * math.pi * rpm / 60 / 1000)
    sf = R.get("safety_factor", 2.0)
    m_rot = R.get("rotor_mass_kg", 2.0)
    F_rad = R.get("radial_load_n", 0.0)
    T = torque_nmm(P, rpm)
    tau_allow = 0.3 * mat["Sy"] / sf
    d_min_t = (16 * T / (math.pi * tau_allow)) ** (1 / 3)
    history = []
    bores = [b for b in bearing_bores() if b >= d_min_t * 1.05]
    chosen = None
    for bore in bores:
        opts = [o for o in select_bearing(bore, max(m_rot * 9.81 / 2 + F_rad / 2, 50), rpm, R.get("life_h", 20000))
                if o["ok_speed"] and o["ok_life"]]
        if opts:
            chosen = sorted(opts, key=lambda o: o["D"])[0]
            break
    if not chosen:
        raise ValueError(f"No deep-groove bearing in library meets {rpm:g} rpm with required bore ≥ {d_min_t:.1f} mm; "
                         "use angular-contact spindle bearings (not in library) or reduce speed")
    d_b = chosen["d"]
    d_drive = max(_round_up(d_min_t * 1.25), d_b - 2)
    d_drive = min(d_drive, d_b - 1)
    h_sh = max(1.5, 0.12 * d_b)            # bearing abutment height
    d_r = _round_up(d_b + 2 * h_sh + 2)
    rotor_w = R.get("rotor_width_mm", max(20.0, 1.2 * d_r))
    span = R.get("bearing_span_mm", max(4 * d_b, rotor_w + 2 * chosen["B"] + 20))
    drive_len = max(1.5 * d_drive, 20)
    fillet = round(max(0.3, min(0.05 * d_b, 1.0)), 1)
    result = None
    for it in range(max_iter):
        segs, info = layout_shaft(d_drive, d_b, d_r, span, rotor_w, drive_len, h_sh)
        kb, kt1 = key_for(d_drive)
        kw = [{"x": 2.0, "length": drive_len - 4, "width": kb, "depth": kt1}]
        g_d, g_w = CIRCLIP_DIN471.get(int(d_b), (d_b - 0.8, 1.1))
        groove_x = segs[6]["x1"] - 2.0
        grooves = [{"x": groove_x, "width": g_w, "depth": round((d_b - g_d) / 2, 2)}]
        result = analyze_shaft(segs, mat, rpm, P, info["bearing_x"],
                               rotor_masses=[{"x": info["rotor_x"], "m": m_rot}],
                               radial_loads=([{"x": info["rotor_x"], "F": F_rad}] if F_rad else []),
                               fillet_r=fillet, grooves=grooves, keyways=kw,
                               bearing_k=1.5e5 if d_b <= 20 else 3e5,
                               balance_grade=R.get("balance_grade", 2.5), sf_target=sf,
                               temp_c=R.get("temperature_c", 25), torque_x=(0, info["rotor_x"]))
        c = result["checks"]
        history.append({"iter": it + 1, "d_b": d_b, "d_r": d_r, "span": round(span, 1),
                        "n_fatigue": result["governing_section"]["n_fatigue"],
                        "crit_rpm": result["critical_speeds_rpm"][0], "pass": result["pass"]})
        if result["pass"]:
            break
        if not c["critical_speed_ok"] or not c["first_critical_above_running"]:
            if span > rotor_w + 2 * chosen["B"] + 10:
                span *= 0.9
            else:
                d_r += 2
        elif not c["fatigue_sf_ok"] or not c["yield_sf_ok"]:
            gov = result["governing_section"]
            if gov["type"] == "keyway" or gov["x"] < segs[1]["x0"]:
                d_drive = min(d_drive + 1, d_b - 1)
                if d_drive >= d_b - 1:
                    fillet = min(fillet + 0.2, 1.5)
            else:
                d_r += 2
                fillet = min(fillet + 0.2, 0.08 * d_b)
        elif not c["deflection_ok"] or not c["bearing_slope_ok"]:
            d_r += 2
            span *= 0.95
    segs, info = layout_shaft(d_drive, d_b, d_r, span, rotor_w, drive_len, h_sh)
    kb, kt1 = key_for(segs[0]["diameter"])
    kw = [{"x": 2.0, "length": drive_len - 4, "width": kb, "depth": kt1}]
    return {"segments": segs, "layout": info, "bearing": chosen, "analysis": result, "iterations": history,
            "keyway": kw[0], "groove": grooves[0], "fillet_r": fillet, "material": mat["key"],
            "rpm": rpm, "power_kw": P, "torque_Nmm": round(T, 1)}


def build_shaft_document(design: dict, name: str = "HighSpeedShaft", spec: dict | None = None) -> Document:
    doc = Document(name=name, material=design["material"])
    segs = design["segments"]
    doc.add("shaft", {"segments": [{"length": round(s["length"], 3), "diameter": s["diameter"]} for s in segs]},
            name="shaft_body")
    k = design["keyway"]
    doc.add("keyway", {"x": k["x"], "length": round(k["length"], 2), "width": k["width"], "depth": k["depth"]}, name="drive_keyway")
    g = design["groove"]
    doc.add("groove", {"x": round(g["x"], 2), "width": g["width"], "depth": g["depth"]}, name="circlip_groove")
    doc.add("chamfer", {"size": 0.5 if segs[0]["diameter"] <= 20 else 1.0}, name="end_chamfers")
    d_b = design["bearing"]["d"]
    fits = {"S2": iso_fit(d_b, "H7", "k5"), "S7": iso_fit(d_b, "H7", "k5"),
            "S4": iso_fit(segs[3]["diameter"], "H7", "p6" if design["rpm"] > 6000 else "k6"),
            "S1": iso_fit(segs[0]["diameter"], "H7", "k6")}
    doc.meta.update({
        "requirements": {"rpm": design["rpm"], "power_kw": design["power_kw"], **((spec or {}).get("requirements", {}))},
        "bearing_journals": [1, 6], "fits": fits, "fillet_r": design["fillet_r"],
        "segment_roles": {f"S{i + 1}": s["role"] for i, s in enumerate(segs)},
        "bearings": [design["bearing"]["designation"]] * 2, "balance_grade": (spec or {}).get("requirements", {}).get("balance_grade", 2.5),
        "heat_treatment": "Harden & temper 28–32 HRC" if design["material"] in ("AISI_4140", "AISI_4340", "EN19") else None,
        "nde": "MPI 100% AFTER GRINDING (ASTM E1444); NO LINEAR INDICATIONS PERMITTED." if design["rpm"] > 10000 else None,
        "part_no": f"ARC-SH-{int(design['rpm'])}",
    })
    return doc
