# Frontend–backend contract

This folder is the interface between `backend/` and `frontend/` (DESIGN §7.4). The contract
version is `CONTRACT_VERSION` in `backend/app/models/common.py` (reported by `/api/health`).

| File | What it is | Edit? |
|---|---|---|
| `schema.json` | JSON Schema of every event and REST body | Generated — never by hand |
| `../frontend/src/contract.ts` | TypeScript types generated from `schema.json` | Generated — never by hand |

Regenerate after changing `backend/app/models/` (from `backend/`, needs Node 22 for the TS step):

```bash
uv run python scripts/export_contract.py           # schema.json + frontend/src/contract.ts
uv run python scripts/export_contract.py --check   # verify both are up to date
```

## Trying it without an API key

```bash
cd backend
LLM_PROVIDER=mock uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
# faster: MOCK_SPEED=4 LLM_PROVIDER=mock uv run uvicorn ...
```

`LLM_PROVIDER=mock` runs scripted agents (the RC-car demo) through the real runner, gate and
event bus, so every event and GLB is real output.

1. Connect to `ws://localhost:8000/ws/events`. You immediately get the current state: an
   `assembly.updated` with the base assembly (and, if a run is active, its events so far).
2. `POST http://localhost:8000/api/runs` with `{"prompt": "..."}` → `202 {run_id}`.
3. The run streams over the WebSocket: `run.started`, `agent.*` events, `gate.report`s,
   `checkpoint.created`, `assembly.updated`, `run.finished`.
4. `GET /api/assembly` returns the merged state at any time.

Without any LLM configured the server still serves the assembly, pick and history;
`POST /api/runs` answers 501 and `/api/health` reports `agents_available: false`.

Every event is one JSON text frame. Switch on `event.type`; the `Event` union in
`contract.ts` narrows on it.

## Rules that are easy to get wrong

- **Coordinates** (DESIGN §7.5): everything in events is mm, Z-up. GLBs are glTF (m, Y-up).
  Put every loaded GLB under one group with `rotation={[Math.PI / 2, 0, 0]} scale={1000}`
  and set `camera.up = (0, 0, 1)`. Then world coordinates = event coordinates: draw
  `focus.bbox`, clash centroids and labels directly in world space, and send raycast
  `intersection.point` as is. Reference: `backend/dev_ui/live.html`.
- **GLB node names**: `<part>__solid`, `<part>__ghost`, `clash__<a>__<b>`. Part ID =
  `name.split("__")[0]`. Don't rely on `/` in names (three.js strips it).
- **Materials:** every `<part>__solid` node carries a glTF PBR material from the part's spec
  (anodised aluminium, rubber, PLA …). Use it for the merged assembly; switch to the agent
  colour while an agent works on a part. Ghost / keep-out / clearance nodes carry no material.
  `backend/dev_ui/live.html` shows a CAD look: environment light + ACES tone mapping,
  soft shadows on a z = 0 ground plane, and `EdgesGeometry(geometry, 28°)` feature lines.
- **Each agent asset GLB holds one node.** `assets.current` changes URL when the solid is
  rebuilt (`solid_v1.glb` → `solid_v2.glb`); swap the mesh when the URL changes.
- **All fields are always present** in server messages (nulls included). Request bodies may
  omit optional fields (`mode`, `annotation`).
- `seq` is monotonic; if you reconnect, events with `seq` you already have can be skipped.
