"""REST + WebSocket behaviour of the backend (DESIGN §7.4)."""

import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models.common import CONTRACT_VERSION
from app.models.events import EventAdapter

from .conftest import make_workspace

# explicit, so the tests do not depend on the shell environment (env vars beat defaults)
NO_KEYS = {"_env_file": None, "openai_api_key": "", "anthropic_api_key": ""}


@pytest.fixture(scope="module")
def ws_dir(tmp_path_factory):
    return make_workspace(tmp_path_factory.mktemp("api") / "ws")


@pytest.fixture(scope="module")
def client(ws_dir):
    """No LLM configured: the assembly, pick and history work; runs answer 501."""
    app = create_app(Settings(**NO_KEYS, workspace_dir=str(ws_dir), llm_provider="openai",
                              mock_intent=True, runout_enabled=False))
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def mock_client(ws_dir):
    """Scripted demo agents, slowed down so a run stays active during the test."""
    app = create_app(Settings(**NO_KEYS, workspace_dir=str(ws_dir), llm_provider="mock",
                              mock_speed=0.05))
    with TestClient(app) as c:
        yield c


def _receive_until(ws, event_type, limit=500):
    seen = []
    for _ in range(limit):
        event = EventAdapter.validate_python(json.loads(ws.receive_text()))
        seen.append(event)
        if event.type == event_type:
            return seen
    raise AssertionError(f"no {event_type} within {limit} events")


def test_health(client):
    assert client.get("/api/health").json() == {
        "status": "ok", "contract_version": CONTRACT_VERSION, "agents_available": False,
        "mock_intent": True, "runout_enabled": False, "llm_provider": "openai"}


def test_initial_assembly_is_the_template(client):
    body = client.get("/api/assembly").json()
    assert {"chassis_base", "wheel_hubs", "wheels"} <= {p["part"] for p in body["parts"]}
    assert body["active_run_id"] is None
    for p in body["parts"]:
        assert client.get(p["glb_url"]).status_code == 200


def test_ws_connect_gets_current_state(client):
    with client.websocket_connect("/ws/events") as ws:
        first = EventAdapter.validate_python(json.loads(ws.receive_text()))
    assert first.type == "assembly.updated"


def test_runs_need_an_llm(client):
    resp = client.post("/api/runs", json={"prompt": "add a mount"})
    assert resp.status_code == 501 and "LLM_PROVIDER=mock" in resp.json()["detail"]


def test_unknown_request_fields_are_rejected(client):
    assert client.post("/api/runs", json={"prompt": "x", "mode": "mock"}).status_code == 422


def test_sending_a_part_back_needs_a_note(client):
    url = "/api/runs/r_x/agents/a/signoff"
    assert client.post(url, json={"decision": "send_back", "note": "  "}).status_code == 422
    assert client.post(url, json={"answers": [{"n": 1, "answer": "other"}]}).status_code == 422
    assert client.post(url, json={}).status_code == 422
    assert client.post(url, json={"answers": [{"n": 1, "answer": "fix"}]}).status_code == 404
    # a valid request reaches the run check (no such run here)
    assert client.post(url, json={"decision": "accept"}).status_code == 404


def test_run_start_and_cancel(mock_client):
    assert mock_client.get("/api/health").json()["agents_available"] is True
    with mock_client.websocket_connect("/ws/events") as ws:
        resp = mock_client.post("/api/runs", json={"prompt": "an RC car for outdoor use"})
        assert resp.status_code == 202
        run_id = resp.json()["run_id"]
        assert mock_client.get("/api/assembly").json()["active_run_id"] == run_id
        assert mock_client.post(f"/api/runs/{run_id}/cancel").status_code == 204
        events = _receive_until(ws, "run.finished")
    assert events[-1].outcome == "cancelled" and events[-1].run_id == run_id
    assert mock_client.post("/api/runs/nope/cancel").status_code == 404


