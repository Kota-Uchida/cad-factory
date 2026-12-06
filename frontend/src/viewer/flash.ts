import { useEffect, useState } from 'react'

/** True for `ms` after `key` changes (null: never). For overlays that fade on their own. */
export function useFlash(key: number | null, ms: number): boolean {
  const [expired, setExpired] = useState<number | null>(null)
  useEffect(() => {
    if (key === null) return
    const t = setTimeout(() => setExpired(key), ms)
    return () => clearTimeout(t)
  }, [key, ms])
  return key !== null && expired !== key
}
