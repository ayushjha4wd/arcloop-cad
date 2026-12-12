"""Assembly tools (session assembly in ctx.extras['assembly'])."""
from typing import List, Optional

from ..kernel.assembly import MATE_TYPES, Assembly
from ..kernel.document import Document
from .envelope import ToolContext, ToolFailure, ToolOutput, tool


def _asm(ctx: ToolContext) -> Assembly:
    a = ctx.extras.get("assembly")
    if a is None:
        a = ctx.extras["assembly"] = Assembly()
    return a


def _comp(a: Assembly, cid: str):
    if cid in a.components:
        return a.components[cid]
    for c in a.components.values():
        if c.name == cid:
            return c
    raise ToolFailure("NOT_FOUND", f"no component {cid}; have {list(a.components)}")


@tool("model", side_effect=True, aliases=("asm_new",))
def assembly_new(ctx: ToolContext, name: str = "Assembly1") -> ToolOutput:
    """Start a new assembly."""
    ctx.extras["assembly"] = Assembly(name=name)
    return ToolOutput({"name": name}, summary=f"Assembly {name}")


@tool("model", side_effect=True, aliases=("asm_add", "insert_part"))
def assembly_add(ctx: ToolContext, source: str = "current", name: Optional[str] = None,
                 at: Optional[List[float]] = None, rotate: Optional[List[float]] = None,
                 fixed: Optional[bool] = None) -> ToolOutput:
    """Insert a component: 'current' (a copy of the open part) or a path to an .arcloop.json / .step file.
    The first component is fixed (grounded) by default."""
    if source == "current":
        if ctx.document is None or not ctx.document.features:
            raise ToolFailure("NEEDS_USER_INPUT", "no open part to insert")
        doc = ctx.document.clone()
    elif source.endswith(".json"):
        doc = Document.load(source)
    else:
        from pathlib import Path
        doc = Document(name=Path(source).stem)
        doc.add("import", {"path": source, "format": Path(source).suffix.lstrip(".").lower()})
    pose = list(at or [0, 0, 0]) + list(rotate or [0, 0, 0])
    c = _asm(ctx).add(doc, name, pose, fixed)
    return ToolOutput({"id": c.id, "name": c.name, "fixed": c.fixed, "faces": len(doc.shape().val().Faces())},
                      refs=[f"COMP:{c.id}"], summary=f"Inserted {c.name} as {c.id}{' (fixed)' if c.fixed else ''}")


@tool("model")
def assembly_faces(ctx: ToolContext, component: str) -> ToolOutput:
    """Faces of a component (index, type, centre, normal/axis) for choosing mate references."""
    from ..kernel.assembly import geom_of_face
    c = _comp(_asm(ctx), component)
    out = []
    for i, f in enumerate(c.doc.shape().val().Faces()):
        g = geom_of_face(f)
        out.append({"face": i, "type": f.geomType(), "kind": g["kind"], "point": [round(v, 3) for v in g["point"]],
                    "dir": [round(v, 4) for v in g["dir"]], "area": round(f.Area(), 2)})
    return ToolOutput(out, summary=f"{len(out)} faces on {c.id}")


