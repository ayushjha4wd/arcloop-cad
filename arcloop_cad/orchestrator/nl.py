"""Offline natural-language → tool-call parser (StubRuntime). Deterministic,
covers the full tool surface with phrase patterns so the app is fully usable
without an LLM. Multi-clause requests ("make a plate … then add 4 holes …")
become multi-step workflows."""
from __future__ import annotations

import re

from .workflow import ToolStep, Workflow

N = r"(-?\d+(?:\.\d+)?)"


def _f(m, i):
    return float(m.group(i))


PATTERNS: list[tuple[str, callable]] = [
    (rf"(?:new|start|create) (?:a )?(?:new )?(?:part|document)(?: (?:called|named) (\w+))?", lambda m: ("new_document", {"name": m.group(1) or "Part1"})),
    (rf"(?:box|block|cube)\s*(?:of\s*)?{N}\s*(?:x|×|by|\*)\s*{N}\s*(?:x|×|by|\*)\s*{N}", lambda m: ("box", {"length": _f(m, 1), "width": _f(m, 2), "height": _f(m, 3)})),
    (rf"plate\s*(?:of\s*)?{N}\s*(?:x|×|by)\s*{N}\s*(?:x|×|by)\s*{N}", lambda m: ("plate", {"length": _f(m, 1), "width": _f(m, 2), "thickness": _f(m, 3)})),
    (rf"cylinder.*?(?:dia(?:meter)?|ø|d)\s*{N}.*?(?:height|long|length|h)\s*{N}", lambda m: ("cylinder", {"diameter": _f(m, 1), "height": _f(m, 2)})),
    (rf"cylinder\s*{N}\s*(?:x|by)\s*{N}", lambda m: ("cylinder", {"diameter": _f(m, 1), "height": _f(m, 2)})),
    (rf"sphere.*?{N}", lambda m: ("sphere", {"diameter": _f(m, 1)})),
    (rf"{N}\s*(?:x)?\s*(?:holes?).*?(?:dia(?:meter)?|ø)\s*{N}.*?(?:pcd|pitch circle|bolt circle)\s*{N}",
     lambda m: ("hole_pattern", {"count": int(_f(m, 1)), "diameter": _f(m, 2), "pcd": _f(m, 3), "depth": 1000, "through": True})),
    (rf"(?:hole).*?(?:dia(?:meter)?|ø)?\s*{N}\s*(?:mm)?.*?at\s*\(?{N}\s*,\s*{N}\)?(?:.*?(?:deep|depth)\s*{N})?",
     lambda m: ("hole", {"diameter": _f(m, 1), "x": _f(m, 2), "y": _f(m, 3), "depth": float(m.group(4) or 10),
                         "through": "through" in m.string or "thru" in m.string})),
    (rf"pocket\s*{N}\s*(?:x|by)\s*{N}.*?(?:deep|depth)\s*{N}(?:.*?at\s*\(?{N}\s*,\s*{N})?",
     lambda m: ("pocket", {"length": _f(m, 1), "width": _f(m, 2), "depth": _f(m, 3), "x": float(m.group(4) or 0), "y": float(m.group(5) or 0)})),
    (rf"slot\s*{N}\s*(?:x|by)\s*{N}.*?(?:deep|depth)\s*{N}", lambda m: ("slot", {"length": _f(m, 1), "width": _f(m, 2), "depth": _f(m, 3), "x": 0, "y": 0})),
    (rf"fillet.*?{N}", lambda m: ("fillet", {"radius": _f(m, 1)})),
    (rf"chamfer.*?{N}", lambda m: ("chamfer", {"size": _f(m, 1)})),
    (rf"shell.*?{N}", lambda m: ("shell", {"thickness": _f(m, 1)})),
    (rf"keyway.*?{N}\s*(?:x|by)\s*{N}.*?(?:long|length)\s*{N}(?:.*?at\s*{N})?",
     lambda m: ("keyway", {"width": _f(m, 1), "depth": _f(m, 2), "length": _f(m, 3), "x": float(m.group(4) or 2)})),
    (rf"groove.*?at\s*{N}.*?{N}\s*(?:wide|width).*?{N}\s*(?:deep|depth)", lambda m: ("groove", {"x": _f(m, 1), "width": _f(m, 2), "depth": _f(m, 3)})),
    (r"(?:set |change |use )?material (?:to |=)?\s*([\w\-]+)", lambda m: ("set_material", {"material": m.group(1)})),
    (rf"(?:iso )?fit\s*(?:for|of)?\s*(?:ø)?{N}\s*([A-Z]\d+)\s*/?\s*([a-z]+\d+)", lambda m: ("iso_fit", {"diameter": _f(m, 1), "hole": m.group(2), "shaft": m.group(3)})),
    (rf"m(\d+)\s*thread", lambda m: ("thread_lookup", {"size": int(m.group(1))})),
    (rf"bearing.*?bore\s*{N}.*?{N}\s*n.*?{N}\s*rpm", lambda m: ("bearing_select", {"bore": _f(m, 1), "radial_load_n": _f(m, 2), "rpm": _f(m, 3)})),
    (r"(?:mass|weight|volume|properties)", lambda m: ("mass_properties", {})),
    (r"(?:dfm|manufacturability|design for manufactur)", lambda m: ("run_dfm", {})),
    (rf"(?:thermal|heat).*?{N}\s*w", lambda m: ("thermal_fea", {"heat_w": _f(m, 1), "heat_region": "bottom", "h_conv": 15})),
    (rf"(?:fea|finite element|stress analysis|static analysis|simulate).*?{N}\s*(k?n)\b",
     lambda m: ("fea_static", {"fixed": "xmin", "load_region": "xmax", "force_n": [0, 0, -_f(m, 1) * (1000 if m.group(2).lower() == "kn" else 1)]})),
    (r"(?:drawing|draft|drafting|gd&t|gdt)", lambda m: ("make_drawing", {})),
    (r"(?:dxf)", lambda m: ("export_drawing", {"fmt": "dxf"})),
    (r"(?:g-?code|cnc program|toolpath|nc program)", lambda m: ("generate_gcode", {"operation": "auto"})),
    (r"(?:route|process plan|routing|operations)", lambda m: ("plan_route", {})),
    (r"(?:design intent|intent)", lambda m: ("model_design_intent", {})),
    (r"(?:export|save).*?step", lambda m: ("export_model", {"fmt": "step"})),
    (r"(?:export|save).*?stl", lambda m: ("export_model", {"fmt": "stl"})),
    (r"(?:report)", lambda m: ("design_report", {})),
    (r"standard[s]?\s+(?:for|on|about)\s+(.+)", lambda m: ("standard_search", {"query": m.group(1)})),
    (r"\bundo\b", lambda m: ("undo", {})),
    (r"\bredo\b", lambda m: ("redo", {})),
]


def parse_nl(text: str) -> Workflow | None:
    clauses = [c.strip() for c in re.split(r"\bthen\b|;|\. |\band then\b|,\s*(?=(?:add|make|create|run|generate|export|set|cut|drill))",
                                           text, flags=re.I) if c.strip()]
    steps: list[ToolStep] = []
    for i, c in enumerate(clauses):
        lc = c.lower()
        for pat, fn in PATTERNS:
            m = re.search(pat, lc if "fit" not in pat else c, re.I)
            if m:
                tool, args = fn(m)
                steps.append(ToolStep(f"s{i + 1}", tool, args, why=c))
                break
    return Workflow("nl_plan", steps, goal=text) if steps else None
