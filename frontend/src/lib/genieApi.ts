import { api } from './api'
import type { Cart, Conversation, ConversationSummary, GenieEvent, Order } from './genieTypes'
import { streamEvents } from './sse'

export const genieApi = {
  listConversations: () => api<ConversationSummary[]>('/api/genie/conversations'),
  createConversation: () => api<{ id: string }>('/api/genie/conversations', { method: 'POST' }),
  getConversation: (id: string) => api<Conversation>(`/api/genie/conversations/${encodeURIComponent(id)}`),
  /** One Genie turn as a stream of typed events. Abort the signal to stop the turn. */
  sendMessage: (id: string, text: string, signal: AbortSignal) =>
    streamEvents(`/api/genie/conversations/${encodeURIComponent(id)}/messages`, { body: { text }, signal }) as
      AsyncGenerator<GenieEvent>,
}

export const cartApi = {
  get: () => api<Cart>('/cart'),
  setQty: (dishId: string, qty: number) => api<Cart>(`/cart/items/${encodeURIComponent(dishId)}`, { method: 'PATCH', body: { qty } }),
  remove: (dishId: string) => api<Cart>(`/cart/items/${encodeURIComponent(dishId)}`, { method: 'DELETE' }),
}

export const ordersApi = {
  list: () => api<Order[]>('/orders'),
  get: (id: string) => api<Order>(`/orders/${encodeURIComponent(id)}`),
  cancel: (id: string) => api<Order>(`/orders/${encodeURIComponent(id)}/cancel`, { method: 'POST' }),
}
