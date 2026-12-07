/** Starting and cancelling runs (POST /api/runs, /api/runs/{id}/cancel). */
import { ApiError, postJSON } from '../api/client'
import type { CreateRunRequest, CreateRunResponse, FeatureRef } from '../contract'
import { dropNotes, runAccepted } from '../store/reducer'
import { type Ref, useStore } from '../store/store'
import { openBrief } from './brief'
import { errorText, logUi } from './log'

/** Only real picks (with geometry) go to the server; a whole-part fallback is just text. */
export const withGeometry = (refs: Ref[]) => refs.filter((r): r is FeatureRef => !!r.bbox)

export type Submitted = 'started' | 'busy' | 'error'

/** POST a request. 'busy': the active run cannot take it any more (it waits, see waiting.ts). */
export async function submit(prompt: string, refs: Ref[], quietBusy = false): Promise<Submitted> {
  const { set, update } = useStore.getState()
  set({ posting: true })
  try {
    const body: CreateRunRequest = { prompt, references: withGeometry(refs) }
    const res = await postJSON<CreateRunResponse>('/api/runs', body)
    update((s) => runAccepted(s, res.run_id))
    return 'started'
  } catch (err) {
    const busy = err instanceof ApiError && err.status === 409 && /still active/i.test(err.message)
    if (busy && quietBusy) return 'busy'
    logUi(errorText(err), 'error')
    if (err instanceof ApiError && err.status === 409 && /brief/i.test(err.message)) openBrief()
    return busy ? 'busy' : 'error'
  } finally {
    set({ posting: false })
  }
}

/** The Run button: the request box text, with the references it still cites. */
export async function startRun(prompt: string): Promise<void> {
  if (!prompt.trim()) return
  const { refs, update } = useStore.getState()
  update(dropNotes)
  await submit(prompt, Object.values(refs).filter((r) => prompt.includes(`[${r.ref_id}`)))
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

/** Insert text (a part name, a feature reference) at the caret of the request box. */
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

/** Focus the request box with the caret at the end (after the prompt was replaced). */
export function focusPrompt() {
  requestAnimationFrame(() => {
    if (!promptEl) return
    promptEl.focus()
    promptEl.selectionStart = promptEl.selectionEnd = promptEl.value.length
  })
}
