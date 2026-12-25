import { useCallback, useEffect, useState } from 'react'
import { useToast } from '../components/ui/Toast'
import { ApiError } from '../lib/api'
import { cartApi } from '../lib/genieApi'
import type { Cart } from '../lib/genieTypes'

/** The user's cart: loaded once, replaced by Genie's `cart` events, edited from the panel.
Edits report API errors as toasts and resolve to true when they succeeded. */
export function useCart() {
  const toast = useToast()
  const [cart, setCart] = useState<Cart | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null) // dish_id being edited

  const refresh = useCallback(async () => {
    try {
      setCart(await cartApi.get())
      setError(null)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not load your cart')
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  const edit = useCallback(async (dishId: string, op: () => Promise<Cart>) => {
    setBusy(dishId)
    try {
      setCart(await op())
      return true
    } catch (e) {
      toast(e instanceof ApiError ? e.message : 'Could not update the cart', 'error')
      refresh()
      return false
    } finally {
      setBusy(null)
    }
  }, [toast, refresh])

  const setQty = useCallback((dishId: string, qty: number) => edit(dishId, () => cartApi.setQty(dishId, qty)), [edit])
  const remove = useCallback((dishId: string) => edit(dishId, () => cartApi.remove(dishId)), [edit])

  return { cart, setCart, error, busy, refresh, setQty, remove }
}
