"""L3 geometry backends (swappable). OCCBackend = cadquery/OpenCascade B-rep.
SDFBackend = numpy signed-distance + marching cubes, used when OCC is missing.
Both implement: build(doc) -> shape, mesh(shape, tol) -> (verts, faces),
properties(shape) -> dict, export(shape, path, fmt)."""
from __future__ import annotations

import math
import os
from functools import lru_cache
from pathlib import Path

import numpy as np


class GeometryBackend:
    name = "base"

    def build(self, doc): ...
    def mesh(self, shape, tol: float = 0.2): ...
    def properties(self, shape) -> dict: ...
    def export(self, shape, path: str, fmt: str) -> str: ...


# ---------------------------------------------------------------------------
class OCCBackend(GeometryBackend):
    name = "occ"

    def __init__(self) -> None:
        import cadquery as cq  # noqa: F401
        self.cq = cq

    def build(self, doc):
        cq = self.cq
        from . import occ_ops
        from .sketch import Sketch
        wp = None
        segs = doc.shaft_segments()
        sketches: dict[str, Sketch] = {}

        def combine(wp, body, p):
            at = p.get("at")
            if at:
                body = body.translate(tuple(at))
            rot = p.get("rotate")                         # [ax, ay, az] degrees
            if rot:
                for i, ang in enumerate(rot):
                    if ang:
                        axis = [(1, 0, 0), (0, 1, 0), (0, 0, 1)][i]
                        body = body.rotate((0, 0, 0), axis, ang)
            op = p.get("op", "add")
            if wp is None:
                if op == "cut":
                    raise ValueError("nothing to cut from yet")
                return body
            return wp.cut(body) if op == "cut" else wp.intersect(body) if op == "intersect" else wp.union(body)

        for f in doc.features:
            if f.suppressed:
                continue
            p, t = f.params, f.type
            if t == "sketch":
                sketches[f.id] = Sketch.from_dict(p["sketch"])
                continue
            if t == "sketch_extrude":
                sk = sketches.get(p["sketch"]) or Sketch.from_dict(doc.get(p["sketch"]).params["sketch"])
                body = occ_ops.sketch_solid_extrude(cq, sk, p["distance"] if p.get("op") != "cut" or p["distance"] > 0 else p["distance"],
                                                    p.get("symmetric", False))
                if p.get("op") == "cut" and not p.get("symmetric") and p.get("flip", True):
                    body = occ_ops.sketch_solid_extrude(cq, sk, -abs(p["distance"]))
                wp = combine(wp, body, {"op": p.get("op", "add")})
                continue
            if t == "sketch_revolve":
                sk = sketches.get(p["sketch"]) or Sketch.from_dict(doc.get(p["sketch"]).params["sketch"])
                body = occ_ops.sketch_solid_revolve(cq, sk, p["angle"], p.get("axis", "U"))
                wp = combine(wp, body, {"op": p.get("op", "add")})
                continue
            if t == "import":
                body = occ_ops.import_shape(cq, p["path"], p["format"])
                wp = combine(wp, body, p)
                continue
            if t == "hole_on_face":
                face = occ_ops.resolve_face(wp.val(), p["face"])
                fr = occ_ops.face_frame(face, p["u"], p["v"])
                pl = cq.Plane(origin=tuple(fr["origin"]), xDir=tuple(fr["xdir"]), normal=tuple(fr["normal"]))
                depth = p["depth"] if not p.get("through") else 1e4
                cut = cq.Workplane(pl).circle(p["diameter"] / 2).extrude(-depth)
                if p.get("cbore_d"):
                    cut = cut.union(cq.Workplane(pl).circle(p["cbore_d"] / 2).extrude(-p["cbore_depth"]))
                wp = wp.cut(cut)
                continue
            if t in ("fillet_edges", "chamfer_edges"):
                solid = wp.val()
                edges = [occ_ops.resolve_edge(solid, r) for r in p["edges"]]
                new = solid.fillet(p["radius"], edges) if t == "fillet_edges" else solid.chamfer(p["size"], None, edges)
                wp = cq.Workplane(obj=new)
                continue
            if t in ("box", "plate", "cylinder", "sphere", "extrude", "revolve") and (p.get("at") or p.get("op") or p.get("rotate")):
                body = {"box": lambda: cq.Workplane("XY").box(p["length"], p["width"], p["height"], centered=(True, True, False)),
                        "plate": lambda: cq.Workplane("XY").box(p["length"], p["width"], p["thickness"], centered=(True, True, False)),
                        "cylinder": lambda: cq.Workplane("XY").circle(p["diameter"] / 2).extrude(p["height"]),
                        "sphere": lambda: cq.Workplane("XY").sphere(p["diameter"] / 2),
                        "extrude": lambda: cq.Workplane("XY").polyline([tuple(q) for q in p["points"]]).close().extrude(p["height"]),
                        "revolve": lambda: cq.Workplane("XY").polyline([tuple(q) for q in p["points"]]).close().revolve(360, (0, 0, 0), (1, 0, 0)),
                        }[t]()
                wp = combine(wp, body, p)
                continue
            if t == "box":
                body = cq.Workplane("XY").box(p["length"], p["width"], p["height"], centered=(True, True, False))
                wp = body if wp is None else wp.union(body)
            elif t == "plate":
                body = cq.Workplane("XY").box(p["length"], p["width"], p["thickness"], centered=(True, True, False))
                wp = body if wp is None else wp.union(body)
            elif t == "cylinder":
                body = cq.Workplane("XY").circle(p["diameter"] / 2).extrude(p["height"])
                wp = body if wp is None else wp.union(body)
            elif t == "sphere":
                body = cq.Workplane("XY").sphere(p["diameter"] / 2)
                wp = body if wp is None else wp.union(body)
            elif t == "extrude":
                body = cq.Workplane("XY").polyline([tuple(q) for q in p["points"]]).close().extrude(p["height"])
                wp = body if wp is None else wp.union(body)
            elif t in ("revolve", "shaft"):
                pts = p["points"] if t == "revolve" else _shaft_profile(p["segments"])
                body = (cq.Workplane("XY").polyline([tuple(q) for q in pts]).close()
                        .revolve(360, (0, 0, 0), (1, 0, 0)))
                wp = body if wp is None else wp.union(body)
            elif t == "hole":
                if segs and wp is not None and p.get("on") == "shaft_end":
                    cut = cq.Workplane("YZ").center(p["y"], p["x"]).circle(p["diameter"] / 2).extrude(p["depth"])
                else:
                    top = _top(wp)
                    depth = p["depth"] if not p.get("through") else top + 1
                    cut = (cq.Workplane("XY").workplane(offset=top - depth).center(p["x"], p["y"])
                           .circle(p["diameter"] / 2).extrude(depth + 0.01))
                wp = wp.cut(cut)
            elif t == "hole_pattern":
                top = _top(wp)
                depth = p["depth"] if not p.get("through") else top + 1
                pts = [(p["cx"] + p["pcd"] / 2 * math.cos(2 * math.pi * i / p["count"]),
                        p["cy"] + p["pcd"] / 2 * math.sin(2 * math.pi * i / p["count"])) for i in range(int(p["count"]))]
                cut = (cq.Workplane("XY").workplane(offset=top - depth).pushPoints(pts)
                       .circle(p["diameter"] / 2).extrude(depth + 0.01))
                wp = wp.cut(cut)
            elif t in ("pocket", "slot"):
                top = _top(wp)
                sk = cq.Workplane("XY").workplane(offset=top - p["depth"]).center(p["x"], p["y"])
                cut = (sk.slot2D(p["length"], p["width"]) if t == "slot"
                       else sk.rect(p["length"], p["width"])).extrude(p["depth"] + 0.01)
                if t == "pocket" and p.get("corner_radius"):
                    try:
                        cut = cut.edges("|Z").fillet(min(p["corner_radius"], p["width"] / 2 - 0.01))
                    except Exception:
                        pass
                wp = wp.cut(cut)
            elif t == "keyway":
                d = _dia_at(segs, p["x"] + p["length"] / 2)
                cut = (cq.Workplane("XY").workplane(offset=d / 2 - p["depth"])
                       .center(p["x"] + p["length"] / 2, 0).slot2D(p["length"], p["width"]).extrude(p["depth"] + 1))
                wp = wp.cut(cut)
            elif t == "groove":
                d = _dia_at(segs, p["x"])
                ring = (cq.Workplane("YZ").workplane(offset=p["x"] - p["width"] / 2)
                        .circle(d / 2 + 1).circle(d / 2 - p["depth"]).extrude(p["width"]))
                wp = wp.cut(ring)
            elif t == "chamfer":
                sel = p.get("edges", ">Z" if not segs else "<X or >X")
                try:
                    wp = wp.edges(_sel(sel, segs)).chamfer(p["size"])
                except Exception:
                    wp = wp.edges(_sel(sel, segs)).chamfer(p["size"] * 0.5)
            elif t == "fillet":
                sel = p.get("edges", "|Z")
                try:
                    wp = wp.edges(_sel(sel, segs)).fillet(p["radius"])
                except Exception:
                    pass   # fillet too large for some edges -> skip, reported by validate
            elif t == "shell":
                wp = wp.faces(">Z").shell(-p["thickness"])
            elif t == "mirror":
                wp = wp.mirror(p["plane"], union=True)
        if wp is None:
            raise ValueError("document has no solid body yet")
        return wp

    def topology(self, shape, tol: float = 0.08) -> dict:
        """Per-face triangles (for picking) + edge polylines with geometric refs."""
        from . import occ_ops
        solid = shape.val()
        verts, tris, fid = [], [], []
        faces = []
        for i, f in enumerate(solid.Faces()):
            v, t = f.tessellate(tol, 0.3)
            base = len(verts)
            verts += [[q.x, q.y, q.z] for q in v]
            tris += [[a + base, b + base, c + base] for a, b, c in t]
            fid += [i] * len(t)
            faces.append(occ_ops.face_ref(f))
        edges = []
        for e in solid.Edges():
            n = 2 if e.geomType() == "LINE" else 24
            pts = [e.positionAt(k / (n - 1)) for k in range(n)]
            edges.append({**occ_ops.edge_ref(e), "pts": [[round(q.x, 4), round(q.y, 4), round(q.z, 4)] for q in pts]})
        return {"vertices": np.array(verts, dtype=np.float32), "faces": np.array(tris, dtype=np.int32),
                "face_id": fid, "face_refs": faces, "edges": edges}

    def mesh(self, shape, tol: float = 0.2):
        v, f = shape.val().tessellate(tol, 0.3)
        verts = np.array([[q.x, q.y, q.z] for q in v], dtype=np.float32)
        return verts, np.array(f, dtype=np.int32)

    def properties(self, shape) -> dict:
        s = shape.val()
        bb = s.BoundingBox()
        c = s.Center()
        return {"volume_mm3": round(s.Volume(), 3), "area_mm2": round(s.Area(), 3),
                "bbox": [round(bb.xlen, 3), round(bb.ylen, 3), round(bb.zlen, 3)],
                "center": [round(c.x, 3), round(c.y, 3), round(c.z, 3)],
                "faces": len(s.Faces()), "edges": len(s.Edges()), "backend": self.name}

    def export(self, shape, path: str, fmt: str) -> str:
        self.cq.exporters.export(shape, path, exportType=fmt.upper())
        return path


