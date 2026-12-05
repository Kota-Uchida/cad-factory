"""Human intervention while an agent runs: undo, message and stop (no LLM involved)."""

import asyncio

import pytest

from app.agents.orchestrator import Orchestrator, Task, WorkerState
from app.config import Settings
from app.events import EventBus
from app.models.events import AgentStatus
from app.vcs.design_repo import DesignRepo

from .conftest import TEMPLATE

V1 = "from build123d import Box, Pos\n\ndef build(spec):\n    return {'solid': Pos(0, 0, 200) * Box(10, 10, 10)}\n"
V2 = V1.replace("Box(10, 10, 10)", "Box(20, 10, 10)")
V3 = V1.replace("Box(10, 10, 10)", "Box(30, 10, 10)")


@pytest.fixture
def orch(tmp_path):
    repo = DesignRepo(tmp_path / "ws")
    repo.init_from_template(TEMPLATE)
    o = Orchestrator(Settings(_env_file=None, openai_api_key="", anthropic_api_key=""),
                     EventBus(), repo, tmp_path / "ws" / "build")
    return o


def _worker(o, part="plate"):
    st = WorkerState(Task("a", part, "add", "plate", "", None, "pla_white"))
    st.status = AgentStatus.modelling
    o.workers = {"a": st}
    return st


async def test_undo_restores_previous_version_and_tells_the_agent(orch):
    st = _worker(orch)
    f = orch.ws / "parts" / "plate.py"
    for v in (V1, V2, V3):
        f.write_text(v)
        orch.on_saved(st)
    orch.human_undo("a", "too long")
    assert f.read_text() == V2
    orch.human_undo("a")
    assert f.read_text() == V1
    msgs = orch.take_inbox(st)
    assert len(msgs) == 2 and "too long" in msgs[0]["content"]
    assert "Do not re-introduce" in msgs[1]["content"]
    with pytest.raises(RuntimeError, match="first version"):
        orch.human_undo("a")
    await asyncio.sleep(0)  # let scheduled preview tasks start; they are harmless here


async def test_message_requires_openai_provider_and_active_agent(orch):
    st = _worker(orch)
    orch.settings.llm_provider = "openai"
    orch.human_message("a", "keep it simple")
    assert orch.take_inbox(st)[0]["content"].endswith("keep it simple")
    st.status = AgentStatus.merged
    with pytest.raises(RuntimeError, match="not working"):
        orch.human_message("a", "too late")
    with pytest.raises(KeyError):
        orch.human_message("nobody", "hi")


async def test_message_is_reviewed_before_the_agent_reads_it(orch, monkeypatch):
    st = _worker(orch)
    orch.settings.llm_provider = "openai"
    verdicts = {"keep it simple": "keep it simple", "break it": None}

    async def review_gate(text):
        return verdicts[text]

    monkeypatch.setattr(orch, "review_gate", review_gate)
    for text in verdicts:
        orch.human_message("a", text, review=True)
    assert not orch.take_inbox(st)  # nothing arrives unreviewed
    await orch.review_messages(st)
    msgs = orch.take_inbox(st)
    assert len(msgs) == 1 and msgs[0]["content"].endswith("keep it simple")


async def test_stop_cancels_only_that_worker(orch):
    st = _worker(orch)

    async def work():
        await asyncio.sleep(30)

    st.handle = asyncio.create_task(work())
    orch.human_stop("a")
    with pytest.raises(asyncio.CancelledError):
        await st.handle
    assert st.stop_requested
