import { create } from 'zustand'
import type { Point, Quiz, QuizQuestionResult } from '../contracts'

// A quiz Metis makes is a card on the canvas: pinned at a scene position, scaled with the zoom,
// kept per document until the student deletes it. It is not a chat message and never goes to Geçmiş.

export type PlacedQuiz = {
  id: string
  quiz: Quiz
  anchor: Point
  created_at: number
  /** question_id → the student's answer (for multiple choice: the choice text) */
  answers: Record<string, string>
  status: 'open' | 'sending' | 'graded' | 'error'
  results?: QuizQuestionResult[]
  error?: string
  /** Metis's comment after grading (turn with cause "quiz"), shown at the bottom of the card */
  followUp?: { text: string; status: 'streaming' | 'done' | 'error'; tool_label?: string }
}

type QuizzesState = {
  docId: string | null
  cards: Record<string, PlacedQuiz>
  order: string[]
  load: (docId: string) => void
  add: (quiz: Quiz, anchor: Point) => string
  update: (id: string, fn: (q: PlacedQuiz) => PlacedQuiz) => void
  move: (id: string, anchor: Point) => void
  remove: (id: string) => void
}

const storageKey = (docId: string) => `metis:quizzes:${docId}`

export const useQuizzes = create<QuizzesState>((set) => ({
  docId: null,
  cards: {},
  order: [],

  load: (docId) => {
    const raw = localStorage.getItem(storageKey(docId))
    const saved = raw ? (JSON.parse(raw) as Pick<QuizzesState, 'cards' | 'order'>) : null
    const cards = saved?.cards ?? {}
    // anything still running when the page closed is over now
    for (const c of Object.values(cards)) {
      if (c.status === 'sending') c.status = 'open'
      if (c.followUp?.status === 'streaming') c.followUp = { ...c.followUp, status: 'done', tool_label: undefined }
    }
    set({ docId, cards, order: saved?.order ?? [] })
  },

  add: (quiz, anchor) => {
    const id = quiz.quiz_id
    set((s) => ({
      cards: { ...s.cards, [id]: { id, quiz, anchor, created_at: Date.now(), answers: {}, status: 'open' } },
      order: s.order.includes(id) ? s.order : [...s.order, id],
    }))
    return id
  },

  update: (id, fn) =>
    set((s) => (s.cards[id] ? { cards: { ...s.cards, [id]: fn(s.cards[id]) } } : {})),

  move: (id, anchor) => set((s) => (s.cards[id] ? { cards: { ...s.cards, [id]: { ...s.cards[id], anchor } } } : {})),

  remove: (id) =>
    set((s) => {
      const cards = { ...s.cards }
      delete cards[id]
      return { cards, order: s.order.filter((x) => x !== id) }
    }),
}))

// ---- the follow-up turn after grading streams into the card

let awaitingFollowUp: string | null = null
const turnToCard = new Map<string, string>()

export function expectFollowUp(cardId: string) {
  awaitingFollowUp = cardId
}

/** Claims a turn with cause "quiz" for the card just graded. Returns false if it isn't ours. */
export function claimQuizTurn(turn_id: string): boolean {
  if (!awaitingFollowUp || !useQuizzes.getState().cards[awaitingFollowUp]) return false
  turnToCard.set(turn_id, awaitingFollowUp)
  useQuizzes.getState().update(awaitingFollowUp, (c) => ({ ...c, followUp: { text: '', status: 'streaming' } }))
  awaitingFollowUp = null
  return true
}

/** Applies a stream update to a card's follow-up, if the turn belongs to one. */
export function updateFollowUp(
  turn_id: string,
  fn: (f: NonNullable<PlacedQuiz['followUp']>) => NonNullable<PlacedQuiz['followUp']>,
): boolean {
  const id = turnToCard.get(turn_id)
  if (!id) return false
  useQuizzes.getState().update(id, (c) => (c.followUp ? { ...c, followUp: fn(c.followUp) } : c))
  return true
}

let persistTimer: ReturnType<typeof setTimeout> | null = null
useQuizzes.subscribe((s) => {
  if (!s.docId) return
  if (persistTimer) clearTimeout(persistTimer)
  persistTimer = setTimeout(() => {
    const { cards, order } = useQuizzes.getState()
    localStorage.setItem(storageKey(s.docId!), JSON.stringify({ cards, order }))
  }, 500)
})
