import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError, getLearnerModel } from '../api/client'
import { panToPage } from '../canvas/navigation'
import { DOC_ID } from '../config'
import type { EvidenceItem, Hypothesis, LearnerModel, TopicState } from '../contracts'
import { useMetis } from '../store'

// "Konular": what Metis knows about the student on this document (SCOPE-v2.md 4.6.1). Topics,
// weakest first, each with its mastery and the evidence behind it, so "what should I study?" is
// something the student can check, not just a claim.

function level(p: number): 'weak' | 'growing' | 'good' {
  return p < 0.4 ? 'weak' : p < 0.7 ? 'growing' : 'good'
}

/** The part of a note worth showing: "quiz (recall): <question> | answered 'x'" → question and answer. */
function cleanNote(note: string): string {
  return note.replace(/^(quiz|check|diagnostic)\s*(\([^)]*\))?\s*:\s*/i, '').replace(/\s*\|\s*answered\s*/i, ' → ')
}

function Evidence({ e }: { e: EvidenceItem }) {
  const { t, i18n } = useTranslation()
  const time = new Date(e.ts).toLocaleTimeString(i18n.language, { hour: '2-digit', minute: '2-digit' })
  return (
    <li className={`evidence ${e.correct ? 'right' : 'wrong'}`}>
      <span className="evidence-mark">{e.correct ? '✓' : '✗'}</span>
      <span className="evidence-body">
        <span className="evidence-kind">{t(`topics.kind.${e.kind}`, { defaultValue: e.kind })}</span>
        {e.note && <span className="evidence-note">{cleanNote(e.note)}</span>}
      </span>
      <time className="evidence-time">{time}</time>
    </li>
  )
}

function Hypotheses({ list }: { list: Hypothesis[] }) {
  const { t } = useTranslation()
  const open = list.filter((h) => h.status !== 'rejected')
  if (!open.length) return null
  return (
    <div className="topic-hyps">
      <div className="topic-sub">{t('topics.hypotheses')}</div>
      {open.map((h) => (
        <div key={h.id} className={`topic-hyp ${h.status}`}>
          {h.status === 'confirmed' ? '✔ ' : ''}
          {h.text} <span className="muted">%{Math.round(h.prob * 100)}</span>
        </div>
      ))}
    </div>
  )
}

function Topic({ topic, startOpen }: { topic: TopicState; startOpen: boolean }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(startOpen)
  const pct = Math.round(topic.p_mastery * 100)
  const lv = level(topic.p_mastery)
  const evidence = topic.evidence ?? []
  return (
    <li className={`topic ${lv}`}>
      <button className="topic-head" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span className="topic-name">{topic.name}</span>
        <span className={`topic-level ${lv}`}>{t(`topics.level.${lv}`)}</span>
      </button>
      <div className="topic-meter" title={t('topics.mastery_title', { pct })}>
        <span className={lv} style={{ width: `${Math.max(4, pct)}%` }} />
      </div>
      <div className="topic-meta">
        <span>{t('topics.evidence_count', { count: topic.n_obs })}</span>
        {(topic.page_refs ?? []).map((p) => (
          <button key={p} className="page-chip" onClick={() => panToPage(p)}>
            {t('topics.page', { n: p })}
          </button>
        ))}
      </div>
      {open && (
        <>
          {evidence.length > 0 && (
            <ul className="evidence-list">
              {evidence.map((e) => (
                <Evidence key={e.id} e={e} />
              ))}
            </ul>
          )}
          <Hypotheses list={topic.hypotheses ?? []} />
        </>
      )}
    </li>
  )
}

export function TopicsPanel() {
  const { t } = useTranslation()
  const version = useMetis((s) => s.learnerVersion)
  const [model, setModel] = useState<LearnerModel | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!DOC_ID) return
    let live = true
    getLearnerModel(DOC_ID)
      .then((m) => {
        if (!live) return
        setModel(m)
        setError(null)
      })
      .catch((e) => live && setError(e instanceof ApiError && e.status === 0 ? t('topics.offline') : t('topics.failed')))
    return () => {
      live = false
    }
  }, [version, t])

  const topics = model?.topics ?? []
  return (
    <aside className="history-panel">
      <header className="history-header">
        <h3>{t('topics.title')}</h3>
        <button className="icon-btn" title={t('topics.close')} onClick={() => useMetis.getState().setSidePanel(null)}>
          ×
        </button>
      </header>
      <p className="muted decision-intro">{t('topics.intro')}</p>
      {error && <p className="muted decision-intro topics-error">{error}</p>}
      {model && topics.length === 0 && <p className="muted decision-intro">{t('topics.empty')}</p>}
      {!model && !error && <p className="muted decision-intro">{t('topics.loading')}</p>}
      <ul className="topic-list">
        {topics.map((topic, i) => (
          <Topic key={topic.topic_id} topic={topic} startOpen={i === 0} />
        ))}
      </ul>
    </aside>
  )
}
