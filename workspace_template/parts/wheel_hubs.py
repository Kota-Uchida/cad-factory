"""wheel_hubs: four hub motors with five-spoke rims and axle stubs (template-owned COTS dummy).

Each hub sits inside a tyre (0.1 mm radial gap) and its axle stub touches the chassis
wheel bracket at |y| = 104.
"""

from build123d import Compound, Cylinder, Pos, Rot
from lib.shapes import box_minmax, soft_fillet

WHEEL_X, WHEEL_Y, AXLE_Z = 95.0, 121.0, 42.0
R_RIM, WIDTH = 29.9, 26.0
BRACKET_FACE_Y = 104.0
SPOKES = 5


def hub():
    """One hub at the origin, axis Z, outer face at +Z."""
    h = Cylinder(R_RIM, WIDTH)
    h = soft_fillet(h, h.edges(), 1.5)
    recess_d = 5.0
    h -= Pos(0, 0, WIDTH / 2 - recess_d / 2 + 0.01) * Cylinder(R_RIM - 4, recess_d)
    spokes = Cylinder(8, recess_d)  # centre cap
    for i in range(SPOKES):
        spokes += Rot(0, 0, i * 360 / SPOKES) * box_minmax((0, -2.5, -recess_d / 2),
                                                          (R_RIM - 3.5, 2.5, recess_d / 2))
    h += Pos(0, 0, WIDTH / 2 - recess_d / 2) * spokes
    for i in range(SPOKES):  # wheel nuts, seated on the spokes (0.1 mm overlap → one solid)
        h += Rot(0, 0, i * 360 / SPOKES) * Pos(12, 0, WIDTH / 2 + 0.4) * Cylinder(1.8, 1)
    return h


def build(spec: dict) -> dict:
    one = hub()
    parts, ghosts = [], []
    for x in (-WHEEL_X, WHEEL_X):
        for side in (1, -1):
            y_hub = side * WHEEL_Y
            # outer face points away from the robot
            oriented = Rot(-90 * side, 0, 0) * one  # axis Z -> ±Y
            hub_at = Pos(x, y_hub, AXLE_Z) * oriented
            inner = y_hub - side * WIDTH / 2
            stub_len = abs(inner - side * BRACKET_FACE_Y)
            stub = Pos(x, side * BRACKET_FACE_Y + side * stub_len / 2, AXLE_Z) * (
                Rot(90, 0, 0) * Cylinder(8, stub_len))
            parts.append(hub_at + stub)
            ghosts.append(Pos(x, y_hub, AXLE_Z) * (Rot(90, 0, 0) * Cylinder(R_RIM, WIDTH)))
    return {"solid": Compound(parts), "ghost": Compound(ghosts)}
