"""Engineering check results (DESIGN §6.4). Part of the frontend contract.

Checks are advisory: they never block a merge. They run after every successful run and on
demand (``POST /api/checks``), and arrive as a ``checks.report`` event.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from .common import Model, PartId, Vec3


class CheckKind(StrEnum):
    floating = "floating"
    stability = "stability"
    wall_thickness = "wall_thickness"
    overhang = "overhang"


class FindingSeverity(StrEnum):
    error = "error"
    warning = "warning"
    info = "info"


class Finding(Model):
    id: str = Field(description="Stable per check and part, e.g. 'wall:top_cover'")
    check: CheckKind
    severity: FindingSeverity
    part: PartId | None = None
    title: str
    detail: str
    location: Vec3 | None = Field(default=None, description="Where to put the marker")
    value: float | None = Field(default=None, description="Measured value (mm, °, mm²)")
    limit: float | None = None
    fix_prompt: str | None = Field(
        default=None, description="Request the human can send to fix it")


class PartMass(Model):
    part: PartId
    material: str
    volume_cm3: float
    mass_g: float
    cog: Vec3


class MassProperties(Model):
    total_mass_g: float
    cog: Vec3 = Field(description="Centre of gravity of the whole assembly")
    parts: list[PartMass]
    support_polygon: list[Vec3] = Field(
        description="Convex hull of where the assembly touches the ground, counter-clockwise")
    ground_z: float
    tip_angle_deg: float | None = Field(
        default=None,
        description="Slope at which the assembly starts to tip; <= 0 means it falls over")
    tip_direction: str | None = None


class ChecksResult(Model):
    report_id: str
    commit: str | None = Field(default=None, description="Design repo commit that was checked")
    parts: list[PartId]
    findings: list[Finding]
    mass: MassProperties | None
    duration_ms: float
