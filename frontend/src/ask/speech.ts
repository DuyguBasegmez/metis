import { useCallback, useEffect, useRef, useState } from 'react'

/**
 * Voice input for the ask box: the browser's Web Speech API (Chrome, Edge, Safari).
 * No backend, no API key. Firefox has no SpeechRecognition: `supported` is false there
 * and the mic button is not shown.
 *
 * One recording = one question. We keep `continuous` on so a short pause mid-sentence
 * does not end the question, and stop ourselves after SILENCE_MS without new speech.
 */

/** Silence after the last heard word that ends the question. */
const SILENCE_MS = 2000
/** Silence before anything was heard: give up (the browser's own no-speech is slower). */
const NO_SPEECH_MS = 8000
/** Hard cap on one recording. */
const MAX_MS = 60_000

// Minimal typings: SpeechRecognition is not in TypeScript's DOM lib.
interface RecognitionAlternative {
  transcript: string
}
interface RecognitionResult {
  readonly isFinal: boolean
  readonly length: number
  [index: number]: RecognitionAlternative
}
interface RecognitionEvent {
  readonly results: { readonly length: number; [index: number]: RecognitionResult }
}
interface RecognitionErrorEvent {
  readonly error: string
}
interface Recognition {
  lang: string
  continuous: boolean
  interimResults: boolean
  maxAlternatives: number
  onresult: ((e: RecognitionEvent) => void) | null
  onerror: ((e: RecognitionErrorEvent) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
  abort(): void
}
type RecognitionCtor = new () => Recognition

function getCtor(): RecognitionCtor | null {
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null
}

export const speechSupported = typeof window !== 'undefined' && getCtor() !== null

/** Error codes we show to the user; anything else is reported as 'other'. */
export type SpeechError = 'not-allowed' | 'no-speech' | 'network' | 'audio-capture' | 'other'

function toError(code: string): SpeechError | null {
  if (code === 'aborted') return null // our own abort (Esc, unmount)
  if (code === 'not-allowed' || code === 'service-not-allowed') return 'not-allowed'
  if (code === 'no-speech' || code === 'network' || code === 'audio-capture') return code
  return 'other'
}

interface Options {
  /** BCP-47 language, e.g. 'tr-TR'. */
  lang: string
  /** Live text while speaking (final + interim words so far). */
  onText: (text: string) => void
  /** The recording ended normally with this (non-empty) text. Not called on cancel, error or silence. */
  onDone: (text: string) => void
}

export function useSpeechInput({ lang, onText, onDone }: Options) {
  const [listening, setListening] = useState(false)
  const [error, setError] = useState<SpeechError | null>(null)
  const recRef = useRef<Recognition | null>(null)
  const textRef = useRef('')
  const cancelledRef = useRef(false)
  const failedRef = useRef(false)
  const timers = useRef<{ silence?: number; max?: number }>({})
  // keep the latest callbacks without restarting recognition when they change
  const cb = useRef({ onText, onDone })
  useEffect(() => {
    cb.current = { onText, onDone }
  })

  const clearTimers = () => {
    window.clearTimeout(timers.current.silence)
    window.clearTimeout(timers.current.max)
  }

  const stop = useCallback(() => recRef.current?.stop(), [])

  const cancel = useCallback(() => {
    cancelledRef.current = true
    recRef.current?.abort()
  }, [])

  const start = useCallback(() => {
    const Ctor = getCtor()
    if (!Ctor || recRef.current) return
    const rec = new Ctor()
    rec.lang = lang
    rec.continuous = true
    rec.interimResults = true
    rec.maxAlternatives = 1
    textRef.current = ''
    cancelledRef.current = false
    failedRef.current = false

    const armSilence = (ms: number) => {
      window.clearTimeout(timers.current.silence)
      timers.current.silence = window.setTimeout(() => rec.stop(), ms)
    }

    rec.onresult = (e) => {
      // Chrome can deliver a last result after onend: the question is already sent, ignore it.
      if (recRef.current !== rec) return
      // Rebuild from all results each time: Safari re-sends earlier results in continuous mode.
      let text = ''
      for (let i = 0; i < e.results.length; i++) text += e.results[i][0]?.transcript ?? ''
      textRef.current = text.replace(/\s+/g, ' ').trim()
      cb.current.onText(textRef.current)
      armSilence(SILENCE_MS)
    }
    rec.onerror = (e) => {
      if (recRef.current !== rec) return
      const err = toError(e.error)
      if (!err) return
      failedRef.current = true
      setError(err)
    }
    rec.onend = () => {
      // handle each recording's end once, even if the browser reports it twice
      if (recRef.current !== rec) return
      clearTimers()
      recRef.current = null
      setListening(false)
      if (cancelledRef.current || failedRef.current) return
      if (textRef.current) cb.current.onDone(textRef.current)
      else setError('no-speech')
    }

    try {
      rec.start()
    } catch {
      setError('other')
      return
    }
    recRef.current = rec
    setError(null)
    setListening(true)
    armSilence(NO_SPEECH_MS)
    timers.current.max = window.setTimeout(() => rec.stop(), MAX_MS)
  }, [lang])

  // closing the box mid-recording must release the microphone
  useEffect(
    () => () => {
      clearTimers()
      cancelledRef.current = true
      recRef.current?.abort()
    },
    [],
  )

  return { supported: speechSupported, listening, error, start, stop, cancel, clearError: () => setError(null) }
}
