/** The run graph: one lane per agent, one node per saved code version (git-graph style).
 * Pure: the events of one run -> lanes, rows and edges. Ported from the original live page. */
import type { AgentBuild, AgentTool, Event, GateReport } from '../contract'

export interface Lane {
  id: string
  label: string
  color: string
  x: number
}

export type RowKind =
  | 'review' | 'plan' | 'version' | 'gate' | 'tool' | 'human' | 'end' | 'checkpoint' | 'proposal' | 'finish'

export interface Row {
  i: number
  kind: RowKind
  lane: number
  label: string
  ev: Event
  agent?: string
  icon?: string
  sub?: string
  cls?: 'ok' | 'err' | 'warn'
  /** sideways offset: a human message bent the agent's course */
  branch?: number
  /** a version that was undone (not an ancestor of the agent's last version) */
  abandoned?: boolean
  // version rows
  vid?: string
  parent?: string | null
  version?: number
  add?: number
  del?: number
  builds?: AgentBuild[]
  gates?: GateReport[]
  tools?: AgentTool[]
  // end rows
  status?: string
}

export type EdgeKind = 'fork' | 'abandoned' | 'merge' | 'after' | 'bend'

export interface Edge {
  from: Row
  to: Row
  kind: EdgeKind
}

export interface Graph {
  lanes: Lane[]
  rows: Row[]
  edges: Edge[]
}

const MAIN_COLOR = '#94a3b8'
const AGENT_COLOR = '#64748b'
const RECEIVED = 'Received during the run: '

const diffStats = (diff: string | null) => {
  const lines = (diff ?? '').split('\n')
  return {
    add: lines.filter((l) => l.startsWith('+') && !l.startsWith('+++')).length,
    del: lines.filter((l) => l.startsWith('-') && !l.startsWith('---')).length,
  }
}

