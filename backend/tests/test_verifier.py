"""Verification gate acceptance tests (PLAN M1). OCCT only — no runout, no LLM."""

import pytest

from app.cad import runout_adapter
from app.cad.runner import build_all, build_part
from app.cad.verifier import verify
from app.models.events import ConflictType, Severity
from app.spec.store import SpecStore

from .conftest import add_part, load_ws_spec

# A plate bolted onto if_top_deck_front: sits on z = 40, clearance holes on the contract
# positions, screws from above with driver-access cylinders.
LIDAR_PLATE = """
    from build123d import Box, Pos
    from lib.fasteners import screw
    from lib.spec_loader import interface

    T = 5.0

    def build(spec):
        itf = interface(spec, "if_top_deck_front")
        z = itf["geometry"]["plane_z_mm"]
        plate = Pos(60, 0, z + T / 2) * Box(60, 70, T)
        clearances = []
        for h in itf["geometry"]["holes"]:
            s = screw(spec, h["thread"], (h["x"], h["y"], z + T), h["access_dir"])
            plate -= s.clearance_hole(depth=T)
            clearances.append(s.driver_access)
        ghost = Pos(60, 0, z + 17.5) * Box(60, 70, 35)
        return {"solid": plate, "ghost": ghost, "tool_clearances": clearances}
"""
LIDAR_NOTE = """
    ---
    id: lidar_plate
    kind: part
    rev: 1
    owner: lidar
    depends_on: [chassis_base]
    interfaces: [if_top_deck_front]
    ---
    LiDAR base plate on [[if_top_deck_front]].
"""


@pytest.fixture(autouse=True)
def _shared_cache(shared_build_root):
    global BUILD_ROOT
    BUILD_ROOT = shared_build_root


BUILD_ROOT = None


def _verify(ws, out, parts=None, **kw):
    builds = build_all(ws, BUILD_ROOT, parts=parts)
    return verify(builds, load_ws_spec(ws), out / "gate", **kw), builds


def _types(result):
    return sorted(c.type.value for c in result.conflicts)


# ----------------------------------------------------------------------------- PLAN M1 accept


def test_overlapping_boxes_report_volume_centroid_and_yielder(workspace, tmp_path):
    add_part(workspace, "box_a", """
        from build123d import Box, Pos
        def build(spec):
            return {"solid": Pos(0, 0, 200) * Box(20, 20, 20)}
    """)
    add_part(workspace, "box_b", """
        from build123d import Box, Pos
        def build(spec):
            return {"solid": Pos(25, 0, 200) * Box(40, 20, 20)}
    """)
    result, _ = _verify(workspace, tmp_path, parts=["box_a", "box_b"],
                        asset_url=lambda p: f"/assets/gate/{p.name}")
    assert not result.passed and result.engine == "occt"
    (c,) = result.conflicts
    assert c.type == ConflictType.solid_clash and (c.part_a, c.part_b) == ("box_a", "box_b")
    assert c.volume_mm3 == pytest.approx(2000.0, rel=0.01)  # 5 x 20 x 20
    assert c.centroid == pytest.approx([7.5, 0.0, 200.0], abs=1e-3)
    assert c.bbox.min == pytest.approx([5, -10, 190]) and c.bbox.max == pytest.approx([10, 10, 210])
    # box_b loses a smaller fraction of its own volume (2000/16000 < 2000/8000) → it yields
    assert c.suggested_yielder == "box_b" and c.auto_resolvable
    assert c.clash_mesh_url == "/assets/gate/clash__box_a__box_b.glb"
    assert (tmp_path / "gate" / "clash__box_a__box_b.glb").is_file()


def test_touching_parts_sharing_an_interface_pass(workspace, tmp_path):
    add_part(workspace, "lidar_plate", LIDAR_PLATE, LIDAR_NOTE)
    SpecStore(workspace / "spec").write("if_top_deck_front", {"dependents": ["lidar_plate"]})
    result, builds = _verify(workspace, tmp_path)
    assert all(b.ok for b in builds.values())
    assert result.passed and result.conflicts == [], [c.message for c in result.conflicts]


