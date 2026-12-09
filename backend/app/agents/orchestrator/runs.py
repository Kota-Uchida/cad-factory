"""Runs: scheduling workers, requests during a run, follow-ups, the final gate and checkpoint."""

from __future__ import annotations

import asyncio
import logging
import re

from ...cad.verifier import GateResult, verify
from ...models.events import (
    AgentInfo,
    AgentMessage,
    AgentStatus,
    CheckpointCreated,
    GateReport,
    GateScope,
    IntentParsed,
    LogEvent,
    ProposalCreated,
    RunFinished,
    RunOutcome,
    RunStarted,
)
from ...models.intent import Annotation
from .state import PALETTE, Task, WorkerState

log = logging.getLogger(__name__)



# "[f3a1 camera_bracket › face]" or "[camera_bracket camera_bracket]": the part after the ref id
_CITED = re.compile(r"\[\S+ ([a-z0-9_]+)")


def cited_parts(prompt: str) -> set[str]:
    """Parts the prompt cites as [ref_id part ...]. A part that has not passed the gate yet
    cannot be picked on the server, so the UI sends no reference for it: the tag in the text
    is then the only sign of which part (and agent) the request is about."""
    return set(_CITED.findall(prompt))

class RunMixin:
    async def run(self, run_id: str, prompt: str, references: list | None = None,
                  annotation: Annotation | None = None, stage: str | None = None) -> None:
        self.run_id = run_id
        self.references = list(references or [])
        self.sketch = None
        self.stage_id, self.stage_closed, self.last_finish = stage, False, None
        self.accepting, self.requests = "open", []
        if stage:
            self.emit_plan()  # the stage shows as running
        try:
            if annotation is not None:
                prompt = await self.read_sketch(prompt, annotation)
                if prompt is None:
                    return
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
            try:
                await self.after_stage()
            except Exception:
                log.exception("recording the plan progress failed")

    async def read_sketch(self, prompt: str, annotation: Annotation) -> str | None:
        """Sketch → IntentSpec (DESIGN §8). Returns the request text for the review and the
        planner, or None when the sketch is unclear: then the run stops and asks."""
        from ...vision.geometry import mark
        from ...vision.intent import parse_intent

        self.log(f"Reading the sketch: {len(annotation.callouts)} callout(s) on "
                 f"{len(annotation.views)} view(s)…")
        spec = await parse_intent(self, prompt, annotation)
        self.emit(IntentParsed, intent=spec)
        if spec.open_questions:
            self.emit(RunFinished, outcome=RunOutcome.cancelled,
                      summary="Not modelled: the sketch needs clarification. "
                              + " ".join(spec.open_questions))
            return None
        self.sketch = spec
        lines = [prompt.strip() or spec.summary, "", "Sketch callouts:"]
        lines += [f"- {mark(c.callout)} {c.action.value}: {c.note.strip()} ({c.shape_description})"
                  + (f" → new part {c.new_part_id}" if c.new_part_id else "")
                  + (f" on {', '.join(c.target_parts)}" if c.target_parts else "")
                  for c in spec.callouts]
        return "\n".join(lines)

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
        self.emit(RunStarted, prompt=prompt, base_commit=self.repo.head(),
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

    def submit(self, run_id: str, prompt: str, references: list) -> bool:
        """Take a request made while run ``run_id`` is active; False if it cannot be taken."""
        if self.accepting is None or self.run_id != run_id:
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
            picked = sorted(({r.part for r in references} | cited_parts(prompt)) & set(by_part))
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
            if s.conversation:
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
        st.conversation = sess["conversation"]
        st.base_vid = sess.get("head_vid")
        self.references = []
        prompt = f"{agent_id}: {text}"
        self.emit(RunStarted, prompt=prompt, base_commit=self.repo.head(),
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
        self.close_stage(done, [s.task for s in states if not s.passed], prompt)
        msg = f"{prompt}\n\n" + "\n".join(
            f"{s.task.agent_id}: {s.task.action} {s.task.part} — {s.task.title}"
            + "".join(f"\n  accepted with open review issue: {i}" for i in s.accepted_issues)
            for s in states if s.passed)
        if done and self.repo.commit(msg, author="agents"):
            tag, commit = self.repo.checkpoint(", ".join(t.title for t in done)[:120])
            self.publish_assembly(self.run_id)
            self.emit(CheckpointCreated, checkpoint_id=tag, commit=commit,
                      merged=[{"agent_id": s.task.agent_id, "part": s.task.part,
                               "version_id": s.head_vid} for s in states if s.passed],
                      summary=", ".join(t.title for t in done), thumbnail_url=None)
            self.schedule_checks(self.run_id)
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
