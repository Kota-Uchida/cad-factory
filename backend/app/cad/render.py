"""Headless rendering of the assembly for visual review (DESIGN §6.2).

A small numpy rasteriser over the meshes the engineering checks already make (`checks.mesh_of`):
orthographic views, a depth buffer, Lambert shading and outlines at silhouettes, part borders
and creases. No GPU, no X server, no extra dependency, so it renders the same on a laptop, in
CI and in Docker (VTK needs a display; DESIGN §13).

`review_sheet` makes one PNG with four views of a part in its assembly: an overview of the
whole assembly and three close-ups of the part, the part in its colour and the rest grey.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw

from .checks import _LOCK, Mesh, made, mesh_of
from .runner import PartGeometry

CHUNK = 4_000_000  # candidate pixels per vectorised pass (memory)
COMPONENT = np.array([0.16, 0.17, 0.19])  # bought parts carried by the reviewed part
BACKGROUND = np.array([0.95, 0.955, 0.965])
LIGHT = np.array([-0.35, 0.45, 0.82])  # in camera space (x right, y up, z towards the viewer)
LIGHT = LIGHT / np.linalg.norm(LIGHT)

# direction from the target towards the eye (X forward, Y left, Z up), and the image's up
VIEWS: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {
    "front-right": ((1.0, -1.25, 0.9), (0, 0, 1)),
    "back-left": ((-1.0, 1.25, 0.9), (0, 0, 1)),
    "front": ((1.0, 0.0, 0.0), (0, 0, 1)),
    "right": ((0.0, -1.0, 0.0), (0, 0, 1)),
    "top": ((0.0, 0.0, 1.0), (1, 0, 0)),
}


def _rgb(hex_color: str) -> np.ndarray:
    h = hex_color.lstrip("#")
    return np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)])


def _camera(view: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    eye, up = (np.array(v, dtype=float) for v in VIEWS[view])
    back = eye / np.linalg.norm(eye)  # camera z: towards the viewer
    right = np.cross(up, back)
    right /= np.linalg.norm(right)
    return right, np.cross(back, right), back


@dataclass
class Frame:
    """What a view saw, to map an image point back to the 3D point under it."""

    rot: np.ndarray  # world -> camera
    centre: np.ndarray
    scale: float
    size: tuple[int, int]
    zbuf: np.ndarray  # (h, w) camera z of the nearest surface, -inf = background
    pid: np.ndarray  # (h, w) index into the rendered items, -1 = background

    def locate(self, fx: float, fy: float, prefer: int | None = None,
               radius: float = 0.08) -> np.ndarray | None:
        """World point (mm) under the image point (fx, fy as fractions of width/height),
        snapped to the nearest surface within ``radius`` (fraction of the width), on item
        ``prefer`` if one is near. None if nothing is near."""
        w, h = self.size
        px, py = fx * w, fy * h
        r = radius * w
        ys, xs = np.mgrid[max(0, int(py - r)):min(h, int(py + r) + 1),
                          max(0, int(px - r)):min(w, int(px + r) + 1)]
        if not xs.size:
            return None
        d2 = (xs + 0.5 - px) ** 2 + (ys + 0.5 - py) ** 2
        ids = self.pid[ys, xs]
        for mask in ((ids == prefer) if prefer is not None else None, ids >= 0):
            if mask is None:
                continue
            ok = mask & (d2 <= r * r)
            if ok.any():
                k = np.argmin(np.where(ok, d2, np.inf))
                x, y = xs.flat[k], ys.flat[k]
                cam = np.array([(x + 0.5 - w / 2) / self.scale + self.centre[0],
                                (h / 2 - (y + 0.5)) / self.scale + self.centre[1],
                                self.zbuf[y, x]])
                return cam @ self.rot  # rot is orthonormal: inverse = transpose
        return None

    def project(self, point: np.ndarray) -> tuple[float, float]:
        """Image position (fractions of width/height) of a world point."""
        w, h = self.size
        c = np.asarray(point, dtype=float) @ self.rot.T
        return (((c[0] - self.centre[0]) * self.scale + w / 2) / w,
                (h / 2 - (c[1] - self.centre[1]) * self.scale) / h)


def render(items: list[tuple[Mesh, np.ndarray]], view: str, size: tuple[int, int],
           focus: tuple[np.ndarray, np.ndarray], margin: float = 0.08) -> np.ndarray:
    """RGB float image (h, w, 3) of the meshes, framing ``focus`` (lo, hi). Each mesh has one
    colour (3,) or one per triangle (n, 3)."""
    return render_frame(items, view, size, focus, margin)[0]


def render_frame(items: list[tuple[Mesh, np.ndarray]], view: str, size: tuple[int, int],
                 focus: tuple[np.ndarray, np.ndarray], margin: float = 0.08
                 ) -> tuple[np.ndarray, Frame]:
    """``render`` plus the view's Frame (camera and depth, for ``Frame.locate``)."""
    w, h = size
    right, up, back = _camera(view)
    rot = np.stack([right, up, back])  # world -> camera
    lo, hi = focus
    corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1])
                        for z in (lo[2], hi[2])]) @ rot.T
    cmin, cmax = corners.min(0), corners.max(0)
    span = np.maximum(cmax - cmin, 1e-6)
    scale = min(w / span[0], h / span[1]) * (1 - 2 * margin)
    centre = (cmin + cmax) / 2

    tris, normals, colours, ids = [], [], [], []
    for k, (m, colour) in enumerate(items):
        n = m.normals @ rot.T
        keep = n[:, 2] > 1e-6  # facing the camera (meshes are closed)
        v = m.vertices @ rot.T
        t = v[m.tris[keep]]  # (n, 3, 3) camera space
        t[..., 0] = (t[..., 0] - centre[0]) * scale + w / 2
        t[..., 1] = h / 2 - (t[..., 1] - centre[1]) * scale
        tris.append(t)
        normals.append(n[keep])
        colour = np.asarray(colour, dtype=float)  # one colour, or one per triangle
        colours.append(colour[keep] if colour.ndim == 2 else np.broadcast_to(colour, (len(t), 3)))
        ids.append(np.full(len(t), k))
    if not tris:
        return np.broadcast_to(BACKGROUND, (h, w, 3)).copy(), Frame(
            rot, centre, scale, (w, h), np.full((h, w), -np.inf), np.full((h, w), -1))
    t = np.concatenate(tris)
    src = np.arange(len(t))  # index of the original triangle (normal, colour, id)
    normal, colour, part = np.concatenate(normals), np.concatenate(colours), np.concatenate(ids)
    # clip each triangle's pixel box to the image; drop those off screen or edge-on
    x0 = np.clip(np.floor(t[..., 0].min(1)), 0, w)
    x1 = np.clip(np.ceil(t[..., 0].max(1)), 0, w)
    y0 = np.clip(np.floor(t[..., 1].min(1)), 0, h)
    y1 = np.clip(np.ceil(t[..., 1].max(1)), 0, h)
    vis = (x1 > x0) & (y1 > y0) & (normal[src][:, 2] > 0.02)
    t, src = t[vis], src[vis]
    x0, y0 = x0[vis].astype(np.int64), y0[vis].astype(np.int64)
    bw = x1[vis].astype(np.int64) - x0
    count = bw * (y1[vis].astype(np.int64) - y0)

    # rasterise: test the pixel centres in each triangle's (clipped) box, in chunks of about
    # CHUNK candidates; the nearest hit per pixel wins (depth buffer)
    zbuf = np.full(h * w, -np.inf)  # camera z: larger is nearer
    tbuf = np.full(h * w, -1)
    ax, ay, az = t[:, 0].T
    bx, by, bz = t[:, 1].T
    cx, cy, cz = t[:, 2].T
    den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
    good = np.abs(den) > 1e-9
    den = np.where(good, den, 1.0)
    ends = np.cumsum(count)
    start = 0
    while start < len(t):
        stop = int(np.searchsorted(ends, (ends[start - 1] if start else 0) + CHUNK)) + 1
        stop = min(max(stop, start + 1), len(t))
        ti = np.repeat(np.arange(start, stop), count[start:stop])
        first = np.repeat(ends[start:stop] - count[start:stop], count[start:stop])
        local = np.arange(len(ti)) + (ends[start - 1] if start else 0) - first
        px = x0[ti] + local % bw[ti]
        py = y0[ti] + local // bw[ti]
        fx, fy = px + 0.5, py + 0.5
        l1 = ((by[ti] - cy[ti]) * (fx - cx[ti]) + (cx[ti] - bx[ti]) * (fy - cy[ti])) / den[ti]
        l2 = ((cy[ti] - ay[ti]) * (fx - cx[ti]) + (ax[ti] - cx[ti]) * (fy - cy[ti])) / den[ti]
        l3 = 1 - l1 - l2
        inside = good[ti] & (l1 >= -1e-4) & (l2 >= -1e-4) & (l3 >= -1e-4)
        start = stop
        if not inside.any():
            continue
        ti, l1, l2, l3 = ti[inside], l1[inside], l2[inside], l3[inside]
        zz = l1 * az[ti] + l2 * bz[ti] + l3 * cz[ti]
        pix = py[inside] * w + px[inside]
        order = np.lexsort((-zz, pix))
        pix, zz, ti = pix[order], zz[order], ti[order]
        keep = np.ones(len(pix), dtype=bool)
        keep[1:] = pix[1:] != pix[:-1]
        pix, zz, ti = pix[keep], zz[keep], ti[keep]
        better = zz > zbuf[pix]
        zbuf[pix[better]] = zz[better]
        tbuf[pix[better]] = src[ti[better]]

    hit = tbuf >= 0
    img = np.broadcast_to(BACKGROUND, (h * w, 3)).copy()
    tri = tbuf[hit]
    n = normal[tri]
    shade = 0.42 + 0.58 * np.clip(n @ LIGHT, 0, 1) + 0.08 * n[:, 2]
    img[hit] = np.clip(colour[tri] * shade[:, None], 0, 1)

    # outlines: silhouettes, part borders, depth jumps and creases
    pid = np.where(hit, part[np.maximum(tbuf, 0)], -1).reshape(h, w)
    zz = np.where(hit, zbuf, -1e9).reshape(h, w)
    nn = np.zeros((h * w, 3))
    nn[hit] = n
    nn = nn.reshape(h, w, 3)
    edge = np.zeros((h, w), dtype=bool)
    jump = 1.5  # mm (camera z is not scaled)
    for dy, dx in ((0, 1), (1, 0)):
        a = (slice(0, h - dy), slice(0, w - dx))
        b = (slice(dy, h), slice(dx, w))
        both = (pid[a] >= 0) & (pid[b] >= 0)
        e = (pid[a] != pid[b]) | (both & ((np.abs(zz[a] - zz[b]) > jump)
                                          | (np.einsum("ijk,ijk->ij", nn[a], nn[b]) < 0.8)))
        edge[a] |= e
        edge[b] |= e
    img = img.reshape(h, w, 3)
    img[edge] = img[edge] * 0.35
    return img, Frame(rot, centre, scale, (w, h), zbuf.reshape(h, w), pid)


