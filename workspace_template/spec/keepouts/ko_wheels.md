---
id: ko_wheels
kind: keepout
owner: wheels
exempt: [wheel_hubs]
rev: 1
severity: hard
reason: Wheels (Ø84 × 28 mm) rotate here; nothing else may enter.
geometry:
  boxes:
    - {min: [-141, 106.8, 0], max: [-49, 138, 88]}
    - {min: [49, 106.8, 0], max: [141, 138, 88]}
    - {min: [-141, -138, 0], max: [-49, -106.8, 88]}
    - {min: [49, -138, 0], max: [141, -106.8, 88]}
---
Swept envelopes of the [[wheels]] plus a 4 mm margin. The [[wheel_hubs]] live inside them by
design (`exempt`). Covers and boxes must stay out, in particular above the tyres.
