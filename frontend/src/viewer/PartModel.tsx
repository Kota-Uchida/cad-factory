/** One part's GLB: own material copies (so highlights stay per part) and CAD feature lines. */
import { useGLTF } from '@react-three/drei'
import { useEffect, useMemo } from 'react'
import { EdgesGeometry, LineBasicMaterial, LineSegments, type Mesh, type Object3D } from 'three'

const edgeMat = new LineBasicMaterial({ color: 0x0b0d10, transparent: true, opacity: 0.55 })
const noRaycast = () => {}

export function cloneWithEdges(src: Object3D): Object3D {
  const s = src.clone(true)
  s.traverse((o) => {
    const m = o as Mesh
    if (!m.isMesh) return
    m.material = Array.isArray(m.material) ? m.material.map((x) => x.clone()) : m.material.clone()
    const edges = new LineSegments(new EdgesGeometry(m.geometry, 28), edgeMat)
    edges.raycast = noRaycast // hover and picking hit surfaces, never feature lines
    m.add(edges)
  })
  return s
}

export function disposeEdges(root: Object3D) {
  root.traverse((o) => {
    if ((o as LineSegments).isLineSegments) (o as LineSegments).geometry.dispose()
  })
}

export function PartModel({ url }: { url: string }) {
  const gltf = useGLTF(url, false)
  const scene = useMemo(() => cloneWithEdges(gltf.scene), [gltf.scene])
  useEffect(() => () => disposeEdges(scene), [scene])
  return <primitive object={scene} />
}
