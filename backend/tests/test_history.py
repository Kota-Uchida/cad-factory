"""Run history is rebuilt from the persisted event logs."""

import json

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_history_lists_agents_added_during_the_run(tmp_path):
    runs = tmp_path / "build" / "_runs"
    runs.mkdir(parents=True)
    planned = {"agent_id": "a", "part": "plate", "color": "#000000", "task": "t", "after": None}
    events = [
        {"type": "run.started", "ts": "2026-01-01T00:00:00Z", "prompt": "p", "mode": "real",
         "agents": [planned]},
        *({"type": "agent.update", "agent_id": a, "part": part, "color": "#000000"}
          for a, part in (("a", "plate"), ("b", "box"), ("b", "box"))),
    ]
    (runs / "r_1.jsonl").write_text("\n".join(json.dumps(e) for e in events))
    app = create_app(Settings(_env_file=None, workspace_dir=str(tmp_path)))
    agents = TestClient(app).get("/api/history").json()["runs"][0]["agents"]
    assert [(a["agent_id"], a["part"]) for a in agents] == [("a", "plate"), ("b", "box")]
