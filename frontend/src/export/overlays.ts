import { convertToExcalidrawElements } from '@excalidraw/excalidraw'
import type { ExcalidrawElement, FileId } from '@excalidraw/excalidraw/element/types'
import type { BinaryFiles, DataURL } from '@excalidraw/excalidraw/types'
import type { Point } from '../contracts'
import i18n from '../i18n'
import { useCamera } from '../canvas/camera'
import { useThreads, type Thread } from '../ask/threads'
import { useQuizzes, type PlacedQuiz } from '../quiz/quizzes'

/**
 * What is on the board but not a board element, for "PDF indir".
 *
 * Quiz cards and ask boxes are HTML laid over the board (QuizLayer, AskLayer), so the export would
 * leave them out while keeping what Metis drew beside them, such as its hints next to a quiz
 * ("2) …"), which then make no sense. Each one is drawn here as a picture of what it shows and
 * handed to the export as an image element at its place on the board, the size it has on screen.
 *
 *   quiz card: questions, choices, the student's answers, ✓/✗, feedback, score, Metis's comment
 *   ask box:   the questions and Metis's answers (a minimized box is its "?" bubble)
 *
 * Left out: offers ("Takıldın mı?"), which are a question with buttons, not content, and closed
 * ask boxes, which are not on the board either. The quiz answer key never reaches the browser.
 */

/** Pixels per CSS pixel in the pictures: the export renders at 2x, a little more keeps text sharp. */
const RES = 3
/** The app's font (index.css body). */
const FAMILY = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"

const C = {
  ink: '#1d1d1f',
  muted: '#6b6b70',
  body: '#3a3a40',
  line: '#e3e3e8',
  lineSoft: '#ecebf3',
  border: '#dcdae8',
  headBg: '#f7f6fe',
  brand: '#4b3fd6',
  brandSoft: '#f0eefc',
  right: '#1e7b34',
  rightSoft: '#e8f5ec',
  wrong: '#b3261e',
  wrongSoft: '#fdecea',
  followBg: '#faf9ff',
}

type Op = (ctx: CanvasRenderingContext2D) => void

const font = (size: number, weight = 400) => `${weight} ${size}px ${FAMILY}`

