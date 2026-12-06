/** The backend's event stream (/ws/events) with automatic reconnect.
 *
 * On (re)connect the server first replays the current state (assembly, active run), so a
 * client never needs to fetch it separately. Events are handed over one at a time, in order.
 */
import type { Event } from '../contract'

export interface EventStream {
  close(): void
}

export function connectEvents(
  onEvent: (e: Event) => void,
  onStatus: (connected: boolean) => void,
  url = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/events`,
): EventStream {
  let ws: WebSocket | null = null
  let closed = false
  let delay = 500
  let timer: ReturnType<typeof setTimeout> | undefined

  const open = () => {
    ws = new WebSocket(url)
    ws.onopen = () => {
      delay = 500
      onStatus(true)
    }
    ws.onmessage = (m) => {
      try {
        onEvent(JSON.parse(m.data as string) as Event)
      } catch (err) {
        console.error('bad event', err)
      }
    }
    ws.onclose = () => {
      onStatus(false)
      if (!closed) {
        timer = setTimeout(open, delay)
        delay = Math.min(delay * 2, 8000)
      }
    }
  }
  open()
  return {
    close() {
      closed = true
      clearTimeout(timer)
      ws?.close()
    },
  }
}