def test_screw_clearance_blocked_by_plate(workspace, tmp_path):
    add_part(workspace, "lidar_plate", LIDAR_PLATE, LIDAR_NOTE)
    add_part(workspace, "roof", """
        from build123d import Box, Pos
        def build(spec):
            return {"solid": Pos(60, 0, 81.5) * Box(40, 80, 3)}
    """)
    result, _ = _verify(workspace, tmp_path)
    assert not result.passed
    blocked = [c for c in result.conflicts if c.type == ConflictType.tool_access_blocked]
    assert len(blocked) == 2 and len(result.conflicts) == 2
    for c in blocked:
        assert (c.part_a, c.part_b) == ("roof", "lidar_plate")
        assert c.severity == Severity.error and c.volume_mm3 > 0
        assert 80 <= c.centroid[2] <= 83


def test_spec_diff_reports_changed_fields_and_affected_parts(workspace):
    store = SpecStore(workspace / "spec")
    store.create("part", "lidar_mount", {"owner": "lidar", "depends_on": ["chassis_base"]}, "")
    store.create("part", "side_cover", {"owner": "cover", "depends_on": []}, "")
    store.create("part", "battery_box", {"owner": "battery", "depends_on": ["chassis_base"]},
                 "")
    store.create("part", "lidar_cable", {"owner": "lidar", "depends_on": ["lidar_mount"]}, "")
    store.write("if_top_deck_front", {"dependents": ["lidar_mount", "side_cover"]})

    diff = store.write("if_top_deck_front", {"geometry.holes[0].x": 70,
                                             "geometry.holes[1].x": 70})
    assert [(c.note, c.field, c.old, c.new) for c in diff.changes] == [
        ("if_top_deck_front", "geometry.holes[0].x", 60, 70),
        ("if_top_deck_front", "geometry.holes[1].x", 60, 70),
    ]
    # owner + dependents + transitive depends_on from the dependents (lidar_cable →
    # lidar_mount). Not battery_box or the wheels, although they depend on chassis_base:
    # the owner does not propagate (demo step 6).
    assert diff.affected_parts == ["chassis_base", "lidar_cable", "lidar_mount", "side_cover"]


# ----------------------------------------------------------------------------- other checks


def test_keepout_violation(workspace, tmp_path):
    """A fender 2 mm too low above the rear-left tyre enters the wheel envelope."""
    add_part(workspace, "fender", """
        from build123d import Box, Pos
        def build(spec):
            return {"solid": Pos(-95, 121, 87) * Box(20, 20, 2)}  # z 86..88, tyre top at 84
    """)
    result, _ = _verify(workspace, tmp_path)
    (c,) = result.conflicts
    assert c.type == ConflictType.keepout_violation and c.severity == Severity.error
    assert (c.part_a, c.part_b) == ("fender", "wheels")
    assert c.volume_mm3 == pytest.approx(20 * 20 * 2, rel=0.01)
    assert "ko_wheels[0]" in c.message


def test_keepout_exempt_parts_and_template_robot_pass(workspace, tmp_path):
    """The hubs live inside the wheel envelope by design (exempt); the base robot is clean."""
    result, builds = _verify(workspace, tmp_path)
    assert set(builds) == {"chassis_base", "wheel_hubs", "wheels"}
    assert result.passed and result.conflicts == []


def test_dependent_covering_a_moved_hole_is_a_contract_mismatch(workspace, tmp_path):
    """The demo's spec change: holes move to x = 70; a plate still drilled at x = 60 covers
    them."""
    stale = LIDAR_PLATE.replace('for h in itf["geometry"]["holes"]:',
                                'for h in [{**h, "x": 60} for h in itf["geometry"]["holes"]]:')
    add_part(workspace, "lidar_plate", stale, LIDAR_NOTE)
    store = SpecStore(workspace / "spec")
    store.write("if_top_deck_front", {"dependents": ["lidar_plate"]})
    store.write("if_top_deck_front", {"geometry.holes[0].x": 70, "geometry.holes[1].x": 70})
    result, _ = _verify(workspace, tmp_path)
    mismatches = [c for c in result.conflicts if c.type == ConflictType.contract_mismatch]
    assert {c.part_a for c in mismatches} == {"lidar_plate"} and len(mismatches) == 2
    assert all("covers the hole" in c.message and "rev 3" in c.message for c in mismatches)


def test_owner_without_contract_holes_is_a_contract_mismatch(workspace, tmp_path):
    add_part(workspace, "chassis_base", """
        from build123d import Box, Pos
        def build(spec):
            return {"solid": Pos(0, 0, 37.5) * Box(300, 200, 5)}
    """)
    result, _ = _verify(workspace, tmp_path)
    assert _types(result) == ["contract_mismatch"] * 4
    assert all("has no hole" in c.message for c in result.conflicts)


