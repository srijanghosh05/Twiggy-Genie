import { cleanup, render } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, vi } from 'vitest'
import { AppRoutes } from '../App'
import { AuthProvider } from '../auth/AuthContext'
import { ToastProvider } from '../components/ui/Toast'
import type { User } from '../lib/types'

// Registered while each test file is collected (see setup.ts for why it's not there).
afterEach(() => {
  cleanup()
  localStorage.clear()
})

export const alice: User = {
  id: 'u1', email: 'alice@example.com', name: 'Alice', city: 'Bengaluru', address: '',
  diet: 'veg', allergens: ['peanut'], default_budget: 500,
}

type Reply = { status?: number; json?: unknown } | Response
type Handler = (body: unknown, init: RequestInit) => Reply | Promise<Reply>

/** Mock fetch with "METHOD /path" handlers; records every call. */
export function mockFetch(routes: Record<string, Handler>) {
  const calls: { method: string; path: string; body: unknown; headers: Record<string, string> }[] = []
  const fn = vi.fn(async (url: string, init: RequestInit = {}) => {
    const method = (init.method ?? 'GET').toUpperCase()
    const path = url.replace(/^https?:\/\/[^/]+/, '')
    const body = init.body ? JSON.parse(String(init.body)) : undefined
    calls.push({ method, path, body, headers: (init.headers ?? {}) as Record<string, string> })
    const handler = routes[`${method} ${path}`]
    if (!handler) return new Response(JSON.stringify({ error: { code: 'NOT_FOUND', message: `no mock for ${method} ${path}` } }), { status: 404 })
    const reply = await handler(body, init)
    if (reply instanceof Response) return reply
    const { status = 200, json = {} } = reply
    return new Response(JSON.stringify(json), { status, headers: { 'Content-Type': 'application/json' } })
  })
  vi.stubGlobal('fetch', fn)
  return calls
}

/** A live SSE response the test writes to. Aborting the request's signal errors the
stream like a real fetch does. */
export function sseStream(signal?: AbortSignal | null) {
  const enc = new TextEncoder()
  let ctrl!: ReadableStreamDefaultController<Uint8Array>
  let closed = false
  const body = new ReadableStream<Uint8Array>({ start: (c) => { ctrl = c } })
  signal?.addEventListener('abort', () => {
    if (!closed) {
      closed = true
      ctrl.error(new DOMException('The operation was aborted.', 'AbortError'))
    }
  })
  return {
    response: new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } }),
    send(event: string, data: unknown) {
      if (!closed) ctrl.enqueue(enc.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`))
    },
    close() {
      if (!closed) {
        closed = true
        ctrl.close()
      }
    },
    get aborted() {
      return signal?.aborted ?? false
    },
  }
}

/** A finished SSE response with these events. */
export function sseResponse(events: [string, unknown][]) {
  const s = sseStream()
  for (const [e, d] of events) s.send(e, d)
  s.close()
  return s.response
}

export function renderApp(path = '/') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <ToastProvider>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </ToastProvider>
    </MemoryRouter>,
  )
}
