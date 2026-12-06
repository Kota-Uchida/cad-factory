/** Starting and cancelling runs (POST /api/runs, /api/runs/{id}/cancel). */
import { ApiError, postJSON } from '../api/client'
import type { CreateRunRequest, CreateRunResponse } from '../contract'
import { runAccepted } from '../store/reducer'
import { useStore } from '../store/store'

const now = () => new Date().toISOString()

function logError(text: string) {
  useStore.getState().update((s) => ({
    log: [...s.log, { ts: now(), text, level: 'error' as const }],
    status: text,
  }))
}

export async function startRun(prompt: string): Promise<void> {
  const { set, update } = useStore.getState()
  if (!prompt.trim()) return
  set({ posting: true })
  try {
    const body: CreateRunRequest = { prompt }
    const res = await postJSON<CreateRunResponse>('/api/runs', body)
    update((s) => runAccepted(s, res.run_id))
  } catch (err) {
    const detail = err instanceof ApiError ? `error ${err.status}: ${err.message}` : `error: ${String(err)}`
    logError(detail)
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
    logError(`cancel failed: ${err instanceof Error ? err.message : String(err)}`)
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