def test_locked_interface_owner_keeps_its_geometry(workspace, tmp_path):
    add_part(workspace, "sunk_box", """
        from build123d import Box, Pos
        def build(spec):
            return {"solid": Pos(-20, 0, 40) * Box(400, 20, 4)}  # 2 mm into the deck
    """)
    result, _ = _verify(workspace, tmp_path)
    clash = next(c for c in result.conflicts if c.type == ConflictType.solid_clash)
    assert clash.suggested_yielder == "sunk_box"  # chassis owns locked interfaces


def test_build_error_is_reported_and_fails_the_gate(workspace, tmp_path):
    add_part(workspace, "broken", "def build(spec):\n    raise ValueError('bad fillet')\n")
    result, _ = _verify(workspace, tmp_path)
    (c,) = result.conflicts
    assert c.type == ConflictType.build_error and "bad fillet" in c.message
    assert not result.passed


def test_neighbour_pairs_from_ghosts(workspace, tmp_path):
    add_part(workspace, "lidar_plate", LIDAR_PLATE, LIDAR_NOTE)
    add_part(workspace, "cover", """
        from build123d import Box, Pos
        def build(spec):
            return {"solid": Pos(0, 86.5, 70) * Box(200, 3, 60),
                    "ghost": Pos(0, 86.5, 70) * Box(200, 3, 60)}
    """)
    add_part(workspace, "battery", """
        from build123d import Box, Pos
        def build(spec):
            g = Pos(-90, 0, 65) * Box(80, 80, 50)
            return {"solid": g, "ghost": g}
    """)
    builds = build_all(workspace, BUILD_ROOT, parts=["lidar_plate", "cover", "battery"])
    result = verify(builds, load_ws_spec(workspace), tmp_path / "gate",
                    neighbour_margin_mm=60)  # lidar ghost ↔ cover gap is exactly 50 mm
    pairs = {(a, b) for a, b, _ in result.neighbours}
    assert pairs == {("cover", "lidar_plate"), ("battery", "cover")}
    d = {(a, b): dist for a, b, dist in result.neighbours}
    assert d[("cover", "lidar_plate")] == pytest.approx(85 - 35, abs=1e-6)


@pytest.mark.skipif(not runout_adapter.available(), reason="runout extra not installed")
def test_runout_engine_gives_the_same_report(workspace, tmp_path):
    add_part(workspace, "box_a", """
        from build123d import Box, Pos
        def build(spec):
            return {"solid": Pos(0, 0, 200) * Box(20, 20, 20)}
    """)
    add_part(workspace, "box_b", """
        from build123d import Box, Pos
        def build(spec):
            return {"solid": Pos(25, 0, 200) * Box(40, 20, 20)}
    """)
    builds = build_all(workspace, BUILD_ROOT, parts=["box_a", "box_b"])
    spec = load_ws_spec(workspace)
    occt = verify(builds, spec, tmp_path / "g1")
    gpu = verify(builds, spec, tmp_path / "g2", use_runout=True)
    assert gpu.engine == "runout"
    assert [(c.id, c.volume_mm3) for c in gpu.conflicts] == \
        [(c.id, c.volume_mm3) for c in occt.conflicts]


def test_cached_builds_are_reused_by_the_gate(workspace, tmp_path):
    build_part(workspace, "chassis_base", BUILD_ROOT)
    result, builds = _verify(workspace, tmp_path)
    assert builds["chassis_base"].cached and result.passed


def test_bookkeeping_spec_changes_do_not_invalidate_builds(workspace):
    """Adding part notes or dependents must not rebuild the (slow) template parts."""
    from app.cad.runner import cache_key

    before = cache_key(workspace, "chassis_base")
    store = SpecStore(workspace / "spec")
    store.create("part", "lidar_mount", {"owner": "lidar", "depends_on": ["chassis_base"]}, "x")
    store.write("if_top_deck_front", {"dependents": ["lidar_mount"]})
    assert cache_key(workspace, "chassis_base") == before
    store.write("if_top_deck_front", {"geometry.holes[0].x": 85})
    assert cache_key(workspace, "chassis_base") != before


