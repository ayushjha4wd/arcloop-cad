"""Sketcher tools. One active sketch per session (ctx.extras['sketch']); finishing it
adds a `sketch` feature plus an extrude / revolve / cut feature to the history."""
from typing import Any, List, Optional

from ..kernel.sketch import CONSTRAINTS, Sketch
from .envelope import ToolContext, ToolFailure, ToolOutput, tool
from .model_tools import _added, _doc, _face_ref


def _sk(ctx: ToolContext) -> Sketch:
    sk = ctx.extras.get("sketch")
    if sk is None:
        raise ToolFailure("NEEDS_USER_INPUT", "no active sketch — call sketch_new first")
    return sk


def _state(sk: Sketch, solve: bool = True) -> dict:
    info = sk.solve() if solve else sk.last_solve
    return {"plane": sk.plane, "points": sk.points, "entities": sk.entities, "constraints": sk.constraints,
            "construction": sorted(sk.construction), "loops": len(sk.loops()),
            "area_mm2": round(sk.profile_area(), 4), "solve": info}


def _out(sk: Sketch, summary: str, refs: list[str] | None = None) -> ToolOutput:
    st = _state(sk)
    return ToolOutput(st, refs=refs or [], summary=f"{summary} · {st['solve'].get('status', '')}, {st['loops']} loop(s)")


@tool("model", side_effect=True, aliases=("sketch",), examples=("sketch_new XY", "sketch_new face=5"))
def sketch_new(ctx: ToolContext, plane: str = "XY", face: Optional[Any] = None, offset: float = 0.0) -> ToolOutput:
    """Start a 2D sketch on XY/XZ/YZ (optionally offset) or on a picked planar face."""
    if face is not None:
        from ..kernel.occ_ops import face_frame, resolve_face
        ref = _face_ref(ctx, face)
        solid = _doc(ctx).shape().val()
        pl = face_frame(resolve_face(solid, ref))
    elif offset:
        from ..kernel.sketch import PLANES
        o, n, x = PLANES[plane.upper()]
        pl = {"origin": [o[i] + offset * n[i] for i in range(3)], "normal": n, "xdir": x}
    else:
        pl = plane.upper()
    ctx.extras["sketch"] = Sketch(plane=pl)
    ctx.extras["sketch_edit"] = None
    return ToolOutput({"plane": pl}, summary=f"Sketch started on {pl if isinstance(pl, str) else 'face/offset plane'}")


@tool("model", side_effect=True)
def sketch_line(ctx: ToolContext, x1: float, y1: float, x2: float, y2: float, construction: bool = False) -> ToolOutput:
    """Line in the active sketch (endpoints snap to existing points)."""
    sk = _sk(ctx)
    k = sk.line((x1, y1), (x2, y2), construction)
    return _out(sk, f"line {k}", [f"SK:{k}"])


@tool("model", side_effect=True)
def sketch_polyline(ctx: ToolContext, points: List[List[float]], closed: bool = True) -> ToolOutput:
    """Connected lines through [[x,y],…] in the active sketch."""
    sk = _sk(ctx)
    ks = sk.polyline([tuple(p) for p in points], closed)
    return _out(sk, f"{len(ks)} lines")


@tool("model", side_effect=True)
def sketch_rect(ctx: ToolContext, x0: float, y0: float, x1: float, y1: float, centered: bool = False) -> ToolOutput:
    """Rectangle (with horizontal/vertical constraints). centered → (x0,y0) is the centre and (x1,y1) the size."""
    sk = _sk(ctx)
    if centered:
        x0, y0, x1, y1 = x0 - x1 / 2, y0 - y1 / 2, x0 + x1 / 2, y0 + y1 / 2
    ks = sk.rect(x0, y0, x1, y1)
    return _out(sk, f"rectangle {ks}")


@tool("model", side_effect=True)
def sketch_circle(ctx: ToolContext, cx: float, cy: float, r: float, construction: bool = False) -> ToolOutput:
    """Circle in the active sketch."""
    sk = _sk(ctx)
    k = sk.circle((cx, cy), r)
    if construction:
        sk.construction.add(k)
    return _out(sk, f"circle {k}", [f"SK:{k}"])


@tool("model", side_effect=True)
def sketch_arc(ctx: ToolContext, cx: float, cy: float, sx: float, sy: float, ex: float, ey: float) -> ToolOutput:
    """CCW arc about (cx,cy) from start (sx,sy) to end (ex,ey)."""
    sk = _sk(ctx)
    k = sk.arc((cx, cy), (sx, sy), (ex, ey))
    return _out(sk, f"arc {k}", [f"SK:{k}"])


@tool("model", side_effect=True)
def sketch_slot(ctx: ToolContext, x0: float, y0: float, x1: float, y1: float, width: float) -> ToolOutput:
    """Obround slot between two centre points (horizontal or vertical)."""
    import math
    sk = _sk(ctx)
    r = width / 2
    L = math.dist((x0, y0), (x1, y1))
    ux, uy = (x1 - x0) / L, (y1 - y0) / L
    nx, ny = -uy * r, ux * r
    a, b = (x0 + nx, y0 + ny), (x1 + nx, y1 + ny)
    c, d = (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)
    sk.line(d, c)
    sk.arc((x1, y1), c, b)
    sk.line(b, a)
    sk.arc((x0, y0), a, d)
    return _out(sk, "slot")


