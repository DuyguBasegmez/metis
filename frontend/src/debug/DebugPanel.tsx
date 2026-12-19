import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { captureViewportPng } from '../canvas/viewport'
import { flushSave } from '../canvas/scene'
import { useMetis } from '../store'

// Developer-only panel (?debug or ?mock) to check phase 1 plumbing by eye.
export function DebugPanel() {
  const { t } = useTranslation()
  const info = useMetis((s) => s.viewportInfo)
  const lastSavedAt = useMetis((s) => s.lastSavedAt)
  const lastRequest = useMetis((s) => s.lastRequest)
  const [shot, setShot] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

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
