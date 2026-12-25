import { useCallback, useEffect, useState } from 'react'
import { ApiError } from '../lib/api'
import { ordersApi } from '../lib/genieApi'
import type { Order } from '../lib/genieTypes'

const ACTIVE = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY']
export const LIST_REFRESH_MS = 10_000

/** The user's orders, newest first. While any is still on its way the list refreshes every
10 s (only when the tab is visible); the detail page has the live stream. */
export function useOrders() {
  const [orders, setOrders] = useState<Order[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      setOrders(await ordersApi.list())
      setError(null)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not load your orders')
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const active = orders?.some((o) => ACTIVE.includes(o.status)) ?? false
  useEffect(() => {
    if (!active) return
    const id = setInterval(() => {
      if (document.visibilityState === 'visible') load()
    }, LIST_REFRESH_MS)
    return () => clearInterval(id)
  }, [active, load])

  return { orders, error, reload: load }
}
