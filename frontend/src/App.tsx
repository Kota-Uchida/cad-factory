import { useEffect, useState } from 'react'
import { bootstrap } from './bootstrap'
import { BottomPanel } from './panels/BottomPanel'
import { BriefWindow } from './overlays/BriefWindow'
import { CodePanel } from './overlays/CodePanel'
import { Legend, Toast } from './overlays/Flashes'
import { GatePanel } from './overlays/GatePanel'
import { PlanWindow } from './overlays/PlanWindow'
import { SketchOverlay } from './overlays/SketchOverlay'
import { TimeTravelBanner } from './overlays/TimeTravelBanner'
import { TitleCard } from './overlays/TitleCard'
import { Header } from './panels/Header'
import { Sidebar } from './panels/Sidebar'
import { Tooltip } from './viewer/Tooltip'
import { ReviewLightbox } from './overlays/ReviewLightbox'
import { ChecksBadges } from './viewer/ChecksOverlay'
import { Viewer } from './viewer/Viewer'

/** Drag the bar above the bottom panel to resize it. */
function useBottomHeight(initial = 300) {
  const [h, setH] = useState(initial)
  const onPointerDown = (e: React.PointerEvent) => {
    const y0 = e.clientY
    const h0 = h
    const move = (ev: PointerEvent) => setH(Math.max(120, Math.min(innerHeight - 200, h0 - (ev.clientY - y0))))
    const up = () => {
      removeEventListener('pointermove', move)
      removeEventListener('pointerup', up)
    }
    addEventListener('pointermove', move)
    addEventListener('pointerup', up)
  }
  return [h, onPointerDown] as const
}

export function App() {
  useEffect(() => bootstrap(), [])
  const [bottomH, onResize] = useBottomHeight()
  return (
    <div className="flex h-full flex-col">
      <Header />
      <ReviewLightbox />
      <div className="grid min-h-0 flex-1 grid-cols-[360px_1fr]" style={{ gridTemplateRows: `1fr 6px ${bottomH}px` }}>
        <Sidebar />
        <main className="relative min-h-0 overflow-hidden">
          <Viewer />
          <ChecksBadges />
          <GatePanel />
          <CodePanel />
          <Legend />
          <Toast />
          <TimeTravelBanner />
          <SketchOverlay />
          <TitleCard />
        </main>
        <div className="col-start-2 cursor-row-resize bg-line hover:bg-[#3b4250]" title="drag to resize" onPointerDown={onResize} />
        <BottomPanel />
      </div>
      <Tooltip />
      <BriefWindow />
      <PlanWindow />
    </div>
  )
}
