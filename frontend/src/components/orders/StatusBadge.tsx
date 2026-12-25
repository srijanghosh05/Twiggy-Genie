import { STAGE_INFO } from '../../lib/format'
import type { OrderStatus } from '../../lib/genieTypes'

const TONE: Record<OrderStatus, string> = {
  PLACED: 'border-saffron/40 text-saffron',
  ACCEPTED: 'border-saffron/40 text-saffron',
  PREPARING: 'border-saffron/40 text-saffron',
  OUT_FOR_DELIVERY: 'border-amber/40 text-amber',
  DELIVERED: 'border-mint/40 text-mint',
  CANCELLED: 'border-rose/40 text-rose',
}

export function StatusBadge({ status }: { status: OrderStatus }) {
  return (
    <span aria-live="polite" data-testid="order-status"
      className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium ${TONE[status]}`}>
      <span aria-hidden>{STAGE_INFO[status].emoji}</span> {STAGE_INFO[status].label}
    </span>
  )
}
