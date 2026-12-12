"""Drafting, CAM, design-synthesis and report tools."""
import html
import json
from typing import List, Optional

from ..cam import gcode as cam
from ..design import build_shaft_document, design_shaft
from ..drafting.drawing import GDT_SYMBOLS, Datum, Finish, prismatic_drawing, shaft_drawing
from ..intent import interpret
from .envelope import ToolContext, ToolFailure, ToolOutput, tool
from .model_tools import _doc


def _dw(ctx):
    dw = ctx.document.meta.get("_drawing_obj") if ctx.document else None
    if dw is None:
        raise ToolFailure("NEEDS_USER_INPUT", "no drawing yet — call make_drawing")
    return dw


def _save_dw(ctx, dw, fmt="svg"):
    doc = ctx.document
    doc.meta["_drawing_obj"] = dw
    doc.meta["_drawing_summary"] = dw.summary()
    p = ctx.out(f"{doc.name}_drawing.svg")
    p.write_text(dw.to_svg(), encoding="utf-8")
    return p


# ------------------------------------------------------------------ drafting
@tool("draft", side_effect=True, aliases=("drawing", "draft"))
def make_drawing(ctx: ToolContext, sheet: str = "A3", standard: str = "ASME Y14.5-2018",
                 general_tol: str = "ISO 2768-mK") -> ToolOutput:
    """Generate a fully-dimensioned manufacturing drawing of the current model: views, dimensions with fits,
    datums, GD&T frames, surface finish, notes and title block (SVG + DXF)."""
    doc = _doc(ctx)
    dw = shaft_drawing(doc, doc.meta.get("analysis"), sheet=sheet) if doc.shaft_segments() else prismatic_drawing(doc, sheet)
    dw.standard, dw.general_tol = standard, general_tol
    p = _save_dw(ctx, dw)
    return ToolOutput(dw.summary(), artifact=("svg", str(p), f"{doc.name} drawing"),
                      summary=f"Drawing {sheet}: {len(dw.views)} views, {len(dw.dims)} dims, {len(dw.gdt)} GD&T frames")


@tool("draft", side_effect=True, aliases=("gdt",), examples=("gdt position 0.1 A B C",))
def add_gdt_frame(ctx: ToolContext, symbol: str, tolerance: float, datums: List[str] = [], x: float = 0, y: float = 0,
                  view: str = "front", diameter_zone: bool = False, modifier: str = "") -> ToolOutput:
    """Add a GD&T feature control frame (symbol: position, flatness, perpendicularity, circular_runout, …)."""
    if symbol not in GDT_SYMBOLS:
        raise ToolFailure("INVALID_ARGS", f"symbol must be one of {list(GDT_SYMBOLS)}")
    dw = _dw(ctx)
    g = dw.add_gdt(symbol=symbol, tol=tolerance, datums=datums, anchor=(x, y), view=view, diameter_zone=diameter_zone,
                   modifier=modifier)
    p = _save_dw(ctx, dw)
    return ToolOutput({"id": g.id}, artifact=("svg", str(p), "drawing (updated)"), refs=[f"GDT:{g.id}"])


@tool("draft", side_effect=True, aliases=("datum",))
def add_datum(ctx: ToolContext, letter: str, x: float, y: float, view: str = "front") -> ToolOutput:
    """Place a datum feature symbol."""
    if letter.upper() in ("I", "O", "Q"):
        raise ToolFailure("INVALID_ARGS", "ASME Y14.5 §6.3.2: datum letters I, O, Q are not permitted")
    dw = _dw(ctx)
    dw.datums.append(Datum(letter.upper(), (x, y), view))
    p = _save_dw(ctx, dw)
    return ToolOutput({"datum": letter.upper()}, artifact=("svg", str(p), "drawing (updated)"))


@tool("draft", side_effect=True, aliases=("dim", "dimension"))
def add_dimension(ctx: ToolContext, kind: str, x1: float, y1: float, x2: float, y2: float, text: str,
                  tol: str = "", view: str = "front", offset: float = 10) -> ToolOutput:
    """Add a dimension (kind: linear_h | linear_v | diameter | note)."""
    dw = _dw(ctx)
    d = dw.add_dim(kind=kind, p1=(x1, y1), p2=(x2, y2), text=text, tol=tol, view=view, offset=offset)
    p = _save_dw(ctx, dw)
    return ToolOutput({"id": d.id}, artifact=("svg", str(p), "drawing (updated)"))


