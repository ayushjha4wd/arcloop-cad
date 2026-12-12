"""Library, intent, simulation, DFM tools."""
import math
from typing import List, Optional

import numpy as np

from .. import dfm as dfm_engine
from .. import intent as intent_engine
from ..library import standards as std
from ..library.materials import MATERIALS, material
from ..sim import fem, shaft as shaft_sim
from .envelope import ToolContext, ToolFailure, ToolOutput, tool
from .model_tools import _doc


# ------------------------------------------------------------------ library
@tool("library", aliases=("mat",))
def material_lookup(ctx: ToolContext, name: str) -> ToolOutput:
    """Material properties (E, ν, ρ, Sy, Su, k, α, cp, hardness, machinability, cutting speeds)."""
    try:
        m = material(name)
    except KeyError as e:
        raise ToolFailure("NOT_FOUND", str(e))
    return ToolOutput(m, refs=[f"MAT:{m['key']}"], summary=m["name"])


@tool("library")
def list_materials(ctx: ToolContext) -> ToolOutput:
    """All library materials."""
    return ToolOutput([{"key": k, "name": v["name"]} for k, v in MATERIALS.items()])


@tool("library", aliases=("fit",), examples=("fit 25 H7 k6",))
def iso_fit(ctx: ToolContext, diameter: float, hole: str = "H7", shaft: str = "g6") -> ToolOutput:
    """ISO 286 hole-basis fit limits, clearance/interference."""
    return ToolOutput(std.iso_fit(diameter, hole, shaft), refs=["STD:ISO-286"])


@tool("library")
def fit_advisor(ctx: ToolContext, application: str, diameter: float) -> ToolOutput:
    """Recommend a fit for an application (bearing_inner_rotating, bearing_housing, sliding, running, press, gear_hub…)."""
    key = next((k for k in std.FIT_ADVICE if k in application.lower().replace(" ", "_")), None)
    if not key:
        raise ToolFailure("NOT_FOUND", f"known applications: {list(std.FIT_ADVICE)}")
    h, s, why = std.FIT_ADVICE[key]
    return ToolOutput({"application": key, "reason": why, **std.iso_fit(diameter, h, s)}, refs=["STD:ISO-286"])


@tool("library", aliases=("thread",))
def thread_lookup(ctx: ToolContext, size: int, pitch: Optional[float] = None) -> ToolOutput:
    """ISO metric thread data (pitch, minor dia, tap drill, stress area)."""
    try:
        return ToolOutput(std.thread(size, pitch), refs=["STD:ISO-261"])
    except KeyError:
        raise ToolFailure("NOT_FOUND", f"M{size} not in table")


@tool("library", aliases=("bearing",))
def bearing_select(ctx: ToolContext, bore: float, radial_load_n: float, rpm: float, life_h: float = 20000) -> ToolOutput:
    """Deep-groove ball bearing selection with ISO 281 L10 life and speed limits."""
    r = std.select_bearing(bore, radial_load_n, rpm, life_h)
    if not r:
        raise ToolFailure("NOT_FOUND", f"no bearing with bore {bore}; available bores {std.bearing_bores()}")
    return ToolOutput(r, refs=["STD:ISO-281"])


@tool("library", aliases=("std", "standard"))
def standard_search(ctx: ToolContext, query: str, limit: int = 10) -> ToolOutput:
    """Search the Arcloop standard library (ASME Y14.5, ISO 1101/129, KSC, MED, DFM rule banks)."""
    hits = std.search(query, limit)
    return ToolOutput(hits, refs=[f"STD:{h['id']}" for h in hits if h["id"]], summary=f"{len(hits)} clauses")


@tool("library")
def standard_rule(ctx: ToolContext, rule_id: str) -> ToolOutput:
    """Fetch one standard clause / DFM rule by id."""
    r = std.rule(rule_id)
    if not r:
        raise ToolFailure("NOT_FOUND", rule_id)
    return ToolOutput(r, refs=[f"STD:{rule_id}"])


