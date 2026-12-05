"""Run real Claude agents on a prompt from the command line (no UI needed).

    uv run python scripts/run_agents.py "Add a LiDAR mount on the front deck holes"
    uv run python scripts/run_agents.py --workspace /tmp/ws --fresh "..."

Uses (and creates on first use) the design repo at ../workspace (or --workspace). Prints the
event stream in a readable form; the same events go to the WebSocket when run via the API.
"""

from __future__ import annotations

import argparse
import asyncio
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.agents.orchestrator import Orchestrator
from app.config import REPO_DIR, get_settings
from app.events import EventBus
from app.vcs.design_repo import DesignRepo

ICON = {"run.started": "▶", "run.finished": "■", "agent.update": "•", "gate.report": "⛨",
        "assembly.updated": "◆", "checkpoint.created": "⚑", "log": " "}


def show(e, t0: float) -> None:
    t = f"{time.perf_counter() - t0:6.1f}s"
    if e.type == "agent.update":
        print(f"{t} • [{e.agent_id:>8}] {e.status.value:<10} {e.step}")
    elif e.type == "gate.report":
        conf = "; ".join(f"{c.type.value} {c.part_a}×{c.part_b} {c.volume_mm3}"
                         for c in e.conflicts)
        print(f"{t} ⛨ gate {e.scope.value} {'PASS' if e.passed else 'FAIL'} {conf}")
    elif e.type == "log":
        if e.level != "debug":
            print(f"{t}   [{e.agent_id or 'orch':>8}] {e.message[:220]}")
    elif e.type == "run.started":
        print(f"{t} ▶ run: " + ", ".join(f"{a.agent_id}→{a.part} ({a.task})" for a in e.agents))
    elif e.type == "run.finished":
        print(f"{t} ■ {e.outcome.value}: {e.summary}")
    else:
        print(f"{t} {ICON.get(e.type, '?')} {e.type}")


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("prompt")
    ap.add_argument("--workspace", type=Path, default=REPO_DIR / "workspace")
    ap.add_argument("--fresh", action="store_true", help="recreate the workspace from template")
    args = ap.parse_args()

    if args.fresh and args.workspace.exists():
        shutil.rmtree(args.workspace)
    repo = DesignRepo(args.workspace)
    repo.ensure(REPO_DIR / "workspace_template")
    bus = EventBus()
    orch = Orchestrator(get_settings(), bus, repo, args.workspace / "build")
    q = bus.subscribe()
    t0 = time.perf_counter()

    async def printer():
        while True:
            show(await q.get(), t0)

    p = asyncio.create_task(printer())
    print("building baseline (cached after the first run)...")
    await orch.build_baseline()
    print(f"baseline: {sorted(orch.last_good)} in {time.perf_counter() - t0:.1f}s")
    await orch.run("r_cli", args.prompt)
    await asyncio.sleep(0.2)
    p.cancel()
    print(f"workspace: {args.workspace}  checkpoints: {repo.checkpoints()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
