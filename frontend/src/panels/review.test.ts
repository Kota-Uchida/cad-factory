import { describe, expect, it } from 'vitest'
import type { Event } from '../contract'
import { applyEvent, initialState } from '../store/reducer'

const review = (round: number): Event => ({
  seq: round, ts: '2026-12-07T12:00:00Z', run_id: 'r1', type: 'agent.review', agent_id: 'camera',
  part: 'camera_bracket', version_id: 'camera@r1:v3', image_url: '/assets/ws/_review/r1/camera_1.png',
  verdict: 'needs_changes', summary: 'An L bracket.', round,
  findings: [{ n: 1, severity: 'major', title: 'Camera backwards', view: 2, issue: 'Faces backwards.', suggestion: 'Rotate it.', pin: [10, 0, 50] }],
})

describe('agent.review', () => {
  it('keeps the latest review per agent and logs it; a new run clears them', () => {
    let s = applyEvent(initialState, review(1))
    s = applyEvent(s, review(2))
    expect(s.reviews.camera.round).toBe(2)
    expect(s.log.at(-1)?.text).toBe('[camera] 👁 visual review 2: needs changes — An L bracket.\n    [major] view 2: Faces backwards.')
    s = applyEvent(s, { seq: 9, ts: '2026-12-07T12:01:00Z', run_id: 'r2', type: 'run.started', prompt: 'x', agents: [] } as unknown as Event)
    expect(s.reviews).toEqual({})
  })
})

describe('agent.signoff_required', () => {
  const required = {
    seq: 5, ts: '2026-12-07T12:02:00Z', run_id: 'r1', type: 'agent.signoff_required', agent_id: 'camera',
    part: 'camera_bracket', version_id: 'camera@r1:v5', reviewed_version_id: 'camera@r1:v4',
    image_url: '/assets/ws/_review/r1/camera_2.png', summary: 'Still backwards.', round: 2,
    findings: [{ severity: 'major', view: 2, issue: 'Faces backwards.', suggestion: 'Rotate it.' }],
  } as Event

  it('asks the human once per agent and goes away when answered', () => {
    let s = applyEvent(initialState, required)
    s = applyEvent(s, { ...required, seq: 6 } as Event)
    expect(s.attention.map((a) => a.key)).toEqual(['signoff-camera'])
    expect(s.log.at(-1)?.level).toBe('warning')
    s = applyEvent(s, { seq: 7, ts: '2026-12-07T12:03:00Z', run_id: 'r1', type: 'agent.signoff_resolved',
      agent_id: 'camera', decision: 'send_back', note: 'turn the lens forward', answers: ['#1 fix'] } as Event)
    expect(s.attention).toEqual([])
    expect(s.log.at(-1)?.text).toBe('[camera] 👁 sent back (#1 fix): turn the lens forward')
  })
})
