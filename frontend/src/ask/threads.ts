import { create } from 'zustand'
import type { Point, Quiz, QuizQuestionResult } from '../contracts'
import { proactiveAnchor } from '../proactive/watchers'

// An ask box on the canvas = a thread: the user's questions and Metis's typed answers,
// pinned at a scene position. Turns from the backend are routed to threads by turn_id.

export type Message = {
  id: string
  role: 'user' | 'assistant'
  text: string
  turn_id?: string
  status?: 'waiting' | 'streaming' | 'done' | 'error'
  tool_label?: string
  /** a quiz Metis made in this turn, answered inside the box */
  quiz?: QuizCard
}

export type QuizCard = {
  quiz: Quiz
  /** question_id → the student's answer (for multiple choice: the choice text) */
  answers: Record<string, string>
  status: 'open' | 'sending' | 'graded' | 'error'
  results?: QuizQuestionResult[]
  error?: string
}

export type Thread = {
  id: string
  anchor: Point
  collapsed: boolean
  /** closed with × : hidden from the canvas, still listed in Geçmiş */
  archived?: boolean
  created_at: number
  selection_ids: string[]
  messages: Message[]
}

/** Turns that don't belong to a box (proactive help, offers, quizzes): shown in the side panel. */
export type LooseTurn = { turn_id: string; cause: string; message: Message; created_at: number }

type ThreadsState = {
  docId: string | null
  threads: Record<string, Thread>
  order: string[]
  loose: LooseTurn[]
  turnToThread: Record<string, string>
  /** threads whose chat was sent but whose turn_id isn't known yet, oldest first */
  awaitingTurn: string[]
  placing: boolean
  focusId: string | null

  load: (docId: string) => void
  setPlacing: (on: boolean) => void
  create: (anchor: Point, selection_ids?: string[]) => string
  /** a box that starts with Metis's answer (accepted offer, proactive help); doesn't take focus */
  createForAnswer: (anchor: Point) => string
  /** deletes for good (empty boxes, or the delete button in Geçmiş) */
  remove: (id: string) => void
  setArchived: (id: string, archived: boolean) => void
  move: (id: string, anchor: Point) => void
  setCollapsed: (id: string, collapsed: boolean) => void
  setFocus: (id: string | null) => void
  addQuestion: (threadId: string, text: string) => void
  bindTurn: (threadId: string, turn_id: string) => void
  failPending: (threadId: string, error: string) => void
}

const newId = () => Math.random().toString(36).slice(2, 10)
const storageKey = (docId: string) => `metis:threads:${docId}`

export const useThreads = create<ThreadsState>((set) => ({
  docId: null,
  threads: {},
  order: [],
  loose: [],
  turnToThread: {},
  awaitingTurn: [],
  placing: false,
  focusId: null,

  load: (docId) => {
    const raw = localStorage.getItem(storageKey(docId))
    const saved = raw ? (JSON.parse(raw) as Pick<ThreadsState, 'threads' | 'order' | 'loose'>) : null
    const threads = saved?.threads ?? {}
    // anything still running when the page closed is finished now
    for (const t of Object.values(threads))
      for (const m of t.messages) if (m.status === 'waiting' || m.status === 'streaming') m.status = 'done'
    set({ docId, threads, order: saved?.order ?? [], loose: saved?.loose ?? [] })
  },

  setPlacing: (placing) => set({ placing }),

  create: (anchor, selection_ids = []) => {
    const id = newId()
    set((s) => ({
      threads: { ...s.threads, [id]: { id, anchor, collapsed: false, created_at: Date.now(), selection_ids, messages: [] } },
      order: [...s.order, id],
      placing: false,
      focusId: id,
    }))
    return id
  },

  createForAnswer: (anchor) => {
    const id = newId()
    const thread: Thread = {
      id,
      anchor,
      collapsed: false,
      created_at: Date.now(),
      selection_ids: [],
      messages: [{ id: newId(), role: 'assistant', text: '', status: 'waiting' }],
    }
    set((s) => ({ threads: { ...s.threads, [id]: thread }, order: [...s.order, id] }))
    return id
  },

  remove: (id) =>
    set((s) => {
      const threads = { ...s.threads }
      delete threads[id]
      return { threads, order: s.order.filter((x) => x !== id), focusId: s.focusId === id ? null : s.focusId }
    }),

  setArchived: (id, archived) =>
    set((s) => ({
      threads: { ...s.threads, [id]: { ...s.threads[id], archived, collapsed: false } },
      focusId: archived && s.focusId === id ? null : s.focusId,
    })),

  move: (id, anchor) => set((s) => ({ threads: { ...s.threads, [id]: { ...s.threads[id], anchor } } })),

  setCollapsed: (id, collapsed) =>
    set((s) => ({ threads: { ...s.threads, [id]: { ...s.threads[id], collapsed } } })),

  setFocus: (focusId) => set({ focusId }),

  addQuestion: (threadId, text) =>
    set((s) => {
      const t = s.threads[threadId]
      const messages: Message[] = [
        ...t.messages,
        { id: newId(), role: 'user', text },
        { id: newId(), role: 'assistant', text: '', status: 'waiting' },
      ]
      return {
        threads: { ...s.threads, [threadId]: { ...t, messages } },
        awaitingTurn: [...s.awaitingTurn, threadId],
      }
    }),

  bindTurn: (threadId, turn_id) =>
    set((s) => {
      if (s.turnToThread[turn_id]) return {}
      const awaitingTurn = [...s.awaitingTurn]
      const i = awaitingTurn.indexOf(threadId)
      if (i >= 0) awaitingTurn.splice(i, 1)
      return { turnToThread: { ...s.turnToThread, [turn_id]: threadId }, awaitingTurn }
    }),

  failPending: (threadId, error) =>
    set((s) => {
      const t = s.threads[threadId]
      const messages = t.messages.map((m) =>
        m.role === 'assistant' && m.status === 'waiting' ? { ...m, status: 'error' as const, text: error } : m,
      )
      return {
        threads: { ...s.threads, [threadId]: { ...t, messages } },
        awaitingTurn: s.awaitingTurn.filter((x) => x !== threadId),
      }
    }),
}))

