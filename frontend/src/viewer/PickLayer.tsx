/** Picked features in orange, and the chat anchored at spots on the model (pins, numbers, box). */
import { Html } from '@react-three/drei'
import { closeChat, removeChatItem, sendChat } from '../actions/pick'
import { useStore } from '../store/store'
import { Model } from './Model'

const PICK = { kind: 'overlay', color: 0xf97316, opacity: 0.9, order: 12 } as const

/** Inside the design frame: highlight GLBs from /api/pick. */
export function PickHighlights() {
  const hover = useStore((s) => (s.chat ? null : s.pickHover))
  const chat = useStore((s) => s.chat)
  return (
    <>
      {hover?.highlight_url && <Model url={hover.highlight_url} style={PICK} />}
      {chat?.items.map((it) => it.ref.highlight_url && (
        <Model key={it.ref.ref_id} url={it.ref.highlight_url} style={PICK} />
      ))}
    </>
  )
}

function ChatBox() {
  // drei's <Html> renders in its own React root: it can render once more after the chat closed
  const chat = useStore((s) => s.chat)
  const text = useStore((s) => s.chatText)
  const set = useStore((s) => s.set)
  if (!chat) return null
  const n = chat.items.length
  return (
    <div
      data-testid="chat"
      className="ml-4 -mt-5 w-80 rounded-[10px] border border-pick bg-[#14161c]/97 shadow-[0_8px_24px_rgba(0,0,0,.45)]"
      onPointerDown={(e) => e.stopPropagation()}
    >
      <div className="border-b border-zinc-700 px-2.5 py-1.75 text-xs">
        {chat.items.map((it, i) => (
          <div key={it.ref.ref_id} className="my-0.75 flex gap-1.5">
            <span className="pinnum-static">{i + 1}</span>
            <div className="min-w-0 flex-1"><b className="font-mono text-orange-300">{it.ref.title}</b><div>{it.ref.label}</div></div>
            <button className="x" onClick={() => removeChatItem(i)}>×</button>
          </div>
        ))}
      </div>
      <textarea
        autoFocus
        data-testid="chat-text"
        className="h-14.5 border-0 bg-transparent outline-none"
        value={text}
        placeholder={n > 1 ? `What should change at these ${n} places? (Enter = run)` : 'What should change here? (Enter = run, Esc = close)'}
        onChange={(e) => set({ chatText: e.target.value })}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault()
            void sendChat()
          }
          if (e.key === 'Escape') {
            e.preventDefault()
            closeChat()
          }
          e.stopPropagation()
        }}
      />
      <div className="flex items-center justify-between px-2.5 pb-2 text-[11px] text-stone-400">
        <span>Ctrl+click more spots to add them</span>
        <button className="btn-sm" data-testid="chat-send" onClick={() => void sendChat()}>Run ↵</button>
      </div>
    </div>
  )
}

/** World frame (mm): pins at the clicked points, their numbers, and the box at the first one. */
export function ChatAnchors() {
  const chat = useStore((s) => s.chat)
  if (!chat) return null
  return (
    <>
      {chat.items.map((it, i) => (
        <group key={it.ref.ref_id} position={it.point}>
          <mesh renderOrder={13} raycast={() => {}}>
            <sphereGeometry args={[2.2, 16, 10]} />
            <meshBasicMaterial color={0xea580c} depthTest={false} />
          </mesh>
          <Html zIndexRange={[14, 14]} style={{ pointerEvents: 'none' }}>
            <span className="pinnum">{i + 1}</span>
          </Html>
        </group>
      ))}
      <Html position={chat.items[0].point} zIndexRange={[15, 15]}>
        <ChatBox />
      </Html>
    </>
  )
}
