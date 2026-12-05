"""REST request/response models (DESIGN §7.4). Part of the frontend contract."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from .common import AssetUrl, Model, RequestModel
from .events import GateReport, PartInfo, RunMode
from .intent import AnnotationPayload, IntentSpec


class Health(Model):
    status: Literal["ok"] = "ok"
    contract_version: str
    default_mode: RunMode = Field(description="Mode used when a run request omits it")
    mock_intent: bool
    runout_enabled: bool


class AssemblyState(Model):
    commit: str | None = None
    assembly_url: AssetUrl | None = None
    parts: list[PartInfo]
    last_report: GateReport | None = None
    active_run_id: str | None = None


class CreateRunRequest(RequestModel):
    prompt: str = Field(min_length=1)
    annotation: AnnotationPayload | None = None
    mode: RunMode | None = Field(None, description="Defaults to the server's default_mode")


class CreateRunResponse(Model):
    run_id: str
    mode: RunMode


class IntentRequest(RequestModel):
    prompt: str = Field(min_length=1)
    annotation: AnnotationPayload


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


class ErrorResponse(Model):
    detail: str
