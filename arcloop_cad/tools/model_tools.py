"""Modeling tools — every feature/edit/export the base CAD application supports."""
from typing import Any, List, Optional  # noqa: F401

from ..kernel.document import Document
from .envelope import ToolContext, ToolFailure, ToolOutput, tool


def _doc(ctx: ToolContext) -> Document:
    if ctx.document is None:
        ctx.document = Document()
    return ctx.document


def _place(params: dict, at, op, rotate) -> dict:
    if at:
        params["at"] = list(at)
    if op and op != "add":
        params["op"] = op
    if rotate:
        params["rotate"] = list(rotate)
    return params


def _added(ctx, f, extra: str = "") -> ToolOutput:
    doc = ctx.document
    try:
        props = doc.properties()
    except Exception as e:  # geometry failed → roll back
        doc.undo()
        raise ToolFailure("INVALID_ARGS", f"feature {f.type} failed to build: {e}")
    return ToolOutput({"feature": f.to_dict(), "properties": props}, refs=[f"FEAT:{f.id}"],
                      summary=f"Added {f.type} {f.id}{extra}; volume {props['volume_mm3']:.0f} mm³")


@tool("model", side_effect=True, aliases=("new", "new_part"), examples=("new part Bracket in AL6061",))
def new_document(ctx: ToolContext, name: str = "Part1", material: str = "AISI_1045", units: str = "mm") -> ToolOutput:
    """Create a new empty part document (clears the current one)."""
    from ..library.materials import resolve
    ctx.document = Document(name=name, material=resolve(material), units=units)
    return ToolOutput({"name": name, "material": ctx.document.material}, summary=f"New part {name}")


@tool("model", side_effect=True, examples=("box 100 60 20",))
def box(ctx: ToolContext, length: float, width: float, height: float, at: Optional[List[float]] = None,
        op: str = "add", rotate: Optional[List[float]] = None) -> ToolOutput:
    """Add a rectangular block (centred in XY on its base). at=[x,y,z] position, op=add|cut|intersect, rotate=[ax,ay,az]°."""
    return _added(ctx, _doc(ctx).add("box", _place(dict(length=length, width=width, height=height), at, op, rotate)))


@tool("model", side_effect=True)
def plate(ctx: ToolContext, length: float, width: float, thickness: float) -> ToolOutput:
    """Add a flat plate."""
    return _added(ctx, _doc(ctx).add("plate", dict(length=length, width=width, thickness=thickness)))


@tool("model", side_effect=True, examples=("cylinder 40 80",))
def cylinder(ctx: ToolContext, diameter: float, height: float, at: Optional[List[float]] = None,
             op: str = "add", rotate: Optional[List[float]] = None) -> ToolOutput:
    """Add a cylinder along +Z. at=[x,y,z] base centre, op=add|cut|intersect, rotate=[ax,ay,az]°."""
    return _added(ctx, _doc(ctx).add("cylinder", _place(dict(diameter=diameter, height=height), at, op, rotate)))


@tool("model", side_effect=True)
def sphere(ctx: ToolContext, diameter: float, at: Optional[List[float]] = None, op: str = "add") -> ToolOutput:
    """Add a sphere (centre at `at`, default origin)."""
    return _added(ctx, _doc(ctx).add("sphere", _place(dict(diameter=diameter), at, op, None)))


@tool("model", side_effect=True, aliases=("sketch_extrude",))
def extrude(ctx: ToolContext, points: List[List[float]], height: float) -> ToolOutput:
    """Sketch a closed XY polygon [[x,y],…] and extrude it along +Z."""
    if len(points) < 3:
        raise ToolFailure("INVALID_ARGS", "need ≥3 points")
    return _added(ctx, _doc(ctx).add("extrude", dict(points=points, height=height)))


@tool("model", side_effect=True)
def revolve(ctx: ToolContext, points: List[List[float]]) -> ToolOutput:
    """Revolve a closed (x, r) profile 360° about the X axis."""
    return _added(ctx, _doc(ctx).add("revolve", dict(points=points)))


@tool("model", side_effect=True, aliases=("stepped_shaft",), examples=("shaft 20x15 40x20 30x15",))
def shaft(ctx: ToolContext, segments: List[dict]) -> ToolOutput:
    """Stepped shaft along +X: segments [{length, diameter}, …] left→right."""
    return _added(ctx, _doc(ctx).add("shaft", dict(segments=segments)))


