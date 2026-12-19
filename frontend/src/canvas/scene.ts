import { CaptureUpdateAction } from '@excalidraw/excalidraw'
import type { ExcalidrawElement } from '@excalidraw/excalidraw/element/types'
import type { Document } from '../contracts'
import { getScene, putScene } from '../api/client'
import { useMetis } from '../store'
import { getExcalidrawApi, whenExcalidrawReady } from './excalidrawApi'
import { isPageElement } from './elementTags'
import { buildPageElements } from './pages'

const SAVE_DEBOUNCE_MS = 2000

let docId: string | null = null
let lastSavedVersion = -1
let saveTimer: ReturnType<typeof setTimeout> | null = null

/** Sum of element versions: changes whenever any element changes, ignores pan/zoom. */
function sceneVersion(elements: readonly ExcalidrawElement[]): number {
  let v = elements.length
  for (const el of elements) v += el.version
  return v
}

/** Puts the document's pages and its saved scene on the canvas. */
export async function openDocument(doc: Document): Promise<void> {
  await whenExcalidrawReady()
  const [pages, saved] = await Promise.all([buildPageElements(doc), getScene(doc.id)])
  const api = getExcalidrawApi()!
  const pageElements = pages.elements
  api.addFiles(pages.files)
  const userAndAi = (saved.elements as ExcalidrawElement[]).filter((el) => !isPageElement(el))
  const elements = [...pageElements, ...userAndAi]

  docId = doc.id
  api.updateScene({ elements, captureUpdate: CaptureUpdateAction.NEVER })
  api.history.clear()
  lastSavedVersion = sceneVersion(api.getSceneElements())

  if (pageElements[0]) {
    api.scrollToContent(pageElements[0], { fitToViewport: true, viewportZoomFactor: 0.9 })
  }
}

/** Called on every canvas change; saves ~2 s after the last real change. */
export function scheduleSave(): void {
  if (!docId) return
  if (saveTimer) clearTimeout(saveTimer)
  saveTimer = setTimeout(() => void flushSave(), SAVE_DEBOUNCE_MS)
}

/** Saves now if anything changed. Must be awaited before `chat` and `handwriting_block_done`. */
export async function flushSave(): Promise<void> {
  if (saveTimer) {
    clearTimeout(saveTimer)
    saveTimer = null
  }
  const api = getExcalidrawApi()
  if (!api || !docId) return
  const all = api.getSceneElementsIncludingDeleted()
  const version = sceneVersion(all)
  if (version === lastSavedVersion) return

  const elements = api.getSceneElements().filter((el) => !isPageElement(el))
  await putScene(docId, { elements: elements as unknown as Record<string, unknown>[] })
  lastSavedVersion = version
  useMetis.getState().setLastSavedAt(new Date())
}
