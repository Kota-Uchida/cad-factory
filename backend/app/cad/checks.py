"""Engineering checks on the merged assembly (DESIGN §6.1): advisory, never block a merge.

- floating: a part that is not connected to the ground through touching parts.
- stability: mass and centre of gravity from each part's material density, the support
  polygon (where the lowest parts touch the ground) and the tip-over angle: the slope on
  which the assembly starts to tip, and in which direction.
- wall_thickness: rays from sampled surface points into the solid; the distance to the far
  side is the local wall. Thinner than ``min_wall_mm`` (project.md) is a warning.
- overhang: for printed parts, the downward area steeper than ``max_overhang_deg`` from the
  vertical that would need supports, in the best of the six axis-aligned orientations.

Everything works on triangle meshes (numpy), memoised per build cache key, so a check of an
unchanged part is free. Limits come from project.md: ``min_wall_mm`` and an optional
``checks:`` block (``min_tip_angle_deg``, ``max_overhang_deg``, ``overhang_warn_mm2``).
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from dataclasses import dataclass

import numpy as np
from build123d import CenterOf, Vector

from ..models.checks import CheckKind, Finding, FindingSeverity, MassProperties, PartMass
from .runner import PartGeometry
from .verifier import contact_pairs

TESS_TOL_MM = 0.2
GROUND_TOL_MM = 0.5
MOUNT_TOL_MM = 0.3  # a wheel on its axle or a slip fit counts as attached
WALL_SAMPLES = 1200
DEFAULTS = {"min_tip_angle_deg": 15.0, "max_overhang_deg": 45.0, "overhang_warn_mm2": 50.0}
PRINT_PROCESSES = {"fdm", "sla", "sls", "print"}
PRINT_PREFIXES = ("pla", "petg", "abs", "asa", "tpu", "nylon", "resin")
ORIENTATIONS = {"+Z": (0, 0, 1), "-Z": (0, 0, -1), "+X": (1, 0, 0), "-X": (-1, 0, 0),
                "+Y": (0, 1, 0), "-Y": (0, -1, 0)}


@dataclass
class Mesh:
    vertices: np.ndarray  # (n, 3)
    tris: np.ndarray  # (m, 3) vertex indices
    centroids: np.ndarray  # (m, 3)
    normals: np.ndarray  # (m, 3) unit, outward
    areas: np.ndarray  # (m,)


# OCCT stores a tessellation on the (shared, cached) shape: two threads meshing the same part
# at once crash, so checks run one at a time (agents check in parallel threads)
_LOCK = threading.RLock()
_MESH: dict[str, Mesh] = {}
_PART: dict[tuple[str, str], object] = {}


def mesh_of(g: PartGeometry) -> Mesh:
    key = g.key or g.part
    if key not in _MESH:
        verts, tris = g.solid.tessellate(TESS_TOL_MM, 0.3)
        v = np.array([tuple(p) for p in verts], dtype=float)
        t = np.array(tris, dtype=np.int64).reshape(-1, 3)
        a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
        cross = np.cross(b - a, c - a)
        norm = np.linalg.norm(cross, axis=1)
        keep = norm > 1e-12
        t, cross, norm = t[keep], cross[keep], norm[keep]
        a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
        if len(_MESH) > 256:
            _MESH.clear()
        _MESH[key] = Mesh(v, t, (a + b + c) / 3, cross / norm[:, None], norm / 2)
    return _MESH[key]


def _memo(kind: str, g: PartGeometry, fn):
    key = (kind, g.key or g.part)
    if key not in _PART:
        if len(_PART) > 1024:
            _PART.clear()
        _PART[key] = fn()
    return _PART[key]


def made(g: PartGeometry) -> np.ndarray:
    """Mask of the mesh triangles that belong to the manufactured part, not to a bought
    component: a point just inside the surface at the triangle lies in the component."""
    def compute():
        m = mesh_of(g)
        probe = m.centroids - m.normals * 0.05
        keep = np.ones(len(probe), dtype=bool)
        for comp in g.components:
            bb = comp.bounding_box()
            lo, hi = np.array(tuple(bb.min)) - 0.1, np.array(tuple(bb.max)) + 0.1
            for i in np.nonzero(np.all((probe >= lo) & (probe <= hi), axis=1) & keep)[0]:
                if comp.is_inside(Vector(*probe[i]), 0.01):
                    keep[i] = False
        return keep

    return _memo("made", g, compute)


def r3(v) -> list[float]:
    return [round(float(x), 2) for x in v]


# ---------------------------------------------------------------------------- materials


def material_of(project: dict, notes: dict[str, dict], part: str) -> tuple[str, dict]:
    name = (notes.get(part) or {}).get("material") or project.get("default_material", "")
    return name, (project.get("materials") or {}).get(name) or {}


def is_printed(name: str, mat: dict) -> bool:
    return mat.get("process") in PRINT_PROCESSES or name.lower().startswith(PRINT_PREFIXES)


# ---------------------------------------------------------------------------- floating


def floating_parts(geoms: dict[str, PartGeometry]) -> tuple[list[str], float]:
    """Parts with no chain of contacts to a part that rests on the ground (lowest z)."""
    zmin = {p: g.solid.bounding_box().min.Z for p, g in geoms.items()}
    ground_z = min(zmin.values())
    grounded = deque(p for p, z in zmin.items() if z <= ground_z + GROUND_TOL_MM)
    links: dict[str, set[str]] = {p: set() for p in geoms}
    for a, b in contact_pairs(geoms, tol_mm=MOUNT_TOL_MM):
        links[a].add(b)
        links[b].add(a)
    seen = set(grounded)
    while grounded:
        for q in links[grounded.popleft()] - seen:
            seen.add(q)
            grounded.append(q)
    return sorted(set(geoms) - seen), ground_z


# ---------------------------------------------------------------------------- stability


def _hull(points: np.ndarray) -> np.ndarray:
    """2D convex hull (monotone chain), counter-clockwise."""
    pts = sorted({(round(float(x), 3), round(float(y), 3)) for x, y in points})
    if len(pts) < 3:
        return np.array(pts)

    def half(seq):
        out: list[tuple[float, float]] = []
        for p in seq:
            while len(out) >= 2 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                                     - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])) <= 0:
                out.pop()
            out.append(p)
        return out

    lower, upper = half(pts), half(reversed(pts))
    return np.array(lower[:-1] + upper[:-1])


def _direction(nx: float, ny: float) -> str:
    """X-forward, Y-left (project.md)."""
    if abs(nx) >= abs(ny):
        return "forward" if nx > 0 else "backward"
    return "to the left" if ny > 0 else "to the right"


def stability(geoms: dict[str, PartGeometry], project: dict, notes: dict[str, dict],
              ground_z: float) -> MassProperties:
    parts, total, moment = [], 0.0, np.zeros(3)
    default_density = float(project.get("density_g_cm3") or 1.0)
    for p, g in sorted(geoms.items()):
        name, mat = material_of(project, notes, p)
        vol, com = _memo("mass", g, lambda g=g: (g.solid.volume,
                                                 tuple(g.solid.center(CenterOf.MASS))))
        mass = vol / 1000 * float(mat.get("density_g_cm3") or default_density)
        parts.append(PartMass(part=p, material=name, volume_cm3=round(vol / 1000, 2),
                              mass_g=round(mass, 1), cog=r3(com)))
        total += mass
        moment += mass * np.array(com)
    cog = moment / total if total else np.zeros(3)
    # where the lowest parts touch the ground: their mesh vertices within the tolerance
    low = []
    for g in geoms.values():
        v = mesh_of(g).vertices
        low.append(v[v[:, 2] <= ground_z + GROUND_TOL_MM][:, :2])
    hull = _hull(np.concatenate(low)) if low else np.zeros((0, 2))
    tip, direction = None, None
    if len(hull) >= 3:
        h = cog[2] - ground_z
        best = None
        for i in range(len(hull)):
            a, b = hull[i], hull[(i + 1) % len(hull)]
            e = b - a
            n = np.array([e[1], -e[0]]) / (np.linalg.norm(e) or 1)  # outward for CCW
            d = float(np.dot(a - cog[:2], n))  # >0: the CoG is inside this edge
            angle = math.degrees(math.atan2(d, max(h, 1e-6)))
            if best is None or angle < best[0]:
                best = (angle, n)
        tip, direction = round(best[0], 1), _direction(*best[1])
    return MassProperties(
        total_mass_g=round(total, 1), cog=r3(cog), parts=parts,
        support_polygon=[r3((x, y, ground_z)) for x, y in hull], ground_z=round(ground_z, 2),
        tip_angle_deg=tip, tip_direction=direction)


# ---------------------------------------------------------------------------- walls


def _ray_hits(origins: np.ndarray, dirs: np.ndarray, m: Mesh, chunk: int = 48) -> np.ndarray:
    """Distance to the nearest triangle along each ray (inf if none); Möller–Trumbore."""
    v0 = m.vertices[m.tris[:, 0]]
    e1 = m.vertices[m.tris[:, 1]] - v0
    e2 = m.vertices[m.tris[:, 2]] - v0
    out = np.full(len(origins), np.inf)
    for s in range(0, len(origins), chunk):
        o, d = origins[s:s + chunk, None, :], dirs[s:s + chunk, None, :]
        p = np.cross(d, e2[None])
        det = np.einsum("rtk,tk->rt", p, e1)
        ok = np.abs(det) > 1e-12
        inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
        tv = o - v0[None]
        u = np.einsum("rtk,rtk->rt", tv, p) * inv
        q = np.cross(tv, e1[None])
        w = np.einsum("rtk,rtk->rt", np.broadcast_to(d, q.shape), q) * inv
        t = np.einsum("tk,rtk->rt", e2, q) * inv
        hit = ok & (u >= 0) & (w >= 0) & (u + w <= 1) & (t > 1e-3)
        out[s:s + chunk] = np.where(hit, t, np.inf).min(axis=1)
    return out


def wall_thickness(g: PartGeometry) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(points, local wall thickness, weight) of WALL_SAMPLES area-weighted surface samples
    (drawn with replacement, so a weight is how often a triangle was drawn)."""
    def compute():
        m = mesh_of(g)
        w = m.areas * made(g)
        if not w.any():
            return np.zeros((0, 3)), np.zeros(0), np.zeros(0)
        rng = np.random.default_rng(0)  # deterministic
        idx, count = np.unique(rng.choice(len(w), size=WALL_SAMPLES, p=w / w.sum()),
                               return_counts=True)
        pts = m.centroids[idx]
        return pts, _ray_hits(pts - m.normals[idx] * 1e-3, -m.normals[idx], m), count

    return _memo("wall", g, compute)


