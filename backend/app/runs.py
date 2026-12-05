"""Run lifecycle: at most one active run at a time (single local user)."""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import Awaitable, Callable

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
    def __init__(self, bus: EventBus, fixture: list[Event], mock_speed: float,
                 real_runner: Callable[..., Awaitable[None]] | None = None) -> None:
        self.bus = bus
        self.real_runner = real_runner
        self.fixture = fixture
        self.mock_speed = mock_speed
        self.active_run_id: str | None = None
        self._task: asyncio.Task[None] | None = None

    def start(self, mode: RunMode, prompt: str = "", references: list | None = None) -> str:
        if self._task is not None and not self._task.done():
            raise RunBusyError(f"run {self.active_run_id} is still active")
        if mode is RunMode.real and self.real_runner is None:
            raise ModeNotAvailableError("real mode needs an LLM API key; use mode 'mock'")
        run_id = f"r_{secrets.token_hex(3)}"
        self.active_run_id = run_id
        coro = self.real_runner(run_id, prompt, references or []) if mode is RunMode.real \
            else \
            replay(self.bus, self.fixture, run_id, self.mock_speed)
        self._task = asyncio.create_task(coro)
        self._task.add_done_callback(lambda _: self._clear(run_id))
        return run_id

    def start_task(self, make_coro: Callable[[str], Awaitable[None]]) -> str:
        """Start any run coroutine (e.g. a follow-up) under the one-run-at-a-time rule."""
        if self._task is not None and not self._task.done():
            raise RunBusyError(f"run {self.active_run_id} is still active")
        run_id = f"r_{secrets.token_hex(3)}"
        self.active_run_id = run_id
        self._task = asyncio.create_task(make_coro(run_id))
        self._task.add_done_callback(lambda _: self._clear(run_id))
        return run_id

    on_idle: Callable[[], None] | None = None

    def _clear(self, run_id: str) -> None:
        if self.active_run_id == run_id:
            self.active_run_id = None
            if self.on_idle:
                asyncio.get_running_loop().call_soon(self.on_idle)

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
