"""Installation check: proves the CAD toolchain works end to end on this machine.

1. Build two overlapping boxes plus the §7.5 probe box with build123d.
2. Export a GLB (our exporter, DESIGN §7.5) and a STEP file.
3. Compute the boolean intersection volume with OCCT.
4. Render a PNG headlessly with agentcad.
5. Re-load the GLB and check the round trip back to the design frame.

Run from backend/:  uv run python scripts/check_install.py
Outputs go to a temporary folder (printed). Exit code 0 = all checks passed.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from build123d import Box, Compound, Pos, export_step

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.cad.gltf import export_glb, load_glb_design_frame

OUT = Path(tempfile.mkdtemp(prefix="cadfactory-check-"))


def check(name: str, ok: bool, detail: str = "") -> bool:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}{': ' + detail if detail else ''}")
    return ok


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    results: list[bool] = []

    # 1. Geometry (design frame: mm, Z-up). a and b overlap by 5 mm in X.
    a = Box(20, 20, 20)
    b = Pos(15, 0, 0) * Box(20, 20, 20)
    probe = Pos(100, 0, 50) * Box(10, 20, 30)  # DESIGN §7.5 check box

    # 2. Export GLB + STEP
    t = time.perf_counter()
    glb = export_glb({"box_a__solid": a, "box_b__solid": b, "probe__solid": probe}, OUT / "check.glb")
    step = OUT / "check.step"
    export_step(Compound([a, b, probe]), str(step))
    export_step(Compound([a, b]), str(OUT / "boxes.step"))
    results.append(check("export GLB + STEP", glb.exists() and step.exists(),
                         f"{time.perf_counter() - t:.2f}s"))

    # 3. Boolean intersection (OCCT)
    inter = a & b
    vol = inter.volume
    centroid = inter.center()
    results.append(check("intersection volume", abs(vol - 2000.0) / 2000.0 < 0.01,
                         f"{vol:.3f} mm^3 (expected 2000)"))
    results.append(check("intersection centroid",
                         np.allclose([centroid.X, centroid.Y, centroid.Z], [7.5, 0, 0], atol=1e-6),
                         f"({centroid.X:.3f}, {centroid.Y:.3f}, {centroid.Z:.3f})"))
    export_glb({"clash__box_a__box_b": inter}, OUT / "clash_box_a__box_b.glb")

    # 4. Headless PNG via agentcad
    t = time.perf_counter()
    proc = subprocess.run(
        ["agentcad", "render", str(step), "--view", "45:30", "--size", "800x600",
         "--name", "check", "--no-daemon"],
        capture_output=True, text=True, timeout=180, cwd=OUT, check=False,
    )
    pngs = sorted(OUT.rglob("*.png"))
    detail = f"{time.perf_counter() - t:.1f}s, " + (
        ", ".join(str(p.relative_to(OUT)) for p in pngs) or proc.stdout[-300:] + proc.stderr[-300:]
    )
    results.append(check("agentcad headless PNG", proc.returncode == 0 and bool(pngs), detail))

    # 5. GLB round trip back to the design frame
    meshes = load_glb_design_frame(glb)
    bounds = meshes["probe__solid"].bounds
    expected = np.array([[95, -10, 35], [105, 10, 65]], dtype=float)
    results.append(check("GLB round trip (probe bbox)", np.allclose(bounds, expected, atol=1e-3),
                         json.dumps(np.round(bounds, 3).tolist())))

    print(f"outputs: {OUT}")
    print("ALL PASS" if all(results) else "SOME CHECKS FAILED")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
