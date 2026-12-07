"""The development plan (DESIGN §5.5): stored in spec/plan.md, stages run as normal runs.

A stage's progress is written into spec/plan.md just before the run's checkpoint commit, so a
checkpoint and the plan progress always match (reset restores both). Which stage is running
is kept in memory only.
"""

from __future__ import annotations

import asyncio
import logging

from ...models.events import PlanUpdated
from ...models.plan import DevPlan, PlanState
from ..dev_plan import merge_progress, plan_fields, plan_note_text, revise, stage_request
from .state import Task

log = logging.getLogger(__name__)


class StageError(Exception):
    """The stage cannot run now (unknown, done, or waiting for another stage)."""


class DevPlanMixin:
    # ------------------------------------------------------------------ reading

    def dev_plan(self) -> dict | None:
        note = self.store.load().get("plan")
        return plan_fields(note.frontmatter) if note else None

    def _plan_revs(self) -> tuple[int, int]:
        note = self.store.load().get("plan")
        if not note:
            return 0, 0
        return note.rev, int(note.frontmatter.get("brief_rev") or 0)

    @staticmethod
    def next_stage_id(plan: dict | None) -> str | None:
        if not plan:
            return None
        done = {s["id"] for s in plan["stages"] if s.get("status") == "done"}
        for s in plan["stages"]:
            if s.get("status") != "done" and set(s.get("depends_on") or []) <= done:
                return s["id"]
        return None

    def plan_state(self) -> PlanState:
        plan = self.dev_plan()
        rev, brief_rev = self._plan_revs()
        return PlanState(
            exists=plan is not None, rev=rev, brief_rev=brief_rev,
            stale=plan is not None and self.brief_rev() > brief_rev,
            running_stage=self.stage_id if self.run_id and self.accepting is not None else None,
            next_stage=self.next_stage_id(plan),
            plan=DevPlan(**plan) if plan else None)

    def emit_plan(self, changes: list[str] | None = None) -> None:
        self.emit(PlanUpdated, state=self.plan_state(), changes=changes or [])

    # ------------------------------------------------------------------ writing

    def _write_plan_file(self, plan: dict, rev: int, brief_rev: int) -> None:
        (self.ws / "spec" / "plan.md").write_text(plan_note_text(plan, rev, brief_rev),
                                                  encoding="utf-8")

    def write_plan(self, plan: dict, changes: list[str], author: str = "human") -> int:
        """A confirmed or revised plan: a new revision, committed. Progress is kept."""
        current = self.dev_plan()
        rev = self._plan_revs()[0] + 1
        plan = {**plan_fields(plan),
                "stages": merge_progress(plan["stages"], current["stages"] if current else []),
                "off_plan": (current or {}).get("off_plan", []) if not plan.get("off_plan")
                else plan["off_plan"]}
        self._write_plan_file(plan, rev, self.brief_rev())
        self.repo.commit(f"plan rev {rev}: {plan['summary'][:80]}"
                         + ("\n\n" + "\n".join(f"- {c}" for c in changes) if changes else ""),
                         author=author, paths=["spec/plan.md"])
        self.emit_plan(changes)
        self.log(f"development plan rev {rev}" + (f": {'; '.join(changes)}" if changes else ""))
        return rev

    def _update_progress(self, fn, commit_msg: str | None) -> None:
        """Change stage progress in place (same revision); commit only when asked."""
        plan = self.dev_plan()
        if not plan:
            return
        fn(plan)
        rev, brief_rev = self._plan_revs()
        self._write_plan_file(plan, rev, brief_rev)
        if commit_msg:
            self.repo.commit(commit_msg, author="orchestrator", paths=["spec/plan.md"])

    # ------------------------------------------------------------------ stages

    def stage_prompt(self, stage_id: str) -> str:
        """The request text for a stage; StageError when it cannot run now."""
        plan = self.dev_plan()
        stage = next((s for s in (plan or {}).get("stages", []) if s["id"] == stage_id), None)
        if stage is None:
            raise StageError(f"no stage {stage_id} in the plan")
        if stage.get("status") == "done":
            raise StageError(f"stage {stage_id} is already done")
        done = {s["id"] for s in plan["stages"] if s.get("status") == "done"}
        if missing := [d for d in stage.get("depends_on") or [] if d not in done]:
            raise StageError(f"stage {stage_id} waits for {', '.join(missing)}")
        return stage_request(stage)

    def close_stage(self, done: list[Task], failed: list[Task], prompt: str) -> None:
        """Before the checkpoint commit: record this run in the plan (stage or off-plan)."""
        sid, run_id = self.stage_id, self.run_id
        result = (f"{len(done)}/{len(done) + len(failed)} parts merged"
                  + (f"; failed: {', '.join(t.part for t in failed)}" if failed else ""))

        def update(plan: dict) -> None:
            if sid:
                for s in plan["stages"]:
                    if s["id"] == sid:
                        s.update(status="failed" if failed or not done else "done",
                                 run_id=run_id, result=result)
            elif done and prompt.strip():
                plan.setdefault("off_plan", []).append(
                    {"run_id": run_id, "request": prompt.strip().splitlines()[0][:200]})

        self._update_progress(update, None)  # committed with the checkpoint
        self.stage_closed = True

    async def after_stage(self) -> None:
        """When the run ended: record a stage that did not reach the checkpoint, tell the UI,
        and let the plan agent revise the remaining stages."""
        sid, finish = self.stage_id, self.last_finish
        self.stage_id = None
        if not sid:
            if self.dev_plan():
                self.emit_plan()
            return
        if not self.stage_closed:  # cancelled, stopped at a review, or nothing merged
            outcome = finish.outcome.value if finish else "failed"
            text = f"{outcome}: {finish.summary if finish else 'no result'}"

            def update(plan: dict) -> None:
                for s in plan["stages"]:
                    if s["id"] == sid:
                        s.update(status="todo" if outcome == "cancelled" else "failed",
                                 run_id=self.run_id, result=text)

            self._update_progress(update, f"plan: stage {sid} {outcome}")
        self.emit_plan()
        if finish and finish.outcome.value != "cancelled":
            task = asyncio.create_task(self._revise_after(sid, finish.summary))
            self.background.add(task)
            task.add_done_callback(self.background.discard)

    async def _revise_after(self, sid: str, outcome: str) -> None:
        async with self.plan_lock:
            plan = self.dev_plan()
            stage = next((s for s in (plan or {}).get("stages", []) if s["id"] == sid), None)
            if stage is None:
                return
            try:
                data = await revise(self, stage, f"{stage.get('status')}: {outcome}")
            except Exception:  # the plan stays as it is
                log.exception("plan revision failed")
                return
            if not data.get("changes"):
                return
            done = [s for s in plan["stages"] if s.get("status") == "done"]
            self.write_plan({"summary": data.get("summary") or plan["summary"],
                             "stages": done + data["remaining"]},
                            [f"after {sid}: {c}" for c in data["changes"]], author="planner")
