# CadFactory — Design Document

A multi-agent **Software Factory for 3D CAD**: several AI agents design parts of a robot
enclosure in parallel, a verification gate keeps them from destroying each other's work,
and a web UI lets a human see — in 3D — what every agent is doing and what it is aiming for.

Hackathon theme: *Software Factory* × YC RFS (robots made in the US / domain AI).
Core message: **"Let many AI agents touch one 3D object at the same time, and engineer the
supervision so the design never collapses."**

---

## 1. Goals and non-goals

### Must demonstrate
1. **Shared visual state** — the human and the agents look at the same live 3D assembly.
2. **Parallel agents** — 2–4 worker agents run at once, each owning one part.
3. **No destructive interference** — between files (code) and between solids (geometry).
4. **Legible observability** — a non-expert can see *which part*, *which region*, *what is
   being done now*, and *what the goal shape looks like*.
5. **Multimodal instructions** — natural language plus circles and rough sketches drawn on
   top of the 3D view.

### Should demonstrate
6. Mid-run spec changes / user edits handled without restarting everything.
7. One-click revert and side-by-side design variants.
8. Assembly-aware checks (screwdriver access) surfaced as design proposals the human decides.

### Could demonstrate
9. Datasheet ingestion from a part number into a dummy part with mounting holes.

### Non-goals
- A general-purpose CAD application, sketch-constraint solving, or a GUI modelling kernel.
- Running on any CAD vendor product (SolidWorks/Fusion). Code-CAD only.
- Production security hardening (single local user, localhost only).

---

## 2. Key decisions

| Topic | Decision | Reason |
|---|---|---|
| CAD kernel | **build123d** (Python, OCCT) | Text source → Git diff/merge/worktrees; headless; STEP/GLB export; most agent-CAD prior art uses it. |
| CAD tooling | Parts are built by our own subprocess harness (`app/cad/runner.py` + `child.py`); **agentcad** is used for headless render (and later inspect/measure) | `agentcad run` expects its own project layout and `show_object()`, while our part contract is `build(spec) -> dict` with ghost/keepouts/clearances; a 100-line harness gives timeouts, verbatim errors and a content-addressed cache. Decided in M1 (2026-12-05). |
| Geometry gate | **OCCT boolean checks** (baseline, always on) + **runout** (optional, `RUNOUT_ENABLED`) | OCCT works on exact B-rep solids, needs no GPU and keeps tests deterministic. runout (Warp GPU, CPU fallback) adds fast clearance/overlap on meshes and clash STL export; verified in WSL on 2026-12-05 (see §12.2). Tests never depend on runout. |
| Agent runtime | Our own orchestrator (`app/agents/orchestrator/`, one mixin per concern) with pluggable providers behind `llm.py`: `openai_agent.py` (Responses API), `anthropic_agent.py` (Messages API), `demo/mock.py`; the worker tools live in `tools.py` | Every provider gets the same tools, write guard, gate and events, so behaviour does not depend on the model vendor. |
| LLM provider (2026-12-05; Anthropic path reworked 2026-12-06) | **OpenAI GPT by default** (`gpt-6.2-sol`, Responses API function calling, own tool loop in `app/agents/openai_agent.py`); `LLM_PROVIDER=anthropic` runs the same tool loop on the Anthropic Messages API (`app/agents/anthropic_agent.py`; the Claude Agent SDK was dropped); GPT vision replaces Gemini for sketches | User's credit; one provider for text, code and vision. Both paths share the same tools, guard, gate and events. |
| Shared memory | **Markdown notes in `workspace/spec/`** (YAML frontmatter + `[[wikilinks]]`) as the source of truth, written only by our Python `SpecStore`; workers read them through plain `read_spec` / `search_spec` tools | Files stay authoritative and diffable in Git. gbrain (indexing + MCP search) was considered and **deferred** for time; the note format stays gbrain-compatible so it can be added later. |
| Dev workflow | GitHub PRs between the backend and frontend owners; Claude Code `/code-review` before merge. gstack is **not installed**; its guard idea is re-implemented as the per-worker write guard (§5.1) | Saves setup time; the guard is product functionality and is ours anyway. |
| Models | Configurable per role in `.env`: OpenAI (`OPENAI_PLANNER_MODEL`, `OPENAI_WORKER_MODEL`, `OPENAI_VISION_MODEL`) or Claude (`CLAUDE_ORCHESTRATOR_MODEL`, `CLAUDE_WORKER_MODEL`) | Planner, workers and vision can use different models; the vision model handles sketches and design review. |
| Frontend | React + TypeScript + Vite, @react-three/fiber + drei, zustand, Tailwind | Fast 3D web UI; GLB native. |
| Backend | FastAPI + WebSocket, Pydantic v2, GitPython | Simple, async, typed events. |
| Python | **3.12** via `uv`, pinned in the project (OCP / agentcad support 3.10–3.12) | Matches Ubuntu 24.04 system Python; never 3.13+. |
| Platform | Backend: **WSL2, Ubuntu 24.04** (or native Linux/macOS); repo on the Linux filesystem (`~/cad-factory`); browser on Windows via forwarded `localhost`. Frontend: any OS with Node 22 | OCP is best tested on Linux; CUDA works through the Windows driver; Git worktrees avoid Windows path/lock issues. See §12.1. |

text-to-cad is used as a **reference only** (prompt/skill design for build123d, export
conventions). It is not installed as a dependency: its installer enables telemetry by default
and it overlaps with agentcad.

---

## 3. Architecture

