"""The Anthropic worker loop and structured calls, against a scripted fake client.

The fake replays streamed turns (thinking, text, tool calls with streamed JSON input) through
the real orchestrator: tools run, parts build and the gate checks them. No network.
"""

import asyncio
import json
from types import SimpleNamespace as NS

import pytest

from app.agents import anthropic_agent
from app.agents.orchestrator import Orchestrator, Task, WorkerState
from app.config import Settings
from app.events import EventBus
from app.models.events import AgentCode, AgentThought, AgentTool, AgentUpdate
from app.vcs.design_repo import DesignRepo

from .conftest import TEMPLATE

PART = "from build123d import Box, Pos\n\ndef build(spec):\n    return {'solid': Pos(0, 0, 200) * Box(10, 10, 10)}\n"


def turn(*, thinking=None, text=None, tools=(), stop=None):
    """A scripted model turn → (stream events, final message)."""
    blocks, events = [], []
    if thinking:
        blocks.append(NS(type="thinking", thinking=thinking))
    if text:
        blocks.append(NS(type="text", text=text))
    for call_id, name, args in tools:
        blocks.append(NS(type="tool_use", id=call_id, name=name, input=args))
    for i, b in enumerate(blocks):
        events.append(NS(type="content_block_start", index=i, content_block=b))
        if b.type == "thinking":
            events.append(NS(type="content_block_delta", index=i,
                             delta=NS(type="thinking_delta", thinking=b.thinking)))
        elif b.type == "text":
            events.append(NS(type="content_block_delta", index=i,
                             delta=NS(type="text_delta", text=b.text)))
        else:
            raw = json.dumps(b.input)
            for k in range(0, len(raw), 20):  # input streams in pieces
                events.append(NS(type="content_block_delta", index=i,
                                 delta=NS(type="input_json_delta", partial_json=raw[k:k + 20])))
    stop = stop or ("tool_use" if tools else "end_turn")
    return events, NS(content=blocks, stop_reason=stop,
                      usage=NS(input_tokens=100, output_tokens=20))


class FakeStream:
    def __init__(self, events, final):
        self.events, self.final = events, final

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def __aiter__(self):
        for ev in self.events:
            await asyncio.sleep(0)
            yield ev

    async def get_final_message(self):
        return self.final


class FakeClient:
    def __init__(self, turns):
        self.turns, self.calls = list(turns), []
        self.beta = NS(messages=NS(stream=self.stream))

    def stream(self, **kwargs):
        # snapshot what was sent: the loop keeps appending to the same list
        self.calls.append({**kwargs, "messages": json.loads(json.dumps(
            kwargs["messages"], default=lambda o: vars(o)))})
        return FakeStream(*self.turns.pop(0))


@pytest.fixture
def orch(tmp_path, monkeypatch):
    repo = DesignRepo(tmp_path / "ws")
    repo.init_from_template(TEMPLATE)
    o = Orchestrator(Settings(_env_file=None, llm_provider="anthropic", openai_api_key="",
                              anthropic_api_key="test"), EventBus(), repo, tmp_path / "build")
    return o


def use(monkeypatch, turns) -> FakeClient:
    fake = FakeClient(turns)
    monkeypatch.setattr(anthropic_agent, "_client", fake)
    return fake


def worker(o: Orchestrator) -> WorkerState:
    st = WorkerState(Task("plater", "plate", "add", "Add a plate", "a 10 mm cube", None,
                          "pla_white"))
    o.workers = {"plater": st}
    return st


async def settle():
    """Let preview builds started by saves finish."""
    pending = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
    await asyncio.gather(*pending, return_exceptions=True)


async def test_worker_writes_builds_and_passes(orch, monkeypatch):
    fake = use(monkeypatch, [
        turn(thinking="A cube above the deck.", tools=[
            ("t1", "report_progress", {"step": "Writing the plate",
                                       "plan": [{"text": "write", "state": "active"}]}),
            ("t2", "write_part", {"content": PART})]),
        turn(tools=[("t3", "build_and_check", {})]),
        turn(text="Done: the plate is in place."),
    ])
    q = orch.bus.subscribe()
    st = worker(orch)
    await orch.run_worker(st, [])
    await settle()

    assert (orch.ws / "parts" / "plate.py").read_text() == PART
    assert st.passed and st.status.value == "merged"
    events = []
    while not q.empty():
        events.append(q.get_nowait())
    assert any(isinstance(e, AgentCode) and e.status.value == "typing" for e in events)
    assert any(isinstance(e, AgentCode) and e.status.value == "saved" for e in events)
    thoughts = [e for e in events if isinstance(e, AgentThought) and e.done]
    assert {t.kind for t in thoughts} == {"reasoning", "message"}
    tools = [(e.tool, e.status.value) for e in events if isinstance(e, AgentTool)]
    assert ("build_and_check", "ok") in tools and ("write_part", "ok") in tools
    assert any(isinstance(e, AgentUpdate) and e.step == "Writing the plate" for e in events)

    # every tool call got its result, in one user message, before the next turn
    second = fake.calls[1]["messages"]
    assert [b["tool_use_id"] for b in second[-1]["content"]] == ["t1", "t2"]
    assert "PASSED" in fake.calls[2]["messages"][-1]["content"][0]["content"]
    # the conversation is kept for follow-ups and ends with the model's answer
    conv = orch.sessions["plater"]["conversation"]
    assert conv[-1]["role"] == "assistant" and len(conv) == 6
    # request shape: adaptive thinking with summaries, streamed tool inputs, fallbacks
    kw = fake.calls[0]
    assert kw["thinking"] == {"type": "adaptive", "display": "summarized"}
    assert all(t["eager_input_streaming"] for t in kw["tools"])
    assert kw["model"] == "claude-sonnet-5-5" and kw["fallbacks"] == "default"


