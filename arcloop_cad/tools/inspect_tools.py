"""Measure, section views and drawing-editor tools."""
import math
from typing import Any, List, Optional

import numpy as np

from .envelope import ToolContext, ToolFailure, ToolOutput, tool
from .model_tools import _doc, _topology


def _entity(ctx, ref):
    """ref: {'face': i} | {'edge': i} | {'point': [x,y,z]} | 'f3' / 'e7' shorthand."""
    solid = _doc(ctx).shape().val()
    if isinstance(ref, str):
        ref = {"face": int(ref[1:])} if ref[0] == "f" else {"edge": int(ref[1:])} if ref[0] == "e" else ref
    if "face" in ref:
        return "face", solid.Faces()[int(ref["face"])]
    if "edge" in ref:
        return "edge", solid.Edges()[int(ref["edge"])]
    if "point" in ref:
        import cadquery as cq
        return "point", cq.Vertex.makeVertex(*ref["point"])
    raise ToolFailure("INVALID_ARGS", "ref must be {'face':i} | {'edge':i} | {'point':[x,y,z]} | 'f3' | 'e7'")


@tool("view", aliases=("measure", "dist"), examples=("measure f3 f7", "measure e2"))
def measure(ctx: ToolContext, a: Any, b: Optional[Any] = None) -> ToolOutput:
    """Measure one entity (face area/type/radius, edge length/radius) or between two (min distance,
    angle between planar faces or edges, centre-to-centre)."""
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    ka, ea = _entity(ctx, a)
    out: dict = {}

    def info(k, e):
        d: dict = {"kind": k}
        if k == "face":
            d.update(type=e.geomType(), area_mm2=round(e.Area(), 4))
            if e.geomType() == "CYLINDER":
                d["radius_mm"] = round(e._geomAdaptor().Cylinder().Radius(), 4)
                d["diameter_mm"] = round(2 * d["radius_mm"], 4)
            n = e.normalAt()
            d["normal"] = [round(n.x, 5), round(n.y, 5), round(n.z, 5)]
        elif k == "edge":
            d.update(type=e.geomType(), length_mm=round(e.Length(), 4))
            if e.geomType() == "CIRCLE":
                d["radius_mm"] = round(e.radius(), 4)
        c = e.Center()
        d["center"] = [round(c.x, 4), round(c.y, 4), round(c.z, 4)]
        return d

    out["a"] = info(ka, ea)
    if b is not None:
        kb, eb = _entity(ctx, b)
        out["b"] = info(kb, eb)
        ex = BRepExtrema_DistShapeShape(ea.wrapped, eb.wrapped)
        ex.Perform()
        out["min_distance_mm"] = round(ex.Value(), 5)
        out["center_distance_mm"] = round(math.dist(out["a"]["center"], out["b"]["center"]), 5)
        if ka == kb == "face" and ea.geomType() == eb.geomType() == "PLANE":
            na, nb = np.array(out["a"]["normal"]), np.array(out["b"]["normal"])
            out["angle_deg"] = round(math.degrees(math.acos(max(-1, min(1, abs(float(na @ nb)))))), 4)
            if out["angle_deg"] < 1e-3:
                out["plane_gap_mm"] = round(abs(float((np.array(out["b"]["center"]) - np.array(out["a"]["center"])) @ na)), 5)
        if ka == kb == "edge" and ea.geomType() == eb.geomType() == "LINE":
            da = np.array(ea.endPoint().toTuple()) - np.array(ea.startPoint().toTuple())
            db = np.array(eb.endPoint().toTuple()) - np.array(eb.startPoint().toTuple())
            out["angle_deg"] = round(math.degrees(math.acos(abs(da @ db) / (np.linalg.norm(da) * np.linalg.norm(db)))), 4)
    s = ", ".join(f"{k}={v}" for k, v in out.items() if not isinstance(v, dict))
    return ToolOutput(out, summary=s or ", ".join(f"{k}={v}" for k, v in out["a"].items() if k not in ("center", "normal")))


