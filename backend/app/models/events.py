"""WebSocket event models (DESIGN §7.1). This module is part of the frontend contract.

Every event shares the envelope ``type, seq, ts, run_id`` and is discriminated by ``type``.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import Field, TypeAdapter

from .checks import ChecksResult
from .common import AgentId, AssetUrl, BBox, HexColor, Model, PartId, Vec3
from .intent import IntentSpec
from .plan import PlanState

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
    after: PartId | None = Field(None, description="Part that must be finished first")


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
    agents: list[AgentInfo]
    base_commit: str | None = Field(None, description="Design-repo commit the run forks from")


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
    agent_id: AgentId | None = Field(None, description="Agent whose check this is (None: final)")
    version_id: str | None = Field(None, description="Code version that was checked")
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


class MergedVersion(Model):
    agent_id: AgentId
    part: PartId
    version_id: str | None


class CheckpointCreated(EventBase):
    type: Literal["checkpoint.created"] = "checkpoint.created"
    merged: list[MergedVersion] = Field(default_factory=list,
                                        description="Agent versions merged into this checkpoint")
    checkpoint_id: str
    commit: str
    summary: str
    thumbnail_url: AssetUrl | None = None


class IntentParsed(EventBase):
    type: Literal["intent.parsed"] = "intent.parsed"
    intent: IntentSpec


class ToolStatus(StrEnum):
    started = "started"
    ok = "ok"
    error = "error"


class AgentTool(EventBase):
    """One tool call of an agent (timeline chip). ``started`` then ``ok``/``error``."""

    type: Literal["agent.tool"] = "agent.tool"
    agent_id: AgentId
    part: PartId
    call_id: str
    tool: str
    status: ToolStatus
    version_id: str | None = Field(None, description="Agent's code version when called")
    summary: str = Field(description="Short human-readable args (started) or result (done)")
    duration_ms: float | None = None


class AgentThought(EventBase):
    """Streaming narration / reasoning summary. Same ``thought_id`` = replace the text."""

    type: Literal["agent.thought"] = "agent.thought"
    agent_id: AgentId
    part: PartId
    thought_id: str
    kind: Literal["reasoning", "message"]
    text: str
    done: bool


class CodeStatus(StrEnum):
    typing = "typing"  # the model is still generating the script (partial content)
    saved = "saved"  # written to parts/<part>.py; ``diff`` against the previous version


class AgentCode(EventBase):
    """The agent's part script, live. ``version`` increments on every save."""

    type: Literal["agent.code"] = "agent.code"
    agent_id: AgentId
    part: PartId
    path: str
    status: CodeStatus
    version: int
    content: str
    diff: str | None = Field(None, description="Unified diff vs the previous saved version")
    version_id: str | None = Field(None, description="Unique id of a saved version")
    parent_id: str | None = Field(None, description="Version this one was derived from; "
                                  "None = the run's base. An undo forks from the restored one.")


class AgentBuild(EventBase):
    """A build of one code version (preview after a save, or a check). Carries the GLB, so
    any version can be shown in 3D later (time travel)."""

    type: Literal["agent.build"] = "agent.build"
    agent_id: AgentId
    part: PartId
    version_id: str | None
    kind: Literal["preview", "check"]
    ok: bool
    message: str
    build_s: float | None = None
    glb_url: AssetUrl | None = None
    ghost_url: AssetUrl | None = None


class AgentDiff(EventBase):
    """Geometry change between two consecutive builds of the agent's part (3D highlight)."""

    type: Literal["agent.diff"] = "agent.diff"
    agent_id: AgentId
    part: PartId
    added_url: AssetUrl | None = Field(None, description="GLB, node <part>__added")
    removed_url: AssetUrl | None = Field(None, description="GLB, node <part>__removed")
    added_mm3: float
    removed_mm3: float
    bbox: BBox | None = None
    version_id: str | None = None


class VisualVerdict(StrEnum):
    looks_good = "looks_good"
    needs_changes = "needs_changes"


class ReviewFinding(Model):
    n: int = Field(1, description="Its number in the review (the pin's label), from 1")
    severity: Literal["major", "minor"]
    title: str = Field("", description="A few words for the UI, e.g. 'Holes cut into the Pi'")
    view: int = Field(description="Which view of the sheet (1 = assembly, 2-4 = close-ups)")
    issue: str
    suggestion: str
    pin: Vec3 | None = Field(None, description="Where it is on the part (mm, design frame); "
                             "null if the reviewer gave no position or nothing was there")


