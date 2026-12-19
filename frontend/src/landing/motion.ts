import { useEffect, useMemo, useRef, useState, type RefObject } from 'react'

// Motion helpers for the landing page. Every animation here starts only when its section is on
// screen, and a reader who asked the system for less motion gets the end state right away.

/** True if the reader asked for reduced motion (read once: the page does not need to follow a change live). */
export function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
}

/**
 * True once the element has come into view (and, with `repeat`, false again when it leaves).
 * Without IntersectionObserver everything counts as in view.
 */
export function useInView<T extends Element>(options: { threshold?: number; repeat?: boolean } = {}): [RefObject<T | null>, boolean] {
  const { threshold = 0.25, repeat = false } = options
  const ref = useRef<T>(null)
  const [inView, setInView] = useState(() => typeof IntersectionObserver === 'undefined')

  useEffect(() => {
    const el = ref.current
    if (!el || typeof IntersectionObserver === 'undefined') return
    const io = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setInView(true)
          if (!repeat) io.disconnect()
        } else if (repeat) setInView(false)
      },
      { threshold },
    )
    io.observe(el)
    return () => io.disconnect()
  }, [threshold, repeat])

  return [ref, inView]
}

/**
 * Types each phrase, holds it, deletes it and goes on to the next, forever.
 * With reduced motion it shows the first phrase, whole and still.
 */
export function useTypewriter(phrases: string[], { type = 55, erase = 28, hold = 1700 } = {}): string {
  const reduced = prefersReducedMotion()
  const [text, setText] = useState(reduced ? (phrases[0] ?? '') : '')
  // by content, not by array identity: a new array with the same phrases does not restart the loop
  const key = phrases.join('\u0000')
  const list = useMemo(() => (key ? key.split('\u0000') : []), [key])

  useEffect(() => {
    if (reduced || list.length === 0) return
    let i = 0
    let n = 0
    let deleting = false
    let timer: ReturnType<typeof setTimeout>
    const tick = () => {
      const phrase = [...list[i]] // code points, so "ğ" and "ı" are never cut in half
      if (!deleting) {
        n++
        setText(phrase.slice(0, n).join(''))
        if (n >= phrase.length) {
          deleting = true
          timer = setTimeout(tick, hold)
          return
        }
        timer = setTimeout(tick, type)
      } else {
        n--
        setText(phrase.slice(0, n).join(''))
        if (n <= 0) {
          deleting = false
          i = (i + 1) % list.length
          timer = setTimeout(tick, 350)
          return
        }
        timer = setTimeout(tick, erase)
      }
    }
    timer = setTimeout(tick, 900)
    return () => clearTimeout(timer)
  }, [list, reduced, type, erase, hold])

  return text
}
