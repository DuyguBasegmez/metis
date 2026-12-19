import type { NormalizedZoomValue } from '@excalidraw/excalidraw/types'
import type { Point, Rect } from '../contracts'
import { useMetis } from '../store'
import { getExcalidrawApi } from './excalidrawApi'

const DURATION_MS = 350
const MIN_ZOOM = 0.2
const MAX_ZOOM = 2

const ease = (t: number) => (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2)

function animateTo(scrollX: number, scrollY: number, zoom: number) {
  const api = getExcalidrawApi()
  if (!api) return
  const start = api.getAppState()
  const from = { x: start.scrollX, y: start.scrollY, z: start.zoom.value as number }
  const t0 = performance.now()
  const step = (now: number) => {
    const t = Math.min(1, (now - t0) / DURATION_MS)
    const k = ease(t)
    api.updateScene({
      appState: {
        scrollX: from.x + (scrollX - from.x) * k,
        scrollY: from.y + (scrollY - from.y) * k,
        zoom: { value: (from.z + (zoom - from.z) * k) as NormalizedZoomValue },
      },
    })
    if (t < 1) requestAnimationFrame(step)
  }
  requestAnimationFrame(step)
}

export type View = { scrollX: number; scrollY: number; zoom: number }

/** The view (scroll and zoom) that fits `rect` with some padding. */
export function viewForRect(rect: Rect, padding = 0.1): View | null {
  const api = getExcalidrawApi()
  if (!api) return null
  const { width, height } = api.getAppState()
  const zoom = Math.max(
    MIN_ZOOM,
    Math.min(MAX_ZOOM, Math.min(width / rect.width, height / rect.height) * (1 - 2 * padding)),
  )
  return { scrollX: -rect.x + (width / zoom - rect.width) / 2, scrollY: -rect.y + (height / zoom - rect.height) / 2, zoom }
}

/** Moves and zooms the view so `rect` fits with some padding (used by `pan_to` and citations). */
export function panToRect(rect: Rect, padding = 0.1) {
  const v = viewForRect(rect, padding)
  if (v) animateTo(v.scrollX, v.scrollY, v.zoom)
}

/** The current view, to come back to it later. */
export function currentView(): View | null {
  const api = getExcalidrawApi()
  if (!api) return null
  const s = api.getAppState()
  return { scrollX: s.scrollX, scrollY: s.scrollY, zoom: s.zoom.value }
}

export function restoreView(v: View) {
  animateTo(v.scrollX, v.scrollY, v.zoom)
}

/** The scene area a view shows. */
export function sceneRectOf(v: View): Rect | null {
  const api = getExcalidrawApi()
  if (!api) return null
  const { width, height } = api.getAppState()
  return { x: -v.scrollX, y: -v.scrollY, width: width / v.zoom, height: height / v.zoom }
}

/** Centers the view on a point without changing zoom. */
export function centerOn(p: Point) {
  const api = getExcalidrawApi()
  if (!api) return
  const s = api.getAppState()
  const zoom = s.zoom.value as number
  animateTo(-p.x + s.width / zoom / 2, -p.y + s.height / zoom / 2, zoom)
}

export function panToPage(n: number) {
  const page = useMetis.getState().document?.pages.find((p) => p.n === n)
  if (!page) return
  panToRect({ x: page.canvas_x, y: page.canvas_y, width: page.width, height: page.height }, 0.04)
}
