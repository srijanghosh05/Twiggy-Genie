import { clock, STAGE_INFO } from '../../lib/format'
import { ORDER_STAGES, type OrderStage, type OrderStatus, type TimelineEntry } from '../../lib/genieTypes'

/** The 5-step bar 🧾 ✅ 👨‍🍳 🛵 🎉. A cancelled order stops at its last reached stage. */
export function OrderProgress({ status, timeline }: { status: OrderStatus; timeline: TimelineEntry[] }) {
  const reached = new Map(timeline.map((t) => [t.stage, t.at]))
  const cancelled = status === 'CANCELLED'
  const currentIdx = cancelled
    ? Math.max(...ORDER_STAGES.map((s, i) => (reached.has(s) ? i : -1)))
    : ORDER_STAGES.indexOf(status as OrderStage)
  const pct = Math.max(0, currentIdx) / (ORDER_STAGES.length - 1) * 100

  return (
    <div className="relative">
      {/* The line runs from the first icon's centre to the last (5 equal columns: 10% to 90%). */}
      <div className="absolute left-[10%] right-[10%] top-3.5 h-1 -translate-y-1/2 rounded-full bg-white/10" aria-hidden>
        <div className={`h-full rounded-full transition-all duration-700 ${cancelled ? 'bg-rose/60' : 'accent-gradient'}`}
          style={{ width: `${pct}%` }} />
      </div>
      <ol className="relative grid grid-cols-5" aria-label="Order progress">
        {ORDER_STAGES.map((stage, i) => {
          const done = i <= currentIdx
          const isCurrent = i === currentIdx && !cancelled && status !== 'DELIVERED'
          const at = reached.get(stage)
          return (
            <li key={stage} className="flex flex-col items-center gap-1 text-center"
              aria-current={i === currentIdx ? 'step' : undefined}>
              <span className={`grid size-7 place-items-center rounded-full border text-sm transition
                ${done ? (cancelled ? 'border-rose/40 bg-ink-800' : 'border-saffron/50 bg-ink-800') : 'border-white/10 bg-ink-900 opacity-40 grayscale'}
                ${isCurrent ? 'ring-2 ring-saffron/40 motion-safe:animate-pulse' : ''}`}>
                {STAGE_INFO[stage].emoji}
              </span>
              <span className={`text-[11px] leading-tight ${done ? 'text-ink-100' : 'text-ink-400'}`}>{STAGE_INFO[stage].label}</span>
              {at && <span className="text-[10px] tabular-nums text-ink-400">{clock(at)}</span>}
            </li>
          )
        })}
      </ol>
    </div>
  )
}
