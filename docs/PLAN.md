# CadFactory — Implementation Plan

> **Historical:** this is the hackathon plan (2026-12-05). It is kept for the record; parts of
> it describe things that have since changed or been removed (e.g. the M0.5 fixture replay
> and `MOCK_LLM`). The current architecture is in [DESIGN.md](DESIGN.md).

Companion to [DESIGN.md](DESIGN.md). Each milestone ends in a runnable, demoable state and
has an explicit acceptance check. Priorities: **P0** = the demo does not work without it,
**P1** = what makes the demo stand out, **P2** = if time allows.

## Scope and team (decided 2026-12-05, deadline < 24 h)

- **In scope:** M0, M0.5, M1–M5, M10. M5 (sketch annotation) is a must-have for the demo.
- **If ahead:** M6. **Out:** M7–M9 (kept below for reference).
- **Live demo:** real Claude workers, with a one-click switch to the mock replay as backup.
- **Owners:** backend = **BE**, frontend = **FE**. The contract (DESIGN §7.4) is shared;
  changes to `contract/` need a PR reviewed by both.

| Milestone | Owner | Priority |
|---|---|---|
| M0 Setup + spike | BE (FE: frontend toolchain only) | P0 |
| M0.5 Contract + mock stream | BE | P0 |
| M1 CAD core + gate | BE | P0 |
| M2 Design repo, worktrees, guard | BE | P0 |
| M3 Orchestrator + workers | BE | P0 |
| M4 Viewer + monitoring UI | FE | P0 |
| M5 Multimodal annotation | FE (overlay, raycast) + BE (Gemini IntentSpec) | P0 (promoted) |
| M6 Drill-down, spec change, timeline | BE + FE | P1, if ahead |
| M10 Demo hardening | both | P0 |

## Repository layout (product repo)

```
cad-factory/  (github.com/Kota-Uchida/cad-factory; backend runs in WSL2 — DESIGN §12.1)
├── backend/
│   ├── pyproject.toml            # uv, Python 3.12; extra [runout]
│   ├── app/
│   │   ├── main.py               # FastAPI app, WebSocket hub, static assets
│   │   ├── config.py
│   │   ├── events.py             # event models + in-process bus
│   │   ├── models/               # spec, intent, verification, agent pydantic models
│   │   ├── cad/
│   │   │   ├── runner.py         # build part/assembly in subprocess (agentcad/build123d), cache, export GLB/STEP/PNG
│   │   │   └── verifier.py       # OCCT checks; runout adapter behind RUNOUT_ENABLED
│   │   ├── spec/store.py         # markdown+frontmatter read/write, search, deps graph, spec diff
│   │   ├── vcs/git_manager.py    # design repo, worktrees, checkpoints, revert
│   │   ├── agents/
│   │   │   ├── orchestrator.py   # task split, scheduling, CI loop, negotiation
│   │   │   ├── worker.py         # Claude Agent SDK worker + guard hook
│   │   │   ├── tools.py          # build_part, inspect, measure, read_spec, search_spec, propose_spec_change
│   │   │   ├── prompts/          # system prompts, build123d few-shots
│   │   │   └── mock.py           # scripted trajectories for MOCK_LLM
│   │   ├── vision/gemini.py      # IntentSpec parsing (+ mock), vision QA
│   │   ├── main.py routes        # health, runs, intent, assembly, ws, assets (split into routers/ when it grows)
│   ├── scripts/export_contract.py  # writes contract/schema.json
│   └── tests/
├── contract/
│   ├── schema.json               # generated from Pydantic — do not edit by hand
│   └── fixtures/                 # demo_run.jsonl + referenced GLBs
├── frontend/                     # Vite + React + TS + R3F; src/contract.ts generated
├── workspace_template/           # seed for the design repo (spec/, lib/, parts/, assembly.py)
├── docs/
├── .env.example
└── README.md
```

`workspace/` (the design repo) is created at runtime from `workspace_template/` and is
gitignored by the product repo.

---

## M0 — Environment setup and spike (P0, ~1–2 h)
Backend commands run inside WSL2 Ubuntu 24.04, in `~/cad-factory`.

