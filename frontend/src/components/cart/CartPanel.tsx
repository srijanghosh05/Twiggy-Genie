import { Minus, Plus, Trash2 } from 'lucide-react'
import { budgetTone } from '../../lib/format'
import type { Cart } from '../../lib/genieTypes'
import { rupees } from '../../lib/profile'
import { Spinner } from '../ui/Spinner'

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

const BAR = { ok: 'bg-mint', near: 'bg-amber', over: 'bg-rose' }
const TEXT = { ok: 'text-mint', near: 'text-amber', over: 'text-rose' }

export function CartPanel({ cart, error, budget, busy, locked, changedNote, onQty, onRemove }: Props) {
  const count = cart?.items.reduce((s, i) => s + i.qty, 0) ?? 0
  return (
    <section aria-label="Cart" className="flex h-full flex-col gap-3 p-4">
      <header className="flex items-baseline justify-between">
        <h2 className="font-semibold">🛒 Your cart</h2>
        {count > 0 && <span className="text-xs text-ink-400">{count} item{count === 1 ? '' : 's'}</span>}
      </header>

      {!cart && !error && <Spinner label="Loading cart" />}
      {error && !cart && <p className="text-sm text-rose">{error}</p>}
      {cart && cart.items.length === 0 && (
        <div className="grid flex-1 place-items-center text-center text-sm text-ink-400">
          <div>
            <div aria-hidden className="mb-2 text-3xl opacity-60">🍽️</div>
            Your cart is empty.<br />Ask Genie to find something tasty.
          </div>
        </div>
      )}

      {cart && cart.items.length > 0 && (
        <>
          {cart.restaurant && (
            <div className="text-sm text-ink-300">
              from <span className="font-medium text-ink-100">{cart.restaurant.name}</span>
              {!cart.restaurant.is_open && <span className="ml-1 text-rose">(closed now)</span>}
            </div>
          )}
          <ul className="min-h-0 flex-1 space-y-2 overflow-y-auto">
            {cart.items.map((it) => {
              const disabled = locked || busy !== null
              return (
                <li key={it.dish_id} className="rounded-xl border border-white/5 bg-white/[0.02] p-2.5">
                  <div className="flex justify-between gap-2 text-sm">
                    <span className="min-w-0 break-words">{it.name}</span>
                    <span className="shrink-0 tabular-nums text-ink-300">{rupees(it.line_total)}</span>
                  </div>
                  <div className="mt-2 flex items-center justify-between">
                    <div className="flex items-center gap-1" role="group" aria-label={`Quantity of ${it.name}`}>
                      <button type="button" disabled={disabled} onClick={() => onQty(it.dish_id, it.qty - 1)}
                        aria-label={`One less ${it.name}`}
                        className="grid size-7 place-items-center rounded-lg border border-white/10 hover:bg-white/5 disabled:opacity-40">
                        <Minus size={13} />
                      </button>
                      <span className="w-7 text-center text-sm tabular-nums" aria-live="polite">{busy === it.dish_id ? '…' : it.qty}</span>
                      <button type="button" disabled={disabled} onClick={() => onQty(it.dish_id, it.qty + 1)}
                        aria-label={`One more ${it.name}`}
                        className="grid size-7 place-items-center rounded-lg border border-white/10 hover:bg-white/5 disabled:opacity-40">
                        <Plus size={13} />
                      </button>
                    </div>
                    <span className="flex items-center gap-2">
                      <span className="text-xs text-ink-400">{rupees(it.unit_price)} each</span>
                      <button type="button" disabled={disabled} onClick={() => onRemove(it.dish_id)}
                        aria-label={`Remove ${it.name}`}
                        className="grid size-7 place-items-center rounded-lg text-ink-400 hover:bg-rose/10 hover:text-rose disabled:opacity-40">
                        <Trash2 size={14} />
                      </button>
                    </span>
                  </div>
                </li>
              )
            })}
          </ul>

          <dl className="space-y-1 border-t border-white/5 pt-3 text-sm">
            <div className="flex justify-between text-ink-400"><dt>Subtotal</dt><dd className="tabular-nums">{rupees(cart.subtotal)}</dd></div>
            <div className="flex justify-between text-ink-400"><dt>Delivery fee</dt><dd className="tabular-nums">{rupees(cart.delivery_fee)}</dd></div>
            <div className="flex justify-between text-base font-semibold"><dt>Total</dt><dd className="tabular-nums">{rupees(cart.total)}</dd></div>
            {cart.eta_minutes != null && (
              <div className="flex justify-between text-ink-400"><dt>ETA</dt><dd>🕒 {cart.eta_minutes} min</dd></div>
            )}
          </dl>

          <BudgetBar total={cart.total} budget={budget} />
          {locked && <p className="text-xs text-ink-400">Genie is working… you can edit the cart when it's done.</p>}
        </>
      )}
      {changedNote && (
        <p role="status" className="rounded-lg border border-amber/30 bg-amber/5 px-3 py-2 text-xs text-amber">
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
      <div className="mb-1 flex justify-between text-xs">
        <span className="text-ink-400">Budget</span>
        <span className={TEXT[tone]}>
          {rupees(total)} of {rupees(budget)}{tone === 'over' && ` · ${rupees(total - budget)} over`}
        </span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-white/10" role="meter" aria-label="Budget used"
        aria-valuemin={0} aria-valuemax={budget} aria-valuenow={total} data-tone={tone}>
        <div className={`h-full rounded-full transition-all ${BAR[tone]}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  )
}
