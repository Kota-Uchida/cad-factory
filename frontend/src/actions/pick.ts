/** Pick mode (feature references) and the chat anchored at spots on the model. */
import { postJSON } from '../api/client'
import type { FeatureRef, PickRequest } from '../contract'
import { type Ref, useStore, type Vec3 } from '../store/store'
import { insertText, submit } from './runs'
import { queue, tellOwner } from './waiting'

/** A raycast hit on a part, in design-frame mm. */
export interface Hit {
  part: string
  point: Vec3
}

/** The part under the pointer right now (for the C key). */
let lastHit: Hit | null = null
export const setLastHit = (h: Hit | null) => {
  lastHit = h
}

export async function fetchRef(h: Hit): Promise<Ref> {
  try {
    const body: PickRequest = { part: h.part, point: h.point, normal: null }
    return await postJSON<FeatureRef>('/api/pick', body)
  } catch {
    return { ref_id: h.part, part: h.part, title: h.part, label: 'the whole part', kind: 'part', highlight_url: null }
  }
}

export function setPickMode(on: boolean) {
  const { chat, set } = useStore.getState()
  set(on || chat ? { pickMode: on } : { pickMode: false, pickHover: null })
}

// hover in pick mode asks the server; one request at a time, the latest hover wins
let busy = false
let queued: Hit | null = null
let timer: ReturnType<typeof setTimeout> | undefined

export function hoverPick(h: Hit | null) {
  clearTimeout(timer)
  if (!h) {
    if (!useStore.getState().chat) useStore.getState().set({ pickHover: null })
    return
  }
  timer = setTimeout(() => void pickAt(h), 90)
}

async function pickAt(h: Hit) {
  if (busy) {
    queued = h
    return
  }
  busy = true
  try {
    const ref = await fetchRef(h)
    useStore.getState().set({ pickHover: ref })
  } finally {
    busy = false
    if (queued) {
      const q = queued
      queued = null
      void pickAt(q)
    }
  }
}

export async function addRefAt(h: Hit) {
  const ref = await fetchRef(h)
  useStore.getState().update((s) => ({ refs: { ...s.refs, [ref.ref_id]: ref } }))
  insertText(`[${ref.ref_id} ${ref.title}]`)
}

export function removeRef(id: string) {
  useStore.getState().update((s) => {
    const refs = { ...s.refs }
    delete refs[id]
    const esc = id.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
    return { refs, prompt: s.prompt.replace(new RegExp(`\\[${esc}[^\\]]*\\]\\s?`, 'g'), '') }
  })
}

// ------------------------------------------------------------------ anchored chat

export async function openChatAt(h: Hit) {
  const ref = await fetchRef(h)
  useStore.getState().update((s) => {
    const items = s.chat?.items ?? []
    if (items.some((it) => it.ref.ref_id === ref.ref_id)) return {}
    return { chat: { items: [...items, { ref, point: h.point }] }, pickHover: null, hover: null }
  })
}

export function removeChatItem(i: number) {
  useStore.getState().update((s) => {
    const items = (s.chat?.items ?? []).filter((_, j) => j !== i)
    return { chat: items.length ? { items } : null }
  })
}

export const closeChat = () => useStore.getState().set({ chat: null })

export async function sendChat() {
  const { chat, chatText, set } = useStore.getState()
  const text = chatText.trim()
  if (!chat || !text) return
  const refs = chat.items.map((it) => it.ref)
  const many = refs.length > 1
  const prompt = `${refs.map((r, i) => `${many ? `${i + 1}=` : ''}[${r.ref_id} ${r.title}]`).join(' ')} ${text}`
  set({ chat: null, chatText: '', prompt }) // the request box keeps a visible record of what was asked
  const item = { prompt, refs }
  // the server's planner decides who takes it; talk to the owner directly only if it cannot
  if (await submit(prompt, refs, true) === 'busy' && !await tellOwner(item)) queue(item)
}

/** Keys over the page: Esc leaves pick mode / closes the chat; C asks about the spot under the pointer. */
export function onKey(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    setPickMode(false)
    closeChat()
    useStore.getState().set({ timeTravel: null })
    return
  }
  const tag = (document.activeElement as HTMLElement | null)?.tagName ?? ''
  if (['TEXTAREA', 'INPUT', 'SELECT'].includes(tag) || e.ctrlKey || e.metaKey || e.altKey) return
  if ((e.key === 'c' || e.key === 'C') && lastHit) {
    e.preventDefault()
    void openChatAt(lastHit)
  }
}
