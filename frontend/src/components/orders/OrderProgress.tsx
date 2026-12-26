import { useState } from 'react'
import { clock, STAGE_INFO } from '../../lib/format'
import { ORDER_STAGES, type OrderStage, type OrderStatus, type TimelineEntry } from '../../lib/genieTypes'
import { Confetti } from './Confetti'

/** The 5-step road 🧾 ✅ 👨‍🍳 🛵 🎉. A cancelled order stops at its last reached stage. */
export function OrderProgress({ status, timeline }: { status: OrderStatus; timeline: TimelineEntry[] }) {
  const [first] = useState(status) // celebrate only a delivery seen live, not every old order that's opened
  const reached = new Map(timeline.map((t) => [t.stage, t.at]))
  const cancelled = status === 'CANCELLED'
  const active = !cancelled && status !== 'DELIVERED'
  const currentIdx = cancelled
    ? Math.max(...ORDER_STAGES.map((s, i) => (reached.has(s) ? i : -1)))
    : ORDER_STAGES.indexOf(status as OrderStage)
  const pct = Math.max(0, currentIdx) / (ORDER_STAGES.length - 1) * 100

  return (
    <div className="relative">
      {/* The road runs from the first icon's centre to the last (5 equal columns: 10% to 90%). */}
      <div className="absolute left-[10%] right-[10%] top-[18px] h-1 -translate-y-1/2 rounded-full bg-line" aria-hidden>
        <div className={`h-full rounded-full transition-[width] duration-1000 ease-in-out ${cancelled ? 'bg-danger' : 'bg-turmeric'}`}
          style={{ width: `${pct}%` }} />
        {/* A light runs along the next stretch while the order is on the move. */}
        {active && (
          <div className="absolute inset-y-0 w-1/4 overflow-hidden" style={{ left: `${pct}%` }}>
            <div className="h-full w-1/2 animate-travel rounded-full bg-turmeric" />
          </div>
        )}
      </div>
      <ol className="relative grid grid-cols-5" aria-label="Order progress">
        {ORDER_STAGES.map((stage, i) => {
          const done = i <= currentIdx
          const isCurrent = i === currentIdx && active
          const at = reached.get(stage)
          return (
            <li key={stage} className="flex flex-col items-center text-center leading-tight"
              aria-current={i === currentIdx ? 'step' : undefined}>
              <span className={`mb-1.5 grid size-9 place-items-center rounded-full border-2 bg-surface text-base transition duration-500
                ${done ? (cancelled ? 'border-danger' : 'border-turmeric') : 'border-line'}
                ${isCurrent ? 'scale-110 ring-4 ring-turmeric/30' : ''}`}>
                <span className={`transition duration-500 ${done ? '' : 'opacity-35 grayscale'}
                  ${isCurrent ? (stage === 'OUT_FOR_DELIVERY' ? 'animate-ride' : 'animate-bob') : ''}`}>{STAGE_INFO[stage].emoji}</span>
              </span>
              <span className={`text-sm ${isCurrent ? 'font-semibold' : done ? '' : 'text-muted'}`}>{STAGE_INFO[stage].label}</span>
              {at && <span className="text-xs tabular-nums text-muted">{clock(at)}</span>}
            </li>
          )
        })}
      </ol>
      {status === 'DELIVERED' && first !== 'DELIVERED' && <Confetti />}
    </div>
  )
}
