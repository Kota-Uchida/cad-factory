"""The CAD worker's tools, shared by every LLM provider.

A provider module (``openai_agent``, ``anthropic_agent``) turns ``TOOL_SPECS`` into its API's
tool format, runs the model loop, and calls ``call_tool`` for each tool call. Workers get no
generic file-write tool: they change their part only through ``write_part`` / ``edit_part``,
which can touch nothing but ``parts/<part>.py`` (the guard is applied anyway).
"""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

from .guard import GuardPolicy, check

if TYPE_CHECKING:
    from .orchestrator import Orchestrator, WorkerState

MAX_TURNS = 40

_PLAN_ITEM = {"type": "object", "additionalProperties": False, "required": ["text", "state"],
              "properties": {"text": {"type": "string"},
                             "state": {"type": "string", "enum": ["pending", "active", "done"]}}}

# name -> (description, properties); every property is required (strict schemas)
TOOL_SPECS: dict[str, tuple[str, dict]] = {
    "report_progress": (("Tell the human what you are doing now and your plan. Call first with a "
                        "3-5 item plan, then whenever you start a new step."),
                        {"step": {"type": "string"},
                         "plan": {"type": "array", "items": _PLAN_ITEM}}),
    "list_parts": ("All parts with owner, bbox, material; interfaces; keep-outs.", {}),
    "read_spec": ("Read one spec note (frontmatter + body) by id.",
                  {"note_id": {"type": "string"}}),
    "search_spec": ("Keyword search over spec notes.", {"query": {"type": "string"}}),
    "read_file": ("Read a file in the workspace (e.g. parts/<part>.py, lib/shapes.py).",
                  {"path": {"type": "string"}}),
    "write_part": ("Replace the whole content of YOUR part script parts/<part>.py.",
                   {"content": {"type": "string"}}),
    "edit_part": ("Replace one exact, unique snippet in YOUR part script.",
                  {"old": {"type": "string"}, "new": {"type": "string"}}),
    "build_and_check": (("Build your part in a subprocess and run the verification gate against "
                        "all other parts. Call after every edit. When the gate passes it also "
                        "returns advisory engineering checks of your part (floating, thin walls, "
                        "print overhangs, tip-over) with suggested fixes."), {}),
    "visual_review": (("Have a vision model look at your last passing build in the assembly "
                       "(an overview and three close-ups) and say whether it makes sense for "
                       "its task and looks natural, with concrete suggestions. Call it when "
                       "your part is complete and passes; at most twice per run."), {}),
}


# keys a model may leave out (OpenAI strict mode still requires every key, so it sends them)
OPTIONAL = {"report_progress": {"plan"}}


def schema(props: dict, name: str = "", strict: bool = True) -> dict:
    required = list(props) if strict else [k for k in props if k not in OPTIONAL.get(name, ())]
    return {"type": "object", "properties": props, "required": required,
            "additionalProperties": False}


def valid_args(name: str, args) -> bool:
    """Arguments match the tool's schema (top level): required keys present, types right."""
    if not isinstance(args, dict) or name not in TOOL_SPECS:
        return False
    py = {"string": str, "array": list, "object": dict}
    for k, p in TOOL_SPECS[name][1].items():
        if k not in args and k in OPTIONAL.get(name, ()):
            continue
        if not isinstance(args.get(k), py[p["type"]]):
            return False
    return True


def _read_file(orch: Orchestrator, path: str) -> str:
    ws = orch.ws.resolve()
    target = (ws / path).resolve()
    if ws != target and ws not in target.parents:
        return f"ERROR: {path} is outside the workspace"
    if not target.is_file():
        return f"ERROR: {path} does not exist"
    return target.read_text(encoding="utf-8")[:60000]


async def call_tool(orch: Orchestrator, st: WorkerState, name: str, args: dict) -> str:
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
    if name == "visual_review":
        return await orch.visual_review(st)
    return f"ERROR: unknown tool {name}"


def failed(result: str) -> bool:
    return result.startswith(("ERROR", "DENIED", "BUILD FAILED", "GATE FAILED"))


async def run_tool(orch: Orchestrator, st: WorkerState, call_id: str, name: str,
                   args) -> tuple[str, bool]:
    """Run one tool call with UI events; returns (result text, is_error)."""
    orch.emit_tool(st, call_id, name, "started", args_summary(name, args))
    t0 = time.perf_counter()
    if not valid_args(name, args):
        result, bad = (f"ERROR: invalid arguments for {name}: expected "
                       f"{json.dumps(schema(TOOL_SPECS.get(name, ('', {}))[1]))}"), True
    else:
        try:
            result = await call_tool(orch, st, name, args)
            bad = failed(result)
        except Exception as e:  # noqa: BLE001 — report tool errors back to the model
            result, bad = f"ERROR in {name}: {type(e).__name__}: {e}", True
    orch.emit_tool(st, call_id, name, "error" if bad else "ok", result_summary(result),
                   (time.perf_counter() - t0) * 1000)
    return result, bad


def args_summary(name: str, args) -> str:
    if not isinstance(args, dict):
        return ""
    if name == "write_part":
        return f"{str(args.get('content', '')).count(chr(10)) + 1} lines"
    if name == "edit_part":
        return f"replace {len(str(args.get('old', '')))} → {len(str(args.get('new', '')))} chars"
    if name == "report_progress":
        return str(args.get("step", ""))
    return ", ".join(f"{k}={v}" for k, v in args.items())[:120]


def result_summary(result: str) -> str:
    return result.strip().splitlines()[0][:160] if result.strip() else ""


def partial_content(raw: str) -> str | None:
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


class Throttle:
    def __init__(self, interval: float) -> None:
        self.interval, self.last = interval, 0.0

    def ready(self) -> bool:
        now = time.monotonic()
        if now - self.last >= self.interval:
            self.last = now
            return True
        return False
