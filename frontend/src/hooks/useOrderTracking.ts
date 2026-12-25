import { useCallback, useEffect, useState } from 'react'
import { ApiError } from '../lib/api'
import { ordersApi } from '../lib/genieApi'
import type { Order, Tracking } from '../lib/genieTypes'
import { streamEvents } from '../lib/sse'

const TERMINAL = ['DELIVERED', 'CANCELLED']
const RETRY_MS = 3000
const MAX_RETRIES = 5

/** An order plus its live status from GET /orders/{id}/events. The stream closes on its
own once the order is delivered or cancelled; a dropped connection is retried a few times. */
export function useOrderTracking(orderId: string) {
  const [order, setOrder] = useState<Order | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notFound, setNotFound] = useState(false) // unknown id or another user's order (404)
  const [cancelling, setCancelling] = useState(false)

  useEffect(() => {
    const ctrl = new AbortController()
    let finished = false
    let retries = 0

    const apply = (t: Tracking) => {
      setOrder((o) => (o ? { ...o, status: t.status, timeline: t.timeline, eta_minutes: t.eta_minutes } : o))
      if (TERMINAL.includes(t.status)) finished = true
    }

    async function run() {
      try {
        const o = await ordersApi.get(orderId)
        if (ctrl.signal.aborted) return
        setOrder(o)
        if (TERMINAL.includes(o.status)) return
      } catch (e) {
        if (ctrl.signal.aborted) return
        setNotFound(e instanceof ApiError && e.status === 404)
        setError(e instanceof ApiError ? e.message : 'Could not load the order')
        return
      }
      while (!finished && !ctrl.signal.aborted) {
        try {
          for await (const ev of streamEvents<Tracking>(`/orders/${encodeURIComponent(orderId)}/events`, { signal: ctrl.signal })) {
            if (ev.event === 'status') {
              retries = 0
              apply(ev.data)
            }
          }
        } catch (e) {
          if (ctrl.signal.aborted) return
          if (e instanceof ApiError && e.status !== 0) {
            setError(e.message)
            return
          }
        }
        if (finished || ctrl.signal.aborted) return
        if (++retries > MAX_RETRIES) {
          setError('Lost the live updates. Refresh to try again.')
          return
        }
        await new Promise((r) => setTimeout(r, RETRY_MS))
      }
    }
    run()
    return () => ctrl.abort()
  }, [orderId])

  const cancel = useCallback(async () => {
    setCancelling(true)
    try {
      const o = await ordersApi.cancel(orderId)
      setOrder(o)
      return o
    } finally {
      setCancelling(false)
    }
  }, [orderId])

  return { order, error, notFound, cancel, cancelling }
}
