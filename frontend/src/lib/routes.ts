/** URL paths, in one place.

API_PREFIXES are forwarded to the backend (the Vite dev proxy, and a same-origin reverse
proxy in production). A page path that starts with one of them would be sent to the API
when the page is loaded or refreshed, so pages live elsewhere (e.g. /my-orders, not /orders).
routes.test.ts checks this. */

export const API_PREFIXES = ['/api', '/auth', '/restaurants', '/cart', '/orders', '/health', '/mcp'] as const

export const paths = {
  home: '/',
  chat: (id: string) => `/c/${id}`,
  login: '/login',
  signup: '/signup',
  profile: '/profile',
  orders: '/my-orders',
  order: (id: string) => `/my-orders/${id}`,
} as const

/** Route patterns for react-router. */
export const patterns = {
  chat: '/c/:conversationId',
  order: '/my-orders/:orderId',
} as const
