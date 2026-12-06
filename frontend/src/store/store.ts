/** The app's single store: server state (from applyEvent) plus local UI state. */
import { create } from 'zustand'
import type { Event, Health } from '../contract'
import { applyEvent, initialState, type State } from './reducer'

export interface Hover {
  part: string
  x: number
  y: number
}

interface UiState {
  connected: boolean
  health: Health | null
  status: string
  hover: Hover | null
}

export interface Store extends State, UiState {
  apply(e: Event): void
  set(patch: Partial<State & UiState>): void
}

export const useStore = create<Store>((set) => ({
  ...initialState,
  connected: false,
  health: null,
  status: 'idle',
  hover: null,
  apply: (e) => set((s) => applyEvent(s, e)),
  set: (patch) => set(patch),
}))