// ---- updates driven by the stream (see stream/dispatcher.ts)

function updateTurnMessage(turn_id: string, fn: (m: Message) => Message) {
  useThreads.setState((s) => {
    const threadId = s.turnToThread[turn_id]
    if (threadId) {
      const t = s.threads[threadId]
      if (!t) return {}
      // the turn belongs to the newest assistant message that is waiting or bound to it
      const idx = t.messages.findLastIndex(
        (m) => m.role === 'assistant' && (m.turn_id === turn_id || (m.turn_id === undefined && m.status === 'waiting')),
      )
      if (idx < 0) return {}
      const messages = [...t.messages]
      messages[idx] = fn({ ...messages[idx], turn_id })
      return { threads: { ...s.threads, [threadId]: { ...t, messages } } }
    }
    const loose = s.loose.map((l) => (l.turn_id === turn_id ? { ...l, message: fn(l.message) } : l))
    return { loose }
  })
}

// Board first: when Metis acts on its own (proactive) or on an accepted offer, what it says
// belongs on the board, next to the work (marks, notes, the question it asks). Those turns get
// no box; their text is kept in Geçmiş. Only if the turn ends without drawing anything is a box
// opened, so the answer is never lost.
const offerAnchors: Point[] = []
const fallbackAnchor = new Map<string, Point>()
const drewOnBoard = new Set<string>()

/** Accepting an offer: remember where it was, for the fallback box. */
export function expectOfferTurn(at: Point) {
  offerAnchors.push(at)
}

/** Called for every drawing command (not pan_to, offer or quiz). */
export function markDrew(turn_id: string) {
  drewOnBoard.add(turn_id)
}

// ---- quizzes: the card lives in the box of the turn that made it

/** Threads whose quiz was just submitted: the backend may follow up with a turn (cause "quiz"). */
const awaitingQuiz: string[] = []

export function updateQuiz(threadId: string, messageId: string, fn: (q: QuizCard) => QuizCard) {
  useThreads.setState((s) => {
    const t = s.threads[threadId]
    if (!t) return {}
    const messages = t.messages.map((m) => (m.id === messageId && m.quiz ? { ...m, quiz: fn(m.quiz) } : m))
    return { threads: { ...s.threads, [threadId]: { ...t, messages } } }
  })
}

export function expectQuizFollowUp(threadId: string) {
  awaitingQuiz.length = 0 // only the latest submission gets the follow-up
  awaitingQuiz.push(threadId)
}

/** A quiz arrived in a turn. Chat turns already have a box; other turns get one (a quiz needs a card). */
export function onQuiz(turn_id: string, quiz: Quiz, fallback: () => Point) {
  const card: QuizCard = { quiz, answers: {}, status: 'open' }
  const s = useThreads.getState()
  if (!s.turnToThread[turn_id]) {
    const at = fallbackAnchor.get(turn_id) ?? proactiveAnchor() ?? fallback()
    fallbackAnchor.delete(turn_id)
    drewOnBoard.add(turn_id)
    const loose = s.loose.find((l) => l.turn_id === turn_id)
    const threadId = s.createForAnswer(at)
    useThreads.setState((st) => {
      const t = st.threads[threadId]
      const message = loose ? loose.message : { ...t.messages[0], turn_id, status: 'streaming' as const }
      return {
        threads: { ...st.threads, [threadId]: { ...t, messages: [message] } },
        turnToThread: { ...st.turnToThread, [turn_id]: threadId },
        loose: st.loose.filter((l) => l.turn_id !== turn_id),
      }
    })
  }
  updateTurnMessage(turn_id, (m) => ({ ...m, quiz: card }))
}

