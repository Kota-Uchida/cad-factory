/** Sketch on the view (DESIGN §8): capture views, draw numbered callouts, send them as one request.
 * Every stroke pixel is raycast at draw time, so the server gets exact positions on the model. */
import { ApiError, postJSON } from '../api/client'
import type { Annotation, CameraPose, CreateRunRequest, CreateRunResponse, IntentParsed, StrokeHit, StrokeKind } from '../contract'
import { runAccepted } from '../store/reducer'
import { type Sketch, type SketchStroke, useStore } from '../store/store'
import { errorText, logUi } from './log'

export const MAX_VIEWS = 6
export const MAX_CALLOUTS = 9
const MAX_PIXELS = 2000
export const CALLOUT_COLORS = ['#f43f5e', '#f59e0b', '#22c55e', '#06b6d4', '#a855f7', '#ec4899', '#84cc16', '#3b82f6', '#f97316']
export const CIRCLED = '①②③④⑤⑥⑦⑧⑨'
export const calloutColor = (id: number) => CALLOUT_COLORS[(id - 1) % CALLOUT_COLORS.length]
export const mark = (id: number) => CIRCLED[id - 1] ?? `(${id})`

/** What the viewer offers the sketch (registered by SketchBridge inside the canvas). */
export interface SketchBridge {
  /** render now and return the frame and the camera it was taken from */
  capture(): { png: string; camera: CameraPose }
  /** the part surface at normalized device coordinates (-1..1, y up) of the current camera */
  raycast(ndcX: number, ndcY: number): StrokeHit | null
  /** put the camera back where a view was captured */
  restore(camera: CameraPose): void
}
let bridge: SketchBridge | null = null
export const setSketchBridge = (b: SketchBridge | null) => {
  bridge = b
}

// ---------------------------------------------------------------- pure helpers (tested)

type Px = [number, number]
const round = (p: Px): Px => [Math.round(p[0] * 10) / 10, Math.round(p[1] * 10) / 10]

/** An ellipse inscribed in the drag rectangle, sampled about every 4 px. */
export function ellipsePixels(a: Px, b: Px): Px[] {
  const [cx, cy] = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]
  const [rx, ry] = [Math.abs(b[0] - a[0]) / 2, Math.abs(b[1] - a[1]) / 2]
  const perimeter = 2 * Math.PI * Math.sqrt((rx * rx + ry * ry) / 2)
  const n = Math.max(24, Math.min(400, Math.round(perimeter / 4)))
  return Array.from({ length: n + 1 }, (_, i) => {
    const t = (i / n) * 2 * Math.PI
    return round([cx + rx * Math.cos(t), cy + ry * Math.sin(t)])
  })
}

/** A straight line, sampled about every 4 px. */
export function linePixels(a: Px, b: Px): Px[] {
  const n = Math.max(1, Math.round(Math.hypot(b[0] - a[0], b[1] - a[1]) / 4))
  return Array.from({ length: n + 1 }, (_, i) => round([a[0] + ((b[0] - a[0]) * i) / n, a[1] + ((b[1] - a[1]) * i) / n]))
}

/** Freehand points closer than `min` px to the last kept one are dropped; at most MAX_PIXELS. */
export function thin(points: Px[], min = 3): Px[] {
  const out: Px[] = []
  for (const p of points) {
    const last = out[out.length - 1]
    if (!last || Math.hypot(p[0] - last[0], p[1] - last[1]) >= min) out.push(round(p))
  }
  if (out.length <= MAX_PIXELS) return out
  const step = out.length / MAX_PIXELS
  return Array.from({ length: MAX_PIXELS }, (_, i) => out[Math.floor(i * step)])
}

/** The request body: views that carry strokes, callouts with notes or strokes. */
export function buildAnnotation(sk: Sketch, annotated: Record<string, string>): Annotation {
  const used = new Set(sk.strokes.map((s) => s.view_id))
  const views = sk.views.filter((v) => used.has(v.view_id)).map((v) => ({
    view_id: v.view_id, camera: v.camera, base_png: v.base_png, annotated_png: annotated[v.view_id] ?? v.base_png,
  }))
  const callouts = sk.callouts
    .map((c) => ({
      id: c.id,
      note: c.note.trim(),
      strokes: sk.strokes.filter((s) => s.callout === c.id).map(({ view_id, kind, pixels, hits }) => ({ view_id, kind, pixels, hits })),
    }))
    .filter((c) => c.note || c.strokes.length)
  return { views, callouts } as unknown as Annotation
}

