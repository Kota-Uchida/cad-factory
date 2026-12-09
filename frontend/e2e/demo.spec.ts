/** The scripted demo through the UI: pick, a development plan whose first stage builds the
 * rover (a gate rejection, a sign-off on the visual review), talk to an agent mid-run, graph
 * and time travel, a sketch on the view, a design review that pauses the run, reset. Runs
 * against LLM_PROVIDER=mock. One test, so the rover is built only once. */
import { expect, type Page, test } from '@playwright/test'
import '../src/cadDemo'

const MOVE_ASK = 'That bracket should sit a little farther back.'
const FIXED_PANEL = 'Add a fixed top panel to close the top.'

const byId = (page: Page, id: string) => page.getByTestId(id)
const parts = (page: Page) => byId(page, 'parts-list').locator('span')

async function pointOn(page: Page, part: string, dz = 0) {
  await expect.poll(() => page.evaluate(([p, z]) => window.cadDemo?.partScreen(p as string, z as number), [part, dz]),
    { message: `${part} on screen` }).not.toBeNull()
  return (await page.evaluate(([p, z]) => window.cadDemo!.partScreen(p as string, z as number), [part, dz]))!
}

type XY = [number, number]
async function drag(page: Page, from: XY, to: XY) {
  await page.mouse.move(...from)
  await page.mouse.down()
  await page.mouse.move(...to, { steps: 8 })
  await page.mouse.up()
}

