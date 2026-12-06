/** One GLB drawn in a style (base part, agent's working copy, ghost or overlay). */
import { useEffect, useMemo } from 'react'
import { useGlb } from './glb'
import { disposeStyled, setDim, setEmissive, type Style, styled } from './materials'

const GLOW = 0x7c4a03

/** `glow`: tint the model for a moment (a proposal points at this part). */
/** `dim`: see-through (another version is shown in its place, time travel). */
export function Model({ url, style, visible = true, glow = false, dim = false }: {
  url: string | null
  style: Style
  visible?: boolean
  glow?: boolean
  dim?: boolean
}) {
  const src = useGlb(url)
  const key = JSON.stringify(style)
  // eslint-disable-next-line react-hooks/exhaustive-deps -- `key` is the style's value
  const scene = useMemo(() => (src ? styled(src, style) : null), [src, key])
  useEffect(() => () => {
    if (scene) disposeStyled(scene)
  }, [scene])
  useEffect(() => {
    if (!scene || !glow) return
    setEmissive(scene, GLOW)
    return () => setEmissive(scene, 0)
  }, [scene, glow])
  useEffect(() => {
    if (!scene || !dim) return
    setDim(scene, true)
    return () => setDim(scene, false)
  }, [scene, dim])
  return scene ? <primitive object={scene} visible={visible} /> : null
}
