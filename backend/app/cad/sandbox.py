"""Guardrails for running agent-written part scripts (see SECURITY.md).

Part scripts are Python written by an LLM and executed on the user's machine. Two layers:

1. ``child_env()`` — the build subprocess gets an allowlisted environment, so API keys,
   tokens and other secrets in the backend's environment never reach the script.
2. ``harden()`` — called inside the build subprocess *before* the script is imported:
   resource limits (memory, CPU time, file size) and a Python audit hook that blocks
   network access, starting other programs, and writing / deleting files outside the
   build's output folder and the temp dir.

The audit hook is a guardrail against mistakes and casual misuse, not a security boundary:
native code (e.g. via ctypes) can bypass it. For full isolation run the backend in the
Docker setup, which has no network access for builds.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

# Variables a build legitimately needs; everything else (API keys, tokens, …) is dropped.
ENV_ALLOW = {"PATH", "HOME", "LANG", "LANGUAGE", "TZ", "TMPDIR", "TEMP", "TMP",
             "SYSTEMROOT", "USERPROFILE"}
ENV_ALLOW_PREFIXES = ("LC_", "CADFACTORY_BUILD_")

DEFAULT_MEMORY_MB = 4096
DEFAULT_FILE_MB = 512


def child_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items()
           if k in ENV_ALLOW or k.startswith(ENV_ALLOW_PREFIXES)}
    env.update(extra or {})
    return env


class SandboxViolation(PermissionError):
    """Raised inside a part script that tries something builds may not do."""


_BLOCKED_EVENTS = {
    "socket.connect": "network access",
    "socket.bind": "network access",
    "socket.sendto": "network access",
    "subprocess.Popen": "starting other programs",
    "os.system": "starting other programs",
    "os.exec": "starting other programs",
    "os.posix_spawn": "starting other programs",
    "os.spawn": "starting other programs",
    "os.fork": "starting other programs",
    "os.forkpty": "starting other programs",
    "pty.spawn": "starting other programs",
    "ctypes.dlopen": "loading native libraries",
}
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
_PATH_EVENTS = {"os.remove", "os.rmdir", "os.rename", "os.mkdir", "os.chmod", "os.chown",
                "os.truncate", "os.symlink", "os.link", "shutil.rmtree", "shutil.copyfile",
                "shutil.move"}


def _limits(timeout_s: float) -> None:
    try:
        import resource
    except ImportError:  # Windows: no rlimits
        return
    mem = int(os.environ.get("CADFACTORY_BUILD_MEMORY_MB", DEFAULT_MEMORY_MB)) * 1024 * 1024
    fsize = int(os.environ.get("CADFACTORY_BUILD_FILE_MB", DEFAULT_FILE_MB)) * 1024 * 1024
    cpu = int(timeout_s) + 30
    for name, value in (("RLIMIT_AS", mem), ("RLIMIT_CPU", cpu), ("RLIMIT_FSIZE", fsize)):
        lim = getattr(resource, name, None)
        if lim is None:
            continue
        try:
            _soft, hard = resource.getrlimit(lim)
            new = value if hard == resource.RLIM_INFINITY else min(value, hard)
            resource.setrlimit(lim, (new, hard))
        except (ValueError, OSError):  # e.g. RLIMIT_AS is not supported on macOS
            pass


def harden(out_dir: Path, timeout_s: float = 120.0) -> None:
    """Install limits and the audit hook. Call once, before importing the part script."""
    _limits(timeout_s)
    allowed = [Path(out_dir).resolve(), Path(tempfile.gettempdir()).resolve()]

    def inside(path) -> bool:
        if isinstance(path, int):  # a file descriptor: already opened
            return True
        try:
            p = Path(os.fsdecode(path)).resolve()
        except (TypeError, ValueError, OSError):
            return False
        return any(p == a or a in p.parents for a in allowed)

    def hook(event: str, args: tuple) -> None:
        if event in _BLOCKED_EVENTS or event.startswith(("os.exec", "os.spawn")):
            what = _BLOCKED_EVENTS.get(event, "starting other programs")
            raise SandboxViolation(f"part scripts may not use {what} ({event})")
        if event == "open" and args:
            path, mode, flags = (list(args) + [None, None])[:3]
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or \
                      (isinstance(flags, int) and flags & _WRITE_FLAGS)
            if writing and not inside(path):
                raise SandboxViolation(f"part scripts may only write their build output, "
                                       f"not {os.fsdecode(path)}")
        elif event in _PATH_EVENTS and args and not inside(args[0]):
            raise SandboxViolation(f"part scripts may not modify {os.fsdecode(args[0])}")

    sys.addaudithook(hook)
