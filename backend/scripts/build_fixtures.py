"""Build contract/fixtures: the demo storyline as events + the GLBs they reference.

Run from backend/:  uv run python scripts/build_fixtures.py

Storyline (DESIGN §11, condensed): the robot base is loaded; three agents (lidar, cover,
battery) start; ghosts appear; solids grow; the LiDAR mount's cable flange clashes with the
side cover; the gate blocks; the lidar agent shortens the flange; the gate passes; all parts
merge; a checkpoint is created.

Everything geometric is real: the part scripts are ``workspace_template/`` plus the example
parts in ``app/agents/examples/`` (stage by stage), built by the real runner and checked by
the real gate. Only timing, plan texts and commit hashes are scripted.
Events are built from the contract models, so every line is valid by construction.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from build123d import Compound, export_step

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.agents.examples import render
from app.cad.gltf import export_glb, pbr_material
from app.cad.runner import PartBuild, build_part, load_geometry
from app.cad.verifier import GateResult, neighbour_pairs, verify
from app.config import FIXTURES_DIR, REPO_DIR
from app.models.common import BBox
from app.models.events import (
    AgentAssets,
    AgentInfo,
    AgentStatus,
    AgentUpdate,
    AssemblyUpdated,
    CheckpointCreated,
    Event,
    Focus,
    GateReport,
    GateScope,
    LogEvent,
    PartInfo,
    PlanItem,
    PlanItemState,
    RunFinished,
    RunMode,
    RunOutcome,
    RunStarted,
)
from app.spec.store import SpecStore

ASSETS = FIXTURES_DIR / "assets"
DEMO = ASSETS / "demo"
URL = "/assets/demo"
RUN_ID = "r_demo"
T0 = datetime(2026, 12, 5, 9, 0, 0, tzinfo=UTC)
TEMPLATE_PARTS = ["chassis_base", "wheel_hubs", "wheels"]
AGENT_PARTS = {"lidar_mount": "pla_black", "side_cover": "pla_white", "battery_box": "pla_grey"}


# ----------------------------------------------------------------------------- workspace


class Workspace:
    """A throwaway design workspace: template + agent part notes; stages swap part scripts."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.ws = root / "ws"
        self.out = root / "build"
        shutil.copytree(REPO_DIR / "workspace_template", self.ws,
                        ignore=shutil.ignore_patterns("build", "__pycache__"))
        self.store = SpecStore(self.ws / "spec")
        for part, material in AGENT_PARTS.items():
            self.store.create("part", part, {"owner": part.split("_")[0], "material": material,
                                             "depends_on": ["chassis_base"]}, "")
        self.store.write("if_top_deck_front", {"dependents": ["lidar_mount"]})
        self.store.write("if_top_deck_rear", {"dependents": ["battery_box"]})
        self.builds: dict[str, PartBuild] = {}
        for part in TEMPLATE_PARTS:
            self.builds[part] = self._build(part)

    def _build(self, part: str) -> PartBuild:
        b = build_part(self.ws, part, self.out)
        if not b.ok:
            raise RuntimeError(f"{part} failed: {b.error}")
        return b

    def stage(self, part: str, **knobs) -> PartBuild:
        (self.ws / "parts" / f"{part}.py").write_text(render(part, **knobs))
        self.builds[part] = self._build(part)
        return self.builds[part]

    def spec(self) -> dict:
        return self.store.build_spec()

    def material(self, part: str):
        project = self.spec()["project"]
        name = self.spec()["parts"].get(part, {}).get("material") or project["default_material"]
        return pbr_material(name, project["materials"][name])

    def gate(self, parts: list[str], scope: GateScope, gate_dir: Path) -> GateResult:
        builds = {p: self.builds[p] for p in parts}
        return verify(builds, self.spec(), gate_dir, scope=scope,
                      asset_url=lambda p: f"{URL}/{p.name}")


# ----------------------------------------------------------------------------- helpers


def bbox_model(meta_bbox: dict) -> BBox:
    return BBox(min=[round(v, 3) for v in meta_bbox["min"]],
                max=[round(v, 3) for v in meta_bbox["max"]])


def export_node(w: Workspace, rel: str, part: str, kind: str) -> str:
    """Write one node (solid or ghost) of a part's current build to its own GLB."""
    g = load_geometry(w.builds[part])
    shape = g.solid if kind == "solid" else g.ghost
    materials = {f"{part}__solid": w.material(part)} if kind == "solid" else None
    export_glb({f"{part}__{kind}": shape}, DEMO / rel, materials=materials)
    return f"{URL}/{rel}"


