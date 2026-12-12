"""Engineering material library (SI-ish units: MPa, kg/m3, W/mK, 1/K, J/kgK).
Values are typical handbook values for preliminary design; verify against the
supplier certificate before release."""
from __future__ import annotations

MATERIALS: dict[str, dict] = {
    "AISI_1045": dict(name="AISI 1045 / C45 / EN8 (normalised)", E=205e3, nu=0.29, density=7850, Sy=310, Su=565,
                      k=49.8, alpha=11.5e-6, cp=486, hb=170, machinability=0.57, process="turning/milling",
                      vc_turn=180, vc_mill=150),
    "AISI_4140": dict(name="AISI 4140 / 42CrMo4 (Q&T)", E=205e3, nu=0.29, density=7850, Sy=655, Su=1020,
                      k=42.6, alpha=12.3e-6, cp=473, hb=302, machinability=0.55, process="turning/grinding",
                      vc_turn=150, vc_mill=120),
    "AISI_4340": dict(name="AISI 4340 / 34CrNiMo6 (Q&T)", E=205e3, nu=0.29, density=7850, Sy=860, Su=1110,
                      k=44.5, alpha=12.3e-6, cp=475, hb=320, machinability=0.50, process="turning/grinding",
                      vc_turn=130, vc_mill=100),
    "EN19": dict(name="EN19 (≈42CrMo4, T condition)", E=205e3, nu=0.29, density=7850, Sy=680, Su=850,
                 k=42.6, alpha=12.3e-6, cp=473, hb=255, machinability=0.55, process="turning", vc_turn=150, vc_mill=120),
    "SS304": dict(name="Stainless 304", E=193e3, nu=0.29, density=8000, Sy=215, Su=505, k=16.2, alpha=17.3e-6,
                  cp=500, hb=201, machinability=0.45, process="turning/milling", vc_turn=120, vc_mill=100),
    "SS316": dict(name="Stainless 316", E=193e3, nu=0.30, density=8000, Sy=205, Su=515, k=16.3, alpha=16.0e-6,
                  cp=500, hb=217, machinability=0.40, process="turning/milling", vc_turn=110, vc_mill=90),
    "SS17_4PH": dict(name="17-4PH H1025", E=196e3, nu=0.27, density=7800, Sy=1000, Su=1070, k=18.3,
                     alpha=10.8e-6, cp=460, hb=331, machinability=0.45, process="turning", vc_turn=100, vc_mill=80),
    "AL6061_T6": dict(name="Aluminium 6061-T6", E=68.9e3, nu=0.33, density=2700, Sy=276, Su=310, k=167,
                      alpha=23.6e-6, cp=896, hb=95, machinability=1.9, process="milling/turning",
                      vc_turn=500, vc_mill=600),
    "AL7075_T6": dict(name="Aluminium 7075-T6", E=71.7e3, nu=0.33, density=2810, Sy=503, Su=572, k=130,
                      alpha=23.4e-6, cp=960, hb=150, machinability=1.7, process="milling", vc_turn=450, vc_mill=500),
    "TI6AL4V": dict(name="Titanium Ti-6Al-4V (annealed)", E=113.8e3, nu=0.34, density=4430, Sy=880, Su=950,
                    k=6.7, alpha=8.6e-6, cp=526, hb=334, machinability=0.22, process="turning/milling",
                    vc_turn=60, vc_mill=50),
    "CI_GG25": dict(name="Grey cast iron EN-GJL-250", E=110e3, nu=0.26, density=7200, Sy=165, Su=250, k=46,
                    alpha=10.5e-6, cp=490, hb=210, machinability=0.8, process="casting+milling",
                    vc_turn=200, vc_mill=180),
    "BRASS_C360": dict(name="Free-cutting brass C36000", E=97e3, nu=0.31, density=8500, Sy=124, Su=338, k=115,
                       alpha=20.5e-6, cp=380, hb=78, machinability=3.0, process="turning", vc_turn=300, vc_mill=300),
    "POM": dict(name="Acetal (POM-C)", E=2.8e3, nu=0.35, density=1410, Sy=65, Su=67, k=0.31, alpha=110e-6,
                cp=1465, hb=0, machinability=2.0, process="milling/turning", vc_turn=300, vc_mill=300),
}

ALIASES = {"EN8": "AISI_1045", "C45": "AISI_1045", "1045": "AISI_1045", "4140": "AISI_4140",
           "42CRMO4": "AISI_4140", "4340": "AISI_4340", "304": "SS304", "316": "SS316", "6061": "AL6061_T6",
           "7075": "AL7075_T6", "TI64": "TI6AL4V", "17-4": "SS17_4PH", "ALUMINIUM": "AL6061_T6",
           "ALUMINUM": "AL6061_T6", "STEEL": "AISI_1045", "STAINLESS": "SS304", "TITANIUM": "TI6AL4V",
           "BRASS": "BRASS_C360", "EN19": "EN19", "ACETAL": "POM", "DELRIN": "POM"}


def resolve(key: str) -> str:
    k = key.upper().replace(" ", "_").replace("-T6", "_T6")
    if k in MATERIALS:
        return k
    for a, v in ALIASES.items():
        if a in k.replace("_", "") or a == k:
            return v
    raise KeyError(f"unknown material {key}; known: {sorted(MATERIALS)}")


def material(key: str) -> dict:
    k = resolve(key)
    return {"key": k, **MATERIALS[k]}
