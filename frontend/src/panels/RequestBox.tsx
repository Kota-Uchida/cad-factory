/** Request box: describe a change, run the agents, cancel the run. */
import { cancelRun, registerPrompt, startRun } from '../actions/runs'
import { useStore } from '../store/store'

export function RequestBox() {
  const prompt = useStore((s) => s.prompt)
  const status = useStore((s) => s.status)
  const posting = useStore((s) => s.posting)
  const activeRunId = useStore((s) => s.activeRunId)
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
        placeholder="Describe a change…"
        onChange={(e) => set({ prompt: e.target.value })}
      />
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
