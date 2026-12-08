"""Verification gate (DESIGN §6): exact OCCT checks on built parts.

Checks, in order: build errors → pairwise solid clash → keep-outs → tool access →
interface contracts. ``verify`` returns a ``GateResult`` whose ``conflicts`` are contract
``Conflict`` models, ready to be sent as a ``gate.report`` event.

Rules worth knowing:
- Contact is not a clash: parts may touch (e.g. on a mating plane); only an overlap volume
  above ``MIN_OVERLAP_MM3`` counts.
- Broad phase: bounding boxes (inflated by ``BBOX_MARGIN_MM``) skip far pairs.
- Pairwise results are memoised on the parts' build cache keys, so template parts that never
  change are intersected once per process, not on every save.
- Keep-out notes may list ``exempt`` parts that live inside the zone by design (wheel hubs).
- Yielder for a clash (DESIGN §5.2.5): owner of a locked interface keeps its geometry >
  earlier claim (``priority``) > the part whose overlap is the smaller fraction of its own
  volume yields (cheaper change).
- A tool clearance blocked by another part is an error; blocked by the screw's own part it is
  a warning (the agent should add an access hole, but the parts don't interfere).
- When ``RUNOUT_ENABLED``, runout finds the colliding pairs on meshes; OCCT then computes the
  exact volume, centroid and clash mesh for those pairs only (same report either way).
"""

from __future__ import annotations

import itertools
import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from build123d import Box, Compound, Cylinder, Pos, Shape

from ..models.common import BBox
from ..models.events import Conflict, ConflictType, GateScope, Severity
from .gltf import export_glb
from .runner import PartBuild, PartGeometry, load_geometry

MIN_OVERLAP_MM3 = 0.01
BBOX_MARGIN_MM = 0.01
PROBE_FRACTION = 0.4  # contract hole probe radius as a fraction of the nominal thread Ø
NOMINAL_D = {"M2": 2.0, "M2.5": 2.5, "M3": 3.0, "M4": 4.0}

AssetUrl = Callable[[Path], str | None]


@dataclass
class GateResult:
    passed: bool
    parts: list[str]
    conflicts: list[Conflict]
    engine: str
    duration_ms: float
    scope: GateScope = GateScope.integration
    neighbours: list[tuple[str, str, float]] = field(default_factory=list)
    # not conflicts: screws covered by parts fitted later (service order), ignored mounts_on
    notes: list[str] = field(default_factory=list)

    @property
    def errors(self) -> list[Conflict]:
        return [c for c in self.conflicts if c.severity is Severity.error]


# ----------------------------------------------------------------------------- helpers


def _bbox(shape: Shape, margin: float = 0.0) -> BBox:
    b = shape.bounding_box()
    return BBox(min=[b.min.X - margin, b.min.Y - margin, b.min.Z - margin],
                max=[b.max.X + margin, b.max.Y + margin, b.max.Z + margin])


_FAST_BBOX: dict[int, tuple[Shape, object]] = {}


def _fast_bbox(shape: Shape):
    """Broad-phase box: OCCT's non-optimal box is slightly loose (conservative) but ~100x
    faster than the default ``optimal=True`` on detailed parts. Memoised per shape object
    (part geometry is memoised by the runner, so ids are stable)."""
    hit = _FAST_BBOX.get(id(shape))
    if hit is not None and hit[0] is shape:
        return hit[1]
    box = shape.bounding_box(optimal=False)
    if len(_FAST_BBOX) > 8192:
        _FAST_BBOX.clear()
    _FAST_BBOX[id(shape)] = (shape, box)
    return box


def _bboxes_overlap(a: Shape, b: Shape, margin: float = BBOX_MARGIN_MM) -> bool:
    ba, bb = _fast_bbox(a), _fast_bbox(b)
    return (ba.min.X - margin <= bb.max.X and bb.min.X - margin <= ba.max.X
            and ba.min.Y - margin <= bb.max.Y and bb.min.Y - margin <= ba.max.Y
            and ba.min.Z - margin <= bb.max.Z and bb.min.Z - margin <= ba.max.Z)


_PAIR_CACHE: dict[tuple, tuple[Shape | None, float]] = {}
PAIR_CACHE_MAX = 4096


