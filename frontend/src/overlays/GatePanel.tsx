/** Latest geometry-gate verdict and its conflicts (top right of the viewer). */
import { useStore } from '../store/store'

export function GatePanel() {
  const g = useStore((s) => s.gate)
  return (
    <div data-testid="gate" className="float absolute top-2.5 right-2.5 z-5 max-w-105 px-2.5 py-1.5 text-xs">
      {!g ? <span className="text-muted">gate: –</span> : (
        <>
          <b className={g.passed ? 'text-ok' : 'text-err'}>
            gate {g.scope}{g.agent_id ? ` · ${g.agent_id}` : ''}: {g.passed ? 'PASS' : 'FAIL'}
          </b>{' '}
          <span className="text-muted">{g.duration_ms} ms</span>
          {g.conflicts.map((c) => (
            <div key={c.id} className={c.severity === 'error' ? 'text-err' : 'text-warn'}>{c.type}: {c.message}</div>
          ))}
        </>
      )}
    </div>
  )
}