# ---------------------------------------------------------------------------- overhangs


def overhangs(g: PartGeometry, max_deg: float) -> dict[str, tuple[float, list[float] | None]]:
    """Per print orientation (which axis points up): overhang area (mm²) and its centre."""
    def compute():
        m = mesh_of(g)
        limit = -math.cos(math.radians(max_deg))
        out = {}
        for name, up in ORIENTATIONS.items():
            u = np.array(up, dtype=float)
            h = m.centroids @ u
            down = (m.normals @ u < limit) & (h > (m.vertices @ u).min() + 0.2) & made(g)
            area = float(m.areas[down].sum())
            where = (m.areas[down] @ m.centroids[down] / area).tolist() if area > 0 else None
            out[name] = (area, where)
        return out

    return _memo(f"overhang{max_deg}", g, compute)


# ---------------------------------------------------------------------------- report


def _limits(project: dict) -> tuple[dict, float]:
    return {**DEFAULTS, **(project.get("checks") or {})}, float(project.get("min_wall_mm") or 0)


def _floating_finding(p: str, g: PartGeometry) -> Finding:
    return Finding(
        id=f"floating:{p}", check=CheckKind.floating, severity=FindingSeverity.error, part=p,
        title=f"{p} is floating",
        detail="It touches no part that is connected to the ground, so nothing holds it.",
        location=r3(tuple(g.solid.bounding_box().center())),
        fix_prompt=f"{p} touches no other part: attach it to the part it should be mounted "
                   "on (bring it into contact and fasten it).")


