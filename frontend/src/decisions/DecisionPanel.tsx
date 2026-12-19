import { useTranslation } from 'react-i18next'
import type { DecisionLogEntry } from '../contracts'
import { useMetis } from '../store'

// "Metis neden bunu yaptı?" (SCOPE-v2.md 2.2): every Tutor turn and every trigger decision,
// newest first, with what triggered it, what was chosen among which options, and why.

/** Colour family of a choice: silent, offer, acting, skipped. */
function choiceKind(chosen: string): string {
  if (chosen === 'stay_silent') return 'silent'
  if (chosen === 'offer_help_softly') return 'offer'
  if (chosen === 'dropped_busy') return 'skipped'
  return 'acted'
}

function DecisionItem({ d }: { d: DecisionLogEntry }) {
  const { t, i18n } = useTranslation()
  const label = (group: string, key: string) => t(`decisions.${group}.${key}`, { defaultValue: key })
  const time = new Date(d.ts).toLocaleTimeString(i18n.language, { hour: '2-digit', minute: '2-digit', second: '2-digit' })
  const options = d.options ?? []
  return (
    <li className="decision">
      <div className="decision-head">
        <span className="decision-trigger">{label('trigger', d.trigger)}</span>
        <span className="decision-arrow" aria-hidden>
          →
        </span>
        <span className={`decision-chosen choice-${choiceKind(d.chosen)}`}>{label('chosen', d.chosen)}</span>
        <time className="decision-time">{time}</time>
      </div>

      {options.length > 1 && (
        <div className="decision-row">
          <span className="decision-key">{t('decisions.options')}</span>
          <span className="decision-options">
            {options.map((o) => (
              <span key={o} className={`decision-option${o === d.chosen ? ' chosen' : ''}`}>
                {label('chosen', o)}
              </span>
            ))}
          </span>
        </div>
      )}

      {d.confidence != null && (
        <div className="decision-row">
          <span className="decision-key">{t('decisions.confidence')}</span>
          <span className="confidence">
            <span className="confidence-bar">
              <span style={{ width: `${Math.round(d.confidence * 100)}%` }} />
            </span>
            %{Math.round(d.confidence * 100)}
          </span>
        </div>
      )}

      {d.rationale && <p className="decision-rationale">{d.rationale}</p>}

      {((d.tools_called?.length ?? 0) > 0 || d.latency_ms != null) && (
        <div className="decision-foot">
          {d.tools_called?.map((tool, i) => (
            <span key={i} className="tool-chip">
              {label('tool', tool)}
            </span>
          ))}
          {d.latency_ms != null && <span className="decision-latency">{t('decisions.latency', { ms: d.latency_ms })}</span>}
        </div>
      )}
    </li>
  )
}

export function DecisionPanel() {
  const { t } = useTranslation()
  const decisions = useMetis((s) => s.decisions)
  const newestFirst = [...decisions].reverse()
  return (
    <aside className="history-panel">
      <header className="history-header">
        <h3>{t('decisions.title')}</h3>
        <button className="icon-btn" title={t('decisions.close')} onClick={() => useMetis.getState().setSidePanel(null)}>
          ×
        </button>
      </header>
      <p className="muted decision-intro">{t('decisions.intro')}</p>
      {decisions.length === 0 && <p className="muted decision-intro">{t('decisions.empty')}</p>}
      <ul className="decision-list">
        {newestFirst.map((d) => (
          <DecisionItem key={d.id} d={d} />
        ))}
      </ul>
    </aside>
  )
}