@tool("library")
def key_size(ctx: ToolContext, shaft_diameter: float) -> ToolOutput:
    """DIN 6885 parallel key width and shaft keyseat depth for a diameter."""
    from ..design import key_for
    b, t1 = key_for(shaft_diameter)
    return ToolOutput({"width": b, "shaft_depth_t1": t1, "standard": "DIN 6885-1"}, refs=["STD:DIN-6885"])


# ------------------------------------------------------------------ intent
@tool("intent", aliases=("interpret", "requirements"))
def interpret_intent(ctx: ToolContext, prompt: str) -> ToolOutput:
    """Parse a natural-language design brief into structured requirements, constraints and deliverables."""
    spec = intent_engine.interpret(prompt)
    if ctx.document is not None:
        ctx.document.meta.setdefault("requirements", {}).update(spec["requirements"])
    return ToolOutput(spec, summary=f"part={spec['part_type']} reqs={spec['requirements']}")


@tool("intent")
def model_design_intent(ctx: ToolContext) -> ToolOutput:
    """Infer the design intent of the current model: functional surfaces, datum scheme, critical dimensions."""
    return ToolOutput(intent_engine.model_intent(_doc(ctx)))


@tool("intent")
def tolerance_advisor(ctx: ToolContext) -> ToolOutput:
    """Suggest fits/GD&T for each functional surface of the current model."""
    doc = _doc(ctx)
    out = []
    for i, s in enumerate(doc.shaft_segments()):
        role = doc.meta.get("segment_roles", {}).get(f"S{i + 1}", "")
        app = ("bearing_inner_rotating" if "bearing" in role else "press" if "rotor" in role and "collar" not in role
               else "gear_hub" if "drive" in role else None)
        if app:
            h, s_, why = std.FIT_ADVICE[app]
            out.append({"segment": f"S{i + 1}", "role": role, **std.iso_fit(s["diameter"], h, s_), "why": why})
    return ToolOutput(out, refs=["STD:ISO-286"])


# ------------------------------------------------------------------ simulation
@tool("simulate", aliases=("shaft_analysis", "analyze_shaft"))
def shaft_analysis(ctx: ToolContext, rpm: float, power_kw: float, bearings_x: List[float],
                   rotor_masses: Optional[List[dict]] = None, radial_loads: Optional[List[dict]] = None,
                   fillet_r: float = 1.0, balance_grade: float = 2.5, safety_factor: float = 2.0,
                   bearing_stiffness: float = 2e5) -> ToolOutput:
    """Full shaft check on the current model: torque, bending (Timoshenko FE), stress concentrations,
    DE-Goodman fatigue, yield, deflection, bearing slopes, critical speeds, ISO unbalance."""
    doc = _doc(ctx)
    segs = doc.shaft_segments()
    if not segs:
        raise ToolFailure("INVALID_ARGS", "current model is not a shaft")
    kws = [dict(f.params) for f in doc.features if f.type == "keyway"]
    grs = [dict(f.params) for f in doc.features if f.type == "groove"]
    r = shaft_sim.analyze_shaft(segs, material(doc.material), rpm, power_kw, bearings_x, rotor_masses, radial_loads,
                                fillet_r=doc.meta.get("fillet_r", fillet_r), grooves=grs, keyways=kws,
                                bearing_k=bearing_stiffness, balance_grade=balance_grade, sf_target=safety_factor)
    doc.meta["analysis"] = {k: v for k, v in r.items() if not k.startswith("_")}
    g = r["governing_section"]
    return ToolOutput(r, refs=[f"MAT:{doc.material}"],
                      summary=(f"{'PASS' if r['pass'] else 'FAIL'}: n_fatigue={g['n_fatigue']} at {g['type']} x={g['x']:.1f}, "
                               f"1st critical {r['critical_speeds_rpm'][0]} rpm (×{r['separation_margin']}), "
                               f"ymax={r['max_deflection_mm']} mm"))


