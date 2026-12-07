"""pi5_mount with vents: v3 plus two rows of vent slots in the plate beside the board (the
scripted sketch step: "Cut vent slots here")."""

from build123d import Cylinder, Pos
from lib.fasteners import screw
from lib.shapes import box_minmax, rounded_box, slot
from lib.spec_loader import interface

CX, T = 20.0, 4.0
GRID = [(-15, -50), (-15, 50), (35, -50), (35, 50)]  # outside the board
STANDOFF_H = 8.0
BOARD = (85.0, 56.0, 1.6)
VENT_Y = [36.0, 42.0]                            # beside the board (|y| <= 28), inside the screws
PI_HOLES = [(-29.0, -24.5), (-29.0, 24.5), (29.0, -24.5), (29.0, 24.5)]  # 58 x 49 mm


def build(spec):
    z = interface(spec, "if_top_deck_front")["geometry"]["plane_z_mm"]
    plate = rounded_box((CX, 0, z + T / 2), (96, 112, T), 8)
    clearances = []
    for x, y in GRID:
        s = screw(spec, "M3", (x, y, z + T))
        plate -= s.clearance_hole(depth=T)
        clearances.append(s.driver_access)
    top = z + T
    for y in VENT_Y:
        for side in (-1, 1):
            plate -= slot((CX - 8, side * y, z + T / 2), 30, 3.5, T + 1)
    bx = CX + 3.5                                  # holes are 3.5 mm from the board's edge
    for dx, dy in PI_HOLES:
        plate += Pos(bx + dx, dy, top + STANDOFF_H / 2) * Cylinder(3.2, STANDOFF_H)
        plate -= Pos(bx + dx, dy, top + STANDOFF_H / 2) * Cylinder(1.1, STANDOFF_H + 1)
    bz = top + STANDOFF_H
    board = box_minmax((bx - 32.5, -BOARD[1] / 2, bz), (bx + 52.5, BOARD[1] / 2, bz + BOARD[2]))
    board += box_minmax((bx + 30, -24, bz + BOARD[2]), (bx + 52.5, 24, bz + 15))  # USB / LAN
    board += box_minmax((bx - 25, -8, bz + BOARD[2]), (bx - 5, 8, bz + 4))         # SoC
    ghost = box_minmax((CX - 48, -56, z), (CX + 48, 56, z + 28))
    return {"solid": plate, "components": [board], "ghost": ghost, "tool_clearances": clearances}
