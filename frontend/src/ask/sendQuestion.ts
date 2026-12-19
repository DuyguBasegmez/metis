import type { ChatRequest } from '../contracts'
import { postChat } from '../api/client'
import { getExcalidrawApi } from '../canvas/excalidrawApi'
import { flushSave } from '../canvas/scene'
import { captureViewportPng, getElementsSummary, getSelectedIds, getViewportRect, getVisiblePages } from '../canvas/viewport'
import { useMetis } from '../store'
import { useThreads } from './threads'
import i18n from '../i18n'

/** Sends a question from an ask box: save the canvas, gather context, POST /api/chat. */
export async function sendQuestion(threadId: string, text: string): Promise<void> {
  const threads = useThreads.getState()
  const thread = threads.threads[threadId]
  const api = getExcalidrawApi()
  const doc = useMetis.getState().document
  if (!thread || !api || !doc) return

  threads.addQuestion(threadId, text)
  try {
    await flushSave()
    const appState = api.getAppState()
    const viewport = getViewportRect(appState)
    const selected = getSelectedIds(appState)
    const req: ChatRequest = {
      doc_id: doc.id,
      message: text,
      ask_at: thread.anchor,
      visible_pages: getVisiblePages(doc, viewport),
      viewport,
      // what was selected when the box opened, plus anything selected since
      selected_element_ids: [...new Set([...thread.selection_ids, ...selected])],
      elements_summary: getElementsSummary(api.getSceneElements(), viewport),
      viewport_png: await captureViewportPng(),
    }
    useMetis.getState().setLastRequest(req)
    const { turn_id } = await postChat(req)
    useThreads.getState().bindTurn(threadId, turn_id)
  } catch (e) {
    useThreads.getState().failPending(threadId, i18n.t('ask.send_failed', { message: (e as Error).message }))
  }
}
