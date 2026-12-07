/** "Needs your attention": a design review that paused the run, an agent waiting for your
 * sign-off on its visual review, review notes, suggested follow-ups. */
import { useState } from 'react'
import { signoff } from '../actions/agents'
import { decide } from '../actions/review'
import { startRun } from '../actions/runs'
import type { AgentSignoffRequest, AgentSignoffRequired, FindingAnswer, ProposalCreated, ReviewNoted, ReviewRequired } from '../contract'
import { FindingTitle } from './ReviewBox'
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

type Answer = FindingAnswer['answer']
const CHOICES: [Answer, string, string][] = [
  ['fix', 'Fix', 'Do what the review suggests'],
  ['fine', 'Fine', 'The review is wrong here, or it does not matter'],
  ['other', 'Other…', 'Tell the agent what to do instead'],
]

/** The agent wants to finish, but its last visual review still has major issues. One click per
 * numbered pin: fix it, it's fine, or something else. Reviews can be wrong, so the human decides. */
function Signoff({ e }: { e: AgentSignoffRequired }) {
  const [busy, setBusy] = useState(false)
  const [answers, setAnswers] = useState<Record<number, { answer: Answer; note: string }>>({})
  const set = useStore((s) => s.set)
  const color = useStore((s) => s.agents[e.agent_id]?.color)
  const choose = (n: number, answer: Answer) =>
    setAnswers((a) => ({ ...a, [n]: { answer, note: a[n]?.note ?? '' } }))
  const complete = e.findings.every((f) => answers[f.n] && (answers[f.n].answer !== 'other' || answers[f.n].note.trim()))
  const allFine = complete && e.findings.every((f) => answers[f.n].answer === 'fine')
  const send = async (body: AgentSignoffRequest) => {
    setBusy(true)
    if (!(await signoff(e, body))) setBusy(false)
  }
  return (
    <div className="review" data-testid={`signoff-${e.agent_id}`}>
      <b className="t">👁 <span style={{ color }}>{e.agent_id}</span> → {e.part}: your call</b>
      <img src={e.image_url} alt={`visual review of ${e.part}`} className="mt-1 h-28 w-full cursor-zoom-in rounded object-cover object-top"
        onClick={() => set({ reviewOpen: e.agent_id })} />
      {e.reviewed_version_id && e.reviewed_version_id !== e.version_id && (
        <div className="text-xs text-muted">reviewed {vLabel(e.reviewed_version_id)} · now {vLabel(e.version_id)}</div>
      )}
      {e.findings.map((f) => (
        <div key={f.n} className="mt-1.5" data-testid={`signoff-finding-${e.agent_id}-${f.n}`}>
          <div className="flex text-xs"><FindingTitle f={f} /></div>
          <div className="mt-0.5 flex gap-1">
            {CHOICES.map(([value, label, hint]) => (
              <button key={value} title={hint} disabled={busy} data-testid={`signoff-${value}-${e.agent_id}-${f.n}`}
                className={answers[f.n]?.answer === value ? 'btn-sm' : 'btn-ghost btn-sm'}
                onClick={() => choose(f.n, value)}>{label}</button>
            ))}
          </div>
          {answers[f.n]?.answer === 'other' && (
            <input className="mt-1 w-full text-xs" autoFocus placeholder="What should it do?" value={answers[f.n].note}
              data-testid={`signoff-other-${e.agent_id}-${f.n}`}
              onChange={(ev) => setAnswers((a) => ({ ...a, [f.n]: { answer: 'other', note: ev.target.value } }))} />
          )}
        </div>
      ))}
      {e.agent_note && (
        <details className="mt-1.5 text-xs" data-testid={`signoff-agent-${e.agent_id}`}>
          <summary className="cursor-pointer text-muted">{e.agent_id}'s reply</summary>
          <div className="max-h-40 overflow-auto whitespace-pre-wrap">{e.agent_note}</div>
        </details>
      )}
      <div className="mt-1.5 flex flex-wrap gap-1.5">
        <button className="btn-sm" disabled={busy || !complete} data-testid={`signoff-send-${e.agent_id}`}
          onClick={() => void send({ answers: e.findings.map((f) => ({ n: f.n, ...answers[f.n] })) })}>
          {allFine ? '✓ Merge' : '↩ Send to agent'}
        </button>
        <button className="btn-ghost btn-sm" disabled={busy} data-testid={`signoff-accept-${e.agent_id}`}
          title="Merge it with these points left open" onClick={() => void send({ decision: 'accept' })}>Merge as is</button>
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
