/** Shapes returned by the Twiggy REST API and the Genie SSE stream (see backend docs/agent.md). */

export interface CartLine {
  dish_id: string
  name: string
  unit_price: number
  qty: number
  line_total: number
}

export interface Cart {
  restaurant: { id: string; name: string; is_open: boolean } | null
  items: CartLine[]
  subtotal: number
  delivery_fee: number
  total: number
  eta_minutes: number | null
}

export interface Preview {
  confirmation_id: string
  restaurant: { id: string; name: string; is_open: boolean }
  items: CartLine[]
  subtotal: number
  delivery_fee: number
  total: number
  eta_minutes: number
  address: string
  expires_at: string
  high_value: boolean
  message?: string | null
  budget: number
  over_budget: boolean
}

export const ORDER_STAGES = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED'] as const
export type OrderStage = (typeof ORDER_STAGES)[number]
export type OrderStatus = OrderStage | 'CANCELLED'
export const CANCELLABLE: OrderStatus[] = ['PLACED', 'ACCEPTED', 'PREPARING']

export interface TimelineEntry {
  stage: OrderStatus
  at: string
}

export interface Order {
  id: string
  restaurant_id: string
  restaurant_name: string
  items: CartLine[]
  subtotal: number
  delivery_fee: number
  total: number
  address: string
  eta_minutes: number
  placed_at: string
  estimated_delivery_at: string
  status: OrderStatus
  timeline: TimelineEntry[]
}

/** What GET /orders/{id}/events pushes as `status`. */
export interface Tracking {
  status: OrderStatus
  timeline: TimelineEntry[]
  eta_minutes: number
}

export interface ConversationSummary {
  id: string
  title: string
  created_at: string
  updated_at: string
}

/** One stored message as GET /api/genie/conversations/{id} returns it. */
export interface StoredMessage {
  id: number
  role: 'user' | 'model' | 'tool'
  text: string | null
  content: Record<string, unknown>
  created_at: string
}

export interface Conversation {
  id: string
  created_at: string
  messages: StoredMessage[]
}

export interface TurnStats {
  tool_calls: number
  latency_ms: number
  input_tokens: number
  output_tokens: number
  cost_usd: number
}

/** Genie SSE events, by name. */
export interface GenieEvents {
  text_delta: { text: string }
  tool_call: { id: string; name: string; args: Record<string, unknown> | null }
  tool_result: { id: string; name: string; ok: boolean; summary: string; error_code?: string }
  cart: { cart: Cart }
  preview: { preview: Preview }
  order_placed: { order_id: string }
  gate_blocked: { reason: string }
  error: { code: string; message: string }
  done: TurnStats
}

export type GenieEvent = { [K in keyof GenieEvents]: { event: K; data: GenieEvents[K] } }[keyof GenieEvents]
