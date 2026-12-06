import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { type Ref, useStore } from '../store/store'
import { removeRef, sendChat } from './pick'

const ref = (id: string, part: string): Ref =>
  ({ ref_id: id, part, title: `${part} › hole`, label: 'hole Ø3.4 mm', kind: 'hole', highlight_url: null })

const reply = (status: number, body: unknown) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }))

const initial = useStore.getState()
beforeEach(() => useStore.setState(initial, true))
afterEach(() => vi.unstubAllGlobals())

describe('references', () => {
  it('removing a reference also removes it from the request text', () => {
    useStore.setState({ refs: { a1: ref('a1', 'deck') }, prompt: 'Move [a1 deck › hole] 5 mm back' })
    removeRef('a1')
    expect(useStore.getState().prompt).toBe('Move 5 mm back')
    expect(useStore.getState().refs).toEqual({})
  })
})

describe('anchored chat', () => {
  it('numbers several spots, and queues the request when the run cannot take it', async () => {
    const fetch = vi.fn(() => reply(409, { detail: 'run r1 is still active' }))
    vi.stubGlobal('fetch', fetch)
    useStore.setState({
      chat: { items: [{ ref: ref('a1', 'deck'), point: [0, 0, 0] }, { ref: ref('b2', 'mount'), point: [1, 0, 0] }] },
      chatText: 'make these M4',
    })
    await sendChat()
    const s = useStore.getState()
    const prompt = '1=[a1 deck › hole] 2=[b2 mount › hole] make these M4'
    expect(s.chat).toBeNull()
    expect(s.prompt).toBe(prompt)
    expect(s.waiting.map((w) => w.prompt)).toEqual([prompt])
    expect(s.status).toBe('⏳ queued: will be sent as soon as possible')
    // whole-part fallbacks carry no geometry: no references are sent
    expect(JSON.parse((fetch.mock.calls[0] as unknown as [string, RequestInit])[1].body as string).references).toEqual([])
  })

  it('a running agent that owns a referenced part gets the request as a message', async () => {
    const fetch = vi.fn((url: string) => reply(url === '/api/runs' ? 409 : 200,
      url === '/api/runs' ? { detail: 'run r1 is still active' } : { agent_id: 'A1', action: 'message', detail: 'ok', run_id: null }))
    vi.stubGlobal('fetch', fetch)
    vi.stubGlobal('requestAnimationFrame', (f: () => void) => f())
    useStore.setState({
      run: { seq: 1, ts: '', run_id: 'r1', type: 'run.started', prompt: '', agents: [], base_commit: null },
      agents: { A1: { seq: 2, ts: '', run_id: 'r1', type: 'agent.update', agent_id: 'A1', part: 'mount', color: '#f00',
        status: 'modelling', step: '', plan: [], focus: null, assets: { ghost: null, current: null }, commit: null, attempt: 1 } },
      chat: { items: [{ ref: ref('b2', 'mount'), point: [1, 0, 0] }] },
      chatText: 'make it M4',
    })
    await sendChat()
    expect(fetch.mock.calls.map((c) => c[0])).toEqual(['/api/runs', '/api/runs/r1/agents/A1/message'])
    expect(useStore.getState().waiting).toEqual([])
    expect(useStore.getState().selected).toBe('A1')
  })
})
