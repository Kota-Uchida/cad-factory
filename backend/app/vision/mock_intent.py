"""Deterministic IntentSpec for ``MOCK_INTENT=true`` (no vision-model call).

Placement comes from the raycast hits, exactly as in the real path (DESIGN §8): the region is
the bounding box of each stroke's hits, and the target parts are the parts those hits landed
on. Only the feature label is guessed, from keywords in the prompt.
"""

from __future__ import annotations

import re

from ..models.common import BBox
from ..models.intent import AnnotationIntent, AnnotationPayload, FeatureKind, IntentSpec

_KEYWORDS: list[tuple[str, FeatureKind, str]] = [
    (r"lidar|sensor|camera|mount", FeatureKind.mount, "lidar_mount"),
    (r"vent|slot|slit|cover", FeatureKind.vent_slots, "side_cover"),
    (r"battery|box", FeatureKind.box, "battery_box"),
    (r"hole|drill", FeatureKind.hole, ""),
    (r"bracket", FeatureKind.bracket, "bracket"),
]


def _classify(prompt: str) -> tuple[FeatureKind, str]:
    text = prompt.lower()
    for pattern, feature, part_id in _KEYWORDS:
        if re.search(pattern, text):
            return feature, part_id
    return FeatureKind.other, ""


def mock_intent(prompt: str, annotation: AnnotationPayload) -> IntentSpec:
    feature, part_id = _classify(prompt)
    intents: list[AnnotationIntent] = []
    questions: list[str] = []
    for i, stroke in enumerate(annotation.strokes):
        if not stroke.hits:
            questions.append(f"Stroke {i + 1} does not touch any part. Where should it go?")
            continue
        pts = [h.point for h in stroke.hits]
        region = BBox(
            min=[min(p[k] for p in pts) for k in range(3)],
            max=[max(p[k] for p in pts) for k in range(3)],
        )
        targets = sorted({h.part for h in stroke.hits})
        intents.append(
            AnnotationIntent(
                stroke_indices=[i],
                target_parts=targets,
                region=region,
                feature=feature,
                shape_description=f"{feature.value} as sketched (mock intent)",
                new_part=feature not in (FeatureKind.hole, FeatureKind.other),
                suggested_part_id=part_id or None,
            )
        )
    if not annotation.strokes:
        questions.append("No strokes were drawn. Which region do you mean?")
    if feature is FeatureKind.other:
        questions.append("What kind of feature should be added there?")
    return IntentSpec(summary=prompt, annotations=intents, open_questions=questions)
