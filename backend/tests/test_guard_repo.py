"""Write guard (pure function) and design repo checkpoints/revert — no LLM, no CAD builds."""

from pathlib import Path

from app.agents.guard import GuardPolicy, check
from app.vcs.design_repo import DesignRepo

from .conftest import TEMPLATE


def test_guard_allows_only_own_part_and_scratch(tmp_path):
    p = GuardPolicy(tmp_path, "lidar", "lidar_mount")
    assert check("Write", {"file_path": str(tmp_path / "parts/lidar_mount.py")}, p) is None
    assert check("Edit", {"file_path": "parts/lidar_mount.py"}, p) is None
    assert check("Write", {"file_path": ".scratch/lidar/notes.md"}, p) is None
    assert check("Read", {"file_path": "/etc/passwd"}, p) is None  # reads are not guarded

    other = check("Write", {"file_path": "parts/side_cover.py"}, p)
    assert "only write parts/lidar_mount.py" in other
    spec = check("Edit", {"file_path": str(tmp_path / "spec/interfaces/if_top_deck_front.md")}, p)
    assert "spec/ is read-only" in spec and "propose_spec_change" in spec
    assert check("Write", {"file_path": "parts/../lib/fasteners.py"}, p) is not None
    assert check("Write", {"file_path": "/tmp/elsewhere.py"}, p) is not None


def test_checkpoint_and_revert_keep_history(tmp_path):
    repo = DesignRepo(tmp_path / "ws")
    repo.init_from_template(TEMPLATE)
    assert repo.checkpoints() == ["cp/0"]
    part = repo.path / "parts" / "box.py"
    part.write_text("# v1\n")
    tag, _ = repo.checkpoint("add box")
    assert tag == "cp/1"
    part.write_text("# v2\n")
    repo.checkpoint("change box")
    repo.revert_to("cp/1")
    assert part.read_text() == "# v1\n"
    repo.revert_to("cp/0")
    assert not part.exists()
    log = repo.git("log", "--oneline").splitlines()
    assert len(log) >= 5 and "revert to cp/0" in log[0]  # history preserved
    assert Path(repo.path / ".gitignore").read_text().startswith("build/")


def test_ensure_brings_lib_up_to_date_with_the_template(tmp_path):
    repo = DesignRepo(tmp_path / "ws")
    repo.init_from_template(TEMPLATE)
    old = repo.path / "lib" / "fasteners.py"
    old.write_text("# an older version\n")
    repo.commit("old lib")
    repo.ensure(TEMPLATE)
    assert old.read_text() == (TEMPLATE / "lib" / "fasteners.py").read_text()
    assert "lib: update from the template (lib/fasteners.py)" in repo.git("log", "-1", "--format=%s")
    head = repo.head()
    repo.ensure(TEMPLATE)  # nothing to do
    assert repo.head() == head
