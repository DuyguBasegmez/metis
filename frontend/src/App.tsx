import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { getDecisions, getDocument, getHealth } from './api/client'
import { AuthScreen } from './auth/AuthScreen'
import { useAuth } from './auth/session'
import { AskLayer } from './ask/AskLayer'
import { useThreads } from './ask/threads'
import { Canvas } from './canvas/Canvas'
import { openDocument } from './canvas/scene'
import { HistoryPanel } from './chat/HistoryPanel'
import { DecisionPanel } from './decisions/DecisionPanel'
import { DOC_ID, IS_MOCK, SHOW_DEBUG } from './config'
import { DebugPanel } from './debug/DebugPanel'
import { TopicsPanel } from './topics/TopicsPanel'
import { DocumentPicker } from './picker/DocumentPicker'
import { useMetis } from './store'
import { startCommandPlayer } from './commands/player'
import { connectStream } from './stream/connection'
import { OfferLayer } from './proactive/OfferLayer'
import { startOffers } from './proactive/offers'
import { startProactive } from './proactive/watchers'
import { QuizLayer } from './quiz/QuizLayer'
import { useQuizzes } from './quiz/quizzes'
import { startQuiz } from './quiz/startQuiz'

// React StrictMode runs effects twice in dev; the document must only be opened once.
let documentRequested = false

/** Nothing but the mock mode works without an account: sign in first, then the picker or a document. */
export default function App() {
  const { t } = useTranslation()
  const status = useAuth((s) => s.status)

  useEffect(() => {
    if (!IS_MOCK) useAuth.getState().check()
  }, [])

  if (IS_MOCK) return <Workspace />
  if (status === 'checking') {
    return (
      <div className="auth-checking">
        <span className="spinner" aria-hidden />
      </div>
    )
  }
  if (status === 'error') {
    return (
      <div className="auth-checking">
        <p className="picker-error">{t('app.backend_down')}</p>
        <button className="link-button" onClick={() => window.location.reload()}>
          {t('auth.retry')}
        </button>
      </div>
    )
  }
  if (status === 'signed_out') return <AuthScreen />
  return <Workspace />
}

function Workspace() {
  const { t } = useTranslation()
  const [backendOk, setBackendOk] = useState<boolean | null>(null)
  const docStatus = useMetis((s) => s.docStatus)
  const docError = useMetis((s) => s.docError)
  const sidePanel = useMetis((s) => s.sidePanel)

  useEffect(() => {
    getHealth()
      .then(() => setBackendOk(true))
      .catch(() => setBackendOk(false))
  }, [])

  useEffect(() => {
    if (!DOC_ID || documentRequested) return
    documentRequested = true
    const { setDocLoading, setDocument, setDocError } = useMetis.getState()
    setDocLoading()
    getDocument(DOC_ID)
      .then(async (doc) => {
        await openDocument(doc)
        useThreads.getState().load(doc.id)
        useQuizzes.getState().load(doc.id)
        startCommandPlayer()
        startOffers()
        startQuiz()
        connectStream(doc.id)
        setDocument(doc)
        startProactive(doc)
        getDecisions(doc.id)
          .then((list) => useMetis.getState().setDecisions(list))
          .catch((e: Error) => console.warn('[metis] decisions not loaded', e.message))
        document.title = `${doc.title} · Metis`
      })
      .catch((e: Error) => setDocError(e.message))
  }, [])

  if (!DOC_ID) return <DocumentPicker />

  return (
    <div className={`app${sidePanel ? ' with-history' : ''}`}>
      <div className="canvas-pane">
        <Canvas />
        <QuizLayer />
        <OfferLayer />
        <AskLayer />
        {docStatus === 'loading' && <div className="canvas-overlay">{t('document.loading')}</div>}
        {docStatus === 'error' && (
          <div className="canvas-overlay error">{t('document.load_error', { message: docError })}</div>
        )}
        <div className="status-strip">
          {IS_MOCK && <span className="badge">{t('app.mock_badge')}</span>}
          {backendOk === false && <span className="badge error">{t('app.backend_down')}</span>}
        </div>
        {SHOW_DEBUG && <DebugPanel />}
      </div>
      {sidePanel === 'history' && <HistoryPanel />}
      {sidePanel === 'decisions' && <DecisionPanel />}
      {sidePanel === 'topics' && <TopicsPanel />}
    </div>
  )
}
