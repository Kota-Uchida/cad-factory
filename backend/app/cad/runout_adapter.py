"""Optional runout broad/narrow phase (DESIGN §12.2). Only used when RUNOUT_ENABLED=true.

``colliding_pairs`` exports one STL per part (runout treats one file as one part), runs
``runout check --json`` and returns the pairs that penetrate deeper than the tessellation
tolerance. The gate then computes exact volumes with OCCT for those pairs only.
Returns ``None`` if runout is unavailable or fails, so the caller falls back to OCCT.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from build123d import Shape

from .gltf import shape_to_mesh

log = logging.getLogger(__name__)

TESSELLATION_TOL_MM = 0.05
CONTACT_TOL_MM = 0.1  # penetration below this is contact on a mating plane, not a clash
TIMEOUT_S = 300.0  # the first run JIT-compiles Warp kernels (~60-80 s)
WSL_CUDA_LIB = "/usr/lib/wsl/lib"


def runout_env() -> dict[str, str]:
    env = dict(os.environ)
    if Path(WSL_CUDA_LIB).is_dir():  # a sourced ROS env hides libcuda (DESIGN §12.2)
        env["LD_LIBRARY_PATH"] = f"{WSL_CUDA_LIB}:{env.get('LD_LIBRARY_PATH', '')}"
    return env


def available() -> bool:
    return shutil.which("runout") is not None


def colliding_pairs(solids: dict[str, Shape]) -> set[tuple[str, str]] | None:
    if not available() or len(solids) < 2:
        return None
    with tempfile.TemporaryDirectory(prefix="runout_") as tmp:
        files = []
        for part, solid in solids.items():
            path = Path(tmp) / f"{part}.stl"
            shape_to_mesh(solid, TESSELLATION_TOL_MM).export(path)
            files.append(str(path))
        try:
            proc = subprocess.run(
                ["runout", "check", *files, "--json", "--only-failures", "-q"],
                capture_output=True, text=True, timeout=TIMEOUT_S, env=runout_env(),
                check=False,
            )
            report = json.loads(proc.stdout)
        except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError) as e:
            log.warning("runout failed, falling back to OCCT: %s", e)
            return None
    if proc.returncode not in (0, 1):  # 2 = usage/runtime error
        log.warning("runout exit %s, falling back to OCCT", proc.returncode)
        return None
    flagged = set()
    for pair in report.get("pairs", []):
        if pair.get("max_penetration_mm", 0.0) > CONTACT_TOL_MM:
            flagged.add(tuple(sorted((pair["part_a"], pair["part_b"]))))
    return flagged


def warm_up() -> bool:
    """Compile Warp kernels once at startup (two tiny overlapping boxes)."""
    from build123d import Box, Pos

    return colliding_pairs({"warm_a": Box(10, 10, 10), "warm_b": Pos(5, 0, 0) * Box(10, 10, 10)}) \
        is not None
