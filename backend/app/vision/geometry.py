"""What the strokes say about placement, computed on the server (DESIGN §8).

The frontend raycasts every stroke pixel at draw time. A callout's region is the bounding box
of its hits over all views and its hit parts are the parts those hits landed on; neither ever
comes from a model.
"""

from __future__ import annotations

from collections import Counter

from ..models.common import BBox
from ..models.intent import Annotation, Callout

CIRCLED = "①②③④⑤⑥⑦⑧⑨"


def mm(v: list[float]) -> str:
    """[30, 5.5, -2] — compact, for prompts."""
    return "[" + ", ".join(f"{round(x, 1) + 0.0:g}" for x in v) + "]"


def mark(callout_id: int) -> str:
    return CIRCLED[callout_id - 1] if 1 <= callout_id <= len(CIRCLED) else f"({callout_id})"


def region(c: Callout) -> BBox | None:
    pts = [h.point for s in c.strokes for h in s.hits]
    if not pts:
        return None
    return BBox(min=[min(p[k] for p in pts) for k in range(3)],
                max=[max(p[k] for p in pts) for k in range(3)])


def hit_counts(c: Callout) -> Counter[str]:
    return Counter(h.part for s in c.strokes for h in s.hits)


def hit_parts(c: Callout) -> list[str]:
    """Touched parts, most hits first."""
    return [p for p, _ in hit_counts(c).most_common()]


def mean_normal(c: Callout) -> list[float] | None:
    ns = [h.normal for s in c.strokes for h in s.hits]
    if not ns:
        return None
    v = [sum(n[k] for n in ns) / len(ns) for k in range(3)]
    length = sum(x * x for x in v) ** 0.5
    return [round(x / length, 2) for x in v] if length > 1e-6 else None


def missing_hits(annotation: Annotation) -> list[str]:
    """Questions for callouts that are not placed: no stroke, or no stroke touches a part."""
    out = []
    for c in annotation.callouts:
        if not c.strokes:
            out.append(f"Callout {mark(c.id)} has no strokes. Where on the model do you mean?")
        elif not any(s.hits for s in c.strokes):
            out.append(f"Callout {mark(c.id)} does not touch any part. Draw it on the part "
                       "it refers to.")
    return out


def describe(c: Callout, annotation: Annotation) -> str:
    """One callout as text for the vision model and the agents."""
    views = sorted({s.view_id for s in c.strokes})
    kinds = sorted({s.kind.value for s in c.strokes})
    lines = [f"Callout {mark(c.id)} (id {c.id}): note: {c.note.strip() or '(no note)'}",
             (f"  strokes: {len(c.strokes)} ({', '.join(kinds) or 'none'}) on views "
             f"{', '.join(views) or 'none'}")]
    counts = hit_counts(c)
    if counts:
        lines.append("  touches: " + ", ".join(f"{p} ({n} hits)" for p, n in counts.most_common()))
        bb = region(c)
        assert bb is not None
        size = [bb.max[k] - bb.min[k] for k in range(3)]
        lines.append(f"  region (assembly mm, Z up): {mm(bb.min)}..{mm(bb.max)}, "
                     f"size {mm(size)}")
        n = mean_normal(c)
        if n:
            lines.append(f"  mean surface normal there: {mm(n)}")
    else:
        lines.append("  touches: nothing (drawn on the background)")
    return "\n".join(lines)
