"""Run lifecycle: at most one active run at a time (single local user)."""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import Awaitable, Callable

from .events import EventBus


class RunBusyError(Exception):
    pass


class RunNotFoundError(Exception):
    pass


NO_PROVIDER = ("no LLM configured: set OPENAI_API_KEY (or ANTHROPIC_API_KEY with "
               "LLM_PROVIDER=anthropic), or LLM_PROVIDER=mock for the scripted demo agents")


class RunManager:
    def __init__(self, bus: EventBus,
                 runner: Callable[..., Awaitable[None]] | None = None) -> None:
        self.bus = bus
        self.runner = runner
        self.active_run_id: str | None = None
        self._task: asyncio.Task[None] | None = None

    def start(self, prompt: str, references: list | None = None, annotation=None) -> str:
        if self.runner is None:
            raise RuntimeError(NO_PROVIDER)
        return self.start_task(
            lambda run_id: self.runner(run_id, prompt, references or [], annotation))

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
