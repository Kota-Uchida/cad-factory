"""chassis_base: aluminium tub with a hole-grid top deck, wheel brackets and a front bumper.

Owned by the template (not an agent). Provides if_top_deck_front and if_top_deck_rear; their
holes are part of the deck's M3 grid.
"""

from build123d import Axis, Cylinder, Pos, Rot
from lib.fasteners import screw
from lib.shapes import box_minmax, rounded_box, soft_chamfer, soft_fillet
from lib.spec_loader import interface

LENGTH, WIDTH = 300.0, 200.0
Z_BOTTOM, DECK_T, WALL = 18.0, 5.0, 3.0
CORNER_R = 14.0
GRID_PITCH = 25.0
GRID_X = [-115 + GRID_PITCH * k for k in range(11)]  # -115 … 135
GRID_Y = [-75 + GRID_PITCH * k for k in range(7)]  # -75 … 75
WHEEL_X, AXLE_Z = 95.0, 42.0
BRACKET_T, BRACKET_W, BRACKET_R = 4.0, 36.0, 18.0


def tub(plane_z: float):
    h = plane_z - Z_BOTTOM
    outer = rounded_box((0, 0, Z_BOTTOM + h / 2), (LENGTH, WIDTH, h), CORNER_R)
    outer = soft_chamfer(outer, outer.edges().group_by(Axis.Z)[-1], 1.5)
    outer = soft_fillet(outer, outer.edges().group_by(Axis.Z)[0], 2.0)
    cavity_h = h - DECK_T + 1.0  # open at the bottom
    cavity = rounded_box((0, 0, Z_BOTTOM - 1.0 + cavity_h / 2),
                         (LENGTH - 2 * WALL, WIDTH - 2 * WALL, cavity_h), CORNER_R - WALL)
    return outer - cavity


def bracket(x: float, side: int):
    """Wheel bracket plate on the side wall (side = +1 left, -1 right)."""
    y0, y1 = (WIDTH / 2, WIDTH / 2 + BRACKET_T) if side > 0 else (-WIDTH / 2 - BRACKET_T,
                                                                    -WIDTH / 2)
    yc = (y0 + y1) / 2
    plate = box_minmax((x - BRACKET_W / 2, y0, Z_BOTTOM + 2), (x + BRACKET_W / 2, y1, AXLE_Z))
    plate += Pos(x, yc, AXLE_Z) * (Rot(90, 0, 0) * Cylinder(BRACKET_R, BRACKET_T))
    plate = soft_fillet(plate, plate.edges().filter_by(Axis.Y), 1.0)
    face_y = y1 if side > 0 else y0
    for dx, z in ((-12, Z_BOTTOM + 8), (12, Z_BOTTOM + 8), (-11, AXLE_Z + 9), (11, AXLE_Z + 9)):
        plate += Pos(x + dx, face_y + side * 1.25, z) * (Rot(90, 0, 0) * Cylinder(2.75, 2.5))
    return plate


def bumper(plane_z: float):
    x0 = LENGTH / 2
    b = rounded_box((x0 + 6, 0, Z_BOTTOM + 9), (12, 150, 14), 6, 0)
    b = soft_fillet(b, b.edges().filter_by(Axis.Y), 4)
    b += box_minmax((x0 - 2, -40, Z_BOTTOM + 4), (x0 + 1, 40, Z_BOTTOM + 14))  # mount web
    return b


def build(spec: dict) -> dict:
    plane_z = interface(spec, "if_top_deck_front")["geometry"]["plane_z_mm"]
    body = tub(plane_z) + bumper(plane_z)
    for x in (-WHEEL_X, WHEEL_X):
        for side in (1, -1):
            body += bracket(x, side)

    # M3 tapped grid; the interface holes are grid positions, cut from the spec
    holes = {(x, y) for x in GRID_X for y in GRID_Y}
    threads = {}
    for if_id in ("if_top_deck_front", "if_top_deck_rear"):
        for h in interface(spec, if_id)["geometry"]["holes"]:
            holes.add((h["x"], h["y"]))
            threads[(h["x"], h["y"])] = (h["thread"], h["depth"], h["access_dir"])
    cutters = None
    for x, y in sorted(holes):
        thread, depth, access = threads.get((x, y), ("M3", DECK_T, (0, 0, 1)))
        c = screw(spec, thread, (x, y, plane_z), access).tapped_hole(depth=depth)
        cutters = c if cutters is None else cutters + c
    body -= cutters

    ghost = box_minmax((-LENGTH / 2, -WIDTH / 2, Z_BOTTOM), (LENGTH / 2, WIDTH / 2, plane_z))
    return {"solid": body, "ghost": ghost, "keepouts": [], "tool_clearances": [],
            "features": {}}
