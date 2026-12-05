"""GLB export following DESIGN §7.5.

Design frame: millimetres, Z-up, X-forward, Y-left.
GLB files: standard glTF 2.0, metres, Y-up. Placement is baked into the vertices and
every node has an identity transform, so the viewer only needs one root transform
(rotation +90° about X, scale 1000) to get back to the design frame.

build123d's ``export_gltf`` is deliberately not used: it rotates the mesh to Y-up but keeps
a shape's Location translation in Z-up (see DESIGN §7.5).
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import numpy as np
import trimesh
from build123d import Shape

# design (x, y, z) [mm] -> glTF (X, Y, Z) [m] = (x, z, -y) / 1000
DESIGN_TO_GLTF = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]]) / 1000.0
# glTF (X, Y, Z) [m] -> design (x, y, z) [mm] = (X, -Z, Y) * 1000
GLTF_TO_DESIGN = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]]) * 1000.0

DEFAULT_TOLERANCE_MM = 0.05


def shape_to_mesh(shape: Shape, tolerance_mm: float = DEFAULT_TOLERANCE_MM) -> trimesh.Trimesh:
    """Tessellate a build123d shape into a trimesh in the design frame (mm, Z-up)."""
    verts, tris = shape.tessellate(tolerance_mm)
    vertices = np.array([[v.X, v.Y, v.Z] for v in verts], dtype=np.float64)
    faces = np.array(tris, dtype=np.int64).reshape(-1, 3)
    return trimesh.Trimesh(vertices=vertices, faces=faces, process=False)


def design_to_gltf(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Return a copy of ``mesh`` with vertices mapped from the design frame to glTF."""
    out = mesh.copy()
    out.vertices = mesh.vertices @ DESIGN_TO_GLTF.T
    return out


def export_glb(
    nodes: Mapping[str, Shape | trimesh.Trimesh],
    path: str | Path,
    tolerance_mm: float = DEFAULT_TOLERANCE_MM,
) -> Path:
    """Write named shapes/meshes (in the design frame) to one GLB file.

    ``nodes`` maps node names (e.g. ``"lidar_mount__solid"``, ``"lidar_mount__ghost"``) to
    build123d shapes or trimesh meshes in design-frame millimetres.
    """
    scene = trimesh.Scene()
    for name, obj in nodes.items():
        mesh = obj if isinstance(obj, trimesh.Trimesh) else shape_to_mesh(obj, tolerance_mm)
        scene.add_geometry(design_to_gltf(mesh), node_name=name, geom_name=name)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Normals are required: without them three.js lights every surface black.
    # build123d tessellates each B-rep face with its own vertices, so per-vertex normals are
    # smooth within a face (cylinders) and sharp across face boundaries (box edges).
    scene.export(path, file_type="glb", include_normals=True)
    return path


def load_glb_design_frame(path: str | Path) -> dict[str, trimesh.Trimesh]:
    """Load a GLB and return its meshes in the design frame, keyed by node name."""
    scene = trimesh.load(path, force="scene")
    out: dict[str, trimesh.Trimesh] = {}
    for node_name in scene.graph.nodes_geometry:
        transform, geom_name = scene.graph[node_name]
        mesh = scene.geometry[geom_name].copy()
        mesh.apply_transform(transform)
        mesh.vertices = mesh.vertices @ GLTF_TO_DESIGN.T
        out[node_name] = mesh
    return out
