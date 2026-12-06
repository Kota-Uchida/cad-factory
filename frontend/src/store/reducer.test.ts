import { describe, expect, it } from 'vitest'
import type { AgentStatus, Event } from '../contract'
import { afterReset, applyEvent, dismiss, dropNotes, initialState, MAX_LOG, runAccepted, type State } from './reducer'

const base = { seq: 1, ts: '2026-12-06T12:00:00Z', run_id: null }
const part = (p: string) => ({ part: p, owner: 'template', glb_url: `/assets/ws/${p}.glb`,
  bbox: { min: [0, 0, 0] as [number, number, number], max: [10, 20, 30] as [number, number, number] },
  volume_mm3: 1, mass_g: 2 })

describe('applyEvent', () => {
  it('replaces the assembly and logs it', () => {
    const e: Event = { ...base, type: 'assembly.updated', commit: 'abc', assembly_url: null,
      parts: [part('chassis_base'), part('wheels')] }
    const s = applyEvent(initialState, e)
    expect(s.parts.map((p) => p.part)).toEqual(['chassis_base', 'wheels'])
    expect(s.commit).toBe('abc')
    expect(s.log.at(-1)?.text).toBe('◆ assembly: chassis_base, wheels')
  })

  it('takes the product name from brief updates', () => {
    const s = applyEvent(initialState, { ...base, type: 'brief.updated', rev: 2, product: 'Rover', changes: ['P1 stricter'] })
    expect(s.product).toBe('Rover')
    expect(s.log[0].text).toContain('P1 stricter')
  })

  it('drops debug logs and caps the log length', () => {
    const log = (message: string, level: 'debug' | 'info') =>
      ({ ...base, type: 'log', agent_id: null, level, message }) as Event
    expect(applyEvent(initialState, log('noise', 'debug'))).toBe(initialState)
    let s = initialState
    for (let i = 0; i < MAX_LOG + 5; i++) s = applyEvent(s, log(`m${i}`, 'info'))
    expect(s.log).toHaveLength(MAX_LOG)
    expect(s.log.at(-1)?.text).toBe(`[orch] m${MAX_LOG + 4}`)
  })

  it('ignores events it does not handle yet', () => {
    const e = { ...base, type: 'spec.changed', note: 'x', changes: [] } as unknown as Event
    expect(applyEvent(initialState, e)).toBe(initialState)
  })
})


// ------------------------------------------------------------------ runs
const RUN = 'run_1'
let seq = 10
const ev = (e: Record<string, unknown>) => ({ seq: ++seq, ts: '2026-12-06T12:00:01Z', run_id: RUN, ...e }) as Event
const started = ev({ type: 'run.started', prompt: 'Add a mount', base_commit: 'abc', agents: [
  { agent_id: 'A1', part: 'lidar_mount', color: '#f00', task: 'add: LiDAR mount', after: null },
  { agent_id: 'A2', part: 'chassis_base', color: '#0f0', task: 'edit: holes', after: null },
] })
const update = (agent_id: string, part: string, status: AgentStatus, current: string | null = null) => ev({
  type: 'agent.update', agent_id, part, color: '#f00', status, step: 'step', plan: [],
  focus: null, assets: { ghost: `/g/${agent_id}.glb`, current }, commit: null, attempt: 1 })
const run = (...events: Event[]) => events.reduce(applyEvent, { ...initialState, openedAt: Date.parse('2026-12-06T11:00:00Z') } as State)

