import { selectAgent } from '../actions/agents'
import { insertText } from '../actions/runs'
import { useStore } from '../store/store'
import { AgentCards } from './AgentCards'
import { ChecksCard } from './ChecksCard'
import { Attention } from './Attention'
import { IntentCard } from './IntentCard'
import { PlanCard } from './PlanCard'
import { RequestBox } from './RequestBox'

function PartsAndSessions() {
  const parts = useStore((s) => s.parts)
  const sessions = useStore((s) => s.sessions)
  const list = Object.values(sessions)
  return (
    <div className="sec">
      <details open>
        <summary className="cursor-pointer text-[11px] font-bold tracking-[.06em] text-muted uppercase">
          Parts &amp; earlier agents
        </summary>
        <div className="mt-1.5 text-xs text-muted">Click a part (here or in 3D) to add its name to the request.</div>
        <div data-testid="parts-list">
          {[...parts].sort((a, b) => a.part.localeCompare(b.part)).map((p) => (
            <span key={p.part} className="chip-part" title={`owner ${p.owner}`} onClick={() => insertText(p.part)}>
              {p.part}
            </span>
          ))}
        </div>
        {list.length > 0 && (
          <div className="mt-2" data-testid="sessions">
            <div className="text-xs text-muted">Continue an earlier agent:</div>
            {list.map((a) => (
              <span key={a.agent_id} className="chip-part" title={`last: ${a.last_task}`}
                style={{ borderLeft: `3px solid ${a.color}` }} onClick={() => selectAgent(a.agent_id, true)}>
                {a.agent_id} → {a.part}
              </span>
            ))}
          </div>
        )}
      </details>
    </div>
  )
}

export function Sidebar() {
  return (
    <aside className="row-span-3 flex min-h-0 flex-col overflow-y-auto border-r border-line bg-panel">
      <RequestBox />
      <IntentCard />
      <PlanCard />
      <Attention />
      <AgentCards />
      <ChecksCard />
      <PartsAndSessions />
    </aside>
  )
}
