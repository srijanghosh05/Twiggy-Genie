import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import type { Cart, Order } from '../lib/genieTypes'
import { tokenStore } from '../lib/api'
import { PREVIEW } from '../test/fixtures'
import { alice, mockFetch, renderApp, sseResponse, sseStream } from '../test/utils'

const EMPTY_CART: Cart = { restaurant: null, items: [], subtotal: 0, delivery_fee: 0, total: 0, eta_minutes: null }
const CART: Cart = {
  restaurant: { id: 'R001', name: 'Dosa Den', is_open: true },
  items: [{ dish_id: 'D0001', name: 'Masala Dosa', unit_price: 120, qty: 2, line_total: 240 }],
  subtotal: 240, delivery_fee: 30, total: 270, eta_minutes: 31,
}
const ORDER: Order = {
  id: 'O1', restaurant_id: 'R001', restaurant_name: 'Dosa Den', items: CART.items, subtotal: 240, delivery_fee: 30,
  total: 270, address: '1 MG Road', eta_minutes: 31, placed_at: '2026-12-25T10:00:00Z',
  estimated_delivery_at: '2026-12-25T10:31:00Z', status: 'PLACED', timeline: [{ stage: 'PLACED', at: '2026-12-25T10:00:00Z' }],
}
const DONE = { tool_calls: 1, latency_ms: 4200, input_tokens: 1200, output_tokens: 80, cost_usd: 0.0004 }

type Routes = Parameters<typeof mockFetch>[0]

function setup(extra: Routes = {}, cart: Cart = EMPTY_CART) {
  tokenStore.set('tok')
  return mockFetch({
    'GET /auth/me': () => ({ json: alice }),
    'GET /api/genie/conversations': () => ({ json: [] }),
    'POST /api/genie/conversations': () => ({ json: { id: 'c1' } }),
    'GET /cart': () => ({ json: cart }),
    ...extra,
  })
}

const input = () => screen.getByRole('textbox', { name: 'Message Genie' })

