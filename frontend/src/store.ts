import { create } from 'zustand'
import type { ChatRequest, DecisionLogEntry, Document, Rect } from './contracts'

export type ViewportInfo = {
  viewport: Rect
  visible_pages: number[]
  selected_count: number
  nearby_count: number
}

type MetisState = {
  document: Document | null
  docStatus: 'idle' | 'loading' | 'ready' | 'error'
  docError: string | null
  viewportInfo: ViewportInfo | null
  lastSavedAt: Date | null
  decisions: DecisionLogEntry[]
  lastRequest: ChatRequest | null
  historyOpen: boolean
  setDocument: (doc: Document) => void
  setDocError: (message: string) => void
  setDocLoading: () => void
  setViewportInfo: (info: ViewportInfo) => void
  setLastSavedAt: (d: Date) => void
  addDecision: (e: DecisionLogEntry) => void
  setLastRequest: (r: ChatRequest) => void
  setHistoryOpen: (open: boolean) => void
}

export const useMetis = create<MetisState>((set) => ({
  document: null,
  docStatus: 'idle',
  docError: null,
  viewportInfo: null,
  lastSavedAt: null,
  decisions: [],
  lastRequest: null,
  historyOpen: false,
  setDocument: (document) => set({ document, docStatus: 'ready', docError: null }),
  setDocError: (docError) => set({ docStatus: 'error', docError }),
  setDocLoading: () => set({ docStatus: 'loading', docError: null }),
  setViewportInfo: (viewportInfo) => set({ viewportInfo }),
  setLastSavedAt: (lastSavedAt) => set({ lastSavedAt }),
  addDecision: (e) => set((s) => ({ decisions: [...s.decisions, e] })),
  setLastRequest: (lastRequest) => set({ lastRequest }),
  setHistoryOpen: (historyOpen) => set({ historyOpen }),
}))
