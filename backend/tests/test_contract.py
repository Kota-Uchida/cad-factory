"""The contract and its fixtures (DESIGN §7.4) stay consistent with the models."""

import itertools
import json
import re

import pytest
import trimesh

from app.config import FIXTURES_DIR, REPO_DIR
from app.models.events import AgentUpdate, AssemblyUpdated, EventAdapter, GateReport
from app.replay import load_fixture
from scripts.export_contract import SCHEMA_PATH, schema_text

FIXTURE = FIXTURES_DIR / "demo_run.jsonl"
PART_ID = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$")


@pytest.fixture(scope="module")
def events():
    return load_fixture(FIXTURE)


def test_schema_is_up_to_date():
    assert SCHEMA_PATH.read_text() == schema_text(), (
        "contract/schema.json is stale: run `uv run python scripts/export_contract.py`"
    )


def test_every_fixture_line_validates_and_round_trips():
    for line in FIXTURE.read_text().splitlines():
        raw = json.loads(line)
        event = EventAdapter.validate_python(raw)
        assert json.loads(event.model_dump_json()) == raw  # all fields present, nothing lost


def test_seq_and_ts_are_monotonic(events):
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    assert all(a.ts <= b.ts for a, b in itertools.pairwise(events))


def _urls(obj):
    if isinstance(obj, dict):
        for v in obj.values():
            yield from _urls(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _urls(v)
    elif isinstance(obj, str) and obj.startswith("/assets/"):
        yield obj


def test_every_referenced_asset_exists(events):
    urls = {u for e in events for u in _urls(e.model_dump(mode="json"))}
    assert urls, "fixture references no assets"
    for url in urls:
        assert (FIXTURES_DIR / "assets" / url.removeprefix("/assets/")).is_file(), url


def test_glb_node_names_follow_convention(events):
    """DESIGN §7.5: <part>__<kind> or clash__<a>__<b>; part IDs are snake_case w/o '__'."""
    for glb in (FIXTURES_DIR / "assets").rglob("*.glb"):
        scene = trimesh.load(glb, force="scene")
        for name in scene.graph.nodes_geometry:
            head, *rest = name.split("__")
            assert rest, f"{glb.name}: {name} has no '__' separator"
            if head == "clash":
                assert len(rest) == 2 and all(PART_ID.match(p) for p in rest), name
            else:
                assert PART_ID.match(head), name
                assert rest[0] in {"solid", "ghost"} or rest[0].startswith(
                    ("keepout_", "tool_clearance_", "feature_")
                ), name


def test_storyline_shape(events):
    """The demo the frontend is built against: clash, repair, pass, merge."""
    types = [e.type for e in events]
    assert types[0] == "assembly.updated" and events[0].run_id is None
    assert types[1] == "run.started" and types[-1] == "run.finished"

    reports = [e for e in events if isinstance(e, GateReport)]
    failed = [r for r in reports if not r.passed]
    assert len(failed) == 1 and failed[0].conflicts[0].type == "solid_clash"
    clash = failed[0].conflicts[0]
    assert (clash.part_a, clash.part_b) == ("lidar_mount", "side_cover")
    # flange (x 45..75, z 40..45, rounded tip) reaching y = 88 into the wall at y 85..88
    assert 300 < clash.volume_mm3 < 450
    assert clash.centroid[0] == pytest.approx(60, abs=0.5)
    assert 85 < clash.centroid[1] < 88 and 40 < clash.centroid[2] < 45
    assert reports[-1].passed and reports[-1].scope == "final"

    statuses = [(e.agent_id, e.status) for e in events if isinstance(e, AgentUpdate)]
    assert ("lidar", "repairing") in statuses
    assert {a for a, s in statuses if s == "merged"} == {"lidar", "cover", "battery"}

    final = [e for e in events if isinstance(e, AssemblyUpdated)][-1]
    assert {p.part for p in final.parts} == {
        "chassis_base", "wheel_hubs", "wheels", "lidar_mount", "side_cover", "battery_box"
    }


def test_generated_ts_exists():
    ts = REPO_DIR / "frontend" / "src" / "contract.ts"
    assert "export type Event =" in ts.read_text()