@tool("model", side_effect=True, aliases=("mate",), examples=("mate concentric C1 4 C2 0", "mate coincident C1 0 C2 1 flip=true"))
def assembly_mate(ctx: ToolContext, type: str, comp_a: str, face_a: int = 0, comp_b: Optional[str] = None,
                  face_b: int = 0, value: Optional[float] = None, flip: bool = False) -> ToolOutput:
    """Add a mate: coincident (plane-plane face-to-face; flip for same direction), concentric (axis-axis),
    distance (plane offset = value), parallel, perpendicular, angle (deg), fixed. Solves immediately."""
    a = _asm(ctx)
    if type not in MATE_TYPES:
        raise ToolFailure("INVALID_ARGS", f"type must be one of {MATE_TYPES}")
    ca = _comp(a, comp_a).id
    cb = _comp(a, comp_b).id if comp_b else None
    try:
        m = a.mate(type, (ca, face_a), (cb, face_b) if cb else None, value, flip)
    except (IndexError, ValueError) as e:
        raise ToolFailure("INVALID_ARGS", str(e))
    s = a.solve()
    if not s["ok"]:
        a.mates.remove(m)
        a.solve()
        raise ToolFailure("INVALID_ARGS", f"mate {type} conflicts with existing mates (residual {s['max_residual']:.3g}) — removed")
    return ToolOutput({"mate": {k: v for k, v in m.items() if k not in ("a", "b")}, "solve": s}, refs=[f"MATE:{m['id']}"],
                      summary=f"{m['id']} {type} {ca}:{face_a} ↔ {cb}:{face_b} solved")


@tool("model", side_effect=True)
def assembly_move(ctx: ToolContext, component: str, at: List[float], rotate: Optional[List[float]] = None) -> ToolOutput:
    """Set a component's pose (x,y,z mm and rx,ry,rz deg), then re-solve mates."""
    a = _asm(ctx)
    c = _comp(a, component)
    c.pose = list(at) + list(rotate or c.pose[3:])
    return ToolOutput({"id": c.id, "solve": a.solve(), "pose": c.pose})


@tool("model", side_effect=True)
def assembly_delete(ctx: ToolContext, item: str) -> ToolOutput:
    """Remove a component (C#) or a mate (M#)."""
    a = _asm(ctx)
    if item.startswith("M"):
        a.mates = [m for m in a.mates if m["id"] != item]
    else:
        cid = _comp(a, item).id
        a.components.pop(cid)
        a.mates = [m for m in a.mates if m["a"]["comp"] != cid and m.get("b", {}).get("comp") != cid]
    return ToolOutput({"removed": item, "solve": a.solve()})


@tool("simulate", aliases=("interference", "clash"))
def assembly_interference(ctx: ToolContext) -> ToolOutput:
    """Pairwise clash detection between placed components (intersection volume)."""
    hits = _asm(ctx).interference()
    return ToolOutput({"clashes": hits, "count": len(hits)},
                      summary="no interference" if not hits else f"{len(hits)} clash(es): " +
                      ", ".join(f"{h['a']}×{h['b']} {h['volume_mm3']} mm³" for h in hits))


@tool("library", aliases=("bom",))
def assembly_bom(ctx: ToolContext) -> ToolOutput:
    """Bill of materials of the assembly."""
    rows = _asm(ctx).bom()
    return ToolOutput(rows, summary=f"{len(rows)} line(s), total mass {round(sum(r['mass_kg_total'] for r in rows), 4)} kg")


@tool("model")
def assembly_export(ctx: ToolContext, fmt: str = "step") -> ToolOutput:
    """Export the assembly as STEP (with component names and placements) or native JSON."""
    a = _asm(ctx)
    if fmt == "json":
        import json
        p = ctx.out(f"{a.name}.arcloop-asm.json")
        p.write_text(json.dumps(a.to_dict(), indent=1))
    else:
        p = ctx.out(f"{a.name}.step")
        a.export_step(str(p))
    return ToolOutput({"path": str(p)}, artifact=(fmt, str(p), p.name))


@tool("model", side_effect=True)
def assembly_edit_part(ctx: ToolContext, component: str) -> ToolOutput:
    """Open a component's part document for editing in the part editor (changes apply to the component)."""
    c = _comp(_asm(ctx), component)
    ctx.document = c.doc
    return ToolOutput({"id": c.id, "name": c.name}, summary=f"Editing {c.name} ({c.id}) — return with assembly_solve")


@tool("model", side_effect=True)
def assembly_solve(ctx: ToolContext) -> ToolOutput:
    """Re-solve all mates."""
    return ToolOutput(_asm(ctx).solve())
