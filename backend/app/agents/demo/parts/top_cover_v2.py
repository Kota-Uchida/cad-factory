"""top_cover v2: removable lid + finger slot + two snap latches over the strap slots."""

from build123d import Axis
from lib.shapes import box_minmax, rounded_box, slot, soft_fillet

CX, Z = -90.0, 74.0
OX, OY, T = 57.5, 32.5, 3.0


def build(spec):
    lid = rounded_box((CX, 0, Z + T / 2), (2 * OX, 2 * OY, T), 4)
    lid = soft_fillet(lid, lid.edges().group_by(Axis.Z)[-1], 1.0)
    lip = rounded_box((CX, 0, Z - 2), (2 * OX - 6.4, 2 * OY - 6.4, 4), 2)
    lip -= rounded_box((CX, 0, Z - 2), (2 * OX - 10.4, 2 * OY - 10.4, 5), 1)
    lid += lip
    lid -= slot((CX - OX + 12, 0, Z + T / 2), 24, 8, T + 2, axis="y")      # finger slot
    for s in (-1, 1):                                                       # snap tabs
        y0, y1 = (OY, OY + 2) if s > 0 else (-OY - 2, -OY)
        lid += box_minmax((CX - 8, y0, Z - 10), (CX + 8, y1, Z + T))
    ghost = box_minmax((CX - OX, -OY, Z - 4), (CX + OX, OY, Z + T))
    return {"solid": lid, "ghost": ghost, "removable": True}
