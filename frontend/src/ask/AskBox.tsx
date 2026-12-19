import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { useCamera } from '../canvas/camera'
import { QuizCard } from '../quiz/QuizCard'
import { RichText } from './RichText'
import { sendQuestion } from './sendQuestion'
import { useThreads, type Thread } from './threads'

/** One ask box: question/answer thread pinned to the canvas at `thread.anchor`. */
export function AskBox({ thread, left, top }: { thread: Thread; left: number; top: number }) {
  const { t } = useTranslation()
  const [draft, setDraft] = useState('')
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const listRef = useRef<HTMLDivElement>(null)
  const focusId = useThreads((s) => s.focusId)
  const { remove, setArchived, setCollapsed, setFocus, move } = useThreads.getState()

  const last = thread.messages[thread.messages.length - 1]
  const busy = last?.role === 'assistant' && (last.status === 'waiting' || last.status === 'streaming')

  useEffect(() => {
    if (focusId === thread.id && !thread.collapsed) inputRef.current?.focus()
  }, [focusId, thread.id, thread.collapsed])

  useEffect(() => {
    const list = listRef.current
    if (!list) return
    if (last?.quiz?.status === 'open') {
      // a new quiz: show it from its first question, not scrolled to the bottom
      const msg = list.lastElementChild as HTMLElement | null
      list.scrollTo({ top: msg ? msg.offsetTop - list.offsetTop - 8 : 0 })
    } else list.scrollTo({ top: list.scrollHeight })
  }, [last?.text, last?.quiz?.status, thread.messages.length])

  function submit() {
    const text = draft.trim()
    if (!text || busy) return
    setDraft('')
    void sendQuestion(thread.id, text)
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      submit()
    } else if (e.key === 'Escape') {
      if (thread.messages.length === 0 && !draft) remove(thread.id)
      else inputRef.current?.blur()
    }
  }

  function onBlur() {
    // an empty box that loses focus was opened by accident
    setTimeout(() => {
      const t2 = useThreads.getState().threads[thread.id]
      if (t2 && t2.messages.length === 0 && !inputRef.current?.value) remove(thread.id)
    }, 150)
  }

  // drag the box by its header; the anchor moves in scene units
  function startDrag(e: PointerEvent<HTMLDivElement>) {
    if ((e.target as HTMLElement).closest('button')) return
    e.preventDefault()
    const start = { x: e.clientX, y: e.clientY, anchor: thread.anchor }
    const zoom = useCamera.getState().zoom
    const onMove = (ev: globalThis.PointerEvent) =>
      move(thread.id, {
        x: start.anchor.x + (ev.clientX - start.x) / zoom,
        y: start.anchor.y + (ev.clientY - start.y) / zoom,
      })
    const onUp = () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
  }

  if (thread.collapsed) {
    return (
      <button
        className={`ask-bubble${busy ? ' busy' : ''}`}
        style={{ left, top }}
        title={thread.messages[0]?.text ?? ''}
        onClick={() => {
          setCollapsed(thread.id, false)
          setFocus(thread.id)
        }}
      >
        ?
      </button>
    )
  }

  return (
    <div className="ask-box" style={{ left, top }} onPointerDown={() => setFocus(thread.id)}>
      <div className="ask-header" onPointerDown={startDrag}>
        <span className="ask-title">{t('ask.title')}</span>
        {thread.selection_ids.length > 0 && (
          <span className="ask-attached" title={t('ask.attached_title')}>
            {t('ask.attached', { count: thread.selection_ids.length })}
          </span>
        )}
        <button className="icon-btn" title={t('ask.collapse')} onClick={() => setCollapsed(thread.id, true)}>
          –
        </button>
        <button
          className="icon-btn"
          title={t('ask.close')}
          onClick={() => (thread.messages.length ? setArchived(thread.id, true) : remove(thread.id))}
        >
          ×
        </button>
      </div>
      {thread.messages.length > 0 && (
        <div className="ask-messages" ref={listRef}>
          {thread.messages.map((m) => (
            <div key={m.id} className={`ask-msg ${m.role} ${m.status ?? ''}`}>
              {m.role === 'assistant' && m.status === 'waiting' && !m.text ? (
                <span className="muted">{t('ask.thinking')}</span>
              ) : (
                <RichText text={m.text} />
              )}
              {m.quiz && <QuizCard threadId={thread.id} messageId={m.id} card={m.quiz} />}
              {m.tool_label && <div className="ask-tool">{m.tool_label}</div>}
            </div>
          ))}
        </div>
      )}
      <div className="ask-input">
        <textarea
          ref={inputRef}
          rows={thread.messages.length ? 1 : 2}
          value={draft}
          placeholder={thread.messages.length ? t('ask.followup_placeholder') : t('ask.placeholder')}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKeyDown}
          onBlur={onBlur}
        />
        <button className="send-btn" onClick={submit} disabled={busy || !draft.trim()}>
          {t('ask.send')}
        </button>
      </div>
    </div>
  )
}
