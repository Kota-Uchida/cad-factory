import { useEffect, useRef, useState } from 'react'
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

export function BottomPanel() {
  const [tab, setTab] = useState<'graph' | 'log'>('graph')
  const tabClass = (t: string) => `bg-transparent px-2.5 py-1 ${tab === t ? 'bg-line! text-fg' : 'text-muted'}`
  return (
    <section className="col-start-2 flex min-h-0 flex-col bg-panel">
      <div className="flex items-center gap-1 border-b border-line px-2.5 py-1.25">
        <button className={tabClass('graph')} onClick={() => setTab('graph')}>🌿 Graph</button>
        <button className={tabClass('log')} onClick={() => setTab('log')}>📜 Log</button>
      </div>
      {tab === 'log' ? (
        <Log />
      ) : (
        <div className="p-5 text-muted">
          The agents' steps will appear here as a graph: one lane per agent, one node per code version.
        </div>
      )}
    </section>
  )
}
