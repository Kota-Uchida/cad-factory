/** All server events go through applyEvent: a pure function, unit-tested without a browser.
 *
 * Each A5 step adds the slices it needs (runs, agents, attention, graph, ...).
 */
import type {
  AgentCode,
  AgentDiff,
  AgentReview,
  AgentSignoffRequired,
  AgentUpdate,
  ChecksResult,
  Conflict,
  Event,
  GateReport,
  IntentParsed,
  PartInfo,
  ProposalCreated,
  ReviewNoted,
  ReviewRequired,
  RunStarted,
  ToolStatus,
} from '../contract'

export type LogLevel = 'debug' | 'info' | 'warning' | 'error'

export interface LogLine {
  ts: string
  text: string
  level: LogLevel
}

/** A new part is drawn green, a changed one blue (the legend in the viewer). */
export type WorkColor = 'new' | 'changed'

/** An agent's working copy in 3D: its ghost (where it aims) and its latest build. */
export interface Work {
  part: string
  ghost: string | null
  current: string | null
  /** fixed when `current` loads, so an agent turns blue with its changed version */
  color: WorkColor
}

export interface ToolChip {
  call_id: string
  tool: string
  status: ToolStatus | 'human'
  summary: string
  duration_ms: number | null
}

export interface Thought {
  text: string
  kind: 'reasoning' | 'message'
}

/** Cards in "Needs your attention": a blocking review, an agent waiting for your sign-off on
 * its visual review, a non-blocking note, a suggestion. */
export type Attention =
  | { kind: 'review'; key: string; e: ReviewRequired }
  | { kind: 'signoff'; key: string; e: AgentSignoffRequired }
  | { kind: 'fyi'; key: string; e: ReviewNoted }
  | { kind: 'proposal'; key: string; e: ProposalCreated }

export interface State {
  /** merged assembly: the base layer of the viewer */
  parts: PartInfo[]
  commit: string | null
  product: string
  log: LogLine[]
  status: string

  /** the run a request was accepted into, until it finishes (from POST /api/runs or run.started) */
  activeRunId: string | null
  lastFinishedRunId: string | null
  /** the current (or last) run's plan */
  run: RunStarted | null
  /** how the server read the sketch of the current (or last) run (DESIGN §8) */
  intent: IntentParsed | null
  agents: Record<string, AgentUpdate>
  /** add | edit, from the planner's task */
  agentAction: Record<string, 'add' | 'edit'>
  /** agents the human changed with a message or undo: drawn blue */
  changed: Record<string, true>
  thoughts: Record<string, Thought>
  tools: Record<string, ToolChip[]>
  code: Record<string, AgentCode>
  work: Record<string, Work>
  /** latest geometry diff per agent, shown for a few seconds */
  diffs: Record<string, AgentDiff & { color: WorkColor }>
  /** the latest visual review of each agent's part (DESIGN §6.2) */
  reviews: Record<string, AgentReview>
  gate: GateReport | null
  clashes: Conflict[]
  /** agent whose card is selected (code panel, later messages) */
  selected: string | null

  /** the live run's events for the graph (no streaming fragments), and which run they belong to */
  runEvents: Event[]
  runEventsId: string | null
  attention: Attention[]
  /** parts a new proposal is about: they glow for a moment */
  glow: { seq: number; parts: string[] } | null

  /** seq of the last event that should flash the colour legend / a toast */
  legendSeq: number | null
  toast: { seq: number; text: string } | null

  /** the last engineering checks (DESIGN §6.1): advisory findings and mass properties */
  checks: ChecksResult | null

  /** when the page opened (ms): a replayed run that finished before that is not shown */
  openedAt: number
}

export const MAX_LOG = 2000
export const MAX_TOOLS = 50
export const ACTIVE = ['planning', 'ghosting', 'modelling', 'building', 'verifying', 'repairing', 'waiting_human'] as const

