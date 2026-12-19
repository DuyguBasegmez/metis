import { useEffect, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError, signIn, signUp } from '../api/client'
import { HeroScene } from './HeroScene'
import { useAuth } from './session'
import './landing.css'

// A quick check before sending; the backend (app/auth/security.py) is the authority and says why
// a password is refused (too common, contains the email, ...).
const PASSWORD_MIN = 8
const PASSWORD_MAX = 128
// The HTML spec's `type=email` pattern, plus: a dot in the domain, no leading/trailing/double dots.
const EMAIL_RE =
  /^[\p{L}\p{N}!#$%&'*+/=?^_`{|}~-]+(?:\.[\p{L}\p{N}!#$%&'*+/=?^_`{|}~-]+)*@(?:[\p{L}\p{N}](?:[\p{L}\p{N}-]{0,61}[\p{L}\p{N}])?\.)+[\p{L}]{2,63}$/u

/** Length in Unicode code points after NFKC, as the server counts it. */
const passwordLength = (p: string) => [...p.normalize('NFKC')].length

function emailLooksValid(email: string): boolean {
  const at = email.lastIndexOf('@')
  return email.length <= 254 && at > 0 && at <= 64 && EMAIL_RE.test(email)
}

type Mode = 'signin' | 'signup'

function errorText(e: unknown, mode: Mode, t: (key: string) => string): string {
  const status = e instanceof ApiError ? e.status : -1
  if (status === 401) return t('auth.errors.wrong_credentials')
  if (status === 409) return t('auth.errors.email_taken')
  // Sign-up rules: the server's message is Turkish and names the rule that failed.
  if (status === 422) return mode === 'signup' ? (e as ApiError).message : t('auth.errors.wrong_credentials')
  if (status === 429) return (e as ApiError).message || t('auth.errors.rate_limited')
  if (status === 0) return t('auth.errors.offline')
  return t('auth.errors.other')
}

/** Hash for each mode, as the landing page links them (App.tsx). */
const MODE_HASH: Record<Mode, string> = { signin: '#giris', signup: '#kayit' }

export function AuthScreen({ initialMode = 'signin' }: { initialMode?: Mode }) {
  const { t } = useTranslation()
  const expired = useAuth((s) => s.expired)
  const [mode, setMode] = useState<Mode>(initialMode)
  // opened from further down the landing page: start at the top
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [])
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  function switchMode(next: Mode) {
    setMode(next)
    // keep the address in step without a new history entry: Back still returns to the landing page
    if (window.location.hash) history.replaceState(null, '', MODE_HASH[next])
    setError(null)
    setPassword('')
    setConfirm('')
  }

  function validate(): string | null {
    if (!emailLooksValid(email.trim())) return t('auth.errors.bad_email')
    if (mode === 'signin') return password ? null : t('auth.errors.password_required')
    const n = passwordLength(password)
    if (n < PASSWORD_MIN || n > PASSWORD_MAX)
      return t('auth.errors.password_length', { min: PASSWORD_MIN, max: PASSWORD_MAX })
    if (!password.trim()) return t('auth.errors.password_blank')
    if (password !== confirm) return t('auth.errors.password_mismatch')
    return null
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (busy) return
    const problem = validate()
    if (problem) return setError(problem)
    setBusy(true)
    setError(null)
    try {
      const body = { email: email.trim(), password }
      const user = mode === 'signin' ? await signIn(body) : await signUp(body)
      // signed in: the #giris / #kayit address has done its job
      if (window.location.hash) history.replaceState(null, '', window.location.pathname + window.location.search)
      useAuth.getState().signedIn(user)
    } catch (err) {
      setError(errorText(err, mode, t))
      setBusy(false)
    }
  }

  const signup = mode === 'signup'
  return (
    <div className="auth-shell">
      <section className="auth-hero">
        <span className="auth-blob b1" aria-hidden />
        <span className="auth-blob b2" aria-hidden />
        <span className="auth-blob b3" aria-hidden />
        <div className="auth-brand">
          <span className="auth-logo" aria-hidden>
            M
          </span>
          <span className="auth-brand-name">{t('app.title')}</span>
        </div>
        <HeroScene />
        <div className="auth-hero-copy">
          <h1>
            {t('landing.headline_1')} <em>{t('landing.headline_2')}</em>
          </h1>
          <p>{t('landing.sub')}</p>
        </div>
        <ul className="auth-features">
          <li>{t('landing.features.highlight')}</li>
          <li>{t('landing.features.verify')}</li>
          <li>{t('landing.features.proactive')}</li>
        </ul>
      </section>

      <main className="auth-main">
        {/* a session that ran out comes here directly, with no landing page to go back to */}
        {!expired && (
          <a className="auth-back" href="#">
            ← {t('auth.back')}
          </a>
        )}
        <div className="auth-panel">
          <header className="auth-panel-head">
            <h2>{t(signup ? 'landing.signup_title' : 'landing.signin_title')}</h2>
            <p>{t(signup ? 'landing.signup_sub' : 'landing.signin_sub')}</p>
          </header>

          <form className="auth-card" onSubmit={submit} noValidate>
            <div className="auth-tabs" role="tablist" data-mode={mode}>
              <span className="auth-tabs-thumb" aria-hidden />
              {(['signin', 'signup'] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  role="tab"
                  aria-selected={mode === m}
                  className={mode === m ? 'active' : ''}
                  onClick={() => switchMode(m)}
                >
                  {t(`auth.${m}.tab`)}
                </button>
              ))}
            </div>

            {expired && !error && <p className="muted">{t('auth.expired')}</p>}

            <label>
              {t('auth.email')}
              <input
                type="email"
                name="email"
                autoComplete="email"
                inputMode="email"
                maxLength={254}
                required
                autoFocus
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </label>
            <label>
              {t('auth.password')}
              <span className="password-field">
                <input
                  type={showPassword ? 'text' : 'password'}
                  name="password"
                  autoComplete={signup ? 'new-password' : 'current-password'}
                  maxLength={PASSWORD_MAX}
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
                <button
                  type="button"
                  className="link-button"
                  aria-pressed={showPassword}
                  onClick={() => setShowPassword((v) => !v)}
                >
                  {t(showPassword ? 'auth.hide_password' : 'auth.show_password')}
                </button>
              </span>
            </label>
            {signup && (
              <label>
                {t('auth.password_confirm')}
                <input
                  type={showPassword ? 'text' : 'password'}
                  name="password_confirm"
                  autoComplete="new-password"
                  maxLength={PASSWORD_MAX}
                  required
                  value={confirm}
                  onChange={(e) => setConfirm(e.target.value)}
                />
                <span className="muted small">{t('auth.password_hint', { min: PASSWORD_MIN })}</span>
              </label>
            )}

            {error && (
              <p className="picker-error" role="alert">
                {error}
              </p>
            )}

            <button type="submit" className="auth-submit" disabled={busy}>
              {busy && <span className="spinner" aria-hidden />}
              {t(`auth.${mode}.submit`)}
            </button>
          </form>
          <p className="auth-foot">{t('landing.foot')}</p>
        </div>
      </main>
    </div>
  )
}
