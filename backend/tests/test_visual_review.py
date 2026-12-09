"""Visual review (DESIGN §6.2): headless renders of a part in its assembly, a vision model's
critique for the agent, and the agent.review event for the UI."""

from __future__ import annotations

import asyncio
import io

import numpy as np
import pytest
from build123d import Box, Pos
from PIL import Image

from app.agents.orchestrator import Orchestrator, Task, WorkerState
from app.cad.checks import mesh_of
from app.cad.render import BACKGROUND, render, review_sheet
from app.cad.runner import PartGeometry
from app.config import Settings
from app.events import EventBus
from app.models.events import VisualVerdict
from app.vcs.design_repo import DesignRepo
from app.vision import review as review_mod

from .conftest import TEMPLATE


def geom(name, shape):
    return PartGeometry(name, shape, key=f"render-{name}-{id(shape)}")


def test_render_draws_parts_in_their_colours_with_depth_and_outlines():
    plate = geom("plate", Pos(0, 0, 5) * Box(200, 200, 10))
    block = geom("block", Pos(0, 0, 30) * Box(40, 40, 40))
    red, grey = np.array([0.9, 0.1, 0.1]), np.full(3, 0.8)
    img = render([(mesh_of(plate), grey), (mesh_of(block), red)], "top",
                 (200, 200), (np.array([-100, -100, 0]), np.array([100, 100, 50])))
    centre = img[100, 100]
    assert centre[0] > 2 * centre[1]  # the red block is on top of the plate (depth)
    assert abs(img[30, 30] - img[30, 30].mean()).max() < 0.02  # the grey plate around it
    assert np.allclose(img[2, 2], BACKGROUND)  # outside the plate
    # the block's border is outlined (darker than both sides)
    row = img[100, :, :].mean(1)
    assert row.min() < 0.4


def test_review_sheet_is_a_png_with_four_views():
    plate = geom("plate", Pos(0, 0, 5) * Box(200, 200, 10))
    block = geom("block", Pos(50, 0, 30) * Box(40, 40, 40))
    rs = review_sheet({"plate": plate, "block": block}, "block", "#3B82F6", tile=(160, 120))
    im = Image.open(io.BytesIO(rs.png))
    assert im.size == (320, 240)
    px = np.asarray(im.convert("RGB")).reshape(-1, 3)
    assert ((px[:, 2] > 180) & (px[:, 0] < 120)).sum() > 500  # the part in its (blue) colour


def test_a_point_on_a_view_becomes_a_3d_pin_on_the_part():
    plate = geom("plate", Pos(0, 0, 5) * Box(200, 200, 10))
    block = geom("block", Pos(50, 0, 30) * Box(40, 40, 40))  # top face at z = 50
    rs = review_sheet({"plate": plate, "block": block}, "block", "#3B82F6", tile=(160, 120))
    x, y, z = rs.locate(4, 0.5, 0.5)  # the middle of the top close-up
    assert z == pytest.approx(50, abs=0.5) and abs(x - 50) < 20 and abs(y) < 20
    # a point just off the part snaps to it rather than to the plate around it
    fx, fy = rs.frames[3].project(np.array([50, 0, 50]))
    assert rs.locate(4, fx + 0.12, fy)[2] == pytest.approx(50, abs=0.5)
    assert rs.locate(9, 0.5, 0.5) is None
    pinned = np.asarray(Image.open(io.BytesIO(rs.annotate([(1, "major", [x, y, z])]))).convert("RGB"))
    red = (pinned[..., 0] > 200) & (pinned[..., 1] < 60) & (pinned[..., 2] < 60)
    assert red.sum() > 100  # a red numbered pin in the close-ups


async def test_findings_get_short_titles_numbers_and_pins(orch):
    st = WorkerState(Task("camera", "camera_bracket", "add", "Camera", "", None, "pla"))
    seen = []

    def locate(view, x, y):
        seen.append((view, x, y))
        return [1.0, 2.0, 3.0]

    _, _, (f, g) = await review_mod.review_part(orch, st.task, b"png", "", locate=locate)
    assert (f.n, f.title, f.pin) == (1, "Thin gussets look tacked on", [1.0, 2.0, 3.0])
    assert (g.n, g.title) == (2, "No exit for the camera cable")
    assert seen == [(2, 0.5, 0.5), (3, 0.5, 0.4)]
    assert "#1 [major] (view 2, near [1, 2, 3] mm)" in review_mod.review_text(
        VisualVerdict.needs_changes, "x", [f])
    # the scripted review is clean once the bracket has ribs
    _, _, none = await review_mod.review_part(orch, st.task, b"png", "", script="_rib(", locate=locate)
    assert none == []


