import { useEffect, type MouseEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { paneToScene, sceneToPane, useCamera } from '../canvas/camera'
import { useMetis } from '../store'
import { AskBox } from './AskBox'
import { returnHome } from './follow'
import { openAskBox } from './openAskBox'
import { speechSupported } from './speech'
import { useThreads } from './threads'

function isTyping(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null
  return !!el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.isContentEditable)
}

/** HTML layer over the canvas: ask boxes pinned to scene positions, and the click-to-place mode. */
export function AskLayer() {
  const { t } = useTranslation()
  const cam = useCamera()
  const threads = useThreads((s) => s.threads)
  const order = useThreads((s) => s.order)
  const placing = useThreads((s) => s.placing)
  const docReady = useMetis((s) => s.docStatus === 'ready')

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (!docReady) return
      if (e.key === 'Escape' && useThreads.getState().placing) {
        useThreads.getState().setPlacing(false)
        return
      }
      // Shift+Space asks in writing, Cmd+Shift+Space (Ctrl on Windows/Linux) by voice;
      // plain Space stays Excalidraw's pan key
      if (e.key !== ' ' || !e.shiftKey || e.altKey || isTyping(e.target)) return
      const voiceKey = e.metaKey || e.ctrlKey
      if (e.metaKey && e.ctrlKey) return
      e.preventDefault()
      e.stopPropagation()
      openAskBox(undefined, voiceKey && speechSupported)
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [docReady])

  // Place on click (after pointerup), not pointerdown: otherwise the overlay disappears
  // mid-click, the canvas receives the pointerup, steals focus and the empty box closes.
  function place(e: MouseEvent<HTMLDivElement>) {
    const rect = e.currentTarget.getBoundingClientRect()
    openAskBox(paneToScene({ x: e.clientX - rect.left, y: e.clientY - rect.top }, cam), useThreads.getState().placingVoice)
  }

  return (
    <div className="ask-layer">
      {placing && (
        <div className="ask-placing" onPointerDown={(e) => e.preventDefault()} onClick={place}>
          <span className="ask-placing-hint">{t('ask.placing_hint')}</span>
        </div>
      )}
      {order.map((id) => {
        const thread = threads[id]
        if (!thread || thread.archived) return null
        const p = sceneToPane(thread.anchor, cam)
        return <AskBox key={id} thread={thread} left={p.x} top={p.y} />
      })}
      {/* where a travelling box was asked: one click brings the view and the box back */}
      {order.map((id) => {
        const thread = threads[id]
        if (!thread?.home || thread.archived) return null
        const p = sceneToPane(thread.home.anchor, cam)
        return (
          <button
            key={`home-${id}`}
            className="ask-origin"
            style={{ left: p.x, top: p.y }}
            title={t('ask.origin_title')}
            onClick={() => returnHome(id)}
          >
            ?
          </button>
        )
      })}
    </div>
  )
}
