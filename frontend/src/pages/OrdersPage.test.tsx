import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { LIST_REFRESH_MS } from '../hooks/useOrders'
import { tokenStore } from '../lib/api'
import type { Order } from '../lib/genieTypes'
import { alice, mockFetch, renderApp, sseStream } from '../test/utils'

const ORDER: Order = {
  id: 'a1b2c3d4e5f6', restaurant_id: 'R001', restaurant_name: 'Dosa Den',
  items: [
    { dish_id: 'D1', name: 'Masala Dosa', unit_price: 120, qty: 2, line_total: 240 },
    { dish_id: 'D2', name: 'Filter Coffee', unit_price: 40, qty: 1, line_total: 40 },
  ],
  subtotal: 280, delivery_fee: 30, total: 310, address: '12 MG Road', eta_minutes: 31,
  placed_at: '2026-12-25T08:00:00+00:00', estimated_delivery_at: '2026-12-25T08:31:00+00:00',
  status: 'PREPARING', timeline: [
    { stage: 'PLACED', at: '2026-12-25T08:00:00+00:00' },
    { stage: 'ACCEPTED', at: '2026-12-25T08:00:30+00:00' },
    { stage: 'PREPARING', at: '2026-12-25T08:01:00+00:00' },
  ],
}
const OLD: Order = {
  ...ORDER, id: 'ffff0000aaaa', restaurant_name: 'Biryani Hub', total: 2290, status: 'DELIVERED',
  items: [{ dish_id: 'D9', name: 'Veg Biryani', unit_price: 226, qty: 10, line_total: 2260 }],
  timeline: [...ORDER.timeline, { stage: 'OUT_FOR_DELIVERY', at: '2026-12-25T08:01:30+00:00' }, { stage: 'DELIVERED', at: '2026-12-25T08:02:00+00:00' }],
}

function setup(routes: Parameters<typeof mockFetch>[0]) {
  tokenStore.set('tok')
  return mockFetch({ 'GET /auth/me': () => ({ json: alice }), ...routes })
}

