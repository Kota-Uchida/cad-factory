/** The development plan: stages from the brief to the product, drafted by the plan agent and
 * run one at a time (DESIGN §5.5). */
import { ApiError, getJSON, postJSON } from '../api/client'
import type { CreateRunResponse, DevPlan, PlanChatResponse, PlanConfirmRequest, PlanStage, PlanState } from '../contract'
import { runAccepted } from '../store/reducer'
import { useStore } from '../store/store'
import { openBrief } from './brief'
import { errorText, logUi } from './log'

export const DRAFT_REQUEST = 'Draft the development plan from the brief.'
export const STALE_REQUEST = 'The brief has changed. Update the plan where it no longer fits.'

export async function loadPlan(): Promise<void> {
  try {
    useStore.getState().set({ plan: await getJSON<PlanState>('/api/plan') })
  } catch {
    // the workspace is not ready yet
  }
}

export function openPlan(prefill = '', auto = false) {
  void loadPlan()
  useStore.getState().set({ planWindow: { prefill, auto } })
}

export const closePlan = () => useStore.getState().set({ planWindow: null })

export const planChat = (message: string, restart: boolean) =>
  postJSON<PlanChatResponse>('/api/plan/chat', { message, restart })

export async function confirmPlan(plan: DevPlan, changes: string[]) {
  const body: PlanConfirmRequest = { plan, changes }
  useStore.getState().set({ plan: await postJSON<PlanState>('/api/plan/confirm', body), planWindow: null })
}

/** Stages whose dependencies are done: they can run now (when no run is active). */
export function runnable(plan: DevPlan, stage: PlanStage): boolean {
  const done = new Set(plan.stages.filter((s) => s.status === 'done').map((s) => s.id))
  return stage.status !== 'done' && stage.depends_on.every((d) => done.has(d))
}

export const progress = (plan: DevPlan) => `${plan.stages.filter((s) => s.status === 'done').length}/${plan.stages.length}`

export async function runStage(stageId: string): Promise<void> {
  const { set, update } = useStore.getState()
  set({ posting: true })
  try {
    const res = await postJSON<CreateRunResponse>(`/api/plan/stages/${stageId}/run`)
    update((s) => runAccepted(s, res.run_id))
    closePlan()
  } catch (err) {
    logUi(errorText(err), 'error')
    if (err instanceof ApiError && err.status === 409 && /brief/i.test(err.message)) openBrief()
  } finally {
    set({ posting: false })
  }
}
