import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it } from 'vitest'
import { OrderProgress } from '../components/orders/OrderProgress'
import { tokenStore } from '../lib/api'
import { alice, mockFetch, renderApp } from '../test/utils'

afterEach(() => document.documentElement.classList.remove('dark'))

describe('theme', () => {
  it('switches between light and dark and remembers the choice', async () => {
    renderApp('/login')
    await userEvent.click(screen.getByRole('button', { name: 'Switch to dark theme' }))
    expect(document.documentElement).toHaveClass('dark')
    expect(localStorage.getItem('twiggy.theme')).toBe('dark')
    await userEvent.click(screen.getByRole('button', { name: 'Switch to light theme' }))
    expect(document.documentElement).not.toHaveClass('dark')
    expect(localStorage.getItem('twiggy.theme')).toBe('light')
  })
})

describe('password box', () => {
  it('can be shown and hidden', async () => {
    renderApp('/login')
    const box = screen.getByLabelText('Password')
    expect(box).toHaveAttribute('type', 'password')
    await userEvent.click(screen.getByRole('button', { name: 'Show password' }))
    expect(box).toHaveAttribute('type', 'text')
    await userEvent.click(screen.getByRole('button', { name: 'Hide password' }))
    expect(box).toHaveAttribute('type', 'password')
  })
})

describe('phone cart sheet', () => {
  it('takes focus, closes on Escape and gives focus back', async () => {
    tokenStore.set('tok')
    mockFetch({
      'GET /auth/me': () => ({ json: alice }),
      'GET /api/genie/conversations': () => ({ json: [] }),
      'GET /cart': () => ({ json: { restaurant: null, items: [], subtotal: 0, delivery_fee: 0, total: 0, eta_minutes: null } }),
    })
    renderApp('/')
    const opener = await screen.findByRole('button', { name: 'Open cart, 0 items' })
    await userEvent.click(opener)
    const sheet = screen.getByRole('dialog', { name: 'Cart' })
    expect(within(sheet).getByRole('button', { name: 'Close cart' })).toBeInTheDocument()
    expect(sheet).toContainElement(document.activeElement as HTMLElement)
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(opener).toHaveFocus()
  })
})

describe('delivery confetti', () => {
  it('bursts when the delivery happens live, not when an old order is opened', () => {
    const { rerender, unmount } = render(<OrderProgress status="OUT_FOR_DELIVERY" timeline={[]} />)
    expect(screen.queryByTestId('confetti')).not.toBeInTheDocument()
    rerender(<OrderProgress status="DELIVERED" timeline={[]} />)
    expect(screen.getByTestId('confetti')).toBeInTheDocument()
    unmount()
    render(<OrderProgress status="DELIVERED" timeline={[]} />)
    expect(screen.queryByTestId('confetti')).not.toBeInTheDocument()
  })
})
