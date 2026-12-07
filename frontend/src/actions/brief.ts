/** The product brief: the design intent every request is reviewed against (DESIGN §5.4). */
import { getJSON, postJSON } from '../api/client'
import type { BriefChatResponse, BriefConfirmRequest, BriefDoc, BriefState } from '../contract'
import { useStore } from '../store/store'
import { DRAFT_REQUEST, openPlan } from './plan'

export async function loadBrief(): Promise<BriefState | null> {
  try {
    const brief = await getJSON<BriefState>('/api/brief')
    useStore.getState().set({ brief, product: brief.brief?.product ?? 'no product brief yet' })
    return brief
  } catch {
    return null
  }
}

export function openBrief(prefill = '') {
  void loadBrief()
  useStore.getState().set({ briefWindow: { prefill } })
}

export const closeBrief = () => useStore.getState().set({ briefWindow: null })

export const briefChat = (message: string, restart: boolean) =>
  postJSON<BriefChatResponse>('/api/brief/chat', { message, restart })

export async function confirmBrief(brief: BriefDoc, changes: string[]) {
  const body: BriefConfirmRequest = { brief, changes }
  const first = !useStore.getState().brief?.exists
  const state = await postJSON<BriefState>('/api/brief/confirm', body)
  useStore.getState().set({ brief: state, product: state.brief?.product ?? '', briefWindow: null })
  // the brief is agreed: the plan agent turns it into stages next
  if (first && !useStore.getState().plan?.exists) openPlan(DRAFT_REQUEST, true)
}
