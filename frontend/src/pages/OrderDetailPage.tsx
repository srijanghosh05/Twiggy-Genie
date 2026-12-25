import { Link, useParams } from 'react-router-dom'
import { PageShell } from '../components/layout/PageShell'
import { CancelOrder } from '../components/orders/CancelOrder'
import { OrderProgress } from '../components/orders/OrderProgress'
import { StatusBadge } from '../components/orders/StatusBadge'
import { Spinner } from '../components/ui/Spinner'
import { useOrderTracking } from '../hooks/useOrderTracking'
import { clock, STAGE_INFO, when } from '../lib/format'
import { rupees } from '../lib/profile'
import { paths } from '../lib/routes'

export function OrderDetailPage() {
  const { orderId = '' } = useParams()
  const { order, error, notFound, cancel, cancelling } = useOrderTracking(orderId)
  const back = { to: paths.orders, label: 'My orders' }

  if (!order) {
    return (
      <PageShell back={back}>
        {error ? (
          <div className="glass space-y-3 rounded-2xl p-6 text-center">
            <p className="text-rose">{notFound ? "This order doesn't exist or isn't yours." : error}</p>
            <Link to={paths.orders} className="inline-block rounded-xl border border-white/10 px-3 py-2 text-sm hover:bg-white/5">See all orders</Link>
          </div>
        ) : <div className="glass rounded-2xl p-6"><Spinner label="Loading order" /></div>}
      </PageShell>
    )
  }

  const { status } = order
  const done = status === 'DELIVERED' || status === 'CANCELLED'
  return (
    <PageShell back={back}>
      <article aria-label="Order details" data-order-id={order.id} className="glass animate-rise space-y-6 rounded-3xl p-6 sm:p-8">
        <header className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h1 className="truncate text-2xl font-semibold tracking-tight">{order.restaurant_name || 'Your order'}</h1>
            <p className="mt-1 text-sm text-ink-400">Order #{order.id.slice(0, 8)} · placed {when(order.placed_at)}</p>
          </div>
          <StatusBadge status={status} />
        </header>

        <OrderProgress status={status} timeline={order.timeline} />

        <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <span className="text-ink-300">
            {status === 'DELIVERED' && '🎉 Delivered. Enjoy your meal!'}
            {status === 'CANCELLED' && 'This order was cancelled.'}
            {!done && <>🕒 ETA {order.eta_minutes} min · by {clock(order.estimated_delivery_at)} · updates live</>}
          </span>
          <CancelOrder status={status} cancel={cancel} cancelling={cancelling} />
        </div>
        {error && <p className="text-xs text-amber">{error}</p>}

        <section aria-label="Timeline">
          <h2 className="mb-2 text-sm font-medium text-ink-300">Timeline</h2>
          <ol className="space-y-1.5 border-l border-white/10 pl-4 text-sm">
            {order.timeline.map((t) => (
              <li key={t.stage} className="relative flex justify-between gap-3">
                <span aria-hidden className={`absolute -left-[21px] top-1.5 size-2 rounded-full ${t.stage === 'CANCELLED' ? 'bg-rose' : 'bg-saffron'}`} />
                <span>{STAGE_INFO[t.stage].emoji} {STAGE_INFO[t.stage].label}</span>
                <span className="tabular-nums text-ink-400">{clock(t.at)}</span>
              </li>
            ))}
          </ol>
        </section>

        <section aria-label="Items">
          <h2 className="mb-2 text-sm font-medium text-ink-300">Items</h2>
          <ul className="divide-y divide-white/5 text-sm">
            {order.items.map((it) => (
              <li key={it.dish_id} className="flex justify-between gap-3 py-2">
                <span className="min-w-0"><span className="text-ink-400">{it.qty} ×</span> {it.name}</span>
                <span className="shrink-0 tabular-nums text-ink-300">{rupees(it.line_total)}</span>
              </li>
            ))}
          </ul>
          <dl className="mt-2 space-y-1 border-t border-white/5 pt-3 text-sm">
            <div className="flex justify-between text-ink-400"><dt>Subtotal</dt><dd className="tabular-nums">{rupees(order.subtotal)}</dd></div>
            <div className="flex justify-between text-ink-400"><dt>Delivery fee</dt><dd className="tabular-nums">{rupees(order.delivery_fee)}</dd></div>
            <div className="flex justify-between text-base font-semibold"><dt>Total</dt><dd className="tabular-nums">{rupees(order.total)}</dd></div>
          </dl>
        </section>

        {order.address && <p className="text-sm text-ink-400">📍 Delivering to {order.address}</p>}
      </article>
    </PageShell>
  )
}