@tool("simulate")
def beam_fem(ctx: ToolContext, stations: List[List[float]], supports: List[dict], loads: List[dict],
             material_name: str = "AISI_1045", n_modes: int = 3) -> ToolOutput:
    """1D Timoshenko beam FE: stations [[x0,x1,d],…], supports [{x,k|null}], loads [{x,F}|{x0,x1,q}].
    Returns deflection, moment, reactions and natural frequencies."""
    m = material(material_name)
    r = fem.beam_model([tuple(s) for s in stations], m["E"], m["density"], supports, loads, n_modes=n_modes)
    i = int(np.argmax(abs(r.M)))
    return ToolOutput({"max_deflection_mm": float(abs(r.w).max()), "max_moment_Nmm": float(abs(r.M).max()),
                       "x_max_moment": float(r.x[i]), "reactions_N": r.reactions, "freqs_hz": r.freqs_hz,
                       "x": r.x.tolist(), "w": r.w.tolist(), "M": r.M.tolist()}, refs=[f"MAT:{m['key']}"])


def _inside_fn(doc):
    from ..kernel.backends import SDFBackend
    sdf = SDFBackend()
    return (lambda P: sdf._field(doc, P) < 0), sdf._bounds(doc)


def _region(spec: str, xyz: np.ndarray, lo, hi, h):
    """Region selector: 'xmin', 'xmax', 'zmax', 'x<5', 'x>95', 'bottom', 'top', 'all'."""
    s = spec.strip().lower()
    ax = {"x": 0, "y": 1, "z": 2}
    if s == "all":
        return np.ones(len(xyz), bool)
    if s in ("bottom", "zmin", "top", "zmax", "xmin", "xmax", "ymin", "ymax", "left", "right"):
        a = {"bottom": "zmin", "top": "zmax", "left": "xmin", "right": "xmax"}.get(s, s)
        i = ax[a[0]]
        v = xyz[:, i].min() if a.endswith("min") else xyz[:, i].max()
        return abs(xyz[:, i] - v) <= h * 0.51
    for op in ("<=", ">=", "<", ">"):
        if op in s:
            a, v = s.split(op)
            col = xyz[:, ax[a.strip()]]
            v = float(v)
            return {"<": col < v, ">": col > v, "<=": col <= v, ">=": col >= v}[op]
    raise ToolFailure("INVALID_ARGS", f"bad region '{spec}'")


@tool("simulate", aliases=("fea", "static_fea", "fem_3d"))
def fea_static(ctx: ToolContext, fixed: str = "xmin", load_region: str = "xmax", force_n: List[float] = [0, 0, -1000],
               element_size: Optional[float] = None) -> ToolOutput:
    """3D linear-static FEA of the current solid (voxel hexahedral FE). Regions: xmin/xmax/top/bottom or 'x<5'."""
    doc = _doc(ctx)
    inside, (lo, hi) = _inside_fn(doc)
    ext = np.array(hi) - np.array(lo)
    h = element_size or max(ext) / 60
    m = material(doc.material)
    solid, shape, lo_ = fem.voxelize(inside, lo, hi, h)
    if solid.sum() < 8:
        raise ToolFailure("INVALID_ARGS", "solid too small for element size")
    try:
        r = fem.voxel_elastic(solid, lo_, h, m["E"], m["nu"], lambda P: _region(fixed, P, lo, hi, h),
                              lambda P: _region(load_region, P, lo, hi, h), tuple(force_n))
    except ValueError as e:
        raise ToolFailure("INVALID_ARGS", str(e))
    sf = m["Sy"] / r["max_von_mises_mpa"] if r["max_von_mises_mpa"] else float("inf")
    data = {k: v for k, v in r.items() if not k.startswith("_")}
    data.update({"element_size_mm": round(h, 3), "safety_factor_yield": round(sf, 2), "material": m["key"],
                 "fixed": fixed, "load": load_region, "force_N": force_n,
                 "note": "voxel FE: stress at re-entrant corners is mesh-dependent; 99.5th percentile reported"})
    _store_field(ctx, "fea_vm", r["_centers"], r["_vm"])
    return ToolOutput(data, refs=[f"MAT:{m['key']}"],
                      summary=f"σvm={r['max_von_mises_mpa']:.1f} MPa, δmax={r['max_disp_mm']:.4f} mm, SF={sf:.2f}")


