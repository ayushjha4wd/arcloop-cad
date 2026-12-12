"""Sketcher, picking, import, assemblies, measure, sections, drawing editor."""
import math

import pytest

from arcloop_cad.kernel.assembly import Assembly
from arcloop_cad.kernel.document import Document
from arcloop_cad.kernel.sketch import Sketch
from arcloop_cad.orchestrator.agent import CADAgent


@pytest.fixture
def agent(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCLOOP_RUNTIME", "stub")
    return CADAgent(tmp_path, runtime="stub")


def run(agent, *cmds):
    for c in cmds:
        t = agent.handle(c)
        assert "failed" not in t.answer, f"{c}: {t.answer}"
    return agent.ctx.log[-1]


# ---------------------------------------------------------------- sketcher
def test_solver_snaps_sloppy_rectangle_exactly():
    s = Sketch()
    ls = s.rect(0, 0, 61.3, 38.7)
    s.constrain("fix", [s.entities[ls[0]]["p"]], [0, 0])
    s.constrain("length", [ls[0]], 80)
    s.constrain("length", [ls[1]], 50)
    r = s.solve()
    assert r["fully_constrained"] and r["max_residual"] < 1e-9
    xs = sorted({round(p[0], 9) for p in s.points.values()})
    assert xs == [0, 80]


def test_tangent_perpendicular_angle_and_conflict():
    s = Sketch()
    a = s.line((0, 0), (40, 3))
    b = s.line((40, 3), (42, 30))
    s.constrain("horizontal", [a])
    s.constrain("perpendicular", [a, b])
    c = s.circle((20, 15), 4)
    s.constrain("tangent", [a, c])
    assert s.solve()["ok"]
    e = s.entities[c]
    assert abs(abs(s.points[e["c"]][1] - s.points[s.entities[a]["p"]][1]) - e["r"]) < 1e-6
    s.constrain("angle", [a, b], 45)               # conflicts with perpendicular
    assert not s.solve()["ok"]


def test_nested_profile_area_and_slot_loop():
    s = Sketch()
    s.rect(0, 0, 60, 40)
    s.circle((30, 20), 10)
    assert abs(s.profile_area() - (2400 - math.pi * 100)) < 2.0   # 64-gon approximation
    t = Sketch()
    t.line((0, 0), (40, 0)); t.arc((40, 5), (40, 0), (40, 10)); t.line((40, 10), (0, 10)); t.arc((0, 5), (0, 10), (0, 0))
    assert len(t.loops()) == 1 and abs(t.profile_area() - (400 + math.pi * 25)) < 1.0


def test_sketch_tools_end_to_end(agent):
    run(agent, "sketch_new XY", "sketch_rect 0 0 70 45", "constrain fix p1 0 0", "constrain length l3 80",
        "constrain length l5 50")
    assert agent.ctx.log[-1].data["solve"]["fully_constrained"]
    cid = run(agent, "sketch_circle 40 25 8").data
    circ = [k for k, e in cid["entities"].items() if e["type"] == "circle"][0]
    run(agent, f"constrain diameter {circ} 16", "sketch_finish extrude 20")
    assert abs(agent.ctx.document.properties()["volume_mm3"] - (4000 - math.pi * 64) * 20) < 0.5
    # dimension-driven edit of the stored sketch
    run(agent, "sketch_edit f1")
    dims = [c for c in agent.ctx.extras["sketch"].constraints if c["type"] == "length" and c["value"] == 80]
    run(agent, f"sketch_set_dimension {dims[0]['id']} 100", "sketch_finish")
    assert abs(agent.ctx.document.properties()["volume_mm3"] - (5000 - math.pi * 64) * 20) < 0.5


def test_sketch_revolve(agent):
    run(agent, "sketch_new XZ", "sketch_polyline points=[[0,0],[10,0],[10,30],[0,30]]", "sketch_finish revolve angle=360 axis=V")
    assert abs(agent.ctx.document.properties()["volume_mm3"] - math.pi * 100 * 30) < 0.5


# ---------------------------------------------------------------- picking & placement
def test_pick_face_hole_and_selected_edge_fillet(agent):
    run(agent, "box 80 50 20")
    faces = run(agent, "list_faces").data
    top = [f["id"] for f in faces["faces"] if f["normal"][2] > 0.9][0]
    v0 = agent.ctx.document.properties()["volume_mm3"]
    run(agent, f"hole_on_face face={top} diameter=8 depth=10 u=20 v=10")
    assert abs(v0 - agent.ctx.document.properties()["volume_mm3"] - math.pi * 16 * 10) < 0.5
    edges = run(agent, "list_faces").data["edges"]
    vert = [e["id"] for e in edges if e["type"] == "LINE" and abs(e["mid"][2] - 10) < 1e-6][:2]
    v1 = agent.ctx.document.properties()["volume_mm3"]
    run(agent, f"fillet_selected edges={vert} radius=5")
    assert abs(v1 - agent.ctx.document.properties()["volume_mm3"] - 2 * (25 - math.pi * 25 / 4) * 20) < 0.5
    run(agent, f"sketch_new face={top}", "sketch_circle -25 -10 4", "sketch_finish cut 5")
    assert agent.ctx.document.features[-1].params["op"] == "cut"


def test_positioned_bodies_and_cut(agent):
    run(agent, "box 40 40 10", "cylinder 10 30 at=[0,0,-5] op=cut", "box 10 10 10 at=[15,15,10]")
    assert abs(agent.ctx.document.properties()["volume_mm3"] - (16000 - math.pi * 25 * 10 + 1000)) < 0.5


# ---------------------------------------------------------------- import
def test_import_step_stl_dxf(agent, tmp_path):
    import ezdxf
    run(agent, "box 30 20 10", "hole 0 0 6 10 through=true", "export_model fmt=step filename=a.step",
        "export_model fmt=stl filename=a.stl")
    v = agent.ctx.document.properties()["volume_mm3"]
    for f in ("a.step", "a.stl"):
        run(agent, "new_document name=I", f"import_file {tmp_path / f}")
        assert abs(agent.ctx.document.properties()["volume_mm3"] - v) / v < 0.002
    d = ezdxf.new(); m = d.modelspace()
    m.add_lwpolyline([(0, 0), (50, 0), (50, 30), (0, 30)], close=True); m.add_circle((25, 15), 5)
    d.saveas(tmp_path / "p.dxf")
    run(agent, "new_document name=D", f"import_file {tmp_path / 'p.dxf'}", "sketch_finish extrude 4")
    assert abs(agent.ctx.document.properties()["volume_mm3"] - (1500 - math.pi * 25) * 4) < 0.5


# ---------------------------------------------------------------- assemblies
def test_assembly_mates_interference_bom(tmp_path):
    pl = Document(name="Plate"); pl.add("plate", {"length": 80, "width": 50, "thickness": 10})
    pl.add("hole", {"x": 20, "y": 0, "diameter": 10, "depth": 10, "through": True})
    pin = Document(name="Pin"); pin.add("cylinder", {"diameter": 10, "height": 30})
    A = Assembly(); a = A.add(pl); b = A.add(pin, pose=[50, 30, 40, 20, 10, 0])
    fa, fb = pl.shape().val().Faces(), pin.shape().val().Faces()
    hole = next(i for i, f in enumerate(fa) if f.geomType() == "CYLINDER")
    bot = next(i for i, f in enumerate(fa) if f.geomType() == "PLANE" and abs(f.Center().z) < 1e-6)
    pc = next(i for i, f in enumerate(fb) if f.geomType() == "CYLINDER")
    pb = next(i for i, f in enumerate(fb) if f.geomType() == "PLANE" and abs(f.Center().z) < 1e-6)
    A.mate("concentric", (a.id, hole), (b.id, pc)); A.mate("coincident", (a.id, bot), (b.id, pb), flip=True)
    s = A.solve()
    assert s["ok"] and abs(b.pose[0] - 20) < 1e-4 and abs(b.pose[1]) < 1e-4 and abs(b.pose[2]) < 1e-4
    assert A.interference() == []
    pin.edit("f1", diameter=12)
    assert abs(A.interference()[0]["volume_mm3"] - math.pi * (36 - 25) * 10) < 0.1
    assert [r["qty"] for r in A.bom()] == [1, 1]
    A.export_step(str(tmp_path / "a.step"))
    assert (tmp_path / "a.step").stat().st_size > 1000


# ---------------------------------------------------------------- measure / section / drawing editor
def test_measure_section_and_drawing_editor(agent):
    run(agent, "box 80 50 20", "hole 20 0 10 20 through=true")
    f = run(agent, "list_faces").data["faces"]
    top = next(x["id"] for x in f if x["normal"][2] > 0.9); bot = next(x["id"] for x in f if x["normal"][2] < -0.9)
    cyl = next(x["id"] for x in f if x["type"] == "CYLINDER")
    assert run(agent, f"measure f{top} f{bot}").data["plane_gap_mm"] == 20
    assert run(agent, f"measure f{cyl}").data["a"]["diameter_mm"] == 10
    run(agent, "drawing")
    assert abs(run(agent, "section XZ offset=0").data["area_mm2"] - (80 * 20 - 10 * 20)) < 0.01
    dw = agent.ctx.document.meta["_drawing_obj"]
    assert "section_A" in dw.views and dw.views["section_A"].hatch
    d0 = dw.dims[0]
    off = d0.offset
    run(agent, f"drawing_move {d0.id} 0 -6")
    assert d0.offset == off + 6
    g = dw.gdt[0].id
    run(agent, f"drawing_edit {g} tolerance=0.05", f"drawing_delete {d0.id}")
    assert dw.find(g).tol == 0.05 and dw.find(d0.id) is None
    t = agent.handle("drawing_edit DAT1 letter=I")
    assert "not permitted" in t.answer
