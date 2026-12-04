"""DESIGN §7.5: GLB files are glTF (m, Y-up) with baked vertices; round trip is exact."""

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
