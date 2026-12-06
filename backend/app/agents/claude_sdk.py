"""Claude Agent SDK planner + worker (LLM_PROVIDER=anthropic, the fallback provider).

Same behaviour as ``openai_agent``: the planner returns PLANNER_SCHEMA JSON, the worker edits
only parts/<part>.py (guard hook) and checks its work with the orchestrator's CAD tools.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    HookMatcher,
    ResultMessage,
    TextBlock,
    ToolUseBlock,
    create_sdk_mcp_server,
    query,
    tool,
)

from ..models.events import AgentStatus
from .guard import GuardPolicy, make_hook
from .prompts import PLANNER_SCHEMA, PLANNER_SYSTEM, worker_system

if TYPE_CHECKING:
    from .orchestrator import Orchestrator, WorkerState

WORKER_TOOLS = ["Read", "Write", "Edit", "Glob", "Grep"]
CAD_TOOLS = ["report_progress", "list_parts", "read_spec", "search_spec", "build_and_check"]


def _env(orch: Orchestrator) -> dict[str, str]:
    key = orch.settings.anthropic_api_key
    return {"ANTHROPIC_API_KEY": key} if key else {}


async def plan_claude(orch: Orchestrator, user: str) -> dict | None:
    opts = ClaudeAgentOptions(
        model=orch.settings.claude_orchestrator_model, system_prompt=PLANNER_SYSTEM,
        tools=[], setting_sources=[], max_turns=4, env=_env(orch),
        output_format={"type": "json_schema", "schema": PLANNER_SCHEMA},
    )
    data = None
    async for m in query(prompt=user, options=opts):
        if isinstance(m, ResultMessage):
            data = m.structured_output
            if data is None and m.result:
                text = m.result.strip().removeprefix("```json").removesuffix("```")
                data = json.loads(text)
    return data


def _cad_server(orch: Orchestrator, st: WorkerState):
    t = st.task

    def text(s: str) -> dict:
        return {"content": [{"type": "text", "text": s}]}

    @tool("report_progress", "Tell the human what you are doing now and your plan. "
          "plan items: {text, state: pending|active|done}.",
          {"type": "object", "properties": {
              "step": {"type": "string"},
              "plan": {"type": "array", "items": {"type": "object", "properties": {
                  "text": {"type": "string"},
                  "state": {"type": "string", "enum": ["pending", "active", "done"]}},
                  "required": ["text", "state"]}}},
           "required": ["step"]})
    async def report_progress(args):
        return text(orch.report_progress(st, args))

    @tool("list_parts", "All parts with owner, bbox, material; interfaces; keep-outs.", {})
    async def list_parts(args):
        return text(orch.assembly_summary())

    @tool("read_spec", "Read one spec note (frontmatter + body) by id.", {"note_id": str})
    async def read_spec(args):
        try:
            return text(orch.store.get(args["note_id"]).text())
        except KeyError as e:
            return text(str(e))

    @tool("search_spec", "Keyword search over spec notes.", {"query": str})
    async def search_spec(args):
        hits = orch.store.search(args["query"])
        return text("\n".join(f"{i}: {s}" for i, _, s in hits) or "no matches")

    @tool("build_and_check", f"Build parts/{t.part}.py and run the verification gate "
          "against all other parts. Call after every edit.", {})
    async def build_and_check(args):
        return text(await orch.check(st))

    return create_sdk_mcp_server("cad", tools=[report_progress, list_parts, read_spec,
                                               search_spec, build_and_check])


async def run_claude_worker(orch: Orchestrator, st: WorkerState, task_prompt: str) -> None:
    t = st.task
    policy = GuardPolicy(orch.ws, t.agent_id, t.part)
    opts = ClaudeAgentOptions(
        model=orch.settings.claude_worker_model, cwd=str(orch.ws),
        system_prompt=worker_system(t.part),
        mcp_servers={"cad": _cad_server(orch, st)},
        tools=WORKER_TOOLS,
        allowed_tools=[*WORKER_TOOLS, *(f"mcp__cad__{n}" for n in CAD_TOOLS)],
        hooks={"PreToolUse": [HookMatcher(matcher="Write|Edit|MultiEdit|NotebookEdit",
                                          hooks=[make_hook(policy, lambda r: orch.log(
                                              f"guard: {r}", t.agent_id, "warning"))])]},
        setting_sources=[], permission_mode="acceptEdits", max_turns=40, env=_env(orch),
    )
    async for m in query(prompt=task_prompt, options=opts):
        if isinstance(m, AssistantMessage):
            for blk in m.content:
                if isinstance(blk, ToolUseBlock):
                    name = blk.name.removeprefix("mcp__cad__")
                    if name in ("Write", "Edit"):
                        st.status = AgentStatus.modelling if st.checks else st.status
                        orch.agent_update(st)
                    orch.log(f"→ {name} {json.dumps(blk.input)[:160]}", t.agent_id, "debug")
                elif isinstance(blk, TextBlock) and blk.text.strip():
                    orch.log(blk.text.strip(), t.agent_id)
        elif isinstance(m, ResultMessage):
            orch.log(f"finished: {m.subtype}, {m.num_turns} turns, "
                     f"${(m.total_cost_usd or 0):.3f}", t.agent_id)
