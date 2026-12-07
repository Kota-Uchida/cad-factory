/** The 3D viewport. Camera, lights and grid match the original live page. Layers: merged
 * assembly, agents' working copies, diff/clash overlays; later picks, sketches, findings. */
import { OrbitControls } from '@react-three/drei'
import { Canvas } from '@react-three/fiber'
import { ACESFilmicToneMapping } from 'three'
import { useStore } from '../store/store'
import { Assembly } from './Assembly'
import { DemoBridge } from './DemoBridge'
import { ChecksScene } from './ChecksOverlay'
import { DesignFrame } from './DesignFrame'
import { StudioEnvironment } from './Environment'
import { GlbOverlays, IntentRegions, ReviewPins, WorldOverlays } from './Overlays'
import { Pickable } from './Pickable'
import { ChatAnchors, PickHighlights } from './PickLayer'
import { SketchBridge } from './SketchBridge'
import { WorkLayer } from './WorkLayer'

export function Viewer() {
  const setStore = useStore((s) => s.set)
  const picking = useStore((s) => s.pickMode)
  return (
    <Canvas
      data-testid="viewer"
      style={{ cursor: picking ? 'crosshair' : undefined }}
      camera={{ fov: 38, near: 1, far: 20000, position: [330, -430, 330], up: [0, 0, 1] }}
      gl={{ antialias: true, toneMapping: ACESFilmicToneMapping }}
      onPointerLeave={() => setStore({ hover: null })}
    >
      <color attach="background" args={['#111318']} />
      <StudioEnvironment />
      <directionalLight position={[200, -300, 500]} intensity={1.2} />
      <gridHelper args={[800, 40, 0x363c47, 0x22262e]} rotation={[Math.PI / 2, 0, 0]} />
      <OrbitControls makeDefault target={[0, 0, 50]} />
      <DesignFrame>
        <Pickable>
          <Assembly />
          <WorkLayer />
        </Pickable>
        <GlbOverlays />
        <PickHighlights />
      </DesignFrame>
      <WorldOverlays />
      <IntentRegions />
      <ReviewPins />
      <ChecksScene />
      <ChatAnchors />
      <DemoBridge />
      <SketchBridge />
    </Canvas>
  )
}
