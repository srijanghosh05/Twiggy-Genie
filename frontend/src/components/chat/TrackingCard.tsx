import { useState } from 'react'
import { useOrderTracking } from '../../hooks/useOrderTracking'
import { ApiError } from '../../lib/api'
import { CANCELLABLE } from '../../lib/genieTypes'
import { rupees } from '../../lib/profile'
import { clock, STAGE_INFO } from '../../lib/format'
import { OrderProgress } from '../orders/OrderProgress'
import { Spinner } from '../ui/Spinner'
import { useToast } from '../ui/Toast'

/** Shown after order_placed: live progress from GET /orders/{id}/events, ETA and Cancel. */
export function TrackingCard({ orderId, onCancelled }: { orderId: string; onCancelled?: () => void }) {
  const { order, error, cancel, cancelling } = useOrderTracking(orderId)
  const toast = useToast()
  const [confirming, setConfirming] = useState(false)

  if (error && !order) {
    return <div className="glass rounded-2xl px-4 py-3 text-sm text-rose">Couldn't load order {orderId}: {error}</div>
  }
  if (!order) return <div className="glass rounded-2xl px-4 py-3"><Spinner label="Loading your order" /></div>

  const status = order.status
  const delivered = status === 'DELIVERED'
  const cancelled = status === 'CANCELLED'
  const deliveredAt = order.timeline.find((t) => t.stage === 'DELIVERED')?.at
  const itemCount = order.items.reduce((n, i) => n + i.qty, 0)

  const doCancel = async () => {
    setConfirming(false)
    try {
      await cancel()
      toast('Order cancelled.', 'success')
      onCancelled?.()
    } catch (e) {
      toast(e instanceof ApiError ? e.message : 'Could not cancel the order', 'error')
    }
  }

  return (
    <section aria-label="Order tracking" data-order-id={order.id} className="glass animate-rise space-y-4 rounded-2xl p-4">
      <header className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-xs text-ink-400" title={order.id}>🧾 Order #{order.id.slice(0, 8)}</div>
          <div className="truncate font-medium">{order.restaurant_name || 'Your order'}</div>
          <div className="text-xs text-ink-400">
            {itemCount} item{itemCount === 1 ? '' : 's'} · {rupees(order.total)}
          </div>
        </div>
        <span aria-live="polite" data-testid="order-status"
          className={`shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium ${
            cancelled ? 'border-rose/40 text-rose' : delivered ? 'border-mint/40 text-mint' : 'border-saffron/40 text-saffron'}`}>
          {STAGE_INFO[status].emoji} {STAGE_INFO[status].label}
        </span>
      </header>

      <OrderProgress status={status} timeline={order.timeline} />

      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span className="text-ink-300">
          {delivered && deliveredAt && <>Delivered at {clock(deliveredAt)}. Enjoy! 🍽️</>}
          {cancelled && 'This order was cancelled.'}
          {!delivered && !cancelled && <>🕒 ETA {order.eta_minutes} min · by {clock(order.estimated_delivery_at)}</>}
        </span>
        {CANCELLABLE.includes(status) && (confirming ? (
          <span className="flex items-center gap-2">
            <span className="text-xs text-ink-400">Cancel this order?</span>
            <button type="button" onClick={doCancel} disabled={cancelling}
              className="rounded-lg border border-rose/40 bg-rose/10 px-2.5 py-1 text-xs text-rose hover:bg-rose/20 disabled:opacity-50">
              Yes, cancel
            </button>
            <button type="button" onClick={() => setConfirming(false)} className="rounded-lg px-2.5 py-1 text-xs text-ink-300 hover:bg-white/5">
              Keep it
            </button>
          </span>
        ) : (
          <button type="button" onClick={() => setConfirming(true)}
            className="rounded-lg border border-white/10 px-2.5 py-1 text-xs text-ink-300 hover:border-rose/40 hover:text-rose">
            Cancel order
          </button>
        ))}
      </div>
      {error && <p className="text-xs text-amber">{error}</p>}
    </section>
  )
}
