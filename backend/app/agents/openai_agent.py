"""OpenAI (GPT) planner + worker loop — the default provider (LLM_PROVIDER=openai).

Same behaviour as the Claude Agent SDK path in orchestrator.py, implemented as a plain
function-calling loop on the Responses API. Workers get no generic file-write tool: they
change their part only through ``write_part`` / ``edit_part``, which can touch nothing but
``parts/<part>.py`` (the guard is applied anyway).
"""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

from openai import AsyncOpenAI

from .guard import GuardPolicy, check
from .prompts import PLANNER_SCHEMA, PLANNER_SYSTEM, worker_system

if TYPE_CHECKING:
    from .orchestrator import Orchestrator, WorkerState

MAX_TURNS = 40
_client: AsyncOpenAI | None = None


def client(orch: Orchestrator) -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI(api_key=orch.settings.openai_api_key or None)
    return _client


def _fn(name: str, description: str, props: dict, required: list[str] | None = None) -> dict:
    return {"type": "function", "name": name, "description": description, "strict": True,
            "parameters": {"type": "object", "properties": props,
                           "required": required if required is not None else list(props),
                           "additionalProperties": False}}


TOOLS = [
    _fn("report_progress", "Tell the human what you are doing now and your plan. Call first "
        "with a 3-5 item plan, then whenever you start a new step.",
        {"step": {"type": "string"},
         "plan": {"type": "array", "items": {
             "type": "object", "additionalProperties": False, "required": ["text", "state"],
             "properties": {"text": {"type": "string"},
                            "state": {"type": "string", "enum": ["pending", "active", "done"]}}}}}),
    _fn("list_parts", "All parts with owner, bbox, material; interfaces; keep-outs.", {}),
    _fn("read_spec", "Read one spec note (frontmatter + body) by id.",
        {"note_id": {"type": "string"}}),
    _fn("search_spec", "Keyword search over spec notes.", {"query": {"type": "string"}}),
    _fn("read_file", "Read a file in the workspace (e.g. parts/<part>.py, lib/shapes.py).",
        {"path": {"type": "string"}}),
    _fn("write_part", "Replace the whole content of YOUR part script parts/<part>.py.",
        {"content": {"type": "string"}}),
    _fn("edit_part", "Replace one exact, unique snippet in YOUR part script.",
        {"old": {"type": "string"}, "new": {"type": "string"}}),
    _fn("build_and_check", "Build your part in a subprocess and run the verification gate "
        "against all other parts. Call after every edit.", {}),
]

PLAN_FORMAT = {"format": {"type": "json_schema", "name": "plan", "strict": True,
                          "schema": PLANNER_SCHEMA}}


async def plan_openai(orch: Orchestrator, user: str) -> dict:
    r = await client(orch).responses.create(
        model=orch.settings.openai_planner_model, instructions=PLANNER_SYSTEM, input=user,
        text=PLAN_FORMAT,
    )
    return json.loads(r.output_text)


def _read_file(orch: Orchestrator, path: str) -> str:
    ws = orch.ws.resolve()
    target = (ws / path).resolve()
    if ws != target and ws not in target.parents:
        return f"ERROR: {path} is outside the workspace"
    if not target.is_file():
        return f"ERROR: {path} does not exist"
    return target.read_text(encoding="utf-8")[:60000]


async def _call(orch: Orchestrator, st: WorkerState, name: str, args: dict) -> str:
    t = st.task
    own = orch.ws / "parts" / f"{t.part}.py"
    if name == "report_progress":
        return orch.report_progress(st, args)
    if name == "list_parts":
        return orch.assembly_summary()
    if name == "read_spec":
        try:
            return orch.store.get(args["note_id"]).text()
        except KeyError as e:
            return str(e)
    if name == "search_spec":
        hits = orch.store.search(args["query"])
        return "\n".join(f"{i}: {s}" for i, _, s in hits) or "no matches"
    if name == "read_file":
        return _read_file(orch, args["path"])
    if name in ("write_part", "edit_part"):
        reason = check("Write", {"file_path": str(own)}, GuardPolicy(orch.ws, t.agent_id, t.part))
        if reason:
            return f"DENIED: {reason}"
        if name == "write_part":
            own.write_text(args["content"], encoding="utf-8")
        else:
            src = own.read_text(encoding="utf-8") if own.exists() else ""
            n = src.count(args["old"])
            if n != 1:
                return f"ERROR: the snippet occurs {n} times; it must occur exactly once"
            own.write_text(src.replace(args["old"], args["new"]), encoding="utf-8")
        orch.on_saved(st)  # code + diff event, preview build in the background
        return f"saved parts/{t.part}.py ({own.stat().st_size} bytes)"
    if name == "build_and_check":
        return await orch.check(st)
    return f"ERROR: unknown tool {name}"


