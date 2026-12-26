import { rupees } from '../../lib/profile'
import { Bump } from './Bump'

/** The money part of a cart, bill or order. */
export function Totals({ subtotal, deliveryFee, total, className = '' }: {
  subtotal: number
  deliveryFee: number
  total: number
  className?: string
}) {
  return (
    <dl className={`space-y-0.5 tabular-nums ${className}`}>
      <div className="flex justify-between text-muted"><dt>Subtotal</dt><dd><Bump value={rupees(subtotal)} /></dd></div>
      <div className="flex justify-between text-muted"><dt>Delivery fee</dt><dd>{rupees(deliveryFee)}</dd></div>
      <div className="flex items-baseline justify-between pt-1 text-xl font-bold"><dt>Total</dt><dd><Bump value={rupees(total)} /></dd></div>
    </dl>
  )
}
