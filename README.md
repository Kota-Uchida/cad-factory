# CadFactory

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
   cp ../.env.example ../.env   # fill in API keys, or keep MOCK_LLM=true / MOCK_INTENT=true
   ```
4. Check the toolchain:
   ```bash
   uv run python spike/spike_cad.py   # prints ALL PASS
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

The frontend must follow the coordinate rules in DESIGN §7.5 (design frame is mm Z-up;
GLBs are standard glTF; one root group maps between them). A minimal reference viewer is
in `backend/spike/viewer.html`:
```bash
cd backend && uv run python spike/spike_cad.py      # writes spike/out/spike.glb
uv run python -m http.server 8765 --bind 127.0.0.1 --directory spike
# open http://localhost:8765/viewer.html — the panel must show PASS
```

## Contributing
Branch from `main` (`be/<topic>` or `fe/<topic>`), keep PRs small, and get the other side's
review for anything under `contract/` or `docs/`. Details in PLAN.md, "Git and collaboration".

## Security
CadFactory runs part scripts written by an LLM. Builds get no API keys, run with resource
limits and an audit hook that blocks network access, other programs and writes outside
their output folder. That hook is a guardrail, not a sandbox: for real isolation use a
container or VM. The server accepts only local clients unless `ALLOW_REMOTE=true`.
Details and how to report a vulnerability: [SECURITY.md](SECURITY.md).

## License
MIT — see [LICENSE](LICENSE). Third-party licences: [NOTICE](NOTICE).