export const isActive = (status: string) => (ACTIVE as readonly string[]).includes(status)

const runSlices = {
  activeRunId: null,
  run: null,
  intent: null,
  agents: {},
  agentAction: {},
  changed: {},
  thoughts: {},
  tools: {},
  code: {},
  work: {},
  diffs: {},
  reviews: {},
  gate: null,
  clashes: [],
  selected: null,
  legendSeq: null,
  attention: [],
  glow: null,
  runEvents: [],
  runEventsId: null,
} satisfies Partial<State>

export const initialState: State = {
  parts: [],
  commit: null,
  product: '',
  log: [],
  status: 'idle',
  lastFinishedRunId: null,
  toast: null,
  checks: null,
  openedAt: 0,
  ...runSlices,
}

function addLog(s: State, ts: string, text: string, level: LogLevel = 'info'): State {
  const log = [...s.log, { ts, text, level }]
  return { ...s, log: log.length > MAX_LOG ? log.slice(-MAX_LOG) : log }
}

const colorOf = (s: State, agentId: string): WorkColor =>
  s.changed[agentId] || s.agentAction[agentId] === 'edit' ? 'changed' : 'new'

const without = <T>(rec: Record<string, T>, key: string): Record<string, T> => {
  if (!(key in rec)) return rec
  const rest = { ...rec }
  delete rest[key]
  return rest
}

function addTool(s: State, agentId: string, chip: ToolChip): State {
  const list = [...(s.tools[agentId] ?? [])]
  const i = list.findIndex((c) => c.call_id === chip.call_id)
  if (i >= 0) list[i] = chip
  else list.push(chip)
  return { ...s, tools: { ...s.tools, [agentId]: list.slice(-MAX_TOOLS) } }
}

function onAgentUpdate(s: State, e: AgentUpdate): State {
  const prev = s.work[e.agent_id] ?? { part: e.part, ghost: null, current: null, color: colorOf(s, e.agent_id) }
  const work: Work = { ...prev, part: e.part }
  if (e.assets.ghost) work.ghost = e.assets.ghost
  if (e.assets.current && e.assets.current !== prev.current) {
    work.current = e.assets.current
    work.color = colorOf(s, e.agent_id)
  }
  const ended = ['merged', 'failed', 'cancelled'].includes(e.status)
  return {
    ...s,
    agents: { ...s.agents, [e.agent_id]: e },
    work: { ...s.work, [e.agent_id]: work },
    diffs: ended ? without(s.diffs, e.agent_id) : s.diffs,
  }
}

const secs = (ms: number | null) => (ms ? ` ${(ms / 1000).toFixed(1)}s` : '')

/** Streaming fragments are not graph steps (the server does not persist them either). */
const isFragment = (e: Event) =>
  (e.type === 'agent.thought' && !e.done) || (e.type === 'agent.code' && e.status === 'typing')

function recordRunEvent(s: State, e: Event): State {
  if (!e.run_id || isFragment(e)) return s
  if (e.run_id !== s.runEventsId) return { ...s, runEvents: [e], runEventsId: e.run_id }
  return { ...s, runEvents: [...s.runEvents, e] }
}

/** A replayed run that ended before this page opened: the page starts clean instead. */
const isStaleFinish = (s: State, e: Event) => e.type === 'run.finished' && Date.parse(e.ts) < s.openedAt - 1000

export function applyEvent(s: State, e: Event): State {
  const next = reduce(s, e)
  return isStaleFinish(s, e) ? next : recordRunEvent(next, e)
}

