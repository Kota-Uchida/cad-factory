"""Product brief storage and the design-review gate (review result stubbed: no LLM)."""

import asyncio

import pytest

import app.agents.orchestrator.design_review as orch_mod
from app.agents.orchestrator import Orchestrator
from app.cad.runner import cache_key
from app.config import Settings
from app.events import EventBus
from app.vcs.design_repo import DesignRepo

from .conftest import TEMPLATE

BRIEF = {"product": "Trail mapper", "use_case": "maps gravel trails", "environment": "outdoor rain",
         "users": "hobbyist", "manufacturing": "PETG printing",
         "priorities": ["Robustness", "Weight"], "assumptions": [],
         "principles": [{"id": "P1", "title": "Splash-proof", "rule": "no open top holes",
                         "why": "rain", "severity": "critical"},
                        {"id": "P2", "title": "Light", "rule": "keep mass low", "why": "battery",
                         "severity": "guideline"}]}
CONFLICT = {"verdict": "conflict", "summary": "holes let rain in",
            "conflicts": [{"principle_id": "P1", "principle": "Splash-proof",
                           "explanation": "upward openings"}],
            "alternatives": [{"title": "Side vents", "prompt": "add shielded side vents"}]}


@pytest.fixture
def orch(tmp_path):
    repo = DesignRepo(tmp_path / "ws")
    repo.init_from_template(TEMPLATE)
    o = Orchestrator(Settings(_env_file=None, openai_api_key="", anthropic_api_key="",
                              llm_provider="openai"), EventBus(), repo, tmp_path / "ws" / "build")
    o.run_id = "r_test"
    return o


def test_write_brief_versions_it_and_does_not_touch_the_build_cache(orch):
    key = cache_key(orch.ws, "chassis_base")
    assert orch.brief() is None
    assert orch.write_brief(BRIEF, []) == 1
    assert orch.brief()["principles"][0]["id"] == "P1"
    assert orch.write_brief({**BRIEF, "priorities": ["Weight"]}, ["weight first"]) == 2
    assert cache_key(orch.ws, "chassis_base") == key  # brief has no geometry
    assert "brief rev 2" in orch.repo.git("log", "-1", "--format=%s")


@pytest.mark.parametrize(("decision", "alt", "expect"), [
    ("alternative", 0, "add shielded side vents"),
    ("proceed", None, "proceed anyway"),
    ("cancel", None, None),
    ("edit_brief", None, None),
])
async def test_review_gate_decisions(orch, monkeypatch, decision, alt, expect):
    orch.write_brief(BRIEF, [])

    async def fake_review(o, request, refs):
        return CONFLICT

    monkeypatch.setattr(orch_mod, "review", fake_review)
    monkeypatch.setattr(orch, "assembly_summary", lambda: "")
    q = orch.bus.subscribe()
    gate = asyncio.create_task(orch.review_gate("add 4 holes on the lid"))
    while orch.pending_review is None:
        await asyncio.sleep(0.01)
    orch.resolve_review(decision, alt)
    result = await gate
    if expect is None:
        assert result is None
    else:
        assert expect in result
    types = []
    while not q.empty():
        types.append(q.get_nowait().type)
    assert "review.required" in types and "review.resolved" in types


async def test_aligned_requests_pass_straight_through(orch, monkeypatch):
    orch.write_brief(BRIEF, [])

    async def fake_review(o, request, refs):
        return {"verdict": "aligned", "summary": "fine", "conflicts": [], "alternatives": []}

    monkeypatch.setattr(orch_mod, "review", fake_review)
    monkeypatch.setattr(orch, "assembly_summary", lambda: "")
    assert await orch.review_gate("make the plate 1 mm thicker") == "make the plate 1 mm thicker"


async def test_guideline_conflicts_only_inform_and_proceed(orch, monkeypatch):
    orch.write_brief(BRIEF, [])

    async def fake_review(o, request, refs):
        return {"verdict": "conflict", "summary": "adds 40 g",
                "conflicts": [{"principle_id": "P2", "principle": "Light",
                               "explanation": "heavier"}], "alternatives": []}

    monkeypatch.setattr(orch_mod, "review", fake_review)
    monkeypatch.setattr(orch, "assembly_summary", lambda: "")
    q = orch.bus.subscribe()
    assert await orch.review_gate("add a steel bumper") == "add a steel bumper"  # no pause
    types = []
    while not q.empty():
        types.append(q.get_nowait().type)
    assert "review.noted" in types and "review.required" not in types
