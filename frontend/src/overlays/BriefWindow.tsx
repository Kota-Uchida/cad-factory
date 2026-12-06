/** Agree on the product brief by chatting with the AI: it drafts the brief on the right;
 * the human confirms it. Opens on first start (no brief yet) and from the 📋 Brief button. */
import { useEffect, useRef, useState } from 'react'
import { briefChat, closeBrief, confirmBrief } from '../actions/brief'
import { errorText } from '../actions/log'
import type { BriefDoc } from '../contract'
import { useStore } from '../store/store'

interface Msg {
  role: 'user' | 'ai'
  text: string
  questions?: string[]
}

const FIRST = "Before the agents start modelling, let's agree on what this product is for. Describe it: what it does, " +
  'where it is used (indoor/outdoor, rain, dust), who maintains it, and how the parts are made.'
const EDIT = 'This is the current brief. Tell me what should change — e.g. "it will also be used in heavy rain" or "make P5 a guideline".'

function Draft({ d, changes }: { d: BriefDoc; changes: string[] }) {
  return (
    <div className="draft">
      {changes.length > 0 && <><div className="k">Changes</div>{changes.map((c, i) => <div key={i} className="chg">• {c}</div>)}</>}
      <div className="k">Product</div><div><b>{d.product}</b></div><div>{d.use_case}</div>
      <div className="k">Environment</div><div>{d.environment}</div>
      <div className="k">Users</div><div>{d.users}</div>
      <div className="k">Manufacturing</div><div>{d.manufacturing}</div>
      <div className="k">Priorities</div><div>{d.priorities.join(' > ')}</div>
      <div className="k">Design principles</div>
      {d.principles.map((p) => (
        <div key={p.id} className="pr" style={{ borderLeftColor: p.severity === 'critical' ? '#dc2626' : '#52525b' }}>
          <b>{p.id} {p.title}</b><span className={`sev ${p.severity}`}>{p.severity}</span>
          <div>{p.rule}</div><div className="why">why: {p.why}</div>
        </div>
      ))}
      {d.assumptions.length > 0 && <><div className="k">Assumptions</div>
        {d.assumptions.map((a, i) => <div key={i} className="text-muted">• {a}</div>)}</>}
    </div>
  )
}

function Window({ prefill }: { prefill: string }) {
  const brief = useStore((s) => s.brief)
  const editing = !!brief?.exists
  const [msgs, setMsgs] = useState<Msg[]>([])
  const [text, setText] = useState(prefill)
  const [busy, setBusy] = useState(false)
  const [restart, setRestart] = useState(true)
  const [draft, setDraft] = useState<{ doc: BriefDoc; changes: string[]; ready: boolean } | null>(null)
  const chatEl = useRef<HTMLDivElement>(null)
  useEffect(() => {
    chatEl.current?.scrollTo({ top: chatEl.current.scrollHeight })
  }, [msgs])

  const send = async () => {
    const message = text.trim()
    if (!message || busy) return
    setMsgs((m) => [...m, { role: 'user', text: message }])
    setText('')
    setBusy(true)
    try {
      const res = await briefChat(message, restart)
      setRestart(false)
      setMsgs((m) => [...m, { role: 'ai', text: res.reply, questions: res.questions }])
      if (res.draft) setDraft({ doc: res.draft, changes: res.changes, ready: res.ready })
    } catch (err) {
      setMsgs((m) => [...m, { role: 'ai', text: errorText(err) }])
    } finally {
      setBusy(false)
    }
  }
  const confirm = async () => {
    if (!draft) return
    try {
      await confirmBrief(draft.doc, draft.changes)
    } catch (err) {
      setMsgs((m) => [...m, { role: 'ai', text: errorText(err) }])
    }
  }

  const shown = draft?.doc ?? (editing ? brief?.brief : null)
  const label = draft ? (draft.ready ? '(draft — ready to confirm)' : '(draft — questions open)')
    : editing ? `(rev ${brief?.rev}, confirmed)` : ''
  const hint = draft ? (draft.ready ? 'Ready: confirm, or keep refining.' : 'You can confirm now or answer the questions first.') : ''
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/60" data-testid="brief-window">
      <div className="grid h-[min(760px,90vh)] w-[min(1100px,94vw)] grid-cols-2 overflow-hidden rounded-xl border border-slate-600 bg-panel">
        <div className="flex min-h-0 flex-col">
          <h2 className="m-0 border-b border-line px-3.5 py-3 text-[15px]">
            {editing ? 'Edit the product brief' : 'What will this product be?'}
          </h2>
          <div ref={chatEl} className="flex-1 overflow-y-auto px-3.5 py-2.5">
            <div className="msg ai">{editing ? EDIT : FIRST}</div>
            {msgs.map((m, i) => (
              <div key={i} className={`msg ${m.role}`}>
                {m.text}
                {m.questions?.map((q, j) => (
                  <div key={j} className="q" onClick={() => setText((t) => t + (t ? '\n' : '') + q.replace(/\?.*$/, '?') + ' ')}>
                    ❓ {q}
                  </div>
                ))}
              </div>
            ))}
          </div>
          <div className="border-t border-line px-3.5 py-2.5">
            <textarea
              autoFocus
              data-testid="brief-text"
              className="h-17.5"
              value={text}
              placeholder="Describe the product: what it does, where it is used, how it is made…  (Enter = send)"
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  void send()
                }
              }}
            />
            <div className="mt-1.5 flex items-center gap-1.5">
              <button data-testid="brief-send" disabled={busy} onClick={() => void send()}>Send</button>
              <span className="text-muted">{busy ? 'thinking…' : ''}</span>
            </div>
          </div>
        </div>
        <div className="flex min-h-0 flex-col border-l border-line">
          <h2 className="m-0 border-b border-line px-3.5 py-3 text-[15px]">
            Product brief <span className="text-muted">{label}</span>
          </h2>
          <div className="flex-1 overflow-y-auto px-3.5 py-2.5">
            {shown ? <Draft d={shown} changes={draft?.changes ?? []} /> : (
              <div className="text-muted">
                The brief appears here as the AI drafts it. It is the design intent every change is checked against;
                only <b>critical</b> principles can pause a request.
              </div>
            )}
          </div>
          <div className="flex items-center gap-1.5 border-t border-line px-3.5 py-2.5">
            <button data-testid="brief-confirm" disabled={!draft} onClick={() => void confirm()}>✔ Confirm brief</button>
            {editing && <button className="btn-ghost" onClick={closeBrief}>Close</button>}
            <span className="text-muted">{hint}</span>
          </div>
        </div>
      </div>
    </div>
  )
}

export function BriefWindow() {
  const open = useStore((s) => s.briefWindow)
  // closing unmounts it, so every opening starts a fresh chat
  return open ? <Window key={open.prefill} prefill={open.prefill} /> : null
}
