/* Generated from contract/schema.json by backend/scripts/export_contract.py.
 * Contract version 0.14.0. Do not edit by hand. */

/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "Event".
 */
export type Event =
  | RunStarted
  | RunFinished
  | AgentUpdate
  | AgentInterrupted
  | GateReport
  | AssemblyUpdated
  | SpecChanged
  | CheckpointCreated
  | IntentParsed
  | AgentTool
  | AgentThought
  | AgentCode
  | AgentDiff
  | AgentBuild
  | AgentReview
  | AgentSignoffRequired
  | AgentSignoffResolved
  | ProposalCreated
  | AgentMessage
  | ReviewRequired
  | ReviewNoted
  | ReviewResolved
  | BriefUpdated
  | PlanUpdated
  | ChecksReport
  | LogEvent;
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "RunOutcome".
 */
export type RunOutcome = "succeeded" | "failed" | "cancelled";
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentStatus".
 */
export type AgentStatus =
  | "planning"
  | "ghosting"
  | "modelling"
  | "building"
  | "verifying"
  | "repairing"
  | "waiting_human"
  | "merged"
  | "failed"
  | "cancelled";
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "PlanItemState".
 */
export type PlanItemState = "pending" | "active" | "done" | "failed";
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "GateScope".
 */
export type GateScope = "ghost" | "integration" | "final";
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "ConflictType".
 */
export type ConflictType =
  | "build_error"
  | "solid_clash"
  | "keepout_violation"
  | "clearance"
  | "tool_access_blocked"
  | "thin_wall"
  | "contract_mismatch";
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "Severity".
 */
export type Severity = "error" | "warning";
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "IntentAction".
 */
export type IntentAction = "add_part" | "edit_part" | "move" | "resize" | "remove_feature";
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "FeatureKind".
 */
export type FeatureKind = "mount" | "vent_slots" | "hole" | "cover" | "boss" | "box" | "bracket" | "other";
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "ToolStatus".
 */
export type ToolStatus = "started" | "ok" | "error";
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "CodeStatus".
 */
export type CodeStatus = "typing" | "saved";
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "VisualVerdict".
 */
export type VisualVerdict = "looks_good" | "needs_changes";
export type StageStatus = "todo" | "done" | "failed";
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "CheckKind".
 */
export type CheckKind = "floating" | "stability" | "wall_thickness" | "overhang";
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "FindingSeverity".
 */
export type FindingSeverity = "error" | "warning" | "info";
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "StrokeKind".
 */
export type StrokeKind = "circle" | "line" | "freeform";
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "StageStatus".
 */
export type StageStatus1 = "todo" | "done" | "failed";

/**
 * Root that pulls every contract type into one schema; not sent over the wire.
 */