test('the scripted demo, end to end', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('dialog', (d) => void d.accept())

  await test.step('the assembly loads and the backend is connected', async () => {
    await page.goto('/')
    await expect(byId(page, 'conn')).toHaveAttribute('data-connected', 'true')
    await expect(parts(page)).toHaveText(['chassis_base', 'wheel_hubs', 'wheels'], { timeout: 120_000 })
    await expect(byId(page, 'run')).toBeEnabled()
  })

  await test.step('pick mode references a feature in the request', async () => {
    await byId(page, 'prompt').fill('')
    await byId(page, 'pick').click()
    const at = await pointOn(page, 'chassis_base')
    await page.mouse.move(at.x, at.y)
    await expect(byId(page, 'tooltip')).toContainText('click: reference it')
    await page.mouse.click(at.x, at.y)
    await expect(byId(page, 'refs')).toContainText('chassis_base')
    await expect(byId(page, 'prompt')).toHaveValue(/^\[\w+ chassis_base › \w+\] $/)
    await page.keyboard.press('Escape')
    await expect(byId(page, 'pick')).not.toHaveClass(/btn-on/)
  })

  await test.step('the plan agent drafts stages from the brief; the user confirms them', async () => {
    await byId(page, 'plan-draft').click()
    await expect(byId(page, 'plan-window')).toContainText('S3 Cooling for the Raspberry Pi 5', { timeout: 60_000 })
    await expect(byId(page, 'plan-stage-S2')).toContainText('after S1')
    await byId(page, 'plan-confirm').click()
    await expect(byId(page, 'plan-window')).toHaveCount(0)
    await expect(byId(page, 'plan-btn')).toHaveText(/0\/3/)
  })

  await test.step('stage S1: three agents build the rover; the camera agent is redirected mid-run', async () => {
    await byId(page, 'plan-run-next').click()
    await expect(byId(page, 'plan-card')).toContainText('▶ S1', { timeout: 60_000 })
    await expect(byId(page, 'agent-camera')).toBeVisible({ timeout: 60_000 })
    await expect.poll(() => page.evaluate(() => window.cadDemo!.hasPart('camera_bracket')), { timeout: 90_000 }).toBe(true)
    // ask about the bracket where it sits: Ctrl+click opens the anchored chat
    const at = await pointOn(page, 'camera_bracket', 10)
    await page.keyboard.down('Control')
    await page.mouse.click(at.x, at.y)
    await page.keyboard.up('Control')
    await byId(page, 'chat-text').fill(MOVE_ASK)
    await byId(page, 'chat-text').press('Enter')
    await expect(byId(page, 'chat')).toHaveCount(0)
    // the moved bracket's review has two major points: the run waits for one click per pin
    await expect(byId(page, 'signoff-camera')).toContainText('Thin gussets look tacked on', { timeout: 300_000 })
    await expect(byId(page, 'pin-camera-1')).toBeVisible()
    await byId(page, 'signoff-fix-camera-1').click()
    await byId(page, 'signoff-fine-camera-2').click()
    await byId(page, 'signoff-send-camera').click()
    await expect(byId(page, 'signoff-camera')).toHaveCount(0)
    await expect(byId(page, 'status')).toHaveText(/succeeded: 3\/3 parts merged/, { timeout: 300_000 })
    await expect(parts(page)).toHaveText(
      ['battery_holder', 'camera_bracket', 'chassis_base', 'pi5_mount', 'wheel_hubs', 'wheels'])
    // the request reached the camera agent (as part of the run, or as a message to it)
    await byId(page, 'tab-log').click()
    await expect(byId(page, 'log')).toContainText(MOVE_ASK)
    await byId(page, 'tab-graph').click()
    // the stage is done and the next one can run
    await expect(byId(page, 'plan-card')).toContainText('✅ S1')
    await expect(byId(page, 'plan-run-next')).toHaveText(/Run S2/)
    await expect(byId(page, 'plan-btn')).toHaveText(/1\/3/)
  })

  await test.step('engineering checks: the Pi agent fixed its thin walls itself; Fix turns the rest into a request', async () => {
    // build_and_check told the pi agent its standoffs were 1.9 mm; it thickened them (v3)
    await byId(page, 'tab-log').click()
    await expect(byId(page, 'log')).toContainText('checks for pi5_mount: pi5_mount: walls down to 1.9 mm')
    await byId(page, 'tab-graph').click()
    const over = byId(page, 'finding-overhang:camera_bracket')
    await expect(over).toContainText('mm² of overhangs', { timeout: 180_000 })
    await expect(byId(page, 'finding-wall:pi5_mount')).toHaveCount(0)
    await expect(byId(page, 'checks-mass')).toContainText(/Tips forward on a \d+(\.\d)?° slope/)
    await expect(byId(page, 'cog-marker')).toBeAttached()
    await over.click()
    await expect(over).toContainText('best print orientation')
    await over.getByTestId('finding-fix').click()
    await expect(byId(page, 'prompt')).toHaveValue(/^Make camera_bracket printable without supports/)
    await byId(page, 'prompt').fill('')
  })

  await test.step('visual review: the agents looked at their parts; the review opens full size', async () => {
    // the camera agent fixed #1 (ribs) as asked; the second review is clean
    const cam = byId(page, 'review-camera')
    await expect(cam).toContainText('looks good')
    await expect(byId(page, 'review-pi')).toContainText('looks good')
    await byId(page, 'review-img-camera').click()
    await expect(byId(page, 'review-lightbox')).toContainText('triangular ribs')
    await page.keyboard.press('Escape')
    await expect(byId(page, 'review-lightbox')).toHaveCount(0)
    // the battery agent's first try clashed with the deck; the gate rejected it
    await byId(page, 'tab-log').click()
    await expect(byId(page, 'log')).toContainText('sinks 3 mm into the deck plate')
    await byId(page, 'tab-graph').click()
  })

  await test.step('the graph shows every version; time travel shows an old one in 3D', async () => {
    await expect(page.getByTestId('grow-version').first()).toBeVisible()
    expect(await page.getByTestId('grow-version').count()).toBeGreaterThanOrEqual(6)
    await expect(byId(page, 'grow-checkpoint')).toBeVisible()
    await page.getByTestId('grow-version').first().click()
    await expect(byId(page, 'detail')).toContainText('first version')
    await byId(page, 'tt-show').click()
    await expect(byId(page, 'time-travel')).toContainText('Viewing')
    await page.getByRole('button', { name: 'Back to live' }).click()
    await expect(byId(page, 'time-travel')).toHaveCount(0)
  })

  await test.step('a sketch: an unclear callout stops and asks; the fixed sketch runs', async () => {
    await byId(page, 'sketch').click()
    await page.evaluate(() => window.cadDemo!.setView([60, -260, 380], [20, 0, 40], 10))
    await page.waitForTimeout(800)
    await byId(page, 'sketch-capture').click()
    await expect(byId(page, 'sketch-surface')).toBeVisible()
    // ① circles the Pi mount; ② is a line on the empty background
    const at = await pointOn(page, 'pi5_mount')
    await drag(page, [at.x - 40, at.y - 25], [at.x + 40, at.y + 25])
    await byId(page, 'callout-note-1').fill('Cut vent slots here')
    await byId(page, 'add-callout').click()
    await byId(page, 'tool-line').click()
    const box = (await byId(page, 'sketch-surface').boundingBox())!
    await drag(page, [box.x + box.width - 160, box.y + 80], [box.x + box.width - 60, box.y + 140])
    await byId(page, 'callout-note-2').fill('and here?')
    await expect(byId(page, 'sketch-panel')).toContainText('misses the model')
    await byId(page, 'sketch-send').click()
    await expect(byId(page, 'intent-questions')).toContainText('does not touch any part', { timeout: 60_000 })
    await expect(byId(page, 'status')).toHaveText(/needs clarification/)
    await expect(byId(page, 'sketch-surface')).toBeVisible() // the sketch is kept for fixing
    // drop ② and send again: the run reads ① and cuts the vents
    await byId(page, 'sketch-panel').getByTitle('Remove this callout and its strokes').nth(1).click()
    await byId(page, 'sketch-send').click()
    await expect(byId(page, 'intent-card')).toContainText('vent slots → pi5_mount', { timeout: 60_000 })
    await expect(byId(page, 'sketch-panel')).toHaveCount(0)
    await expect(byId(page, 'status')).toHaveText(/succeeded: 1\/1 parts merged/, { timeout: 300_000 })
  })

  await test.step('a request that breaks the brief pauses for a decision; the alternative runs', async () => {
    await byId(page, 'prompt').fill(FIXED_PANEL)
    await byId(page, 'run').click()
    await expect(byId(page, 'review')).toContainText('critical requirement', { timeout: 60_000 })
    await expect(byId(page, 'status')).toHaveText(/waiting for your decision/)
    await byId(page, 'review-alt-0').click()
    await expect(byId(page, 'review')).toHaveCount(0)
    await expect(byId(page, 'status')).toHaveText(/succeeded: 1\/1 parts merged/, { timeout: 300_000 })
    await expect(parts(page)).toContainText(['top_cover'])
  })

  await test.step('the brief and the history are there; reset returns to the template', async () => {
    await byId(page, 'brief-btn').click()
    await expect(byId(page, 'brief-window')).toContainText('confirmed')
    await page.getByRole('button', { name: 'Close' }).click()
    expect(await byId(page, 'run-sel').locator('option').count()).toBeGreaterThanOrEqual(3)
    await byId(page, 'checkpoints').selectOption('cp/0')
    await byId(page, 'reset').click()
    await expect(parts(page)).toHaveText(['chassis_base', 'wheel_hubs', 'wheels'], { timeout: 60_000 })
  })

  expect(errors).toEqual([])
})