@tool("simulate", aliases=("thermal", "thermal_fea"))
def thermal_fea(ctx: ToolContext, heat_w: float = 10.0, heat_region: str = "bottom", sink_region: str = "",
                sink_temp_c: float = 25.0, h_conv: float = 10.0, ambient_c: float = 25.0,
                element_size: Optional[float] = None) -> ToolOutput:
    """3D steady-state thermal FEA of the current solid: heat input on a region, fixed-temperature sink
    and/or convection on all exposed faces."""
    doc = _doc(ctx)
    inside, (lo, hi) = _inside_fn(doc)
    h = element_size or max(np.array(hi) - np.array(lo)) / 50
    m = material(doc.material)
    solid, shape, lo_ = fem.voxelize(inside, lo, hi, h)
    r = fem.voxel_thermal(solid, lo_, h, m["k"], lambda P: _region(heat_region, P, lo, hi, h), heat_w,
                          (lambda P: _region(sink_region, P, lo, hi, h)) if sink_region else (lambda P: np.zeros(len(P), bool)),
                          sink_temp_c, h_conv, ambient_c)
    if not sink_region and h_conv <= 0:
        raise ToolFailure("INVALID_ARGS", "need a sink region or convection")
    data = {k: v for k, v in r.items() if not k.startswith("_")}
    data.update({"element_size_mm": round(h, 3), "material": m["key"], "k_W_mK": m["k"],
                 "thermal_expansion_mm_at_Tmax": round(max(np.array(hi) - np.array(lo)) * m["alpha"] * (r["T_max_c"] - ambient_c), 5)})
    _store_field(ctx, "thermal_T", r["_xyz"], r["_T"])
    return ToolOutput(data, refs=[f"MAT:{m['key']}"], summary=f"Tmax={r['T_max_c']:.1f} °C, Tmin={r['T_min_c']:.1f} °C")


@tool("simulate")
def thermal_plate_2d(ctx: ToolContext, length: float, width: float, thickness: float, material_name: str,
                     heat_w: float, edge_temps: dict = {"left": 25.0}, h_conv: float = 10.0,
                     transient_s: float = 0.0) -> ToolOutput:
    """2D conduction in a plate with a central heat source (steady or transient)."""
    m = material(material_name)
    T = fem.thermal_2d(length, width, thickness, m["k"], q_flux=heat_w, edges=edge_temps, h_conv=h_conv,
                       transient_s=transient_s, rho=m["density"], cp=m["cp"])
    return ToolOutput({"T_max_c": float(T.max()), "T_min_c": float(T.min()), "T_mean_c": float(T.mean()),
                       "grid": list(T.shape), "transient_s": transient_s}, refs=[f"MAT:{m['key']}"])


@tool("simulate")
def modal_shaft(ctx: ToolContext, bearings_x: List[float], bearing_stiffness: float = 2e5,
                masses: Optional[List[dict]] = None, n_modes: int = 4) -> ToolOutput:
    """Natural frequencies / critical speeds of the current shaft (Timoshenko beam FE, flexible bearings)."""
    doc = _doc(ctx)
    segs = doc.shaft_segments()
    if not segs:
        raise ToolFailure("INVALID_ARGS", "current model is not a shaft")
    m = material(doc.material)
    r = fem.beam_model([(s["x0"], s["x1"], s["diameter"]) for s in segs], m["E"], m["density"],
                       [{"x": b, "k": bearing_stiffness} for b in bearings_x], [], masses or [], n_modes=n_modes)
    return ToolOutput({"freqs_hz": [round(f, 2) for f in r.freqs_hz], "critical_rpm": [round(f * 60) for f in r.freqs_hz]},
                      refs=[f"MAT:{m['key']}"])


