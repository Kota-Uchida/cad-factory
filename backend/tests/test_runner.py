"""Part runner: subprocess builds, artifacts, cache, and error reporting (PLAN M1)."""

import pytest

from app.cad.gltf import load_glb_design_frame
from app.cad.runner import build_all, build_part, load_geometry
from app.spec.store import SpecStore

from .conftest import add_part


def test_chassis_builds_to_valid_glb(workspace, tmp_path):
    b = build_part(workspace, "chassis_base", tmp_path / "build")
    assert b.ok, b.error
    assert {"solid.brep", "ghost.brep"} <= set(b.meta["files"])
    assert b.meta["bbox"] == {"min": [-150.0, -100.0, 5.0], "max": [150.0, 100.0, 40.0]}
    assert b.meta["volume_mm3"] == pytest.approx(300 * 200 * 5 + 4 * 40 * 10 * 30, rel=0.001)

    meshes = load_glb_design_frame(b.glb)
    assert set(meshes) == {"chassis_base__solid", "chassis_base__ghost"}
    solid = meshes["chassis_base__solid"].copy()
    solid.merge_vertices()  # faces carry their own vertices (sharp normals); weld to check
    assert solid.is_watertight
    assert solid.volume == pytest.approx(b.meta["volume_mm3"], rel=1e-3)
    assert solid.bounds.ravel().tolist() == pytest.approx([-150, -100, 5, 150, 100, 40], abs=1e-3)  # GLB is float32

    g = load_geometry(b)
    assert g.solid.is_valid and g.ghost is not None


def test_cache_hit_and_spec_change_invalidates(workspace, tmp_path):
    out = tmp_path / "build"
    first = build_part(workspace, "chassis_base", out)
    again = build_part(workspace, "chassis_base", out)
    assert again.cached and again.cache_key == first.cache_key

    SpecStore(workspace / "spec").write("if_top_deck_front", {"geometry.holes[0].x": 70})
    rebuilt = build_part(workspace, "chassis_base", out)
    assert not rebuilt.cached and rebuilt.cache_key != first.cache_key and rebuilt.ok


@pytest.mark.parametrize(
    ("code", "kind", "needle"),
    [
        ("def build(spec):\n    return {'solid': 1 / 0}\n", "exception", "ZeroDivisionError"),
        ("def build(spec):\n    return {'ghost': None}\n", "contract", "'solid'"),
        ("def build(spec)\n    pass\n", "exception", "SyntaxError"),
        (("from build123d import Box\ndef build(spec):\n"
          "    return {'solid': Box(1, 1, 1), 'extra': 1}\n"), "contract", "unknown keys"),
        ("def build(spec):\n    return {'solid': 'box'}\n", "contract", "expected a build123d"),
    ],
)
def test_build_errors_are_reported_verbatim(workspace, tmp_path, code, kind, needle):
    add_part(workspace, "bad_part", code)
    b = build_part(workspace, "bad_part", tmp_path / "build")
    assert not b.ok
    assert b.error["kind"] == kind
    assert needle in b.error["message"] + b.error["traceback"]


def test_timeout(workspace, tmp_path):
    add_part(workspace, "slow_part", "def build(spec):\n    while True:\n        pass\n")
    b = build_part(workspace, "slow_part", tmp_path / "build", timeout_s=5)
    assert not b.ok and b.error["kind"] == "timeout"


def test_build_all_runs_parts_in_parallel(workspace, tmp_path):
    add_part(workspace, "plate", """
        from build123d import Box, Pos
        def build(spec):
            return {"solid": Pos(-100, 0, 42.5) * Box(20, 20, 5)}
    """)
    builds = build_all(workspace, tmp_path / "build")
    assert set(builds) == {"chassis_base", "plate"} and all(b.ok for b in builds.values())
