/** The merged assembly (base layer), with hover → part name tooltip. */
import type { ThreeEvent } from '@react-three/fiber'
import { Suspense, useRef } from 'react'
import type { Mesh, MeshStandardMaterial } from 'three'
import { useStore } from '../store/store'
import { partOf } from './DesignFrame'
import { PartModel } from './PartModel'

const HOVER_EMISSIVE = 0x334155

export function Assembly() {
  const parts = useStore((s) => s.parts)
  const setStore = useStore((s) => s.set)
  const hovered = useRef<Mesh | null>(null)

  const highlight = (mesh: Mesh | null) => {
    if (hovered.current === mesh) return
    const prev = hovered.current?.material as MeshStandardMaterial | undefined
    if (prev?.emissive) prev.emissive.setHex(hovered.current!.userData.emis ?? 0)
    hovered.current = mesh
    const mat = mesh?.material as MeshStandardMaterial | undefined
    if (mesh && mat?.emissive) {
      mesh.userData.emis = mat.emissive.getHex()
      mat.emissive.setHex(HOVER_EMISSIVE)
    }
  }

  const onMove = (e: ThreeEvent<PointerEvent>) => {
    e.stopPropagation()
    const part = partOf(e.object)
    highlight(part ? (e.object as Mesh) : null)
    setStore({ hover: part ? { part, x: e.nativeEvent.clientX, y: e.nativeEvent.clientY } : null })
  }
  const onOut = () => {
    highlight(null)
    setStore({ hover: null })
  }

  return (
    <group onPointerMove={onMove} onPointerOut={onOut}>
      {parts.map((p) => (
        <Suspense key={p.glb_url} fallback={null}>
          <PartModel url={p.glb_url} />
        </Suspense>
      ))}
    </group>
  )
}
