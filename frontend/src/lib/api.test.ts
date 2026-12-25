import { describe, expect, it, vi } from 'vitest'
import { mockFetch } from '../test/utils'
import { api, ApiError, setUnauthorizedHandler, toApiError, tokenStore } from './api'
import { profileSummary } from './profile'

describe('toApiError', () => {
  it('reads the domain error shape and maps field codes', () => {
    const e = toApiError(409, { error: { code: 'EMAIL_TAKEN', message: 'An account with this email already exists' } })
    expect(e.code).toBe('EMAIL_TAKEN')
    expect(e.fields).toEqual({ email: 'An account with this email already exists' })
    expect(toApiError(422, { error: { code: 'ALLERGEN', message: 'contains peanut' } }).fields).toEqual({})
  })

  it('maps FastAPI validation errors to fields and strips the "Value error" prefix', () => {
    const e = toApiError(422, { detail: [
      { loc: ['body', 'password'], msg: 'String should have at least 8 characters' },
      { loc: ['body', 'diet'], msg: 'Value error, diet must be one of veg, jain, eggetarian, nonveg' },
      { loc: ['body'], msg: 'Value error, give both lat and lng, or neither' },
    ] })
    expect(e.code).toBe('VALIDATION')
    expect(e.fields).toEqual({
      password: 'String should have at least 8 characters',
      diet: 'diet must be one of veg, jain, eggetarian, nonveg',
    })
    expect(e.message).toBe('give both lat and lng, or neither')
  })
})

describe('api', () => {
  it('sends the bearer token and JSON body', async () => {
    tokenStore.set('tok-123')
    const calls = mockFetch({ 'PATCH /auth/me': () => ({ json: { ok: true } }) })
    await api('/auth/me', { method: 'PATCH', body: { name: 'A' } })
    expect(calls[0].headers.Authorization).toBe('Bearer tok-123')
    expect(calls[0].body).toEqual({ name: 'A' })
  })

  it('logs out on a 401 for a request that carried a token', async () => {
    tokenStore.set('expired')
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    mockFetch({ 'GET /cart': () => ({ status: 401, json: { error: { code: 'UNAUTHORIZED', message: 'x' } } }) })
    await expect(api('/cart')).rejects.toBeInstanceOf(ApiError)
    expect(handler).toHaveBeenCalledOnce()
    expect(tokenStore.get()).toBeNull()
    setUnauthorizedHandler(null)
  })

  it('does not log out on a failed login (no token sent)', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    mockFetch({ 'POST /auth/login': () => ({ status: 401, json: { error: { code: 'INVALID_CREDENTIALS', message: 'Incorrect email or password' } } }) })
    await expect(api('/auth/login', { body: {}, auth: false })).rejects.toMatchObject({ code: 'INVALID_CREDENTIALS' })
    expect(handler).not.toHaveBeenCalled()
    setUnauthorizedHandler(null)
  })

  it('turns a network failure into a readable error', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch') }))
    await expect(api('/cart')).rejects.toMatchObject({ code: 'NETWORK' })
  })
})

describe('profileSummary', () => {
  it('formats the sidebar card', () => {
    expect(profileSummary({ diet: 'veg', allergens: ['peanut'], default_budget: 500, city: 'Bengaluru' }))
      .toBe('🥦 Veg · 🚫🥜 · ₹500 · 📍 Bengaluru')
    expect(profileSummary({ diet: 'nonveg', allergens: [], default_budget: 1500, city: 'Pune' }))
      .toBe('🍗 Non-veg · ₹1,500 · 📍 Pune')
  })
})
