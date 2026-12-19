// Thin wrappers around the backend API (SCOPE-v2.md section 4.3).
// In mock mode the same functions read public/mock and localStorage instead.
import type {
  AuthRequest, ChatRequest, DecisionLogEntry, Document, DocumentSummary, EventAccepted, LearnerModel, MetisEvent, QuizAnswers, QuizResult,
  Scene, TurnAccepted, User,
} from '../contracts'
import { IS_MOCK } from '../config'

/** A failed API call. `status` is the HTTP status, 0 when the server could not be reached. */
export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

let onUnauthorized: (() => void) | null = null

/** Called when an API call answers 401 (session missing or expired), except for the auth calls themselves. */
export function setUnauthorizedHandler(handler: () => void): void {
  onUnauthorized = handler
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    // Same origin: the HttpOnly session cookie goes along by itself.
    res = await fetch(url, { credentials: 'same-origin', ...init })
  } catch (e) {
    throw new ApiError(0, (e as Error).message)
  }
  if (res.status === 401 && !url.startsWith('/api/auth/')) onUnauthorized?.()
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
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

const jsonPost = (body: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

/** The signed-in user, or null when there is no valid session. */
export async function getMe(): Promise<User | null> {
  try {
    return await request<User>('/api/auth/me')
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) return null
    throw e
  }
}

export function signUp(body: AuthRequest): Promise<User> {
  return request('/api/auth/signup', jsonPost(body))
}

export function signIn(body: AuthRequest): Promise<User> {
  return request('/api/auth/login', jsonPost(body))
}

export function signOut(): Promise<void> {
  return request('/api/auth/logout', { method: 'POST' })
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

/** What Metis knows about the student on this document: topics, weakest first, with their evidence. */
export async function getLearnerModel(docId: string): Promise<LearnerModel> {
  if (IS_MOCK) {
    const { mockLearnerModel } = await import('../stream/mockBackend')
    return mockLearnerModel()
  }
  return request(`/api/documents/${encodeURIComponent(docId)}/learner-model`)
}

/** Dev tool: Metis forgets this document (history, decisions, learner model, quizzes, checks). */
export function resetMemory(docId: string): Promise<{ ok: boolean; deleted: Record<string, number> }> {
  if (IS_MOCK) return Promise.resolve({ ok: true, deleted: {} })
  return request(`/api/documents/${encodeURIComponent(docId)}/reset-memory`, { method: 'POST' })
}

/** Grades a quiz. The answer key stays on the server; Metis may follow up with a turn (cause "quiz"). */
export async function submitQuizAnswers(quizId: string, body: QuizAnswers): Promise<QuizResult> {
  if (IS_MOCK) {
    const { mockGradeQuiz } = await import('../stream/mockBackend')
    return mockGradeQuiz(quizId, body)
  }
  return request(`/api/quizzes/${encodeURIComponent(quizId)}/answers`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

/** Past decisions for the "Metis neden bunu yaptı?" panel. The backend keeps them in memory. */
export function getDecisions(docId: string): Promise<DecisionLogEntry[]> {
  if (IS_MOCK) return Promise.resolve([])
  return request(`/api/documents/${encodeURIComponent(docId)}/decisions`)
}
