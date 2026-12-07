/** How the server read the sketch (intent.parsed): one line per callout, or the questions that
 * stopped the run before modelling. The sketch is kept so it can be fixed and sent again. */
import { calloutColor, editSketch } from '../actions/sketch'
import type { CalloutIntent } from '../contract'
import { useStore } from '../store/store'

const ACTION: Record<CalloutIntent['action'], string> = {
  add_part: 'add part',
  edit_part: 'edit',
  move: 'move',
  resize: 'resize',
  remove_feature: 'remove',
}

function Line({ c }: { c: CalloutIntent }) {
  const where = c.new_part_id ? `new ${c.new_part_id}${c.target_parts.length ? ` on ${c.target_parts.join(', ')}` : ''}` : c.target_parts.join(', ')
  return (
    <div className="my-1 flex gap-1.5">
      <span className="pinnum-static shrink-0" style={{ background: calloutColor(c.callout) }}>{c.callout}</span>
      <div className="min-w-0">
        <b>{ACTION[c.action]}</b> · {c.feature.replace('_', ' ')} → <span className="font-mono">{where || '?'}</span>
        <div className="text-muted">{c.shape_description}</div>
      </div>
    </div>
  )
}

export function IntentCard() {
  const intent = useStore((s) => s.intent)
  const live = useStore((s) => s.intent !== null && s.activeRunId === s.intent.run_id)
  const sketch = useStore((s) => s.sketch)
  const set = useStore((s) => s.set)
  if (!intent) return null
  const q = intent.intent.open_questions
  if (!live && !(q.length && sketch)) return null
  return (
    <div className="sec" data-testid="intent-card">
      <div className="sec-hd flex items-center">
        <span className="flex-1">✏️ Sketch {q.length ? '— needs clarification' : 'read as'}</span>
        {!live && <button className="x" title="Dismiss" onClick={() => set({ intent: null })}>×</button>}
      </div>
      <div className="text-xs">
        {!q.length && <div className="mb-1">{intent.intent.summary}</div>}
        {intent.intent.callouts.map((c) => <Line key={c.callout} c={c} />)}
        {q.length > 0 && (
          <div className="mt-1.5 rounded-md border border-amber-600/60 bg-amber-950/40 p-2" data-testid="intent-questions">
            <div className="mb-1 font-bold text-amber-300">Not modelled yet. Please clarify:</div>
            <ul className="ml-4 list-disc">{q.map((x, i) => <li key={i}>{x}</li>)}</ul>
            {sketch?.sent === false && <div className="mt-1 text-muted">Fix the callouts in the sketch and press Send again.</div>}
            {sketch?.sent && <button className="btn-sm mt-1.5" onClick={editSketch}>Edit the sketch</button>}
          </div>
        )}
      </div>
    </div>
  )
}