describe('runs', () => {
  it('tracks the run from acceptance to the end', () => {
    let s = runAccepted(run(), RUN)
    expect(s.activeRunId).toBe(RUN)
    expect(s.status).toBe('⚖ design review…')
    s = applyEvent(s, started)
    expect(s.status).toBe('▶ running: A1→lidar_mount, A2→chassis_base')
    expect(s.agentAction).toEqual({ A1: 'add', A2: 'edit' })
    expect(runAccepted(s, RUN).status).toBe('💬 added to the current run')
    s = applyEvent(s, ev({ type: 'run.finished', outcome: 'succeeded', summary: 'done' }))
    expect(s.activeRunId).toBeNull()
    expect(s.status).toBe('■ succeeded: done')
    expect(runAccepted(s, RUN)).toBe(s) // a late POST answer does not revive it
  })

  it('draws new parts green and edited parts blue, hiding the base part', () => {
    const s = run(started, update('A1', 'lidar_mount', 'building', '/c/A1v1.glb'),
      update('A2', 'chassis_base', 'building', '/c/A2v1.glb'))
    expect(s.work.A1).toMatchObject({ part: 'lidar_mount', ghost: '/g/A1.glb', current: '/c/A1v1.glb', color: 'new' })
    expect(s.work.A2.color).toBe('changed')
  })

  it('turns an agent blue when its version after a human message loads', () => {
    let s = run(started, update('A1', 'lidar_mount', 'building', '/c/v1.glb'))
    s = applyEvent(s, ev({ type: 'agent.message', agent_id: 'A1', part: 'lidar_mount', action: 'message',
      text: 'make it taller', version_id: null }))
    expect(s.work.A1.color).toBe('new')
    expect(s.tools.A1.at(-1)).toMatchObject({ tool: 'you: message', status: 'human' })
    s = applyEvent(s, update('A1', 'lidar_mount', 'building', '/c/v2.glb'))
    expect(s.work.A1.color).toBe('changed')
  })

  it('updates a tool chip in place when the call finishes', () => {
    const tool = (status: string, duration_ms: number | null) => ev({ type: 'agent.tool', agent_id: 'A1',
      part: 'lidar_mount', call_id: 'c1', tool: 'build_part', status, version_id: null, summary: 's', duration_ms })
    const s = run(started, tool('started', null), tool('ok', 1500))
    expect(s.tools.A1).toEqual([{ call_id: 'c1', tool: 'build_part', status: 'ok', summary: 's', duration_ms: 1500 }])
    expect(s.log.at(-1)?.text).toBe('[A1] build_part ok 1.5s — s')
  })

  it('a merge replaces working copies and clashes; a finished agent drops its diff', () => {
    const conflict = { id: 'k1', type: 'interference', severity: 'error', part_a: 'a', part_b: 'b', message: 'clash',
      volume_mm3: 1, centroid: [1, 2, 3], bbox: null, clash_mesh_url: '/k.glb', auto_resolvable: false, suggested_yielder: null }
    let s = run(started, update('A1', 'lidar_mount', 'building', '/c/v1.glb'),
      ev({ type: 'gate.report', agent_id: 'A1', version_id: null, report_id: 'r', scope: 'integration', passed: false,
        engine: 'occt', parts: [], conflicts: [conflict], duration_ms: 5 }),
      ev({ type: 'agent.diff', agent_id: 'A1', part: 'lidar_mount', added_url: '/a.glb', removed_url: '/r.glb',
        added_mm3: 1, removed_mm3: 1, bbox: null, version_id: null }))
    expect(s.clashes).toHaveLength(1)
    expect(s.diffs.A1.color).toBe('new')
    expect(s.legendSeq).toBe(s.diffs.A1.seq)
    s = applyEvent(s, update('A1', 'lidar_mount', 'merged', '/c/v1.glb'))
    expect(s.diffs.A1).toBeUndefined()
    s = applyEvent(s, ev({ type: 'assembly.updated', commit: 'def', assembly_url: null, parts: [] }))
    expect(s.work).toEqual({})
    expect(s.clashes).toEqual([])
    expect(s.gate?.passed).toBe(false) // the verdict stays readable
  })

  it('starts clean when the replayed run finished before the page opened', () => {
    const old = (e: Event) => ({ ...e, ts: '2026-12-06T10:00:00Z' }) as Event
    const s = run(old(started), old(update('A1', 'lidar_mount', 'merged', '/c/v1.glb')),
      old(ev({ type: 'run.finished', outcome: 'succeeded', summary: 'done' })))
    expect(s.agents).toEqual({})
    expect(s.work).toEqual({})
    expect(s.run).toBeNull()
    expect(s.status).toBe('idle')
  })

  it('keeps the selected agent when a follow-up run has only that agent', () => {
    let s: State = { ...run(started), selected: 'A1' }
    s = applyEvent(s, ev({ ...started, run_id: 'run_2', agents: [started.type === 'run.started' ? started.agents[0] : null] }))
    expect(s.selected).toBe('A1')
    s = applyEvent(s, started)
    expect(s.selected).toBeNull()
  })
})

