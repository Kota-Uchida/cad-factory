/** Run history for the graph, and time travel: show a saved version in 3D. */
import { getJSON } from '../api/client'
import type { Event, RunHistory } from '../contract'
import { type TimeTravel, useStore } from '../store/store'

export async function loadHistory() {
  try {
    const { runs } = await getJSON<RunHistory>('/api/history')
    useStore.getState().update((s) => ({
      history: runs,
      graphRun: s.graphRun === 'live' || runs.some((r) => r.run_id === s.graphRun) ? s.graphRun : 'live',
    }))
  } catch {
    // no history yet
  }
}

export async function showRun(runId: 'live' | string) {
  const { set } = useStore.getState()
  set({ graphRun: runId, graphSel: null, timeTravel: null, histEvents: [] })
  if (runId === 'live') return
  try {
    set({ histEvents: await getJSON<Event[]>(`/api/runs/${runId}/events`) })
  } catch {
    // shown as a run without recorded steps
  }
}

export const startTimeTravel = (tt: TimeTravel) => useStore.getState().set({ timeTravel: tt })
export const endTimeTravel = () => useStore.getState().set({ timeTravel: null })