export interface CadFactoryContract {
  event: Event;
  health: Health;
  assembly_state: AssemblyState;
  agent_message_request: AgentMessageRequest;
  agent_undo_request: AgentUndoRequest;
  agent_signoff_request: AgentSignoffRequest;
  agent_control_response: AgentControlResponse;
  run_history: RunHistory;
  brief_state: BriefState;
  brief_chat_request: BriefChatRequest;
  brief_chat_response: BriefChatResponse;
  brief_confirm_request: BriefConfirmRequest;
  review_decision_request: ReviewDecisionRequest;
  agent_session_list: AgentSessionList;
  continue_request: ContinueRequest;
  checkpoint_list: CheckpointList;
  reset_request: ResetRequest;
  create_run_request: CreateRunRequest;
  create_run_response: CreateRunResponse;
  feature_ref: FeatureRef;
  pick_request: PickRequest;
  intent_request: IntentRequest;
  intent_response: IntentResponse;
  intent_spec: IntentSpec;
  annotation: Annotation;
  plan_state: PlanState;
  plan_chat_request: PlanChatRequest;
  plan_chat_response: PlanChatResponse;
  plan_confirm_request: PlanConfirmRequest;
  checks_result: ChecksResult;
  error_response: ErrorResponse;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "RunStarted".
 */
export interface RunStarted {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "run.started";
  prompt: string;
  agents: AgentInfo[];
  /**
   * Design-repo commit the run forks from
   */
  base_commit: string | null;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentInfo".
 */
export interface AgentInfo {
  agent_id: string;
  /**
   * snake_case part ID without double underscores (DESIGN §7.5)
   */
  part: string;
  color: string;
  task: string;
  /**
   * Part that must be finished first
   */
  after: string | null;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "RunFinished".
 */
export interface RunFinished {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "run.finished";
  outcome: RunOutcome;
  summary: string;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentUpdate".
 */
export interface AgentUpdate {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "agent.update";
  agent_id: string;
  /**
   * snake_case part ID without double underscores (DESIGN §7.5)
   */
  part: string;
  color: string;
  status: AgentStatus;
  /**
   * One line: what the agent is doing right now
   */
  step: string;
  plan: PlanItem[];
  focus: Focus | null;
  assets: AgentAssets;
  commit: string | null;
  /**
   * Build/repair attempt number
   */
  attempt: number;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "PlanItem".
 */
export interface PlanItem {
  text: string;
  state: PlanItemState;
}
/**
 * Where the agent is working now. ``bbox`` is in world (design-frame) coordinates.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "Focus".
 */
export interface Focus {
  bbox: BBox | null;
  /**
   * Named feature, e.g. 'base_flange'
   */
  feature: string | null;
  /**
   * Short text for the floating 3D label
   */
  label: string | null;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "BBox".
 */
export interface BBox {
  /**
   * [x, y, z] in mm
   *
   * @minItems 3
   * @maxItems 3
   */
  min: [number, number, number];
  /**
   * [x, y, z] in mm
   *
   * @minItems 3
   * @maxItems 3
   */
  max: [number, number, number];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentAssets".
 */
export interface AgentAssets {
  /**
   * GLB with node <part>__ghost
   */
  ghost: string | null;
  /**
   * GLB with node <part>__solid
   */
  current: string | null;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentInterrupted".
 */
export interface AgentInterrupted {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "agent.interrupted";
  agent_id: string;
  reason: string;
  changes: SpecFieldChange[];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "SpecFieldChange".
 */
export interface SpecFieldChange {
  note: string;
  /**
   * Dotted path inside the note's frontmatter
   */
  field: string;
  old: {
    [k: string]: unknown;
  };
  new: {
    [k: string]: unknown;
  };
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "GateReport".
 */
export interface GateReport {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "gate.report";
  /**
   * Agent whose check this is (None: final)
   */
  agent_id: string | null;
  /**
   * Code version that was checked
   */
  version_id: string | null;
  report_id: string;
  scope: GateScope;
  passed: boolean;
  engine: "occt" | "runout";
  parts: string[];
  conflicts: Conflict[];
  duration_ms: number;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "Conflict".
 */
export interface Conflict {
  id: string;
  type: ConflictType;
  severity: Severity;
  /**
   * snake_case part ID without double underscores (DESIGN §7.5)
   */
  part_a: string;
  part_b: string | null;
  message: string;
  volume_mm3: number | null;
  centroid: [number, number, number] | null;
  bbox: BBox | null;
  /**
   * GLB, node clash__<a>__<b>
   */
  clash_mesh_url: string | null;
  auto_resolvable: boolean;
  suggested_yielder: string | null;
}
/**
 * The merged assembly changed (initial load, merge, revert). Replaces the viewer's base.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AssemblyUpdated".
 */
export interface AssemblyUpdated {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "assembly.updated";
  commit: string | null;
  /**
   * Single GLB with all parts
   */
  assembly_url: string | null;
  parts: PartInfo[];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "PartInfo".
 */
export interface PartInfo {
  /**
   * snake_case part ID without double underscores (DESIGN §7.5)
   */
  part: string;
  owner: string | ("user" | "template");
  /**
   * URL path served by the backend, e.g. /assets/...
   */
  glb_url: string;
  bbox: BBox;
  volume_mm3: number;
  mass_g: number | null;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "SpecChanged".
 */
export interface SpecChanged {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "spec.changed";
  changes: SpecFieldChange[];
  affected_parts: string[];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "CheckpointCreated".
 */
export interface CheckpointCreated {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "checkpoint.created";
  /**
   * Agent versions merged into this checkpoint
   */
  merged: MergedVersion[];
  checkpoint_id: string;
  commit: string;
  summary: string;
  thumbnail_url: string | null;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "MergedVersion".
 */
export interface MergedVersion {
  agent_id: string;
  /**
   * snake_case part ID without double underscores (DESIGN §7.5)
   */
  part: string;
  version_id: string | null;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "IntentParsed".
 */
export interface IntentParsed {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "intent.parsed";
  intent: IntentSpec;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "IntentSpec".
 */
export interface IntentSpec {
  summary: string;
  callouts: CalloutIntent[];
  /**
   * Non-empty: the run stops and asks instead of guessing
   */
  open_questions: string[];
}
/**
 * What one callout asks for. ``region`` and the hit parts come from the raycast hits,
 * never from the model.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "CalloutIntent".
 */
export interface CalloutIntent {
  /**
   * Callout number
   */
  callout: number;
  /**
   * The user's note, unchanged
   */
  note: string;
  action: IntentAction;
  feature: FeatureKind;
  /**
   * e.g. '4 parallel slots, ~3 mm x 25 mm'
   */
  shape_description: string;
  /**
   * Existing parts it refers to
   */
  target_parts: string[];
  /**
   * Suggested id when action is add_part
   */
  new_part_id: string | null;
  /**
   * Bounding box of the callout's hits, all views
   */
  region: BBox | null;
  /**
   * Parts the strokes touched
   */
  hit_parts: string[];
}
/**
 * One tool call of an agent (timeline chip). ``started`` then ``ok``/``error``.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentTool".
 */
export interface AgentTool {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "agent.tool";
  agent_id: string;
  /**
   * snake_case part ID without double underscores (DESIGN §7.5)
   */
  part: string;
  call_id: string;
  tool: string;
  status: ToolStatus;
  /**
   * Agent's code version when called
   */
  version_id: string | null;
  /**
   * Short human-readable args (started) or result (done)
   */
  summary: string;
  duration_ms: number | null;
}
/**
 * Streaming narration / reasoning summary. Same ``thought_id`` = replace the text.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentThought".
 */
export interface AgentThought {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "agent.thought";
  agent_id: string;
  /**
   * snake_case part ID without double underscores (DESIGN §7.5)
   */
  part: string;
  thought_id: string;
  kind: "reasoning" | "message";
  text: string;
  done: boolean;
}
/**
 * The agent's part script, live. ``version`` increments on every save.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentCode".
 */
export interface AgentCode {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "agent.code";
  agent_id: string;
  /**
   * snake_case part ID without double underscores (DESIGN §7.5)
   */
  part: string;
  path: string;
  status: CodeStatus;
  version: number;
  content: string;
  /**
   * Unified diff vs the previous saved version
   */
  diff: string | null;
  /**
   * Unique id of a saved version
   */
  version_id: string | null;
  /**
   * Version this one was derived from; None = the run's base. An undo forks from the restored one.
   */
  parent_id: string | null;
}
/**
 * Geometry change between two consecutive builds of the agent's part (3D highlight).
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentDiff".
 */
export interface AgentDiff {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "agent.diff";
  agent_id: string;
  /**
   * snake_case part ID without double underscores (DESIGN §7.5)
   */
  part: string;
  /**
   * GLB, node <part>__added
   */
  added_url: string | null;
  /**
   * GLB, node <part>__removed
   */
  removed_url: string | null;
  added_mm3: number;
  removed_mm3: number;
  bbox: BBox | null;
  version_id: string | null;
}
/**
 * A build of one code version (preview after a save, or a check). Carries the GLB, so
 * any version can be shown in 3D later (time travel).
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentBuild".
 */
export interface AgentBuild {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "agent.build";
  agent_id: string;
  /**
   * snake_case part ID without double underscores (DESIGN §7.5)
   */
  part: string;
  version_id: string | null;
  kind: "preview" | "check";
  ok: boolean;
  message: string;
  build_s: number | null;
  glb_url: string | null;
  ghost_url: string | null;
}
/**
 * A vision model looked at the agent's part in its assembly (DESIGN §6.2); the agent got
 * the same critique as text.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentReview".
 */
export interface AgentReview {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "agent.review";
  agent_id: string;
  /**
   * snake_case part ID without double underscores (DESIGN §7.5)
   */
  part: string;
  version_id: string | null;
  /**
   * PNG: 4 views, the part in the agent's colour
   */
  image_url: string;
  verdict: VisualVerdict;
  summary: string;
  findings: ReviewFinding[];
  /**
   * 1 for the agent's first review in this run, then 2, ...
   */
  round: number;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "ReviewFinding".
 */
export interface ReviewFinding {
  /**
   * Its number in the review (the pin's label), from 1
   */
  n: number;
  severity: "major" | "minor";
  /**
   * A few words for the UI, e.g. 'Holes cut into the Pi'
   */
  title: string;
  /**
   * Which view of the sheet (1 = assembly, 2-4 = close-ups)
   */
  view: number;
  issue: string;
  suggestion: string;
  /**
   * Where it is on the part (mm, design frame); null if the reviewer gave no position or nothing was there
   */
  pin: [number, number, number] | null;
}
/**
 * The agent wants to finish, but its last visual review still has major issues: the agent
 * waits (status waiting_human) until the human accepts the part or sends it back.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentSignoffRequired".
 */
export interface AgentSignoffRequired {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "agent.signoff_required";
  agent_id: string;
  /**
   * snake_case part ID without double underscores (DESIGN §7.5)
   */
  part: string;
  version_id: string | null;
  /**
   * The version the review looked at (older if the agent edited since)
   */
  reviewed_version_id: string | null;
  /**
   * URL path served by the backend, e.g. /assets/...
   */
  image_url: string;
  summary: string;
  /**
   * The open major findings
   */
  findings: ReviewFinding[];
  round: number;
  /**
   * The agent's latest message: what it did and why it left the findings open
   */
  agent_note: string;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentSignoffResolved".
 */
export interface AgentSignoffResolved {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "agent.signoff_resolved";
  agent_id: string;
  decision: "accept" | "send_back" | "cancel";
  note: string;
  /**
   * e.g. '#1 fix', '#2 fine'
   */
  answers: string[];
}
/**
 * A suggested follow-up change the human can apply (runs ``prompt``) or dismiss.
 *
 * Raised when a change affects other parts: a part that touched an edited part no longer
 * fits (contact lost / clash), or the planner flagged a possible follow-up.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "ProposalCreated".
 */
export interface ProposalCreated {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "proposal.created";
  proposal_id: string;
  title: string;
  reason: string;
  parts: string[];
  /**
   * Natural-language request to run if the human applies it
   */
  prompt: string;
  source: "geometry" | "planner";
}
/**
 * The human intervened in a running agent: a message, an undo of its last edit, or a stop.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentMessage".
 */
export interface AgentMessage {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "agent.message";
  agent_id: string;
  /**
   * snake_case part ID without double underscores (DESIGN §7.5)
   */
  part: string;
  action: "message" | "undo" | "stop" | "continue";
  text: string;
  /**
   * Agent's code version at that moment
   */
  version_id: string | null;
}
/**
 * Design review against the product brief found a conflict: the run waits for the human.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "ReviewRequired".
 */
export interface ReviewRequired {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "review.required";
  review_id: string;
  request: string;
  verdict: "conflict";
  summary: string;
  conflicts: ReviewConflict[];
  alternatives: ReviewAlternative[];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "ReviewConflict".
 */
export interface ReviewConflict {
  principle_id: string;
  principle: string;
  explanation: string;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "ReviewAlternative".
 */
export interface ReviewAlternative {
  title: string;
  prompt: string;
}
/**
 * Non-blocking review result: a tension with a guideline; the run proceeds.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "ReviewNoted".
 */
export interface ReviewNoted {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "review.noted";
  request: string;
  summary: string;
  conflicts: ReviewConflict[];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "ReviewResolved".
 */
export interface ReviewResolved {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "review.resolved";
  review_id: string;
  decision: "alternative" | "proceed" | "cancel" | "edit_brief";
  /**
   * The request that is executed (empty if cancelled)
   */
  prompt: string;
}
/**
 * The product brief (design intent) was confirmed or changed.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "BriefUpdated".
 */
export interface BriefUpdated {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "brief.updated";
  rev: number;
  product: string;
  changes: string[];
}
/**
 * The development plan changed: confirmed, revised, or a stage started or finished.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "PlanUpdated".
 */
export interface PlanUpdated {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "plan.updated";
  state: PlanState;
  changes: string[];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "PlanState".
 */
export interface PlanState {
  exists: boolean;
  rev: number;
  /**
   * Brief revision the plan was made for
   */
  brief_rev: number;
  /**
   * The brief changed since: the plan should be revised
   */
  stale: boolean;
  /**
   * Stage the active run works on
   */
  running_stage: string | null;
  /**
   * First stage that can run now
   */
  next_stage: string | null;
  plan: DevPlan | null;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "DevPlan".
 */
export interface DevPlan {
  summary: string;
  stages: PlanStage[];
  off_plan: OffPlanRun[];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "PlanStage".
 */
export interface PlanStage {
  /**
   * S1, S2, ...
   */
  id: string;
  title: string;
  /**
   * What the product can do after this stage
   */
  goal: string;
  parts: PlanPart[];
  /**
   * Stage ids that must be done first
   */
  depends_on: string[];
  /**
   * Brief principle ids this stage serves (P1, ...)
   */
  principles: string[];
  /**
   * How to tell the stage is done
   */
  acceptance: string[];
  status: StageStatus;
  /**
   * The run that last worked on this stage
   */
  run_id: string | null;
  /**
   * Outcome of that run
   */
  result: string;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "PlanPart".
 */
export interface PlanPart {
  /**
   * Part id (snake_case); existing parts are edited
   */
  part: string;
  action: "add" | "edit";
  /**
   * What this stage does to the part
   */
  what: string;
}
/**
 * A change made outside the plan (a request or sketch); the plan agent takes it into
 * account when the plan is next revised.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "OffPlanRun".
 */
export interface OffPlanRun {
  run_id: string;
  request: string;
}
/**
 * Engineering checks on the merged assembly (advisory; DESIGN §6.1).
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "ChecksReport".
 */
export interface ChecksReport {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "checks.report";
  result: ChecksResult;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "ChecksResult".
 */
export interface ChecksResult {
  report_id: string;
  /**
   * Design repo commit that was checked
   */
  commit: string | null;
  parts: string[];
  findings: Finding[];
  mass: MassProperties | null;
  duration_ms: number;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "Finding".
 */
export interface Finding {
  /**
   * Stable per check and part, e.g. 'wall:top_cover'
   */
  id: string;
  check: CheckKind;
  severity: FindingSeverity;
  part: string | null;
  title: string;
  detail: string;
  /**
   * Where to put the marker
   */
  location: [number, number, number] | null;
  /**
   * Measured value (mm, °, mm²)
   */
  value: number | null;
  limit: number | null;
  /**
   * Request the human can send to fix it
   */
  fix_prompt: string | null;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "MassProperties".
 */
export interface MassProperties {
  total_mass_g: number;
  /**
   * Centre of gravity of the whole assembly
   *
   * @minItems 3
   * @maxItems 3
   */
  cog: [number, number, number];
  parts: PartMass[];
  /**
   * Convex hull of where the assembly touches the ground, counter-clockwise
   */
  support_polygon: [number, number, number][];
  ground_z: number;
  /**
   * Slope at which the assembly starts to tip; <= 0 means it falls over
   */
  tip_angle_deg: number | null;
  tip_direction: string | null;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "PartMass".
 */
export interface PartMass {
  /**
   * snake_case part ID without double underscores (DESIGN §7.5)
   */
  part: string;
  material: string;
  volume_cm3: number;
  mass_g: number;
  /**
   * [x, y, z] in mm
   *
   * @minItems 3
   * @maxItems 3
   */
  cog: [number, number, number];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "LogEvent".
 */
export interface LogEvent {
  /**
   * Monotonic per server process; replayed events keep theirs
   */
  seq: number;
  ts: string;
  run_id: string | null;
  type: "log";
  agent_id: string | null;
  level: "debug" | "info" | "warning" | "error";
  message: string;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "Health".
 */
export interface Health {
  status: "ok";
  contract_version: string;
  /**
   * False when no LLM is configured: POST /api/runs answers 501
   */
  agents_available: boolean;
  /**
   * Sketches are parsed by keyword rules, not a vision model
   */
  mock_intent: boolean;
  runout_enabled: boolean;
  /**
   * openai | anthropic | mock (scripted demo)
   */
  llm_provider: string;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AssemblyState".
 */
export interface AssemblyState {
  commit: string | null;
  assembly_url: string | null;
  parts: PartInfo[];
  last_report: GateReport | null;
  active_run_id: string | null;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentMessageRequest".
 */
export interface AgentMessageRequest {
  /**
   * Instruction for the running agent
   */
  text: string;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentUndoRequest".
 */
export interface AgentUndoRequest {
  /**
   * Optional reason, passed on to the agent
   */
  note?: string;
}
/**
 * One click per finding (DESIGN §6.2). Without ``decision`` it follows from the answers:
 * all fine = accept, otherwise send back.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentSignoffRequest".
 */
export interface AgentSignoffRequest {
  answers?: FindingAnswer[];
  /**
   * accept = merge with the open review issues; send_back = keep working
   */
  decision?: ("accept" | "send_back") | null;
  /**
   * Anything else for the agent
   */
  note?: string;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "FindingAnswer".
 */
export interface FindingAnswer {
  /**
   * The finding's number (its pin)
   */
  n: number;
  /**
   * fix = do what the review suggests; fine = the review is wrong or it does not matter; other = do what the note says
   */
  answer: "fix" | "fine" | "other";
  /**
   * Required for other
   */
  note?: string;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentControlResponse".
 */
export interface AgentControlResponse {
  agent_id: string;
  action: "message" | "undo" | "stop" | "continue" | "signoff";
  detail: string;
  /**
   * Set when a follow-up run was started
   */
  run_id: string | null;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "RunHistory".
 */
export interface RunHistory {
  /**
   * Newest first
   */
  runs: RunSummary[];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "RunSummary".
 */
export interface RunSummary {
  run_id: string;
  started: string | null;
  prompt: string;
  agents: {
    [k: string]: unknown;
  }[];
  outcome: string | null;
  summary: string | null;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "BriefState".
 */
export interface BriefState {
  exists: boolean;
  rev: number;
  brief: BriefDoc | null;
}
/**
 * The design intent agreed with the user (spec/brief.md).
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "BriefDoc".
 */
export interface BriefDoc {
  product: string;
  use_case: string;
  environment: string;
  users: string;
  manufacturing: string;
  priorities: string[];
  principles: BriefPrinciple[];
  assumptions: string[];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "BriefPrinciple".
 */
export interface BriefPrinciple {
  /**
   * P1, P2, ...
   */
  id: string;
  title: string;
  /**
   * Checkable design rule
   */
  rule: string;
  why: string;
  /**
   * critical = the review may pause a run; guideline = FYI only
   */
  severity: "critical" | "guideline";
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "BriefChatRequest".
 */
export interface BriefChatRequest {
  message: string;
  /**
   * Start a new chat (onboarding or a new edit)
   */
  restart?: boolean;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "BriefChatResponse".
 */
export interface BriefChatResponse {
  reply: string;
  questions: string[];
  draft: BriefDoc | null;
  /**
   * The draft is complete enough to confirm
   */
  ready: boolean;
  /**
   * When editing: what the draft changes
   */
  changes: string[];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "BriefConfirmRequest".
 */
export interface BriefConfirmRequest {
  brief: BriefDoc;
  changes?: string[];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "ReviewDecisionRequest".
 */
export interface ReviewDecisionRequest {
  decision: "alternative" | "proceed" | "cancel" | "edit_brief";
  /**
   * Index into the review's alternatives
   */
  alternative?: number | null;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentSessionList".
 */
export interface AgentSessionList {
  agents: AgentSessionInfo[];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "AgentSessionInfo".
 */
export interface AgentSessionInfo {
  agent_id: string;
  part: string;
  color: string;
  last_task: string;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "ContinueRequest".
 */
export interface ContinueRequest {
  /**
   * Follow-up instruction for a finished agent
   */
  text: string;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "CheckpointList".
 */
export interface CheckpointList {
  checkpoints: CheckpointInfo[];
  head: string;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "CheckpointInfo".
 */
export interface CheckpointInfo {
  /**
   * cp/<n>; cp/0 is the template robot
   */
  tag: string;
  commit: string;
  summary: string;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "ResetRequest".
 */
export interface ResetRequest {
  /**
   * Checkpoint tag to restore
   */
  checkpoint?: string;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "CreateRunRequest".
 */
export interface CreateRunRequest {
  /**
   * May be empty when a sketch is sent
   */
  prompt?: string;
  /**
   * Sketch on the view: the run parses it first (intent.parsed)
   */
  annotation?: Annotation | null;
  /**
   * Features picked in pick mode, cited in the prompt
   */
  references?: FeatureRef[];
}
/**
 * A sketch request: several captured views and numbered callouts (DESIGN §8).
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "Annotation".
 */
export interface Annotation {
  /**
   * @minItems 1
   * @maxItems 6
   */
  views:
    | [SketchView]
    | [SketchView, SketchView]
    | [SketchView, SketchView, SketchView]
    | [SketchView, SketchView, SketchView, SketchView]
    | [SketchView, SketchView, SketchView, SketchView, SketchView]
    | [SketchView, SketchView, SketchView, SketchView, SketchView, SketchView];
  /**
   * @minItems 1
   * @maxItems 9
   */
  callouts:
    | [Callout]
    | [Callout, Callout]
    | [Callout, Callout, Callout]
    | [Callout, Callout, Callout, Callout]
    | [Callout, Callout, Callout, Callout, Callout]
    | [Callout, Callout, Callout, Callout, Callout, Callout]
    | [Callout, Callout, Callout, Callout, Callout, Callout, Callout]
    | [Callout, Callout, Callout, Callout, Callout, Callout, Callout, Callout]
    | [Callout, Callout, Callout, Callout, Callout, Callout, Callout, Callout, Callout];
}
/**
 * One captured viewpoint: the frozen frame and the same frame with the strokes drawn.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "SketchView".
 */
export interface SketchView {
  view_id: string;
  camera: CameraPose;
  /**
   * Frozen frame without strokes, data URL (png or jpeg)
   */
  base_png: string;
  /**
   * Same frame with strokes and callout numbers, data URL
   */
  annotated_png: string;
}
/**
 * three.js camera in world (design-frame) coordinates.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "CameraPose".
 */
export interface CameraPose {
  /**
   * [x, y, z] in mm
   *
   * @minItems 3
   * @maxItems 3
   */
  position: [number, number, number];
  /**
   * [x, y, z] in mm
   *
   * @minItems 3
   * @maxItems 3
   */
  target: [number, number, number];
  /**
   * [x, y, z] in mm
   *
   * @minItems 3
   * @maxItems 3
   */
  up: [number, number, number];
  /**
   * Vertical field of view in degrees
   */
  fov: number;
  viewport: Viewport;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "Viewport".
 */
export interface Viewport {
  width: number;
  height: number;
}
/**
 * A numbered mark (①②③) with its own note; strokes on any view can belong to it.
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "Callout".
 */
export interface Callout {
  id: number;
  /**
   * What should happen here, in the user's words
   */
  note: string;
  /**
   * @maxItems 50
   */
  strokes: Stroke[];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "Stroke".
 */
export interface Stroke {
  /**
   * The captured view it was drawn on
   */
  view_id: string;
  kind: StrokeKind;
  /**
   * Subsampled stroke pixels, origin top-left
   *
   * @maxItems 2000
   */
  pixels: [number, number][];
  /**
   * Hits for the pixels that hit geometry
   *
   * @maxItems 2000
   */
  hits: StrokeHit[];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "StrokeHit".
 */
export interface StrokeHit {
  /**
   * Raycast hit in world (design-frame) mm
   *
   * @minItems 3
   * @maxItems 3
   */
  point: [number, number, number];
  /**
   * World-space surface normal (unit)
   *
   * @minItems 3
   * @maxItems 3
   */
  normal: [number, number, number];
  /**
   * snake_case part ID without double underscores (DESIGN §7.5)
   */
  part: string;
}
/**
 * A feature of a part the user picked in pick mode (exact B-rep, design frame mm).
 *
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "FeatureRef".
 */
export interface FeatureRef {
  /**
   * Short id; the prompt refers to it as [ref_id ...]
   */
  ref_id: string;
  part: string;
  /**
   * Named feature from the part's build(), if any
   */
  name: string | null;
  /**
   * e.g. 'battery_box › hole'
   */
  title: string;
  /**
   * hole | boss | slot | face | fillet | chamfer | surface
   */
  kind: string;
  /**
   * Human-readable geometry, e.g. 'hole Ø3.4 mm, depth 4 mm'
   */
  label: string;
  /**
   * Where the user clicked
   *
   * @minItems 3
   * @maxItems 3
   */
  point: [number, number, number];
  /**
   * [x, y, z] in mm
   *
   * @minItems 3
   * @maxItems 3
   */
  center: [number, number, number];
  /**
   * Hole/slot axis or face normal
   */
  axis: [number, number, number] | null;
  /**
   * diameter/depth/length/width/radius/size/area…
   */
  dims: {
    [k: string]: unknown;
  };
  bbox: BBox;
  /**
   * GLB, node <part>__pick
   */
  highlight_url: string | null;
  face_count: number;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "CreateRunResponse".
 */
export interface CreateRunResponse {
  run_id: string;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "PickRequest".
 */
export interface PickRequest {
  part: string;
  /**
   * Raycast hit, design frame mm
   *
   * @minItems 3
   * @maxItems 3
   */
  point: [number, number, number];
  normal?: [number, number, number] | null;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "IntentRequest".
 */
export interface IntentRequest {
  /**
   * Overall request; callouts have notes
   */
  prompt?: string;
  annotation: Annotation;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "IntentResponse".
 */
export interface IntentResponse {
  intent: IntentSpec;
  needs_clarification: boolean;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "PlanChatRequest".
 */
export interface PlanChatRequest {
  message: string;
  /**
   * Start a new conversation with the plan agent
   */
  restart?: boolean;
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "PlanChatResponse".
 */
export interface PlanChatResponse {
  reply: string;
  questions: string[];
  draft: DevPlan | null;
  /**
   * The draft is complete enough to confirm
   */
  ready: boolean;
  /**
   * When revising: what the draft changes
   */
  changes: string[];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "PlanConfirmRequest".
 */
export interface PlanConfirmRequest {
  plan: DevPlan;
  changes?: string[];
}
/**
 * This interface was referenced by `CadFactoryContract`'s JSON-Schema
 * via the `definition` "ErrorResponse".
 */
export interface ErrorResponse {
  detail: string;
}