/** Why the sketch cannot be sent yet, or null. */
export function sendProblem(sk: Sketch): string | null {
  if (!sk.strokes.length) return 'Draw on a captured view first.'
  const silent = sk.callouts.filter((c) => !c.note.trim() && sk.strokes.some((s) => s.callout === c.id))
  if (silent.length) return `Write a note for ${silent.map((c) => mark(c.id)).join(' ')}.`
  return null
}

/** Strokes, hit markers and callout numbers on a 2D canvas (the overlay and the sent image). */
export function drawStrokes(ctx: CanvasRenderingContext2D, strokes: SketchStroke[], viewId: string, markers = true) {
  const labelled = new Set<number>()
  for (const s of strokes) {
    if (s.view_id !== viewId || !s.pixels.length) continue
    const color = calloutColor(s.callout)
    ctx.strokeStyle = color
    ctx.lineWidth = 3
    ctx.lineJoin = ctx.lineCap = 'round'
    ctx.beginPath()
    s.pixels.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)))
    ctx.stroke()
    if (markers) {
      ctx.fillStyle = '#fff'
      for (const [x, y] of s.hitPx) ctx.fillRect(x - 1, y - 1, 2, 2)
    }
    if (!labelled.has(s.callout)) {
      labelled.add(s.callout)
      const [x, y] = s.pixels.reduce((a, p) => (p[1] < a[1] ? p : a), s.pixels[0]) // topmost point
      ctx.fillStyle = color
      ctx.beginPath()
      ctx.arc(x, y - 16, 11, 0, 2 * Math.PI)
      ctx.fill()
      ctx.fillStyle = '#fff'
      ctx.font = 'bold 14px system-ui, sans-serif'
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText(String(s.callout), x, y - 15.5)
    }
  }
}

// ---------------------------------------------------------------- state changes

const patch = (fn: (sk: Sketch) => Partial<Sketch>) =>
  useStore.getState().update((s) => (s.sketch ? { sketch: { ...s.sketch, ...fn(s.sketch) } } : {}))

export function openSketch() {
  const { set, sketch } = useStore.getState()
  if (sketch) return
  set({
    sketch: { views: [], active: null, callouts: [{ id: 1, note: '' }], current: 1, tool: 'circle', strokes: [], sent: false },
    pickMode: false,
    pickHover: null,
    chat: null,
  })
}

export const closeSketch = () => useStore.getState().set({ sketch: null })

export function captureView() {
  const sk = useStore.getState().sketch
  if (!sk || !bridge) return
  if (sk.views.length >= MAX_VIEWS) {
    logUi(`At most ${MAX_VIEWS} views per sketch.`, 'warning')
    return
  }
  const { png, camera } = bridge.capture()
  const n = Math.max(0, ...sk.views.map((v) => Number(v.view_id.slice(1)) || 0)) + 1
  const view_id = `v${n}`
  patch((s) => ({ views: [...s.views, { view_id, camera, base_png: png }], active: view_id }))
}

/** Draw on a captured view (its camera comes back), or null to orbit in the live 3D view. */
export function activateView(viewId: string | null) {
  const sk = useStore.getState().sketch
  const view = sk?.views.find((v) => v.view_id === viewId)
  if (view) bridge?.restore(view.camera)
  patch(() => ({ active: view ? view.view_id : null }))
}

export const removeView = (viewId: string) =>
  patch((s) => ({
    views: s.views.filter((v) => v.view_id !== viewId),
    strokes: s.strokes.filter((x) => x.view_id !== viewId),
    active: s.active === viewId ? null : s.active,
  }))

export function addCallout() {
  patch((s) => {
    if (s.callouts.length >= MAX_CALLOUTS) return {}
    const id = Math.max(...s.callouts.map((c) => c.id)) + 1
    return { callouts: [...s.callouts, { id, note: '' }], current: id }
  })
}