def part_info(w: Workspace, part: str, owner: str) -> PartInfo:
    b = w.builds[part]
    export_node(w, f"parts/{part}.glb", part, "solid")
    return PartInfo(part=part, owner=owner, glb_url=f"{URL}/parts/{part}.glb",
                    bbox=bbox_model(b.meta["bbox"]), volume_mm3=round(b.meta["volume_mm3"], 1),
                    mass_g=round(b.meta["mass_g"], 1))


def assembly_glb(w: Workspace, rel: str, parts: list[str]) -> str:
    nodes = {f"{p}__solid": load_geometry(w.builds[p]).solid for p in parts}
    export_glb(nodes, DEMO / rel, materials={f"{p}__solid": w.material(p) for p in parts})
    return f"{URL}/{rel}"


def render_thumbnail(w: Workspace, parts: list[str]) -> str | None:
    """Checkpoint thumbnail via agentcad (headless). Skipped if rendering fails."""
    tmp = w.root / "render"
    tmp.mkdir(exist_ok=True)
    step = tmp / "final.step"
    export_step(Compound([load_geometry(w.builds[p]).solid for p in parts]), str(step))
    proc = subprocess.run(
        ["agentcad", "render", str(step), "--view", "iso", "--size", "480x320", "--msaa", "8",
         "--name", "cp_1", "--no-daemon"],
        capture_output=True, text=True, timeout=180, cwd=tmp, check=False,
    )
    pngs = list(tmp.rglob("cp_1*.png"))
    if proc.returncode == 0 and pngs:
        shutil.copy(pngs[0], DEMO / "cp_1.png")
        return f"{URL}/cp_1.png"
    print("thumbnail skipped:", (proc.stdout + proc.stderr)[-300:])
    return None


class Story:
    def __init__(self) -> None:
        self.events: list[Event] = []
        self.t = 0.0

    def at(self, dt: float, event_cls, **fields) -> None:
        self.t += dt
        run_id = fields.pop("run_id", RUN_ID)
        self.events.append(
            event_cls(seq=len(self.events) + 1, ts=T0 + timedelta(seconds=self.t),
                      run_id=run_id, **fields)
        )


def plan(*items: tuple[str, str]) -> list[PlanItem]:
    return [PlanItem(text=t, state=PlanItemState(s)) for t, s in items]


# ----------------------------------------------------------------------------- storyline


def main() -> int:
    if DEMO.exists():
        shutil.rmtree(DEMO)
    DEMO.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="fixtures_") as tmp:
        return storyline(Workspace(Path(tmp)), Path(tmp) / "gate")