@tool("draft", side_effect=True)
def add_surface_finish(ctx: ToolContext, ra: float, x: float, y: float, view: str = "front") -> ToolOutput:
    """Add an ISO 1302 surface-texture symbol."""
    dw = _dw(ctx)
    dw.finishes.append(Finish(ra, (x, y), view))
    p = _save_dw(ctx, dw)
    return ToolOutput({"ra": ra}, artifact=("svg", str(p), "drawing (updated)"))


@tool("draft", side_effect=True, aliases=("note",))
def add_note(ctx: ToolContext, text: str) -> ToolOutput:
    """Add a general note to the drawing."""
    dw = _dw(ctx)
    dw.notes.append(text)
    p = _save_dw(ctx, dw)
    return ToolOutput({"notes": len(dw.notes)}, artifact=("svg", str(p), "drawing (updated)"))


@tool("draft")
def export_drawing(ctx: ToolContext, fmt: str = "dxf") -> ToolOutput:
    """Export the drawing as DXF (layers VISIBLE/HIDDEN/CENTER/DIM/GDT) or SVG."""
    dw = _dw(ctx)
    p = ctx.out(f"{ctx.document.name}_drawing.{fmt}")
    if fmt == "dxf":
        dw.to_dxf(str(p))
    else:
        p.write_text(dw.to_svg(), encoding="utf-8")
    return ToolOutput({"path": str(p)}, artifact=(fmt, str(p), f"drawing.{fmt}"))


# ------------------------------------------------------------------ CAM
@tool("cam", aliases=("feeds", "speeds"))
def feeds_speeds(ctx: ToolContext, operation: str, tool_diameter: float = 10.0, material_name: Optional[str] = None,
                 tool_material: str = "carbide", flutes: int = 3) -> ToolOutput:
    """Cutting data for turn_rough/turn_finish/face/groove/drill/ream/tap/mill_rough/mill_finish/slot."""
    m = material_name or _doc(ctx).material
    return ToolOutput(cam.feeds_speeds(m, operation, tool_diameter, tool_material, flutes), refs=[f"MAT:{m}"])


@tool("cam", aliases=("route", "process_plan"))
def plan_route(ctx: ToolContext, qty: int = 1) -> ToolOutput:
    """Manufacturing route: operations, machines, setups, cycle and lot time."""
    r = cam.plan_route(_doc(ctx), qty)
    return ToolOutput(r, summary=f"{len(r['operations'])} ops, {r['cycle_min_per_part']} min/part")


@tool("cam", side_effect=True, aliases=("gcode", "cnc", "toolpath"))
def generate_gcode(ctx: ToolContext, operation: str = "auto") -> ToolOutput:
    """Generate CNC G-code (Fanuc): auto | turning | keyway | milling. Saves .nc files and backplots them."""
    doc = _doc(ctx)
    progs = []
    if operation in ("auto", "turning") and doc.shaft_segments():
        progs.append(("turning", cam.turning_gcode(doc)))
    if operation in ("auto", "keyway") and any(f.type == "keyway" for f in doc.features):
        progs.append(("keyway", cam.keyway_gcode(doc)))
    if operation in ("auto", "milling") and not doc.shaft_segments():
        progs.append(("milling", cam.milling_gcode(doc)))
    if not progs:
        raise ToolFailure("INVALID_ARGS", f"nothing to machine for operation={operation}")
    out = []
    art = None
    for name, code in progs:
        p = ctx.out(f"{doc.name}_{name}.nc")
        p.write_text(code)
        bp = cam.backplot(code, lathe=(name == "turning"))
        out.append({"program": name, "path": str(p), "lines": bp["lines"], "backplot": bp})
        art = art or ("gcode", str(p), f"{name}.nc")
        if name != progs[0][0]:
            ctx.add_artifact("gcode", str(p), f"{name}.nc")
    return ToolOutput(out, artifact=art, summary=", ".join(f"{o['program']} ({o['lines']} lines)" for o in out))


@tool("cam")
def verify_gcode(ctx: ToolContext, path: str) -> ToolOutput:
    """Backplot & sanity-check a G-code file (rapids into stock, spindle state, program end, time)."""
    from pathlib import Path
    code = Path(path).read_text()
    return ToolOutput(cam.backplot(code))


