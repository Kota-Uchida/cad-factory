"""Product brief = the design intent agreed between the user and the AI (``spec/brief.md``).

- ``interview``: onboarding / editing chat. The AI asks follow-up questions until the use
  case, environment and priorities are clear, then drafts the brief (numbered principles).
  The human confirms the draft; only then is it written (``write_brief``).
- ``review``: before agents change the model, the request is judged against the brief.
  ``aligned`` → go; ``conflict`` / ``unclear`` → the run pauses and the human decides
  (use an alternative that keeps the intent, proceed anyway, edit the brief, cancel).
The brief has no geometry, so it never invalidates the CAD build cache.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import yaml

if TYPE_CHECKING:
    from .orchestrator import Orchestrator

BRIEF_FIELDS = ["product", "use_case", "environment", "users", "manufacturing", "priorities",
                "principles", "assumptions"]

PRINCIPLE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["id", "title", "rule", "why", "severity"],
    "properties": {"id": {"type": "string"}, "title": {"type": "string"},
                   "rule": {"type": "string"}, "why": {"type": "string"},
                   "severity": {"type": "string", "enum": ["critical", "guideline"]}},
}
BRIEF_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": BRIEF_FIELDS,
    "properties": {
        "product": {"type": "string"}, "use_case": {"type": "string"},
        "environment": {"type": "string"}, "users": {"type": "string"},
        "manufacturing": {"type": "string"},
        "priorities": {"type": "array", "items": {"type": "string"}},
        "principles": {"type": "array", "items": PRINCIPLE_SCHEMA},
        "assumptions": {"type": "array", "items": {"type": "string"}},
    },
}
CHAT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["reply", "questions", "draft", "ready", "changes"],
    "properties": {
        "reply": {"type": "string"},
        "questions": {"type": "array", "items": {"type": "string"}},
        "draft": {"anyOf": [BRIEF_SCHEMA, {"type": "null"}]},
        "ready": {"type": "boolean"},
        "changes": {"type": "array", "items": {"type": "string"}},
    },
}
REVIEW_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["verdict", "summary", "conflicts", "alternatives"],
    "properties": {
        "verdict": {"type": "string", "enum": ["aligned", "note", "conflict"]},
        "summary": {"type": "string"},
        "conflicts": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["principle_id", "principle", "explanation"],
            "properties": {"principle_id": {"type": "string"}, "principle": {"type": "string"},
                           "explanation": {"type": "string"}}}},
        "alternatives": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["title", "prompt"],
            "properties": {"title": {"type": "string"}, "prompt": {"type": "string"}}}},
    },
}

INTERVIEW_SYSTEM = """\
You help a user and a team of CAD agents agree on the DESIGN INTENT of a hardware product
before (or while) it is modelled. The product is built from a wheeled robot chassis.

