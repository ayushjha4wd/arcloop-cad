"""Assemblies (L3): components (parametric part documents + placement), mates
solved by least squares over each free component's 6 DOF, interference
detection, BOM and STEP export.

Mate geometry is captured in the component's local frame when the mate is
created: a planar face → (point, normal); a cylindrical/conical face → (axis
point, axis direction).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from .document import Document

MATE_TYPES = ("coincident", "concentric", "distance", "parallel", "perpendicular", "angle", "fixed")


@dataclass
class Component:
    id: str
    name: str
    doc: Document
    pose: list[float] = field(default_factory=lambda: [0, 0, 0, 0, 0, 0])   # tx ty tz rx ry rz (deg, XYZ)
    fixed: bool = False
    color: str = "#9fb4cf"

    def matrix(self) -> np.ndarray:
        return pose_matrix(self.pose)


def pose_matrix(p) -> np.ndarray:
    M = np.eye(4)
    M[:3, :3] = Rotation.from_euler("xyz", p[3:6], degrees=True).as_matrix()
    M[:3, 3] = p[:3]
    return M


def geom_of_face(face) -> dict:
    t = face.geomType()
    if t == "PLANE":
        c = face.Center()
        n = face.normalAt()
        return {"kind": "plane", "point": [c.x, c.y, c.z], "dir": [n.x, n.y, n.z]}
    if t in ("CYLINDER", "CONE"):
        ad = face._geomAdaptor()
        ax = (ad.Cylinder() if t == "CYLINDER" else ad.Cone()).Axis()
        p, d = ax.Location(), ax.Direction()
        r = ad.Cylinder().Radius() if t == "CYLINDER" else None
        return {"kind": "axis", "point": [p.X(), p.Y(), p.Z()], "dir": [d.X(), d.Y(), d.Z()], "radius": r}
    c = face.Center()
    n = face.normalAt()
    return {"kind": "plane", "point": [c.x, c.y, c.z], "dir": [n.x, n.y, n.z]}


@dataclass
class Assembly:
    name: str = "Assembly1"
    components: dict[str, Component] = field(default_factory=dict)
    mates: list[dict] = field(default_factory=list)
    _n: int = 0

    def add(self, doc: Document, name: str | None = None, pose=None, fixed: bool | None = None) -> Component:
        self._n += 1
        cid = f"C{self._n}"
        comp = Component(cid, name or doc.name, doc, list(pose or [0, 0, 0, 0, 0, 0]),
                         fixed if fixed is not None else not self.components)
        self.components[cid] = comp
        return comp

    def face_geom(self, cid: str, face_index: int) -> dict:
        faces = self.components[cid].doc.shape().val().Faces()
        if not 0 <= face_index < len(faces):
            raise IndexError(f"{cid} has {len(faces)} faces")
        return geom_of_face(faces[face_index])

    def mate(self, mtype: str, a: tuple[str, int] | None, b: tuple[str, int] | None, value: float | None = None,
             flip: bool = False) -> dict:
        if mtype not in MATE_TYPES:
            raise ValueError(f"mate type must be one of {MATE_TYPES}")
        m = {"id": f"M{len(self.mates) + 1}", "type": mtype, "value": value, "flip": flip}
        if mtype == "fixed":
            m["a"] = {"comp": a[0]}
            self.components[a[0]].fixed = True
        else:
            m["a"] = {"comp": a[0], "face": a[1], "geom": self.face_geom(*a)}
            m["b"] = {"comp": b[0], "face": b[1], "geom": self.face_geom(*b)}
        self.mates.append(m)
        return m

    # ------------------------------------------------------------------ solver
    def _world(self, g: dict, M: np.ndarray):
        p = M[:3, :3] @ np.array(g["point"]) + M[:3, 3]
        d = M[:3, :3] @ np.array(g["dir"])
        return p, d / (np.linalg.norm(d) or 1)

    def solve(self) -> dict:
        free = [c for c in self.components.values() if not c.fixed]
        if not free:
            return {"ok": True, "free_components": 0, "max_residual": 0.0}
        x0 = np.concatenate([np.array(c.pose, float) for c in free])
        idx = {c.id: i for i, c in enumerate(free)}

        def mats(x):
            out = {}
            for c in self.components.values():
                out[c.id] = pose_matrix(x[6 * idx[c.id]: 6 * idx[c.id] + 6]) if c.id in idx else c.matrix()
            return out

        def res(x):
            Ms = mats(x)
            r: list[float] = []
            for m in self.mates:
                if m["type"] == "fixed":
                    continue
                pa, da = self._world(m["a"]["geom"], Ms[m["a"]["comp"]])
                pb, db = self._world(m["b"]["geom"], Ms[m["b"]["comp"]])
                ka, kb = m["a"]["geom"]["kind"], m["b"]["geom"]["kind"]
                t = m["type"]
                sgn = 1.0 if m.get("flip") else -1.0
                if t == "coincident" and ka == kb == "plane":
                    r += list((np.cross(da, db)) * 100)
                    r.append((da @ db - sgn) * 100)                 # opposite normals (face-to-face) unless flipped
                    r.append(float((pb - pa) @ da))
                elif t == "distance" and ka == kb == "plane":
                    r += list(np.cross(da, db) * 100)
                    r.append((da @ db - sgn) * 100)
                    r.append(float((pb - pa) @ da) - float(m["value"] or 0))
                elif t in ("concentric", "coincident") and "axis" in (ka, kb):
                    r += list(np.cross(da, db) * 100)
                    w = pb - pa
                    r += list(w - (w @ da) * da)                    # axes collinear
                elif t == "parallel":
                    r += list(np.cross(da, db) * 100)
                elif t == "perpendicular":
                    r.append(float(da @ db) * 100)
                elif t == "angle":
                    r.append((float(da @ db) - math.cos(math.radians(float(m["value"] or 0)))) * 100)
                else:
                    raise ValueError(f"mate {m['id']}: {t} not valid between {ka} and {kb}")
            r += list(1e-4 * (x - x0))
            return np.array(r)

        sol = least_squares(res, x0, method="trf", xtol=1e-12, ftol=1e-12, gtol=1e-12, max_nfev=5000)
        rr = res(sol.x)[:-len(x0)] if len(res(sol.x)) > len(x0) else np.zeros(1)
        ok = float(np.abs(rr).max() if rr.size else 0) < 1e-4
        for c in free:
            c.pose = [round(float(v), 9) for v in sol.x[6 * idx[c.id]: 6 * idx[c.id] + 6]]
        return {"ok": ok, "max_residual": float(np.abs(rr).max() if rr.size else 0), "free_components": len(free),
                "mates": len(self.mates), "poses": {c.id: c.pose for c in free}}

    # ------------------------------------------------------------------ queries
    def placed_shapes(self):
        import cadquery as cq
        from OCP.gp import gp_Trsf
        out = {}
        for c in self.components.values():
            M = c.matrix()
            tr = gp_Trsf()
            tr.SetValues(*M[0, :4], *M[1, :4], *M[2, :4])
            out[c.id] = c.doc.shape().val().moved(cq.Location(tr))
        return out

    def interference(self) -> list[dict]:
        shapes = self.placed_shapes()
        ids = list(shapes)
        hits = []
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                a, b = shapes[ids[i]], shapes[ids[j]]
                if not _bbox_overlap(a.BoundingBox(), b.BoundingBox()):
                    continue
                try:
                    v = a.intersect(b).Volume()
                except Exception:
                    v = 0.0
                if v > 1e-3:
                    hits.append({"a": ids[i], "b": ids[j], "volume_mm3": round(v, 4)})
        return hits

    def bom(self) -> list[dict]:
        rows: dict[str, dict] = {}
        for c in self.components.values():
            key = c.doc.name
            p = c.doc.properties()
            r = rows.setdefault(key, {"item": len(rows) + 1, "part": key, "material": c.doc.material, "qty": 0,
                                      "mass_kg_each": p["mass_kg"], "part_no": c.doc.meta.get("part_no", key)})
            r["qty"] += 1
        for r in rows.values():
            r["mass_kg_total"] = round(r["qty"] * r["mass_kg_each"], 4)
        return list(rows.values())

    def export_step(self, path: str) -> str:
        import cadquery as cq
        from OCP.gp import gp_Trsf
        asm = cq.Assembly(name=self.name)
        for c in self.components.values():
            M = c.matrix()
            tr = gp_Trsf()
            tr.SetValues(*M[0, :4], *M[1, :4], *M[2, :4])
            asm.add(c.doc.shape(), name=f"{c.id}_{c.name}", loc=cq.Location(tr))
        asm.export(path)
        return path

    def meshes(self, tol: float = 0.1) -> list[dict]:
        out = []
        for c in self.components.values():
            v, f = c.doc.mesh(tol)
            out.append({"id": c.id, "name": c.name, "matrix": c.matrix().T.ravel().round(9).tolist(), "fixed": c.fixed,
                        "vertices": v.round(4).ravel().tolist(), "faces": f.ravel().tolist(), "color": c.color})
        return out

    def to_dict(self) -> dict:
        return {"name": self.name, "components": [{"id": c.id, "name": c.name, "pose": c.pose, "fixed": c.fixed,
                                                    "doc": c.doc.to_dict()} for c in self.components.values()],
                "mates": self.mates}

    @classmethod
    def from_dict(cls, d: dict) -> "Assembly":
        a = cls(name=d["name"])
        for c in d["components"]:
            a.components[c["id"]] = Component(c["id"], c["name"], Document.from_dict(c["doc"]), c["pose"], c["fixed"])
        a._n = len(a.components)
        a.mates = d.get("mates", [])
        return a


def _bbox_overlap(a, b) -> bool:
    return not (a.xmax < b.xmin or b.xmax < a.xmin or a.ymax < b.ymin or b.ymax < a.ymin or a.zmax < b.zmin or b.zmax < a.zmin)