```
┌──────────────────────────── Frontend (React / R3F) ────────────────────────────┐
│ Viewport3D        SketchOverlay        AgentBoard          Timeline / Variants │
│ - assembly GLB    - pen / circle       - per-agent card    - checkpoints       │
│ - agent overlays  - raycast strokes    - plan checklist    - revert / compare  │
│ - ghosts, clashes - camera pose        - proposals (RFC)                       │
└───────────────────────────────┬─────────────────────────────────────────────────┘
                                │ REST + WebSocket (events, GLB URLs)
┌───────────────────────────────▼──────────────── Backend (FastAPI) ─────────────┐
│ IntentService (vision)  Orchestrator (LLM)     SpecStore      VerificationGate │
│ - sketch → regions      - task split           - md+yaml      - OCCT / runout  │
│ - vision QA             - worktrees            - deps graph   - clash, keepout │
│ - datasheet (P2)        - negotiation          - spec diff    - tool clearance │
│                         - event bus                                            │
└───────────┬───────────────────────────────┬─────────────────────────┬─────────┘
            │ spawn                          │                         │
   ┌────────▼───────┐  ┌────────────────┐  ┌▼───────────────┐   ┌────▼────────┐
   │ Worker: lidar  │  │ Worker: cover  │  │ Worker: battery│   │ CadRunner   │
   │ worktree A     │  │ worktree B     │  │ worktree C     │   │ (agentcad / │
   │ parts/lidar_*  │  │ parts/side_*   │  │ parts/batt_*   │   │  build123d) │
   └────────────────┘  └────────────────┘  └────────────────┘   └─────────────┘
                       workspace/ = separate Git repo (the "design repo")
```

The product repo (`cad-factory/`) and the **design repo** (`workspace/`) are separate Git
repositories. Agents only ever touch the design repo, through worktrees.

---

## 4. The design repo

```
workspace/
├── spec/                         # shared memory (gbrain-compatible markdown)
│   ├── project.md                # global constraints, coordinate system, units
│   ├── parts/<part>.md           # one note per part: owner, intent, status, depends_on
│   ├── interfaces/<id>.md        # one note per interface contract
│   └── keepouts/<id>.md          # declared keep-out volumes
├── lib/
│   ├── fasteners.py              # screw + head + driver-access (bit + driver) helpers
│   └── spec_loader.py            # parses spec/ into a dict for build(spec)
├── parts/<part>.py               # one build123d script per part
├── assembly.py                   # composes parts, places them, emits metadata
└── build/                        # artifacts (gitignored): *.step, *.glb, *.png, report.json
```

### 4.1 Spec note format

Frontmatter is machine-readable; the body is human/LLM-readable rationale. Links use
`[[wikilinks]]` so `SpecStore` (and later, optionally, gbrain) can build the graph.

```markdown
---
id: if_top_deck_front
kind: interface
type: mounting_plane
owner: chassis_base
dependents: [lidar_mount, side_cover]
rev: 3
locked: true
geometry:
  plane_z_mm: 40.0
  holes:
    - {x: 60, y: 25,  thread: M3, depth: 8, access_dir: [0, 0, 1]}
    - {x: 60, y: -25, thread: M3, depth: 8, access_dir: [0, 0, 1]}
---
Top-deck front mounting plane owned by [[chassis_base]]. [[lidar_mount]] bolts here.
Changed in rev 3: holes moved from x=55 to x=60 at user request.
```

`project.md` frontmatter holds: units (mm), coordinate system
(`Z-up, X-forward, Y-left, origin = chassis bottom centre`), `min_wall_mm: 2.0`,
`default_clearance_mm: 0.5`, `driver_clearance` defaults per thread size (`diameter`,
`length`, optional `bit_length`, default 15 mm).

### 4.2 Part script contract

Every `parts/<part>.py` exposes:

```python
def build(spec: dict) -> dict:
    return {
        "solid": Part | Compound,            # required — the physical part, in assembly coordinates
        "ghost": Part | Compound | None,     # coarse goal shape (boxes/cylinders)
        "keepouts": list[Part],              # volumes others must not enter
        "tool_clearances": list[Part],       # e.g. screwdriver access cylinders
        # optional: "components" (bought parts), "removable" (cover/lid),
        # "mounts_on": [part ids it is screwed onto] (assembly order, §6)
        "features": dict[str, Part],         # optional named sub-volumes for highlighting
        "components": list[Part],            # bought parts carried (board, battery, motor)
    }
```

`components` are fused into the solid, so they count for clashes, contacts and the viewer,
but the manufacturing checks (§6.1: walls, overhangs) skip them. A Raspberry Pi board is
1.6 mm thick; it is not a thin printed wall.

Parts are built **in assembly coordinates** (no per-part placement transforms) to keep
clash reports and highlights trivially aligned.

---

## 5. Non-destructive parallelism

Two kinds of interference are handled by two separate mechanisms.

### 5.1 Code interference — isolation + guardrails
- One **git worktree + branch per agent**: `workspace/.worktrees/<agent_id>` on
  `agent/<run_id>/<agent_id>`.
- **Write guard**: each worker runs with a PreToolUse hook that rejects any write outside
  `parts/<assigned_part>.py` (and its own scratch dir), and rejects shell commands other than
  the allowed CAD tools. `spec/` is read-only for workers; workers request spec changes via a
  `propose_spec_change` tool, which the orchestrator approves or escalates.
- **Merge = gate**: a worker's branch is merged into the run's integration branch only after
  the verification gate passes on the *integrated* assembly.

### 5.2 Geometric interference — contracts, not boxes
Rigid per-agent bounding boxes over-constrain the design (flanges overlap, cables route
through). Instead the space is **free by default** and care is concentrated where parts can
actually meet:

1. **Interface contracts** lock only what must agree: mating planes, datums, hole patterns.
2. **Declared keep-outs** cover what must stay empty (sensor field of view, board footprint,
   connector access). Severity `hard` (gate fails) or `soft` (warning).
