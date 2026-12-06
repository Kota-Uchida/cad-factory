/** The selected agent's part script: live typing, then the diff to its previous version. */
import { useEffect, useRef } from 'react'
import { useStore } from '../store/store'

function lineClass(l: string) {
  if (l.startsWith('@@')) return 'hunk'
  if (l.startsWith('+') && !l.startsWith('+++')) return 'add'
  if (l.startsWith('-') && !l.startsWith('---')) return 'del'
  return ''
}

export function CodePanel() {
  const selected = useStore((s) => s.selected)
  const open = useStore((s) => s.codeOpen)
  const mode = useStore((s) => s.codeMode)
  const code = useStore((s) => (s.selected ? s.code[s.selected] : undefined))
  const part = useStore((s) => (s.selected ? s.agents[s.selected]?.part : undefined))
  const set = useStore((s) => s.set)
  const body = useRef<HTMLPreElement>(null)
  const typing = code?.status === 'typing'
  useEffect(() => {
    if (typing && body.current) body.current.scrollTop = body.current.scrollHeight
  }, [typing, code?.content])
  if (!open || !selected) return null
  const version = code ? (typing ? `typing v${code.version}…` : `v${code.version}`) : 'no code yet'
  return (
    <div
      data-testid="code-panel"
      className="absolute top-2.5 bottom-2.5 left-2.5 z-6 flex w-[min(560px,46%)] flex-col rounded-lg border border-line bg-[#0e1014]/96"
    >
      <div className="flex items-center justify-between gap-2 border-b border-line px-2.5 py-1.5">
        <b className="font-mono">{selected} · parts/{part ?? '?'}.py · {version}</b>
        <span className="flex gap-1">
          <button className="btn-ghost btn-sm" onClick={() => set({ codeMode: mode === 'diff' ? 'full' : 'diff' })}>
            {mode}
          </button>
          <button className="btn-ghost btn-sm" onClick={() => set({ codeOpen: false })}>×</button>
        </span>
      </div>
      <pre ref={body} className="code">
        {code && (typing || mode === 'full' || !code.diff ? (
          <>{code.content}{typing && <span className="cursor">&nbsp;</span>}</>
        ) : (
          code.diff.split('\n').map((l, i) => <div key={i} className={lineClass(l)}>{l || ' '}</div>)
        ))}
      </pre>
    </div>
  )
}
