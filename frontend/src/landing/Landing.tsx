import { useEffect, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { HeroScene } from '../auth/HeroScene'
import '../auth/landing.css'
import './landing-page.css'
import { prefersReducedMotion, useInView, useTypewriter } from './motion'

// The page a signed-out visitor sees first: what Metis is, told like an ad, with the way in.
// "Ücretsiz başla" and "Giriş yap" go to the sign-in screen (#kayit / #giris, see App.tsx);
// "Hesap açmadan dene" opens the mock mode, which needs no account.
// Everything here is decorative motion over plain text: with reduced motion it all stands still.

type Step = { title: string; body: string }

/** Opens the sign-up or sign-in screen (App.tsx follows the hash, so Back comes back here). */
function goAuth(mode: 'signup' | 'signin') {
  window.location.hash = mode === 'signup' ? 'kayit' : 'giris'
}

function scrollToId(id: string) {
  document.getElementById(id)?.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'start' })
}

/** Fades its children in the first time they scroll into view. */
function Reveal({ children, className = '', delay = 0, as: Tag = 'div' }: {
  children: ReactNode
  className?: string
  delay?: number
  as?: 'div' | 'li' | 'section' | 'header'
}) {
  const [ref, inView] = useInView<HTMLElement>({ threshold: 0.15 })
  return (
    <Tag
      ref={ref as never}
      className={`lp-reveal${inView ? ' in' : ''} ${className}`}
      style={delay ? { transitionDelay: `${delay}ms` } : undefined}
    >
      {children}
    </Tag>
  )
}

export function Landing() {
  const { t } = useTranslation()
  const [scrolled, setScrolled] = useState(false)

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 24)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  return (
    <div className="lp">
      <Nav scrolled={scrolled} />
      <Hero />
      <Problem />
      <How />
      <Demo />
      <Features />
      <Trust />
      <FinalCta />
      <footer className="lp-footer">
        <span className="lp-footer-brand">
          <span className="lp-logo small" aria-hidden>
            M
          </span>
          {t('app.title')}
        </span>
        <span>{t('landing.page.footer')}</span>
      </footer>
    </div>
  )
}

// ---------------------------------------------------------------- nav

function Nav({ scrolled }: { scrolled: boolean }) {
  const { t } = useTranslation()
  return (
    <header className={`lp-nav${scrolled ? ' solid' : ''}`}>
      <div className="lp-nav-inner">
        <button className="lp-brand" onClick={() => window.scrollTo({ top: 0, behavior: prefersReducedMotion() ? 'auto' : 'smooth' })}>
          <span className="lp-logo" aria-hidden>
            M
          </span>
          <span className="lp-brand-name">{t('app.title')}</span>
        </button>
        <nav className="lp-nav-links" aria-label={t('landing.page.nav.menu')}>
          <button onClick={() => scrollToId('nasil')}>{t('landing.page.nav.how')}</button>
          <button onClick={() => scrollToId('ozellikler')}>{t('landing.page.nav.features')}</button>
          <button onClick={() => scrollToId('guven')}>{t('landing.page.nav.trust')}</button>
        </nav>
        <div className="lp-nav-actions">
          <button className="lp-btn ghost" onClick={() => goAuth('signin')}>
            {t('landing.page.nav.signin')}
          </button>
          <button className="lp-btn primary" onClick={() => goAuth('signup')}>
            {t('landing.page.nav.start')}
          </button>
        </div>
      </div>
    </header>
  )
}

// ---------------------------------------------------------------- hero