def _intersection(a: Shape, b: Shape, key: tuple | None = None) -> tuple[Shape | None, float]:
    """Exact common volume of two shapes; (None, 0) if they don't overlap.

    ``key`` memoises the result for the process lifetime. Callers build it from the parts'
    build cache keys, which change whenever the script, lib/ or spec/ changes — so an
    unchanged pair (e.g. two template parts) is intersected once, not on every save.
    """
    if key is not None and key in _PAIR_CACHE:
        return _PAIR_CACHE[key]
    result: tuple[Shape | None, float] = (None, 0.0)
    if _bboxes_overlap(a, b):
        common = a & b
        if isinstance(common, list):  # build123d returns a ShapeList for some inputs
            common = Compound(list(common)) if common else None
        vol = common.volume if common is not None else 0.0
        if vol > MIN_OVERLAP_MM3:
            result = (common, vol)
    if key is not None and all(key):
        if len(_PAIR_CACHE) >= PAIR_CACHE_MAX:
            _PAIR_CACHE.clear()
        _PAIR_CACHE[key] = result
    return result


def _centroid(shape: Shape) -> list[float]:
    c = shape.center()
    return [round(c.X, 3), round(c.Y, 3), round(c.Z, 3)]


def _box_from_minmax(lo, hi) -> Shape:
    size = [hi[i] - lo[i] for i in range(3)]
    return Pos(*[(lo[i] + hi[i]) / 2 for i in range(3)]) * Box(*size)


def _locked_owner_parts(spec: dict) -> set[str]:
    return {i["owner"] for i in spec.get("interfaces", {}).values() if i.get("locked")}


# ----------------------------------------------------------------------------- checks


def _build_errors(builds: dict[str, PartBuild]) -> list[Conflict]:
    out = []
    for part, b in sorted(builds.items()):
        if b.ok:
            continue
        err = b.error or {}
        tb_tail = "\n".join((err.get("traceback") or "").strip().splitlines()[-6:])
        msg = f"{part} failed to build ({err.get('kind', '?')}): {err.get('message', '')}"
        out.append(Conflict(
            id=f"build_error:{part}", type=ConflictType.build_error, severity=Severity.error,
            part_a=part, message=msg + (f"\n{tb_tail}" if tb_tail else ""),
        ))
    return out


def _pick_yielder(a: str, b: str, vol: float, geoms: dict[str, PartGeometry], spec: dict,
                  priority: list[str]) -> tuple[str | None, bool]:
    locked = _locked_owner_parts(spec)
    if (a in locked) != (b in locked):
        return (b if a in locked else a), True
    if a in locked and b in locked:
        return None, False  # two locked interface owners: a human decides
    rank = {p: i for i, p in enumerate(priority)}
    if a in rank and b in rank and rank[a] != rank[b]:
        return (b if rank[a] < rank[b] else a), True
    frac_a = vol / max(geoms[a].solid.volume, 1e-9)
    frac_b = vol / max(geoms[b].solid.volume, 1e-9)
    return (a if frac_a <= frac_b else b), True


def _clashes(pairs: list[tuple[str, str]], geoms: dict[str, PartGeometry], spec: dict,
             priority: list[str], out_dir: Path, asset_url: AssetUrl) -> list[Conflict]:
    out = []
    for a, b in pairs:
        common, vol = _intersection(geoms[a].solid, geoms[b].solid,
                                    ("clash", a, geoms[a].key, b, geoms[b].key))
        if common is None:
            continue
        path = export_glb({f"clash__{a}__{b}": common}, out_dir / f"clash__{a}__{b}.glb")
        yielder, auto = _pick_yielder(a, b, vol, geoms, spec, priority)
        out.append(Conflict(
            id=f"solid_clash:{a}:{b}", type=ConflictType.solid_clash, severity=Severity.error,
            part_a=a, part_b=b, message=f"{a} and {b} overlap by {vol:.1f} mm³",
            volume_mm3=round(vol, 3), centroid=_centroid(common), bbox=_bbox(common),
            clash_mesh_url=asset_url(path), auto_resolvable=auto, suggested_yielder=yielder,
        ))
    return out


