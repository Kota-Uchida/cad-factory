/** Starting and cancelling runs (POST /api/runs, /api/runs/{id}/cancel). */
import { ApiError, postJSON } from '../api/client'
import type { CreateRunRequest, CreateRunResponse } from '../contract'
import { dropNotes, runAccepted } from '../store/reducer'
import { useStore } from '../store/store'
import { openBrief } from './brief'
import { errorText, logUi } from './log'

export async function startRun(prompt: string): Promise<void> {
  const { set, update } = useStore.getState()
  if (!prompt.trim()) return
  update(dropNotes)
  set({ posting: true })
  try {
    const body: CreateRunRequest = { prompt }
    const res = await postJSON<CreateRunResponse>('/api/runs', body)
    update((s) => runAccepted(s, res.run_id))
  } catch (err) {
    logUi(errorText(err), 'error')
    if (err instanceof ApiError && err.status === 409 && /brief/i.test(err.message)) openBrief()
  } finally {
    set({ posting: false })
  }
}

export async function cancelRun(): Promise<void> {
  const runId = useStore.getState().activeRunId
  if (!runId) return
  try {
    await postJSON<void>(`/api/runs/${runId}/cancel`)
  } catch (err) {
    logUi(`cancel failed: ${errorText(err)}`, 'error')
  }
}

/** Insert text (a part name, later a feature reference) at the caret of the request box. */
let promptEl: HTMLTextAreaElement | null = null
export const registerPrompt = (el: HTMLTextAreaElement | null) => {
  promptEl = el
}

export function insertText(text: string) {
  const { prompt, set } = useStore.getState()
  const pos = promptEl?.selectionStart ?? prompt.length
  const pre = prompt.slice(0, pos)
  const sep = pre && !/\s$/.test(pre) ? ' ' : ''
  const head = pre + sep + text + ' '
  set({ prompt: head + prompt.slice(pos) })
  requestAnimationFrame(() => {
    if (!promptEl) return
    promptEl.focus()
    promptEl.selectionStart = promptEl.selectionEnd = head.length
  })
}
