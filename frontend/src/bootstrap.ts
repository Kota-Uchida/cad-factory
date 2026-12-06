/** Connects the store to the backend: event stream + initial REST state. */
import { getJSON } from './api/client'
import { connectEvents } from './api/events'
import type { BriefState, Health } from './contract'
import { DEFAULT_PROMPT, MOCK_PROMPT, useStore } from './store/store'

export function bootstrap(): () => void {
  const { apply, set } = useStore.getState()
  const stream = connectEvents(apply, (connected) => set({ connected }))
  void getJSON<Health>('/api/health').then((health) => {
    set({ health })
    if (health.llm_provider === 'mock' && useStore.getState().prompt === DEFAULT_PROMPT) set({ prompt: MOCK_PROMPT })
    if (!health.agents_available)
      set({ status: 'no LLM configured: set OPENAI_API_KEY in .env, or LLM_PROVIDER=mock for the scripted demo' })
  })
  void getJSON<BriefState>('/api/brief').then((b) => b.brief && set({ product: b.brief.product }))
  return () => stream.close()
}
