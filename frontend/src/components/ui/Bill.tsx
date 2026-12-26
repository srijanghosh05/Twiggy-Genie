import type { ReactNode } from 'react'
import type { CartLine } from '../../lib/genieTypes'
import { rupees } from '../../lib/profile'

/** A paper bill with a torn bottom edge. */
export function Bill({ label, print = false, printDelay = 0, className = '', children }: {
  label: string
  /** Feed it out like a printer when it appears. */
  print?: boolean
  printDelay?: number
  className?: string
  children: ReactNode
}) {
  return (
    <section aria-label={label} className={`bill bill-shadow ${className}`}>
      <div className={`bill-paper ${print ? 'animate-print' : ''}`} style={print ? { animationDelay: `${printDelay}ms` } : undefined}>{children}</div>
    </section>
  )
}

/** "2 × Masala Dosa ........ ₹240" */
export function BillItems({ items }: { items: Pick<CartLine, 'dish_id' | 'name' | 'qty' | 'line_total'>[] }) {
  return (
    <ul className="space-y-1.5">
      {items.map((it) => (
        <li key={it.dish_id} className="flex items-baseline gap-2">
          <span className="min-w-0"><span className="tabular-nums text-muted">{it.qty} ×</span> <span>{it.name}</span></span>
          <span aria-hidden className="min-w-4 flex-1 border-b-2 border-dotted border-line" />
          <span className="shrink-0 tabular-nums">{rupees(it.line_total)}</span>
        </li>
      ))}
    </ul>
  )
}
