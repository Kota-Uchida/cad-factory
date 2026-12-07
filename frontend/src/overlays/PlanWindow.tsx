/** Plan the development with the plan agent: it drafts stages from the brief on the right; the
 * human confirms them and runs them one by one. Opens from 🗺 Plan, the plan card, and after
 * the brief is first confirmed. */
import { useEffect, useRef, useState } from 'react'
import { errorText } from '../actions/log'
import { closePlan, confirmPlan, planChat, runnable, runStage } from '../actions/plan'
import type { DevPlan, PlanStage } from '../contract'
import { useStore } from '../store/store'

interface Msg {
  role: 'user' | 'ai'
  text: string
  questions?: string[]
}

const FIRST = 'I plan the development from your product brief: a few stages, each one run of the CAD agents, in an order ' +
  'where what other parts depend on comes first. Ask me to draft it, or tell me what matters for the order.'
const EDIT = 'This is the current plan. Tell me what should change — e.g. "do the cover before the camera" or "split S2". ' +
  'Done stages stay as they are.'

export const STATUS_ICON: Record<PlanStage['status'], string> = { todo: '⬜', done: '✅', failed: '⚠️' }

function Stage({ s, plan, live }: { s: PlanStage; plan: DevPlan; live: boolean }) {
  const running = useStore((st) => st.plan?.running_stage === s.id)
  const busy = useStore((st) => st.activeRunId !== null || st.posting)
  const ok = runnable(plan, s)
  return (
    <div className="pr" data-testid={`plan-stage-${s.id}`} style={{ borderLeftColor: s.status === 'done' ? '#16a34a' : running ? '#3b82f6' : '#52525b' }}>
      <div className="flex items-center gap-1.5">
        <b className="flex-1">{running ? '▶' : STATUS_ICON[s.status]} {s.id} {s.title}</b>
        {live && s.status !== 'done' && (
          <button className="btn-sm" data-testid={`run-stage-${s.id}`} disabled={!ok || busy || running}
            title={ok ? 'Run this stage now (design review, planner, agents, gate)' : `Waits for ${s.depends_on.join(', ')}`}
            onClick={() => void runStage(s.id)}>
            {s.status === 'failed' ? '↻ Run again' : '▶ Run'}
          </button>
        )}
      </div>
      <div>{s.goal}</div>
      <ul className="my-1 ml-4 list-disc">
        {s.parts.map((p) => <li key={p.part + p.action}><b>{p.action}</b> <span className="font-mono">{p.part}</span>: {p.what}</li>)}
      </ul>
      {(s.depends_on.length > 0 || s.principles.length > 0) && (
        <div className="text-muted">
          {s.depends_on.length > 0 && <>after {s.depends_on.join(', ')} </>}
          {s.principles.length > 0 && <>· serves {s.principles.join(', ')}</>}
        </div>
      )}
      <div className="why">done when: {s.acceptance.join(' · ')}</div>
      {s.result && <div className={s.status === 'failed' ? 'text-amber-300' : 'text-muted'}>last run {s.run_id}: {s.result}</div>}
    </div>
  )
}

export function PlanView({ plan, changes, live }: { plan: DevPlan; changes: string[]; live: boolean }) {
  return (
    <div className="draft">
      {changes.length > 0 && <><div className="k">Changes</div>{changes.map((c, i) => <div key={i} className="chg">• {c}</div>)}</>}
      <div className="k">Plan</div><div>{plan.summary}</div>
      <div className="k">Stages</div>
      {plan.stages.map((s) => <Stage key={s.id} s={s} plan={plan} live={live} />)}
      {plan.off_plan.length > 0 && <><div className="k">Changes outside the plan</div>
        {plan.off_plan.map((o) => <div key={o.run_id} className="text-muted">• {o.request}</div>)}</>}
    </div>
  )
}

