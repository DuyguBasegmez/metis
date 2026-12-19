import { Excalidraw } from '@excalidraw/excalidraw'
import '@excalidraw/excalidraw/index.css'
import type { ExcalidrawElement } from '@excalidraw/excalidraw/element/types'
import type { AppState } from '@excalidraw/excalidraw/types'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { openAskBox } from '../ask/openAskBox'
import { useThreads } from '../ask/threads'
import { useAuth } from '../auth/session'
import { EXCALIDRAW_LANG } from '../i18n'
import { IS_MOCK } from '../config'
import type { ExportProgress } from '../export/exportPdf'
import { onCanvasChange } from '../proactive/watchers'
import { useMetis } from '../store'
import { useCamera } from './camera'
import { getExcalidrawApi, setExcalidrawApi } from './excalidrawApi'
import { flushSave, scheduleSave } from './scene'
import { getElementsSummary, getSelectedIds, getViewportRect, getVisiblePages } from './viewport'

const VIEWPORT_INFO_THROTTLE_MS = 300

function TopRightButtons() {
  const { t } = useTranslation()
  const sidePanel = useMetis((s) => s.sidePanel)
  const unseen = useMetis((s) => s.decisions.length - s.decisionsSeen)
  const toggle = (panel: 'history' | 'decisions' | 'topics') => useMetis.getState().setSidePanel(sidePanel === panel ? null : panel)
  const placing = useThreads((s) => s.placing)
  return (
    <div className="canvas-actions">
      <button
        className={`canvas-action primary${placing ? ' active' : ''}`}
        title={t('ask.button_title')}
        onClick={() => {
          if (useThreads.getState().placing) useThreads.getState().setPlacing(false)
          else if (getSelected().length) openAskBox()
          else useThreads.getState().setPlacing(true)  // click-to-place; the click attaches nearby marks
        }}
      >
        {t('ask.button')} {!sidePanel && <kbd>{t('ask.shortcut')}</kbd>}
      </button>
      <div className="canvas-action-group" role="group" aria-label={t('app.panels_label')}>
        <button
          aria-pressed={sidePanel === 'history'}
          className={`canvas-action${sidePanel === 'history' ? ' active' : ''}`}
          onClick={() => toggle('history')}
        >
          {t('history.button')}
        </button>
        <button
          aria-pressed={sidePanel === 'decisions'}
          className={`canvas-action${sidePanel === 'decisions' ? ' active' : ''}`}
          title={t('decisions.button_title')}
          onClick={() => toggle('decisions')}
        >
          {t('decisions.button')}
          {unseen > 0 && sidePanel !== 'decisions' && <span className="count-badge">{unseen}</span>}
        </button>
        <button
          aria-pressed={sidePanel === 'topics'}
          className={`canvas-action${sidePanel === 'topics' ? ' active' : ''}`}
          title={t('topics.button_title')}
          onClick={() => toggle('topics')}
        >
          {t('topics.button')}
        </button>
      </div>
      <MoreMenu />
    </div>
  )
}

/**
 * Rarely used actions (documents, PDF export, sign out) behind one button, so the bar keeps the
 * primary action and the panels. The menu stays mounted while closed: an export in progress keeps
 * its state. Closes on Escape (focus back to the button) and on a click outside.
 */
function MoreMenu() {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open) return
    const onDown = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.stopPropagation()
      setOpen(false)
      button.current?.focus()
    }
    window.addEventListener('pointerdown', onDown, true)
    window.addEventListener('keydown', onKey, true)
    root.current?.querySelector<HTMLElement>('[role="menuitem"]:not(:disabled)')?.focus()
    return () => {
      window.removeEventListener('pointerdown', onDown, true)
      window.removeEventListener('keydown', onKey, true)
    }
  }, [open])

  return (
    <div className="more-menu" ref={root}>
      <button
        ref={button}
        className={`canvas-action more-trigger${open ? ' active' : ''}`}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={t('app.more')}
        title={t('app.more')}
        onClick={() => setOpen((v) => !v)}
      >
        <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden>
          <circle cx="5" cy="12" r="2" fill="currentColor" />
          <circle cx="12" cy="12" r="2" fill="currentColor" />
          <circle cx="19" cy="12" r="2" fill="currentColor" />
        </svg>
      </button>
      <div className="more-popover" role="menu" hidden={!open}>
        {!IS_MOCK && (
          <a className="more-item" role="menuitem" href={window.location.pathname} title={t('app.documents_button_title')}>
            {t('app.documents_button')}
          </a>
        )}
        <ExportPdfButton />
        {!IS_MOCK && (
          <>
            <hr className="more-sep" />
            <SignOutButton />
          </>
        )}
      </div>
    </div>
  )
}