/** Text as plain text: page links as "s. 12", no Markdown stars or LaTeX dollars. */
export function plain(text: string): string {
  return text
    .replace(/\[\[p:(\d+)\]\]/g, (_, n) => i18n.t('quiz.page', { n }))
    .replace(/\$\$([^$]+?)\$\$/g, '$1')
    .replace(/\$([^$\n]+?)\$/g, '$1')
    .replace(/\*\*(?!\s)([^\n]+?)(?<!\s)\*\*/g, '$1')
    .replace(/(?<![*\w])\*(?![\s*])([^*\n]+?)(?<!\s)\*(?![*\w])/g, '$1')
    .replace(/^#{1,6}[ \t]+/gm, '')
    .trim()
}

/** Lines of at most maxWidth; a word longer than a line is broken where it must be. */
function wrap(ctx: CanvasRenderingContext2D, text: string, maxWidth: number): string[] {
  const lines: string[] = []
  for (const para of text.split('\n')) {
    let line = ''
    for (const word of para.split(/\s+/).filter(Boolean)) {
      const next = line ? `${line} ${word}` : word
      if (ctx.measureText(next).width <= maxWidth) {
        line = next
        continue
      }
      if (line) lines.push(line)
      line = ''
      let rest = word
      while (ctx.measureText(rest).width > maxWidth && rest.length > 1) {
        let n = rest.length - 1
        while (n > 1 && ctx.measureText(rest.slice(0, n)).width > maxWidth) n--
        lines.push(rest.slice(0, n))
        rest = rest.slice(n)
      }
      line = rest
    }
    lines.push(line)
  }
  return lines
}

/**
 * Lays a picture out top to bottom in CSS pixels: `y` is where the next block goes, `over` draws on
 * top of what is there, `under` beneath it (box backgrounds, whose height is known only after their text).
 */
class Layout {
  y = 0
  readonly ops: Op[] = []
  private readonly measure: CanvasRenderingContext2D
  constructor(measure: CanvasRenderingContext2D) {
    this.measure = measure
  }

  over(op: Op) {
    this.ops.push(op)
  }

  under(op: Op) {
    this.ops.unshift(op)
  }

  lines(s: string, w: number, size: number, weight = 400): string[] {
    this.measure.font = font(size, weight)
    return wrap(this.measure, s, w)
  }

  width(s: string, size: number, weight = 400): number {
    this.measure.font = font(size, weight)
    return this.measure.measureText(s).width
  }

  /** Wrapped text at (x, y), width w; returns its height (y does not move). */
  text(s: string, x: number, w: number, size: number, color: string, weight = 400, lh = 1.45): number {
    const lines = this.lines(s, w, size, weight)
    const step = size * lh
    const top = this.y
    this.over((ctx) => {
      ctx.font = font(size, weight)
      ctx.fillStyle = color
      ctx.textBaseline = 'middle'
      lines.forEach((l, i) => ctx.fillText(l, x, top + step * i + step / 2))
    })
    return lines.length * step
  }

  /** White box with a border under everything, clipped to its rounded corners. */
  frame(width: number, height: number, radius: number, border: string) {
    this.under((ctx) => {
      ctx.beginPath()
      ctx.roundRect(0.5, 0.5, width - 1, height - 1, radius)
      ctx.fillStyle = '#fff'
      ctx.fill()
      ctx.save()
      ctx.clip()
    })
    this.over((ctx) => {
      ctx.restore()
      ctx.beginPath()
      ctx.roundRect(0.5, 0.5, width - 1, height - 1, radius)
      ctx.lineWidth = 1
      ctx.strokeStyle = border
      ctx.stroke()
    })
  }
}

function box(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number | number[],
  fill: string, stroke?: string, lineWidth = 1) {
  ctx.beginPath()
  ctx.roundRect(x, y, w, h, r)
  ctx.fillStyle = fill
  ctx.fill()
  if (stroke) {
    ctx.lineWidth = lineWidth
    ctx.strokeStyle = stroke
    ctx.stroke()
  }
}

// ---------------------------------------------------------------- quiz card

/** .quiz-card width. It scales with the zoom, so this is also its width on the board. */
const QUIZ_WIDTH = 380

function layoutQuiz(card: PlacedQuiz, L: Layout): { width: number; height: number } {
  const { t } = i18n
  const W = QUIZ_WIDTH
  const PAD = 14
  const INDENT = 22 // question text after "1."
  const { quiz, answers, results } = card
  const graded = card.status === 'graded' && !!results
  const resultOf = (qid: string) => (graded ? results!.find((r) => r.question_id === qid) : undefined)
  const correct = results?.filter((r) => r.correct).length ?? 0
  const total = quiz.questions.length

  // header
  const HEAD = 40
  L.over((ctx) => {
    ctx.fillStyle = C.headBg
    ctx.fillRect(0, 0, W, HEAD)
    ctx.fillStyle = C.line
    ctx.fillRect(0, HEAD - 1, W, 1)
    ctx.font = font(14, 600)
    ctx.fillStyle = C.ink
    ctx.textBaseline = 'middle'
    ctx.fillText(t('quiz.title', { count: total }), PAD, HEAD / 2)
    if (graded) {
      ctx.font = font(13, 600)
      ctx.fillStyle = correct === total ? C.right : C.wrong
      ctx.textAlign = 'right'
      ctx.fillText(t('quiz.score', { correct, total }), W - PAD, HEAD / 2)
      ctx.textAlign = 'left'
    }
  })
  L.y = HEAD + 12

  const inner = W - PAD * 2 - INDENT
  const left = PAD + INDENT

  quiz.questions.forEach((q, i) => {
    if (i > 0) {
      const at = L.y
      L.over((ctx) => {
        ctx.fillStyle = C.line
        ctx.fillRect(PAD, at, W - PAD * 2, 1)
      })
      L.y += 12
    }
    const r = resultOf(q.question_id)
    const mine = (answers[q.question_id] ?? '').trim()

    // "1." and the question
    const numTop = L.y
    L.over((ctx) => {
      ctx.font = font(14, 600)
      ctx.fillStyle = C.muted
      ctx.textBaseline = 'middle'
      ctx.fillText(`${i + 1}.`, PAD, numTop + (14 * 1.45) / 2)
    })
    L.y += L.text(plain(q.prompt), left, inner, 14, C.ink, 500) + 8

    // the answer: the choices with the student's pick marked, or what they typed
    const mark = r ? (r.correct ? { border: C.right, bg: C.rightSoft } : { border: C.wrong, bg: C.wrongSoft })
      : { border: C.brand, bg: C.brandSoft }
    const answerBox = (s: string, color: string, weight: number, on: boolean, textX: number) => {
      const top = L.y
      L.y += 7
      L.y += L.text(s, textX, inner - (textX - left) * 2, 13.5, color, weight, 1.4)
      L.y += 7
      const h = L.y - top
      L.under((ctx) => box(ctx, left, top, inner, h, 7, on ? mark.bg : '#fff', on ? mark.border : C.line, on ? 1.5 : 1))
      L.y += 6
    }
    if (q.kind === 'multiple_choice' && q.choices?.length) {
      for (const choice of q.choices) {
        const picked = mine === choice
        answerBox(plain(choice), picked || !graded ? C.ink : C.muted, picked ? 600 : 400, picked, left + 12)
      }
    } else {
      answerBox(mine || '—', mine ? C.ink : C.muted, 400, !!r, left + 10)
    }

    // ✓/✗ and the feedback, with the page to look at for a wrong answer
    if (r) {
      L.y += 2
      const top = L.y
      L.over((ctx) => {
        ctx.font = font(14, 700)
        ctx.fillStyle = r.correct ? C.right : C.wrong
        ctx.textBaseline = 'middle'
        ctx.fillText(r.correct ? '✓' : '✗', left, top + (13 * 1.45) / 2)
      })
      // the card shows the page as a link chip; on paper it is text, unless the feedback already names it
      const named = /\bs\.\s?\d/.test(r.feedback)
      const refs = !r.correct && !named && r.page_refs?.length ? ' ' + r.page_refs.map((p) => `[[p:${p}]]`).join(' ') : ''
      L.y += L.text(plain(r.feedback + refs), left + 18, inner - 18, 13, C.body) + 4
    }
    L.y += 6
  })

  // Metis's comment after grading
  const follow = card.followUp?.text ? plain(card.followUp.text) : ''
  if (follow) {
    const top = L.y
    L.y += 10
    L.y += L.text(t('quiz.metis'), PAD, W - PAD * 2, 12, C.brand, 700) + 2
    L.y += L.text(follow, PAD, W - PAD * 2, 13.5, C.ink) + 12
    const h = L.y - top
    L.under((ctx) => {
      ctx.fillStyle = C.followBg
      ctx.fillRect(0, top, W, h)
      ctx.fillStyle = C.line
      ctx.fillRect(0, top, W, 1)
    })
  } else {
    L.y += 4
  }

  const height = Math.ceil(L.y)
  L.frame(W, height, 12, C.border)
  return { width: W, height }
}

// ---------------------------------------------------------------- ask box

/** .ask-box width, in screen pixels: the box does not scale with the zoom. */
const ASK_WIDTH = 340
const BUBBLE = 32

function layoutAsk(thread: Thread, L: Layout): { width: number; height: number } {
  const { t } = i18n
  if (thread.collapsed) {
    L.over((ctx) => {
      box(ctx, 0, 0, BUBBLE, BUBBLE, [16, 16, 16, 4], C.brand)
      ctx.font = font(15, 700)
      ctx.fillStyle = '#fff'
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText('?', BUBBLE / 2, BUBBLE / 2 + 1)
      ctx.textAlign = 'left'
    })
    return { width: BUBBLE, height: BUBBLE }
  }

  const W = ASK_WIDTH
  const PAD = 14
  const inner = W - PAD * 2

  // header
  const HEAD = 34
  L.over((ctx) => {
    ctx.font = font(12, 600)
    ctx.fillStyle = C.brand
    ctx.textBaseline = 'middle'
    ctx.fillText(t('ask.title'), PAD, HEAD / 2)
    ctx.fillStyle = C.lineSoft
    ctx.fillRect(0, HEAD - 1, W, 1)
  })
  L.y = HEAD + 10

  // every message, not only what the box's scroll area shows
  const messages = thread.messages.filter((m) => m.text.trim())
  messages.forEach((m, i) => {
    if (i > 0) L.y += 8
    const s = plain(m.text)
    if (m.role === 'user') {
      // right-aligned bubble, at most 85% of the box
      const max = inner * 0.85 - 22
      const lines = L.lines(s, max, 14)
      const w = Math.min(max, Math.max(...lines.map((l) => L.width(l, 14)))) + 22
      const x = W - PAD - w
      const top = L.y
      L.y += 7
      L.y += L.text(s, x + 11, max, 14, C.ink)
      L.y += 7
      const h = L.y - top
      L.under((ctx) => box(ctx, x, top, w, h, [12, 12, 4, 12], C.brandSoft))
    } else {
      L.y += L.text(s, PAD, inner, 14, m.status === 'error' ? C.wrong : C.ink)
    }
  })
  L.y += 12

  const height = Math.ceil(L.y)
  L.frame(W, height, 16, C.line)
  return { width: W, height }
}

// ---------------------------------------------------------------- to the export

/** Draws a layout into a PNG data URL; width and height in CSS pixels. */
function picture(draw: (L: Layout) => { width: number; height: number }): { dataURL: DataURL; width: number; height: number } {
  const canvas = document.createElement('canvas')
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('no 2d context')
  const L = new Layout(ctx)
  const { width, height } = draw(L)
  canvas.width = Math.ceil(width * RES)
  canvas.height = Math.ceil(height * RES)
  ctx.scale(RES, RES)
  for (const op of L.ops) op(ctx)
  const dataURL = canvas.toDataURL('image/png') as DataURL
  canvas.width = canvas.height = 0
  return { dataURL, width, height }
}

/**
 * The quiz cards and ask boxes on the board, as image elements and their files, in the order they
 * are stacked on screen (ask boxes over quiz cards).
 */
export function overlayElements(): { elements: ExcalidrawElement[]; files: BinaryFiles } {
  const files: BinaryFiles = {}
  const skeletons: Parameters<typeof convertToExcalidrawElements>[0] = []

  /** sceneScale: board units per CSS pixel of the picture (1 for what scales with the zoom). */
  const add = (id: string, at: Point, sceneScale: number, draw: (L: Layout) => { width: number; height: number }) => {
    const { dataURL, width, height } = picture(draw)
    const fileId = `overlay-${id}` as FileId
    files[fileId] = { id: fileId, dataURL, mimeType: 'image/png', created: Date.now() }
    skeletons.push({
      type: 'image',
      id: `overlay-${id}`,
      fileId,
      x: at.x,
      y: at.y,
      width: width * sceneScale,
      height: height * sceneScale,
      customData: { kind: 'export_overlay' },
    })
  }

  const quizzes = useQuizzes.getState()
  for (const id of quizzes.order) {
    const card = quizzes.cards[id]
    if (card) add(`quiz-${id}`, card.anchor, 1, (L) => layoutQuiz(card, L))
  }

  const zoom = useCamera.getState().zoom || 1
  const threads = useThreads.getState()
  for (const id of threads.order) {
    const thread = threads.threads[id]
    if (!thread || thread.archived || !thread.messages.some((m) => m.text.trim())) continue
    add(`ask-${id}`, thread.anchor, 1 / zoom, (L) => layoutAsk(thread, L))
  }

  return { elements: convertToExcalidrawElements(skeletons, { regenerateIds: false }), files }
}
