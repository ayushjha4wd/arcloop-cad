"""CAM: feeds/speeds, process route planning, Fanuc-style G-code for turning
(G71/G70 + grooving), milling (keyway slotting, pockets, contours) and drilling
(G81/G83), plus a G-code backplot / verifier. Output is post-processor neutral
ISO G-code (Fanuc dialect); review on the target control before cutting."""
from __future__ import annotations

import math
import re

from ..library.materials import material


def feeds_speeds(mat_key: str, op: str, tool_dia: float = 10.0, tool: str = "carbide", flutes: int = 3) -> dict:
    m = material(mat_key)
    vc = m["vc_turn"] if op.startswith("turn") or op in ("face", "groove", "bore") else m["vc_mill"]
    vc *= {"carbide": 1.0, "hss": 0.3, "cermet": 1.2, "ceramic": 2.5, "cbn": 3.0}[tool]
    vc *= {"turn_rough": 0.85, "turn_finish": 1.15, "face": 0.9, "groove": 0.6, "drill": 0.55, "ream": 0.25,
           "mill_rough": 0.9, "mill_finish": 1.1, "slot": 0.7, "tap": 0.15, "bore": 0.8}.get(op, 1.0)
    rpm = vc * 1000 / (math.pi * tool_dia)
    hb = m["hb"] or 100
    if op.startswith("turn") or op in ("face", "bore"):
        f = {"turn_rough": 0.25, "turn_finish": 0.08, "face": 0.2, "bore": 0.12}.get(op, 0.2) * (1.15 if hb < 200 else 0.85)
        return {"op": op, "vc_m_min": round(vc), "rpm_at_dia": round(rpm), "feed_mm_rev": round(f, 3),
                "doc_mm": {"turn_rough": 2.0, "turn_finish": 0.25, "face": 1.0, "bore": 0.8}.get(op, 1.0)}
    if op == "groove":
        return {"op": op, "vc_m_min": round(vc), "rpm_at_dia": round(rpm), "feed_mm_rev": 0.05}
    if op in ("drill", "ream", "tap"):
        f = {"drill": 0.012 * tool_dia + 0.04, "ream": 0.02 * tool_dia + 0.1, "tap": None}[op]
        return {"op": op, "vc_m_min": round(vc), "rpm": round(rpm), "feed_mm_rev": round(f, 3) if f else "pitch",
                "feed_mm_min": round(rpm * f) if f else None, "peck_mm": round(tool_dia * 1.0, 1)}
    fz = max(0.01, 0.006 * tool_dia * (0.8 if hb > 250 else 1.0) * (1.5 if m["machinability"] > 1.5 else 1))
    return {"op": op, "vc_m_min": round(vc), "rpm": round(rpm), "fz_mm": round(fz, 4), "flutes": flutes,
            "feed_mm_min": round(rpm * fz * flutes), "ap_mm": round(tool_dia * (0.5 if op == "slot" else 1.0), 2),
            "ae_mm": round(tool_dia * (1.0 if op == "slot" else 0.3), 2)}


