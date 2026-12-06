/** Pointer handling for solid parts (base and working copies): hover highlight + tooltip,
 * click adds the part's name to the request. */
import type { ThreeEvent } from '@react-three/fiber'
import { type ReactNode, useRef } from 'react'
import type { Mesh, MeshStandardMaterial } from 'three'
import { insertText } from '../actions/runs'
import { useStore } from '../store/store'
import { partOf } from './DesignFrame'

const HOVER_EMISSIVE = 0x334155

export function Pickable({ children }: { children: ReactNode }) {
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
  const onClick = (e: ThreeEvent<MouseEvent>) => {
    e.stopPropagation()
    if (e.delta > 4) return // that was an orbit drag
    const part = partOf(e.object)
    if (part) insertText(part)
  }

  return (
    <group onPointerMove={onMove} onPointerOut={onOut} onClick={onClick}>
      {children}
    </group>
  )
}
