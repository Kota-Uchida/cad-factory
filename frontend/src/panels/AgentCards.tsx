/** One card per agent of the run: status, current step, plan, latest thought, tool calls; and
 * the box for talking to the selected agent (message / undo / stop, or continue it later). */
import { continueAgent, intervene, registerIntervene, selectAgent, sendToSelected } from '../actions/agents'
import type { AgentUpdate } from '../contract'
import { isActive } from '../store/reducer'
import { useStore } from '../store/store'
import { ReviewBox } from './ReviewBox'

function Intervene() {
  const selected = useStore((s) => s.selected)
  const live = useStore((s) => (s.selected ? s.agents[s.selected] : undefined))
  const session = useStore((s) => (s.selected ? s.sessions[s.selected] : undefined))
  const text = useStore((s) => s.ivText)
  const set = useStore((s) => s.set)
  const a = live ?? session
  if (!selected || !a) return null
  const working = !!live && isActive(live.status)
  const canContinue = !working && !!session
  if (!working && !canContinue) return null // nothing left to say to it (the code panel still follows it)
  return (
    <div className="intervene" data-testid="intervene">
      <div className="flex items-center gap-1.5">
        <b className="font-mono" style={{ color: a.color }}>{a.agent_id} → {a.part}</b>
        <span className="text-muted">
          {working ? ` working (${live.status})` : ' finished — send a follow-up'}
        </span>
      </div>
      <textarea
        ref={registerIntervene}
        data-testid="iv-text"
        value={text}
        placeholder={working ? 'Tell this agent something while it works (Enter = send)'
          : "Follow-up for this agent, e.g. 'now add two M3 holes' (Enter)"}
        onChange={(e) => set({ ivText: e.target.value })}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault()
            void sendToSelected()
          }
        }}
      />
      <div className="flex items-center gap-1.5">
        {working && <>
          <button className="btn-sm" data-testid="iv-send" onClick={() => void intervene('message')}>💬 Send</button>
          <button className="btn-ghost btn-sm" data-testid="iv-undo" title="Restore its previous version (text above = reason)"
            onClick={() => void intervene('undo')}>↶ Undo edit</button>
          <button className="btn-danger btn-sm" data-testid="iv-stop" onClick={() => void intervene('stop')}>■ Stop</button>
        </>}
        {canContinue && (
          <button className="btn-sm" data-testid="iv-continue" onClick={() => void continueAgent()}>▶ Continue</button>
        )}
        <span className="flex-1" />
        <button className="btn-ghost btn-sm" data-testid="iv-close" onClick={() => selectAgent(null)}>×</button>
      </div>
    </div>
  )
}

function Card({ a }: { a: AgentUpdate }) {
  const selected = useStore((s) => s.selected === a.agent_id)
  const thought = useStore((s) => s.thoughts[a.agent_id])
  const tools = useStore((s) => s.tools[a.agent_id])
  const review = useStore((s) => s.reviews[a.agent_id])
  const hasSession = useStore((s) => a.agent_id in s.sessions)
  const set = useStore((s) => s.set)
  const done = a.plan.filter((p) => p.state === 'done').length
  const active = a.plan.find((p) => p.state === 'active')
  const working = isActive(a.status)
  const act = (fn: () => void) => (e: React.MouseEvent) => {
    e.stopPropagation()
    fn()
  }
  return (
    <div
      data-testid={`agent-${a.agent_id}`}
      data-status={a.status}
      className={`card ${selected ? 'sel' : ''}`}
      style={{ borderLeftColor: a.color }}
      onClick={() => selectAgent(a.agent_id)}
    >
      <div className="flex items-center gap-1.5">
        <b className="min-w-0 flex-1">{a.agent_id} <span className="text-muted">→ {a.part}</span></b>
        <span className={`pill ${a.status}`}>{a.status}</span>
      </div>
      <div className="mt-0.75">{a.step}</div>
      {a.plan.length > 0 && (
        <div className="plan">
          plan {done}/{a.plan.length}
          {active && <> · <span className="active">{active.text}</span></>} · attempt {a.attempt}
        </div>
      )}
      {thought && <div className="thought">💭 {thought.text.slice(-240)}</div>}
      <div className="mt-1.25 flex flex-wrap gap-0.75">
        {(tools ?? []).slice(-8).map((c) => (
          <span key={c.call_id} className={`chip ${c.status}`} title={c.summary}>
            {c.tool.replace('_', ' ')}{c.duration_ms != null ? ` ${(c.duration_ms / 1000).toFixed(1)}s` : ''}
          </span>
        ))}
      </div>
      {review && <ReviewBox r={review} />}
      <div className="mt-1.5 flex gap-1.25">
        {working ? <>
          <button className="btn-ghost btn-sm" title="Message" onClick={act(() => selectAgent(a.agent_id, true))}>💬</button>
          <button className="btn-ghost btn-sm" title="Undo its last edit" onClick={act(() => {
            selectAgent(a.agent_id)
            void intervene('undo')
          })}>↶</button>
          <button className="btn-danger btn-sm" title="Stop this agent" onClick={act(() => {
            selectAgent(a.agent_id)
            void intervene('stop')
          })}>■</button>
        </> : hasSession && (
          <button className="btn-ghost btn-sm" onClick={act(() => selectAgent(a.agent_id, true))}>💬 Continue</button>
        )}
        <span className="flex-1" />
        <button
          className="btn-ghost btn-sm"
          data-testid={`code-${a.agent_id}`}
          onClick={act(() => set({ selected: a.agent_id, codeOpen: true }))}
        >
          &lt;/&gt; code
        </button>
      </div>
    </div>
  )
}

export function AgentCards() {
  const agents = useStore((s) => s.agents)
  const list = Object.values(agents)
  return (
    <div className="sec flex-1">
      <div className="sec-hd">Agents <span className="text-muted">{list.length || ''}</span></div>
      <Intervene />
      <div data-testid="agents">
        {list.length ? list.map((a) => <Card key={a.agent_id} a={a} />)
          : <div className="text-muted">No agents yet. Write a request and press Run.</div>}
      </div>
    </div>
  )
}