3. **Ghost-first proximity detection** — every worker first emits a coarse ghost. The
   orchestrator runs the gate on *ghosts vs. ghosts and current solids*, inflated by the
   clearance margin. Pairs whose ghosts are near each other become **neighbour pairs**; only
   they get each other's current geometry summary, and only for them does the orchestrator
   open a **shared zone** note (the overlap region, who has priority, what each side needs).
   Parts far apart never coordinate — no wasted constraints.
4. **Continuous integration** — on every worker save, the orchestrator rebuilds the
   integrated assembly (cached per part) and runs the gate, so clashes are caught while work
   is in progress, not only at the end.
5. **Negotiation on clash** — the orchestrator picks the yielding part by rule
   (locked interface owner > earlier-claimed > cheaper change, i.e. smaller overlap fraction of
   its own volume) and sends it a structured repair task: clash centroid, overlap volume,
   clash mesh, neighbour summary. Max 3 automatic rounds; then a Proposal Card to the human.

### 5.3 Spec changes mid-run (user edits, accepted proposals)
- Every spec note has `rev`. Writes go through `SpecStore`, which commits to the design repo
  and computes a **spec diff** (which notes, which fields).
- Affected parts = `owner` + `dependents` of changed notes, plus parts that transitively
  `depends_on` a dependent. The owner does not propagate: nearly every part depends on the
  chassis, but a change to one chassis interface only concerns that interface's consumers.
- For affected running workers: send an **interrupt** with the diff; the worker finishes its
  current tool call, re-reads the spec, and re-plans (no hard kill unless it ignores the
  interrupt). Unaffected workers continue.
- User direct edits to a part file or a gizmo move are committed as the `user` agent and
  synced into the relevant spec notes (e.g. a moved mount updates its interface note), so
  agents never work from a stale picture.

---

### 5.4 Design intent: product brief and design review (decided 2026-12-05)
The geometry gate can only check rules; it cannot tell whether a change *makes sense for the
product* (an open vent is good for cooling but wrong for a robot driven in the rain). So the
user and the AI first agree on the **product brief** — `spec/brief.md`: use case,
environment, users, manufacturing, priorities and numbered, checkable **design principles**
(P1, P2, …). It is the shared consensus every change is judged against.

- **Onboarding:** real-mode runs are refused until a brief exists. The AI interviews the user
  (≤ 3 questions per turn, with defaults), drafts the brief, and the user confirms it
  (`POST /api/brief/chat`, `/api/brief/confirm`). Editing later uses the same chat; the draft
  lists its changes. Each confirmation is a commit (`brief rev N`). The brief carries no
  geometry, so it never invalidates the build cache.
