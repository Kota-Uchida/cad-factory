"""Per-worker write guard (DESIGN §5.1), checked by every file write a worker makes.

A worker may write only its own ``parts/<part>.py`` and its scratch dir ``.scratch/<agent>/``.
Everything else — ``spec/``, ``lib/``, other parts, anything outside the workspace — is denied
with a message the agent can act on. Workers get no shell and no generic file-write tool, only
the tools in ``tools.py``; this guard is a second line of defence behind them.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}


@dataclass
class GuardPolicy:
    workspace: Path
    agent_id: str
    part: str

    def allowed(self) -> list[Path]:
        ws = self.workspace.resolve()
        return [ws / "parts" / f"{self.part}.py", ws / ".scratch" / self.agent_id]


def check(tool_name: str, tool_input: dict, policy: GuardPolicy) -> str | None:
    """Return None to allow, or the reason to deny."""
    if tool_name not in WRITE_TOOLS:
        return None
    raw = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    ws = policy.workspace.resolve()
    target = (ws / raw).resolve() if not Path(raw).is_absolute() else Path(raw).resolve()
    own, scratch = policy.allowed()
    if target == own or scratch in target.parents:
        return None
    rel = target.relative_to(ws) if ws in target.parents else target
    if str(rel).startswith("spec"):
        return (f"spec/ is read-only for workers ({rel}). Ask for a spec change with the "
                f"propose_spec_change tool instead.")
    return (f"You ({policy.agent_id}) may only write parts/{policy.part}.py; "
            f"{rel} belongs to someone else.")