export function onTurnStart(turn_id: string, cause: string) {
  const s = useThreads.getState()
  if (cause === 'quiz' && !s.turnToThread[turn_id] && awaitingQuiz.length > 0) {
    // feedback on a submitted quiz: below the card, in the same box
    const threadId = awaitingQuiz.shift()!
    const t = s.threads[threadId]
    if (t) {
      const message: Message = { id: newId(), role: 'assistant', text: '', turn_id, status: 'streaming' }
      useThreads.setState((st) => ({
        threads: { ...st.threads, [threadId]: { ...t, archived: false, collapsed: false, messages: [...t.messages, message] } },
        turnToThread: { ...st.turnToThread, [turn_id]: threadId },
      }))
      return
    }
  }
  if (cause === 'chat' && !s.turnToThread[turn_id] && s.awaitingTurn.length > 0) {
    // the stream can announce the turn before POST /api/chat returns its id; chats run in order
    s.bindTurn(s.awaitingTurn[0], turn_id)
  } else if (cause === 'offer' && !s.turnToThread[turn_id]) {
    const at = offerAnchors.shift()
    if (at) fallbackAnchor.set(turn_id, at)
  } else if (cause === 'proactive' && !s.turnToThread[turn_id]) {
    const at = proactiveAnchor()
    if (at) fallbackAnchor.set(turn_id, at)
  }
  if (useThreads.getState().turnToThread[turn_id]) {
    updateTurnMessage(turn_id, (m) => ({ ...m, status: 'streaming' }))
  } else {
    useThreads.setState((st) => ({
      loose: [
        ...st.loose,
        { turn_id, cause, created_at: Date.now(), message: { id: newId(), role: 'assistant', text: '', turn_id, status: 'streaming' } },
      ],
    }))
  }
}

// Text the model writes after a tool call is a new paragraph; without this, the two parts are
// glued together ("…ne olur?Tanımı…").
const breakAfterTool = new Set<string>()

export const onTextDelta = (turn_id: string, text: string) =>
  updateTurnMessage(turn_id, (m) => {
    let add = text
    if (breakAfterTool.delete(turn_id) && m.text.trim() && !/\n\s*$/.test(m.text)) add = '\n\n' + text.trimStart()
    return { ...m, text: m.text + add, status: 'streaming' }
  })

export const onToolStatus = (turn_id: string, label: string, status: string) => {
  if (status === 'started') breakAfterTool.add(turn_id)
  updateTurnMessage(turn_id, (m) => ({ ...m, tool_label: status === 'done' ? undefined : label }))
}

export const onTurnDone = (turn_id: string) => {
  updateTurnMessage(turn_id, (m) => ({ ...m, status: 'done', tool_label: undefined }))
  const at = fallbackAnchor.get(turn_id)
  fallbackAnchor.delete(turn_id)
  if (!at || drewOnBoard.has(turn_id)) return
  // nothing reached the board: show the answer in a box where it was meant to go
  const loose = useThreads.getState().loose.find((l) => l.turn_id === turn_id)
  if (!loose?.message.text.trim()) return
  const threadId = useThreads.getState().createForAnswer(at)
  useThreads.setState((st) => {
    const t = st.threads[threadId]
    return {
      threads: { ...st.threads, [threadId]: { ...t, messages: [{ ...loose.message, status: 'done' }] } },
      turnToThread: { ...st.turnToThread, [turn_id]: threadId },
      loose: st.loose.filter((l) => l.turn_id !== turn_id),
    }
  })
}

export const onTurnError = (turn_id: string | null | undefined, message: string) => {
  if (turn_id) updateTurnMessage(turn_id, (m) => ({ ...m, status: 'error', text: m.text || message, tool_label: undefined }))
}

// ---- persistence: threads are a frontend concept, kept per document in localStorage

let persistTimer: ReturnType<typeof setTimeout> | null = null
useThreads.subscribe((s) => {
  if (!s.docId) return
  if (persistTimer) clearTimeout(persistTimer)
  persistTimer = setTimeout(() => {
    const { threads, order, loose } = useThreads.getState()
    localStorage.setItem(storageKey(s.docId!), JSON.stringify({ threads, order, loose }))
  }, 500)
})
