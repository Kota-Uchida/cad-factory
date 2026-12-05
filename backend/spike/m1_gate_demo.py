"""M1 visual check: run the real runner + gate on a few scenarios and save them for a viewer.

    uv run python spike/m1_gate_demo.py
    uv run python -m http.server 8765 --bind 127.0.0.1 --directory spike
    # open http://localhost:8765/m1_viewer.html

Each scenario is a fresh copy of workspace_template/ plus a few small part scripts. Output
(gitignored) goes to spike/out/m1/<scenario>/: one GLB per part (solid, ghost, keep-outs,
tool clearances), the spec keep-outs, the gate's clash meshes, and report.json.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path

from build123d import Box, Pos

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.agents.examples import render
from app.cad.gltf import export_glb
from app.cad.runner import build_all
from app.cad.verifier import verify
from app.config import REPO_DIR
from app.spec.store import SpecStore

OUT = Path(__file__).resolve().parent / "out" / "m1"

ROOF = """
from build123d import Axis
from lib.shapes import rounded_box, soft_fillet

def build(spec):
    # a sun shield over the sensor plate, low enough to block the M3 driver access
    p = rounded_box((60, 0, 89.5), (70, 84, 3), 10, 0)
    p = soft_fillet(p, p.edges().group_by(Axis.Z)[-1], 1.2)
    for x in (32, 88):
        for y in (-34, 34):
            p += rounded_box((x, y, 82.5), (6, 6, 11), 2, 0)  # legs onto the sensor plate
    return {"solid": p}
"""

MUDGUARD = """
from build123d import Axis
from lib.shapes import rounded_box, soft_fillet

def build(spec):
    # a fender over the rear-left tyre, mounted too low: it enters the wheel envelope
    p = rounded_box((-95, 121, 87), (70, 30, 3), 8, 0)
    p = soft_fillet(p, p.edges().group_by(Axis.Z)[-1], 1.2)
    return {"solid": p}
"""

NOTE = """---
id: {id}
kind: part
rev: 1
owner: {owner}
material: {material}
depends_on: [chassis_base]
---
{text}
"""

MATERIALS = {"lidar_mount": "pla_black", "side_cover": "pla_white",
             "battery_box": "pla_grey", "roof": "pla_grey", "mudguard": "pla_white"}

SCENARIOS = [
    {
        "id": "1_pass",
        "title": "All good",
        "description": "LiDAR mount on the front deck holes, vented side cover, battery box on "
                       "the rear holes. Parts touch the deck (contact is not a clash), screws "
                       "keep their driver access. The gate passes.",
        "parts": {"lidar_mount": render("lidar_mount"), "side_cover": render("side_cover"),
                  "battery_box": render("battery_box")},
    },
    {
        "id": "2_clash",
        "title": "Solid clash",
        "description": "The LiDAR mount's cable-clip flange reaches y = 88 and overlaps the "
                       "side cover (y 85..88). Red = exact OCCT intersection. The gate picks "
                       "the part that loses the smaller fraction of its own volume as yielder.",
        "parts": {"lidar_mount": render("lidar_mount", FLANGE_Y_MAX=88.0),
                  "side_cover": render("side_cover"), "battery_box": render("battery_box")},
    },
    {
        "id": "3_tool_access",
        "title": "Screwdriver blocked",
        "description": "A sun shield on top of the LiDAR mount sits inside the M3 "
                       "driver-access cylinders (Ø8 × 60 mm, translucent cyan). The screws "
                       "could not be tightened after assembly.",
        "parts": {"lidar_mount": render("lidar_mount", STAGE=2), "roof": ROOF},
    },
    {
        "id": "4_keepout",
        "title": "Keep-out violation",
        "description": "A mudguard over the rear-left tyre is mounted too low and enters "
                       "the wheel envelope declared in spec/keepouts/ko_wheels.md "
                       "(translucent orange boxes around the wheels).",
        "parts": {"mudguard": MUDGUARD},
    },
    {
        "id": "5_contract",
        "title": "Spec change: holes moved",
        "description": "The front interface holes move from x = 60 to x = 70 (spec rev 3). "
                       "The chassis follows the spec; the LiDAR mount is still drilled at "
                       "x = 60 and now covers the new holes → contract_mismatch. This is the "
                       "demo's mid-run spec change.",
        "parts": {"lidar_mount": render("lidar_mount", HOLE_X=60.0)},
        "spec_change": {"geometry.holes[0].x": 70, "geometry.holes[1].x": 70},
    },
]


def spec_keepout_glb(store: SpecStore, path: Path) -> str | None:
    nodes = {}
    for ko_id, note in sorted(store.build_spec()["keepouts"].items()):
        owner = note.get("owner", "spec")
        for i, b in enumerate(note.get("geometry", {}).get("boxes", [])):
            lo, hi = b["min"], b["max"]
            box = Pos(*[(lo[k] + hi[k]) / 2 for k in range(3)]) * Box(
                *[hi[k] - lo[k] for k in range(3)])
            nodes[f"{owner}__keepout_{ko_id}_{i}"] = box
    return export_glb(nodes, path).name if nodes else None


def render_thumbnail(builds, root: Path) -> str | None:
    """Headless agentcad render of the scenario's assembly (all solids)."""
    from build123d import Compound, export_step, import_step

    solids = [import_step(str(b.out_dir / "solid.step")) for b in builds.values() if b.ok]
    step = root / "assembly.step"
    export_step(Compound(solids), str(step))
    proc = subprocess.run(
        ["agentcad", "render", str(step), "--view", "iso", "--size", "960x640", "--msaa", "8",
         "--name", "thumb", "--no-daemon"],
        capture_output=True, text=True, timeout=180, cwd=root, check=False)
    pngs = sorted(root.rglob("thumb*.png"))
    if proc.returncode != 0 or not pngs:
        return None
    pngs[0].replace(root / "thumb.png")
    return "thumb.png"


