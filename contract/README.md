# Frontend–backend contract (v0.1.0)

This folder is the interface between `backend/` and `frontend/` (DESIGN §7.4). Changes here
need review from both sides.

| File | What it is | Edit? |
|---|---|---|
| `schema.json` | JSON Schema of every event and REST body | Generated — never by hand |
| `../frontend/src/contract.ts` | TypeScript types generated from `schema.json` | Generated — never by hand |
| `fixtures/demo_run.jsonl` | The demo storyline: 28 events, one JSON object per line | Generated |
| `fixtures/assets/demo/` | GLBs and the checkpoint thumbnail the events reference | Generated |

Regenerate (from `backend/`, needs Node 22 for the TS step):

```bash
uv run python scripts/build_fixtures.py     # storyline + GLBs
uv run python scripts/export_contract.py    # schema.json + frontend/src/contract.ts
uv run python scripts/export_contract.py --check   # verify both are up to date
```

## Running the mock backend

```bash
cd backend
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
# faster storyline: MOCK_SPEED=4 uv run uvicorn ...
```

1. Connect to `ws://localhost:8000/ws/events`. You immediately get the current state: an
   `assembly.updated` with the chassis (and, if a run is active, that run's events so far).
2. `POST http://localhost:8000/api/runs` with `{"prompt": "anything"}` → `202 {run_id, mode}`.
3. The storyline streams over the WebSocket (~15 s at `MOCK_SPEED=1`).
4. `GET /api/assembly` returns the merged state at any time.

Every event is one JSON text frame. Switch on `event.type`; the `Event` union in
`contract.ts` narrows on it.

## The storyline

| # | Event | What the UI should show |
|---|---|---|
| 1 | `assembly.updated` (`run_id: null`) | Base robot (chassis, wheel hubs, tyres) as the base layer |
| 2 | `run.started` | Three agent cards: lidar `#3B82F6`, cover `#10B981`, battery `#F59E0B` |
| 4–9 | `agent.update` planning → ghosting | Ghost wireframes pop in (`assets.ghost`), focus bbox + label |
| 10 | `gate.report` scope `ghost`, passed | Ghost pass OK |
| 12–15 | `agent.update` modelling / building | Solids appear inside ghosts (`assets.current`) |
| 16 | `gate.report` scope `integration`, **failed** | Red clash mesh (`conflicts[0].clash_mesh_url`), marker at `centroid` ≈ (60, 86.4, 42.5), ≈ 409 mm³ |
| 19 | `agent.update` lidar **repairing**, attempt 2 | Focus on the clash; label "shortening flange" |
| 21–22 | lidar verifying → `gate.report` final, passed | Clash disappears |
| 23–25 | `agent.update` merged ×3 | Cards turn done |
| 26 | `assembly.updated` | Base layer = final 6-part robot; drop agent working copies |
| 27 | `checkpoint.created` | Timeline entry with `thumbnail_url` |
| 28 | `run.finished` succeeded | Run summary |

## Rules that are easy to get wrong

- **Coordinates** (DESIGN §7.5): everything in events is mm, Z-up. GLBs are glTF (m, Y-up).
  Put every loaded GLB under one group with `rotation={[Math.PI / 2, 0, 0]} scale={1000}`
  and set `camera.up = (0, 0, 1)`. Then world coordinates = event coordinates: draw
  `focus.bbox`, clash centroids and labels directly in world space, and send raycast
  `intersection.point` as is. Reference: `backend/spike/viewer.html`.
- **GLB node names**: `<part>__solid`, `<part>__ghost`, `clash__<a>__<b>`. Part ID =
  `name.split("__")[0]`. Don't rely on `/` in names (three.js strips it).
- **Materials:** every `<part>__solid` node carries a glTF PBR material from the part's spec
  (anodised aluminium, rubber, PLA …). Use it for the merged assembly; switch to the agent
  colour while an agent works on a part. Ghost / keep-out / clearance nodes carry no material.
  `backend/spike/m1_viewer.html` shows a CAD look: environment light + ACES tone mapping,
  soft shadows on a z = 0 ground plane, and `EdgesGeometry(geometry, 28°)` feature lines.
- Every geometry and gate report in the fixtures is real output of the runner and the gate
  (`scripts/build_fixtures.py`); only timing, plan texts and commit hashes are scripted.
- **Each agent asset GLB holds one node.** `assets.current` changes URL when the solid is
  rebuilt (`solid_v1.glb` → `solid_v2.glb`); swap the mesh when the URL changes.
- **All fields are always present** in server messages (nulls included). Request bodies may
  omit optional fields (`mode`, `annotation`).
- `seq` is monotonic; if you reconnect, events with `seq` you already have can be skipped.