def _args_summary(name: str, args: dict) -> str:
    if name == "write_part":
        return f"{args.get('content', '').count(chr(10)) + 1} lines"
    if name == "edit_part":
        return f"replace {len(args.get('old', ''))} → {len(args.get('new', ''))} chars"
    if name == "report_progress":
        return args.get("step", "")
    return ", ".join(f"{k}={v}" for k, v in args.items())[:120]


def _result_summary(result: str) -> str:
    return result.strip().splitlines()[0][:160] if result.strip() else ""


def _partial_content(raw: str) -> str | None:
    """Best-effort decode of a streaming ``{"content": "..."`` arguments prefix."""
    i = raw.find('"content"')
    if i < 0:
        return None
    j = raw.find('"', raw.find(":", i) + 1)
    if j < 0:
        return None
    body = raw[j + 1:]
    body = body.removesuffix('"}')
    for cut in range(7):  # drop a trailing half escape sequence
        try:
            return json.loads('"' + (body[:-cut] if cut else body) + '"')
        except json.JSONDecodeError:
            continue
    return None


class _Throttle:
    def __init__(self, interval: float) -> None:
        self.interval, self.last = interval, 0.0

    def ready(self) -> bool:
        now = time.monotonic()
        if now - self.last >= self.interval:
            self.last = now
            return True
        return False


async def _stream_turn(orch: Orchestrator, st: WorkerState, n: int, **kwargs):
    """One streamed model turn → final Response. Emits thoughts and live code typing."""
    api = client(orch)
    texts: dict[str, str] = {}
    fn_names: dict[int, str] = {}
    fn_args: dict[int, str] = {}
    thr_text, thr_code = _Throttle(0.25), _Throttle(0.4)
    final = None
    stream = await api.responses.create(stream=True, **kwargs)
    async for ev in stream:
        et = ev.type
        if et == "response.output_item.added" and getattr(ev.item, "type", "") == "function_call":
            fn_names[ev.output_index] = ev.item.name
            fn_args[ev.output_index] = ""
        elif et == "response.function_call_arguments.delta":
            fn_args[ev.output_index] = fn_args.get(ev.output_index, "") + ev.delta
            if fn_names.get(ev.output_index) == "write_part" and thr_code.ready():
                partial = _partial_content(fn_args[ev.output_index])
                if partial:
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
                            resume_id: str | None = None) -> None:
    t = st.task
    kwargs = {"model": orch.settings.openai_worker_model, "instructions": worker_system(t.part),
                  "tools": TOOLS, "reasoning": {"summary": "auto"}}
    if resume_id:  # continue the agent's own earlier conversation
        r = await _stream_turn(orch, st, 0, input=[{"role": "user", "content": task_prompt}],
                               previous_response_id=resume_id, **kwargs)
    else:
        r = await _stream_turn(orch, st, 0, input=task_prompt, **kwargs)
    st.response_id = r.id
    tokens_in = tokens_out = 0
    turn = 0
    for turn in range(1, MAX_TURNS + 1):
        tokens_in += r.usage.input_tokens if r.usage else 0
        tokens_out += r.usage.output_tokens if r.usage else 0
        calls = [o for o in r.output if o.type == "function_call"]
        text = (r.output_text or "").strip()
        if text:
            orch.log(text, t.agent_id)
        if not calls:
            await orch.review_messages(st)
            msgs = orch.take_inbox(st)
            if not msgs:  # done, unless the human said something in the meantime
                break
            r = await _stream_turn(orch, st, turn, input=msgs, previous_response_id=r.id,
                                   **kwargs)
            st.response_id = r.id
            continue
        outputs = []
        for c in calls:
            try:
                args = json.loads(c.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            orch.emit_tool(st, c.call_id, c.name, "started", _args_summary(c.name, args))
            t0 = time.perf_counter()
            try:
                result = await _call(orch, st, c.name, args)
                bad = result.startswith(("ERROR", "DENIED", "BUILD FAILED", "GATE FAILED"))
            except Exception as e:  # noqa: BLE001 — report tool errors back to the model
                result, bad = f"ERROR in {c.name}: {type(e).__name__}: {e}", True
            orch.emit_tool(st, c.call_id, c.name, "error" if bad else "ok",
                           _result_summary(result), (time.perf_counter() - t0) * 1000)
            outputs.append({"type": "function_call_output", "call_id": c.call_id,
                            "output": result})
        await orch.review_messages(st)
        r = await _stream_turn(orch, st, turn, input=outputs + orch.take_inbox(st),
                               previous_response_id=r.id, **kwargs)
        st.response_id = r.id
    orch.log(f"finished: {turn} turns, {tokens_in} in / {tokens_out} out tokens "
             f"({orch.settings.openai_worker_model})", t.agent_id)


__all__ = ["plan_openai", "run_openai_worker"]
