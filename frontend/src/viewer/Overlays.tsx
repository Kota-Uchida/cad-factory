/** See-through overlays: geometry diffs and clash volumes (GLBs, inside the design frame),
 * clash centroids and agent focus boxes (event coordinates, mm). */
import { useEffect, useMemo } from 'react'
import { Box3, Box3Helper, Color, Vector3 } from 'three'
import type { BBox } from '../contract'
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
