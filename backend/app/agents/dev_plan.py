"""The plan agent (DESIGN §5.5): from the confirmed product brief to a development plan.

- ``chat``: the user talks to the plan agent; it drafts (or revises) the plan as ordered
  stages, each one run of the CAD agents. The user confirms the draft; only then is it
  written to ``spec/plan.md`` (``Orchestrator.write_plan``).
- ``revise``: after a stage has run, the agent checks whether the remaining stages still fit
  the result and adjusts them (done stages never change).
- ``stage_request``: a stage as the request text for a normal run (design review, planner,
  agents, gate), so stages get no special path through the orchestrator.
The plan has no geometry, so it never invalidates the CAD build cache.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import yaml

from .brief import brief_prompt_text

if TYPE_CHECKING:
    from .orchestrator import Orchestrator

STAGE_FIELDS = ["id", "title", "goal", "parts", "depends_on", "principles", "acceptance"]
STAGE_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": STAGE_FIELDS,
    "properties": {
        "id": {"type": "string"}, "title": {"type": "string"}, "goal": {"type": "string"},
        "parts": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["part", "action", "what"],
            "properties": {"part": {"type": "string"},
                           "action": {"type": "string", "enum": ["add", "edit"]},
                           "what": {"type": "string"}}}},
        "depends_on": {"type": "array", "items": {"type": "string"}},
        "principles": {"type": "array", "items": {"type": "string"}},
        "acceptance": {"type": "array", "items": {"type": "string"}},
    },
}
PLAN_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["summary", "stages"],
    "properties": {"summary": {"type": "string"},
                   "stages": {"type": "array", "items": STAGE_SCHEMA}},
}
CHAT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["reply", "questions", "draft", "ready", "changes"],
    "properties": {
        "reply": {"type": "string"},
        "questions": {"type": "array", "items": {"type": "string"}},
        "draft": {"anyOf": [PLAN_SCHEMA, {"type": "null"}]},
        "ready": {"type": "boolean"},
        "changes": {"type": "array", "items": {"type": "string"}},
    },
}
REVISE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["changes", "summary", "remaining"],
    "properties": {
        "changes": {"type": "array", "items": {"type": "string"}},
        "summary": {"type": "string"},
        "remaining": {"type": "array", "items": STAGE_SCHEMA},
    },
}

RULES = """\
A stage is ONE run of the CAD agents: at most {max_parts} parts, added or edited in parallel,
that make sense to check together. Usually 3-6 stages in total.
Order the stages so that what other parts attach to or depend on comes first (mounts, power,
electronics), enclosures and covers after what they enclose, and refinements (cooling, cable
routing, appearance) last. A stage may only depend on earlier stages.
For each stage give: id (S1, S2, ...), title, goal (what the product can do afterwards),
parts (action "add" for a new part, "edit" for an existing one, and concretely what to do,
with sizes when the brief or the assembly gives them; state intent and limits rather than an
exact outline, and name the bought items each part carries), depends_on (stage ids), principles
(ids of the brief principles the stage serves) and 2-4 acceptance criteria that can be
checked on the model (e.g. "the battery lifts out from the top without tools", "no clash;
every screw reachable").
Part ids are snake_case without "__". Edit existing parts by their exact id. Do not plan the
template parts (chassis, wheels, hubs) unless the brief requires changing them.
"""

CHAT_SYSTEM = """\
You are the development planner of a CAD team that builds a hardware product on a wheeled
robot chassis. The product brief (design intent and principles) is agreed with the user. You
turn it into a development plan: ordered stages from the current assembly to the product.

""" + RULES + """
How to talk:
- Draft directly (ready=true) when the brief is clear enough. Ask at most 2 short questions
  only when the brief leaves open a decision that changes the plan; you may still give a
  draft with ready=false.
- When a plan exists, apply the user's change and keep everything else. Stages that are done
  must stay exactly as they are (same id and content). List what you changed in `changes`.
- When the brief changed since the plan was made, update the stages that no longer fit it.
- `reply` is what you say to the user (1-3 sentences).
"""

REVISE_SYSTEM = """\
You keep a CAD team's development plan up to date. A stage has just run. Look at its outcome,
the current assembly and changes made outside the plan, and decide whether the REMAINING
stages still fit: a part may have ended up somewhere else, a failed stage may need to be
split or simplified, or a new need may have appeared.

""" + RULES + """
Return the full list of remaining (not done) stages in `remaining`. Keep their ids where the
stage is the same. If the plan still fits, return them unchanged and changes=[]: do not
rewrite for style. Never include or change done stages.
"""


def plan_fields(plan: dict) -> dict:
    """The plan as stored: summary, stages (with progress) and off-plan runs."""
    return {"summary": plan.get("summary", ""), "stages": plan.get("stages", []),
            "off_plan": plan.get("off_plan", [])}


def plan_note_text(plan: dict, rev: int, brief_rev: int) -> str:
    fm = {"id": "plan", "kind": "plan", "rev": rev, "brief_rev": brief_rev, **plan_fields(plan)}
    mark = {"done": "✅", "failed": "⚠️"}
    lines = ["# Development plan", "", plan.get("summary", ""), ""]
    for s in plan.get("stages", []):
        lines += [f"## {mark.get(s.get('status', 'todo'), '⬜')} {s['id']} {s['title']}", "",
                  f"**Goal.** {s['goal']}", ""]
        lines += [f"- {p['action']} `{p['part']}`: {p['what']}" for p in s.get("parts", [])]
        if s.get("depends_on"):
            lines += ["", f"After: {', '.join(s['depends_on'])}."]
        if s.get("principles"):
            lines += [f"Serves: {', '.join(s['principles'])}."]
        lines += ["", "Done when:"] + [f"- {a}" for a in s.get("acceptance", [])]
        if s.get("result"):
            lines += ["", f"_Last run {s.get('run_id')}: {s['result']}_"]
        lines.append("")
    if plan.get("off_plan"):
        lines += ["## Changes outside the plan", ""]
        lines += [f"- {o['run_id']}: {o['request']}" for o in plan["off_plan"]]
    fm_text = yaml.safe_dump(fm, sort_keys=False, allow_unicode=True, width=100)
    return f"---\n{fm_text}---\n" + "\n".join(lines).rstrip() + "\n"


def plan_prompt_text(plan: dict | None) -> str:
    """Compact form for the plan agent and the run planner."""
    if not plan:
        return ""
    lines = [f"DEVELOPMENT PLAN: {plan.get('summary', '')}"]
    for s in plan.get("stages", []):
        parts = "; ".join(f"{p['action']} {p['part']}: {p['what']}" for p in s.get("parts", []))
        after = f" (after {', '.join(s['depends_on'])})" if s.get("depends_on") else ""
        result = f" — last run: {s['result']}" if s.get("result") else ""
        lines.append(f"- {s['id']} [{s.get('status', 'todo')}] {s['title']}{after}: {s['goal']}"
                     f" | parts: {parts} | done when: {'; '.join(s.get('acceptance', []))}"
                     f"{result}")
    if plan.get("off_plan"):
        lines.append("Changes made outside the plan: "
                     + "; ".join(o["request"] for o in plan["off_plan"]))
    return "\n".join(lines)


def stage_request(stage: dict) -> str:
    """A stage as the request of a normal run."""
    lines = [f"Development plan, stage {stage['id']}: {stage['title']}.",
             f"Goal: {stage['goal']}", "Parts:"]
    lines += [f"- {p['action']} {p['part']}: {p['what']}" for p in stage.get("parts", [])]
    if stage.get("acceptance"):
        lines += ["Done when:"] + [f"- {a}" for a in stage["acceptance"]]
    return "\n".join(lines)


def merge_progress(new_stages: list[dict], old_stages: list[dict]) -> list[dict]:
    """Done stages keep their content and progress; others keep their last run's result."""
    old = {s["id"]: s for s in old_stages}
    out = []
    for s in new_stages:
        prev = old.get(s["id"])
        if prev and prev.get("status") == "done":
            out.append(prev)
            continue
        s = {k: s[k] for k in STAGE_FIELDS if k in s}
        s.update(status=prev.get("status", "todo") if prev else "todo",
                 run_id=prev.get("run_id") if prev else None,
                 result=prev.get("result", "") if prev else "")
        out.append(s)
    # a done stage the draft dropped is history: keep it, in front of the new stages
    kept = [s for s in old_stages if s.get("status") == "done" and s["id"] not in
            {x["id"] for x in out}]
    return kept + out


def _context(orch: Orchestrator) -> str:
    plan = orch.dev_plan()
    parts = [brief_prompt_text(orch.brief()), "", "Current assembly:", orch.assembly_summary()]
    if plan:
        parts += ["", "Current plan (status per stage):", plan_prompt_text(plan)]
        if orch.plan_state().stale:
            parts += ["", "NOTE: the brief changed after this plan was made."]
    return "\n".join(parts)


async def chat(orch: Orchestrator, message: str, restart: bool) -> dict:
    """One turn with the plan agent. Keeps the conversation server-side."""
    if orch.provider == "mock":
        from .demo import mock

        return await mock.plan_chat(orch, message)
    from . import llm

    if restart or orch.plan_session is None:
        user, session = f"{_context(orch)}\n\nUser: {message}", None
    else:
        user, session = message, orch.plan_session
    system = CHAT_SYSTEM.replace("{max_parts}", str(orch.settings.max_parallel_agents))
    data, orch.plan_session = await llm.structured(orch, system=system, user=user,
                                                   schema=CHAT_SCHEMA, name="plan_chat",
                                                   session=session)
    return data


async def revise(orch: Orchestrator, stage: dict, outcome: str) -> dict[str, Any]:
    """After a stage's run: {"changes", "summary", "remaining"} (remaining = not done)."""
    if orch.provider == "mock":
        return {"changes": [], "summary": "", "remaining": []}
    from . import llm

    user = (f"{_context(orch)}\n\nStage that just ran: {stage['id']} {stage['title']}\n"
            f"Outcome: {outcome}\nRemaining stages (JSON): "
            + json.dumps([s for s in orch.dev_plan()["stages"] if s.get("status") != "done"],
                         ensure_ascii=False))
    system = REVISE_SYSTEM.replace("{max_parts}", str(orch.settings.max_parallel_agents))
    data, _ = await llm.structured(orch, system=system, user=user, schema=REVISE_SCHEMA,
                                   name="plan_revise")
    return data
