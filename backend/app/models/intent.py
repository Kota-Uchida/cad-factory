"""Sketch on the view (DESIGN §8): captured views, numbered callouts with notes and strokes,
and the IntentSpec parsed from them. Part of the frontend contract."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import Field, field_validator, model_validator

from .common import BBox, Model, PartId, RequestModel, Vec3

Pixel = Annotated[list[float], Field(min_length=2, max_length=2, description="[x, y] in px")]

MAX_VIEWS = 6
MAX_CALLOUTS = 9
MAX_IMAGE_CHARS = 8_000_000  # one data URL (a 1920 px PNG is ~2-4 MB of base64)
IMAGE_PREFIXES = ("data:image/png;base64,", "data:image/jpeg;base64,")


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
    view_id: str = Field(description="The captured view it was drawn on")
    kind: StrokeKind
    pixels: list[Pixel] = Field(max_length=2000, description="Subsampled stroke pixels, origin top-left")
    hits: list[StrokeHit] = Field(max_length=2000, description="Hits for the pixels that hit geometry")


class SketchView(RequestModel):
    """One captured viewpoint: the frozen frame and the same frame with the strokes drawn."""

    view_id: str
    camera: CameraPose
    base_png: str = Field(description="Frozen frame without strokes, data URL (png or jpeg)")
    annotated_png: str = Field(description="Same frame with strokes and callout numbers, data URL")

    @field_validator("base_png", "annotated_png")
    @classmethod
    def _image(cls, v: str) -> str:
        if not v.startswith(IMAGE_PREFIXES):
            raise ValueError("must be a data URL: data:image/png;base64,... or image/jpeg")
        if len(v) > MAX_IMAGE_CHARS:
            raise ValueError(f"image too large (over {MAX_IMAGE_CHARS} characters)")
        return v


class Callout(RequestModel):
    """A numbered mark (①②③) with its own note; strokes on any view can belong to it."""

    id: int = Field(ge=1, le=MAX_CALLOUTS)
    note: str = Field(max_length=2000, description="What should happen here, in the user's words")
    strokes: list[Stroke] = Field(max_length=50)


class Annotation(RequestModel):
    """A sketch request: several captured views and numbered callouts (DESIGN §8)."""

    views: list[SketchView] = Field(min_length=1, max_length=MAX_VIEWS)
    callouts: list[Callout] = Field(min_length=1, max_length=MAX_CALLOUTS)

    @model_validator(mode="after")
    def _consistent(self) -> Annotation:
        view_ids = [v.view_id for v in self.views]
        if len(set(view_ids)) != len(view_ids):
            raise ValueError("view ids must be unique")
        ids = [c.id for c in self.callouts]
        if len(set(ids)) != len(ids):
            raise ValueError("callout ids must be unique")
        for c in self.callouts:
            for s in c.strokes:
                if s.view_id not in view_ids:
                    raise ValueError(f"callout {c.id}: stroke on unknown view {s.view_id!r}")
        return self


class FeatureKind(StrEnum):
    mount = "mount"
    vent_slots = "vent_slots"
    hole = "hole"
    cover = "cover"
    boss = "boss"
    box = "box"
    bracket = "bracket"
    other = "other"


class IntentAction(StrEnum):
    add_part = "add_part"
    edit_part = "edit_part"
    move = "move"
    resize = "resize"
    remove_feature = "remove_feature"


class CalloutIntent(Model):
    """What one callout asks for. ``region`` and the hit parts come from the raycast hits,
    never from the model."""

    callout: int = Field(description="Callout number")
    note: str = Field(description="The user's note, unchanged")
    action: IntentAction
    feature: FeatureKind
    shape_description: str = Field(description="e.g. '4 parallel slots, ~3 mm x 25 mm'")
    target_parts: list[PartId] = Field(description="Existing parts it refers to")
    new_part_id: PartId | None = Field(None, description="Suggested id when action is add_part")
    region: BBox | None = Field(None, description="Bounding box of the callout's hits, all views")
    hit_parts: list[PartId] = Field(default_factory=list, description="Parts the strokes touched")


class IntentSpec(Model):
    summary: str
    callouts: list[CalloutIntent]
    open_questions: list[str] = Field(
        default_factory=list, description="Non-empty: the run stops and asks instead of guessing"
    )
