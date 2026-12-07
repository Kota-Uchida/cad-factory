/** The development plan at a glance: progress, the stage to run next, and a notice when the
 * brief changed after the plan was made. The full plan is in the plan window. */
import { DRAFT_REQUEST, openPlan, progress, runStage, STALE_REQUEST } from '../actions/plan'
import { STATUS_ICON } from '../overlays/PlanWindow'
import { useStore } from '../store/store'

export function PlanCard() {
  const state = useStore((s) => s.plan)
  const hasBrief = useStore((s) => !!s.brief?.exists || s.health?.llm_provider === 'mock')
  const canRun = useStore((s) => (s.health?.agents_available ?? false) && s.activeRunId === null && !s.posting)
  if (!state) return null
  if (!state.exists || !state.plan) {
    if (!hasBrief) return null
    return (
      <div className="sec" data-testid="plan-card">
        <div className="sec-hd">Development plan</div>
        <div className="text-xs text-muted">No plan yet. The plan agent can turn the brief into stages you run one by one.</div>
        <button className="btn-sm mt-1.5" data-testid="plan-draft" onClick={() => openPlan(DRAFT_REQUEST, true)}>🗺 Plan the development</button>
      </div>
    )
  }
  const plan = state.plan
  const next = plan.stages.find((s) => s.id === state.next_stage)
  return (
    <div className="sec" data-testid="plan-card">
      <details open>
        <summary className="cursor-pointer text-[11px] font-bold tracking-[.06em] text-muted uppercase">
          Development plan · {progress(plan)} done
        </summary>
        {state.stale && (
          <div className="mt-1.5 rounded-md border border-amber-600/60 bg-amber-950/40 p-1.5 text-xs" data-testid="plan-stale">
            The brief changed after this plan was made.{' '}
            <button className="btn-sm" onClick={() => openPlan(STALE_REQUEST, true)}>Update the plan</button>
          </div>
        )}
        <div className="mt-1.5 text-xs">
          {plan.stages.map((s) => (
            <div key={s.id} className={`my-0.5 ${s.id === state.next_stage ? 'font-bold' : ''}`} title={s.goal}>
              {state.running_stage === s.id ? '▶' : STATUS_ICON[s.status]} {s.id} {s.title}
            </div>
          ))}
        </div>
        <div className="mt-1.5 flex items-center gap-1.5">
          {next && (
            <button className="btn-sm" data-testid="plan-run-next" disabled={!canRun} title={next.goal} onClick={() => void runStage(next.id)}>
              ▶ Run {next.id}
            </button>
          )}
          {!next && progress(plan).split('/')[0] === String(plan.stages.length) && <span className="text-xs text-ok">All stages done.</span>}
          <span className="flex-1" />
          <button className="btn-ghost btn-sm" data-testid="plan-open" onClick={() => openPlan()}>Open plan</button>
        </div>
      </details>
    </div>
  )
}
