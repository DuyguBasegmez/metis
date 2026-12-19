import { CaptureUpdateAction, newElementWith } from '@excalidraw/excalidraw'
import type { ExcalidrawElement, ExcalidrawLinearElement, ExcalidrawTextElement } from '@excalidraw/excalidraw/element/types'
import type { UICommand, UIEvent } from '../contracts'
import { getExcalidrawApi } from '../canvas/excalidrawApi'
import { panToRect } from '../canvas/navigation'
import { onUICommand } from '../stream/dispatcher'
import { buildAnnotate, buildDiagram, buildHighlight, buildWriteText, type Drawable } from './build'
import { NOTE_FONT_SIZE } from './style'
import { boxFollowsPan } from '../ask/follow'

// Plays backend UI commands on the canvas, strictly in order (SCOPE-v2.md 4.5).
// AI elements are written with CaptureUpdateAction.NEVER: they are not part of the
// user's undo history, and the normal debounced save persists them.

const PAN_SETTLE_MS = 420
const MS = { path: 420, sweep: 260, fade: 160, textPerChar: 22, textMax: 1400, gap: 90 }

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))
const frame = () => new Promise<number>((r) => requestAnimationFrame(r))

function upsert(el: ExcalidrawElement) {
  const api = getExcalidrawApi()
  if (!api) return
  const all = api.getSceneElementsIncludingDeleted()
  const i = all.findIndex((e) => e.id === el.id)
  const next = i >= 0 ? all.map((e, j) => (j === i ? el : e)) : [...all, el]
  api.updateScene({ elements: next, captureUpdate: CaptureUpdateAction.NEVER })
}

/** Runs `step(t)` for t in (0, 1] over `ms`, one call per animation frame. */
async function tween(ms: number, step: (t: number) => void) {
  const t0 = performance.now()
  for (;;) {
    const now = await frame()
    const t = Math.min(1, (now - t0) / ms)
    step(t)
    if (t >= 1) return
  }
}

async function reveal({ element, reveal }: Drawable, animate: boolean) {
  if (!animate) return upsert(element)
  switch (reveal) {
    case 'path': {
      const line = element as ExcalidrawLinearElement
      const n = line.points.length
      await tween(MS.path, (t) => {
        const k = Math.max(2, Math.ceil(t * n))
        upsert(t >= 1 ? element : newElementWith(line, { points: line.points.slice(0, k) }))
      })
      return
    }
    case 'text': {
      const txt = element as ExcalidrawTextElement
      const full = txt.text
      await tween(Math.min(MS.textMax, full.length * MS.textPerChar), (t) => {
        const sub = full.slice(0, Math.max(1, Math.ceil(t * full.length)))
        upsert(t >= 1 ? element : newElementWith(txt, { text: sub, originalText: sub }))
      })
      return
    }
    case 'sweep': {
      await tween(MS.sweep, (t) =>
        upsert(t >= 1 ? element : newElementWith(element, { width: Math.max(1, element.width * t) })),
      )
      return
    }
    case 'fade': {
      await tween(MS.fade, (t) =>
        upsert(t >= 1 ? element : newElementWith(element, { opacity: Math.round(element.opacity * t) })),
      )
      return
    }
  }
}

async function draw(drawables: Drawable[], animate: boolean) {
  for (const d of drawables) {
    await reveal(d, animate)
    if (animate) await sleep(MS.gap)
  }
}

function erase(ids: string[]) {
  const api = getExcalidrawApi()
  if (!api) return
  const doomed = (id: string) => ids.some((x) => id === x || id.startsWith(`${x}-`))
  const next = api
    .getSceneElementsIncludingDeleted()
    .map((e) => (doomed(e.id) && e.customData?.author === 'ai' ? newElementWith(e, { isDeleted: true }) : e))
  api.updateScene({ elements: next, captureUpdate: CaptureUpdateAction.NEVER })
}

type SideListener = (command: UICommand, turn_id: string) => void
const sideListeners = new Set<SideListener>()
/** Offers and quizzes are UI, not drawings: their components subscribe here. */
export function onSideCommand(fn: SideListener): () => void {
  sideListeners.add(fn)
  return () => sideListeners.delete(fn)
}

/**
 * Excalidraw measures a text element when it is built. Measured before the handwriting font has
 * loaded, the box is ~15% too narrow (fallback font) and the end of each line is cut off when the
 * real font draws. So load the glyphs a command needs first (bounded, never blocks drawing).
 */
async function handFontReady(text: string) {
  try {
    await Promise.race([
      document.fonts.load(`${NOTE_FONT_SIZE}px Excalifont`, `${text} ğüşıöçĞÜŞİÖÇ→`),
      sleep(2000),
    ])
  } catch {
    // drawing goes on with whatever font is there
  }
}

function textOf(command: UICommand): string | null {
  switch (command.cmd) {
    case 'write_text':
      return command.text
    case 'annotate':
      return command.note?.text ?? (command.severity === 'unverified' ? 'doğrulanmadı?' : null)
    case 'draw_diagram':
      return 'Aa'
    default:
      return null
  }
}

export async function execute(command: UICommand, turn_id: string): Promise<void> {
  const animate = command.animate !== false
  const text = textOf(command)
  if (text) await handFontReady(text)
  switch (command.cmd) {
    case 'highlight':
      return draw(buildHighlight(command), animate)
    case 'annotate':
      return draw(buildAnnotate(command), animate)
    case 'write_text':
      return draw(buildWriteText(command), animate)
    case 'draw_diagram':
      return draw(await buildDiagram(command), animate)
    case 'pan_to':
      boxFollowsPan(turn_id, command.rect) // before the pan: it remembers the view the box came from
      panToRect(command.rect)
      if (animate) await sleep(PAN_SETTLE_MS)
      return
    case 'erase':
      return erase(command.ids)
    case 'offer':
    case 'quiz':
      if (sideListeners.size === 0) console.info('[metis] not handled yet', command)
      sideListeners.forEach((fn) => fn(command, turn_id))
      return
  }
}

const queue: UIEvent[] = []
let running = false

async function pump() {
  if (running) return
  running = true
  while (queue.length) {
    const e = queue.shift()!
    try {
      await execute(e.command, e.turn_id)
    } catch (err) {
      console.error('[metis] command failed', e.command, err)
    }
  }
  running = false
}

let started = false
/** Subscribes the player to the stream. Safe to call more than once. */
export function startCommandPlayer() {
  if (started) return
  started = true
  onUICommand((e) => {
    queue.push(e)
    void pump()
  })
}
