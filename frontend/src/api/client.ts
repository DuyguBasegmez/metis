// Thin wrappers around the backend API (SCOPE-v2.md section 4.3).
// In mock mode the same functions read public/mock and localStorage instead.
import type { ChatRequest, DecisionLogEntry, Document, DocumentSummary, EventAccepted, MetisEvent, Scene, TurnAccepted } from '../contracts'
import { IS_MOCK } from '../config'

/** A failed API call. `status` is the HTTP status, 0 when the server could not be reached. */
export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(url, init)
  } catch (e) {
    throw new ApiError(0, (e as Error).message)
  }
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`
    try {
      const body = await res.json()
      message = body?.error?.message ?? message
    } catch {
      // not JSON
    }
    throw new ApiError(res.status, message)
  }
  return res.json() as Promise<T>
}

export function getHealth(): Promise<{ ok: boolean }> {
  if (IS_MOCK) return Promise.resolve({ ok: true })
  return request('/api/health')
}

export function listDocuments(): Promise<DocumentSummary[]> {
  return request('/api/documents')
}

/** Upload a PDF. The backend renders the pages before answering, so this can take a while. */
export function uploadDocument(file: File): Promise<Document> {
  const form = new FormData()
  form.append('file', file)
  return request('/api/documents', { method: 'POST', body: form })
}

export function getDocument(docId: string): Promise<Document> {
  if (IS_MOCK) return request('/mock/document.json')
  return request(`/api/documents/${encodeURIComponent(docId)}`)
}

const mockSceneKey = (docId: string) => `metis:scene:${docId}`

export async function getScene(docId: string): Promise<Scene> {
  if (IS_MOCK) {
    const raw = localStorage.getItem(mockSceneKey(docId))
    return raw ? (JSON.parse(raw) as Scene) : { elements: [] }
  }
  return request(`/api/documents/${encodeURIComponent(docId)}/scene`)
}

export async function putScene(docId: string, scene: Scene): Promise<void> {
  if (IS_MOCK) {
    localStorage.setItem(mockSceneKey(docId), JSON.stringify(scene))
    return
  }
  await request(`/api/documents/${encodeURIComponent(docId)}/scene`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(scene),
  })
}

export async function postChat(req: ChatRequest): Promise<TurnAccepted> {
  if (IS_MOCK) {
    const { mockPostChat } = await import('../stream/mockBackend')
    return mockPostChat(req)
  }
  return request('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
}

/** Proactive events: page dwell, finished handwriting, offer accepted or dismissed. */
export async function postEvent(event: MetisEvent): Promise<EventAccepted> {
  if (IS_MOCK) {
    const { mockPostEvent } = await import('../stream/mockBackend')
    return mockPostEvent(event)
  }
  return request('/api/events', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(event),
  })
}

/** Past decisions for the "Metis neden bunu yaptı?" panel. The backend keeps them in memory. */
export function getDecisions(docId: string): Promise<DecisionLogEntry[]> {
  if (IS_MOCK) return Promise.resolve([])
  return request(`/api/documents/${encodeURIComponent(docId)}/decisions`)
}
