/** Bottom panel: the run graph (live or a past run) with step details, and the log. */
import { useEffect, useRef, useState } from 'react'
import { showRun } from '../actions/history'
import { Detail } from '../graph/Detail'
import { GraphView, useGraph } from '../graph/GraphView'
import { useStore } from '../store/store'

const LEVEL = { debug: '', info: '', warning: 'text-warn', error: 'text-err' }

function Log() {
  const log = useStore((s) => s.log)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    ref.current?.scrollTo({ top: ref.current.scrollHeight })
  }, [log])
  return (
    <div ref={ref} data-testid="log" className="flex-1 overflow-y-auto px-2.5 py-1.5 font-mono text-xs leading-snug">
      {log.map((l, i) => (
        <div key={i} className={`whitespace-pre-wrap ${LEVEL[l.level]}`}>
          {new Date(l.ts).toLocaleTimeString()} {l.text}
        </div>
      ))}
    </div>
  )
}

function RunSelect() {
  const history = useStore((s) => s.history)
  const shown = useStore((s) => s.graphRun)
  return (
    <select data-testid="run-sel" className="max-w-105" title="which run to show" value={shown}
      onChange={(e) => void showRun(e.target.value)}>
      <option value="live">● Live (current run)</option>
      {history.map((r) => (
        <option key={r.run_id} value={r.run_id}>
          {(r.started ?? '').slice(11, 19)} · {r.prompt.slice(0, 70)}{r.outcome ? ` — ${r.outcome}` : ''}
        </option>
      ))}
    </select>
  )
}

function GraphTab() {
  const m = useGraph()
  const sel = useStore((s) => s.graphSel)
  return (
    <div className="flex min-h-0 flex-1">
      <GraphView m={m} />
      {m && sel !== null && <Detail m={m} sel={sel} />}
    </div>
  )
}

export function BottomPanel() {
  const [tab, setTab] = useState<'graph' | 'log'>('graph')
  const showTools = useStore((s) => s.showTools)
  const set = useStore((s) => s.set)
  const tabClass = (t: string) => `bg-transparent px-2.5 py-1 ${tab === t ? 'bg-line! text-fg' : 'text-muted'}`
  return (
    <section className="col-start-2 flex min-h-0 flex-col bg-panel">
      <div className="flex items-center gap-1 border-b border-line px-2.5 py-1.25">
        <button className={tabClass('graph')} data-testid="tab-graph" onClick={() => setTab('graph')}>🌿 Graph</button>
        <button className={tabClass('log')} data-testid="tab-log" onClick={() => setTab('log')}>📜 Log</button>
        <span className="flex-1" />
        {tab === 'graph' && <>
          <label className="mr-2 text-xs text-muted">
            <input type="checkbox" className="mr-1 align-middle" checked={showTools}
              onChange={(e) => set({ showTools: e.target.checked })} />tool steps
          </label>
          <RunSelect />
        </>}
      </div>
      {tab === 'log' ? <Log /> : <GraphTab />}
    </section>
  )
}