1. Repo: `git init -b main`, `.gitignore`, `.env.example`, README skeleton, push to GitHub.
2. Toolchain: uv, Git (present); Node 22 via nvm (Ubuntu's Node 18 is too old for Vite).
3. Python: `uv` project pinned to 3.12; install build123d, agentcad, trimesh, fastapi,
   claude-agent-sdk, google-genai; `runout[boolean,step]` as the optional extra `[runout]`.
4. CAD spike script: build two boxes, export GLB + STEP, compute boolean intersection
   volume, render a PNG headlessly (via agentcad). GLB export follows DESIGN §7.5 (own
   trimesh exporter, not `export_gltf`).
5. Frontend scaffold (FE): Vite + React + TS + R3F app that loads the spike GLB under the
   §7.5 root group (rotation +90° about X, scale 1000), camera up = +Z.
6. Write the verified setup steps into `README.md`.

Already verified (2026-12-05): runout works on CUDA in WSL with the `LD_LIBRARY_PATH` fix
and on CPU without it (DESIGN §12.2). gbrain and gstack are not installed (deferred).

**Accept:** spike script passes in WSL; the spike GLB renders in the FE scaffold in a
Windows browser via `localhost`, Z-up and at the right scale. Headless PNG outcome recorded.

**Status (BE part done 2026-12-05):** `uv run python spike/spike_cad.py` passes (GLB + STEP,
intersection 2000 mm³ at (7.5, 0, 0), agentcad PNG in ~2.5 s, GLB round trip exact).
`backend/spike/viewer.html` is a reference viewer for §7.5; its placement was verified with
three.js in Node. Remaining: open it in a Windows browser, and the FE scaffold (step 5).

## M0.5 — Contract + mock stream (P0, BE, ~1 h) — unblocks FE
- Pydantic event models per DESIGN §7.1; request/response models for DESIGN §7.4 endpoints
  (including `AnnotationPayload` and `IntentSpec` from §8).
- `scripts/export_contract.py` → `contract/schema.json`; TS types generated into
  `frontend/src/contract.ts` (e.g. `json-schema-to-typescript`).
- `contract/fixtures/demo_run.jsonl`: hand-scripted storyline (ghosts, solids, a clash and
  its repair, merge) with placeholder GLBs.
- FastAPI skeleton: `/api/health`, `/ws/events` replaying the fixture, `/assets` serving
  fixture files, `POST /api/runs` with `mode: "mock"` starting the replay.

**Accept:** FE can connect to `/ws/events`, receive the full storyline, and load every
referenced GLB; a test checks every fixture line validates against the models.

**Status (done 2026-12-05):** contract v0.1.0 — 10 event types, REST models, annotation /
IntentSpec models; `contract/schema.json` + `frontend/src/contract.ts` generated (strict
`tsc` passes, union narrows on `type`); 28-event storyline with 16 GLBs + thumbnail; mock
backend with WebSocket replay, asset server, CORS, `MOCK_INTENT` intent parser that takes
the region from raycast hits. 20 backend tests. Walkthrough for FE: `contract/README.md`.

## M1 — CAD core + gate (P0, BE)
- `workspace_template/`: `project.md`, chassis interface notes, `lib/fasteners.py`,
  `lib/spec_loader.py`, `parts/chassis_base.py` (deck, wheel mounts, M3 holes), `assembly.py`.
- `cad/runner.py`: build each part in a subprocess with timeout; cache by (file hash, spec
  rev); export per-part GLB (solid / ghost / keepouts / clearances as separate nodes, named)
  and assembly GLB; metadata JSON (bbox, volume, mass at default density).
- `cad/verifier.py`: build check, pairwise overlap with bbox broad phase, keep-out, tool
  clearance, contract conformance (hole probe); clash mesh export; `Report` model. runout
  adapter behind `RUNOUT_ENABLED` (same `Report`, contact-tolerance handling per §12.2).
- `spec/store.py`: parse/write notes, keyword search, deps graph, spec diff.

**Accept (pytest, OCCT only):** chassis builds to valid GLB; two overlapping boxes →
`solid_clash` with correct volume (±1%) and centroid; touching parts sharing an interface →
pass; screw clearance blocked by a plate → `tool_access_blocked`; spec diff reports changed
fields and affected parts. Optional: the same clash test passes with runout when installed.

**Status (done 2026-12-05):** all accept checks pass (`tests/test_verifier.py`,
`test_runner.py`, `test_spec_store.py`; 45 tests + 1 runout test, which passes with
`--extra runout`). Also covered: keep-out violation, contract mismatch after a spec change
(the demo's step 6), locked-owner yielder, build errors/timeouts reported verbatim,
cache invalidation on spec change, neighbour pairs from ghosts. Parts build in our own
subprocess harness, not `agentcad run` (DESIGN §2). Chassis build ≈ 3 s cold, 0 s cached.

**Demo-quality follow-up (2026-12-05):** the template is now a believable robot base —
anodised tub with an M3 hole-grid deck, wheel brackets, bumper (`chassis_base`), treaded
tyres (`wheels`) and five-spoke hub motors (`wheel_hubs`); `lib/shapes.py` (soft fillets,
rounded boxes, slots); spec materials exported as glTF PBR; example agent parts in
`backend/app/agents/examples/` (LiDAR mount with DFA access holes, vented side cover, battery
box with lid) used by the fixtures, the M1 demo and later as few-shot examples; fixtures
rebuilt from real runner + gate output. Found and fixed on the way: cache keys now ignore
bookkeeping spec fields (adding a part note no longer rebuilds everything); gate pairwise
results memoised and broad phase uses fast boxes (cold 7 s → 0.8 s, warm 50 ms); hole probe
limited to `min_wall_mm`; affected parts no longer propagate through the interface owner
(demo step 6). Visual check: `backend/spike/m1_gate_demo.py` + `m1_viewer.html`.

## M2 — Design repo, worktrees, guard (P0, BE)
- `vcs/git_manager.py`: init design repo from template, create/remove worktrees, merge to
  integration branch, checkpoints with tags, revert-by-new-commit.
- Guard hook: path allowlist per worker; shell allowlist; unit-tested independently of LLMs.

**Accept:** two worktrees edit two parts concurrently and both merge; a write to another
agent's file or to `spec/` is rejected with a clear message; revert restores an earlier
tree and history is preserved.

## M3 — Orchestrator + workers, mock first (P0, BE)
- Event bus + WebSocket from M0.5, now fed by the real orchestrator.
- Orchestrator: plan → spawn workers (asyncio, `MAX_PARALLEL_AGENTS`) → ghost-first phase →
  continuous integration on each worker save → negotiation (yielder rule, ≤3 rounds) →
  merge → checkpoint.
- `agents/mock.py`: scripted lidar / cover / battery trajectories with a deliberate clash
  and repair, driven through the real gate (replaces the M0.5 fixture replay).
- Real Claude workers via Agent SDK: tools from `tools.py` (spec read/search instead of
  gbrain), build123d few-shots, build errors fed back verbatim, 3 attempts. Reliability is
  the focus, because the live demo uses real workers.

**Accept:** with `MOCK_LLM=true`, one API call runs the full storyline end-to-end and
emits the expected event sequence (test asserts it; it also validates against the
contract). With real Claude, the prompt "add a LiDAR mount on the front deck holes and a
battery box at the rear" produces two merged parts that pass the gate.

### M2 + M3 status (demo scope, 2026-12-05)
Decided with the user: no edge-case hardening, focus on the demo. **No per-agent worktrees**:
agents share one design repo (`../workspace`, its own git repo) and the guard lets each write
only `parts/<part>.py`; a part becomes "last good" only when its gate check passes, so a
half-finished part never breaks others. Git gives checkpoints `cp/<n>` and revert.
Real agents work end to end (`app/agents/orchestrator.py`): planner (orchestrator model,
structured JSON) → spec notes for new parts → parallel workers (Agent SDK, tools
`report_progress`, `list_parts`, `read_spec`, `search_spec`, `build_and_check`) → final gate
→ checkpoint → `assembly.updated`. Verified: "add a LiDAR mount" (71 s, contract mismatch
self-repaired) and "make it 20 mm taller + add a battery box" in parallel (77 s, 2 repairs).
Try it: `MOCK_LLM=false uv run uvicorn app.main:app --port 8000`, open
`http://localhost:8000/` (the single-page UI then; the React UI since A5), or `uv run python scripts/run_agents.py "<prompt>"`.
Switched to GPT as default (2026-12-05): `gpt-6.2-sol` planned 3 agents for "LiDAR mount +
battery box with lid", all merged in 96 s with two gate-driven repairs.
Not done yet: scripted mock agents through the real gate (the fixture replay is the
backup), negotiation rounds between two active agents, worker budget limits.

### Design intent (2026-12-05)
Product brief + design review are in (DESIGN §5.4). Verified: the onboarding chat asked 3
targeted questions, then drafted 6 principles; "add four 6 mm ventilation holes on top of the
battery_box_lid" was flagged as a conflict with "P3 Protect electronics from rain and dust",
with two alternatives (sealed heat spreader, splash-protected side vents); choosing one ran
that instead.

### Trajectory graph (2026-12-05)
Agent work is shown as a git-log-style graph (live page, bottom panel): main lane = plan,
design review, final gate, checkpoint; one lane per agent; one node per saved code version
with build / gate / step badges; undo forks (abandoned versions greyed), `after` edges,
merges into the checkpoint. Click a node for its diff, narration, steps and checks, and
"show in 3D" (time travel to that version's build). Data: contract 0.7.0 (`version_id` /
`parent_id` on agent.code, `agent.build`, attribution on gate/tool/diff/message, run
`base_commit` + agent `after`, checkpoint `merged`); every run is persisted to
`workspace/build/_runs/<run>.jsonl` (`GET /api/history`, `/api/runs/{id}/events`).

## M4 — Viewer + monitoring UI (P0, FE)
Developed against `contract/fixtures` from M0.5, then against the live backend.
- Vite/R3F app: assembly GLB, orbit controls, Z-up, part picking.
- Zustand store fed by WebSocket; AgentBoard cards; raw log drawer.
- Agent colour overlays, focus bbox outline, floating labels, clash meshes, ghost
  wireframes, layer toggles; prompt box that calls `POST /api/runs`.

**Accept:** in mock mode a viewer can follow the whole storyline visually: ghosts appear,
solids converge, clash turns red then resolves, final assembly shown. (This is the
first full demoable state.)

## M5 — Multimodal annotation (P0 — core of the demo; FE + BE)
Decided 2026-12-05: **multiple captured views + numbered callouts with notes**, and
annotations can **add and edit** parts (DESIGN §8). The contract changes to v0.2 at the start
of M5 (order kept: M2 → M3 → M5 backend); FE should build the overlay against the v0.2 shape
in DESIGN §8 rather than the v0.1 single-view `AnnotationPayload`.
- Contract v0.2: `AnnotationRequest {prompt?, views[], callouts[{id, note, strokes[{view_id,
  ...}]}]}`; IntentSpec entries per callout with `action`; regenerate schema + TS; update
  fixtures with a multi-view example.
- FE: capture strip (several frozen views), callout markers ①②③ with note fields, pen /
  circle / freeform per view assigned to the active callout; raycast subsampled stroke pixels
  → world hits + part names.
- BE: `vision/gemini.py` IntentSpec with structured output from all views; `MOCK_INTENT`
  path (region = bbox of a callout's hits across views; action/feature from note keywords);
  `POST /api/intent` and `POST /api/runs` with an annotation; orchestrator routes `add_part`
  to a new agent and edits to the owning agent; clarification event when ambiguous.

**Accept:** (1) circling the front deck in two views under callout ① "LiDAR mount here"
yields one IntentSpec entry whose region contains the deck holes, and the run starts a new
lidar agent; (2) circling the side cover under callout ② "add 4 vent slots here" yields an
`edit_part` entry targeting `side_cover`, and the cover's agent re-builds it with slots that
pass the gate; (3) the mock IntentSpec path works offline.

**Status (done 2026-12-07, after the hackathon):** contract 0.9.0 (`Annotation`, per-callout
`IntentSpec`); vision parsing on OpenAI or Anthropic (`app/vision/intent.py`, the planned
Gemini path was dropped); the run reads the sketch first and stops with questions when a
callout is unclear; sketch mode in the React UI. The mock demo has a scripted sketch step
("Cut vent slots here" on the Pi 5 mount), covered by the e2e test.

## M6 — Drill-down, spec-change interrupts, timeline (P1, only if ahead)
- Part drill-down panel (isolated view, ghost vs current, script diff, linked spec notes).
- Spec editing endpoint/UI for interface values; interrupt + re-plan for affected workers
  only.
- Timeline with thumbnails; revert.

**Accept:** changing deck hole x mid-run interrupts only dependents (test asserts which
agents received `agent.interrupted`); revert from the timeline restores the viewport.

## M7–M9 — Out of scope for the hackathon
M7 Proposals / DFA, M8 Variants, M9 Datasheets — see DESIGN §6, §9, §10.

## M10 — Demo hardening (always last, both)
- Seeded demo checkpoint, mock fallback switch in the UI, runout on/off toggle, README with
  one-command start, recorded backup video.

---

## Working method
- Tests first for the geometry gate, spec diff, guard, orchestrator event sequence and
  contract fixtures — these are the parts the demo's claim rests on.
- Mock mode is built before real LLM calls; the UI is built against mock events.

### Git and collaboration
- `main` is always runnable. Work on short-lived branches (`be/<topic>`, `fe/<topic>`) and
  merge via PR; small PRs, merged often (several per day).
- BE owns `backend/`, `workspace_template/`; FE owns `frontend/`. `contract/` and `docs/`
  changes are reviewed by both.
- Contract changes: update the Pydantic models, regenerate `contract/schema.json` and
  `frontend/src/contract.ts` in the same PR, and update fixtures if affected.
- Never commit `.env`, `workspace/`, build artifacts or API keys. `.env.example` lists every
  variable.
- Run Claude Code `/code-review` on a PR before merging.
