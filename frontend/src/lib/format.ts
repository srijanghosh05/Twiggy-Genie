/** Display helpers shared by the chat, cart and orders components. */
import type { OrderStatus, TurnStats } from './genieTypes'

const TOOLS: Record<string, { emoji: string; label: string }> = {
  search_restaurants: { emoji: '🔍', label: 'Search' },
  get_menu: { emoji: '📋', label: 'Menu' },
  add_to_cart: { emoji: '➕', label: 'Add to cart' },
  view_cart: { emoji: '🛒', label: 'Cart' },
  update_cart_item: { emoji: '🛒', label: 'Update cart' },
  remove_from_cart: { emoji: '🛒', label: 'Remove from cart' },
  clear_cart: { emoji: '🛒', label: 'Clear cart' },
  preview_order: { emoji: '🧾', label: 'Preview' },
  place_order: { emoji: '✅', label: 'Place order' },
  track_order: { emoji: '📍', label: 'Track' },
  cancel_order: { emoji: '❌', label: 'Cancel order' },
  get_profile: { emoji: '👤', label: 'Profile' },
  list_orders: { emoji: '📦', label: 'Orders' },
}

export const toolInfo = (name: string) => TOOLS[name] ?? { emoji: '🔧', label: name }

/** "3 tools · 4.2 s · $0.0004" */
export function formatStats(s: TurnStats): string {
  const tools = `${s.tool_calls} tool${s.tool_calls === 1 ? '' : 's'}`
  return `${tools} · ${(s.latency_ms / 1000).toFixed(1)} s · $${s.cost_usd.toFixed(4)}`
}

export const STAGE_INFO: Record<OrderStatus, { emoji: string; label: string }> = {
  PLACED: { emoji: '🧾', label: 'Placed' },
  ACCEPTED: { emoji: '✅', label: 'Accepted' },
  PREPARING: { emoji: '👨‍🍳', label: 'Preparing' },
  OUT_FOR_DELIVERY: { emoji: '🛵', label: 'On the way' },
  DELIVERED: { emoji: '🎉', label: 'Delivered' },
  CANCELLED: { emoji: '❌', label: 'Cancelled' },
}

/** The API sends UTC. A timestamp without a zone is UTC too, not the browser's local time. */
export function parseTime(iso: string): Date {
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`)
}

/** "25 Dec, 2:05 pm" */
export const when = (iso: string) => parseTime(iso).toLocaleString([], {
  day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit',
})

export const clock = (iso: string) => parseTime(iso).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })

/** "just now", "5 min ago", "3 h ago", then a date. */
export function ago(iso: string, now = Date.now()): string {
  const s = (now - parseTime(iso).getTime()) / 1000
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)} min ago`
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`
  return parseTime(iso).toLocaleDateString([], { day: 'numeric', month: 'short' })
}

export function budgetTone(total: number, budget: number): 'ok' | 'near' | 'over' {
  if (total > budget) return 'over'
  if (total > budget * 0.8) return 'near'
  return 'ok'
}
