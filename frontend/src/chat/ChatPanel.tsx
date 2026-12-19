import { useTranslation } from 'react-i18next'

// Owner: A. Chat messages, tool status lines, quiz cards and the decision log.
// Stream events: SCOPE-v2.md section 4.5.
export function ChatPanel() {
  const { t } = useTranslation()
  return <p className="muted chat-panel">{t('chat.placeholder')}</p>
}
