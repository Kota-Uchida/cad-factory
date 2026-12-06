/** Details of the selected graph row; for a code version: builds, checks, steps, the diff,
 * and "show this version in 3D" (time travel). */
import { startTimeTravel } from '../actions/history'
import { DiffLines } from '../overlays/DiffLines'
import type { Graph, Row } from './buildGraph'

const TITLES: Record<string, string> = {
  plan: 'Plan', review: 'Design review', gate: 'Final gate', checkpoint: 'Checkpoint', proposal: 'Suggestion',
  finish: 'Run finished', human: 'Your intervention', end: 'Agent finished', tool: 'Tool step',
}

function Version({ r, color }: { r: Row; color: string }) {
  const e = r.ev.type === 'agent.code' ? r.ev : null
  const ok = r.builds!.filter((b) => b.ok).at(-1)
  return (
    <>
      <h3 style={{ color }}>
        {r.agent} · v{r.version} {r.abandoned && <span className="pill err">undone</span>}
      </h3>
      <div className="font-mono text-[11px] text-muted">{r.vid}{r.parent ? ` ← ${r.parent}` : ' (first version)'}</div>
      <div className="mt-1.5">
        {ok?.glb_url ? (
          <button className="btn-sm" data-testid="tt-show" onClick={() => startTimeTravel({
            agent: r.agent!, version: r.version!, part: e?.part ?? '', url: ok.glb_url!, color, abandoned: !!r.abandoned,
          })}>👁 Show this version in 3D</button>
        ) : <span className="text-muted">no successful build of this version</span>}
      </div>
      <div className="k">Why (agent's narration)</div><div>{r.label}</div>
      <div className="k">Builds &amp; checks</div>
      <div className="tl">
        {r.builds!.map((b, i) => (
          <div key={i}>{b.ok ? '✔' : '✖'} {b.kind} build {b.build_s ? `${b.build_s} s` : ''} {b.ok ? '' : b.message}</div>
        ))}
        {r.gates!.map((g, i) => (
          <div key={`g${i}`}>
            {g.passed ? '✔ gate passed' : '✖ gate failed'}
            {g.conflicts.map((c) => <div key={c.id} className="text-muted">· {c.type}: {c.message}</div>)}
          </div>
        ))}
        {!r.builds!.length && !r.gates!.length && <div className="text-muted">–</div>}
      </div>
      <div className="k">Steps after saving</div>
      <div className="tl">
        {r.tools!.length ? r.tools!.map((t, i) => (
          <div key={i}>
            {t.status === 'ok' ? '·' : '✖'} <b className="font-mono">{t.tool}</b> {t.duration_ms ? `${(t.duration_ms / 1000).toFixed(1)} s` : ''}{' '}
            <span className="text-muted">{t.summary}</span>
          </div>
        )) : <div className="text-muted">–</div>}
      </div>
      <div className="k">Code change (+{r.add} −{r.del})</div>
      <pre className="code">{e?.diff ? <DiffLines diff={e.diff} /> : e?.content}</pre>
    </>
  )
}

function Other({ r }: { r: Row }) {
  const ev = r.ev
  return (
    <>
      <h3>{r.icon ?? ''} {TITLES[r.kind] ?? r.kind}</h3>
      <div>{r.label}</div>
      {ev.type === 'run.started' && <>
        <div className="k">Agents</div>
        {ev.agents.map((a) => (
          <div key={a.agent_id}>
            <b style={{ color: a.color }}>{a.agent_id}</b> → {a.part}: {a.task}
            {a.after && <span className="text-muted"> (after {a.after})</span>}
          </div>
        ))}
        <div className="k">Forked from</div><div className="font-mono">{ev.base_commit ?? '?'}</div>
      </>}
      {(ev.type === 'review.required' || ev.type === 'review.noted') && ev.conflicts.length > 0 && <>
        <div className="k">Details</div>
        {ev.conflicts.map((c) => <div key={c.principle_id}>• {c.principle_id} {c.principle} — {c.explanation}</div>)}
      </>}
      {ev.type === 'gate.report' && ev.conflicts.length > 0 && <>
        <div className="k">Details</div>
        {ev.conflicts.map((c) => <div key={c.id}>• {c.type} — {c.message}</div>)}
      </>}
      {ev.type === 'review.required' && ev.alternatives.length > 0 && <>
        <div className="k">Alternatives offered</div>
        {ev.alternatives.map((a, i) => <div key={i}>• {a.title}</div>)}
      </>}
      {ev.type === 'checkpoint.created' && ev.merged.length > 0 && <>
        <div className="k">Merged versions</div>
        {ev.merged.map((m, i) => <div key={i} className="font-mono">{m.agent_id} → {m.part} @ {m.version_id ?? '?'}</div>)}
      </>}
      {ev.type === 'proposal.created' && <><div className="k">Reason</div><div>{ev.reason}</div></>}
    </>
  )
}

export function Detail({ m, sel }: { m: Graph; sel: number }) {
  const r = m.rows[sel]
  if (!r) return null
  return (
    <div className="detail w-110 overflow-auto border-l border-line px-3 py-2.5" data-testid="detail">
      {r.kind === 'version' ? <Version r={r} color={m.lanes[r.lane]?.color ?? '#64748b'} /> : <Other r={r} />}
    </div>
  )
}
