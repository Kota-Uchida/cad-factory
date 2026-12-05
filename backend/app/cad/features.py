"""Pick a CAD feature from a 3D point (pick mode): face lookup + classification on exact B-rep.

``pick_feature(build, point, normal)`` finds the B-rep face under the user's click and turns
it into a feature reference an agent can act on:
- cylinder → **hole** (material outside) or **boss/pin** (material inside), grouped with the
  coaxial faces of the same radius; diameter, depth, axis; and how many identical holes the
  part has (a pattern)
- plane → **face** with its direction (top / bottom / ±X / ±Y side), size and area
- torus → **fillet** (radius); cone → **chamfer / countersink**
- a named feature returned by the part's ``build()`` (``features`` dict) wins when the point
  lies on it: ``[battery_box › vent_slots]``
Exports the feature's faces as a highlight GLB (node ``<part>__pick``).
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path

from build123d import Compound, Face, GeomType, Vector
from OCP.BRepAdaptor import BRepAdaptor_Surface

from .gltf import export_glb
from .runner import PartBuild, load_geometry

AXIS_TOL = 1e-3
POS_TOL = 0.05


def _axis_name(v: Vector) -> str:
    names = {(1, 0, 0): "+X (front)", (-1, 0, 0): "-X (rear)", (0, 1, 0): "+Y (left)",
             (0, -1, 0): "-Y (right)", (0, 0, 1): "+Z (up)", (0, 0, -1): "-Z (down)"}
    for k, name in names.items():
        if abs(v.X - k[0]) < 0.05 and abs(v.Y - k[1]) < 0.05 and abs(v.Z - k[2]) < 0.05:
            return name
    return f"({v.X:.2f}, {v.Y:.2f}, {v.Z:.2f})"


def _r(v, n=1):
    return [round(v.X, n), round(v.Y, n), round(v.Z, n)]


def _cyl(face: Face) -> tuple[Vector, Vector, float]:
    """(point on axis, unit axis direction, radius) of a cylindrical face."""
    c = BRepAdaptor_Surface(face.wrapped).Cylinder()
    ax = c.Axis()
    loc, d = ax.Location(), ax.Direction()
    return Vector(loc.X(), loc.Y(), loc.Z()), Vector(d.X(), d.Y(), d.Z()).normalized(), c.Radius()


def _same_line(p1: Vector, d1: Vector, p2: Vector, d2: Vector) -> bool:
    if abs(abs(d1.dot(d2)) - 1) > AXIS_TOL:
        return False
    off = p2 - p1
    return (off - d1 * off.dot(d1)).length < POS_TOL


def _bbox(shape) -> dict:
    b = shape.bounding_box()
    return {"min": _r(b.min, 2), "max": _r(b.max, 2)}


def _u_span(face: Face) -> float:
    ad = BRepAdaptor_Surface(face.wrapped)
    return ad.LastUParameter() - ad.FirstUParameter()


def _slot(solid, face: Face, p0: Vector, d: Vector, r: float) -> dict | None:
    """A partial cylinder paired with a parallel partial cylinder of the same radius nearby
    is the rounded end of a slot (stadium shape)."""
    if _u_span(face) > 2 * math.pi - 0.1:
        return None
    best = None
    for f in solid.faces():
        if f.geom_type != GeomType.CYLINDER or f is face or _u_span(f) > 2 * math.pi - 0.1:
            continue
        q, e, rr = _cyl(f)
        if abs(rr - r) > POS_TOL or abs(abs(e.dot(d)) - 1) > AXIS_TOL or _same_line(p0, d, q, e):
            continue
        off = q - p0
        run = off - d * off.dot(d)
        gap = run.length
        if not 0 < gap <= 12 * r:
            continue
        run = run.normalized()
        # a stadium's two arcs bulge AWAY from each other along the slot: rejects the ends
        # of neighbouring parallel slots, which sit side by side
        def bulge(face_, axis_pt):
            m = face_.position_at(0.5, 0.5)
            v = (m - axis_pt) - d * (m - axis_pt).dot(d)
            return v.normalized() if v.length > 1e-9 else v
        if bulge(face, p0).dot(run) > -0.98 or bulge(f, q).dot(run) < 0.98:
            continue
        # both arcs must be in the same wall: same position along the through-axis
        if abs((f.position_at(0.5, 0.5) - face.position_at(0.5, 0.5)).dot(d)) > 1.0:
            continue
        if best is None or gap < best[0]:
            best = (gap, f, q)
    if best is None:
        return None
    gap, other, q = best
    centre = (p0 + q) * 0.5
    run = (q - p0).normalized()
    depth = max(face.bounding_box().max.Z - face.bounding_box().min.Z,
                (face.bounding_box().max - face.bounding_box().min).dot(d))
    return {"kind": "slot", "faces": [face, other], "center": _r(centre, 2), "axis": _r(d, 3),
            "label": (f"slot {gap + 2 * r:.1f} × {2 * r:.1f} mm, long axis "
                      f"{_axis_name(run).split()[0].lstrip('+-')}, through the "
                      f"{_axis_name(d).split()[0].lstrip('+-')} wall, centre {_r(centre)}"),
            "dims": {"length": round(gap + 2 * r, 2), "width": round(2 * r, 2),
                     "depth": round(abs(depth), 2)}}


def _classify_cylinder(solid, face: Face, point: Vector) -> dict:
    p0, d, r = _cyl(face)
    n0 = face.normal_at(point)
    radial0 = (point - p0) - d * (point - p0).dot(d)
    if radial0.length > 1e-9 and n0.dot(radial0) < 0:  # concave → could be a slot end
        slot = _slot(solid, face, p0, d, r)
        if slot:
            return slot
    radial = (point - p0) - d * (point - p0).dot(d)
    n = face.normal_at(point)
    is_hole = radial.length > 1e-9 and n.dot(radial) < 0  # normal points at the axis
    group = [f for f in solid.faces() if f.geom_type == GeomType.CYLINDER
             and abs(_cyl(f)[2] - r) < POS_TOL and _same_line(p0, d, *_cyl(f)[:2])]
    if sum(_u_span(f) for f in group) < 2 * math.pi - 0.1:  # does not close: a rounded edge
        c = face.center()
        kind = "inner fillet" if is_hole else "edge fillet"
        return {"kind": "fillet", "faces": [face], "center": _r(c, 2), "axis": _r(d, 3),
                "label": f"{kind} R{r:.1f} mm along {_axis_name(d).split()[0].lstrip('+-')}, "
                         f"near {_r(c)}", "dims": {"radius": round(r, 2)}}
    ts = []
    for f in group:
        b = f.bounding_box()
        for x in (b.min.X, b.max.X):
            for y in (b.min.Y, b.max.Y):
                for z in (b.min.Z, b.max.Z):
                    ts.append((Vector(x, y, z) - p0).dot(d))
    depth = max(ts) - min(ts)
    centre = p0 + d * ((max(ts) + min(ts)) / 2)
    # identical holes/bosses elsewhere in the part (a pattern), by radius + parallel axis
    axes = []
    for f in solid.faces():
        if f.geom_type != GeomType.CYLINDER:
            continue
        q, e, rr = _cyl(f)
        if abs(rr - r) < POS_TOL and abs(abs(e.dot(d)) - 1) < AXIS_TOL \
                and not any(_same_line(q, e, a, d) for a in axes):
            axes.append(q)
    kind = "hole" if is_hole else "boss"
    label = (f"{kind} Ø{2 * r:.1f} mm, depth {depth:.1f} mm, axis {_axis_name(d)}, "
             f"centre {_r(centre)}" + (f" (one of {len(axes)} identical)" if len(axes) > 1
                                       else ""))
    return {"kind": kind, "label": label, "faces": group, "center": _r(centre, 2),
            "axis": _r(d, 3), "dims": {"diameter": round(2 * r, 2), "depth": round(depth, 2),
                                       "pattern_count": len(axes)}}


def _classify_plane(face: Face, point: Vector) -> dict:
    n = face.normal_at(point)
    b = face.bounding_box()
    size = [round(b.max.X - b.min.X, 1), round(b.max.Y - b.min.Y, 1),
            round(b.max.Z - b.min.Z, 1)]
    dims = sorted([s for s in size if s > 0.05], reverse=True)[:2]
    where = {"+Z (up)": "top face", "-Z (down)": "bottom face"}.get(_axis_name(n),
                                                                    f"side face {_axis_name(n)}")
    c = face.center()
    return {"kind": "face", "faces": [face], "center": _r(c, 2), "axis": _r(n, 3),
            "label": f"{where}, {' × '.join(f'{v:g}' for v in dims)} mm, "
                     f"area {face.area:.0f} mm², centre {_r(c)}",
            "dims": {"size": dims, "area": round(face.area, 1)}}


def _classify_other(face: Face, point: Vector) -> dict:
    gt = face.geom_type
    c = face.center()
    if gt == GeomType.TORUS:
        minor = BRepAdaptor_Surface(face.wrapped).Torus().MinorRadius()
        return {"kind": "fillet", "faces": [face], "center": _r(c, 2), "axis": None,
                "label": f"fillet R{minor:.1f} mm near {_r(c)}",
                "dims": {"radius": round(minor, 2)}}
    if gt == GeomType.CONE:
        cone = BRepAdaptor_Surface(face.wrapped).Cone()
        ang = math.degrees(cone.SemiAngle())
        return {"kind": "chamfer", "faces": [face], "center": _r(c, 2), "axis": None,
                "label": f"chamfer / countersink ({abs(ang):.0f}°) near {_r(c)}",
                "dims": {"semi_angle_deg": round(abs(ang), 1)}}
    return {"kind": "surface", "faces": [face], "center": _r(c, 2), "axis": None,
            "label": f"{gt.name.lower()} surface near {_r(c)}", "dims": {}}


def pick_feature(build: PartBuild, point: list[float], normal: list[float] | None,
                 out_dir: Path, asset_url) -> dict:
    geom = load_geometry(build)
    solid = geom.solid
    p = Vector(*point)
    face = min(solid.faces(), key=lambda f: f.distance_to(p))
    if face.geom_type == GeomType.CYLINDER:
        info = _classify_cylinder(solid, face, p)
    elif face.geom_type == GeomType.PLANE:
        info = _classify_plane(face, p)
    else:
        info = _classify_other(face, p)

    name = None
    for fname, fshape in geom.features.items():  # a named feature wins
        try:
            if fshape.distance_to(p) <= 0.2:
                name = fname
                break
        except Exception:  # noqa: BLE001, S112
            continue

    faces = info.pop("faces")
    shape = Compound(faces)
    ref_id = "f" + hashlib.sha1(f"{build.cache_key}{sorted(map(str, info['center']))}"
                                f"{info['kind']}".encode()).hexdigest()[:6]
    path = export_glb({f"{build.part}__pick": shape}, out_dir / f"{ref_id}.glb")
    title = f"{build.part} › {name or info['kind']}"
    return {"ref_id": ref_id, "part": build.part, "name": name, "title": title,
            "point": [round(v, 2) for v in point], **info, "bbox": _bbox(shape),
            "highlight_url": asset_url(path), "face_count": len(faces)}
