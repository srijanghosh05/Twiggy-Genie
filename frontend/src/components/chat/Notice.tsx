import type { NoticeCode } from '../../lib/chat'

const NOTICES: Record<NoticeCode, { emoji: string; title: string; tone: string }> = {
  GATE_BLOCKED: { emoji: '✋', title: 'Order not placed yet: Genie needs your clear yes', tone: 'border-amber/30 bg-amber/5 text-amber' },
  MODEL_UNAVAILABLE: { emoji: '😴', title: 'The AI is busy, try again', tone: 'border-amber/30 bg-amber/5 text-amber' },
  TIMEOUT: { emoji: '⏱️', title: 'That took too long, so Genie stopped', tone: 'border-amber/30 bg-amber/5 text-amber' },
  TOOL_LIMIT: { emoji: '🧭', title: 'Genie needed too many steps. Try being more specific', tone: 'border-amber/30 bg-amber/5 text-amber' },
  STOPPED: { emoji: '⏹️', title: 'Stopped', tone: 'border-white/10 bg-white/[0.03] text-ink-400' },
  LLM_NOT_CONFIGURED: { emoji: '🔌', title: 'Genie is not set up on this server', tone: 'border-rose/30 bg-rose/5 text-rose' },
  AGENT_ERROR: { emoji: '⚠️', title: 'Something went wrong. Please try again', tone: 'border-rose/30 bg-rose/5 text-rose' },
  NETWORK: { emoji: '📡', title: 'Connection lost', tone: 'border-rose/30 bg-rose/5 text-rose' },
}

export function Notice({ code, message, onRetry }: { code: NoticeCode; message: string; onRetry?: () => void }) {
  const n = NOTICES[code] ?? NOTICES.AGENT_ERROR
  // Show the server's detail only where it adds something to the title.
  const detail = code === 'GATE_BLOCKED' || code === 'NETWORK' ? message : ''
  return (
    <div role="status" className={`flex animate-rise items-start gap-2 rounded-xl border px-3 py-2 text-sm ${n.tone}`}>
      <span aria-hidden>{n.emoji}</span>
      <div className="min-w-0 flex-1">
        <div className="font-medium">{n.title}</div>
        {detail && <div className="mt-0.5 text-xs opacity-80">{detail}</div>}
      </div>
      {onRetry && (
        <button type="button" onClick={onRetry} className="shrink-0 rounded-lg px-2 py-0.5 text-xs underline-offset-2 hover:underline">
          Try again
        </button>
      )}
    </div>
  )
}
