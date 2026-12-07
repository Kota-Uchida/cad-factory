"""The planner: a request becomes tasks {agent, part, add|edit}."""

from __future__ import annotations

import logging

from .. import llm
from ..brief import brief_prompt_text
from ..prompts import PLANNER_SCHEMA, PLANNER_SYSTEM
from .state import PALETTE, Task, WorkerState

log = logging.getLogger(__name__)


class PlanningMixin:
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
        if self.context_text():
            user += "\n\n" + self.context_text()
        if self.provider == "mock":
            from ..demo import mock

            return await mock.plan(self, prompt)
        data, _ = await llm.structured(self, system=PLANNER_SYSTEM, user=user,
                                       schema=PLANNER_SCHEMA, name="plan")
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
        if self.sketch_text(t.part):
            lines += ["", self.sketch_text(t.part)]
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
