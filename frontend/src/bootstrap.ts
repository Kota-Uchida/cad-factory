/** Connects the store to the backend: event stream + initial REST state. */
import { loadSessions } from './actions/agents'
import { loadBrief, openBrief } from './actions/brief'
import { loadCheckpoints } from './actions/checkpoints'
import { loadHistory } from './actions/history'
import { onKey, setPickMode } from './actions/pick'
import { loadPlan } from './actions/plan'
import { closeSketch, editSketch, onIntentParsed } from './actions/sketch'
import { deliverWaiting, dropWaiting, startWaiting } from './actions/waiting'
import { getJSON } from './api/client'
import { connectEvents } from './api/events'
import type { Event, Health } from './contract'
import { DEFAULT_PROMPT, MOCK_PROMPT, useStore } from './store/store'

/** Follow-up fetches some events call for (lists the events do not carry). */
function afterEvent(e: Event) {
  switch (e.type) {
    case 'checkpoint.created':
      void loadCheckpoints()
      break
    case 'run.started':
      // the references (and a sent sketch) went with the request
      useStore.getState().set({ refs: {} })
      setPickMode(false)
      if (useStore.getState().sketch?.sent) closeSketch()
      break
    case 'intent.parsed':
      onIntentParsed(e)
      break
    case 'plan.updated':
      useStore.getState().set({ plan: e.state })
      break
    case 'brief.updated':
      void loadPlan() // a newer brief makes the plan stale
      break
    case 'agent.update':
      void deliverWaiting()
      break
    case 'run.finished':
      if (useStore.getState().sketch?.sent) editSketch() // stopped before modelling: fix and resend
      void loadSessions()
      void loadHistory()
      if (Date.parse(e.ts) < useStore.getState().openedAt - 1000) break // replayed, not live
      if (/cancelled by the user/i.test(e.summary)) dropWaiting()
      else void startWaiting()
      break
  }
}

export function bootstrap(): () => void {
  const { apply, set } = useStore.getState()
  const stream = connectEvents((e) => {
    apply(e)
    afterEvent(e)
  }, (connected) => set({ connected }))
  addEventListener('keydown', onKey)
  void loadCheckpoints()
  void loadSessions()
  void loadHistory()
  void loadPlan()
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
  return () => {
    stream.close()
    removeEventListener('keydown', onKey)
  }
}
