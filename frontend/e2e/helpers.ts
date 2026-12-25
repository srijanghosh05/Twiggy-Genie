import { test as base, expect as baseExpect, type APIRequestContext, type Page } from '@playwright/test'

/** Every test fails on a browser console error or an uncaught page error. */
export const test = base.extend<{ consoleErrors: string[] }>({
  consoleErrors: [async ({ page }, use) => {
    const errors: string[] = []
    page.on('console', (m) => {
      if (m.type() === 'error') errors.push(m.text())
    })
    page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`))
    await use(errors)
    expect(errors, 'browser console errors').toEqual([])
  }, { auto: true }],
})
export const expect = baseExpect

export interface TestUser {
  token: string
  email: string
  name: string
}

/** A fresh user through the real signup API (no test-only backdoors). */
export async function signUp(request: APIRequestContext, overrides: Record<string, unknown> = {}): Promise<TestUser> {
  const email = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 7)}@example.com`
  const body = {
    email, password: 'e2e-password-123', name: 'Asha E2E', city: 'Bengaluru', address: '12 MG Road',
    diet: 'veg', allergens: [], default_budget: 1500, ...overrides,
  }
  const res = await request.post('/auth/signup', { data: body })
  expect(res.status(), await res.text()).toBe(201)
  const json = await res.json()
  return { token: json.access_token, email, name: body.name as string }
}

export const auth = (u: TestUser) => ({ Authorization: `Bearer ${u.token}` })

/** Open the app already logged in as this user. */
export async function openAs(page: Page, user: TestUser, path = '/') {
  await page.addInitScript((token) => localStorage.setItem('twiggy.token', token), user.token)
  await page.goto(path)
  await expect(page.getByRole('heading').first()).toBeVisible()
}

interface StoredMessage { role: string; content: Record<string, unknown> }

/** The history invariant the backend relies on: every function call in a model message
is answered, in the very next message, by a tool message with a result for each call. */
export function assertHistoryValid(messages: StoredMessage[]) {
  messages.forEach((m, i) => {
    if (m.role !== 'model') return
    const calls = ((m.content.parts ?? []) as { function_call?: { name: string } }[]).filter((p) => p.function_call)
    if (!calls.length) return
    const next = messages[i + 1]
    expect(next?.role, `message ${i + 1} after a model call`).toBe('tool')
    const results = (next.content.results ?? []) as unknown[]
    expect(results.length, `results for message ${i}`).toBe(calls.length)
  })
}