/** Downloads the document with everything drawn on it as a PDF. */
function ExportPdfButton() {
  const { t } = useTranslation()
  const doc = useMetis((s) => s.document)
  const ready = useMetis((s) => s.docStatus === 'ready')
  const [progress, setProgress] = useState<ExportProgress | null>(null)
  const [failed, setFailed] = useState(false)
  return (
    <button
      role="menuitem"
      className={`more-item${failed ? ' error' : ''}`}
      disabled={!ready || !doc || progress !== null}
      title={failed ? t('export.failed') : t('export.button_title')}
      onClick={async () => {
        if (!doc) return
        setFailed(false)
        setProgress({ done: 0, total: doc.pages.length })
        try {
          const { exportPdf } = await import('../export/exportPdf')
          await exportPdf(doc.title, setProgress)
        } catch (e) {
          console.warn('[metis] PDF export failed', e)
          setFailed(true)
        } finally {
          setProgress(null)
        }
      }}
    >
      {progress ? t('export.progress', progress) : failed ? t('export.failed_short') : t('export.button')}
    </button>
  )
}

/** Saves the board first (after logout every save is a 401), then ends the session. */
function SignOutButton() {
  const { t } = useTranslation()
  const email = useAuth((s) => s.user?.email)
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)
  return (
    <button
      role="menuitem"
      className={`more-item${failed ? ' error' : ''}`}
      disabled={busy}
      title={failed ? t('auth.errors.signout_failed') : t('app.signout_button_title', { email: email ?? '' })}
      onClick={async () => {
        setBusy(true)
        setFailed(false)
        try {
          await flushSave()
        } catch (e) {
          console.warn('[metis] scene not saved before sign out', (e as Error).message)
        }
        if (!(await useAuth.getState().signOut())) {
          setBusy(false)
          setFailed(true)
        }
      }}
    >
      {failed ? t('app.signout_failed_short') : t('auth.signout')}
      {email && !failed && <span className="more-item-sub">{email}</span>}
    </button>
  )
}

function getSelected(): string[] {
  const api = getExcalidrawApi()
  return api ? getSelectedIds(api.getAppState()) : []
}

// Owner: A. PDF pages (locked images), user ink and AI drawings all live on this one canvas.
// Coordinate rules: SCOPE-v2.md section 4.1.
export function Canvas() {
  const { i18n } = useTranslation()
  const lastInfoAt = useRef(0)

  function handleChange(elements: readonly ExcalidrawElement[], appState: AppState) {
    scheduleSave()
    onCanvasChange(elements)

    const cam = useCamera.getState()
    if (cam.scrollX !== appState.scrollX || cam.scrollY !== appState.scrollY || cam.zoom !== appState.zoom.value) {
      cam.set(appState.scrollX, appState.scrollY, appState.zoom.value)
    }

    const now = performance.now()
    if (now - lastInfoAt.current < VIEWPORT_INFO_THROTTLE_MS) return
    lastInfoAt.current = now
    const doc = useMetis.getState().document
    if (!doc) return
    const viewport = getViewportRect(appState)
    useMetis.getState().setViewportInfo({
      viewport,
      visible_pages: getVisiblePages(doc, viewport),
      selected_count: getSelectedIds(appState).length,
      nearby_count: getElementsSummary(elements, viewport).length,
    })
  }

  return (
    <div style={{ position: 'absolute', inset: 0 }}>
      <Excalidraw
        excalidrawAPI={setExcalidrawApi}
        onChange={handleChange}
        onScrollChange={(x, y, zoom) => useCamera.getState().set(x, y, zoom.value)}
        onPointerUpdate={({ pointer }) => useCamera.getState().setPointer({ x: pointer.x, y: pointer.y })}
        renderTopRightUI={() => <TopRightButtons />}
        langCode={EXCALIDRAW_LANG[i18n.language] ?? 'en'}
        initialData={{ appState: { viewBackgroundColor: '#f4f3ef', currentItemStrokeWidth: 1 } }}
      />
    </div>
  )
}
