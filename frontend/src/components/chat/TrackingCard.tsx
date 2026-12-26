import { Link } from 'react-router-dom'
import { useOrderTracking } from '../../hooks/useOrderTracking'
import { clock } from '../../lib/format'
import { rupees } from '../../lib/profile'
import { paths } from '../../lib/routes'
import { CancelOrder } from '../orders/CancelOrder'
import { OrderProgress } from '../orders/OrderProgress'
import { StatusBadge } from '../orders/StatusBadge'
import { Spinner } from '../ui/Spinner'

/** Shown after order_placed: live progress from GET /orders/{id}/events, ETA and Cancel. */
export function TrackingCard({ orderId }: { orderId: string }) {
  const { order, error, cancel, cancelling } = useOrderTracking(orderId)

  if (error && !order) {
    return <div className="rounded-lg bg-danger/10 px-4 py-3 text-danger">Couldn't load order #{orderId.slice(0, 8)}: {error}</div>
  }
  if (!order) return <div className="rounded-xl border border-line bg-surface px-5 py-4"><Spinner label="Loading your order" /></div>

  const status = order.status
  const delivered = status === 'DELIVERED'
  const cancelled = status === 'CANCELLED'
  const deliveredAt = order.timeline.find((t) => t.stage === 'DELIVERED')?.at
  const itemCount = order.items.reduce((n, i) => n + i.qty, 0)

  return (
    <section aria-label="Order tracking" data-order-id={order.id} className="max-w-xl animate-send space-y-5 rounded-xl border border-line bg-surface p-5">
      <header className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="truncate text-xl font-bold leading-tight">{order.restaurant_name || 'Your order'}</h3>
          <p className="text-muted">
            {itemCount} item{itemCount === 1 ? '' : 's'}, {rupees(order.total)}.{' '}
            <Link to={paths.order(order.id)} className="whitespace-nowrap underline underline-offset-2 hover:text-fg">Order #{order.id.slice(0, 8)}</Link>
          </p>
        </div>
        <StatusBadge status={status} />
      </header>

      <OrderProgress status={status} timeline={order.timeline} />

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-4">
        <span>
          {delivered && deliveredAt && <>Delivered at {clock(deliveredAt)}. Enjoy! 🍽️</>}
          {cancelled && 'This order was cancelled.'}
          {!delivered && !cancelled && <>Arriving by <strong className="font-semibold">{clock(order.estimated_delivery_at)}</strong></>}
        </span>
        <CancelOrder status={status} cancel={cancel} cancelling={cancelling} />
      </div>
      {error && <p className="text-sm text-warn">{error}</p>}
    </section>
  )
}