def _stability_findings(mass: MassProperties, cfg: dict) -> list[Finding]:
    if mass.tip_angle_deg is None:
        return []
    heavy = sorted(mass.parts, key=lambda m: -m.mass_g * (m.cog[2] - mass.ground_z))[:2]
    names = ", ".join(m.part for m in heavy)
    limit = float(cfg["min_tip_angle_deg"])
    if mass.tip_angle_deg <= 0:
        return [Finding(
            id="stability", check=CheckKind.stability, severity=FindingSeverity.error,
            title=f"Falls over {mass.tip_direction}",
            detail="The centre of gravity is outside the support polygon.",
            location=mass.cog, value=mass.tip_angle_deg, limit=limit,
            fix_prompt=f"The assembly falls over {mass.tip_direction}: its centre of gravity "
                       f"is outside the wheelbase. Move heavy parts ({names}) lower and "
                       "toward the centre.")]
    if mass.tip_angle_deg < limit:
        return [Finding(
            id="stability", check=CheckKind.stability, severity=FindingSeverity.warning,
            title=f"Tips over {mass.tip_direction} on a {mass.tip_angle_deg}° slope",
            detail=f"Limit {limit}°: the centre of gravity is high or near the edge of the "
                   "support polygon.",
            location=mass.cog, value=mass.tip_angle_deg, limit=limit,
            fix_prompt=f"The assembly tips {mass.tip_direction} on a {mass.tip_angle_deg}° "
                       f"slope (should be at least {limit}°). Lower the centre of gravity: "
                       f"move heavy parts ({names}) lower or toward the centre.")]
    return []


