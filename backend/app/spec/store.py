"""SpecStore: the only writer of ``spec/`` notes (DESIGN §4.1, §5.3).

Notes are Markdown files with YAML frontmatter. The store parses them, searches them for
workers (``read_spec`` / ``search_spec`` tools), writes changes (bumping ``rev``), and
computes the **spec diff**: which fields changed and which parts are affected.

Affected parts (DESIGN §5.3):
- interface / keep-out note → its ``owner`` + ``dependents``
- part note → that part
- ``project.md`` → every part
- then transitively: any part whose note ``depends_on`` a *dependent* (or a changed part).
  Not via the owner: nearly everything depends on the chassis, but a change to one of its
  interfaces only concerns that interface's consumers (demo step 6: the battery agent keeps
  going when the front deck holes move).
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ..models.events import SpecFieldChange

KIND_DIRS = {"part": "parts", "interface": "interfaces", "keepout": "keepouts"}
WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")
IGNORED_DIFF_FIELDS = {"rev"}


@dataclass
class Note:
    id: str
    kind: str
    path: Path  # relative to the spec dir
    frontmatter: dict
    body: str

    @property
    def rev(self) -> int:
        return int(self.frontmatter.get("rev", 0))

    @property
    def links(self) -> set[str]:
        return {m.strip() for m in WIKILINK.findall(self.body)}

    def text(self) -> str:
        fm = yaml.safe_dump(self.frontmatter, sort_keys=False, default_flow_style=None,
                            allow_unicode=True, width=100)
        return f"---\n{fm}---\n{self.body.lstrip(chr(10))}"


@dataclass
class SpecDiff:
    changes: list[SpecFieldChange] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    affected_parts: list[str] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not self.changes


def parse_note(path: Path, spec_dir: Path) -> Note:
    text = path.read_text(encoding="utf-8")
    fm: dict = {}
    body = text
    if text.startswith("---"):
        _, raw, body = text.split("---", 2)
        fm = yaml.safe_load(raw) or {}
    rel = path.relative_to(spec_dir)
    kind = fm.get("kind") or ("project" if rel.name == "project.md" else rel.parent.name)
    return Note(id=str(fm.get("id", path.stem)), kind=kind, path=rel, frontmatter=fm,
                body=body.lstrip("\n"))


def flatten(value: Any, prefix: str = "") -> dict[str, Any]:
    """Dotted paths for diffing. Lists of mappings are indexed (``holes[0].x``); lists of
    scalars are compared as a whole (``dependents``)."""
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            out.update(flatten(v, f"{prefix}.{k}" if prefix else str(k)))
        return out
    if isinstance(value, list) and any(isinstance(v, (dict, list)) for v in value):
        out = {}
        for i, v in enumerate(value):
            out.update(flatten(v, f"{prefix}[{i}]"))
        return out
    return {prefix: value}


def _set_path(data: dict, dotted: str, value: Any) -> None:
    """Set ``a.b[0].c`` inside nested dicts/lists, creating dicts as needed."""
    tokens = re.findall(r"[^.\[\]]+|\[\d+\]", dotted)
    cur: Any = data
    for i, tok in enumerate(tokens):
        last = i == len(tokens) - 1
        if tok.startswith("["):
            idx = int(tok[1:-1])
            if last:
                cur[idx] = value
            else:
                cur = cur[idx]
        elif last:
            cur[tok] = value
        else:
            cur = cur.setdefault(tok, {})


class SpecStore:
    def __init__(self, spec_dir: Path, on_write: Callable[[list[Path], str], None] | None = None):
        """``on_write(paths, message)`` is called after a write (M2: commit to the design
        repo)."""
        self.dir = Path(spec_dir)
        self.on_write = on_write

    # ------------------------------------------------------------------ reading

    def load(self) -> dict[str, Note]:
        notes = {}
        for path in sorted(self.dir.rglob("*.md")):
            note = parse_note(path, self.dir)
            notes[note.id] = note
        return notes

    def get(self, note_id: str) -> Note:
        notes = self.load()
        if note_id not in notes:
            raise KeyError(f"unknown spec note {note_id!r}; known: {', '.join(sorted(notes))}")
        return notes[note_id]

    def build_spec(self) -> dict:
        """The dict parts receive in ``build(spec)`` (same shape as lib/spec_loader.py)."""
        spec: dict = {"project": {}, "parts": {}, "interfaces": {}, "keepouts": {}}
        for note in self.load().values():
            if note.kind == "project":
                spec["project"] = note.frontmatter
            elif note.kind in KIND_DIRS:
                spec[KIND_DIRS[note.kind]][note.id] = note.frontmatter
        return spec

    def search(self, query: str, limit: int = 5) -> list[tuple[str, float, str]]:
        """Keyword search over ids, frontmatter and bodies → (note id, score, snippet)."""
        terms = [t for t in re.findall(r"[a-z0-9_.]+", query.lower()) if len(t) > 1]
        hits = []
        for note in self.load().values():
            fm_text = yaml.safe_dump(note.frontmatter).lower()
            body = note.body.lower()
            score = 0.0
            for t in terms:
                score += 5.0 * (t in note.id.lower()) + 2.0 * fm_text.count(t) + body.count(t)
            if score > 0:
                line = next((ln for ln in note.body.splitlines()
                             if any(t in ln.lower() for t in terms)), note.body[:160])
                hits.append((note.id, score, line.strip()[:200]))
        hits.sort(key=lambda h: (-h[1], h[0]))
        return hits[:limit]

    # ------------------------------------------------------------------ dependencies

    def affected_parts(self, note_ids: list[str], notes: dict[str, Note] | None = None
                       ) -> list[str]:
        notes = notes or self.load()
        parts = {n.id for n in notes.values() if n.kind == "part"}
        affected: set[str] = set()
        frontier: set[str] = set()  # parts whose consumers must follow them
        for nid in note_ids:
            note = notes.get(nid)
            if note is None:
                continue
            if note.kind == "project":
                affected |= parts
            elif note.kind == "part":
                affected.add(note.id)
                frontier.add(note.id)
            else:
                # The owner provides the interface: it is affected, but its *other* consumers
                # use other interfaces and are not. Only the dependents propagate.
                if note.frontmatter.get("owner"):
                    affected.add(note.frontmatter["owner"])
                deps = set(note.frontmatter.get("dependents") or [])
                affected |= deps
                frontier |= deps
        while frontier:  # transitive depends_on, from the frontier only
            nxt = {n.id for n in notes.values()
                   if n.kind == "part" and n.id not in affected
                   and frontier & set(n.frontmatter.get("depends_on") or [])}
            affected |= nxt
            frontier = nxt
        return sorted(affected)

    # ------------------------------------------------------------------ diff + write

    def diff(self, old: dict[str, Note], new: dict[str, Note]) -> SpecDiff:
        changes: list[SpecFieldChange] = []
        touched: list[str] = []
        for nid in sorted(set(old) | set(new)):
            a = flatten(old[nid].frontmatter) if nid in old else {}
            b = flatten(new[nid].frontmatter) if nid in new else {}
            note_changes = [
                SpecFieldChange(note=nid, field=k, old=a.get(k), new=b.get(k))
                for k in sorted(set(a) | set(b))
                if k not in IGNORED_DIFF_FIELDS and a.get(k) != b.get(k)
            ]
            if nid not in old or nid not in new:
                note_changes = note_changes or [SpecFieldChange(
                    note=nid, field="*", old=None if nid not in old else "exists",
                    new=None if nid not in new else "exists")]
            if note_changes:
                touched.append(nid)
                changes += note_changes
        affected = self.affected_parts(touched, {**old, **new})
        return SpecDiff(changes=changes, notes=touched, affected_parts=affected)

    def write(self, note_id: str, updates: dict[str, Any], body: str | None = None,
              message: str | None = None) -> SpecDiff:
        """Apply ``{dotted.path: value}`` to a note's frontmatter, bump ``rev``, save."""
        before = self.load()
        if note_id not in before:
            raise KeyError(f"unknown spec note {note_id!r}")
        note = copy.deepcopy(before[note_id])
        for path, value in updates.items():
            _set_path(note.frontmatter, path, value)
        if body is not None:
            note.body = body
        after = {**before, note_id: note}
        diff = self.diff(before, after)
        if diff.empty and body is None:
            return diff
        note.frontmatter["rev"] = note.rev + 1
        (self.dir / note.path).write_text(note.text(), encoding="utf-8")
        if self.on_write:
            self.on_write([note.path], message or f"spec: update {note_id}")
        return diff

    def create(self, kind: str, note_id: str, frontmatter: dict, body: str,
               message: str | None = None) -> SpecDiff:
        if kind not in KIND_DIRS:
            raise ValueError(f"kind must be one of {sorted(KIND_DIRS)}")
        before = self.load()
        if note_id in before:
            raise KeyError(f"spec note {note_id!r} already exists")
        fm = {"id": note_id, "kind": kind, "rev": 1, **frontmatter}
        note = Note(note_id, kind, Path(KIND_DIRS[kind]) / f"{note_id}.md", fm, body)
        (self.dir / note.path).parent.mkdir(parents=True, exist_ok=True)
        (self.dir / note.path).write_text(note.text(), encoding="utf-8")
        if self.on_write:
            self.on_write([note.path], message or f"spec: add {note_id}")
        return self.diff(before, {**before, note_id: note})
