"""Run lifecycle: at most one active run at a time (single local user)."""

from __future__ import annotations

import asyncio
import secrets

from .events import EventBus
from .models.events import Event, RunMode
from .replay import replay


class RunBusyError(Exception):
    pass


class RunNotFoundError(Exception):
    pass


class ModeNotAvailableError(Exception):
    pass


class RunManager:
    def __init__(self, bus: EventBus, fixture: list[Event], mock_speed: float) -> None:
        self.bus = bus
        self.fixture = fixture
        self.mock_speed = mock_speed
        self.active_run_id: str | None = None
        self._task: asyncio.Task[None] | None = None

    def start(self, mode: RunMode) -> str:
        if self._task is not None and not self._task.done():
            raise RunBusyError(f"run {self.active_run_id} is still active")
        if mode is RunMode.real:
            raise ModeNotAvailableError("real mode arrives in M3; use mode 'mock'")
        run_id = f"r_{secrets.token_hex(3)}"
        self.active_run_id = run_id
        self._task = asyncio.create_task(replay(self.bus, self.fixture, run_id, self.mock_speed))
        self._task.add_done_callback(lambda _: self._clear(run_id))
        return run_id

    def _clear(self, run_id: str) -> None:
        if self.active_run_id == run_id:
            self.active_run_id = None

    async def cancel(self, run_id: str) -> None:
        if run_id != self.active_run_id or self._task is None:
            raise RunNotFoundError(run_id)
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass

    async def shutdown(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
