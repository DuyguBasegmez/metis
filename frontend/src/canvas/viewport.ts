import {
  convertToExcalidrawElements,
  elementsOverlappingBBox,
  exportToCanvas,
  getCommonBounds,
  getVisibleSceneBounds,
} from '@excalidraw/excalidraw'
import type { ExcalidrawElement, NonDeleted } from '@excalidraw/excalidraw/element/types'
import type { AppState } from '@excalidraw/excalidraw/types'
import type { Document, ElementSummary, Rect } from '../contracts'
import { getExcalidrawApi } from './excalidrawApi'
import { authorOf, isPageElement } from './elementTags'

const SCREENSHOT_MAX_SIDE = 1568 // SCOPE-v2.md 4.4
const SCREENSHOT_MAX_SCALE = 2
const NEARBY_MARGIN = 200 // canvas units around the viewport that still count as "near"

type Bounds = [number, number, number, number]

const rectFromBounds = ([x1, y1, x2, y2]: Bounds): Rect => ({ x: x1, y: y1, width: x2 - x1, height: y2 - y1 })
const round = (n: number) => Math.round(n * 10) / 10
const roundRect = (r: Rect): Rect => ({ x: round(r.x), y: round(r.y), width: round(r.width), height: round(r.height) })

function intersects(a: Rect, b: Rect): boolean {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height
}

/** What's on screen, in canvas units. */
export function getViewportRect(appState: AppState): Rect {
  return roundRect(rectFromBounds(getVisibleSceneBounds(appState) as Bounds))
}

/** 1-based numbers of the pages that overlap the viewport. */
export function getVisiblePages(doc: Document, viewport: Rect): number[] {
  return doc.pages
    .filter((p) => intersects(viewport, { x: p.canvas_x, y: p.canvas_y, width: p.width, height: p.height }))
    .map((p) => p.n)
}

export function getSelectedIds(appState: AppState): string[] {
  return Object.entries(appState.selectedElementIds)
    .filter(([, on]) => on)
    .map(([id]) => id)
}

/**
 * Simplified elements for the agent (pages left out, freedraw as bbox only): user elements in
 * or near the viewport, plus EVERY AI element, so the backend can erase its own drawings and
 * place new margin notes without overlapping old ones that are off-screen.
 */
export function getElementsSummary(elements: readonly ExcalidrawElement[], viewport: Rect): ElementSummary[] {
  const area: Rect = {
    x: viewport.x - NEARBY_MARGIN,
    y: viewport.y - NEARBY_MARGIN,
    width: viewport.width + 2 * NEARBY_MARGIN,
    height: viewport.height + 2 * NEARBY_MARGIN,
  }
  const out: ElementSummary[] = []
  for (const el of elements) {
    if (el.isDeleted || isPageElement(el)) continue
    const bbox = roundRect(rectFromBounds(getCommonBounds([el]) as Bounds))
    if (authorOf(el) === 'user' && !intersects(area, bbox)) continue
    const summary: ElementSummary = { id: el.id, type: el.type, author: authorOf(el), bbox }
    if (el.type === 'text' && el.text) summary.text = el.text
    out.push(summary)
  }
  return out
}

/**
 * PNG of exactly what's on screen, as base64 without the data: prefix.
 *
 * Excalidraw's export crops to the elements, not the view. So we export the elements that
 * overlap the viewport plus an invisible rectangle covering it, then crop the result to the
 * viewport. Long side <= 1568 px.
 */
export async function captureViewportPng(): Promise<string> {
  const api = getExcalidrawApi()
  if (!api) throw new Error('canvas not ready')
  const appState = api.getAppState()
  const viewport = getViewportRect(appState)

  const [frame] = convertToExcalidrawElements([
    {
      type: 'rectangle',
      x: viewport.x,
      y: viewport.y,
      width: viewport.width,
      height: viewport.height,
      strokeColor: 'transparent',
      backgroundColor: 'transparent',
    },
  ])
  const visible = elementsOverlappingBBox({
    elements: api.getSceneElements(),
    bounds: [viewport.x, viewport.y, viewport.x + viewport.width, viewport.y + viewport.height],
    type: 'overlap',
  }) as NonDeleted<ExcalidrawElement>[]
  const elements = [...visible, frame as NonDeleted<ExcalidrawElement>]
  const [minX, minY] = getCommonBounds(elements) as Bounds

  const scale = Math.min(SCREENSHOT_MAX_SCALE, SCREENSHOT_MAX_SIDE / Math.max(viewport.width, viewport.height))
  const full = await exportToCanvas({
    elements,
    files: api.getFiles(),
    appState: { ...appState, exportBackground: true, viewBackgroundColor: '#ffffff', exportWithDarkMode: false },
    exportPadding: 0,
    getDimensions: (w: number, h: number) => ({ width: w * scale, height: h * scale, scale }),
  })

  const out = document.createElement('canvas')
  out.width = Math.round(viewport.width * scale)
  out.height = Math.round(viewport.height * scale)
  out
    .getContext('2d')!
    .drawImage(full, (viewport.x - minX) * scale, (viewport.y - minY) * scale, out.width, out.height, 0, 0, out.width, out.height)
  return out.toDataURL('image/png').replace(/^data:image\/png;base64,/, '')
}
