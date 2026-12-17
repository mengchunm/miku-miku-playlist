// Run after npm run build. Uses only a local production preview and a fake submission.
import assert from 'node:assert/strict'
import { chromium, devices, webkit } from 'playwright-core'
import { preview } from 'vite'
const server = await preview({ preview: { host: '127.0.0.1', port: 0, open: false } })
const url = `http://127.0.0.1:${server.httpServer.address().port}/`
const entry = { id: 1001, base: '/', files: { card: 'scenes/00-last.webp', thumb: 'scenes/00-thumb.webp', audio: 'music/00.mp3' }, song: { title: 'Test submission', composer: ['test'], colors: { paper: '#fff', ink: '#222' } } }
async function catalogue(browser) {
  for (const restore of [false, true]) {
    const page = await browser.newPage({ serviceWorkers: 'block' })
    await page.addInitScript(saved => {
      localStorage.setItem('miku-liked', '[1,1001]')
      if (saved) localStorage.setItem('miku-resume', JSON.stringify({ mode: 'songs', key: 'user-1001', t: 4 }))
    }, restore)
    let release
    const gate = new Promise(resolve => { release = resolve })
    await page.route('**/u/catalog.json', async route => { await gate; await route.fulfill({ json: { songs: [entry] } }) })
    await page.goto(url, { waitUntil: 'domcontentloaded' })
    if (!restore) {
      await page.locator('main[data-scene="0"] canvas.visible').waitFor({ timeout: 4500 })
      assert.deepEqual(await page.evaluate(() => JSON.parse(localStorage.getItem('miku-liked'))), [1, 1001])
    }
    release()
    await page.locator('.playlist .item').filter({ hasText: 'Test submission' }).waitFor({ state: 'attached' })
    if (restore) await page.waitForFunction(() => document.querySelector('main').dataset.scene === '1001' && document.querySelector('audio').currentTime > 3.9)
    else assert.equal(await page.locator('main').getAttribute('data-scene'), '0')
    await page.close()
  }
  console.log('Nonblocking catalogue, likes and submitted track resume OK')
}
async function warming(browser, device, auto) {
  const page = await browser.newPage(devices[device])
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  await page.addInitScript(wifi => {
    Object.defineProperty(navigator, 'connection', { value: { type: wifi ? 'wifi' : undefined, effectiveType: '4g', saveData: false } })
  }, auto)
  await page.goto(url)
  await page.locator('canvas.visible').waitFor()
  await page.waitForFunction(() => !!navigator.serviceWorker.controller)
  await page.getByRole('button', { name: '更多选项' }).click()
  const toggle = page.getByRole('button', { name: /缓存.*动画|动画已缓存|等待网络/ })
  assert.equal(await toggle.getAttribute('aria-pressed'), String(auto))
  if (!auto) await toggle.click()
  const count = () => page.evaluate(async () => (await (await caches.open('miku-atlases-v1')).keys()).length)
  async function waitForCount(target) {
    const end = Date.now() + 24000
    while (await count() < target && Date.now() < end) await page.waitForTimeout(200)
    assert.ok(await count() >= target, `expected ${target} cached animations`)
  }
  await waitForCount(4)
  await toggle.click()
  await page.waitForTimeout(500)
  const paused = await count()
  await page.waitForTimeout(2000)
  assert.equal(await count(), paused)
  await page.evaluate(() => { navigator.connection.saveData = true })
  await toggle.click()
  await page.waitForTimeout(2000)
  assert.equal(await count(), paused)
  await page.evaluate(() => { navigator.connection.saveData = false })
  await toggle.click(); await toggle.click()
  if (auto) {
    await page.getByText('主动画已缓存', { exact: true }).waitFor({ timeout: 100000 })
    assert.equal(await count(), 39)
    await page.reload()
    await page.locator('canvas.visible').waitFor()
    assert.equal(await count(), 39)
    await page.context().setOffline(true)
    await page.evaluate(() => document.querySelectorAll('.playlist .item:not(.liked-entry)')[38].click())
    await page.locator('main[data-scene="38"] canvas.visible').waitFor({ timeout: 6000 })
  } else await waitForCount(paused + 1)
  assert.deepEqual(errors, [])
  console.log(device, 'cached', await count(), 'pause, data saver and resume OK')
  await page.close()
}
try {
  for (const mobile of [true, false]) {
    const browser = mobile ? await webkit.launch() : await chromium.launch({ channel: 'chrome' })
    try {
      if (!mobile) await catalogue(browser)
      await warming(browser, mobile ? 'iPhone 13' : 'Pixel 7', !mobile)
    } finally { await browser.close() }
  }
} finally { await server.close() }
