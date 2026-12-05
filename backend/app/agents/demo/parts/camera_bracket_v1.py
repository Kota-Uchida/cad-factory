"""camera_bracket v1: base plate on two front grid holes."""

from lib.fasteners import screw
from lib.shapes import box_minmax, rounded_box
from lib.spec_loader import interface

X0 = 110.0  # rear grid hole; the front one is X0 + 25


def build(spec):
    z = interface(spec, "if_top_deck_front")["geometry"]["plane_z_mm"]
    base = rounded_box((X0 + 12.5, 0, z + 2), (44, 28, 4), 4)
    clearances = []
    for x in (X0, X0 + 25):
        s = screw(spec, "M3", (x, 0, z + 4))
        base -= s.clearance_hole(depth=4)
        clearances.append(s.driver_access)
    ghost = box_minmax((X0 - 10, -16, z), (X0 + 35, 16, z + 42))
    return {"solid": base, "ghost": ghost, "tool_clearances": clearances}
