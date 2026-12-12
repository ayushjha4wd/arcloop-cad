# Orchestrator Context — read this before writing any agent code

This document is the contract every coding agent (human or AI) must plan
against. Arcloop CAD's agent is built in **three layers**. The top two are
**frozen**; only the bottom layer is expected to change.

```
 ┌────────────────────────────────────────────────────────────────────────┐
 │ L1  DETERMINISTIC LAYER  (frozen)                                      │
 │     router → planner → executor → verifier → reporter                  │
 │     - slash commands / CLI commands always win (no LLM involved)       │
 │     - workflow templates for known intents (design_shaft, …)           │
 │     - per-run caps, call ids (c1, c2…), artifact + ref ledger          │
 │     - verifier: every ref resolves, every number in the answer is      │
 │       grounded in a tool result, every required check ran             │
 ├────────────────────────────────────────────────────────────────────────┤
 │ L2  CORE AGENTIC TOOL-CALLING  (frozen)                                │
 │     ToolRegistry  — one @tool per CAD capability, JSON schema from     │
 │                     Pydantic, category, side-effect flag               │
 │     ToolEnvelope  — ToolResult{ok, call_id, data, refs, artifact,      │
 │                     error{code,message}} for EVERY tool, always        │
 │     Workflow      — DAG of ToolSteps, `$step.path` argument binding    │
 │     ToolContext   — the open Document, run log, artifact dir           │
 ├────────────────────────────────────────────────────────────────────────┤
 │ L3  RUNTIMES / KERNELS  (swappable)                                    │
 │     runtime/: StubRuntime (offline NL parser), AnthropicRuntime,       │
 │               GeminiRuntime, OpenAI-compatible — all implement          │
 │               `LLMRuntime.plan(prompt, tool_schemas) -> Workflow`       │
 │               and `chat(...)` with native tool calling                 │
 │     kernel/:  MeshBackend (numpy, always available), OCCBackend        │
 │               (cadquery/OpenCascade, optional) behind `GeometryBackend` │
 │     sim/, cam/, drafting/: solvers behind tool functions               │
 └────────────────────────────────────────────────────────────────────────┘
```

## Rules for anyone extending the agent

1. **A new CAD capability = a new `@tool` function** in `arcloop_cad/tools/`.
   Never call a solver/kernel directly from the orchestrator or the UI.
   The UI command line, the NL agent, workflows and the MCP server all go
   through `registry.invoke()`.
2. **Tools return `ToolOutput(data, refs, summary, artifact)`** or raise
   `ToolFailure(code, msg)`. Codes: `NOT_FOUND, INVALID_ARGS, UNAVAILABLE,
   LIMIT, NEEDS_USER_INPUT, INTERNAL`. The wrapper builds the envelope.
3. **Refs** use the grammar `[[KIND:id]]`: `FEAT:f3`, `CALC:c7`, `STD:ASME-Y14.5-2018-001`,
   `DFM:REL-004`, `MAT:AISI_4140`, `ART:a2`. The verifier rejects
   unresolved refs.
4. **Changing the LLM provider, the geometry kernel or a solver must not
   change L1 or L2.** If you need to, open a design note first.
5. Planner output is always a `Workflow` (list of steps, deterministic
   execution order). LLMs *propose* workflows; the executor *runs* them.
6. Engineering numbers shown to the user come only from tool results.
   The verifier enforces this (numbers in the final text must appear in a
   tool result within 0.5 % tolerance, or be inputs given by the user).

## Tool categories (see `arcloop_cad/tools/`)

| Category   | Examples |
|------------|----------|
| `model`    | new_document, box/cylinder/sphere (with at/op=add·cut·intersect/rotate), extrude, revolve, shaft, hole, hole_pattern, pocket, slot, keyway, groove, fillet, chamfer, shell, mirror, edit_parameter, undo/redo, import_file (STEP/IGES/STL/BREP/DXF), export_model |
| `model` · sketch | sketch_new (plane or picked face), sketch_line/polyline/rect/circle/arc/slot, sketch_constrain (20 constraint types), sketch_set_dimension, sketch_move_point, sketch_finish (extrude/cut/revolve), sketch_edit, sketch_cancel |
| `model` · selection | hole_on_face, fillet_selected, chamfer_selected — targets are geometric face/edge refs that survive regeneration |
| `model` · assembly | assembly_new/add/faces/mate/move/delete/solve/export/edit_part (mates: coincident, concentric, distance, parallel, perpendicular, angle, fixed) |
| `view`     | list_faces, measure, mesh_for_view |
| `library`  | material_lookup, iso_fit, thread_lookup, bearing_select, standard_search, standard_rule |
| `intent`   | interpret_intent, extract_requirements, infer_datums, tolerance_advisor |
| `simulate` | shaft_analysis, modal_shaft, beam_fem, fea_static, thermal_fea, thermal_plate_2d, bolt_check, stress_concentration, unbalance, assembly_interference |
| `draft`    | make_drawing, section_view (hatched), add_dimension, add_gdt_frame, add_datum, add_surface_finish, add_note, drawing_move/edit/delete, export_drawing |
| `dfm`      | run_dfm (253 Arcloop rules), check_standards (ASME/ISO/KSC/MED), manufacturability_score |
| `cam`      | plan_route, turning_gcode, milling_gcode, drilling_gcode, feeds_speeds, cycle_time, simulate_toolpath |
| `workflow` | run_workflow, list_workflows |

## Turn lifecycle

1. `Router.route(msg)`: slash/CLI command → direct tool call; known intent →
   template workflow; otherwise → `runtime.plan()`.
2. `Executor.run(workflow)`: resolves `$bindings`, invokes tools, streams
   `tool_call` / `tool_result` events, stops on `NEEDS_USER_INPUT`.
3. `Verifier.check(answer, ledger)`: refs + grounded numbers + required checks
   (e.g. a design workflow must include sim + dfm before drafting is marked
   "released").
4. `Reporter`: final message + artifacts (STL, STEP, DXF, SVG, G-code, PDF/HTML report).

## Session state (additive)

`ToolContext.extras` holds per-session state that is not part of a part document:
`sketch` (the active Sketch), `sketch_edit` (feature id being re-edited), `assembly`, `prefs`.
Tools own these keys; L1 never reads them. Adding a key is an L3 change.

## Selection references

Face/edge picks are stored as geometric references (`{"center","normal"}` / `{"mid"}`) and resolved
to the nearest matching face/edge at every regeneration (`kernel/occ_ops.py`). This survives most
upstream edits; a large topology change can rebind a reference to a neighbouring face (the classic
"topological naming" limit) — re-pick in that case.
