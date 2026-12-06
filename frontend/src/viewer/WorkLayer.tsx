/** Each agent's working copy: wireframe ghost (its target envelope) and latest build,
 * green for a new part, blue for a changed one. */
import { useStore } from '../store/store'
import { CHANGED_COLOR, NEW_COLOR } from './materials'
import { Model } from './Model'

export function WorkLayer() {
  const work = useStore((s) => s.work)
  return (
    <>
      {Object.entries(work).map(([id, w]) => {
        const color = w.color === 'changed' ? CHANGED_COLOR : NEW_COLOR
        return (
          <group key={id} name={`work:${id}`}>
            {w.ghost && <Model url={w.ghost} style={{ kind: 'ghost', color }} />}
            {w.current && <Model url={w.current} style={{ kind: 'work', color }} />}
          </group>
        )
      })}
    </>
  )
}