@pytest.fixture
async def orch(tmp_path, shared_build_root):
    repo = DesignRepo(tmp_path / "ws")
    repo.init_from_template(TEMPLATE)
    o = Orchestrator(Settings(_env_file=None, openai_api_key="", anthropic_api_key="",
                              llm_provider="mock", visual_review=True), EventBus(), repo,
                     shared_build_root)
    await o.build_baseline()
    return o


async def test_agent_review_tool_limits_and_event(orch):
    st = WorkerState(Task("cam", "chassis_base", "edit", "Chassis", "", None, "aluminium",
                          color="#F59E0B"))
    assert (await orch.visual_review(st)).startswith("ERROR: no passing build")
    st.passed = True
    queue = orch.bus.subscribe()
    text = await orch.visual_review(st)
    assert text.startswith("Visual review: looks good.") and "Nothing to change" in text
    events = [queue.get_nowait() for _ in range(queue.qsize())]
    rev = [e for e in events if e.type == "agent.review"]
    assert len(rev) == 1 and rev[0].round == 1 and rev[0].image_url.endswith("cam_1.png")
    assert (orch.build_root / "_review" / "x" / "cam_1.png").stat().st_size > 10_000
    await orch.visual_review(st)
    assert "2 visual reviews" in await orch.visual_review(st)
    orch.settings.visual_review = False
    assert "turned off" in await orch.visual_review(st)


async def test_findings_reach_the_agent_and_the_model_sees_the_image(orch, monkeypatch):
    seen = {}

    async def fake_structured(o, *, system, user, schema, name, session=None, images=None):
        seen.update(user=user, images=images, name=name)
        return {"verdict": "needs_changes", "summary": "A bracket.", "findings": [
            {"severity": "major", "view": 2, "issue": "The camera faces backwards.",
             "suggestion": "Rotate the module 180° about Z."}]}, None

    from app.agents import llm

    monkeypatch.setattr(llm, "structured", fake_structured)
    monkeypatch.setattr(review_mod, "uses_mock", lambda o: False)
    st = WorkerState(Task("cam", "chassis_base", "edit", "Chassis", "Hold the camera.", None,
                          "aluminium"))
    st.passed = True
    text = await orch.visual_review(st)
    assert seen["name"] == "visual_review" and seen["images"][0].startswith("data:image/png")
    assert "Task: Chassis. Hold the camera." in seen["user"]
    assert "- #1 [major] (view 2) The camera faces backwards. Suggestion: Rotate" in text
    assert "Fix the major issues" in text
    verdict, _, findings = await review_mod.review_part(orch, st.task, b"png", "")
    assert verdict is VisualVerdict.needs_changes and findings[0].view == 2


async def test_before_finish_reviews_once_and_again_only_after_changes(orch, monkeypatch):
    from app.models.events import ReviewFinding

    calls = []

    async def fake_review(o, task, png, checks, script="", forced=None, warnings=None, **kw):
        calls.append(forced)
        return VisualVerdict.needs_changes, "x", [ReviewFinding(
            severity="minor", view=2, issue="Thin gussets.", suggestion="Ribs.")]

    monkeypatch.setattr(review_mod, "review_part", fake_review)
    st = WorkerState(Task("cam", "chassis_base", "edit", "Chassis", "", None, "aluminium"))
    assert await orch.before_finish(st) is None  # nothing passed yet
    st.passed, st.head_vid = True, "cam@x:v1"
    st.gate_failures = ["tool_access_blocked: deck screw"]
    assert (await orch.before_finish(st)).startswith("Before you finish")
    assert calls == [["tool_access_blocked: deck screw"]]
    assert await orch.before_finish(st) is None  # not changed since: finish
    st.head_vid = "cam@x:v2"
    assert "Thin gussets" in await orch.before_finish(st)
    st.head_vid = "cam@x:v3"
    assert await orch.before_finish(st) is None  # two reviews per run at most
    assert len(calls) == 2


def _events(queue, kind):
    out = []
    while not queue.empty():
        e = queue.get_nowait()
        if e.type == kind or e.type == "agent.signoff_resolved":
            out.append(e)
    return out


async def _until_waiting(st):
    async with asyncio.timeout(120):  # renders are slow when the suite runs in parallel
        while st.signoff is None:
            await asyncio.sleep(0.02)


