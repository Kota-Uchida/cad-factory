/** Sketch mode over the viewer (DESIGN §8): the toolbar with callouts and notes, the strip of
 * captured views, and the frozen view to draw on. Strokes are raycast when they are finished. */
import { useEffect, useRef, useState } from 'react'
import {
  activateView,
  addCallout,
  addStroke,
  calloutColor,
  captureView,
  closeSketch,
  drawStrokes,
  ellipsePixels,
  linePixels,
  mark,
  MAX_VIEWS,
  removeCallout,
  removeView,
  selectCallout,
  sendProblem,
  sendSketch,
  setNote,
  setTool,
  thin,
  undoStroke,
} from '../actions/sketch'
import type { StrokeKind } from '../contract'
import { type Sketch, type SketchViewShot, useStore } from '../store/store'

type Px = [number, number]

const TOOLS: { kind: StrokeKind; icon: string; title: string }[] = [
  { kind: 'circle', icon: '◯', title: 'Circle: drag a box around the area' },
  { kind: 'line', icon: '╱', title: 'Line: drag from start to end' },
  { kind: 'freeform', icon: '〰', title: 'Freehand' },
]

/** The pixels a drag makes with the current tool. */
function strokePixels(tool: StrokeKind, pts: Px[]): Px[] {
  if (pts.length < 2) return pts
  const [a, b] = [pts[0], pts[pts.length - 1]]
  if (tool === 'circle') return ellipsePixels(a, b)
  if (tool === 'line') return linePixels(a, b)
  return thin(pts)
}

function DrawSurface({ sk, view }: { sk: Sketch; view: SketchViewShot }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [drag, setDrag] = useState<Px[] | null>(null)
  const { width, height } = view.camera.viewport
  const { strokes, current, tool } = sk

  useEffect(() => {
    const ctx = canvas.current?.getContext('2d')
    if (!ctx) return
    ctx.clearRect(0, 0, width, height)
    drawStrokes(ctx, strokes, view.view_id)
    if (drag && drag.length > 1) {
      ctx.setLineDash([6, 4])
      drawStrokes(ctx, [{ callout: current, view_id: view.view_id, kind: tool, pixels: strokePixels(tool, drag), hits: [], hitPx: [] }], view.view_id, false)
      ctx.setLineDash([])
    }
  }, [strokes, current, tool, drag, view.view_id, width, height])

  const at = (e: React.PointerEvent): Px => {
    const r = canvas.current!.getBoundingClientRect()
    return [((e.clientX - r.left) * width) / r.width, ((e.clientY - r.top) * height) / r.height]
  }
  return (
    <div className="absolute inset-0 z-20" data-testid="sketch-surface">
      <img src={view.base_png} alt="" className="absolute inset-0 h-full w-full select-none" draggable={false} />
      <canvas
        ref={canvas}
        width={width}
        height={height}
        className="absolute inset-0 h-full w-full cursor-crosshair touch-none"
        onPointerDown={(e) => {
          if (e.button !== 0) return
          e.currentTarget.setPointerCapture(e.pointerId)
          setDrag([at(e)])
        }}
        onPointerMove={(e) => drag && setDrag([...drag, at(e)])}
        onPointerUp={() => {
          if (drag) addStroke(strokePixels(sk.tool, drag))
          setDrag(null)
        }}
      />
    </div>
  )
}

