/** Engineering checks at a glance (DESIGN §6.1): mass, centre of gravity and tip-over angle,
 * and the findings. Click a finding to see it in 3D; "Fix" turns it into a request. Advisory:
 * nothing here blocks a merge. */
import { fixFinding, isStale, runChecks, selectFinding, SEVERITY_ICON } from '../actions/checks'
import { useStore } from '../store/store'

export function ChecksCard() {
  const checks = useStore((s) => s.checks)
  const commit = useStore((s) => s.commit)
  const sel = useStore((s) => s.checksSel)
  const show = useStore((s) => s.checksShow)
  const running = useStore((s) => s.checksRunning)
  const set = useStore((s) => s.set)
  const issues = checks?.findings.filter((f) => f.severity !== 'info') ?? []
  const mass = checks?.mass
  return (
    <div className="sec" data-testid="checks-card">
      <details open>
        <summary className="cursor-pointer text-[11px] font-bold tracking-[.06em] text-muted uppercase">
          Engineering checks{checks ? ` · ${issues.length ? `${issues.length} issue${issues.length > 1 ? 's' : ''}` : 'ok'}` : ''}
        </summary>
        {!checks && <div className="mt-1.5 text-xs text-muted">Not checked yet: checks run after every merge.</div>}
        {checks && isStale(checks, commit) && (
          <div className="mt-1.5 text-xs text-muted" data-testid="checks-stale">The assembly changed: checking again…</div>
        )}
        {mass && (
          <div className="mt-1.5 text-xs" data-testid="checks-mass">
            {fmtMass(mass.total_mass_g)} · CoG {mass.cog.map((v) => Math.round(v)).join(', ')} mm
            {mass.tip_angle_deg !== null && (
              <div className={mass.tip_angle_deg <= 0 ? 'text-err' : ''}>
                {mass.tip_angle_deg <= 0
                  ? `Falls over ${mass.tip_direction}`
                  : `Tips ${mass.tip_direction} on a ${mass.tip_angle_deg}° slope`}
              </div>
            )}
          </div>
        )}
        {checks && issues.length === 0 && <div className="mt-1.5 text-xs text-ok" data-testid="checks-ok">No issues found.</div>}
        <div className="mt-1" data-testid="checks-findings">
          {issues.map((f) => (
            <div key={f.id} data-testid={`finding-${f.id}`}
              className={`my-1 cursor-pointer rounded-md border px-1.5 py-1 text-xs ${sel === f.id ? 'border-accent bg-line' : 'border-line'}`}
              title={f.detail} onClick={() => selectFinding(f.id)}>
              <div className="flex items-start gap-1">
                <span>{SEVERITY_ICON[f.severity]}</span>
                <span className="flex-1">{f.title}</span>
                {f.fix_prompt && (
                  <button className="btn-sm" data-testid="finding-fix" title={f.fix_prompt}
                    onClick={(e) => { e.stopPropagation(); fixFinding(f) }}>Fix</button>
                )}
              </div>
              {sel === f.id && <div className="mt-0.5 text-muted">{f.detail}</div>}
            </div>
          ))}
        </div>
        <div className="mt-1.5 flex items-center gap-1.5">
          <button className="btn-sm" data-testid="checks-run" disabled={running} onClick={() => void runChecks()}>
            {running ? '🩺 Checking…' : '🩺 Check now'}
          </button>
          <span className="flex-1" />
          {checks && (
            <label className="text-xs text-muted">
              <input type="checkbox" className="mr-1 align-middle" data-testid="checks-show" checked={show}
                onChange={(e) => set({ checksShow: e.target.checked })} />show in 3D
            </label>
          )}
        </div>
      </details>
    </div>
  )
}

const fmtMass = (g: number) => (g >= 1000 ? `${(g / 1000).toFixed(2)} kg` : `${Math.round(g)} g`)