def _keepouts(geoms: dict[str, PartGeometry], spec: dict) -> list[Conflict]:
    # (id, owner, exempt parts, shape, severity, reason, cache tag)
    zones: list[tuple[str, str, set[str], Shape, Severity, str, str]] = []
    for ko_id, note in sorted(spec.get("keepouts", {}).items()):
        sev = Severity.error if note.get("severity", "hard") == "hard" else Severity.warning
        for i, box in enumerate(note.get("geometry", {}).get("boxes", [])):
            zones.append((f"{ko_id}[{i}]", note.get("owner", ""),
                          set(note.get("exempt") or []),
                          _box_from_minmax(box["min"], box["max"]), sev,
                          note.get("reason", ""), repr((box["min"], box["max"]))))
    for part, g in sorted(geoms.items()):
        for i, k in enumerate(g.keepouts):
            zones.append((f"{part}.keepout_{i}", part, set(), k, Severity.error, "", g.key))

    out = []
    for zone_id, owner, exempt, zone, sev, reason, tag in zones:
        for part, g in sorted(geoms.items()):
            if part == owner or part in exempt:
                continue
            common, vol = _intersection(g.solid, zone, ("keepout", part, g.key, zone_id, tag))
            if common is None:
                continue
            out.append(Conflict(
                id=f"keepout_violation:{part}:{zone_id}", type=ConflictType.keepout_violation,
                severity=sev, part_a=part, part_b=owner or None,
                message=f"{part} enters keep-out {zone_id} by {vol:.1f} mm³"
                        + (f" ({reason})" if reason else ""),
                volume_mm3=round(vol, 3), centroid=_centroid(common), bbox=_bbox(common),
                auto_resolvable=True, suggested_yielder=part,
            ))
    return out


SELF_BLOCK_MIN_MM3 = 0.5  # a part's own material below this is a meshing sliver, not a wall


def fitted_after(geoms: dict[str, PartGeometry], mounts_on: dict[str, list[str]],
                 notes: list[str] | None = None) -> dict[str, set[str]]:
    """Assembly order from ``mounts_on`` (build() result): part -> every part fitted after it
    because it is fastened onto it, directly or through another part. A declaration counts
    only if the two parts touch (gap <= CONTACT_MAX_TOL_MM), so it cannot hide a real
    blockage elsewhere."""
    direct: dict[str, set[str]] = {}
    for part, bases in sorted(mounts_on.items()):
        for base in bases:
            ok = part in geoms and base in geoms and \
                _distance(geoms, part, base) <= CONTACT_MAX_TOL_MM
            if ok:
                direct.setdefault(base, set()).add(part)
            elif notes is not None:
                notes.append(f"{part}: mounts_on {base} ignored ("
                             + ("no such part" if base not in geoms else "they do not touch")
                             + ")")
    after: dict[str, set[str]] = {}
    for base, parts in direct.items():
        seen, todo = set(), list(parts)
        while todo:
            p = todo.pop()
            if p not in seen and p != base:
                seen.add(p)
                todo += direct.get(p, [])
        after[base] = seen
    return after


