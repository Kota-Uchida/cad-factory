/** The app's single store: server state (from applyEvent) plus local UI state. */
import { create } from 'zustand'
import type { AgentSessionInfo, BriefState, CameraPose, PlanState, CheckpointInfo, Event, FeatureRef, Health, RunSummary, StrokeHit, StrokeKind } from '../contract'
import { applyEvent, initialState, type State } from './reducer'

export interface Hover {
  part: string
  x: number
  y: number
}

export const DEFAULT_PROMPT = 'Add a LiDAR mount on the front deck holes and a battery box at the rear.'
/** The scripted mock provider (LLM_PROVIDER=mock) only knows its demo requests; this is the first. */
export const MOCK_PROMPT =
  "I'd like a small outdoor rover with a battery I can swap from the top, a Raspberry Pi 5 and a front camera."

/** A picked feature. If /api/pick cannot tell, the whole part (then it has no geometry). */
export type Ref = Pick<FeatureRef, 'ref_id' | 'part' | 'title' | 'label' | 'kind' | 'highlight_url'> & Partial<FeatureRef>

export type Vec3 = [number, number, number]

/** The chat box anchored at spots on the model (C or Ctrl+click). */
export interface Chat {
  items: { ref: Ref; point: Vec3 }[]
}

/** A request that could not run yet: it goes to the owning agent or the next run. */
export interface Waiting {
  prompt: string
  refs: Ref[]
}

/** A saved version shown in 3D instead of the live state (from the graph). */
export interface TimeTravel {
  agent: string
  version: number
  part: string
  url: string
  color: string
  abandoned: boolean
}

/** Sketch on the view (DESIGN §8): captured views, numbered callouts, strokes with their hits. */
export interface SketchStroke {
  callout: number
  view_id: string
  kind: StrokeKind
  pixels: [number, number][]
  hits: StrokeHit[]
  /** pixels whose ray hit a part: drawn as hit markers (not sent) */
  hitPx: [number, number][]
}

export interface SketchViewShot {
  view_id: string
  camera: CameraPose
  /** frozen frame, data URL */
  base_png: string
}

export interface Sketch {
  views: SketchViewShot[]
  /** the frozen view being drawn on; null = live 3D (orbit to the next view) */
  active: string | null
  callouts: { id: number; note: string }[]
  /** the callout new strokes belong to */
  current: number
  tool: StrokeKind
  strokes: SketchStroke[]
  /** sent and waiting for the server's reading; back to editing if it has questions */
  sent: boolean
}

interface UiState {
  connected: boolean
  health: Health | null
  hover: Hover | null
  /** the request box */
  prompt: string
  /** a POST /api/runs is in flight */
  posting: boolean
  codeOpen: boolean
  codeMode: 'diff' | 'full'
  /** finished agents that can take a follow-up (GET /api/agents) */
  sessions: Record<string, AgentSessionInfo>
  /** text for the selected agent (message / undo reason / follow-up) */
  ivText: string
  checkpoints: CheckpointInfo[]
  checkpoint: string
  brief: BriefState | null
  /** the brief window: closed, or open with a prefilled message */
  briefWindow: { prefill: string } | null
  /** the development plan (GET /api/plan, plan.updated) */
  plan: PlanState | null
  /** the plan window: closed, or open with a message (sent at once when `auto`) */
  planWindow: { prefill: string; auto: boolean } | null
  /** pick mode: hover shows features, click references them (also while Alt is held) */
  pickMode: boolean
  /** the feature under the pointer in pick mode */
  pickHover: Ref | null
  /** features referenced in the request box, by ref_id */
  refs: Record<string, Ref>
  chat: Chat | null
  chatText: string
  waiting: Waiting[]
  /** which run the graph shows: the live one or one from the history */
  graphRun: 'live' | string
  history: RunSummary[]
  histEvents: Event[]
  /** selected graph row (index) */
  graphSel: number | null
  showTools: boolean
  timeTravel: TimeTravel | null
  /** full-screen title over the viewer (demo autopilot) */
  titleCard: { text: string; sub: string } | null
  sketch: Sketch | null
  /** engineering checks: drawn in 3D, the selected finding, a POST /api/checks in flight */
  checksShow: boolean
  checksSel: string | null
  checksRunning: boolean
  /** the visual review shown full size (agent id) */
  reviewOpen: string | null
}

export interface Store extends State, UiState {
  apply(e: Event): void
  set(patch: Partial<State & UiState>): void
  update(fn: (s: Store) => Partial<State & UiState>): void
}

export const useStore = create<Store>((set) => ({
  ...initialState,
  openedAt: Date.now(),
  connected: false,
  health: null,
  hover: null,
  prompt: DEFAULT_PROMPT,
  posting: false,
  codeOpen: false,
  codeMode: 'diff',
  sessions: {},
  ivText: '',
  checkpoints: [],
  checkpoint: 'cp/0',
  brief: null,
  briefWindow: null,
  plan: null,
  planWindow: null,
  pickMode: false,
  pickHover: null,
  refs: {},
  chat: null,
  chatText: '',
  waiting: [],
  graphRun: 'live',
  history: [],
  histEvents: [],
  graphSel: null,
  showTools: false,
  timeTravel: null,
  titleCard: null,
  sketch: null,
  checksShow: true,
  checksSel: null,
  checksRunning: false,
  reviewOpen: null,
  apply: (e) => set((s) => applyEvent(s, e)),
  set: (patch) => set(patch),
  update: (fn) => set(fn),
}))
