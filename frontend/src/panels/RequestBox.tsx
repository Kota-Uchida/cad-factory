/** Request box: describe a change (with picked feature references), run the agents, cancel the run. */
import { removeRef, setPickMode } from '../actions/pick'
import { cancelRun, registerPrompt, startRun } from '../actions/runs'
import { closeSketch, openSketch } from '../actions/sketch'
import { useStore } from '../store/store'

function Refs() {
  const refs = useStore((s) => s.refs)
  const list = Object.values(refs)
  if (!list.length) return null
  return (
    <div className="mt-1.5 flex flex-col gap-0.75" data-testid="refs">
      {list.map((r) => (
        <div key={r.ref_id} className="ref">
          <b className="font-mono">{r.ref_id}</b><span>{r.title} — {r.label}</span>
          <button className="x" onClick={() => removeRef(r.ref_id)}>×</button>
        </div>
      ))}
    </div>
  )
}

function WaitingList() {
  const waiting = useStore((s) => s.waiting)
  const update = useStore((s) => s.update)
  if (!waiting.length) return null
  return (
    <div className="mt-1.5 flex flex-col gap-0.75" data-testid="waiting">
      {waiting.map((w, i) => (
        <div key={i} className="ref">
          <b>⏳</b><span>{w.prompt}</span>
          <button className="x" onClick={() => update((s) => ({ waiting: s.waiting.filter((x) => x !== w) }))}>×</button>
        </div>
      ))}
    </div>
  )
}

export function RequestBox() {
  const prompt = useStore((s) => s.prompt)
  const status = useStore((s) => s.status)
  const posting = useStore((s) => s.posting)
  const activeRunId = useStore((s) => s.activeRunId)
  const pickMode = useStore((s) => s.pickMode)
  const sketching = useStore((s) => s.sketch !== null)
  const canRun = useStore((s) => s.health?.agents_available ?? false)
  const set = useStore((s) => s.set)
  return (
    <div className="sec">
      <div className="sec-hd">Request</div>
      <textarea
        ref={registerPrompt}
        data-testid="prompt"
        className="h-17.5"
        value={prompt}
        placeholder="Describe a change… (or hover the model and press C to ask about a spot)"
        onChange={(e) => set({ prompt: e.target.value })}
      />
      <Refs />
      <WaitingList />
      <div className="mt-1.5 flex items-center gap-1.5">
        <button
          data-testid="run"
          className="flex-1"
          disabled={!canRun || posting || activeRunId !== null || !prompt.trim()}
          onClick={() => void startRun(prompt)}
        >
          ▶ Run agents
        </button>
        <button
          data-testid="pick"
          className={pickMode ? 'btn-on' : 'btn-ghost'}
          title="Pick mode: click a hole, slot or face to reference it (or hold Alt)"
          onClick={() => setPickMode(!pickMode)}
        >
          🎯 Pick
        </button>
        <button
          data-testid="sketch"
          className={sketching ? 'btn-on' : 'btn-ghost'}
          title="Sketch on the view: capture views, circle places, number them and say what should happen"
          onClick={() => (sketching ? closeSketch() : openSketch())}
        >
          ✏️ Sketch
        </button>
        <button
          data-testid="cancel"
          className="btn-ghost"
          disabled={activeRunId === null}
          title="Cancel the whole run"
          onClick={() => void cancelRun()}
        >
          ■
        </button>
      </div>
      <div data-testid="status" className="mt-1.5 text-xs text-muted">{status}</div>
    </div>
  )
}
