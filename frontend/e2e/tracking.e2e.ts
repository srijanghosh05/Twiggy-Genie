import { auth, expect, openAs, signUp, test } from './helpers'

/** A real order through the UI: preview card -> "Yes, place it" -> the tracking card follows
GET /orders/{id}/events through every stage to DELIVERED (about 2 minutes at 30 s a stage). */
test('preview, confirm and track a real order to DELIVERED', async ({ page, request }) => {
  test.setTimeout(6 * 60_000)
  const user = await signUp(request)

  // Put one safe, open dish in the cart through the REST API, like the user would from a menu.
  // REST returns the list itself (the MCP tool wraps it in {restaurants}).
  const restaurants = await (await request.get('/restaurants?sort_by=eta&limit=5', { headers: auth(user) })).json()
  const restaurant = restaurants.find((r: { is_open: boolean }) => r.is_open)
  const dish = restaurant.matching_dishes.find((d: { safe_for_me: boolean; price: number }) => d.safe_for_me && d.price < 800)
  expect(dish, 'a safe dish under ₹800').toBeTruthy()
  const added = await request.post('/cart/items', { headers: auth(user), data: { dish_id: dish.id, qty: 1 } })
  expect(added.status(), await added.text()).toBe(200)

  await openAs(page, user)
  const panel = page.getByRole('complementary').getByRole('region', { name: 'Cart' })
  await expect(panel.getByText(dish.name)).toBeVisible()

  const box = page.getByRole('textbox', { name: 'Message Genie' })
  await box.fill("Please preview the order for what's already in my cart. Don't change the cart.")
  await box.press('Enter')

  const preview = page.getByRole('region', { name: 'Order preview' }).last()
  await expect(preview).toBeVisible({ timeout: 120_000 })
  await expect(preview.getByText(dish.name)).toBeVisible()
  const confirm = preview.getByRole('button', { name: '✅ Yes, place it' })
  await expect(confirm).toBeEnabled({ timeout: 60_000 }) // enabled once Genie finished the turn
  await page.screenshot({ path: 'e2e/.results/tracking-preview.png', fullPage: true })
  await confirm.click()

  const card = page.getByRole('region', { name: 'Order tracking' })
  await expect(card).toBeVisible({ timeout: 120_000 })
  const status = card.getByTestId('order-status')
  await expect(card.getByText(restaurant.name)).toBeVisible()
  await expect(card.getByRole('button', { name: 'Cancel order' })).toBeVisible()
  await expect(panel.getByText(/Your cart is empty/)).toBeVisible() // the order emptied the cart
  await page.screenshot({ path: 'e2e/.results/tracking-placed.png', fullPage: true })

  // Record every status the card shows until it's delivered.
  const seen: string[] = []
  const deadline = Date.now() + 4 * 60_000
  while (Date.now() < deadline) {
    const text = (await status.innerText()).replace(/^\S+\s/u, '').trim()
    if (seen[seen.length - 1] !== text) seen.push(text)
    if (text === 'Delivered') break
    if (text === 'On the way') await expect(card.getByRole('button', { name: 'Cancel order' })).toHaveCount(0)
    await page.waitForTimeout(1000)
  }
  console.log('statuses seen:', seen.join(' -> '))
  expect(seen[seen.length - 1]).toBe('Delivered')
  // Polling every 2 s, the card can't skip a 30 s stage.
  expect(seen).toEqual(['Placed', 'Accepted', 'Preparing', 'On the way', 'Delivered'])
  await expect(card.getByText(/Delivered at .* Enjoy!/)).toBeVisible()
  await expect(card.getByRole('button', { name: 'Cancel order' })).toHaveCount(0)
  await expect(card.getByRole('list', { name: 'Order progress' }).getByRole('listitem')).toHaveCount(5)
  await page.screenshot({ path: 'e2e/.results/tracking-delivered.png', fullPage: true })

  const orderId = await card.getAttribute('data-order-id')
  expect(orderId).toBeTruthy()
  const order = await (await request.get(`/orders/${orderId}`, { headers: auth(user) })).json()
  expect(order.status).toBe('DELIVERED')
  expect(order.timeline.map((t: { stage: string }) => t.stage)).toEqual(['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED'])

  // The same order in My orders, and its detail page.
  await page.getByRole('link', { name: 'My orders' }).click()
  const row = page.getByRole('list', { name: 'Orders' }).getByRole('link').first()
  await expect(row).toContainText(restaurant.name)
  await expect(row).toContainText(dish.name)
  await expect(row.getByTestId('order-status')).toHaveText(/Delivered/)
  await row.click()
  const details = page.getByRole('article', { name: 'Order details' })
  await expect(details.getByRole('region', { name: 'Timeline' }).getByRole('listitem')).toHaveCount(5)
  await expect(details.getByRole('button', { name: 'Cancel order' })).toHaveCount(0)
  await page.waitForTimeout(400) // let the fade-in finish
  await page.screenshot({ path: 'e2e/.results/order-detail-delivered.png', fullPage: true })
})

