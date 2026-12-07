"""The development plan (DESIGN §5.5): stages from the product brief to the finished product,
drafted by the plan agent and confirmed by the user (``spec/plan.md``). Part of the contract."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field

from .common import Model, RequestModel


class StageStatus(StrEnum):
    todo = "todo"
    done = "done"
    failed = "failed"  # the last run of this stage did not merge everything


class PlanPart(Model):
    part: str = Field(description="Part id (snake_case); existing parts are edited")
    action: Literal["add", "edit"]
    what: str = Field(description="What this stage does to the part")


class PlanStage(Model):
    id: str = Field(description="S1, S2, ...")
    title: str
    goal: str = Field(description="What the product can do after this stage")
    parts: list[PlanPart]
    depends_on: list[str] = Field(description="Stage ids that must be done first")
    principles: list[str] = Field(description="Brief principle ids this stage serves (P1, ...)")
    acceptance: list[str] = Field(description="How to tell the stage is done")
    status: StageStatus = StageStatus.todo
    run_id: str | None = Field(None, description="The run that last worked on this stage")
    result: str = Field("", description="Outcome of that run")


class OffPlanRun(Model):
    """A change made outside the plan (a request or sketch); the plan agent takes it into
    account when the plan is next revised."""

    run_id: str
    request: str


class DevPlan(Model):
    summary: str
    stages: list[PlanStage]
    off_plan: list[OffPlanRun] = Field(default_factory=list)


class PlanState(Model):
    exists: bool
    rev: int
    brief_rev: int = Field(description="Brief revision the plan was made for")
    stale: bool = Field(description="The brief changed since: the plan should be revised")
    running_stage: str | None = Field(None, description="Stage the active run works on")
    next_stage: str | None = Field(None, description="First stage that can run now")
    plan: DevPlan | None = None


class PlanChatRequest(RequestModel):
    message: str = Field(min_length=1, max_length=8000)
    restart: bool = Field(False, description="Start a new conversation with the plan agent")


class PlanChatResponse(Model):
    reply: str
    questions: list[str]
    draft: DevPlan | None = None
    ready: bool = Field(description="The draft is complete enough to confirm")
    changes: list[str] = Field(description="When revising: what the draft changes")


class PlanConfirmRequest(RequestModel):
    plan: DevPlan
    changes: list[str] = Field(default_factory=list)
