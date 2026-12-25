import type { Preview } from '../lib/genieTypes'

export const PREVIEW: Preview = {
  confirmation_id: 'cf1', restaurant: { id: 'R001', name: 'Dosa Den', is_open: true },
  items: [{ dish_id: 'D0001', name: 'Masala Dosa', unit_price: 120, qty: 2, line_total: 240 }],
  subtotal: 240, delivery_fee: 30, total: 270, eta_minutes: 31, address: '1 MG Road',
  expires_at: '2026-12-25T10:05:00Z', high_value: false, budget: 500, over_budget: false,
}
