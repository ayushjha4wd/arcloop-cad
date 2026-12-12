"""Constraint-based 2D sketcher (L3).

A Sketch holds points and entities (line, arc, circle) on a plane and a list
of geometric/dimensional constraints. `solve()` runs a damped least-squares
solve (scipy) over all free point coordinates and radii, reports DOF and
conflicts, and `loops()` extracts closed profiles for extrude/revolve/cut.

Plane: {"origin": [x,y,z], "normal": [nx,ny,nz], "xdir": [x,y,z]} or the names
XY / XZ / YZ. Sketch coordinates are (u, v) on that plane.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.optimize import least_squares

PLANES = {"XY": ([0, 0, 0], [0, 0, 1], [1, 0, 0]), "XZ": ([0, 0, 0], [0, -1, 0], [1, 0, 0]),
          "YZ": ([0, 0, 0], [1, 0, 0], [0, 1, 0])}

CONSTRAINTS = {
    "coincident": "points [p, q]", "horizontal": "line [l]", "vertical": "line [l]",
    "parallel": "lines [l1, l2]", "perpendicular": "lines [l1, l2]", "tangent": "line+arc/circle or arc+arc [a, b]",
    "equal": "lines or circles [a, b]", "distance": "points [p, q] value", "length": "line [l] value",
    "radius": "arc/circle [c] value", "diameter": "arc/circle [c] value", "angle": "lines [l1, l2] value(deg)",
    "fix": "point [p] (optionally value=[u,v])", "point_on_line": "[p, l]", "point_on_circle": "[p, c]",
    "concentric": "circles/arcs [a, b]", "midpoint": "[p, l]", "hdistance": "[p, q] value", "vdistance": "[p, q] value",
    "symmetric": "[p, q, l]",
}


@dataclass
class Sketch:
    plane: Any = "XY"
    points: dict[str, list[float]] = field(default_factory=dict)          # id -> [u, v]
    entities: dict[str, dict] = field(default_factory=dict)              # id -> {type, ...}
    constraints: list[dict] = field(default_factory=list)                # {type, refs, value}
    construction: set[str] = field(default_factory=set)
    _n: int = 0
    last_solve: dict = field(default_factory=dict)

    # ---------------------------------------------------------------- building
    def _id(self, p: str) -> str:
        self._n += 1
        return f"{p}{self._n}"

    def point(self, u: float, v: float, snap: float = 1e-6) -> str:
        for k, (a, b) in self.points.items():
            if abs(a - u) <= snap and abs(b - v) <= snap:
                return k
        k = self._id("p")
        self.points[k] = [float(u), float(v)]
        return k

    def line(self, a, b, construction: bool = False) -> str:
        p, q = self.point(*a), self.point(*b)
        k = self._id("l")
        self.entities[k] = {"type": "line", "p": p, "q": q}
        if construction:
            self.construction.add(k)
        return k

    def circle(self, c, r: float) -> str:
        k = self._id("c")
        self.entities[k] = {"type": "circle", "c": self.point(*c), "r": float(r)}
        return k

    def arc(self, c, start, end) -> str:
        """Counter-clockwise arc from start to end about centre c (radius from start)."""
        cp, sp, ep = self.point(*c), self.point(*start), self.point(*end)
        k = self._id("a")
        r = math.dist(c, start)
        self.entities[k] = {"type": "arc", "c": cp, "s": sp, "e": ep, "r": r}
        self.constraints.append({"type": "point_on_circle", "refs": [ep, k], "auto": True})
        return k

    def polyline(self, pts: list, closed: bool = True) -> list[str]:
        ids = [self.line(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
        if closed:
            ids.append(self.line(pts[-1], pts[0]))
        return ids

    def rect(self, x0, y0, x1, y1) -> list[str]:
        ls = self.polyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
        self.constrain("horizontal", [ls[0]]); self.constrain("horizontal", [ls[2]])
        self.constrain("vertical", [ls[1]]); self.constrain("vertical", [ls[3]])
        return ls

    def constrain(self, ctype: str, refs: list[str], value: Any = None) -> dict:
        if ctype not in CONSTRAINTS:
            raise ValueError(f"unknown constraint {ctype}; known: {sorted(CONSTRAINTS)}")
        for r in refs:
            if r not in self.points and r not in self.entities:
                raise KeyError(f"unknown sketch element {r}")
        if ctype == "fix" and value is None:
            value = list(self.points[refs[0]])
        c = {"type": ctype, "refs": list(refs), "value": value, "id": self._id("k")}
        self.constraints.append(c)
        return c

    def delete(self, eid: str) -> None:
        self.entities.pop(eid, None)
        self.points.pop(eid, None)
        self.constraints = [c for c in self.constraints if eid not in c["refs"] and c.get("id") != eid]

    # ---------------------------------------------------------------- solver
    def _vars(self):
        keys: list[tuple[str, str]] = []
        for k in self.points:
            keys += [(k, "u"), (k, "v")]
        for k, e in self.entities.items():
            if e["type"] in ("circle", "arc"):
                keys.append((k, "r"))
        return keys

    def _residuals(self, x, keys):
        P: dict[str, np.ndarray] = {}
        R: dict[str, float] = {}
        for i, (k, a) in enumerate(keys):
            if a == "r":
                R[k] = x[i]
            else:
                P.setdefault(k, np.zeros(2))[0 if a == "u" else 1] = x[i]
        E = self.entities

        def vec(l):
            e = E[l]
            return P[e["q"]] - P[e["p"]]

        def ctr(c):
            return P[E[c]["c"]]

        res: list[float] = []
        for k, e in E.items():                          # implicit: arc start on its radius
            if e["type"] == "arc":
                res.append(np.linalg.norm(P[e["s"]] - P[e["c"]]) - R[k])
        for c in self.constraints:
            t, r, v = c["type"], c["refs"], c.get("value")
            if t == "coincident":
                res += list(P[r[0]] - P[r[1]])
            elif t == "horizontal":
                res.append(vec(r[0])[1])
            elif t == "vertical":
                res.append(vec(r[0])[0])
            elif t in ("parallel", "perpendicular", "angle"):
                a, b = vec(r[0]), vec(r[1])
                na, nb = np.linalg.norm(a) or 1, np.linalg.norm(b) or 1
                cr = (a[0] * b[1] - a[1] * b[0]) / (na * nb)
                dt = (a @ b) / (na * nb)
                if t == "parallel":
                    res.append(cr)
                elif t == "perpendicular":
                    res.append(dt)
                else:
                    th = math.radians(float(v))
                    res.append(cr * math.cos(th) - dt * math.sin(th))   # sin(φ-θ)=0
            elif t == "length":
                res.append(np.linalg.norm(vec(r[0])) - float(v))
            elif t == "distance":
                res.append(np.linalg.norm(P[r[0]] - P[r[1]]) - float(v))
            elif t == "hdistance":
                res.append(abs(P[r[1]][0] - P[r[0]][0]) - float(v))
            elif t == "vdistance":
                res.append(abs(P[r[1]][1] - P[r[0]][1]) - float(v))
            elif t == "radius":
                res.append(R[r[0]] - float(v))
            elif t == "diameter":
                res.append(2 * R[r[0]] - float(v))
            elif t == "equal":
                if E[r[0]]["type"] == "line":
                    res.append(np.linalg.norm(vec(r[0])) - np.linalg.norm(vec(r[1])))
                else:
                    res.append(R[r[0]] - R[r[1]])
            elif t == "fix":
                res += list((P[r[0]] - np.array(v)) * 10)
            elif t == "point_on_line":
                e = E[r[1]]
                a, b = P[e["p"]], P[e["q"]]
                d = b - a
                res.append((d[0] * (P[r[0]] - a)[1] - d[1] * (P[r[0]] - a)[0]) / (np.linalg.norm(d) or 1))
            elif t == "point_on_circle":
                res.append(np.linalg.norm(P[r[0]] - ctr(r[1])) - R[r[1]])
            elif t == "concentric":
                res += list(ctr(r[0]) - ctr(r[1]))
            elif t == "midpoint":
                e = E[r[1]]
                res += list(P[r[0]] - (P[e["p"]] + P[e["q"]]) / 2)
            elif t == "symmetric":
                e = E[r[2]]
                a, b = P[e["p"]], P[e["q"]]
                d = (b - a) / (np.linalg.norm(b - a) or 1)
                m = (P[r[0]] + P[r[1]]) / 2
                res.append(d[0] * (m - a)[1] - d[1] * (m - a)[0])          # midpoint on axis
                res.append((P[r[1]] - P[r[0]]) @ d)                         # segment ⟂ axis
            elif t == "tangent":
                ta, tb = E[r[0]]["type"], E[r[1]]["type"]
                if ta == "line" or tb == "line":
                    l, cc = (r[0], r[1]) if ta == "line" else (r[1], r[0])
                    e = E[l]
                    a, b = P[e["p"]], P[e["q"]]
                    d = b - a
                    dist = (d[0] * (ctr(cc) - a)[1] - d[1] * (ctr(cc) - a)[0]) / (np.linalg.norm(d) or 1)
                    res.append(abs(dist) - R[cc])
                else:
                    dc = np.linalg.norm(ctr(r[0]) - ctr(r[1]))
                    res.append(min(abs(dc - (R[r[0]] + R[r[1]])), abs(dc - abs(R[r[0]] - R[r[1]]))))
        return np.array(res if res else [0.0])

    def solve(self, tol: float = 1e-9) -> dict:
        keys = self._vars()
        if not keys:
            return {"ok": True, "dof": 0}
        x0 = np.array([self.points[k][0 if a == "u" else 1] if a != "r" else self.entities[k]["r"] for k, a in keys], float)
        # weak regulariser keeps under-constrained sketches close to what the user drew
        f = lambda x: np.concatenate([self._residuals(x, keys), 1e-4 * (x - x0)])
        sol = least_squares(f, x0, method="lm" if len(f(x0)) >= len(x0) else "trf", xtol=tol, ftol=tol, gtol=tol,
                            max_nfev=4000)
        try:   # polish without the regulariser so dimensions are hit exactly
            sol2 = least_squares(lambda x: self._residuals(x, keys), sol.x, method="trf", xtol=1e-14, ftol=1e-14,
                                 gtol=1e-14, max_nfev=2000)
            if np.abs(sol2.fun).max() <= np.abs(self._residuals(sol.x, keys)).max():
                sol = sol2
        except Exception:
            pass
        r = self._residuals(sol.x, keys)
        J = _jac(lambda x: self._residuals(x, keys), sol.x)
        rank = int(np.linalg.matrix_rank(J, tol=1e-7)) if J.size else 0
        dof = len(keys) - rank
        ok = float(np.abs(r).max()) < 1e-6
        if ok:
            for i, (k, a) in enumerate(keys):
                if a == "r":
                    self.entities[k]["r"] = float(sol.x[i])
                else:
                    self.points[k][0 if a == "u" else 1] = float(sol.x[i])
        n_eq = len(r)
        self.last_solve = {"ok": ok, "max_residual": float(np.abs(r).max()), "dof": dof, "variables": len(keys),
                           "equations": n_eq, "fully_constrained": dof == 0 and ok,
                           "over_constrained": ok is False or (n_eq > rank and dof == 0 and not ok),
                           "status": "fully constrained" if dof == 0 and ok else
                                     (f"{dof} DOF remaining" if ok else "conflicting / unsolvable constraints")}
        return self.last_solve

    # ---------------------------------------------------------------- profiles
    def _edges(self):
        out = []
        for k, e in self.entities.items():
            if k in self.construction:
                continue
            if e["type"] == "line":
                out.append((k, e["p"], e["q"]))
            elif e["type"] == "arc":
                out.append((k, e["s"], e["e"]))
        return out

    def loops(self) -> list[list[tuple[str, bool]]]:
        """Closed chains of (entity_id, reversed) — plus standalone circles as single-entity loops."""
        edges = self._edges()
        merged = self._merge_coincident()
        adj: dict[str, list[tuple[str, str, bool]]] = {}
        for k, p, q in edges:
            p, q = merged.get(p, p), merged.get(q, q)
            adj.setdefault(p, []).append((k, q, False))
            adj.setdefault(q, []).append((k, p, True))
        used: set[str] = set()
        loops = []
        for k0, p0, q0 in edges:
            if k0 in used:
                continue
            start = merged.get(p0, p0)
            cur = merged.get(q0, q0)
            chain = [(k0, False)]
            seen = {k0}
            ok = False
            for _ in range(len(edges) + 1):
                if cur == start:
                    ok = True
                    break
                nxt = [(k, n, rv) for k, n, rv in adj.get(cur, []) if k not in seen]
                if not nxt:
                    break
                k, n, rv = nxt[0]
                chain.append((k, rv))
                seen.add(k)
                cur = n
            if ok:
                used |= seen
                loops.append(chain)
        for k, e in self.entities.items():
            if e["type"] == "circle" and k not in self.construction:
                loops.append([(k, False)])
        return loops

    def _merge_coincident(self) -> dict[str, str]:
        m: dict[str, str] = {}
        for c in self.constraints:
            if c["type"] == "coincident":
                a, b = c["refs"]
                m[b] = m.get(a, a)
        for a, pa in self.points.items():
            for b, pb in self.points.items():
                if a < b and b not in m and math.dist(pa, pb) < 1e-6:
                    m[b] = m.get(a, a)
        return m

    def loop_polygon(self, loop, seg: int = 24) -> list[list[float]]:
        pts: list[list[float]] = []
        for k, rv in loop:
            e = self.entities[k]
            if e["type"] == "circle":
                c = self.points[e["c"]]
                return [[c[0] + e["r"] * math.cos(2 * math.pi * i / 64), c[1] + e["r"] * math.sin(2 * math.pi * i / 64)] for i in range(64)]
            if e["type"] == "line":
                a, b = self.points[e["p"]], self.points[e["q"]]
                pts.append(list(b if rv else a))
            else:
                c, s, en = self.points[e["c"]], self.points[e["s"]], self.points[e["e"]]
                a0 = math.atan2(s[1] - c[1], s[0] - c[0])
                a1 = math.atan2(en[1] - c[1], en[0] - c[0])
                if a1 <= a0:
                    a1 += 2 * math.pi
                arc = [[c[0] + e["r"] * math.cos(a0 + (a1 - a0) * i / seg), c[1] + e["r"] * math.sin(a0 + (a1 - a0) * i / seg)]
                       for i in range(seg)]
                pts += list(reversed(arc[1:] + [list(en)])) if rv else arc
        return pts

    def profile_area(self) -> float:
        """Net area with nesting (even-odd): inner loops subtract."""
        polys = [self.loop_polygon(lp) for lp in self.loops()]
        area = lambda P: 0.5 * abs(sum(P[i][0] * P[i - 1][1] - P[i - 1][0] * P[i][1] for i in range(len(P))))
        tot = 0.0
        for i, P in enumerate(polys):
            depth = sum(_inside(P[0], Q) for j, Q in enumerate(polys) if j != i)
            tot += area(P) * (1 if depth % 2 == 0 else -1)
        return tot

    # ---------------------------------------------------------------- plane
    def frame(self):
        if isinstance(self.plane, str):
            o, n, x = PLANES[self.plane.upper()]
        else:
            o, n, x = self.plane["origin"], self.plane["normal"], self.plane.get("xdir")
            if x is None:
                n_ = np.array(n, float)
                x = np.cross([0, 0, 1], n_) if abs(n_[2]) < 0.9 else np.cross(n_, [0, 1, 0])
                x = list(x / np.linalg.norm(x))
        return list(map(float, o)), list(map(float, n)), list(map(float, x))

    def to_world(self, u: float, v: float):
        o, n, x = map(np.array, self.frame())
        y = np.cross(n, x)
        return list(o + u * x + v * y)

    # ---------------------------------------------------------------- io
    def to_dict(self) -> dict:
        return {"plane": self.plane, "points": self.points, "entities": self.entities,
                "constraints": [dict(c) for c in self.constraints],
                "construction": sorted(self.construction), "_n": self._n}

    @classmethod
    def from_dict(cls, d: dict) -> "Sketch":
        s = cls(plane=d.get("plane", "XY"), points={k: list(v) for k, v in d.get("points", {}).items()},
                entities={k: dict(v) for k, v in d.get("entities", {}).items()},
                constraints=[dict(c) for c in d.get("constraints", [])], construction=set(d.get("construction", [])))
        s._n = d.get("_n", len(s.points) + len(s.entities) + len(s.constraints))
        return s


def _inside(pt, poly) -> bool:
    x, y = pt
    c = False
    for i in range(len(poly)):
        x1, y1 = poly[i - 1]
        x2, y2 = poly[i]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-300) + x1:
            c = not c
    return c


def _jac(f, x, h=1e-7):
    f0 = f(x)
    J = np.zeros((len(f0), len(x)))
    for i in range(len(x)):
        xi = x.copy()
        xi[i] += h
        J[:, i] = (f(xi) - f0) / h
    return J