class AgentReview(EventBase):
    """A vision model looked at the agent's part in its assembly (DESIGN §6.2); the agent got
    the same critique as text."""

    type: Literal["agent.review"] = "agent.review"
    agent_id: AgentId
    part: PartId
    version_id: str | None = None
    image_url: AssetUrl = Field(description="PNG: 4 views, the part in the agent's colour")
    verdict: VisualVerdict
    summary: str
    findings: list[ReviewFinding]
    round: int = Field(description="1 for the agent's first review in this run, then 2, ...")


class AgentSignoffRequired(EventBase):
    """The agent wants to finish, but its last visual review still has major issues: the agent
    waits (status waiting_human) until the human accepts the part or sends it back."""

    type: Literal["agent.signoff_required"] = "agent.signoff_required"
    agent_id: AgentId
    part: PartId
    version_id: str | None = None
    reviewed_version_id: str | None = Field(
        None, description="The version the review looked at (older if the agent edited since)")
    image_url: AssetUrl
    summary: str
    findings: list[ReviewFinding] = Field(description="The open major findings")
    round: int
    agent_note: str = Field("", description="The agent's latest message: what it did and why "
                            "it left the findings open")


class AgentSignoffResolved(EventBase):
    type: Literal["agent.signoff_resolved"] = "agent.signoff_resolved"
    agent_id: AgentId
    decision: Literal["accept", "send_back", "cancel"]
    note: str = ""
    answers: list[str] = Field(default_factory=list, description="e.g. '#1 fix', '#2 fine'")


class AgentMessage(EventBase):
    """The human intervened in a running agent: a message, an undo of its last edit, or a stop."""

    type: Literal["agent.message"] = "agent.message"
    agent_id: AgentId
    part: PartId
    action: Literal["message", "undo", "stop", "continue"]
    text: str
    version_id: str | None = Field(None, description="Agent's code version at that moment")


class ReviewConflict(Model):
    principle_id: str
    principle: str
    explanation: str


class ReviewAlternative(Model):
    title: str
    prompt: str


class ReviewRequired(EventBase):
    """Design review against the product brief found a conflict: the run waits for the human."""

    type: Literal["review.required"] = "review.required"
    review_id: str
    request: str
    verdict: Literal["conflict"]
    summary: str
    conflicts: list[ReviewConflict]
    alternatives: list[ReviewAlternative]


class ReviewNoted(EventBase):
    """Non-blocking review result: a tension with a guideline; the run proceeds."""

    type: Literal["review.noted"] = "review.noted"
    request: str
    summary: str
    conflicts: list[ReviewConflict]


class ReviewResolved(EventBase):
    type: Literal["review.resolved"] = "review.resolved"
    review_id: str
    decision: Literal["alternative", "proceed", "cancel", "edit_brief"]
    prompt: str = Field(description="The request that is executed (empty if cancelled)")


class BriefUpdated(EventBase):
    """The product brief (design intent) was confirmed or changed."""

    type: Literal["brief.updated"] = "brief.updated"
    rev: int
    product: str
    changes: list[str]


class ProposalCreated(EventBase):
    """A suggested follow-up change the human can apply (runs ``prompt``) or dismiss.

    Raised when a change affects other parts: a part that touched an edited part no longer
    fits (contact lost / clash), or the planner flagged a possible follow-up."""

    type: Literal["proposal.created"] = "proposal.created"
    proposal_id: str
    title: str
    reason: str
    parts: list[PartId]
    prompt: str = Field(description="Natural-language request to run if the human applies it")
    source: Literal["geometry", "planner"]


class PlanUpdated(EventBase):
    """The development plan changed: confirmed, revised, or a stage started or finished."""

    type: Literal["plan.updated"] = "plan.updated"
    state: PlanState
    changes: list[str] = Field(default_factory=list)


class ChecksReport(EventBase):
    """Engineering checks on the merged assembly (advisory; DESIGN §6.1)."""

    type: Literal["checks.report"] = "checks.report"
    result: ChecksResult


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
    | AgentTool
    | AgentThought
    | AgentCode
    | AgentDiff
    | AgentBuild
    | AgentReview
    | AgentSignoffRequired
    | AgentSignoffResolved
    | ProposalCreated
    | AgentMessage
    | ReviewRequired
    | ReviewNoted
    | ReviewResolved
    | BriefUpdated
    | PlanUpdated
    | ChecksReport
    | LogEvent,
    Field(discriminator="type"),
]

EventAdapter: TypeAdapter[Event] = TypeAdapter(Event)