# The plate of LIDAR_PLATE with something of its own next to / above its two screws (y = ±25).
OWN_SCREW_PART = """
    from build123d import Box, Cylinder, Pos
    from lib.fasteners import screw
    from lib.spec_loader import interface

    T = 8.0

    def build(spec):
        itf = interface(spec, "if_top_deck_front")
        z = itf["geometry"]["plane_z_mm"]
        plate = Pos(60, 0, z + T / 2) * Box(60, 70, T)
        clearances, extra = [], {{}}
        for h in itf["geometry"]["holes"]:
            sink = {sink}  # head this far below the top face, in a counterbore
            s = screw(spec, h["thread"], (h["x"], h["y"], z + T - sink - 3.0), h["access_dir"])
            plate -= s.clearance_hole(depth=T - sink - 3.0)
            if sink:
                plate -= Pos(h["x"], h["y"], z + T - (sink + 3.0) / 2) * Cylinder(3.25, sink + 3.0)
            clearances.append(s.driver_access)
        {extra}
        return {{"solid": plate, "tool_clearances": clearances, **extra}}
"""


@pytest.mark.parametrize(("name", "sink", "extra", "blocked"), [
    # a side wall 1.5 mm beside the screw axis: the driver cannot get in (the battery cage)
    ("own_wall", 0.0, ('plate += Pos(60, 28.5, z + T + 12.5) * Box(60, 3, 25)\n        '
                      'plate += Pos(60, -28.5, z + T + 12.5) * Box(60, 3, 25)'), 2),
    # head sunk 5 mm in a Ø6.5 counterbore: the slim bit fits (the old Ø8 cylinder did not)
    ("own_counterbore", 5.0, "", 0),
    # a board carried above the screws goes in after the part is screwed down
    ("own_component", 0.0, 'extra["components"] = [Pos(60, 0, z + T + 6) * Box(56, 70, 2)]', 0),
])
def test_a_part_must_not_block_its_own_screws(workspace, tmp_path, name, sink, extra, blocked):
    add_part(workspace, name, OWN_SCREW_PART.format(sink=sink, extra=extra),
             LIDAR_NOTE.replace("lidar_plate", name))
    SpecStore(workspace / "spec").write("if_top_deck_front", {"dependents": [name]})
    result, builds = _verify(workspace, tmp_path)
    assert builds[name].ok, builds[name].error
    own = [c for c in result.conflicts if c.type == ConflictType.tool_access_blocked]
    assert len(own) == blocked, [c.message for c in result.conflicts]
    for c in own:
        assert c.severity == Severity.error and c.part_a == c.part_b == name
        assert "its own screw" in c.message
    assert result.passed == (blocked == 0)


# A tray resting on LIDAR_PLATE (top at z = 45) over both plate screws.
TRAY = """
    from build123d import Box, Pos
    def build(spec):
        out = {{"solid": Pos(60, 0, 45 + {gap} + 5) * Box(50, 70, 10)}}
        if {mounts!r}:
            out["mounts_on"] = {mounts!r}
        return out
"""


@pytest.mark.parametrize(("gap", "mounts", "hood", "blocked", "note"), [
    (0.0, [], False, 2, None),  # no declaration: it must leave the plate's screws reachable
    (0.0, ["lidar_plate"], False, 0, "tray covers lidar_plate screw #0: allowed"),
    (3.0, ["lidar_plate"], False, 2, "tray: mounts_on lidar_plate ignored (they do not touch)"),
    # a hood on the tray is fitted after the plate too (transitively)
    (0.0, ["lidar_plate"], True, 0, "hood covers lidar_plate screw #0: allowed"),
])
def test_parts_fitted_later_may_cover_the_screws_they_mount_on(
        workspace, tmp_path, gap, mounts, hood, blocked, note):
    add_part(workspace, "lidar_plate", LIDAR_PLATE, LIDAR_NOTE)
    SpecStore(workspace / "spec").write("if_top_deck_front", {"dependents": ["lidar_plate"]})
    add_part(workspace, "tray", TRAY.format(gap=gap, mounts=mounts))
    if hood:
        add_part(workspace, "hood", """
            from build123d import Box, Pos
            def build(spec):
                return {"solid": Pos(60, 0, 55 + 10) * Box(50, 70, 20), "mounts_on": ["tray"]}
        """)
    result, builds = _verify(workspace, tmp_path)
    assert all(b.ok for b in builds.values()), [b.error for b in builds.values()]
    tool = [c for c in result.conflicts if c.type == ConflictType.tool_access_blocked]
    assert len(tool) == blocked, [c.message for c in result.conflicts]
    assert result.passed == (blocked == 0)
    if note:
        assert any(n.startswith(note) for n in result.notes), result.notes