/** Cancel from the order page. The order is placed through the REST API (no Gemini needed). */
test('cancel an order from its detail page', async ({ page, request }) => {
  const user = await signUp(request)
  const restaurants = await (await request.get('/restaurants?sort_by=eta&limit=5', { headers: auth(user) })).json()
  const dish = restaurants.find((r: { is_open: boolean }) => r.is_open).matching_dishes.find((d: { safe_for_me: boolean }) => d.safe_for_me)
  expect((await request.post('/cart/items', { headers: auth(user), data: { dish_id: dish.id, qty: 1 } })).status()).toBe(200)
  const preview = await (await request.post('/orders/preview', { headers: auth(user) })).json()
  const placed = await request.post('/orders', { headers: auth(user), data: { confirmation_id: preview.confirmation_id } })
  expect(placed.status(), await placed.text()).toBe(201)
  const order = await placed.json()

  await openAs(page, user, '/my-orders') // a direct page load, like a refresh
  const row = page.getByRole('list', { name: 'Orders' }).getByRole('link').first()
  await expect(row.getByTestId('order-status')).toHaveText(/Placed|Accepted/)
  await row.click()
  await expect(page).toHaveURL(new RegExp(`/my-orders/${order.id}$`))
  const details = page.getByRole('article', { name: 'Order details' })
  await details.getByRole('button', { name: 'Cancel order' }).click()
  await details.getByRole('button', { name: 'Yes, cancel' }).click()
  await expect(details.getByTestId('order-status')).toHaveText(/Cancelled/)
  await expect(page.getByText('Order cancelled.')).toBeVisible()
  await expect(details.getByRole('region', { name: 'Timeline' })).toContainText('Cancelled')
  await page.reload() // the detail page survives a refresh too
  await expect(page.getByRole('article', { name: 'Order details' }).getByTestId('order-status')).toHaveText(/Cancelled/)
  expect((await (await request.get(`/orders/${order.id}`, { headers: auth(user) })).json()).status).toBe('CANCELLED')

  await page.getByRole('link', { name: 'My orders' }).click()
  await expect(page.getByRole('list', { name: 'Orders' }).getByTestId('order-status').first()).toHaveText(/Cancelled/)
  await page.waitForTimeout(400) // let the fade-in finish
  await page.screenshot({ path: 'e2e/.results/orders-list.png', fullPage: true })
})

/** Layout check at phone size: the sidebar is behind a menu and the cart is a floating button. */
test('mobile layout: menu drawer and cart bottom sheet', async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const user = await signUp(request)
  await openAs(page, user)
  await expect(page.getByRole('button', { name: 'Open menu' })).toBeVisible()
  await expect(page.getByRole('complementary')).toHaveCount(0) // both side columns hidden
  await page.screenshot({ path: 'e2e/.results/mobile-empty.png' })

  await page.getByRole('button', { name: /Open cart/ }).click()
  await expect(page.getByRole('dialog', { name: 'Cart' })).toBeVisible()
  await page.waitForTimeout(400) // let the slide-in finish before the screenshot
  await page.screenshot({ path: 'e2e/.results/mobile-cart.png' })
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog', { name: 'Cart' })).toHaveCount(0)

  await page.getByRole('button', { name: 'Open menu' }).click()
  const menu = page.getByRole('dialog', { name: 'Menu' })
  await expect(menu.getByRole('button', { name: '✨ New chat' })).toBeVisible()
  await expect(menu.getByRole('link', { name: 'Your profile' })).toContainText('📍 Bengaluru')
  await page.waitForTimeout(400)
  await page.screenshot({ path: 'e2e/.results/mobile-menu.png' })
})
