"""Visual review of an agent's part (DESIGN §6.2): does what it made make sense and look natural?

The part is rendered in its assembly (`cad.render.review_sheet`: an overview and three
close-ups, the part in its agent's colour). A vision model looks at the sheet with the task,
the product brief and the engineering findings, and answers like a senior designer would:
a verdict and a few concrete issues with suggestions. The agent gets that as text (any
provider's agent can use it); the human sees the same sheet and critique on the agent's card.
"""

from __future__ import annotations

import base64
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING

from ..models.events import ReviewFinding, VisualVerdict

if TYPE_CHECKING:
    from ..agents.orchestrator import Orchestrator, Task

log = logging.getLogger(__name__)

SYSTEM = """\
You are a senior industrial designer and mechanical engineer reviewing ONE part of a robot
assembly, designed by a CAD agent. The image has four numbered views: 1 = the whole assembly,
2-4 = close-ups of the part, which is drawn in colour; every other part is grey. Dark,
near-black solids inside the part are bought components it carries (a board, a battery, a
camera); they are not printed. You also get the part's script: its docstring should list
each feature and its purpose.

First and most important, look for UNNECESSARY or UNNATURAL features. A good part has
nothing without a purpose. Flag leftovers from earlier attempts, stubs and prongs that end in
nothing, duplicate bosses, open clips that hold nothing, holes broken out of an edge, slivers,
notches and D-cuts that patch a conflict locally, and decorative ribs or slots without a
function. A pile of local cut-outs usually means the layout should change (move the part,
use other mounting points, a plain plate instead of a frame). Say so and propose the simpler
layout; recommend removing a feature when that is the fix. The constraints the agent met
(gate failures) are listed: a feature forced by one is legitimate if it is the simplest
answer to it.

How the gate treats screws, so your suggestions are possible: a screwdriver needs a slim bit
for 15 mm above the head, then the full driver diameter, and nothing may block it. A part may
cover the screws of a part it is fastened onto (declared with "mounts_on" in its build()
result): those screws are driven first. So "drive those screws first, then fit this part"
is a fix the agent can make: suggest the "mounts_on" declaration, and removing any access
holes or cut-outs made only for those screws. A bought component must be modelled as
bought: holes, notches or cuts in one are always a major issue.

Then judge, against the part's task and the product brief:
- Does it make sense for its purpose? Is everything the task asks for there, facing the right
  way, where it is needed (e.g. a camera looks forward, a battery can be lifted out)?
- Does it look natural and manufactured: sensible proportions, aligned with its neighbours,
  resting on or fastened to what holds it, no stray blocks, odd gaps, random protrusions or
  shapes that intersect other parts?
- Is it consistent with the rest of the assembly (style, wall thickness, rounded edges)?
Numeric checks (wall thickness, overhangs, floating) are given to you; do not repeat them
unless the image shows something they miss.

Be concrete and brief. Report at most 4 issues, most important first. Each has a title of
at most 6 words for a busy human (e.g. "Holes cut into the Pi"), the view and the point in
that view where it is (x, y as fractions of the view, from its top-left corner; it becomes a
pin on the part, so point at the feature itself), and a suggestion the agent can apply in
build123d. "major" = the part does not do its
job, clearly looks wrong or carries features without a purpose; "minor" = would make it
better. Something hidden in every view may still exist: check the script before calling it
missing. If it looks right, answer looks_good with no issues: do not invent problems.
"""

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["verdict", "summary", "findings"],
    "properties": {
        "verdict": {"type": "string", "enum": ["looks_good", "needs_changes"]},
        "summary": {"type": "string", "description": "One sentence: what you see overall"},
        "findings": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["severity", "title", "view", "x", "y", "issue", "suggestion"],
            "properties": {
                "severity": {"type": "string", "enum": ["major", "minor"]},
                "title": {"type": "string",
                          "description": "At most 6 words, for a busy human (no sentence)"},
                "view": {"type": "integer", "description": "1-4; prefer a close-up (2-4)"},
                "x": {"type": "number", "description": "Where the issue is in that view: "
                      "fraction of the view's width from its left edge, 0-1"},
                "y": {"type": "number", "description": "Fraction of the view's height from "
                      "its top edge, 0-1"},
                "issue": {"type": "string"},
                "suggestion": {"type": "string"}}}}},
}


def uses_mock(orch: Orchestrator) -> bool:
    return orch.provider == "mock"