function Window({ prefill, auto }: { prefill: string; auto: boolean }) {
  const state = useStore((s) => s.plan)
  const editing = !!state?.exists
  const [msgs, setMsgs] = useState<Msg[]>([])
  const [text, setText] = useState(prefill)
  const [busy, setBusy] = useState(false)
  const [restart, setRestart] = useState(true)
  const [draft, setDraft] = useState<{ plan: DevPlan; changes: string[]; ready: boolean } | null>(null)
  const chatEl = useRef<HTMLDivElement>(null)
  const sentAuto = useRef(false)
  useEffect(() => {
    chatEl.current?.scrollTo({ top: chatEl.current.scrollHeight })
  }, [msgs])

  const send = async (message = text.trim()) => {
    if (!message || busy) return
    setMsgs((m) => [...m, { role: 'user', text: message }])
    setText('')
    setBusy(true)
    try {
      const res = await planChat(message, restart)
      setRestart(false)
      setMsgs((m) => [...m, { role: 'ai', text: res.reply, questions: res.questions }])
      if (res.draft) setDraft({ plan: res.draft, changes: res.changes, ready: res.ready })
    } catch (err) {
      setMsgs((m) => [...m, { role: 'ai', text: errorText(err) }])
    } finally {
      setBusy(false)
    }
  }
  useEffect(() => {
    if (auto && prefill && !sentAuto.current) {
      sentAuto.current = true
      void send(prefill)
    }
  })
  const confirm = async () => {
    if (!draft) return
    try {
      await confirmPlan(draft.plan, draft.changes)
    } catch (err) {
      setMsgs((m) => [...m, { role: 'ai', text: errorText(err) }])
    }
  }

  const shown = draft?.plan ?? state?.plan ?? null
  const label = draft ? (draft.ready ? '(draft — ready to confirm)' : '(draft — questions open)')
    : editing ? `(rev ${state?.rev}${state?.stale ? ', the brief changed since' : ''})` : ''
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/60" data-testid="plan-window">
      <div className="grid h-[min(800px,92vh)] w-[min(1200px,95vw)] grid-cols-[2fr_3fr] overflow-hidden rounded-xl border border-slate-600 bg-panel">
        <div className="flex min-h-0 flex-col">
          <h2 className="m-0 border-b border-line px-3.5 py-3 text-[15px]">{editing ? 'Revise the development plan' : 'Plan the development'}</h2>
          <div ref={chatEl} className="flex-1 overflow-y-auto px-3.5 py-2.5">
            <div className="msg ai">{editing ? EDIT : FIRST}</div>
            {msgs.map((m, i) => (
              <div key={i} className={`msg ${m.role}`}>
                {m.text}
                {m.questions?.map((q, j) => (
                  <div key={j} className="q" onClick={() => setText((t) => t + (t ? '\n' : '') + q.replace(/\?.*$/, '?') + ' ')}>❓ {q}</div>
                ))}
              </div>
            ))}
          </div>
          <div className="border-t border-line px-3.5 py-2.5">
            <textarea
              autoFocus
              data-testid="plan-text"
              className="h-17.5"
              value={text}
              placeholder="e.g. Draft the plan · put the camera last · split S2 (Enter = send)"
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  void send()
                }
              }}
            />
            <div className="mt-1.5 flex items-center gap-1.5">
              <button data-testid="plan-send" disabled={busy} onClick={() => void send()}>Send</button>
              <span className="text-muted">{busy ? 'planning…' : ''}</span>
            </div>
          </div>
        </div>
        <div className="flex min-h-0 flex-col border-l border-line">
          <h2 className="m-0 border-b border-line px-3.5 py-3 text-[15px]">Development plan <span className="text-muted">{label}</span></h2>
          <div className="flex-1 overflow-y-auto px-3.5 py-2.5">
            {shown ? <PlanView plan={shown} changes={draft?.changes ?? []} live={!draft} /> : (
              <div className="text-muted">
                The plan appears here as the agent drafts it: stages in order, the parts each one adds or changes, which
                principles of the brief it serves, and how to tell it is done. You run the stages one at a time.
              </div>
            )}
          </div>
          <div className="flex items-center gap-1.5 border-t border-line px-3.5 py-2.5">
            <button data-testid="plan-confirm" disabled={!draft} onClick={() => void confirm()}>✔ Confirm plan</button>
            <button className="btn-ghost" onClick={closePlan}>Close</button>
            <span className="text-muted">{draft ? (draft.ready ? 'Confirm it, then run the stages.' : 'Answer the questions or confirm as is.') : ''}</span>
          </div>
        </div>
      </div>
    </div>
  )
}

export function PlanWindow() {
  const open = useStore((s) => s.planWindow)
  return open ? <Window key={open.prefill + open.auto} prefill={open.prefill} auto={open.auto} /> : null
}
