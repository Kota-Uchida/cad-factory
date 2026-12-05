"""Shape helpers that make parts look manufactured rather than blocky.

All helpers take and return build123d shapes in assembly coordinates (mm, Z-up).
Fillets and chamfers go through ``soft_fillet`` / ``soft_chamfer``: if OCCT cannot round an
edge set, the shape is returned unchanged instead of failing the build — appearance must
never break a part.
"""

from __future__ import annotations

from collections.abc import Iterable

from build123d import Axis, Box, Cylinder, Edge, Part, Pos, Rot, ShapeList, chamfer, fillet


def soft_fillet(part: Part, edges: Iterable[Edge] | ShapeList, radius: float) -> Part:
    edges = list(edges)
    if not edges or radius <= 0:
        return part
    try:
        out = fillet(edges, radius)
        return out if out.is_valid else part
    except Exception:  # noqa: BLE001 — OCCT raises various errors for impossible fillets
        return part


def soft_chamfer(part: Part, edges: Iterable[Edge] | ShapeList, length: float) -> Part:
    edges = list(edges)
    if not edges or length <= 0:
        return part
    try:
        out = chamfer(edges, length)
        return out if out.is_valid else part
    except Exception:  # noqa: BLE001
        return part


def box_minmax(lo, hi) -> Part:
    """Axis-aligned box from its min and max corners."""
    return Pos(*[(lo[i] + hi[i]) / 2 for i in range(3)]) * Box(*[hi[i] - lo[i] for i in range(3)])


def rounded_box(center, size, r_vertical: float = 0.0, r_edges: float = 0.0) -> Part:
    """Box with rounded vertical corners (``r_vertical``) and softened remaining edges."""
    b = Pos(*center) * Box(*size)
    b = soft_fillet(b, b.edges().filter_by(Axis.Z), r_vertical)
    if r_edges > 0:
        b = soft_fillet(b, b.edges().group_by(Axis.Z)[-1], r_edges)
        b = soft_fillet(b, b.edges().group_by(Axis.Z)[0], r_edges)
    return b


def slot(center, length: float, width: float, depth: float, axis: str = "x",
         normal: str = "z") -> Part:
    """Stadium-shaped slot cutter (for vents, cable passes, adjustment slots).

    ``axis`` is the long direction, ``normal`` the cutting direction ("x", "y" or "z").
    """
    core = Box(length - width, width, depth) + Pos(-(length - width) / 2, 0, 0) * Cylinder(
        width / 2, depth) + Pos((length - width) / 2, 0, 0) * Cylinder(width / 2, depth)
    # orient: built with long axis X, normal Z
    rot = {("x", "z"): Rot(0, 0, 0), ("y", "z"): Rot(0, 0, 90),
           ("x", "y"): Rot(90, 0, 0), ("z", "y"): Rot(90, 0, 90),
           ("z", "x"): Rot(0, 90, 0), ("y", "x"): Rot(90, 90, 0)}[(axis, normal)]
    return Pos(*center) * (rot * core)


def shell_open_top(outer: Part, wall: float) -> Part:
    """Hollow a solid, removing its top face (box-like containers)."""
    from build123d import offset

    try:
        top = outer.faces().sort_by(Axis.Z)[-1]
        out = offset(outer, amount=-wall, openings=top)
        return out if out.is_valid else outer
    except Exception:  # noqa: BLE001
        return outer
