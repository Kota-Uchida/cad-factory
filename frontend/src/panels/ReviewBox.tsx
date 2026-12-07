/** An agent's latest visual review (DESIGN §6.2): what the vision model saw on the rendered
 * views and what it suggested. The agent got the same critique as text. */
import type { AgentReview } from '../contract'
import { useStore } from '../store/store'

export const VERDICT = { looks_good: '👁 looks good', needs_changes: '👁 needs changes' } as const

export function ReviewBox({ r }: { r: AgentReview }) {
  const set = useStore((s) => s.set)
  return (
    <div className="mt-1.5 rounded-md border border-line p-1.5 text-xs" data-testid={`review-${r.agent_id}`}
      onClick={(e) => e.stopPropagation()}>
      <div className="flex items-center gap-1.5">
        <b className={r.verdict === 'looks_good' ? 'text-ok' : 'text-warn'}>{VERDICT[r.verdict]}</b>
        <span className="text-muted">review {r.round}</span>
      </div>
      <img src={r.image_url} alt={`visual review of ${r.part}`} data-testid={`review-img-${r.agent_id}`}
        className="mt-1 h-24 w-full cursor-zoom-in rounded object-cover object-top"
        onClick={() => set({ reviewOpen: r.agent_id })} />
      <div className="mt-1">{r.summary}</div>
      {r.findings.map((f, i) => (
        <div key={i} className="mt-0.5" title={f.suggestion}>
          <span className={f.severity === 'major' ? 'text-err' : 'text-muted'}>[{f.severity}]</span> view {f.view}: {f.issue}
        </div>
      ))}
    </div>
  )
}
