import { describe, expect, it } from 'vitest'
import type { Event } from '../contract'
import { applyEvent, initialState, MAX_LOG } from './reducer'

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
    const e = { ...base, type: 'run.finished', outcome: 'succeeded', summary: '' } as Event
    expect(applyEvent(initialState, e)).toBe(initialState)
  })
})
