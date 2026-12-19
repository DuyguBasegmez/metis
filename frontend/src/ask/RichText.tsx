import { Fragment } from 'react'
import { useTranslation } from 'react-i18next'
import { panToPage } from '../canvas/navigation'

const CITATION = /\[\[p:(\d+)\]\]/g

/** Renders answer text; `[[p:12]]` becomes a chip that jumps to page 12. */
export function RichText({ text }: { text: string }) {
  const { t } = useTranslation()
  const parts = text.split(CITATION)
  return (
    <>
      {parts.map((part, i) =>
        i % 2 === 1 ? (
          <button key={i} className="page-chip" onClick={() => panToPage(Number(part))}>
            {t('ask.page_chip', { n: part })}
          </button>
        ) : (
          <Fragment key={i}>{part}</Fragment>
        ),
      )}
    </>
  )
}
