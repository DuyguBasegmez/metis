import { useTranslation } from 'react-i18next'
import { RichText } from '../ask/RichText'
import { useThreads } from '../ask/threads'
import { centerOn } from '../canvas/navigation'
import { useMetis } from '../store'

// Optional side panel: every ask box in order, plus turns that don't belong to a box
// (proactive help). Quiz cards and the decision log will live here too.
export function HistoryPanel() {
  const { t } = useTranslation()
  const threads = useThreads((s) => s.threads)
  const order = useThreads((s) => s.order)
  const loose = useThreads((s) => s.loose)

  const items = [
    ...order.map((id) => ({ kind: 'thread' as const, at: threads[id]?.created_at ?? 0, id })),
    ...loose.map((l) => ({ kind: 'loose' as const, at: l.created_at, id: l.turn_id })),
  ].sort((a, b) => a.at - b.at)

  return (
    <aside className="history-panel">
      <header className="history-header">
        <h3>{t('history.title')}</h3>
        <button className="icon-btn" title={t('history.close')} onClick={() => useMetis.getState().setSidePanel(null)}>
          ×
        </button>
      </header>
      {/* a box with no message yet renders nothing below, so it does not count */}
      {!items.some((i) => i.kind === 'loose' || (threads[i.id]?.messages.length ?? 0) > 0) && (
        <p className="muted">{t('history.empty')}</p>
      )}
      <div className="history-list">
        {items.map((item) => {
          if (item.kind === 'thread') {
            const thread = threads[item.id]
            if (!thread || thread.messages.length === 0) return null
            return (
              <div key={item.id} className={`history-item${thread.archived ? ' archived' : ''}`}>
                <div className="history-item-actions">
                  <button
                    className="history-goto"
                    onClick={() => {
                      const st = useThreads.getState()
                      st.setArchived(thread.id, false)
                      st.setCollapsed(thread.id, false)
                      centerOn(thread.anchor)
                    }}
                  >
                    {t('history.show_on_canvas')}
                  </button>
                  {thread.archived && <span className="muted small">{t('history.closed')}</span>}
                  <button
                    className="history-delete"
                    onClick={() => {
                      if (window.confirm(t('history.delete_confirm'))) useThreads.getState().remove(thread.id)
                    }}
                  >
                    {t('history.delete')}
                  </button>
                </div>
                {thread.messages.map((m) => (
                  <div key={m.id} className={`ask-msg ${m.role}`}>
                    <RichText text={m.text} />
                  </div>
                ))}
              </div>
            )
          }
          const turn = loose.find((l) => l.turn_id === item.id)
          if (!turn) return null
          return (
            <div key={item.id} className="history-item">
              <div className="muted small">{t(`history.cause.${turn.cause}`, { defaultValue: turn.cause })}</div>
              <div className="ask-msg assistant">
                <RichText text={turn.message.text} />
              </div>
            </div>
          )
        })}
      </div>
    </aside>
  )
}
