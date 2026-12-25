import { ChevronRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { PageShell } from '../components/layout/PageShell'
import { StatusBadge } from '../components/orders/StatusBadge'
import { Spinner } from '../components/ui/Spinner'
import { useOrders } from '../hooks/useOrders'
import { when } from '../lib/format'
import type { Order } from '../lib/genieTypes'
import { rupees } from '../lib/profile'
import { paths } from '../lib/routes'

function itemsLine(o: Order): string {
  const names = o.items.map((i) => `${i.name}${i.qty > 1 ? ` × ${i.qty}` : ''}`)
  return names.length > 3 ? `${names.slice(0, 3).join(', ')} +${names.length - 3} more` : names.join(', ')
}

export function OrdersPage() {
  const { orders, error, reload } = useOrders()
  return (
    <PageShell>
      <h1 className="mb-4 text-2xl font-semibold tracking-tight">📦 My orders</h1>

      {orders === null && !error && <div className="glass rounded-2xl p-6"><Spinner label="Loading your orders" /></div>}

      {error && orders === null && (
        <div className="glass space-y-3 rounded-2xl p-6 text-center">
          <p className="text-rose">{error}</p>
          <button type="button" onClick={reload} className="rounded-xl border border-white/10 px-3 py-2 text-sm hover:bg-white/5">
            Try again
          </button>
        </div>
      )}

      {orders?.length === 0 && (
        <div className="glass space-y-3 rounded-2xl p-8 text-center">
          <div aria-hidden className="text-4xl">🍽️</div>
          <p className="text-ink-300">No orders yet.</p>
          <Link to="/" className="accent-gradient inline-block rounded-xl px-4 py-2 text-sm font-semibold text-ink-950 hover:brightness-110">
            ✨ Ask Genie for something tasty
          </Link>
        </div>
      )}

      {orders && orders.length > 0 && (
        <ul className="space-y-2" aria-label="Orders">
          {orders.map((o) => (
            <li key={o.id}>
              <Link to={paths.order(o.id)}
                className="glass flex animate-rise items-center gap-3 rounded-2xl p-4 transition hover:border-saffron/30">
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-medium">{o.restaurant_name || 'Order'}</span>
                    <StatusBadge status={o.status} />
                  </div>
                  <div className="truncate text-sm text-ink-300">{itemsLine(o)}</div>
                  <div className="text-xs text-ink-400">
                    <span className="tabular-nums">{rupees(o.total)}</span> · {when(o.placed_at)} · #{o.id.slice(0, 8)}
                  </div>
                </div>
                <ChevronRight size={18} className="shrink-0 text-ink-400" aria-hidden />
              </Link>
            </li>
          ))}
        </ul>
      )}
      {error && orders !== null && <p className="mt-3 text-xs text-amber">Couldn't refresh: {error}</p>}
    </PageShell>
  )
}