def _part_findings(p: str, g: PartGeometry, project: dict, notes: dict) -> list[Finding]:
    """Manufacturing checks of one part: wall thickness, and overhangs if it is printed."""
    cfg, min_wall = _limits(project)
    name, mat = material_of(project, notes, p)
    out = []
    if min_wall > 0:
        pts, thick, weight = wall_thickness(g)
        thin = np.isfinite(thick) & (thick < min_wall - 0.05)
        if thin.any():
            i = int(np.argmin(np.where(thin, thick, np.inf)))
            share = round(100 * weight[thin].sum() / weight.sum(), 1)
            out.append(Finding(
                id=f"wall:{p}", check=CheckKind.wall_thickness,
                severity=FindingSeverity.warning, part=p,
                title=f"{p}: walls down to {thick[i]:.1f} mm",
                detail=f"Thinner than the {min_wall} mm minimum on about {share}% of the "
                       "surface.",
                location=r3(pts[i]), value=round(float(thick[i]), 2), limit=min_wall,
                fix_prompt=f"Thicken the thin walls of {p} to at least {min_wall} mm; the "
                           f"thinnest ({thick[i]:.1f} mm) is near {r3(pts[i])}."))
    if is_printed(name, mat):
        per = overhangs(g, float(cfg["max_overhang_deg"]))
        best = min(per, key=lambda k: (round(per[k][0], 1), k != "+Z"))
        area, where = per[best]
        if area > float(cfg["overhang_warn_mm2"]):
            out.append(Finding(
                id=f"overhang:{p}", check=CheckKind.overhang,
                severity=FindingSeverity.warning, part=p,
                title=f"{p}: {area:.0f} mm² of overhangs",
                detail=f"Needs supports even in its best print orientation ({best} up); "
                       f"steeper than {cfg['max_overhang_deg']}° from vertical.",
                location=r3(where) if where else None, value=round(area, 1),
                limit=float(cfg["overhang_warn_mm2"]),
                fix_prompt=f"Make {p} printable without supports when printed with {best} "
                           f"up: replace the {area:.0f} mm² of overhangs with 45° chamfers "
                           "or bridges, or split the part."))
    return out


def run_checks(geoms: dict[str, PartGeometry], spec: dict,
               owned: set[str]) -> tuple[list[Finding], MassProperties | None, float]:
    """All checks on the assembly; wall and overhang only for ``owned`` (agent) parts.

    ``spec`` is ``SpecStore.build_spec()``: ``project`` for limits and materials, ``parts``
    for each part's material.
    """
    t0 = time.perf_counter()
    project, notes = spec.get("project") or {}, spec.get("parts") or {}
    if not geoms:
        return [], None, 0.0
    with _LOCK:
        findings, mass = _assembly_checks(geoms, project, notes, owned)
    return findings, mass, (time.perf_counter() - t0) * 1000


def _assembly_checks(geoms, project, notes, owned):
    floating, ground_z = floating_parts(geoms)
    findings = [_floating_finding(p, geoms[p]) for p in floating]
    mass = stability(geoms, project, notes, ground_z)
    findings += _stability_findings(mass, _limits(project)[0])
    for p in sorted(owned & set(geoms)):
        findings += _part_findings(p, geoms[p], project, notes)
    return findings, mass


def part_checks(part: str, geoms: dict[str, PartGeometry], spec: dict) -> list[Finding]:
    """The checks an agent gets for its own part while it works (DESIGN §6.1): is the part
    floating, its walls and overhangs, and whether the assembly now falls over."""
    project, notes = spec.get("project") or {}, spec.get("parts") or {}
    with _LOCK:
        floating, ground_z = floating_parts(geoms)
        out = [_floating_finding(part, geoms[part])] if part in floating else []
        mass = stability(geoms, project, notes, ground_z)
        out += [f for f in _stability_findings(mass, _limits(project)[0])
                if f.severity is FindingSeverity.error]
        return out + _part_findings(part, geoms[part], project, notes)


def findings_text(findings: list[Finding]) -> str:
    """Findings as text for an agent: what, where, and the suggested fix."""
    return "\n".join(
        f"- [{f.severity.value}] {f.title}: {f.detail}"
        + (f" Near {f.location}." if f.location else "")
        + (f" Suggested fix: {f.fix_prompt}" if f.fix_prompt else "")
        for f in findings)
