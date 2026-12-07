import { openBrief } from '../actions/brief'
import { resetTo } from '../actions/checkpoints'
import { openPlan, progress } from '../actions/plan'
import { useStore } from '../store/store'

export function Header() {
  const connected = useStore((s) => s.connected)
  const product = useStore((s) => s.product)
  const checkpoints = useStore((s) => s.checkpoints)
  const checkpoint = useStore((s) => s.checkpoint)
  const running = useStore((s) => s.activeRunId !== null)
  const set = useStore((s) => s.set)
  const plan = useStore((s) => s.plan?.plan)
  return (
    <header className="flex h-11 items-center gap-2.5 border-b border-line bg-panel px-3">
      <span
        data-testid="conn"
        data-connected={connected}
        title={connected ? 'connected to the backend' : 'not connected to the backend'}
        className={`size-2.25 rounded-full ${connected ? 'bg-ok' : 'bg-err'}`}
      />
      <h1 className="m-0 text-[15px] font-bold tracking-wide">CadFactory</h1>
      <span data-testid="product" className="text-xs text-muted">{product || '—'}</span>
      <span className="flex-1" />
      <button className="btn-ghost btn-sm" data-testid="brief-btn" onClick={() => openBrief()}
        title="Product brief: the design intent every change is checked against">📋 Brief</button>
      <button className="btn-ghost btn-sm" data-testid="plan-btn" onClick={() => openPlan()}
        title="Development plan: stages from the brief to the product">🗺 Plan{plan ? ` ${progress(plan)}` : ''}</button>
      <select data-testid="checkpoints" className="max-w-75" title="checkpoints (newest first)" value={checkpoint}
        onChange={(e) => set({ checkpoint: e.target.value })}>
        {checkpoints.map((c) => (
          <option key={c.tag} value={c.tag}>{c.tag} — {c.summary.slice(0, 55)}</option>
        ))}
      </select>
      <button className="btn-ghost btn-sm" data-testid="reset" disabled={running || !checkpoints.length}
        title="Restore the selected checkpoint (saved as a new commit; history is kept)"
        onClick={() => void resetTo(checkpoint)}>⟲ Reset</button>
    </header>
  )
}
