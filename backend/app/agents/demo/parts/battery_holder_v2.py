"""battery_holder v2: open-top tray (battery swaps from the top), strap slots, cable notch."""

from build123d import Axis
from lib.fasteners import screw
from lib.shapes import box_minmax, rounded_box, slot, soft_fillet
from lib.spec_loader import interface

CX = -90.0
INNER_X, INNER_Y = 109.0, 59.0  # 105 x 55 x 30 mm battery + 2 mm play
WALL, FLOOR, H = 3.0, 4.0, 34.0


def build(spec):
    itf = interface(spec, "if_top_deck_rear")
    z = itf["geometry"]["plane_z_mm"]
    ox, oy = INNER_X / 2 + WALL, INNER_Y / 2 + WALL
    tray = rounded_box((CX, 0, z + H / 2), (2 * ox, 2 * oy, H), 4)
    tray -= rounded_box((CX, 0, z + FLOOR + (H - FLOOR) / 2 + 0.5),
                        (INNER_X, INNER_Y, H - FLOOR + 1), 2)          # open top
    tray = soft_fillet(tray, tray.edges().group_by(Axis.Z)[-1], 1.0)
    for x in (CX - 30, CX + 30):                                       # strap slots
        tray -= slot((x, 0, z + FLOOR + 10), 20, 4, 2 * oy + 2, axis="y")
    tray -= box_minmax((CX + ox - WALL - 1, -8, z + H - 12), (CX + ox + 1, 8, z + H + 1))  # cable notch
    clearances = []
    for h in itf["geometry"]["holes"]:
        s = screw(spec, h["thread"], (h["x"], h["y"], z + FLOOR), h["access_dir"])
        tray -= s.clearance_hole(depth=FLOOR)
        clearances.append(s.driver_access)
    ghost = box_minmax((CX - ox, -oy, z), (CX + ox, oy, z + H))
    return {"solid": tray, "ghost": ghost, "tool_clearances": clearances}
