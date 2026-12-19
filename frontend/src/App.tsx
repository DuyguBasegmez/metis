import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { getDocument, getHealth } from './api/client'
import { AskLayer } from './ask/AskLayer'
import { useThreads } from './ask/threads'
import { Canvas } from './canvas/Canvas'
import { openDocument } from './canvas/scene'
import { HistoryPanel } from './chat/HistoryPanel'
import { DOC_ID, IS_MOCK, SHOW_DEBUG } from './config'
import { DebugPanel } from './debug/DebugPanel'
import { DocumentPicker } from './picker/DocumentPicker'
import { useMetis } from './store'
import { startCommandPlayer } from './commands/player'
import { connectStream } from './stream/connection'
import { OfferLayer } from './proactive/OfferLayer'
import { startOffers } from './proactive/offers'
import { startProactive } from './proactive/watchers'

// React StrictMode runs effects twice in dev; the document must only be opened once.
let documentRequested = false

export default function App() {
  const { t } = useTranslation()
  const [backendOk, setBackendOk] = useState<boolean | null>(null)
  const docStatus = useMetis((s) => s.docStatus)
  const docError = useMetis((s) => s.docError)
  const historyOpen = useMetis((s) => s.historyOpen)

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
        startCommandPlayer()
        startOffers()
        connectStream(doc.id)
        setDocument(doc)
        startProactive(doc)
        document.title = `${doc.title} · Metis`
      })
      .catch((e: Error) => setDocError(e.message))
  }, [])

  if (!DOC_ID) return <DocumentPicker />

  return (
    <div className={`app${historyOpen ? ' with-history' : ''}`}>
      <div className="canvas-pane">
        <Canvas />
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
      {historyOpen && <HistoryPanel />}
    </div>
  )
}
