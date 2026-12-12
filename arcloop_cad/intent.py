"""Design-intent interpretation: natural-language requirements → structured
spec, and model → functional intent (datums, functional surfaces, fits).
This is the deterministic parser; LLM runtimes may refine its output but the
schema is fixed."""
from __future__ import annotations

import re

from .library.materials import ALIASES, MATERIALS

PART_WORDS = {
    "shaft": ["shaft", "spindle", "axle", "rotor shaft", "arbor"],
    "flange": ["flange"], "bracket": ["bracket", "mount"], "plate": ["plate", "base plate", "baseplate"],
    "housing": ["housing", "enclosure", "casing"], "gear": ["gear"], "pulley": ["pulley"],
    "bushing": ["bush", "bushing", "sleeve"], "block": ["block", "box", "cube"], "beam": ["beam"],
    "heat_sink": ["heat sink", "heatsink"], "pin": ["pin", "dowel"],
}
_NUM = r"(\d+(?:[.,]\d+)?)\s*(k)?"


def _num(m, i=1):
    v = float(m.group(i).replace(",", ""))
    if m.lastindex and m.lastindex >= i + 1 and m.group(i + 1):
        v *= 1000
    return v


def interpret(prompt: str) -> dict:
    t = prompt.lower().replace(",000", "000")
    spec: dict = {"raw": prompt, "part_type": None, "requirements": {}, "constraints": {}, "deliverables": [],
                  "assumptions": []}
    for k, words in PART_WORDS.items():
        if any(re.search(rf"\b{re.escape(w)}\b", t) for w in words):
            spec["part_type"] = k
            break
    R = spec["requirements"]
    if m := re.search(_NUM + r"\s*(?:rpm|r/min|rev/min)", t):
        R["rpm"] = _num(m)
    if m := re.search(_NUM + r"\s*kw", t):
        R["power_kw"] = _num(m)
    elif m := re.search(_NUM + r"\s*(?:hp)", t):
        R["power_kw"] = round(_num(m) * 0.7457, 3)
    if m := re.search(_NUM + r"\s*(?:n\.?m|nm)\b", t):
        R["torque_nm"] = _num(m)
    if m := re.search(r"(?:mass|weight)\s*(?:of)?\s*" + _NUM + r"\s*kg", t) or re.search(_NUM + r"\s*kg\s*(?:rotor|impeller|disc|disk|wheel|mass|load)", t):
        R["rotor_mass_kg"] = _num(m)
    if m := re.search(r"(?:radial|side)?\s*load\s*(?:of)?\s*" + _NUM + r"\s*(n|kn)\b", t):
        R["radial_load_n"] = _num(m) * (1000 if m.group(3) == "kn" else 1)
    if m := re.search(r"(?:length|long)\s*(?:of)?\s*" + _NUM + r"\s*mm", t) or re.search(_NUM + r"\s*mm\s*long", t):
        R["length_mm"] = _num(m)
    if m := re.search(r"(?:bearing span|span)\s*(?:of)?\s*" + _NUM + r"\s*mm", t):
        R["bearing_span_mm"] = _num(m)
    if m := re.search(r"(?:life|l10)\s*(?:of)?\s*" + _NUM + r"\s*(?:h|hours)", t):
        R["life_h"] = _num(m)
    if m := re.search(r"(?:safety factor|factor of safety|sf|fos)\s*(?:of)?\s*(\d+(?:\.\d+)?)", t):
        R["safety_factor"] = float(m.group(1))
    if m := re.search(r"(\d+(?:\.\d+)?)\s*(?:°c|deg c|degc|celsius)", t):
        R["temperature_c"] = float(m.group(1))
    if m := re.search(r"g\s?(\d+(?:\.\d+)?)\s*(?:balanc|grade)", t) or re.search(r"balance(?:d)?\s*(?:to)?\s*g\s?(\d+(?:\.\d+)?)", t):
        R["balance_grade"] = float(m.group(1))
    if m := re.search(r"(?:qty|quantity|batch(?: of)?|lot(?: of)?)\s*(\d+)", t) or re.search(r"(\d+)\s*(?:pcs|pieces|parts|off)\b", t):
        R["qty"] = int(m.group(1))
    if m := re.search(r"(\d+(?:\.\d+)?)\s*w\b", t):
        R["heat_w"] = float(m.group(1))
    dims = re.search(r"(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)", t)
    if dims:
        R["envelope_mm"] = [float(dims.group(i)) for i in (1, 2, 3)]
    generic = {"STEEL", "STAINLESS", "ALUMINIUM", "ALUMINUM", "TITANIUM", "BRASS"}
    for key in sorted(ALIASES, key=lambda k: (k in generic, -len(k))):
        if re.search(rf"\b{re.escape(key.lower())}\b", t):
            spec["constraints"]["material"] = ALIASES[key]
            break
    for key in MATERIALS:
        if key.lower().replace("_", " ") in t or key.lower() in t:
            spec["constraints"]["material"] = key
    if "coupling" in t or "motor" in t:
        R["drive"] = "coupling"
    if "pulley" in t or "belt" in t:
        R["drive"] = "belt"
    if "keyway" in t or "key" in t.split():
        spec["constraints"]["keyway"] = True
    if "circlip" in t or "snap ring" in t or "retaining ring" in t:
        spec["constraints"]["circlip"] = True
    for word, d in (("draw", "drawing"), ("drafting", "drawing"), ("gd&t", "drawing"), ("gdt", "drawing"),
                    ("simulat", "simulation"), ("fea", "simulation"), ("finite element", "simulation"),
                    ("thermal", "thermal"), ("g-code", "gcode"), ("gcode", "gcode"), ("g code", "gcode"),
                    ("cnc", "gcode"), ("dfm", "dfm"), ("manufactur", "dfm"), ("route", "route"), ("step", "step"),
                    ("model", "model"), ("design", "model"), ("develop", "model")):
        if word in t and d not in spec["deliverables"]:
            spec["deliverables"].append(d)
    if spec["part_type"] == "shaft":
        R.setdefault("safety_factor", 2.0)
        if "power_kw" not in R and "torque_nm" not in R:
            R["power_kw"] = 7.5 if R.get("rpm", 0) > 10000 else 3.0
            spec["assumptions"].append(f"No power/torque given → assumed {R['power_kw']} kW drive")
        if "rotor_mass_kg" not in R:
            R["rotor_mass_kg"] = 2.0 if R.get("rpm", 0) > 10000 else 5.0
            spec["assumptions"].append(f"No rotor mass given → assumed {R['rotor_mass_kg']} kg overhung-free central rotor")
        spec["constraints"].setdefault("material", "AISI_4140" if R.get("rpm", 0) > 6000 else "AISI_1045")
        if R.get("rpm", 0) >= 3000:
            R.setdefault("balance_grade", 2.5 if R["rpm"] < 15000 else 1.0)
        R.setdefault("life_h", 20000)
    if not spec["deliverables"]:
        spec["deliverables"] = ["model"]
    if any(w in t for w in ("all", "complete", "manufacturable", "single prompt", "end to end", "full")):
        for d in ("model", "simulation", "dfm", "drawing", "route", "gcode"):
            if d not in spec["deliverables"]:
                spec["deliverables"].append(d)
    return spec