Goal: a short product brief that lets anyone judge whether a design change is appropriate.
Cover: what the product is and does (use case), where it operates (indoor/outdoor, water,
dust, temperature, shocks), who uses / maintains it, how parts are made (3D printing,
aluminium, …), the priorities in order (e.g. robustness > weight > cost), and 4–8 concrete
DESIGN PRINCIPLES with ids P1, P2, … Each principle is a checkable rule ("Electronics
enclosures are splash-proof: no open holes facing up or forward") plus why it exists.
Give each principle a severity:
- "critical": a hard requirement whose violation makes the product fail or unsafe in its
  stated use (e.g. water/dust protection of electronics for outdoor use, battery safety,
  fit to the chassis interfaces). Usually only 1–3 principles are critical.
- "guideline": a preference or good practice (weight, cost, appearance, print orientation).
When the user asks to make a principle stricter or looser, change its severity accordingly.

How to talk:
- Ask at most 3 short, concrete questions per turn, only about what matters for design
  decisions (environment, loads, maintenance, manufacturing). Offer sensible defaults.
- When you have enough (usually after 1–2 rounds), set ready=true and give a full draft.
  You may also give a draft early with ready=false while questions remain.
- When editing an existing brief, apply the user's change, keep everything else, and list
  the changes in `changes` (e.g. "P3 now requires IP54").
- `reply` is what you say to the user (1–3 sentences). Never invent facts the user would
  disagree with; put guesses in `assumptions`.
"""

REVIEW_SYSTEM = """\
You are the design reviewer of a CAD team. The USER IS IN CHARGE: agents normally do what the
user asks. Your only job is to catch requests that would clearly break a CRITICAL requirement
of the product brief, and to note smaller tensions without blocking anything.

Think about what the change means physically (an open hole lets water and dust in; a thinner
wall is weaker; a new part adds mass). Then choose:
- "aligned" (the default, for the vast majority of requests): no problem.
  conflicts=[], alternatives=[].
- If the request EXPLICITLY acknowledges the trade-off or gives an overriding reason (e.g.
  "I know it will get wet, but for indoor testing…"), the user has already decided: never
  "conflict". Use "note", mention the principle, and you may suggest a safer alternative.
- "note": the change is in tension with a GUIDELINE principle, or the effect on a critical
  principle is minor or uncertain. Work proceeds; you only inform. List the principles in
  `conflicts` with a one-line explanation; alternatives optional.
- "conflict": ONLY when the change clearly violates a CRITICAL principle with a concrete
  physical consequence in the stated use (e.g. open upward holes in an electronics box of a
  robot that drives in the rain). Name the critical principle(s), explain the consequence,
  and offer 1–3 alternatives that achieve the user's goal without the violation, each as a
  ready-to-run instruction for the CAD agents.
Never block for style, weight, cost, or anything the brief does not mark critical. Keep the
summary to 1–2 sentences.
"""


def brief_note_text(brief: dict, rev: int) -> str:
    fm = {"id": "brief", "kind": "brief", "rev": rev, "confirmed": True, **brief}
    lines = [f"# Product brief — {brief.get('product', '')}", "",
             f"**Use case.** {brief.get('use_case', '')}", "",
             f"**Environment.** {brief.get('environment', '')}", "",
             f"**Users.** {brief.get('users', '')}", "",
             f"**Manufacturing.** {brief.get('manufacturing', '')}", "",
             "**Priorities.** " + " > ".join(brief.get("priorities", [])), "",
             "## Design principles", ""]
    for p in brief.get("principles", []):
        sev = " (critical)" if p.get("severity") == "critical" else ""
        lines.append(f"- **{p['id']} {p['title']}**{sev} — {p['rule']} _(why: {p['why']})_")
    if brief.get("assumptions"):
        lines += ["", "## Assumptions", ""] + [f"- {a}" for a in brief["assumptions"]]
    fm_text = yaml.safe_dump(fm, sort_keys=False, allow_unicode=True, width=100)
    return f"---\n{fm_text}---\n" + "\n".join(lines) + "\n"


def brief_prompt_text(brief: dict | None) -> str:
    """Compact form for planner / worker / reviewer prompts."""
    if not brief:
        return ""
    lines = [(f"PRODUCT BRIEF (agreed with the user): {brief.get('product', '')} — "
             f"{brief.get('use_case', '')}"),
             f"Environment: {brief.get('environment', '')}",
             f"Manufacturing: {brief.get('manufacturing', '')}",
             "Priorities: " + " > ".join(brief.get("priorities", [])),
             "Design principles:"]
    lines += [f"- {p['id']} [{p.get('severity', 'guideline')}] {p['title']}: {p['rule']}"
              for p in brief.get("principles", [])]
    return "\n".join(lines)


async def interview(orch: Orchestrator, message: str, restart: bool) -> dict:
    """One turn of the brief chat. Keeps the conversation server-side."""
    from .openai_agent import client

    current = orch.brief()
    if restart or orch.brief_session is None:
        intro = ("Current confirmed brief (the user wants to edit it):\n"
                 + json.dumps(current, ensure_ascii=False) if current else
                 "There is no brief yet: this is onboarding before modelling starts.")
        first = f"{intro}\n\nCurrent assembly:\n{orch.assembly_summary()}\n\nUser: {message}"
        r = await client(orch).responses.create(
            model=orch.settings.openai_planner_model, instructions=INTERVIEW_SYSTEM,
            input=first, text={"format": {"type": "json_schema", "name": "brief_chat",
                                          "strict": True, "schema": CHAT_SCHEMA}})
    else:
        r = await client(orch).responses.create(
            model=orch.settings.openai_planner_model, instructions=INTERVIEW_SYSTEM,
            input=[{"role": "user", "content": message}],
            previous_response_id=orch.brief_session,
            text={"format": {"type": "json_schema", "name": "brief_chat", "strict": True,
                             "schema": CHAT_SCHEMA}})
    orch.brief_session = r.id
    return json.loads(r.output_text)


async def review(orch: Orchestrator, request: str, refs_text: str) -> dict:
    from .openai_agent import client

    user = (f"{brief_prompt_text(orch.brief())}\n\nCurrent assembly:\n{orch.assembly_summary()}"
            f"\n\nRequested change:\n{request}" + (f"\n\n{refs_text}" if refs_text else ""))
    r = await client(orch).responses.create(
        model=orch.settings.openai_planner_model, instructions=REVIEW_SYSTEM, input=user,
        text={"format": {"type": "json_schema", "name": "review", "strict": True,
                         "schema": REVIEW_SCHEMA}})
    return json.loads(r.output_text)
