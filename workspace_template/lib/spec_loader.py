"""Load spec/ notes into the dict passed to every part's ``build(spec)``.

Shape of the result::

    {
        "project": {...frontmatter of project.md...},
        "parts": {"chassis_base": {...}, ...},
        "interfaces": {"if_top_deck_front": {...}, ...},
        "keepouts": {"ko_wheels": {...}, ...},
    }

Only frontmatter is loaded; note bodies are rationale for humans and agents.
"""

from __future__ import annotations

from pathlib import Path

import yaml

KIND_DIRS = {"parts": "parts", "interfaces": "interfaces", "keepouts": "keepouts"}


def read_frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return {}
    _, fm, _ = text.split("---", 2)
    return yaml.safe_load(fm) or {}


def load_spec(spec_dir: str | Path) -> dict:
    spec_dir = Path(spec_dir)
    spec: dict = {"project": {}, "parts": {}, "interfaces": {}, "keepouts": {}}
    project = spec_dir / "project.md"
    if project.exists():
        spec["project"] = read_frontmatter(project)
    for key, sub in KIND_DIRS.items():
        for note in sorted((spec_dir / sub).glob("*.md")):
            fm = read_frontmatter(note)
            spec[key][fm.get("id", note.stem)] = fm
    return spec


def interface(spec: dict, interface_id: str) -> dict:
    """Return an interface's frontmatter or raise a KeyError that names what exists."""
    try:
        return spec["interfaces"][interface_id]
    except KeyError:
        known = ", ".join(sorted(spec["interfaces"])) or "none"
        raise KeyError(f"unknown interface {interface_id!r}; known: {known}") from None
