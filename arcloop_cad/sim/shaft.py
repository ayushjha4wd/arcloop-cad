"""Shaft engineering solvers: loads → stresses → fatigue → rotordynamics.
Methods: Shigley (DE-Goodman, Marin factors), Peterson Kt fits, ISO 1940 unbalance,
Timoshenko beam FE for deflection & critical speeds (fem.beam_model)."""
from __future__ import annotations

import math

from .fem import beam_model


def torque_nmm(power_kw: float, rpm: float) -> float:
    return power_kw * 1e6 * 60 / (2 * math.pi * rpm)          # N·mm


def kt_shoulder(D: float, d: float, r: float, mode: str = "bending") -> float:
    """Peterson stepped round bar (fit). mode bending|torsion."""
    if D <= d or r <= 0:
        return 1.0
    rd = r / d
    Dd = D / d
    if mode == "bending":
        A = 0.9 + 0.08 / (Dd - 0.95) if Dd < 1.5 else 0.97
        b = -0.21 - 0.04 * (Dd - 1)
    else:
        A, b = 0.86 - 0.07 / Dd, -0.23 + 0.02 * Dd
    return max(1.0, min(3.5, A * rd ** b))


def kt_groove(d: float, r: float, mode: str = "bending") -> float:
    return 5.0 if mode == "bending" else 3.0  # sharp circlip groove (Shigley table 7-1)


def kt_keyway(mode: str = "bending") -> float:
    return 2.14 if mode == "bending" else 3.0       # end-milled keyseat r/d≈0.02


def notch_q(r: float, Su: float, mode: str = "bending") -> float:
    """Neuber/Kuhn notch sensitivity (Su MPa, r mm)."""
    su_ksi = Su / 6.895
    if mode == "bending":
        sqa = 0.246 - 3.08e-3 * su_ksi + 1.51e-5 * su_ksi ** 2 - 2.67e-8 * su_ksi ** 3
    else:
        sqa = 0.190 - 2.51e-3 * su_ksi + 1.35e-5 * su_ksi ** 2 - 2.67e-8 * su_ksi ** 3
    r_in = max(r, 0.01) / 25.4
    return 1 / (1 + sqa / math.sqrt(r_in))


def marin(Su: float, d: float, finish: str = "machined", reliability: float = 0.99, temp_c: float = 25) -> dict:
    a, b = {"ground": (1.58, -0.085), "machined": (4.51, -0.265), "hot_rolled": (57.7, -0.718),
            "forged": (272, -0.995)}[finish]
    ka = a * Su ** b
    kb = 1.24 * d ** -0.107 if d <= 51 else 1.51 * d ** -0.157
    kc = 1.0
    kd = 1.0 if temp_c < 250 else max(0.5, 1 - 0.0005 * (temp_c - 250))
    ke = {0.5: 1.0, 0.9: 0.897, 0.95: 0.868, 0.99: 0.814, 0.999: 0.753}[reliability]
    Se_p = 0.5 * Su if Su <= 1400 else 700
    return {"ka": round(ka, 3), "kb": round(kb, 3), "kc": kc, "kd": kd, "ke": ke,
            "Se_prime": Se_p, "Se": round(ka * kb * kc * kd * ke * Se_p, 1)}


def de_goodman_sf(d, Ma, Tm, Kf, Kfs, Se, Su, Mm=0.0, Ta=0.0) -> dict:
    sa = 32 * Kf * Ma / (math.pi * d ** 3)
    sm_b = 32 * Kf * Mm / (math.pi * d ** 3)
    ta = 16 * Kfs * Ta / (math.pi * d ** 3)
    tm = 16 * Kfs * Tm / (math.pi * d ** 3)
    sa_vm = math.sqrt(sa ** 2 + 3 * ta ** 2)
    sm_vm = math.sqrt(sm_b ** 2 + 3 * tm ** 2)
    n = 1 / (sa_vm / Se + sm_vm / Su) if (sa_vm or sm_vm) else float("inf")
    return {"sigma_a_vm": round(sa_vm, 2), "sigma_m_vm": round(sm_vm, 2), "n_fatigue": round(n, 3)}


def size_diameter(Ma, Tm, Kf, Kfs, Se, Su, n=2.0) -> float:
    """DE-Goodman minimum diameter (Shigley eq. 7-8)."""
    return (16 * n / math.pi * (2 * Kf * Ma / Se + math.sqrt(3) * Kfs * Tm / Su)) ** (1 / 3)


