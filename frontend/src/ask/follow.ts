import { getExcalidrawApi } from '../canvas/excalidrawApi'
import { currentView, restoreView, sceneRectOf, viewForRect } from '../canvas/navigation'
import type { Rect } from '../contracts'
import { threadOfTurn, useThreads } from './threads'

const BOX_PX = 340 // .ask-box width
const BOX_H_PX = 320 // a typical answer
const EDGE_PX = 16
const TOP_PX = 90 // below the toolbar
const BOTTOM_PX = 60

const overlap = (a: Rect, b: Rect) =>
  Math.max(0, Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x)) *
  Math.max(0, Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y))

/** The spot in `area` where a box covers the least of the pages, notes and drawings (and the target most of all). */
function freeSpot(area: Rect, target: Rect, zoom: number): { x: number; y: number } {
  const px = 1 / zoom
  const w = BOX_PX * px
  const h = BOX_H_PX * px
  const api = getExcalidrawApi()
  const things: Rect[] = (api?.getSceneElements() ?? []).map((e) => ({ x: e.x, y: e.y, width: e.width, height: e.height }))
  const xs = [area.x + area.width - w - EDGE_PX * px, area.x + EDGE_PX * px]
  const top = area.y + TOP_PX * px
  const bottom = area.y + area.height - h - BOTTOM_PX * px
  const ys = [top, (top + bottom) / 2, bottom].filter((y) => y >= top - 1)
  let best = { x: xs[0], y: top }
  let bestCost = Infinity
  for (const x of xs)
    for (const y of ys) {
      const box = { x, y, width: w, height: h }
      const cost = things.reduce((c, r) => c + overlap(box, r), 0) + 10 * overlap(box, target) + Math.abs(y - top) * 0.01
      if (cost < bestCost) {
        bestCost = cost
        best = { x, y }
      }
    }
  return best
}

const inside = (p: { x: number; y: number }, r: Rect) => p.x >= r.x && p.x <= r.x + r.width && p.y >= r.y && p.y <= r.y + r.height

/**
 * Metis moved the view during a reply (pan_to): the box comes along so the answer stays next to
 * what it points at. Where the question was asked is remembered, and the box can go back there.
 */
export function boxFollowsPan(turn_id: string, target: Rect) {
  const thread = threadOfTurn(turn_id)
  if (!thread || thread.archived || thread.collapsed) return
  const before = currentView()
  const after = viewForRect(target)
  const area = after && sceneRectOf(after)
  if (!before || !after || !area) return
  if (inside(thread.anchor, area)) return // still in view: nothing to do

  const { x, y } = freeSpot(area, target, after.zoom)
  useThreads.setState((s) => {
    const t = s.threads[thread.id]
    if (!t) return {}
    const home = t.home ?? { anchor: t.anchor, view: before }
    return { threads: { ...s.threads, [t.id]: { ...t, anchor: { x, y }, home } } }
  })
}

/** Back to where the question was asked: the view as it was then, and the box in its place. */
export function returnHome(threadId: string) {
  const t = useThreads.getState().threads[threadId]
  if (!t?.home) return
  restoreView(t.home.view)
  useThreads.setState((s) => ({ threads: { ...s.threads, [threadId]: { ...t, anchor: t.home!.anchor, home: undefined } } }))
}
