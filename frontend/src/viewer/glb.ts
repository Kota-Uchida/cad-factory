/** GLB loading with a per-URL cache. `useGlb` keeps showing the previous model until the next
 * one has loaded, so a part never blinks out while its new version streams in. */
import { useEffect, useState } from 'react'
import type { Object3D } from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'

const loader = new GLTFLoader()
const cache = new Map<string, Promise<Object3D>>()

export function loadGlb(url: string): Promise<Object3D> {
  let p = cache.get(url)
  if (!p) {
    p = loader.loadAsync(url).then((g) => g.scene)
    p.catch(() => cache.delete(url)) // let a later render retry
    cache.set(url, p)
  }
  return p
}

export function useGlb(url: string | null): Object3D | null {
  const [loaded, setLoaded] = useState<{ url: string; scene: Object3D } | null>(null)
  useEffect(() => {
    if (!url) return
    let live = true
    loadGlb(url).then(
      (scene) => live && setLoaded({ url, scene }),
      (err: unknown) => console.error(`could not load ${url}`, err),
    )
    return () => {
      live = false
    }
  }, [url])
  return url ? (loaded?.scene ?? null) : null
}
