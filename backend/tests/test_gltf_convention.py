"""DESIGN §7.5: GLB files are glTF (m, Y-up) with baked vertices; round trip is exact."""

import json
import struct

import numpy as np
import trimesh
from build123d import Box, Pos

from app.cad.gltf import DESIGN_TO_GLTF, GLTF_TO_DESIGN, export_glb, load_glb_design_frame


def test_mapping_matrices_are_inverse():
    assert np.allclose(DESIGN_TO_GLTF @ GLTF_TO_DESIGN, np.eye(3))


def test_axes_map_as_documented():
    # design +X -> glTF +X, design +Z (up) -> glTF +Y, design +Y (left) -> glTF -Z; mm -> m
    assert np.allclose(DESIGN_TO_GLTF @ [1000, 0, 0], [1, 0, 0])
    assert np.allclose(DESIGN_TO_GLTF @ [0, 0, 1000], [0, 1, 0])
    assert np.allclose(DESIGN_TO_GLTF @ [0, 1000, 0], [0, 0, -1])


def test_probe_box_glb(tmp_path):
    path = export_glb({"probe__solid": Pos(100, 0, 50) * Box(10, 20, 30)}, tmp_path / "p.glb")

    # Raw file: standard glTF frame, identity node transform.
    scene = trimesh.load(path, force="scene")
    transform, geom = scene.graph["probe__solid"]
    assert np.allclose(transform, np.eye(4))
    assert np.allclose(scene.geometry[geom].bounds, [[0.095, 0.035, -0.01], [0.105, 0.065, 0.01]])

    # Back in the design frame.
    mesh = load_glb_design_frame(path)["probe__solid"]
    assert np.allclose(mesh.bounds, [[95, -10, 35], [105, 10, 65]], atol=1e-6)


def _glb_json(path):
    raw = path.read_bytes()
    n = struct.unpack("<I", raw[12:16])[0]
    return json.loads(raw[20 : 20 + n])


def test_glb_has_outward_normals(tmp_path):
    """Without NORMAL attributes three.js renders lit materials black."""
    path = export_glb({"probe__solid": Pos(100, 0, 50) * Box(10, 20, 30)}, tmp_path / "p.glb")
    attrs = _glb_json(path)["meshes"][0]["primitives"][0]["attributes"]
    assert "NORMAL" in attrs

    # Sharp box edges: every exported normal is axis-aligned and points away from the centre.
    scene = trimesh.load(path, force="scene")
    mesh = next(iter(scene.geometry.values()))
    normals = mesh.vertex_normals
    assert np.allclose(np.abs(normals).max(axis=1), 1.0, atol=1e-6)
    outward = np.einsum("ij,ij->i", normals, mesh.vertices - mesh.bounds.mean(axis=0))
    assert (outward > 0).all()