def plan_route(doc, qty: int = 1) -> dict:
    """Process plan with setups, machines, operations and time estimates."""
    segs = doc.shaft_segments()
    m = material(doc.material)
    ops: list[dict] = []
    meta = doc.meta
    if segs:
        L = segs[-1]["x1"]
        D = max(s["diameter"] for s in segs)
        stock_d = _stock(D + 3)
        ops.append({"op": 10, "name": "Saw cut bar stock", "machine": "Bandsaw",
                    "detail": f"Ø{stock_d} × {L + 6:g} {m['name']}", "min": 4})
        ops.append({"op": 20, "name": "Face & centre drill both ends", "machine": "CNC lathe",
                    "detail": "Face to length+0.5, centre drill A2.5 (DIN 332)", "min": 6})
        vol = sum(math.pi / 4 * (stock_d ** 2 - s["diameter"] ** 2) * s["length"] for s in segs)
        mrr = 2.0 * 0.25 * m["vc_turn"] * 0.85 * 1000 / 60   # mm3/s at ap=2, f=0.25
        ops.append({"op": 30, "name": "Rough turn OD (between centres)", "machine": "CNC lathe",
                    "detail": f"G71 rough, leave 0.3 mm on Ø (0.5 on ground journals); removed {vol / 1000:.0f} cm³",
                    "min": round(vol / mrr / 60 + 3, 1)})
        ops.append({"op": 40, "name": "Finish turn OD + chamfers", "machine": "CNC lathe",
                    "detail": "G70 finish, Ra 1.6", "min": round(L / (0.08 * 1000 * m['vc_turn'] / (math.pi * D)) + 2, 1)})
        if any(f.type == "groove" for f in doc.features):
            ops.append({"op": 50, "name": "Groove (circlip)", "machine": "CNC lathe", "detail": "G75 grooving cycle", "min": 2})
        if any(f.type == "keyway" for f in doc.features):
            ops.append({"op": 60, "name": "Mill keyway", "machine": "VMC / 4th-axis", "detail": "End mill, slot in 3 depths, N9 width", "min": 8})
        if meta.get("heat_treatment"):
            ops.append({"op": 70, "name": "Heat treatment", "machine": "Outsourced",
                        "detail": meta["heat_treatment"], "min": 0, "lead_days": 3})
        journals = meta.get("bearing_journals", [])
        if journals or meta.get("fits"):
            ops.append({"op": 80, "name": "Cylindrical grind journals & fit diameters", "machine": "CNC cylindrical grinder",
                        "detail": "Between centres, Ra 0.4, cylindricity 0.005", "min": 6 + 3 * len(journals)})
        if meta.get("requirements", {}).get("rpm", 0) >= 3000:
            ops.append({"op": 90, "name": "Dynamic balance", "machine": "Balancing machine",
                        "detail": f"ISO 21940-11 G{meta.get('balance_grade', 2.5):g}", "min": 15})
        ops.append({"op": 100, "name": "Final inspection", "machine": "CMM / roundness tester",
                    "detail": "Diameters, runout to A-B, cylindricity, Ra; 100% on fits", "min": 10})
    else:
        props = doc.properties()
        Lx, Ly, Lz = props["bbox"]
        ops.append({"op": 10, "name": "Saw / plate cut blank", "machine": "Bandsaw",
                    "detail": f"{Lx + 6:g} × {Ly + 6:g} × {Lz + 3:g}", "min": 4})
        ops.append({"op": 20, "name": "Face mill datum A + square sides", "machine": "VMC", "detail": "Ø63 face mill", "min": 8})
        if any(f.type in ("pocket", "slot") for f in doc.features):
            ops.append({"op": 30, "name": "Rough & finish pockets", "machine": "VMC", "detail": "Adaptive rough, finish walls", "min": 12})
        nh = sum(1 if f.type == "hole" else int(f.params.get("count", 0)) for f in doc.features if f.type in ("hole", "hole_pattern"))
        if nh:
            ops.append({"op": 40, "name": f"Spot, drill{', ream' if any(f.params.get('fit') for f in doc.features if f.type == 'hole') else ''} holes",
                        "machine": "VMC", "detail": f"{nh} holes, G81/G83", "min": round(1 + 0.6 * nh, 1)})
        ops.append({"op": 50, "name": "Flip, face to thickness", "machine": "VMC", "detail": "", "min": 6})
        ops.append({"op": 60, "name": "Deburr & inspect", "machine": "Bench / CMM", "detail": "", "min": 8})
    total = sum(o["min"] for o in ops)
    setup = 30 * len({o["machine"] for o in ops})
    return {"operations": ops, "cycle_min_per_part": round(total, 1), "setup_min": setup,
            "lot_hours": round((setup + total * qty) / 60, 2), "qty": qty}


def _stock(d: float) -> int:
    for s in (10, 12, 16, 20, 22, 25, 28, 30, 32, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 90, 100, 110, 120, 140, 160):
        if s >= d:
            return s
    return int(math.ceil(d / 10) * 10)


