"""The development plan (DESIGN §5.5): drafted from the brief, confirmed, run stage by stage."""

import json

import pytest
import yaml
from fastapi.testclient import TestClient

from app.agents.demo import mock
from app.agents.dev_plan import merge_progress, plan_note_text, stage_request
from app.agents.orchestrator import Orchestrator
from app.config import Settings
from app.main import create_app
from app.models.events import EventAdapter
from app.vcs.design_repo import DesignRepo

from .conftest import make_workspace


def _stage(sid, status="todo", deps=(), **kw):
    return {"id": sid, "title": f"stage {sid}", "goal": "g", "parts": [], "depends_on": list(deps),
            "principles": [], "acceptance": [], "status": status, "run_id": None, "result": "", **kw}


def test_merge_keeps_done_stages_and_last_results():
    old = [_stage("S1", "done", run_id="r1", result="3/3"), _stage("S2", "failed", result="0/1"),
           _stage("S9", "done", result="kept")]
    new = [dict(_stage("S1"), title="rewritten"), dict(_stage("S2"), title="split"), _stage("S3")]
    for s in new:
        del s["status"], s["run_id"], s["result"]
    out = merge_progress(new, old)
    assert [s["id"] for s in out] == ["S9", "S1", "S2", "S3"]
    by = {s["id"]: s for s in out}
    assert by["S1"]["title"] == "stage S1" and by["S1"]["status"] == "done"  # done is history
    assert by["S2"]["title"] == "split" and by["S2"]["status"] == "failed" and by["S2"]["result"]
    assert by["S3"]["status"] == "todo"


def test_next_stage_follows_dependencies():
    plan = {"stages": [_stage("S1", "done"), _stage("S2", deps=["S3"]), _stage("S3", deps=["S1"])]}
    assert Orchestrator.next_stage_id(plan) == "S3"
    plan["stages"][2]["status"] = "done"
    assert Orchestrator.next_stage_id(plan) == "S2"


def test_note_round_trip_and_stage_text():
    plan = mock.DEV_PLAN
    text = plan_note_text({**plan, "stages": merge_progress(plan["stages"], [])}, 2, 1)
    fm = yaml.safe_load(text.split("---\n")[1])
    assert fm["kind"] == "plan" and fm["rev"] == 2 and fm["brief_rev"] == 1
    assert [s["id"] for s in fm["stages"]] == ["S1", "S2", "S3"]
    assert "## ⬜ S1 Rover core" in text
    req = stage_request(plan["stages"][2])
    assert req.startswith("Development plan, stage S3") and "edit pi5_mount" in req
    for st in plan["stages"]:  # the scripted demo has a step for every stage
        assert mock._step(stage_request(st))


@pytest.fixture
def client(tmp_path):
    ws_dir = make_workspace(tmp_path / "ws")
    app = create_app(Settings(_env_file=None, openai_api_key="", anthropic_api_key="",
                              workspace_dir=str(ws_dir), llm_provider="mock", mock_speed=20))
    with TestClient(app) as c:
        c.ws_dir = ws_dir
        yield c


def _until_finished(ws, run_id: str | None = None) -> list:
    """Events up to run_id's run.finished (a new connection first replays the last run)."""
    events = []
    while not events or events[-1].type != "run.finished" or \
            (run_id is not None and events[-1].run_id != run_id):
        events.append(EventAdapter.validate_python(json.loads(ws.receive_text())))
    return events


