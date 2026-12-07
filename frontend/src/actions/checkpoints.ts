/** Checkpoints (one per merged run) and Reset to one of them. */
import { getJSON, postJSON } from '../api/client'
import type { CheckpointList } from '../contract'
import { afterReset } from '../store/reducer'
import { useStore } from '../store/store'
import { loadBrief } from './brief'
import { errorText, logUi } from './log'
import { loadPlan } from './plan'
import { dropWaiting } from './waiting'

export async function loadCheckpoints() {
  try {
    const { checkpoints } = await getJSON<CheckpointList>('/api/checkpoints')
    useStore.getState().set({ checkpoints: [...checkpoints].reverse(), checkpoint: 'cp/0' })
  } catch {
    // the workspace is not ready yet
  }
}

export async function resetTo(checkpoint: string) {
  if (!confirm(`Reset the design to ${checkpoint}?\nThis is saved as a new commit, so you can return to later checkpoints.`)) return
  try {
    await postJSON<CheckpointList>('/api/reset', { checkpoint })
  } catch (err) {
    logUi(`reset failed: ${errorText(err)}`, 'error')
    return
  }
  dropWaiting()
  useStore.getState().update((s) => ({ ...afterReset(s, checkpoint), codeOpen: false, timeTravel: null, graphSel: null }))
  void loadCheckpoints()
  void loadBrief()
  void loadPlan() // the plan's progress belongs to the checkpoint
}
