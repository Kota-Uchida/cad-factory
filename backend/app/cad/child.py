"""Subprocess entry point that builds ONE part script. Never import this from the backend.

    python -m app.cad.child <workspace> <part> <out_dir>

Runs ``parts/<part>.py::build(spec)`` with the workspace on ``sys.path`` and writes into
``out_dir``:

- ``solid.brep``, ``ghost.brep``, ``keepout_<i>.brep``, ``tool_clearance_<i>.brep``,
  ``feature_<name>.brep`` — exact geometry for the gate
- ``part.glb`` (DESIGN §7.5 node names), ``solid.step``
- ``meta.json`` — bbox, volume, mass, validity, file list
- on failure only ``error.json`` with the traceback; exit code 1
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import time
import traceback
from pathlib import Path

REQUIRED_KEYS = {"solid"}
OPTIONAL_KEYS = {"ghost", "keepouts", "tool_clearances", "features", "components", "removable",
                 "mounts_on"}


def _fail(out_dir: Path, kind: str, message: str, tb: str = "") -> int:
    (out_dir / "error.json").write_text(
        json.dumps({"kind": kind, "message": message, "traceback": tb}, indent=2)
    )
    return 1


def main(workspace: Path, part: str, out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    sys.path.insert(0, str(workspace))
    try:
        from build123d import Compound, Shape, export_brep, export_step
        from lib.spec_loader import load_spec

        from app.cad.gltf import export_glb, pbr_material
        from app.cad.sandbox import harden

        # limits + audit hook before any agent-written code runs (SECURITY.md)
        harden(out_dir, float(os.environ.get("CADFACTORY_BUILD_TIMEOUT", "120")))
        spec = load_spec(workspace / "spec")
        path = workspace / "parts" / f"{part}.py"
        mod_spec = importlib.util.spec_from_file_location(f"parts.{part}", path)
        module = importlib.util.module_from_spec(mod_spec)
        mod_spec.loader.exec_module(module)
        if not hasattr(module, "build"):
            return _fail(out_dir, "contract", f"parts/{part}.py has no build(spec) function")
        result = module.build(spec)
    except Exception as e:  # noqa: BLE001 — any error in the agent's script is reported verbatim
        return _fail(out_dir, "exception", f"{type(e).__name__}: {e}", traceback.format_exc())

    if not isinstance(result, dict) or not REQUIRED_KEYS <= result.keys():
        return _fail(out_dir, "contract", "build(spec) must return a dict with at least 'solid'")
    unknown = result.keys() - REQUIRED_KEYS - OPTIONAL_KEYS
    if unknown:
        return _fail(out_dir, "contract", f"unknown keys in build() result: {sorted(unknown)}")

    def shape(obj, what: str) -> Shape:
        if isinstance(obj, (list, tuple)):
            obj = Compound(list(obj))
        if not isinstance(obj, Shape):
            raise TypeError(f"{what} is {type(obj).__name__}, expected a build123d shape")
        return obj

    try:
        solid = shape(result["solid"], "solid")
        # bought components (boards, batteries, motors) are part of the physical solid for the
        # gate and the viewer; the manufacturing checks skip them (DESIGN §6.1)
        components = [shape(c, f"components[{i}]")
                      for i, c in enumerate(result.get("components") or [])]
        if components:
            solid = solid.fuse(*components)
        named: dict[str, Shape] = {"solid": solid}
        if result.get("ghost") is not None:
            named["ghost"] = shape(result["ghost"], "ghost")
        for i, k in enumerate(result.get("keepouts") or []):
            named[f"keepout_{i}"] = shape(k, f"keepouts[{i}]")
        for i, c in enumerate(result.get("tool_clearances") or []):
            named[f"tool_clearance_{i}"] = shape(c, f"tool_clearances[{i}]")
        for i, c in enumerate(components):
            named[f"component_{i}"] = c
        for name, f in (result.get("features") or {}).items():
            named[f"feature_{name}"] = shape(f, f"features[{name!r}]")
    except TypeError as e:
        return _fail(out_dir, "contract", str(e))

    mounts_on = result.get("mounts_on") or []
    if isinstance(mounts_on, str):
        mounts_on = [mounts_on]
    if not isinstance(mounts_on, (list, tuple)) or not all(isinstance(m, str) for m in mounts_on):
        return _fail(out_dir, "contract", "mounts_on must be a list of part ids")
    if not solid.solids():
        return _fail(out_dir, "invalid", "solid contains no solids (empty result)")
    if not solid.is_valid:
        return _fail(out_dir, "invalid", "solid is not a valid B-rep (OCCT check failed)")

    for name, s in named.items():
        export_brep(s, str(out_dir / f"{name}.brep"))
    export_step(solid, str(out_dir / "solid.step"))
    project = spec.get("project", {})
    material_name = (spec.get("parts", {}).get(part, {}).get("material")
                     or project.get("default_material"))
    material = (project.get("materials") or {}).get(material_name) or {}
    materials = {f"{part}__solid": pbr_material(material_name, material)} if material else {}
    from app.cad.gltf import shape_to_mesh

    meshes = {f"{part}__{name}": shape_to_mesh(s) for name, s in named.items()}  # once
    export_glb(meshes, out_dir / "part.glb", materials=materials)
    # single-node files for agent.update.assets (contract: one node per agent asset GLB)
    export_glb({f"{part}__solid": meshes[f"{part}__solid"]}, out_dir / "solid.glb",
               materials=materials)
    if f"{part}__ghost" in meshes:
        export_glb({f"{part}__ghost": meshes[f"{part}__ghost"]}, out_dir / "ghost.glb")

    density = float(material.get("density_g_cm3") or project.get("density_g_cm3", 1.0))
    bb = solid.bounding_box()
    volume = solid.volume
    meta = {
        "part": part,
        "bbox": {"min": [bb.min.X, bb.min.Y, bb.min.Z], "max": [bb.max.X, bb.max.Y, bb.max.Z]},
        "volume_mm3": volume,
        "mass_g": volume * density / 1000.0,
        "material": material_name if material else None,
        "n_solids": len(solid.solids()),
        "removable": bool(result.get("removable", False)),
        # parts this one is fastened onto: it is fitted after them (assembly order)
        "mounts_on": sorted({m for m in mounts_on if m != part}),
        "files": sorted(f"{n}.brep" for n in named),
        "build_s": round(time.perf_counter() - t0, 3),
    }
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]).resolve(), sys.argv[2], Path(sys.argv[3]).resolve()))
