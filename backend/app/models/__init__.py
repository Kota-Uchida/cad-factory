"""Contract models shared with the frontend (DESIGN §7.4). Exported to contract/schema.json."""

from .api import (
    AssemblyState,
    CreateRunRequest,
    CreateRunResponse,
    ErrorResponse,
    Health,
    IntentRequest,
    IntentResponse,
)
from .common import CONTRACT_VERSION, BBox
from .events import Event, EventAdapter
from .intent import AnnotationPayload, IntentSpec

__all__ = [
    "CONTRACT_VERSION",
    "AnnotationPayload",
    "AssemblyState",
    "BBox",
    "CreateRunRequest",
    "CreateRunResponse",
    "ErrorResponse",
    "Event",
    "EventAdapter",
    "Health",
    "IntentRequest",
    "IntentResponse",
    "IntentSpec",
]
