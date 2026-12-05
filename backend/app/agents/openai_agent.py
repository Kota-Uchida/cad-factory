"""OpenAI (GPT) planner + worker loop — the default provider (LLM_PROVIDER=openai).

Same behaviour as the Claude Agent SDK path in orchestrator.py, implemented as a plain
function-calling loop on the Responses API. Workers get no generic file-write tool: they
change their part only through ``write_part`` / ``edit_part``, which can touch nothing but
``parts/<part>.py`` (the guard is applied anyway).
"""

from __future__ import annotations

import json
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
        if st.checks:
            from ..models.events import AgentStatus

            st.status = AgentStatus.modelling
            orch.agent_update(st)
        return f"saved parts/{t.part}.py ({own.stat().st_size} bytes)"
    if name == "build_and_check":
        return await orch.check(st)
    return f"ERROR: unknown tool {name}"


async def run_openai_worker(orch: Orchestrator, st: WorkerState, task_prompt: str) -> None:
    t = st.task
    api = client(orch)
    kwargs = {"model": orch.settings.openai_worker_model, "instructions": worker_system(t.part),
                  "tools": TOOLS}
    r = await api.responses.create(input=task_prompt, **kwargs)
    tokens_in = tokens_out = 0
    for turn in range(MAX_TURNS):
        tokens_in += r.usage.input_tokens if r.usage else 0
        tokens_out += r.usage.output_tokens if r.usage else 0
        calls = [o for o in r.output if o.type == "function_call"]
        text = (r.output_text or "").strip()
        if text:
            orch.log(text, t.agent_id)
        if not calls:
            break
        outputs = []
        for c in calls:
            try:
                args = json.loads(c.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            orch.log(f"→ {c.name} {json.dumps(args)[:160]}", t.agent_id, "debug")
            try:
                result = await _call(orch, st, c.name, args)
            except Exception as e:  # noqa: BLE001 — report tool errors back to the model
                result = f"ERROR in {c.name}: {type(e).__name__}: {e}"
            outputs.append({"type": "function_call_output", "call_id": c.call_id,
                            "output": result})
        r = await api.responses.create(input=outputs, previous_response_id=r.id, **kwargs)
    orch.log(f"finished: {turn + 1} turns, {tokens_in} in / {tokens_out} out tokens "
             f"({orch.settings.openai_worker_model})", t.agent_id)


__all__ = ["plan_openai", "run_openai_worker"]
