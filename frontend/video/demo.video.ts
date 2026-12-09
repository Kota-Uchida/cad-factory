/** The demo video: one take through CadFactory's main features with the scripted mock
 * provider, driven at a human pace with a visible cursor. No captions (they are added in
 * editing). Recorded by playwright.video.config.ts; `npm run video` makes the MP4.
 *
 * Storyboard:
 *  1. product brief from one sentence      6. visual review: numbered pins, Fix / Fine
 *  2. development plan in stages           7. engineering checks (CoG, overhangs)
 *  3. three agents work in parallel in 3D   8. history: time travel to an old version
 *  4. the gate rejects a clash, agent fixes 9. sketch on the view → an agent edits the part
 *  5. steering a busy agent mid-run        10. a request that breaks the brief → alternative */
import { expect, type Locator, type Page, test } from '@playwright/test'
import '../src/cadDemo'

type V3 = [number, number, number]

const BRIEF = 'A small outdoor rover with a Raspberry Pi 5 and a front camera. ' +
  'I want to swap the battery from the top, quickly, in the field.'
const MOVE_ASK = 'That bracket should sit a little farther back.'
const VENTS = 'Cut vent slots here'
const FIXED_PANEL = 'Add a fixed top panel to close the top.'

// camera positions (design frame, mm, Z up): position, target
const VIEW = {
  overview: [330, -400, 320] as V3, centre: [0, 0, 40] as V3,
  battery: [40, -260, 230] as V3, batteryAt: [-90, 0, 50] as V3,
  camera: [250, -210, 190] as V3, cameraAt: [95, 0, 60] as V3,
}

/** A visible cursor: headless Chromium draws none. Follows the real mouse events. */
const CURSOR = `
addEventListener('DOMContentLoaded', () => {
  const c = document.createElement('div')
  c.id = '__cursor'
  c.innerHTML = '<svg width="26" height="26" viewBox="0 0 26 26"><path d="M3 2 L3 21 L8 16 L12 24 L15.5 22.5 L11.5 14.5 L18.5 14.5 Z" fill="#fff" stroke="#111" stroke-width="1.6" stroke-linejoin="round"/></svg>'
  Object.assign(c.style, { position: 'fixed', left: '0', top: '0', width: '26px', height: '26px', zIndex: '2147483647',
    pointerEvents: 'none', transform: 'translate(-3px,-2px)', transition: 'transform 80ms', filter: 'drop-shadow(0 1px 2px rgba(0,0,0,.45))' })
  document.body.appendChild(c)
  const ring = document.createElement('div')
  Object.assign(ring.style, { position: 'fixed', width: '34px', height: '34px', margin: '-17px 0 0 -17px', borderRadius: '50%',
    border: '3px solid rgba(59,130,246,.9)', zIndex: '2147483646', pointerEvents: 'none', opacity: '0', transition: 'opacity 350ms, transform 350ms' })
  document.body.appendChild(ring)
  const at = (e) => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px' }
  addEventListener('mousemove', at, true)
  addEventListener('pointermove', at, true)
  addEventListener('mousedown', (e) => {
    at(e); c.style.transform = 'translate(-3px,-2px) scale(.85)'
    ring.style.transition = 'none'; ring.style.left = e.clientX + 'px'; ring.style.top = e.clientY + 'px'
    ring.style.opacity = '1'; ring.style.transform = 'scale(.4)'
    requestAnimationFrame(() => { ring.style.transition = 'opacity 450ms, transform 450ms'; ring.style.opacity = '0'; ring.style.transform = 'scale(1.3)' })
  }, true)
  addEventListener('mouseup', () => { c.style.transform = 'translate(-3px,-2px)' }, true)
})`

let mouse = { x: 960, y: 540 }

const byId = (page: Page, id: string) => page.getByTestId(id)
const hold = (page: Page, ms: number) => page.waitForTimeout(ms)

/** Move like a hand: speed depends on the distance. */
async function glide(page: Page, x: number, y: number) {
  const d = Math.hypot(x - mouse.x, y - mouse.y)
  await page.mouse.move(x, y, { steps: Math.round(Math.min(45, Math.max(8, d / 14))) })
  mouse = { x, y }
}

async function centre(loc: Locator) {
  await loc.scrollIntoViewIfNeeded()
  const b = (await loc.boundingBox())!
  return { x: b.x + b.width / 2, y: b.y + b.height / 2 }
}

async function hover(page: Page, loc: Locator, pause = 250) {
  const at = await centre(loc)
  await glide(page, at.x, at.y)
  await hold(page, pause)
}

