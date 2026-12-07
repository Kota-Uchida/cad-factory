import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ChecksResult, Event, Finding } from '../contract'
import { applyEvent, initialState } from '../store/reducer'
import { useStore } from '../store/store'
import { fixFinding, isStale, runChecks, selectFinding } from './checks'

const finding = (id: string, severity: Finding['severity'] = 'warning'): Finding => ({
  id, check: 'wall_thickness', severity, part: 'pi5_mount', title: `${id} title`, detail: 'thin',
  location: [1, 2, 3], value: 1.9, limit: 2, fix_prompt: `fix ${id}`,
})
const result = (findings: Finding[], commit = 'c1'): ChecksResult => ({
  report_id: 'c1', commit, parts: ['pi5_mount'], findings, duration_ms: 12,
  mass: { total_mass_g: 2265.9, cog: [2, 0, 40], parts: [], support_polygon: [], ground_z: 0, tip_angle_deg: 68.1, tip_direction: 'forward' },
})

const initial = useStore.getState()
beforeEach(() => useStore.setState(initial, true))
afterEach(() => vi.unstubAllGlobals())

describe('checks', () => {
  it('a report is kept and logged; errors are logged as warnings', () => {
    const e = (r: ChecksResult): Event => ({ seq: 1, ts: '2026-12-07T12:00:00Z', run_id: null, type: 'checks.report', result: r })
    let s = applyEvent(initialState, e(result([finding('wall:pi5_mount')])))
    expect(s.checks?.findings).toHaveLength(1)
    expect(s.log.at(-1)).toMatchObject({ text: '🩺 checks: wall:pi5_mount title — 2266 g', level: 'info' })
    s = applyEvent(s, e(result([finding('floating:x', 'error')])))
    expect(s.log.at(-1)?.level).toBe('warning')
    s = applyEvent(s, e(result([])))
    expect(s.log.at(-1)?.text).toBe('🩺 checks: no issues — 2266 g')
  })

  it('a report on an older commit is stale', () => {
    expect(isStale(result([]), 'c1')).toBe(false)
    expect(isStale(result([]), 'c2')).toBe(true)
    expect(isStale(null, 'c2')).toBe(false)
  })

  it('fix puts the prompt in the request box; select toggles and shows the overlay', () => {
    useStore.setState({ checksShow: false })
    selectFinding('a')
    expect(useStore.getState()).toMatchObject({ checksSel: 'a', checksShow: true })
    selectFinding('a')
    expect(useStore.getState().checksSel).toBeNull()
    vi.stubGlobal('requestAnimationFrame', () => 0)
    fixFinding(finding('wall:pi5_mount'))
    expect(useStore.getState()).toMatchObject({ prompt: 'fix wall:pi5_mount', checksSel: 'wall:pi5_mount' })
  })

  it('check now stores the result and clears the busy flag, also on failure', async () => {
    const reply = (status: number, body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }))
    vi.stubGlobal('fetch', vi.fn(() => reply(200, result([finding('x')]))))
    await runChecks()
    expect(useStore.getState()).toMatchObject({ checksRunning: false })
    expect(useStore.getState().checks?.report_id).toBe('c1')
    vi.stubGlobal('fetch', vi.fn(() => reply(500, { detail: 'boom' })))
    await runChecks()
    expect(useStore.getState().checksRunning).toBe(false)
    expect(useStore.getState().log.at(-1)?.text).toContain('checks failed')
  })
})