def storyline(w: Workspace, gate_dir: Path) -> int:
    agents = {
        "lidar": AgentInfo(agent_id="lidar", part="lidar_mount", color="#3B82F6",
                           task="LiDAR mount on the front deck M3 holes"),
        "cover": AgentInfo(agent_id="cover", part="side_cover", color="#10B981",
                           task="Vented side cover on the left"),
        "battery": AgentInfo(agent_id="battery", part="battery_box", color="#F59E0B",
                             task="Battery box at the rear"),
    }
    s = Story()

    def update(dt, agent, status, step, plan_items, focus=None, ghost=None, current=None,
               attempt=1, commit=None):
        a = agents[agent]
        s.at(dt, AgentUpdate, agent_id=a.agent_id, part=a.part, color=a.color,
             status=AgentStatus(status), step=step, plan=plan_items, focus=focus,
             assets=AgentAssets(ghost=ghost, current=current), attempt=attempt, commit=commit)

    def focus(part, label, feature=None):
        return Focus(bbox=bbox_model(w.builds[part].meta["bbox"]), feature=feature, label=label)

    def gate_event(dt, report_id, scope, parts):
        r = w.gate(parts, scope, gate_dir)
        for c in r.conflicts:  # publish the clash meshes next to the other fixture assets
            if c.clash_mesh_url:
                shutil.copy(gate_dir / Path(c.clash_mesh_url).name, DEMO)
        s.at(dt, GateReport, report_id=report_id, scope=scope, passed=r.passed,
             engine=r.engine, parts=sorted(parts), conflicts=r.conflicts,
             duration_ms=r.duration_ms)
        return r

    # 1. Base robot
    s.at(0, AssemblyUpdated, run_id=None, commit="c0ffee0",
         assembly_url=assembly_glb(w, "assembly_initial.glb", TEMPLATE_PARTS),
         parts=[part_info(w, p, "template") for p in TEMPLATE_PARTS])

    s.at(2, RunStarted, prompt=("Add a LiDAR mount on the front deck holes, a vented side "
                                "cover on the left, and a battery box at the rear."),
         mode=RunMode.mock, agents=list(agents.values()))
    s.at(0.3, LogEvent, message="Orchestrator: split into 3 tasks; spawning 3 workers.")

    # 2. Planning
    lp = [("Ghost: envelope over front deck holes", "active"),
          ("Base plate on M3 holes", "pending"), ("Standoffs, sensor plate, LiDAR", "pending")]
    cp = [("Ghost: left side panel", "active"), ("Panel with vent slots", "pending")]
    bp = [("Ghost: rear battery envelope", "active"), ("Walls", "pending"), ("Lid", "pending")]
    update(0.5, "lidar", "planning", "Reading spec: if_top_deck_front", plan(*lp))
    update(0.2, "cover", "planning", "Reading spec: project.md, chassis outline", plan(*cp))
    update(0.2, "battery", "planning", "Reading spec: if_top_deck_rear", plan(*bp))

    # 3. Ghosts (stage-1 builds carry the ghosts)
    w.stage("lidar_mount", STAGE=1, FLANGE_Y_MAX=88.0)
    w.stage("side_cover", STAGE=2)
    w.stage("battery_box", STAGE=1)
    gl = export_node(w, "lidar_mount/ghost.glb", "lidar_mount", "ghost")
    gc = export_node(w, "side_cover/ghost.glb", "side_cover", "ghost")
    gb = export_node(w, "battery_box/ghost.glb", "battery_box", "ghost")
    update(1.0, "lidar", "ghosting", "Ghost: 60 x 70 x 72 mm envelope", plan(*lp),
           Focus(bbox=BBox(min=[30, -35, 40], max=[90, 35, 112]), label="[lidar] ghost"),
           ghost=gl)
    update(0.4, "cover", "ghosting", "Ghost: 200 x 60 mm panel at y = 85", plan(*cp),
           Focus(bbox=BBox(min=[-100, 85, 40], max=[100, 88, 100]), label="[cover] ghost"),
           ghost=gc)
    update(0.4, "battery", "ghosting", "Ghost: 80 x 80 x 50 mm box", plan(*bp),
           Focus(bbox=BBox(min=[-130, -40, 40], max=[-50, 40, 90]), label="[battery] ghost"),
           ghost=gb)
    geoms = {p: load_geometry(w.builds[p]) for p in AGENT_PARTS}
    near = neighbour_pairs(geoms, margin_mm=60)
    s.at(0.6, GateReport, report_id="g1", scope=GateScope.ghost, passed=True, engine="occt",
         parts=sorted(AGENT_PARTS), conflicts=[], duration_ms=38.0)
    s.at(0.1, LogEvent, message="Ghost pass: " + ("; ".join(
        f"{a} and {b} are neighbours ({d:.0f} mm apart)" for a, b, d in near)
        or "no neighbours") + ". Sharing geometry summaries with neighbours only.")

    # 4. Modelling
    lp = [("Ghost: envelope over front deck holes", "done"),
          ("Base plate on M3 holes", "active"), ("Standoffs, sensor plate, LiDAR", "pending")]
    cp = [("Ghost: left side panel", "done"), ("Panel with vent slots", "active")]
    bp = [("Ghost: rear battery envelope", "done"), ("Walls", "active"), ("Lid", "pending")]
    l1 = export_node(w, "lidar_mount/solid_v1.glb", "lidar_mount", "solid")
    update(1.0, "lidar", "modelling", "Base plate + cable-clip flange on the M3 holes",
           plan(*lp), focus("lidar_mount", "[lidar] base plate", "base_plate"),
           ghost=gl, current=l1)
    c1 = export_node(w, "side_cover/solid_v1.glb", "side_cover", "solid")
    update(0.5, "cover", "building", "Panel with 6 vent slots 4 x 25 mm", plan(*cp),
           focus("side_cover", "[cover] vent slots", "vent_slots"), ghost=gc, current=c1)
    b1 = export_node(w, "battery_box/solid_v1.glb", "battery_box", "solid")
    update(0.5, "battery", "modelling", "Walls 2.5 mm, side vents, cable gland", plan(*bp),
           focus("battery_box", "[battery] walls", "walls"), ghost=gb, current=b1)

    lp = [("Ghost: envelope over front deck holes", "done"),
          ("Base plate on M3 holes", "done"), ("Standoffs, sensor plate, LiDAR", "active")]
    w.stage("lidar_mount", STAGE=3, FLANGE_Y_MAX=88.0)
    l2 = export_node(w, "lidar_mount/solid_v2.glb", "lidar_mount", "solid")
    update(1.2, "lidar", "building", "Standoffs, sensor plate with driver access, LiDAR",
           plan(*lp), focus("lidar_mount", "[lidar] standoffs", "pillars"),
           ghost=gl, current=l2)

    # 5. Clash (real gate on the integrated assembly)
    all_parts = TEMPLATE_PARTS + list(AGENT_PARTS)
    g2 = gate_event(0.8, "g2", GateScope.integration, all_parts)
    if g2.passed or [c.type.value for c in g2.conflicts] != ["solid_clash"]:
        raise RuntimeError(f"storyline expects exactly one clash, got {g2.conflicts}")
    clash = g2.conflicts[0]
    s.at(0.1, LogEvent, level="warning",
         message=(f"Gate: solid_clash {clash.part_a} x {clash.part_b} "
                  f"({clash.volume_mm3:.0f} mm³); yielder = {clash.suggested_yielder} "
                  "(smaller overlap fraction of its own volume). Repair round 1/3."))
    update(0.3, "cover", "verifying", "Holding merge: neighbour lidar_mount is repairing",
           plan(("Ghost: left side panel", "done"), ("Panel with vent slots", "done")),
           ghost=gc, current=c1)

    lp = [("Ghost: envelope over front deck holes", "done"),
          ("Base plate on M3 holes", "done"), ("Standoffs, sensor plate, LiDAR", "done"),
          ("Resolve clash with side_cover", "active")]
    update(0.5, "lidar", "repairing", "Shortening cable-clip flange by 8 mm to clear side_cover",
           plan(*lp), Focus(bbox=clash.bbox, feature="cable_clip_flange",
                            label="[lidar] shortening flange"),
           ghost=gl, current=l2, attempt=2)
    bp = [("Ghost: rear battery envelope", "done"), ("Walls", "done"), ("Lid", "active")]
    w.stage("battery_box", STAGE=2)
    b2 = export_node(w, "battery_box/solid_v2.glb", "battery_box", "solid")
    update(0.6, "battery", "building", "Lid with service holes over the screws", plan(*bp),
           focus("battery_box", "[battery] lid", "lid"), ghost=gb, current=b2)
    w.stage("lidar_mount", STAGE=3, FLANGE_Y_MAX=80.0)
    l3 = export_node(w, "lidar_mount/solid_v3.glb", "lidar_mount", "solid")
    update(1.2, "lidar", "verifying", "Rebuilt: flange now ends at y = 80 (5 mm clearance)",
           plan(*lp), focus("lidar_mount", "[lidar] verifying", "cable_clip_flange"),
           ghost=gl, current=l3, attempt=2)
    g3 = gate_event(0.7, "g3", GateScope.final, all_parts)
    if not g3.passed:
        raise RuntimeError(f"storyline expects the final gate to pass, got {g3.conflicts}")

    # 6. Merge
    lp[-1] = ("Resolve clash with side_cover", "done")
    update(0.4, "lidar", "merged", "Merged", plan(*lp), ghost=gl, current=l3, attempt=2,
           commit="a1b2c3d")
    update(0.2, "cover", "merged", "Merged",
           plan(("Ghost: left side panel", "done"), ("Panel with vent slots", "done")),
           ghost=gc, current=c1, commit="b2c3d4e")
    bp[-1] = ("Lid", "done")
    update(0.2, "battery", "merged", "Merged", plan(*bp), ghost=gb, current=b2,
           commit="c3d4e5f")

    owners = {"chassis_base": "template", "wheel_hubs": "template", "wheels": "template",
              "lidar_mount": "lidar", "side_cover": "cover", "battery_box": "battery"}
    s.at(0.4, AssemblyUpdated, commit="d4e5f60",
         assembly_url=assembly_glb(w, "assembly_final.glb", all_parts),
         parts=[part_info(w, p, owners[p]) for p in all_parts])
    s.at(0.3, CheckpointCreated, checkpoint_id="cp/1", commit="d4e5f60",
         summary="LiDAR mount, vented side cover, battery box",
         thumbnail_url=render_thumbnail(w, all_parts))
    s.at(0.2, RunFinished, outcome=RunOutcome.succeeded,
         summary="3 parts merged; 1 clash auto-resolved in 1 round.")

    out = FIXTURES_DIR / "demo_run.jsonl"
    out.write_text("".join(e.model_dump_json() + "\n" for e in s.events))
    print(f"wrote {out.relative_to(REPO_DIR)}: {len(s.events)} events, {s.t:.1f}s; "
          f"clash {clash.volume_mm3:.1f} mm³ at {clash.centroid}; "
          f"neighbours {near}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
