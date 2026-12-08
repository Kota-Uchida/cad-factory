# CadFactory

Hackathon prototype: a multi-agent "Software Factory" for 3D CAD (robot enclosure design).
Multiple AI agents edit parts of one assembly in parallel; a verification gate prevents
destructive interference; a web UI shows what each agent is doing and aiming for in 3D.

- Design: [docs/DESIGN.md](docs/DESIGN.md) — read before changing architecture.
- Plan, scope, owners: [docs/PLAN.md](docs/PLAN.md) — work milestone by milestone.
- Frontend–backend contract: DESIGN §7.4 and `contract/` — the only interface between the
  two halves of the team. Coordinates and GLB convention: DESIGN §7.5 (design frame is
  mm Z-up; GLBs are standard glTF m Y-up; the viewer's root group maps them back).

## Team
Two developers working in parallel: **BE** owns `backend/` and `workspace_template/`,
**FE** owns `frontend/`. Stay inside your own area unless the task says otherwise;
`contract/` and `docs/` changes need both people's review. See PLAN.md "Git and collaboration".

## Rules
- All docs, code, comments and commit messages in **English** (team members sometimes write
  in Japanese).
- Backend: develop, test and run inside WSL2 (Ubuntu 24.04) or native Linux/macOS. Never place
  the repo or the design workspace under `/mnt/c`. Frontend: any OS with Node 22.
- Python 3.12 via `uv` (OCP / agentcad do not support 3.13+).
- Keep the scripted mock provider (`LLM_PROVIDER=mock`) and tests for the gate, spec diff,
  guard, orchestrator event sequence and contract working; CI must not need API keys.
- Never edit `contract/schema.json` or `frontend/src/contract.ts` by hand; regenerate them.
- Never commit `.env`, API keys, `workspace/` or build artifacts.
- Every milestone must end in a runnable state that meets its acceptance check in PLAN.md.
- Work on a branch and open a PR; don't push to `main` directly.

## Decisions (2026-12-05)
- Deadline is under 24 h: scope is M0–M5 (M5 sketch annotation is a must-have), then M10.
  M6 only if ahead; M7–M9 are out.
- Live demo runs real LLM workers; the scripted mock provider (`LLM_PROVIDER=mock`) is the backup.
- Models (changed 2026-12-05): **OpenAI GPT is the default** (`LLM_PROVIDER=openai`, default
  model `gpt-6.2-sol`) for the planner, the CAD workers and sketch vision (replaces Gemini).
  `LLM_PROVIDER=anthropic` runs the same loop on the Anthropic Messages API. Model IDs live in
  `.env` (see `.env.example`). Shell env vars override `.env`: unset a stale exported
  `OPENAI_API_KEY` when starting the backend.
- Geometry gate: OCCT is the baseline and the only engine tests depend on. runout is an
  optional uv extra behind `RUNOUT_ENABLED` (runs on CPU without CUDA). Details and the WSL
  `LD_LIBRARY_PATH` fix are in DESIGN §12.2.
- Tools: agentcad is the CAD runtime. gbrain and gstack are deferred (workers get plain
  read/search tools over `spec/*.md`).
- agentcad: use only local commands (`run`, `render`, `inspect`, `measure`, `export`,
  `diff`, `check-spec`). Never call `account`, `cloud`, `feedback`, `subscribe` or `docs`;
  those contact agentcad.dev. Always pass `--no-daemon` from the backend.
- Parts build only through `app/cad/runner.py` (subprocess, timeout, cache keyed on part
  script + `lib/` + `spec/`); never import a part script into the backend process.
- Part scripts follow DESIGN §4.2: `build(spec) -> {"solid", "ghost", "keepouts",
  "tool_clearances", "features"}` in assembly coordinates; screws via `lib/fasteners.py` so
  driver-access cylinders exist for the gate.
- Parts should look manufactured: use `lib/shapes.py` (`soft_fillet`, `rounded_box`, `slot`)
  and give every part note a `material` from `project.md`. `backend/app/agents/examples/`
  holds the reference part scripts (also the mock agents' output and few-shot examples).
- GLBs are written by `app/cad/gltf.py` (DESIGN §7.5), never by build123d's `export_gltf`.
  Node names use `__` as separator; part IDs are snake_case without `__`.
- With ROS sourced, `PYTHONPATH` and `LD_LIBRARY_PATH` point into `/opt/ros`; pytest is
  configured to ignore ROS plugins, and runout needs `/usr/lib/wsl/lib` prepended.
- Design intent (DESIGN §5.4): a confirmed product brief (`spec/brief.md`) is required
  before real agents run; every request passes a design review against it, and conflicts
  pause the run for the human. Planner and workers get the brief in their prompts.
- Development plan (DESIGN §5.5, 2026-12-07): a plan agent turns the confirmed brief into
  stages (`spec/plan.md`); each stage runs as a normal run, and its progress is committed
  with the run's checkpoint.
- Engineering checks (DESIGN §6.1, 2026-12-07): floating parts, stability (CoG, tip angle),
  wall thickness and print overhangs run after every merge; they are advisory and never
  block a merge. Agents get their part's findings from `build_and_check` and fix what they
  can. Bought parts (boards, batteries) go in a part's `components`, not its solid.
- Visual review (DESIGN §6.2, 2026-12-07): when an agent's part is done (its own call, or
  automatically when it finishes), `app/cad/render.py` renders it headlessly (numpy, no
  GPU/X) and a vision model critiques it against the task, brief and script, looking first
  for unnecessary features. Findings are short titles pinned in 3D (`ReviewSheet.locate`).
  At most two per agent per run (the human can grant more). Open major findings at finish
  wait for the human: Fix / Fine / Other per pin, or merge as is. Keep UI text short. Workers follow
  design rules (every feature has a purpose, no local patching, model carried items as
  components).
- Screw access (DESIGN §6): the driver space is a slim bit then the full driver; a part's own
  walls blocking it are a gate error. A part may cover the screws of a part it is screwed onto
  (`"mounts_on"` in build(), parts must touch). `lib/` is synced from `workspace_template/`.
- Node 22 is required for the frontend (Ubuntu's Node 18 is too old for Vite); use nvm.

## Reference projects (READMEs checked 2026-12-05)
- agentcad (`pip install agentcad`, Python 3.10–3.12): CLI and MCP server for build123d —
  run, inspect, measure, render, export, diff; JSON on stdout.
- runout (`pip install "runout[boolean,step]"`): Warp GPU/CPU clearance, overlap volume,
  wall thickness, swept removal; `--json`, exit codes 0/1/2; exports the clash region as STL.
- gbrain, gstack: deferred; note format stays gbrain-compatible.
- text-to-cad: reference for build123d prompts only. Do not install it: its installer sends
  usage data by default.
