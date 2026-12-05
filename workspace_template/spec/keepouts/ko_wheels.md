---
id: ko_wheels
kind: keepout
owner: chassis_base
rev: 1
severity: hard
reason: Wheels (Ø80 × 30 mm) rotate here; nothing may enter.
geometry:
  boxes:
    - {min: [-140, 100, -10], max: [-60, 130, 70]}
    - {min: [60, 100, -10], max: [140, 130, 70]}
    - {min: [-140, -130, -10], max: [-60, -100, 70]}
    - {min: [60, -130, -10], max: [140, -100, 70]}
---
Wheel envelopes beside the deck, owned by [[chassis_base]]. Covers and boxes must stay
inside |y| < 100 near the wheels.
