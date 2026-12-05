"""top_cover v1: removable lid on the battery holder rim (locating lip inside the walls)."""

from build123d import Axis
from lib.shapes import box_minmax, rounded_box, soft_fillet

CX, Z = -90.0, 74.0              # battery holder rim
OX, OY, T = 57.5, 32.5, 3.0      # holder outer half-size


def build(spec):
    lid = rounded_box((CX, 0, Z + T / 2), (2 * OX, 2 * OY, T), 4)
    lid = soft_fillet(lid, lid.edges().group_by(Axis.Z)[-1], 1.0)
    lip = rounded_box((CX, 0, Z - 2), (2 * OX - 6.4, 2 * OY - 6.4, 4), 2)
    lip -= rounded_box((CX, 0, Z - 2), (2 * OX - 10.4, 2 * OY - 10.4, 5), 1)
    lid += lip
    ghost = box_minmax((CX - OX, -OY, Z - 4), (CX + OX, OY, Z + T))
    return {"solid": lid, "ghost": ghost, "removable": True}