def turning_gcode(doc, program: int = 1001, tool_rough: int = 1, tool_finish: int = 2, tool_groove: int = 3) -> str:
    segs = doc.shaft_segments()
    if not segs:
        raise ValueError("turning needs a shaft document")
    D = max(s["diameter"] for s in segs)
    stock = _stock(D + 3)
    fr = feeds_speeds(doc.material, "turn_rough", D)
    ff = feeds_speeds(doc.material, "turn_finish", D)
    vmax_rpm = int(min(4000, fr["rpm_at_dia"] * 3))
    ch = next((f.params["size"] for f in doc.features if f.type == "chamfer"), 0.5)
    allow = 0.3
    L = segs[-1]["x1"]
    # Z0 at right end face (machining from the right, part along -Z). Shaft x maps to Z = x - L.
    profile = []
    rev = list(reversed(segs))
    first = True
    for s in rev:
        z1 = s["x0"] - L
        dia = s["diameter"]
        if first:
            profile.append(f"G01 X{dia - 2 * ch:.3f} Z0.000")
            profile.append(f"X{dia:.3f} Z{-ch:.3f}")
            first = False
        else:
            profile.append(f"G01 X{dia:.3f}")
        profile.append(f"Z{z1:.3f}")
    profile.append(f"X{stock + 1:.3f}")
    n0, n1 = 100, 100 + 10 * len(profile)
    lines = [
        "%", f"O{program} (ARCLOOP CAD - {doc.name.upper()} - TURNING OP30/40)",
        f"(MATERIAL {doc.material} STOCK D{stock} L{L + 6:g}; Z0 = RIGHT END FACE; DIAMETER PROGRAMMING)",
        "G21 G18 G40 G80 G99", "G28 U0 W0",
        f"T{tool_rough:02d}{tool_rough:02d} (CNMG 120408 ROUGH)", f"G50 S{vmax_rpm}",
        f"G96 S{fr['vc_m_min']} M03", "M08", f"G00 X{stock + 2:.3f} Z2.000",
        "(FACE)", f"G01 X-1.6 F{fr['feed_mm_rev'] * 0.8:.3f}", "G00 Z2.0", f"X{stock + 2:.3f}",
        "(ROUGH OD)", f"G71 U{fr['doc_mm']:.2f} R0.5",
        f"G71 P{n0} Q{n1 - 10} U{allow * 2:.2f} W0.05 F{fr['feed_mm_rev']:.3f}",
    ]
    for i, p in enumerate(profile):
        lines.append(f"N{n0 + 10 * i} {p}")
    lines += ["G00 X150.0 Z100.0", f"T{tool_finish:02d}{tool_finish:02d} (VNMG 160404 FINISH)",
              f"G96 S{ff['vc_m_min']} M03", f"G00 X{stock + 2:.3f} Z2.000", "G42",
              f"G70 P{n0} Q{n1 - 10} F{ff['feed_mm_rev']:.3f}", "G40", "G00 X150.0 Z100.0"]
    for f in doc.features:
        if f.type == "groove" and not f.suppressed:
            p = f.params
            d = next(s["diameter"] for s in segs if s["x0"] <= p["x"] <= s["x1"])
            w_tool = min(p["width"], 2.0)
            zc = p["x"] - L
            lines += [f"(GROOVE X={p['x']:g} W{p['width']:g} D{p['depth']:g})", f"T{tool_groove:02d}{tool_groove:02d} (GROOVE {w_tool:g}MM)",
                      "G97 S800 M03", f"G00 X{d + 2:.3f} Z{zc + p['width'] / 2 - w_tool:.3f}",
                      f"G75 R0.5", f"G75 X{d - 2 * p['depth']:.3f} Z{zc - p['width'] / 2:.3f} P1000 Q{int(w_tool * 800)} F0.05",
                      "G00 X150.0 Z100.0"]
    lines += ["M09", "M05", "G28 U0 W0", "(FLIP PART AND REPEAT FOR LEFT SIDE IF STEP DIAMETERS REQUIRE)", "M30", "%"]
    return "\n".join(lines)


def keyway_gcode(doc, program: int = 2001, tool: int = 5) -> str:
    kws = [f for f in doc.features if f.type == "keyway" and not f.suppressed]
    if not kws:
        raise ValueError("no keyway feature")
    segs = doc.shaft_segments()
    out = ["%", f"O{program} (ARCLOOP CAD - {doc.name.upper()} - KEYWAY MILLING)",
           "(WCS G54: X0 = SHAFT LEFT END, Y0 = SHAFT AXIS, Z0 = SHAFT AXIS; SHAFT IN V-BLOCKS)",
           "G21 G17 G40 G49 G80 G90"]
    for f in kws:
        p = f.params
        d = next(s["diameter"] for s in segs if s["x0"] <= p["x"] + p["length"] / 2 <= s["x1"])
        tool_d = p["width"] - 0.02 if p["width"] <= 12 else p["width"] * 0.8
        fs = feeds_speeds(doc.material, "slot", tool_d, flutes=2)
        ztop = d / 2
        zbot = d / 2 - p["depth"]
        passes = max(2, math.ceil(p["depth"] / (tool_d * 0.25)))
        r = p["width"] / 2
        out += [f"T{tool:02d} M06 (D{tool_d:.2f} 2FL CARBIDE END MILL)", f"G43 H{tool:02d}", f"S{fs['rpm']} M03", "M08",
                f"G00 X{p['x'] + r:.3f} Y0.000", f"Z{ztop + 5:.3f}"]
        for k in range(1, passes + 1):
            z = ztop - (ztop - zbot) * k / passes
            out += [f"G01 Z{z:.3f} F{fs['feed_mm_min'] // 3}", f"X{p['x'] + p['length'] - r:.3f} F{fs['feed_mm_min']}",
                    f"X{p['x'] + r:.3f}"]
        if tool_d < p["width"] - 0.05:
            off = (p["width"] - tool_d) / 2
            out += ["(FINISH WALLS)", f"G01 Y{off:.3f}", f"X{p['x'] + p['length'] - r:.3f}", f"Y{-off:.3f}",
                    f"X{p['x'] + r:.3f}", "Y0"]
        out += [f"G00 Z{ztop + 25:.3f}", "M09", "M05"]
    out += ["G91 G28 Z0", "M30", "%"]
    return "\n".join(out)


