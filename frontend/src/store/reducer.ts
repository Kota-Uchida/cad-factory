/** All server events go through applyEvent: a pure function, unit-tested without a browser.
 *
 * Each A5 step adds the slices it needs (runs, agents, attention, graph, ...).
 */
import type { Event, PartInfo } from '../contract'

export type LogLevel = 'debug' | 'info' | 'warning' | 'error'

export interface LogLine {
  ts: string
  text: string
  level: LogLevel
}

export interface State {
  /** merged assembly: the base layer of the viewer */
  parts: PartInfo[]
  commit: string | null
  product: string
  log: LogLine[]
}

export const MAX_LOG = 2000

export const initialState: State = { parts: [], commit: null, product: '', log: [] }

function addLog(s: State, ts: string, text: string, level: LogLevel = 'info'): State {
  const log = [...s.log, { ts, text, level }]
  return { ...s, log: log.length > MAX_LOG ? log.slice(-MAX_LOG) : log }
}

export function applyEvent(s: State, e: Event): State {
  switch (e.type) {
    case 'assembly.updated':
      return addLog({ ...s, parts: e.parts, commit: e.commit }, e.ts,
        `◆ assembly: ${e.parts.map((p) => p.part).join(', ')}`)
    case 'brief.updated':
      return addLog({ ...s, product: e.product }, e.ts,
        `📋 brief rev ${e.rev}: ${e.product}${e.changes.length ? ' — ' + e.changes.join('; ') : ''}`)
    case 'log':
      return e.level === 'debug' ? s : addLog(s, e.ts, `[${e.agent_id ?? 'orch'}] ${e.message}`, e.level)
    default:
      return s
  }
}
