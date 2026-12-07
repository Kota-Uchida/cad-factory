"""Anthropic (Claude) provider (LLM_PROVIDER=anthropic), on the Messages API.

The same structured JSON calls and CAD worker loop as ``openai_agent.py``, with the same tools
(``tools.py``). A conversation handle is the message history itself (a list), kept
append-only: assistant turns go back unchanged, including thinking blocks.

- Adaptive thinking with readable summaries (shown as the agent's reasoning in the UI).
- Tool inputs stream as they are generated (``eager_input_streaming``), so ``write_part`` code
  appears while it is typed. The API does not validate streamed inputs: ``tools.run_tool``
  checks them against the schema before running anything.
- Server-side refusal fallbacks (``fallbacks: "default"``) for models that support them.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from anthropic import AsyncAnthropic

from .prompts import worker_system
from .tools import MAX_TURNS, TOOL_SPECS, Throttle, partial_content, run_tool, schema

if TYPE_CHECKING:
    from .orchestrator import Orchestrator, WorkerState

MAX_TOKENS = 64000
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# models that accept server-side `fallbacks: "default"`
FALLBACK_MODELS = ("claude-fable-5", "claude-mythos-5", "claude-opus-5", "claude-sonnet-5-5")
_client: AsyncAnthropic | None = None


def client(orch: Orchestrator) -> AsyncAnthropic:
    global _client
    if _client is None:
        _client = AsyncAnthropic(api_key=orch.settings.anthropic_api_key or None)
    return _client


TOOLS = [{"name": n, "description": d, "input_schema": schema(props, n, strict=False),
          "eager_input_streaming": True} for n, (d, props) in TOOL_SPECS.items()]


def _common(orch: Orchestrator, model: str) -> dict:
    kw: dict = {"model": model, "thinking": {"type": "adaptive", "display": "summarized"},
                "output_config": {"effort": orch.settings.claude_effort}}
    if model.startswith(FALLBACK_MODELS):
        kw |= {"betas": [FALLBACK_BETA], "fallbacks": "default"}
    return kw


def _append_user(messages: list, blocks: list) -> None:
    """Add user content; merges into a trailing user turn (e.g. after an interrupted run)."""
    if messages and messages[-1]["role"] == "user":
        prev = messages[-1]["content"]
        prev = [{"type": "text", "text": prev}] if isinstance(prev, str) else list(prev)
        messages[-1] = {"role": "user", "content": prev + blocks}
    else:
        messages.append({"role": "user", "content": blocks})


def _text(content) -> str:
    return "\n".join(b.text for b in content if b.type == "text").strip()


def image_block(data_url: str) -> dict:
    """A data URL (image/png or image/jpeg) as a Messages API image block."""
    head, _, data = data_url.partition(",")
    media_type = head.removeprefix("data:").removesuffix(";base64")
    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}}


async def structured(orch: Orchestrator, *, system: str, user: str, schema_: dict, name: str,
                     session: Any = None, images: list[str] | None = None) -> tuple[dict, Any]:
    """One JSON-schema-constrained answer; ``session`` is the earlier message history;
    ``images`` are data URLs shown after the text."""
    messages = list(session or [])
    _append_user(messages, [{"type": "text", "text": user}] + [image_block(u) for u in images or []])
    async with client(orch).beta.messages.stream(
            max_tokens=16000, system=system, messages=messages,
            **_common(orch, orch.settings.claude_orchestrator_model)
            | {"output_config": {"effort": orch.settings.claude_effort,
                                 "format": {"type": "json_schema", "schema": schema_}}}) as s:
        r = await s.get_final_message()
    if r.stop_reason == "refusal":
        raise RuntimeError(f"Claude declined the {name} request")
    messages.append({"role": "assistant", "content": r.content})
    return json.loads(_text(r.content)), messages


async def _stream_turn(orch: Orchestrator, st: WorkerState, n: int, messages: list):
    """One streamed model turn → final message. Emits thoughts and live code typing."""
    texts: dict[str, str] = {}
    tool_names: dict[int, str] = {}
    tool_json: dict[int, str] = {}
    thr_text, thr_code = Throttle(0.25), Throttle(0.4)
    async with client(orch).beta.messages.stream(
            max_tokens=MAX_TOKENS, system=worker_system(st.task.part), tools=TOOLS,
            messages=messages, **_common(orch, orch.settings.claude_worker_model)) as stream:
        async for ev in stream:
            if ev.type == "content_block_start" and ev.content_block.type == "tool_use":
                tool_names[ev.index], tool_json[ev.index] = ev.content_block.name, ""
            elif ev.type == "content_block_delta":
                d = ev.delta
                if d.type == "input_json_delta":
                    tool_json[ev.index] = tool_json.get(ev.index, "") + d.partial_json
                    if tool_names.get(ev.index) == "write_part":  # decode first: an empty chunk must not use the slot
                        partial = partial_content(tool_json[ev.index])
                        if partial and thr_code.ready():
                            orch.emit_code_typing(st, partial)
                elif d.type in ("text_delta", "thinking_delta"):
                    kind = "message" if d.type == "text_delta" else "reasoning"
                    tid = f"{st.task.agent_id}-{n}-{kind}-{ev.index}"
                    texts[tid] = texts.get(tid, "") + (d.text if kind == "message" else d.thinking)
                    if thr_text.ready():
                        orch.emit_thought(st, tid, kind, texts[tid], False)
        final = await stream.get_final_message()
    for tid, text in texts.items():
        if text.strip():
            orch.emit_thought(st, tid, "reasoning" if "-reasoning-" in tid else "message",
                              text, True)
    return final


async def run_anthropic_worker(orch: Orchestrator, st: WorkerState, task_prompt: str,
                               resume: Any = None) -> None:
    t = st.task
    messages: list = list(resume) if resume else []  # continue the agent's own conversation
    _append_user(messages, [{"type": "text", "text": task_prompt}])
    st.conversation = messages
    tokens_in = tokens_out = bad_json = 0
    turn = 0
    while turn < MAX_TURNS:
        try:
            r = await _stream_turn(orch, st, turn, messages)
        except ValueError:  # tool input JSON the SDK could not parse: re-issue the turn
            bad_json += 1
            if bad_json > 2:
                raise
            continue
        bad_json = 0
        turn += 1
        tokens_in += r.usage.input_tokens
        tokens_out += r.usage.output_tokens
        messages.append({"role": "assistant", "content": r.content})
        if text := _text(r.content):
            orch.log(text, t.agent_id)
            st.last_text = text  # shown with a sign-off request
        if r.stop_reason == "refusal":
            orch.log("Claude declined to continue this task", t.agent_id, "warning")
            break
        calls = [b for b in r.content if b.type == "tool_use"]
        results = []
        for c in calls:
            if r.stop_reason == "max_tokens":  # a cut-off input parses as a partial object
                orch.emit_tool(st, c.id, c.name, "error", "input cut off (output limit)")
                results.append({"type": "tool_result", "tool_use_id": c.id, "is_error": True,
                                "content": "ERROR: your tool input was cut off by the output "
                                           "limit. Use smaller edits (edit_part)."})
                continue
            result, bad = await run_tool(orch, st, c.id, c.name, c.input)
            results.append({"type": "tool_result", "tool_use_id": c.id, "content": result,
                            "is_error": bad})
        await orch.review_messages(st)
        inbox = [{"type": "text", "text": m["content"]} for m in orch.take_inbox(st)]
        if not results and not inbox:
            note = await orch.before_finish(st)  # automatic visual review (DESIGN §6.2)
            if not note:
                break  # done, unless the human said something in the meantime
            inbox = [{"type": "text", "text": note}]
        _append_user(messages, results + inbox)  # tool results first, then human messages
    orch.log(f"finished: {turn} turns, {tokens_in} in / {tokens_out} out tokens "
             f"({orch.settings.claude_worker_model})", t.agent_id)


__all__ = ["TOOLS", "client", "run_anthropic_worker", "structured"]
