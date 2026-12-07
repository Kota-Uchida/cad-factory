/** See-through overlays: geometry diffs and clash volumes (GLBs, inside the design frame),
 * clash centroids and agent focus boxes (event coordinates, mm). */
import { Html } from '@react-three/drei'
import { useEffect, useMemo } from 'react'
import { Box3, Box3Helper, Color, Vector3 } from 'three'
import { calloutColor } from '../actions/sketch'
import type { BBox, ReviewFinding } from '../contract'
import { PIN_COLOR } from '../panels/ReviewBox'
import { isActive, type State } from '../store/reducer'
import { useStore } from '../store/store'
import { useFlash } from './flash'
import { CHANGED_COLOR, CLASH_COLOR, NEW_COLOR, REMOVED_COLOR } from './materials'
import { Model } from './Model'

const DIFF_MS = 9000

function Diff({ d }: { d: State['diffs'][string] }) {
  const shown = useFlash(d.seq, DIFF_MS)
  if (!shown) return null
  const added = d.color === 'changed' ? CHANGED_COLOR : NEW_COLOR
  return (
    <>
      {d.added_url && <Model url={d.added_url} style={{ kind: 'overlay', color: added, opacity: 0.85, order: 8 }} />}
      {d.removed_url && <Model url={d.removed_url} style={{ kind: 'overlay', color: REMOVED_COLOR, opacity: 0.55, order: 8 }} />}
    </>
  )
}

/** Inside the design frame. */
export function GlbOverlays() {
  const diffs = useStore((s) => s.diffs)
  const clashes = useStore((s) => s.clashes)
  return (
    <>
      {Object.values(diffs).map((d) => <Diff key={`${d.agent_id}:${d.seq}`} d={d} />)}
      {clashes.map((c) => c.clash_mesh_url && (
        <Model key={c.id} url={c.clash_mesh_url} style={{ kind: 'overlay', color: CLASH_COLOR, opacity: 0.9, order: 10 }} />
      ))}
    </>
  )
}

function FocusBox({ bbox, color }: { bbox: BBox; color: string }) {
  const helper = useMemo(() => {
    const h = new Box3Helper(new Box3(new Vector3(...bbox.min), new Vector3(...bbox.max)), new Color(color))
    ;(h.material as { depthTest: boolean }).depthTest = false
    h.renderOrder = 9
    h.raycast = () => {}
    return h
  }, [bbox, color])
  useEffect(() => () => {
    helper.geometry.dispose()
    ;(helper.material as { dispose(): void }).dispose()
  }, [helper])
  return <primitive object={helper} />
}

/** In world (design-frame, mm) coordinates, outside the GLB root group. */
export function WorldOverlays() {
  const agents = useStore((s) => s.agents)
  const clashes = useStore((s) => s.clashes)
  return (
    <>
      {Object.values(agents).map((a) => a.focus?.bbox && isActive(a.status) && (
        <FocusBox key={a.agent_id} bbox={a.focus.bbox} color={a.color} />
      ))}
      {clashes.map((c) => c.centroid && (
        <mesh key={c.id} position={c.centroid} renderOrder={11} raycast={() => {}}>
          <sphereGeometry args={[2.5, 16, 10]} />
          <meshBasicMaterial color={CLASH_COLOR} depthTest={false} />
        </mesh>
      ))}
    </>
  )
}

const pad = (b: BBox, mm = 1.5): BBox => ({ min: b.min.map((v) => v - mm) as BBox['min'], max: b.max.map((v) => v + mm) as BBox['max'] })

/** World frame: where each sketch callout landed (from the hits), numbered, while its run is on. */
export function IntentRegions() {
  const intent = useStore((s) => (s.intent && s.activeRunId === s.intent.run_id ? s.intent : null))
  if (!intent) return null
  return (
    <>
      {intent.intent.callouts.map((c) => c.region && (
        <group key={c.callout}>
          <FocusBox bbox={pad(c.region)} color={calloutColor(c.callout)} />
          <Html position={c.region.max} zIndexRange={[13, 13]} style={{ pointerEvents: 'none' }}>
            <span className="pinnum" style={{ background: calloutColor(c.callout) }}>{c.callout}</span>
          </Html>
        </group>
      ))}
    </>
  )
}

/** World frame: numbered pins of the visual review findings (DESIGN §6.2), for agents waiting
 * for your sign-off and for the selected agent, matching the numbers on its card. */
export function ReviewPins() {
  const attention = useStore((s) => s.attention)
  const reviews = useStore((s) => s.reviews)
  const selected = useStore((s) => s.selected)
  const pins = useMemo(() => {
    const out = new Map<string, ReviewFinding[]>()
    for (const a of attention) if (a.kind === 'signoff') out.set(a.e.agent_id, a.e.findings)
    const r = selected ? reviews[selected] : undefined
    if (r && !out.has(r.agent_id)) out.set(r.agent_id, r.findings)
    return [...out].flatMap(([agent, fs]) => fs.filter((f) => f.pin).map((f) => ({ agent, f })))
  }, [attention, reviews, selected])
  return (
    <>
      {pins.map(({ agent, f }) => (
        <Html key={`${agent}-${f.n}`} position={f.pin!} zIndexRange={[14, 14]} style={{ pointerEvents: 'none' }}>
          <span className="pinnum" data-testid={`pin-${agent}-${f.n}`} style={{ background: PIN_COLOR[f.severity] }}>{f.n}</span>
          <span className="pinlabel">{f.title}</span>
        </Html>
      ))}
    </>
  )
}
