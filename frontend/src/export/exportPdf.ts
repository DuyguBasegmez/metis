import { exportToCanvas, getCommonBounds } from '@excalidraw/excalidraw'
import type { ExcalidrawElement, NonDeleted } from '@excalidraw/excalidraw/element/types'
import type { BinaryFiles } from '@excalidraw/excalidraw/types'
import { getExcalidrawApi } from '../canvas/excalidrawApi'
import { isPageElement } from '../canvas/elementTags'
import { overlayElements } from './overlays'

/**
 * "PDF indir": the document as it looks on the board, one PDF page per document page, with the
 * user's ink and Metis's marks drawn on it. Runs in the browser; no backend involved.
 *
 * Quiz cards and ask boxes are HTML over the board, not board elements: they are drawn as
 * pictures and exported like any drawing at their place (see overlays.ts), so the notes Metis
 * writes beside them keep their questions.
 *
 * Every drawing is attached to its nearest page, or to the page of what it sits next to. A page
 * grows to fit notes that stick out of it (Metis writes beside the page); a page without any stays
 * its original size. Drawings far from
 * every page go on one extra page at the end, so nothing on the board is lost.
 *
 * Canvas units are PDF points (SCOPE-v2.md 4.1) and page images are rendered at 2x, so exporting
 * at 2x keeps the page images at full resolution and the PDF keeps the original page size.
 */

/** Drawings at most this far (canvas units) from a page belong to it; anything farther is "elsewhere". */
const ATTACH_DISTANCE = 400
const SCALE = 2
/** Padding around a page that grew to fit its notes: strokes and text (whose measured width can be a little short) are not cut. */
const GROWN_PADDING = 40
/** Longest side, in pixels, of the extra page for drawings away from the pages. */
const EXTRA_MAX_SIDE = 4000
const JPEG_QUALITY = 0.88

type El = NonDeleted<ExcalidrawElement>
type Bounds = readonly [number, number, number, number]

export type ExportProgress = { done: number; total: number }

function distance(a: Bounds, b: Bounds): number {
  const dx = Math.max(b[0] - a[2], 0, a[0] - b[2])
  const dy = Math.max(b[1] - a[3], 0, a[1] - b[3])
  return Math.hypot(dx, dy)
}

/**
 * Pages in order, each with the drawings attached to it, plus the drawings away from every page.
 *
 * A drawing goes with the nearest page within ATTACH_DISTANCE, or else with the page of the nearest
 * drawing within ATTACH_DISTANCE that already has one, so a row of things beside a page stays
 * together: the ask box, the quiz card right of it and Metis's hints right of the card.
 */
function groupByPage(all: readonly El[]): { pages: { page: El; marks: El[] }[]; elsewhere: El[] } {
  const pages = all
    .filter(isPageElement)
    .sort((a, b) => (a.customData?.page ?? 0) - (b.customData?.page ?? 0))
    .map((page) => ({ page, bounds: getCommonBounds([page]) as Bounds, marks: [] as El[], markBounds: [] as Bounds[] }))
  type Page = (typeof pages)[number]
  const byId = new Map(all.map((el) => [el.id, el]))
  const order = new Map(all.map((el, i) => [el.id, i]))
  // text inside a shape goes wherever its shape goes
  const boundsOf = (el: El) =>
    getCommonBounds([('containerId' in el && el.containerId && byId.get(el.containerId)) || el]) as Bounds

  const nearest = (b: Bounds, candidates: (p: Page) => Bounds[]): Page | null => {
    let best: Page | null = null
    let bestDist = Infinity
    for (const p of pages) {
      for (const c of candidates(p)) {
        const d = distance(b, c)
        if (d < bestDist) {
          bestDist = d
          best = p
        }
      }
    }
    return bestDist <= ATTACH_DISTANCE ? best : null
  }
  const attach = (p: Page, el: El, b: Bounds) => {
    p.marks.push(el)
    p.markBounds.push(b)
  }

  let rest: { el: El; b: Bounds }[] = []
  for (const el of all) {
    if (isPageElement(el)) continue
    const b = boundsOf(el)
    const p = nearest(b, (q) => [q.bounds])
    if (p) attach(p, el, b)
    else rest.push({ el, b })
  }
  // then, round by round, what is next to something already attached
  for (let attached = true; attached && rest.length; ) {
    attached = false
    const left: typeof rest = []
    for (const r of rest) {
      const p = nearest(r.b, (q) => q.markBounds)
      if (p) {
        attach(p, r.el, r.b)
        attached = true
      } else left.push(r)
    }
    rest = left
  }

  const byOrder = (a: El, b: El) => order.get(a.id)! - order.get(b.id)! // keep the board's stacking order
  return {
    pages: pages.map(({ page, marks }) => ({ page, marks: marks.sort(byOrder) })),
    elsewhere: rest.map((r) => r.el),
  }
}