def _annotation(hits, note="LiDAR mount here"):
    view = {"view_id": "v1", "base_png": "data:image/png;base64,AA==",
            "annotated_png": "data:image/png;base64,AA==",
            "camera": {"position": [300, -300, 300], "target": [0, 0, 40], "up": [0, 0, 1],
                       "fov": 45, "viewport": {"width": 1280, "height": 720}}}
    stroke = {"view_id": "v1", "kind": "circle", "pixels": [[10, 10], [20, 20]], "hits": hits}
    return {"views": [view], "callouts": [{"id": 1, "note": note, "strokes": [stroke]}]}


def test_mock_intent_region_comes_from_hits(client):
    hits = [{"point": [55, 20, 40], "normal": [0, 0, 1], "part": "chassis_base"},
            {"point": [65, -30, 40], "normal": [0, 0, 1], "part": "chassis_base"}]
    body = client.post("/api/intent", json={"annotation": _annotation(hits)}).json()
    assert body["needs_clarification"] is False
    c = body["intent"]["callouts"][0]
    assert c["action"] == "add_part" and c["feature"] == "mount"
    assert c["new_part_id"] == "sensor_mount" and c["target_parts"] == ["chassis_base"]
    assert c["region"] == {"min": [55, -30, 40], "max": [65, 20, 40]}


def test_mock_intent_asks_when_stroke_misses(client):
    body = client.post("/api/intent", json={"annotation": _annotation([])}).json()
    assert body["needs_clarification"] is True and body["intent"]["open_questions"]


def test_annotation_must_be_consistent(client):
    bad = _annotation([])
    bad["callouts"][0]["strokes"][0]["view_id"] = "nope"
    assert client.post("/api/intent", json={"annotation": bad}).status_code == 422
    bad = _annotation([])
    bad["views"][0]["base_png"] = "http://example.com/x.png"
    assert client.post("/api/intent", json={"annotation": bad}).status_code == 422


def test_a_run_needs_a_prompt_or_a_sketch(mock_client):
    assert mock_client.post("/api/runs", json={"prompt": "  "}).status_code == 422


def test_a_sketch_waits_for_the_active_run(mock_client):
    run_id = mock_client.post("/api/runs", json={"prompt": "a rover"}).json()["run_id"]
    resp = mock_client.post("/api/runs", json={"annotation": _annotation([])})
    assert resp.status_code == 409 and "sketch" in resp.json()["detail"]
    assert mock_client.post(f"/api/runs/{run_id}/cancel").status_code == 204


def test_root_serves_the_built_ui_or_explains_how_to_build_it(ws_dir, tmp_path, monkeypatch):
    import app.main as main_mod

    settings = Settings(**NO_KEYS, workspace_dir=str(ws_dir))
    monkeypatch.setattr(main_mod, "FRONTEND_DIST", tmp_path / "missing")
    body = TestClient(create_app(settings)).get("/").text  # no lifespan: nothing is built
    assert "npm run build" in body

    dist = tmp_path / "dist"
    (dist / "static").mkdir(parents=True)
    (dist / "index.html").write_text("<div id=root></div>")
    (dist / "static" / "app.js").write_text("console.log(1)")
    monkeypatch.setattr(main_mod, "FRONTEND_DIST", dist)
    c = TestClient(create_app(settings))
    assert c.get("/").text == "<div id=root></div>"
    assert c.get("/static/app.js").status_code == 200
    assert c.get("/api/health").json()["status"] == "ok"  # the API still wins


def test_the_mock_drafts_the_demo_brief(tmp_path):
    app = create_app(Settings(**NO_KEYS, workspace_dir=str(tmp_path / "ws"), llm_provider="mock",
                              mock_speed=100))
    with TestClient(app) as c:
        resp = c.post("/api/brief/chat", json={"message": "a small rover", "restart": True})
        assert resp.status_code == 200
        body = resp.json()
        assert body["ready"] and body["draft"]["principles"][0]["severity"] == "critical"
        assert c.post("/api/brief/confirm", json={"brief": body["draft"]}).json()["exists"]
