"""FastAPI app: REST + WebSocket hub + asset server (DESIGN §7.4).

Run from backend/:  uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import FIXTURES_DIR, REPO_DIR, Settings, get_settings
from .events import EventBus
from .models import (
    CONTRACT_VERSION,
    AssemblyState,
    CreateRunRequest,
    CreateRunResponse,
    ErrorResponse,
    Health,
    IntentRequest,
    IntentResponse,
)
from .models.events import RunMode
from .replay import initial_assembly, load_fixture
from .runs import ModeNotAvailableError, RunBusyError, RunManager, RunNotFoundError
from .vision.mock_intent import mock_intent

FIXTURE_FILE = FIXTURES_DIR / "demo_run.jsonl"
FIXTURE_ASSETS = FIXTURES_DIR / "assets"


def _refuse_mounted_windows_path(path: Path) -> None:
    if str(path.resolve()).startswith("/mnt/"):
        raise RuntimeError(f"{path} is under /mnt/; keep the repo on the Linux filesystem")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    _refuse_mounted_windows_path(REPO_DIR)

    bus = EventBus()
    fixture = load_fixture(FIXTURE_FILE)
    runs = RunManager(bus, fixture, settings.mock_speed)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        start = initial_assembly(fixture)
        if start is not None:
            bus.publish(start.model_copy(update={"run_id": None}))
        yield
        await runs.shutdown()

    app = FastAPI(title="CadFactory", version=CONTRACT_VERSION, lifespan=lifespan)
    app.state.bus = bus
    app.state.runs = runs
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    errors = {409: {"model": ErrorResponse}, 404: {"model": ErrorResponse},
              501: {"model": ErrorResponse}}

    @app.get("/api/health", response_model=Health)
    def health() -> Health:
        return Health(
            contract_version=CONTRACT_VERSION,
            default_mode=RunMode.mock if settings.mock_llm else RunMode.real,
            mock_intent=settings.mock_intent,
            runout_enabled=settings.runout_enabled,
        )

    @app.get("/api/assembly", response_model=AssemblyState)
    def assembly() -> AssemblyState:
        last = bus.last_assembly
        return AssemblyState(
            commit=last.commit if last else None,
            assembly_url=last.assembly_url if last else None,
            parts=last.parts if last else [],
            last_report=bus.last_report,
            active_run_id=runs.active_run_id,
        )

    @app.post("/api/runs", response_model=CreateRunResponse, status_code=202, responses=errors)
    async def create_run(req: CreateRunRequest) -> CreateRunResponse:  # needs the event loop
        mode = req.mode or (RunMode.mock if settings.mock_llm else RunMode.real)
        try:
            run_id = runs.start(mode)
        except RunBusyError as e:
            raise HTTPException(409, str(e)) from e
        except ModeNotAvailableError as e:
            raise HTTPException(501, str(e)) from e
        return CreateRunResponse(run_id=run_id, mode=mode)

    @app.post("/api/runs/{run_id}/cancel", status_code=204, responses=errors)
    async def cancel_run(run_id: str) -> None:
        try:
            await runs.cancel(run_id)
        except RunNotFoundError as e:
            raise HTTPException(404, f"no active run {run_id}") from e

    @app.post("/api/intent", response_model=IntentResponse, responses=errors)
    def intent(req: IntentRequest) -> IntentResponse:
        if not settings.mock_intent:
            raise HTTPException(501, "Gemini intent parsing arrives in M5; set MOCK_INTENT=true")
        spec = mock_intent(req.prompt, req.annotation)
        return IntentResponse(intent=spec, needs_clarification=bool(spec.open_questions))

    @app.websocket("/ws/events")
    async def events(ws: WebSocket) -> None:
        await ws.accept()
        queue = bus.subscribe()  # subscribe before the snapshot so nothing falls in between
        try:
            sent = 0
            for event in bus.snapshot():
                await ws.send_text(event.model_dump_json())
                sent = max(sent, event.seq)
            while True:
                event = await queue.get()
                if event.seq > sent:
                    await ws.send_text(event.model_dump_json())
        except (WebSocketDisconnect, asyncio.CancelledError):
            pass
        finally:
            bus.unsubscribe(queue)

    app.mount("/assets", StaticFiles(directory=FIXTURE_ASSETS), name="assets")
    return app


app = create_app()