@tool("model", side_effect=True, examples=("hole 10 0 8 20",))
def hole(ctx: ToolContext, x: float, y: float, diameter: float, depth: float = 10.0, through: bool = False,
         fit: Optional[str] = None, position_tol: float = 0.1) -> ToolOutput:
    """Drill a hole from the top face at (x, y). fit e.g. 'H7' for reamed holes."""
    return _added(ctx, _doc(ctx).add("hole", dict(x=x, y=y, diameter=diameter, depth=depth, through=through,
                                                  fit=fit, position_tol=position_tol)))


@tool("model", side_effect=True, aliases=("bolt_circle", "pcd_holes"))
def hole_pattern(ctx: ToolContext, pcd: float, count: int, diameter: float, depth: float = 10.0,
                 cx: float = 0.0, cy: float = 0.0, through: bool = True) -> ToolOutput:
    """Circular pattern of holes on a pitch-circle diameter."""
    return _added(ctx, _doc(ctx).add("hole_pattern", dict(cx=cx, cy=cy, pcd=pcd, count=count, diameter=diameter,
                                                          depth=depth, through=through)))


@tool("model", side_effect=True)
def pocket(ctx: ToolContext, x: float, y: float, length: float, width: float, depth: float,
           corner_radius: float = 0.0) -> ToolOutput:
    """Rectangular pocket cut from the top face."""
    return _added(ctx, _doc(ctx).add("pocket", dict(x=x, y=y, length=length, width=width, depth=depth,
                                                    corner_radius=corner_radius)))


@tool("model", side_effect=True)
def slot(ctx: ToolContext, x: float, y: float, length: float, width: float, depth: float) -> ToolOutput:
    """Obround slot cut from the top face (along X)."""
    return _added(ctx, _doc(ctx).add("slot", dict(x=x, y=y, length=length, width=width, depth=depth)))


@tool("model", side_effect=True)
def keyway(ctx: ToolContext, x: float, length: float, width: float, depth: float) -> ToolOutput:
    """Keyseat on a shaft starting at axial position x (DIN 6885 sizes via library.key_size)."""
    return _added(ctx, _doc(ctx).add("keyway", dict(x=x, length=length, width=width, depth=depth)))


@tool("model", side_effect=True, aliases=("circlip_groove", "undercut"))
def groove(ctx: ToolContext, x: float, width: float, depth: float) -> ToolOutput:
    """Circumferential groove on a shaft at axial position x."""
    return _added(ctx, _doc(ctx).add("groove", dict(x=x, width=width, depth=depth)))


@tool("model", side_effect=True)
def chamfer(ctx: ToolContext, size: float, edges: Optional[str] = None) -> ToolOutput:
    """Chamfer edges (CadQuery selector string, default: top edges / shaft ends)."""
    p: dict[str, Any] = {"size": size}
    if edges:
        p["edges"] = edges
    return _added(ctx, _doc(ctx).add("chamfer", p))


@tool("model", side_effect=True)
def fillet(ctx: ToolContext, radius: float, edges: Optional[str] = None) -> ToolOutput:
    """Fillet edges (selector string, default vertical edges '|Z')."""
    p: dict[str, Any] = {"radius": radius}
    if edges:
        p["edges"] = edges
    return _added(ctx, _doc(ctx).add("fillet", p))


@tool("model", side_effect=True)
def shell(ctx: ToolContext, thickness: float) -> ToolOutput:
    """Hollow the body leaving the given wall thickness, open at the top face."""
    return _added(ctx, _doc(ctx).add("shell", dict(thickness=thickness)))


@tool("model", side_effect=True)
def mirror(ctx: ToolContext, plane: str = "YZ") -> ToolOutput:
    """Mirror the body about a principal plane (XY, YZ, XZ) and union."""
    return _added(ctx, _doc(ctx).add("mirror", dict(plane=plane)))


@tool("model", side_effect=True, aliases=("edit", "set"), examples=("edit f1 length=120",))
def edit_parameter(ctx: ToolContext, feature: str, params: dict) -> ToolOutput:
    """Change parameters of an existing feature (parametric regeneration)."""
    doc = _doc(ctx)
    try:
        f = doc.edit(feature, **params)
    except KeyError:
        raise ToolFailure("NOT_FOUND", f"no feature {feature}")
    return _added(ctx, f, " (edited)")


