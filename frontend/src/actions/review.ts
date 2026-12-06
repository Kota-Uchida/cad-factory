/** The human's answer to a design review that paused the run. */
import { postJSON } from '../api/client'
import type { AgentControlResponse, ReviewDecisionRequest, ReviewRequired } from '../contract'
import { openBrief } from './brief'
import { errorText, logUi } from './log'

export async function decide(review: ReviewRequired, decision: ReviewDecisionRequest['decision'], alternative: number | null = null) {
  try {
    await postJSON<AgentControlResponse>(`/api/runs/${review.run_id}/review`, { decision, alternative })
    if (decision === 'edit_brief') openBrief(`Change the brief so that this is allowed: ${review.request}`)
    return true
  } catch (err) {
    logUi(`review decision failed: ${errorText(err)}`, 'error')
    return false
  }
}
