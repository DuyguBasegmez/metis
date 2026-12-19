import katex from 'katex'
import 'katex/dist/katex.min.css'
import { Fragment, useMemo } from 'react'
import { useTranslation } from 'react-i18next'
import { panToPage } from '../canvas/navigation'

// Answer text in ask boxes and Geçmiş:
//   [[p:12]]     chip that jumps to page 12
//   $$ ... $$    display math (KaTeX)
//   $ ... $      inline math (KaTeX)
//   **bold**, *italic*, and "# heading" lines (shown bold): the model writes Markdown
// Canvas text (notes, write_text) can't render LaTeX: the backend uses plain Unicode there.
// Math comes first in the pattern, so `$a*b*c$` stays math; bold/italic may contain math.
// Italic needs a non-space right inside the stars and no word character outside them, so
// "2 * 3 * 4" and "a*b" stay plain text. An unclosed "**" (mid-stream) shows as typed.
const TOKEN =
  /\[\[p:(\d+)\]\]|\$\$([^$]+?)\$\$|\$([^$\n]+?)\$|\*\*(?!\s)([^\n]+?)(?<!\s)\*\*|(?<![*\w])\*(?![\s*])([^*\n]+?)(?<!\s)\*(?![*\w])|^#{1,6}[ \t]+([^\n]+)$/gm

type Part =
  | { kind: 'text'; value: string }
  | { kind: 'page'; n: number }
  | { kind: 'math'; html: string; display: boolean }
  | { kind: 'bold'; children: Part[] }
  | { kind: 'italic'; children: Part[] }

function parse(text: string): Part[] {
  const parts: Part[] = []
  let last = 0
  for (const m of text.matchAll(TOKEN)) {
    if (m.index > last) parts.push({ kind: 'text', value: text.slice(last, m.index) })
    if (m[1]) parts.push({ kind: 'page', n: Number(m[1]) })
    else if (m[4] !== undefined) parts.push({ kind: 'bold', children: parse(m[4]) })
    else if (m[5] !== undefined) parts.push({ kind: 'italic', children: parse(m[5]) })
    else if (m[6] !== undefined) parts.push({ kind: 'bold', children: parse(m[6].replace(/[ \t]+#+[ \t]*$/, '')) })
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
  const parts = useMemo(() => parse(text), [text])
  return <Parts parts={parts} />
}

function Parts({ parts }: { parts: Part[] }) {
  const { t } = useTranslation()
  return (
    <>
      {parts.map((p, i) => {
        if (p.kind === 'bold')
          return (
            <strong key={i}>
              <Parts parts={p.children} />
            </strong>
          )
        if (p.kind === 'italic')
          return (
            <em key={i}>
              <Parts parts={p.children} />
            </em>
          )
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
