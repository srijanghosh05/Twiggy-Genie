import type { Preview } from '../../lib/genieTypes'
import { rupees } from '../../lib/profile'
import { Bill, BillItems } from '../ui/Bill'
import { Button } from '../ui/Button'
import { Totals } from '../ui/Totals'

const HIGH_VALUE = 2000

interface Props {
  preview: Preview
  /** Latest preview with no order after it, and Genie isn't busy. */
  actionable: boolean
  /** The cart was edited in the panel after this preview. */
  stale: boolean
  /** An order was placed from this preview: the bill gets its stamp. */
  ordered: boolean
  /** Arriving now, not a reopened chat: print it. */
  live: boolean
  onConfirm: () => void
  onChange: () => void
}

export function PreviewCard({ preview, actionable, stale, ordered, live, onConfirm, onChange }: Props) {
  const highValue = preview.high_value || preview.total > HIGH_VALUE
  return (
    <Bill label="Order preview" print={live} className="max-w-md">
      <header className="border-b-2 border-dashed border-line px-5 pb-3 pt-5 text-center">
        <h3 className="text-2xl font-bold leading-tight font-stretch-semi-condensed">{preview.restaurant.name}</h3>
        <p className="text-muted">{actionable ? 'Order preview, nothing placed yet' : 'Order preview'}</p>
        {highValue && (
          <span className="mt-2 inline-block rounded-md bg-warn/12 px-2 py-0.5 text-sm font-semibold text-warn">💎 High value</span>
        )}
      </header>
      <div className="px-5 py-4"><BillItems items={preview.items} /></div>
      <Totals subtotal={preview.subtotal} deliveryFee={preview.delivery_fee} total={preview.total}
        className="mx-5 border-t-2 border-dashed border-line py-3" />
      <div className="relative mx-5 border-t-2 border-dashed border-line py-3 leading-snug">
        Arrives in about <strong className="font-semibold">{preview.eta_minutes} min</strong>
        {preview.address && <span className="block text-muted">Delivering to {preview.address}</span>}
        {ordered && (
          <span className={`absolute right-0 top-2 -rotate-6 rounded-md border-3 border-ok bg-surface px-2 py-1 text-lg font-extrabold leading-none text-ok ${live ? 'animate-stamp' : ''}`}>
            Order placed
          </span>
        )}
      </div>
      {(preview.over_budget || highValue) && (
        <div className="mx-5 mb-3 space-y-1 rounded-md bg-warn/12 px-3 py-2 text-sm leading-snug text-warn">
          {preview.over_budget && <p>This is {rupees(preview.total - preview.budget)} over your {rupees(preview.budget)} budget.</p>}
          {highValue && <p>Orders above {rupees(HIGH_VALUE)} need a second yes after Genie's warning.</p>}
        </div>
      )}
      {actionable && (
        <div className="flex flex-wrap items-center gap-2 px-5 pb-4 pt-1">
          {stale ? (
            <p className="basis-full text-sm text-warn">Cart changed. Ask Genie to preview again before ordering.</p>
          ) : (
            <Button onClick={onConfirm} className="flex-1 whitespace-nowrap">✅ Yes, place it</Button>
          )}
          <Button variant="outline" onClick={onChange} className="flex-1 whitespace-nowrap">✏️ Change something</Button>
        </div>
      )}
    </Bill>
  )
}
