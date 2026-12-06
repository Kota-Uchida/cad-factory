"""Real-mode orchestrator + Claude CAD workers (PLAN M3, demo scope).

Flow of one run:
1. Build the current assembly (cached) → the "last good" build of every part.
2. Plan: Claude (orchestrator model) turns the prompt into tasks {agent, part, add|edit}.
3. For new parts: create the spec note and register the part as an interface dependent.
4. Workers run in parallel (Claude Agent SDK). Each may write only parts/<part>.py (guard
   hook) and checks its work with build_and_check: build in a subprocess + gate against
   everyone else's last good parts. A part becomes "last good" only when its check passes,
   so a half-finished part never breaks another agent's checks.
5. Final gate on all last good parts → git checkpoint → assembly.updated → run.finished.
Everything the human sees is emitted on the event bus as contract events (DESIGN §7.1).
"""

from __future__ import annotations

import asyncio
import difflib
import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    HookMatcher,
    ResultMessage,
    TextBlock,
    ToolUseBlock,
    create_sdk_mcp_server,
    query,
    tool,
)

from ..cad.runner import PartBuild, build_all, build_part, load_geometry
from ..cad.verifier import GateResult, contact_pairs, verify
from ..config import Settings
from ..events import EventBus
from ..models.common import BBox
from ..models.events import (
    AgentAssets,
    AgentBuild,
    AgentCode,
    AgentDiff,
    AgentInfo,
    AgentMessage,
    AgentStatus,
    AgentThought,
    AgentTool,
    AgentUpdate,
    AssemblyUpdated,
    BriefUpdated,
    CheckpointCreated,
    CodeStatus,
    Focus,
    GateReport,
    GateScope,
    LogEvent,
    PartInfo,
    PlanItem,
    PlanItemState,
    ProposalCreated,
    ReviewNoted,
    ReviewRequired,
    ReviewResolved,
    RunFinished,
    RunMode,
    RunOutcome,
    RunStarted,
    Severity,
    ToolStatus,
)
from ..spec.store import SpecStore
from ..vcs.design_repo import DesignRepo
from .brief import BRIEF_FIELDS, brief_note_text, brief_prompt_text, review
from .guard import GuardPolicy, make_hook
from .prompts import PLANNER_SCHEMA, PLANNER_SYSTEM, worker_system

log = logging.getLogger(__name__)

PALETTE = ["#3B82F6", "#10B981", "#F59E0B", "#A855F7", "#EC4899", "#14B8A6"]
WORKER_TOOLS = ["Read", "Write", "Edit", "Glob", "Grep"]
CAD_TOOLS = ["report_progress", "list_parts", "read_spec", "search_spec", "build_and_check"]


async def _aiter(source):
    """Iterate an async iterator, or nothing for a plain list (OpenAI path already ran)."""
    if isinstance(source, list):
        for item in source:
            yield item
    else:
        async for item in source:
            yield item


def _now() -> datetime:
    return datetime.now(UTC)


def _bbox(meta: dict) -> BBox | None:
    b = meta.get("bbox")
    return BBox(min=b["min"], max=b["max"]) if b else None


@dataclass
class Task:
    agent_id: str
    part: str
    action: str
    title: str
    instructions: str
    interface: str | None
    material: str
    color: str = "#3B82F6"
    after: str | None = None  # part id that must be finished first (dependent edit)


@dataclass
class WorkerState:
    task: Task
    status: AgentStatus = AgentStatus.planning
    step: str = "Planning"
    plan: list[PlanItem] = field(default_factory=list)
    ghost_url: str | None = None
    current_url: str | None = None
    focus: Focus | None = None
    attempt: int = 1
    checks: int = 0
    passed: bool = False
    last_failed: bool = False
    # realtime view (contract v0.2): code versions, previews, geometry diffs
    code_version: int = 0
    last_code: str = ""
    prev_build: PartBuild | None = None
    build_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    diff_n: int = 0
    # human intervention while running
    inbox: list[str] = field(default_factory=list)
    unreviewed: list[str] = field(default_factory=list)  # reviewed before they reach the inbox
    versions: list[tuple[str, str]] = field(default_factory=list)  # (version_id, content)
    head_vid: str | None = None  # current version id
    base_vid: str | None = None  # parent of the first version (follow-up: previous head)
    stop_requested: bool = False
    handle: asyncio.Task | None = None
    response_id: str | None = None  # last model turn (OpenAI), to continue later


