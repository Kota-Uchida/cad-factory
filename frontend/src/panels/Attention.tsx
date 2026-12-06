/** "Needs your attention": a design review that paused the run, review notes, suggested follow-ups. */
import { useState } from 'react'
import { decide } from '../actions/review'
import { startRun } from '../actions/runs'
import type { ProposalCreated, ReviewNoted, ReviewRequired } from '../contract'
import { dismiss } from '../store/reducer'
import { useStore } from '../store/store'

function Review({ e }: { e: ReviewRequired }) {
  const [busy, setBusy] = useState(false)
  const go = async (d: Parameters<typeof decide>[1], alt: number | null = null) => {
    setBusy(true)
    if (!(await decide(e, d, alt))) setBusy(false)
  }
  return (
    <div className="review" data-testid="review">
      <b className="t">⚖ This breaks a critical requirement</b>
      <div className="mt-0.75">{e.summary}</div>
      {e.conflicts.map((c) => (
        <div key={c.principle_id} className="cf"><b>{c.principle_id} {c.principle}</b> — {c.explanation}</div>
      ))}
      {e.alternatives.map((a, i) => (
        <button key={i} className="alt" disabled={busy} data-testid={`review-alt-${i}`} onClick={() => void go('alternative', i)}>
          Use: {a.title}<small>{a.prompt}</small>
        </button>
      ))}
      <div className="mt-1.5 flex flex-wrap gap-1.5">
        <button className="btn-ghost btn-sm" disabled={busy} onClick={() => void go('proceed')}>Proceed anyway</button>
        <button className="btn-ghost btn-sm" disabled={busy} onClick={() => void go('edit_brief')}>Edit brief</button>
        <button className="btn-ghost btn-sm" disabled={busy} onClick={() => void go('cancel')}>Cancel</button>
      </div>
    </div>
  )
}

function Fyi({ e, onClose }: { e: ReviewNoted; onClose(): void }) {
  return (
    <div className="fyi" data-testid="fyi">
      <button className="x" title="dismiss" onClick={onClose}>×</button>
      <b>FYI from the design review</b> (proceeding): {e.summary}
      {e.conflicts.map((c) => (
        <div key={c.principle_id} className="text-muted">• {c.principle_id} {c.principle} — {c.explanation}</div>
      ))}
    </div>
  )
}

function Proposal({ e, onClose }: { e: ProposalCreated; onClose(): void }) {
  const [prompt, setPrompt] = useState(e.prompt)
  const set = useStore((s) => s.set)
  return (
    <div className="prop" data-testid="proposal">
      <button className="x" title="dismiss" onClick={onClose}>×</button>
      <b>💡 {e.title}</b>
      <div>{e.reason}</div>
      <textarea value={prompt} onChange={(ev) => setPrompt(ev.target.value)} />
      <button
        className="btn-sm"
        onClick={() => {
          set({ prompt })
          onClose()
          void startRun(prompt)
        }}
      >
        Apply
      </button>{' '}
      <span className="text-muted">{e.source === 'planner' ? 'suggested by the planner' : 'found by the geometry check'}</span>
    </div>
  )
}

export function Attention() {
  const items = useStore((s) => s.attention)
  const update = useStore((s) => s.update)
  if (!items.length) return null
  return (
    <div className="sec" data-testid="attention">
      <div className="sec-hd">Needs your attention</div>
      {items.map((a) => {
        const close = () => update((s) => dismiss(s, a.key))
        if (a.kind === 'review') return <Review key={a.key} e={a.e} />
        if (a.kind === 'fyi') return <Fyi key={a.key} e={a.e} onClose={close} />
        return <Proposal key={a.key} e={a.e} onClose={close} />
      })}
    </div>
  )
}