describe('attention', () => {
  const conflict = { principle_id: 'P1', principle: 'Battery from the top', explanation: 'a panel covers it' }
  const required = ev({ type: 'review.required', review_id: 'rv1', request: 'Add a fixed top panel', verdict: 'conflict',
    summary: 'breaks P1', conflicts: [conflict], alternatives: [{ title: 'Removable cover', prompt: 'Add a removable cover' }] })

  it('a blocking review waits for the human until it is resolved', () => {
    let s = run(required)
    expect(s.attention.map((a) => a.key)).toEqual(['review-rv1'])
    expect(s.status).toBe('⏸ waiting for your decision on the design review')
    s = applyEvent(s, ev({ type: 'review.resolved', review_id: 'rv1', decision: 'alternative', prompt: 'Add a removable cover' }))
    expect(s.attention).toEqual([])
  })

  it('notes go when the next request starts; proposals stay until dismissed and make their parts glow', () => {
    let s = run(
      ev({ type: 'review.noted', request: 'x', summary: 'tension with P3', conflicts: [conflict] }),
      ev({ type: 'proposal.created', proposal_id: 'p1', title: 'Re-seat the bracket', reason: 'lost contact',
        parts: ['camera_bracket'], prompt: 'Move the bracket', source: 'geometry' }),
    )
    expect(s.attention.map((a) => a.kind)).toEqual(['fyi', 'proposal'])
    expect(s.glow?.parts).toEqual(['camera_bracket'])
    s = dropNotes(s)
    expect(s.attention.map((a) => a.kind)).toEqual(['proposal'])
    s = dismiss(s, 'proposal-p1')
    expect(s.attention).toEqual([])
  })

  it('a reset clears the run and what needs attention, but keeps the assembly', () => {
    let s = run(ev({ type: 'assembly.updated', commit: 'abc', assembly_url: null, parts: [part('chassis_base')] }),
      started, update('A1', 'lidar_mount', 'building', '/c/v1.glb'), required)
    s = afterReset(s, 'cp/1')
    expect(s.agents).toEqual({})
    expect(s.work).toEqual({})
    expect(s.attention).toEqual([])
    expect(s.parts).toHaveLength(1)
    expect(s.status).toBe('⟲ reset to cp/1')
  })
})

describe('graph events', () => {
  it('keeps the live run’s steps, without streaming fragments, and starts over with a new run', () => {
    const thought = (done: boolean) => ev({ type: 'agent.thought', agent_id: 'A1', part: 'p', thought_id: 't', kind: 'message', text: 'x', done })
    let s = run(started, thought(false), thought(true), ev({ type: 'log', agent_id: null, level: 'info', message: 'hi' }))
    expect(s.runEvents.map((e) => e.type)).toEqual(['run.started', 'agent.thought', 'log'])
    expect(s.runEventsId).toBe(RUN)
    s = applyEvent(s, ev({ ...started, run_id: 'run_2' }))
    expect(s.runEvents).toHaveLength(1)
    expect(s.runEventsId).toBe('run_2')
  })

  it('a replayed run that finished before the page opened leaves no graph', () => {
    const old = (e: Event) => ({ ...e, ts: '2026-12-06T10:00:00Z' }) as Event
    const s = run(old(started), old(ev({ type: 'run.finished', outcome: 'succeeded', summary: 'done' })))
    expect(s.runEvents).toEqual([])
  })
})
