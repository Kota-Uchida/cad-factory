"""Screw helpers: hole cutters plus the driver-access space (bit + driver) the gate checks.

All functions work in assembly coordinates (mm, Z-up). ``access_dir`` is the direction the
screwdriver comes from (e.g. ``(0, 0, 1)`` = from above).

Typical use in a part script::

    for h in interface(spec, "if_top_deck_front")["geometry"]["holes"]:
        s = screw(spec, h["thread"], (h["x"], h["y"], plane_z + plate_t), h["access_dir"])
        plate -= s.clearance_hole(depth=plate_t)
        tool_clearances.append(s.driver_access)
"""

from __future__ import annotations

from dataclasses import dataclass

from build123d import Axis, Cylinder, Part, Pos, Rot, Vector

# thread: (clearance hole Ø, tap drill Ø, head Ø, head height)
THREADS = {
    "M2": (2.4, 1.6, 3.8, 2.0),
    "M2.5": (2.9, 2.05, 4.5, 2.5),
    "M3": (3.4, 2.5, 5.5, 3.0),
    "M4": (4.5, 3.3, 7.0, 4.0),
}
DEFAULT_DRIVER = {"diameter": 8.0, "length": 60.0}
BIT_LENGTH = 15.0  # mm of slim bit above the head before the driver widens to "diameter"


def _along(direction: Vector, start: Vector, length: float, diameter: float) -> Part:
    """Cylinder of ``diameter`` from ``start`` extending ``length`` along ``direction``."""
    d = direction.normalized()
    cyl = Cylinder(diameter / 2, length)  # centred on the origin, axis Z
    z = Vector(0, 0, 1)
    if (d - z).length > 1e-9:
        if (d + z).length < 1e-9:
            cyl = Rot(180, 0, 0) * cyl
        else:
            axis = z.cross(d)
            angle = z.get_angle(d)
            cyl = cyl.rotate(Axis((0, 0, 0), axis), angle)
    centre = start + d * (length / 2)
    return Pos(centre.X, centre.Y, centre.Z) * cyl


@dataclass
class Screw:
    thread: str
    head_point: tuple[float, float, float]  # where the screw head sits (top of the stack)
    access_dir: tuple[float, float, float]
    driver_diameter: float
    driver_length: float
    bit_length: float = BIT_LENGTH

    @property
    def _dir(self) -> Vector:
        return Vector(*self.access_dir).normalized()

    @property
    def _head(self) -> Vector:
        return Vector(*self.head_point)

    def clearance_hole(self, depth: float) -> Part:
        """Through-hole cutter going ``depth`` into the material below the head."""
        dia = THREADS[self.thread][0]
        return _along(-self._dir, self._head + self._dir * 0.01, depth + 0.02, dia)

    def tapped_hole(self, depth: float) -> Part:
        """Tap-drill cutter (the thread itself is not modelled)."""
        dia = THREADS[self.thread][1]
        return _along(-self._dir, self._head + self._dir * 0.01, depth + 0.02, dia)

    def head(self) -> Part:
        _, _, head_d, head_h = THREADS[self.thread]
        return _along(self._dir, self._head, head_h, head_d)

    @property
    def driver_access(self) -> Part:
        """The space a screwdriver needs above the head, which must stay free (also of this
        part's own walls): a slim bit (a little narrower than the head, so a counterbore that
        fits the head fits the bit) for ``bit_length``, then the full driver diameter."""
        _, _, head_d, head_h = THREADS[self.thread]
        top = self._head + self._dir * head_h
        bit_len = min(self.bit_length, self.driver_length)
        bit = _along(self._dir, top, bit_len, head_d - 0.5)
        if bit_len >= self.driver_length:
            return bit
        return bit + _along(self._dir, top + self._dir * bit_len,
                            self.driver_length - bit_len, self.driver_diameter)


def screw(spec: dict, thread: str, head_point, access_dir=(0, 0, 1)) -> Screw:
    if thread not in THREADS:
        raise KeyError(f"unknown thread {thread!r}; known: {', '.join(THREADS)}")
    driver = spec.get("project", {}).get("driver_clearance", {}).get(thread, DEFAULT_DRIVER)
    return Screw(thread, tuple(head_point), tuple(access_dir), float(driver["diameter"]),
                 float(driver["length"]), float(driver.get("bit_length", BIT_LENGTH)))
