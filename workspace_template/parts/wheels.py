"""wheels: four treaded rubber tyres (template-owned COTS dummy)."""

from build123d import Box, Compound, Cylinder, GeomType, Pos, Rot
from lib.shapes import soft_fillet

R_OUT, R_IN, WIDTH = 42.0, 30.0, 28.0
WHEEL_X, WHEEL_Y, AXLE_Z = 95.0, 121.0, 42.0
TREAD_N, TREAD_DEPTH, TREAD_W = 32, 2.2, 3.2


def tyre():
    """One tyre at the origin, axle along Y."""
    t = Cylinder(R_OUT, WIDTH) - Cylinder(R_IN, WIDTH + 1)  # axis Z
    outer_rims = [e for e in t.edges().filter_by(GeomType.CIRCLE) if e.radius > R_OUT - 0.1]
    t = soft_fillet(t, outer_rims, 6.0)
    grooves = None
    for i in range(TREAD_N):
        g = Rot(0, 0, i * 360 / TREAD_N) * (Pos(R_OUT, 0, 0) * Box(2 * TREAD_DEPTH, TREAD_W,
                                                                     WIDTH - 9))
        grooves = g if grooves is None else grooves + g
    t -= grooves
    return Rot(90, 0, 0) * t  # axis Z -> axis Y


def build(spec: dict) -> dict:
    one = tyre()
    tyres = [Pos(x, y, AXLE_Z) * one for x in (-WHEEL_X, WHEEL_X) for y in (-WHEEL_Y, WHEEL_Y)]
    ghosts = [Pos(x, y, AXLE_Z) * (Rot(90, 0, 0) * Cylinder(R_OUT, WIDTH))
              for x in (-WHEEL_X, WHEEL_X) for y in (-WHEEL_Y, WHEEL_Y)]
    return {"solid": Compound(tyres), "ghost": Compound(ghosts)}
