/** The merged assembly (base layer). A part an agent is rebuilding is replaced by its working
 * copy (unmounted, not just hidden: raycasting would still hit an invisible mesh). */
import { useMemo } from 'react'
import { useStore } from '../store/store'
import { useFlash } from './flash'
import { Model } from './Model'

const BASE = { kind: 'base' } as const

export function Assembly() {
  const parts = useStore((s) => s.parts)
  const work = useStore((s) => s.work)
  const glow = useStore((s) => s.glow)
  const glowing = useFlash(glow?.seq ?? null, 4000)
  const tt = useStore((s) => s.timeTravel)
  const hidden = useMemo(
    () => new Set(Object.values(work).filter((w) => w.current).map((w) => w.part)),
    [work],
  )
  return (
    <>
      {parts.filter((p) => !hidden.has(p.part) && p.part !== tt?.part).map((p) => (
        <Model key={p.part} url={p.glb_url} style={BASE} dim={!!tt} glow={glowing && !!glow?.parts.includes(p.part)} />
      ))}
    </>
  )
}
