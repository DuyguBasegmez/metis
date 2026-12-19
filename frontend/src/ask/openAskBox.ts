import { getCommonBounds } from '@excalidraw/excalidraw'
import type { ExcalidrawElement } from '@excalidraw/excalidraw/element/types'
import type { Point } from '../contracts'
import { useCamera } from '../canvas/camera'
import { authorOf, isPageElement } from '../canvas/elementTags'
import { cancelPendingHandwriting } from '../proactive/watchers'
import { getExcalidrawApi } from '../canvas/excalidrawApi'
import { getSelectedIds } from '../canvas/viewport'
import { useThreads } from './threads'

const SELECTION_GAP = 24
/** User strokes this recent and this close to where the box opens count as "what I'm asking about". */
const RECENT_MS = 90_000
const NEAR_UNITS = 250

function distanceToBounds(p: Point, el: ExcalidrawElement): number {
  const [x1, y1, x2, y2] = getCommonBounds([el])
  const dx = Math.max(x1 - p.x, 0, p.x - x2)
  const dy = Math.max(y1 - p.y, 0, p.y - y2)
  return Math.hypot(dx, dy)
}

/**
 * The user's freshly drawn marks near `p` (e.g. a circle around a formula they want explained).
 * Takes the most recent mark and every other mark drawn within 15 s of it, all near `p`.
 */
function recentMarksNear(p: Point, elements: readonly ExcalidrawElement[]): ExcalidrawElement[] {
  const now = Date.now()
  const candidates = elements
    .filter(
      (el) =>
        !el.isDeleted &&
        !isPageElement(el) &&
        authorOf(el) === 'user' &&
        now - el.updated < RECENT_MS &&
        distanceToBounds(p, el) < NEAR_UNITS,
    )
    .sort((a, b) => b.updated - a.updated)
  if (candidates.length === 0) return []
  const newest = candidates[0].updated
  return candidates.filter((el) => newest - el.updated < 15_000)
}

/**
 * Opens an ask box. Context attached to it, in order of preference:
 *   1. the current selection (box opens beside it)
 *   2. the user's recent marks near `at` (box opens at `at`)
 *   3. nothing (box opens at `at`)
 * `at` defaults to the cursor; without a known cursor it falls back to click-to-place.
 * `voice`: the box starts listening right away (Cmd/Ctrl+Shift+Space).
 */
export function openAskBox(at?: Point, voice = false): void {
  const api = getExcalidrawApi()
  if (!api) return
  cancelPendingHandwriting() // marks drawn just before asking belong to the question
  const elements = api.getSceneElements()
  const selectedIds = getSelectedIds(api.getAppState())
  if (selectedIds.length > 0) {
    const selected = elements.filter((el) => selectedIds.includes(el.id))
    const [, minY, maxX] = getCommonBounds(selected)
    useThreads.getState().create({ x: maxX + SELECTION_GAP, y: minY }, selectedIds, voice)
    return
  }
  const point = at ?? useCamera.getState().pointer
  if (!point) {
    useThreads.getState().setPlacing(true, voice)
    return
  }
  const marks = recentMarksNear(point, elements)
  useThreads.getState().create(point, marks.map((el) => el.id), voice)
}
