"""REST request/response models (DESIGN §7.4). Part of the frontend contract."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from .common import AssetUrl, BBox, Model, RequestModel, Vec3
from .events import GateReport, PartInfo
from .intent import Annotation, IntentSpec


class Health(Model):
    status: Literal["ok"] = "ok"
    contract_version: str
    agents_available: bool = Field(
        description="False when no LLM is configured: POST /api/runs answers 501")
    mock_intent: bool = Field(description="Sketches are parsed by keyword rules, not a vision model")
    runout_enabled: bool
    llm_provider: str = Field("openai", description="openai | anthropic | mock (scripted demo)")


class AssemblyState(Model):
    commit: str | None = None
    assembly_url: AssetUrl | None = None
    parts: list[PartInfo]
    last_report: GateReport | None = None
    active_run_id: str | None = None


class FeatureRef(Model):
    """A feature of a part the user picked in pick mode (exact B-rep, design frame mm)."""

    ref_id: str = Field(description="Short id; the prompt refers to it as [ref_id ...]")
    part: str
    name: str | None = Field(description="Named feature from the part's build(), if any")
    title: str = Field(description="e.g. 'battery_box › hole'")
    kind: str = Field(description="hole | boss | slot | face | fillet | chamfer | surface")
    label: str = Field(description="Human-readable geometry, e.g. 'hole Ø3.4 mm, depth 4 mm'")
    point: Vec3 = Field(description="Where the user clicked")
    center: Vec3
    axis: Vec3 | None = Field(description="Hole/slot axis or face normal")
    dims: dict[str, Any] = Field(description="diameter/depth/length/width/radius/size/area…")
    bbox: BBox
    highlight_url: AssetUrl | None = Field(description="GLB, node <part>__pick")
    face_count: int


class PickRequest(RequestModel):
    part: str
    point: Vec3 = Field(description="Raycast hit, design frame mm")
    normal: Vec3 | None = None


class CreateRunRequest(RequestModel):
    prompt: str = Field("", max_length=8000, description="May be empty when a sketch is sent")
    annotation: Annotation | None = Field(
        None, description="Sketch on the view: the run parses it first (intent.parsed)")
    references: list[FeatureRef] = Field(
        default_factory=list, description="Features picked in pick mode, cited in the prompt")

    @model_validator(mode="after")
    def _something_to_do(self) -> CreateRunRequest:
        if not self.prompt.strip() and self.annotation is None:
            raise ValueError("prompt is empty and there is no sketch")
        return self


class CreateRunResponse(Model):
    run_id: str


class IntentRequest(RequestModel):
    prompt: str = Field("", max_length=8000, description="Overall request; callouts have notes")
    annotation: Annotation


class IntentResponse(Model):
    intent: IntentSpec
    needs_clarification: bool


class CheckpointInfo(Model):
    tag: str = Field(description="cp/<n>; cp/0 is the template robot")
    commit: str
    summary: str


class CheckpointList(Model):
    checkpoints: list[CheckpointInfo]
    head: str


class ResetRequest(RequestModel):
    checkpoint: str = Field("cp/0", description="Checkpoint tag to restore")


class AgentMessageRequest(RequestModel):
    text: str = Field(min_length=1, description="Instruction for the running agent")


class FindingAnswer(RequestModel):
    n: int = Field(description="The finding's number (its pin)")
    answer: Literal["fix", "fine", "other"] = Field(
        description="fix = do what the review suggests; fine = the review is wrong or it does "
                    "not matter; other = do what the note says")
    note: str = Field("", description="Required for other")


class AgentSignoffRequest(RequestModel):
    """One click per finding (DESIGN §6.2). Without ``decision`` it follows from the answers:
    all fine = accept, otherwise send back."""

    answers: list[FindingAnswer] = Field(default_factory=list)
    decision: Literal["accept", "send_back"] | None = Field(
        None, description="accept = merge with the open review issues; send_back = keep working")
    note: str = Field("", description="Anything else for the agent")

    @model_validator(mode="after")
    def _complete(self) -> AgentSignoffRequest:
        if any(a.answer == "other" and not a.note.strip() for a in self.answers):
            raise ValueError("'other' needs a note: say what the agent should do instead")
        if self.decision is None:
            if not self.answers:
                raise ValueError("give an answer per finding, or a decision")
            self.decision = "accept" if all(a.answer == "fine" for a in self.answers) \
                else "send_back"
        if self.decision == "send_back" and not self.note.strip() and \
                not any(a.answer != "fine" for a in self.answers):
            raise ValueError("send_back needs a note or a finding to fix")
        return self


class AgentUndoRequest(RequestModel):
    note: str = Field("", description="Optional reason, passed on to the agent")


class AgentControlResponse(Model):
    agent_id: str
    action: Literal["message", "undo", "stop", "continue", "signoff"]
    detail: str
    run_id: str | None = Field(None, description="Set when a follow-up run was started")


class AgentSessionInfo(Model):
    agent_id: str
    part: str
    color: str
    last_task: str


class AgentSessionList(Model):
    agents: list[AgentSessionInfo]


class ContinueRequest(RequestModel):
    text: str = Field(min_length=1, description="Follow-up instruction for a finished agent")


class BriefPrinciple(Model):
    id: str = Field(description="P1, P2, ...")
    title: str
    rule: str = Field(description="Checkable design rule")
    why: str
    severity: Literal["critical", "guideline"] = Field(
        "guideline", description="critical = the review may pause a run; guideline = FYI only")


class BriefDoc(Model):
    """The design intent agreed with the user (spec/brief.md)."""

    product: str
    use_case: str
    environment: str
    users: str
    manufacturing: str
    priorities: list[str]
    principles: list[BriefPrinciple]
    assumptions: list[str]


class BriefState(Model):
    exists: bool
    rev: int
    brief: BriefDoc | None = None


class BriefChatRequest(RequestModel):
    message: str = Field(min_length=1)
    restart: bool = Field(False, description="Start a new chat (onboarding or a new edit)")


class BriefChatResponse(Model):
    reply: str
    questions: list[str]
    draft: BriefDoc | None = None
    ready: bool = Field(description="The draft is complete enough to confirm")
    changes: list[str] = Field(description="When editing: what the draft changes")


class BriefConfirmRequest(RequestModel):
    brief: BriefDoc
    changes: list[str] = Field(default_factory=list)


class ReviewDecisionRequest(RequestModel):
    decision: Literal["alternative", "proceed", "cancel", "edit_brief"]
    alternative: int | None = Field(None, description="Index into the review's alternatives")


class RunSummary(Model):
    run_id: str
    started: str | None
    prompt: str
    agents: list[dict[str, Any]]
    outcome: str | None
    summary: str | None


class RunHistory(Model):
    runs: list[RunSummary] = Field(description="Newest first")


class ErrorResponse(Model):
    detail: str
