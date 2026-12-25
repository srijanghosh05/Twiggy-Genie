import { expect, test } from '@playwright/test'
import { assertHistoryValid, auth, openAs, signUp } from './helpers'

/** Stop mid-turn in a real browser: the fetch is aborted, the backend stores STOPPED
results so the history stays valid, and the next message works normally. */
test('Stop during a tool-using turn keeps the conversation usable', async ({ page, request }) => {
  const user = await signUp(request)
  await openAs(page, user)

  const box = page.getByRole('textbox', { name: 'Message Genie' })
  await box.fill('Compare the menus of the three fastest veg restaurants near me and suggest a dinner for two.')
  await box.press('Enter')

  // Stop as soon as Genie has started its first tool: the turn is mid-way (more model and tool steps follow).
  const firstChip = page.getByRole('list', { name: 'Tools Genie used' }).getByRole('listitem').first()
  await expect(firstChip).toBeVisible({ timeout: 60_000 })
  await page.getByRole('button', { name: 'Stop' }).click()

  await expect(page.getByText('Stopped', { exact: true })).toBeVisible()
  await expect(box).toBeEnabled()
  await expect(page.getByRole('button', { name: 'Stop' })).toHaveCount(0)
  await page.screenshot({ path: 'e2e/.results/stop-after.png', fullPage: true })

  const conversationId = page.url().split('/c/')[1]
  expect(conversationId).toBeTruthy()

  // The server saw the disconnect and closed the turn properly.
  await expect.poll(async () => {
    const conv = await (await request.get(`/api/genie/conversations/${conversationId}`, { headers: auth(user) })).json()
    const last = conv.messages[conv.messages.length - 1]
    return last?.content?.notice ?? last?.role
  }, { timeout: 20_000 }).toBe('STOPPED')
  const stopped = await (await request.get(`/api/genie/conversations/${conversationId}`, { headers: auth(user) })).json()
  assertHistoryValid(stopped.messages)

  // The next message in the same chat gets a normal reply.
  await box.fill('Never mind. Just suggest one veg place near me, briefly.')
  await box.press('Enter')
  const reply = page.getByRole('article', { name: 'Genie' }).last()
  await expect(reply.getByRole('button', { name: 'Show details' })).toBeVisible({ timeout: 120_000 })
  await expect(reply.getByRole('status').filter({ hasText: /went wrong|busy|too long|Connection/ })).toHaveCount(0)
  expect((await reply.innerText()).trim().length).toBeGreaterThan(20)

  const after = await (await request.get(`/api/genie/conversations/${conversationId}`, { headers: auth(user) })).json()
  assertHistoryValid(after.messages)
  await page.screenshot({ path: 'e2e/.results/stop-followup.png', fullPage: true })
})
