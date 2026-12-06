/** The merged assembly (base layer). A part an agent is rebuilding is replaced by its working
 * copy (unmounted, not just hidden: raycasting would still hit an invisible mesh). */
import { useMemo } from 'react'
import { useStore } from '../store/store'
import { Model } from './Model'

const BASE = { kind: 'base' } as const

export function Assembly() {
  const parts = useStore((s) => s.parts)
  const work = useStore((s) => s.work)
  const hidden = useMemo(
    () => new Set(Object.values(work).filter((w) => w.current).map((w) => w.part)),
    [work],
  )
  return (
    <>
      {parts.filter((p) => !hidden.has(p.part)).map((p) => (
        <Model key={p.part} url={p.glb_url} style={BASE} />
      ))}
    </>
  )
}
