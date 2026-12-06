import { describe, expect, it } from 'vitest'
import type { Event } from '../contract'
import { buildGraph, type Row } from './buildGraph'

let seq = 0
const ev = (e: Record<string, unknown>) => ({ seq: ++seq, ts: '2026-12-06T12:00:00Z', run_id: 'r1', ...e }) as Event
const started = () => ev({ type: 'run.started', prompt: 'rover', base_commit: 'abc', agents: [
  { agent_id: 'bat', part: 'battery_holder', color: '#f00', task: 'add: holder', after: null },
  { agent_id: 'cov', part: 'top_cover', color: '#0f0', task: 'add: cover', after: 'battery_holder' },
] })
const code = (agent: string, part: string, version: number, vid: string, parent: string | null) => ev({
  type: 'agent.code', agent_id: agent, part, path: `parts/${part}.py`, status: 'saved', version, content: 'x',
  diff: '--- a\n+++ b\n+one\n+two\n-three', version_id: vid, parent_id: parent })
const update = (agent: string, part: string, status: string) => ev({ type: 'agent.update', agent_id: agent, part,
  color: '#f00', status, step: 'done', plan: [], focus: null, assets: { ghost: null, current: null }, commit: null, attempt: 1 })
const labels = (rows: Row[]) => rows.map((r) => `${r.kind}:${r.agent ?? 'main'}`)

describe('buildGraph', () => {
  it('lays out a run: plan, versions per agent lane, merge into the checkpoint', () => {
    const g = buildGraph([
      started(),
      ev({ type: 'agent.thought', agent_id: 'bat', part: 'battery_holder', thought_id: 't', kind: 'message', text: 'open tray', done: true }),
      code('bat', 'battery_holder', 1, 'b1', null),
      ev({ type: 'agent.build', agent_id: 'bat', part: 'battery_holder', version_id: 'b1', kind: 'preview', ok: true,
        message: '', build_s: 1.2, glb_url: '/b1.glb', ghost_url: null }),
      update('bat', 'battery_holder', 'merged'),
      code('cov', 'top_cover', 1, 'c1', null),
      update('cov', 'top_cover', 'merged'),
      ev({ type: 'checkpoint.created', checkpoint_id: 'cp/1', commit: 'def', summary: 'rover', merged: [] }),
      ev({ type: 'run.finished', outcome: 'succeeded', summary: '2/2 merged' }),
    ])
    expect(g.lanes.map((l) => l.id)).toEqual(['_main', 'bat', 'cov'])
    expect(labels(g.rows)).toEqual(['plan:main', 'version:bat', 'end:bat', 'version:cov', 'end:cov', 'checkpoint:main', 'finish:main'])
    const v1 = g.rows[1]
    expect(v1).toMatchObject({ label: 'open tray', add: 2, del: 1, version: 1 })
    expect(v1.builds).toHaveLength(1)
    const kinds = g.edges.map((e) => `${e.kind}:${e.from.i}->${e.to.i}`)
    expect(kinds).toContain('fork:0->1') // plan -> first version
    expect(kinds).toContain('merge:2->5') // merged agent -> checkpoint
    expect(kinds).toContain('merge:4->5')
    expect(kinds).toContain('after:2->3') // the cover waits for the battery holder
  })

  it('marks undone versions as abandoned and forks the new line from the restored one', () => {
    const g = buildGraph([
      started(),
      code('bat', 'battery_holder', 1, 'b1', null),
      code('bat', 'battery_holder', 2, 'b2', 'b1'),
      ev({ type: 'agent.message', agent_id: 'bat', part: 'battery_holder', action: 'undo', text: 'too tall', version_id: 'b2' }),
      code('bat', 'battery_holder', 3, 'b3', 'b1'),
    ])
    const v = g.rows.filter((r) => r.kind === 'version')
    expect(v.map((r) => [r.vid, r.abandoned])).toEqual([['b1', false], ['b2', true], ['b3', false]])
    expect(g.edges.some((e) => e.kind === 'abandoned' && e.to.vid === 'b2')).toBe(true)
  })

  it('a message bends the agent lane; tool steps show only when asked for', () => {
    const st = started()
    const v1 = code('bat', 'battery_holder', 1, 'b1', null)
    const tool = ev({ type: 'agent.tool', agent_id: 'bat', part: 'battery_holder', call_id: 'c', tool: 'read_spec',
      status: 'ok', version_id: null, summary: 'spec', duration_ms: 3 })
    const msg = ev({ type: 'agent.message', agent_id: 'bat', part: 'battery_holder', action: 'message', text: 'move back', version_id: 'b1' })
    const evs = [st, v1, tool, msg, code('bat', 'battery_holder', 2, 'b2', 'b1')]
    const g = buildGraph(evs)
    expect(g.rows.map((r) => r.branch ?? 0)).toEqual([0, 0, 1, 1])
    expect(g.edges.some((e) => e.kind === 'bend')).toBe(true)
    expect(buildGraph(evs, true).rows.some((r) => r.kind === 'tool')).toBe(true)
    expect(g.rows.some((r) => r.kind === 'tool')).toBe(false)
  })

  it('sorts by seq and shows requests made during the run on the main lane', () => {
    const st = started()
    const late = ev({ type: 'log', agent_id: null, level: 'info', message: 'Received during the run: add a handle' })
    const g = buildGraph([late, st]) // out of order
    expect(g.rows.map((r) => r.label)).toEqual(['rover', 'you, during the run: add a handle'])
    expect(g.rows[1]).toMatchObject({ kind: 'human', lane: 0 })
  })
})