def _png(img: np.ndarray) -> Image.Image:
    return Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8))


def _bbox(geoms: list[PartGeometry]) -> tuple[np.ndarray, np.ndarray]:
    """From the meshes (cached), not OCCT's optimal box (slow on large parts)."""
    v = [mesh_of(g).vertices for g in geoms]
    return np.min([x.min(0) for x in v], axis=0), np.max([x.max(0) for x in v], axis=0)


PIN_COLOURS = {"major": (220, 38, 38), "minor": (217, 119, 6)}


@dataclass
class ReviewSheet:
    """The review image and what each view saw (DESIGN §6.2): ``locate`` turns a point the
    reviewer names on a view into a 3D pin on the part; ``annotate`` draws numbered pins."""

    png: bytes
    tile: tuple[int, int]
    frames: list[Frame] = field(default_factory=list)
    part_index: int = 0  # the reviewed part in each frame's item ids

    def locate(self, view: int, fx: float, fy: float) -> list[float] | None:
        """3D point (mm) under (fx, fy) in view 1..4, fractions of the view's size."""
        if not 1 <= view <= len(self.frames):
            return None
        p = self.frames[view - 1].locate(min(max(fx, 0.0), 1.0), min(max(fy, 0.0), 1.0),
                                         prefer=self.part_index)
        return None if p is None else [round(float(v), 2) for v in p]

    def annotate(self, pins: list[tuple[int, str, list[float]]]) -> bytes:
        """The sheet with a numbered circle at each pin (number, severity, 3D point) in every
        close-up (views 2-4) where it is on screen."""
        sheet = Image.open(io.BytesIO(self.png)).convert("RGB")
        draw = ImageDraw.Draw(sheet)
        tw, th = self.tile
        for k, frame in enumerate(self.frames):
            if k == 0:
                continue  # the overview is too small for pins
            ox, oy = (k % 2) * tw, (k // 2) * th
            for n, severity, point in pins:
                fx, fy = frame.project(np.array(point))
                if not (0.02 <= fx <= 0.98 and 0.06 <= fy <= 0.98):
                    continue
                x, y = ox + fx * tw, oy + fy * th
                colour = PIN_COLOURS.get(severity, PIN_COLOURS["minor"])
                draw.ellipse((x - 10, y - 10, x + 10, y + 10), fill=colour,
                             outline=(255, 255, 255), width=2)
                label = str(n)
                tx = draw.textlength(label)
                draw.text((x - tx / 2, y - 6), label, fill=(255, 255, 255))
        buf = io.BytesIO()
        sheet.save(buf, "PNG", optimize=True)
        return buf.getvalue()


def review_sheet(geoms: dict[str, PartGeometry], part: str, colour: str,
                 tile: tuple[int, int] = (512, 384), supersample: float = 1.5) -> ReviewSheet:
    """The assembly overview and three close-ups of ``part`` (in ``colour``)."""
    with _LOCK:
        items, base = [], []
        greys = [0.80, 0.72, 0.86, 0.76]
        for i, (p, g) in enumerate(sorted(geoms.items())):
            rgb = _rgb(colour) if p == part else np.full(3, greys[i % len(greys)])
            if p == part and g.components:  # bought components it carries: dark
                rgb = np.where(made(g)[:, None], rgb, COMPONENT)
            (items if p == part else base).append((mesh_of(g), rgb))
        everything = base + items
        lo, hi = _bbox(list(geoms.values()))
        plo, phi = _bbox([geoms[part]])
        pad = np.maximum((phi - plo) * 0.35, 15.0)
        close = (plo - pad, phi + pad)
        shots = [("assembly", "front-right", (lo, hi)), (part, "front-right", close),
                 (part, "back-left", close), (part, "top", close)]
        big = (round(tile[0] * supersample), round(tile[1] * supersample))
        sheet = Image.new("RGB", (tile[0] * 2, tile[1] * 2), "white")
        draw = ImageDraw.Draw(sheet)
        frames = []
        for k, (what, view, focus) in enumerate(shots):
            rgb, frame = render_frame(everything, view, big, focus)
            frames.append(frame)
            img = _png(rgb).resize(tile, Image.LANCZOS)
            x, y = (k % 2) * tile[0], (k // 2) * tile[1]
            sheet.paste(img, (x, y))
            draw.rectangle((x, y, x + tile[0] - 1, y + tile[1] - 1), outline=(200, 200, 205))
            draw.text((x + 8, y + 6), f"{k + 1}. {what} - {view} view", fill=(40, 40, 50))
    buf = io.BytesIO()
    sheet.save(buf, "PNG", optimize=True)
    return ReviewSheet(buf.getvalue(), tile, frames, part_index=len(base))