export function buildGraph(events: readonly Event[], showTools = false): Graph {
  const lanes: Lane[] = [{ id: '_main', label: 'main', color: MAIN_COLOR, x: 0 }]
  const laneOf = new Map<string, number>()
  const agentColor = new Map<string, string>()
  const after = new Map<string, string>()
  const ensureLane = (agent: string, color?: string) => {
    if (!laneOf.has(agent)) {
      laneOf.set(agent, lanes.length)
      lanes.push({ id: agent, label: agent, color: color || AGENT_COLOR, x: lanes.length })
    }
    return laneOf.get(agent)!
  }
  const evs = [...events].sort((a, b) => a.seq - b.seq)
  for (const e of evs) {
    if (e.type !== 'run.started') continue
    for (const a of e.agents) {
      agentColor.set(a.agent_id, a.color)
      ensureLane(a.agent_id, a.color)
      if (a.after) after.set(a.agent_id, a.after)
    }
  }
  const partToAgent = new Map<string, string>()
  for (const e of evs) if ('agent_id' in e && e.agent_id && 'part' in e && e.part) partToAgent.set(e.part, e.agent_id)

  const rows: Row[] = []
  const vrow = new Map<string, Row>()
  const lastThought = new Map<string, string>()
  const rowOfAgentEnd = new Map<string, Row>()
  // a message from the human bends the agent's lane: later rows move one step to the side
  const bend = new Map<string, number>()
  const tail = new Map<string, Row>()
  const bends: Edge[] = []
  const origin = new Map<string, Row>()
  let requestRow: Row | null = null
  const planned = new Set(evs.flatMap((e) => (e.type === 'run.started' ? e.agents.map((a) => a.agent_id) : [])))
  const addRow = (r: Omit<Row, 'i'>): Row => {
    const row = r as Row
    row.i = rows.length
    rows.push(row)
    if (row.lane > 0 && row.agent) {
      row.branch = bend.get(row.agent) || 0
      tail.set(row.agent, row)
      if (!planned.has(row.agent) && !origin.has(row.agent) && requestRow) origin.set(row.agent, requestRow)
    }
    return row
  }

  let planRow: Row | null = null
  let ckRow: Row | null = null
  for (const e of evs) {
    switch (e.type) {
      case 'review.required':
        addRow({ kind: 'review', lane: 0, icon: '⚖', label: `review: conflict — ${e.summary}`, cls: 'warn', ev: e })
        break
      case 'review.noted':
        addRow({ kind: 'review', lane: 0, icon: '⚖', label: `review note (proceeding): ${e.summary}`, ev: e })
        break
      case 'review.resolved':
        addRow({ kind: 'review', lane: 0, icon: '⚖', label: `decision: ${e.decision}${e.prompt ? ' → ' + e.prompt : ''}`, ev: e })
        break
      case 'run.started':
        planRow = addRow({ kind: 'plan', lane: 0, icon: '🗺', label: e.prompt,
          sub: e.agents.map((a) => `${a.agent_id}→${a.part}`).join(', '), ev: e })
        break
      case 'agent.thought':
        if (e.done) lastThought.set(e.agent_id, e.text)
        break
      case 'agent.code': {
        if (e.status !== 'saved') break
        const lane = ensureLane(e.agent_id, agentColor.get(e.agent_id))
        const r = addRow({
          kind: 'version', lane, agent: e.agent_id, vid: e.version_id || `${e.agent_id}:v${e.version}`,
          parent: e.parent_id, version: e.version, label: lastThought.get(e.agent_id) || `saved parts/${e.part}.py`,
          ...diffStats(e.diff), builds: [], gates: [], tools: [], ev: e,
        })
        lastThought.delete(e.agent_id)
        vrow.set(r.vid!, r)
        break
      }
      case 'agent.build': {
        const r = e.version_id ? vrow.get(e.version_id) : undefined
        if (r) r.builds!.push(e)
        break
      }
      case 'gate.report':
        if (e.scope === 'final') {
          addRow({ kind: 'gate', lane: 0, icon: e.passed ? '✔' : '✖', ev: e, cls: e.passed ? 'ok' : 'err',
            label: `final gate ${e.passed ? 'passed' : 'failed'}${e.conflicts.length ? ': ' + e.conflicts.map((c) => c.type).join(', ') : ''}` })
        } else {
          const r = e.version_id ? vrow.get(e.version_id) : undefined
          if (r) r.gates!.push(e)
        }
        break
      case 'agent.tool': {
        if (e.status === 'started') break
        const r = e.version_id ? vrow.get(e.version_id) : undefined
        if (r) r.tools!.push(e)
        else if (showTools) {
          const lane = ensureLane(e.agent_id, agentColor.get(e.agent_id))
          addRow({ kind: 'tool', lane, agent: e.agent_id, icon: '·', label: `${e.tool} ${e.status} — ${e.summary}`, ev: e })
        }
        break
      }
      case 'log':
        if (e.message.startsWith(RECEIVED)) {
          requestRow = addRow({ kind: 'human', lane: 0, icon: '✋', label: `you, during the run: ${e.message.slice(RECEIVED.length)}`, ev: e })
        }
        break
      case 'agent.message': {
        const lane = ensureLane(e.agent_id, agentColor.get(e.agent_id))
        const redirect = e.action === 'message' || e.action === 'continue'
        const from = tail.get(e.agent_id) || planRow
        if (e.action === 'continue') rowOfAgentEnd.delete(e.agent_id) // it will finish again
        if (redirect) bend.set(e.agent_id, Math.min((bend.get(e.agent_id) || 0) + 1, 3))
        const r = addRow({ kind: 'human', lane, agent: e.agent_id, icon: '✋',
          label: `you: ${e.action}${e.text ? ' — ' + e.text : ''}`, ev: e })
        if (redirect && from) bends.push({ from, to: r, kind: 'bend' })
        break
      }
      case 'agent.update':
        if (['merged', 'failed', 'cancelled'].includes(e.status) && !rowOfAgentEnd.has(e.agent_id)) {
          const lane = ensureLane(e.agent_id, e.color)
          rowOfAgentEnd.set(e.agent_id, addRow({ kind: 'end', lane, agent: e.agent_id, status: e.status,
            icon: e.status === 'merged' ? '◆' : '✖', label: `${e.status}: ${e.step}`, ev: e }))
        }
        break
      case 'checkpoint.created':
        ckRow = addRow({ kind: 'checkpoint', lane: 0, icon: '⚑', label: `${e.checkpoint_id} — ${e.summary}`, ev: e })
        break
      case 'proposal.created':
        addRow({ kind: 'proposal', lane: 0, icon: '💡', label: e.title, ev: e })
        break
      case 'run.finished':
        addRow({ kind: 'finish', lane: 0, icon: '■', label: `${e.outcome}: ${e.summary}`,
          cls: e.outcome === 'succeeded' ? 'ok' : 'err', ev: e })
        break
    }
  }

  // per agent: mainline = ancestors of the last saved version; the rest was undone (abandoned)
  const byAgent = new Map<string, Row[]>()
  for (const r of rows) if (r.kind === 'version') byAgent.set(r.agent!, [...(byAgent.get(r.agent!) ?? []), r])
  for (const vs of byAgent.values()) {
    const main = new Set<string>()
    let cur: Row | undefined = vs[vs.length - 1]
    while (cur) {
      main.add(cur.vid!)
      cur = cur.parent ? vrow.get(cur.parent) : undefined
    }
    for (const v of vs) v.abandoned = !main.has(v.vid!)
  }

  const edges: Edge[] = [...bends]
  const first = new Map<string, Row>()
  const last = new Map<string, Row>()
  for (const r of rows) {
    if (r.lane > 0 && !r.abandoned && r.agent) {
      if (!first.has(r.agent)) first.set(r.agent, r)
      last.set(r.agent, r)
    }
  }
  for (const r of rows) {
    if (r.kind !== 'version') continue
    const p = r.parent ? vrow.get(r.parent) : undefined
    if (p) {
      if (r.abandoned || p.abandoned || p.lane !== r.lane) edges.push({ from: p, to: r, kind: r.abandoned ? 'abandoned' : 'fork' })
    } else if (planRow && first.get(r.agent!) === r && !r.branch) {
      edges.push({ from: origin.get(r.agent!) || planRow, to: r, kind: 'fork' })
    }
  }
  for (const [agent, f] of first) {
    if (f.kind !== 'version' && planRow && !f.branch) edges.push({ from: origin.get(agent) || planRow, to: f, kind: 'fork' })
  }
  for (const end of rowOfAgentEnd.values()) if (end.status === 'merged' && ckRow) edges.push({ from: end, to: ckRow, kind: 'merge' })
  for (const [agent, part] of after) {
    const pred = partToAgent.get(part)
    const a = pred ? last.get(pred) : undefined
    const b = first.get(agent)
    if (a && b) edges.push({ from: (pred && rowOfAgentEnd.get(pred)) || a, to: b, kind: 'after' })
  }
  return { lanes, rows, edges }
}
