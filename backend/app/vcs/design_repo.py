"""The design repo (DESIGN §4): a separate git repo created from workspace_template/.

Demo-scope version (decided 2026-12-05): no per-agent worktrees. Agents edit only their own
``parts/<part>.py`` in one shared working tree (enforced by the guard), so file-level
interference cannot happen; geometry interference is caught by the gate. Git provides
checkpoints (``cp/<n>`` tags) and revert-by-new-commit.
"""

from __future__ import annotations

import shutil
import subprocess
import threading
from pathlib import Path

GITIGNORE = "build/\n__pycache__/\n.scratch/\n"


class DesignRepo:
    def __init__(self, path: Path) -> None:
        self.path = Path(path).resolve()
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ git plumbing

    def git(self, *args: str, check: bool = True) -> str:
        proc = subprocess.run(
            ["git", "-c", "user.name=CadFactory", "-c", "user.email=agents@cadfactory.local",
             *args],
            cwd=self.path, capture_output=True, text=True, check=False,
        )
        if check and proc.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
        return proc.stdout.strip()

    @property
    def exists(self) -> bool:
        return (self.path / ".git").exists()

    # ------------------------------------------------------------------ lifecycle

    def init_from_template(self, template: Path) -> None:
        if str(self.path).startswith("/mnt/"):
            raise RuntimeError("keep the design workspace on the Linux filesystem, not /mnt/")
        shutil.copytree(template, self.path, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("build", "__pycache__"))
        (self.path / ".gitignore").write_text(GITIGNORE)
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "cp/0: template (chassis, wheels, hubs)")
        self.git("tag", "cp/0")

    def ensure(self, template: Path) -> None:
        if not self.exists:
            self.init_from_template(template)
        else:
            self.sync_lib(template)

    def sync_lib(self, template: Path) -> list[str]:
        """Bring ``lib/`` up to date with the template. It is framework code (screw helpers,
        shapes) that agents cannot edit, so a workspace made by an older version, or reset to
        an old checkpoint, would otherwise keep old gate rules. Returns the updated files."""
        src = Path(template) / "lib"
        changed = []
        for f in sorted(src.glob("*.py")):
            dst = self.path / "lib" / f.name
            if not dst.exists() or dst.read_bytes() != f.read_bytes():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, dst)
                changed.append(f"lib/{f.name}")
        if changed:
            self.commit(f"lib: update from the template ({', '.join(changed)})",
                        paths=changed)
        return changed

    # ------------------------------------------------------------------ commits

    def commit(self, message: str, author: str = "orchestrator", paths: list[str] | None = None
               ) -> str | None:
        """Commit ``paths`` (default: everything) as ``author``; None if nothing changed."""
        with self._lock:
            self.git("add", "-A", *(paths or []))
            if not self.git("status", "--porcelain", *(paths or [])) and \
                    not self.git("diff", "--cached", "--name-only"):
                return None
            self.git("commit", "-q", "--author", f"{author} <{author}@cadfactory.local>",
                     "-m", message)
            return self.head()

    def head(self) -> str:
        return self.git("rev-parse", "--short", "HEAD")

    def checkpoint(self, summary: str) -> tuple[str, str]:
        """Commit whatever is pending and tag it ``cp/<n>``. Returns (tag, commit)."""
        self.commit(f"checkpoint: {summary}")
        with self._lock:
            n = len(self.checkpoints())
            tag = f"cp/{n}"
            self.git("tag", "-a", tag, "-m", summary)
            return tag, self.head()

    def checkpoints(self) -> list[str]:
        tags = self.git("tag", "--list", "cp/*").splitlines()
        return sorted(tags, key=lambda t: int(t.split("/")[1]))

    def revert_to(self, tag: str) -> str:
        """New commit whose tree equals ``tag`` (history is kept)."""
        with self._lock:
            self.git("rm", "-r", "-q", "--cached", ".")
            self.git("read-tree", tag)
            self.git("checkout-index", "-a", "-f")
            self.git("clean", "-fdq", "-e", "build/")
            self.git("commit", "-q", "--allow-empty", "-m", f"revert to {tag}")
            return self.head()

    def checkpoint_list(self) -> list[dict]:
        """[{tag, commit, summary}] oldest first."""
        out = []
        for tag in self.checkpoints():
            summary = self.git("tag", "-l", "--format=%(contents:subject)", tag) or tag
            commit = self.git("rev-list", "-n", "1", "--abbrev-commit", tag)
            out.append({"tag": tag, "commit": commit,
                        "summary": "template (chassis, wheels, hubs)" if tag == "cp/0"
                        else summary})
        return out

    def file_at(self, rev: str, path: str) -> str | None:
        out = subprocess.run(["git", "show", f"{rev}:{path}"], cwd=self.path,
                             capture_output=True, text=True, check=False)
        return out.stdout if out.returncode == 0 else None
