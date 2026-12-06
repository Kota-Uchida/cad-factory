/** DESIGN §7.5: events are mm Z-up; GLBs are glTF (m, Y-up). Everything loaded from a GLB goes
 * under this group, so world coordinates equal event coordinates (bboxes, centroids, picks). */
import type { ReactNode } from 'react'

export function DesignFrame({ children }: { children: ReactNode }) {
  return (
    <group rotation={[Math.PI / 2, 0, 0]} scale={1000}>
      {children}
    </group>
  )
}

/** Part ID of a GLB node: `<part>__solid`, `<part>__ghost`, ... (DESIGN §7.5). */
export function partOf(o: { name: string; parent: unknown } | null): string | null {
  let cur = o as { name: string; parent: unknown } | null
  while (cur) {
    if (cur.name?.includes('__')) return cur.name.split('__')[0]
    cur = cur.parent as typeof cur
  }
  return null
}
