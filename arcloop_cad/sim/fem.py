"""Finite element solvers (L3). Units: mm, N, MPa, s, W, K.

- beam_model(): Euler–Bernoulli / Timoshenko 2D beam FE (static, modal, with
  spring supports and lumped masses) — used for shafts, stepped beams.
- voxel_elastic(): 3D linear-elastic hexahedral FE on a voxelised solid.
- voxel_thermal(): 3D steady conduction with convection BC on a voxelised solid.
- thermal_2d(): 2D steady/transient conduction on a rectangular plate.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy import sparse
from scipy.linalg import eigh
from scipy.sparse.linalg import spsolve, cg


# --------------------------------------------------------------------------- beam FE
@dataclass
class BeamResult:
    x: np.ndarray
    w: np.ndarray            # deflection (mm)
    theta: np.ndarray        # slope (rad)
    M: np.ndarray            # bending moment (N·mm) at nodes
    V: np.ndarray            # shear (N)
    reactions: dict
    freqs_hz: list[float]
    modes: list[np.ndarray]


def beam_model(stations: list[tuple[float, float, float]], E: float, rho: float,
               supports: list[dict], loads: list[dict], masses: list[dict] | None = None,
               n_per: int = 4, n_modes: int = 4, G: float | None = None, timoshenko: bool = True) -> BeamResult:
    """stations: [(x0, x1, d_outer)] contiguous segments along the beam axis.
    supports: [{x, k (N/mm) or None for rigid, kt (Nmm/rad) optional}]
    loads: [{x, F (N, +down)} or {x0, x1, q (N/mm)}]
    masses: [{x, m (kg), Jd (kg mm2) optional}]
    """
    G = G or E / (2 * 1.29)
    xs: list[float] = []
    props: list[tuple[float, float]] = []
    cut_pts = sorted({s["x"] for s in supports} | {l["x"] for l in loads if "x" in l}
                     | {m["x"] for m in (masses or [])})
    for x0, x1, d in stations:
        pts = list(np.linspace(x0, x1, n_per + 1)) + [c for c in cut_pts if x0 < c < x1]
        pts = sorted(set(round(p, 6) for p in pts))
        for a, b in zip(pts[:-1], pts[1:]):
            xs.append(a)
            props.append((b - a, d))
    xs.append(stations[-1][1])
    x = np.array(xs)
    nn = len(x)
    ndof = 2 * nn
    K = np.zeros((ndof, ndof))
    Mm = np.zeros((ndof, ndof))
    for e, (L, d) in enumerate(props):
        I = math.pi * d ** 4 / 64
        A = math.pi * d ** 2 / 4
        phi = 12 * E * I / (0.9 * G * A * L * L) if timoshenko else 0.0
        c = E * I / (L ** 3 * (1 + phi))
        ke = c * np.array([[12, 6 * L, -12, 6 * L],
                           [6 * L, (4 + phi) * L * L, -6 * L, (2 - phi) * L * L],
                           [-12, -6 * L, 12, -6 * L],
                           [6 * L, (2 - phi) * L * L, -6 * L, (4 + phi) * L * L]])
        m = rho * 1e-9 * A * L  # kg (rho kg/m3 → kg/mm3)
        me = m / 420 * np.array([[156, 22 * L, 54, -13 * L], [22 * L, 4 * L * L, 13 * L, -3 * L * L],
                                 [54, 13 * L, 156, -22 * L], [-13 * L, -3 * L * L, -22 * L, 4 * L * L]])
        idx = [2 * e, 2 * e + 1, 2 * e + 2, 2 * e + 3]
        K[np.ix_(idx, idx)] += ke
        Mm[np.ix_(idx, idx)] += me
    node = lambda xx: int(np.argmin(abs(x - xx)))
    F = np.zeros(ndof)
    for l in loads:
        if "x" in l:
            F[2 * node(l["x"])] -= l["F"]
        else:
            for e, (L, d) in enumerate(props):
                xm = x[e] + L / 2
                if l["x0"] <= xm <= l["x1"]:
                    F[2 * e] -= l["q"] * L / 2
                    F[2 * e + 2] -= l["q"] * L / 2
    for m in masses or []:
        i = node(m["x"])
        Mm[2 * i, 2 * i] += m["m"]
        Mm[2 * i + 1, 2 * i + 1] += m.get("Jd", 0.0)
    fixed = []
    Ks = K.copy()
    for s in supports:
        i = node(s["x"])
        if s.get("k") is None:
            fixed.append(2 * i)
        else:
            Ks[2 * i, 2 * i] += s["k"]
        if s.get("kt"):
            Ks[2 * i + 1, 2 * i + 1] += s["kt"]
    free = np.setdiff1d(np.arange(ndof), fixed)
    u = np.zeros(ndof)
    u[free] = np.linalg.solve(Ks[np.ix_(free, free)], F[free])
    R = Ks @ u - F
    reactions = {f"x={x[i // 2]:.1f}": round(float(R[i]), 2) for i in fixed}
    for s in supports:
        if s.get("k") is not None:
            i = node(s["x"])
            reactions[f"x={x[i]:.1f}"] = round(float(-s["k"] * u[2 * i]), 2)
    # internal forces from statics: upward point forces (reactions) and downward loads
    pf: list[tuple[float, float]] = []
    for i in fixed:
        pf.append((x[i // 2], float(R[i])))
    for s_ in supports:
        if s_.get("k") is not None:
            i = node(s_["x"])
            pf.append((x[i], float(-s_["k"] * u[2 * i])))
    for l in loads:
        if "x" in l:
            pf.append((l["x"], -l["F"]))
    Mn = np.zeros(nn)
    Vn = np.zeros(nn)
    for xi, f in pf:
        mask = x > xi + 1e-9
        Mn += np.where(mask, f * (x - xi), 0)
        Vn += np.where(mask, f, 0)
    for l in loads:
        if "q" in l:
            a_, b_ = l["x0"], l["x1"]
            seg = np.clip(x, a_, b_) - a_
            cen = np.clip(x - (a_ + seg / 2), 0, None)
            Mn -= l["q"] * seg * cen
            Vn -= l["q"] * seg
    # modal
    Kf, Mf = Ks[np.ix_(free, free)], Mm[np.ix_(free, free)]
    w2, vec = eigh(Kf * 1e3, Mf)          # N/mm → N/m scale so ω in rad/s (kg, m)
    w2 = np.clip(w2, 0, None)
    freqs = [float(math.sqrt(v) / (2 * math.pi)) for v in w2[:n_modes]]
    modes = []
    for k in range(min(n_modes, vec.shape[1])):
        full = np.zeros(ndof)
        full[free] = vec[:, k]
        modes.append(full[0::2] / (abs(full[0::2]).max() or 1))
    return BeamResult(x, u[0::2], u[1::2], Mn, Vn, reactions, freqs, modes)


# --------------------------------------------------------------------------- 3D hex FE
def _hex_ke(h: float, E: float, nu: float) -> np.ndarray:
    """8-node trilinear hexahedron stiffness (cube of side h), 2x2x2 Gauss."""
    C = E / ((1 + nu) * (1 - 2 * nu)) * np.array([
        [1 - nu, nu, nu, 0, 0, 0], [nu, 1 - nu, nu, 0, 0, 0], [nu, nu, 1 - nu, 0, 0, 0],
        [0, 0, 0, (1 - 2 * nu) / 2, 0, 0], [0, 0, 0, 0, (1 - 2 * nu) / 2, 0], [0, 0, 0, 0, 0, (1 - 2 * nu) / 2]])
    nodes = np.array([[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1],
                      [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]], float)
    g = 1 / math.sqrt(3)
    K = np.zeros((24, 24))
    for a in (-g, g):
        for b in (-g, g):
            for c in (-g, g):
                dN = np.array([[n[0] * (1 + n[1] * b) * (1 + n[2] * c), n[1] * (1 + n[0] * a) * (1 + n[2] * c),
                                n[2] * (1 + n[0] * a) * (1 + n[1] * b)] for n in nodes]) / 8
                dN = dN * (2 / h)
                B = np.zeros((6, 24))
                for i in range(8):
                    B[0, 3 * i], B[1, 3 * i + 1], B[2, 3 * i + 2] = dN[i]
                    B[3, 3 * i], B[3, 3 * i + 1] = dN[i, 1], dN[i, 0]
                    B[4, 3 * i + 1], B[4, 3 * i + 2] = dN[i, 2], dN[i, 1]
                    B[5, 3 * i], B[5, 3 * i + 2] = dN[i, 2], dN[i, 0]
                K += B.T @ C @ B * (h / 2) ** 3
    return K


def voxelize(inside_fn, lo, hi, h):
    nx, ny, nz = [max(2, int(math.ceil((hi[i] - lo[i]) / h))) for i in range(3)]
    cx = lo[0] + h * (np.arange(nx) + 0.5)
    cy = lo[1] + h * (np.arange(ny) + 0.5)
    cz = lo[2] + h * (np.arange(nz) + 0.5)
    P = np.stack(np.meshgrid(cx, cy, cz, indexing="ij"), -1)
    return inside_fn(P), (nx, ny, nz), np.array(lo, float)


def _hex_connectivity(solid):
    nx, ny, nz = solid.shape
    nid = lambda i, j, k: (i * (ny + 1) + j) * (nz + 1) + k
    els = np.argwhere(solid)
    i, j, k = els[:, 0], els[:, 1], els[:, 2]
    conn = np.stack([nid(i, j, k), nid(i + 1, j, k), nid(i + 1, j + 1, k), nid(i, j + 1, k),
                     nid(i, j, k + 1), nid(i + 1, j, k + 1), nid(i + 1, j + 1, k + 1), nid(i, j + 1, k + 1)], 1)
    used, inv = np.unique(conn, return_inverse=True)
    return els, inv.reshape(conn.shape), used


def voxel_elastic(solid, lo, h, E, nu, fixed_fn, load_fn, total_force):
    """fixed_fn(xyz)->bool on nodes; load_fn(xyz)->bool on nodes; total_force=(Fx,Fy,Fz) N spread evenly."""
    els, conn, used = _hex_connectivity(solid)
    nx, ny, nz = solid.shape
    ids = used
    k_ = ids % (nz + 1)
    j_ = (ids // (nz + 1)) % (ny + 1)
    i_ = ids // ((nz + 1) * (ny + 1))
    xyz = lo + h * np.stack([i_, j_, k_], 1)
    nn = len(ids)
    ke = _hex_ke(h, E, nu)
    dof = (3 * conn[:, :, None] + np.arange(3)).reshape(len(els), 24)
    rows = np.repeat(dof, 24, axis=1).ravel()
    cols = np.tile(dof, (1, 24)).ravel()
    vals = np.tile(ke.ravel(), len(els))
    K = sparse.csr_matrix((vals, (rows, cols)), shape=(3 * nn, 3 * nn))
    F = np.zeros(3 * nn)
    ln = np.where(load_fn(xyz))[0]
    if len(ln) == 0:
        raise ValueError("load region selects no nodes")
    for a in range(3):
        F[3 * ln + a] = total_force[a] / len(ln)
    fx = np.where(fixed_fn(xyz))[0]
    if len(fx) == 0:
        raise ValueError("fixed region selects no nodes")
    fixed = np.concatenate([3 * fx, 3 * fx + 1, 3 * fx + 2])
    free = np.setdiff1d(np.arange(3 * nn), fixed)
    u = np.zeros(3 * nn)
    Kff = K[free][:, free]
    if len(free) < 60000:
        u[free] = spsolve(Kff.tocsc(), F[free])
    else:
        u[free], _ = cg(Kff, F[free], rtol=1e-8, maxiter=4000)
    # element von Mises at centroid
    C = E / ((1 + nu) * (1 - 2 * nu)) * np.array([
        [1 - nu, nu, nu, 0, 0, 0], [nu, 1 - nu, nu, 0, 0, 0], [nu, nu, 1 - nu, 0, 0, 0],
        [0, 0, 0, (1 - 2 * nu) / 2, 0, 0], [0, 0, 0, 0, (1 - 2 * nu) / 2, 0], [0, 0, 0, 0, 0, (1 - 2 * nu) / 2]])
    nodes = np.array([[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1],
                      [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]], float)
    dN = nodes / 8 * (2 / h)
    B = np.zeros((6, 24))
    for i in range(8):
        B[0, 3 * i], B[1, 3 * i + 1], B[2, 3 * i + 2] = dN[i]
        B[3, 3 * i], B[3, 3 * i + 1] = dN[i, 1], dN[i, 0]
        B[4, 3 * i + 1], B[4, 3 * i + 2] = dN[i, 2], dN[i, 1]
        B[5, 3 * i], B[5, 3 * i + 2] = dN[i, 2], dN[i, 0]
    S = (C @ B @ u[dof].T).T
    vm = np.sqrt(0.5 * ((S[:, 0] - S[:, 1]) ** 2 + (S[:, 1] - S[:, 2]) ** 2 + (S[:, 2] - S[:, 0]) ** 2)
                 + 3 * (S[:, 3] ** 2 + S[:, 4] ** 2 + S[:, 5] ** 2))
    disp = np.linalg.norm(u.reshape(-1, 3), axis=1)
    centers = lo + h * (els + 0.5)
    return {"elements": int(len(els)), "nodes": int(nn), "max_disp_mm": float(disp.max()),
            "max_von_mises_mpa": float(np.percentile(vm, 99.5)), "peak_von_mises_mpa": float(vm.max()),
            "loaded_nodes": int(len(ln)), "fixed_nodes": int(len(fx)),
            "_vm": vm, "_centers": centers, "_disp": disp, "_xyz": xyz}


def voxel_thermal(solid, lo, h, k_w_mk, heat_fn, q_total_w, sink_fn, T_sink, h_conv=0.0, T_amb=25.0):
    """Steady conduction. heat_fn selects nodes receiving q_total_w; sink_fn nodes held at T_sink;
    optional convection h_conv (W/m2K) on all exterior nodes."""
    els, conn, used = _hex_connectivity(solid)
    nx, ny, nz = solid.shape
    ids = used
    k_ = ids % (nz + 1); j_ = (ids // (nz + 1)) % (ny + 1); i_ = ids // ((nz + 1) * (ny + 1))
    xyz = lo + h * np.stack([i_, j_, k_], 1)
    nn = len(ids)
    k = k_w_mk / 1000.0  # W/mmK
    nodes = np.array([[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1],
                      [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]], float)
    g = 1 / math.sqrt(3)
    ke = np.zeros((8, 8))
    for a in (-g, g):
        for b in (-g, g):
            for c in (-g, g):
                dN = np.array([[n[0] * (1 + n[1] * b) * (1 + n[2] * c), n[1] * (1 + n[0] * a) * (1 + n[2] * c),
                                n[2] * (1 + n[0] * a) * (1 + n[1] * b)] for n in nodes]) / 8 * (2 / h)
                ke += k * dN @ dN.T * (h / 2) ** 3
    rows = np.repeat(conn, 8, axis=1).ravel()
    cols = np.tile(conn, (1, 8)).ravel()
    K = sparse.csr_matrix((np.tile(ke.ravel(), len(els)), (rows, cols)), shape=(nn, nn)).tolil()
    Q = np.zeros(nn)
    # node valence: exterior nodes have < 8 elements
    val = np.bincount(conn.ravel(), minlength=nn)
    ext = val < 8
    if h_conv > 0:
        hA = h_conv * 1e-6 * h * h * (8 - val) / 4      # rough exposed area share per node
        K.setdiag(K.diagonal() + hA * ext)
        Q += hA * ext * T_amb
    hn = np.where(heat_fn(xyz))[0]
    Q[hn] += q_total_w / max(len(hn), 1)
    K = K.tocsr()
    sn = np.where(sink_fn(xyz))[0]
    T = np.zeros(nn)
    if len(sn):
        T[sn] = T_sink
        free = np.setdiff1d(np.arange(nn), sn)
        T[free] = spsolve(K[free][:, free].tocsc(), Q[free] - K[free][:, sn] @ T[sn])
    else:
        T = spsolve(K.tocsc(), Q)
    return {"nodes": int(nn), "elements": int(len(els)), "T_max_c": float(T.max()), "T_min_c": float(T.min()),
            "heated_nodes": int(len(hn)), "sink_nodes": int(len(sn)), "_T": T, "_xyz": xyz}


# --------------------------------------------------------------------------- 2D thermal plate (FD/FV)
def thermal_2d(Lx, Ly, t, k_w_mk, nx=60, ny=40, q_flux=None, edges=None, h_conv=0.0, T_amb=25.0,
               transient_s=0.0, rho=7850, cp=486, dt=0.5):
    """Plate Lx×Ly×t mm. edges: {'left': T or None, ...}; q_flux W applied on a central patch.
    Returns temperature field (steady, or after transient_s seconds)."""
    dx, dy = Lx / nx, Ly / ny
    k = k_w_mk / 1000
    N = nx * ny
    idx = lambda i, j: i * ny + j
    A = sparse.lil_matrix((N, N))
    b = np.zeros(N)
    edges = edges or {"left": T_amb}
    hA = h_conv * 1e-6 * dx * dy * 2       # both faces
    for i in range(nx):
        for j in range(ny):
            p = idx(i, j)
            diag = hA
            b[p] += hA * T_amb
            for di, dj, d, area in ((1, 0, dx, dy * t), (-1, 0, dx, dy * t), (0, 1, dy, dx * t), (0, -1, dy, dx * t)):
                ii, jj = i + di, j + dj
                if 0 <= ii < nx and 0 <= jj < ny:
                    g = k * area / d
                    A[p, idx(ii, jj)] -= g
                    diag += g
                else:
                    side = {(1, 0): "right", (-1, 0): "left", (0, 1): "top", (0, -1): "bottom"}[(di, dj)]
                    Tb = edges.get(side)
                    if Tb is not None:
                        g = 2 * k * area / d
                        diag += g
                        b[p] += g * Tb
            A[p, p] += diag
    if q_flux:
        ci, cj = nx // 2, ny // 2
        patch = [idx(i, j) for i in range(ci - 2, ci + 3) for j in range(cj - 2, cj + 3)]
        for p in patch:
            b[p] += q_flux / len(patch)
    A = A.tocsr()
    if transient_s <= 0:
        T = spsolve(A.tocsc(), b)
    else:
        C = rho * 1e-9 * cp * dx * dy * t          # J/K per cell
        T = np.full(N, T_amb)
        M = sparse.identity(N) * (C / dt) + A
        for _ in range(int(transient_s / dt)):
            T = spsolve(M.tocsc(), b + C / dt * T)
    return T.reshape(nx, ny)