def _tool_access(geoms: dict[str, PartGeometry], removable: frozenset[str] = frozenset(),
                 after: dict[str, set[str]] | None = None, notes: list[str] | None = None,
                 ) -> list[Conflict]:
    """Removable parts (covers, lids: ``"removable": True`` in build()) are lifted off for
    assembly and service, so they never block another part's screws. Parts fitted after the
    owner (``fitted_after``) may cover its screws: they are driven first (a note, not a
    conflict). A part's own walls block its own screws too (error); its own bought
    components do not, because they go in after the part is screwed down."""
    out = []
    after = after or {}
    for owner, g in sorted(geoms.items()):
        for i, clearance in enumerate(g.tool_clearances):
            for blocker, h in sorted(geoms.items()):
                if blocker in removable and blocker != owner:
                    continue
                if blocker in after.get(owner, ()):
                    common, _ = _intersection(
                        h.solid, clearance, ("tool", owner, g.key, i, blocker, h.key))
                    if common is not None and notes is not None:
                        notes.append(f"{blocker} covers {owner} screw #{i}: allowed, it is "
                                     f"fitted after {owner} (remove it to service that screw)")
                    continue
                common, vol = _intersection(
                    h.solid, clearance, ("tool", owner, g.key, i, blocker, h.key))
                own = blocker == owner
                if common is not None and own and g.components:
                    common = common.cut(*g.components)
                    vol = common.volume if common.solids() else 0.0
                if common is None or (own and vol < SELF_BLOCK_MIN_MM3):
                    continue
                whose = "its own" if own else f"{owner}"
                out.append(Conflict(
                    id=f"tool_access_blocked:{owner}.tool_clearance_{i}:{blocker}",
                    type=ConflictType.tool_access_blocked,
                    severity=Severity.error,
                    part_a=blocker, part_b=owner,
                    message=(f"{blocker} blocks screwdriver access to {whose} screw #{i} "
                             f"({vol:.1f} mm³ inside the driver space: slim bit for 15 mm "
                             "above the head, then the full driver diameter)"),
                    volume_mm3=round(vol, 3), centroid=_centroid(common), bbox=_bbox(common),
                    auto_resolvable=False, suggested_yielder=blocker,
                ))
    return out


def _contracts(geoms: dict[str, PartGeometry], spec: dict) -> list[Conflict]:
    """Hole probe: the owner must have a hole at each contract position, and a dependent
    sitting on the plane must not cover it."""
    out = []
    for if_id, note in sorted(spec.get("interfaces", {}).items()):
        geo = note.get("geometry", {})
        plane_z = geo.get("plane_z_mm")
        if plane_z is None:
            continue
        owner = note.get("owner")
        for k, hole in enumerate(geo.get("holes", [])):
            r = NOMINAL_D.get(hole.get("thread", "M3"), 3.0) * PROBE_FRACTION / 2
            depth = float(hole.get("depth", 5))
            x, y = hole["x"], hole["y"]
            checks = []
            if owner in geoms:  # probe inside the owner's material, below the plane
                h = max(depth - 0.4, 0.2)
                checks.append((owner, Pos(x, y, plane_z - 0.2 - h / 2) * Cylinder(r, h),
                               "has no hole"))
            # Dependent probe: only the lowest min_wall_mm above the plane, i.e. the thinnest
            # legal base. Anything higher (e.g. a screw head on a 3 mm floor) is not the base.
            dep_h = max(float(spec.get("project", {}).get("min_wall_mm", 2.0)) - 0.2, 0.5)
            for dep in note.get("dependents", []):
                if dep in geoms:
                    checks.append((dep, Pos(x, y, plane_z + 0.2 + dep_h / 2) * Cylinder(r, dep_h),
                                   "covers the hole"))
            for part, probe, what in checks:
                common, vol = _intersection(
                    geoms[part].solid, probe,
                    ("probe", part, geoms[part].key, if_id, k, x, y, plane_z, r, what))
                if common is None or vol < 0.01 * probe.volume:
                    continue
                out.append(Conflict(
                    id=f"contract_mismatch:{part}:{if_id}[{k}]",
                    type=ConflictType.contract_mismatch, severity=Severity.error,
                    part_a=part, part_b=owner if part != owner else None,
                    message=(f"{part} {what} at {if_id} hole #{k} ({x}, {y}) "
                             f"— interface rev {note.get('rev', '?')}"),
                    centroid=[float(x), float(y), float(plane_z)], bbox=_bbox(probe),
                    auto_resolvable=True, suggested_yielder=part,
                ))
    return out


def _candidate_pairs(geoms: dict[str, PartGeometry], use_runout: bool) -> tuple[list, str]:
    parts = sorted(geoms)
    pairs = [(a, b) for a, b in itertools.combinations(parts, 2)
             if _bboxes_overlap(geoms[a].solid, geoms[b].solid)]
    if use_runout and pairs:
        from .runout_adapter import colliding_pairs

        flagged = colliding_pairs({p: geoms[p].solid for p in parts})
        if flagged is not None:
            return [p for p in pairs if p in flagged], "runout"
    return pairs, "occt"


CONTACT_TOL_MM = 0.05
CONTACT_MAX_TOL_MM = 1.0  # distances are cached up to here, so any tol_mm <= this is free
_CONTACT_CACHE: dict[tuple[str, str], float] = {}