async function click(page: Page, loc: Locator, pause = 250) {
  await hover(page, loc, pause)
  await page.mouse.click(mouse.x, mouse.y)
}

/** Click a field, clear it and type at a readable pace. */
async function type(page: Page, loc: Locator, text: string) {
  await click(page, loc)
  await loc.fill('')
  await loc.pressSequentially(text, { delay: 38 })
}

async function view(page: Page, pos: V3, target: V3, ms = 1800) {
  await page.evaluate(([p, t, m]) => window.cadDemo!.setView(p as V3, t as V3, m as number), [pos, target, ms] as const)
  await hold(page, ms + 200)
}

async function pointOn(page: Page, part: string, dz = 0) {
  await expect.poll(() => page.evaluate(([p, z]) => window.cadDemo?.partScreen(p as string, z as number), [part, dz]),
    { message: `${part} on screen` }).not.toBeNull()
  return (await page.evaluate(([p, z]) => window.cadDemo!.partScreen(p as string, z as number), [part, dz]))!
}

async function thought(page: Page, agent: string, text: string, timeout = 300_000) {
  await expect.poll(() => page.evaluate((a) => window.cadDemo!.state().agents.find((x) => x.id === a)?.thought ?? '', agent),
    { timeout, message: `${agent} thinks "${text}"` }).toContain(text)
}

async function drag(page: Page, from: [number, number], to: [number, number]) {
  await glide(page, ...from)
  await page.mouse.down()
  await page.mouse.move(...to, { steps: 30 })
  mouse = { x: to[0], y: to[1] }
  await page.mouse.up()
}

