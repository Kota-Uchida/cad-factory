/** Engineering checks (DESIGN §6.1): advisory findings on the merged assembly. They run by
 * themselves after every checkpoint; the human can run them now, look at a finding in 3D and
 * turn its fix prompt into a request. */
import { postJSON } from '../api/client'
import type { ChecksResult, Finding } from '../contract'
import { useStore } from '../store/store'
import { errorText, logUi } from './log'
import { focusPrompt } from './runs'

export const SEVERITY_ICON: Record<Finding['severity'], string> = { error: '⛔', warning: '⚠️', info: 'ℹ️' }

export async function runChecks(): Promise<void> {
  const { set } = useStore.getState()
  set({ checksRunning: true })
  try {
    // the result also arrives as checks.report; set it here in case the socket is behind
    set({ checks: await postJSON<ChecksResult>('/api/checks') })
  } catch (err) {
    logUi(`checks failed: ${errorText(err)}`, 'error')
  } finally {
    set({ checksRunning: false })
  }
}

export function selectFinding(id: string | null) {
  const { checksSel, set } = useStore.getState()
  set({ checksSel: id === checksSel ? null : id, checksShow: true })
}

/** Put the finding's fix prompt into the request box (the human reviews and sends it). */
export function fixFinding(f: Finding) {
  if (!f.fix_prompt) return
  useStore.getState().set({ prompt: f.fix_prompt, checksSel: f.id })
  focusPrompt()
}

/** The report is about an older assembly than the one shown (a newer one is being checked). */
export const isStale = (checks: ChecksResult | null, commit: string | null) =>
  !!checks && !!commit && !!checks.commit && checks.commit !== commit
