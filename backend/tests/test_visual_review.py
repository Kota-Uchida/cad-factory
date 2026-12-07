"""Visual review (DESIGN §6.2): headless renders of a part in its assembly, a vision model's
critique for the agent, and the agent.review event for the UI."""

from __future__ import annotations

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
    png = review_sheet({"plate": plate, "block": block}, "block", "#3B82F6", tile=(160, 120))
    im = Image.open(io.BytesIO(png))
    assert im.size == (320, 240)
    px = np.asarray(im.convert("RGB")).reshape(-1, 3)
    assert ((px[:, 2] > 180) & (px[:, 0] < 120)).sum() > 500  # the part in its (blue) colour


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
    assert "- [major] (view 2) The camera faces backwards. Suggestion: Rotate" in text
    assert "Fix the major issues" in text
    verdict, _, findings = await review_mod.review_part(orch, st.task, b"png", "")
    assert verdict is VisualVerdict.needs_changes and findings[0].view == 2


async def test_before_finish_reviews_once_and_again_only_after_changes(orch, monkeypatch):
    from app.models.events import ReviewFinding

    calls = []

    async def fake_review(o, task, png, checks, script="", forced=None):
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
