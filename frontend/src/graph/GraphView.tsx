/** The run graph as SVG lanes + one clickable row per step. Layout ported from the original page. */
import { useDeferredValue, useEffect, useMemo, useRef } from 'react'
import type { Event } from '../contract'
import { useStore } from '../store/store'
import { buildGraph, type Edge, type Graph, type Row } from './buildGraph'

const ROW = 28
const LANE = 24
const GX = 16
const BEND = 11
const SUB_W = 10

function layout(m: Graph) {
  const laneX: number[] = []
  let right = GX
  for (const lane of m.lanes) {
    laneX[lane.x] = right
    right += LANE + BEND * Math.max(0, ...m.rows.filter((r) => r.lane === lane.x).map((r) => r.branch || 0))
  }
  const X = (r: Row) => laneX[r.lane] + (r.branch || 0) * BEND + (r.abandoned ? SUB_W : 0)
  const Y = (r: Row) => r.i * ROW + ROW / 2
  return { X, Y, width: right + SUB_W + 8, height: m.rows.length * ROW + 6 }
}

function Svg({ m }: { m: Graph }) {
  const { X, Y, width, height } = layout(m)
  const color = (lane: number) => m.lanes[lane]?.color || '#64748b'
  // git-graph style: change lanes with a short curve inside ONE row, then run straight.
  // fork / after / undo branch: curve right below the parent, then down to the child.
  // merge / bend: down the agent lane, then curve into the target in the row above it.
  const edgePath = (e: Edge) => {
    const x1 = X(e.from), y1 = Y(e.from), x2 = X(e.to), y2 = Y(e.to)
    if (x1 === x2) return `M${x1} ${y1} L${x2} ${y2}`
    const k = ROW * 0.55
    if (e.kind === 'merge' || e.kind === 'bend') {
      const yb = Math.max(y1, y2 - ROW)
      return `M${x1} ${y1} L${x1} ${yb} C ${x1} ${yb + k}, ${x2} ${y2 - k}, ${x2} ${y2}`
    }
    const ya = Math.min(y2, y1 + ROW)
    return `M${x1} ${y1} C ${x1} ${y1 + k}, ${x2} ${ya - k}, ${x2} ${ya} L${x2} ${y2}`
  }
  const laneLines = m.lanes.flatMap((lane) => {
    const rs = m.rows.filter((r) => r.lane === lane.x && !r.abandoned)
    return [...new Set(rs.map((r) => r.branch || 0))].map((branch) => {
      const part = rs.filter((r) => (r.branch || 0) === branch)
      const a = part[0], b = part[part.length - 1]
      return <line key={`${lane.id}:${branch}`} x1={X(a)} y1={Y(a)} x2={X(a)} y2={Y(b)} stroke={lane.color} strokeWidth={2.5} opacity={0.75} />
    })
  })
  return (
    <svg width={width} height={height} className="pointer-events-none absolute top-0 left-0">
      {laneLines}
      {m.edges.map((e, i) => {
        const c = e.kind === 'merge' ? color(e.from.lane) : e.kind === 'abandoned' ? '#6b7280' : e.kind === 'after' ? '#e5e7eb' : color(e.to.lane)
        const dash = e.kind === 'after' ? '4 3' : e.kind === 'abandoned' ? '2 3' : undefined
        return (
          <g key={i}>
            {e.kind === 'bend' && e.from.lane === e.to.lane && (
              // the course the agent was on before the human redirected it
              <line x1={X(e.from)} y1={Y(e.from)} x2={X(e.from)} y2={Y(e.to) + ROW * 0.6} stroke={c} strokeWidth={2} strokeDasharray="2 3" opacity={0.5} />
            )}
            <path d={edgePath(e)} fill="none" stroke={c} strokeWidth={2} strokeDasharray={dash} strokeLinecap="round" opacity={0.9} />
          </g>
        )
      })}
      {m.rows.map((r) => {
        const x = X(r), y = Y(r), c = r.abandoned ? '#6b7280' : color(r.lane)
        if (r.kind === 'version') return <circle key={r.i} cx={x} cy={y} r={5.5} fill={r.abandoned ? '#111318' : c} stroke={c} strokeWidth={2} />
        if (r.kind === 'checkpoint') return <rect key={r.i} x={x - 6} y={y - 6} width={12} height={12} rx={2} fill="#e5e7eb" />
        if (r.kind === 'end') return <rect key={r.i} x={x - 5} y={y - 5} width={10} height={10} transform={`rotate(45 ${x} ${y})`} fill={r.status === 'merged' ? c : '#ef4444'} />
        if (r.kind === 'human') return <circle key={r.i} cx={x} cy={y} r={5} fill="#8b5cf6" />
        return <circle key={r.i} cx={x} cy={y} r={3.5} fill={r.cls === 'err' ? '#ef4444' : r.cls === 'warn' ? '#f59e0b' : c} />
      })}
    </svg>
  )
}

