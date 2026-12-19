import { create } from 'zustand'
import type { Point } from '../contracts'
import { claimQuizTurn, updateFollowUp } from '../quiz/quizzes'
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
}

export type Thread = {
  id: string
  anchor: Point
  collapsed: boolean
  /** closed with × : hidden from the canvas, still listed in Geçmiş */
  archived?: boolean
  /** set while the box travels with Metis to another place: where it was asked, and the view then */
  home?: { anchor: Point; view: { scrollX: number; scrollY: number; zoom: number } }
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
  /** the box being placed should start listening once placed (Cmd/Ctrl+Shift+Space) */
  placingVoice: boolean
  focusId: string | null
  /** a box opened by the voice shortcut: it starts the microphone once, then clears this */
  voiceId: string | null

  load: (docId: string) => void
  setPlacing: (on: boolean, voice?: boolean) => void
  create: (anchor: Point, selection_ids?: string[], voice?: boolean) => string
  /** true once for the box opened by the voice shortcut */
  takeVoice: (id: string) => boolean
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
  placingVoice: false,
  focusId: null,
  voiceId: null,

  load: (docId) => {
    const raw = localStorage.getItem(storageKey(docId))
    const saved = raw ? (JSON.parse(raw) as Pick<ThreadsState, 'threads' | 'order' | 'loose'>) : null
    const threads = saved?.threads ?? {}
    // anything still running when the page closed is finished now
    for (const t of Object.values(threads))
      for (const m of t.messages) if (m.status === 'waiting' || m.status === 'streaming') m.status = 'done'
    set({ docId, threads, order: saved?.order ?? [], loose: saved?.loose ?? [] })
  },

  setPlacing: (placing, voice = false) => set({ placing, placingVoice: placing && voice }),

  takeVoice: (id) => {
    if (useThreads.getState().voiceId !== id) return false
    set({ voiceId: null })
    return true
  },

  create: (anchor, selection_ids = [], voice = false) => {
    const id = newId()
    set((s) => ({
      threads: { ...s.threads, [id]: { id, anchor, collapsed: false, created_at: Date.now(), selection_ids, messages: [] } },
      order: [...s.order, id],
      placing: false,
      placingVoice: false,
      focusId: id,
      voiceId: voice ? id : s.voiceId,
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

/** A quiz card went on the board in this turn: it counts as board content (no fallback box). */
export function markQuizPlaced(turn_id: string) {
  drewOnBoard.add(turn_id)
}

/** Where a turn's board content belongs, when it has no box (offer / proactive turns). */
export function turnAnchor(turn_id: string): Point | null {
  return fallbackAnchor.get(turn_id) ?? null
}

/** The box a turn streams into, if any. */
export function threadOfTurn(turn_id: string) {
  const s = useThreads.getState()
  const id = s.turnToThread[turn_id]
  return id ? s.threads[id] : undefined
}

export function onTurnStart(turn_id: string, cause: string) {
  const s = useThreads.getState()
  // Metis's comment on a graded quiz goes on the quiz card itself
  if (cause === 'quiz' && !s.turnToThread[turn_id] && claimQuizTurn(turn_id)) return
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

export const onTextDelta = (turn_id: string, text: string) => {
  if (updateFollowUp(turn_id, (f) => ({ ...f, text: f.text + text, status: 'streaming' }))) return
  updateTurnMessage(turn_id, (m) => {
    let add = text
    if (breakAfterTool.delete(turn_id) && m.text.trim() && !/\n\s*$/.test(m.text)) add = '\n\n' + text.trimStart()
    return { ...m, text: m.text + add, status: 'streaming' }
  })
}

export const onToolStatus = (turn_id: string, label: string, status: string) => {
  if (updateFollowUp(turn_id, (f) => ({ ...f, tool_label: status === 'done' ? undefined : label }))) return
  if (status === 'started') breakAfterTool.add(turn_id)
  updateTurnMessage(turn_id, (m) => ({ ...m, tool_label: status === 'done' ? undefined : label }))
}

export const onTurnDone = (turn_id: string) => {
  if (updateFollowUp(turn_id, (f) => ({ ...f, status: 'done', tool_label: undefined }))) return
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
  if (turn_id && updateFollowUp(turn_id, (f) => ({ ...f, status: 'error', text: f.text || message, tool_label: undefined }))) return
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