@tool("draft", side_effect=True, aliases=("section",), examples=("section YZ offset=45",))
def section_view(ctx: ToolContext, plane: str = "XZ", offset: float = 0.0, label: str = "A") -> ToolOutput:
    """Cut the solid with a principal plane (XY z=offset, XZ y=offset, YZ x=offset), return the section
    region(s) and add a hatched SECTION view to the drawing (creates the drawing if needed)."""
    import cadquery as cq
    from ..drafting.drawing import View
    doc = _doc(ctx)
    solid = doc.shape().val()
    bb = solid.BoundingBox()
    big = 4 * max(bb.xlen, bb.ylen, bb.zlen) + 10
    plane = plane.upper()
    ax = {"YZ": 0, "XZ": 1, "XY": 2}[plane]
    uv = {"YZ": (1, 2), "XZ": (0, 2), "XY": (0, 1)}[plane]
    c = [0.0, 0.0, 0.0]
    c[ax] = offset - big                                           # half-space on the negative side of the plane
    half = cq.Solid.makeBox(big, big, big, cq.Vector(*[c[i] if i == ax else -big / 2 for i in range(3)]))
    piece = solid.intersect(half)
    regions = []
    area = 0.0
    for f in piece.Faces():
        cen = f.Center()
        if f.geomType() != "PLANE" or abs(cen.toTuple()[ax] - offset) > 1e-6:
            continue
        loops = []
        for w in [f.outerWire()] + f.innerWires():
            pts = [w.positionAt(t / 160) for t in range(160)]
            loops.append([(round(p.toTuple()[uv[0]], 4), round(p.toTuple()[uv[1]], 4)) for p in pts])
        regions.append(loops)
        area += f.Area()
    if not regions:
        raise ToolFailure("INVALID_ARGS", f"plane {plane}={offset} does not cut the part")
    dw = doc.meta.get("_drawing_obj")
    if dw is None:
        from .output_tools import make_drawing
        make_drawing(ctx)
        dw = doc.meta["_drawing_obj"]
    us = [p[0] for r in regions for lp in r for p in lp]
    vs = [p[1] for r in regions for lp in r for p in lp]
    scale = next(iter(dw.views.values())).scale
    spot = None
    while spot is None and scale > 0.05:
        w, h = (max(us) - min(us)) * scale, (max(vs) - min(vs)) * scale
        spot = dw.free_spot(w + 20, h + 26)
        if spot is None:
            scale *= 0.75
    if spot is None:
        raise ToolFailure("LIMIT", "no free space on the sheet — use a larger sheet (make_drawing sheet=A2)")
    ox = spot[0] + 10 - min(us) * scale
    oy = spot[1] + 6 + max(vs) * scale
    v = View(f"section_{label}", (ox, oy), scale, label=f"SECTION {label}-{label}")
    v.hatch = regions
    dw.views[v.name] = v
    from .output_tools import _save_dw
    pth = _save_dw(ctx, dw)
    return ToolOutput({"plane": plane, "offset": offset, "regions": len(regions), "area_mm2": round(area, 4),
                       "bounds": [min(us), min(vs), max(us), max(vs)], "view": v.name},
                      artifact=("svg", str(pth), "drawing (section added)"),
                      summary=f"SECTION {label}-{label} at {plane}={offset}: {len(regions)} region(s), area {area:.2f} mm²")


@tool("draft", side_effect=True, aliases=("move_annotation",))
def drawing_move(ctx: ToolContext, annotation: str, dx: float, dy: float) -> ToolOutput:
    """Drag a drawing annotation (DIM#, GDT#, DAT#, RA#) by (dx, dy) sheet-mm."""
    from .output_tools import _dw, _save_dw
    dw = _dw(ctx)
    try:
        r = dw.move(annotation, dx, dy)
    except KeyError:
        raise ToolFailure("NOT_FOUND", annotation)
    p = _save_dw(ctx, dw)
    return ToolOutput(r, artifact=("svg", str(p), "drawing (edited)"))


@tool("draft", side_effect=True, aliases=("edit_annotation",))
def drawing_edit(ctx: ToolContext, annotation: str, text: Optional[str] = None, tol: Optional[str] = None,
                 tolerance: Optional[float] = None, datums: Optional[List[str]] = None, ra: Optional[float] = None,
                 letter: Optional[str] = None) -> ToolOutput:
    """Edit an annotation: dimension text/tol, GD&T tolerance/datums, Ra value, datum letter, note text (NOTE#)."""
    from .output_tools import _dw, _save_dw
    dw = _dw(ctx)
    kw = {k: v for k, v in dict(text=text, tol=tol, tolerance=tolerance, datums=datums, ra=ra, letter=letter).items()
          if v is not None}
    if letter and letter.upper() in ("I", "O", "Q"):
        raise ToolFailure("INVALID_ARGS", "ASME Y14.5 §6.3.2: datum letters I, O, Q are not permitted")
    try:
        r = dw.edit(annotation, **kw)
    except (KeyError, IndexError):
        raise ToolFailure("NOT_FOUND", annotation)
    p = _save_dw(ctx, dw)
    return ToolOutput(r, artifact=("svg", str(p), "drawing (edited)"))


@tool("draft", side_effect=True, aliases=("delete_annotation",))
def drawing_delete(ctx: ToolContext, annotation: str) -> ToolOutput:
    """Delete a drawing annotation or note."""
    from .output_tools import _dw, _save_dw
    dw = _dw(ctx)
    try:
        dw.delete(annotation)
    except (KeyError, IndexError):
        raise ToolFailure("NOT_FOUND", annotation)
    p = _save_dw(ctx, dw)
    return ToolOutput({"deleted": annotation}, artifact=("svg", str(p), "drawing (edited)"))
