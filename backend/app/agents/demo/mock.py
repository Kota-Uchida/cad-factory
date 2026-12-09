"""Scripted LLM stand-in for the hackathon demo (``LLM_PROVIDER=mock``).

Only the model calls are scripted: the planner, the design review (incl. capturing the user's
goal into the brief) and the workers' thinking and code edits. Everything else is real —
parts are written with the same tools as GPT workers, built by the runner, checked by the
gate, previewed, diffed, merged and checkpointed. Part scripts live in ``demo/parts/``.

Storyboard (see docs/PLAN.md "Hackathon demo"):
1. "a small rover with a battery I can swap from the top …" → goal captured (critical),
   three agents add a battery holder, a Raspberry Pi 5 mount and a camera bracket.
2. While the camera agent is still working, the human asks to move the bracket back → the
   agent moves it (moved variant).
3. "Add a fixed top panel …" → design review conflict with the captured goal → alternative
   "removable top cover".
4. The alternative runs: a removable cover on the battery holder.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..orchestrator import Orchestrator, WorkerState

PARTS = Path(__file__).resolve().parent / "parts"

GOAL = {"id": "P1", "title": "Battery swappable from the top",
        "rule": "The battery can be lifted out from above without tools and without removing "
                "other parts.",
        "why": "Stated in your first request.", "severity": "critical"}
BRIEF = {
    "product": "CadFactory rover — small outdoor rover with a camera and a Raspberry Pi 5",
    "use_case": "Small rover that drives outdoors, streams a front camera and swaps batteries "
                "quickly in the field.",
    "environment": "Outdoors: dust, gravel, light splashes.",
    "users": "Hobbyist builder who swaps the battery between runs.",
    "manufacturing": "3D-printed PLA parts on the aluminium chassis, M3 screws on the deck grid.",
    "priorities": ["Quick battery swap", "Robustness", "Low weight"],
    "principles": [
        GOAL,
        {"id": "P2", "title": "Keep electronics dry", "rule": "Avoid open holes above the "
         "Raspberry Pi and the battery.", "why": "Outdoor use.", "severity": "guideline"},
        {"id": "P3", "title": "Mount on the deck grid", "rule": "Bolt parts to the M3 deck grid "
         "with screws reachable from above.", "why": "Easy assembly and repair.",
         "severity": "guideline"},
    ],
    "assumptions": ["Battery pack about 105 × 55 × 30 mm."],
}

COVER_PROMPT = ("Add a removable top cover over the battery holder with a finger slot and two "
                "snap tabs, so the battery can still be swapped from the top.")


@dataclass
class Act:
    """One scripted worker step: think | progress | write | check | linger | say | fix_checks |
    review (visual_review) | signoff (wait for the human if the last review has major issues).

    ``fix_checks`` runs its ``stage`` (write + check) only if the last build_and_check
    returned engineering findings: the scripted version of an agent fixing them by itself."""

    kind: str
    text: str = ""
    stage: str = ""
    plan: list[tuple[str, str]] = field(default_factory=list)
    seconds: float = 0.0


@dataclass
class ScriptedTask:
    agent_id: str
    part: str
    title: str
    instructions: str
    interface: str | None
    material: str
    script: list[Act]
    on_message: list[tuple[list[str], list[Act]]] = field(default_factory=list)
    on_signoff: list[tuple[list[str], list[Act]]] = field(default_factory=list)


def _plan(*items):
    return [(t, s) for t, s in items]


BATTERY = ScriptedTask(
    "battery", "battery_holder", "Battery holder, swappable from the top",
    "Open-top tray on the rear deck interface for a 105 × 55 × 30 mm pack; no lid, strap "
    "slots, cable notch towards the front.", "if_top_deck_rear", "pla_black",
    [Act("think", "I'll bolt an open-top tray to the two rear deck holes so the battery lifts "
                  "straight out from above."),
     Act("progress", "Floor plate on the rear deck holes",
         plan=_plan(("Floor on rear deck holes", "active"), ("Walls, open top", "pending"),
                    ("Strap slots + cable notch", "pending"))),
     Act("write", stage="battery_holder_v0"), Act("check"),
     Act("linger", seconds=3.0),  # keep the red clash on screen for a moment
     Act("think", "The gate rejected it: the floor sinks 3 mm into the deck plate. Raising it "
                  "to sit on the deck."),
     Act("write", stage="battery_holder_v1"), Act("check"),
     Act("think", "The floor sits flush on z = 40. Now the walls, leaving the top fully open."),
     Act("progress", "Walls with an open top, strap slots, cable notch",
         plan=_plan(("Floor on rear deck holes", "done"), ("Walls, open top", "active"),
                    ("Strap slots + cable notch", "active"))),
     Act("write", stage="battery_holder_v2"), Act("check"),
     Act("say", "Open-top battery holder on the rear deck: the pack lifts out from above.")])

PI5 = ScriptedTask(
    "pi", "pi5_mount", "Raspberry Pi 5 mount",
    "Base plate on the deck grid between battery and camera; M2.5 standoffs on the Pi 5 "
    "58 × 49 mm pattern.", None, "pla_grey",
    [Act("think", "A base plate on four deck-grid holes, kept clear of the battery tray."),
     Act("progress", "Base plate on the deck grid",
         plan=_plan(("Base plate", "active"), ("Pi 5 standoffs 58 × 49", "pending"))),
     Act("write", stage="pi5_mount_v1"), Act("check"),
     Act("think", "Adding M2.5 standoffs on the Raspberry Pi 5 hole pattern, 58 × 49 mm."),
     Act("progress", "Standoffs on the Pi 5 pattern",
         plan=_plan(("Base plate", "done"), ("Pi 5 standoffs 58 × 49", "active"))),
     Act("write", stage="pi5_mount_v2"), Act("check"),
     Act("fix_checks", "The checks say the standoff walls are 1.9 mm, under the 2 mm minimum: "
                       "thickening the standoffs to 6.4 mm.", stage="pi5_mount_v3"),
     Act("review"),
     Act("say", "Raspberry Pi 5 mount with standoffs; screws stay reachable beside the board.")])

CAMERA = ScriptedTask(
    "camera", "camera_bracket", "Front camera bracket",
    "Bracket on two front deck-grid holes with an upright for the camera module, facing "
    "forward.", None, "pla_grey",
    [Act("think", "Base plate on two front grid holes, then an upright for the camera module."),
     Act("progress", "Base plate on the front grid",
         plan=_plan(("Base plate", "active"), ("Upright + camera", "pending"),
                    ("Final check", "pending"))),
     Act("write", stage="camera_bracket_v1"), Act("check"),
     Act("think", "Adding the upright with two side gussets and the camera module."),
     Act("progress", "Upright, gussets and camera module",
         plan=_plan(("Base plate", "done"), ("Upright + camera", "active"),
                    ("Final check", "pending"))),
     Act("write", stage="camera_bracket_v2"), Act("check"),
     Act("progress", "Checking the field of view and cable route",
         plan=_plan(("Base plate", "done"), ("Upright + camera", "done"),
                    ("Final check", "active"))),
     Act("think", "Checking the camera's field of view over the bumper and the cable route…"),
     Act("linger", seconds=90.0),  # still working until the human asks for the change (shot 3)
     Act("say", "Front camera bracket on the deck grid.")],
    on_message=[(["back", "rear", "behind"], [
        Act("think", "Moving the bracket one grid pitch (25 mm) back, onto the next pair of "
                     "deck holes."),
        Act("progress", "Moving the bracket 25 mm back",
            plan=_plan(("Base plate", "done"), ("Upright + camera", "done"),
                       ("Move 25 mm back", "active"))),
        Act("write", stage="camera_bracket_moved"), Act("check"),
        Act("think", "Re-checking the field of view from the new position…"),
        Act("linger", seconds=4.0),  # keep the moved (blue) bracket on screen for a moment
        Act("review"),
        Act("think", "The review has two major points: the plate gussets and the camera cable. "
                     "Asking you before I finish."),
        Act("signoff"),
        Act("say", "Moved the camera bracket 25 mm back; it still bolts to the deck grid.")])],
    on_signoff=[(["Thin gussets look tacked on: fix"], [
        Act("think", "Replacing the plate gussets with triangular ribs from the base to the "
                     "upright; the cable stays as it is, as you said."),
        Act("progress", "Triangular ribs instead of plate gussets",
            plan=_plan(("Base plate", "done"), ("Upright + camera", "done"),
                       ("Move 25 mm back", "done"), ("Ribs from the review", "active"))),
        Act("write", stage="camera_bracket_ribs"), Act("check"),
        Act("review"),
        Act("say", "Moved the camera bracket 25 mm back and gave it triangular ribs, as the "
                   "review suggested.")])])

COVER = ScriptedTask(
    "cover", "top_cover", "Removable top cover",
    COVER_PROMPT, None, "pla_black",
    [Act("think", "A lid that sits on the tray rim with a locating lip, so it lifts off for a "
                  "battery swap."),
     Act("progress", "Lid with a locating lip",
         plan=_plan(("Lid + locating lip", "active"), ("Finger slot + snap tabs", "pending"))),
     Act("write", stage="top_cover_v1"), Act("check"),
     Act("think", "Adding a finger slot and two snap tabs; it is marked removable, so it does "
                  "not block the tray's screws."),
     Act("progress", "Finger slot and snap tabs",
         plan=_plan(("Lid + locating lip", "done"), ("Finger slot + snap tabs", "active"))),
     Act("write", stage="top_cover_v2"), Act("check"),
     Act("say", "Removable top cover: lift it off and the battery comes out from the top.")])

PI5_VENTS = ScriptedTask(
    "pi", "pi5_mount", "Vent slots in the Pi 5 mount",
    "Cut vent slots in the plate where the user's sketch circles it, beside the board.", None,
    "pla_grey",
    [Act("think", "The sketch circles the plate beside the board: two rows of vent slots there, "
                  "clear of the standoffs and the deck screws."),
     Act("progress", "Vent slots where the sketch circles the plate",
         plan=_plan(("Vent slots, both sides", "active"))),
     Act("write", stage="pi5_mount_vents"), Act("check"),
     Act("say", "Cut two rows of vent slots beside the board; screws and standoffs unchanged.")])

STEPS = [  # checked in order: most specific first
    {"match": ["removable"], "summary": "One part: a removable cover on the battery holder.",
     "tasks": [COVER]},
    {"match": ["fixed top panel", "top panel", "close the top", "fixed panel"],
     "review": {
         "verdict": "conflict",
         "summary": "A fixed top panel would close the battery bay, so the battery could no "
                    "longer be swapped from the top — the goal from your first request.",
         "conflicts": [{"principle_id": "P1", "principle": GOAL["title"],
                        "explanation": "A fixed panel over the battery holder has to be "
                                       "unscrewed before every battery swap."}],
         "alternatives": [
             {"title": "Removable top cover", "prompt": COVER_PROMPT},
             {"title": "Fixed panel over the electronics only",
              "prompt": "Add a fixed top panel over the Raspberry Pi 5 only and leave the "
                        "battery holder open."}]},
     "tasks": []},
    {"match": ["vent"], "summary": "One part: vent slots in the Raspberry Pi 5 mount.",
     "tasks": [PI5_VENTS]},
    {"match": ["rover"], "summary": "Three parts in parallel: battery holder (open top), "
     "Raspberry Pi 5 mount, front camera bracket.", "goal": True,
     "tasks": [BATTERY, PI5, CAMERA]},
]


# The scripted development plan. Each stage's request text matches one step above:
# S1 "rover" (three parts), S2 "removable" (cover), S3 "vent" (Pi 5 mount edit).
DEV_PLAN = {
    "summary": "Three stages: the rover's core parts, then a removable battery cover, then "
               "cooling for the Raspberry Pi 5.",
    "stages": [
        {"id": "S1", "title": "Rover core: battery, Pi 5 and camera",
         "goal": "The rover carries a battery that lifts out from the top, a Raspberry Pi 5 "
                 "and a front camera.",
         "parts": [
             {"part": "battery_holder", "action": "add",
              "what": "Open-top tray on the rear deck for a 105 × 55 × 30 mm pack."},
             {"part": "pi5_mount", "action": "add",
              "what": "Base plate on the deck grid with standoffs on the Pi 5 pattern."},
             {"part": "camera_bracket", "action": "add",
              "what": "Bracket on the front grid with an upright for the camera module."}],
         "depends_on": [], "principles": ["P1", "P3"],
         "acceptance": ["The battery lifts out from the top without tools.",
                        "No clashes; every screw is reachable from above."]},
        {"id": "S2", "title": "Removable battery cover",
         "goal": "The battery is covered on the move and still swaps from the top.",
         "parts": [{"part": "top_cover", "action": "add",
                    "what": "Removable lid on the battery holder with a finger slot and two "
                            "snap tabs."}],
         "depends_on": ["S1"], "principles": ["P1", "P2"],
         "acceptance": ["The cover lifts off by hand.",
                        "The battery holder's screws stay reachable."]},
        {"id": "S3", "title": "Cooling for the Raspberry Pi 5",
         "goal": "The Pi 5 gets airflow without water dripping onto the board.",
         "parts": [{"part": "pi5_mount", "action": "edit",
                    "what": "Cut vent slots in the plate beside the board, not above it."}],
         "depends_on": ["S1"], "principles": ["P2"],
         "acceptance": ["Slots beside the board, none above it.",
                        "Standoffs and screws unchanged."]},
    ],
}


async def brief_chat(orch: Orchestrator, message: str) -> dict:
    """Scripted brief chat: the rover brief from the first description, whatever it says."""
    await asyncio.sleep(_pace(orch, 1.5))
    return {"reply": "Here is a brief from your description. The quick battery swap is your "
                     "key goal, so it is a critical principle: every change is checked "
                     "against it.",
            "questions": [], "draft": BRIEF, "ready": True, "changes": []}


async def plan_chat(orch: Orchestrator, message: str) -> dict:
    """Scripted plan agent: the same three-stage plan whatever is asked."""
    await asyncio.sleep(_pace(orch, 1.0))
    if not orch.brief():  # the demo captures the goal itself, as on the first request
        await asyncio.to_thread(orch.write_brief, BRIEF, [f"Goal noted: {GOAL['title']} (critical)"])
    if orch.dev_plan():
        return {"reply": "Demo mode: the scripted plan cannot be changed.", "questions": [],
                "draft": None, "ready": False, "changes": []}
    return {"reply": "Here is a plan in three stages from your brief: the core parts first, "
                     "then the battery cover and the Pi's cooling.",
            "questions": [], "draft": DEV_PLAN, "ready": True, "changes": []}


def _step(prompt: str) -> dict | None:
    p = prompt.lower()
    for step in STEPS:
        if any(m in p for m in step["match"]):
            return step
    return None


def _pace(orch: Orchestrator, seconds: float) -> float:
    return seconds / max(orch.settings.mock_speed, 0.05)


# ----------------------------------------------------------------------------- review + plan


async def review(orch: Orchestrator, request: str) -> dict:
    """Scripted design review. On the first request, capture the goal into the brief."""
    await asyncio.sleep(_pace(orch, 0.8))
    step = _step(request) or {}
    if step.get("goal"):
        brief = orch.brief()
        if not brief or not any(p["id"] == "P1" for p in brief.get("principles") or []):
            await asyncio.to_thread(orch.write_brief, BRIEF,
                                    [f"Goal noted: {GOAL['title']} (critical)"])
    if "review" in step:
        return step["review"]
    return {"verdict": "aligned", "summary": "Consistent with the brief.", "conflicts": [],
            "alternatives": []}


async def plan(orch: Orchestrator, prompt: str) -> tuple[str, list]:
    from ..orchestrator import PALETTE, Task

    await asyncio.sleep(_pace(orch, 1.0))
    orch.follow_ups = []
    step = _step(prompt)
    if step is None:
        return "Demo mode: this request is not part of the scripted demo.", []
    existing = set(orch.last_good)
    tasks = []
    for i, st in enumerate(step["tasks"]):
        t = Task(agent_id=st.agent_id, part=st.part,
                 action="edit" if st.part in existing else "add", title=st.title,
                 instructions=st.instructions, interface=st.interface, material=st.material,
                 color=PALETTE[i % len(PALETTE)])
        t.script = st  # type: ignore[attr-defined]
        tasks.append(t)
    return step["summary"], tasks


# ----------------------------------------------------------------------------- worker


async def _think(orch: Orchestrator, st: WorkerState, text: str, n: int) -> None:
    tid = f"{st.task.agent_id}-mock-{n}"
    words = text.split(" ")
    for k in range(3, len(words), 3):
        orch.emit_thought(st, tid, "message", " ".join(words[:k]), False)
        await asyncio.sleep(_pace(orch, 0.07))
    orch.emit_thought(st, tid, "message", text, True)
    orch.log(text, st.task.agent_id)
    st.last_text = text  # shown on the sign-off card as the agent's reply


async def _tool(orch: Orchestrator, st: WorkerState, name: str, args: dict) -> str:
    from ..tools import run_tool  # the same tool path (and UI events) as the real workers

    result, _ = await run_tool(orch, st, f"mock-{time.monotonic_ns()}", name, args)
    return result


async def _write(orch: Orchestrator, st: WorkerState, stage: str) -> None:
    code = (PARTS / f"{stage}.py").read_text(encoding="utf-8")
    lines = code.splitlines(keepends=True)
    for k in range(6, len(lines), 6):  # the code streams in, as with a real model
        orch.emit_code_typing(st, "".join(lines[:k]))
        await asyncio.sleep(_pace(orch, 0.12))
    await _tool(orch, st, "write_part", {"content": code})


async def run_mock_worker(orch: Orchestrator, st: WorkerState) -> None:
    spec: ScriptedTask | None = getattr(st.task, "script", None)
    if spec is None:
        await _think(orch, st, "Demo mode: no scripted work for this task.", 0)
        return
    n = 0

    last = ""  # the last build_and_check result

    async def run(acts: list[Act]) -> bool:
        """Run acts; return True if a human message switched the script."""
        nonlocal n, last
        for act in acts:
            if await handle_inbox():
                return True
            n += 1
            if act.kind == "think":
                await _think(orch, st, act.text, n)
            elif act.kind == "progress":
                await _tool(orch, st, "report_progress",
                            {"step": act.text, "plan": [{"text": t, "state": s}
                                                        for t, s in act.plan]})
                await asyncio.sleep(_pace(orch, 0.3))
            elif act.kind == "write":
                await _write(orch, st, act.stage)
                await asyncio.sleep(_pace(orch, 0.4))
            elif act.kind == "check":
                last = await _tool(orch, st, "build_and_check", {})
                await asyncio.sleep(_pace(orch, 0.4))
            elif act.kind == "review":
                await _tool(orch, st, "visual_review", {})
                await asyncio.sleep(_pace(orch, 0.4))
            elif act.kind == "fix_checks":
                if "Engineering checks (advisory" not in last:
                    continue
                await _think(orch, st, act.text, n)
                await _write(orch, st, act.stage)
                last = await _tool(orch, st, "build_and_check", {})
                await asyncio.sleep(_pace(orch, 0.4))
            elif act.kind == "linger":  # still working; a message ends the wait
                end = time.monotonic() + _pace(orch, act.seconds)
                while time.monotonic() < end:
                    if st.inbox or st.unreviewed:
                        break
                    await asyncio.sleep(0.2)
            elif act.kind == "signoff":
                if not st.review_majors:
                    continue
                reply = await orch.signoff(st)  # None: accepted as it is
                if reply:
                    for keys, branch in spec.on_signoff:
                        if all(k in reply for k in keys):
                            await run(branch)
                            return True
            elif act.kind == "say":
                await _think(orch, st, act.text, n)
        return False

    async def handle_inbox() -> bool:
        await orch.review_messages(st)
        if not st.inbox:
            return False
        msgs, st.inbox = st.inbox, []
        text = " ".join(msgs).lower()
        for keys, acts in spec.on_message:
            if any(k in text for k in keys):
                await run(acts)
                return True
        await _think(orch, st, "Noted — that does not change this part.", 0)
        return False

    await run(spec.script)
    if await orch.before_finish(st):  # the automatic review, as for real agents
        await _think(orch, st, "The review's points are minor; leaving the part as checked.", 99)


__all__ = ["COVER_PROMPT", "plan", "review", "run_mock_worker"]