@tool("model", side_effect=True, aliases=("delete", "remove"))
def delete_feature(ctx: ToolContext, feature: str) -> ToolOutput:
    """Delete a feature from the history."""
    _doc(ctx).remove(feature)
    return ToolOutput({"deleted": feature}, summary=f"Deleted {feature}")


@tool("model", side_effect=True)
def suppress_feature(ctx: ToolContext, feature: str, on: bool = True) -> ToolOutput:
    """Suppress / unsuppress a feature."""
    _doc(ctx).suppress(feature, on)
    return ToolOutput({"feature": feature, "suppressed": on})


@tool("model", side_effect=True)
def undo(ctx: ToolContext) -> ToolOutput:
    """Undo the last modelling change."""
    return ToolOutput({"undone": _doc(ctx).undo()})


@tool("model", side_effect=True)
def redo(ctx: ToolContext) -> ToolOutput:
    """Redo."""
    return ToolOutput({"redone": _doc(ctx).redo()})


@tool("model", side_effect=True, aliases=("material",))
def set_material(ctx: ToolContext, material: str) -> ToolOutput:
    """Assign material (e.g. 'AISI_4140', '6061', 'SS304')."""
    from ..library.materials import resolve
    _doc(ctx).material = resolve(material)
    return ToolOutput({"material": ctx.document.material}, refs=[f"MAT:{ctx.document.material}"])


@tool("model", aliases=("tree", "features"))
def feature_tree(ctx: ToolContext) -> ToolOutput:
    """List the feature history."""
    doc = _doc(ctx)
    return ToolOutput({"name": doc.name, "material": doc.material, "features": [f.to_dict() for f in doc.features],
                       "meta_keys": list(doc.meta)}, refs=[f"FEAT:{f.id}" for f in doc.features])


@tool("model", aliases=("props", "mass", "measure"))
def mass_properties(ctx: ToolContext) -> ToolOutput:
    """Volume, area, mass, bounding box, centre of mass."""
    p = _doc(ctx).properties()
    return ToolOutput(p, refs=[f"MAT:{ctx.document.material}"],
                      summary=f"mass {p['mass_kg']} kg, volume {p['volume_mm3']:.0f} mm³")


@tool("model", aliases=("export",))
def export_model(ctx: ToolContext, fmt: str = "step", filename: Optional[str] = None) -> ToolOutput:
    """Export the solid: step | stl | brep | json (native)."""
    doc = _doc(ctx)
    fmt = fmt.lower()
    path = ctx.out(filename or f"{doc.name}.{fmt}")
    if fmt == "json":
        doc.save(path)
    else:
        try:
            doc.backend.export(doc.shape(), str(path), fmt)
        except RuntimeError as e:
            raise ToolFailure("UNAVAILABLE", str(e))
    return ToolOutput({"path": str(path), "format": fmt}, artifact=(fmt, str(path), f"{doc.name}.{fmt}"),
                      summary=f"Exported {fmt.upper()}")


@tool("model", side_effect=True, aliases=("open",))
def open_document(ctx: ToolContext, path: str) -> ToolOutput:
    """Open a native .arcloop.json document."""
    ctx.document = Document.load(path)
    return ToolOutput({"name": ctx.document.name, "features": len(ctx.document.features)})


@tool("view")
def mesh_for_view(ctx: ToolContext, tolerance: float = 0.1) -> ToolOutput:
    """Tessellate the model for the 3D viewport (vertices + triangles)."""
    v, f = _doc(ctx).mesh(tolerance)
    return ToolOutput({"vertices": v.round(4).ravel().tolist(), "faces": f.ravel().tolist(),
                       "n_tri": int(len(f))}, summary=f"{len(f)} triangles")


@tool("view", aliases=("faces", "topology"))
def list_faces(ctx: ToolContext) -> ToolOutput:
    """Faces (id, type, centre, normal, area) and edges (id, type, midpoint, length) of the current solid,
    for selecting targets of hole_on_face / fillet_selected / sketch_new(face=…)."""
    t = _topology(ctx)
    return ToolOutput({"faces": [{"id": i, **f} for i, f in enumerate(t["face_refs"])],
                       "edges": [{"id": i, **{k: v for k, v in e.items() if k != "pts"}} for i, e in enumerate(t["edges"])]},
                      summary=f"{len(t['face_refs'])} faces, {len(t['edges'])} edges")


