import { useState } from 'react'
import { ApiError } from '../../lib/api'
import { CANCELLABLE, type Order, type OrderStatus } from '../../lib/genieTypes'
import { useToast } from '../ui/Toast'

/** "Cancel order" with an inline "are you sure". Shown only while the order can still be cancelled. */
export function CancelOrder({ status, cancel, cancelling }: {
  status: OrderStatus
  cancel: () => Promise<Order>
  cancelling: boolean
}) {
  const toast = useToast()
  const [confirming, setConfirming] = useState(false)
  if (!CANCELLABLE.includes(status)) return null

  const doCancel = async () => {
    setConfirming(false)
    try {
      await cancel()
      toast('Order cancelled.', 'success')
    } catch (e) {
      toast(e instanceof ApiError ? e.message : 'Could not cancel the order', 'error')
    }
  }

  if (!confirming) {
    return (
      <button type="button" onClick={() => setConfirming(true)}
        className="min-h-9 rounded-lg border border-line px-3 text-muted transition-colors hover:border-danger/50 hover:text-danger">
        Cancel order
      </button>
    )
  }
  return (
    <span className="flex flex-wrap items-center gap-2">
      <span className="text-muted">Cancel this order?</span>
      <button type="button" onClick={doCancel} disabled={cancelling}
        className="min-h-9 rounded-lg border border-danger/50 px-3 font-semibold text-danger transition-colors hover:bg-danger/10 disabled:opacity-50">
        Yes, cancel
      </button>
      <button type="button" onClick={() => setConfirming(false)} className="min-h-9 rounded-lg px-3 text-fg transition-colors hover:bg-sunken">
        Keep it
      </button>
    </span>
  )
}