def run(sc: dict) -> dict:
    root = OUT / sc["id"]
    ws = root / "workspace"
    shutil.copytree(REPO_DIR / "workspace_template", ws,
                    ignore=shutil.ignore_patterns("build", "__pycache__"))
    store = SpecStore(ws / "spec")
    for part, code in sc["parts"].items():
        (ws / "parts" / f"{part}.py").write_text(textwrap.dedent(code))
        (ws / "spec" / "parts" / f"{part}.md").write_text(NOTE.format(
            id=part, owner=part.split("_")[0], text=sc["title"],
            material=MATERIALS.get(part, "pla_white")))
    if "lidar_mount" in sc["parts"]:
        store.write("if_top_deck_front", {"dependents": ["lidar_mount"]})
    if "battery_box" in sc["parts"]:
        store.write("if_top_deck_rear", {"dependents": ["battery_box"]})
    if sc.get("spec_change"):
        store.write("if_top_deck_front", sc["spec_change"])

    t0 = time.perf_counter()
    builds = build_all(ws, OUT / "_build")  # shared cache: template parts build once
    t_build = time.perf_counter() - t0
    result = verify(builds, store.build_spec(), root, asset_url=lambda p: p.name,
                    neighbour_margin_mm=20)

    (root / "parts").mkdir()
    parts = []
    for name, b in sorted(builds.items()):
        if b.ok:
            shutil.copy(b.glb, root / "parts" / f"{name}.glb")
        parts.append({"part": name, "ok": b.ok, "glb": f"parts/{name}.glb" if b.ok else None,
                      "volume_mm3": round(b.meta.get("volume_mm3", 0), 1),
                      "cached": b.cached})
    report = {
        "id": sc["id"], "title": sc["title"], "description": sc["description"],
        "passed": result.passed, "engine": result.engine,
        "build_s": round(t_build, 2), "gate_ms": result.duration_ms,
        "parts": parts, "keepouts_glb": spec_keepout_glb(store, root / "spec_keepouts.glb"),
        "neighbours": result.neighbours,
        "conflicts": [c.model_dump(mode="json") for c in result.conflicts],
    }
    report["thumbnail"] = render_thumbnail(builds, root)
    (root / "report.json").write_text(json.dumps(report, indent=2))
    shutil.rmtree(ws)
    return report


def main() -> int:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    index = []
    for sc in SCENARIOS:
        r = run(sc)
        index.append({"id": r["id"], "title": r["title"], "passed": r["passed"]})
        kinds = ", ".join(f"{c['type']}({c['part_a']}→{c['part_b']})" for c in r["conflicts"])
        print(f"{r['id']:<14} {'PASS' if r['passed'] else 'FAIL'}  build {r['build_s']:>5}s "
              f"gate {r['gate_ms']:>7}ms  {kinds or 'no conflicts'}")
    (OUT / "index.json").write_text(json.dumps(index, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
