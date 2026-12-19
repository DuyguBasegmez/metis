import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { captureViewportPng } from '../canvas/viewport'
import { flushSave } from '../canvas/scene'
import { DOC_ID } from '../config'
import { ApiError } from '../api/client'
import { resetDocumentMemory } from './resetMemory'
import { useMetis } from '../store'

// Developer-only panel (?debug or ?mock) to check phase 1 plumbing by eye.
export function DebugPanel() {
  const { t } = useTranslation()
  const info = useMetis((s) => s.viewportInfo)
  const lastSavedAt = useMetis((s) => s.lastSavedAt)
  const lastRequest = useMetis((s) => s.lastRequest)
  const [shot, setShot] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [eraseDrawings, setEraseDrawings] = useState(true)
  const [resetting, setResetting] = useState(false)
  const [resetError, setResetError] = useState<string | null>(null)

  async function reset() {
    if (!DOC_ID || !window.confirm(t('debug.reset_confirm'))) return
    setResetting(true)
    setResetError(null)
    try {
      await resetDocumentMemory(DOC_ID, eraseDrawings)
    } catch (e) {
      setResetError(e instanceof ApiError && e.status === 409 ? t('debug.reset_busy') : t('debug.reset_failed'))
      setResetting(false)
    }
  }

  async function capture() {
    setBusy(true)
    try {
      setShot(await captureViewportPng())
    } finally {
      setBusy(false)
    }
  }

  const v = info?.viewport
  return (
    <details className="debug-panel">
      <summary>{t('debug.title')}</summary>
      <dl>
        <dt>{t('debug.viewport')}</dt>
        <dd>{v ? `x ${v.x}, y ${v.y}, ${v.width} × ${v.height}` : '—'}</dd>
        <dt>{t('debug.visible_pages')}</dt>
        <dd>{info?.visible_pages.join(', ') || '—'}</dd>
        <dt>{t('debug.selected')}</dt>
        <dd>{info?.selected_count ?? 0}</dd>
        <dt>{t('debug.elements_nearby')}</dt>
        <dd>{info?.nearby_count ?? 0}</dd>
      </dl>
      <small>
        {lastSavedAt ? t('debug.last_saved', { time: lastSavedAt.toLocaleTimeString('tr-TR') }) : t('debug.never_saved')}
      </small>
      <div className="debug-actions">
        <button onClick={capture} disabled={busy}>
          {busy ? t('debug.capturing') : t('debug.capture')}
        </button>
        <button onClick={() => void flushSave()}>{t('debug.save_now')}</button>
      </div>
      <div className="debug-reset">
        <div className="muted">{t('debug.reset_title')}</div>
        <label className="small">
          <input type="checkbox" checked={eraseDrawings} onChange={(e) => setEraseDrawings(e.target.checked)} />{' '}
          {t('debug.reset_drawings')}
        </label>
        <button className="debug-danger" onClick={() => void reset()} disabled={resetting}>
          {resetting ? t('debug.resetting') : t('debug.reset')}
        </button>
        {resetError && <div className="small debug-error">{resetError}</div>}
      </div>
      {shot && <img className="debug-shot" src={`data:image/png;base64,${shot}`} alt="" />}
      {lastRequest && (
        <>
          <div className="muted">{t('debug.last_request')}</div>
          <pre className="debug-json">
            {JSON.stringify(
              {
                ...lastRequest,
                viewport_png: lastRequest.viewport_png
                  ? `<${Math.round((lastRequest.viewport_png.length * 3) / 4 / 1024)} KB png>`
                  : null,
              },
              null,
              1,
            )}
          </pre>
        </>
      )}
    </details>
  )
}
