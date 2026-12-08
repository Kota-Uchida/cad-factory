---
id: project
kind: project
rev: 1
units: mm
coordinate_system: "Z-up, X-forward, Y-left, origin = chassis bottom centre"
min_wall_mm: 2.0
default_clearance_mm: 0.5
density_g_cm3: 1.24
default_material: pla_white
materials:
  aluminium_anodized: {color: "#3b4048", metallic: 0.55, roughness: 0.42, density_g_cm3: 2.70}
  aluminium: {color: "#c8ccd2", metallic: 0.9, roughness: 0.28, density_g_cm3: 2.70}
  rubber: {color: "#1d1f23", metallic: 0.0, roughness: 0.92, density_g_cm3: 1.10}
  pla_white: {color: "#e9e7e2", metallic: 0.0, roughness: 0.55, density_g_cm3: 1.24}
  pla_grey: {color: "#9ba1a9", metallic: 0.0, roughness: 0.6, density_g_cm3: 1.24}
  pla_black: {color: "#2a2d32", metallic: 0.05, roughness: 0.5, density_g_cm3: 1.24}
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
- Every part note names a `material` from `materials` (default: `default_material`).
- Every screw leaves a straight driver-access space along its `access_dir`: a slim bit
  (a little narrower than the head) for the first 15 mm above the head, then the full
  `driver_clearance` diameter. Nothing may block it: not other parts, and not the part's own
  walls (a counterbore that fits the head is fine).