function Hero() {
  const { t } = useTranslation()
  const phrases = t('landing.page.hero.typed', { returnObjects: true }) as string[]
  const typed = useTypewriter(phrases)
  return (
    <section className="lp-hero">
      <span className="auth-blob b1" aria-hidden />
      <span className="auth-blob b2" aria-hidden />
      <span className="auth-blob b3" aria-hidden />
      <div className="lp-hero-inner">
        <div className="lp-hero-copy">
          <span className="lp-eyebrow">
            <span className="lp-eyebrow-dot" aria-hidden />
            {t('landing.page.hero.eyebrow')}
          </span>
          <h1>
            {t('landing.headline_1')} <em>{t('landing.headline_2')}</em>
          </h1>
          <p className="lp-typed">
            {t('landing.page.hero.typed_prefix')}{' '}
            {/* screen readers get the phrases once, not letter by letter */}
            <span className="lp-typed-word" aria-hidden>
              {typed}
              <span className="lp-caret" />
            </span>
            <span className="lp-sr">{phrases.join(' ')}</span>
          </p>
          <p className="lp-hero-sub">{t('landing.sub')}</p>
          <div className="lp-hero-ctas">
            <button className="lp-btn light big" onClick={() => goAuth('signup')}>
              {t('landing.page.hero.cta')}
              <Arrow />
            </button>
            <a className="lp-btn outline-light big" href="?mock">
              {t('landing.page.hero.try')}
            </a>
          </div>
          <p className="lp-hero-note">{t('landing.page.hero.note')}</p>
        </div>
        <div className="lp-hero-art">
          <HeroScene />
        </div>
      </div>
      <button className="lp-scroll-cue" onClick={() => scrollToId('sorun')} aria-label={t('landing.page.nav.how')}>
        <span />
      </button>
    </section>
  )
}

