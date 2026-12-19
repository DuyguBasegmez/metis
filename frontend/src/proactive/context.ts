import type { EventContext } from '../contracts'
import { getExcalidrawApi } from '../canvas/excalidrawApi'
import { captureViewportPng, getElementsSummary, getSelectedIds, getViewportRect, getVisiblePages } from '../canvas/viewport'
import { useMetis } from '../store'

/** What every event carries (SCOPE-v2.md 4.4). The screenshot only for chat and handwriting_block_done. */
export async function buildContext(withPng: boolean): Promise<EventContext | null> {
  const api = getExcalidrawApi()
  const doc = useMetis.getState().document
  if (!api || !doc) return null
  const appState = api.getAppState()
  const viewport = getViewportRect(appState)
  return {
    doc_id: doc.id,
    visible_pages: getVisiblePages(doc, viewport),
    viewport,
    selected_element_ids: getSelectedIds(appState),
    elements_summary: getElementsSummary(api.getSceneElements(), viewport),
    ...(withPng ? { viewport_png: await captureViewportPng() } : {}),
  }
}
