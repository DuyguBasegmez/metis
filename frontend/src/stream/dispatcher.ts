import type {
  DecisionEvent,
  DoneEvent,
  ErrorEvent,
  TextDeltaEvent,
  ToolStatusEvent,
  TurnStartEvent,
  UIEvent,
} from '../contracts'
import { markDrew, onTextDelta, onToolStatus, onTurnDone, onTurnError, onTurnStart } from '../ask/threads'
import { useMetis } from '../store'

// Single entry point for everything arriving on GET /api/stream (SCOPE-v2.md 4.5),
// whether it comes from the real EventSource or the mock backend.

type Handlers = {
  turn_start: TurnStartEvent
  text_delta: TextDeltaEvent
  tool_status: ToolStatusEvent
  ui: UIEvent
  decision: DecisionEvent
  done: DoneEvent
  error: ErrorEvent
  ping: Record<string, never>
}
export type StreamEventName = keyof Handlers
export const STREAM_EVENT_NAMES: StreamEventName[] = [
  'turn_start', 'text_delta', 'tool_status', 'ui', 'decision', 'done', 'error', 'ping',
]

type UIListener = (e: UIEvent) => void
const uiListeners = new Set<UIListener>()
/** The command player (phase 2) subscribes here. */
export function onUICommand(fn: UIListener): () => void {
  uiListeners.add(fn)
  return () => uiListeners.delete(fn)
}

export function dispatch<K extends StreamEventName>(name: K, data: Handlers[K]): void {
  switch (name) {
    case 'turn_start': {
      const e = data as TurnStartEvent
      onTurnStart(e.turn_id, e.cause)
      break
    }
    case 'text_delta': {
      const e = data as TextDeltaEvent
      onTextDelta(e.turn_id, e.text)
      break
    }
    case 'tool_status': {
      const e = data as ToolStatusEvent
      onToolStatus(e.turn_id, e.label, e.status)
      break
    }
    case 'ui': {
      const e = data as UIEvent
      if (['highlight', 'annotate', 'write_text', 'draw_diagram'].includes(e.command.cmd)) markDrew(e.turn_id)
      if (uiListeners.size === 0) console.info('[metis] ui command (no player yet)', e.command)
      uiListeners.forEach((fn) => fn(e))
      break
    }
    case 'decision':
      useMetis.getState().addDecision((data as DecisionEvent).entry)
      break
    case 'done':
      onTurnDone((data as DoneEvent).turn_id)
      useMetis.getState().bumpLearner() // checks, quizzes and diagnoses feed the learner model
      break
    case 'error': {
      const e = data as ErrorEvent
      onTurnError(e.turn_id, e.message)
      break
    }
    case 'ping':
      break
  }
}
