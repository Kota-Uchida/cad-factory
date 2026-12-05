"""Contract models shared with the frontend (DESIGN §7.4). Exported to contract/schema.json."""

from .api import (
    AgentControlResponse,
    AgentMessageRequest,
    AgentSessionInfo,
    AgentSessionList,
    AgentUndoRequest,
    AssemblyState,
    CheckpointInfo,
    CheckpointList,
    ContinueRequest,
    CreateRunRequest,
    CreateRunResponse,
    ErrorResponse,
    FeatureRef,
    Health,
    IntentRequest,
    IntentResponse,
    PickRequest,
    ResetRequest,
)
from .common import CONTRACT_VERSION, BBox
from .events import Event, EventAdapter
from .intent import AnnotationPayload, IntentSpec

__all__ = [
    "CONTRACT_VERSION",
    "AgentControlResponse",
    "AgentMessageRequest",
    "AgentSessionInfo",
    "AgentSessionList",
    "AgentUndoRequest",
    "AnnotationPayload",
    "AssemblyState",
    "BBox",
    "CheckpointInfo",
    "CheckpointList",
    "ContinueRequest",
    "CreateRunRequest",
    "CreateRunResponse",
    "ErrorResponse",
    "Event",
    "EventAdapter",
    "FeatureRef",
    "Health",
    "IntentRequest",
    "IntentResponse",
    "IntentSpec",
    "PickRequest",
    "ResetRequest",
]
