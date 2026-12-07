"""Shared value types. All coordinates are in the design frame: mm, Z-up (DESIGN §7.5)."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

CONTRACT_VERSION = "0.12.0"

Vec3 = Annotated[list[float], Field(min_length=3, max_length=3, description="[x, y, z] in mm")]

PartId = Annotated[
    str,
    StringConstraints(pattern=r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$"),
    Field(description="snake_case part ID without double underscores (DESIGN §7.5)"),
]

AgentId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]

HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]

AssetUrl = Annotated[str, Field(description="URL path served by the backend, e.g. /assets/...")]


class Model(BaseModel):
    """Base for contract models the backend *sends* (events, responses).

    Unknown fields are rejected so drift is caught early. The backend always serialises every
    field (nulls included), so the exported schema marks all fields as required; that keeps
    TypeScript's discriminated union on ``type`` working.
    """

    model_config = ConfigDict(extra="forbid", json_schema_serialization_defaults_required=True)


class RequestModel(BaseModel):
    """Base for contract models the frontend *sends*: fields with defaults may be omitted."""

    model_config = ConfigDict(extra="forbid")


class BBox(Model):
    min: Vec3
    max: Vec3