def contact_pairs(geoms: dict[str, PartGeometry], tol_mm: float = CONTACT_TOL_MM,
                  only: set[str] | None = None) -> set[tuple[str, str]]:
    """Pairs of parts whose solids touch (gap <= tol): the 'mates with' graph used to find
    which parts must follow when one changes (e.g. a lid resting on a box). ``only`` limits
    the search to those parts (template parts never change, so they are skipped). Distances
    are cached per pair of build keys, so repeated calls (any tol) are cheap."""
    if tol_mm > CONTACT_MAX_TOL_MM:
        raise ValueError(f"tol_mm must be <= {CONTACT_MAX_TOL_MM}")
    names = sorted(p for p in geoms if only is None or p in only)
    return {(a, b) for a, b in itertools.combinations(names, 2)
            if _distance(geoms, a, b) <= tol_mm}


def _distance(geoms: dict[str, PartGeometry], a: str, b: str) -> float:
    """Gap between two parts' solids; inf if further apart than CONTACT_MAX_TOL_MM. Cached
    per pair of build keys."""
    a, b = sorted((a, b))
    ga, gb = geoms[a], geoms[b]
    key = (ga.key or a, gb.key or b)
    if key not in _CONTACT_CACHE:
        dist = math.inf
        if _bboxes_overlap(ga.solid, gb.solid, margin=CONTACT_MAX_TOL_MM):
            try:
                dist = ga.solid.distance_to(gb.solid)
            except Exception:  # noqa: BLE001 — a failed distance query = unknown
                dist = math.inf
        _CONTACT_CACHE[key] = dist
    return _CONTACT_CACHE[key]


def neighbour_pairs(geoms: dict[str, PartGeometry], margin_mm: float) -> list[
        tuple[str, str, float]]:
    """Ghost-first proximity (DESIGN §5.2.3): pairs whose ghosts (or solids, if no ghost)
    are closer than ``margin_mm``. Returns (a, b, distance_mm), distance 0 if overlapping."""
    out = []
    shapes = {p: (g.ghost or g.solid) for p, g in geoms.items()}
    for a, b in itertools.combinations(sorted(shapes), 2):
        if not _bboxes_overlap(shapes[a], shapes[b], margin=margin_mm):
            continue
        d = shapes[a].distance_to(shapes[b])
        if d < margin_mm:
            out.append((a, b, round(d, 3)))
    return out


# ----------------------------------------------------------------------------- entry point


def verify(
    builds: dict[str, PartBuild],
    spec: dict,
    out_dir: Path,
    asset_url: AssetUrl = lambda p: None,
    priority: list[str] | None = None,
    scope: GateScope = GateScope.integration,
    use_runout: bool = False,
    neighbour_margin_mm: float | None = None,
) -> GateResult:
    """Run the gate on a set of part builds. ``spec`` is the dict from ``load_spec``."""
    t0 = time.perf_counter()
    out_dir.mkdir(parents=True, exist_ok=True)
    geoms = {p: load_geometry(b) for p, b in builds.items() if b.ok}

    conflicts = _build_errors(builds)
    pairs, engine = _candidate_pairs(geoms, use_runout)
    conflicts += _clashes(pairs, geoms, spec, priority or [], out_dir, asset_url)
    conflicts += _keepouts(geoms, spec)
    removable = frozenset(p for p, b in builds.items() if b.ok and b.meta.get("removable"))
    notes: list[str] = []
    after = fitted_after(geoms, {p: b.meta.get("mounts_on") or [] for p, b in builds.items()
                                 if b.ok}, notes)
    conflicts += _tool_access(geoms, removable, after, notes)
    conflicts += _contracts(geoms, spec)
    neighbours = neighbour_pairs(geoms, neighbour_margin_mm) if neighbour_margin_mm else []

    return GateResult(
        passed=not any(c.severity is Severity.error for c in conflicts),
        parts=sorted(builds), conflicts=conflicts, engine=engine,
        duration_ms=round((time.perf_counter() - t0) * 1000, 1), scope=scope,
        neighbours=neighbours, notes=notes,
    )
