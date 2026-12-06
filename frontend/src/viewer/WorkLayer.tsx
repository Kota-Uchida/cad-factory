/** Each agent's working copy: wireframe ghost (its target envelope) and latest build,
 * green for a new part, blue for a changed one. In time travel: the chosen saved version
 * replaces its part, the rest is dimmed. */
import { Color } from 'three'
import { useStore } from '../store/store'
import { CHANGED_COLOR, NEW_COLOR } from './materials'
import { Model } from './Model'

export function WorkLayer() {
  const work = useStore((s) => s.work)
  const tt = useStore((s) => s.timeTravel)
  return (
    <>
      {tt && <Model key={tt.url} url={tt.url} style={{ kind: 'travel', color: new Color(tt.color).getHex() }} />}
      {Object.entries(work).filter(([, w]) => w.part !== tt?.part).map(([id, w]) => {
        const color = w.color === 'changed' ? CHANGED_COLOR : NEW_COLOR
        return (
          <group key={id} name={`work:${id}`}>
            {w.ghost && !tt && <Model url={w.ghost} style={{ kind: 'ghost', color }} />}
            {w.current && <Model url={w.current} style={{ kind: 'work', color }} dim={!!tt} />}
          </group>
        )
      })}
    </>
  )
}
