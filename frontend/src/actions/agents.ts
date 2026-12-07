/** Talking to one agent: message / undo / stop while it works, continue after it finished. */
import { getJSON, postJSON } from '../api/client'
import type { AgentControlResponse, AgentSessionList, AgentSignoffRequest, AgentSignoffRequired } from '../contract'
import { isActive, runAccepted } from '../store/reducer'
import { useStore } from '../store/store'
import { errorText, logUi } from './log'

let ivEl: HTMLTextAreaElement | null = null
export const registerIntervene = (el: HTMLTextAreaElement | null) => {
  ivEl = el
}

export function selectAgent(id: string | null, focus = false) {
  useStore.getState().set({ selected: id })
  if (focus) requestAnimationFrame(() => ivEl?.focus())
}

export async function loadSessions() {
  try {
    const { agents } = await getJSON<AgentSessionList>('/api/agents')
    useStore.getState().set({ sessions: Object.fromEntries(agents.map((a) => [a.agent_id, a])) })
  } catch {
    // no LLM configured: there are no sessions to continue
  }
}

export type Action = 'message' | 'undo' | 'stop'

export async function intervene(action: Action) {
  const { selected, agents, run, ivText, set } = useStore.getState()
  const a = selected ? agents[selected] : undefined
  if (!a || !run?.run_id) return
  const text = ivText.trim()
  if (action === 'message' && !text) {
    ivEl?.focus()
    return
  }
  if (action === 'stop' && !confirm(`Stop ${a.agent_id}? Its changes in this run are discarded; other agents continue.`)) return
  const body = action === 'message' ? { text } : action === 'undo' ? { note: text } : undefined
  try {
    const res = await postJSON<AgentControlResponse>(`/api/runs/${run.run_id}/agents/${a.agent_id}/${action}`, body)
    logUi(`✋ ${action} → ${a.agent_id}: ${res.detail}`)
    if (action !== 'stop') set({ ivText: '' })
  } catch (err) {
    logUi(`✋ ${action} ${a.agent_id} failed: ${errorText(err)}`, 'error')
  }
}

/** Answer an agent whose visual review still has major issues (DESIGN §6.2). */
export async function signoff(e: AgentSignoffRequired, decision: AgentSignoffRequest['decision'], note: string) {
  try {
    const runId = e.run_id ?? useStore.getState().run?.run_id
    const res = await postJSON<AgentControlResponse>(`/api/runs/${runId}/agents/${e.agent_id}/signoff`,
      { decision, note: note.trim() })
    logUi(`👁 ${decision.replace('_', ' ')} → ${e.agent_id}: ${res.detail}`)
    return true
  } catch (err) {
    logUi(`👁 sign-off for ${e.agent_id} failed: ${errorText(err)}`, 'error')
    return false
  }
}

export async function continueAgent() {
  const { selected, ivText, set, update } = useStore.getState()
  const text = ivText.trim()
  if (!selected || !text) return
  try {
    const res = await postJSON<AgentControlResponse>(`/api/agents/${selected}/continue`, { text })
    logUi(`▶ continue → ${selected}: ${res.detail}`)
    set({ ivText: '' })
    if (res.run_id) update((s) => runAccepted(s, res.run_id!))
  } catch (err) {
    logUi(`▶ continue failed: ${errorText(err)}`, 'error')
  }
}

/** Enter in the agent box: a message while it works, a follow-up once it has finished. */
export function sendToSelected() {
  const { selected, agents } = useStore.getState()
  const a = selected ? agents[selected] : undefined
  return a && isActive(a.status) ? intervene('message') : continueAgent()
}
