import json
import subprocess
import sys

import pytest

from arcloop_cad.library.standards import dfm_rules, iso_fit, standard_rules, thread
from arcloop_cad.orchestrator.agent import CADAgent
from arcloop_cad.orchestrator.commands import parse_command
from arcloop_cad.sim.fem import beam_model
from arcloop_cad.tools.envelope import registry


@pytest.fixture
def agent(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCLOOP_RUNTIME", "stub")
    return CADAgent(tmp_path, runtime="stub")


def test_library_loaded():
    assert len(dfm_rules()) == 253
    assert len(standard_rules()) > 100


def test_iso_fit_matches_tables():
    f = iso_fit(25, "H7", "k6")              # ISO 286: H7 0/+21, k6 +2/+15
    assert f["hole_dev_um"] == [0, 21] and f["shaft_dev_um"] == [2, 15] and f["fit"] == "transition"
    assert iso_fit(25, "H7", "g6")["fit"] == "clearance"


def test_thread():
    assert thread(10)["pitch"] == 1.5 and thread(10)["tap_drill"] == 8.5


def test_beam_fem_simply_supported_point_load():
    # L=1000, F=1000 N centre, d=50 steel: δ = FL³/48EI
    import math
    E, d, L, F = 205e3, 50.0, 1000.0, 1000.0
    I = math.pi * d ** 4 / 64
    r = beam_model([(0, L, d)], E, 7850, [{"x": 0, "k": None}, {"x": L, "k": None}], [{"x": L / 2, "F": F}],
                   n_per=20, timoshenko=False)
    assert abs(abs(r.w).max() - F * L ** 3 / (48 * E * I)) / (F * L ** 3 / (48 * E * I)) < 0.01
    assert abs(abs(r.M).max() - F * L / 4) / (F * L / 4) < 0.01
    # first natural frequency of SS beam: (π²/L²)·√(EI/ρA)
    A = math.pi * d * d / 4
    f1 = math.pi / (2 * (L / 1000) ** 2) * math.sqrt(E * 1e6 * I * 1e-12 / (7850 * A * 1e-6))
    assert abs(r.freqs_hz[0] - f1) / f1 < 0.02


def test_every_tool_has_schema():
    assert len(registry.tools) >= 60
    for t in registry.tools.values():
        s = t.json_schema()
        assert s["name"] and s["input_schema"]["type"] == "object"


def test_commands(agent):
    assert parse_command("box 100 60 20") == ("box", {"length": 100, "width": 60, "height": 20})
    assert parse_command("shaft 20x15 40x20")[1]["segments"][1] == {"length": 40.0, "diameter": 20.0}
    for c in ["new part Bracket material=AL6061", "box 120 80 15", "hole 30 0 8.5 15 through=true",
              "hole_pattern pcd=40 count=4 diameter=5 depth=15", "pocket 0 0 30 20 6", "fillet 3"]:
        t = agent.handle(c)
        assert t.route == "command" and "failed" not in t.answer, t.answer
    assert agent.ctx.document.properties()["volume_mm3"] < 144000


def test_parametric_edit_and_undo(agent):
    agent.handle("box 100 50 10")
    v0 = agent.ctx.document.properties()["volume_mm3"]
    agent.handle("edit f1 length=200")
    assert abs(agent.ctx.document.properties()["volume_mm3"] - 2 * v0) < 1
    agent.handle("undo")
    assert abs(agent.ctx.document.properties()["volume_mm3"] - v0) < 1


def test_nl_multi_step(agent):
    t = agent.handle("make a plate 100 x 60 x 10 then add hole diameter 8 at 20,0 through then chamfer 1 then run dfm")
    assert t.route == "nl" and t.verification["failed_calls"] == 0
    assert [f.type for f in agent.ctx.document.features] == ["plate", "hole", "chamfer"]


def test_single_prompt_shaft_27000rpm(agent):
    t = agent.handle("Develop a shaft which can handle 27000 rpm, 7.5 kW, 1.5 kg impeller, 4140 steel. "
                     "Simulate, DFM, drawing with GD&T and G-code")
    assert t.route == "template" and t.verification["ok"], t.answer
    tools = [r.tool for r in agent.ctx.log]
    for needed in ("synthesize_shaft", "shaft_analysis", "modal_shaft", "run_dfm", "make_drawing", "check_standards",
                   "export_drawing", "plan_route", "generate_gcode", "design_report"):
        assert needed in tools
    sim = next(r for r in agent.ctx.log if r.tool == "shaft_analysis").data
    assert sim["pass"] and sim["critical_speeds_rpm"][0] > 1.25 * 27000
    assert agent.ctx.document.material == "AISI_4140"
    kinds = {a.kind for a in agent.ctx.artifacts}
    assert {"svg", "dxf", "gcode", "html"} <= kinds
    dw = agent.ctx.document.meta["_drawing_summary"]
    assert set(dw["datums"]) == {"A", "B"} and any(g["symbol"] == "circular_runout" for g in dw["gdt_frames"])


def test_fea_and_thermal(agent):
    agent.handle("box 100 20 10")
    t = agent.handle("fea fixed=xmin load_region=xmax force_n=[0,0,-100]")
    r = agent.ctx.log[-1]
    assert r.ok and r.data["max_disp_mm"] > 0
    # cantilever tip deflection FL³/3EI ≈ 100·100³/(3·205e3·1666.7) = 0.0976 mm (voxel FE is stiffer/softer ±40%)
    assert 0.05 < r.data["max_disp_mm"] < 0.2
    agent.handle("thermal heat_w=10 heat_region=xmin sink_region=xmax sink_temp_c=20 h_conv=0")
    th = agent.ctx.log[-1].data
    assert th["T_max_c"] > 20


def test_gcode_backplot(agent):
    agent.handle("Develop a shaft which can handle 6000 rpm, 3 kW, 4 kg rotor")
    nc = [a for a in agent.ctx.artifacts if a.kind == "gcode" and "turning" in a.title]
    assert nc
    from arcloop_cad.cam.gcode import backplot
    code = open(nc[0].path).read()
    assert "G71" in code and "M30" in code
    assert backplot(code, lathe=True)["issues"] == []


def test_mcp_server_lists_and_calls():
    p = subprocess.run([sys.executable, "-m", "arcloop_cad.mcp_server"], input="\n".join([
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
        json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "iso_fit", "arguments": {"diameter": 20, "hole": "H7", "shaft": "h6"}}}),
    ]) + "\n", capture_output=True, text=True, timeout=120)
    lines = [json.loads(x) for x in p.stdout.splitlines()]
    assert lines[0]["result"]["serverInfo"]["name"] == "arcloop-cad"
    assert len(lines[1]["result"]["tools"]) > 60
    assert json.loads(lines[2]["result"]["content"][0]["text"])["ok"]
