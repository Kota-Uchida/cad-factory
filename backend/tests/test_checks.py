"""Engineering checks (DESIGN §6.1): floating parts, tip-over, wall thickness, overhangs."""

from __future__ import annotations

import json
import math

import pytest
from build123d import Box, Pos
from fastapi.testclient import TestClient

from app.cad.checks import floating_parts, run_checks
from app.cad.runner import PartGeometry, build_part, load_geometry
from app.config import Settings
from app.main import create_app
from app.models import EventAdapter

from .conftest import add_part, make_workspace

PROJECT = {
    "min_wall_mm": 2.0,
    "density_g_cm3": 1.0,
    "default_material": "pla",
    "materials": {"pla": {"density_g_cm3": 1.0}, "steel": {"density_g_cm3": 8.0}},
}


def box(lo, hi, name="p"):
    size = [h - l for l, h in zip(lo, hi, strict=True)]
    centre = [(h + l) / 2 for l, h in zip(lo, hi, strict=True)]
    return Pos(*centre) * Box(*size)


def geoms(**shapes) -> dict[str, PartGeometry]:
    return {p: PartGeometry(p, s, key=f"test-{p}-{id(s)}") for p, s in shapes.items()}


def spec(parts=None, **project):
    return {"project": {**PROJECT, **project}, "parts": parts or {}}


def kinds(findings):
    return sorted((f.check.value, f.part) for f in findings)


def test_floating_follows_contacts_from_the_ground():
    g = geoms(base=box((-50, -50, 0), (50, 50, 10)),
              post=box((-5, -5, 10), (5, 5, 40)),           # on the base
              axle=box((-5, -5, 40.2), (5, 5, 50)),         # 0.2 mm slip fit: attached
              lost=box((60, 60, 20), (70, 70, 30)))         # touches nothing
    floating, ground = floating_parts(g)
    assert floating == ["lost"] and ground == 0


def test_tip_angle_of_a_column_and_its_direction():
    # 40 x 40 x 100 column standing on the ground: tips at atan(20 / 50)
    f, mass, _ = run_checks(geoms(col=box((-20, -20, 0), (20, 20, 100))), spec(), set())
    assert mass.tip_angle_deg == pytest.approx(math.degrees(math.atan2(20, 50)), abs=0.2)
    assert len(mass.support_polygon) == 4 and mass.ground_z == 0
    assert kinds(f) == []
    # a heavy steel block on the front (+X) moves the CoG forward: it tips forward first
    g = geoms(col=box((-20, -20, 0), (20, 20, 100)), weight=box((20, -10, 80), (40, 10, 100)))
    f, mass, _ = run_checks(g, spec({"weight": {"material": "steel"}}), set())
    assert mass.tip_direction == "forward"
    assert mass.parts[1].part == "weight" and mass.parts[1].mass_g == pytest.approx(64.0)
    assert mass.cog[0] > 0


def test_falls_over_is_an_error_and_low_angle_a_warning():
    # a heavy arm sticking far out beyond a small foot: the CoG is outside the support
    g = geoms(foot=box((-10, -10, 0), (10, 10, 10)), arm=box((10, -10, 2), (200, 10, 10)))
    f, mass, _ = run_checks(g, spec(), set())
    stab = [x for x in f if x.check == "stability"]
    assert mass.tip_angle_deg < 0 and stab[0].severity == "error"
    assert "toward the centre" in stab[0].fix_prompt
    # a slim column: stands, but tips on a gentle slope
    f, mass, _ = run_checks(geoms(col=box((-5, -5, 0), (5, 5, 100))), spec(), set())
    stab = [x for x in f if x.check == "stability"]
    assert 0 < mass.tip_angle_deg < 15 and stab[0].severity == "warning"


def test_thin_wall_only_for_owned_parts_and_not_for_components():
    plate = box((0, 0, 0), (60, 60, 1.0))  # 1 mm plate, min_wall 2 mm
    g = geoms(plate=plate)
    f, _, _ = run_checks(g, spec(), set())
    assert kinds(f) == []  # template part: not checked
    f, _, _ = run_checks(g, spec(), {"plate"})
    wall = [x for x in f if x.check == "wall_thickness"]
    assert wall and wall[0].value == pytest.approx(1.0, abs=0.05) and wall[0].limit == 2.0
    assert "at least 2.0 mm" in wall[0].fix_prompt
    # the same thin plate as a bought component (a board) on a thick base is not flagged
    base = box((0, 0, 0), (60, 60, 5))
    board = box((5, 5, 5), (55, 55, 6.6))
    g = {"mount": PartGeometry("mount", base.fuse(board), components=[board], key="mount-c")}
    f, _, _ = run_checks(g, spec(), {"mount"})
    assert [x for x in f if x.check == "wall_thickness"] == []


