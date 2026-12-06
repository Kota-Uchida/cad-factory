import { useStore } from '../store/store'

/** Full-screen title over the viewer, for the recorded demo (window.cadDemo.title). */
export function TitleCard() {
  const card = useStore((s) => s.titleCard)
  if (!card) return null
  return (
    <div className="pointer-events-none absolute inset-0 z-20 flex flex-col items-center justify-center bg-[radial-gradient(ellipse_at_center,rgba(17,19,24,.55),rgba(17,19,24,.88))]">
      <h2 className="m-0 text-[64px] font-bold tracking-wide">{card.text}</h2>
      {card.sub && <p className="mt-2 text-lg text-slate-300">{card.sub}</p>}
    </div>
  )
}