test('CadFactory demo video', async ({ page }) => {
  page.on('dialog', (d) => void d.accept())
  await page.addInitScript(CURSOR)

  // ---- opening: the chassis template
  await page.goto('/')
  await expect(byId(page, 'conn')).toHaveAttribute('data-connected', 'true')
  await expect(byId(page, 'parts-list').locator('span')).toHaveText(['chassis_base', 'wheel_hubs', 'wheels'], { timeout: 120_000 })
  await page.mouse.move(mouse.x, mouse.y)
  await view(page, VIEW.overview, VIEW.centre, 10)
  await hold(page, 1500)
  await view(page, [260, -330, 200], VIEW.centre, 3000)

  // ---- 1. the product brief from one sentence
  await click(page, byId(page, 'brief-btn'))
  await expect(byId(page, 'brief-window')).toBeVisible()
  await type(page, byId(page, 'brief-text'), BRIEF)
  await click(page, byId(page, 'brief-send'))
  await expect(byId(page, 'brief-confirm')).toBeEnabled({ timeout: 60_000 })
  await hold(page, 1200)
  await hover(page, byId(page, 'brief-window').getByText('P1 Battery swappable from the top'), 2500)
  await click(page, byId(page, 'brief-confirm'))
  await expect(byId(page, 'brief-window')).toHaveCount(0)
  await hold(page, 800)

  // ---- 2. the development plan
  await click(page, byId(page, 'plan-draft'))
  await expect(byId(page, 'plan-window')).toContainText('S3 Cooling for the Raspberry Pi 5', { timeout: 60_000 })
  await hold(page, 1000)
  for (const s of ['S1', 'S2', 'S3']) await hover(page, byId(page, `plan-stage-${s}`), 1300)
  await click(page, byId(page, 'plan-confirm'))
  await expect(byId(page, 'plan-window')).toHaveCount(0)

  // ---- 3 + 4. stage S1: three agents in parallel; the gate rejects the battery's clash
  await click(page, byId(page, 'plan-run-next'))
  await expect(byId(page, 'agent-camera')).toBeVisible({ timeout: 60_000 })
  await hover(page, byId(page, 'agents'), 600)
  await view(page, VIEW.battery, VIEW.batteryAt, 2500)
  await thought(page, 'battery', 'Raising it')
  await hold(page, 3000)
  await view(page, VIEW.overview, VIEW.centre, 2500)

  // ---- 5. steering a busy agent: Ctrl+click the bracket and ask
  await expect.poll(() => page.evaluate(() => window.cadDemo!.hasPart('camera_bracket')), { timeout: 300_000 }).toBe(true)
  await view(page, VIEW.camera, VIEW.cameraAt, 2200)
  await thought(page, 'camera', 'field of view')
  const at = await pointOn(page, 'camera_bracket', 10)
  await glide(page, at.x, at.y)
  await hold(page, 400)
  await page.keyboard.down('Control')
  await page.mouse.click(at.x, at.y)
  await page.keyboard.up('Control')
  await type(page, byId(page, 'chat-text'), MOVE_ASK)
  await hold(page, 400)
  await byId(page, 'chat-text').press('Enter')
  await thought(page, 'camera', 'one grid pitch')
  await hold(page, 4000)

  // ---- 6. the visual review: two numbered pins; one click per pin
  await expect(byId(page, 'signoff-camera')).toContainText('Thin gussets look tacked on', { timeout: 300_000 })
  await view(page, VIEW.camera, VIEW.cameraAt, 1500)
  await expect(byId(page, 'pin-camera-1')).toBeVisible()
  await hover(page, byId(page, 'pin-camera-1'), 1500)
  await hover(page, byId(page, 'pin-camera-2'), 1500)
  await click(page, byId(page, 'signoff-fix-camera-1'), 500)
  await click(page, byId(page, 'signoff-fine-camera-2'), 500)
  await click(page, byId(page, 'signoff-send-camera'), 700)
  await thought(page, 'camera', 'triangular ribs')
  await expect(byId(page, 'status')).toHaveText(/succeeded: 3\/3 parts merged/, { timeout: 300_000 })
  await hold(page, 2500)
  await view(page, VIEW.overview, VIEW.centre, 2500)

  // ---- 7. engineering checks: centre of gravity, tip angle, print overhangs
  const over = byId(page, 'finding-overhang:camera_bracket')
  await expect(over).toContainText('mm² of overhangs', { timeout: 180_000 })
  await hover(page, byId(page, 'checks-mass'), 2000)
  await click(page, over, 400)
  await expect(over).toContainText('best print orientation')
  await hold(page, 2500)

  // the camera's review, full size
  await click(page, byId(page, 'review-img-camera'))
  await expect(byId(page, 'review-lightbox')).toBeVisible()
  await hold(page, 3000)
  await page.keyboard.press('Escape')

  // ---- 8. history: every version is kept; show an old one in 3D
  await click(page, page.getByTestId('grow-version').first())
  await click(page, byId(page, 'tt-show'))
  await expect(byId(page, 'time-travel')).toContainText('Viewing')
  await hold(page, 3000)
  await click(page, page.getByRole('button', { name: 'Back to live' }))
  await expect(byId(page, 'time-travel')).toHaveCount(0)
  await hold(page, 800)

  // ---- 9. a sketch on the view: circle the Pi mount, write what to do
  await click(page, byId(page, 'sketch'))
  await view(page, [60, -260, 380], [20, 0, 40], 1500)
  await click(page, byId(page, 'sketch-capture'))
  await expect(byId(page, 'sketch-surface')).toBeVisible()
  const pi = await pointOn(page, 'pi5_mount')
  await drag(page, [pi.x - 45, pi.y - 28], [pi.x + 45, pi.y + 28])
  await type(page, byId(page, 'callout-note-1'), VENTS)
  await hold(page, 600)
  await click(page, byId(page, 'sketch-send'))
  await expect(byId(page, 'intent-card')).toContainText('vent slots → pi5_mount', { timeout: 60_000 })
  await hold(page, 2000)
  await expect(byId(page, 'status')).toHaveText(/succeeded: 1\/1 parts merged/, { timeout: 300_000 })
  await view(page, [-10, -150, 260], [-5, 0, 45], 2500)
  await hold(page, 2500)

  // ---- 10. a request that breaks the brief: the run pauses and offers an alternative
  await view(page, VIEW.overview, VIEW.centre, 2000)
  await type(page, byId(page, 'prompt'), FIXED_PANEL)
  await click(page, byId(page, 'run'))
  await expect(byId(page, 'review')).toContainText('critical requirement', { timeout: 60_000 })
  await hover(page, byId(page, 'review'), 4000)
  await click(page, byId(page, 'review-alt-0'), 800)
  await expect(byId(page, 'status')).toHaveText(/succeeded: 1\/1 parts merged/, { timeout: 300_000 })
  await view(page, VIEW.battery, VIEW.batteryAt, 2500)
  await hold(page, 2000)

  // ---- closing: the finished rover, all round
  await glide(page, 1900, 1060)
  for (const p of [[330, -400, 320], [380, 300, 280], [-380, 330, 300], [-360, -380, 260], [330, -400, 320]] as V3[])
    await view(page, p, VIEW.centre, 2600)
  await hold(page, 2000)
})
