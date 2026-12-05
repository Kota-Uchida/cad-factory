"""battery_box: rounded enclosure on if_top_deck_rear with vents, cable gland and lid.

The floor is screwed to the rear interface holes from inside; the lid has Ø9 service holes
above the screws so they stay reachable (DFA).
"""

from build123d import Axis, Cylinder, Pos, Rot
from lib.fasteners import screw
from lib.shapes import box_minmax, rounded_box, slot, soft_fillet
from lib.spec_loader import interface

STAGE = 2  # 1 = open box, 2 = + lid
CENTER = (-90.0, 0.0)
SIZE = (80.0, 80.0, 50.0)
WALL, FLOOR, LID_T = 2.5, 3.0, 3.0
CORNER_R = 8.0


def build(spec: dict) -> dict:
    itf = interface(spec, "if_top_deck_rear")
    z0 = itf["geometry"]["plane_z_mm"]
    cx, cy = CENTER
    sx, sy, h = SIZE
    body_h = h - LID_T

    outer = rounded_box((cx, cy, z0 + body_h / 2), (sx, sy, body_h), CORNER_R, 0)
    outer = soft_fillet(outer, outer.edges().group_by(Axis.Z)[0], 1.5)
    inner = rounded_box((cx, cy, z0 + FLOOR + body_h / 2), (sx - 2 * WALL, sy - 2 * WALL, body_h),
                        CORNER_R - WALL, 0)
    box = outer - inner

    for i in range(4):  # side vents (front/back faces, through X)
        z = z0 + 18 + i * 7
        box -= slot((cx - sx / 2 + WALL / 2, cy, z), 34, 3, WALL + 2, axis="y", normal="x")
        box -= slot((cx + sx / 2 - WALL / 2, cy, z), 34, 3, WALL + 2, axis="y", normal="x")
    box -= Pos(cx, cy + sy / 2 - WALL / 2, z0 + 15) * (Rot(90, 0, 0) * Cylinder(6, WALL + 2))

    clearances = []
    for hole in itf["geometry"]["holes"]:
        s = screw(spec, hole["thread"], (hole["x"], hole["y"], z0 + FLOOR), hole["access_dir"])
        box -= s.clearance_hole(depth=FLOOR)
        box += s.head()
        clearances.append(s.driver_access)

    if STAGE >= 2:
        lid = rounded_box((cx, cy, z0 + body_h + LID_T / 2), (sx, sy, LID_T), CORNER_R, 0)
        lid = soft_fillet(lid, lid.edges().group_by(Axis.Z)[-1], 1.5)
        for hole in itf["geometry"]["holes"]:
            lid -= Pos(hole["x"], hole["y"], z0 + body_h + LID_T / 2) * Cylinder(4.5, LID_T + 2)
        for dy in (-12, 0, 12):  # grip ribs
            lid += rounded_box((cx + 22, cy + dy, z0 + h + 0.75), (14, 3, 1.5), 1.4, 0)
        box += lid

    ghost = box_minmax((cx - sx / 2, cy - sy / 2, z0), (cx + sx / 2, cy + sy / 2, z0 + h))
    return {"solid": box, "ghost": ghost, "tool_clearances": clearances}