function Arrow() {
  return (
    <svg className="lp-arrow" viewBox="0 0 20 20" width="18" height="18" aria-hidden>
      <path d="M4 10h11M11 5l5 5-5 5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

// ---------------------------------------------------------------- problem

function Problem() {
  const { t } = useTranslation()
  const old = t('landing.page.problem.old', { returnObjects: true }) as string[]
  const [ref, inView] = useInView<HTMLDivElement>({ threshold: 0.35 })
  return (
    <section className="lp-section lp-problem" id="sorun">
      <div ref={ref} className={`lp-problem-inner${inView ? ' play' : ''}`}>
        <h2>{t('landing.page.problem.title')}</h2>
        <p className="lp-section-sub">{t('landing.page.problem.sub')}</p>
        <ol className="lp-old-steps">
          {old.map((s, i) => (
            <li key={s} style={{ ['--i' as string]: i }}>
              <span className="lp-old-n">{i + 1}</span>
              {/* the inner span stays inline, so a wrapped step is crossed out on every line */}
              <span>
                <span className="lp-old-text">{s}</span>
              </span>
            </li>
          ))}
        </ol>
        <div className="lp-new" style={{ ['--i' as string]: old.length }}>
          <span className="lp-new-label">{t('landing.page.problem.new_label')}</span>
          <p>{t('landing.page.problem.new')}</p>
        </div>
      </div>
    </section>
  )
}

// ---------------------------------------------------------------- how it works

function How() {
  const { t } = useTranslation()
  const steps = t('landing.page.how.steps', { returnObjects: true }) as Step[]
  return (
    <section className="lp-section lp-how" id="nasil">
      <Reveal as="header" className="lp-section-head">
        <span className="lp-kicker">{t('landing.page.how.kicker')}</span>
        <h2>{t('landing.page.how.title')}</h2>
      </Reveal>
      <ol className="lp-steps">
        {steps.map((s, i) => (
          <StepCard key={s.title} n={i} step={s} />
        ))}
      </ol>
    </section>
  )
}

function StepCard({ n, step }: { n: number; step: Step }) {
  const [ref, inView] = useInView<HTMLLIElement>({ threshold: 0.4 })
  return (
    <li ref={ref} className={`lp-step${inView ? ' play' : ''}`}>
      <div className="lp-step-art" aria-hidden>
        <StepArt n={n} />
      </div>
      <div className="lp-step-copy">
        <span className="lp-step-n">{String(n + 1).padStart(2, '0')}</span>
        <h3>{step.title}</h3>
        <p>{step.body}</p>
      </div>
    </li>
  )
}

/** One small looped scene per step; plays when its card is on screen (.play). */
function StepArt({ n }: { n: number }) {
  const { t } = useTranslation()
  const lines = (x: number, y: number, widths: number[]) =>
    widths.map((w, i) => <rect key={i} x={x} y={y + i * 14} width={w} height="6" rx="3" className="sa-line" />)

  if (n === 0)
    return (
      <svg viewBox="0 0 320 200" className="sa sa-upload">
        <rect width="320" height="200" rx="16" className="sa-board" />
        {[0, 1, 2].map((i) => (
          <g key={i} className={`sa-page p${i}`}>
            <rect x="122" y="34" width="76" height="100" rx="6" className="sa-sheet" />
            <rect x="132" y="46" width="40" height="6" rx="3" className="sa-title" />
            {lines(132, 62, [56, 50, 56, 40, 52])}
          </g>
        ))}
        <g className="sa-pen">
          <path d="M226 150 q 14 -18 30 -6 t 30 -4" className="sa-ink" />
        </g>
      </svg>
    )

  if (n === 1)
    return (
      <svg viewBox="0 0 320 200" className="sa sa-ask">
        <rect width="320" height="200" rx="16" className="sa-board" />
        <rect x="24" y="22" width="170" height="156" rx="8" className="sa-sheet" />
        {lines(40, 40, [120, 136, 100])}
        <text x="46" y="118" className="sa-hand sa-formula">
          f'(x) = 2x
        </text>
        <path d="M38 108 C 60 92, 150 92, 166 110 C 176 126, 140 134, 100 132 C 62 130, 34 124, 40 110" className="sa-circle" />
        <g className="sa-askbox">
          <rect x="170" y="60" width="138" height="54" rx="10" className="sa-ask-card" />
          <rect x="170" y="60" width="138" height="18" rx="9" className="sa-ask-head" />
          <text x="180" y="98" className="sa-ask-text">
            {t('landing.page.how.scene.ask')}
          </text>
        </g>
      </svg>
    )

  if (n === 2)
    return (
      <svg viewBox="0 0 320 200" className="sa sa-explain">
        <rect width="320" height="200" rx="16" className="sa-board" />
        <rect x="24" y="22" width="170" height="156" rx="8" className="sa-sheet" />
        {lines(40, 40, [120, 136, 110, 128, 96, 120, 84, 116])}
        <rect x="36" y="80" width="134" height="12" rx="3" className="sa-highlight" />
        <path d="M244 112 C 236 98, 214 88, 178 86" className="sa-arrow" />
        <path d="M186 80 l-9 6 l10 5" className="sa-arrow sa-arrow-head" />
        <text x="190" y="134" className="sa-hand sa-note">
          {t('landing.page.how.scene.note')}
        </text>
      </svg>
    )

  return (
    <svg viewBox="0 0 320 200" className="sa sa-check">
      <rect width="320" height="200" rx="16" className="sa-board" />
      <text x="44" y="58" className="sa-hand sa-eq e1">
        3x − 5 = 10
      </text>
      <text x="44" y="102" className="sa-hand sa-eq e2">
        3x = 15
      </text>
      <text x="44" y="146" className="sa-hand sa-eq e3">
        x = 5
      </text>
      <path d="M170 84 l10 12 l22 -28" className="sa-tick t1" />
      <path d="M150 128 l10 12 l22 -28" className="sa-tick t2" />
      <g className="sa-chip">
        <rect x="186" y="150" width="112" height="26" rx="13" />
        <circle cx="202" cy="163" r="5" />
        <text x="214" y="167.5">
          {t('landing.page.how.scene.verified')}
        </text>
      </g>
    </svg>
  )
}

// ---------------------------------------------------------------- live demo

type DemoState = { q: string; thinking: boolean; a: string; highlight: boolean; note: boolean }

/** Plays the conversation in the demo window while it is on screen, then holds and starts again. */
function useDemo(question: string, answer: string, playing: boolean): DemoState {
  const done: DemoState = { q: question, thinking: false, a: answer, highlight: true, note: true }
  const [state, setState] = useState<DemoState>(() => (prefersReducedMotion() ? done : { q: '', thinking: false, a: '', highlight: false, note: false }))

  useEffect(() => {
    if (!playing || prefersReducedMotion()) return
    const qChars = [...question]
    const aWords = answer.split(' ')
    let timer: ReturnType<typeof setTimeout>
    let cancelled = false
    const wait = (ms: number) => new Promise<void>((r) => (timer = setTimeout(r, ms)))

    async function run() {
      while (!cancelled) {
        setState({ q: '', thinking: false, a: '', highlight: false, note: false })
        await wait(700)
        for (let i = 1; i <= qChars.length && !cancelled; i++) {
          setState((s) => ({ ...s, q: qChars.slice(0, i).join('') }))
          await wait(45)
        }
        if (cancelled) return
        await wait(350)
        setState((s) => ({ ...s, thinking: true }))
        await wait(1100)
        setState((s) => ({ ...s, thinking: false, highlight: true }))
        for (let i = 1; i <= aWords.length && !cancelled; i++) {
          setState((s) => ({ ...s, a: aWords.slice(0, i).join(' ') }))
          await wait(70)
        }
        if (cancelled) return
        await wait(300)
        setState((s) => ({ ...s, note: true }))
        await wait(5000)
      }
    }
    void run()
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [playing, question, answer])

  return state
}

function Demo() {
  const { t } = useTranslation()
  const [ref, inView] = useInView<HTMLDivElement>({ threshold: 0.35, repeat: true })
  const demo = useDemo(t('landing.page.demo.question'), t('landing.page.demo.answer'), inView)
  return (
    <section className="lp-section lp-demo">
      <Reveal as="header" className="lp-section-head">
        <span className="lp-kicker">{t('landing.page.demo.kicker')}</span>
        <h2>{t('landing.page.demo.title')}</h2>
        <p className="lp-section-sub">{t('landing.page.demo.sub')}</p>
      </Reveal>
      <div ref={ref} className="lp-window" aria-hidden>
        <div className="lp-window-bar">
          <span />
          <span />
          <span />
          <em>{t('landing.page.demo.window')}</em>
        </div>
        <div className="lp-window-body">
          <div className="lp-doc">
            <div className="lp-doc-title" />
            <div className="lp-doc-line w90" />
            <div className="lp-doc-line w80" />
            <div className={`lp-doc-line w95 hl${demo.highlight ? ' on' : ''}`} />
            <div className="lp-doc-line w70" />
            <div className="lp-doc-formula">f′(x) = lim (f(x+h) − f(x)) / h</div>
            <div className="lp-doc-line w85" />
            <div className="lp-doc-line w60" />
            <div className="lp-doc-line w90" />
            <span className={`lp-doc-note${demo.note ? ' on' : ''}`}>{t('landing.page.demo.note')}</span>
          </div>
          <div className="lp-askbox">
            <div className="lp-askbox-head">{t('landing.page.demo.ask_title')}</div>
            <div className="lp-askbox-msgs">
              {demo.q && <div className="lp-msg user">{demo.q}</div>}
              {demo.thinking && <div className="lp-msg thinking">{t('landing.page.demo.thinking')}</div>}
              {demo.a && <div className="lp-msg metis">{demo.a}</div>}
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}

// ---------------------------------------------------------------- features

const FEATURE_ICONS = [
  // on the page: a pen over a line
  <path key="0" d="M4 20h7M14.5 4.5l5 5L10 19l-5.5.5L5 14z" />,
  // verifier: shield with a tick
  <path key="1" d="M12 3l8 3v6c0 4.5-3.4 7.8-8 9-4.6-1.2-8-4.5-8-9V6zM8.5 12l2.5 2.5 4.5-5" />,
  // notices: an eye
  <path key="2" d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12zM12 15a3 3 0 100-6 3 3 0 000 6z" />,
  // quizzes: a list with ticks
  <path key="3" d="M4 6l1.5 1.5L8 5M4 12l1.5 1.5L8 11M4 18l1.5 1.5L8 17M11 6.5h9M11 12.5h9M11 18.5h9" />,
  // what you know: bars
  <path key="4" d="M4 20V10M10 20V4M16 20v-7M21 20H3" />,
  // download
  <path key="5" d="M12 3v12M7 10l5 5 5-5M4 21h16" />,
]

function Features() {
  const { t } = useTranslation()
  const items = t('landing.page.features.items', { returnObjects: true }) as Step[]
  return (
    <section className="lp-section lp-features" id="ozellikler">
      <Reveal as="header" className="lp-section-head">
        <span className="lp-kicker">{t('landing.page.features.kicker')}</span>
        <h2>{t('landing.page.features.title')}</h2>
      </Reveal>
      <ul className="lp-feature-grid">
        {items.map((f, i) => (
          <Reveal as="li" key={f.title} className="lp-feature" delay={(i % 3) * 90}>
            <span className="lp-feature-icon" aria-hidden>
              <svg viewBox="0 0 24 24" width="22" height="22">
                {FEATURE_ICONS[i]}
              </svg>
            </span>
            <h3>{f.title}</h3>
            <p>{f.body}</p>
          </Reveal>
        ))}
      </ul>
    </section>
  )
}

// ---------------------------------------------------------------- trust

const TRUST_ICONS = [
  // hidden: a crossed eye
  <path key="0" d="M3 3l18 18M10.6 5.1A10.6 10.6 0 0112 5c6.4 0 10 7 10 7a17 17 0 01-3.2 4.1M6.6 6.6C3.8 8.4 2 12 2 12s3.6 7 10 7a9.7 9.7 0 004.4-1M9.9 9.9a3 3 0 004.2 4.2" />,
  // filtered: a funnel
  <path key="1" d="M3 4h18l-7 8.5V19l-4 2v-8.5z" />,
  // cleaned: a lock
  <path key="2" d="M6 11h12v10H6zM8.5 11V7.5a3.5 3.5 0 017 0V11" />,
]

function Trust() {
  const { t } = useTranslation()
  const items = t('landing.page.trust.items', { returnObjects: true }) as Step[]
  return (
    <section className="lp-section lp-trust" id="guven">
      <Reveal as="header" className="lp-section-head">
        <span className="lp-kicker">{t('landing.page.trust.kicker')}</span>
        <h2>{t('landing.page.trust.title')}</h2>
      </Reveal>
      <ul className="lp-trust-grid">
        {items.map((f, i) => (
          <Reveal as="li" key={f.title} className="lp-trust-item" delay={i * 90}>
            <span className="lp-trust-icon" aria-hidden>
              <svg viewBox="0 0 24 24" width="22" height="22">
                {TRUST_ICONS[i]}
              </svg>
            </span>
            <h3>{f.title}</h3>
            <p>{f.body}</p>
          </Reveal>
        ))}
      </ul>
    </section>
  )
}

// ---------------------------------------------------------------- final call

function FinalCta() {
  const { t } = useTranslation()
  return (
    <section className="lp-final">
      <span className="auth-blob b1" aria-hidden />
      <span className="auth-blob b2" aria-hidden />
      <Reveal className="lp-final-inner">
        <h2>{t('landing.page.cta.title')}</h2>
        <p>{t('landing.page.cta.sub')}</p>
        <div className="lp-hero-ctas center">
          <button className="lp-btn light big" onClick={() => goAuth('signup')}>
            {t('landing.page.cta.start')}
            <Arrow />
          </button>
          <button className="lp-btn outline-light big" onClick={() => goAuth('signin')}>
            {t('landing.page.cta.signin')}
          </button>
        </div>
      </Reveal>
    </section>
  )
}
