# Arcloop CAD

AI-native parametric CAD application. A human designer and the Arcloop CAD agent use the **same** tools:
every capability (modelling, simulation, DFM, GD&T drafting, CAM) is a registered tool, callable from the
ribbon, the command line, natural language, multi-step workflows, or MCP.

> **Before writing agent code, read [`docs/ORCHESTRATOR_CONTEXT.md`](docs/ORCHESTRATOR_CONTEXT.md).**
> The deterministic orchestrator (L1) and the tool-calling core (L2) are frozen; only the bottom layer
> (LLM runtimes, geometry kernels, solvers) is meant to change.

## Base CAD

- **Sketcher**: lines, rectangles, circles, arcs and slots, with 20 constraint types (coincident, H/V, parallel, perpendicular, tangent, equal, concentric, fix, length, distance, radius/diameter, angle, symmetric, …). It shows remaining DOF, flags conflicts, and lets you drag points and edit dimensions by clicking them. Sketch on XY/XZ/YZ, an offset plane or a picked face, then extrude, cut or revolve. Sketches can be re-edited later.
- **Parametric features** on the OpenCascade kernel: a history tree with edit, suppress, delete, undo and redo; bodies placed with `at`/`rotate` and combined with `op=add|cut|intersect`.
- **Viewport picking**: click faces or edges (shift to add) to put a hole where you clicked, fillet or chamfer only the selected edges, sketch on a face, or measure.
- **Import and export**: STEP, IGES, STL and BREP in; DXF imported as an editable sketch. STEP, STL, DXF and native JSON out.
- **Assemblies**: components plus mates (coincident, concentric, distance, parallel, perpendicular, angle, fixed) solved over 6 DOF per component, with interference volumes, BOM, STEP export and in-place part editing.
- **Inspection**: measure (distance, gap, angle, area, length, radius); a live section plane in the viewport; hatched section views placed in free space on the drawing.
- **Drawing editor**: drag dimensions, GD&T frames, datums and Ra symbols; double-click to edit; Delete to remove. ASME rules are enforced (for example, datum letters I, O and Q are rejected).
- **UX**: hotkeys (`?` lists them), mm/in display units, light/dark theme, and a preferences panel.

## One prompt → manufacturable part

```
Develop a shaft which can handle 27000 rpm, 7.5 kW, 1.5 kg impeller, 4140 steel
```

runs the `design_shaft_e2e` workflow (19 tool calls, ~5 s):

1. `interpret_intent` turns the brief into requirements (rpm, power, mass, material, balance grade G1, life).
2. `synthesize_shaft` sizes the bearings (ISO 281 life plus speed limit), journals, shoulders, rotor seat, DIN 6885 keyway, DIN 471 circlip groove, fillet and ISO 286 fits. It iterates against the solvers until fatigue, yield, critical speed, deflection and bearing slope all pass.
3. `shaft_analysis` re-checks the result independently: Timoshenko beam FE, DE-Goodman with Marin and Peterson Kt, ISO 21940 unbalance. `modal_shaft` runs the critical speeds and `fea_static` a 3D voxel FE cross-check.
4. `run_dfm` runs Arcloop's 253 DFM rules directly on the model features, plus native checks.
5. `make_drawing` produces an A3 drawing with fits, datums A/B, cylindricity, runout to A-B, total runout, keyway symmetry section, Ra, notes and title block. `check_standards` checks it against ASME Y14.5, and `export_drawing` writes the DXF.
6. `plan_route` builds the process plan (saw → turn → groove → mill keyway → H&T → grind → balance → CMM). `generate_gcode` writes Fanuc G71/G70/G75 lathe code and keyway milling code, backplots and verifies it.
7. `export_model` writes STEP, STL and native JSON, and `design_report` compiles an HTML report.

The verifier then confirms that every number in the answer comes from a tool result.

## Run

```bash
pip install -e ".[cad,dev]"        # cadquery = OpenCascade kernel (optional; numpy SDF kernel otherwise)
python -m arcloop_cad.app           # → http://127.0.0.1:8765
python -m arcloop_cad.desktop       # native window (pip install pywebview)
python -m arcloop_cad.mcp_server    # MCP stdio server: all tools + `agent` meta-tool
pytest -q
```

LLM runtime (optional; everything works offline with the deterministic router and NL parser):
`ANTHROPIC_API_KEY` | `OPENAI_API_KEY` / `GROQ_API_KEY` / `OPENROUTER_API_KEY` (+ `ARCLOOP_OPENAI_BASE`) | `GEMINI_API_KEY`.
Force one with `ARCLOOP_RUNTIME=anthropic|openai|gemini|stub`.

## Desktop installer

`desktop/` holds a Tauri 2 shell (Rust) plus a PyInstaller engine sidecar. The shell starts the engine on a free
port, waits for `/api/health` and loads the UI.

- **CI installers:** in GitHub, go to Actions ▸ *release* ▸ Run workflow (or push a tag `v0.2.0`). It builds and smoke-tests the engine, then produces the Windows `.exe`/`.msi`, macOS `.dmg` and Linux `.AppImage`/`.deb`, and attaches them to the Release when run from a tag.
- **Local build:** `desktop/build.ps1` (Windows) or `desktop/build.sh` (macOS/Linux).

## Layout

| Path | Layer | What |
|---|---|---|
| `arcloop_cad/orchestrator/agent.py, workflow.py, verifier.py, commands.py` | L1 | router, workflow templates, executor, verifier, command language |
| `arcloop_cad/tools/` | L2 | envelope + registry; 65 tools in model/library/intent/simulate/dfm/draft/cam/workflow |
| `arcloop_cad/orchestrator/runtime/`, `nl.py` | L3 | Anthropic / OpenAI-compatible / Gemini runtimes, offline NL parser |
| `arcloop_cad/kernel/` | L3 | parametric document (history, undo/redo), OCC + SDF backends |
| `arcloop_cad/sim/` | L3 | beam FE (static+modal), 3D voxel elastic and thermal FE, 2D thermal, shaft fatigue/rotordynamics |
| `arcloop_cad/drafting/` | L3 | drawing model, ASME/ISO GD&T symbols, SVG + DXF (layered) |
| `arcloop_cad/cam/` | L3 | feeds/speeds, route planning, turning/keyway/milling/drilling G-code, backplot |
| `arcloop_cad/dfm.py`, `intent.py`, `design.py` | L3 | DFM engine on Arcloop rules, intent parser, generative shaft synthesis |
| `library_data/` | data | Arcloop standard library: DFM banks GEN/ABE/REL/SP, ASME Y14.5, ISO 1101/129-1, KSC, MED; samples; in-browser DFM pipeline |
| `arcloop_cad/app/` | UI | FastAPI engine + three.js CAD UI (ribbon generated from tool schemas, feature tree, viewport with result fields, agent chat, drawing/G-code panes, command line) |

## Engineering limits (read before release)

- Results are preliminary design values. The 3D FE uses voxel hexahedra, so peak stresses at re-entrant corners depend on the mesh, and it reports the 99.5th percentile.
- The bearing library holds deep-groove 60xx/62xx only. The synthesizer reports this when the speed needs spindle bearings.
- ISO 286 limits are formula-based (they match the tables for common fits); check critical fits against the published tables.
- G-code is generic Fanuc dialect. Prove it out on the target control and post-processor.
