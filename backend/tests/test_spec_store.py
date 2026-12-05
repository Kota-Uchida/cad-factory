"""SpecStore beyond the M1 accept case: writes, no-op writes, search, consistency."""

from app.spec.store import SpecStore

from .conftest import load_ws_spec


def test_write_bumps_rev_and_noop_does_not(workspace):
    store = SpecStore(workspace / "spec")
    calls = []
    store.on_write = lambda paths, msg: calls.append((paths, msg))
    assert store.get("if_top_deck_front").rev == 1
    store.write("if_top_deck_front", {"geometry.plane_z_mm": 41.0})
    assert store.get("if_top_deck_front").rev == 2 and len(calls) == 1
    diff = store.write("if_top_deck_front", {"geometry.plane_z_mm": 41.0})
    assert diff.empty and store.get("if_top_deck_front").rev == 2 and len(calls) == 1


def test_project_change_affects_every_part(workspace):
    store = SpecStore(workspace / "spec")
    store.create("part", "lidar_mount", {"owner": "lidar", "depends_on": []}, "")
    diff = store.write("project", {"min_wall_mm": 2.5})
    assert diff.affected_parts == ["chassis_base", "lidar_mount", "wheel_hubs", "wheels"]


def test_new_note_is_a_change(workspace):
    store = SpecStore(workspace / "spec")
    diff = store.create("keepout", "ko_lidar_fov", {"owner": "lidar_mount", "dependents": [],
                                                    "severity": "hard"}, "FOV cone.")
    assert diff.notes == ["ko_lidar_fov"] and diff.affected_parts == ["lidar_mount"]
    assert (workspace / "spec" / "keepouts" / "ko_lidar_fov.md").exists()


def test_search_ranks_relevant_note_first(workspace):
    hits = SpecStore(workspace / "spec").search("rear deck holes battery")
    assert hits[0][0] == "if_top_deck_rear"


def test_written_notes_round_trip_and_match_the_workspace_loader(workspace):
    store = SpecStore(workspace / "spec")
    store.write("if_top_deck_front", {"geometry.holes[0].x": 65})
    assert store.build_spec() == load_ws_spec(workspace)
    assert store.build_spec()["interfaces"]["if_top_deck_front"]["geometry"]["holes"][0][
        "x"] == 65
    assert "[[chassis_base]]" in store.get("if_top_deck_front").body
    assert store.get("if_top_deck_front").links == {"chassis_base"}