def milling_gcode(doc, program: int = 3001) -> str:
    """Face, pockets (zig-zag + finish contour), and drilling (G81/G83) for prismatic parts."""
    props = doc.properties()
    Lx, Ly, Lz = props["bbox"]
    out = ["%", f"O{program} (ARCLOOP CAD - {doc.name.upper()} - MILLING)",
           "(WCS G54: X0 Y0 = PART CENTRE, Z0 = TOP FACE)", "G21 G17 G40 G49 G80 G90"]
    fm = feeds_speeds(doc.material, "mill_finish", 63, flutes=5)
    out += ["(FACE MILL)", "T01 M06 (D63 FACE MILL)", "G43 H01", f"S{fm['rpm']} M03", "M08",
            f"G00 X{-Lx / 2 - 40:.3f} Y{-Ly / 2 + 20:.3f}", "Z5.0", "G01 Z0.000 F500"]
    y = -Ly / 2 + 20
    sgn = 1
    while y < Ly / 2 + 20:
        out.append(f"X{sgn * (Lx / 2 + 40):.3f} F{fm['feed_mm_min']}")
        y += 40
        out.append(f"Y{y:.3f}")
        sgn *= -1
    out += ["G00 Z25.0"]
    tool_no = 2
    for f in doc.features:
        if f.suppressed or f.type not in ("pocket", "slot"):
            continue
        p = f.params
        td = min(p["width"] * 0.6, 12.0)
        fs = feeds_speeds(doc.material, "mill_rough", td)
        out += [f"(POCKET {f.id} {p['length']:g}x{p['width']:g}x{p['depth']:g})", f"T{tool_no:02d} M06 (D{td:g} END MILL)",
                f"G43 H{tool_no:02d}", f"S{fs['rpm']} M03"]
        steps = max(1, math.ceil(p["depth"] / fs["ap_mm"]))
        x0, x1 = p["x"] - p["length"] / 2 + td / 2 + 0.2, p["x"] + p["length"] / 2 - td / 2 - 0.2
        y0, y1 = p["y"] - p["width"] / 2 + td / 2 + 0.2, p["y"] + p["width"] / 2 - td / 2 - 0.2
        out += [f"G00 X{x0:.3f} Y{y0:.3f}", "Z2.0"]
        for k in range(1, steps + 1):
            z = -p["depth"] * k / steps
            out.append(f"G01 Z{z:.3f} F{fs['feed_mm_min'] // 4}")
            yy, s2 = y0, 1
            while yy <= y1 + 1e-6:
                out.append(f"X{x1 if s2 > 0 else x0:.3f} F{fs['feed_mm_min']}")
                yy += td * 0.6
                if yy <= y1:
                    out.append(f"Y{yy:.3f}")
                s2 *= -1
            out.append(f"G00 Z2.0\nX{x0:.3f} Y{y0:.3f}")
        e = td / 2
        out += ["(FINISH CONTOUR)", f"G01 Z{-p['depth']:.3f} F200", "G41 D%02d" % tool_no,
                f"X{p['x'] - p['length'] / 2 + e:.3f} Y{p['y'] - p['width'] / 2 + e:.3f}",
                f"X{p['x'] + p['length'] / 2 - e:.3f}", f"Y{p['y'] + p['width'] / 2 - e:.3f}",
                f"X{p['x'] - p['length'] / 2 + e:.3f}", f"Y{p['y'] - p['width'] / 2 + e:.3f}", "G40", "G00 Z25.0"]
        tool_no += 1
    holes = []
    for f in doc.features:
        if f.suppressed:
            continue
        if f.type == "hole":
            holes.append((f.params["x"], f.params["y"], f.params["diameter"], f.params["depth"], f.params.get("through")))
        if f.type == "hole_pattern":
            p = f.params
            for k in range(int(p["count"])):
                a = 2 * math.pi * k / p["count"]
                holes.append((p["cx"] + p["pcd"] / 2 * math.cos(a), p["cy"] + p["pcd"] / 2 * math.sin(a), p["diameter"],
                              p["depth"], p.get("through")))
    for dia in sorted({h[2] for h in holes}):
        hs = [h for h in holes if h[2] == dia]
        fs = feeds_speeds(doc.material, "drill", dia)
        depth = hs[0][3] + (0.3 * dia if hs[0][4] else 0)
        cyc = "G83" if depth > 3 * dia else "G81"
        out += [f"(DRILL D{dia:g} x{len(hs)})", f"T{tool_no:02d} M06 (D{dia:g} CARBIDE DRILL)", f"G43 H{tool_no:02d}",
                f"S{fs['rpm']} M03", "M08", "G00 Z10.0", "G98"]
        first = True
        for h in hs:
            if first:
                q = f" Q{fs['peck_mm']:.1f}" if cyc == "G83" else ""
                out.append(f"{cyc} X{h[0]:.3f} Y{h[1]:.3f} Z{-depth:.3f} R2.0{q} F{fs['feed_mm_min']}")
                first = False
            else:
                out.append(f"X{h[0]:.3f} Y{h[1]:.3f}")
        out += ["G80", "G00 Z25.0"]
        tool_no += 1
    out += ["M09", "M05", "G91 G28 Z0", "M30", "%"]
    return "\n".join(out)


