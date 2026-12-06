/** How each layer draws a GLB: every use gets its own clone and materials. */
import {
  Color,
  DoubleSide,
  EdgesGeometry,
  LineBasicMaterial,
  LineSegments,
  type Material,
  type Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  type Object3D,
} from 'three'

export const NEW_COLOR = 0x22c55e
export const CHANGED_COLOR = 0x3b82f6
export const REMOVED_COLOR = 0xef4444
export const CLASH_COLOR = 0xef4444

const edgeMat = new LineBasicMaterial({ color: 0x0b0d10, transparent: true, opacity: 0.55 })
const noRaycast = () => {}

export type Style =
  | { kind: 'base' }
  | { kind: 'work'; color: number }
  | { kind: 'travel'; color: number }
  | { kind: 'ghost'; color: number }
  | { kind: 'overlay'; color: number; opacity: number; order: number }

function addEdges(m: Mesh) {
  const edges = new LineSegments(new EdgesGeometry(m.geometry, 28), edgeMat)
  edges.raycast = noRaycast // hover and picking hit surfaces, never feature lines
  m.add(edges)
}

function materialFor(style: Style, original: Material | Material[]): Material | Material[] {
  switch (style.kind) {
    case 'base':
      return Array.isArray(original) ? original.map((x) => x.clone()) : original.clone()
    case 'work':
      return new MeshStandardMaterial({ color: new Color(style.color), roughness: 0.5, metalness: 0.1 })
    case 'travel':
      return new MeshStandardMaterial({
        color: new Color(style.color), roughness: 0.45, metalness: 0.1, emissive: new Color(style.color), emissiveIntensity: 0.15,
      })
    case 'ghost':
      return new MeshBasicMaterial({ color: new Color(style.color), wireframe: true, transparent: true, opacity: 0.3 })
    case 'overlay':
      return new MeshBasicMaterial({
        color: new Color(style.color), transparent: true, opacity: style.opacity, depthTest: false, side: DoubleSide,
      })
  }
}

/** Clone `src` drawn in `style`. Solid layers get CAD feature lines and stay pickable;
 * ghosts and overlays are see-through and ignore the pointer. */
export function styled(src: Object3D, style: Style): Object3D {
  const s = src.clone(true)
  s.traverse((o) => {
    const m = o as Mesh
    if (!m.isMesh) return
    m.material = materialFor(style, m.material)
    if (style.kind === 'base' || style.kind === 'work' || style.kind === 'travel') addEdges(m)
    else m.raycast = noRaycast
    if (style.kind === 'overlay') m.renderOrder = style.order
  })
  return s
}

/** Free what `styled` created (cloned geometry is shared with the cache and kept). */
export function disposeStyled(root: Object3D) {
  root.traverse((o) => {
    if ((o as LineSegments).isLineSegments) (o as LineSegments).geometry.dispose()
    const m = o as Mesh
    if (m.isMesh) (Array.isArray(m.material) ? m.material : [m.material]).forEach((x) => x.dispose())
  })
}

export function setEmissive(root: Object3D, hex: number) {
  root.traverse((o) => {
    const m = (o as Mesh).material as MeshStandardMaterial | undefined
    if ((o as Mesh).isMesh && m?.emissive) m.emissive.setHex(hex)
  })
}

/** See-through while a saved version is shown (time travel). Materials are per clone. */
export function setDim(root: Object3D, on: boolean) {
  root.traverse((o) => {
    const m = o as Mesh
    if (!m.isMesh) return
    for (const mat of Array.isArray(m.material) ? m.material : [m.material]) {
      if (on && mat.userData.dimFrom === undefined) {
        mat.userData.dimFrom = { transparent: mat.transparent, opacity: mat.opacity }
        mat.transparent = true
        mat.opacity = 0.25
      } else if (!on && mat.userData.dimFrom !== undefined) {
        Object.assign(mat, mat.userData.dimFrom)
        delete mat.userData.dimFrom
      }
      mat.needsUpdate = true
    }
  })
}
