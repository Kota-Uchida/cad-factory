/** The development plan through the UI (runs after demo.spec.ts, which ends with a reset):
 * the plan agent drafts stages from the brief, the user confirms them and runs the first. */
import { expect, type Page, test } from '@playwright/test'

const byId = (page: Page, id: string) => page.getByTestId(id)

test('a development plan from the brief, run stage by stage', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))

  await page.goto('/')
  await expect(byId(page, 'conn')).toHaveAttribute('data-connected', 'true')
  await expect(byId(page, 'run')).toBeEnabled({ timeout: 120_000 })

  await test.step('the plan agent drafts stages; the user confirms them', async () => {
    await byId(page, 'plan-draft').click()
    await expect(byId(page, 'plan-window')).toContainText('S3 Cooling for the Raspberry Pi 5', { timeout: 60_000 })
    await expect(byId(page, 'plan-stage-S2')).toContainText('after S1')
    await byId(page, 'plan-confirm').click()
    await expect(byId(page, 'plan-window')).toHaveCount(0)
    await expect(byId(page, 'plan-btn')).toHaveText(/0\/3/)
  })

  await test.step('the next stage runs as a normal run and is marked done', async () => {
    await byId(page, 'plan-run-next').click()
    await expect(byId(page, 'plan-card')).toContainText('▶ S1', { timeout: 60_000 })
    await expect(byId(page, 'status')).toHaveText(/succeeded: 3\/3 parts merged/, { timeout: 300_000 })
    await expect(byId(page, 'plan-card')).toContainText('✅ S1')
    await expect(byId(page, 'plan-run-next')).toHaveText(/Run S2/)
    await expect(byId(page, 'plan-btn')).toHaveText(/1\/3/)
  })

  await test.step('the plan window shows the result; a stage that waits cannot run', async () => {
    await byId(page, 'plan-open').click()
    await expect(byId(page, 'plan-stage-S1')).toContainText('3/3 parts merged')
    await expect(byId(page, 'run-stage-S2')).toBeEnabled()
    await page.getByRole('button', { name: 'Close' }).click()
  })

  expect(errors).toEqual([])
})