def model_intent(doc) -> dict:
    """Infer functional intent from the feature tree."""
    segs = doc.shaft_segments()
    intent = {"functional_surfaces": [], "datums": [], "critical_dims": [], "notes": []}
    journals = doc.meta.get("bearing_journals", [])
    fits = doc.meta.get("fits", {})
    for i, s in enumerate(segs):
        role = doc.meta.get("segment_roles", {}).get(f"S{i + 1}", "")
        if i in journals:
            intent["functional_surfaces"].append({"seg": f"S{i + 1}", "role": "bearing journal", "d": s["diameter"],
                                                  "controls": ["fit k5/k6", "cylindricity", "Ra 0.4"]})
        elif f"S{i + 1}" in fits:
            intent["functional_surfaces"].append({"seg": f"S{i + 1}", "role": role or "fit diameter", "d": s["diameter"],
                                                  "controls": [fits[f"S{i + 1}"]["shaft"], "runout to A-B"]})
    if len(journals) >= 2:
        intent["datums"] = ["A (journal 1 axis)", "B (journal 2 axis)", "A-B common axis = rotation axis"]
        intent["notes"].append("Function is rotation about bearing axis → all runouts referenced to A-B")
    for f in doc.features:
        if f.type == "keyway":
            intent["critical_dims"].append({"feature": f.id, "dim": "keyway width N9 + symmetry to A-B"})
        if f.type in ("hole", "hole_pattern"):
            intent["critical_dims"].append({"feature": f.id, "dim": "hole position relative to A|B|C"})
    if not segs:
        intent["datums"] = ["A = largest planar face (seating)", "B, C = orthogonal edges"]
    return intent
