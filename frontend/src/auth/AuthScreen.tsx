import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError, signIn, signUp } from '../api/client'
import { useAuth } from './session'

// Same rules as the backend (app/auth/security.py); the server checks again.
const PASSWORD_MIN = 8
const PASSWORD_MAX = 128
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

type Mode = 'signin' | 'signup'

function errorKey(e: unknown, mode: Mode): string {
  const status = e instanceof ApiError ? e.status : -1
  if (status === 401) return 'auth.errors.wrong_credentials'
  if (status === 409) return 'auth.errors.email_taken'
  if (status === 422) return mode === 'signup' ? 'auth.errors.invalid_signup' : 'auth.errors.wrong_credentials'
  if (status === 429) return 'auth.errors.rate_limited'
  if (status === 0) return 'auth.errors.offline'
  return 'auth.errors.other'
}

export function AuthScreen() {
  const { t } = useTranslation()
  const expired = useAuth((s) => s.expired)
  const [mode, setMode] = useState<Mode>('signin')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  function switchMode(next: Mode) {
    setMode(next)
    setError(null)
    setPassword('')
    setConfirm('')
  }

  function validate(): string | null {
    if (!EMAIL_RE.test(email.trim())) return t('auth.errors.bad_email')
    if (mode === 'signin') return password ? null : t('auth.errors.password_required')
    if (password.length < PASSWORD_MIN || password.length > PASSWORD_MAX)
      return t('auth.errors.password_length', { min: PASSWORD_MIN, max: PASSWORD_MAX })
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
      useAuth.getState().signedIn(user)
    } catch (err) {
      setError(t(errorKey(err, mode)))
      setBusy(false)
    }
  }

  const signup = mode === 'signup'
  return (
    <div className="auth">
      <header className="picker-header">
        <h1>{t('app.title')}</h1>
        <p>{t('picker.tagline')}</p>
      </header>

      <form className="auth-card" onSubmit={submit} noValidate>
        <div className="auth-tabs" role="tablist">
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
          <input
            type="password"
            name="password"
            autoComplete={signup ? 'new-password' : 'current-password'}
            maxLength={PASSWORD_MAX}
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        {signup && (
          <label>
            {t('auth.password_confirm')}
            <input
              type="password"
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
    </div>
  )
}
