"""Shared state and helpers: events, assets, the assembly summary."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from ...cad.runner import PartBuild, build_all, load_geometry
from ...cad.verifier import contact_pairs
from ...config import Settings
from ...events import EventBus
from ...models.events import (
    AgentAssets,
    AgentUpdate,
    AssemblyUpdated,
    LogEvent,
    PartInfo,
    RunFinished,
)
from ...models.intent import IntentSpec
from ...spec.store import SpecStore
from ...vcs.design_repo import DesignRepo
from .state import WorkerState, _bbox, _now

log = logging.getLogger(__name__)


class OrchestratorBase:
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
        self.sketch: IntentSpec | None = None  # parsed sketch of the current run
        # development plan: the stage the current run works on, and the plan agent's chat
        self.stage_id: str | None = None
        self.stage_closed = False
        self.last_finish: RunFinished | None = None
        self.plan_session: Any = None
        self.plan_lock = asyncio.Lock()
        self.background: set[asyncio.Task] = set()
        self.checks_lock = asyncio.Lock()
        self._checks_n = 0
        self.workers: dict[str, WorkerState] = {}
        # finished agents' conversations: agent_id -> {"task": Task, "conversation": handle}
        self.sessions: dict[str, dict] = {}
        self.pending: list[tuple[str, str]] = []  # follow-ups queued during a run
        self.brief_session: Any = None  # brief chat conversation (provider handle)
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

    def url(self, path: Path) -> str | None:
        try:
            return f"{self.asset_prefix}/{path.resolve().relative_to(self.build_root.resolve())}"
        except ValueError:
            return None

    def emit(self, cls, **fields):
        fields.setdefault("run_id", self.run_id)
        event = cls(seq=0, ts=_now(), **fields)
        if isinstance(event, RunFinished):
            self.last_finish = event
        return self.bus.publish(event)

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

    @property
    def provider(self) -> str:
        return self.settings.llm_provider

    def sketch_text(self, part: str | None = None) -> str:
        """The parsed sketch as text (DESIGN §8). Agents get this, never the images."""
        from ...vision.geometry import mark, mm

        items = [c for c in (self.sketch.callouts if self.sketch else [])
                 if part is None or part in c.target_parts or part in c.hit_parts
                 or c.new_part_id == part]
        if not items:
            return ""
        lines = [("The user sketched on the model. Each callout's region is the exact bounding "
                  "box of the strokes on the surface (mm, assembly coordinates): build there.")]
        for c in items:
            line = (f"- {mark(c.callout)} {c.action.value} ({c.feature.value}): "
                    f"\"{c.note.strip()}\" — {c.shape_description}")
            if c.new_part_id:
                line += f"; new part id: {c.new_part_id}"
            if c.target_parts:
                line += f"; on: {', '.join(c.target_parts)}"
            if c.region:
                line += f"; region {mm(c.region.min)}..{mm(c.region.max)}"
            lines.append(line)
        return "\n".join(lines)

    def context_text(self, part: str | None = None) -> str:
        """Picked features and the sketch: what the user pointed at on the model."""
        return "\n\n".join(t for t in (self.references_text(part), self.sketch_text(part)) if t)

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
