"""Multimodal annotation payload and IntentSpec (DESIGN §8). Part of the frontend contract."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import Field

from .common import BBox, Model, PartId, RequestModel, Vec3

Pixel = Annotated[list[float], Field(min_length=2, max_length=2, description="[x, y] in px")]


class Viewport(RequestModel):
    width: int
    height: int


class CameraPose(RequestModel):
    """three.js camera in world (design-frame) coordinates."""

    position: Vec3
    target: Vec3
    up: Vec3
    fov: float = Field(description="Vertical field of view in degrees")
    viewport: Viewport


class StrokeKind(StrEnum):
    circle = "circle"
    line = "line"
    freeform = "freeform"


class StrokeHit(RequestModel):
    point: Vec3 = Field(description="Raycast hit in world (design-frame) mm")
    normal: Vec3 = Field(description="World-space surface normal (unit)")
    part: PartId


class Stroke(RequestModel):
    kind: StrokeKind
    pixels: list[Pixel] = Field(description="Subsampled stroke pixels, origin top-left")
    hits: list[StrokeHit] = Field(description="Hits for the pixels that hit geometry")


class AnnotationPayload(RequestModel):
    base_png: str = Field(description="Frozen frame without strokes, data URL (image/png)")
    annotated_png: str = Field(description="Same frame with strokes drawn, data URL")
    camera: CameraPose
    strokes: list[Stroke]


class FeatureKind(StrEnum):
    mount = "mount"
    vent_slots = "vent_slots"
    hole = "hole"
    cover = "cover"
    boss = "boss"
    box = "box"
    bracket = "bracket"
    other = "other"


class AnnotationIntent(Model):
    stroke_indices: list[int] = Field(description="Indices into AnnotationPayload.strokes")
    target_parts: list[PartId] = Field(description="Existing parts this refers to")
    region: BBox | None = Field(None, description="From raycast hits, not guessed by the model")
    feature: FeatureKind
    shape_description: str = Field(description="e.g. '4 parallel slots, ~3 mm x 25 mm'")
    new_part: bool = Field(description="True if this needs a new part rather than an edit")
    suggested_part_id: PartId | None = None


class IntentSpec(Model):
    summary: str
    annotations: list[AnnotationIntent]
    open_questions: list[str] = Field(
        default_factory=list, description="Non-empty means a clarification is needed"
    )