export const removeCallout = (id: number) =>
  patch((s) => {
    if (s.callouts.length <= 1) return { callouts: [{ id: s.callouts[0].id, note: '' }], strokes: [] }
    const callouts = s.callouts.filter((c) => c.id !== id)
    return { callouts, strokes: s.strokes.filter((x) => x.callout !== id), current: s.current === id ? callouts[0].id : s.current }
  })

export const setNote = (id: number, note: string) =>
  patch((s) => ({ callouts: s.callouts.map((c) => (c.id === id ? { ...c, note } : c)) }))

export const selectCallout = (id: number) => patch(() => ({ current: id }))
export const setTool = (tool: StrokeKind) => patch(() => ({ tool }))
export const undoStroke = () => patch((s) => ({ strokes: s.strokes.slice(0, -1) }))

/** A finished stroke on the active view: raycast every pixel now (the camera is that view's). */
export function addStroke(pixels: Px[]) {
  const sk = useStore.getState().sketch
  if (!sk?.active || pixels.length < 2) return
  const { width, height } = sk.views.find((v) => v.view_id === sk.active)!.camera.viewport
  const hits: StrokeHit[] = []
  const hitPx: Px[] = []
  for (const p of pixels.slice(0, MAX_PIXELS)) {
    const h = bridge?.raycast((p[0] / width) * 2 - 1, 1 - (p[1] / height) * 2)
    if (h) {
      hits.push(h)
      hitPx.push(p)
    }
  }
  const stroke: SketchStroke = { callout: sk.current, view_id: sk.active, kind: sk.tool, pixels: pixels.slice(0, MAX_PIXELS), hits, hitPx }
  patch((s) => ({ strokes: [...s.strokes, stroke] }))
  if (!hits.length) logUi(`${mark(sk.current)}: that stroke does not touch the model; draw on the part you mean.`, 'warning')
}

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((ok, fail) => {
    const img = new Image()
    img.onload = () => ok(img)
    img.onerror = () => fail(new Error('could not read a captured view'))
    img.src = src
  })
}

/** The frame with the strokes and numbers drawn in, at viewport size (what the vision model sees). */
async function annotate(sk: Sketch, viewId: string): Promise<string> {
  const view = sk.views.find((v) => v.view_id === viewId)!
  const { width, height } = view.camera.viewport
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const ctx = canvas.getContext('2d')!
  ctx.drawImage(await loadImage(view.base_png), 0, 0, width, height)
  drawStrokes(ctx, sk.strokes, viewId, false)
  return canvas.toDataURL('image/jpeg', 0.85)
}

export async function sendSketch(): Promise<void> {
  const { sketch: sk, set, update } = useStore.getState()
  if (!sk) return
  const problem = sendProblem(sk)
  if (problem) {
    logUi(problem, 'warning')
    return
  }
  set({ posting: true })
  try {
    const annotated: Record<string, string> = {}
    for (const v of new Set(sk.strokes.map((s) => s.view_id))) annotated[v] = await annotate(sk, v)
    const body: CreateRunRequest = { prompt: '', annotation: buildAnnotation(sk, annotated) }
    // sent before the POST: the run's events (intent.parsed, even run.finished) can arrive
    // before the response does, and they must find the sketch already sent
    patch(() => ({ sent: true, active: null }))
    const res = await postJSON<CreateRunResponse>('/api/runs', body)
    update((s) => (s.lastFinishedRunId === res.run_id ? {} : { ...runAccepted(s, res.run_id), status: '✏️ reading the sketch…' }))
  } catch (err) {
    editSketch()
    logUi(err instanceof ApiError && err.status === 409 ? err.message : errorText(err), 'error')
  } finally {
    set({ posting: false })
  }
}

/** The server read the sketch: questions send it back for editing; otherwise the run takes over. */
export function onIntentParsed(e: IntentParsed) {
  if (useStore.getState().sketch?.sent && e.intent.open_questions.length) editSketch()
}

/** Back to the kept sketch (questions, or the run stopped early), on the last view drawn on. */
export function editSketch() {
  const sk = useStore.getState().sketch
  if (!sk) return
  patch(() => ({ sent: false }))
  activateView(sk.strokes.at(-1)?.view_id ?? null)
}
