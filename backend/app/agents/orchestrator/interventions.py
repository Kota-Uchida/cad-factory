"""The human steering a working agent: message, undo, stop."""

from __future__ import annotations

import logging

from ...models.events import (
    AgentMessage,
    AgentStatus,
)
from .state import WorkerState

log = logging.getLogger(__name__)


class InterventionMixin:
    ACTIVE = (AgentStatus.planning, AgentStatus.ghosting, AgentStatus.modelling,
              AgentStatus.building, AgentStatus.verifying, AgentStatus.repairing,
              AgentStatus.waiting_human)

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
        if st.signoff is not None and not st.signoff.done():
            # waiting for a sign-off: a message is the human's answer (send it back)
            return self.resolve_signoff(agent_id, "send_back", text)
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
        if st.signoff is not None and not st.signoff.done():
            self.resolve_signoff(agent_id, "send_back")  # the agent goes on from the restored one
        return f"restored {label}"

    def human_stop(self, agent_id: str) -> str:
        st = self._active_worker(agent_id)
        st.stop_requested = True
        if st.handle is not None:
            st.handle.cancel()
        self.emit(AgentMessage, agent_id=agent_id, part=st.task.part, action="stop",
                  text="stopped by the human", version_id=st.head_vid)
        return "stopping; its changes are discarded, other agents continue"
