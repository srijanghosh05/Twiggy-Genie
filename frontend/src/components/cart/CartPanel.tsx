import { Minus, Plus, Trash2 } from 'lucide-react'
import { budgetTone } from '../../lib/format'
import type { Cart } from '../../lib/genieTypes'
import { rupees } from '../../lib/profile'
import { Spinner } from '../ui/Spinner'
import { Bump } from '../ui/Bump'
import { Totals } from '../ui/Totals'

interface Props {
  cart: Cart | null
  error: string | null
  budget: number
  /** dish_id being edited */
  busy: string | null
  /** Genie is answering: edits wait until it's done. */
  locked: boolean
  /** Show "Cart changed. Genie will preview again before ordering." */
  changedNote: boolean
  onQty: (dishId: string, qty: number) => void
  onRemove: (dishId: string) => void
}

const BAR = { ok: 'bg-ok', near: 'bg-turmeric', over: 'bg-danger' }
const TEXT = { ok: 'text-muted', near: 'text-warn', over: 'font-semibold text-danger' }
const step = 'grid size-9 place-items-center transition hover:bg-sunken active:scale-90 disabled:opacity-40'

export function CartPanel({ cart, error, budget, busy, locked, changedNote, onQty, onRemove }: Props) {
  const count = cart?.items.reduce((s, i) => s + i.qty, 0) ?? 0
  return (
    <section aria-label="Cart" className="flex h-full flex-col gap-4 p-5">
      <header>
        <h2 className="text-xl font-bold leading-tight">
          Your cart{count > 0 && <span className="font-normal text-muted"> ({count} item{count === 1 ? '' : 's'})</span>}
        </h2>
        {cart?.restaurant && cart.items.length > 0 && (
          <p className="text-muted">
            from {cart.restaurant.name}
            {!cart.restaurant.is_open && <span className="text-danger"> (closed now)</span>}
          </p>
        )}
      </header>

      {!cart && !error && <Spinner label="Loading cart" />}
      {error && !cart && <p className="text-danger">{error}</p>}
      {cart && cart.items.length === 0 && (
        <p className="text-muted">Your cart is empty. Ask Genie to find something tasty and it will show up here.</p>
      )}

      {cart && cart.items.length > 0 && (
        <>
          <ul className="-mr-2 min-h-0 flex-1 divide-y divide-line overflow-y-auto pr-2">
            {cart.items.map((it) => {
              const disabled = locked || busy !== null
              return (
                <li key={it.dish_id} className="animate-send py-3 first:pt-0">
                  <div className="flex justify-between gap-3 leading-snug">
                    <span className="min-w-0 break-words font-medium">{it.name}</span>
                    <span className="shrink-0 tabular-nums"><Bump value={rupees(it.line_total)} /></span>
                  </div>
                  <div className="mt-2 flex items-center gap-3">
                    <div className="flex items-center overflow-hidden rounded-lg border border-line bg-surface" role="group" aria-label={`Quantity of ${it.name}`}>
                      <button type="button" disabled={disabled} onClick={() => onQty(it.dish_id, it.qty - 1)}
                        aria-label={`One less ${it.name}`} className={step}>
                        <Minus size={15} aria-hidden />
                      </button>
                      <span className="w-7 text-center font-semibold tabular-nums" aria-live="polite">{busy === it.dish_id ? '…' : <Bump value={it.qty} />}</span>
                      <button type="button" disabled={disabled} onClick={() => onQty(it.dish_id, it.qty + 1)}
                        aria-label={`One more ${it.name}`} className={step}>
                        <Plus size={15} aria-hidden />
                      </button>
                    </div>
                    {it.qty > 1 && <span className="text-sm text-muted">{rupees(it.unit_price)} each</span>}
                    <button type="button" disabled={disabled} onClick={() => onRemove(it.dish_id)}
                      aria-label={`Remove ${it.name}`}
                      className="ml-auto grid size-9 place-items-center rounded-lg text-muted transition-colors hover:bg-danger/10 hover:text-danger disabled:opacity-40">
                      <Trash2 size={16} aria-hidden />
                    </button>
                  </div>
                </li>
              )
            })}
          </ul>

          <Totals subtotal={cart.subtotal} deliveryFee={cart.delivery_fee} total={cart.total} className="border-t border-line pt-3" />
          <BudgetBar total={cart.total} budget={budget} />
          {cart.eta_minutes != null && <p className="text-muted">Arrives in about {cart.eta_minutes} min</p>}
          {locked && <p className="text-sm text-muted">Genie is working. You can edit the cart when it's done.</p>}
        </>
      )}
      {changedNote && (
        <p role="status" className="animate-pop rounded-lg bg-warn/12 px-3 py-2 text-sm text-warn">
          Cart changed. Genie will preview again before ordering.
        </p>
      )}
    </section>
  )
}

function BudgetBar({ total, budget }: { total: number; budget: number }) {
  const tone = budgetTone(total, budget)
  const pct = Math.min(100, (total / Math.max(1, budget)) * 100)
  return (
    <div>
      <div className="h-2 overflow-hidden rounded-full bg-sunken" role="meter" aria-label="Budget used"
        aria-valuemin={0} aria-valuemax={budget} aria-valuenow={total} data-tone={tone}>
        <div className={`h-full rounded-full transition-[width,background-color] duration-500 ease-out ${BAR[tone]}`} style={{ width: `${pct}%` }} />
      </div>
      <p className={`mt-1 text-sm ${TEXT[tone]}`}>
        {tone === 'over' ? `${rupees(total - budget)} over your ${rupees(budget)} budget` : `${rupees(budget - total)} left of your ${rupees(budget)} budget`}
      </p>
    </div>
  )
}
