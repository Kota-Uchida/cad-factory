/** Types of `window.cadDemo` (viewer/DemoBridge.tsx), shared with the end-to-end tests. */

type V3 = [number, number, number]

export interface CadDemo {
  setView(pos: V3, target: V3, ms?: number): Promise<void>
  /** client coordinates of a visible point on the part, near its centre (+dz mm up) */
  partScreen(part: string, dz?: number): { x: number; y: number } | null
  hasPart(part: string): boolean
  title(text?: string, sub?: string): void
  hideTitle(): void
  state(): {
    run: string | null
    running: boolean
    agents: { id: string; part: string; status: string; step: string; thought: string }[]
    reviews: number
  }
}

declare global {
  interface Window {
    cadDemo?: CadDemo
  }
}
