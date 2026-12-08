"""OpenAI (GPT) provider — the default (LLM_PROVIDER=openai).

Structured JSON calls (planner, brief chat, design review) and the CAD worker loop on the
Responses API. Tools and their behaviour come from ``tools.py``; ``anthropic_agent.py`` is
the same thing on the Anthropic Messages API.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from openai import AsyncOpenAI

from .prompts import worker_system
from .tools import MAX_TURNS, TOOL_SPECS, Throttle, partial_content, run_tool, schema

if TYPE_CHECKING:
    from .orchestrator import Orchestrator, WorkerState

_client: AsyncOpenAI | None = None


def client(orch: Orchestrator) -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI(api_key=orch.settings.openai_api_key or None)
    return _client


TOOLS = [{"type": "function", "name": n, "description": d, "strict": True,
          "parameters": schema(props)} for n, (d, props) in TOOL_SPECS.items()]


async def structured(orch: Orchestrator, *, system: str, user: str, schema_: dict, name: str,
                     session: Any = None, images: list[str] | None = None) -> tuple[dict, Any]:
    """One JSON-schema-constrained answer. ``session`` continues an earlier conversation;
    ``images`` are data URLs (then the vision model answers); returns (data, new session)."""
    kwargs: dict = {"input": user}
    if images:
        content = [{"type": "input_text", "text": user}] + [
            {"type": "input_image", "image_url": url} for url in images]
        kwargs = {"input": [{"role": "user", "content": content}]}
    elif session is not None:
        kwargs = {"input": [{"role": "user", "content": user}]}
    if session is not None:
        kwargs["previous_response_id"] = session
    model = orch.settings.openai_vision_model if images else orch.settings.openai_planner_model
    r = await client(orch).responses.create(
        model=model, instructions=system,
        text={"format": {"type": "json_schema", "name": name, "strict": True, "schema": schema_}},
        **kwargs)
    return json.loads(r.output_text), r.id


async def _stream_turn(orch: Orchestrator, st: WorkerState, n: int, **kwargs):
    """One streamed model turn → final Response. Emits thoughts and live code typing."""
    api = client(orch)
    texts: dict[str, str] = {}
    fn_names: dict[int, str] = {}
    fn_args: dict[int, str] = {}
    thr_text, thr_code = Throttle(0.25), Throttle(0.4)
    final = None
    stream = await api.responses.create(stream=True, **kwargs)
    async for ev in stream:
        et = ev.type
        if et == "response.output_item.added" and getattr(ev.item, "type", "") == "function_call":
            fn_names[ev.output_index] = ev.item.name
            fn_args[ev.output_index] = ""
        elif et == "response.function_call_arguments.delta":
            fn_args[ev.output_index] = fn_args.get(ev.output_index, "") + ev.delta
            if fn_names.get(ev.output_index) == "write_part":  # decode first: an empty chunk must not use the slot
                partial = partial_content(fn_args[ev.output_index])
                if partial and thr_code.ready():
                    orch.emit_code_typing(st, partial)
        elif et in ("response.output_text.delta", "response.reasoning_summary_text.delta"):
            kind = "message" if et == "response.output_text.delta" else "reasoning"
            tid = f"{st.task.agent_id}-{n}-{kind}-{ev.output_index}"
            texts[tid] = texts.get(tid, "") + ev.delta
            if thr_text.ready():
                orch.emit_thought(st, tid, kind, texts[tid], False)
        elif et == "response.completed":
            final = ev.response
        elif et in ("response.failed", "error"):
            raise RuntimeError(f"OpenAI stream error: {getattr(ev, 'response', ev)}")
    for tid, text in texts.items():
        kind = "reasoning" if "-reasoning-" in tid else "message"
        orch.emit_thought(st, tid, kind, text, True)
    if final is None:
        raise RuntimeError("OpenAI stream ended without response.completed")
    return final


async def run_openai_worker(orch: Orchestrator, st: WorkerState, task_prompt: str,
                            resume: Any = None) -> None:
    t = st.task
    kwargs = {"model": orch.settings.openai_worker_model, "instructions": worker_system(t.part),
              "tools": TOOLS, "reasoning": {"summary": "auto"}}
    if resume:  # continue the agent's own earlier conversation
        r = await _stream_turn(orch, st, 0, input=[{"role": "user", "content": task_prompt}],
                               previous_response_id=resume, **kwargs)
    else:
        r = await _stream_turn(orch, st, 0, input=task_prompt, **kwargs)
    st.conversation = r.id
    tokens_in = tokens_out = 0
    turn = 0
    for turn in range(1, MAX_TURNS + 1):
        tokens_in += r.usage.input_tokens if r.usage else 0
        tokens_out += r.usage.output_tokens if r.usage else 0
        calls = [o for o in r.output if o.type == "function_call"]
        text = (r.output_text or "").strip()
        if text:
            orch.log(text, t.agent_id)
            st.last_text = text  # shown with a sign-off request
        if not calls:
            await orch.review_messages(st)
            msgs = orch.take_inbox(st)
            if not msgs:  # done, unless the human said something in the meantime
                note = await orch.before_finish(st)  # automatic visual review (DESIGN §6.2)
                if not note:
                    break
                msgs = [{"role": "user", "content": note}]
            r = await _stream_turn(orch, st, turn, input=msgs, previous_response_id=r.id,
                                   **kwargs)
            st.conversation = r.id
            continue
        outputs = []
        for c in calls:
            try:
                args = json.loads(c.arguments or "{}")
            except json.JSONDecodeError:
                args = None
            result, _ = await run_tool(orch, st, c.call_id, c.name, args)
            outputs.append({"type": "function_call_output", "call_id": c.call_id,
                            "output": result})
        await orch.review_messages(st)
        r = await _stream_turn(orch, st, turn, input=outputs + orch.take_inbox(st),
                               previous_response_id=r.id, **kwargs)
        st.conversation = r.id
    orch.log(f"finished: {turn} turns, {tokens_in} in / {tokens_out} out tokens "
             f"({orch.settings.openai_worker_model})", t.agent_id)


__all__ = ["TOOLS", "client", "run_openai_worker", "structured"]
