# AGENTS.md

Read `docs/ORCHESTRATOR_CONTEXT.md` first. Summary:

- L1 (deterministic orchestrator) and L2 (tool registry + envelope + workflow)
  are frozen. Change only L3 (LLM runtimes, geometry kernels, solvers).
- Every capability is a `@tool` in `arcloop_cad/tools/`. UI, CLI, agent,
  workflows and MCP all call `registry.invoke()`.
- Numbers in agent answers must come from tool results (verifier enforces).
- Run `pytest -q` before committing. `python -m arcloop_cad.app` starts the app.
- The standard library lives in `library_data/` (Arcloop DFM rule banks,
  ASME/ISO/KSC/MED standards, sample drawings). Load it only via
  `arcloop_cad.library`.
