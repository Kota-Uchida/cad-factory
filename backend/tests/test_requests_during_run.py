"""Requests made while a run is active: rework, wake or add agents (no LLM involved)."""

import asyncio

from app.agents.orchestrator import Task, WorkerState
from app.models.events import AgentStatus

from .test_intervention import orch  # noqa: F401 — fixture


def _task(agent, part):
    return Task(agent, part, "add", part, "", None, "pla_white")


class _Ref:
    def __init__(self, part):
        self.ref_id, self.part, self.title = "R1", part, part


def _setup(o, monkeypatch, gates):
    """Workers that wait for their gate, then pass and record what they were told."""
    seen = []

    async def run_worker(st, others, follow_up=None):
        await gates.setdefault(st.task.part, asyncio.Event()).wait()
        seen.append((st.task.agent_id, follow_up, list(st.inbox)))
        st.inbox.clear()
        path = o.ws / "parts" / f"{st.task.part}.py"
        path.write_text(f"# {len(seen)}")
        o.last_good[st.task.part] = object()
        st.passed, st.status, st.conversation = True, AgentStatus.merged, "resp"

    async def review_gate(text):
        return text

    async def plan(text, running=None):
        return "ok", [_task("a", "box")]

    monkeypatch.setattr(o, "run_worker", run_worker)
    monkeypatch.setattr(o, "review_gate", review_gate)
    monkeypatch.setattr(o, "plan", plan)
    monkeypatch.setattr(o, "references_text", lambda part=None: "")
    monkeypatch.setattr(o, "prepare_spec", lambda task: None)
    o.settings.llm_provider = "openai"
    o.run_id, o.accepting = "r1", "open"
    st = WorkerState(_task("a", "plate"))
    o.workers = {"a": st}
    return st, seen


async def _until(condition):
    async with asyncio.timeout(5):
        while not condition():
            await asyncio.sleep(0.01)


async def test_message_for_a_working_agent_and_new_agent_for_unowned_part(orch, monkeypatch):  # noqa: F811
    gates = {}
    st, _ = _setup(orch, monkeypatch, gates)
    states = [st]
    run = asyncio.create_task(orch._execute(states))
    async def edit_plate(text, running=None):
        return "ok", [_task("a", "plate")]

    new_part_plan = orch.plan
    monkeypatch.setattr(orch, "plan", edit_plate)
    assert orch.submit("r1", "thicker", [_Ref("plate")])
    await _until(lambda: st.inbox)
    monkeypatch.setattr(orch, "plan", new_part_plan)
    st.inbox.clear()
    # a feature picked on a running part only locates the new one: its agent is left alone
    assert orch.submit("r1", "add a box on this face", [_Ref("plate")])
    await _until(lambda: len(states) == 2)
    assert states[1].task.agent_id == "a_2"  # ids stay unique
    assert not st.inbox and "add a box on this face" in states[1].task.instructions
    gates["plate"].set()
    gates.setdefault("box", asyncio.Event()).set()
    await run
    assert all(s.passed for s in states) and orch.accepting == "closed"
    assert orch.submit("r1", "late", []) and orch.queued[0][0] == "late"
    assert not orch.submit("other", "x", [])


async def test_finished_agent_is_woken_and_a_failed_rework_keeps_the_result(orch, monkeypatch):  # noqa: F811
    gates = {"plate": asyncio.Event(), "base": asyncio.Event()}
    st, _ = _setup(orch, monkeypatch, gates)
    other = WorkerState(_task("b", "base"))
    run = asyncio.create_task(orch._execute([st, other]))
    gates["plate"].set()
    await _until(lambda: st.passed)
    good = orch.last_good["plate"]

    async def failing(s, others, follow_up=None):
        assert follow_up and "thicker" in follow_up
        (orch.ws / "parts" / "plate.py").write_text("broken")
        s.status = AgentStatus.failed

    async def edit_plate(text, running=None):
        return "ok", [_task("a", "plate")]

    monkeypatch.setattr(orch, "run_worker", failing)
    monkeypatch.setattr(orch, "plan", edit_plate)
    orch.submit("r1", "thicker", [_Ref("plate")])
    await _until(lambda: st.step.startswith("Rework failed"))
    assert st.passed and orch.last_good["plate"] is good
    assert (orch.ws / "parts" / "plate.py").read_text() == "# 1"
    gates["base"].set()
    await run
