# CadFactory

Multi-agent "Software Factory" for 3D CAD: several AI agents design parts of a robot
enclosure in parallel, a verification gate keeps them from breaking each other's work, and
a web UI shows in 3D what every agent is doing.

Status: hackathon prototype, under construction. See [docs/PLAN.md](docs/PLAN.md) for
milestones and who owns what, and [docs/DESIGN.md](docs/DESIGN.md) for the architecture.

## Setup

> Full one-command setup is added in milestone M0. Until then:

**Backend** (WSL2 Ubuntu 24.04, or Linux/macOS; repo on the Linux filesystem, not `/mnt/c`):
- [uv](https://docs.astral.sh/uv/) — Python 3.12 is installed and pinned by uv.
- `cp .env.example .env` and fill in the API keys (or keep `MOCK_LLM=true`).
- Optional: runout for GPU/CPU clash checks — see DESIGN §12.2. No CUDA required.

**Frontend** (any OS):
- Node 22 (e.g. `nvm install 22`). Ubuntu's packaged Node 18 is too old for Vite.

## Contributing
Branch from `main` (`be/<topic>` or `fe/<topic>`), keep PRs small, and get the other side's
review for anything under `contract/` or `docs/`. Details in PLAN.md, "Git and collaboration".

## License
MIT — see [LICENSE](LICENSE).
