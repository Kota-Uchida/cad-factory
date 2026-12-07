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
from typing import TYPE_CHECKING

from ..models.events import ReviewFinding, VisualVerdict

if TYPE_CHECKING:
    from ..agents.orchestrator import Orchestrator, Task

log = logging.getLogger(__name__)

SYSTEM = """\
You are a senior industrial designer and mechanical engineer reviewing ONE part of a robot
assembly, designed by a CAD agent. The image has four numbered views: 1 = the whole assembly,
2-4 = close-ups of the part, which is drawn in colour; every other part is grey.

Judge only what you can see, against the part's task and the product brief:
- Does it make sense for its purpose? Is everything the task asks for there, facing the right
  way, where it is needed (e.g. a camera looks forward, a battery can be lifted out)?
- Does it look natural and manufactured: sensible proportions, aligned with its neighbours,
  resting on or fastened to what holds it, no stray blocks, odd gaps, random protrusions or
  shapes that intersect other parts?
- Is it consistent with the rest of the assembly (style, wall thickness, rounded edges)?
Numeric checks (wall thickness, overhangs, floating) are given to you; do not repeat them
unless the image shows something they miss.

Be concrete and brief. Report at most 4 issues, most important first, each with the view
number and a suggestion the agent can apply in build123d. "major" = the part does not do its
job or clearly looks wrong; "minor" = would make it better. If it looks right, answer
looks_good with no issues: do not invent problems.
"""

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["verdict", "summary", "findings"],
    "properties": {
        "verdict": {"type": "string", "enum": ["looks_good", "needs_changes"]},
        "summary": {"type": "string", "description": "One sentence: what you see overall"},
        "findings": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["severity", "view", "issue", "suggestion"],
            "properties": {
                "severity": {"type": "string", "enum": ["major", "minor"]},
                "view": {"type": "integer", "description": "1-4"},
                "issue": {"type": "string"},
                "suggestion": {"type": "string"}}}}},
}


def uses_mock(orch: Orchestrator) -> bool:
    return orch.provider == "mock"


def user_text(orch: Orchestrator, task: Task, checks: str) -> str:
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
    ])


# the scripted demo: a note for the camera bracket, the rest looks right
MOCK = {
    "camera_bracket": {
        "verdict": "looks_good",
        "summary": "An L bracket with a forward-facing camera at the front edge of the deck.",
        "findings": [{"severity": "minor", "view": 2,
                      "issue": "The gussets are thin plates flush with the upright's sides; they "
                               "read as an afterthought.",
                      "suggestion": "Make them triangular ribs with a soft fillet where they "
                                    "meet the base."}]},
}


def mock_review(part: str) -> dict:
    return MOCK.get(part, {"verdict": "looks_good",
                           "summary": f"{part} looks plausible for its task.", "findings": []})


async def review_part(orch: Orchestrator, task: Task, sheet_png: bytes,
                      checks: str) -> tuple[VisualVerdict, str, list[ReviewFinding]]:
    if uses_mock(orch):
        data = mock_review(task.part)
    else:
        from ..agents import llm

        url = "data:image/png;base64," + base64.b64encode(sheet_png).decode()
        data, _ = await llm.structured(orch, system=SYSTEM, user=user_text(orch, task, checks),
                                       schema=SCHEMA, name="visual_review", images=[url])
    findings = [ReviewFinding(severity="major" if f.get("severity") == "major" else "minor",
                              view=min(max(int(f.get("view") or 1), 1), 4),
                              issue=f.get("issue", ""), suggestion=f.get("suggestion", ""))
                for f in (data.get("findings") or [])][:4]
    verdict = VisualVerdict(data.get("verdict", "looks_good"))
    log.info("visual review of %s: %s (%d issues)", task.part, verdict, len(findings))
    return verdict, data.get("summary", ""), findings


def review_text(verdict: VisualVerdict, summary: str, findings: list[ReviewFinding]) -> str:
    """The review as the agent reads it."""
    lines = [f"Visual review: {verdict.value.replace('_', ' ')}. {summary}".strip()]
    lines += [f"- [{f.severity}] (view {f.view}) {f.issue} Suggestion: {f.suggestion}"
              for f in findings]
    return "\n".join(lines)
