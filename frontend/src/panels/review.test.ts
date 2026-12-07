import { describe, expect, it } from 'vitest'
import type { Event } from '../contract'
import { applyEvent, initialState } from '../store/reducer'

const review = (round: number): Event => ({
  seq: round, ts: '2026-12-07T12:00:00Z', run_id: 'r1', type: 'agent.review', agent_id: 'camera',
  part: 'camera_bracket', version_id: 'camera@r1:v3', image_url: '/assets/ws/_review/r1/camera_1.png',
  verdict: 'needs_changes', summary: 'An L bracket.', round,
  findings: [{ severity: 'major', view: 2, issue: 'Faces backwards.', suggestion: 'Rotate it.' }],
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
