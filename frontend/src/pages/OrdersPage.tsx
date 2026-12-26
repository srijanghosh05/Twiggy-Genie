import { Link } from 'react-router-dom'
import { PageShell } from '../components/layout/PageShell'
import { StatusBadge } from '../components/orders/StatusBadge'
import { Button } from '../components/ui/Button'
import { buttonClass } from '../components/ui/buttonClass'
import { Spinner } from '../components/ui/Spinner'
import { useOrders } from '../hooks/useOrders'
import { usePageTitle } from '../hooks/usePageTitle'
import { when } from '../lib/format'
import { ORDER_STAGES, type Order, type OrderStage } from '../lib/genieTypes'
import { rupees } from '../lib/profile'
import { paths } from '../lib/routes'

function itemsLine(o: Order): string {
  const names = o.items.map((i) => `${i.name}${i.qty > 1 ? ` × ${i.qty}` : ''}`)
  return names.length > 3 ? `${names.slice(0, 3).join(', ')} +${names.length - 3} more` : names.join(', ')
}

/** Five segments, filled up to the current stage. The badge says the same in words. */
function StageBar({ order }: { order: Order }) {
  const at = ORDER_STAGES.indexOf(order.status as OrderStage)
  if (at < 0 || order.status === 'DELIVERED') return null
  return (
    <span aria-hidden className="mt-3 grid grid-cols-5 gap-1">
      {ORDER_STAGES.map((s, i) => (
        <span key={s} className={`h-1.5 overflow-hidden rounded-full transition-colors duration-500 ${i <= at ? 'bg-turmeric' : 'bg-line'}`}>
          {i === at + 1 && <span className="block h-full w-1/2 animate-travel rounded-full bg-turmeric" />}
        </span>
      ))}
    </span>
  )
}

export function OrdersPage() {
  usePageTitle('My orders')
  const { orders, error, reload } = useOrders()
  return (
    <PageShell>
      <h1 className="mb-5 text-4xl font-bold leading-tight font-stretch-semi-condensed">My orders</h1>

      {orders === null && !error && <Spinner label="Loading your orders" />}

      {error && orders === null && (
        <div className="space-y-3">
          <p className="text-danger">{error}</p>
          <Button variant="outline" onClick={reload}>Try again</Button>
        </div>
      )}

      {orders?.length === 0 && (
        <div className="space-y-4 border-t border-line pt-5">
          <div>
            <p className="text-xl font-semibold">No orders yet.</p>
            <p className="text-muted">Once you order, you can follow it here from the kitchen to your door.</p>
          </div>
          <Link to="/" className={buttonClass()}>Ask Genie for something tasty</Link>
        </div>
      )}

      {orders && orders.length > 0 && (
        <ul className="divide-y divide-line border-y border-line" aria-label="Orders">
          {orders.map((o) => (
            <li key={o.id}>
              <Link to={paths.order(o.id)} className="block py-4 transition-colors hover:bg-sunken sm:-mx-3 sm:px-3">
                <span className="flex items-start justify-between gap-3">
                  <span className="min-w-0 truncate text-xl font-bold leading-tight">{o.restaurant_name || 'Order'}</span>
                  <StatusBadge status={o.status} />
                </span>
                <span className="mt-1 flex items-baseline justify-between gap-3">
                  <span className="min-w-0 truncate">{itemsLine(o)}</span>
                  <span className="shrink-0 font-semibold tabular-nums">{rupees(o.total)}</span>
                </span>
                <span className="block text-sm text-muted">{when(o.placed_at)}, order #{o.id.slice(0, 8)}</span>
                <StageBar order={o} />
              </Link>
            </li>
          ))}
        </ul>
      )}
      {error && orders !== null && <p className="mt-3 text-sm text-warn">Couldn't refresh: {error}</p>}
    </PageShell>
  )
}
