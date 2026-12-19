import { create } from 'zustand'
import type { ChatRequest, DecisionLogEntry, Document, Rect } from './contracts'

export type ViewportInfo = {
  viewport: Rect
  visible_pages: number[]
  selected_count: number
  nearby_count: number
}

export type SidePanel = 'history' | 'decisions' | 'topics' | null

type MetisState = {
  document: Document | null
  docStatus: 'idle' | 'loading' | 'ready' | 'error'
  docError: string | null
  viewportInfo: ViewportInfo | null
  lastSavedAt: Date | null
  decisions: DecisionLogEntry[]
  lastRequest: ChatRequest | null
  sidePanel: SidePanel
  /** how many decisions existed when the decision panel was last open */
  decisionsSeen: number
  /** bumped when the learner model may have changed (a turn ended, a quiz was graded) */
  learnerVersion: number
  bumpLearner: () => void
  setDocument: (doc: Document) => void
  setDocError: (message: string) => void
  setDocLoading: () => void
  setViewportInfo: (info: ViewportInfo) => void
  setLastSavedAt: (d: Date) => void
  addDecision: (e: DecisionLogEntry) => void
  /** history from GET /api/documents/{id}/decisions, merged with what already came live */
  setDecisions: (list: DecisionLogEntry[]) => void
  setLastRequest: (r: ChatRequest) => void
  setSidePanel: (panel: SidePanel) => void
}

export const useMetis = create<MetisState>((set) => ({
  document: null,
  docStatus: 'idle',
  docError: null,
  viewportInfo: null,
  lastSavedAt: null,
  decisions: [],
  lastRequest: null,
  sidePanel: null,
  decisionsSeen: 0,
  learnerVersion: 0,
  bumpLearner: () => set((s) => ({ learnerVersion: s.learnerVersion + 1 })),
  setDocument: (document) => set({ document, docStatus: 'ready', docError: null }),
  setDocError: (docError) => set({ docStatus: 'error', docError }),
  setDocLoading: () => set({ docStatus: 'loading', docError: null }),
  setViewportInfo: (viewportInfo) => set({ viewportInfo }),
  setLastSavedAt: (lastSavedAt) => set({ lastSavedAt }),
  addDecision: (e) =>
    set((s) => {
      if (s.decisions.some((d) => d.id === e.id)) return {}
      const decisions = [...s.decisions, e]
      return { decisions, decisionsSeen: s.sidePanel === 'decisions' ? decisions.length : s.decisionsSeen }
    }),
  setDecisions: (list) =>
    set((s) => {
      const known = new Set(list.map((d) => d.id))
      const decisions = [...list, ...s.decisions.filter((d) => !known.has(d.id))].sort((a, b) => a.ts.localeCompare(b.ts))
      // what happened before the page was opened isn't "new"
      return { decisions, decisionsSeen: Math.max(s.decisionsSeen, list.length) }
    }),
  setLastRequest: (lastRequest) => set({ lastRequest }),
  setSidePanel: (sidePanel) =>
    set((s) => ({ sidePanel, decisionsSeen: sidePanel === 'decisions' ? s.decisions.length : s.decisionsSeen })),
}))
