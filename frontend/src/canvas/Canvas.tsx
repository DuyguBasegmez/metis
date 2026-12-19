import { Excalidraw } from '@excalidraw/excalidraw'
import '@excalidraw/excalidraw/index.css'
import type { ExcalidrawElement } from '@excalidraw/excalidraw/element/types'
import type { AppState } from '@excalidraw/excalidraw/types'
import { useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { EXCALIDRAW_LANG } from '../i18n'
import { useMetis } from '../store'
import { setExcalidrawApi } from './excalidrawApi'
import { scheduleSave } from './scene'
import { getElementsSummary, getSelectedIds, getViewportRect, getVisiblePages } from './viewport'

const VIEWPORT_INFO_THROTTLE_MS = 300

// Owner: A. PDF pages (locked images), user ink and AI drawings all live on this one canvas.
// Coordinate rules: SCOPE-v2.md section 4.1.
export function Canvas() {
  const { i18n } = useTranslation()
  const lastInfoAt = useRef(0)

  function handleChange(elements: readonly ExcalidrawElement[], appState: AppState) {
    scheduleSave()

    const now = performance.now()
    if (now - lastInfoAt.current < VIEWPORT_INFO_THROTTLE_MS) return
    lastInfoAt.current = now
    const doc = useMetis.getState().document
    if (!doc) return
    const viewport = getViewportRect(appState)
    useMetis.getState().setViewportInfo({
      viewport,
      visible_pages: getVisiblePages(doc, viewport),
      selected_count: getSelectedIds(appState).length,
      nearby_count: getElementsSummary(elements, viewport).length,
    })
  }

  return (
    <div style={{ position: 'absolute', inset: 0 }}>
      <Excalidraw
        excalidrawAPI={setExcalidrawApi}
        onChange={handleChange}
        langCode={EXCALIDRAW_LANG[i18n.language] ?? 'en'}
        initialData={{ appState: { viewBackgroundColor: '#f4f3ef' } }}
      />
    </div>
  )
}
