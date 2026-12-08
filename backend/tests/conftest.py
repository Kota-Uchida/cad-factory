"""Shared helpers: throwaway design workspaces built from workspace_template/."""

from __future__ import annotations

import os
import shutil
import sys
import textwrap
from pathlib import Path

import pytest

from app.config import REPO_DIR

TEMPLATE = REPO_DIR / "workspace_template"

# background engineering checks after every checkpoint cost CPU in every app test; the tests
# that cover them turn them on explicitly
os.environ.setdefault("AUTO_CHECKS", "false")
os.environ.setdefault("VISUAL_REVIEW", "false")


def make_workspace(dst: Path) -> Path:
    shutil.copytree(TEMPLATE, dst, ignore=shutil.ignore_patterns("build", "__pycache__"))
    return dst


def add_part(ws: Path, name: str, code: str, note: str | None = None) -> None:
    """Write parts/<name>.py (dedented) and, optionally, spec/parts/<name>.md."""
    (ws / "parts" / f"{name}.py").write_text(textwrap.dedent(code))
    if note is not None:
        (ws / "spec" / "parts" / f"{name}.md").write_text(textwrap.dedent(note).lstrip())


def load_ws_spec(ws: Path) -> dict:
    sys.path.insert(0, str(ws))
    try:
        from lib.spec_loader import load_spec

        return load_spec(ws / "spec")
    finally:
        sys.path.remove(str(ws))
        sys.modules.pop("lib.spec_loader", None)
        sys.modules.pop("lib", None)


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    return make_workspace(tmp_path / "ws")


@pytest.fixture(scope="session")
def shared_build_root(tmp_path_factory) -> Path:
    """One build cache for the whole session. Safe because cache keys hash the part script,
    lib/ and the geometry-relevant spec: tests that change the spec get their own keys, and
    template parts (the slow ones) are built once."""
    return tmp_path_factory.mktemp("shared_build")