_WORD = re.compile(r"([GXYZIJKFSRPQUWMTN])(-?\d+\.?\d*)")


def backplot(gcode: str, rapid_mm_min: float = 20000, lathe: bool | None = None) -> dict:
    """Parse G-code, estimate length/time, flag issues (rapid into stock, missing spindle/coolant, no M30)."""
    lathe = lathe if lathe is not None else "G18" in gcode
    pos = {"X": 0.0, "Y": 0.0, "Z": 50.0}
    mode, feed, rpm, cut_len, rapid_len, t = "G00", 0.0, 0.0, 0.0, 0.0, 0.0
    per_rev = "G99" in gcode
    issues: list[str] = []
    spindle = False
    path: list[list[float]] = []
    canned = False
    for ln_no, raw in enumerate(gcode.splitlines(), 1):
        line = re.sub(r"\(.*?\)", "", raw).strip().upper()
        if not line or line == "%":
            continue
        words = dict()
        for k, v in _WORD.findall(line):
            if k == "G":
                g = f"G{int(float(v)):02d}"
                if g in ("G00", "G01", "G02", "G03"):
                    mode = g; canned = False
                if g in ("G71", "G70", "G75", "G81", "G83"):
                    canned = True
                if g == "G80":
                    canned = False
            elif k == "M":
                if v in ("3", "03", "4", "04"):
                    spindle = True
                if v in ("5", "05"):
                    spindle = False
            elif k == "S":
                rpm = float(v)
            elif k == "F":
                feed = float(v)
            elif k in "XYZ":
                words[k] = float(v)
        if not words or canned:
            continue
        new = {**pos, **words}
        d = math.dist([pos["X"], pos["Y"], pos["Z"]], [new["X"], new["Y"], new["Z"]])
        if mode == "G00":
            rapid_len += d
            t += d / rapid_mm_min
            if not lathe and new["Z"] < -0.001 and pos["Z"] >= -0.001:
                issues.append(f"line {ln_no}: rapid move below Z0 (into stock?)")
        else:
            if not spindle:
                issues.append(f"line {ln_no}: feed move with spindle off")
            cut_len += d
            fmm = feed * (rpm if per_rev and rpm < 5000 else 1) if per_rev else feed
            t += d / max(fmm, 1)
        pos = new
        path.append([pos["X"], pos["Y"], pos["Z"]])
    if "M30" not in gcode and "M02" not in gcode:
        issues.append("program end M30 missing")
    xs = [p[0] for p in path] or [0]
    zs = [p[2] for p in path] or [0]
    return {"lines": gcode.count("\n") + 1, "cut_length_mm": round(cut_len, 1), "rapid_length_mm": round(rapid_len, 1),
            "est_time_min": round(t, 2), "x_range": [min(xs), max(xs)], "z_range": [min(zs), max(zs)],
            "issues": sorted(set(issues))[:20], "ok": not issues, "note": "canned cycles (G71/G70/G75/G8x) not expanded in time estimate"}
