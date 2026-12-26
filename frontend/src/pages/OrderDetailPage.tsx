import { Link, useParams } from 'react-router-dom'
import { PageShell } from '../components/layout/PageShell'
import { CancelOrder } from '../components/orders/CancelOrder'
import { OrderProgress } from '../components/orders/OrderProgress'
import { StatusBadge } from '../components/orders/StatusBadge'
import { Bill, BillItems } from '../components/ui/Bill'
import { buttonClass } from '../components/ui/buttonClass'
import { Spinner } from '../components/ui/Spinner'
import { Totals } from '../components/ui/Totals'
import { useOrderTracking } from '../hooks/useOrderTracking'
import { usePageTitle } from '../hooks/usePageTitle'
import { clock, STAGE_INFO, when } from '../lib/format'
import { paths } from '../lib/routes'

export function OrderDetailPage() {
  const { orderId = '' } = useParams()
  const { order, error, notFound, cancel, cancelling } = useOrderTracking(orderId)
  usePageTitle(order ? `Order from ${order.restaurant_name || 'your restaurant'}` : 'Order')
  const back = { to: paths.orders, label: 'My orders' }

  if (!order) {
    return (
      <PageShell back={back}>
        {error ? (
          <div className="space-y-4">
            <p className="text-lg text-danger">{notFound ? "This order doesn't exist or isn't yours." : error}</p>
            <Link to={paths.orders} className={buttonClass('outline')}>See all orders</Link>
          </div>
        ) : <Spinner label="Loading order" />}
      </PageShell>
    )
  }

  const { status } = order
  const done = status === 'DELIVERED' || status === 'CANCELLED'
  return (
    <PageShell back={back}>
      <article aria-label="Order details" data-order-id={order.id} className="space-y-8">
        <header className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h1 className="text-4xl font-bold leading-tight font-stretch-semi-condensed">{order.restaurant_name || 'Your order'}</h1>
            <p className="mt-1 text-muted">Placed {when(order.placed_at)}, order #{order.id.slice(0, 8)}</p>
          </div>
          <StatusBadge status={status} />
        </header>

        <div className="rounded-xl border border-line bg-surface px-2 py-5 sm:px-5">
          <OrderProgress status={status} timeline={order.timeline} />
          <div className="mx-3 mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-4 sm:mx-0">
            <span>
              {status === 'DELIVERED' && '🎉 Delivered. Enjoy your meal!'}
              {status === 'CANCELLED' && 'This order was cancelled.'}
              {!done && <>Arriving by <strong className="font-semibold">{clock(order.estimated_delivery_at)}</strong>. This page updates by itself.</>}
            </span>
            <CancelOrder status={status} cancel={cancel} cancelling={cancelling} />
          </div>
          {error && <p className="mx-3 mt-2 text-sm text-warn sm:mx-0">{error}</p>}
        </div>

        <div className="grid items-start gap-8 sm:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
          <Bill label="Items">
            <h2 className="border-b-2 border-dashed border-line px-5 pb-3 pt-5 text-center text-xl font-bold leading-tight">Your bill</h2>
            <div className="px-5 py-4"><BillItems items={order.items} /></div>
            <Totals subtotal={order.subtotal} deliveryFee={order.delivery_fee} total={order.total}
              className="mx-5 border-t-2 border-dashed border-line py-3" />
          </Bill>

          <div className="space-y-6">
            <section aria-label="Timeline">
              <h2 className="mb-2 text-xl font-bold">Timeline</h2>
              <ol className="space-y-2">
                {order.timeline.map((t) => (
                  <li key={t.stage} className="flex justify-between gap-3">
                    <span>{STAGE_INFO[t.stage].emoji} {STAGE_INFO[t.stage].label}</span>
                    <span className="tabular-nums text-muted">{clock(t.at)}</span>
                  </li>
                ))}
              </ol>
            </section>
            {order.address && <p className="text-muted">Delivering to {order.address}</p>}
          </div>
        </div>
      </article>
    </PageShell>
  )
}
