/** Engineering checks in 3D (world frame = design mm): the support polygon on the ground, the
 * centre of gravity with a drop line to the ground, and a badge at every finding.
 *
 * The badges are plain DOM in the app's React tree (ChecksBadges), placed every frame by a
 * projector inside the canvas. drei's <Html> gives each label its own React root, and
 * unmounting several of them at once breaks React 19 ("removeChild ... not a child"). */
import { useFrame } from '@react-three/fiber'
import { useEffect, useMemo } from 'react'
import { BufferGeometry, Color, Float32BufferAttribute, Line, LineBasicMaterial, LineLoop, Vector3 } from 'three'
import { isStale, selectFinding, SEVERITY_ICON } from '../actions/checks'
import type { ChecksResult } from '../contract'
import { useStore, type Store } from '../store/store'

const OK = '#4ade80'
const ERR = '#f87171'
const COG = '#e879f9'

const shown = (s: Store): ChecksResult | null => (s.checksShow && !isStale(s.checks, s.commit) ? s.checks : null)

/** Badge elements by id, with their world position (filled by ChecksBadges). */
const anchors = new Map<string, { el: HTMLElement; pos: number[] }>()

function Lines({ points, loop, color }: { points: number[][]; loop: boolean; color: string }) {
  const obj = useMemo(() => {
    const g = new BufferGeometry()
    g.setAttribute('position', new Float32BufferAttribute(points.flat(), 3))
    const m = new LineBasicMaterial({ color: new Color(color), depthTest: false, transparent: true, opacity: 0.9 })
    const o = loop ? new LineLoop(g, m) : new Line(g, m)
    o.renderOrder = 12
    o.raycast = () => {}
    return o
  }, [points, loop, color])
  useEffect(() => () => {
    obj.geometry.dispose()
    ;(obj.material as LineBasicMaterial).dispose()
  }, [obj])
  return <primitive object={obj} />
}

const v = new Vector3()

function Projector() {
  useFrame(({ camera, size }) => {
    for (const { el, pos } of anchors.values()) {
      v.set(pos[0], pos[1], pos[2]).project(camera)
      const behind = v.z > 1
      el.style.display = behind ? 'none' : ''
      if (!behind) {
        el.style.transform = `translate(${((v.x + 1) / 2) * size.width}px, ${((1 - v.y) / 2) * size.height}px) translate(-50%, -50%)`
      }
    }
  })
  return null
}

/** Inside the canvas. */
export function ChecksScene() {
  const checks = useStore(shown)
  const mass = checks?.mass
  const down = useMemo(() => (mass ? [mass.cog, [mass.cog[0], mass.cog[1], mass.ground_z]] : []), [mass])
  const falls = (mass?.tip_angle_deg ?? 1) <= 0
  return (
    <>
      <Projector />
      {mass && mass.support_polygon.length >= 3 && <Lines points={mass.support_polygon} loop color={falls ? ERR : OK} />}
      {mass && (
        <>
          <Lines points={down} loop={false} color={COG} />
          <mesh position={mass.cog} renderOrder={12} raycast={() => {}}>
            <sphereGeometry args={[4, 16, 10]} />
            <meshBasicMaterial color={COG} depthTest={false} />
          </mesh>
        </>
      )}
    </>
  )
}

function Badge({ id, pos, className, title, onClick, children, testid }: {
  id: string; pos: number[]; className?: string; title: string; onClick?: () => void; children: React.ReactNode; testid: string
}) {
  return (
    <span data-testid={testid} title={title} onClick={onClick}
      className={`check-badge absolute top-0 left-0 ${className ?? ''}`}
      // only clickable badges take the pointer: the rest must not block picking the model
      style={{ display: 'none', pointerEvents: onClick ? 'auto' : 'none' }}
      ref={(el) => {
        if (el) anchors.set(id, { el, pos })
        else anchors.delete(id)
      }}>
      {children}
    </span>
  )
}

/** Over the viewer, in the app's DOM. */
export function ChecksBadges() {
  const checks = useStore(shown)
  const sel = useStore((s) => s.checksSel)
  if (!checks) return null
  return (
    <div className="pointer-events-none absolute inset-0 z-[5] overflow-hidden">
      {checks.mass && (
        <Badge id="cog" pos={checks.mass.cog} title="centre of gravity" testid="cog-marker" className="cog">CoG</Badge>
      )}
      {checks.findings.map((f) => f.location && f.check !== 'stability' && (
        <Badge key={f.id} id={f.id} pos={f.location} title={f.title} testid={`marker-${f.id}`}
          className={sel === f.id ? 'sel' : ''} onClick={() => selectFinding(f.id)}>
          {SEVERITY_ICON[f.severity]}{sel === f.id ? ` ${f.title}` : ''}
        </Badge>
      ))}
    </div>
  )
}
