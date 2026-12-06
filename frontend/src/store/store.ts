/** The app's single store: server state (from applyEvent) plus local UI state. */
import { create } from 'zustand'
import type { AgentSessionInfo, BriefState, CheckpointInfo, Event, Health } from '../contract'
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
  apply: (e) => set((s) => applyEvent(s, e)),
  set: (patch) => set(patch),
  update: (fn) => set(fn),
}))