function reduce(s: State, e: Event): State {
  switch (e.type) {
    case 'assembly.updated':
      // the merged parts replace every working copy and clash overlay
      return addLog({ ...s, parts: e.parts, commit: e.commit, work: {}, clashes: [] }, e.ts,
        `◆ assembly: ${e.parts.map((p) => p.part).join(', ')}`)

    case 'brief.updated':
      return addLog({
        ...s,
        product: e.product,
        toast: e.changes.length ? { seq: e.seq, text: '🎯 ' + e.changes.join(' · ') } : s.toast,
      }, e.ts, `📋 brief rev ${e.rev}: ${e.product}${e.changes.length ? ' — ' + e.changes.join('; ') : ''}`)

    case 'run.started': {
      const keep = e.agents.length === 1 && e.agents[0].agent_id === s.selected ? s.selected : null
      const agentAction = Object.fromEntries(
        e.agents.map((a) => [a.agent_id, /^edit/.test(a.task) ? 'edit' : 'add'] as const))
      return addLog({
        ...s,
        activeRunId: e.run_id,
        run: e,
        intent: s.intent?.run_id === e.run_id ? s.intent : null,
        agentAction,
        changed: {},
        agents: {},
        thoughts: {},
        tools: {},
        code: {},
        reviews: {},
        selected: keep,
        status: `▶ running: ${e.agents.map((a) => `${a.agent_id}→${a.part}`).join(', ')}`,
      }, e.ts, `▶ run ${e.run_id}: ${e.prompt}`)
    }

    case 'run.finished': {
      if (isStaleFinish(s, e)) {
        return { ...s, ...runSlices, status: 'idle', lastFinishedRunId: e.run_id }
      }
      return addLog({
        ...s,
        activeRunId: null,
        lastFinishedRunId: e.run_id,
        status: `■ ${e.outcome}: ${e.summary}`,
      }, e.ts, `■ ${e.outcome}: ${e.summary}`)
    }

    case 'intent.parsed': {
      const q = e.intent.open_questions
      return addLog({ ...s, intent: e }, e.ts, q.length
        ? `✏️ sketch unclear: ${q.join(' ')}`
        : `✏️ sketch read: ${e.intent.summary}`, q.length ? 'warning' : 'info')
    }

    case 'agent.update':
      return onAgentUpdate(s, e)

    case 'agent.thought':
      return { ...s, thoughts: { ...s.thoughts, [e.agent_id]: { text: e.text, kind: e.kind } } }

    case 'agent.tool': {
      const next = addTool(s, e.agent_id, {
        call_id: e.call_id, tool: e.tool, status: e.status, summary: e.summary, duration_ms: e.duration_ms,
      })
      if (e.status === 'started') return next
      return addLog(next, e.ts, `[${e.agent_id}] ${e.tool} ${e.status}${secs(e.duration_ms)} — ${e.summary}`,
        e.status === 'error' ? 'warning' : 'info')
    }

    case 'agent.message': {
      const changed = ['message', 'undo'].includes(e.action) ? { ...s.changed, [e.agent_id]: true as const } : s.changed
      const next = addTool({ ...s, changed }, e.agent_id, {
        call_id: `h${e.seq}`, tool: `you: ${e.action}`, status: 'human', summary: e.text, duration_ms: null,
      })
      return addLog(next, e.ts, `✋ you → ${e.agent_id} (${e.action}): ${e.text}`)
    }

    case 'agent.code': {
      const next = { ...s, code: { ...s.code, [e.agent_id]: e } }
      return e.status === 'saved' ? addLog(next, e.ts, `[${e.agent_id}] saved parts/${e.part}.py v${e.version}`) : next
    }

    case 'agent.diff':
      return {
        ...s,
        diffs: { ...s.diffs, [e.agent_id]: { ...e, color: colorOf(s, e.agent_id) } },
        legendSeq: e.removed_url ? e.seq : s.legendSeq,
      }

    case 'agent.review':
      return addLog({ ...s, reviews: { ...s.reviews, [e.agent_id]: e } }, e.ts,
        `[${e.agent_id}] 👁 visual review ${e.round}: ${e.verdict.replace('_', ' ')} — ${e.summary}`
        + e.findings.map((f) => `\n    [${f.severity}] view ${f.view}: ${f.issue}`).join(''))

    case 'agent.signoff_required':
      return addLog({
        ...s,
        attention: [...s.attention.filter((a) => a.key !== `signoff-${e.agent_id}`),
          { kind: 'signoff', key: `signoff-${e.agent_id}`, e }],
      }, e.ts, `[${e.agent_id}] 👁 waiting for you: the visual review still has ${e.findings.length} major issue(s)`, 'warning')
    case 'agent.signoff_resolved':
      return addLog({ ...s, attention: s.attention.filter((a) => a.key !== `signoff-${e.agent_id}`) },
        e.ts, `[${e.agent_id}] 👁 ${{ accept: 'accepted', send_back: 'sent back', cancel: 'sign-off withdrawn' }[e.decision]}`
        + `${e.answers.length ? ` (${e.answers.join(', ')})` : ''}${e.note ? `: ${e.note}` : ''}`)

    case 'gate.report':
      return { ...s, gate: e, clashes: e.conflicts }

    case 'checkpoint.created':
      return addLog(s, e.ts, `⚑ ${e.checkpoint_id}: ${e.summary}`)
    case 'review.required':
      return addLog({
        ...s,
        attention: [...s.attention, { kind: 'review', key: `review-${e.review_id}`, e }],
        status: '⏸ waiting for your decision on the design review',
      }, e.ts, `⚖ review: ${e.summary}`, 'warning')
    case 'review.noted':
      return addLog({ ...s, attention: [...s.attention, { kind: 'fyi', key: `fyi-${e.seq}`, e }] },
        e.ts, `⚖ review note: ${e.summary}`)
    case 'review.resolved':
      return addLog({ ...s, attention: s.attention.filter((a) => a.key !== `review-${e.review_id}`) },
        e.ts, `⚖ decision: ${e.decision}`)
    case 'proposal.created':
      return addLog({
        ...s,
        attention: [...s.attention, { kind: 'proposal', key: `proposal-${e.proposal_id}`, e }],
        glow: { seq: e.seq, parts: e.parts },
      }, e.ts, `💡 ${e.title}`)

    case 'checks.report': {
      const r = e.result
      const issues = r.findings.filter((f) => f.severity !== 'info')
      return addLog({ ...s, checks: r }, e.ts,
        `🩺 checks: ${issues.length ? issues.map((f) => f.title).join('; ') : 'no issues'}`
        + (r.mass ? ` — ${Math.round(r.mass.total_mass_g)} g` : ''),
        issues.some((f) => f.severity === 'error') ? 'warning' : 'info')
    }

    case 'log':
      return e.level === 'debug' ? s : addLog(s, e.ts, `[${e.agent_id ?? 'orch'}] ${e.message}`, e.level)

    default:
      return s
  }
}

/** POST /api/runs answered: the request runs as `runId` (a new run, or added to the active one). */
export function runAccepted(s: State, runId: string): State {
  if (runId === s.lastFinishedRunId) return s // it already finished before the POST returned
  const joined = s.run?.run_id === runId && s.activeRunId === runId
  return { ...s, activeRunId: runId, status: joined ? '💬 added to the current run' : '⚖ design review…' }
}

export const dismiss = (s: State, key: string): State => ({ ...s, attention: s.attention.filter((a) => a.key !== key) })

/** A new request from the request box: earlier FYI notes are done with. */
export const dropNotes = (s: State): State => ({ ...s, attention: s.attention.filter((a) => a.kind !== 'fyi') })

/** The design was reset to a checkpoint (the server sends the new assembly itself). */
export function afterReset(s: State, checkpoint: string): State {
  return addLog({ ...s, ...runSlices, status: `⟲ reset to ${checkpoint}` }, new Date().toISOString(), `⟲ reset to ${checkpoint}`)
}

/** A line in the log from the UI itself (results of the human's actions). */
export const note = (s: State, text: string, level: LogLevel = 'info'): State =>
  addLog(s, new Date().toISOString(), text, level)
