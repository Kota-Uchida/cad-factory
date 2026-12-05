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
    ("bracket moved back", {"camera_bracket": "camera_bracket_moved"}),
    ("removable cover", {"top_cover": "top_cover_v2"}),
]


def test_every_scripted_stage_exists():
    stages = {a.stage for st in (mock.BATTERY, mock.PI5, mock.CAMERA, mock.COVER)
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
])
def test_prompts_match_the_right_step(prompt, kind):
    step = mock._step(prompt)
    if kind == "rover":
        assert [t.part for t in step["tasks"]] == ["battery_holder", "pi5_mount", "camera_bracket"]
    elif kind == "review":
        assert step["review"]["verdict"] == "conflict"
    else:
        assert [t.part for t in step["tasks"]] == ["top_cover"]
