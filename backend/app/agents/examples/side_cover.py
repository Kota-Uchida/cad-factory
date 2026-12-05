"""side_cover: vented left side panel standing on the deck edge.

A 3 mm wall at y = 85..88 with rounded top corners, six stadium vent slots, and a foot lip on
the outer side (y = 88..98) resting on the deck.
"""

from build123d import Axis
from lib.shapes import box_minmax, slot, soft_fillet

STAGE = 2  # 1 = plain wall, 2 = + vents and foot lip
WALL_Y0, WALL_T = 85.0, 3.0
X0, X1 = -100.0, 100.0
HEIGHT = 60.0
VENT_X = (-60, -45, -30, -15, 0, 15)


def build(spec: dict) -> dict:
    z0 = spec["interfaces"]["if_top_deck_front"]["geometry"]["plane_z_mm"]
    y1 = WALL_Y0 + WALL_T
    wall = box_minmax((X0, WALL_Y0, z0), (X1, y1, z0 + HEIGHT))
    top_corners = wall.edges().filter_by(Axis.Y).group_by(Axis.Z)[-1]
    wall = soft_fillet(wall, top_corners, 12)

    if STAGE >= 2:
        for x in VENT_X:
            wall -= slot((x, WALL_Y0 + WALL_T / 2, z0 + 32), 25, 4, WALL_T + 2, axis="z",
                         normal="y")
        lip = box_minmax((X0 + 6, y1, z0), (X1 - 6, y1 + 10, z0 + 3))
        lip = soft_fillet(lip, lip.edges().filter_by(Axis.Z), 3)
        wall += lip
        wall = soft_fillet(wall, wall.edges().group_by(Axis.Y)[0], 0.6)

    ghost = box_minmax((X0, WALL_Y0, z0), (X1, y1, z0 + HEIGHT))
    return {"solid": wall, "ghost": ghost}