def test_overhang_picks_the_best_orientation():
    # an L bracket prints flat without supports; a 3D cross has overhangs in every orientation
    ell = box((0, 0, 0), (40, 10, 5)).fuse(box((0, 0, 0), (5, 10, 40)))
    f, _, _ = run_checks(geoms(ell=ell), spec(), {"ell"})
    assert [x for x in f if x.check == "overhang"] == []
    cross = (box((-30, -5, -5), (30, 5, 5)) + box((-5, -30, -5), (5, 30, 5))
             + box((-5, -5, -30), (5, 5, 30)))
    f, _, _ = run_checks(geoms(cross=cross), spec(), {"cross"})
    over = [x for x in f if x.check == "overhang"]
    assert over and over[0].value > 50 and over[0].location is not None
    # not a printed material: no print check
    f, _, _ = run_checks(geoms(cross=cross), spec({"cross": {"material": "steel"}}), {"cross"})
    assert [x for x in f if x.check == "overhang"] == []


def test_components_are_fused_and_exported(workspace, tmp_path):
    add_part(workspace, "pcb_mount", """
        from build123d import Box, Pos

        def build(spec):
            board = Pos(0, 0, 103.6) * Box(50, 40, 1.6)
            return {"solid": Pos(0, 0, 100) * Box(60, 50, 5.6), "components": [board]}
    """)
    b = build_part(workspace, "pcb_mount", tmp_path / "build")
    assert b.ok, b.error
    g = load_geometry(b)
    assert len(g.components) == 1
    assert g.solid.bounding_box().max.Z == pytest.approx(104.4)


def test_checks_api_and_replay(tmp_path):
    ws = make_workspace(tmp_path / "ws")
    app = create_app(Settings(_env_file=None, openai_api_key="", anthropic_api_key="",
                              llm_provider="mock", workspace_dir=str(ws), auto_checks=False))
    with TestClient(app) as c:
        body = c.post("/api/checks").json()
        assert {"chassis_base", "wheels", "wheel_hubs"} <= set(body["parts"])
        assert [f for f in body["findings"] if f["check"] == "floating"] == []
        mass = body["mass"]
        assert mass["total_mass_g"] > 0 and mass["tip_angle_deg"] > 15
        assert len(mass["support_polygon"]) >= 3
        with c.websocket_connect("/ws/events") as wsock:
            for _ in range(20):
                event = EventAdapter.validate_python(json.loads(wsock.receive_text()))
                if event.type == "checks.report":
                    assert event.result.report_id == body["report_id"]
                    break
            else:
                raise AssertionError("checks.report was not replayed")


def test_part_checks_on_the_demo_pi5_mount(tmp_path):
    """The scripted autonomous fix: v2's standoffs are flagged, v3's are not."""
    import shutil

    from app.agents.demo import mock
    from app.cad.checks import findings_text, part_checks
    from app.cad.runner import build_all
    from app.spec.store import SpecStore

    ws = make_workspace(tmp_path / "ws")
    spec = SpecStore(ws / "spec").build_spec()
    found = {}
    for stage in ("pi5_mount_v2", "pi5_mount_v3"):
        shutil.copy(mock.PARTS / f"{stage}.py", ws / "parts" / "pi5_mount.py")
        builds = build_all(ws, ws / "build")
        geoms = {p: load_geometry(b) for p, b in builds.items()}
        found[stage] = part_checks("pi5_mount", geoms, spec)
    assert [f.id for f in found["pi5_mount_v2"]] == ["wall:pi5_mount"]
    text = findings_text(found["pi5_mount_v2"])
    assert text.startswith("- [warning] pi5_mount: walls down to 1.9 mm")
    assert "Suggested fix: Thicken" in text
    assert found["pi5_mount_v3"] == []


async def test_agents_get_findings_then_are_told_to_stop(tmp_path, monkeypatch):
    from app.agents.orchestrator import Orchestrator, Task, WorkerState
    from app.agents.orchestrator import worker as worker_mod
    from app.events import EventBus
    from app.models.checks import CheckKind, FindingSeverity
    from app.models.checks import Finding as F
    from app.vcs.design_repo import DesignRepo

    from .conftest import TEMPLATE

    repo = DesignRepo(tmp_path / "ws")
    repo.init_from_template(TEMPLATE)
    o = Orchestrator(Settings(_env_file=None, openai_api_key="", anthropic_api_key="",
                              auto_checks=True), EventBus(), repo, tmp_path / "build")
    st = WorkerState(Task("a", "plate", "add", "plate", "", None, "pla_white"))
    thin = F(id="wall:plate", check=CheckKind.wall_thickness, severity=FindingSeverity.warning,
             part="plate", title="plate: walls down to 1.0 mm", detail="thin", fix_prompt="Thicken")
    results = [[thin], [thin], [thin], []]
    monkeypatch.setattr(worker_mod, "part_checks", lambda part, geoms, spec: results.pop(0))
    texts = [await o.checks_for_agent(st) for _ in range(4)]
    assert "Engineering checks (advisory" in texts[0] and "Fix them if you can" in texts[0]
    assert "Fix them if you can" in texts[1]
    assert "stop changing the part" in texts[2]
    assert texts[3] == "\nEngineering checks: no issues."
    o.settings.auto_checks = False
    assert await o.checks_for_agent(st) == ""
