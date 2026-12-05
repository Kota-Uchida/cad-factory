---
id: project
kind: project
rev: 1
units: mm
coordinate_system: "Z-up, X-forward, Y-left, origin = chassis bottom centre"
min_wall_mm: 2.0
default_clearance_mm: 0.5
density_g_cm3: 1.24
driver_clearance:
  M2: {diameter: 6.0, length: 50.0}
  M2.5: {diameter: 7.0, length: 50.0}
  M3: {diameter: 8.0, length: 60.0}
  M4: {diameter: 10.0, length: 70.0}
---
Robot enclosure on a wheeled chassis. All parts are modelled in assembly coordinates
(no per-part placement): millimetres, Z-up, X-forward, Y-left, origin at the bottom centre of
[[chassis_base]].

Global rules every part follows:
- Walls are at least `min_wall_mm` thick.
- Keep `default_clearance_mm` between parts that are not mated through an interface.
- Every screw leaves a straight driver-access cylinder (`driver_clearance`) along its
  `access_dir`; other parts must not block it.
