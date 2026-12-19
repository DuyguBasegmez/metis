import { getExcalidrawApi } from '../canvas/excalidrawApi'
import { getViewportRect } from '../canvas/viewport'
import { onQuiz } from '../ask/threads'
import { onSideCommand } from '../commands/player'

/** Quiz commands become a card in an ask box (the asking box, or a new one for proactive quizzes). */
export function startQuiz(): () => void {
  return onSideCommand((command, turn_id) => {
    if (command.cmd !== 'quiz') return
    onQuiz(turn_id, command.quiz, () => {
      const api = getExcalidrawApi()
      if (!api) return { x: 0, y: 0 }
      const v = getViewportRect(api.getAppState())
      return { x: v.x + v.width * 0.55, y: v.y + v.height * 0.15 }
    })
  })
}
