/** Pointer handling for solid parts (base and working copies):
 * - hover: highlight + tooltip; in pick mode (or with Alt) the feature under the pointer
 * - click: add the part's name to the request; in pick mode reference the feature;
 *   Ctrl+click (or C over a part) opens the chat anchored at that spot */
import type { ThreeEvent } from '@react-three/fiber'
import { type ReactNode, useRef } from 'react'
import type { Mesh, MeshStandardMaterial } from 'three'
import { addRefAt, type Hit, hoverPick, openChatAt, setLastHit } from '../actions/pick'
import { insertText } from '../actions/runs'
import { useStore, type Vec3 } from '../store/store'
import { partOf } from './DesignFrame'
import { setPickRoot } from './SketchBridge'

const HOVER_EMISSIVE = 0x334155

const hitOf = (e: ThreeEvent<PointerEvent | MouseEvent>): Hit | null => {
  const part = partOf(e.object)
  return part ? { part, point: e.point.toArray() as Vec3 } : null
}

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
    const h = hitOf(e)
    setLastHit(h)
    const { pickMode, chat } = useStore.getState()
    const at = { x: e.nativeEvent.clientX, y: e.nativeEvent.clientY }
    if (pickMode || e.nativeEvent.altKey) {
      highlight(null)
      hoverPick(h)
      setStore({ hover: h ? { part: h.part, ...at } : null })
      return
    }
    if (useStore.getState().pickHover && !chat) setStore({ pickHover: null })
    if (chat) {
      // keep the chat box readable
      highlight(null)
      setStore({ hover: null })
      return
    }
    highlight(h ? (e.object as Mesh) : null)
    setStore({ hover: h ? { part: h.part, ...at } : null })
  }
  const onOut = () => {
    highlight(null)
    setLastHit(null)
    hoverPick(null)
    setStore({ hover: null })
  }
  const onClick = (e: ThreeEvent<MouseEvent>) => {
    e.stopPropagation()
    if (e.delta > 4) return // that was an orbit drag
    const h = hitOf(e)
    if (!h) return
    if (e.nativeEvent.ctrlKey || e.nativeEvent.metaKey) void openChatAt(h)
    else if (useStore.getState().pickMode || e.nativeEvent.altKey) void addRefAt(h)
    else insertText(h.part)
  }

  return (
    <group ref={setPickRoot} onPointerMove={onMove} onPointerOut={onOut} onClick={onClick}>
      {children}
    </group>
  )
}