- **Design review — the user is in charge** (revised 2026-12-05 after user feedback that it
  was too strict): each principle has a severity, `critical` (hard requirement, e.g. rain and
  dust protection for outdoor use; usually 1–3) or `guideline`. Before planning (and before
  follow-ups) the request is judged against the brief:
  - `aligned` (the default) → proceed;
  - `note` → proceed, with a non-blocking `review.noted` FYI (tension with a guideline, or a
    critical one where the user explicitly acknowledged the trade-off, e.g. "I know it will
    get wet, but for indoor testing…");
  - `conflict` → only for a clear violation of a **critical** principle: the run pauses with
    `review.required` (principle, physical consequence, alternatives that keep the user's
    goal). The human picks an alternative, proceeds anyway (recorded and passed to the
    agents), edits the brief, or cancels. A reviewer "conflict" naming only guidelines is
    downgraded to a note by the orchestrator.
- Planner and workers receive the brief in their prompts and follow its principles.

### 5.5 Development plan: from the brief to stages (decided 2026-12-07)
The brief says what the product must be; it should also drive *how* it is built. A **plan
agent** (`app/agents/dev_plan.py`) turns the confirmed brief and the current assembly into a
**development plan**, `spec/plan.md`: ordered **stages**, each one run of the CAD agents
(at most `MAX_PARALLEL_AGENTS` parts). A stage has a goal, the parts it adds or edits and
what to do to each, the stages it depends on, the brief principles it serves, and 2–4
acceptance criteria. What other parts depend on comes first (mounts, power, electronics),
enclosures after what they enclose, refinements last.

- **Drafting:** a chat like the brief's (`POST /api/plan/chat`, `/api/plan/confirm`). The UI
  asks for a draft as soon as the first brief is confirmed; the user revises and confirms.
  Each confirmation is a commit (`plan rev N`). Done stages never change in a revision.
- **Running:** `POST /api/plan/stages/{id}/run` (409 while it waits for another stage, is
  done, or a run is active). The stage becomes the request of a **normal run**: design
  review, run planner, agents, gate. Stages get no special path.
- **Progress:** written into `spec/plan.md` just before the run's checkpoint commit, so a
  checkpoint and the plan progress always match (reset restores both). A cancelled stage
  goes back to `todo`; a run that does not merge everything marks it `failed` with its
  result. Which stage is running is kept in memory (`PlanState.running_stage`).
- **Keeping the plan current:** after a stage, the plan agent revises the remaining stages
  in the background when the result calls for it (`plan.updated` with `changes`). Requests
  and sketches outside the plan are recorded as off-plan changes and seen by the agent. A
  brief revision newer than the plan marks it `stale`; the UI offers to update it.
- The plan has no geometry, so it never invalidates the build cache. `LLM_PROVIDER=mock`
  has a scripted three-stage plan whose stages run the demo's scripted steps.

## 6. Verification gate

`verifier.verify(builds, spec, out_dir) -> GateResult` (`app/cad/verifier.py`). Input is the
runner's per-part builds (exact B-rep, re-imported from `.brep`); output conflicts are the
contract `Conflict` model, ready for a `gate.report` event. Checks, in order:

| Check | Engine | Failure type |
|---|---|---|
| Build succeeds, solids valid (OCCT `is_valid`, ≥ 1 solid) | runner subprocess | `build_error` |
| Pairwise solid overlap > 0.01 mm³ | OCCT boolean (fallback) / runout | `solid_clash` |
| Solid ∩ keep-out (spec `keepouts/` boxes + part-returned keep-outs; owner exempt) | OCCT | `keepout_violation` (hard = error, soft = warning) |
| Clearance below `default_clearance_mm` on non-mated pairs | runout (P1) | `clearance` (warning) |
| Tool clearance ∩ any solid | OCCT | `tool_access_blocked` (error, also for the part's own walls; its own `components`, removable parts and parts fitted later are ignored) |
| Wall thickness < `min_wall_mm` | runout `wall` (P2) | `thin_wall` (warning); advisory version in §6.1 |
| Interface conformance: owner has a hole at each contract position; a dependent does not cover it | OCCT probe cylinder (0.4 × thread Ø) | `contract_mismatch` |

Contact is never a clash, only overlap volume is, so parts on a mating plane pass without
special-casing. Broad phase uses bounding-box overlap to skip far pairs. With
`RUNOUT_ENABLED`, runout picks the colliding pairs on meshes (penetration > 0.1 mm) and OCCT
computes the exact volume, centroid and clash mesh for those only, so the report is identical.
The tool clearance from `lib/fasteners.py` is the space a real screwdriver needs: a slim bit
(head Ø − 0.5 mm) for `bit_length` above the head, then the full `driver_clearance` diameter.
A counterbore that fits the head therefore passes, but a part's own wall beside its screw
fails (a real run merged a battery cage whose side walls hid its floor screws, when this was
only a warning). `lib/` is framework code that agents cannot edit, so `DesignRepo.ensure()`
copies it from the template into existing workspaces (and after a reset to an old
checkpoint) and commits the update.

**Assembly order.** Screws are driven in order: a part screwed onto another is fitted after
it, so it may cover that part's screws. A part declares this with `"mounts_on": [...]` in its
`build()` result; it counts only when the two parts touch (gap ≤ 1 mm) and applies
transitively (a cover on the tray on the plate). Such a covered screw is a gate *note*
("remove pi_tray to service it"), given to the agent, not a conflict. Before this, a real
agent had to cut holes into its bought Pi model to clear the plate's deck screws under it,
and the visual review rightly rejected that every round: the two checks contradicted each
other. Agents that block a part's screws are told about `mounts_on` in the gate message.
`clearance` and `thin_wall` are not implemented (P1/P2). The same module provides
`neighbour_pairs(geoms, margin)` for the ghost-first proximity pass (§5.2.3).

Each conflict carries `type, part_a, part_b, volume_mm3, centroid, bbox, clash_mesh_url,
auto_resolvable, suggested_yielder`. The yielder follows §5.2.5; two locked-interface owners
clashing → no yielder, `auto_resolvable = false` (a human decides). The report is pushed to
the UI as `gate.report`.

`tool_access_blocked` and unresolved clashes produce **Proposal Cards**: an LLM-drafted
set of 2–3 concrete options (e.g. "Ø8 access hole in side_cover" vs "move holes −10 mm in X"),
each with the spec diff it would apply and its expected side effects. The human picks one;
the orchestrator applies it as a spec change (§5.3).

### 6.1 Engineering checks (advisory, decided 2026-12-07)

The gate answers "do the parts fit together?". Engineering checks answer "is this a good
product?": they look at the merged assembly and **never block a merge**. They run in the
background after every checkpoint (also at startup and after a reset; `AUTO_CHECKS`), so
`run.finished` is not delayed, and on demand with `POST /api/checks`. Code:
`app/cad/checks.py` (numpy on tessellated meshes, memoised per build cache key, so an
unchanged part costs nothing) and `app/agents/orchestrator/checks.py`.

| Check | How | Finding |
|---|---|---|
| Floating parts | contact graph (gap ≤ 0.3 mm, so a wheel on its axle counts) from the parts whose lowest point is on the ground | error per part |
| Stability | mass per part = volume × material density (`project.md`); CoG; support polygon = convex hull of mesh vertices within 0.5 mm of the ground; tip angle per hull edge = atan(distance to edge / CoG height), the smallest wins, with its direction (X forward, Y left) | error if the CoG is outside, warning below `min_tip_angle_deg` |
| Wall thickness | ~1200 area-weighted surface samples of each agent-owned part; a ray into the solid (Möller–Trumbore) measures the wall | warning below `min_wall_mm`, at the thinnest point, with the share of the surface |
| Overhangs | for printed materials (`pla`, `petg`, …, or `process: fdm/sla/sls`): downward faces steeper than `max_overhang_deg`, not on the build plate, in each of six orientations; the best one is reported | warning above `overhang_warn_mm2` |

Template parts are only used for floating and stability (they are not ours to change).
Limits: `min_wall_mm` and an optional `checks:` block in `project.md`
(`min_tip_angle_deg` 15, `max_overhang_deg` 45, `overhang_warn_mm2` 50).

Each `Finding` has `check, severity, part, title, detail, location, value, limit,
fix_prompt`. The report (`ChecksResult`: findings, `MassProperties` with the support
polygon and tip angle, the commit it checked) arrives as `checks.report`; the bus replays
the last one to new clients. The UI lists findings in the sidebar, draws a badge at each
location, the CoG with a drop line and the support polygon on the ground. **Fix** puts the
finding's `fix_prompt` into the request box for the human to review and send.

**Agents get the checks too.** When `build_and_check` passes, the worker's result also lists
the findings for its own part (`part_checks`: floating, walls, overhangs, and the assembly
falling over), each with its location and suggested fix, and the prompt asks the agent to
fix what it can in one more step and explain what it leaves. The part is merge-ready either
way. After three reports the result tells the agent to stop and explain, so it cannot
loop. Checks run one at a time (a lock): OCCT stores tessellations on the shared shapes, and
parallel agents meshing the same part crash. In the scripted demo the Pi 5 agent is told
its standoffs are 1.9 mm and thickens them (`pi5_mount_v3`).

### 6.2 Visual review: does it make sense and look natural? (decided 2026-12-07)

Numbers cannot tell whether a camera faces the right way or a bracket looks like an
afterthought. Agents therefore get a **visual review** of their own part, at most two per
agent per run. The worker tool `visual_review()` asks for one. **Finishing triggers it**: when
an agent stops with a passing part that was not reviewed, or that changed after a review that
found issues, the orchestrator runs the review (`before_finish`). If there are findings, it
sends them to the agent as one more message, and the agent continues. This was added after
a real run in which the agent skipped the optional review "to save effort" and left a part
full of local patches.

1. **Render** (`app/cad/render.py`): a numpy rasteriser over the meshes the engineering
   checks already make. It uses orthographic views, a depth buffer, Lambert shading and outlines
   at silhouettes, part borders and creases, with 1.5× supersampling. No GPU, X server or
   new dependency, so it is identical locally, in CI and in Docker (VTK needs a display).
   `review_sheet` is one 1024 × 768 PNG with four numbered views: (1) the whole assembly,
   (2-4) front-right, back-left and top close-ups of the part. The part is in its agent's
   colour and everything else is grey. About 3.5 s for the demo rover.
2. **Judge** (`app/vision/review.py`): the vision model gets the sheet, the task, the brief,
   the assembly summary, the part's engineering findings, **the part's script** (its
   docstring lists each feature and its purpose) and **the gate failures the agent met** (so
   it can tell a forced feature from a pointless one). It looks first for unnecessary or
   unnatural features: leftovers, stubs, duplicate bosses, holes broken out of an edge,
   notches and D-cuts that patch a conflict locally. When it finds a pile of local patches,
   it proposes a simpler layout instead. Bought components carried by the part are drawn
   dark. It answers `looks_good |
   needs_changes`, a one-line summary and at most four issues, each `major | minor` with
   the view number and a build123d-level suggestion. It is told to judge only what it sees
   and not to invent problems.
3. **Pin** (`ReviewSheet.locate`): each finding has a short title (at most 6 words) and the
   point in its view where the issue is. The renderer kept each view's camera and depth
   buffer, so that point becomes a 3D pin on the part (snapped to the nearest surface of
   the part within 8 % of the view). The saved image gets numbered pins (red major, amber
   minor; the model saw the clean one), the viewer shows the same numbers in 3D for the
   selected agent and for agents waiting for a sign-off, and the agent reads "#1 … near
   [x, y, z] mm". Human and AI point at the same spots instead of describing them.
4. **Feed back**: the agent gets the critique as text, so it works with any provider. It is
   told to fix real issues and build again, and that it may ignore a point that contradicts
   its task or the interfaces if it says why: the review sees only pixels, and a hidden
   feature can look missing. The UI gets `agent.review` (sheet URL, verdict, findings,
   round). The agent card shows the verdict and a thumbnail, and clicking it opens the sheet
   with the critique.

The worker prompt has matching **design rules**: every feature needs a stated purpose; prefer
the simplest form; after two gate failures in the same area, change the layout instead of
patching; delete leftovers before finishing; model carried items (boards, batteries,
cameras) as `components`. The run and plan planners give intent and limits rather than exact
outlines, and name the bought items a part carries.

**Open major issues need the human's sign-off, one click per pin.** When the agent wants to finish and its last
review still has major findings (it left them, or it has no reviews left), it waits
(`waiting_human`) and the UI shows a card in "Needs your attention" (`agent.signoff_required`:
the pinned sheet, the open majors as numbered titles, which version was reviewed). Users do not
want to read reports or write notes, so each pin gets **Fix** (as the review suggests),
**Fine** (the review is wrong or it does not matter) or **Other…** (a few words). All Fine =
merge; otherwise the orchestrator writes the agent's message from the answers ("#1 …: fix it
as the review suggests"). Points marked Fine are passed to later reviews as dismissed, so they
are not raised again. **Merge as is** accepts with the points left open (they go into the
checkpoint commit message). Sending back grants one more review. A message to the waiting agent
counts as sending it back; Stop withdraws the question. `agent.signoff_resolved` closes it.
A review never fails a part by itself, because it can be wrong (a feature hidden in one view).
The card also shows the agent's latest message, so the human sees when the agent says a
finding cannot be fixed on its side. A send-back needs a finding to fix or a note (otherwise the
agent gets the same instruction again and can only repeat itself). The reviewer is told how the gate treats
screws (bit + driver, `mounts_on`) so it suggests fixes the agent can make, and that any cut
in a bought component is a major issue.

Otherwise advisory like §6.1: the gate decides merging. With Claude Opus a review takes about 30 s.
In a trial it called a backwards-facing camera a major issue. The scripted demo reviews
the Pi 5 mount and the camera bracket (a minor note on the gussets, which the agent leaves
and explains). Setting: `VISUAL_REVIEW` (off in the tests).

---

## 7. Observability model

The UI must answer four questions for each agent at a glance: **where, what now, aiming for,
how it's going.**

### 7.1 Event schema (WebSocket)

```json
{
  "type": "agent.update",
  "ts": "2026-12-05T07:00:00Z",
  "run_id": "r_0012",
  "agent_id": "lidar",
  "part": "lidar_mount",
  "color": "#3B82F6",
  "status": "repairing",
  "step": "Shrinking base flange by 3 mm to clear side_cover",
  "plan": [
    {"text": "Base plate on M3 holes", "state": "done"},
    {"text": "Standoff pillars", "state": "done"},
    {"text": "Resolve clash with side_cover", "state": "active"}
  ],
  "focus": {"bbox": {"min": [30,-35,40], "max": [90,35,75]}, "feature": "base_flange"},
  "assets": {"ghost": "/assets/r_0012/lidar/ghost.glb", "current": "/assets/r_0012/lidar/solid.glb"},
  "commit": "a1b2c3d"
}
```

Every event carries the envelope `type, seq, ts, run_id` (`seq` is monotonic per server
process; `run_id` is null outside a run). Event types (contract v0.1, `app/models/events.py`):
`run.started`, `run.finished`, `agent.update`, `agent.interrupted`, `gate.report`,
`assembly.updated` (the merged assembly changed: initial load, merge, revert — replaces the
viewer's base layer), `spec.changed`, `checkpoint.created`, `intent.parsed` (§8),
`brief.updated` (§5.4), `plan.updated` (§5.5), `checks.report` (§6.1), `agent.review`,
`agent.signoff_required` / `agent.signoff_resolved` (§6.2), `log` (raw
trajectory line, for the expandable log). `proposal.created` / `proposal.resolved` belong to
M7 and are not in the contract yet. The backend always sends every field (nulls included).

Status set: `planning → ghosting → modelling → building → verifying → repairing →
waiting_human → merged | failed | cancelled`.

### 7.2 Visual layers in the viewport
- **Assembly** (merged state): opaque, neutral.
- **Agent working copies**: each part drawn in its agent colour; other parts dimmed while an
  agent card is hovered.
- **Focus**: pulsing outline of the focus bbox / named feature, plus a floating 3D label
  (`[lidar] shrinking flange`).
- **Ghost**: translucent wireframe of the goal shape; the solid visibly converges into it.
- **Clashes**: red clash mesh + marker at centroid, clickable → conflict details.
- **Keep-outs / tool clearances**: toggleable translucent volumes.

### 7.3 Panels
- **AgentBoard**: one card per agent — colour, part, status, plan checklist, last step,
  retry count; click → drill-down.
- **Drill-down**: isolated part view with ghost vs current overlay, plan, diff of its script
  since run start, the spec notes it depends on, and its trajectory log.
- **Proposals**: pending cards with option buttons.
- **Timeline**: checkpoints with thumbnails; revert / branch / compare.

### 7.4 Frontend–backend contract
The frontend and backend are built by different people in parallel, so their interface is
fixed early (milestone M0.5) and changed only by a PR that updates both sides.

- **Source of truth:** Pydantic models in `backend/app/models/`. `scripts/export_contract.py`
  exports their JSON Schema to `contract/schema.json` and generates `frontend/src/contract.ts`
  from it (json-schema-to-typescript). Both are checked in; a test fails if `schema.json` is
  stale, and `export_contract.py --check` also checks the TS file.
- **Endpoints (initial):**

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | Status, mock/real mode, runout on/off |
| `WS` | `/ws/events` | Event stream (§7.1); on connect, the current state is replayed |
| `GET` | `/api/assembly` | Current merged assembly: part list, GLB URLs, last gate report |
| `POST` | `/api/runs` | Start a run: `{prompt, annotation?: Annotation, references?}`; the prompt may be empty when a sketch is sent |
| `POST` | `/api/runs/{id}/cancel` | Cancel a run |
| `POST` | `/api/intent` | Annotation (§8) → IntentSpec, without starting a run |
| `GET` | `/api/plan` | The development plan with progress, `stale`, `running_stage`, `next_stage` (§5.5) |
| `POST` | `/api/plan/chat`, `/api/plan/confirm` | Talk to the plan agent; confirm its draft |
| `POST` | `/api/plan/stages/{id}/run` | Run one stage as a normal run |
| `GET` | `/assets/...` | GLB / STL / PNG files produced by the runner |

Status codes: `POST /api/runs` → 202 `{run_id}`; a request without a sketch sent while a
run is active joins that run (same `run_id`) or answers 409; a sketch during a run → 409 (it
was drawn on the assembly as it was). No LLM configured → 501 (runs, and `/api/intent`
unless the keyword parser is on). Unknown request fields → 422. Errors are `{detail: string}`. CORS allows the Vite
dev server (`localhost:5173`).

- **Units and frames:** see §7.5. Every coordinate in the API and events is in the
  backend frame (mm, Z-up).

### 7.5 Coordinate frames and GLB convention

**Backend frame (the "design frame")** — used by build123d scripts, spec notes, the gate, and
every coordinate in the API and events (bboxes, centroids, `focus`, raycast `hits`):
millimetres, right-handed, **Z-up, X-forward, Y-left**, origin = chassis bottom centre.

**GLB files are standard glTF 2.0: metres, Y-up.** This lets any glTF viewer (Windows 3D
Viewer, gltf-viewer, Blender) show them the right way up at the right size, which helps
debugging. The mapping is fixed:

```
design (x, y, z) [mm]  →  glTF (X, Y, Z) [m] = (x, z, −y) / 1000
glTF (X, Y, Z) [m]     →  design (x, y, z) [mm] = (X, −Z, Y) · 1000
```

So design +X (forward) = glTF +X, design +Z (up) = glTF +Y, design +Y (left) = glTF −Z.

**Materials:** each part note names a `material` from `project.md` `materials` (colour,
metallic, roughness, density); the exporter writes it as a glTF PBR material on the
`<part>__solid` node, and the runner uses its density for `mass_g`. Overlay nodes (ghost,
keep-outs, tool clearances) carry no material; the viewer styles them.

**Tessellation:** display meshes use 0.1 mm chordal / 0.25 rad angular tolerance; any mesh
stored in a shape (e.g. from `.brep`) is discarded first, because OCCT never re-meshes coarser
than an existing triangulation.

**Backend export rule:** the runner tessellates each solid, applies the mapping above to the
vertices, and writes the GLB with trimesh. All placement is baked into the vertices; every
node has an identity transform. Every mesh carries `NORMAL` attributes (without them three.js
renders lit materials black); normals are sharp across B-rep face boundaries and smooth
within a face. We do **not** use build123d's `export_gltf`: verified on
2026-12-05 (build123d 0.10 with OCCT 7.8, and with OCCT 8.0) that it rotates the mesh to Y-up but writes the part's
`Location` translation still in Z-up, so a part built with `Pos(100, 0, 50)` lands at the
wrong place.

**Viewer rule (frontend):** the three.js scene's **world frame is the design frame**. All
loaded GLBs go under one root group that undoes the mapping:

```tsx
// rotation +90° about X turns glTF Y-up into Z-up; scale converts m → mm
<group rotation={[Math.PI / 2, 0, 0]} scale={1000}>{/* all GLB content */}</group>
// camera.up = (0, 0, 1); OrbitControls work in world (mm) units
```

Consequences: raycast `intersection.point` is already in design-frame mm and is sent as is;
`focus.bbox`, clash centroids and labels from events are placed directly in world
coordinates (outside the root group), with no conversion. Camera near/far must suit mm
(e.g. near 1, far 20 000).

**Part IDs** are snake_case and never contain a double underscore:
`^[a-z][a-z0-9]*(_[a-z0-9]+)*$` (e.g. `lidar_mount`).

**Node naming in GLBs** uses `__` as the separator: `<part>__solid`, `<part>__ghost`,
`<part>__keepout_<i>`, `<part>__tool_clearance_<i>`, `<part>__feature_<name>`. The frontend
gets the part ID with `name.split("__")[0]`. Clash meshes are separate files named
`clash__<part_a>__<part_b>.glb` with one node `clash__<part_a>__<part_b>`.
(`/`, `.`, `:`, `[`, `]` must not be used: three.js's GLTFLoader strips them from node
names — `probe/solid` arrives as `probesolid`. Verified with three.js 0.170 on 2026-12-05.)

**Check:** `backend/scripts/check_install.py` exports a 10×20×30 mm box `probe__solid`
centred at (100, 0, 50) mm; in the viewer its world-space bounding box must be
x 95..105, y −10..10, z 35..65. Verified with the three.js GLTFLoader in Node: exact match.

---

## 8. Multimodal instructions

**This is the core of the demo** (decided 2026-12-05): the user modifies the 3D model by
drawing on captured images from **several viewpoints** and attaching **natural-language
notes** to those drawings. Annotations can **add new parts and edit existing ones**.

1. User orbits to a view and clicks **Capture**; the frame is frozen and added to a strip of
   captured views. Any number of views can be captured; the user switches between them.
2. User places **numbered callouts** (①②③). Each callout has its own note ("LiDAR mount
   here", "4 vent slots like this", "move this 10 mm forward"). Strokes (circle / line /
   freeform) drawn on **any** view are assigned to the active callout, so one callout can
   mark the same feature from the front and the side. An optional overall prompt applies to
   the whole request.
3. **Frontend raycasts every stroke pixel** (subsampled) into the scene → hit points in world
   coordinates + hit part names + surface normals. Hits from different views are already in
   the same design frame, so they combine without any image matching. This makes "where"
   deterministic instead of asking a model to guess 3D coordinates from an image.
4. Payload (contract 0.9.0, `Annotation` in `app/models/intent.py`; at most 6 views and 9
   callouts, images as PNG/JPEG data URLs):
   ```
   POST /api/runs {prompt: "", annotation: {
     views: [{view_id, camera {position, target, up, fov, viewport}, base_png, annotated_png}],
     callouts: [{id: 1, note: "LiDAR mount here",
                 strokes: [{view_id, kind: circle|line|freeform, pixels,
                            hits: [{point, normal, part}]}]}]}}
   ```
5. The run reads the sketch first (`read_sketch` in `orchestrator/runs.py`). The server
   computes each callout's **region** (bbox of its hits over all views), **hit parts** and
   mean normal (`app/vision/geometry.py`). The **vision model** (`app/vision/intent.py`, via
   `llm.structured(images=…)` on OpenAI or Anthropic) gets the annotated views, the notes,
   that per-callout summary, the brief and the part list, and returns one entry **per
   callout**: **action** (`add_part | edit_part | move | resize | remove_feature`), feature
   (`mount | vent_slots | hole | cover | boss | …`), the shape (e.g. "4 parallel slots,
   ~3 mm × 25 mm"), target parts, a new part id for `add_part`, and open questions. Region
   and hit parts are always the server's; unknown part ids are dropped, and an `add_part`
   that names an existing part becomes an edit. `LLM_PROVIDER=mock` or `MOCK_INTENT=true`
   use keyword rules instead (`app/vision/mock_intent.py`).
6. The run emits `intent.parsed`. **Open questions stop it before the design review**
   (`run.finished` cancelled, "Not modelled: the sketch needs clarification"): a callout
   that touches no part always asks. The UI keeps the sketch, the user fixes it and sends
   again. Otherwise the callouts become the request text for the design review (§5.4) and
   the planner, which makes the tasks (`add_part` → a new part and agent; the other actions
   → an edit of the target part). **Workers get only their own callouts as text** (note,
   action, shape, region, parts; `Orchestrator.sketch_text`), never the images.

What the deterministic gate can and cannot judge here: it enforces geometry rules (no
clash, keep-outs, contracts, tool access), but not whether the result matches the user's
intent. The visual review (§6.2) covers part of that: the agent's rendered part is judged
against its task and the brief. Comparing the result with the original sketch is not done yet.

---

## 9. History, revert, variants

- The design repo's `main` gets a **checkpoint commit** per merged run and per accepted user
  action, tagged `cp/<n>` with a thumbnail and summary in the commit message trailer.
- **Revert** = create a new commit restoring the tree of `cp/<n>` (history is never
  rewritten), then rebuild and broadcast. Running agents are cancelled first.
- **Variants**: "make a truss version and a box version" → orchestrator creates
  `variant/<name>` branches from the same checkpoint and runs each with its own agents.
  Compare view: two synchronised viewports + metrics table (mass, volume, bbox, part count,
  gate warnings). **Adopt** merges the chosen branch into `main`.

---

## 10. Datasheet ingestion (stretch)

`get_component(part_number)` tool: web search → fetch datasheet PDF → the vision model extracts
outline, mounting-hole pattern, thread size, connector positions as JSON with page citations
→ a worker generates `parts/cots_<name>.py` (simplified body + exact holes + keep-out for
connectors) and a spec note linking the source URL. Cached in `workspace/spec/components/`.

---

## 11. Demo scenario (≈4 min)

1. Start: chassis base (deck, wheel mounts, M3 holes) visible.
2. User circles the front of the deck: "LiDAR mount here"; draws slits on the side: "vented
   cover like this"; points at the rear: "battery box". Submit.
3. Three agents appear with colours; ghosts pop in within seconds; solids grow into ghosts.
4. The LiDAR mount flange and the side cover clash → red mesh, gate blocks merge,
   lidar agent shows `repairing` with "shrinking flange 3 mm", gate turns green.
5. The cover blocks screwdriver access to an M3 screw → Proposal Card; user picks
   "add Ø8 access hole".
6. User changes the deck hole pattern mid-run → only lidar + cover agents get interrupted
   and re-plan; battery agent keeps going.
7. Timeline: revert to before step 6, then show a variant comparison.

---

## 12. Configuration

`.env`: see [`.env.example`](../.env.example), which lists every setting with a comment.

### 12.1 Development environment (WSL2)

| Item | Value |
|---|---|
| Host | Windows 11, RTX 4050 Laptop GPU |
| Linux | WSL2 Ubuntu 24.04 |
| Repo location | `~/cad-factory` (Linux filesystem — never `/mnt/c/...`, which is slow and breaks file watching) |
| Editor | VS Code with the WSL extension; Claude Code runs inside WSL |
| GPU | Windows NVIDIA driver only (do **not** install a Linux driver in WSL); CUDA toolkit inside WSL only if runout requires it |
| Toolchain in WSL | uv (Python 3.12), Node 22 via nvm (frontend; Ubuntu's Node 18 is too old for Vite), Git, Claude Code |
| Ports | backend `:8000`, frontend `:5173`, opened from the Windows browser at `http://localhost:<port>` |
| Services bound to | `127.0.0.1` only |

### 12.2 runout under WSL (verified 2026-12-05)
- `uv pip install "runout[boolean,step]"` (~35 s) pulls `warp-lang` and `manifold3d`; it has
  its own STEP reader, so it doesn't depend on OCP.
- Warp finds CUDA only if `/usr/lib/wsl/lib` is on `LD_LIBRARY_PATH`; a sourced ROS
  environment overrides it. The backend prepends it when it starts the runout subprocess.
- runout treats each input file as one part (a multi-body STEP is one part), so the runner
  exports one mesh file per part for it. Install with `uv sync --extra runout`; a plain
  `uv sync` removes it again.
- The first run JIT-compiles kernels (60–80 s, cached in `~/.cache/warp`); later checks take
  ~2 s per CLI call. The backend warms the cache at startup when `RUNOUT_ENABLED=true`.
- On small parts CPU and GPU are equally fast; the GPU only helps on dense meshes.
- runout works on tessellated meshes, so parts that touch at an interface may show a tiny
  negative clearance; contact within the tessellation tolerance is not treated as a clash.

### 12.3 Mock mode
`LLM_PROVIDER=mock` runs scripted worker trajectories (`app/agents/demo/`, the RC-car demo,
including a design-review conflict) through the same orchestrator, gate and event bus, so
the full UI can be built, tested and demoed without API calls; it includes a scripted sketch
step ("Cut vent slots here" on the Pi 5 mount). (The M0.5 fixture replay was
removed in contract 0.8.0.)

---

## 13. Risks

| Risk | Mitigation |
|---|---|
| OCP / build123d install problems | Linux wheels on Python 3.12 via uv; verified in M0 before anything else. |
| Agents write broken build123d | Few-shot part templates, `lib/` helpers, build error fed back verbatim, 3 attempts. |
| Slow builds stall the UI | Per-part build cache keyed by file hash + spec rev; build parts in subprocesses in parallel. |
| runout on machines without CUDA | runout is opt-in and runs on CPU; OCCT is the default gate (§12.2). |
| Frontend and backend drift apart | Shared contract with generated types (§7.4); a test fails when the generated files are stale. |
| Headless rendering in WSL (PNG thumbnails, vision QA) | Resolved (2026-12-07): our own numpy rasteriser (`app/cad/render.py`, §6.2). VTK needs an X server; agentcad renders one STEP without per-part colours. |
| Vision model returns wrong 3D placement | Placement comes from raycast hits; the model only labels intent. |
| LLM latency in a live demo | Mock mode as a fallback; pre-warmed demo run recorded as a checkpoint. |
| Repo accidentally placed on `/mnt/c` | Backend refuses to start if the workspace path is under `/mnt/`. |
