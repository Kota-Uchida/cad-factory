/** `window.cadDemo`: a small scripting surface for the demo autopilot (demo/run_demo.py) and the
 * end-to-end tests. It only reads state and moves the camera; it changes no design data. */
import { useThree } from '@react-three/fiber'
import { useEffect } from 'react'
import { Box3, type Mesh, Raycaster, Vector2, Vector3 } from 'three'
import type { CadDemo } from '../cadDemo'
import { useStore } from '../store/store'
import { partOf } from './DesignFrame'

/** The part of drei's OrbitControls the camera moves need. */
interface Orbit {
  target: Vector3
  update(): void
}

export function DemoBridge() {
  const { camera, scene, gl, controls } = useThree()
  useEffect(() => {
    const orbit = controls as unknown as Orbit | null
    const solid = (part: string): Mesh | null => {
      let found: Mesh | null = null
      scene.traverseVisible((o) => {
        if (!found && (o as Mesh).isMesh && o.name.startsWith(`${part}__solid`)) found = o as Mesh
      })
      return found
    }
    const ray = new Raycaster()
    const partAt = (x: number, y: number) => {
      const r = gl.domElement.getBoundingClientRect()
      ray.setFromCamera(new Vector2(((x - r.left) / r.width) * 2 - 1, -((y - r.top) / r.height) * 2 + 1), camera)
      const hit = ray.intersectObject(scene, true).find((h) => (h.object as Mesh).isMesh && h.object.visible)
      return hit ? partOf(hit.object) : null
    }
    const toScreen = (p: Vector3) => {
      const v = p.clone().project(camera)
      const r = gl.domElement.getBoundingClientRect()
      return { x: r.left + ((v.x + 1) / 2) * r.width, y: r.top + ((1 - v.y) / 2) * r.height, behind: v.z > 1 }
    }

    const demo: CadDemo = {
      setView(pos, target, ms = 1500) {
        const p0 = camera.position.clone(), p1 = new Vector3(...pos)
        const t0 = orbit?.target.clone() ?? new Vector3(), t1 = new Vector3(...target)
        const start = performance.now()
        return new Promise((done) => {
          const step = (now: number) => {
            const k = Math.min(1, (now - start) / Math.max(ms, 1))
            const e = k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2
            camera.position.lerpVectors(p0, p1, e)
            orbit?.target.lerpVectors(t0, t1, e)
            orbit?.update()
            if (k < 1) requestAnimationFrame(step)
            else done()
          }
          requestAnimationFrame(step)
        })
      },
      partScreen(part, dz = 0) {
        const o = solid(part)
        if (!o) return null
        const goal = new Box3().setFromObject(o).getCenter(new Vector3())
        goal.z = Math.min(new Box3().setFromObject(o).max.z, goal.z + dz)
        const pos = o.geometry.attributes.position
        const stride = Math.max(1, Math.floor(pos.count / 400))
        const cands: Vector3[] = []
        for (let i = 0; i < pos.count; i += stride) cands.push(new Vector3().fromBufferAttribute(pos, i).applyMatrix4(o.matrixWorld))
        cands.sort((a, b) => a.distanceTo(goal) - b.distanceTo(goal))
        for (const c of cands.slice(0, 120)) {
          const s = toScreen(c)
          if (s.behind) continue
          // nudge towards the camera-facing interior of the face; check what a click there would hit
          for (const [dx, dy] of [[0, 0], [3, 3], [-3, 3], [3, -3], [-3, -3], [6, 0], [0, 6]]) {
            if (partAt(s.x + dx, s.y + dy) === part) return { x: s.x + dx, y: s.y + dy }
          }
        }
        return null
      },
      hasPart: (part) => !!solid(part),
      title: (text = 'CadFactory', sub = '') => useStore.getState().set({ titleCard: { text, sub } }),
      hideTitle: () => useStore.getState().set({ titleCard: null }),
      state() {
        const s = useStore.getState()
        return {
          run: s.run?.run_id ?? null,
          running: s.activeRunId !== null,
          agents: Object.values(s.agents).map((a) => ({
            id: a.agent_id, part: a.part, status: a.status, step: a.step, thought: s.thoughts[a.agent_id]?.text ?? '',
          })),
          reviews: s.attention.filter((a) => a.kind === 'review').length,
        }
      },
    }
    window.cadDemo = demo
    return () => {
      delete window.cadDemo
    }
  }, [camera, scene, gl, controls])
  return null
}
