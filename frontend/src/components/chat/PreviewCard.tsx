import type { Preview } from '../../lib/genieTypes'
import { rupees } from '../../lib/profile'

export const HIGH_VALUE = 2000

interface Props {
  preview: Preview
  /** Latest preview with no order after it, and Genie isn't busy. */
  actionable: boolean
  /** The cart was edited in the panel after this preview. */
  stale: boolean
  onConfirm: () => void
  onChange: () => void
}

export function PreviewCard({ preview, actionable, stale, onConfirm, onChange }: Props) {
  const highValue = preview.high_value || preview.total > HIGH_VALUE
  return (
    <section aria-label="Order preview" className="glass animate-rise overflow-hidden rounded-2xl">
      <header className="flex items-center justify-between gap-2 border-b border-white/5 px-4 py-3">
        <div className="min-w-0">
          <div className="text-xs uppercase tracking-wide text-ink-400">🧾 Order preview</div>
          <div className="truncate font-medium">{preview.restaurant.name}</div>
        </div>
        {highValue && (
          <span className="shrink-0 rounded-full border border-amber/40 bg-amber/10 px-2 py-0.5 text-xs font-medium text-amber">
            💎 High value
          </span>
        )}
      </header>
      <ul className="divide-y divide-white/5 px-4 text-sm">
        {preview.items.map((it) => (
          <li key={it.dish_id} className="flex justify-between gap-3 py-2">
            <span className="min-w-0"><span className="text-ink-400">{it.qty} ×</span> {it.name}</span>
            <span className="shrink-0 tabular-nums text-ink-300">{rupees(it.line_total)}</span>
          </li>
        ))}
      </ul>
      <dl className="space-y-1 border-t border-white/5 px-4 py-3 text-sm">
        <div className="flex justify-between text-ink-400"><dt>Subtotal</dt><dd className="tabular-nums">{rupees(preview.subtotal)}</dd></div>
        <div className="flex justify-between text-ink-400"><dt>Delivery</dt><dd className="tabular-nums">{rupees(preview.delivery_fee)}</dd></div>
        <div className="flex justify-between text-base font-semibold"><dt>Total</dt><dd className="tabular-nums">{rupees(preview.total)}</dd></div>
        <div className="flex justify-between text-ink-400"><dt>ETA</dt><dd>🕒 {preview.eta_minutes} min</dd></div>
      </dl>
      {(preview.over_budget || highValue) && (
        <div className="space-y-1 px-4 pb-3 text-xs">
          {preview.over_budget && (
            <p className="rounded-lg border border-amber/30 bg-amber/5 px-2.5 py-1.5 text-amber">
              ⚠️ {rupees(preview.total)} is over your {rupees(preview.budget)} budget.
            </p>
          )}
          {highValue && (
            <p className="rounded-lg border border-amber/30 bg-amber/5 px-2.5 py-1.5 text-amber">
              Orders above {rupees(HIGH_VALUE)} need a second yes after Genie's warning.
            </p>
          )}
        </div>
      )}
      {actionable && (
        <div className="flex flex-wrap gap-2 border-t border-white/5 px-4 py-3">
          {stale ? (
            <p className="text-xs text-amber">🛒 Cart changed. Ask Genie to preview again before ordering.</p>
          ) : (
            <button type="button" onClick={onConfirm}
              className="accent-gradient rounded-xl px-3.5 py-2 text-sm font-semibold text-ink-950 hover:brightness-110">
              ✅ Yes, place it
            </button>
          )}
          <button type="button" onClick={onChange}
            className="rounded-xl border border-white/10 px-3.5 py-2 text-sm text-ink-100 hover:bg-white/5">
            ✏️ Change something
          </button>
        </div>
      )}
    </section>
  )
}
