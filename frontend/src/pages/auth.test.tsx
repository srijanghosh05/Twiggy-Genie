import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { tokenStore } from '../lib/api'
import { alice, mockFetch, renderApp } from '../test/utils'

describe('login', () => {
  it('logs in and opens the app', async () => {
    const calls = mockFetch({ 'POST /auth/login': () => ({ json: { access_token: 'jwt-1', token_type: 'bearer', user: alice } }) })
    renderApp('/login')
    await userEvent.type(screen.getByLabelText('Email'), 'alice@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'password-123')
    await userEvent.click(screen.getByRole('button', { name: 'Log in' }))
    expect(await screen.findByRole('heading', { name: /, Alice$/ })).toBeInTheDocument()
    expect(calls[0].body).toEqual({ email: 'alice@example.com', password: 'password-123' })
    expect(tokenStore.get()).toBe('jwt-1')
  })

  it('shows wrong credentials as a form error', async () => {
    mockFetch({ 'POST /auth/login': () => ({ status: 401, json: { error: { code: 'INVALID_CREDENTIALS', message: 'Incorrect email or password' } } }) })
    renderApp('/login')
    await userEvent.type(screen.getByLabelText('Email'), 'a@b.co')
    await userEvent.type(screen.getByLabelText('Password'), 'nope-nope')
    await userEvent.click(screen.getByRole('button', { name: 'Log in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Incorrect email or password')
  })

  it('sends a logged-out visitor to login', async () => {
    renderApp('/profile')
    expect(await screen.findByRole('button', { name: 'Log in' })).toBeInTheDocument()
  })
})

describe('signup', () => {
  async function fillBasics() {
    await userEvent.type(screen.getByLabelText('Email'), 'bob@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'password-123')
    await userEvent.type(screen.getByLabelText('Name'), 'Bob')
  }

  it('sends every profile field', async () => {
    const calls = mockFetch({ 'POST /auth/signup': () => ({ status: 201, json: { access_token: 't', token_type: 'bearer', user: { ...alice, name: 'Bob' } } }) })
    renderApp('/signup')
    await fillBasics()
    await userEvent.selectOptions(screen.getByLabelText('City'), 'Pune')
    await userEvent.type(screen.getByLabelText('Address'), '7 FC Road')
    await userEvent.click(screen.getByRole('radio', { name: /Jain/ }))
    const shellfish = screen.getByRole('button', { name: /Shellfish/ })
    await userEvent.click(shellfish)
    await userEvent.click(screen.getByRole('button', { name: /Peanut/ }))
    expect(shellfish).toHaveAttribute('aria-pressed', 'true')
    const budget = screen.getByLabelText('Default budget per order')
    await userEvent.clear(budget)
    await userEvent.type(budget, '750')
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))
    await screen.findByRole('heading', { name: /, Bob$/ })
    expect(calls[0].body).toEqual({
      email: 'bob@example.com', password: 'password-123', name: 'Bob', city: 'Pune',
      address: '7 FC Road', diet: 'jain', allergens: ['shellfish', 'peanut'], default_budget: 750,
    })
  })

  it('shows API errors next to the right fields', async () => {
    mockFetch({ 'POST /auth/signup': () => ({ status: 422, json: { detail: [
      { loc: ['body', 'email'], msg: 'Value error, invalid email address' },
      { loc: ['body', 'default_budget'], msg: 'Input should be greater than 0' },
    ] } }) })
    renderApp('/signup')
    await fillBasics()
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))
    const email = screen.getByLabelText('Email')
    await waitFor(() => expect(email).toHaveAttribute('aria-invalid', 'true'))
    expect(document.getElementById(email.getAttribute('aria-describedby')!)).toHaveTextContent('invalid email address')
    const budget = screen.getByLabelText('Default budget per order')
    expect(document.getElementById(budget.getAttribute('aria-describedby')!)).toHaveTextContent('greater than 0')
  })

  it('puts EMAIL_TAKEN under the email field', async () => {
    mockFetch({ 'POST /auth/signup': () => ({ status: 409, json: { error: { code: 'EMAIL_TAKEN', message: 'An account with this email already exists' } } }) })
    renderApp('/signup')
    await fillBasics()
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))
    const email = screen.getByLabelText('Email')
    await waitFor(() => expect(email).toHaveAttribute('aria-invalid', 'true'))
    expect(document.getElementById(email.getAttribute('aria-describedby')!)).toHaveTextContent('already exists')
  })

  it('checks the short password before calling the API', async () => {
    const calls = mockFetch({})
    renderApp('/signup')
    await userEvent.type(screen.getByLabelText('Name'), 'Bob')
    await userEvent.type(screen.getByLabelText('Password'), 'short')
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))
    expect(await screen.findByText('Use at least 8 characters')).toBeInTheDocument()
    expect(calls).toHaveLength(0)
  })
})

describe('profile page', () => {
  it('loads the profile, saves with PATCH /auth/me and shows the toast', async () => {
    tokenStore.set('tok')
    const calls = mockFetch({
      'GET /auth/me': () => ({ json: alice }),
      'PATCH /auth/me': (body) => ({ json: { ...alice, ...(body as object) } }),
    })
    renderApp('/profile')
    const name = await screen.findByLabelText('Name')
    expect(name).toHaveValue('Alice')
    expect(screen.getByRole('button', { name: /Peanut/ })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('radio', { name: /Veg/ })).toHaveAttribute('aria-checked', 'true')
    await userEvent.click(screen.getByRole('button', { name: /Dairy/ }))
    await userEvent.click(screen.getByRole('radio', { name: /Non-veg/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    expect(await screen.findByText('Profile updated. Genie will use it from your next message.')).toBeInTheDocument()
    const patch = calls.find((c) => c.method === 'PATCH')!
    expect(patch.body).toMatchObject({ diet: 'nonveg', allergens: ['peanut', 'dairy'], name: 'Alice', city: 'Bengaluru' })
    expect(screen.getByText(/🍗 Non-veg · 🚫🥜🥛/)).toBeInTheDocument()
  })

  it('shows a server validation error at its field', async () => {
    tokenStore.set('tok')
    mockFetch({
      'GET /auth/me': () => ({ json: alice }),
      'PATCH /auth/me': () => ({ status: 422, json: { detail: [{ loc: ['body', 'city'], msg: 'Value error, unsupported city' }] } }),
    })
    renderApp('/profile')
    await screen.findByLabelText('Name')
    await userEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    const city = screen.getByLabelText('City')
    await waitFor(() => expect(city).toHaveAttribute('aria-invalid', 'true'))
    expect(within(city.parentElement!).getByRole('alert')).toHaveTextContent('unsupported city')
  })

  it('logs out when the stored token is rejected', async () => {
    tokenStore.set('expired')
    mockFetch({ 'GET /auth/me': () => ({ status: 401, json: { error: { code: 'UNAUTHORIZED', message: 'x' } } }) })
    renderApp('/profile')
    expect(await screen.findByRole('button', { name: 'Log in' })).toBeInTheDocument()
    expect(tokenStore.get()).toBeNull()
  })
})
