import { useState } from 'react'
import type { ChatMessage } from '../../lib/chat'
import { formatStats } from '../../lib/format'
import { Markdown } from './Markdown'
import { Notice } from './Notice'
import { PreviewCard } from './PreviewCard'
import { ToolChips } from './ToolChips'
import { TrackingCard } from './TrackingCard'

interface Props {
  message: ChatMessage
  /** Key of the preview block that can be acted on ("<msgKey>:<blockIndex>"), if any. */
  activePreviewKey: string | null
  previewStale: boolean
  busy: boolean
  onConfirm: () => void
  onChange: () => void
  onRetry?: () => void
}

export function MessageView({ message, activePreviewKey, previewStale, busy, onConfirm, onChange, onRetry }: Props) {
  const [details, setDetails] = useState(false)

  if (message.role === 'user') {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-ink-700/70 px-4 py-2.5 text-ink-100">
          {message.text}
        </div>
      </div>
    )
  }

  const lastText = message.blocks.map((b) => b.kind).lastIndexOf('text')
  const caretAlone = message.streaming && (lastText === -1 || lastText !== message.blocks.length - 1)
  return (
    <article aria-label="Genie" aria-busy={message.streaming} className="flex gap-3">
      <span aria-hidden className="accent-gradient mt-0.5 grid size-7 shrink-0 place-items-center rounded-lg text-sm">🧞</span>
      <div className="min-w-0 flex-1 space-y-3 text-ink-100">
        {message.blocks.map((b, i) => {
          switch (b.kind) {
            case 'text':
              return <Markdown key={i} text={b.text} caret={message.streaming && i === message.blocks.length - 1} />
            case 'tools':
              return <ToolChips key={i} chips={b.chips} />
            case 'preview':
              return (
                <PreviewCard key={i} preview={b.preview}
                  actionable={!busy && activePreviewKey === `${message.key}:${i}`}
                  stale={previewStale} onConfirm={onConfirm} onChange={onChange} />
              )
            case 'order':
              return <TrackingCard key={i} orderId={b.orderId} />
            case 'notice':
              return <Notice key={i} code={b.code} message={b.message}
                onRetry={onRetry && i === message.blocks.length - 1 && b.code !== 'GATE_BLOCKED' && b.code !== 'STOPPED' ? onRetry : undefined} />
          }
        })}
        {caretAlone && (
          <span role="status" aria-label="Genie is thinking"
            className="inline-block h-4 w-2 animate-caret rounded-sm bg-saffron" />
        )}
        {message.stats && (
          <div className="text-xs text-ink-400">
            <button type="button" onClick={() => setDetails((d) => !d)} aria-expanded={details}
              className="underline-offset-2 hover:text-ink-300 hover:underline">
              {details ? 'Hide details' : 'Show details'}
            </button>
            {details && (
              <span className="ml-2 tabular-nums">
                {formatStats(message.stats)} · {message.stats.input_tokens.toLocaleString()} in / {message.stats.output_tokens.toLocaleString()} out tokens
              </span>
            )}
          </div>
        )}
      </div>
    </article>
  )
}
