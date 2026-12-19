import { create } from 'zustand'
import type { Document, Rect } from './contracts'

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
  setDocument: (doc: Document) => void
  setDocError: (message: string) => void
  setDocLoading: () => void
  setViewportInfo: (info: ViewportInfo) => void
  setLastSavedAt: (d: Date) => void
}

export const useMetis = create<MetisState>((set) => ({
  document: null,
  docStatus: 'idle',
  docError: null,
  viewportInfo: null,
  lastSavedAt: null,
  setDocument: (document) => set({ document, docStatus: 'ready', docError: null }),
  setDocError: (docError) => set({ docStatus: 'error', docError }),
  setDocLoading: () => set({ docStatus: 'loading', docError: null }),
  setViewportInfo: (viewportInfo) => set({ viewportInfo }),
  setLastSavedAt: (lastSavedAt) => set({ lastSavedAt }),
}))
