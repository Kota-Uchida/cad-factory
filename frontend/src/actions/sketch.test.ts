import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { CameraPose, IntentParsed } from '../contract'
import { applyEvent } from '../store/reducer'
import { type Sketch, useStore } from '../store/store'
import {
  addCallout,
  addStroke,
  buildAnnotation,
  captureView,
  ellipsePixels,
  linePixels,
  openSketch,
  onIntentParsed,
  removeCallout,
  sendProblem,
  sendSketch,
  setNote,
  setSketchBridge,
  thin,
} from './sketch'

const camera: CameraPose = { position: [300, -300, 300], target: [0, 0, 40], up: [0, 0, 1], fov: 38, viewport: { width: 200, height: 100 } }

const initial = useStore.getState()
beforeEach(() => useStore.setState(initial, true))
afterEach(() => vi.unstubAllGlobals())

/** A sketch ready to send: one view, ① drawn on the battery holder with a note. */
function readySketch() {
  setSketchBridge({
    capture: () => ({ png: 'data:image/jpeg;base64,AA==', camera }),
    raycast: (x) => (x < 0 ? { point: [x, 0, 50], normal: [0, 0, 1], part: 'battery_holder' } : null),
    restore: vi.fn(),
  })
  openSketch()
  captureView()
  addStroke(linePixels([10, 50], [190, 50]))
  setNote(1, 'Add a removable cover here')
}

/** Node has no canvas: just enough of one (and of Image) for the annotated frame. */
function stubCanvas() {
  const ctx = new Proxy({}, { get: () => () => {}, set: () => true })
  vi.stubGlobal('document', { createElement: () => ({ getContext: () => ctx, toDataURL: () => 'data:image/jpeg;base64,BB==' }) })
  vi.stubGlobal('Image', class {
    onload: (() => void) | null = null
    set src(_: string) {
      queueMicrotask(() => this.onload?.())
    }
  })
}

describe('stroke pixels', () => {
  it('samples an ellipse inside the drag box, closed', () => {
    const px = ellipsePixels([0, 0], [100, 50])
    expect(px.length).toBeGreaterThanOrEqual(24)
    expect(px[0]).toEqual(px[px.length - 1])
    for (const [x, y] of px) {
      expect(x).toBeGreaterThanOrEqual(0)
      expect(x).toBeLessThanOrEqual(100)
      expect(y).toBeGreaterThanOrEqual(0)
      expect(y).toBeLessThanOrEqual(50)
    }
  })

  it('samples a line about every 4 px and thins freehand input', () => {
    expect(linePixels([0, 0], [40, 0])).toHaveLength(11)
    expect(thin([[0, 0], [1, 0], [2, 0], [3, 0], [10, 0]])).toEqual([[0, 0], [3, 0], [10, 0]])
    expect(thin(Array.from({ length: 5000 }, (_, i) => [i * 4, 0] as [number, number]))).toHaveLength(2000)
  })
})

describe('sketch state', () => {
  it('raycasts each pixel at draw time and keeps only hits; misses block nothing but are visible', () => {
    // the left half of the frame is the battery holder, the right half is background
    setSketchBridge({
      capture: () => ({ png: 'data:image/jpeg;base64,AA==', camera }),
      raycast: (x) => (x < 0 ? { point: [x, 0, 50], normal: [0, 0, 1], part: 'battery_holder' } : null),
      restore: vi.fn(),
    })
    openSketch()
    captureView()
    addStroke(linePixels([10, 50], [190, 50]))
    let sk = useStore.getState().sketch!
    expect(sk.active).toBe('v1')
    const [s] = sk.strokes
    expect(s.hits.length).toBeGreaterThan(0)
    expect(s.hits.length).toBeLessThan(s.pixels.length)
    expect(s.hits.every((h) => h.part === 'battery_holder')).toBe(true)
    expect(sendProblem(sk)).toMatch(/note for ①/)

    setNote(1, 'Add a removable cover here')
    addCallout()
    sk = useStore.getState().sketch!
    expect(sk.current).toBe(2)
    expect(sendProblem(sk)).toBeNull()
    removeCallout(2)
    expect(useStore.getState().sketch!.callouts.map((c) => c.id)).toEqual([1])
  })

  it('sends only views with strokes and callouts with content', () => {
    const sk: Sketch = {
      views: [{ view_id: 'v1', camera, base_png: 'b1' }, { view_id: 'v2', camera, base_png: 'b2' }],
      active: null,
      callouts: [{ id: 1, note: ' vents ' }, { id: 2, note: '' }],
      current: 1,
      tool: 'circle',
      strokes: [{ callout: 1, view_id: 'v2', kind: 'circle', pixels: [[0, 0], [1, 1]], hits: [], hitPx: [] }],
      sent: false,
    }
    const a = buildAnnotation(sk, { v2: 'annotated' })
    expect(a.views.map((v) => [v.view_id, v.annotated_png])).toEqual([['v2', 'annotated']])
    expect(a.callouts).toEqual([{ id: 1, note: 'vents', strokes: [{ view_id: 'v2', kind: 'circle', pixels: [[0, 0], [1, 1]], hits: [] }] }])
  })
})

describe('intent.parsed', () => {
  const parsed = (run_id: string, questions: string[] = []): IntentParsed => ({
    seq: 1, ts: new Date().toISOString(), run_id, type: 'intent.parsed',
    intent: { summary: 'a cover', callouts: [], open_questions: questions },
  })

  it('is kept for its run and dropped when another run starts', () => {
    let s = applyEvent(useStore.getState(), parsed('r1', ['Callout ② does not touch any part.']))
    expect(s.intent?.run_id).toBe('r1')
    expect(s.log.at(-1)?.level).toBe('warning')
    s = applyEvent(s, { seq: 2, ts: new Date().toISOString(), run_id: 'r2', type: 'run.started', prompt: 'x', base_commit: 'c', agents: [] })
    expect(s.intent).toBeNull()
  })
})

describe('sending a sketch', () => {
  it('comes back for editing even when the questions arrive before the POST answers', async () => {
    stubCanvas()
    readySketch()
    const ts = new Date().toISOString()
    const questions: IntentParsed = {
      seq: 5, ts, run_id: 'r9', type: 'intent.parsed',
      intent: { summary: 's', callouts: [], open_questions: ['Callout ① is unclear.'] },
    }
    // the fast path: the run is read and finished while the request is still in flight
    vi.stubGlobal('fetch', vi.fn(() => {
      const { apply } = useStore.getState()
      apply(questions)
      onIntentParsed(questions)
      apply({ seq: 6, ts, run_id: 'r9', type: 'run.finished', outcome: 'cancelled', summary: 'Not modelled: the sketch needs clarification.' })
      return Promise.resolve(new Response(JSON.stringify({ run_id: 'r9' }), { status: 202, headers: { 'Content-Type': 'application/json' } }))
    }))
    await sendSketch()
    const s = useStore.getState()
    expect(s.sketch?.sent).toBe(false)
    expect(s.sketch?.active).toBe('v1')
    expect(s.status).toMatch(/needs clarification/)
    expect(s.activeRunId).toBeNull()
  })

  it('is editable again when the POST fails', async () => {
    stubCanvas()
    readySketch()
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(new Response(JSON.stringify({ detail: 'run r1 is still active: send the sketch when it has finished' }), { status: 409, headers: { 'Content-Type': 'application/json' } }))))
    await sendSketch()
    expect(useStore.getState().sketch?.sent).toBe(false)
  })
})