@tool("simulate")
def bolt_check(ctx: ToolContext, size: int, grade: str = "8.8", axial_n: float = 0.0, shear_n: float = 0.0,
               n_bolts: int = 1, friction: float = 0.15) -> ToolOutput:
    """Bolted joint check (VDI 2230 simplified): preload, utilisation, required tightening torque."""
    t = std.thread(size)
    Rp = {"8.8": 640, "10.9": 940, "12.9": 1100, "A2-70": 450}[grade]
    As = t["stress_area_mm2"]
    Fv = 0.7 * Rp * As
    Tq = Fv * (0.16 * t["pitch"] + 0.58 * friction * t["pitch_dia"] + friction * 0.7 * size) / 1000
    Fa, Fs = axial_n / n_bolts, shear_n / n_bolts
    slip_sf = (Fv - 0.2 * Fa) * friction / Fs if Fs else float("inf")
    return ToolOutput({"thread": t["designation"], "grade": grade, "preload_N": round(Fv), "tightening_torque_Nm": round(Tq, 1),
                       "stress_area": As, "slip_safety": round(slip_sf, 2), "axial_utilisation": round((Fv + 0.2 * Fa) / (Rp * As), 3)},
                      refs=["STD:VDI-2230", "STD:ISO-898-1"])


@tool("simulate")
def stress_concentration(ctx: ToolContext, D: float, d: float, r: float, mode: str = "bending",
                         material_name: str = "AISI_1045") -> ToolOutput:
    """Kt (Peterson) and Kf for a shaft shoulder fillet."""
    kt = shaft_sim.kt_shoulder(D, d, r, mode)
    q = shaft_sim.notch_q(r, material(material_name)["Su"], mode)
    return ToolOutput({"Kt": round(kt, 3), "q": round(q, 3), "Kf": round(1 + q * (kt - 1), 3)})


@tool("simulate")
def unbalance(ctx: ToolContext, mass_kg: float, rpm: float, grade: float = 2.5) -> ToolOutput:
    """ISO 21940-11 permissible residual unbalance and resulting force."""
    return ToolOutput(shaft_sim.unbalance_force(mass_kg, rpm, grade), refs=["STD:ISO-21940-11"])


def _store_field(ctx, name, pts, vals):
    ctx.document.meta.setdefault("_fields", {})[name] = {"pts": np.asarray(pts).round(3).tolist()[:20000],
                                                         "vals": np.asarray(vals).round(3).tolist()[:20000]}


# ------------------------------------------------------------------ DFM
@tool("dfm", aliases=("dfm",))
def run_dfm(ctx: ToolContext, process: Optional[str] = None, batch_qty: int = 1) -> ToolOutput:
    """Run Arcloop's DFM rule banks (GEN/ABE/REL/SP, 253 rules) + native geometric checks on the model."""
    r = dfm_engine.run_dfm(_doc(ctx), process, batch_qty)
    return ToolOutput(r, refs=[f["ref"] for f in r["flags"]],
                      summary=f"score {r['manufacturability_score']}/100, {r['red']} red, {r['yellow']} yellow "
                              f"({r['rules_evaluated']} rule evaluations)")


@tool("dfm")
def check_standards(ctx: ToolContext, standard: str = "ASME") -> ToolOutput:
    """Check the last generated drawing against drawing standards (ASME Y14.5 / ISO 1101 / KSC / MED)."""
    dw = ctx.document.meta.get("_drawing_summary") if ctx.document else None
    if not dw:
        raise ToolFailure("NEEDS_USER_INPUT", "make a drawing first (make_drawing)")
    r = dfm_engine.check_standards(dw, standard)
    return ToolOutput(r, refs=[v["ref"] for v in r["violations"]],
                      summary=f"{len(r['violations'])} violations of {standard}")
