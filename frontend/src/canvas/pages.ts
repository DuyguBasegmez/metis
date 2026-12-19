import { convertToExcalidrawElements } from '@excalidraw/excalidraw'
import type { ExcalidrawElement, FileId } from '@excalidraw/excalidraw/element/types'
import type { BinaryFileData, DataURL } from '@excalidraw/excalidraw/types'
import type { Document } from '../contracts'
import { pageElementId } from './elementTags'

async function toDataURL(url: string): Promise<DataURL> {
  const res = await fetch(url, { credentials: 'same-origin' })
  if (!res.ok) throw new Error(`page image ${url}: ${res.status}`)
  const blob = await res.blob()
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result as DataURL)
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(blob)
  })
}

/**
 * Loads the page images and builds locked image elements placed
 * exactly where the API says (SCOPE-v2.md 4.1). Page elements are rebuilt on every load
 * and never saved with the scene.
 */
export async function buildPageElements(
  doc: Document,
): Promise<{ files: BinaryFileData[]; elements: ExcalidrawElement[] }> {
  const files: BinaryFileData[] = await Promise.all(
    doc.pages.map(async (p) => ({
      id: pageElementId(doc.id, p.n) as FileId,
      dataURL: await toDataURL(p.image_url),
      mimeType: 'image/png' as const,
      created: Date.now(),
    })),
  )
  const elements = convertToExcalidrawElements(
    doc.pages.map((p) => ({
      type: 'image' as const,
      id: pageElementId(doc.id, p.n),
      fileId: pageElementId(doc.id, p.n) as FileId,
      x: p.canvas_x,
      y: p.canvas_y,
      width: p.width,
      height: p.height,
      locked: true,
      customData: { kind: 'pdf_page', page: p.n },
    })),
    { regenerateIds: false },
  )
  return { files, elements }
}