async def test_human_message_follows_tool_results(orch, monkeypatch):
    fake = use(monkeypatch, [
        turn(tools=[("t1", "write_part", {"content": PART})]),
        turn(text="Made it smaller."),
    ])
    st = worker(orch)
    st.inbox.append("make it smaller")
    await orch.run_worker(st, [])
    await settle()
    last = fake.calls[1]["messages"][-1]["content"]
    assert last[0]["type"] == "tool_result" and last[1]["type"] == "text"
    assert last[1]["text"].endswith("make it smaller")


async def test_cut_off_and_invalid_tool_inputs_are_not_run(orch, monkeypatch):
    fake = use(monkeypatch, [
        turn(tools=[("t1", "write_part", {"content": PART})], stop="max_tokens"),
        turn(tools=[("t2", "edit_part", {"old": "Box"})]),  # "new" missing
        turn(text="Giving up."),
    ])
    st = worker(orch)
    await orch.run_worker(st, [])
    assert not (orch.ws / "parts" / "plate.py").exists()
    cut = fake.calls[1]["messages"][-1]["content"][0]
    assert cut["is_error"] and "cut off" in cut["content"]
    bad = fake.calls[2]["messages"][-1]["content"][0]
    assert bad["is_error"] and "invalid arguments" in bad["content"]
    assert not st.passed


async def test_follow_up_continues_the_same_conversation(orch, monkeypatch):
    fake = use(monkeypatch, [turn(text="Ready."), turn(text="Still here.")])
    st = worker(orch)
    await orch.run_worker(st, [])
    first = orch.sessions["plater"]["conversation"]
    st2 = worker(orch)
    st2.conversation = first
    await orch.run_worker(st2, [], follow_up="now make it red")
    sent = fake.calls[1]["messages"]
    assert sent[:2] == fake.calls[0]["messages"][:1] + [
        {"role": "assistant", "content": [{"type": "text", "text": "Ready."}]}]
    assert sent[-1]["content"][-1]["text"] == "now make it red"


async def test_structured_calls_keep_a_session(orch, monkeypatch):
    answer = {"verdict": "aligned", "summary": "ok", "conflicts": [], "alternatives": []}
    fake = use(monkeypatch, [turn(text=json.dumps(answer)), turn(text=json.dumps(answer))])
    data, session = await anthropic_agent.structured(
        orch, system="S", user="first", schema_={"type": "object"}, name="review")
    assert data == answer and session[-1]["role"] == "assistant"
    await anthropic_agent.structured(orch, system="S", user="second",
                                     schema_={"type": "object"}, name="review", session=session)
    kw = fake.calls[1]
    assert kw["model"] == "claude-opus-5-5" and kw["system"] == "S"
    assert kw["output_config"]["format"] == {"type": "json_schema", "schema": {"type": "object"}}
    assert [m["role"] for m in kw["messages"]] == ["user", "assistant", "user"]


async def test_finishing_without_a_review_gets_one_and_the_agent_continues(orch, monkeypatch):
    """Agents skip optional reviews to save effort: finishing triggers it (DESIGN §6.2)."""
    from app.models.events import ReviewFinding, VisualVerdict
    from app.vision import review as review_mod

    seen = {}

    async def fake_review(o, task, png, checks, script="", forced=None, warnings=None, **kw):
        seen.update(script=script, forced=forced)
        return VisualVerdict.needs_changes, "A cube.", [ReviewFinding(
            severity="major", view=2, issue="A stub ends in nothing.", suggestion="Remove it.")]

    monkeypatch.setattr(review_mod, "review_part", fake_review)
    orch.settings.visual_review = True
    fake = use(monkeypatch, [
        turn(tools=[("t1", "write_part", {"content": PART})]),
        turn(tools=[("t2", "build_and_check", {})]),
        turn(text="Done: the plate is in place."),
        turn(text="Nothing to remove: the cube has no stub."),
    ])
    st = worker(orch)
    orch.workers[st.task.agent_id] = st
    running = asyncio.create_task(orch.run_worker(st, []))
    # the agent dismissed a major finding without changing the part: the human decides
    async with asyncio.timeout(120):  # the build is slow when the suite runs in parallel
        while st.signoff is None:
            await asyncio.sleep(0.02)
    orch.resolve_signoff(st.task.agent_id, "accept", "there is no stub")
    await running
    await settle()
    assert st.accepted_issues == ["A stub ends in nothing.", "there is no stub"]
    assert len(fake.calls) == 4  # the review's message made the agent take one more turn
    note = fake.calls[3]["messages"][-1]["content"][0]["text"]
    assert note.startswith("Before you finish, the orchestrator had your part looked at")
    assert "- #1 [major] (view 2) A stub ends in nothing." in note
    assert seen["script"] == PART and seen["forced"] == []
    assert st.reviews == 1 and st.passed  # unchanged since the review: no second one
