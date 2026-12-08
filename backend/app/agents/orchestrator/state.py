"""Plain data of a run: what each agent was asked to do and how far it got."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from ...cad.runner import PartBuild
from ...models.common import BBox
from ...models.events import AgentStatus, Focus, PlanItem

PALETTE = ["#3B82F6", "#10B981", "#F59E0B", "#A855F7", "#EC4899", "#14B8A6"]


def _now() -> datetime:
    return datetime.now(UTC)


def _bbox(meta: dict) -> BBox | None:
    b = meta.get("bbox")
    return BBox(min=b["min"], max=b["max"]) if b else None


@dataclass
class Task:
    agent_id: str
    part: str
    action: str
    title: str
    instructions: str
    interface: str | None
    material: str
    color: str = "#3B82F6"
    after: str | None = None  # part id that must be finished first (dependent edit)


@dataclass
class WorkerState:
    task: Task
    status: AgentStatus = AgentStatus.planning
    step: str = "Planning"
    plan: list[PlanItem] = field(default_factory=list)
    ghost_url: str | None = None
    current_url: str | None = None
    focus: Focus | None = None
    attempt: int = 1
    checks: int = 0
    check_reports: int = 0  # times build_and_check returned engineering findings
    reviews: int = 0  # visual reviews of this agent's part in this run
    reviewed_vid: str | None = None  # the version the last review looked at
    review_findings: int = 0  # issues the last review reported
    gate_failures: list[str] = field(default_factory=list)  # what forced odd shapes (review)
    gate_warnings: list[str] = field(default_factory=list)  # of the last passing build
    last_text: str = ""  # the agent's latest message (its explanation at a sign-off)
    last_review: Any = None  # the last AgentReview event (for the sign-off card)
    review_majors: list = field(default_factory=list)  # major findings of the last review
    extra_reviews: int = 0  # granted by the human (send back)
    signoff: asyncio.Future | None = None  # waiting for the human's accept / send back
    accepted_issues: list[str] = field(default_factory=list)  # majors the human accepted
    dismissed: list[str] = field(default_factory=list)  # findings the human called wrong
    passed: bool = False
    last_failed: bool = False
    # realtime view (contract v0.2): code versions, previews, geometry diffs
    code_version: int = 0
    last_code: str = ""
    prev_build: PartBuild | None = None
    build_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    diff_n: int = 0
    # human intervention while running
    inbox: list[str] = field(default_factory=list)
    unreviewed: list[str] = field(default_factory=list)  # reviewed before they reach the inbox
    versions: list[tuple[str, str]] = field(default_factory=list)  # (version_id, content)
    head_vid: str | None = None  # current version id
    base_vid: str | None = None  # parent of the first version (follow-up: previous head)
    stop_requested: bool = False
    handle: asyncio.Task | None = None
    conversation: Any = None  # provider handle to continue later (OpenAI: response id, Anthropic: messages)

