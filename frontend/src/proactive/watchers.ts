import { getCommonBounds } from '@excalidraw/excalidraw'
import type { ExcalidrawElement } from '@excalidraw/excalidraw/element/types'
import type { Document, Point, Rect } from '../contracts'
import { postEvent } from '../api/client'
import { getExcalidrawApi } from '../canvas/excalidrawApi'
import { authorOf } from '../canvas/elementTags'
import { flushSave } from '../canvas/scene'
import { getViewportRect } from '../canvas/viewport'
import { buildContext } from './context'

// Client side of the proactive tutor (SCOPE-v2.md 3 and 4.4). We only report what happened;
// the backend's trigger gate (cheap rules, cooldowns I4, Jev) decides whether to help.

const params = new URLSearchParams(window.location.search)
/** Seconds on one page before the first page_dwell; `?dwell=8` for demos and testing. */
const DWELL_FIRST_S = Number(params.get('dwell')) || 30
/** After the first report, report again every this many seconds while still on the page. */
const DWELL_REPEAT_S = DWELL_FIRST_S * 2
/** Pen idle this long = the handwriting block is finished. */
const HANDWRITING_IDLE_MS = 3000
/** Fewer strokes than this is a mark (a circle, a tick), not written work. */
const MIN_BLOCK_STROKES = 3
/** Typed work (the text tool) counts from this many non-empty lines. */
const MIN_TYPED_LINES = 2

/** The student's own work: pen strokes (mouse, stylus or finger) and typed text. */
function isWork(el: ExcalidrawElement): boolean {
  return el.type === 'freedraw' || el.type === 'text'
}

function typedLines(el: ExcalidrawElement): number {
  return el.type === 'text' ? el.text.split('\n').filter((l) => l.trim()).length : 0
}

let doc: Document | null = null
let started = false

// ---------------------------------------------------------------- page dwell

let dwellPage: number | null = null
let dwellSeconds = 0
let nextReportAt = DWELL_FIRST_S

/** The page that fills most of the screen. */
function mainPage(): number | null {
  const api = getExcalidrawApi()
  if (!api || !doc) return null
  const v = getViewportRect(api.getAppState())
  let best: number | null = null
  let bestArea = 0
  for (const p of doc.pages) {
    const w = Math.min(v.x + v.width, p.canvas_x + p.width) - Math.max(v.x, p.canvas_x)
    const h = Math.min(v.y + v.height, p.canvas_y + p.height) - Math.max(v.y, p.canvas_y)
    if (w > 0 && h > 0 && w * h > bestArea) {
      bestArea = w * h
      best = p.n
    }
  }
  return best
}

/** Dwell means sitting on a page without doing anything: any click, stroke or key starts it over. */
function resetDwell() {
  dwellSeconds = 0
  nextReportAt = DWELL_FIRST_S
}

function tickDwell() {
  if (document.visibilityState !== 'visible') return
  const page = mainPage()
  if (page !== dwellPage) {
    dwellPage = page
    dwellSeconds = 0
    nextReportAt = DWELL_FIRST_S
    return
  }
  if (page === null) return
  dwellSeconds += 1
  if (dwellSeconds < nextReportAt) return
  nextReportAt += DWELL_REPEAT_S
  void send({ type: 'page_dwell', page, seconds: dwellSeconds }, false)
}

// ---------------------------------------------------------------- handwriting

const seen = new Set<string>() // strokes and typed texts already reported or dismissed
let pending = new Set<string>() // new strokes since the last block
let signature = ''
let idleTimer: ReturnType<typeof setTimeout> | null = null
let lastBlockAnchor: Point | null = null

/** Called from the canvas onChange. Cheap: one pass over the elements. */
export function onCanvasChange(elements: readonly ExcalidrawElement[]) {
  if (!started) return
  let sig = ''
  for (const el of elements) {
    if (!isWork(el) || el.isDeleted || authorOf(el) !== 'user' || seen.has(el.id)) continue
    pending.add(el.id)
    sig += `${el.id}:${el.version},`
  }
  if (sig === signature) return
  signature = sig
  if (idleTimer) clearTimeout(idleTimer)
  idleTimer = setTimeout(finishBlock, HANDWRITING_IDLE_MS)
}

/** Marks attached to an ask box are a question, not work to check. */
export function cancelPendingHandwriting() {
  if (idleTimer) clearTimeout(idleTimer)
  idleTimer = null
  for (const id of pending) seen.add(id)
  pending = new Set()
  signature = ''
}

function finishBlock() {
  const api = getExcalidrawApi()
  if (!api) return
  const state = api.getAppState()
  if (state.cursorButton === 'down' || state.editingTextElement) {
    // still drawing, or still typing: the block is not finished
    idleTimer = setTimeout(finishBlock, HANDWRITING_IDLE_MS)
    return
  }
  const byId = new Map<string, ExcalidrawElement>(api.getSceneElements().map((e) => [e.id, e]))
  const strokes: ExcalidrawElement[] = []
  for (const id of pending) {
    const el = byId.get(id)
    if (el && !el.isDeleted && (el.type !== 'text' || el.text.trim())) strokes.push(el)
  }
  for (const id of pending) seen.add(id)
  pending = new Set()
  signature = ''
  const pen = strokes.filter((s) => s.type === 'freedraw').length
  const typed = strokes.reduce((n, s) => n + typedLines(s), 0)
  if (pen < MIN_BLOCK_STROKES && typed < MIN_TYPED_LINES && pen + typed < MIN_BLOCK_STROKES) return

  const [x1, y1, x2, y2] = getCommonBounds(strokes)
  const bbox: Rect = { x: x1, y: y1, width: x2 - x1, height: y2 - y1 }
  const cx = x1 + bbox.width / 2
  const cy = y1 + bbox.height / 2
  const page = doc?.pages.find((p) => cx >= p.canvas_x && cx <= p.canvas_x + p.width && cy >= p.canvas_y && cy <= p.canvas_y + p.height)
  lastBlockAnchor = { x: x2 + 40, y: y1 }
  void send(
    { type: 'handwriting_block_done', element_ids: strokes.map((s) => s.id), bbox, ...(page ? { page: page.n } : {}) },
    true,
  )
}

/** Where to open the box for a proactive turn: beside the last finished handwriting. */
export function proactiveAnchor(): Point | null {
  return lastBlockAnchor
}

// ---------------------------------------------------------------- sending

type EventBody =
  | { type: 'page_dwell'; page: number; seconds: number }
  | { type: 'handwriting_block_done'; element_ids: string[]; bbox: Rect; page?: number }
  | { type: 'offer_accepted'; offer_id: string }
  | { type: 'offer_dismissed'; offer_id: string }

/** Sends one event with the current context. Failures are logged, never shown: these are background signals. */
export async function send(body: EventBody, withPng: boolean): Promise<void> {
  try {
    if (body.type === 'handwriting_block_done') await flushSave() // the agent reads the saved scene
    const ctx = await buildContext(withPng)
    if (!ctx) return
    await postEvent({ ...ctx, ...body })
  } catch (e) {
    console.warn('[metis] event not sent', body.type, (e as Error).message)
  }
}

export function startProactive(d: Document) {
  if (started) return
  started = true
  doc = d
  // strokes that were already there when the document opened are not new work
  const api = getExcalidrawApi()
  for (const el of api?.getSceneElements() ?? []) if (isWork(el)) seen.add(el.id)
  setInterval(tickDwell, 1000)
  window.addEventListener('pointerdown', resetDwell, true)
  window.addEventListener('keydown', resetDwell, true)
  window.addEventListener('wheel', resetDwell, { capture: true, passive: true })
}
