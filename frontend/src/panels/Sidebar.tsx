import { useStore } from '../store/store'

export function Sidebar() {
  const status = useStore((s) => s.status)
  const parts = useStore((s) => s.parts)
  return (
    <aside className="row-span-3 flex min-h-0 flex-col overflow-y-auto border-r border-line bg-panel">
      <div className="sec">
        <div className="sec-hd">Request</div>
        <div data-testid="status" className="text-xs text-muted">{status}</div>
      </div>
      <div className="sec">
        <div className="sec-hd">Agents</div>
        <div className="text-muted">No agents yet.</div>
      </div>
      <div className="sec">
        <div className="sec-hd">Parts</div>
        <div data-testid="parts-list">
          {parts.map((p) => (
            <span key={p.part} className="chip-part" title={`owner ${p.owner}`}>{p.part}</span>
          ))}
        </div>
      </div>
    </aside>
  )
}
