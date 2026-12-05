"""Build contract/fixtures: the demo storyline as events + the GLBs they reference.

Run from backend/:  uv run python scripts/build_fixtures.py

Storyline (DESIGN §11, condensed): the chassis is loaded; three agents (lidar, cover,
battery) start; ghosts appear; solids grow; the LiDAR mount's cable flange clashes with the
side cover; the gate blocks; the lidar agent shortens the flange; the gate passes; all parts
merge; a checkpoint is created.

Events are built from the contract models, so every line is valid by construction.
Geometry is in the design frame (mm, Z-up); GLBs follow DESIGN §7.5.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from build123d import Box, Compound, Cylinder, Part, Pos, export_step

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.cad.gltf import export_glb
from app.config import FIXTURES_DIR
from app.models.common import BBox
from app.models.events import (
    AgentAssets,
    AgentInfo,
    AgentStatus,
    AgentUpdate,
    AssemblyUpdated,
    CheckpointCreated,
    Conflict,
    ConflictType,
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
    Severity,
)

ASSETS = FIXTURES_DIR / "assets"
DEMO = ASSETS / "demo"
URL = "/assets/demo"
RUN_ID = "r_demo"
T0 = datetime(2026, 12, 5, 9, 0, 0, tzinfo=UTC)
DENSITY_G_PER_MM3 = 1.24e-3  # PLA

# ----------------------------------------------------------------------------- geometry


def box(x0, x1, y0, y1, z0, z1) -> Part:
    """Axis-aligned box from min/max corners (mm)."""
    return Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * Box(x1 - x0, y1 - y0, z1 - z0)


def hole(x, y, z0, z1, d=3.2) -> Part:
    return Pos(x, y, (z0 + z1) / 2) * Cylinder(d / 2, z1 - z0)


FRONT_HOLES = [(60, 25), (60, -25)]  # M3, top deck front (if_top_deck_front)
REAR_HOLES = [(-90, 30), (-90, -30)]


def chassis_base() -> Part:
    deck = box(-150, 150, -100, 100, 35, 40)
    for x in (-100, 100):
        for y in (-95, 95):
            deck += box(x - 20, x + 20, y - 5, y + 5, 5, 35)  # wheel mounts
    for x, y in FRONT_HOLES + REAR_HOLES:
        deck -= hole(x, y, 35, 40)
    return deck


def lidar_ghost() -> Part:
    return box(30, 90, -35, 35, 40, 75)


def lidar_solid(flange_y_max: float, stage: int) -> Part:
    p = box(30, 90, -35, 35, 40, 45)  # base plate on the front deck holes
    p += box(45, 75, 35, flange_y_max, 40, 45)  # cable-clip flange towards +Y (left)
    for x, y in FRONT_HOLES:
        p -= hole(x, y, 40, 45)
    if stage >= 2:
        for x in (40, 80):
            for y in (-25, 25):
                p += Pos(x, y, 57.5) * Cylinder(4, 25)  # standoff pillars
        p += box(35, 85, -30, 30, 70, 75)  # sensor plate
        p += Pos(60, 0, 85) * Cylinder(20, 20)  # LiDAR puck (dummy)
    return p


def cover_ghost() -> Part:
    return box(-100, 100, 85, 88, 40, 100)


def cover_solid() -> Part:
    p = box(-100, 100, 85, 88, 40, 100)
    for x in (-60, -45, -30, -15, 0, 15):
        p -= box(x - 1.5, x + 1.5, 84, 89, 60, 85)  # vent slots 3 x 25 mm
    return p


def battery_ghost() -> Part:
    return box(-130, -50, -40, 40, 40, 90)


def battery_solid(full: bool) -> Part:
    top = 90 if full else 65
    p = box(-130, -50, -40, 40, 40, top)
    p -= box(-127.5, -52.5, -37.5, 37.5, 42.5, top + 1)  # 2.5 mm walls, open top
    if full:
        p += box(-130, -50, -40, 40, 87.5, 90)  # lid
    return p


# ----------------------------------------------------------------------------- helpers


def bbox_of(shape) -> BBox:
    b = shape.bounding_box()
    return BBox(min=[b.min.X, b.min.Y, b.min.Z], max=[b.max.X, b.max.Y, b.max.Z])


def glb(rel: str, nodes: dict) -> str:
    export_glb(nodes, DEMO / rel)
    return f"{URL}/{rel}"


def part_info(part: str, owner: str, shape) -> PartInfo:
    vol = shape.volume
    return PartInfo(
        part=part, owner=owner, glb_url=glb(f"parts/{part}.glb", {f"{part}__solid": shape}),
        bbox=bbox_of(shape), volume_mm3=round(vol, 1),
        mass_g=round(vol * DENSITY_G_PER_MM3, 1),
    )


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

    chassis = chassis_base()
    l_ghost, c_ghost, b_ghost = lidar_ghost(), cover_ghost(), battery_ghost()
    lidar_v1 = lidar_solid(88, 1)  # flange reaches into the cover (y 85..88)
    lidar_v2 = lidar_solid(88, 2)
    lidar_v3 = lidar_solid(80, 2)  # repaired: flange shortened by 8 mm
    cover = cover_solid()
    batt_v1, batt_v2 = battery_solid(False), battery_solid(True)

    clash = lidar_v2 & cover
    clash_vol = clash.volume
    c = clash.center()

    agents = {
        "lidar": AgentInfo(agent_id="lidar", part="lidar_mount", color="#3B82F6",
                           task="LiDAR mount on the front deck M3 holes"),
        "cover": AgentInfo(agent_id="cover", part="side_cover", color="#10B981",
                           task="Vented side cover on the left"),
        "battery": AgentInfo(agent_id="battery", part="battery_box", color="#F59E0B",
                             task="Battery box at the rear"),
    }

    def update(dt, agent, status, step, plan_items, focus=None, ghost=None, current=None,
               attempt=1, commit=None):
        a = agents[agent]
        s.at(dt, AgentUpdate, agent_id=a.agent_id, part=a.part, color=a.color,
             status=AgentStatus(status), step=step, plan=plan_items, focus=focus,
             assets=AgentAssets(ghost=ghost, current=current), attempt=attempt, commit=commit)

    s = Story()
    chassis_info = part_info("chassis_base", "template", chassis)
    s.at(0, AssemblyUpdated, run_id=None, commit="c0ffee0",
         assembly_url=glb("assembly_initial.glb", {"chassis_base__solid": chassis}),
         parts=[chassis_info])

    s.at(2, RunStarted, prompt=("Add a LiDAR mount on the front deck holes, a vented side "
                                "cover on the left, and a battery box at the rear."),
         mode=RunMode.mock, agents=list(agents.values()))
    s.at(0.3, LogEvent, message="Orchestrator: split into 3 tasks; spawning 3 workers.")

    # Planning
    lp = [("Ghost: envelope over front deck holes", "active"),
          ("Base plate on M3 holes", "pending"), ("Standoff pillars + sensor plate", "pending")]
    cp = [("Ghost: left side panel", "active"), ("Panel with vent slots", "pending")]
    bp = [("Ghost: rear battery envelope", "active"), ("Walls", "pending"), ("Lid", "pending")]
    update(0.5, "lidar", "planning", "Reading spec: if_top_deck_front", plan(*lp))
    update(0.2, "cover", "planning", "Reading spec: project.md, chassis outline", plan(*cp))
    update(0.2, "battery", "planning", "Reading spec: rear deck holes", plan(*bp))

    # Ghosts
    gl = glb("lidar_mount/ghost.glb", {"lidar_mount__ghost": l_ghost})
    gc = glb("side_cover/ghost.glb", {"side_cover__ghost": c_ghost})
    gb = glb("battery_box/ghost.glb", {"battery_box__ghost": b_ghost})
    update(1.0, "lidar", "ghosting", "Ghost: 60 x 70 x 35 mm envelope", plan(*lp),
           Focus(bbox=bbox_of(l_ghost), label="[lidar] ghost"), ghost=gl)
    update(0.4, "cover", "ghosting", "Ghost: 200 x 60 mm panel at y = 85", plan(*cp),
           Focus(bbox=bbox_of(c_ghost), label="[cover] ghost"), ghost=gc)
    update(0.4, "battery", "ghosting", "Ghost: 80 x 80 x 50 mm box", plan(*bp),
           Focus(bbox=bbox_of(b_ghost), label="[battery] ghost"), ghost=gb)
    s.at(0.6, GateReport, report_id="g1", scope=GateScope.ghost, passed=True, engine="occt",
         parts=["lidar_mount", "side_cover", "battery_box"], conflicts=[], duration_ms=41.0)
    s.at(0.1, LogEvent, message=("Ghost pass: lidar_mount and side_cover are neighbours "
                                 "(gap < 15 mm); sharing geometry summaries."))

    # Modelling
    lp = [("Ghost: envelope over front deck holes", "done"),
          ("Base plate on M3 holes", "active"), ("Standoff pillars + sensor plate", "pending")]
    cp = [("Ghost: left side panel", "done"), ("Panel with vent slots", "active")]
    bp = [("Ghost: rear battery envelope", "done"), ("Walls", "active"), ("Lid", "pending")]
    l1 = glb("lidar_mount/solid_v1.glb", {"lidar_mount__solid": lidar_v1})
    update(1.0, "lidar", "modelling", "Base plate + cable-clip flange on M3 holes", plan(*lp),
           Focus(bbox=bbox_of(lidar_v1), feature="base_plate", label="[lidar] base plate"),
           ghost=gl, current=l1)
    c1 = glb("side_cover/solid_v1.glb", {"side_cover__solid": cover})
    update(0.5, "cover", "building", "Panel with 6 vent slots 3 x 25 mm", plan(*cp),
           Focus(bbox=bbox_of(cover), feature="vent_slots", label="[cover] vent slots"),
           ghost=gc, current=c1)
    b1 = glb("battery_box/solid_v1.glb", {"battery_box__solid": batt_v1})
    update(0.5, "battery", "modelling", "Walls 2.5 mm, open top", plan(*bp),
           Focus(bbox=bbox_of(batt_v1), feature="walls", label="[battery] walls"),
           ghost=gb, current=b1)

    lp = [("Ghost: envelope over front deck holes", "done"),
          ("Base plate on M3 holes", "done"), ("Standoff pillars + sensor plate", "active")]
    l2 = glb("lidar_mount/solid_v2.glb", {"lidar_mount__solid": lidar_v2})
    update(1.2, "lidar", "building", "Standoff pillars + sensor plate", plan(*lp),
           Focus(bbox=bbox_of(lidar_v2), feature="pillars", label="[lidar] pillars"),
           ghost=gl, current=l2)

    # Clash
    clash_url = glb("clash__lidar_mount__side_cover.glb",
                    {"clash__lidar_mount__side_cover": clash})
    conflict = Conflict(
        id="k1", type=ConflictType.solid_clash, severity=Severity.error,
        part_a="lidar_mount", part_b="side_cover",
        message=f"lidar_mount cable-clip flange overlaps side_cover by {clash_vol:.0f} mm³",
        volume_mm3=round(clash_vol, 1), centroid=[round(c.X, 2), round(c.Y, 2), round(c.Z, 2)],
        bbox=bbox_of(clash), clash_mesh_url=clash_url, auto_resolvable=True,
        suggested_yielder="lidar_mount",
    )
    s.at(0.8, GateReport, report_id="g2", scope=GateScope.integration, passed=False,
         engine="occt", parts=["chassis_base", "lidar_mount", "side_cover", "battery_box"],
         conflicts=[conflict], duration_ms=186.0)
    s.at(0.1, LogEvent, level="warning",
         message=("Gate: solid_clash lidar_mount x side_cover; yielder = lidar_mount "
                  "(smaller overlap fraction of its own volume). Repair round 1/3."))
    update(0.3, "cover", "verifying", "Holding merge: neighbour lidar_mount is repairing",
           plan(("Ghost: left side panel", "done"), ("Panel with vent slots", "done")),
           ghost=gc, current=c1)

    lp = [("Ghost: envelope over front deck holes", "done"),
          ("Base plate on M3 holes", "done"), ("Standoff pillars + sensor plate", "done"),
          ("Resolve clash with side_cover", "active")]
    update(0.5, "lidar", "repairing", "Shortening cable-clip flange by 8 mm to clear side_cover",
           plan(*lp),
           Focus(bbox=bbox_of(clash), feature="cable_clip_flange",
                 label="[lidar] shortening flange"),
           ghost=gl, current=l2, attempt=2)
    bp = [("Ghost: rear battery envelope", "done"), ("Walls", "done"), ("Lid", "active")]
    b2 = glb("battery_box/solid_v2.glb", {"battery_box__solid": batt_v2})
    update(0.6, "battery", "building", "Adding lid", plan(*bp),
           Focus(bbox=bbox_of(batt_v2), feature="lid", label="[battery] lid"),
           ghost=gb, current=b2)
    l3 = glb("lidar_mount/solid_v3.glb", {"lidar_mount__solid": lidar_v3})
    update(1.2, "lidar", "verifying", "Rebuilt: flange now ends at y = 80 (5 mm clearance)",
           plan(*lp), Focus(bbox=bbox_of(lidar_v3), feature="cable_clip_flange",
                            label="[lidar] verifying"),
           ghost=gl, current=l3, attempt=2)
    s.at(0.7, GateReport, report_id="g3", scope=GateScope.final, passed=True, engine="occt",
         parts=["chassis_base", "lidar_mount", "side_cover", "battery_box"], conflicts=[],
         duration_ms=203.0)

    # Merge
    lp[-1] = ("Resolve clash with side_cover", "done")
    update(0.4, "lidar", "merged", "Merged", plan(*lp), ghost=gl, current=l3, attempt=2,
           commit="a1b2c3d")
    update(0.2, "cover", "merged", "Merged",
           plan(("Ghost: left side panel", "done"), ("Panel with vent slots", "done")),
           ghost=gc, current=c1, commit="b2c3d4e")
    bp[-1] = ("Lid", "done")
    update(0.2, "battery", "merged", "Merged", plan(*bp), ghost=gb, current=b2,
           commit="c3d4e5f")

    final = {"chassis_base": chassis, "lidar_mount": lidar_v3, "side_cover": cover,
             "battery_box": batt_v2}
    owners = {"chassis_base": "template", "lidar_mount": "lidar", "side_cover": "cover",
              "battery_box": "battery"}
    s.at(0.4, AssemblyUpdated, commit="d4e5f60",
         assembly_url=glb("assembly_final.glb", {f"{k}__solid": v for k, v in final.items()}),
         parts=[part_info(k, owners[k], v) for k, v in final.items()])

    thumb = render_thumbnail(Compound(list(final.values())))
    s.at(0.3, CheckpointCreated, checkpoint_id="cp/1", commit="d4e5f60",
         summary="LiDAR mount, vented side cover, battery box", thumbnail_url=thumb)
    s.at(0.2, RunFinished, outcome=RunOutcome.succeeded,
         summary="3 parts merged; 1 clash auto-resolved in 1 round.")

    out = FIXTURES_DIR / "demo_run.jsonl"
    out.write_text("".join(e.model_dump_json() + "\n" for e in s.events))
    print(f"wrote {out.relative_to(FIXTURES_DIR.parent.parent)}: {len(s.events)} events, "
          f"{s.t:.1f}s; clash {clash_vol:.1f} mm³ at ({c.X:.1f}, {c.Y:.1f}, {c.Z:.1f})")
    return 0


def render_thumbnail(shape) -> str | None:
    """Checkpoint thumbnail via agentcad (headless). Skipped if rendering fails."""
    tmp = DEMO / "_render"
    tmp.mkdir(exist_ok=True)
    step = tmp / "final.step"
    export_step(shape, str(step))
    proc = subprocess.run(
        ["agentcad", "render", str(step), "--view", "iso", "--size", "480x360",
         "--name", "cp_1", "--no-daemon"],
        capture_output=True, text=True, timeout=180, cwd=tmp, check=False,
    )
    pngs = list(tmp.rglob("cp_1*.png"))
    url = None
    if proc.returncode == 0 and pngs:
        pngs[0].replace(DEMO / "cp_1.png")
        url = f"{URL}/cp_1.png"
    else:
        print("thumbnail skipped:", (proc.stdout + proc.stderr)[-300:])
    shutil.rmtree(tmp)
    return url


if __name__ == "__main__":
    raise SystemExit(main())