function Badges({ r }: { r: Row }) {
  if (r.kind !== 'version') return null
  const bl = r.builds!.at(-1)
  const gt = r.gates!.at(-1)
  return (
    <>
      <span className="bdg">v{r.version}</span>
      <span className="bdg">+{r.add} −{r.del}</span>
      {bl && <span className={`bdg ${bl.ok ? 'ok' : 'err'}`}>{bl.ok ? `build ${bl.build_s ?? ''}s` : 'build ✖'}</span>}
      {gt && <span className={`bdg ${gt.passed ? 'ok' : 'err'}`}>gate {gt.passed ? '✔' : '✖ ' + gt.conflicts.map((c) => c.type).join(',')}</span>}
      {r.tools!.length > 0 && <span className="bdg">{r.tools!.length} steps</span>}
    </>
  )
}

const hasSteps = (events: readonly Event[]) => events.some((e) => ['run.started', 'review.required', 'agent.code'].includes(e.type))

export function useGraph(): Graph | null {
  const live = useStore((s) => s.runEvents)
  const hist = useStore((s) => s.histEvents)
  const shown = useStore((s) => s.graphRun)
  const showTools = useStore((s) => s.showTools)
  const events = useDeferredValue(shown === 'live' ? live : hist) // the graph may lag a busy event stream
  return useMemo(() => (hasSteps(events) ? buildGraph(events, showTools) : null), [events, showTools])
}

export function GraphView({ m }: { m: Graph | null }) {
  const shown = useStore((s) => s.graphRun)
  const sel = useStore((s) => s.graphSel)
  const set = useStore((s) => s.set)
  const wrap = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (shown === 'live' && sel === null) wrap.current?.scrollTo({ top: wrap.current.scrollHeight })
  }, [m, shown, sel])
  if (!m) {
    return (
      <div className="flex-1 p-5 text-muted" data-testid="graph">
        {shown === 'live'
          ? "The agents' steps will appear here: one lane per agent, one node per code version. Older runs are in the menu on the right."
          : 'This run has no recorded steps.'}
      </div>
    )
  }
  const { width, height } = layout(m)
  const color = (lane: number) => m.lanes[lane]?.color || '#64748b'
  return (
    <div ref={wrap} className="relative min-w-0 flex-1 overflow-auto" data-testid="graph">
      <div className="relative" style={{ height }}>
        <Svg m={m} />
        {m.rows.map((r) => (
          <div
            key={r.i}
            data-testid={`grow-${r.kind}`}
            className={`grow-row ${r.abandoned ? 'abandoned' : ''} ${sel === r.i ? 'sel' : ''}`}
            style={{ top: r.i * ROW, paddingLeft: width }}
            onClick={() => set({ graphSel: r.i })}
          >
            {r.lane > 0 ? <span className="who" style={{ color: color(r.lane) }}>{r.agent}</span>
              : <span className="who text-muted">{r.icon ?? ''}</span>}
            <Badges r={r} />
            <span className="lbl">
              {r.kind !== 'version' && r.lane > 0 ? `${r.icon ?? ''} ` : ''}{r.label}
              {r.sub && <span className="text-muted"> ({r.sub})</span>}
            </span>
          </div>
        ))}
      </div>
    </div>
  )
}
