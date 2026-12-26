import { useState } from 'react'
import { HISTORY_KEY, type ChatMessage } from '../../lib/chat'
import { formatStats } from '../../lib/format'
import { Mark } from '../ui/Logo'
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
  /** Keys of previews that became an order. */
  orderedPreviews: Set<string>
  busy: boolean
  onConfirm: () => void
  onChange: () => void
  onRetry?: () => void
}

export function MessageView({ message, activePreviewKey, previewStale, orderedPreviews, busy, onConfirm, onChange, onRetry }: Props) {
  const [details, setDetails] = useState(false)

  const live = !message.key.startsWith(HISTORY_KEY) // reopened chats just appear

  if (message.role === 'user') {
    return (
      <div className="flex justify-end">
        <div className={`on-leaf max-w-[85%] origin-bottom-right whitespace-pre-wrap break-words rounded-2xl rounded-br-sm bg-leaf px-4 py-2.5 leading-snug dark:bg-surface ${live ? 'animate-send' : ''}`}>
          {message.text}
        </div>
      </div>
    )
  }

  const lastText = message.blocks.map((b) => b.kind).lastIndexOf('text')
  const caretAlone = message.streaming && (lastText === -1 || lastText !== message.blocks.length - 1)
  return (
    <article aria-label="Genie" aria-busy={message.streaming} className="flex gap-3">
      <span aria-hidden className="on-leaf mt-0.5 hidden size-8 shrink-0 place-items-center rounded-lg bg-leaf text-turmeric sm:grid"><Mark steaming={message.streaming} className="size-5" /></span>
      <div className="min-w-0 flex-1 space-y-4 sm:pt-1">
        {message.blocks.map((b, i) => {
          switch (b.kind) {
            case 'text':
              return <Markdown key={i} text={b.text} caret={message.streaming && i === message.blocks.length - 1} />
            case 'tools':
              return <ToolChips key={i} chips={b.chips} live={live} />
            case 'preview':
              return (
                <PreviewCard key={i} preview={b.preview}
                  actionable={!busy && activePreviewKey === `${message.key}:${i}`}
                  stale={previewStale} ordered={orderedPreviews.has(`${message.key}:${i}`)} live={live}
                  onConfirm={onConfirm} onChange={onChange} />
              )
            case 'order':
              return <TrackingCard key={i} orderId={b.orderId} />
            case 'notice':
              return <Notice key={i} code={b.code} message={b.message}
                onRetry={onRetry && i === message.blocks.length - 1 && b.code !== 'GATE_BLOCKED' && b.code !== 'STOPPED' ? onRetry : undefined} />
          }
        })}
        {caretAlone && (
          <span role="status" aria-label="Genie is thinking" className="animate-appear inline-flex items-center gap-2 text-muted">
            <span aria-hidden className="flex gap-1">
              {[0, 200, 400].map((d) => (
                <span key={d} className="h-3 w-1 animate-steam rounded-full bg-accent" style={{ animationDelay: `${d}ms` }} />
              ))}
            </span>
            <span aria-hidden>Genie is thinking</span>
          </span>
        )}
        {message.stats && (
          <div className="text-sm text-muted">
            <button type="button" onClick={() => setDetails((d) => !d)} aria-expanded={details}
              className="underline-offset-2 hover:text-fg hover:underline">
              {details ? 'Hide details' : 'Show details'}
            </button>
            {details && (
              <span className="ml-3 inline-block animate-appear tabular-nums">
                {formatStats(message.stats)} · {message.stats.input_tokens.toLocaleString()} in / {message.stats.output_tokens.toLocaleString()} out tokens
              </span>
            )}
          </div>
        )}
      </div>
    </article>
  )
}
