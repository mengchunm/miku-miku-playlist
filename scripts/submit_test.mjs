// End-to-end test of song submission (npm test runs it after the build):
// the submission server (server/dist/miku-submit.mjs, MIKU_DEV=1, a temporary data folder)
// behind `vite preview`; the example package (examples/song-template.zip) goes through
// submit.html, the API refuses bad packages, review.html sets the password, previews and
// approves it, the player lists and plays it with its own controls and like effect, and
// unpublishing takes it away again. Needs Google Chrome and ffprobe.
import assert from 'node:assert/strict'
import { execFileSync, spawn } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { chromium } from 'playwright-core'

const API_PORT = String(18700 + Math.floor(Math.random() * 200))
process.env.MIKU_PORT = API_PORT
const { preview } = await import('vite')
const data = mkdtempSync(join(tmpdir(), 'miku-submit-'))
const env = { ...process.env, MIKU_DATA: data, MIKU_PORT: API_PORT, MIKU_DEV: '1', MIKU_MIN_FREE_GB: '0', MIKU_PER_HOUR: '50', MIKU_PER_DAY: '50' }
const api = spawn('node', ['server/dist/miku-submit.mjs'], { env, stdio: ['ignore', 'pipe', 'inherit'] })
await new Promise((resolve, reject) => { api.stdout.on('data', d => String(d).includes('miku-submit on') && resolve()); api.on('exit', code => reject(new Error(`server exited ${code}`))) })
const site = await preview({ preview: { host: '127.0.0.1', port: 0, open: false } })
const url = `http://127.0.0.1:${site.httpServer.address().port}/`
const errors = []
let browser
const form = (files, fields = { rights: 'yes' }) => {
  const f = new FormData()
  for (const [k, v] of Object.entries(fields)) f.append(k, v)
  for (const [path, body] of files) f.append(path, new Blob([body]), path)
  return f
}
const example = p => readFileSync(join('examples/song-template', p))
try {
  // ---- API: bad packages are refused before anything is stored ----
  const post = async files => { const r = await fetch(`${url}api/submissions`, { method: 'POST', body: form(files) }); return [r.status, (await r.json()).error] }
  const song = example('song.json')
  let [status, error] = await post([['song.json', song], ['audio.mp3', example('audio.mp3')], ['card.webp', example('card.webp')], ['run.sh', 'echo hi']])
  assert.equal(status, 400); assert.match(error, /不允许的文件/)
  ;[status, error] = await post([['song.json', song], ['audio.mp3', Buffer.from('not audio at all')], ['card.webp', example('card.webp')], ['thumb.webp', example('controls/knob.webp')]])
  assert.equal(status, 400); assert.match(error, /不是有效的 mp3/)
  ;[status, error] = await post([['song.json', song], ['audio.mp3', example('audio.mp3')], ['card.webp', example('controls/play.webp')], ['thumb.webp', example('controls/knob.webp')]])
  assert.equal(status, 400, 'card size does not divide into 6 × 5 cells'); assert.match(error, /整除|比例/)
  const r = await fetch(`${url}api/submissions`, { method: 'POST', body: form([['song.json', song]], {}) })
  assert.equal(r.status, 400)
  assert.equal((await fetch(`${url}api/admin/submissions`)).status, 401, 'admin needs a login')
  assert.equal((await fetch(`${url}api/submissions/AAAAAAAAAAAAAAAA`)).status, 404)

  browser = await chromium.launch({ channel: 'chrome', args: ['--enable-unsafe-swiftshader'] })
  const context = await browser.newContext({ viewport: { width: 1400, height: 950 } })
  context.setDefaultTimeout(15000)
  const page = await context.newPage()
  page.on('pageerror', e => errors.push(e.message))
  page.on('response', r => { if (r.status() >= 400) errors.push(`${r.status()} ${r.url()}`) })

  // ---- submit.html: the example zip is checked, previewed in the player and uploaded ----
  await page.goto(`${url}submit.html`)
  await page.getByRole('tab', { name: '上传资源包' }).click()
  await page.locator('input[type=file][accept=".zip"]').setInputFiles('examples/song-template.zip')
  await page.getByRole('heading', { name: '检查通过' }).waitFor()
  const framed = page.frameLocator('iframe[title="播放器预览"]')
  await framed.locator('main[data-scene="9999"]').waitFor()
  await framed.locator('.transport.skinned img[src^="blob:"]').first().waitFor()
  await framed.locator('canvas.visible').waitFor()
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: '提交审核' }).click()
  const code = (await page.locator('.done code').textContent()).trim()
  assert.match(code, /^[\w-]{16}$/)
  const state = await (await fetch(`${url}api/submissions/${code}`)).json()
  assert.equal(state.status, 'pending'); assert.equal(state.title, 'ひかりのわ')
  await page.getByRole('tab', { name: '我的投稿' }).click()
  await page.locator('.status[data-status=pending]').waitFor()

  // ---- review.html: one-time setup link, preview, an edit, approval ----
  const setup = execFileSync('node', ['server/dist/miku-submit.mjs', 'setup-token'], { env }).toString().trim()
  await page.goto(`${url}review.html#setup=${setup}`)
  await page.getByLabel('新密码').fill('correct horse battery')
  await page.getByLabel('再输入一次').fill('correct horse battery')
  await page.getByRole('button', { name: '设置并登录' }).click()
  await page.locator('.row-item', { hasText: 'ひかりのわ' }).click()
  const reviewFrame = page.frameLocator('iframe[title="播放器预览"]')
  await reviewFrame.locator('main[data-scene="1001"]').waitFor()
  await reviewFrame.locator('canvas.visible').waitFor()
  await page.getByLabel('中文名').fill('光之环（示例）')
  await page.getByRole('button', { name: '保存修改' }).click()
  await page.getByText('已保存修改').waitFor()
  page.once('dialog', d => d.accept())
  await page.getByRole('button', { name: '通过并上线' }).click()
  await page.locator('.detail .status[data-status=approved]').waitFor()
  // Approval moves the files to the public folder: one copy on disk.
  assert.equal(existsSync(join(data, 'submissions/1001/files')), false)
  await reviewFrame.locator('main[data-scene="1001"] .transport.skinned img[src*="/u/1001-"]').first().waitFor()
  // The setup link works once.
  const again = await fetch(`${url}api/admin/setup`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ token: setup, password: 'another password!' }) })
  assert.equal(again.status, 403)

  // ---- the player: listed after the video's songs, with its own skin and like effect ----
  const player = await context.newPage()
  player.on('pageerror', e => errors.push(e.message))
  player.on('response', r => { if (r.status() >= 400 && !r.url().includes('/music/') && !r.url().includes('/lyrics/')) errors.push(`${r.status()} ${r.url()}`) })
  await player.goto(url)
  await player.locator('main[data-mode="songs"]').waitFor()
  if (!(await player.locator('.playlist').isVisible())) await player.locator('.tools button[aria-expanded]').click()
  const item = player.locator('.playlist-items button.item', { hasText: 'ひかりのわ' })
  await item.locator('em.zh', { hasText: '光之环（示例）' }).waitFor()
  await item.click()
  await player.locator('main[data-scene="1001"]').waitFor()
  await player.locator('main[data-frame="29"]').waitFor()
  await player.waitForFunction(() => !document.querySelector('audio').paused && document.querySelector('audio').currentTime > .3)
  assert.match(await player.locator('.transport.skinned .play img').getAttribute('src'), /\/u\/1001-\w+\/controls\/pause\.webp$/)
  const heart = player.locator('.like .icon')
  assert.match(await heart.evaluate(i => getComputedStyle(i).backgroundImage), /controls\/heart\.webp/)
  await player.getByRole('button', { name: '喜欢', exact: true }).click()
  await player.waitForFunction(() => /heart-on\.webp/.test(getComputedStyle(document.querySelector('.like .icon')).backgroundImage))
  await player.locator('.lyrics-panel .head, .lyrics-panel', { hasText: '示例P' }).first().waitFor()
  // The like is remembered across a reload, and the song resumes.
  await player.reload()
  await player.locator('main[data-scene="1001"]').waitFor()
  assert.equal(await player.locator('.like').getAttribute('aria-pressed'), 'true')

  // ---- unpublish: gone from the catalog and the files ----
  await page.getByLabel(/原因/).fill('测试下架')
  page.once('dialog', d => d.accept())
  await page.getByRole('button', { name: '下架' }).click()
  await page.locator('.detail .status[data-status=removed]').waitFor()
  const catalog = await (await fetch(`${url}u/catalog.json`)).json()
  assert.equal(catalog.songs.length, 0)
  const removed = await (await fetch(`${url}api/submissions/${code}`)).json()
  assert.equal(removed.status, 'removed'); assert.equal(removed.reason, '测试下架')

  // ---- login: wrong passwords are refused, then rate limited ----
  const tries = []
  for (let i = 0; i < 9; i++) tries.push((await fetch(`${url}api/admin/login`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{"password":"wrong password"}' })).status)
  assert.deepEqual([tries[0], tries.at(-1)], [401, 429])

  assert.deepEqual(errors.filter(e => !/api\/submissions\/AAAA/.test(e)), [])
  console.log('Song submission OK')
} finally {
  await browser?.close()
  await site.close()
  api.kill()
  rmSync(data, { recursive: true, force: true })
}
