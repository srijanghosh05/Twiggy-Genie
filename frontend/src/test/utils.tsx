import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'
import { AppRoutes } from '../App'
import { AuthProvider } from '../auth/AuthContext'
import { ToastProvider } from '../components/ui/Toast'
import type { User } from '../lib/types'

export const alice: User = {
  id: 'u1', email: 'alice@example.com', name: 'Alice', city: 'Bengaluru', address: '',
  diet: 'veg', allergens: ['peanut'], default_budget: 500,
}

type Handler = (body: unknown, init: RequestInit) => { status?: number; json?: unknown } | Promise<{ status?: number; json?: unknown }>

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
    const { status = 200, json = {} } = await handler(body, init)
    return new Response(JSON.stringify(json), { status, headers: { 'Content-Type': 'application/json' } })
  })
  vi.stubGlobal('fetch', fn)
  return calls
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
