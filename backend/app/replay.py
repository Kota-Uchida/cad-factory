"""Fixture replay: plays ``contract/fixtures/demo_run.jsonl`` through the event bus.

This is the M0.5 mock run. It lets the frontend be built against the real WebSocket and
asset server before the orchestrator exists (M3 replaces it with scripted agents that go
through the real gate). Timing comes from the fixture's ``ts`` gaps, divided by
``mock_speed`` and capped so a long gap never stalls the demo.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from .events import EventBus
from .models.events import AssemblyUpdated, Event, EventAdapter, RunFinished, RunOutcome

MAX_GAP_S = 3.0


def load_fixture(path: Path) -> list[Event]:
    with path.open(encoding="utf-8") as f:
        return [EventAdapter.validate_python(json.loads(line)) for line in f if line.strip()]


def initial_assembly(events: list[Event]) -> AssemblyUpdated | None:
    """The assembly before the run starts (the fixture's first assembly.updated)."""
    return next((e for e in events if isinstance(e, AssemblyUpdated)), None)


async def replay(
    bus: EventBus, events: list[Event], run_id: str, speed: float = 1.0
) -> None:
    """Publish the fixture's run events (from run.started on) under ``run_id``."""
    start = next(i for i, e in enumerate(events) if e.type == "run.started")
    prev_ts = None
    try:
        for event in events[start:]:
            if prev_ts is not None:
                gap = (event.ts - prev_ts).total_seconds() / max(speed, 1e-3)
                await asyncio.sleep(min(max(gap, 0.0), MAX_GAP_S))
            prev_ts = event.ts
            bus.publish(event.model_copy(update={"run_id": run_id}))
    except asyncio.CancelledError:
        bus.publish(
            RunFinished(
                seq=0, ts=events[0].ts, run_id=run_id,
                outcome=RunOutcome.cancelled, summary="Run cancelled by the user.",
            )
        )
        raise
