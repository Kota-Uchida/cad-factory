"""API + WebSocket behaviour of the M0.5 mock backend."""

import json

import pytest
from fastapi.testclient import TestClient

from app.config import FIXTURES_DIR, Settings
from app.main import create_app
from app.models.events import EventAdapter
from app.replay import load_fixture


@pytest.fixture
def client():
    app = create_app(Settings(mock_llm=True, mock_intent=True, mock_speed=1000.0,
                              _env_file=None, openai_api_key="", anthropic_api_key=""))
    with TestClient(app) as c:
        yield c


def _receive_until(ws, event_type, limit=200):
    seen = []
    for _ in range(limit):
        event = EventAdapter.validate_python(json.loads(ws.receive_text()))
        seen.append(event)
        if event.type == event_type:
            return seen
    raise AssertionError(f"no {event_type} within {limit} events")


def test_health(client):
    body = client.get("/api/health").json()
    assert body == {"status": "ok", "contract_version": "0.7.0", "default_mode": "mock",
                    "mock_intent": True, "runout_enabled": False,
                    "llm_provider": "openai"}


def test_initial_assembly_is_chassis(client):
    body = client.get("/api/assembly").json()
    assert [p["part"] for p in body["parts"]] == ["chassis_base", "wheel_hubs", "wheels"]
    assert body["active_run_id"] is None
    assert client.get(body["assembly_url"]).status_code == 200


def test_ws_connect_gets_current_state(client):
    with client.websocket_connect("/ws/events") as ws:
        first = EventAdapter.validate_python(json.loads(ws.receive_text()))
    assert first.type == "assembly.updated"


def test_mock_run_streams_full_storyline(client):
    fixture = load_fixture(FIXTURES_DIR / "demo_run.jsonl")
    expected = [e.type for e in fixture if e.run_id is not None]
    with client.websocket_connect("/ws/events") as ws:
        _receive_until(ws, "assembly.updated")
        resp = client.post("/api/runs", json={"prompt": "demo"})
        assert resp.status_code == 202
        run_id = resp.json()["run_id"]
        events = _receive_until(ws, "run.finished")
    assert [e.type for e in events] == expected
    assert {e.run_id for e in events} == {run_id}
    seqs = [e.seq for e in events]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
    assert events[-1].outcome == "succeeded"

    state = client.get("/api/assembly").json()
    assert len(state["parts"]) == 6 and state["last_report"]["passed"] is True


def test_second_run_while_busy_is_409_and_cancel_works():
    app = create_app(Settings(mock_speed=0.01, _env_file=None, openai_api_key="", anthropic_api_key=""))  # slow: stays active
    with TestClient(app) as c, c.websocket_connect("/ws/events") as ws:
        run_id = c.post("/api/runs", json={"prompt": "demo"}).json()["run_id"]
        assert c.post("/api/runs", json={"prompt": "again"}).status_code == 409
        assert c.post(f"/api/runs/{run_id}/cancel").status_code == 204
        events = _receive_until(ws, "run.finished")
        assert events[-1].outcome == "cancelled"
        assert c.post("/api/runs/nope/cancel").status_code == 404


def test_real_mode_not_available_yet(client):
    resp = client.post("/api/runs", json={"prompt": "demo", "mode": "real"})
    assert resp.status_code == 501


def test_unknown_request_fields_are_rejected(client):
    assert client.post("/api/runs", json={"prompt": "x", "bogus": 1}).status_code == 422


def _annotation(hits):
    return {
        "base_png": "data:image/png;base64,AA==",
        "annotated_png": "data:image/png;base64,AA==",
        "camera": {"position": [300, -300, 300], "target": [0, 0, 40], "up": [0, 0, 1],
                   "fov": 45, "viewport": {"width": 1280, "height": 720}},
        "strokes": [{"kind": "circle", "pixels": [[10, 10], [20, 20]], "hits": hits}],
    }


def test_mock_intent_region_comes_from_hits(client):
    hits = [{"point": [55, 20, 40], "normal": [0, 0, 1], "part": "chassis_base"},
            {"point": [65, -30, 40], "normal": [0, 0, 1], "part": "chassis_base"}]
    body = client.post("/api/intent", json={"prompt": "LiDAR mount here",
                                            "annotation": _annotation(hits)}).json()
    assert body["needs_clarification"] is False
    a = body["intent"]["annotations"][0]
    assert a["feature"] == "mount" and a["suggested_part_id"] == "lidar_mount"
    assert a["target_parts"] == ["chassis_base"]
    assert a["region"] == {"min": [55, -30, 40], "max": [65, 20, 40]}


def test_mock_intent_asks_when_stroke_misses(client):
    body = client.post("/api/intent", json={"prompt": "something here",
                                            "annotation": _annotation([])}).json()
    assert body["needs_clarification"] is True and body["intent"]["open_questions"]
