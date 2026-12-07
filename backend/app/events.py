"""In-process event bus feeding the WebSocket hub.

Producers call ``publish``; the bus stamps ``seq`` and ``ts``, keeps the history of the
current run (so a client that connects mid-run is replayed the state), and fans the event
out to every subscriber queue.
"""

from __future__ import annotations

import asyncio
import itertools
from datetime import UTC, datetime
from pathlib import Path

from .models.events import AssemblyUpdated, ChecksReport, Event, EventBase, GateReport, RunStarted

QUEUE_SIZE = 1000


class EventBus:
    def __init__(self, persist_dir: Path | None = None) -> None:
        self.persist_dir = persist_dir  # one JSONL per run (history, survives restarts)
        self._seq = itertools.count(1)
        self._subscribers: set[asyncio.Queue[Event]] = set()
        self._run_history: list[Event] = []
        self.last_assembly: AssemblyUpdated | None = None
        self.last_report: GateReport | None = None
        self.last_checks: ChecksReport | None = None

    def publish(self, event: EventBase) -> Event:
        event = event.model_copy(update={"seq": next(self._seq), "ts": datetime.now(UTC)})
        if isinstance(event, RunStarted):
            self._run_history = []
        if isinstance(event, AssemblyUpdated):
            self.last_assembly = event
        if isinstance(event, GateReport):
            self.last_report = event
        if isinstance(event, ChecksReport):
            self.last_checks = event
        self._run_history.append(event)
        self._persist(event)
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:  # a stuck client must not block the producers
                self._subscribers.discard(queue)
        return event

    def _persist(self, event: Event) -> None:
        if self.persist_dir is None:
            return
        if (event.type == "agent.thought" and not event.done) or \
                (event.type == "agent.code" and event.status == "typing"):
            return  # streaming fragments: only the final text / saved code is kept
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        name = event.run_id or "_global"
        with (self.persist_dir / f"{name}.jsonl").open("a", encoding="utf-8") as f:
            f.write(event.model_dump_json() + "\n")

    def snapshot(self) -> list[Event]:
        """Events a newly connected client needs: current assembly, the last engineering
        checks, the current run."""
        events: list[Event] = list(self._run_history)
        if self.last_checks is not None and self.last_checks not in events:
            events.insert(0, self.last_checks)
        if self.last_assembly is not None and self.last_assembly not in events:
            events.insert(0, self.last_assembly)
        return events

    def subscribe(self) -> asyncio.Queue[Event]:
        queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=QUEUE_SIZE)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[Event]) -> None:
        self._subscribers.discard(queue)
