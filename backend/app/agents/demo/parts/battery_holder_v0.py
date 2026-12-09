"""battery_holder v0: first try; the floor is placed 3 mm too low and sinks into the deck plate
(the gate rejects it as a clash with chassis_base). v1 puts it on the deck."""

from lib.fasteners import screw
from lib.shapes import box_minmax, rounded_box
from lib.spec_loader import interface

CX = -90.0
INNER_X, INNER_Y = 109.0, 59.0  # 105 x 55 x 30 mm battery + 2 mm play
WALL, FLOOR, H = 3.0, 4.0, 34.0


def build(spec):
    itf = interface(spec, "if_top_deck_rear")
    z = itf["geometry"]["plane_z_mm"]
    ox, oy = INNER_X / 2 + WALL, INNER_Y / 2 + WALL
    floor = rounded_box((CX, 0, z + FLOOR / 2 - 3), (2 * ox, 2 * oy, FLOOR), 4)  # 3 mm low
    clearances = []
    for h in itf["geometry"]["holes"]:
        s = screw(spec, h["thread"], (h["x"], h["y"], z + FLOOR), h["access_dir"])
        floor -= s.clearance_hole(depth=FLOOR)
        clearances.append(s.driver_access)
    ghost = box_minmax((CX - ox, -oy, z), (CX + ox, oy, z + H))
    return {"solid": floor, "ghost": ghost, "tool_clearances": clearances}
