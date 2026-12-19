import { CaptureUpdateAction } from '@excalidraw/excalidraw'
import { resetMemory } from '../api/client'
import { useThreads } from '../ask/threads'
import { getExcalidrawApi } from '../canvas/excalidrawApi'
import { authorOf } from '../canvas/elementTags'
import { flushSave } from '../canvas/scene'
import { useQuizzes } from '../quiz/quizzes'

/**
 * Dev tool: start the document over as if Metis had never seen it. The server forgets the
 * conversation, decisions, learner model, quizzes and checks; here the ask boxes, Geçmiş and quiz
 * cards go, and (optionally) Metis's drawings. The PDF and the student's own notes stay.
 */
export async function resetDocumentMemory(docId: string, eraseDrawings: boolean): Promise<void> {
  await resetMemory(docId)
  if (eraseDrawings) {
    const api = getExcalidrawApi()
    if (api) {
      const elements = api.getSceneElementsIncludingDeleted().map((el) =>
        authorOf(el) === 'ai' && !el.isDeleted ? { ...el, isDeleted: true, version: el.version + 1 } : el,
      )
      api.updateScene({ elements, captureUpdate: CaptureUpdateAction.NEVER })
      await flushSave()
    }
  }
  useThreads.setState({ threads: {}, order: [], loose: [], turnToThread: {}, awaitingTurn: [] })
  useQuizzes.setState({ cards: {}, order: [] })
  localStorage.removeItem(`metis:threads:${docId}`)
  localStorage.removeItem(`metis:quizzes:${docId}`)
  window.location.reload() // every store starts clean
}
