---
id: if_top_deck_front
kind: interface
type: mounting_plane
owner: chassis_base
dependents: []
rev: 1
locked: true
geometry:
  plane_z_mm: 40.0
  holes:
    - {x: 60, y: 25, thread: M3, depth: 5, access_dir: [0, 0, 1]}
    - {x: 60, y: -25, thread: M3, depth: 5, access_dir: [0, 0, 1]}
---
Top-deck front mounting plane owned by [[chassis_base]]. Sensor mounts bolt here from above.
Parts mounted here sit on z = 40 and must leave the hole axes clear for the M3 screws.
