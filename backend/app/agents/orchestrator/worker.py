"""One CAD worker: its tool calls, previews, diffs and the gate check."""

from __future__ import annotations

import asyncio
import difflib
import logging

from ...cad.checks import findings_text, part_checks
from ...cad.runner import PartBuild, build_part, load_geometry
from ...cad.verifier import GateResult, verify
from ...models.events import (
    AgentBuild,
    AgentCode,
    AgentDiff,
    AgentReview,
    AgentStatus,
    AgentThought,
    AgentTool,
    CodeStatus,
    Focus,
    GateReport,
    GateScope,
    PlanItem,
    PlanItemState,
    Severity,
    ToolStatus,
)
from .. import llm
from .state import Task, WorkerState, _bbox

log = logging.getLogger(__name__)


class WorkerMixin:
    async def run_worker(self, st: WorkerState, others: list[Task],
                         follow_up: str | None = None) -> None:
        t = st.task
        self.agent_update(st)
        try:
            if self.provider == "mock":
                from ..demo.mock import run_mock_worker

                await run_mock_worker(self, st)
            else:
                await llm.run_worker(self, st, follow_up or self.task_prompt(t, others),
                                     resume=st.conversation if follow_up else None)
        except Exception as e:  # noqa: BLE001 — one failing worker must not kill the run
            self.log(f"worker crashed: {type(e).__name__}: {e}", t.agent_id, "error")
        if st.conversation:
            self.sessions[t.agent_id] = {"task": t, "conversation": st.conversation,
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
            st.gate_failures += [f"{c.type.value}: {c.message}" for c in errors]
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
        return text + await self.checks_for_agent(st)

    MAX_CHECK_REPORTS = 3
    MAX_REVIEWS = 2

    async def before_finish(self, st: WorkerState) -> str | None:
        """The agent is about to finish: if its part was not looked at (or changed after a
        review that found issues), review it now and return the critique as one more message
        for the agent; None = let it finish. Agents skip optional reviews to save effort, so
        this makes the review part of finishing (at most MAX_REVIEWS per run)."""
        if (not self.settings.visual_review or st.stop_requested or not st.passed
                or st.last_failed or st.reviews >= self.MAX_REVIEWS):
            return None
        if st.reviews and (st.reviewed_vid == st.head_vid or not st.review_findings):
            return None
        try:
            text = await self.visual_review(st)
        except Exception as e:  # noqa: BLE001 — advisory: never block finishing
            log.warning("automatic visual review of %s failed: %s", st.task.part, e)
            return None
        if not st.review_findings:
            return None
        return ("Before you finish, the orchestrator had your part looked at (automatic visual "
                "review of your last passing build):\n" + text)

    async def visual_review(self, st: WorkerState) -> str:
        """Render the agent's last passing build in its assembly and have a vision model judge
        whether it makes sense and looks natural (DESIGN §6.2). The agent gets the critique;
        the UI gets the image and the critique (agent.review)."""
        from ...cad.render import review_sheet
        from ...vision.review import review_part, review_text

        t = st.task
        if not self.settings.visual_review:
            return "Visual review is turned off on this server (VISUAL_REVIEW=false)."
        if not st.passed or st.last_failed or t.part not in self.last_good:
            return ("ERROR: no passing build to look at: run build_and_check until it passes, "
                    "then ask for the visual review.")
        if st.reviews >= self.MAX_REVIEWS:
            return (f"You had {self.MAX_REVIEWS} visual reviews in this run: finish now, and "
                    "mention any issue you left in your final message.")
        st.reviews += 1
        st.step = "Looking at the part in the assembly (visual review)"
        self.agent_update(st)
        builds, spec = dict(self.last_good), self.store.build_spec()

        def sheet() -> tuple[bytes, str]:
            geoms = {p: load_geometry(b) for p, b in builds.items()}
            png = review_sheet(geoms, t.part, t.color)
            return png, findings_text(part_checks(t.part, geoms, spec))

        png, checks = await asyncio.to_thread(sheet)
        out = self.build_root / "_review" / (self.run_id or "x") / f"{t.agent_id}_{st.reviews}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(png)
        st.reviewed_vid = st.head_vid
        script = (self.ws / "parts" / f"{t.part}.py").read_text(encoding="utf-8") \
            if (self.ws / "parts" / f"{t.part}.py").exists() else ""
        verdict, summary, findings = await review_part(
            self, t, png, checks, script=script, forced=st.gate_failures)
        st.review_findings = len(findings)
        self.emit(AgentReview, agent_id=t.agent_id, part=t.part, version_id=st.head_vid,
                  image_url=self.url(out) or "", verdict=verdict, summary=summary,
                  findings=findings, round=st.reviews)
        self.log(f"visual review of {t.part}: {verdict.value} — {summary}", t.agent_id)
        text = review_text(verdict, summary, findings)
        if not findings:
            return text + "\nNothing to change: finish."
        if st.reviews >= self.MAX_REVIEWS:
            return text + ("\nThis was your last review: fix major issues if you can (then "
                           "build_and_check), and mention what you left in your final message.")
        return text + ("\nFix the major issues (and minor ones that are cheap), build_and_check, "
                       "then you may ask for one more review. Ignore a point only if it "
                       "contradicts your task or the interfaces, and say why.")

    async def checks_for_agent(self, st: WorkerState) -> str:
        """Engineering checks of the agent's part after it passed the gate (DESIGN §6.1).
        Advisory: the part is already merge-ready; the agent may improve it. After a few
        reports the agent is told to stop trying and explain instead, so it cannot loop."""
        if not self.settings.auto_checks:
            return ""
        t = st.task
        try:
            builds, spec = dict(self.last_good), self.store.build_spec()
            findings = await asyncio.to_thread(
                lambda: part_checks(t.part, {p: load_geometry(b) for p, b in builds.items()},
                                    spec))
        except Exception as e:  # noqa: BLE001 — advisory: never fail the agent's check
            log.warning("engineering checks for %s failed: %s", t.part, e)
            return ""
        if not findings:
            return "\nEngineering checks: no issues."
        st.check_reports += 1
        self.log(f"checks for {t.part}: " + "; ".join(f.title for f in findings), t.agent_id)
        head = ("\nEngineering checks (advisory: the part passes the gate and will be merged "
                "as is):\n" + findings_text(findings))
        if st.check_reports >= self.MAX_CHECK_REPORTS:
            return head + ("\nThese remain after several attempts: stop changing the part for "
                           "them and say in your final message why they remain.")
        return head + ("\nFix them if you can without moving interfaces or breaking contact "
                       "with the parts you mount on, then build_and_check again. If a finding is "
                       "intended (e.g. a deliberate overhang), leave it and say why in your final "
                       "message.")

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

            from ...cad.gltf import export_glb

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