def test_plan_from_brief_to_a_finished_stage(client):
    assert client.get("/api/plan").json()["exists"] is False
    chat = client.post("/api/plan/chat", json={"message": "Plan it", "restart": True}).json()
    assert chat["ready"] and [s["id"] for s in chat["draft"]["stages"]] == ["S1", "S2", "S3"]
    state = client.post("/api/plan/confirm", json={"plan": chat["draft"]}).json()
    assert state["rev"] == 1 and state["next_stage"] == "S1" and not state["stale"]

    resp = client.post("/api/plan/stages/S2/run")
    assert resp.status_code == 409 and "waits for S1" in resp.json()["detail"]
    with client.websocket_connect("/ws/events") as ws:
        run_id = client.post("/api/plan/stages/S1/run").json()["run_id"]
        events = _until_finished(ws)
        running = [e for e in events if e.type == "plan.updated" and e.state.running_stage == "S1"]
        assert running, "the stage shows as running"
        assert events[-1].outcome == "succeeded", events[-1].summary
        started = next(e for e in events if e.type == "run.started")
        assert started.prompt.startswith("Development plan, stage S1")
        done = EventAdapter.validate_python(json.loads(ws.receive_text()))  # after the finish
    assert done.type == "plan.updated" and done.state.running_stage is None

    state = client.get("/api/plan").json()
    s1 = state["plan"]["stages"][0]
    assert (s1["status"], s1["run_id"], s1["result"]) == ("done", run_id, "3/3 parts merged")
    assert state["next_stage"] == "S2"
    assert client.post("/api/plan/stages/S1/run").status_code == 409  # already done

    # the progress is part of the checkpoint, so a reset restores both together
    repo = DesignRepo(client.ws_dir)
    cp = repo.checkpoints()[-1]
    fm = yaml.safe_load(repo.file_at(cp, "spec/plan.md").split("---\n")[1])
    assert fm["stages"][0]["status"] == "done"


def test_a_cancelled_stage_goes_back_to_todo_and_changes_count_as_off_plan(client):
    chat = client.post("/api/plan/chat", json={"message": "Plan it"}).json()
    client.post("/api/plan/confirm", json={"plan": chat["draft"]})
    with client.websocket_connect("/ws/events") as ws:
        run_id = client.post("/api/plan/stages/S1/run").json()["run_id"]
        assert client.post(f"/api/runs/{run_id}/cancel").status_code == 204
        _until_finished(ws)
    s1 = client.get("/api/plan").json()["plan"]["stages"][0]
    assert s1["status"] == "todo" and s1["result"].startswith("cancelled")

    with client.websocket_connect("/ws/events") as ws:  # an ordinary request, not a stage
        run_id = client.post("/api/runs", json={"prompt": "a small outdoor rover"}).json()["run_id"]
        last = _until_finished(ws, run_id)[-1]
        assert last.outcome == "succeeded", (last.run_id, last.summary)
    plan = client.get("/api/plan").json()["plan"]
    assert [o["request"] for o in plan["off_plan"]] == ["a small outdoor rover"]
    assert plan["stages"][0]["status"] == "todo"


def test_brief_change_makes_the_plan_stale(client):
    chat = client.post("/api/plan/chat", json={"message": "Plan it"}).json()
    client.post("/api/plan/confirm", json={"plan": chat["draft"]})
    brief = client.get("/api/brief").json()["brief"]
    client.post("/api/brief/confirm", json={"brief": {**brief, "priorities": ["Robustness"]},
                                            "changes": ["robustness first"]})
    assert client.get("/api/plan").json()["stale"] is True


def test_the_plan_agent_revises_the_remaining_stages_after_a_stage(client, monkeypatch):
    import app.agents.orchestrator.dev_plan as dp

    async def fake_revise(orch, stage, outcome):
        assert stage["id"] == "S1" and outcome.startswith("done")
        remaining = [s for s in orch.dev_plan()["stages"] if s["status"] != "done"]
        remaining[0] = {**remaining[0], "title": "Cover with a hinge"}
        return {"changes": ["S2 uses a hinge"], "summary": "", "remaining": remaining}

    monkeypatch.setattr(dp, "revise", fake_revise)
    chat = client.post("/api/plan/chat", json={"message": "Plan it"}).json()
    client.post("/api/plan/confirm", json={"plan": chat["draft"]})
    with client.websocket_connect("/ws/events") as ws:
        run_id = client.post("/api/plan/stages/S1/run").json()["run_id"]
        _until_finished(ws, run_id)
        while True:
            e = EventAdapter.validate_python(json.loads(ws.receive_text()))
            if e.type == "plan.updated" and e.changes:
                break
    assert e.changes == ["after S1: S2 uses a hinge"] and e.state.rev == 2
    stages = e.state.plan.stages
    assert stages[0].status == "done" and stages[1].title == "Cover with a hinge"
