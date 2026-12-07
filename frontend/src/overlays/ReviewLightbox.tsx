/** A visual review full size: the four rendered views and the critique beside them. */
import { useEffect } from 'react'
import { useStore } from '../store/store'
import { VERDICT } from '../panels/ReviewBox'

export function ReviewLightbox() {
  const r = useStore((s) => (s.reviewOpen ? s.reviews[s.reviewOpen] : undefined))
  const set = useStore((s) => s.set)
  useEffect(() => {
    if (!r) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && set({ reviewOpen: null })
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  }, [r, set])
  if (!r) return null
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-6" data-testid="review-lightbox"
      onClick={() => set({ reviewOpen: null })}>
      <div className="flex max-h-full max-w-[1400px] gap-4 rounded-lg bg-panel p-3" onClick={(e) => e.stopPropagation()}>
        <img src={r.image_url} alt={`visual review of ${r.part}`} className="max-h-[85vh] min-w-0 rounded object-contain" />
        <div className="w-80 shrink-0 overflow-y-auto text-sm">
          <div className="flex items-center gap-2">
            <b className="flex-1">{r.agent_id} → {r.part}</b>
            <button className="btn-ghost btn-sm" onClick={() => set({ reviewOpen: null })}>×</button>
          </div>
          <div className={`mt-1 ${r.verdict === 'looks_good' ? 'text-ok' : 'text-warn'}`}>{VERDICT[r.verdict]} · review {r.round}</div>
          <p className="mt-2">{r.summary}</p>
          {r.findings.map((f, i) => (
            <div key={i} className="mt-2 rounded-md border border-line p-2">
              <div><span className={f.severity === 'major' ? 'text-err' : 'text-warn'}>{f.severity}</span> · view {f.view}</div>
              <div className="mt-0.5">{f.issue}</div>
              <div className="mt-0.5 text-muted">→ {f.suggestion}</div>
            </div>
          ))}
          <p className="mt-3 text-xs text-muted">The agent got this review as text and decides what to change.</p>
        </div>
      </div>
    </div>
  )
}
