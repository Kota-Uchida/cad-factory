# CadFactory

[![CI](https://github.com/Kota-Uchida/cad-factory/actions/workflows/ci.yml/badge.svg)](https://github.com/Kota-Uchida/cad-factory/actions/workflows/ci.yml)

![CadFactory: AI agents design a rover in 3D](thumbnail.png)

Multi-agent "Software Factory" for 3D CAD: several AI agents design parts of a robot
enclosure in parallel, a verification gate keeps them from breaking each other's work, and
a web UI shows in 3D what every agent is doing.

Status: hackathon prototype, under construction. See [docs/PLAN.md](docs/PLAN.md) for
milestones and who owns what, and [docs/DESIGN.md](docs/DESIGN.md) for the architecture.

## Setup

### Backend (WSL2 Ubuntu 24.04, or Linux/macOS)
Keep the repo on the Linux filesystem (e.g. `~/cad-factory`), never under `/mnt/c`.

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/). uv downloads and
   pins Python 3.12 itself.
2. Install dependencies (~1.5 min the first time):
   ```bash
   cd backend
   uv sync                      # add --extra runout for the optional GPU/CPU clash checker
   ```
3. Configure:
   ```bash
   cp ../.env.example ../.env   # add OPENAI_API_KEY, or set LLM_PROVIDER=mock
   ```
4. Check the toolchain:
   ```bash
   uv run python scripts/check_install.py   # prints ALL PASS
   uv run pytest -q
   ```
5. VS Code: select `backend/.venv/bin/python` as the Python interpreter.
6. Run the backend (mock mode, no API keys needed):
   ```bash
   uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
   Then connect to `ws://localhost:8000/ws/events` and `POST /api/runs` — see
   [contract/README.md](contract/README.md).

**runout (optional):** `uv sync --extra runout`. It runs on CPU without CUDA. On WSL with
an NVIDIA GPU, make sure `/usr/lib/wsl/lib` is first on `LD_LIBRARY_PATH` (a sourced ROS
environment hides it). The first run compiles kernels for ~1 min. See DESIGN §12.2.

**ROS users:** if ROS is sourced in your shell, its `PYTHONPATH` is visible to the venv;
pytest is already configured to ignore ROS's plugins.

### Frontend (any OS)
Node 22 is required (Ubuntu's packaged Node 18 is too old for Vite). With
[nvm](https://github.com/nvm-sh/nvm): `nvm install 22`.

React + TypeScript + Vite in `frontend/`.

```bash
cd frontend
npm ci
npm run build        # writes frontend/dist; the backend then serves the UI at http://localhost:8000/
npm run dev          # or: hot-reload dev server at http://localhost:5173, proxying to the backend on :8000
```

Set `CADFACTORY_BACKEND` to point the dev server at a backend on another address. The viewer
follows the coordinate rules in DESIGN §7.5 (design frame is mm Z-up; GLBs are standard glTF;
one root group maps between them).

**Using the UI.** Describe a change and press Run: you watch each agent's plan, thoughts, tool
calls and code, and its part being built in 3D (green = new, blue = changed, red = clash).
While agents work you can message one, undo its last edit or stop it. Hover the model and
press **C** (or Ctrl+click) to ask about a spot; 🎯 Pick (or Alt) references a hole, slot or
face in the request. ✏️ Sketch lets you capture several views, circle or draw on them under
numbered callouts (①②③) with a note each, and send that as the request; the run shows how
it read the sketch and stops to ask if a callout is unclear. A request that breaks a *critical* principle of the product brief
(📋 Brief) pauses for your decision. Once the brief is agreed, the plan agent drafts a development plan
(🗺 Plan): stages from the brief to the product, which you revise, confirm and run one by one.
After every merge, engineering checks (sidebar, and badges in 3D) look for floating parts,
the centre of gravity and tip-over angle, thin walls and print overhangs; they never block a
merge. Agents get the findings for their own part while they work and fix what they can;
**Fix** turns any remaining finding into a request.
When an agent's part is done, it gets a visual review: the part is rendered in the
assembly and a vision model says whether it makes sense and looks natural. The agent acts
on the critique, and you see the same views and critique on its card. If major issues are
still open when it wants to finish, it waits for you: accept the part, or send it back. The graph below the viewer shows every code version per
agent; any version can be viewed in 3D, and past runs are in its menu. ⟲ Reset restores a
checkpoint. Without API keys, `LLM_PROVIDER=mock` plays a scripted demo.

## Contributing
Branch from `main`, keep PRs small, and open a PR; don't push to `main` directly.
CI (`.github/workflows/ci.yml`) must pass. It runs without API keys:

```bash
cd backend
uv run ruff check app tests scripts
uv run pytest -q
uv run python scripts/export_contract.py --check   # after changing app/models/ (needs Node 22)

cd ../frontend
npm run typecheck && npm run lint && npm test
npm run build && npx playwright install chromium && npm run e2e   # the scripted demo through the UI
```

To record the demo video (1920×1080, scripted mock agents, needs ffmpeg): `cd frontend && npm run video`.
It writes `frontend/video/out/cadfactory-demo.mp4`; the storyboard is in `frontend/video/demo.video.ts`.

## Security
CadFactory runs part scripts written by an LLM. Builds get no API keys, run with resource
limits and an audit hook that blocks network access, other programs and writes outside
their output folder. That hook is a guardrail, not a sandbox: for real isolation use a
container or VM. The server accepts only local clients unless `ALLOW_REMOTE=true`.
Details and how to report a vulnerability: [SECURITY.md](SECURITY.md).

## License
MIT — see [LICENSE](LICENSE). Third-party licences: [NOTICE](NOTICE).