def _shaft_profile(segments: list[dict]) -> list[list[float]]:
    pts = [[0.0, 0.0]]
    x = 0.0
    for s in segments:
        r = s["diameter"] / 2
        pts.append([x, r])
        x += s["length"]
        pts.append([x, r])
    pts.append([x, 0.0])
    # profile in XY plane, revolved around X axis
    return pts


def _top(wp) -> float:
    return wp.val().BoundingBox().zmax


def _dia_at(segs, x: float) -> float:
    for s in segs:
        if s["x0"] <= x <= s["x1"]:
            return s["diameter"]
    return segs[-1]["diameter"] if segs else 10.0


def _sel(sel: str, segs) -> str:
    return sel


# ---------------------------------------------------------------------------
class SDFBackend(GeometryBackend):
    """Fallback: CSG via signed distance fields, meshed with marching cubes.
    Good for preview/mass properties; no STEP export."""
    name = "sdf"

    def build(self, doc):
        return doc  # lazily sampled

    def _field(self, doc, P):
        d = None
        segs = doc.shaft_segments()
        for f in doc.features:
            if f.suppressed:
                continue
            p, t = f.params, f.type
            x, y, z = P[..., 0], P[..., 1], P[..., 2]
            if t in ("box", "plate"):
                h = p.get("height", p.get("thickness"))
                q = np.stack([abs(x) - p["length"] / 2, abs(y) - p["width"] / 2, abs(z - h / 2) - h / 2], -1)
                s = np.linalg.norm(np.maximum(q, 0), axis=-1) + np.minimum(q.max(-1), 0)
                d = s if d is None else np.minimum(d, s)
            elif t == "cylinder":
                s = np.maximum(np.hypot(x, y) - p["diameter"] / 2, abs(z - p["height"] / 2) - p["height"] / 2)
                d = s if d is None else np.minimum(d, s)
            elif t == "shaft":
                r = np.hypot(y, z)
                s = np.full(x.shape, 1e9)
                for sg in segs:
                    si = np.maximum(r - sg["diameter"] / 2, np.maximum(sg["x0"] - x, x - sg["x1"]))
                    s = np.minimum(s, si)
                d = s if d is None else np.minimum(d, s)
            elif t == "hole" and d is not None:
                top = self._zmax(doc)
                c = np.maximum(np.hypot(x - p["x"], y - p["y"]) - p["diameter"] / 2, (top - p["depth"]) - z)
                d = np.maximum(d, -c)
            elif t == "keyway" and d is not None:
                dd = _dia_at(segs, p["x"])
                c = np.maximum.reduce([abs(x - p["x"] - p["length"] / 2) - p["length"] / 2,
                                       abs(y) - p["width"] / 2, (dd / 2 - p["depth"]) - z])
                d = np.maximum(d, -c)
            elif t == "groove" and d is not None:
                dd = _dia_at(segs, p["x"])
                c = np.maximum(abs(x - p["x"]) - p["width"] / 2, (dd / 2 - p["depth"]) - np.hypot(y, z))
                d = np.maximum(d, -c)
        return d

    def _zmax(self, doc):
        for f in doc.features:
            if f.type in ("box", "plate", "cylinder"):
                return f.params.get("height", f.params.get("thickness"))
        return 0

    def _bounds(self, doc):
        segs = doc.shaft_segments()
        if segs:
            R = max(s["diameter"] for s in segs) / 2 + 2
            return np.array([-2, -R, -R]), np.array([segs[-1]["x1"] + 2, R, R])
        f = doc.features[0].params
        L = max(f.get("length", 0), f.get("diameter", 0)) / 2 + 2
        W = max(f.get("width", 0), f.get("diameter", 0)) / 2 + 2
        return np.array([-L, -W, -2]), np.array([L, W, self._zmax(doc) + 2])

    def mesh(self, doc, tol: float = 0.2):
        from skimage.measure import marching_cubes
        lo, hi = self._bounds(doc)
        n = 96
        axes = [np.linspace(lo[i], hi[i], n) for i in range(3)]
        P = np.stack(np.meshgrid(*axes, indexing="ij"), -1)
        F = self._field(doc, P)
        sp = [(hi[i] - lo[i]) / (n - 1) for i in range(3)]
        v, f, _, _ = marching_cubes(F, 0.0, spacing=sp)
        return (v + lo).astype(np.float32), f.astype(np.int32)

    def properties(self, doc) -> dict:
        v, f = self.mesh(doc)
        tri = v[f]
        vol = abs(np.einsum("ij,ij->i", tri[:, 0], np.cross(tri[:, 1], tri[:, 2])).sum() / 6)
        area = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1).sum() / 2
        ext = v.max(0) - v.min(0)
        return {"volume_mm3": round(float(vol), 1), "area_mm2": round(float(area), 1),
                "bbox": [round(float(e), 2) for e in ext], "backend": self.name}

    def export(self, doc, path: str, fmt: str) -> str:
        if fmt.lower() != "stl":
            raise RuntimeError("SDF backend exports STL only; install cadquery for STEP")
        write_stl(path, *self.mesh(doc))
        return path


def write_stl(path: str, verts, faces) -> None:
    with open(path, "w") as fh:
        fh.write("solid arcloop\n")
        for a, b, c in faces:
            p0, p1, p2 = verts[a], verts[b], verts[c]
            n = np.cross(p1 - p0, p2 - p0)
            n = n / (np.linalg.norm(n) or 1)
            fh.write(f"facet normal {n[0]:.5f} {n[1]:.5f} {n[2]:.5f}\n outer loop\n")
            for p in (p0, p1, p2):
                fh.write(f"  vertex {p[0]:.5f} {p[1]:.5f} {p[2]:.5f}\n")
            fh.write(" endloop\nendfacet\n")
        fh.write("endsolid arcloop\n")


@lru_cache(maxsize=1)
def get_backend() -> GeometryBackend:
    want = os.environ.get("ARCLOOP_KERNEL", "auto")
    if want in ("auto", "occ"):
        try:
            return OCCBackend()
        except Exception:
            if want == "occ":
                raise
    return SDFBackend()
