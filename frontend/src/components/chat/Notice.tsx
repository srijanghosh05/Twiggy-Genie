import type { NoticeCode } from '../../lib/chat'

const NOTICES: Record<NoticeCode, { emoji: string; title: string; tone: string }> = {
  GATE_BLOCKED: { emoji: '✋', title: 'Order not placed yet: Genie needs your clear yes', tone: 'bg-warn/12 text-warn' },
  MODEL_UNAVAILABLE: { emoji: '😴', title: 'The AI is busy, try again', tone: 'bg-warn/12 text-warn' },
  TIMEOUT: { emoji: '⏱️', title: 'That took too long, so Genie stopped', tone: 'bg-warn/12 text-warn' },
  TOOL_LIMIT: { emoji: '🧭', title: 'Genie needed too many steps. Try being more specific', tone: 'bg-warn/12 text-warn' },
  STOPPED: { emoji: '⏹️', title: 'Stopped', tone: 'bg-sunken text-muted' },
  LLM_NOT_CONFIGURED: { emoji: '🔌', title: 'Genie is not set up on this server', tone: 'bg-danger/10 text-danger' },
  AGENT_ERROR: { emoji: '⚠️', title: 'Something went wrong. Please try again', tone: 'bg-danger/10 text-danger' },
  NETWORK: { emoji: '📡', title: 'Connection lost', tone: 'bg-danger/10 text-danger' },
}

export function Notice({ code, message, onRetry }: { code: NoticeCode; message: string; onRetry?: () => void }) {
  const n = NOTICES[code] ?? NOTICES.AGENT_ERROR
  // Show the server's detail only where it adds something to the title.
  const detail = code === 'GATE_BLOCKED' || code === 'NETWORK' ? message : ''
  return (
    <div role="status" className={`animate-appear flex max-w-xl items-start gap-2.5 rounded-lg px-3.5 py-2.5 leading-snug ${n.tone}`}>
      <span aria-hidden>{n.emoji}</span>
      <div className="min-w-0 flex-1">
        <div className="font-semibold">{n.title}</div>
        {detail && <div className="mt-0.5 text-sm">{detail}</div>}
      </div>
      {onRetry && (
        <button type="button" onClick={onRetry} className="shrink-0 rounded-md px-1 font-semibold underline underline-offset-2">
          Try again
        </button>
      )}
    </div>
  )
}
