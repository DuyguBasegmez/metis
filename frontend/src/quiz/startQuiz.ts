import { getExcalidrawApi } from '../canvas/excalidrawApi'
import { getViewportRect } from '../canvas/viewport'
import { useCamera } from '../canvas/camera'
import type { Point } from '../contracts'
import { markQuizPlaced, threadOfTurn, turnAnchor } from '../ask/threads'
import { onSideCommand } from '../commands/player'
import { proactiveAnchor } from '../proactive/watchers'
import { useQuizzes } from './quizzes'

const ASK_BOX_PX = 340 // .ask-box width
const GAP_PX = 16

/** Where a new quiz card goes: beside the box that asked for it, else beside the work, else in view. */
function placeFor(turn_id: string): Point {
  const thread = threadOfTurn(turn_id)
  if (thread) {
    const zoom = useCamera.getState().zoom || 1
    return { x: thread.anchor.x + (ASK_BOX_PX + GAP_PX) / zoom, y: thread.anchor.y }
  }
  const at = turnAnchor(turn_id) ?? proactiveAnchor()
  if (at) return at
  const api = getExcalidrawApi()
  if (!api) return { x: 0, y: 0 }
  const v = getViewportRect(api.getAppState())
  return { x: v.x + v.width * 0.55, y: v.y + v.height * 0.15 }
}

/** Quiz commands become cards on the canvas. */
export function startQuiz(): () => void {
  return onSideCommand((command, turn_id) => {
    if (command.cmd !== 'quiz') return
    useQuizzes.getState().add(command.quiz, placeFor(turn_id))
    markQuizPlaced(turn_id)
  })
}