def _topology(ctx):
    doc = _doc(ctx)
    key = ("topo", id(doc._shape))
    if ctx.extras.get("_topo_key") != key or doc._shape is None:
        if not hasattr(doc.backend, "topology"):
            raise ToolFailure("UNAVAILABLE", "face/edge picking needs the OCC kernel (pip install cadquery)")
        ctx.extras["_topo"] = doc.backend.topology(doc.shape())
        ctx.extras["_topo_key"] = ("topo", id(doc._shape))
    return ctx.extras["_topo"]


def _face_ref(ctx, face) -> dict:
    if isinstance(face, dict):
        return face
    t = _topology(ctx)
    try:
        return t["face_refs"][int(face)]
    except (IndexError, ValueError):
        raise ToolFailure("NOT_FOUND", f"no face {face}")


def _edge_refs(ctx, edges) -> list[dict]:
    t = _topology(ctx)
    out = []
    for e in edges:
        if isinstance(e, dict):
            out.append({"mid": e["mid"]})
        else:
            try:
                out.append({"mid": t["edges"][int(e)]["mid"]})
            except (IndexError, ValueError):
                raise ToolFailure("NOT_FOUND", f"no edge {e}")
    return out


@tool("model", side_effect=True, aliases=("hole_face",))
def hole_on_face(ctx: ToolContext, face: Any, diameter: float, depth: float = 10.0, u: float = 0.0, v: float = 0.0,
                 through: bool = False, cbore_d: Optional[float] = None, cbore_depth: float = 0.0,
                 fit: Optional[str] = None) -> ToolOutput:
    """Hole normal to a picked face (face id from list_faces or a face ref), offset (u, v) from the face centre.
    Optional counterbore."""
    ref = _face_ref(ctx, face)
    p = dict(face={"center": ref["center"], "normal": ref["normal"]}, u=u, v=v, diameter=diameter, depth=depth,
             through=through, fit=fit)
    if cbore_d:
        p.update(cbore_d=cbore_d, cbore_depth=cbore_depth)
    return _added(ctx, _doc(ctx).add("hole_on_face", p))


@tool("model", side_effect=True, aliases=("fillet_edges",))
def fillet_selected(ctx: ToolContext, edges: List[Any], radius: float) -> ToolOutput:
    """Fillet only the picked edges (edge ids from list_faces or edge refs)."""
    return _added(ctx, _doc(ctx).add("fillet_edges", dict(edges=_edge_refs(ctx, edges), radius=radius)))


@tool("model", side_effect=True, aliases=("chamfer_edges",))
def chamfer_selected(ctx: ToolContext, edges: List[Any], size: float) -> ToolOutput:
    """Chamfer only the picked edges."""
    return _added(ctx, _doc(ctx).add("chamfer_edges", dict(edges=_edge_refs(ctx, edges), size=size)))


@tool("model", side_effect=True, aliases=("import",))
def import_file(ctx: ToolContext, path: str, format: Optional[str] = None, at: Optional[List[float]] = None,
                op: str = "add") -> ToolOutput:
    """Import STEP/IGES/BREP/STL as a body (add/cut), or DXF as an editable sketch (opens the sketcher)."""
    from pathlib import Path as _P
    fmt = (format or _P(path).suffix.lstrip(".")).lower()
    if not _P(path).exists():
        raise ToolFailure("NOT_FOUND", path)
    if fmt == "dxf":
        from ..kernel.occ_ops import dxf_to_sketch
        sk = dxf_to_sketch(path)
        ctx.extras["sketch"] = sk
        ctx.extras["sketch_edit"] = None
        return ToolOutput({"entities": len(sk.entities), "loops": len(sk.loops()), "area_mm2": round(sk.profile_area(), 3)},
                          summary=f"DXF → sketch with {len(sk.entities)} entities, {len(sk.loops())} closed loops; "
                                  "use sketch_finish to extrude")
    f = _doc(ctx).add("import", _place({"path": str(path), "format": fmt}, at, op, None), name=_P(path).stem)
    return _added(ctx, f, f" ({fmt.upper()})")