describe('Genie screen', () => {
  it('shows a greeting with starters, then streams a reply with tool chips and stats', async () => {
    const calls = setup({
      'POST /api/genie/conversations/c1/messages': () => sseResponse([
        ['text_delta', { text: 'Looking for ' }],
        ['tool_call', { id: 't1', name: 'search_restaurants', args: { query: 'dosa' } }],
        ['tool_result', { id: 't1', name: 'search_restaurants', ok: true, summary: '3 restaurants' }],
        ['text_delta', { text: 'Found **3** places.' }],
        ['done', DONE],
      ]),
    })
    renderApp('/')
    expect(await screen.findByRole('heading', { name: /, Alice$/ })).toBeInTheDocument()
    const suggestions = within(screen.getByRole('list', { name: 'Suggestions' })).getAllByRole('button')
    expect(suggestions).toHaveLength(4)

    expect(suggestions[1].querySelectorAll('span')[1].textContent).toMatch(/What's good\?$/)
    await userEvent.click(suggestions[1])
    expect(await screen.findByText((_, el) => el?.tagName === 'P' && el.textContent === 'Found 3 places.')).toBeInTheDocument()
    expect(screen.getByText('3', { selector: 'strong' })).toBeInTheDocument()
    const chip = screen.getByRole('button', { name: /Search/ })
    expect(within(chip).getByLabelText('succeeded')).toBeInTheDocument()
    await userEvent.click(chip)
    expect(screen.getByText('dosa')).toBeInTheDocument()
    expect(screen.getByText('3 restaurants')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Show details' }))
    expect(screen.getByText(/1 tool · 4\.2 s · \$0\.0004/)).toBeInTheDocument()

    const post = calls.find((c) => c.path === '/api/genie/conversations/c1/messages')!
    expect(post.body).toEqual({ text: suggestions[1].querySelectorAll('span')[1].textContent })
    expect(calls.filter((c) => c.path === '/api/genie/conversations' && c.method === 'GET').length).toBeGreaterThanOrEqual(2)
  })

  it('Enter sends, Shift+Enter adds a line, input is disabled while streaming', async () => {
    let stream!: ReturnType<typeof sseStream>
    const calls = setup({
      'POST /api/genie/conversations/c1/messages': (_b, init) => {
        stream = sseStream(init.signal)
        return stream.response
      },
    })
    renderApp('/')
    await screen.findByRole('heading', { name: /, Alice$/ })
    await userEvent.type(input(), 'line one{Shift>}{Enter}{/Shift}line two')
    expect(input()).toHaveValue('line one\nline two')
    await userEvent.type(input(), '{Enter}')
    await waitFor(() => expect(input()).toBeDisabled())
    expect(screen.getByRole('button', { name: 'Stop' })).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'POST' && c.path.endsWith('/messages'))!.body).toEqual({ text: 'line one\nline two' })
    act(() => {
      stream.send('text_delta', { text: 'Hi!' })
      stream.send('done', DONE)
      stream.close()
    })
    await waitFor(() => expect(input()).toBeEnabled())
    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled()
  })

  it('Stop aborts the stream, marks running tools stopped and re-enables the input', async () => {
    let stream!: ReturnType<typeof sseStream>
    setup({
      'POST /api/genie/conversations/c1/messages': (_b, init) => {
        stream = sseStream(init.signal)
        return stream.response
      },
    })
    renderApp('/')
    await screen.findByRole('heading', { name: /, Alice$/ })
    await userEvent.type(input(), 'biryani{Enter}')
    await waitFor(() => expect(stream).toBeDefined())
    act(() => {
      stream.send('text_delta', { text: 'Let me check' })
      stream.send('tool_call', { id: 't1', name: 'get_menu', args: { restaurant_id: 'R001' } })
    })
    const chip = await screen.findByRole('button', { name: /Menu/ })
    await userEvent.click(screen.getByRole('button', { name: 'Stop' }))
    expect(stream.aborted).toBe(true)
    expect(await screen.findByText('Stopped')).toBeInTheDocument()
    expect(within(chip).getByLabelText('failed')).toHaveTextContent('STOPPED')
    expect(screen.getByText('Let me check')).toBeInTheDocument()
    await waitFor(() => expect(input()).toBeEnabled())
  })

  it('shows the busy notice once (not the loop text too) and retries the last message', async () => {
    let n = 0
    const calls = setup({
      'POST /api/genie/conversations/c1/messages': () => (++n === 1
        ? sseResponse([
          ['text_delta', { text: 'The AI model is busy right now. Please try again in a moment.' }],
          ['error', { code: 'MODEL_UNAVAILABLE', message: 'The AI model is busy right now. Please try again in a moment.' }],
          ['done', { ...DONE, tool_calls: 0 }],
        ])
        : sseResponse([['text_delta', { text: 'Back now!' }], ['done', DONE]])),
    })
    renderApp('/')
    await screen.findByRole('heading', { name: /, Alice$/ })
    await userEvent.type(input(), 'thali{Enter}')
    expect(await screen.findByText('The AI is busy, try again')).toBeInTheDocument()
    expect(screen.queryByText(/The AI model is busy right now/)).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Back now!')).toBeInTheDocument()
    expect(calls.filter((c) => c.path.endsWith('/messages')).map((c) => c.body)).toEqual([{ text: 'thali' }, { text: 'thali' }])
  })

  it('shows gate_blocked as an amber notice', async () => {
    setup({
      'POST /api/genie/conversations/c1/messages': () => sseResponse([
        ['tool_call', { id: 't1', name: 'place_order', args: {} }],
        ['gate_blocked', { reason: 'The user has not said yes to the latest preview.' }],
        ['tool_result', { id: 't1', name: 'place_order', ok: false, summary: 'GATE_BLOCKED', error_code: 'GATE_BLOCKED' }],
        ['done', DONE],
      ]),
    })
    renderApp('/')
    await screen.findByRole('heading', { name: /, Alice$/ })
    await userEvent.type(input(), 'order it{Enter}')
    expect(await screen.findByText(/Genie needs your clear yes/)).toBeInTheDocument()
    expect(screen.getByText('The user has not said yes to the latest preview.')).toBeInTheDocument()
  })

  it('preview card: "Yes, place it" sends yes, then the tracking card follows the order and can cancel it', async () => {
    let n = 0
    let events!: ReturnType<typeof sseStream>
    const calls = setup({
      'POST /api/genie/conversations/c1/messages': () => (++n === 1
        ? sseResponse([
          ['tool_call', { id: 't1', name: 'preview_order', args: {} }],
          ['tool_result', { id: 't1', name: 'preview_order', ok: true, summary: 'preview' }],
          ['preview', { preview: { ...PREVIEW, total: 2270, high_value: true, over_budget: true } }],
          ['text_delta', { text: 'Shall I place it?' }],
          ['done', DONE],
        ])
        : sseResponse([
          ['tool_call', { id: 't2', name: 'place_order', args: { confirmation_id: 'cf1' } }],
          ['tool_result', { id: 't2', name: 'place_order', ok: true, summary: 'order O1: PLACED' }],
          ['order_placed', { order_id: 'O1' }],
          ['cart', { cart: EMPTY_CART }],
          ['text_delta', { text: 'Done!' }],
          ['done', DONE],
        ])),
      'GET /orders/O1': () => ({ json: ORDER }),
      'GET /orders/O1/events': (_b, init) => {
        events = sseStream(init.signal)
        return events.response
      },
      'POST /orders/O1/cancel': () => ({ json: { ...ORDER, status: 'CANCELLED', timeline: [...ORDER.timeline, { stage: 'ACCEPTED', at: '2026-12-25T10:00:30Z' }, { stage: 'CANCELLED', at: '2026-12-25T10:01:00Z' }] } }),
    }, CART)
    renderApp('/')
    await screen.findByRole('heading', { name: /, Alice$/ })
    await userEvent.type(input(), 'order my cart{Enter}')

    const card = await screen.findByRole('region', { name: 'Order preview' })
    expect(within(card).getByText('💎 High value')).toBeInTheDocument()
    expect(within(card).getByText(/over your ₹500 budget/)).toBeInTheDocument()
    expect(within(card).getByText('₹2,270')).toBeInTheDocument()
    await userEvent.click(within(card).getByRole('button', { name: '✏️ Change something' }))
    expect(input()).toHaveFocus()
    await userEvent.click(within(card).getByRole('button', { name: '✅ Yes, place it' }))
    expect(calls.filter((c) => c.path.endsWith('/messages')).map((c) => c.body)).toEqual([{ text: 'order my cart' }, { text: 'yes' }])

    const tracking = await screen.findByRole('region', { name: 'Order tracking' })
    expect(await within(tracking).findByText('Dosa Den')).toBeInTheDocument()
    expect(within(tracking).getByTestId('order-status')).toHaveTextContent('Placed')
    // the preview can't be confirmed again once the order exists
    expect(screen.queryByRole('button', { name: '✅ Yes, place it' })).not.toBeInTheDocument()
    // the cart event emptied the panel
    expect(within(screen.getAllByRole('region', { name: 'Cart' })[0]).getByText(/Your cart is empty/)).toBeInTheDocument()

    await waitFor(() => expect(events).toBeDefined())
    act(() => events.send('status', { status: 'ACCEPTED', timeline: [...ORDER.timeline, { stage: 'ACCEPTED', at: '2026-12-25T10:00:30Z' }], eta_minutes: 31 }))
    await waitFor(() => expect(within(tracking).getByTestId('order-status')).toHaveTextContent('Accepted'))
    const steps = within(tracking).getByRole('list', { name: 'Order progress' })
    expect(within(steps).getAllByRole('listitem')[1]).toHaveAttribute('aria-current', 'step')

    await userEvent.click(within(tracking).getByRole('button', { name: 'Cancel order' }))
    await userEvent.click(within(tracking).getByRole('button', { name: 'Yes, cancel' }))
    await waitFor(() => expect(within(tracking).getByTestId('order-status')).toHaveTextContent('Cancelled'))
    expect(screen.getByText('Order cancelled.')).toBeInTheDocument()
    expect(within(tracking).queryByRole('button', { name: 'Cancel order' })).not.toBeInTheDocument()
  })

  it('cart panel edits call the API, flag a stale preview and toast errors', async () => {
    const calls = setup({
      'POST /api/genie/conversations/c1/messages': () => sseResponse([['preview', { preview: PREVIEW }], ['done', DONE]]),
      'PATCH /cart/items/D0001': (body) => ((body as { qty: number }).qty > 2
        ? { json: { ...CART, items: [{ ...CART.items[0], qty: 3, line_total: 360 }], subtotal: 360, total: 390 } }
        : { status: 422, json: { error: { code: 'INVALID_QTY', message: 'qty must be between 1 and 20' } } }),
      'DELETE /cart/items/D0001': () => ({ json: EMPTY_CART }),
    }, CART)
    renderApp('/')
    const panel = (await screen.findAllByRole('region', { name: 'Cart' }))[0]
    expect(await within(panel).findByText('Masala Dosa')).toBeInTheDocument()
    expect(within(panel).getByRole('meter', { name: 'Budget used' })).toHaveAttribute('data-tone', 'ok')

    await userEvent.type(input(), 'preview please{Enter}')
    await screen.findByRole('button', { name: '✅ Yes, place it' })

    await userEvent.click(within(panel).getByRole('button', { name: 'One more Masala Dosa' }))
    await waitFor(() => expect(within(panel).getByText('₹390')).toBeInTheDocument())
    expect(calls.find((c) => c.method === 'PATCH')!.body).toEqual({ qty: 3 })
    expect(within(panel).getByText('Cart changed. Genie will preview again before ordering.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '✅ Yes, place it' })).not.toBeInTheDocument()
    expect(screen.getByText(/Ask Genie to preview again/)).toBeInTheDocument()

    await userEvent.click(within(panel).getByRole('button', { name: 'One less Masala Dosa' }))
    expect(await screen.findByText('qty must be between 1 and 20')).toBeInTheDocument()

    await userEvent.click(within(panel).getByRole('button', { name: 'Remove Masala Dosa' }))
    expect(await within(panel).findByText(/Your cart is empty/)).toBeInTheDocument()
  })

  it('colours the budget bar by how much of the budget the cart uses', async () => {
    setup({}, { ...CART, total: 620, subtotal: 590 })
    renderApp('/')
    const panel = (await screen.findAllByRole('region', { name: 'Cart' }))[0]
    const meter = await within(panel).findByRole('meter', { name: 'Budget used' })
    expect(meter).toHaveAttribute('data-tone', 'over')
    expect(within(panel).getByText(/₹120 over/)).toBeInTheDocument()
  })

  it('reopens a stored conversation from the sidebar', async () => {
    setup({
      'GET /api/genie/conversations': () => ({ json: [{ id: 'c9', title: 'veg biryani', created_at: '2026-12-25T09:00:00Z', updated_at: '2026-12-25T09:01:00Z' }] }),
      'GET /api/genie/conversations/c9': () => ({ json: { id: 'c9', created_at: '2026-12-25T09:00:00Z', messages: [
        { id: 1, role: 'user', text: 'veg biryani', content: { text: 'veg biryani' }, created_at: '' },
        { id: 2, role: 'model', text: null, content: { role: 'model', parts: [{ function_call: { id: 'f1', name: 'search_restaurants', args: { query: 'biryani' } } }] }, created_at: '' },
        { id: 3, role: 'tool', text: null, content: { results: [{ id: 'f1', name: 'search_restaurants', ok: true, result: { restaurants: [{}, {}] } }] }, created_at: '' },
        { id: 4, role: 'model', text: 'Two options.', content: { role: 'model', parts: [{ text: 'Two options.' }] }, created_at: '' },
      ] } }),
    })
    renderApp('/')
    await userEvent.click(await screen.findByRole('link', { name: /veg biryani/ }))
    expect(await screen.findByText('Two options.')).toBeInTheDocument()
    expect(screen.getByText('veg biryani', { selector: 'div' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /Search/ }))
    expect(screen.getByText('2 restaurants')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /veg biryani/ })).toHaveAttribute('aria-current', 'page')
  })

  it("shows a clear error for a chat that isn't yours", async () => {
    setup()
    renderApp('/c/someone-elses')
    expect(await screen.findByText("This chat doesn't exist or isn't yours.")).toBeInTheDocument()
  })

  it('profile card in the sidebar reflects the profile and links to it', async () => {
    setup()
    renderApp('/')
    const card = await screen.findByRole('link', { name: 'Your profile' })
    expect(card).toHaveTextContent('🥦 Veg · 🚫🥜 · ₹500 · 📍 Bengaluru')
    expect(card).toHaveAttribute('href', '/profile')
  })

  it('voice input fills the box when the browser supports it (hidden otherwise)', async () => {
    setup()
    const { unmount } = renderApp('/')
    await screen.findByRole('heading', { name: /, Alice$/ })
    expect(screen.queryByRole('button', { name: 'Speak your message' })).not.toBeInTheDocument()
    unmount()

    let instance: { onresult: (e: unknown) => void; onend: () => void; lang: string } | null = null
    class FakeRecognition {
      lang = ''
      interimResults = false
      continuous = false
      onresult = null
      onend = null
      onerror = null
      constructor() {
        instance = this as never
      }
      start() {}
      stop() {
        instance?.onend()
      }
    }
    vi.stubGlobal('webkitSpeechRecognition', FakeRecognition)
    renderApp('/')
    await userEvent.click(await screen.findByRole('button', { name: 'Speak your message' }))
    expect(instance!.lang).toBe('en-IN')
    act(() => instance!.onresult({ resultIndex: 0, results: [{ 0: { transcript: 'paneer tikka' }, isFinal: true }] }))
    expect(input()).toHaveValue('paneer tikka')
    fireEvent.click(screen.getByRole('button', { name: 'Stop voice input' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Speak your message' })).toBeInTheDocument())
  })
})
