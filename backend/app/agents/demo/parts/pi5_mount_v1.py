"""pi5_mount v1: base plate on the deck grid between battery and camera."""

from lib.fasteners import screw
from lib.shapes import box_minmax, rounded_box
from lib.spec_loader import interface

CX, T = 20.0, 4.0
GRID = [(-15, -50), (-15, 50), (35, -50), (35, 50)]  # outside the board  # deck M3 grid holes


def build(spec):
    z = interface(spec, "if_top_deck_front")["geometry"]["plane_z_mm"]
    plate = rounded_box((CX, 0, z + T / 2), (96, 112, T), 8)
    clearances = []
    for x, y in GRID:
        s = screw(spec, "M3", (x, y, z + T))
        plate -= s.clearance_hole(depth=T)
        clearances.append(s.driver_access)
    ghost = box_minmax((CX - 48, -56, z), (CX + 48, 56, z + 28))
    return {"solid": plate, "ghost": ghost, "tool_clearances": clearances}
