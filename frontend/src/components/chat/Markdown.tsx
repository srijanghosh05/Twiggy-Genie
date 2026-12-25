import { Fragment, type ReactNode } from 'react'

/** A tiny markdown subset for model replies: paragraphs, "-"/"*"/"1." lists, **bold**,
*italic* and `code`. Everything is rendered as React text nodes, never as HTML, so
restaurant text quoted by the model can't inject markup. */

function inline(text: string, keyBase: string): ReactNode[] {
  const out: ReactNode[] = []
  const re = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*)/g
  let last = 0
  let m: RegExpExecArray | null
  let i = 0
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index))
    const tok = m[0]
    const key = `${keyBase}-${i++}`
    if (tok.startsWith('**')) out.push(<strong key={key} className="font-semibold text-ink-100">{tok.slice(2, -2)}</strong>)
    else if (tok.startsWith('`')) out.push(<code key={key} className="rounded bg-white/5 px-1 text-[0.9em]">{tok.slice(1, -1)}</code>)
    else out.push(<em key={key}>{tok.slice(1, -1)}</em>)
    last = m.index + tok.length
  }
  if (last < text.length) out.push(text.slice(last))
  return out
}

export function Markdown({ text, caret = false }: { text: string; caret?: boolean }) {
  const lines = text.split('\n')
  const blocks: ReactNode[] = []
  let list: { ordered: boolean; items: string[] } | null = null
  let para: string[] = []

  const caretEl = <span aria-hidden className="ml-0.5 inline-block h-4 w-2 translate-y-0.5 animate-caret rounded-sm bg-saffron" />
  let caretPlaced = false
  const flushPara = (end = false) => {
    if (para.length) {
      const k = `p${blocks.length}`
      const withCaret = end && caret
      caretPlaced ||= withCaret
      blocks.push(<p key={k}>{para.map((l, i) => <Fragment key={i}>{i > 0 && <br />}{inline(l, `${k}-${i}`)}</Fragment>)}{withCaret && caretEl}</p>)
      para = []
    }
  }
  const flushList = () => {
    if (list) {
      const k = `l${blocks.length}`
      const items = list.items.map((it, i) => <li key={i}>{inline(it, `${k}-${i}`)}</li>)
      blocks.push(list.ordered
        ? <ol key={k} className="list-decimal space-y-1 pl-5">{items}</ol>
        : <ul key={k} className="list-disc space-y-1 pl-5 marker:text-saffron/70">{items}</ul>)
      list = null
    }
  }

  for (const raw of lines) {
    const line = raw.trimEnd()
    const bullet = /^\s*[-*•]\s+(.*)$/.exec(line)
    const num = /^\s*\d+[.)]\s+(.*)$/.exec(line)
    if (bullet || num) {
      flushPara()
      const ordered = !!num
      if (!list || list.ordered !== ordered) {
        flushList()
        list = { ordered, items: [] }
      }
      list.items.push((bullet ?? num)![1])
    } else if (!line.trim()) {
      flushPara()
      flushList()
    } else {
      flushList()
      para.push(line.replace(/^#+\s*/, ''))
    }
  }
  flushPara(true)
  flushList()

  return (
    <div className="space-y-2 leading-relaxed">
      {blocks}
      {caret && !caretPlaced && caretEl}
    </div>
  )
}
