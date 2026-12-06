"""FastAPI app: REST + WebSocket hub + asset server (DESIGN §7.4).

Run from backend/:  uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import BACKEND_DIR, FIXTURES_DIR, REPO_DIR, Settings, get_settings
from .events import EventBus
from .local_only import LocalOnlyMiddleware
from .models import (
    CONTRACT_VERSION,
    AgentControlResponse,
    AgentMessageRequest,
    AgentSessionInfo,
    AgentSessionList,
    AgentUndoRequest,
    AssemblyState,
    BriefChatRequest,
    BriefChatResponse,
    BriefConfirmRequest,
    BriefDoc,
    BriefState,
    CheckpointInfo,
    CheckpointList,
    ContinueRequest,
    CreateRunRequest,
    CreateRunResponse,
    ErrorResponse,
    FeatureRef,
    Health,
    IntentRequest,
    IntentResponse,
    PickRequest,
    ResetRequest,
    ReviewDecisionRequest,
    RunHistory,
    RunSummary,
)
from .models.events import AgentMessage, RunMode
from .replay import initial_assembly, load_fixture
from .runs import ModeNotAvailableError, RunBusyError, RunManager, RunNotFoundError
from .vision.mock_intent import mock_intent

FIXTURE_FILE = FIXTURES_DIR / "demo_run.jsonl"
FIXTURE_ASSETS = FIXTURES_DIR / "assets"
DEFAULT_WORKSPACE = REPO_DIR / "workspace"


def _refuse_mounted_windows_path(path: Path) -> None:
    if str(path.resolve()).startswith("/mnt/"):
        raise RuntimeError(f"{path} is under /mnt/; keep the repo on the Linux filesystem")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    WORKSPACE_DIR = Path(settings.workspace_dir) if settings.workspace_dir else DEFAULT_WORKSPACE
    WORKSPACE_BUILD = WORKSPACE_DIR / "build"
    _refuse_mounted_windows_path(REPO_DIR)

    bus = EventBus()
    fixture = load_fixture(FIXTURE_FILE)
    orch = None
    has_llm = (settings.llm_provider == "mock" or
               (settings.openai_api_key if settings.llm_provider == "openai"
                else settings.anthropic_api_key))
    if has_llm:  # real agents available (per-request mode or default)
        from .agents.orchestrator import Orchestrator
        from .vcs.design_repo import DesignRepo

        WORKSPACE_BUILD.mkdir(parents=True, exist_ok=True)
        orch = Orchestrator(settings, bus, DesignRepo(WORKSPACE_DIR), WORKSPACE_BUILD)
        bus.persist_dir = WORKSPACE_BUILD / "_runs"  # run history (real mode only)
    runs = RunManager(bus, fixture, settings.mock_speed,
                      real_runner=orch.run if orch else None)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if orch is not None and not settings.mock_llm:
            # real mode: the design repo's current assembly is the base layer
            orch.repo.ensure(REPO_DIR / "workspace_template")
            await orch.build_baseline()
            orch.publish_assembly()
        else:
            start = initial_assembly(fixture)
            if start is not None:
                bus.publish(start.model_copy(update={"run_id": None}))
            if orch is not None:
                orch.repo.ensure(REPO_DIR / "workspace_template")
        yield
        await runs.shutdown()

    app = FastAPI(title="CadFactory", version=CONTRACT_VERSION, lifespan=lifespan)
    app.state.bus = bus
    app.state.runs = runs
    app.add_middleware(LocalOnlyMiddleware, allow_remote=settings.allow_remote)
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
            llm_provider=settings.llm_provider,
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
        if mode is RunMode.real and orch is not None and orch.brief() is None \
                and settings.llm_provider != "mock":  # the demo captures the goal itself
            raise HTTPException(409, "No product brief yet: describe the product first "
                                     "(POST /api/brief/chat, then /api/brief/confirm).")
        try:
            run_id = runs.start(mode, req.prompt, req.references)
        except RunBusyError as e:
            # a real run takes further requests itself and answers with its own run id
            run_id = runs.active_run_id
            if mode is not RunMode.real or orch is None \
                    or not orch.submit(run_id, req.prompt, req.references):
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
            raise HTTPException(501, "vision intent parsing is not implemented yet; set MOCK_INTENT=true")
        spec = mock_intent(req.prompt, req.annotation)
        return IntentResponse(intent=spec, needs_clarification=bool(spec.open_questions))

    def _control(run_id: str, agent_id: str, action: str, fn) -> AgentControlResponse:
        if orch is None or runs.active_run_id != run_id:
            raise HTTPException(404, f"no active run {run_id}")
        try:
            detail = fn()
        except KeyError as e:
            raise HTTPException(404, f"no agent {agent_id} in this run") from e
        except NotImplementedError as e:
            raise HTTPException(501, str(e)) from e
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from e
        return AgentControlResponse(agent_id=agent_id, action=action, detail=detail)

    @app.post("/api/runs/{run_id}/agents/{agent_id}/message",
              response_model=AgentControlResponse, responses=errors)
    async def agent_message(run_id: str, agent_id: str, req: AgentMessageRequest):
        return _control(run_id, agent_id, "message",
                        lambda: orch.human_message(agent_id, req.text, review=True))

    @app.post("/api/runs/{run_id}/agents/{agent_id}/undo",
              response_model=AgentControlResponse, responses=errors)
    async def agent_undo(run_id: str, agent_id: str, req: AgentUndoRequest):
        return _control(run_id, agent_id, "undo", lambda: orch.human_undo(agent_id, req.note))

    @app.post("/api/runs/{run_id}/agents/{agent_id}/stop",
              response_model=AgentControlResponse, responses=errors)
    async def agent_stop(run_id: str, agent_id: str):
        return _control(run_id, agent_id, "stop", lambda: orch.human_stop(agent_id))

    RUNS_DIR = WORKSPACE_BUILD / "_runs"

    @app.get("/api/history", response_model=RunHistory)
    def history(limit: int = 50) -> RunHistory:
        """Past runs (newest first), from the persisted event logs."""
        out = []
        for f in RUNS_DIR.glob("r_*.jsonl"):
            started = prompt = mode = outcome = summary = None
            agents: list = []
            first_ts = None
            with f.open(encoding="utf-8") as fh:
                for line in fh:
                    try:
                        ev = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    first_ts = first_ts or ev.get("ts")
                    if ev.get("type") == "run.started":
                        started, prompt, mode = ev["ts"], ev["prompt"], ev["mode"]
                        agents = list(ev["agents"])
                    elif ev.get("type") == "agent.update" \
                            and ev["agent_id"] not in {a["agent_id"] for a in agents}:
                        # added during the run: not listed in run.started
                        agents.append({"agent_id": ev["agent_id"], "part": ev["part"],
                                       "color": ev["color"], "task": "added during the run",
                                       "after": None})
                    elif ev.get("type") == "run.finished":
                        outcome, summary = ev["outcome"], ev["summary"]
            if prompt is None:  # stopped before planning (e.g. at the design review)
                prompt = "(stopped before planning)"
            out.append(RunSummary(run_id=f.stem, started=started or first_ts, prompt=prompt,
                                  mode=mode, agents=agents, outcome=outcome, summary=summary))
        out.sort(key=lambda r: r.started or "", reverse=True)
        return RunHistory(runs=out[:limit])

    @app.get("/api/runs/{run_id}/events")
    def run_events(run_id: str) -> list[dict]:
        """All persisted events of one run (Event[] — see the contract)."""
        f = RUNS_DIR / f"{run_id}.jsonl"
        if not f.is_file() or "/" in run_id:
            raise HTTPException(404, f"no history for run {run_id}")
        return [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line]

    @app.get("/api/brief", response_model=BriefState, responses=errors)
    def get_brief() -> BriefState:
        if orch is None:
            raise HTTPException(501, "real agents not configured")
        b = orch.brief()
        return BriefState(exists=b is not None, rev=orch.brief_rev(),
                          brief=BriefDoc(**b) if b else None)

    @app.post("/api/brief/chat", response_model=BriefChatResponse, responses=errors)
    async def brief_chat(req: BriefChatRequest) -> BriefChatResponse:
        """Onboarding / editing chat: the AI asks questions and drafts the brief."""
        if orch is None or settings.llm_provider != "openai":
            raise HTTPException(501, "the brief chat needs LLM_PROVIDER=openai")
        from .agents.brief import interview

        return BriefChatResponse(**await interview(orch, req.message, req.restart))

    @app.post("/api/brief/confirm", response_model=BriefState, responses=errors)
    async def brief_confirm(req: BriefConfirmRequest) -> BriefState:
        if orch is None:
            raise HTTPException(501, "real agents not configured")
        orch.repo.ensure(REPO_DIR / "workspace_template")
        rev = await asyncio.to_thread(orch.write_brief, req.brief.model_dump(), req.changes)
        orch.brief_session = None
        return BriefState(exists=True, rev=rev, brief=req.brief)

    @app.post("/api/runs/{run_id}/review", response_model=AgentControlResponse, responses=errors)
    async def review_decision(run_id: str, req: ReviewDecisionRequest) -> AgentControlResponse:
        if orch is None or runs.active_run_id != run_id:
            raise HTTPException(404, f"no active run {run_id}")
        try:
            orch.resolve_review(req.decision, req.alternative)
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from e
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        return AgentControlResponse(agent_id="reviewer", action="message",
                                    detail=f"decision: {req.decision}", run_id=run_id)

    @app.get("/api/agents", response_model=AgentSessionList, responses=errors)
    def agent_sessions() -> AgentSessionList:
        """Finished agents whose conversation can be continued."""
        if orch is None:
            raise HTTPException(501, "real agents not configured")
        return AgentSessionList(agents=[AgentSessionInfo(**a) for a in orch.session_list()])

    def _start_follow_up(agent_id: str, text: str) -> str:
        return runs.start_task(lambda run_id: orch.continue_run(run_id, agent_id, text))

    def _drain_follow_ups() -> None:
        if orch is not None and orch.pending and runs.active_run_id is None:
            agent_id, text = orch.pending.pop(0)
            orch.log(f"starting queued follow-up for {agent_id}: {text}")
            _start_follow_up(agent_id, text)
        elif orch is not None and orch.queued and runs.active_run_id is None:
            prompt, references = orch.queued.pop(0)
            orch.log(f"starting queued request: {prompt}")
            runs.start(RunMode.real, prompt, references)

    runs.on_idle = _drain_follow_ups

    @app.post("/api/agents/{agent_id}/continue", response_model=AgentControlResponse,
              responses=errors)
    async def agent_continue(agent_id: str, req: ContinueRequest) -> AgentControlResponse:
        """Send a finished agent a follow-up; it continues its own conversation in a new run
        (queued until the current run ends, if one is active)."""
        if orch is None or settings.llm_provider != "openai":
            raise HTTPException(501, "follow-ups need real agents with LLM_PROVIDER=openai")
        if agent_id not in orch.sessions:
            raise HTTPException(404, f"no finished conversation for agent {agent_id}")
        if runs.active_run_id is not None:
            st = orch.workers.get(agent_id)
            if st is not None and st.status in orch.ACTIVE:
                raise HTTPException(409, f"{agent_id} is still working: use Message instead")
            orch.pending.append((agent_id, req.text))
            orch.emit(AgentMessage, agent_id=agent_id, part=orch.sessions[agent_id]["task"].part,
                      action="continue", text=f"(queued) {req.text}")
            return AgentControlResponse(agent_id=agent_id, action="continue",
                                        detail="queued: continues when the current run finishes")
        run_id = _start_follow_up(agent_id, req.text)
        return AgentControlResponse(agent_id=agent_id, action="continue",
                                    detail="follow-up run started", run_id=run_id)

    @app.post("/api/pick", response_model=FeatureRef, responses=errors)
    async def pick(req: PickRequest) -> FeatureRef:
        """Pick mode: the B-rep feature under a clicked point (hole, slot, face, …)."""
        if orch is None:
            raise HTTPException(501, "no design repo (real agents not configured)")
        build = orch.last_good.get(req.part)
        if build is None:
            raise HTTPException(404, f"unknown part {req.part}")
        from .cad.features import pick_feature

        ref = await asyncio.to_thread(pick_feature, build, req.point, req.normal,
                                      WORKSPACE_BUILD / "_pick", orch.url)
        return FeatureRef(**ref)

    @app.get("/api/checkpoints", response_model=CheckpointList, responses=errors)
    def checkpoints() -> CheckpointList:
        if orch is None:
            raise HTTPException(501, "no design repo (real agents not configured)")
        orch.repo.ensure(REPO_DIR / "workspace_template")
        return CheckpointList(checkpoints=[CheckpointInfo(**c) for c in orch.repo.checkpoint_list()],
                              head=orch.repo.head())

    @app.post("/api/reset", response_model=CheckpointList, responses=errors)
    async def reset(req: ResetRequest) -> CheckpointList:
        """Restore a checkpoint as a new commit (history kept), rebuild, broadcast."""
        if orch is None:
            raise HTTPException(501, "no design repo (real agents not configured)")
        if runs.active_run_id is not None:
            raise HTTPException(409, f"run {runs.active_run_id} is active; cancel it first")
        if req.checkpoint not in orch.repo.checkpoints():
            raise HTTPException(404, f"unknown checkpoint {req.checkpoint}")
        await asyncio.to_thread(orch.repo.revert_to, req.checkpoint)
        await orch.build_baseline()
        orch.run_id = None
        orch.log(f"reset to {req.checkpoint}")
        orch.publish_assembly()
        return checkpoints()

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

    # live design-repo builds first (more specific prefix), then the contract fixtures
    WORKSPACE_BUILD.mkdir(parents=True, exist_ok=True)
    app.mount("/assets/ws", StaticFiles(directory=WORKSPACE_BUILD), name="ws_assets")
    app.mount("/assets", StaticFiles(directory=FIXTURE_ASSETS), name="assets")
    # backend dev pages (live.html, m1_viewer.html); the product UI is frontend/
    app.mount("/dev", StaticFiles(directory=BACKEND_DIR / "dev_ui"), name="dev")
    return app


app = create_app()