@tool("model", side_effect=True, aliases=("constrain",), examples=("constrain length l1 value=60",))
def sketch_constrain(ctx: ToolContext, type: str, refs: List[str], value: Optional[Any] = None) -> ToolOutput:
    """Add a constraint: coincident, horizontal, vertical, parallel, perpendicular, tangent, equal, distance, length,
    radius, diameter, angle, fix, point_on_line, point_on_circle, concentric, midpoint, hdistance, vdistance, symmetric."""
    sk = _sk(ctx)
    try:
        c = sk.constrain(type, refs, value)
    except (ValueError, KeyError) as e:
        raise ToolFailure("INVALID_ARGS", str(e))
    out = _out(sk, f"{type} {refs}" + (f" = {value}" if value is not None else ""))
    if not out.data["solve"]["ok"]:
        sk.constraints.remove(c)
        sk.solve()
        raise ToolFailure("INVALID_ARGS", f"constraint {type} {refs} conflicts with existing constraints — not applied")
    return out


@tool("model", side_effect=True)
def sketch_set_dimension(ctx: ToolContext, constraint_id: str, value: float) -> ToolOutput:
    """Change the value of a dimensional constraint (dimension-driven sketch)."""
    sk = _sk(ctx)
    for c in sk.constraints:
        if c.get("id") == constraint_id:
            old = c["value"]
            c["value"] = value
            out = _out(sk, f"{constraint_id}: {old} → {value}")
            if not out.data["solve"]["ok"]:
                c["value"] = old
                sk.solve()
                raise ToolFailure("INVALID_ARGS", "dimension cannot be satisfied")
            return out
    raise ToolFailure("NOT_FOUND", constraint_id)


@tool("model", side_effect=True)
def sketch_delete(ctx: ToolContext, element: str) -> ToolOutput:
    """Delete a sketch point/entity/constraint (and constraints that reference it)."""
    sk = _sk(ctx)
    sk.delete(element)
    return _out(sk, f"deleted {element}")


@tool("model", side_effect=True)
def sketch_move_point(ctx: ToolContext, point: str, x: float, y: float) -> ToolOutput:
    """Drag a sketch point; the solver keeps all constraints satisfied."""
    sk = _sk(ctx)
    if point not in sk.points:
        raise ToolFailure("NOT_FOUND", point)
    old = list(sk.points[point])
    sk.points[point] = [x, y]
    info = sk.solve()
    if not info["ok"]:
        sk.points[point] = old
        sk.solve()
    return _out(sk, f"moved {point}")


@tool("model")
def sketch_state(ctx: ToolContext) -> ToolOutput:
    """Full state of the active sketch: points, entities, constraints, DOF, loops, area."""
    return _out(_sk(ctx), "sketch")


@tool("model", side_effect=True, aliases=("finish_sketch",),
      examples=("sketch_finish extrude 20", "sketch_finish cut 5", "sketch_finish revolve angle=360 axis=V"))
def sketch_finish(ctx: ToolContext, operation: str = "extrude", distance: float = 10.0, angle: float = 360.0,
                  axis: str = "U", symmetric: bool = False) -> ToolOutput:
    """Close the active sketch and apply extrude | cut | revolve | revolve_cut | none."""
    sk = _sk(ctx)
    info = sk.solve()
    if not info["ok"]:
        raise ToolFailure("INVALID_ARGS", "sketch constraints are not satisfied")
    if operation != "none" and not sk.loops():
        raise ToolFailure("INVALID_ARGS", "sketch has no closed profile")
    doc = _doc(ctx)
    editing = ctx.extras.get("sketch_edit")
    if editing:
        doc.edit(editing, sketch=sk.to_dict())
        ctx.extras["sketch"] = None
        ctx.extras["sketch_edit"] = None
        return _added(ctx, doc.get(editing), " (sketch updated)")
    sf = doc.add("sketch", {"sketch": sk.to_dict()}, name=f"Sketch{len([f for f in doc.features if f.type == 'sketch']) + 1}")
    ctx.extras["sketch"] = None
    if operation == "none":
        return ToolOutput({"feature": sf.to_dict()}, refs=[f"FEAT:{sf.id}"], summary=f"Sketch saved as {sf.id}")
    if operation in ("extrude", "cut"):
        f = doc.add("sketch_extrude", {"sketch": sf.id, "distance": distance, "symmetric": symmetric,
                                       "op": "cut" if operation == "cut" else "add"})
    elif operation in ("revolve", "revolve_cut"):
        f = doc.add("sketch_revolve", {"sketch": sf.id, "angle": angle, "axis": axis,
                                       "op": "cut" if operation == "revolve_cut" else "add"})
    else:
        raise ToolFailure("INVALID_ARGS", "operation: extrude | cut | revolve | revolve_cut | none")
    return _added(ctx, f)


@tool("model", side_effect=True)
def sketch_edit(ctx: ToolContext, feature: str) -> ToolOutput:
    """Re-open an existing sketch feature for editing; sketch_finish writes it back and the model regenerates."""
    doc = _doc(ctx)
    try:
        f = doc.get(feature)
    except KeyError:
        raise ToolFailure("NOT_FOUND", feature)
    if f.type != "sketch":
        raise ToolFailure("INVALID_ARGS", f"{feature} is a {f.type}, not a sketch")
    ctx.extras["sketch"] = Sketch.from_dict(f.params["sketch"])
    ctx.extras["sketch_edit"] = f.id
    return _out(ctx.extras["sketch"], f"editing {f.id}")


@tool("model")
def sketch_constraint_types(ctx: ToolContext) -> ToolOutput:
    """List supported sketch constraints and their reference signatures."""
    return ToolOutput(CONSTRAINTS)


@tool("model", side_effect=True)
def sketch_cancel(ctx: ToolContext) -> ToolOutput:
    """Discard the active sketch without changing the model."""
    had = ctx.extras.pop("sketch", None) is not None
    ctx.extras.pop("sketch_edit", None)
    return ToolOutput({"discarded": had}, summary="sketch discarded" if had else "no active sketch")
