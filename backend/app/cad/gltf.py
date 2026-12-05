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
from OCP.BRepTools import BRepTools

# design (x, y, z) [mm] -> glTF (X, Y, Z) [m] = (x, z, -y) / 1000
DESIGN_TO_GLTF = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]]) / 1000.0
# glTF (X, Y, Z) [m] -> design (x, y, z) [mm] = (X, -Z, Y) * 1000
GLTF_TO_DESIGN = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]]) * 1000.0

# Display tessellation: 0.1 mm chordal deviation, 0.25 rad (~14°) angular. Smooth normals hide
# the facets; ~4x smaller files than 0.05 mm / 0.1 rad on detailed parts.
DEFAULT_TOLERANCE_MM = 0.1
DEFAULT_ANGULAR_RAD = 0.25


def shape_to_mesh(shape: Shape, tolerance_mm: float = DEFAULT_TOLERANCE_MM,
                  angular_rad: float = DEFAULT_ANGULAR_RAD) -> trimesh.Trimesh:
    """Tessellate a build123d shape into a trimesh in the design frame (mm, Z-up).

    Any triangulation stored in the shape (e.g. from a .brep file) is discarded first: OCCT
    never re-meshes coarser than an existing mesh, so the requested tolerance would be
    ignored."""
    BRepTools.Clean_s(shape.wrapped)
    verts, tris = shape.tessellate(tolerance_mm, angular_rad)
    vertices = np.array([[v.X, v.Y, v.Z] for v in verts], dtype=np.float64)
    faces = np.array(tris, dtype=np.int64).reshape(-1, 3)
    return trimesh.Trimesh(vertices=vertices, faces=faces, process=False)


def design_to_gltf(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Return a copy of ``mesh`` with vertices mapped from the design frame to glTF."""
    out = mesh.copy()
    out.vertices = mesh.vertices @ DESIGN_TO_GLTF.T
    return out


def pbr_material(name: str, spec: Mapping) -> trimesh.visual.material.PBRMaterial:
    """glTF metallic-roughness material from a ``project.md`` materials entry."""
    hexcol = str(spec.get("color", "#cccccc")).lstrip("#")
    rgb = [int(hexcol[i : i + 2], 16) for i in (0, 2, 4)]
    return trimesh.visual.material.PBRMaterial(
        name=name, baseColorFactor=[*rgb, 255],
        metallicFactor=float(spec.get("metallic", 0.0)),
        roughnessFactor=float(spec.get("roughness", 0.5)),
    )


def export_glb(
    nodes: Mapping[str, Shape | trimesh.Trimesh],
    path: str | Path,
    tolerance_mm: float = DEFAULT_TOLERANCE_MM,
    materials: Mapping[str, trimesh.visual.material.PBRMaterial] | None = None,
) -> Path:
    """Write named shapes/meshes (in the design frame) to one GLB file.

    ``nodes`` maps node names (e.g. ``"lidar_mount__solid"``, ``"lidar_mount__ghost"``) to
    build123d shapes or trimesh meshes in design-frame millimetres. ``materials`` optionally
    maps node names to PBR materials (solids carry their spec material; overlays such as
    ghosts and keep-outs carry none and are styled by the viewer).
    """
    scene = trimesh.Scene()
    for name, obj in nodes.items():
        mesh = obj if isinstance(obj, trimesh.Trimesh) else shape_to_mesh(obj, tolerance_mm)
        mesh = design_to_gltf(mesh)
        if materials and name in materials:
            mesh.visual = trimesh.visual.TextureVisuals(material=materials[name])
        scene.add_geometry(mesh, node_name=name, geom_name=name)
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
