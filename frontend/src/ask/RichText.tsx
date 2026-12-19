import katex from 'katex'
import 'katex/dist/katex.min.css'
import { Fragment, useMemo } from 'react'
import { useTranslation } from 'react-i18next'
import { panToPage } from '../canvas/navigation'

// Answer text in ask boxes and Geçmiş:
//   [[p:12]]     chip that jumps to page 12
//   $$ ... $$    display math (KaTeX)
//   $ ... $      inline math (KaTeX)
// Canvas text (notes, write_text) can't render LaTeX: the backend uses plain Unicode there.
const TOKEN = /\[\[p:(\d+)\]\]|\$\$([^$]+?)\$\$|\$([^$\n]+?)\$/g

type Part =
  | { kind: 'text'; value: string }
  | { kind: 'page'; n: number }
  | { kind: 'math'; html: string; display: boolean }

function parse(text: string): Part[] {
  const parts: Part[] = []
  let last = 0
  for (const m of text.matchAll(TOKEN)) {
    if (m.index > last) parts.push({ kind: 'text', value: text.slice(last, m.index) })
    if (m[1]) parts.push({ kind: 'page', n: Number(m[1]) })
    else {
      const display = m[2] !== undefined
      const html = katex.renderToString(display ? m[2] : m[3], { throwOnError: false, displayMode: display })
      parts.push({ kind: 'math', html, display })
    }
    last = m.index + m[0].length
  }
  if (last < text.length) parts.push({ kind: 'text', value: text.slice(last) })
  return parts
}

export function RichText({ text }: { text: string }) {
  const { t } = useTranslation()
  const parts = useMemo(() => parse(text), [text])
  return (
    <>
      {parts.map((p, i) => {
        if (p.kind === 'page')
          return (
            <button key={i} className="page-chip" onClick={() => panToPage(p.n)}>
              {t('ask.page_chip', { n: p.n })}
            </button>
          )
        if (p.kind === 'math')
          return p.display ? (
            <div key={i} className="math-block" dangerouslySetInnerHTML={{ __html: p.html }} />
          ) : (
            <span key={i} dangerouslySetInnerHTML={{ __html: p.html }} />
          )
        return <Fragment key={i}>{p.value}</Fragment>
      })}
    </>
  )
}