# ------------------------------------------------------------------ design synthesis
@tool("model", side_effect=True, aliases=("design_shaft", "auto_shaft"))
def synthesize_shaft(ctx: ToolContext, prompt: str = "", rpm: Optional[float] = None, power_kw: Optional[float] = None,
                     rotor_mass_kg: Optional[float] = None, material_name: Optional[str] = None,
                     safety_factor: Optional[float] = None, name: str = "HighSpeedShaft") -> ToolOutput:
    """Generative shaft design: sizes bearings, journals, shoulders, rotor seat, keyway, circlip groove,
    fillet and fits, iterating against fatigue/critical-speed/deflection solvers until all checks pass;
    then builds the parametric model."""
    spec = interpret(prompt or "shaft")
    spec["part_type"] = "shaft"
    R = spec["requirements"]
    for k, v in (("rpm", rpm), ("power_kw", power_kw), ("rotor_mass_kg", rotor_mass_kg), ("safety_factor", safety_factor)):
        if v is not None:
            R[k] = v
    if material_name:
        from ..library.materials import resolve
        spec["constraints"]["material"] = resolve(material_name)
    if "rpm" not in R:
        raise ToolFailure("NEEDS_USER_INPUT", "operating speed (rpm) is required")
    try:
        d = design_shaft(spec)
    except ValueError as e:
        raise ToolFailure("UNAVAILABLE", str(e))
    ctx.document = build_shaft_document(d, name, spec)
    a = d["analysis"]
    ctx.document.meta["analysis"] = {k: v for k, v in a.items() if not k.startswith("_")}
    ctx.document.meta["design"] = {"iterations": d["iterations"], "layout": d["layout"], "bearing": d["bearing"]}
    data = {"segments": [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in s.items()} for s in d["segments"]],
            "bearing": d["bearing"], "layout": d["layout"], "iterations": d["iterations"], "fillet_r": d["fillet_r"],
            "material": d["material"], "torque_Nmm": d["torque_Nmm"], "checks": a["checks"], "pass": a["pass"],
            "critical_speeds_rpm": a["critical_speeds_rpm"], "governing_section": a["governing_section"],
            "assumptions": spec["assumptions"], "fits": ctx.document.meta["fits"]}
    return ToolOutput(data, refs=[f"MAT:{d['material']}", "STD:ISO-281", "STD:ISO-286", "STD:DIN-6885", "STD:DIN-471"],
                      summary=f"Shaft {d['layout']['length']:.0f} mm, bearings {d['bearing']['designation']}×2, "
                              f"{'PASS' if a['pass'] else 'FAIL'} after {len(d['iterations'])} iteration(s)")


@tool("workflow", side_effect=True, aliases=("report",))
def design_report(ctx: ToolContext, title: str = "Design Report") -> ToolOutput:
    """Compile an HTML design report from this run's tool results (requirements → model → sim → DFM → drawing → CAM)."""
    doc = _doc(ctx)
    rows = []
    for r in ctx.log:
        if not r.ok or r.tool in ("design_report", "mesh_for_view"):
            continue
        body = json.dumps(r.data, indent=1, default=str)
        if len(body) > 6000:
            body = body[:6000] + "\n… (truncated)"
        rows.append(f"<section><h3>{html.escape(r.call_id)} · {html.escape(r.tool)}</h3><p>{html.escape(r.summary)}</p>"
                    f"<details><summary>data</summary><pre>{html.escape(body)}</pre></details></section>")
    svg = ""
    if doc.meta.get("_drawing_obj"):
        svg = doc.meta["_drawing_obj"].to_svg()
    arts = "".join(f"<li>{html.escape(a.title)} — <code>{html.escape(a.path)}</code></li>" for a in ctx.artifacts)
    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#1d2433}}
section{{border-left:3px solid #2f6fed;padding:.2rem 1rem;margin:1rem 0;background:#f7f9fc}}pre{{font-size:12px;overflow:auto}}
.drawing svg{{width:100%;height:auto;border:1px solid #ccd}}</style></head><body>
<h1>{html.escape(title)} — {html.escape(doc.name)}</h1><p>Material: {html.escape(doc.material)} · generated by Arcloop CAD agent.
Engineering values are preliminary; verify before release.</p>
<h2>Drawing</h2><div class="drawing">{svg}</div><h2>Artifacts</h2><ul>{arts}</ul><h2>Tool trace</h2>{''.join(rows)}</body></html>"""
    p = ctx.out(f"{doc.name}_report.html")
    p.write_text(page, encoding="utf-8")
    return ToolOutput({"path": str(p), "sections": len(rows)}, artifact=("html", str(p), "design report"))
