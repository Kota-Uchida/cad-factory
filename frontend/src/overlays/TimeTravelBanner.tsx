import { endTimeTravel } from '../actions/history'
import { useStore } from '../store/store'

/** Shown while the viewer displays a saved version instead of the live state. */
export function TimeTravelBanner() {
  const tt = useStore((s) => s.timeTravel)
  if (!tt) return null
  return (
    <div data-testid="time-travel"
      className="absolute top-2.5 left-1/2 z-6 -translate-x-1/2 rounded-lg border border-indigo-500 bg-indigo-900 px-3 py-1.5 text-xs shadow-lg">
      🕒 Viewing <b>{tt.agent} v{tt.version}</b> of <span className="font-mono">{tt.part}</span>{tt.abandoned ? ' (undone)' : ''}
      &nbsp;<button className="btn-sm" onClick={endTimeTravel}>Back to live</button>
    </div>
  )
}
