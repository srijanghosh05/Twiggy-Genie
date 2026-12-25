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
        className="rounded-lg border border-white/10 px-2.5 py-1 text-xs text-ink-300 hover:border-rose/40 hover:text-rose">
        Cancel order
      </button>
    )
  }
  return (
    <span className="flex items-center gap-2">
      <span className="text-xs text-ink-400">Cancel this order?</span>
      <button type="button" onClick={doCancel} disabled={cancelling}
        className="rounded-lg border border-rose/40 bg-rose/10 px-2.5 py-1 text-xs text-rose hover:bg-rose/20 disabled:opacity-50">
        Yes, cancel
      </button>
      <button type="button" onClick={() => setConfirming(false)} className="rounded-lg px-2.5 py-1 text-xs text-ink-300 hover:bg-white/5">
        Keep it
      </button>
    </span>
  )
}
