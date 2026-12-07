"""The orchestrator: plans a request, runs CAD workers in parallel, gates and merges.

Flow of one run:
1. Build the current assembly (cached) → the "last good" build of every part.
2. Design review: the request is judged against the product brief (DESIGN §5.4).
3. Plan: the planner model turns the request into tasks {agent, part, add|edit}.
4. For new parts: create the spec note and register the part as an interface dependent.
5. Workers run in parallel. Each may write only parts/<part>.py (guard) and checks its work
   with build_and_check: build in a subprocess + gate against everyone else's last good
   parts. A part becomes "last good" only when its check passes, so a half-finished part
   never breaks another agent's checks. The human can message, undo or stop any agent, and
   send new requests while the run is active.
6. Final gate on all last good parts → git checkpoint → assembly.updated → run.finished.
7. Engineering checks on the new assembly in the background → checks.report (advisory).
Everything the human sees is emitted on the event bus as contract events (DESIGN §7.1).

The class is assembled from mixins, one per concern (see the modules in this package).
LLM providers live outside, behind ``llm.py``: ``openai_agent`` (default), ``anthropic_agent``
and ``demo.mock`` (scripted, no API calls). All share the worker tools in ``tools.py``.
"""

from __future__ import annotations

from .base import OrchestratorBase
from .checks import ChecksMixin
from .design_review import DesignReviewMixin
from .dev_plan import DevPlanMixin, StageError
from .interventions import InterventionMixin
from .planning import PlanningMixin
from .runs import RunMixin
from .state import PALETTE, Task, WorkerState
from .worker import WorkerMixin


class Orchestrator(RunMixin, DesignReviewMixin, DevPlanMixin, ChecksMixin, InterventionMixin,
                   WorkerMixin, PlanningMixin, OrchestratorBase):
    """One design workspace's agents, gate and history. See the module docstring."""


__all__ = ["PALETTE", "Orchestrator", "StageError", "Task", "WorkerState"]
