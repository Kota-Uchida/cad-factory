"""chassis_base: top deck on four wheel-mount blocks, with M3 tapped mounting holes.

Owned by the template (not an agent). Provides if_top_deck_front and if_top_deck_rear.
"""

from build123d import Box, Pos
from lib.fasteners import screw
from lib.spec_loader import interface

DECK = (300.0, 200.0, 5.0)  # x, y, thickness
WHEEL_MOUNTS = [(-100, -95), (-100, 95), (100, -95), (100, 95)]


def build(spec: dict) -> dict:
    plane_z = interface(spec, "if_top_deck_front")["geometry"]["plane_z_mm"]
    dx, dy, t = DECK
    deck = Pos(0, 0, plane_z - t / 2) * Box(dx, dy, t)
    for x, y in WHEEL_MOUNTS:
        deck += Pos(x, y, (plane_z - t) / 2 + 2.5) * Box(40, 10, plane_z - t - 5)

    for if_id in ("if_top_deck_front", "if_top_deck_rear"):
        for h in interface(spec, if_id)["geometry"]["holes"]:
            s = screw(spec, h["thread"], (h["x"], h["y"], plane_z), h["access_dir"])
            deck -= s.tapped_hole(depth=h["depth"])

    ghost = Pos(0, 0, plane_z / 2) * Box(dx, dy, plane_z)
    return {"solid": deck, "ghost": ghost, "keepouts": [], "tool_clearances": [],
            "features": {}}
