/** Connects the store to the backend: event stream + initial REST state. */
import { loadSessions } from './actions/agents'
import { loadBrief, openBrief } from './actions/brief'
import { loadCheckpoints } from './actions/checkpoints'
import { getJSON } from './api/client'
import { connectEvents } from './api/events'
import type { Event, Health } from './contract'
import { DEFAULT_PROMPT, MOCK_PROMPT, useStore } from './store/store'

/** Follow-up fetches some events call for (lists the events do not carry). */
function afterEvent(e: Event) {
  if (e.type === 'checkpoint.created') void loadCheckpoints()
  if (e.type === 'run.finished') void loadSessions()
}

export function bootstrap(): () => void {
  const { apply, set } = useStore.getState()
  const stream = connectEvents((e) => {
    apply(e)
    afterEvent(e)
  }, (connected) => set({ connected }))
  void loadCheckpoints()
  void loadSessions()
  void Promise.all([loadBrief(), getJSON<Health>('/api/health')]).then(([brief, health]) => {
    set({ health })
    if (!health.agents_available) {
      set({ status: 'no LLM configured: set OPENAI_API_KEY in .env, or LLM_PROVIDER=mock for the scripted demo' })
      return
    }
    if (health.llm_provider === 'mock') {
      if (useStore.getState().prompt === DEFAULT_PROMPT) set({ prompt: MOCK_PROMPT })
      return // the scripted demo captures the goal from the first request: no onboarding window
    }
    if (brief && !brief.exists) openBrief()
  })
  return () => stream.close()
}
