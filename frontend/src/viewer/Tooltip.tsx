/** Part name + size under the pointer (hover in the viewer). */
import { isActive } from '../store/reducer'
import { useStore } from '../store/store'

export function Tooltip() {
  const hover = useStore((s) => s.hover)
  const info = useStore((s) => (hover ? s.parts.find((p) => p.part === hover.part) : undefined))
  const agent = useStore((s) =>
    hover ? Object.values(s.agents).find((a) => a.part === hover.part && isActive(a.status)) : undefined)
  const pick = useStore((s) => s.pickHover)
  if (!hover) return null
  if (pick) {
    return (
      <div data-testid="tooltip" className="pointer-events-none fixed z-30 max-w-90 rounded-md border border-slate-600 bg-[#0e1014]/95 px-2.5 py-1.5 text-xs"
        style={{ left: hover.x + 14, top: hover.y + 14 }}>
        <b className="font-mono">{pick.title}</b>
        <div>{pick.label}</div>
        <div className="text-muted">click: reference it · C: ask about it</div>
      </div>
    )
  }
  const size = info ? info.bbox.max.map((v, i) => Math.round(v - info.bbox.min[i])).join(' × ') + ' mm' : ''
  return (
    <div
      data-testid="tooltip"
      className="pointer-events-none fixed z-30 max-w-90 rounded-md border border-slate-600 bg-[#0e1014]/95 px-2.5 py-1.5 text-xs"
      style={{ left: hover.x + 14, top: hover.y + 14 }}
    >
      <b className="font-mono">{hover.part}</b>
      {agent && <div style={{ color: agent.color }}>being edited by {agent.agent_id} ({agent.status})</div>}
      {info && (
        <div className="text-muted">
          owner {info.owner} · {size}
          {info.mass_g ? ` · ${Math.round(info.mass_g)} g` : ''}
        </div>
      )}
      <div className="text-muted">click: add name · <b>C</b> / Ctrl+click: ask about this spot · Alt: pick a feature</div>
    </div>
  )
}
