import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { useCamera } from '../canvas/camera'
import { returnHome } from './follow'
import { EXCALIDRAW_LANG } from '../i18n'
import { RichText } from './RichText'
import { sendQuestion } from './sendQuestion'
import { useSpeechInput } from './speech'
import { useThreads, type Thread } from './threads'

/** One ask box: question/answer thread pinned to the canvas at `thread.anchor`. */
export function AskBox({ thread, left, top }: { thread: Thread; left: number; top: number }) {
  const { t, i18n } = useTranslation()
  const [draft, setDraft] = useState('')
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const listRef = useRef<HTMLDivElement>(null)
  const focusId = useThreads((s) => s.focusId)
  const { remove, setArchived, setCollapsed, setFocus, move } = useThreads.getState()

  const last = thread.messages[thread.messages.length - 1]
  const busy = last?.role === 'assistant' && (last.status === 'waiting' || last.status === 'streaming')

  // Voice: spoken words go into the draft after anything already typed; the question is sent
  // when the speaker goes quiet (or presses the mic again).
  const typedRef = useRef('')
  const joinTyped = (spoken: string) => [typedRef.current.trim(), spoken].filter(Boolean).join(' ')
  const speech = useSpeechInput({
    lang: EXCALIDRAW_LANG[i18n.language] ?? 'tr-TR',
    onText: (spoken) => setDraft(joinTyped(spoken)),
    onDone: (spoken) => {
      setDraft('')
      // the mic is off while an answer streams, so busy here means this question already went
      if (isThreadBusy(thread.id)) return
      void sendQuestion(thread.id, joinTyped(spoken))
    },
  })

  // opened by the voice shortcut: start listening as soon as the box is up
  // (next tick, so StrictMode's mount-unmount-mount in dev does not abort the recording)
  const startSpeech = speech.start
  useEffect(() => {
    if (useThreads.getState().voiceId !== thread.id) return
    const timer = window.setTimeout(() => {
      if (!useThreads.getState().takeVoice(thread.id)) return
      typedRef.current = ''
      startSpeech()
    })
    return () => window.clearTimeout(timer)
  }, [thread.id, startSpeech])

  function toggleMic() {
    if (speech.listening) {
      speech.stop()
      return
    }
    typedRef.current = draft
    speech.start()
    inputRef.current?.focus()
  }

  useEffect(() => {
    if (focusId === thread.id && !thread.collapsed) inputRef.current?.focus()
  }, [focusId, thread.id, thread.collapsed])

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight })
  }, [last?.text, thread.messages.length])

  function submit() {
    const text = draft.trim()
    if (!text || busy) return
    setDraft('')
    void sendQuestion(thread.id, text)
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === ' ' && e.shiftKey && (e.metaKey || e.ctrlKey) && speech.supported) {
      // the voice shortcut inside a box: talk in this box (again: stop and send)
      e.preventDefault()
      if (!busy || speech.listening) toggleMic()
    } else if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      submit()
    } else if (e.key === 'Escape') {
      if (speech.listening) {
        speech.cancel()
        setDraft(typedRef.current)
      } else if (thread.messages.length === 0 && !draft) remove(thread.id)
      else inputRef.current?.blur()
    }
  }

  const listeningRef = useRef(false)
  useEffect(() => {
    listeningRef.current = speech.listening
  }, [speech.listening])

  function onBlur() {
    // an empty box that loses focus was opened by accident
    setTimeout(() => {
      const t2 = useThreads.getState().threads[thread.id]
      if (t2 && t2.messages.length === 0 && !inputRef.current?.value && !listeningRef.current) remove(thread.id)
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
        {thread.home && (
          <button className="ask-return" title={t('ask.return_title')} onClick={() => returnHome(thread.id)}>
            ↩ {t('ask.return')}
          </button>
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
              {m.tool_label && <div className="ask-tool">{m.tool_label}</div>}
            </div>
          ))}
        </div>
      )}
      {speech.listening && <div className="ask-voice-hint">{t('ask.voice.listening')}</div>}
      {speech.error && !speech.listening && (
        <div className="ask-voice-error" role="alert">
          {t(`ask.voice.error.${speech.error}`)}
        </div>
      )}
      <div className="ask-input">
        <textarea
          ref={inputRef}
          rows={thread.messages.length ? 1 : 2}
          value={draft}
          placeholder={thread.messages.length ? t('ask.followup_placeholder') : t('ask.placeholder')}
          onChange={(e) => {
            if (speech.listening) speech.cancel() // typing takes over from the microphone
            speech.clearError()
            setDraft(e.target.value)
          }}
          onKeyDown={onKeyDown}
          onBlur={onBlur}
        />
        {speech.supported && (
          <button
            className={`mic-btn${speech.listening ? ' listening' : ''}`}
            // keep focus in the textarea: an empty box that loses focus closes itself
            onMouseDown={(e) => e.preventDefault()}
            onClick={toggleMic}
            disabled={busy && !speech.listening}
            title={speech.listening ? t('ask.voice.stop') : t('ask.voice.start')}
            aria-label={speech.listening ? t('ask.voice.stop') : t('ask.voice.start')}
            aria-pressed={speech.listening}
          >
            <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
              <path
                fill="currentColor"
                d="M12 14a3 3 0 0 0 3-3V5a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3Zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.93V21h2v-3.07A7 7 0 0 0 19 11h-2Z"
              />
            </svg>
          </button>
        )}
        <button className="send-btn" onClick={submit} disabled={busy || !draft.trim()}>
          {t('ask.send')}
        </button>
      </div>
    </div>
  )
}

/** True while the thread's last answer is still arriving (read fresh, not from a render closure). */
function isThreadBusy(threadId: string): boolean {
  const thread = useThreads.getState().threads[threadId]
  const last = thread?.messages[thread.messages.length - 1]
  return last?.role === 'assistant' && (last.status === 'waiting' || last.status === 'streaming')
}
