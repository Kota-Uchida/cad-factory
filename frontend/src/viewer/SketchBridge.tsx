/** Gives the sketch (actions/sketch.ts) what only the canvas has: frames, rays and the camera. */
import { useThree } from '@react-three/fiber'
import { useEffect } from 'react'
import { type Mesh, type Object3D, PerspectiveCamera, Raycaster, Vector2, type Vector3 } from 'three'
import { setSketchBridge } from '../actions/sketch'
import type { CameraPose } from '../contract'
import type { Vec3 } from '../store/store'
import { partOf } from './DesignFrame'

/** The part of drei's OrbitControls the camera moves need. */
interface Orbit {
  target: Vector3
  update(): void
}

/** Solid parts only: set by Pickable (base assembly and working copies, no overlays). */
let pickRoot: Object3D | null = null
export const setPickRoot = (o: Object3D | null) => {
  pickRoot = o
}

const visible = (o: Object3D | null): boolean => {
  for (let cur = o; cur; cur = cur.parent) if (!cur.visible) return false
  return true
}

const r3 = (v: Vector3): Vec3 => [v.x, v.y, v.z].map((x) => Math.round(x * 100) / 100) as Vec3

export function SketchBridge() {
  const { camera, scene, gl, controls, size } = useThree()
  useEffect(() => {
    const orbit = controls as unknown as Orbit | null
    const ray = new Raycaster()
    setSketchBridge({
      capture() {
        gl.render(scene, camera) // the drawing buffer is only valid right after a render
        const png = gl.domElement.toDataURL('image/jpeg', 0.9)
        const pose: CameraPose = {
          position: r3(camera.position),
          target: r3(orbit?.target ?? camera.position.clone().setZ(0)),
          up: r3(camera.up),
          fov: (camera as PerspectiveCamera).fov ?? 38,
          viewport: { width: Math.round(size.width), height: Math.round(size.height) },
        }
        return { png, camera: pose }
      },
      raycast(ndcX, ndcY) {
        if (!pickRoot) return null
        ray.setFromCamera(new Vector2(ndcX, ndcY), camera)
        const hit = ray.intersectObject(pickRoot, true).find((h) => (h.object as Mesh).isMesh && visible(h.object) && partOf(h.object))
        if (!hit) return null
        const n = hit.face ? hit.face.normal.clone().transformDirection(hit.object.matrixWorld) : null
        return { point: r3(hit.point), normal: n ? r3(n) : [0, 0, 1], part: partOf(hit.object)! }
      },
      restore(pose) {
        camera.position.set(...pose.position)
        camera.up.set(...pose.up)
        if (orbit) {
          orbit.target.set(...pose.target)
          orbit.update()
        } else camera.lookAt(...pose.target)
      },
    })
    return () => setSketchBridge(null)
  }, [camera, scene, gl, controls, size])
  return null
}
