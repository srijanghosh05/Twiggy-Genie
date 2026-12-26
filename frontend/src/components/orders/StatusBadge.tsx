import { STAGE_INFO } from '../../lib/format'
import type { OrderStatus } from '../../lib/genieTypes'

const TONE: Record<OrderStatus, string> = {
  PLACED: 'bg-warn/12 text-warn',
  ACCEPTED: 'bg-warn/12 text-warn',
  PREPARING: 'bg-warn/12 text-warn',
  OUT_FOR_DELIVERY: 'bg-turmeric text-[#231a00]',
  DELIVERED: 'bg-ok/12 text-ok',
  CANCELLED: 'bg-danger/10 text-danger',
}

export function StatusBadge({ status }: { status: OrderStatus }) {
  return (
    <span aria-live="polite" data-testid="order-status"
      className={`inline-flex shrink-0 items-center gap-1.5 rounded-md px-2 py-1 text-sm font-semibold leading-none ${TONE[status]}`}>
      <span aria-hidden>{STAGE_INFO[status].emoji}</span> {STAGE_INFO[status].label}
    </span>
  )
}
