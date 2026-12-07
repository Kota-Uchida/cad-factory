"""Deterministic IntentSpec for ``MOCK_INTENT=true`` and ``LLM_PROVIDER=mock`` (no model call).

Placement comes from the raycast hits exactly as in the vision path (``geometry.py``). Only the
action and the feature are guessed, from keywords in each callout's note (or the prompt).
"""

from __future__ import annotations

import re

from ..models.intent import Annotation, CalloutIntent, FeatureKind, IntentAction, IntentSpec
from . import geometry

_FEATURES: list[tuple[str, FeatureKind, str]] = [
    (r"\bcover|\blid\b", FeatureKind.cover, "top_cover"),
    (r"lidar|sensor|camera|mount", FeatureKind.mount, "sensor_mount"),
    (r"vent|slot|slit", FeatureKind.vent_slots, ""),
    (r"battery|box", FeatureKind.box, "battery_box"),
    (r"hole|drill", FeatureKind.hole, ""),
    (r"boss|standoff", FeatureKind.boss, ""),
    (r"bracket", FeatureKind.bracket, "bracket"),
]
_ACTIONS: list[tuple[str, IntentAction]] = [
    (r"\bmove|shift|relocate", IntentAction.move),
    ((r"bigger|larger|smaller|enlarge|resize|wider|narrower|taller|thicker|thinner|longer|"
     r"shorter"), IntentAction.resize),
    (r"remove|delete|get rid|fill (in|up)", IntentAction.remove_feature),
    (r"\badd|\bnew\b|attach|put|place|install", IntentAction.add_part),
]
# features that are cut into or grown on an existing part rather than made as a new part
_ON_PART = {FeatureKind.vent_slots, FeatureKind.hole, FeatureKind.boss}


def classify(text: str) -> tuple[IntentAction | None, FeatureKind | None, str]:
    t = text.lower()
    action = next((a for p, a in _ACTIONS if re.search(p, t)), None)
    feature, part_id = next(((f, pid) for p, f, pid in _FEATURES if re.search(p, t)),
                            (None, ""))
    return action, feature, part_id


def _unique(part_id: str, taken: set[str]) -> str:
    out, n = part_id, 2
    while out in taken:
        out, n = f"{part_id}_{n}", n + 1
    return out


def mock_intent(prompt: str, annotation: Annotation, existing: set[str] | None = None) -> IntentSpec:
    taken = set(existing or ())
    questions = geometry.missing_hits(annotation)
    out: list[CalloutIntent] = []
    for c in annotation.callouts:
        action, feature, part_id = classify(c.note or prompt)
        if action is None and feature is None:
            questions.append(f"Callout {geometry.mark(c.id)}: what should change here? "
                             "Say what to add, move, resize or remove.")
        feature = feature or FeatureKind.other
        if action in (None, IntentAction.add_part):
            action = IntentAction.add_part if feature not in _ON_PART | {FeatureKind.other} \
                else IntentAction.edit_part
        hits = geometry.hit_parts(c)
        new_id = None
        if action is IntentAction.add_part:
            new_id = _unique(part_id or f"{feature.value}_part", taken)
            taken.add(new_id)
        out.append(CalloutIntent(
            callout=c.id, note=c.note, action=action, feature=feature,
            shape_description=f"{feature.value.replace('_', ' ')} as sketched (mock intent)",
            target_parts=hits[:1] if action is IntentAction.add_part else hits,
            new_part_id=new_id, region=geometry.region(c), hit_parts=hits))
    summary = prompt.strip() or "; ".join(f"{geometry.mark(c.id)} {c.note}" for c in
                                          annotation.callouts)
    return IntentSpec(summary=summary, callouts=out, open_questions=questions)