async function render(elements: El[], files: BinaryFiles, scale: number, padding: number): Promise<HTMLCanvasElement> {
  const api = getExcalidrawApi()!
  return exportToCanvas({
    elements,
    files,
    appState: { ...api.getAppState(), exportBackground: true, viewBackgroundColor: '#ffffff', exportWithDarkMode: false },
    exportPadding: padding,
    getDimensions: (w: number, h: number) => ({ width: w * scale, height: h * scale, scale }),
  })
}

function toJpeg(canvas: HTMLCanvasElement): Promise<ArrayBuffer> {
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (blob) => (blob ? blob.arrayBuffer().then(resolve, reject) : reject(new Error('canvas.toBlob failed'))),
      'image/jpeg',
      JPEG_QUALITY,
    ),
  )
}

/** Builds the PDF and starts the download. Throws if the board is not ready. */
export async function exportPdf(title: string, onProgress?: (p: ExportProgress) => void): Promise<void> {
  const api = getExcalidrawApi()
  if (!api) throw new Error('canvas not ready')
  const { PDFDocument } = await import('pdf-lib')

  // quiz cards and ask boxes go last, so they are drawn over the board like on screen
  const overlays = overlayElements()
  const files: BinaryFiles = { ...api.getFiles(), ...overlays.files }
  const { pages, elsewhere } = groupByPage([...api.getSceneElements(), ...overlays.elements] as readonly El[])
  if (pages.length === 0) throw new Error('no pages on the board')
  const total = pages.length + (elsewhere.length ? 1 : 0)

  const pdf = await PDFDocument.create()
  pdf.setTitle(title)
  pdf.setCreator('Metis')

  const addImagePage = async (canvas: HTMLCanvasElement, scale: number) => {
    const image = await pdf.embedJpg(await toJpeg(canvas))
    const width = canvas.width / scale
    const height = canvas.height / scale
    pdf.addPage([width, height]).drawImage(image, { x: 0, y: 0, width, height })
    canvas.width = canvas.height = 0 // free the pixels now; 50 pages add up
  }

  let done = 0
  onProgress?.({ done, total })
  for (const { page, marks } of pages) {
    const grown = marks.length > 0 && sticksOut(page, marks)
    await addImagePage(await render([page, ...marks], files, SCALE, grown ? GROWN_PADDING : 0), SCALE)
    onProgress?.({ done: ++done, total })
  }
  if (elsewhere.length) {
    const [x1, y1, x2, y2] = getCommonBounds(elsewhere) as Bounds
    const scale = Math.min(SCALE, EXTRA_MAX_SIDE / Math.max(x2 - x1 + 2 * GROWN_PADDING, y2 - y1 + 2 * GROWN_PADDING))
    await addImagePage(await render(elsewhere, files, scale, GROWN_PADDING), scale)
    onProgress?.({ done: ++done, total })
  }

  const bytes = await pdf.save()
  download(new Blob([bytes as BlobPart], { type: 'application/pdf' }), `${safeName(title)} - Metis.pdf`)
}

/** True if any mark sticks out of the page. */
function sticksOut(page: El, marks: El[]): boolean {
  const [px1, py1, px2, py2] = getCommonBounds([page]) as Bounds
  const [x1, y1, x2, y2] = getCommonBounds(marks) as Bounds
  return x1 < px1 || y1 < py1 || x2 > px2 || y2 > py2
}

function safeName(title: string): string {
  const name = [...title.replace(/\.pdf$/i, '')]
    .map((c) => (c.charCodeAt(0) < 32 || '\\/:*?"<>|'.includes(c) ? ' ' : c))
    .join('')
    .replace(/\s+/g, ' ')
    .trim()
  return name.slice(0, 120) || 'belge'
}

function download(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}
