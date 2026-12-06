/** One GLB drawn in a style (base part, agent's working copy, ghost or overlay). */
import { useEffect, useMemo } from 'react'
import { useGlb } from './glb'
import { disposeStyled, type Style, styled } from './materials'

export function Model({ url, style, visible = true }: { url: string | null; style: Style; visible?: boolean }) {
  const src = useGlb(url)
  const key = JSON.stringify(style)
  // eslint-disable-next-line react-hooks/exhaustive-deps -- `key` is the style's value
  const scene = useMemo(() => (src ? styled(src, style) : null), [src, key])
  useEffect(() => () => {
    if (scene) disposeStyled(scene)
  }, [scene])
  return scene ? <primitive object={scene} visible={visible} /> : null
}