def user_text(orch: Orchestrator, task: Task, checks: str, script: str = "",
              forced: list[str] | None = None, warnings: list[str] | None = None,
              dismissed: list[str] | None = None) -> str:
    from ..agents.brief import brief_prompt_text

    kind = "new part" if task.action == "add" else "edited part"
    return "\n".join([
        f"Part: {task.part} ({kind}), material {task.material}.",
        f"Task: {task.title}. {task.instructions}",
        "",
        brief_prompt_text(orch.brief()),
        "",
        "Assembly (for context):",
        orch.assembly_summary(),
        "",
        "Engineering checks of this part: " + (checks or "no issues."),
        "",
        "Gate failures the agent met on the way (constraints that may force a shape): "
        + ("; ".join(dict.fromkeys(forced or []))[:3000] or "none."),
        "",
        "Gate warnings on this build (they do not block the merge, but each is a real problem "
        "unless the task explains it; report it if you can see its cause): "
        + ("; ".join(warnings or [])[:2000] or "none."),
        "",
        "The human looked at these points of earlier reviews and said they are fine; do not "
        "raise them again: " + ("; ".join(dismissed or [])[:2000] or "none."),
        "",
        f"The part's script (parts/{task.part}.py):",
        "```python",
        script[:12000] or "(not available)",
        "```",
    ])


# the scripted demo: a note for the camera bracket, the rest looks right
MOCK = {
    "camera_bracket": {
        "verdict": "needs_changes",
        "summary": "An L bracket with a forward-facing camera at the front edge of the deck.",
        "findings": [
            {"severity": "major", "title": "Thin gussets look tacked on",
             "view": 2, "x": 0.5, "y": 0.5,
             "issue": "The gussets are thin plates flush with the upright's sides; they read as "
                      "an afterthought.",
             "suggestion": "Make them triangular ribs from the base to the upright."},
            {"severity": "major", "title": "No exit for the camera cable",
             "view": 3, "x": 0.5, "y": 0.4,
             "issue": "The ribbon cable has no slot or guide behind the camera board.",
             "suggestion": "Add a cable slot in the upright behind the board."}]},
}
# after the human's answers: the ribbed bracket (the cable point was marked fine)
MOCK_FIXED = {"camera_bracket": {
    "verdict": "looks_good",
    "summary": "An L bracket with triangular ribs; the camera faces forward over the bumper.",
    "findings": []}}


def mock_review(part: str, script: str = "") -> dict:
    if "_rib(" in script and part in MOCK_FIXED:
        return MOCK_FIXED[part]
    return MOCK.get(part, {"verdict": "looks_good",
                           "summary": f"{part} looks plausible for its task.", "findings": []})


Locate = Callable[[int, float, float], list[float] | None]


def _title(f: dict) -> str:
    title = " ".join(str(f.get("title") or "").split()[:8])
    return title or " ".join(str(f.get("issue", "")).split()[:6])


def _num(v, default: float = 0.5) -> float:
    try:
        return min(max(float(v), 0.0), 1.0)
    except (TypeError, ValueError):
        return default


async def review_part(orch: Orchestrator, task: Task, sheet_png: bytes, checks: str,
                      script: str = "", forced: list[str] | None = None,
                      warnings: list[str] | None = None, locate: Locate | None = None,
                      dismissed: list[str] | None = None,
                      ) -> tuple[VisualVerdict, str, list[ReviewFinding]]:
    """``locate(view, x, y)`` turns a finding's point into a 3D pin (ReviewSheet.locate)."""
    if uses_mock(orch):
        data = mock_review(task.part, script)
    else:
        from ..agents import llm

        url = "data:image/png;base64," + base64.b64encode(sheet_png).decode()
        data, _ = await llm.structured(
            orch, system=SYSTEM, user=user_text(orch, task, checks, script, forced, warnings, dismissed),
            schema=SCHEMA, name="visual_review", images=[url])
    findings = []
    for i, f in enumerate((data.get("findings") or [])[:4]):
        view = min(max(int(f.get("view") or 1), 1), 4)
        pin = locate(view, _num(f.get("x")), _num(f.get("y"))) \
            if locate and "x" in f and "y" in f else None
        findings.append(ReviewFinding(
            n=i + 1, severity="major" if f.get("severity") == "major" else "minor",
            title=_title(f), view=view, issue=f.get("issue", ""),
            suggestion=f.get("suggestion", ""), pin=pin))
    verdict = VisualVerdict(data.get("verdict", "looks_good"))
    log.info("visual review of %s: %s (%d issues)", task.part, verdict, len(findings))
    return verdict, data.get("summary", ""), findings


def review_text(verdict: VisualVerdict, summary: str, findings: list[ReviewFinding]) -> str:
    """The review as the agent reads it."""
    lines = [f"Visual review: {verdict.value.replace('_', ' ')}. {summary}".strip()]
    lines += [f"- #{f.n} [{f.severity}] (view {f.view}"
              + (f", near {[round(v) for v in f.pin]} mm" if f.pin else "")
              + f") {f.issue} Suggestion: {f.suggestion}" for f in findings]
    return "\n".join(lines)
