"""L1/L2 workflows: a Workflow is an ordered list of ToolSteps with `$step.path`
bindings. Templates encode known engineering processes deterministically;
LLM runtimes may also emit Workflows (validated against the registry)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..tools.envelope import ToolContext, ToolResult, registry


@dataclass
class ToolStep:
    id: str
    tool: str
    args: dict = field(default_factory=dict)
    when: str | None = None          # e.g. "$sim.data.pass == False"
    optional: bool = False
    why: str = ""


@dataclass
class Workflow:
    name: str
    steps: list[ToolStep]
    goal: str = ""
    required_checks: list[str] = field(default_factory=list)   # tool names that must succeed

    def to_dict(self) -> dict:
        return {"name": self.name, "goal": self.goal, "required_checks": self.required_checks,
                "steps": [s.__dict__ for s in self.steps]}

    @classmethod
    def from_dict(cls, d: dict) -> "Workflow":
        return cls(d.get("name", "custom"), [ToolStep(**s) for s in d["steps"]], d.get("goal", ""),
                   d.get("required_checks", []))


_REF = re.compile(r"\$([A-Za-z_]\w*)((?:\.[\w\-]+|\[\d+\])*)")


def _resolve(value: Any, results: dict[str, ToolResult]) -> Any:
    if isinstance(value, str):
        m = _REF.fullmatch(value.strip())
        if m:
            return _get(results, m.group(1), m.group(2))
        return _REF.sub(lambda mm: str(_get(results, mm.group(1), mm.group(2))), value)
    if isinstance(value, list):
        return [_resolve(v, results) for v in value]
    if isinstance(value, dict):
        return {k: _resolve(v, results) for k, v in value.items()}
    return value


def _get(results, step, path):
    if step not in results:
        raise KeyError(f"binding to unknown step ${step}")
    cur: Any = results[step].model_dump()
    for part in re.findall(r"\.([\w\-]+)|\[(\d+)\]", path):
        key, idx = part
        cur = cur[int(idx)] if idx else (cur[key] if isinstance(cur, dict) else getattr(cur, key))
    return cur


def run_workflow(ctx: ToolContext, wf: Workflow, on_event=None) -> dict:
    results: dict[str, ToolResult] = {}
    stopped = None
    for st in wf.steps:
        if st.when:
            try:
                cond = _resolve(st.when.split("==")[0].strip(), results)
                want = eval(st.when.split("==")[1].strip(), {"__builtins__": {}}, {"True": True, "False": False, "None": None})  # noqa: S307
                if cond != want:
                    continue
            except Exception:
                continue
        try:
            args = _resolve(st.args, results)
        except Exception as e:  # noqa: BLE001
            stopped = {"step": st.id, "reason": f"binding failed: {e}"}
            break
        if on_event:
            on_event({"type": "step", "step": st.id, "tool": st.tool, "why": st.why})
        r = registry.invoke(ctx, st.tool, args)
        results[st.id] = r
        if on_event:
            on_event({"type": "tool_result", "step": st.id, "result": r.model_dump(exclude={"data"}) | {"summary": r.summary}})
        if not r.ok and not st.optional:
            stopped = {"step": st.id, "reason": r.error.message if r.error else "failed",
                       "code": r.error.code if r.error else "INTERNAL"}
            break
    missing = [c for c in wf.required_checks if not any(r.ok and r.tool == c for r in results.values())]
    return {"workflow": wf.name, "results": results, "stopped": stopped, "missing_checks": missing,
            "complete": stopped is None and not missing}


# ---------------------------------------------------------------------------- templates
def design_shaft_e2e(prompt: str, spec: dict) -> Workflow:
    R = spec["requirements"]
    steps = [
        ToolStep("req", "interpret_intent", {"prompt": prompt}, why="Structure the brief"),
        ToolStep("mat", "material_lookup", {"name": spec["constraints"].get("material", "AISI_4140")}),
        ToolStep("syn", "synthesize_shaft", {"prompt": prompt}, why="Size & model the shaft against solvers"),
        ToolStep("intent", "model_design_intent", why="Functional surfaces & datum scheme"),
        ToolStep("tol", "tolerance_advisor"),
        ToolStep("sim", "shaft_analysis", {
            "rpm": R.get("rpm", 3000), "power_kw": R.get("power_kw", 3.0),
            "bearings_x": "$syn.data.layout.bearing_x",
            "rotor_masses": [{"x": "$syn.data.layout.rotor_x", "m": R.get("rotor_mass_kg", 2.0)}],
            "balance_grade": R.get("balance_grade", 2.5), "safety_factor": R.get("safety_factor", 2.0),
            "fillet_r": "$syn.data.fillet_r"}, why="Independent verification of the synthesized design"),
        ToolStep("modal", "modal_shaft", {"bearings_x": "$syn.data.layout.bearing_x",
                                          "masses": [{"x": "$syn.data.layout.rotor_x", "m": R.get("rotor_mass_kg", 2.0)}]}),
        ToolStep("fea", "fea_static", {"fixed": "x<$syn.data.layout.bearing_x[0]", "load_region": "all",
                                       "force_n": [0, 0, -(R.get("rotor_mass_kg", 2.0) * 9.81 * 5)]},
                 optional=True, why="3D FE cross-check of the cantilevered drive-end under shock load (5 g)"),
        ToolStep("unb", "unbalance", {"mass_kg": R.get("rotor_mass_kg", 2.0), "rpm": R.get("rpm", 3000),
                                      "grade": R.get("balance_grade", 2.5)}),
        ToolStep("dfm", "run_dfm", {"batch_qty": R.get("qty", 1)}),
        ToolStep("step", "export_model", {"fmt": "step"}, optional=True),
        ToolStep("stl", "export_model", {"fmt": "stl"}, optional=True),
        ToolStep("draw", "make_drawing", {"sheet": "A3"}),
        ToolStep("std", "check_standards", {"standard": "ASME"}),
        ToolStep("dxf", "export_drawing", {"fmt": "dxf"}),
        ToolStep("route", "plan_route", {"qty": R.get("qty", 1)}),
        ToolStep("nc", "generate_gcode", {"operation": "auto"}),
        ToolStep("save", "export_model", {"fmt": "json"}),
        ToolStep("report", "design_report", {"title": "Shaft design — " + prompt[:60]}),
    ]
    return Workflow("design_shaft_e2e", steps, goal=prompt,
                    required_checks=["synthesize_shaft", "shaft_analysis", "run_dfm", "make_drawing", "generate_gcode"])


def analyze_and_manufacture(prompt: str, spec: dict) -> Workflow:
    """For an already-open model."""
    steps = [ToolStep("intent", "model_design_intent"), ToolStep("props", "mass_properties"),
             ToolStep("dfm", "run_dfm"),
             ToolStep("fea", "fea_static", {"fixed": "bottom", "load_region": "top", "force_n": [0, 0, -1000]}, optional=True),
             ToolStep("draw", "make_drawing"), ToolStep("std", "check_standards"), ToolStep("dxf", "export_drawing"),
             ToolStep("route", "plan_route"), ToolStep("nc", "generate_gcode"), ToolStep("report", "design_report")]
    return Workflow("analyze_and_manufacture", steps, goal=prompt, required_checks=["run_dfm", "make_drawing"])


def prismatic_from_brief(prompt: str, spec: dict) -> Workflow:
    env = spec["requirements"].get("envelope_mm", [100, 60, 12])
    L, W, T = env
    mat = spec["constraints"].get("material", "AL6061_T6")
    steps = [ToolStep("new", "new_document", {"name": (spec["part_type"] or "part").title(), "material": mat}),
             ToolStep("body", "plate" if T < 0.3 * min(L, W) else "box",
                      {"length": L, "width": W, ("thickness" if T < 0.3 * min(L, W) else "height"): T}),
             ToolStep("holes", "hole_pattern" if spec["part_type"] == "flange" else "hole",
                      ({"pcd": 0.7 * min(L, W), "count": 4, "diameter": round(max(4.5, 0.08 * min(L, W)), 1), "depth": T}
                       if spec["part_type"] == "flange" else
                       {"x": -L / 2 + 0.15 * L, "y": 0, "diameter": round(max(4.5, 0.08 * min(L, W)), 1), "depth": T,
                        "through": True})),
             ToolStep("fil", "fillet", {"radius": round(min(L, W) * 0.05, 1)}, optional=True)]
    wf = analyze_and_manufacture(prompt, spec)
    wf.steps = steps + wf.steps
    wf.name = "prismatic_from_brief"
    return wf


TEMPLATES = {"design_shaft_e2e": design_shaft_e2e, "analyze_and_manufacture": analyze_and_manufacture,
             "prismatic_from_brief": prismatic_from_brief}
