"""camera_bracket (moved back): upright with gusset and the camera module (Pi Camera Module 3 dummy)."""

from build123d import Axis, Cylinder, Pos, Rot
from lib.fasteners import screw
from lib.shapes import box_minmax, rounded_box, soft_fillet
from lib.spec_loader import interface

X0 = 85.0  # moved 25 mm back (one grid pitch)
TILT = 0.0


def build(spec):
    z = interface(spec, "if_top_deck_front")["geometry"]["plane_z_mm"]
    base = rounded_box((X0 + 12.5, 0, z + 2), (44, 28, 4), 4)
    clearances = []
    for x in (X0, X0 + 25):
        s = screw(spec, "M3", (x, 0, z + 4))
        base -= s.clearance_hole(depth=4)
        clearances.append(s.driver_access)
    ux = X0 + 31                                   # upright plate, camera faces +X
    upright = box_minmax((ux, -14, z + 4), (ux + 3, 14, z + 40))
    upright = soft_fillet(upright, upright.edges().group_by(Axis.Z)[-1], 2)
    gusset = box_minmax((ux - 10, 10, z + 4), (ux, 13, z + 14)) + \
        box_minmax((ux - 10, -13, z + 4), (ux, -10, z + 14))  # clear of the screw axis
    cam = box_minmax((ux + 3, -12.5, z + 16), (ux + 6, 12.5, z + 40))         # 25 x 24 board
    cam += Pos(ux + 9, 0, z + 31) * (Rot(0, 90, 0) * Cylinder(4.5, 6))          # lens
    ghost = box_minmax((X0 - 10, -16, z), (X0 + 35, 16, z + 42))
    return {"solid": base + upright + gusset + cam, "ghost": ghost, "tool_clearances": clearances}
