"""Sketch on the view → IntentSpec (DESIGN §8).

The vision model sees the annotated views and reads what each callout asks for (action,
feature, shape, which parts). Placement does not come from the model: each callout's region
and hit parts are computed here from the raycast hits. Callouts that are not placed, or that
the model cannot read, become open questions; a run with open questions stops and asks.
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

from ..models.intent import (
    Annotation,
    CalloutIntent,
    FeatureKind,
    IntentAction,
    IntentSpec,
)
from . import geometry
from .mock_intent import mock_intent

if TYPE_CHECKING:
    from ..agents.orchestrator import Orchestrator

log = logging.getLogger(__name__)

SYSTEM = """\
You read a user's sketch on views of a 3D CAD assembly (a small wheeled robot). The user
captured one or more views and drew strokes on them, grouped into numbered callouts (①②③);
each callout has a note in the user's words. The images show the views with the strokes and
callout numbers drawn on them.

For every callout, decide:
- action: add_part (a new separate part), edit_part (change an existing part, e.g. cut vents,
  add a hole or boss on it), move, resize, or remove_feature.
- feature: the kind of thing (mount, vent_slots, hole, cover, boss, box, bracket, other).
- shape_description: a short, concrete description with approximate sizes in mm. Use the
  region size given for the callout; a circle or outline usually marks the extent.
- target_parts: the existing part ids it refers to (for add_part: the parts it attaches to).
  Prefer the parts the strokes touch. Use only ids from the list of existing parts.
- new_part_id: for add_part a new snake_case id (no "__", not an existing id); otherwise null.

Where things are is already known exactly from the strokes (the region per callout); do not
guess coordinates. Write open_questions only when you cannot tell what a callout asks for, or
when callouts contradict each other; do not ask about details a CAD engineer can decide.
The summary is one sentence describing the whole change.
"""

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["summary", "callouts", "open_questions"],
    "properties": {
        "summary": {"type": "string"},
        "callouts": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["callout", "action", "feature", "shape_description", "target_parts",
                         "new_part_id"],
            "properties": {
                "callout": {"type": "integer"},
                "action": {"type": "string", "enum": [a.value for a in IntentAction]},
                "feature": {"type": "string", "enum": [f.value for f in FeatureKind]},
                "shape_description": {"type": "string"},
                "target_parts": {"type": "array", "items": {"type": "string"}},
                "new_part_id": {"type": ["string", "null"]},
            }}},
        "open_questions": {"type": "array", "items": {"type": "string"}},
    },
}

_PART_ID = re.compile(r"^[a-z][a-z0-9_]*$")


def uses_mock(orch: Orchestrator) -> bool:
    return orch.provider == "mock" or orch.settings.mock_intent


def _part_id(raw: str | None) -> str | None:
    if not raw:
        return None
    pid = re.sub(r"_+", "_", re.sub(r"[^a-z0-9_]", "_", raw.strip().lower())).strip("_")
    return pid if _PART_ID.match(pid) else None


def user_text(orch: Orchestrator, prompt: str, annotation: Annotation) -> str:
    from ..agents.brief import brief_prompt_text

    lines = []
    if orch.brief():
        lines += [brief_prompt_text(orch.brief()), ""]
    lines += ["Current assembly:", orch.assembly_summary(), "",
              f"Overall request: {prompt.strip() or '(none; see the callout notes)'}", "",
              "Images, in order:"]
    for i, v in enumerate(annotation.views, 1):
        cam = v.camera
        lines.append(f"- image {i}: view {v.view_id}, camera at "
                     f"{[round(x) for x in cam.position]} looking at "
                     f"{[round(x) for x in cam.target]} (mm, Z up)")
    lines += ["", "Callouts:"]
    lines += [geometry.describe(c, annotation) for c in annotation.callouts]
    return "\n".join(lines)


def merge(data: dict, annotation: Annotation, existing: set[str]) -> IntentSpec:
    """The model's reading plus the server's geometry; unknown parts and ids are dropped."""
    questions = geometry.missing_hits(annotation)
    by_id = {int(c.get("callout", 0)): c for c in data.get("callouts", [])}
    out: list[CalloutIntent] = []
    taken = set(existing)
    for c in annotation.callouts:
        hits = geometry.hit_parts(c)
        got = by_id.get(c.id)
        if got is None:
            questions.append(f"Callout {geometry.mark(c.id)}: I could not tell what it asks "
                             "for. Could you describe it in its note?")
            continue
        action = IntentAction(got["action"])
        targets = [p for p in dict.fromkeys(_part_id(t) for t in got.get("target_parts", []))
                   if p and (p in existing or p in hits)] or hits[:1]
        new_id = None
        if action is IntentAction.add_part:
            new_id = _part_id(got.get("new_part_id")) or f"{got['feature']}_part"
            if new_id in existing:  # names an existing part: it is an edit of that part
                action, targets, new_id = IntentAction.edit_part, [new_id], None
            else:
                while new_id in taken:
                    new_id += "_2"
                taken.add(new_id)
        out.append(CalloutIntent(
            callout=c.id, note=c.note, action=action, feature=FeatureKind(got["feature"]),
            shape_description=got.get("shape_description", ""), target_parts=targets,
            new_part_id=new_id, region=geometry.region(c), hit_parts=hits))
    questions += [q for q in data.get("open_questions", []) if q.strip()]
    return IntentSpec(summary=data.get("summary", ""), callouts=out, open_questions=questions)


def existing_parts(orch: Orchestrator) -> set[str]:
    if orch.last_good:
        return set(orch.last_good)
    last = orch.bus.last_assembly
    return {p.part for p in last.parts} if last else set()


async def parse_intent(orch: Orchestrator, prompt: str, annotation: Annotation) -> IntentSpec:
    existing = existing_parts(orch)
    if uses_mock(orch):
        return mock_intent(prompt, annotation, existing)
    from ..agents import llm

    data, _ = await llm.structured(
        orch, system=SYSTEM, user=user_text(orch, prompt, annotation), schema=SCHEMA,
        name="sketch_intent", images=[v.annotated_png for v in annotation.views])
    spec = merge(data or {}, annotation, existing)
    log.info("sketch intent: %s", spec.summary)
    return spec
