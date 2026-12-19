import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { getDocument, getHealth } from './api/client'
import { Canvas } from './canvas/Canvas'
import { openDocument } from './canvas/scene'
import { ChatPanel } from './chat/ChatPanel'
import { DOC_ID, IS_MOCK, SHOW_DEBUG } from './config'
import { DebugPanel } from './debug/DebugPanel'
import { useMetis } from './store'

// React StrictMode runs effects twice in dev; the document must only be opened once.
let documentRequested = false

export default function App() {
  const { t } = useTranslation()
  const [backendOk, setBackendOk] = useState<boolean | null>(null)
  const docStatus = useMetis((s) => s.docStatus)
  const docError = useMetis((s) => s.docError)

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
        setDocument(doc)
      })
      .catch((e: Error) => setDocError(e.message))
  }, [])

  return (
    <div className="app">
      <div className="canvas-pane">
        <Canvas />
        {docStatus === 'loading' && <div className="canvas-overlay">{t('document.loading')}</div>}
        {docStatus === 'error' && (
          <div className="canvas-overlay error">{t('document.load_error', { message: docError })}</div>
        )}
        {!DOC_ID && <div className="canvas-overlay">{t('document.none_selected')}</div>}
      </div>
      <aside className="side-pane">
        <header className="side-header">
          <h2>{t('app.title')}</h2>
          {IS_MOCK && <span className="badge">{t('app.mock_badge')}</span>}
        </header>
        <small className="muted">
          {backendOk === null ? t('app.backend_checking') : backendOk ? t('app.backend_ok') : t('app.backend_down')}
        </small>
        <ChatPanel />
        {SHOW_DEBUG && <DebugPanel />}
      </aside>
    </div>
  )
}
