"""Pick mode feature classification on exact B-rep (regressions from real parts)."""

import pytest

from app.cad.features import pick_feature
from app.cad.runner import build_part

from .conftest import add_part

PLATE = """
from build123d import Axis, Box, Cylinder, Pos, Rot
from lib.shapes import soft_fillet

def stadium(x, z, half_len):
    v = Pos(x, 0, z) * Box(4, 2 * half_len, 4)
    for y in (-half_len, half_len):
        v += Pos(x, y, z) * Rot(0, 90, 0) * Cylinder(2, 4)
    return v

def build(spec):
    # a 3 mm wall in the YZ plane at x = 0..3, like a box wall with vents
    p = Pos(1.5, 0, 50) * Box(3, 60, 60)
    p = soft_fillet(p, p.edges().filter_by(Axis.X), 3)        # rounded edges
    p -= Pos(1.5, 20, 70) * Rot(0, 90, 0) * Cylinder(1.7, 4)  # Ø3.4 hole
    p -= stadium(1.5, 40, 7)    # 18 x 4, stacked 7 mm apart
    p -= stadium(1.5, 47, 10)   # 24 x 4 (longer, between shorter ones)
    p -= stadium(1.5, 54, 7)    # 18 x 4
    return {"solid": p}
"""


@pytest.fixture(scope="module")
def plate(tmp_path_factory):
    from .conftest import make_workspace

    ws = make_workspace(tmp_path_factory.mktemp("feat") / "ws")
    add_part(ws, "plate", PLATE)
    b = build_part(ws, "plate", ws / "build")
    assert b.ok, b.error
    return b, ws


def _pick(plate, point):
    b, ws = plate
    return pick_feature(b, point, None, ws / "build" / "_pick", lambda p: None)


def test_hole(plate):
    r = _pick(plate, [1.5, 21.7, 70])
    assert r["kind"] == "hole" and r["dims"]["diameter"] == pytest.approx(3.4)


@pytest.mark.parametrize(("z", "length"), [(40, 18), (47, 24), (54, 18)])
def test_stacked_slots_are_not_paired_with_neighbours(plate, z, length):
    half = (length - 4) / 2
    r = _pick(plate, [1.5, half + 2, z])  # the rounded end of that slot
    assert r["kind"] == "slot"
    assert r["dims"]["length"] == pytest.approx(length, abs=0.01)
    assert r["center"][2] == pytest.approx(z, abs=0.01)


def test_rounded_edge_is_a_fillet_not_a_hole(plate):
    r = _pick(plate, [1.5, 29.12, 79.12])  # on the R3 edge round at the top +Y corner
    assert r["kind"] == "fillet"


def test_flat_side_is_a_face(plate):
    r = _pick(plate, [3.0, -20, 30])
    assert r["kind"] == "face" and "+X" in r["label"]
