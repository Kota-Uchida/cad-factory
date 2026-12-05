"""WebSocket event models (DESIGN §7.1). This module is part of the frontend contract.

Every event shares the envelope ``type, seq, ts, run_id`` and is discriminated by ``type``.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import Field, TypeAdapter

from .common import AgentId, AssetUrl, BBox, HexColor, Model, PartId, Vec3
from .intent import IntentSpec

# ---------------------------------------------------------------------------- enums


class AgentStatus(StrEnum):
    planning = "planning"
    ghosting = "ghosting"
    modelling = "modelling"
    building = "building"
    verifying = "verifying"
    repairing = "repairing"
    waiting_human = "waiting_human"
    merged = "merged"
    failed = "failed"
    cancelled = "cancelled"


class PlanItemState(StrEnum):
    pending = "pending"
    active = "active"
    done = "done"
    failed = "failed"


class ConflictType(StrEnum):
    build_error = "build_error"
    solid_clash = "solid_clash"
    keepout_violation = "keepout_violation"
    clearance = "clearance"
    tool_access_blocked = "tool_access_blocked"
    thin_wall = "thin_wall"
    contract_mismatch = "contract_mismatch"


class Severity(StrEnum):
    error = "error"
    warning = "warning"


class GateScope(StrEnum):
    ghost = "ghost"  # ghost-vs-ghost proximity pass (DESIGN §5.2.3)
    integration = "integration"  # continuous integration on a worker save
    final = "final"  # before merging into the run's integration branch


class RunMode(StrEnum):
    mock = "mock"
    real = "real"


class RunOutcome(StrEnum):
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"


# ---------------------------------------------------------------------------- payload parts


class PlanItem(Model):
    text: str
    state: PlanItemState


class Focus(Model):
    """Where the agent is working now. ``bbox`` is in world (design-frame) coordinates."""

    bbox: BBox | None = None
    feature: str | None = Field(None, description="Named feature, e.g. 'base_flange'")
    label: str | None = Field(None, description="Short text for the floating 3D label")


class AgentAssets(Model):
    ghost: AssetUrl | None = Field(None, description="GLB with node <part>__ghost")
    current: AssetUrl | None = Field(None, description="GLB with node <part>__solid")


class AgentInfo(Model):
    agent_id: AgentId
    part: PartId
    color: HexColor
    task: str


class Conflict(Model):
    id: str
    type: ConflictType
    severity: Severity
    part_a: PartId
    part_b: PartId | None = None
    message: str
    volume_mm3: float | None = None
    centroid: Vec3 | None = None
    bbox: BBox | None = None
    clash_mesh_url: AssetUrl | None = Field(None, description="GLB, node clash__<a>__<b>")
    auto_resolvable: bool = False
    suggested_yielder: PartId | None = None


class PartInfo(Model):
    part: PartId
    owner: AgentId | Literal["user", "template"]
    glb_url: AssetUrl
    bbox: BBox
    volume_mm3: float
    mass_g: float | None = None


class SpecFieldChange(Model):
    note: str
    field: str = Field(description="Dotted path inside the note's frontmatter")
    old: Any = None
    new: Any = None


# ---------------------------------------------------------------------------- events


class EventBase(Model):
    seq: int = Field(description="Monotonic per server process; replayed events keep theirs")
    ts: datetime
    run_id: str | None = None


class RunStarted(EventBase):
    type: Literal["run.started"] = "run.started"
    prompt: str
    mode: RunMode
    agents: list[AgentInfo]


class RunFinished(EventBase):
    type: Literal["run.finished"] = "run.finished"
    outcome: RunOutcome
    summary: str


class AgentUpdate(EventBase):
    type: Literal["agent.update"] = "agent.update"
    agent_id: AgentId
    part: PartId
    color: HexColor
    status: AgentStatus
    step: str = Field(description="One line: what the agent is doing right now")
    plan: list[PlanItem] = Field(default_factory=list)
    focus: Focus | None = None
    assets: AgentAssets = Field(default_factory=AgentAssets)
    commit: str | None = None
    attempt: int = Field(1, ge=1, description="Build/repair attempt number")


class AgentInterrupted(EventBase):
    type: Literal["agent.interrupted"] = "agent.interrupted"
    agent_id: AgentId
    reason: str
    changes: list[SpecFieldChange] = Field(default_factory=list)


class GateReport(EventBase):
    type: Literal["gate.report"] = "gate.report"
    report_id: str
    scope: GateScope
    passed: bool
    engine: Literal["occt", "runout"]
    parts: list[PartId]
    conflicts: list[Conflict]
    duration_ms: float


class AssemblyUpdated(EventBase):
    """The merged assembly changed (initial load, merge, revert). Replaces the viewer's base."""

    type: Literal["assembly.updated"] = "assembly.updated"
    commit: str | None = None
    assembly_url: AssetUrl | None = Field(None, description="Single GLB with all parts")
    parts: list[PartInfo]


class SpecChanged(EventBase):
    type: Literal["spec.changed"] = "spec.changed"
    changes: list[SpecFieldChange]
    affected_parts: list[PartId]


class CheckpointCreated(EventBase):
    type: Literal["checkpoint.created"] = "checkpoint.created"
    checkpoint_id: str
    commit: str
    summary: str
    thumbnail_url: AssetUrl | None = None


class IntentParsed(EventBase):
    type: Literal["intent.parsed"] = "intent.parsed"
    intent: IntentSpec


class LogEvent(EventBase):
    type: Literal["log"] = "log"
    agent_id: AgentId | None = None
    level: Literal["debug", "info", "warning", "error"] = "info"
    message: str


Event = Annotated[
    RunStarted
    | RunFinished
    | AgentUpdate
    | AgentInterrupted
    | GateReport
    | AssemblyUpdated
    | SpecChanged
    | CheckpointCreated
    | IntentParsed
    | LogEvent,
    Field(discriminator="type"),
]

EventAdapter: TypeAdapter[Event] = TypeAdapter(Event)
