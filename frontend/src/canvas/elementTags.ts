import type { ExcalidrawElement } from '@excalidraw/excalidraw/element/types'

// customData tags from SCOPE-v2.md 4.2.
export const pageElementId = (docId: string, n: number) => `page-${docId}-${n}`

export function isPageElement(el: ExcalidrawElement): boolean {
  return el.customData?.kind === 'pdf_page'
}

export function authorOf(el: ExcalidrawElement): 'ai' | 'user' {
  return el.customData?.author === 'ai' ? 'ai' : 'user'
}
