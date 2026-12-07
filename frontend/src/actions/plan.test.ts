import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { DevPlan, PlanStage } from '../contract'
import { useStore } from '../store/store'
import { progress, runnable, runStage } from './plan'

const stage = (id: string, status: PlanStage['status'] = 'todo', depends_on: string[] = []): PlanStage =>
  ({ id, title: id, goal: '', parts: [], depends_on, principles: [], acceptance: [], status, run_id: null, result: '' })

const initial = useStore.getState()
beforeEach(() => useStore.setState(initial, true))
afterEach(() => vi.unstubAllGlobals())

describe('plan', () => {
  const plan: DevPlan = { summary: '', off_plan: [], stages: [stage('S1', 'done'), stage('S2', 'failed', ['S1']), stage('S3', 'todo', ['S2'])] }

  it('a stage can run when its dependencies are done; done stages cannot', () => {
    expect(plan.stages.map((s) => runnable(plan, s))).toEqual([false, true, false])
    expect(progress(plan)).toBe('1/3')
  })

  it('running a stage joins the run and closes the window; a refusal is logged', async () => {
    const reply = (status: number, body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }))
    vi.stubGlobal('fetch', vi.fn(() => reply(202, { run_id: 'r5' })))
    useStore.setState({ planWindow: { prefill: '', auto: false } })
    await runStage('S2')
    expect(useStore.getState().activeRunId).toBe('r5')
    expect(useStore.getState().planWindow).toBeNull()

    vi.stubGlobal('fetch', vi.fn(() => reply(409, { detail: 'stage S3 waits for S2' })))
    await runStage('S3')
    expect(useStore.getState().log.at(-1)?.text).toMatch(/waits for S2/)
  })
})