describe('My orders', () => {
  it('lists orders with restaurant, items, total, time and status, linking to details', async () => {
    setup({ 'GET /orders': () => ({ json: [ORDER, OLD] }) })
    renderApp('/my-orders')
    const rows = within(await screen.findByRole('list', { name: 'Orders' })).getAllByRole('link')
    expect(rows).toHaveLength(2)
    expect(rows[0]).toHaveTextContent('Dosa Den')
    expect(rows[0]).toHaveTextContent('Masala Dosa × 2, Filter Coffee')
    expect(rows[0]).toHaveTextContent('₹310')
    expect(rows[0]).toHaveTextContent('#a1b2c3d4')
    expect(within(rows[0]).getByTestId('order-status')).toHaveTextContent('Preparing')
    expect(within(rows[1]).getByTestId('order-status')).toHaveTextContent('Delivered')
    expect(rows[1]).toHaveTextContent('₹2,290')
    expect(rows[0]).toHaveAttribute('href', '/my-orders/a1b2c3d4e5f6')
  })

  it('shows an empty state that leads back to Genie', async () => {
    setup({ 'GET /orders': () => ({ json: [] }) })
    renderApp('/my-orders')
    expect(await screen.findByText('No orders yet.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Ask Genie/ })).toHaveAttribute('href', '/')
  })

  it('shows an error with a working retry', async () => {
    let n = 0
    setup({ 'GET /orders': () => (++n === 1 ? { status: 500, json: { detail: 'boom' } } : { json: [OLD] }) })
    renderApp('/my-orders')
    expect(await screen.findByText('boom')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Biryani Hub')).toBeInTheDocument()
  })

  it('refreshes while an order is on its way, and stops once all are finished', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      let n = 0
      const calls = setup({ 'GET /orders': () => ({ json: [++n < 3 ? ORDER : { ...ORDER, status: 'DELIVERED' }] }) })
      renderApp('/my-orders')
      await screen.findByText('Dosa Den')
      const listCalls = () => calls.filter((c) => c.path === '/orders').length
      expect(listCalls()).toBe(1)
      await act(() => vi.advanceTimersByTimeAsync(LIST_REFRESH_MS))
      await waitFor(() => expect(listCalls()).toBe(2))
      await act(() => vi.advanceTimersByTimeAsync(LIST_REFRESH_MS))
      await waitFor(() => expect(screen.getByTestId('order-status')).toHaveTextContent('Delivered'))
      await act(() => vi.advanceTimersByTimeAsync(LIST_REFRESH_MS * 3))
      expect(listCalls()).toBe(3)
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('Order details', () => {
  it('shows items, totals, timeline and live status, and cancels', async () => {
    let events!: ReturnType<typeof sseStream>
    const calls = setup({
      'GET /orders/a1b2c3d4e5f6': () => ({ json: { ...ORDER, status: 'PLACED', timeline: ORDER.timeline.slice(0, 1) } }),
      'GET /orders/a1b2c3d4e5f6/events': (_b, init) => {
        events = sseStream(init.signal)
        return events.response
      },
      'POST /orders/a1b2c3d4e5f6/cancel': () => ({ json: { ...ORDER, status: 'CANCELLED', timeline: [...ORDER.timeline, { stage: 'CANCELLED', at: '2026-12-25T08:01:10+00:00' }] } }),
    })
    renderApp('/my-orders/a1b2c3d4e5f6')
    const page = await screen.findByRole('article', { name: 'Order details' })
    expect(within(page).getByRole('heading', { name: 'Dosa Den' })).toBeInTheDocument()
    const items = within(page).getByRole('region', { name: 'Items' })
    expect(items).toHaveTextContent('2 × Masala Dosa')
    expect(items).toHaveTextContent('₹310')
    expect(within(page).getByText(/Delivering to 12 MG Road/)).toBeInTheDocument()
    expect(within(page).getByTestId('order-status')).toHaveTextContent('Placed')

    await waitFor(() => expect(events).toBeDefined())
    act(() => events.send('status', { status: 'PREPARING', timeline: ORDER.timeline, eta_minutes: 31 }))
    await waitFor(() => expect(within(page).getByTestId('order-status')).toHaveTextContent('Preparing'))
    const timeline = within(page).getByRole('region', { name: 'Timeline' })
    expect(within(timeline).getAllByRole('listitem').map((li) => li.textContent?.replace(/\d.*$/, '').trim()))
      .toEqual(['🧾 Placed', '✅ Accepted', '👨‍🍳 Preparing'])

    await userEvent.click(within(page).getByRole('button', { name: 'Cancel order' }))
    await userEvent.click(within(page).getByRole('button', { name: 'Yes, cancel' }))
    await waitFor(() => expect(within(page).getByTestId('order-status')).toHaveTextContent('Cancelled'))
    expect(within(page).getByText('This order was cancelled.')).toBeInTheDocument()
    expect(within(page).queryByRole('button', { name: 'Cancel order' })).not.toBeInTheDocument()
    expect(calls.some((c) => c.method === 'POST' && c.path.endsWith('/cancel'))).toBe(true)
  })

  it('a finished order shows no Cancel and opens no live stream', async () => {
    const calls = setup({ 'GET /orders/ffff0000aaaa': () => ({ json: OLD }) })
    renderApp('/my-orders/ffff0000aaaa')
    const page = await screen.findByRole('article', { name: 'Order details' })
    expect(within(page).getByText('🎉 Delivered. Enjoy your meal!')).toBeInTheDocument()
    expect(within(page).queryByRole('button', { name: 'Cancel order' })).not.toBeInTheDocument()
    expect(calls.some((c) => c.path.endsWith('/events'))).toBe(false)
  })

  it('a CANNOT_CANCEL error is shown as a toast', async () => {
    setup({
      'GET /orders/a1b2c3d4e5f6': () => ({ json: ORDER }),
      'GET /orders/a1b2c3d4e5f6/events': (_b, init) => sseStream(init.signal).response,
      'POST /orders/a1b2c3d4e5f6/cancel': () => ({ status: 409, json: { error: { code: 'CANNOT_CANCEL', message: 'The order is out for delivery and can\'t be cancelled' } } }),
    })
    renderApp('/my-orders/a1b2c3d4e5f6')
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel order' }))
    await userEvent.click(screen.getByRole('button', { name: 'Yes, cancel' }))
    expect(await screen.findByText("The order is out for delivery and can't be cancelled")).toBeInTheDocument()
  })

  it("someone else's order shows a clear error", async () => {
    setup({ 'GET /orders/nope': () => ({ status: 404, json: { error: { code: 'NOT_FOUND', message: "No order with id 'nope'" } } }) })
    renderApp('/my-orders/nope')
    expect(await screen.findByText("This order doesn't exist or isn't yours.")).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'See all orders' })).toHaveAttribute('href', '/my-orders')
  })
})
