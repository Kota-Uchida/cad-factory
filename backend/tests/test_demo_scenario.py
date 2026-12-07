"""The scripted hackathon demo's part stages build and pass the gate in every state the demo
shows (LLM_PROVIDER=mock relies on these files)."""

import shutil

import pytest

from app.agents.demo import mock
from app.cad.runner import build_all
from app.cad.verifier import verify
from app.spec.store import SpecStore

from .conftest import make_workspace

STATES = [
    ("first versions", {"battery_holder": "battery_holder_v1", "pi5_mount": "pi5_mount_v1",
                        "camera_bracket": "camera_bracket_v1"}),
    ("run 1 done", {"battery_holder": "battery_holder_v2", "pi5_mount": "pi5_mount_v2",
                    "camera_bracket": "camera_bracket_v2"}),
    ("checks fixed", {"pi5_mount": "pi5_mount_v3"}),
    ("bracket moved back", {"camera_bracket": "camera_bracket_moved"}),
    ("removable cover", {"top_cover": "top_cover_v2"}),
    ("sketched vents", {"pi5_mount": "pi5_mount_vents"}),
]


def test_every_scripted_stage_exists():
    stages = {a.stage for st in (mock.BATTERY, mock.PI5, mock.CAMERA, mock.COVER, mock.PI5_VENTS)
              for a in st.script + [x for _, acts in st.on_message for x in acts] if a.stage}
    for stage in stages:
        assert (mock.PARTS / f"{stage}.py").is_file(), stage


def test_demo_states_pass_the_gate(tmp_path):
    ws = make_workspace(tmp_path / "ws")
    store = SpecStore(ws / "spec")
    for name, parts in STATES:
        for part, stage in parts.items():
            shutil.copy(mock.PARTS / f"{stage}.py", ws / "parts" / f"{part}.py")
        builds = build_all(ws, ws / "build")
        assert all(b.ok for b in builds.values()), (name, {p: b.error for p, b in builds.items() if not b.ok})
        result = verify(builds, store.build_spec(), tmp_path / "gate")
        assert result.conflicts == [], (name, [c.message for c in result.conflicts])


@pytest.mark.parametrize(("prompt", "kind"), [
    ("I'd like a small outdoor rover with a battery I can swap from the top", "rover"),
    ("Add a fixed top panel to close the top.", "review"),
    (mock.COVER_PROMPT, "cover"),
    ("Sketch callouts:\n- ① edit_part: Cut vent slots here", "vents"),
])
def test_prompts_match_the_right_step(prompt, kind):
    step = mock._step(prompt)
    if kind == "rover":
        assert [t.part for t in step["tasks"]] == ["battery_holder", "pi5_mount", "camera_bracket"]
    elif kind == "vents":
        assert [t.part for t in step["tasks"]] == ["pi5_mount"]
    elif kind == "review":
        assert step["review"]["verdict"] == "conflict"
    else:
        assert [t.part for t in step["tasks"]] == ["top_cover"]


def test_scripted_run_merges_all_parts(tmp_path):
    """The whole mock run through the API: review, plan, three workers, gate, merge.
    (The demo is the no-key backup and the e2e target, so a broken worker path must fail CI.)"""
    import json

    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app
    from app.models.events import EventAdapter

    ws_dir = make_workspace(tmp_path / "ws")
    app = create_app(Settings(_env_file=None, openai_api_key="", anthropic_api_key="",
                              workspace_dir=str(ws_dir), llm_provider="mock", mock_speed=20))
    def until_finished(ws) -> list:
        events = []
        while not events or events[-1].type != "run.finished":
            events.append(EventAdapter.validate_python(json.loads(ws.receive_text())))
        return events

    with TestClient(app) as c, c.websocket_connect("/ws/events") as ws:
        run_id = c.post("/api/runs", json={"prompt": "a small outdoor rover"}).json()["run_id"]
        events = until_finished(ws)
        crashes = [e.message for e in events if e.type == "log" and "crashed" in e.message]
        assert crashes == []
        finished = events[-1]
        assert (finished.run_id, finished.outcome) == (run_id, "succeeded"), finished.summary
        merged = {e.part for e in events if e.type == "agent.update" and e.status == "merged"}
        assert merged == {"battery_holder", "pi5_mount", "camera_bracket"}
        assert any(e.type == "agent.tool" and e.tool == "write_part" and e.status == "ok"
                   for e in events)

        # sketch on the result (DESIGN §8): an unclear callout stops before modelling ...
        top = [{"point": [0, 0, 60], "normal": [0, 0, 1], "part": "battery_holder"}]
        unclear = _sketch([("Add a removable cover here", top), ("and this?", [])])
        assert c.post("/api/runs", json={"annotation": unclear}).status_code == 202
        events = until_finished(ws)
        parsed = next(e for e in events if e.type == "intent.parsed")
        assert parsed.intent.open_questions and "②" in parsed.intent.open_questions[0]
        assert events[-1].outcome == "cancelled" and "clarification" in events[-1].summary
        assert not any(e.type == "run.started" for e in events)

        # ... and a clear one runs the scripted cover step with the sketch in its context
        sketch = _sketch([("Add a removable cover here", top)])
        assert c.post("/api/runs", json={"annotation": sketch}).status_code == 202
        events = until_finished(ws)
        parsed = next(e for e in events if e.type == "intent.parsed").intent
        assert [(x.action, x.target_parts) for x in parsed.callouts] == \
            [("add_part", ["battery_holder"])]
        started = next(e for e in events if e.type == "run.started")
        assert [a.part for a in started.agents] == ["top_cover"] and "①" in started.prompt
        assert events[-1].outcome == "succeeded", events[-1].summary


def _sketch(callouts):
    png = "data:image/png;base64,AA=="
    cam = {"position": [300, -300, 300], "target": [0, 0, 40], "up": [0, 0, 1], "fov": 45,
           "viewport": {"width": 1280, "height": 720}}
    return {"views": [{"view_id": "v1", "camera": cam, "base_png": png, "annotated_png": png}],
            "callouts": [{"id": i, "note": note, "strokes": [
                {"view_id": "v1", "kind": "circle", "pixels": [[0, 0]], "hits": hits}]}
                for i, (note, hits) in enumerate(callouts, 1)]}
