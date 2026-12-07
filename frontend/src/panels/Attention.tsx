/** "Needs your attention": a design review that paused the run, an agent waiting for your
 * sign-off on its visual review, review notes, suggested follow-ups. */
import { useState } from 'react'
import { signoff } from '../actions/agents'
import { decide } from '../actions/review'
import { startRun } from '../actions/runs'
import type { AgentSignoffRequired, ProposalCreated, ReviewNoted, ReviewRequired } from '../contract'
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

const vLabel = (vid: string | null | undefined) => vid?.split(':').pop() ?? '?'

/** The agent wants to finish, but its last visual review still has major issues. Reviews can be
 * wrong (a part hidden in one view), so the human decides: accept, or send it back with a note. */
function Signoff({ e }: { e: AgentSignoffRequired }) {
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const set = useStore((s) => s.set)
  const color = useStore((s) => s.agents[e.agent_id]?.color)
  const go = async (d: 'accept' | 'send_back') => {
    setBusy(true)
    if (!(await signoff(e, d, note))) setBusy(false)
  }
  return (
    <div className="review" data-testid={`signoff-${e.agent_id}`}>
      <b className="t">👁 <span style={{ color }}>{e.agent_id}</span> → {e.part}: the visual review still has major issues</b>
      <img src={e.image_url} alt={`visual review of ${e.part}`} className="mt-1 h-24 w-full cursor-zoom-in rounded object-cover object-top"
        onClick={() => set({ reviewOpen: e.agent_id })} />
      <div className="mt-0.75">{e.summary}</div>
      {e.reviewed_version_id && e.reviewed_version_id !== e.version_id && (
        <div className="text-muted">The review saw {vLabel(e.reviewed_version_id)}; the agent has edited since (now {vLabel(e.version_id)}).</div>
      )}
      {e.findings.map((f, i) => (
        <div key={i} className="cf"><b>view {f.view}</b>: {f.issue} <span className="text-muted">→ {f.suggestion}</span></div>
      ))}
      {e.agent_note && (
        <details className="mt-1" data-testid={`signoff-agent-${e.agent_id}`} open>
          <summary className="cursor-pointer text-muted">What {e.agent_id} says</summary>
          <div className="max-h-40 overflow-auto whitespace-pre-wrap text-xs">{e.agent_note}</div>
        </details>
      )}
      <textarea value={note} data-testid={`signoff-note-${e.agent_id}`} placeholder="Send back: what should it do differently? (required)  Accept: why it is fine (optional)"
        onChange={(ev) => setNote(ev.target.value)} />
      <div className="mt-1.5 flex flex-wrap gap-1.5">
        <button className="btn-sm" disabled={busy || !note.trim()} title={note.trim() ? '' : 'Write what it should do differently first'}
          data-testid={`signoff-back-${e.agent_id}`} onClick={() => void go('send_back')}>↩ Send back</button>
        <button className="btn-ghost btn-sm" disabled={busy} data-testid={`signoff-accept-${e.agent_id}`} onClick={() => void go('accept')}>✓ Accept as it is</button>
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
        if (a.kind === 'signoff') return <Signoff key={a.key} e={a.e} />
        if (a.kind === 'fyi') return <Fyi key={a.key} e={a.e} onClose={close} />
        return <Proposal key={a.key} e={a.e} onClose={close} />
      })}
    </div>
  )
}
