/** An agent's latest visual review (DESIGN §6.2): the rendered views with numbered pins and one
 * short line per finding. Details are a hover / the lightbox away. */
import type { AgentReview, ReviewFinding } from '../contract'
import { useStore } from '../store/store'

export const VERDICT = { looks_good: '👁 looks good', needs_changes: '👁 needs changes' } as const
export const PIN_COLOR = { major: '#dc2626', minor: '#d97706' } as const

/** "① Holes cut into the Pi": the pin's number and the finding's short title. */
export function FindingTitle({ f }: { f: ReviewFinding }) {
  return (
    <span className="inline-flex min-w-0 items-center gap-1.5" title={`${f.issue}\n→ ${f.suggestion}`}>
      <span className="pinnum-static shrink-0" style={{ background: PIN_COLOR[f.severity] }}>{f.n}</span>
      <span className="truncate">{f.title || f.issue}</span>
    </span>
  )
}

export function ReviewBox({ r }: { r: AgentReview }) {
  const set = useStore((s) => s.set)
  return (
    <div className="mt-1.5 rounded-md border border-line p-1.5 text-xs" data-testid={`review-${r.agent_id}`}
      onClick={(e) => e.stopPropagation()}>
      <div className="flex items-center gap-1.5" title={r.summary}>
        <b className={r.verdict === 'looks_good' ? 'text-ok' : 'text-warn'}>{VERDICT[r.verdict]}</b>
        <span className="text-muted">review {r.round}</span>
      </div>
      <img src={r.image_url} alt={`visual review of ${r.part}`} data-testid={`review-img-${r.agent_id}`}
        className="mt-1 h-24 w-full cursor-zoom-in rounded object-cover object-top"
        onClick={() => set({ reviewOpen: r.agent_id })} />
      {r.findings.map((f) => (
        <div key={f.n} className="mt-0.5 flex"><FindingTitle f={f} /></div>
      ))}
    </div>
  )
}