function Toolbar({ sk }: { sk: Sketch }) {
  const posting = useStore((s) => s.posting)
  const busy = useStore((s) => s.activeRunId !== null)
  const problem = sendProblem(sk)
  const missed = sk.callouts.filter((c) => sk.strokes.some((s) => s.callout === c.id && !s.hits.length))
  return (
    <div
      data-testid="sketch-panel"
      className="absolute left-3 top-3 z-30 w-80 rounded-[10px] border border-line bg-[#14161c]/95 p-2.5 text-xs shadow-[0_8px_24px_rgba(0,0,0,.45)]"
    >
      <div className="mb-2 flex items-center gap-1.5">
        <b className="flex-1 text-[13px]">✏️ Sketch</b>
        {TOOLS.map((t) => (
          <button key={t.kind} data-testid={`tool-${t.kind}`} title={t.title} className={sk.tool === t.kind ? 'btn-on btn-sm' : 'btn-ghost btn-sm'} onClick={() => setTool(t.kind)}>
            {t.icon}
          </button>
        ))}
        <button className="btn-ghost btn-sm" title="Undo the last stroke" disabled={!sk.strokes.length} onClick={undoStroke}>↶</button>
        <button className="x" title="Leave sketch mode (the sketch is discarded)" onClick={closeSketch}>×</button>
      </div>
      <div className="flex flex-col gap-1.5">
        {sk.callouts.map((c) => (
          <div
            key={c.id}
            className={`flex items-start gap-1.5 rounded-md border p-1 ${c.id === sk.current ? 'border-zinc-400' : 'border-transparent'}`}
            onClick={() => selectCallout(c.id)}
          >
            <span className="pinnum-static mt-1 shrink-0" style={{ background: calloutColor(c.id) }}>{c.id}</span>
            <textarea
              data-testid={`callout-note-${c.id}`}
              className="h-10 min-w-0 flex-1 text-xs"
              placeholder={`${mark(c.id)} What should happen here?`}
              value={c.note}
              onFocus={() => selectCallout(c.id)}
              onChange={(e) => setNote(c.id, e.target.value)}
              onKeyDown={(e) => e.stopPropagation()}
            />
            <span className="mt-1 w-6 shrink-0 text-right text-muted" title="strokes">{sk.strokes.filter((s) => s.callout === c.id).length}</span>
            <button className="x" title="Remove this callout and its strokes" onClick={(e) => { e.stopPropagation(); removeCallout(c.id) }}>×</button>
          </div>
        ))}
      </div>
      <div className="mt-2 flex items-center gap-1.5">
        <button className="btn-ghost btn-sm" data-testid="add-callout" disabled={sk.callouts.length >= 9} onClick={addCallout}>+ callout</button>
        <span className="flex-1" />
        <button data-testid="sketch-send" disabled={!!problem || posting || busy || sk.sent} title={problem ?? (busy ? 'Wait for the current run to finish' : 'Send the sketch as one request')} onClick={() => void sendSketch()}>
          {sk.sent ? 'Reading…' : 'Send ▶'}
        </button>
      </div>
      {missed.length > 0 && (
        <div className="mt-1.5 text-amber-300">⚠ {missed.map((c) => mark(c.id)).join(' ')}: a stroke misses the model (no white hit dots).</div>
      )}
      {!sk.views.length && <div className="mt-1.5 text-muted">Orbit to a good angle, then 📷 Capture view to draw on it.</div>}
      {problem && sk.views.length > 0 && <div className="mt-1.5 text-muted">{problem}</div>}
    </div>
  )
}

function ViewStrip({ sk }: { sk: Sketch }) {
  return (
    <div data-testid="sketch-views" className="absolute bottom-3 left-1/2 z-30 flex -translate-x-1/2 items-end gap-2 rounded-[10px] border border-line bg-[#14161c]/95 p-2">
      {sk.views.map((v, i) => (
        <div key={v.view_id} className="relative">
          <button
            data-testid={`view-${v.view_id}`}
            title={`View ${i + 1}: draw on it`}
            className={`block overflow-hidden rounded-md border-2 p-0 ${sk.active === v.view_id ? 'border-pick' : 'border-transparent'}`}
            onClick={() => activateView(v.view_id)}
          >
            <img src={v.base_png} alt={`view ${i + 1}`} className="h-14 w-24 object-cover" />
          </button>
          <span className="absolute left-1 top-0.5 text-[10px] font-bold text-white drop-shadow">{i + 1}</span>
          <button className="x absolute -right-1.5 -top-1.5" title="Remove this view and its strokes" onClick={() => removeView(v.view_id)}>×</button>
        </div>
      ))}
      <div className="flex flex-col gap-1">
        {sk.active && <button className="btn-ghost btn-sm" data-testid="sketch-orbit" onClick={() => activateView(null)}>🔄 Orbit</button>}
        <button className="btn-sm" data-testid="sketch-capture" disabled={sk.views.length >= MAX_VIEWS || !!sk.active} title={sk.active ? 'Orbit first, then capture the next view' : 'Freeze this view to draw on it'} onClick={captureView}>
          📷 Capture view
        </button>
      </div>
    </div>
  )
}

export function SketchOverlay() {
  const sk = useStore((s) => s.sketch)
  if (!sk || sk.sent) return null
  const view = sk.views.find((v) => v.view_id === sk.active)
  return (
    <>
      {view && <DrawSurface sk={sk} view={view} />}
      <Toolbar sk={sk} />
      <ViewStrip sk={sk} />
    </>
  )
}
