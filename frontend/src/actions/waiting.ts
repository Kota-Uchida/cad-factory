/** Requests made while a run is busy wait here (in this tab only) until the agent that owns the
 * part can take them as a message, or the next run starts. */
import { postJSON } from '../api/client'
import { isActive } from '../store/reducer'
import { useStore, type Waiting } from '../store/store'
import { selectAgent } from './agents'
import { errorText, logUi } from './log'
import { submit } from './runs'

const remove = (item: Waiting) => useStore.getState().update((s) => ({ waiting: s.waiting.filter((w) => w !== item) }))

export function queue(item: Waiting) {
  useStore.getState().update((s) => ({ waiting: [...s.waiting, item], status: '⏳ queued: will be sent as soon as possible' }))
  logUi(`⏳ queued: ${item.prompt}`)
}

/** Message the running agent that owns a referenced part. */
export async function tellOwner(item: Waiting): Promise<boolean> {
  const { run, agents, set } = useStore.getState()
  const owner = run?.run_id
    ? Object.values(agents).find((a) => isActive(a.status) && item.refs.some((r) => r.part === a.part)) : undefined
  if (!owner || !run?.run_id) return false
  try {
    await postJSON(`/api/runs/${run.run_id}/agents/${owner.agent_id}/message`, { text: item.prompt })
  } catch (err) {
    logUi(`message to ${owner.agent_id} not accepted: ${errorText(err)}`, 'warning')
    return false
  }
  set({ status: `💬 sent to ${owner.agent_id} while it works` })
  selectAgent(owner.agent_id)
  return true
}

let delivering = false
/** On every agent update: an owner may have started working. */
export async function deliverWaiting() {
  if (delivering) return
  delivering = true
  try {
    for (const item of [...useStore.getState().waiting]) {
      if (useStore.getState().waiting.includes(item) && await tellOwner(item)) remove(item)
    }
  } finally {
    delivering = false
  }
}

/** After a run: start the first waiting request. run.finished arrives just before the server
 * frees the run slot, hence the retries. */
export async function startWaiting() {
  for (let i = 0; i < 10; i++) {
    await new Promise((ok) => setTimeout(ok, 500))
    const item = useStore.getState().waiting[0]
    if (!item) return
    const result = await submit(item.prompt, item.refs, true)
    if (result === 'busy') continue
    remove(item)
    if (result === 'started') return
  }
}

export function dropWaiting() {
  const { waiting, set } = useStore.getState()
  for (const w of waiting) logUi(`⏳ dropped: ${w.prompt}`, 'warning')
  if (waiting.length) set({ waiting: [] })
}
