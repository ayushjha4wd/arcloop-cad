"""OCC operations for sketch features, selection references and import (L3).

Selections are stored as *geometric references*, not topology indices, so they
survive regeneration after upstream edits:
  face ref = {"center": [x,y,z], "normal": [nx,ny,nz]}
  edge ref = {"mid": [x,y,z]}
They are resolved to the nearest matching face/edge on the current solid.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from .sketch import Sketch


def cq_plane(cq, sk: Sketch):
    o, n, x = sk.frame()
    return cq.Plane(origin=tuple(o), xDir=tuple(x), normal=tuple(n))


def sketch_workplane(cq, sk: Sketch):
    """Workplane with every closed loop of the sketch pending (nested loops become holes)."""
    wp = cq.Workplane(cq_plane(cq, sk))
    loops = sk.loops()
    if not loops:
        raise ValueError("sketch has no closed profile")
    P = sk.points
    for lp in loops:
        first = sk.entities[lp[0][0]]
        if first["type"] == "circle":
            c = P[first["c"]]
            wp = wp.moveTo(*c).circle(first["r"])
            continue
        start = None
        for k, rv in lp:
            e = sk.entities[k]
            if e["type"] == "line":
                a, b = (P[e["q"]], P[e["p"]]) if rv else (P[e["p"]], P[e["q"]])
                if start is None:
                    start = a
                    wp = wp.moveTo(*a)
                wp = wp.lineTo(*b)
            else:
                c, s, en = P[e["c"]], P[e["s"]], P[e["e"]]
                a0 = math.atan2(s[1] - c[1], s[0] - c[0])
                a1 = math.atan2(en[1] - c[1], en[0] - c[0])
                if a1 <= a0:
                    a1 += 2 * math.pi
                am = (a0 + a1) / 2
                mid = (c[0] + e["r"] * math.cos(am), c[1] + e["r"] * math.sin(am))
                a, b = (en, s) if rv else (s, en)
                if start is None:
                    start = a
                    wp = wp.moveTo(*a)
                wp = wp.threePointArc(mid, tuple(b))
        wp = wp.close()
    return wp


def sketch_solid_extrude(cq, sk: Sketch, distance: float, symmetric: bool = False):
    wp = sketch_workplane(cq, sk)
    return wp.extrude(distance / 2, both=True) if symmetric else wp.extrude(distance)


def sketch_solid_revolve(cq, sk: Sketch, angle: float, axis: str = "U"):
    wp = sketch_workplane(cq, sk)
    if axis in ("U", "X"):
        a0, a1 = (0, 0, 0), (1, 0, 0)
    elif axis in ("V", "Y"):
        a0, a1 = (0, 0, 0), (0, 1, 0)
    else:
        e = sk.entities[axis]
        a0, a1 = (*sk.points[e["p"]], 0), (*sk.points[e["q"]], 0)
    return wp.revolve(angle, a0, a1)


# --------------------------------------------------------------------------- refs
def face_ref(face) -> dict:
    c = face.Center()
    n = face.normalAt()
    return {"center": [round(c.x, 6), round(c.y, 6), round(c.z, 6)], "normal": [round(n.x, 6), round(n.y, 6), round(n.z, 6)],
            "type": face.geomType(), "area": round(face.Area(), 4)}


def edge_ref(edge) -> dict:
    m = edge.positionAt(0.5)
    return {"mid": [round(m.x, 6), round(m.y, 6), round(m.z, 6)], "type": edge.geomType(), "length": round(edge.Length(), 4)}


def resolve_face(solid, ref: dict):
    best, bd = None, 1e18
    c0, n0 = np.array(ref["center"]), np.array(ref.get("normal", [0, 0, 0]))
    for f in solid.Faces():
        c = f.Center()
        n = f.normalAt()
        d = np.linalg.norm(np.array([c.x, c.y, c.z]) - c0)
        if n0.any():
            d += 50 * (1 - float(np.dot([n.x, n.y, n.z], n0)))
        if d < bd:
            best, bd = f, d
    if best is None:
        raise ValueError("face reference could not be resolved")
    return best


def resolve_edge(solid, ref: dict):
    best, bd = None, 1e18
    m0 = np.array(ref["mid"])
    for e in solid.Edges():
        m = e.positionAt(0.5)
        d = np.linalg.norm(np.array([m.x, m.y, m.z]) - m0)
        if d < bd:
            best, bd = e, d
    return best


def face_frame(face, u: float = 0.0, v: float = 0.0):
    """Plane dict on a planar face; origin at face centre offset by (u, v)."""
    c = face.Center()
    n = face.normalAt()
    nn = np.array([n.x, n.y, n.z])
    x = np.cross([0, 0, 1], nn) if abs(nn[2]) < 0.9 else np.array([1.0, 0, 0])
    x = x / np.linalg.norm(x)
    y = np.cross(nn, x)
    o = np.array([c.x, c.y, c.z]) + u * x + v * y
    return {"origin": o.round(6).tolist(), "normal": nn.round(6).tolist(), "xdir": x.round(6).tolist()}


# --------------------------------------------------------------------------- import
def import_shape(cq, path: str, fmt: str):
    fmt = fmt.lower()
    if fmt in ("step", "stp"):
        return cq.importers.importStep(path)
    if fmt in ("iges", "igs"):
        from OCP.IGESControl import IGESControl_Reader
        r = IGESControl_Reader()
        if r.ReadFile(path) != 1:
            raise ValueError("IGES read failed")
        r.TransferRoots()
        return cq.Workplane(obj=cq.Shape.cast(r.OneShape()))
    if fmt == "brep":
        return cq.Workplane(obj=cq.Shape.importBrep(path))
    if fmt == "stl":
        from OCP.StlAPI import StlAPI_Reader
        from OCP.TopoDS import TopoDS_Shape
        from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing
        sh = TopoDS_Shape()
        StlAPI_Reader().Read(sh, path)
        sew = BRepBuilderAPI_Sewing(1e-3)
        sew.Add(sh)
        sew.Perform()
        shell = cq.Shape.cast(sew.SewedShape())
        try:
            solid = cq.Solid.makeSolid(cq.Shell(shell.wrapped)) if shell.ShapeType() == "Shell" else shell
        except Exception:
            solid = shell
        return cq.Workplane(obj=solid)
    raise ValueError(f"unsupported 3D import format {fmt}")


def dxf_to_sketch(path: str, plane="XY", layer: str | None = None) -> Sketch:
    """DXF LINE/ARC/CIRCLE/LWPOLYLINE(+bulges)/POLYLINE → Sketch entities (coincident endpoints merged)."""
    import ezdxf
    doc = ezdxf.readfile(path)
    sk = Sketch(plane=plane)
    snap = 1e-4
    for e in doc.modelspace():
        if layer and e.dxf.layer != layer:
            continue
        t = e.dxftype()
        if t == "LINE":
            sk.line(_r(e.dxf.start), _r(e.dxf.end))
        elif t == "CIRCLE":
            sk.circle(_r(e.dxf.center), e.dxf.radius)
        elif t == "ARC":
            c, r = e.dxf.center, e.dxf.radius
            a0, a1 = math.radians(e.dxf.start_angle), math.radians(e.dxf.end_angle)
            sk.arc(_r(c), (round(c[0] + r * math.cos(a0), 6), round(c[1] + r * math.sin(a0), 6)),
                   (round(c[0] + r * math.cos(a1), 6), round(c[1] + r * math.sin(a1), 6)))
        elif t in ("LWPOLYLINE", "POLYLINE"):
            pts = list(e.get_points("xyb")) if t == "LWPOLYLINE" else [(v.dxf.location[0], v.dxf.location[1], v.dxf.bulge) for v in e.vertices]
            closed = e.closed if t == "LWPOLYLINE" else e.is_closed
            n = len(pts)
            for i in range(n if closed else n - 1):
                x0, y0, b = pts[i]
                x1, y1, _ = pts[(i + 1) % n]
                if abs(b) < 1e-9:
                    sk.line((round(x0, 6), round(y0, 6)), (round(x1, 6), round(y1, 6)))
                else:
                    th = 4 * math.atan(b)
                    ch = math.dist((x0, y0), (x1, y1))
                    r = ch / (2 * math.sin(abs(th) / 2))
                    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
                    h = math.sqrt(max(r * r - (ch / 2) ** 2, 0))
                    dx, dy = (x1 - x0) / ch, (y1 - y0) / ch
                    sgn = 1 if (b > 0) == (abs(th) < math.pi) else -1
                    c = (mx - sgn * h * dy, my + sgn * h * dx)
                    s, en = ((x0, y0), (x1, y1)) if b > 0 else ((x1, y1), (x0, y0))
                    sk.arc((round(c[0], 6), round(c[1], 6)), (round(s[0], 6), round(s[1], 6)), (round(en[0], 6), round(en[1], 6)))
    return sk


def _r(p):
    return (round(float(p[0]), 6), round(float(p[1]), 6))
