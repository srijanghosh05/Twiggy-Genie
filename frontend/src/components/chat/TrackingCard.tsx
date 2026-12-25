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
    return <div className="glass rounded-2xl px-4 py-3 text-sm text-rose">Couldn't load order #{orderId.slice(0, 8)}: {error}</div>
  }
  if (!order) return <div className="glass rounded-2xl px-4 py-3"><Spinner label="Loading your order" /></div>

  const status = order.status
  const delivered = status === 'DELIVERED'
  const cancelled = status === 'CANCELLED'
  const deliveredAt = order.timeline.find((t) => t.stage === 'DELIVERED')?.at
  const itemCount = order.items.reduce((n, i) => n + i.qty, 0)

  return (
    <section aria-label="Order tracking" data-order-id={order.id} className="glass animate-rise space-y-4 rounded-2xl p-4">
      <header className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <Link to={paths.order(order.id)} title="Order details" className="text-xs text-ink-400 hover:text-ink-100 hover:underline">
            🧾 Order #{order.id.slice(0, 8)}
          </Link>
          <div className="truncate font-medium">{order.restaurant_name || 'Your order'}</div>
          <div className="text-xs text-ink-400">{itemCount} item{itemCount === 1 ? '' : 's'} · {rupees(order.total)}</div>
        </div>
        <StatusBadge status={status} />
      </header>

      <OrderProgress status={status} timeline={order.timeline} />

      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span className="text-ink-300">
          {delivered && deliveredAt && <>Delivered at {clock(deliveredAt)}. Enjoy! 🍽️</>}
          {cancelled && 'This order was cancelled.'}
          {!delivered && !cancelled && <>🕒 ETA {order.eta_minutes} min · by {clock(order.estimated_delivery_at)}</>}
        </span>
        <CancelOrder status={status} cancel={cancel} cancelling={cancelling} />
      </div>
      {error && <p className="text-xs text-amber">{error}</p>}
    </section>
  )
}
