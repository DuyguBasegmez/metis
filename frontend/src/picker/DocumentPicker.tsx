import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError, listDocuments, uploadDocument } from '../api/client'
import { useAuth } from '../auth/session'
import type { DocumentSummary } from '../contracts'

// Start screen when no document is open: upload a PDF or pick an earlier one.
// Opening a document is a plain navigation to ?doc=<id>, so the canvas always starts clean.

const MAX_BYTES = 20 * 1024 * 1024 // same limit as the backend (SCOPE-v2.md 4.3)

function openDocumentPage(docId: string) {
  window.location.search = `?doc=${encodeURIComponent(docId)}`
}

function uploadErrorKey(e: unknown): string {
  const status = e instanceof ApiError ? e.status : -1
  if (status === 400 || status === 415) return 'picker.errors.not_pdf'
  if (status === 413) return 'picker.errors.too_large'
  if (status === 422) return 'picker.errors.unreadable'
  if (status === 429) return 'picker.errors.rate_limited'
  if (status === 0) return 'picker.errors.offline'
  return 'picker.errors.other'
}

export function DocumentPicker() {
  const { t, i18n } = useTranslation()
  const [docs, setDocs] = useState<DocumentSummary[] | null>(null)
  const [listError, setListError] = useState<string | null>(null)
  const [uploading, setUploading] = useState<string | null>(null)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const user = useAuth((s) => s.user)
  const [signingOut, setSigningOut] = useState(false)
  const [signOutFailed, setSignOutFailed] = useState(false)

  useEffect(() => {
    listDocuments()
      .then(setDocs)
      .catch((e: Error) => setListError(e.message))
  }, [])

  async function upload(file: File | undefined) {
    if (!file || uploading) return
    setUploadError(null)
    const looksPdf = file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')
    if (!looksPdf) return setUploadError(t('picker.errors.not_pdf'))
    if (file.size > MAX_BYTES) return setUploadError(t('picker.errors.too_large'))
    setUploading(file.name)
    try {
      const doc = await uploadDocument(file)
      openDocumentPage(doc.id)
    } catch (e) {
      setUploadError(t(uploadErrorKey(e), { message: (e as Error).message }))
      setUploading(null)
    }
  }

  const date = (iso: string) =>
    new Date(iso).toLocaleString(i18n.language, { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })

  return (
    <div className="picker">
      <header className="picker-header">
        <div className="picker-header-row">
          <h1>{t('app.title')}</h1>
          {user && (
            <div className="account">
              <span className="muted small">{user.email}</span>
              <button
                className="link-button"
                disabled={signingOut}
                onClick={async () => {
                  setSigningOut(true)
                  setSignOutFailed(false)
                  if (!(await useAuth.getState().signOut())) {
                    setSigningOut(false)
                    setSignOutFailed(true)
                  }
                }}
              >
                {t('auth.signout')}
              </button>
              {signOutFailed && <span className="picker-error small">{t('auth.errors.signout_failed')}</span>}
            </div>
          )}
        </div>
        <p>{t('picker.tagline')}</p>
      </header>

      <section
        className={`dropzone${dragging ? ' dragging' : ''}${uploading ? ' busy' : ''}`}
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDragging(false)
          upload(e.dataTransfer.files[0])
        }}
      >
        {uploading ? (
          <p className="dropzone-busy">
            <span className="spinner" aria-hidden /> {t('picker.uploading', { name: uploading })}
          </p>
        ) : (
          <>
            <h2>{t('picker.upload_title')}</h2>
            <p>
              {t('picker.upload_hint')}{' '}
              <button className="link-button" onClick={() => input.current?.click()}>
                {t('picker.upload_choose')}
              </button>
            </p>
            <p className="muted">{t('picker.upload_limits')}</p>
          </>
        )}
        {uploadError && <p className="picker-error">{uploadError}</p>}
        <input
          ref={input}
          type="file"
          accept="application/pdf,.pdf"
          hidden
          onChange={(e) => {
            upload(e.target.files?.[0])
            e.target.value = ''
          }}
        />
      </section>

      <section className="doc-list">
        <h2>{t('picker.documents')}</h2>
        {listError && <p className="picker-error">{t('picker.list_error', { message: listError })}</p>}
        {!docs && !listError && <p className="muted">{t('picker.loading')}</p>}
        {docs?.length === 0 && <p className="muted">{t('picker.empty')}</p>}
        <ul>
          {docs?.map((d) => (
            <li key={d.id}>
              <a href={`?doc=${encodeURIComponent(d.id)}`}>
                <span className="doc-title">{d.title}</span>
                <span className="muted">
                  {t('picker.pages', { count: d.page_count })} · {date(d.created_at)}
                </span>
              </a>
            </li>
          ))}
        </ul>
        <a className="muted small" href="?mock">
          {t('picker.try_mock')}
        </a>
      </section>
    </div>
  )
}