class Orchestrator:
    def __init__(self, settings: Settings, bus: EventBus, repo: DesignRepo, build_root: Path,
                 asset_prefix: str = "/assets/ws") -> None:
        self.settings = settings
        self.bus = bus
        self.repo = repo
        self.ws = repo.path
        self.store = SpecStore(self.ws / "spec")
        self.build_root = build_root
        self.asset_prefix = asset_prefix
        self.last_good: dict[str, PartBuild] = {}
        self.run_id: str | None = None
        self._gate_n = 0
        self.follow_ups: list[dict] = []
        self.references: list = []
        self.workers: dict[str, WorkerState] = {}
        # finished agents' conversations: agent_id -> {"task": Task, "response_id": str}
        self.sessions: dict[str, dict] = {}
        self.pending: list[tuple[str, str]] = []  # follow-ups queued during a run
        self.brief_session: str | None = None  # brief chat conversation (OpenAI)
        self.pending_review: dict | None = None
        self.review_lock = asyncio.Lock()  # one review (and one human decision) at a time
        self._review_n = 0
        self.baseline_good: dict[str, PartBuild] = {}
        self._proposal_n = 0
        # requests that arrive during a run: "open" = this run takes them, "closed" = next run
        self.accepting: str | None = None
        self.requests: list[tuple[str, list]] = []
        self.queued: list[tuple[str, list]] = []
        self.wake = asyncio.Event()

    # ------------------------------------------------------------------ helpers

    def url(self, path: Path) -> str | None:
        try:
            return f"{self.asset_prefix}/{path.resolve().relative_to(self.build_root.resolve())}"
        except ValueError:
            return None

    def emit(self, cls, **fields):
        fields.setdefault("run_id", self.run_id)
        return self.bus.publish(cls(seq=0, ts=_now(), **fields))

    def log(self, message: str, agent_id: str | None = None, level: str = "info") -> None:
        self.emit(LogEvent, agent_id=agent_id, level=level, message=message[:2000])

    def agent_update(self, st: WorkerState) -> None:
        t = st.task
        self.emit(AgentUpdate, agent_id=t.agent_id, part=t.part, color=t.color,
                  status=st.status, step=st.step, plan=st.plan, focus=st.focus,
                  assets=AgentAssets(ghost=st.ghost_url, current=st.current_url),
                  attempt=st.attempt, commit=None)

    def part_info(self, b: PartBuild) -> PartInfo:
        notes = self.store.load()
        owner = notes[b.part].frontmatter.get("owner", "template") if b.part in notes \
            else "template"
        return PartInfo(part=b.part, owner=owner, glb_url=self.url(b.out_dir / "solid.glb")
                        or self.url(b.glb), bbox=_bbox(b.meta),
                        volume_mm3=round(b.meta.get("volume_mm3", 0.0), 1),
                        mass_g=round(b.meta.get("mass_g", 0.0), 1))

    async def build_baseline(self) -> dict[str, PartBuild]:
        builds = await asyncio.to_thread(build_all, self.ws, self.build_root)
        self.last_good = {p: b for p, b in builds.items() if b.ok}
        for p, b in builds.items():
            if not b.ok:
                log.warning("baseline part %s does not build: %s", p, b.error)
        return builds

    def publish_assembly(self, run_id: str | None = None) -> None:
        self.emit(AssemblyUpdated, run_id=run_id, commit=self.repo.head(), assembly_url=None,
                  parts=[self.part_info(b) for _, b in sorted(self.last_good.items())])

    def template_parts(self) -> set[str]:
        notes = self.store.load()
        return {p for p in self.last_good
                if notes.get(p) is None or notes[p].frontmatter.get("owner") == "template"}

    def contacts(self) -> set[tuple[str, str]]:
        """Which agent-owned parts touch each other right now (cached per build)."""
        geoms = {p: load_geometry(b) for p, b in self.last_good.items()}
        return contact_pairs(geoms, only=set(self.last_good) - self.template_parts())

    def assembly_summary(self) -> str:
        notes = self.store.load()
        spec = self.store.build_spec()
        touches: dict[str, list[str]] = {}
        for a, b in self.contacts():
            touches.setdefault(a, []).append(b)
            touches.setdefault(b, []).append(a)
        lines = ["Parts (id, owner, material, bbox min..max in mm, touches = parts in contact):"]
        for p, b in sorted(self.last_good.items()):
            fm = notes[p].frontmatter if p in notes else {}
            bb = b.meta.get("bbox", {})
            lines.append(f"- {p}: owner={fm.get('owner', '?')} material={fm.get('material')} "
                         f"bbox={[round(v, 1) for v in bb.get('min', [])]}.."
                         f"{[round(v, 1) for v in bb.get('max', [])]}"
                         + (f" touches={sorted(touches[p])}" if p in touches else "")
                         + (f" — {notes[p].body.strip().splitlines()[0][:160]}"
                            if p in notes and notes[p].body.strip() else ""))
        lines.append("Interfaces:")
        for i, n in sorted(spec["interfaces"].items()):
            g = n.get("geometry", {})
            holes = [(h["x"], h["y"], h.get("thread")) for h in g.get("holes", [])]
            lines.append(f"- {i}: owner={n.get('owner')} plane_z={g.get('plane_z_mm')} "
                         f"holes={holes} dependents={n.get('dependents', [])}")
        lines.append("Keep-outs:")
        for k, n in sorted(spec["keepouts"].items()):
            lines.append(f"- {k}: owner={n.get('owner')} {n.get('reason', '')} "
                         f"boxes={n.get('geometry', {}).get('boxes', [])}")
        lines.append(f"Materials: {', '.join(spec['project'].get('materials', {}))}")
        return "\n".join(lines)

    def _sdk_env(self) -> dict[str, str]:
        return {"ANTHROPIC_API_KEY": self.settings.anthropic_api_key} \
            if self.settings.anthropic_api_key else {}

    # ------------------------------------------------------------------ planning

    @property
    def provider(self) -> str:
        return self.settings.llm_provider

    async def plan(self, prompt: str,
                   running: dict[str, WorkerState] | None = None) -> tuple[str, list[Task]]:
        user = (f"{brief_prompt_text(self.brief())}\n\nCurrent assembly:\n"
                f"{self.assembly_summary()}\n\nUser request:\n{prompt}")
        if running:
            user += ("\n\nThe user sent this while a run is in progress. Agents of this run (if "
                     "the request changes one of these parts, use that exact part id. A picked "
                     "feature on one of them may only say where something goes: if the user asks "
                     "for a new part, add a new task for it, and if it depends on one of these, "
                     "name that in `after`):\n")
            user += "\n".join(f"- {p}: {s.task.title} ({s.status.value})"
                              for p, s in running.items())
        if self.references_text():
            user += "\n\n" + self.references_text()
        data = None
        if self.provider == "mock":
            from .demo import mock

            return await mock.plan(self, prompt)
        if self.provider == "openai":
            from .openai_agent import plan_openai

            data = await plan_openai(self, user)
        else:
            opts = ClaudeAgentOptions(
                model=self.settings.claude_orchestrator_model, system_prompt=PLANNER_SYSTEM,
                tools=[], setting_sources=[], max_turns=4, env=self._sdk_env(),
                output_format={"type": "json_schema", "schema": PLANNER_SCHEMA},
            )
            async for m in query(prompt=user, options=opts):
                if isinstance(m, ResultMessage):
                    data = m.structured_output
                    if data is None and m.result:
                        text = m.result.strip().removeprefix("```json").removesuffix("```")
                        data = json.loads(text)
        if not data:
            raise RuntimeError("planner returned no plan")
        existing = set(self.last_good)
        tasks = []
        for i, t in enumerate(data["tasks"][: self.settings.max_parallel_agents]):
            part = t["part"].strip().lower().replace("-", "_").replace("__", "_")
            action = "edit" if part in existing else "add"
            tasks.append(Task(agent_id=t["agent_id"].strip().lower().replace(" ", "_"),
                              part=part, action=action, title=t["title"],
                              instructions=t["instructions"], interface=t.get("interface"),
                              material=t.get("material") or "pla_white",
                              color=PALETTE[i % len(PALETTE)],
                              after=(t.get("after") or "").strip().lower() or None))
        parts = {t.part for t in tasks} | set(running or {})
        for t in tasks:  # `after` must name another task of this run
            if t.after not in parts or t.after == t.part:
                t.after = None
        self.follow_ups = [f for f in data.get("follow_ups", []) if f.get("part") not in parts]
        return data.get("summary", ""), tasks

    def prepare_spec(self, task: Task) -> None:
        notes = self.store.load()
        if task.part not in notes:
            iface = task.interface if task.interface in notes else None
            depends = [notes[iface].frontmatter.get("owner")] if iface else []
            self.store.create("part", task.part, {
                "owner": task.agent_id, "status": "in_progress", "material": task.material,
                "depends_on": [d for d in depends if d],
                "interfaces": [iface] if iface else [],
            }, f"{task.title}. {task.instructions}")
            if iface:
                deps = list(notes[iface].frontmatter.get("dependents") or [])
                if task.part not in deps:
                    self.store.write(iface, {"dependents": [*deps, task.part]})
        elif task.material and notes[task.part].frontmatter.get("material") != task.material \
                and task.action == "add":
            self.store.write(task.part, {"material": task.material})

    # ------------------------------------------------------------------ worker

    def _cad_server(self, st: WorkerState):
        t = st.task

        @tool("report_progress", "Tell the human what you are doing now and your plan. "
              "plan items: {text, state: pending|active|done}.",
              {"type": "object", "properties": {
                  "step": {"type": "string"},
                  "plan": {"type": "array", "items": {"type": "object", "properties": {
                      "text": {"type": "string"},
                      "state": {"type": "string", "enum": ["pending", "active", "done"]}},
                      "required": ["text", "state"]}}},
               "required": ["step"]})
        async def report_progress(args):
            return {"content": [{"type": "text", "text": self.report_progress(st, args)}]}

        @tool("list_parts", "All parts with owner, bbox, material; interfaces; keep-outs.", {})
        async def list_parts(args):
            return {"content": [{"type": "text", "text": self.assembly_summary()}]}

        @tool("read_spec", "Read one spec note (frontmatter + body) by id.",
              {"note_id": str})
        async def read_spec(args):
            try:
                text = self.store.get(args["note_id"]).text()
            except KeyError as e:
                text = str(e)
            return {"content": [{"type": "text", "text": text}]}

        @tool("search_spec", "Keyword search over spec notes.", {"query": str})
        async def search_spec(args):
            hits = self.store.search(args["query"])
            text = "\n".join(f"{i}: {s}" for i, _, s in hits) or "no matches"
            return {"content": [{"type": "text", "text": text}]}

        @tool("build_and_check", f"Build parts/{t.part}.py and run the verification gate "
              "against all other parts. Call after every edit.", {})
        async def build_and_check(args):
            return {"content": [{"type": "text", "text": await self.check(st)}]}

        return create_sdk_mcp_server("cad", tools=[report_progress, list_parts, read_spec,
                                                   search_spec, build_and_check])

    # ------------------------------------------------------------------ realtime view

    def emit_tool(self, st: WorkerState, call_id: str, tool_name: str, status: str,
                  summary: str, duration_ms: float | None = None) -> None:
        self.emit(AgentTool, agent_id=st.task.agent_id, part=st.task.part, call_id=call_id,
                  tool=tool_name, status=ToolStatus(status), summary=summary[:200],
                  version_id=st.head_vid,
                  duration_ms=None if duration_ms is None else round(duration_ms, 1))

    def emit_thought(self, st: WorkerState, thought_id: str, kind: str, text: str,
                     done: bool) -> None:
        self.emit(AgentThought, agent_id=st.task.agent_id, part=st.task.part,
                  thought_id=thought_id, kind=kind, text=text[-4000:], done=done)

    def emit_code_typing(self, st: WorkerState, partial: str) -> None:
        self.emit(AgentCode, agent_id=st.task.agent_id, part=st.task.part,
                  path=f"parts/{st.task.part}.py", status=CodeStatus.typing,
                  version=st.code_version + 1, content=partial, diff=None)

    _UNSET = object()

    def on_saved(self, st: WorkerState, parent=_UNSET) -> None:
        """The agent saved its script: emit code + diff, start a preview build.
        ``parent`` overrides the version this one derives from (undo forks)."""
        t = st.task
        path = self.ws / "parts" / f"{t.part}.py"
        new = path.read_text(encoding="utf-8") if path.exists() else ""
        if not st.code_version and not st.last_code:
            prev = self.repo.file_at("HEAD", f"parts/{t.part}.py")
            st.last_code = prev or ""
        diff = "".join(difflib.unified_diff(
            st.last_code.splitlines(keepends=True), new.splitlines(keepends=True),
            fromfile=f"v{st.code_version}", tofile=f"v{st.code_version + 1}", n=2))
        st.code_version += 1
        st.last_code = new
        vid = f"{t.agent_id}@{self.run_id}:v{st.code_version}"
        parent_id = (st.head_vid or st.base_vid) if parent is self._UNSET else parent
        st.head_vid = vid
        st.versions.append((vid, new))
        self.emit(AgentCode, agent_id=t.agent_id, part=t.part, path=f"parts/{t.part}.py",
                  status=CodeStatus.saved, version=st.code_version, content=new,
                  diff=diff or None, version_id=vid, parent_id=parent_id)
        asyncio.get_running_loop().create_task(self.preview(st, st.code_version, vid))

    def emit_build(self, st: WorkerState, vid: str | None, kind: str, b: PartBuild) -> None:
        self.emit(AgentBuild, agent_id=st.task.agent_id, part=st.task.part, version_id=vid,
                  kind=kind, ok=b.ok,
                  message="built" if b.ok else f"{b.error.get('kind')}: {b.error.get('message')}"[:300],
                  build_s=b.meta.get("build_s") if b.ok else None,
                  glb_url=self.url(b.out_dir / "solid.glb") if b.ok else None,
                  ghost_url=self.url(b.out_dir / "ghost.glb")
                  if b.ok and (b.out_dir / "ghost.glb").exists() else None)

    async def preview(self, st: WorkerState, version: int, vid: str | None = None) -> None:
        """Quick build after a save (no gate): the 3D view follows every edit."""
        t = st.task
        async with st.build_lock:
            if version != st.code_version:  # a newer save is queued; skip this one
                return
            b = await asyncio.to_thread(build_part, self.ws, t.part, self.build_root)
        if st.stop_requested:
            return
        self.emit_build(st, vid, "preview", b)
        if not b.ok:
            self.log(f"preview v{version}: {b.error.get('message', '')[:160]}", t.agent_id,
                     "warning")
            return
        st.current_url = self.url(b.out_dir / "solid.glb")
        if (b.out_dir / "ghost.glb").exists():
            st.ghost_url = self.url(b.out_dir / "ghost.glb")
        st.focus = Focus(bbox=_bbox(b.meta), label=f"[{t.agent_id}] v{version}")
        if st.status in (AgentStatus.planning, AgentStatus.ghosting):
            st.status = AgentStatus.modelling
        self.agent_update(st)
        await self.emit_diff(st, b, vid)

    async def emit_diff(self, st: WorkerState, b: PartBuild, vid: str | None = None) -> None:
        """Added (green) / removed (red) material between the previous and this build."""
        t = st.task
        prev = st.prev_build or (self.last_good.get(t.part) if t.action == "edit" else None)
        st.prev_build = b
        if prev is None or prev.cache_key == b.cache_key:
            return
        st.diff_n += 1
        out = self.build_root / "_diff" / (self.run_id or "x") / f"{t.agent_id}_{st.diff_n}"

        def compute():
            from build123d import import_brep

            from ..cad.gltf import export_glb

            old = import_brep(str(prev.out_dir / "solid.brep"))
            new = import_brep(str(b.out_dir / "solid.brep"))
            from build123d import Compound

            def one(shape):  # a boolean can return several disjoint pieces (a ShapeList)
                if shape is None or hasattr(shape, "volume"):
                    return shape
                pieces = list(shape)
                return Compound(pieces) if pieces else None

            added, removed = one(new - old), one(old - new)
            res = {}
            for name, shape in (("added", added), ("removed", removed)):
                vol = shape.volume if shape is not None else 0.0
                if vol > 0.5:
                    path = export_glb({f"{t.part}__{name}": shape}, out / f"{name}.glb")
                    res[name] = (self.url(path), vol)
                else:
                    res[name] = (None, 0.0)
            return res

        try:
            res = await asyncio.to_thread(compute)
        except Exception as e:  # noqa: BLE001 — a failed boolean must not stop the agent
            self.log(f"diff skipped: {e}", t.agent_id, "debug")
            return
        if res["added"][0] or res["removed"][0]:
            self.emit(AgentDiff, agent_id=t.agent_id, part=t.part, added_url=res["added"][0],
                      removed_url=res["removed"][0], added_mm3=round(res["added"][1], 1),
                      removed_mm3=round(res["removed"][1], 1), bbox=_bbox(b.meta),
                      version_id=vid)

    # ------------------------------------------------------------------ intervention

    ACTIVE = (AgentStatus.planning, AgentStatus.ghosting, AgentStatus.modelling,
              AgentStatus.building, AgentStatus.verifying, AgentStatus.repairing)

    def take_inbox(self, st: WorkerState) -> list[dict]:
        """Human messages queued for this agent, as Responses API user inputs."""
        msgs, st.inbox = st.inbox, []
        return [{"role": "user", "content": "Message from the human supervisor (it overrides "
                 "earlier instructions where they conflict). First revise your plan with "
                 "report_progress so that this comes next, do it, run build_and_check, then "
                 "finish what is left of your task: " + m} for m in msgs]

    def _active_worker(self, agent_id: str) -> WorkerState:
        st = self.workers.get(agent_id)
        if st is None:
            raise KeyError(agent_id)
        if st.status not in self.ACTIVE:
            raise RuntimeError(f"{agent_id} is not working any more ({st.status.value})")
        return st

    def human_message(self, agent_id: str, text: str, review: bool = False) -> str:
        """Hand a message to a working agent; ``review`` = not yet checked against the brief."""
        st = self._active_worker(agent_id)
        if self.provider not in ("openai", "mock"):
            raise NotImplementedError("messages to running agents need LLM_PROVIDER=openai")
        if review:
            st.unreviewed.append(text)
            st.step = f"Checking your message against the brief: {text[:60]}"
            self.agent_update(st)
            return "reviewed against the brief, then delivered at the agent's next step"
        st.inbox.append(text)
        self.emit(AgentMessage, agent_id=agent_id, part=st.task.part, action="message", text=text,
                  version_id=st.head_vid)
        st.step = f"Got your message: {text[:80]}"
        self.agent_update(st)
        return "delivered at the agent's next step"

    async def review_messages(self, st: WorkerState) -> None:
        """Called at an agent's breakpoint, before it reads its inbox."""
        while st.unreviewed:
            text = st.unreviewed.pop(0)
            reviewed = await self.review_gate(text)
            if reviewed is None:
                self.log(f"Not delivered: stopped at the design review: {text}",
                         st.task.agent_id, "warning")
            else:
                self.human_message(st.task.agent_id, reviewed)

    def human_undo(self, agent_id: str, note: str = "") -> str:
        st = self._active_worker(agent_id)
        t = st.task
        path = self.ws / "parts" / f"{t.part}.py"
        if len(st.versions) >= 2:
            undone_vid, _ = st.versions.pop()
            parent_vid, restore = st.versions.pop()
            label = parent_vid.rsplit(":", 1)[-1]
        else:
            head = self.repo.file_at("HEAD", f"parts/{t.part}.py")
            if head is None or not st.versions:
                raise RuntimeError("nothing to undo: this is the agent's first version of a new "
                                   "part. Send it a message, or Stop it to discard the part.")
            undone_vid, _ = st.versions.pop()
            parent_vid, restore, label = st.base_vid, head, "the version before this run"
        path.write_text(restore, encoding="utf-8")
        undone = undone_vid.rsplit(":", 1)[-1]
        self.emit(AgentMessage, agent_id=agent_id, part=t.part, action="undo",
                  text=note or f"undo {undone}", version_id=undone_vid)
        self.on_saved(st, parent=parent_vid)  # forks from the restored version
        # the restored version must pass the gate again before it can be merged
        st.passed = False
        if t.part in self.baseline_good:
            self.last_good[t.part] = self.baseline_good[t.part]
        else:
            self.last_good.pop(t.part, None)
        msg = (f"I reverted your edit {undone} and restored {label}. "
               + (f"Reason: {note}. " if note else "")
               + "Do not re-introduce that change. Re-read the file, then continue and run "
                 "build_and_check.")
        st.inbox.append(msg)

        return f"restored {label}"

    def human_stop(self, agent_id: str) -> str:
        st = self._active_worker(agent_id)
        st.stop_requested = True
        if st.handle is not None:
            st.handle.cancel()
        self.emit(AgentMessage, agent_id=agent_id, part=st.task.part, action="stop",
                  text="stopped by the human", version_id=st.head_vid)
        return "stopping; its changes are discarded, other agents continue"

    def report_progress(self, st: WorkerState, args: dict) -> str:
        st.step = str(args.get("step", ""))[:200]
        if args.get("plan"):
            st.plan = [PlanItem(text=str(p["text"])[:120], state=PlanItemState(p["state"]))
                       for p in args["plan"] if p.get("state") in PlanItemState.__members__]
        if st.status == AgentStatus.planning and st.checks:
            st.status = AgentStatus.modelling
        self.agent_update(st)
        return "ok"

    async def check(self, st: WorkerState) -> str:
        t = st.task
        st.checks += 1
        if st.checks > 1 and st.last_failed:
            st.attempt += 1
        st.status = AgentStatus.ghosting if st.checks == 1 else AgentStatus.building
        st.step = st.step if st.checks > 1 else "Building first version (ghost + body)"
        self.agent_update(st)
        vid = st.head_vid
        async with st.build_lock:  # a running preview of the same file finishes first
            b = await asyncio.to_thread(build_part, self.ws, t.part, self.build_root)
        self.emit_build(st, vid, "check", b)
        if b.ok:
            await self.emit_diff(st, b, vid)
        if not b.ok:
            st.status, st.last_failed = AgentStatus.repairing, True
            st.step = f"Fixing build error: {b.error.get('message', '')[:120]}"
            self.agent_update(st)
            self.log(f"build failed: {b.error.get('message')}", t.agent_id, "warning")
            return (f"BUILD FAILED ({b.error.get('kind')}): {b.error.get('message')}\n"
                    f"{b.error.get('traceback', '')[-3000:]}")

        st.ghost_url = self.url(b.out_dir / "ghost.glb") if (b.out_dir / "ghost.glb").exists() \
            else st.ghost_url
        st.current_url = self.url(b.out_dir / "solid.glb")
        st.focus = Focus(bbox=_bbox(b.meta), label=f"[{t.agent_id}] {st.step[:40]}")
        st.status = AgentStatus.verifying
        self.agent_update(st)

        self._gate_n += 1
        gate_dir = self.build_root / "_gate" / (self.run_id or "x") / f"{t.agent_id}_{self._gate_n}"
        builds = {**self.last_good, t.part: b}
        result: GateResult = await asyncio.to_thread(
            verify, builds, self.store.build_spec(), gate_dir, self.url)
        mine = [c for c in result.conflicts if t.part in (c.part_a, c.part_b)]
        errors = [c for c in mine if c.severity is Severity.error]
        self.emit(GateReport, agent_id=t.agent_id, version_id=vid,
                  report_id=f"g{self._gate_n}", scope=GateScope.integration,
                  passed=not errors, engine=result.engine, parts=sorted(builds),
                  conflicts=mine, duration_ms=result.duration_ms)

        meta = (f"bbox {b.meta['bbox']['min']}..{b.meta['bbox']['max']}, "
                f"volume {b.meta['volume_mm3']:.0f} mm³, build {b.meta.get('build_s')} s")
        if errors:
            st.status, st.last_failed = AgentStatus.repairing, True
            c0 = errors[0]
            st.step = f"Resolving {c0.type.value} with {c0.part_b or c0.part_a}"
            if c0.bbox:
                st.focus = Focus(bbox=c0.bbox, label=f"[{t.agent_id}] {c0.type.value}")
            self.agent_update(st)
            lines = [f"GATE FAILED for {t.part} ({meta}). Fix these on your side:"]
            for c in errors:
                lines.append(f"- {c.type.value}: {c.message}; centroid={c.centroid}; "
                             f"bbox={c.bbox.min if c.bbox else None}.."
                             f"{c.bbox.max if c.bbox else None}; "
                             f"suggested yielder={c.suggested_yielder}")
            return "\n".join(lines)

        self.last_good[t.part] = b
        st.passed, st.last_failed = True, False
        warnings = [c for c in mine if c.severity is Severity.warning]
        self.agent_update(st)
        text = f"PASSED: {t.part} builds and the gate passes ({meta})."
        if warnings:
            text += " Warnings: " + "; ".join(c.message for c in warnings)
        return text

    def task_prompt(self, t: Task, others: list[Task]) -> str:
        cur = (self.ws / "parts" / f"{t.part}.py")
        lines = [f"Task ({t.action}): {t.title}", "", t.instructions, "",
                 (f"Your part id: {t.part}. Your file: parts/{t.part}.py. "
                 f"Material: {t.material}. Interface: {t.interface or 'none'}.")]
        if t.action == "edit" and cur.exists():
            lines += ["", ("This part exists. Modify it as requested and keep everything else "
                      "as it is. Current script:"), "```python", cur.read_text(), "```"]
        if self.brief():
            lines += ["", brief_prompt_text(self.brief()), ("Follow these principles in every "
                      "design decision; if the task seems to contradict one, say so in your "
                      "final message.")]
        if self.references_text(t.part):
            lines += ["", self.references_text(t.part), ("Find the code that creates each picked "
                      "feature (match position and size) and change exactly that.")]
        if t.after and t.after in self.last_good:
            bb = self.last_good[t.after].meta.get("bbox", {})
            lines += ["", (f"{t.after} was just changed by another agent and is finished. Its "
                      f"NEW bbox is {[round(v, 1) for v in bb.get('min', [])]}.."
                      f"{[round(v, 1) for v in bb.get('max', [])]} mm. Read parts/{t.after}.py "
                      "and make your part fit it again (footprint, contact height, holes).")]
        if others:
            lines += ["", ("Other agents working in parallel right now (coordinate; do not "
                      "overlap their regions):")]
            lines += [f"- {o.agent_id}: {o.part} — {o.title}" for o in others]
        return "\n".join(lines)

    async def run_worker(self, st: WorkerState, others: list[Task],
                         follow_up: str | None = None) -> None:
        t = st.task
        policy = GuardPolicy(self.ws, t.agent_id, t.part)
        opts = ClaudeAgentOptions(
            model=self.settings.claude_worker_model, cwd=str(self.ws),
            system_prompt=worker_system(t.part),
            mcp_servers={"cad": self._cad_server(st)},
            tools=WORKER_TOOLS,
            allowed_tools=[*WORKER_TOOLS, *(f"mcp__cad__{n}" for n in CAD_TOOLS)],
            hooks={"PreToolUse": [HookMatcher(matcher="Write|Edit|MultiEdit|NotebookEdit",
                                              hooks=[make_hook(policy, lambda r: self.log(
                                                  f"guard: {r}", t.agent_id, "warning"))])]},
            setting_sources=[], permission_mode="acceptEdits", max_turns=40,
            env=self._sdk_env(),
        )
        self.agent_update(st)
        try:
            if self.provider == "mock":
                from .demo.mock import run_mock_worker

                await run_mock_worker(self, st)
                messages = []
            elif self.provider == "openai":
                from .openai_agent import run_openai_worker

                await run_openai_worker(self, st, follow_up or self.task_prompt(t, others),
                                        resume_id=st.response_id if follow_up else None)
                messages = []
            else:
                messages = query(prompt=self.task_prompt(t, others), options=opts)
            async for m in _aiter(messages):
                if isinstance(m, AssistantMessage):
                    for blk in m.content:
                        if isinstance(blk, ToolUseBlock):
                            name = blk.name.removeprefix("mcp__cad__")
                            if name in ("Write", "Edit"):
                                st.status = AgentStatus.modelling if st.checks else st.status
                                self.agent_update(st)
                            self.log(f"→ {name} {json.dumps(blk.input)[:160]}", t.agent_id,
                                     "debug")
                        elif isinstance(blk, TextBlock) and blk.text.strip():
                            self.log(blk.text.strip(), t.agent_id)
                elif isinstance(m, ResultMessage):
                    self.log(f"finished: {m.subtype}, {m.num_turns} turns, "
                             f"${(m.total_cost_usd or 0):.3f}", t.agent_id)
        except Exception as e:  # noqa: BLE001 — one failing worker must not kill the run
            self.log(f"worker crashed: {type(e).__name__}: {e}", t.agent_id, "error")
        if st.response_id:
            self.sessions[t.agent_id] = {"task": t, "response_id": st.response_id,
                                         "head_vid": st.head_vid if st.passed else st.base_vid}
        f = f"parts/{t.part}.py"
        unchanged = (self.ws / f).exists() and \
            self.repo.file_at("HEAD", f) == (self.ws / f).read_text(encoding="utf-8")
        if st.passed and unchanged:
            st.passed = False
            st.status, st.step = AgentStatus.failed, "No change made (nothing to merge)"
            self.log(f"{t.part}: the agent did not change parts/{t.part}.py", t.agent_id,
                     "warning")
        else:
            st.status = AgentStatus.merged if st.passed else AgentStatus.failed
            st.step = "Done — ready to merge" if st.passed else "Gave up without passing the gate"
        for p in st.plan:
            if st.passed:
                p.state = PlanItemState.done
        self.agent_update(st)

    # ------------------------------------------------------------------ follow-up runs

    # ------------------------------------------------------------------ brief + review

    def brief(self) -> dict | None:
        notes = self.store.load()
        if "brief" not in notes:
            return None
        fm = notes["brief"].frontmatter
        return {k: fm.get(k) for k in BRIEF_FIELDS}

    def brief_rev(self) -> int:
        notes = self.store.load()
        return notes["brief"].rev if "brief" in notes else 0

    def write_brief(self, brief: dict, changes: list[str]) -> int:
        rev = self.brief_rev() + 1
        (self.ws / "spec" / "brief.md").write_text(brief_note_text(brief, rev), encoding="utf-8")
        self.repo.commit(f"brief rev {rev}: {brief.get('product', '')}"
                         + ("\n\n" + "\n".join(f"- {c}" for c in changes) if changes else ""),
                         author="human", paths=["spec/brief.md"])
        self.emit(BriefUpdated, run_id=None, rev=rev, product=brief.get("product", ""),
                  changes=changes)
        self.log(f"product brief rev {rev} confirmed" + (f": {'; '.join(changes)}" if changes
                                                          else ""))
        return rev

    async def review_gate(self, request: str) -> str | None:
        async with self.review_lock:
            return await self._review_gate(request)

    async def _review_gate(self, request: str) -> str | None:
        """Judge the request against the brief. Returns the request to execute, or None."""
        if self.provider == "mock":
            from .demo import mock

            self.log("Design review: checking the request against the product brief…")
            res = await mock.review(self, request)
        elif self.provider != "openai" or not self.brief():
            return request
        else:
            self.log("Design review: checking the request against the product brief…")
            res = await review(self, request, self.references_text())
        severity = {p["id"]: p.get("severity", "guideline")
                    for p in (self.brief() or {}).get("principles") or []}
        critical = [c for c in res["conflicts"] if severity.get(c["principle_id"]) == "critical"]
        if res["verdict"] == "conflict" and not critical:
            res["verdict"] = "note"  # only critical principles may stop the user's request
        if res["verdict"] == "aligned":
            self.log(f"Design review: aligned — {res['summary']}")
            return request
        if res["verdict"] == "note":
            self.emit(ReviewNoted, request=request, summary=res["summary"],
                      conflicts=res["conflicts"])
            self.log(f"Design review note (proceeding): {res['summary']}")
            return request
        res["conflicts"] = critical
        self._review_n += 1
        rid = f"rv{self._review_n}"
        loop = asyncio.get_running_loop()
        self.pending_review = {"id": rid, "res": res, "request": request,
                               "future": loop.create_future()}
        self.emit(ReviewRequired, review_id=rid, request=request, verdict=res["verdict"],
                  summary=res["summary"], conflicts=res["conflicts"],
                  alternatives=res["alternatives"])
        self.log(f"Design review: {res['verdict']} — waiting for your decision", level="warning")
        try:
            decision, alt = await self.pending_review["future"]
        except asyncio.CancelledError:  # e.g. the agent was stopped: withdraw the question
            self.emit(ReviewResolved, review_id=rid, decision="cancel", prompt="")
            raise
        finally:
            self.pending_review = None
        if decision == "alternative":
            chosen = res["alternatives"][alt]["prompt"]
        elif decision == "proceed":
            names = ", ".join(c["principle_id"] for c in res["conflicts"]) or "the brief"
            chosen = (f"{request}\n\n(The user reviewed the conflict with {names} and decided "
                      "to proceed anyway. Do exactly what was asked.)")
        else:
            chosen = ""
        self.emit(ReviewResolved, review_id=rid, decision=decision, prompt=chosen)
        return chosen or None

    def resolve_review(self, decision: str, alternative: int | None) -> str:
        pr = self.pending_review
        if pr is None:
            raise RuntimeError("no design review is waiting")
        if decision == "alternative":
            alts = pr["res"]["alternatives"]
            if alternative is None or not 0 <= alternative < len(alts):
                raise ValueError(f"alternative must be 0..{len(alts) - 1}")
        pr["future"].set_result((decision, alternative))
        return decision

    def session_list(self) -> list[dict]:
        return [{"agent_id": a, "part": s["task"].part, "color": s["task"].color,
                 "last_task": s["task"].title} for a, s in self.sessions.items()]

    async def continue_run(self, run_id: str, agent_id: str, text: str) -> None:
        """Continue a finished agent's own conversation with a new instruction."""
        self.run_id = run_id
        self.accepting = "closed"
        try:
            await self._continue(agent_id, text)
        except asyncio.CancelledError:
            self.queued.clear()
            self.emit(RunFinished, outcome=RunOutcome.cancelled, summary="Cancelled by the user.")
            raise
        except Exception as e:
            log.exception("follow-up failed")
            self.emit(RunFinished, outcome=RunOutcome.failed, summary=f"{type(e).__name__}: {e}")
        finally:
            self.accepting = None

    async def _continue(self, agent_id: str, text: str) -> None:
        if not self.last_good:
            await self.build_baseline()
        reviewed = await self.review_gate(text)
        if reviewed is None:
            self.emit(RunFinished, outcome=RunOutcome.cancelled,
                      summary="Not modelled: stopped at the design review.")
            return
        text = reviewed
        sess = self.sessions[agent_id]
        prev: Task = sess["task"]
        task = Task(agent_id=prev.agent_id, part=prev.part,
                    action="edit" if prev.part in self.last_good else "add",
                    title=text[:80], instructions=text, interface=prev.interface,
                    material=prev.material, color=prev.color)
        st = WorkerState(task)
        st.response_id = sess["response_id"]
        st.base_vid = sess.get("head_vid")
        self.references = []
        prompt = f"{agent_id}: {text}"
        self.emit(RunStarted, prompt=prompt, mode=RunMode.real, base_commit=self.repo.head(),
                  agents=[AgentInfo(agent_id=agent_id, part=task.part, color=task.color,
                                    task=f"continue: {text[:80]}")])
        contacts_before = self.contacts()
        self.baseline_good = dict(self.last_good)
        self.workers = {agent_id: st}
        follow = (f"Follow-up from the human supervisor after your previous work finished: {text}"
                  f"\nOther agents may have changed the design since. Re-read parts/{task.part}.py"
                  " (and list_parts if needed) before editing, then make the change and run "
                  "build_and_check.")
        st.handle = asyncio.current_task()
        try:
            await self.run_worker(st, [], follow_up=follow)
        except asyncio.CancelledError:
            if not st.stop_requested:
                raise
            st.passed = False
            st.status, st.step = AgentStatus.cancelled, "Stopped by you — changes discarded"
            self.agent_update(st)
        await self._finalize([st], contacts_before, prompt)

    # ------------------------------------------------------------------ end of a run

    async def _finalize(self, states: list[WorkerState], contacts_before, prompt: str) -> None:
        # roll back files of agents that did not pass, so the workspace = last good
        for s in states:
            if not s.passed:
                f = f"parts/{s.task.part}.py"
                if self.repo.file_at("HEAD", f) is not None:
                    self.repo.git("checkout", "HEAD", "--", f)
                else:
                    (self.ws / f).unlink(missing_ok=True)

        self._gate_n += 1
        final = await asyncio.to_thread(
            verify, dict(self.last_good), self.store.build_spec(),
            self.build_root / "_gate" / (self.run_id or "x") / "final", self.url)
        self.emit(GateReport, report_id=f"g{self._gate_n}", scope=GateScope.final,
                  passed=final.passed, engine=final.engine, parts=sorted(self.last_good),
                  conflicts=final.conflicts, duration_ms=final.duration_ms)

        done = [s.task for s in states if s.passed]
        for t in done:
            self.store.write(t.part, {"status": "done"})
        msg = f"{prompt}\n\n" + "\n".join(f"{t.agent_id}: {t.action} {t.part} — {t.title}"
                                          for t in done)
        if done and self.repo.commit(msg, author="agents"):
            tag, commit = self.repo.checkpoint(", ".join(t.title for t in done)[:120])
            self.publish_assembly(self.run_id)
            self.emit(CheckpointCreated, checkpoint_id=tag, commit=commit,
                      merged=[{"agent_id": s.task.agent_id, "part": s.task.part,
                               "version_id": s.head_vid} for s in states if s.passed],
                      summary=", ".join(t.title for t in done), thumbnail_url=None)
        if done:
            await asyncio.to_thread(self.propose_follow_ups, contacts_before, final,
                                    {t.part for t in done}, {s.task.part for s in states})
        failed = [s.task for s in states if not s.passed]
        outcome = RunOutcome.succeeded if done and not failed and final.passed else \
            RunOutcome.failed if not done else RunOutcome.succeeded
        self.emit(RunFinished, outcome=outcome, summary=(
            f"{len(done)}/{len(states)} parts merged"
            + (f"; failed: {', '.join(t.part for t in failed)}" if failed else "")
            + ("" if final.passed else f"; final gate: {len(final.errors)} error(s)")))

    # ------------------------------------------------------------------ follow-ups

    def propose_follow_ups(self, contacts_before: set[tuple[str, str]], final: GateResult,
                           edited: set[str], in_run: set[str]) -> None:
        """Suggest updates for parts that depended on what changed (DESIGN §5.3)."""
        template = self.template_parts()
        contacts_after = self.contacts()
        proposals: dict[str, dict] = {}

        def bbox_text(part: str) -> str:
            bb = self.last_good[part].meta.get("bbox", {})
            lo, hi = bb.get("min", [0, 0, 0]), bb.get("max", [0, 0, 0])
            size = " × ".join(f"{hi[i] - lo[i]:.0f}" for i in range(3))
            return f"{size} mm, bbox {[round(v, 1) for v in lo]}..{[round(v, 1) for v in hi]}"

        for a, b in sorted(contacts_before):
            for x, n in ((a, b), (b, a)):
                if x not in edited or n in in_run or n in template or n not in self.last_good:
                    continue
                if (min(x, n), max(x, n)) in contacts_after:
                    continue
                proposals[n] = {
                    "title": f"Update {n} to fit the new {x}",
                    "reason": (f"{n} was in contact with {x} before this change and no longer "
                               "touches it (it may be floating or the wrong size)."),
                    "parts": [n, x],
                    "prompt": (f"Update {n} so it fits the changed {x} again: {x} is now "
                               f"{bbox_text(x)}. Match the footprint, the contact height and "
                               "any holes."),
                    "source": "geometry"}
        for c in final.conflicts:
            pair = {c.part_a, c.part_b or ""}
            if pair & edited and c.severity.value == "error":
                n = next((p for p in pair if p and p not in edited and p not in template), None)
                if n and n not in proposals:
                    x = next(iter(pair & edited))
                    proposals[n] = {"title": f"Resolve {c.type.value} between {n} and {x}",
                                    "reason": c.message, "parts": [n, x],
                                    "prompt": (f"Change {n} to resolve the {c.type.value} with "
                                               f"{x}: {c.message}"), "source": "geometry"}
        for f in self.follow_ups:
            n = f["part"]
            if n in self.last_good and n not in proposals and n not in template:
                proposals[n] = {"title": f"Maybe update {n}", "reason": f["reason"],
                                "parts": [n], "prompt": f["prompt"], "source": "planner"}
        for pr in proposals.values():
            self._proposal_n += 1
            self.emit(ProposalCreated, proposal_id=f"p{self._proposal_n}", **pr)
            self.log(f"suggestion: {pr['title']} — {pr['reason']}")

    # ------------------------------------------------------------------ run

    def references_text(self, part: str | None = None) -> str:
        refs = [r for r in self.references if part is None or r.part == part]
        if not refs:
            return ""
        lines = [("Features the user picked on the model (cited in the request as [id ...]); "
                 "use this exact geometry (mm, assembly coordinates):")]
        for r in refs:
            lines.append(f"- [{r.ref_id}] {r.title}: {r.label}; center={r.center} axis={r.axis} "
                         f"dims={r.dims} bbox={r.bbox.min}..{r.bbox.max}")
        return "\n".join(lines)

    async def run(self, run_id: str, prompt: str, references: list | None = None) -> None:
        self.run_id = run_id
        self.references = list(references or [])
        self.accepting, self.requests = "open", []
        try:
            await self._run(prompt)
        except asyncio.CancelledError:
            self.requests.clear()
            self.queued.clear()
            self.emit(RunFinished, outcome=RunOutcome.cancelled, summary="Cancelled by the user.")
            raise
        except Exception as e:
            log.exception("run failed")
            self.emit(RunFinished, outcome=RunOutcome.failed, summary=f"{type(e).__name__}: {e}")
        finally:
            self.queued += self.requests
            self.accepting, self.requests = None, []

    # ------------------------------------------------------------------ requests during a run

    def submit(self, run_id: str, prompt: str, references: list) -> bool:
        """Take a request made while run ``run_id`` is active; False if it cannot be taken."""
        if self.accepting is None or self.run_id != run_id \
                or self.provider not in ("openai", "mock"):
            return False
        if self.accepting == "open":
            self.requests.append((prompt, list(references)))
            self.wake.set()
            self.log(f"Received during the run: {prompt}")
        else:
            self.queued.append((prompt, list(references)))
            self.log(f"Queued for the next run: {prompt}")
        return True

    async def _take_request(self, prompt: str, references: list,
                            by_part: dict[str, WorkerState], deliver, add) -> None:
        try:
            self.references += references
            text = await self.review_gate(prompt)
            if text is None:
                self.log(f"Not modelled: stopped at the design review: {prompt}")
                return
            # the planner always decides: a picked feature may only say where a new part goes
            picked = sorted({r.part for r in references} & set(by_part))
            geometry = self.references_text()
            planner_follow_ups = list(self.follow_ups)
            summary, tasks = await self.plan(text, running=by_part)
            self.follow_ups = planner_follow_ups + self.follow_ups
            new, told = [], []
            for t in tasks:
                if t.part in by_part:
                    told.append(t.part)
                else:
                    t.instructions += f"\n\nThe user's request: {text}\n{geometry}"
                    new.append(t)
            if not tasks:
                told = picked
            if not told and not new:
                self.log(f"Nothing to do for: {prompt} ({summary})", level="warning")
                return
            for part in dict.fromkeys(told):
                deliver(by_part[part], text)
            add(new)
        except Exception as e:  # a bad request must not kill the run
            log.exception("request during run failed")
            self.log(f"could not apply '{prompt}': {type(e).__name__}: {e}", level="error")

    async def _execute(self, states: list[WorkerState]) -> None:
        """Run the workers, and any the user's later requests add or wake, until all are done."""
        by_part = {s.task.part: s for s in states}
        done_evt = {p: asyncio.Event() for p in by_part}
        running: set[asyncio.Task] = set()
        slots = asyncio.Semaphore(max(1, self.settings.max_parallel_agents))

        async def scheduled(s: WorkerState, follow_up: str | None, previous) -> None:
            s.handle = asyncio.current_task()
            try:
                if s.task.after:
                    s.step = f"Waiting for {s.task.after} to finish first"
                    self.agent_update(s)
                    await done_evt[s.task.after].wait()
                    if not by_part[s.task.after].passed:
                        s.status, s.step = AgentStatus.failed, f"Skipped: {s.task.after} failed"
                        self.agent_update(s)
                        return
                async with slots:
                    await self.run_worker(
                        s, [o.task for o in states if o is not s], follow_up=follow_up)
            except asyncio.CancelledError:
                if not s.stop_requested:
                    raise  # the whole run was cancelled
                s.passed = False
                if s.task.part in self.baseline_good:
                    self.last_good[s.task.part] = self.baseline_good[s.task.part]
                else:
                    self.last_good.pop(s.task.part, None)
                s.status, s.step = AgentStatus.cancelled, "Stopped by you — changes discarded"
                self.agent_update(s)
                self.log(f"{s.task.agent_id} stopped by the human", s.task.agent_id, "warning")
            finally:
                if previous and not s.passed:  # a failed rework keeps the earlier good result
                    source, build = previous
                    (self.ws / "parts" / f"{s.task.part}.py").write_text(source, encoding="utf-8")
                    self.last_good[s.task.part] = build
                    s.passed = True
                    s.status, s.step = AgentStatus.merged, "Rework failed — kept the earlier result"
                    self.agent_update(s)
                done_evt[s.task.part].set()

        def start(s: WorkerState, follow_up: str | None = None, previous=None) -> None:
            running.add(asyncio.create_task(scheduled(s, follow_up, previous)))

        def deliver(s: WorkerState, text: str) -> None:
            t = s.task
            if refs := self.references_text(t.part):
                text = f"{text}\n\n{refs}"
            if s.status in self.ACTIVE:
                self.human_message(t.agent_id, text)
                return
            previous = None
            if s.passed:
                source = (self.ws / "parts" / f"{t.part}.py").read_text(encoding="utf-8")
                previous = (source, self.last_good[t.part])
            follow_up = None
            if s.response_id:
                follow_up = (f"Follow-up from the human supervisor: {text}\nOther agents may have "
                             f"changed the design since. Re-read parts/{t.part}.py, make the "
                             "change and run build_and_check.")
            else:
                t.instructions += f"\n\nThe human supervisor added: {text}"
            t.after = None
            s.passed = s.last_failed = s.stop_requested = False
            s.handle = None
            s.status, s.step = AgentStatus.planning, f"Reworking: {text[:80]}"
            done_evt[t.part] = asyncio.Event()
            self.emit(AgentMessage, agent_id=t.agent_id, part=t.part, action="continue",
                      text=text, version_id=s.head_vid)
            self.agent_update(s)
            start(s, follow_up, previous)

        def add(tasks: list[Task]) -> None:
            new = []
            for t in tasks:
                base, n = t.agent_id, 2
                while t.agent_id in self.workers:
                    t.agent_id, n = f"{base}_{n}", n + 1
                t.color = PALETTE[len(states) % len(PALETTE)]
                self.prepare_spec(t)
                s = WorkerState(t)
                states.append(s)
                new.append(s)
                self.workers[t.agent_id] = by_part[t.part] = s
                done_evt[t.part] = asyncio.Event()
                self.log(f"Added {t.agent_id}→{t.part} ({t.action}) to this run")
            for s in new:
                self.agent_update(s)
                start(s)

        for s in states:
            start(s)
        intake: asyncio.Task | None = None
        try:
            while True:
                if intake is None and self.requests:
                    prompt, references = self.requests.pop(0)
                    intake = asyncio.create_task(
                        self._take_request(prompt, references, by_part, deliver, add))
                    running.add(intake)
                if not running:
                    break
                self.wake.clear()
                waker = asyncio.create_task(self.wake.wait())
                try:
                    done, _ = await asyncio.wait({*running, waker},
                                                 return_when=asyncio.FIRST_COMPLETED)
                finally:
                    waker.cancel()
                for task in done - {waker}:
                    running.discard(task)
                    if task is intake:
                        intake = None
                    task.result()
        finally:
            if running:  # cancelled or crashed: take the workers down with the run
                for task in running:
                    task.cancel()
                await asyncio.gather(*running, return_exceptions=True)
        self.accepting = "closed"

    async def _run(self, prompt: str) -> None:
        if not self.last_good:
            await self.build_baseline()
        reviewed = await self.review_gate(prompt)
        if reviewed is None:
            self.emit(RunFinished, outcome=RunOutcome.cancelled,
                      summary="Not modelled: stopped at the design review.")
            return
        prompt = reviewed
        self.emit(LogEvent, message=f"Planning: {prompt}")
        summary, tasks = await self.plan(prompt)
        if not tasks:
            self.emit(RunFinished, outcome=RunOutcome.failed,
                      summary=f"Nothing to do: {summary}")
            return
        for t in tasks:
            self.prepare_spec(t)
        self.emit(RunStarted, prompt=prompt, mode=RunMode.real, base_commit=self.repo.head(),
                  agents=[AgentInfo(agent_id=t.agent_id, part=t.part, color=t.color, after=t.after,
                                    task=f"{t.action}: {t.title}") for t in tasks])
        self.log(f"Plan: {summary} — " + "; ".join(f"{t.agent_id}→{t.part} ({t.action})"
                                                   for t in tasks))

        contacts_before = self.contacts()
        self.baseline_good = dict(self.last_good)
        states = [WorkerState(t) for t in tasks]
        self.workers = {s.task.agent_id: s for s in states}
        await self._execute(states)

        await self._finalize(states, contacts_before, prompt)
