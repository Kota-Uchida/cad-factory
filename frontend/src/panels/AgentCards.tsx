/** One card per agent of the run: status, current step, plan, latest thought, tool calls. */
import type { AgentUpdate } from '../contract'
import { useStore } from '../store/store'

function Card({ a }: { a: AgentUpdate }) {
  const selected = useStore((s) => s.selected === a.agent_id)
  const thought = useStore((s) => s.thoughts[a.agent_id])
  const tools = useStore((s) => s.tools[a.agent_id])
  const set = useStore((s) => s.set)
  const done = a.plan.filter((p) => p.state === 'done').length
  const active = a.plan.find((p) => p.state === 'active')
  return (
    <div
      data-testid={`agent-${a.agent_id}`}
      data-status={a.status}
      className={`card ${selected ? 'sel' : ''}`}
      style={{ borderLeftColor: a.color }}
      onClick={() => set({ selected: a.agent_id })}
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
      <div className="mt-1.5 flex gap-1.25">
        <span className="flex-1" />
        <button
          className="btn-ghost btn-sm"
          data-testid={`code-${a.agent_id}`}
          onClick={(e) => {
            e.stopPropagation()
            set({ selected: a.agent_id, codeOpen: true })
          }}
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
      <div data-testid="agents">
        {list.length ? list.map((a) => <Card key={a.agent_id} a={a} />)
          : <div className="text-muted">No agents yet. Write a request and press Run.</div>}
      </div>
    </div>
  )
}
