import { ApiError } from '../api/client'
import { note } from '../store/reducer'
import { useStore } from '../store/store'

export const errorText = (err: unknown) =>
  err instanceof ApiError ? `error ${err.status}: ${err.message}` : `error: ${String(err)}`

/** Log a line from the UI; errors also go to the status line under the request box. */
export function logUi(text: string, level: 'info' | 'warning' | 'error' = 'info') {
  useStore.getState().update((s) => ({ ...note(s, text, level), ...(level === 'error' ? { status: text } : {}) }))
}