async def test_open_major_findings_wait_for_the_human(orch, monkeypatch):
    from app.models.events import AgentStatus, ReviewFinding

    calls = []

    async def fake_review(o, task, png, checks, script="", forced=None, warnings=None, **kw):
        calls.append(warnings)
        return VisualVerdict.needs_changes, "Backwards.", [ReviewFinding(
            severity="major", view=2, issue="The camera faces backwards.", suggestion="Turn it.")]

    monkeypatch.setattr(review_mod, "review_part", fake_review)
    queue = orch.bus.subscribe()
    st = WorkerState(Task("cam", "chassis_base", "edit", "Chassis", "", None, "aluminium"))
    orch.workers["cam"] = st
    st.passed, st.head_vid = True, "cam@x:v1"
    st.gate_warnings = ["keepout_violation: soft keep-out"]
    st.last_text = "The plate screws sit under the board; I cannot move them."
    assert "faces backwards" in await orch.before_finish(st)  # review 1
    assert calls == [["keepout_violation: soft keep-out"]]

    # the agent finishes without changing anything: it waits for the human
    waiting = asyncio.create_task(orch.before_finish(st))
    await _until_waiting(st)
    assert st.status == AgentStatus.waiting_human
    (req,) = _events(queue, "agent.signoff_required")
    assert req.findings[0].issue == "The camera faces backwards." and req.round == 1
    assert req.agent_note == "The plate screws sit under the board; I cannot move them."
    orch.human_message("cam", "turn the lens forward")  # a message = send it back
    note = await waiting
    assert "turn the lens forward" in note and st.extra_reviews == 1
    assert [e.decision for e in _events(queue, "-")] == ["send_back"]

    st.head_vid = "cam@x:v2"
    assert "faces backwards" in await orch.before_finish(st)  # review 2
    st.head_vid = "cam@x:v3"
    assert "faces backwards" in await orch.before_finish(st)  # review 3, granted by the human
    st.head_vid = "cam@x:v4"  # no reviews left, still major: the human decides
    waiting = asyncio.create_task(orch.before_finish(st))
    await _until_waiting(st)
    assert orch.resolve_signoff("cam", "accept", "fine for a prototype").startswith("accepted")
    assert await waiting is None
    assert st.accepted_issues == ["The camera faces backwards.", "fine for a prototype"]
    assert await orch.before_finish(st) is None and len(calls) == 3
    with pytest.raises(RuntimeError):
        orch.resolve_signoff("cam", "accept")


async def test_answers_per_pin_tell_the_agent_what_to_do(orch, monkeypatch):
    from app.models.events import ReviewFinding

    async def fake_review(o, task, png, checks, script="", forced=None, warnings=None, **kw):
        fake_review.dismissed = kw.get("dismissed")
        return VisualVerdict.needs_changes, "x", [
            ReviewFinding(n=1, severity="major", title="Holes cut into the Pi", view=4,
                          issue="Holes in the board.", suggestion="Remove them."),
            ReviewFinding(n=2, severity="major", title="Pillars too slender", view=2,
                          issue="Thin pillars.", suggestion="Make them 8 mm."),
            ReviewFinding(n=3, severity="major", title="Rim too low", view=3,
                          issue="Low rim.", suggestion="Raise it.")]

    monkeypatch.setattr(review_mod, "review_part", fake_review)
    st = WorkerState(Task("cam", "chassis_base", "edit", "Chassis", "", None, "aluminium"))
    orch.workers["cam"] = st
    st.passed, st.head_vid = True, "cam@x:v1"
    await orch.before_finish(st)
    waiting = asyncio.create_task(orch.before_finish(st))
    await _until_waiting(st)
    orch.resolve_signoff("cam", "send_back", "", [
        {"n": 1, "answer": "fix", "note": ""}, {"n": 2, "answer": "fine", "note": ""},
        {"n": 3, "answer": "other", "note": "make the rim 10 mm"}])
    msg = await waiting
    assert "- #1 Holes cut into the Pi: fix it as the review suggests" in msg
    assert "- #2 Pillars too slender: it is fine, leave it" in msg
    assert "- #3 Rim too low: do this instead: make the rim 10 mm" in msg
    assert st.dismissed == ["#2 Pillars too slender"]
    assert [f.n for f in st.review_majors] == [1, 3]
    st.head_vid = "cam@x:v2"
    await orch.before_finish(st)  # the next review is told what the human dismissed
    assert fake_review.dismissed == ["#2 Pillars too slender"]


async def test_stopping_a_waiting_agent_withdraws_the_sign_off(orch, monkeypatch):
    from app.models.events import ReviewFinding

    async def fake_review(o, task, png, checks, script="", forced=None, warnings=None, **kw):
        return VisualVerdict.needs_changes, "x", [ReviewFinding(
            severity="major", view=2, issue="Floating boss.", suggestion="Remove it.")]

    monkeypatch.setattr(review_mod, "review_part", fake_review)
    queue = orch.bus.subscribe()
    st = WorkerState(Task("cam", "chassis_base", "edit", "Chassis", "", None, "aluminium"))
    orch.workers["cam"] = st
    st.passed, st.head_vid = True, "cam@x:v1"
    await orch.before_finish(st)
    st.handle = asyncio.create_task(orch.before_finish(st))
    await _until_waiting(st)
    orch.human_stop("cam")
    with pytest.raises(asyncio.CancelledError):
        await st.handle
    assert [e.decision for e in _events(queue, "-")] == ["cancel"]
