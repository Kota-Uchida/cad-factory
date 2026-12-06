/** Short-lived hints over the viewer: the colour legend after a geometry diff, brief changes. */
import { useStore } from '../store/store'
import { useFlash } from '../viewer/flash'

export function Legend() {
  const seq = useStore((s) => s.legendSeq)
  if (!useFlash(seq, 7000)) return null
  return (
    <div data-testid="legend" className="legend float absolute right-3 bottom-3 z-6 flex gap-3 px-2.5 py-1.5 text-xs">
      <span style={{ '--c': '#22c55e' } as React.CSSProperties}>new</span>
      <span style={{ '--c': '#3b82f6' } as React.CSSProperties}>changed</span>
      <span style={{ '--c': '#ef4444' } as React.CSSProperties}>removed</span>
    </div>
  )
}

export function Toast() {
  const toast = useStore((s) => s.toast)
  if (!useFlash(toast?.seq ?? null, 4500) || !toast) return null
  return (
    <div
      data-testid="toast"
      className="absolute top-3 left-1/2 z-7 -translate-x-1/2 rounded-lg border border-green-500 bg-green-900 px-3.5 py-1.75 text-[13px] text-green-100 shadow-lg"
    >
      {toast.text}
    </div>
  )
}
