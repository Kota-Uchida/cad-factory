import { useStore } from '../store/store'

export function Header() {
  const connected = useStore((s) => s.connected)
  const product = useStore((s) => s.product)
  return (
    <header className="flex h-11 items-center gap-2.5 border-b border-line bg-panel px-3">
      <span
        data-testid="conn"
        data-connected={connected}
        title={connected ? 'connected to the backend' : 'not connected to the backend'}
        className={`size-2.25 rounded-full ${connected ? 'bg-ok' : 'bg-err'}`}
      />
      <h1 className="m-0 text-[15px] font-bold tracking-wide">CadFactory</h1>
      <span data-testid="product" className="text-xs text-muted">{product || '—'}</span>
    </header>
  )
}
