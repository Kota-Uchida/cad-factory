import { insertText } from '../actions/runs'
import { useStore } from '../store/store'
import { AgentCards } from './AgentCards'
import { RequestBox } from './RequestBox'

export function Sidebar() {
  const parts = useStore((s) => s.parts)
  return (
    <aside className="row-span-3 flex min-h-0 flex-col overflow-y-auto border-r border-line bg-panel">
      <RequestBox />
      <AgentCards />
      <div className="sec">
        <div className="sec-hd">Parts</div>
        <div className="text-xs text-muted">Click a part (here or in 3D) to add its name to the request.</div>
        <div data-testid="parts-list">
          {[...parts].sort((a, b) => a.part.localeCompare(b.part)).map((p) => (
            <span key={p.part} className="chip-part" title={`owner ${p.owner}`} onClick={() => insertText(p.part)}>
              {p.part}
            </span>
          ))}
        </div>
      </div>
    </aside>
  )
}