def unbalance_force(mass_kg: float, rpm: float, grade_G: float = 2.5) -> dict:
    w = 2 * math.pi * rpm / 60
    e_um = grade_G * 1000 / w                        # permissible specific unbalance µm (ISO 21940-11)
    F = mass_kg * (e_um * 1e-6) * w * w
    return {"grade": f"G{grade_G}", "e_per_um": round(e_um, 3), "U_per_gmm": round(mass_kg * e_um, 3),
            "force_N": round(F, 2), "omega_rad_s": round(w, 2)}


def analyze_shaft(segments: list[dict], material: dict, rpm: float, power_kw: float,
                  bearings: list[float], rotor_masses: list[dict] | None = None,
                  radial_loads: list[dict] | None = None, fillet_r: float = 1.0,
                  grooves: list[dict] | None = None, keyways: list[dict] | None = None,
                  bearing_k: float = 2.0e5, balance_grade: float = 2.5, finish: str = "machined",
                  reliability: float = 0.99, temp_c: float = 25, sf_target: float = 2.0,
                  torque_x: tuple[float, float] | None = None) -> dict:
    """Full shaft check. segments [{x0,x1,diameter}], bearings [x positions],
    rotor_masses [{x, m kg}] (also produce unbalance at speed), radial_loads [{x, F N}]."""
    E, rho, Sy, Su = material["E"], material["density"], material["Sy"], material["Su"]
    rotor_masses = rotor_masses or []
    radial_loads = radial_loads or []
    T = torque_nmm(power_kw, rpm)
    g = 9.81
    shaft_mass = sum(rho * 1e-9 * math.pi * s["diameter"] ** 2 / 4 * (s["x1"] - s["x0"]) for s in segments)
    loads = [{"x": r["x"], "F": r["F"]} for r in radial_loads]
    unb = []
    for m in rotor_masses:
        u = unbalance_force(m["m"], rpm, balance_grade)
        unb.append({**u, "x": m["x"]})
        loads.append({"x": m["x"], "F": m["m"] * g + u["force_N"]})   # worst case: unbalance aligned with gravity
    for s in segments:
        loads.append({"x0": s["x0"], "x1": s["x1"], "q": rho * 1e-9 * math.pi * s["diameter"] ** 2 / 4 * g})
    stations = [(s["x0"], s["x1"], s["diameter"]) for s in segments]
    sup_static = [{"x": b, "k": None} for b in bearings]
    st = beam_model(stations, E, rho, sup_static, loads, masses=None, n_per=6)
    sup_dyn = [{"x": b, "k": bearing_k} for b in bearings]
    dyn = beam_model(stations, E, rho, sup_dyn, [], masses=[{"x": m["x"], "m": m["m"]} for m in rotor_masses], n_per=6,
                     n_modes=3)
    rig = beam_model(stations, E, rho, sup_static, [], masses=[{"x": m["x"], "m": m["m"]} for m in rotor_masses],
                     n_per=6, n_modes=3)

    # critical sections: shoulders, grooves, keyways, max moment
    def dia_at(x):
        for s in segments:
            if s["x0"] - 1e-9 <= x <= s["x1"] + 1e-9:
                return s["diameter"]
        return segments[-1]["diameter"]

    def M_at(x):
        import numpy as np
        return float(abs(np.interp(x, st.x, st.M)))

    tx = torque_x or (segments[0]["x0"], segments[-1]["x1"])
    sections = []
    for a, b in zip(segments[:-1], segments[1:]):
        x = a["x1"]
        D, d = max(a["diameter"], b["diameter"]), min(a["diameter"], b["diameter"])
        if D > d:
            sections.append({"x": x, "type": "shoulder", "d": d, "D": D,
                             "Kt": kt_shoulder(D, d, fillet_r, "bending"),
                             "Kts": kt_shoulder(D, d, fillet_r, "torsion"), "r": fillet_r})
    for gr in grooves or []:
        d = dia_at(gr["x"]) - 2 * gr["depth"]
        sections.append({"x": gr["x"], "type": "groove", "d": d, "Kt": kt_groove(d, 0.1), "Kts": 3.0, "r": 0.1})
    for kw in keyways or []:
        x = kw["x"] + kw["length"] / 2
        sections.append({"x": x, "type": "keyway", "d": dia_at(x), "Kt": kt_keyway(), "Kts": kt_keyway("torsion"),
                         "r": 0.02 * dia_at(x)})
    import numpy as np
    xm = float(st.x[int(np.argmax(abs(st.M)))])
    sections.append({"x": xm, "type": "max_moment", "d": dia_at(xm), "Kt": 1.0, "Kts": 1.0, "r": 10.0})
    worst = None
    for s in sections:
        d = s["d"]
        Ma = M_at(s["x"])               # rotating bending → fully reversed
        Tm = T if tx[0] <= s["x"] <= tx[1] else 0.0
        q, qs = notch_q(s["r"], Su), notch_q(s["r"], Su, "torsion")
        Kf, Kfs = 1 + q * (s["Kt"] - 1), 1 + qs * (s["Kts"] - 1)
        mr = marin(Su, d, finish, reliability, temp_c)
        fat = de_goodman_sf(d, Ma, Tm, Kf, Kfs, mr["Se"], Su)
        sig_max = math.sqrt((32 * Kf * Ma / (math.pi * d ** 3)) ** 2 + 3 * (16 * Kfs * Tm / (math.pi * d ** 3)) ** 2)
        s.update({"M_Nmm": round(Ma, 1), "T_Nmm": round(Tm, 1), "Kf": round(Kf, 3), "Kfs": round(Kfs, 3),
                  "Se": mr["Se"], **fat, "sigma_vm_peak": round(sig_max, 2),
                  "n_yield": round(Sy / sig_max, 2) if sig_max else float("inf"),
                  "d_required_mm": round(size_diameter(Ma, Tm, Kf, Kfs, mr["Se"], Su, sf_target), 2)})
        if worst is None or s["n_fatigue"] < worst["n_fatigue"]:
            worst = s
    f1 = dyn.freqs_hz[0]
    n_crit = f1 * 60
    sep = n_crit / rpm
    slopes = {f"x={b}": round(float(np.interp(b, st.x, st.theta)) * 1000, 4) for b in bearings}
    ymax = float(abs(st.w).max())
    tau_nom = 16 * T / (math.pi * min(s["diameter"] for s in segments) ** 3)
    twist = sum(T * (s["x1"] - s["x0"]) / ((E / 2.58) * math.pi * s["diameter"] ** 4 / 32) for s in segments)
    v_surface = math.pi * max(s["diameter"] for s in segments) * rpm / 60000
    checks = {
        "fatigue_sf_ok": worst["n_fatigue"] >= sf_target,
        "yield_sf_ok": min(s["n_yield"] for s in sections) >= 1.5 * sf_target / 2 + 0.5,
        "critical_speed_ok": sep >= 1.25 or sep <= 0.75,
        "first_critical_above_running": sep >= 1.25,
        "deflection_ok": ymax <= 0.0005 * (bearings[-1] - bearings[0]),
        "bearing_slope_ok": all(abs(v) <= 1.0 for v in slopes.values()),   # mrad, deep-groove limit ~ 2-10 mrad, conservative
    }
    return {
        "inputs": {"rpm": rpm, "power_kw": power_kw, "material": material["key"], "bearings_x": bearings,
                   "bearing_stiffness_N_mm": bearing_k, "balance_grade": f"G{balance_grade}"},
        "torque_Nmm": round(T, 1), "torque_Nm": round(T / 1000, 3), "shaft_mass_kg": round(shaft_mass, 3),
        "nominal_shear_MPa": round(tau_nom, 2), "twist_deg": round(math.degrees(twist), 4),
        "surface_speed_m_s": round(v_surface, 2),
        "max_deflection_mm": round(ymax, 5), "bearing_slopes_mrad": slopes,
        "reactions_N": st.reactions,
        "critical_speeds_rpm": [round(f * 60) for f in dyn.freqs_hz],
        "critical_speeds_rigid_rpm": [round(f * 60) for f in rig.freqs_hz],
        "separation_margin": round(sep, 3), "unbalance": unb,
        "sections": sections, "governing_section": worst, "checks": checks,
        "pass": all(checks.values()),
        "method": "Timoshenko beam FE (static+modal), DE-Goodman, Marin, Peterson Kt, ISO 21940 unbalance",
        "_plot": {"x": st.x.tolist(), "M": st.M.tolist(), "w": st.w.tolist(),
                  "mode1": dyn.modes[0].tolist() if dyn.modes else []},
    }


def thermal_growth(length_mm: float, alpha: float, dT: float) -> float:
    return length_mm * alpha * dT
