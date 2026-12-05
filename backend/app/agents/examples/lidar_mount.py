"""lidar_mount: base plate on if_top_deck_front, standoffs, sensor plate, LiDAR dummy.

Screws go into the interface holes from above; the sensor plate has Ø10 access holes over
them so the driver can reach the screws after assembly (DFA). A cable-clip flange points to
the left (+Y) for routing.
"""

from build123d import Axis, Cylinder, Pos
from lib.fasteners import screw
from lib.shapes import box_minmax, rounded_box, slot, soft_fillet
from lib.spec_loader import interface

STAGE = 3  # 1 = base plate only, 2 = + standoffs/sensor plate, 3 = + LiDAR dummy
FLANGE_Y_MAX = 80.0  # cable-clip flange tip (side_cover wall starts at y = 85)
HOLE_X = None  # None = follow the spec; a number = drilled at a fixed x (stale part)

BASE_T, PLATE_T = 5.0, 5.0
PILLAR_H, PILLAR_R = 25.0, 4.5
CENTER_X = 60.0


def build(spec: dict) -> dict:
    itf = interface(spec, "if_top_deck_front")
    z0 = itf["geometry"]["plane_z_mm"]
    top = z0 + BASE_T

    base = rounded_box((CENTER_X, 0, z0 + BASE_T / 2), (60, 70, BASE_T), 6, 0)
    flange = box_minmax((CENTER_X - 15, 30, z0), (CENTER_X + 15, FLANGE_Y_MAX, z0 + BASE_T))
    flange = soft_fillet(flange, flange.edges().filter_by(Axis.Z)
                         .filter_by_position(Axis.Y, FLANGE_Y_MAX - 0.1, FLANGE_Y_MAX + 0.1), 4)
    part = base + flange
    part -= slot((CENTER_X, (35 + FLANGE_Y_MAX) / 2 + 3, z0 + BASE_T / 2), 16, 4, BASE_T + 2)
    part = soft_fillet(part, part.edges().group_by(Axis.Z)[-1], 0.8)

    clearances = []
    for h in itf["geometry"]["holes"]:
        x = h["x"] if HOLE_X is None else HOLE_X
        s = screw(spec, h["thread"], (x, h["y"], top), h["access_dir"])
        part -= s.clearance_hole(depth=BASE_T)
        part += s.head()
        clearances.append(s.driver_access)

    if STAGE >= 2:
        for x in (CENTER_X - 20, CENTER_X + 20):
            for y in (-27, 27):
                part += Pos(x, y, top + PILLAR_H / 2) * Cylinder(PILLAR_R, PILLAR_H)
        plate_z = top + PILLAR_H
        plate = rounded_box((CENTER_X, 0, plate_z + PLATE_T / 2), (56, 70, PLATE_T), 8, 0)
        plate = soft_fillet(plate, plate.edges().group_by(Axis.Z)[-1], 1.5)
        for h in itf["geometry"]["holes"]:  # driver access through the sensor plate
            plate -= Pos(h["x"], h["y"], plate_z + PLATE_T / 2) * Cylinder(5.0, PLATE_T + 2)
        part += plate

    if STAGE >= 3:  # generic 2D LiDAR dummy: base, spinning head with window band
        s0 = top + PILLAR_H + PLATE_T
        sensor = Pos(CENTER_X, 0, s0 + 6) * Cylinder(21, 12)
        head = Pos(CENTER_X, 0, s0 + 19) * Cylinder(19, 14)
        head = soft_fillet(head, head.edges().group_by(Axis.Z)[-1], 3)
        head -= Pos(CENTER_X, 0, s0 + 18) * (Cylinder(20, 5) - Cylinder(17.5, 5))
        sensor += head
        sensor += box_minmax((CENTER_X - 21 - 6, -6, s0 + 2), (CENTER_X - 19, 6, s0 + 9))
        part += sensor

    ghost = box_minmax((CENTER_X - 30, -35, z0), (CENTER_X + 30, 35, z0 + 72))
    return {"solid": part, "ghost": ghost, "tool_clearances": clearances}
