import { useEffect } from 'react'
import { bootstrap } from './bootstrap'
import { BottomPanel } from './panels/BottomPanel'
import { BriefWindow } from './overlays/BriefWindow'
import { CodePanel } from './overlays/CodePanel'
import { Legend, Toast } from './overlays/Flashes'
import { GatePanel } from './overlays/GatePanel'
import { Header } from './panels/Header'
import { Sidebar } from './panels/Sidebar'
import { Tooltip } from './viewer/Tooltip'
import { Viewer } from './viewer/Viewer'

export function App() {
  useEffect(() => bootstrap(), [])
  return (
    <div className="flex h-full flex-col">
      <Header />
      <div className="grid min-h-0 flex-1 grid-cols-[360px_1fr] grid-rows-[1fr_6px_300px]">
        <Sidebar />
        <main className="relative min-h-0 overflow-hidden">
          <Viewer />
          <GatePanel />
          <CodePanel />
          <Legend />
          <Toast />
        </main>
        <div className="col-start-2 bg-line" />
        <BottomPanel />
      </div>
      <Tooltip />
      <BriefWindow />
    </div>
  )
}
