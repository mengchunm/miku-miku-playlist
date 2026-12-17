import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { chromium } from 'playwright-core'
import { preview } from 'vite'

const server = await preview({ preview: { host: '127.0.0.1', port: 0, open: false } })
const { port } = server.httpServer.address()
const url = `http://127.0.0.1:${port}/`
const errors = []
const manifest = JSON.parse(readFileSync('public/scenes/manifest.json', 'utf8'))
const hold = id => manifest[id].hold ?? 29
// Stands in for public/music/*.mp3 with ranged responses, so the audio stays seekable.
const standIn = readFileSync('public/playlist.m4a')
function serveStandIn(route) {
  const [, from = '0', to] = /bytes=(\d*)-(\d*)/.exec(route.request().headers().range ?? '') ?? []
  const start = Number(from), end = to ? Math.min(Number(to), standIn.length - 1) : standIn.length - 1
  return route.fulfill({
    status: 206, body: standIn.subarray(start, end + 1),
    headers: { 'content-type': 'audio/mp4', 'accept-ranges': 'bytes', 'content-range': `bytes ${start}-${end}/${standIn.length}` },
  })
}
const near = (actual, expected, label) => assert.ok(Math.abs(actual - expected) < .05, `${label}: ${actual} ≠ ${expected}`)
let browser
try {
  browser = await chromium.launch({ channel: 'chrome', args: ['--enable-unsafe-swiftshader'] })
  // A first visit opens in songs mode, with the lyrics column on desktop.
  {
    const fresh = await browser.newContext({ viewport: { width: 1360, height: 850 }, serviceWorkers: 'block' })
    // Submitted songs come from the submission server (scripts/submit_test.mjs covers them).
    await fresh.route(/\/u\/catalog\.json/, route => route.fulfill({ json: { songs: [] } }))
    const page = await fresh.newPage()
    await page.goto(url)
    await page.locator('main[data-mode="songs"]').waitFor()
    await page.locator('aside.lyrics-panel').waitFor({ state: 'attached' })
    // Each scene's bar and buttons are images cut out of the video (public/controls/).
    await page.locator('.progress.skinned .bar .knob').waitFor({ state: 'attached' })
    assert.match(await page.locator('.transport.skinned .play img').getAttribute('src'), /controls\/00-play\.webp(\?|$)/)
    // So are the playlist / like / add icons above the bar.
    assert.match(await page.locator('.tools.skinned .like .icon').getAttribute('style'), /controls\/00-heart\.webp/)
    // A small desktop window (mouse, 720 px) keeps the desktop layout and the lyrics
    // column; the sidebar starts closed and floats over the player when opened.
    await page.setViewportSize({ width: 720, height: 800 })
    await page.locator('main.wide:not(.roomy):not(.side-open)').waitFor()
    await page.locator('aside.lyrics-panel').waitFor({ state: 'attached' })
    await page.getByRole('button', { name: '播放列表', exact: true }).click()
    await page.locator('main.wide.side-open').waitFor()
    assert.equal(await page.locator('main').evaluate(m => getComputedStyle(m).getPropertyValue('--left').trim()), '0px', 'floats, no column')
    await fresh.close()
  }
  for (const mobile of [false, true]) {
    // The routes below mock songs, lyrics and audio; a service worker would answer first.
    const context = await browser.newContext({
      serviceWorkers: 'block',
      viewport: mobile ? { width: 390, height: 844 } : { width: 1360, height: 850 },
      hasTouch: mobile,
    })
    context.setDefaultTimeout(8000)
    // Songs mode must not depend on the personal audio in public/music.
    await context.route(/\/music\/[^/]+\.(mp3|m4a)(\?|$)/, serveStandIn)
    await context.route(/\/u\/catalog\.json/, route => route.fulfill({ json: { songs: [] } }))
    // Fixture: scene 25 has no audio, whatever public/songs.json says, to cover skipping.
    await context.route(/\/songs\.json(\?|$)/, async route => {
      const songs = await (await route.fetch()).json()
      songs[25] = { ...songs[25], file: null, status: 'trial_only' }
      // Scene 24 lyrics are shifted by 1 s, as for audio taken from Bilibili.
      songs[24] = { ...songs[24], lyric_offset: 1 }
      await route.fulfill({ json: songs })
    })
    // Lyrics are git-ignored personal data: serve a fixed fixture.
    await context.route(/\/lyrics\/[^/]+\.json(\?|$)/, route => route.fulfill({ json: { lines: [
      { t: 0, text: 'first line', tr: '第一行' }, { t: 2, text: 'second line', tr: '第二行' }] } }))
    // The rest of the pass starts in MV mode (the mode is still persisted across reloads).
    // The player preloads every control image (~430) when idle; keep all resource entries.
    await context.addInitScript(() => performance.setResourceTimingBufferSize(5000))
    await context.addInitScript(() => { if (localStorage.getItem('miku-mode') === null) localStorage.setItem('miku-mode', 'mv') })
    // Records Media Session handlers and the last position state so the test can inspect and call them.
    await context.addInitScript(() => {
      const session = navigator.mediaSession
      window.mediaActions = {}
      const setActionHandler = session.setActionHandler.bind(session)
      session.setActionHandler = (action, handler) => { window.mediaActions[action] = handler; setActionHandler(action, handler) }
      const setPositionState = session.setPositionState.bind(session)
      session.setPositionState = state => { window.positionState = state; setPositionState(state) }
    })
    // The mobile pass forces the Canvas 2D fallback.
    if (mobile) await context.addInitScript(() => {
      const original = HTMLCanvasElement.prototype.getContext
      HTMLCanvasElement.prototype.getContext = function (type, ...args) {
        return type.startsWith('webgl') ? null : original.call(this, type, ...args)
      }
    })
    const newPage = async () => {
      const opened = await context.newPage()
      opened.on('pageerror', error => errors.push(error.message))
      opened.on('response', r => { if (r.status() >= 400) errors.push(`${r.status()} ${r.url()}`) })
      return opened
    }
    const page = await newPage()
    const button = name => page.getByRole('button', { name, exact: true })
    const slider = name => page.getByRole('slider', { name, exact: true })
    const canvas = page.locator('canvas.visible')
    const audioTime = () => page.locator('audio').evaluate(a => a.currentTime)
    const audioPaused = () => page.locator('audio').evaluate(a => a.paused)
    const sceneIs = id => page.locator(`main[data-scene="${id}"]`).waitFor()
    const sceneId = async () => Number(await page.locator('main').getAttribute('data-scene'))
    // Left playlist sidebar (a drawer on phones, which closes itself after a pick).
    const playlist = page.locator('aside.playlist')
    const items = playlist.locator('.item:not(.liked-entry)')
    const item = text => items.filter({ hasText: text })
    const listToggle = button('播放列表')
    const openList = async () => {
      if (await listToggle.getAttribute('aria-expanded') !== 'true') await listToggle.click()
      await playlist.waitFor({ state: 'visible' })
    }
    const closeDrawer = async () => {
      await page.locator('.scrim').click({ position: { x: 375, y: 420 } })
      await playlist.waitFor({ state: 'hidden' })
    }
    const pickItem = async text => {
      await openList()
      await item(text).click()
    }
    const metadata = () => page.evaluate(() => {
      const m = navigator.mediaSession.metadata
      return m && { title: m.title, artist: m.artist, album: m.album, artwork: m.artwork.map(({ src, sizes, type }) => ({ src: src.replace(/\?v=\w+$/, ''), sizes, type })) }
    })
    const mediaAction = (action, details = {}) => page.evaluate(([action, details]) => window.mediaActions[action]({ action, ...details }), [action, details])

    await page.goto(url)
    await canvas.waitFor()
    await sceneIs(0)
    assert.equal(await canvas.evaluate(c => !!c.getContext('2d')), mobile)
    if (mobile) {
      const painted = await canvas.evaluate(c => c.getContext('2d').getImageData(0, 0, c.width, c.height).data.some((v, i) => i % 4 === 3 && v > 0))
      assert.ok(painted, 'Canvas 2D fallback drew the atlas frame')
    }
    // The sidebar is open on desktop and a closed drawer on phones; MV mode lists the 39 scenes.
    assert.equal(await listToggle.getAttribute('aria-expanded'), String(!mobile))
    assert.equal(await playlist.isVisible(), !mobile)
    assert.equal(await items.count(), 39)
    // Volume, fullscreen and layout editing are gone from the player.
    for (const name of ['调整布局', '音量', '切换全屏']) assert.equal(await button(name).count(), 0, name)
    await button('更多选项').click()
    assert.equal(await page.getByRole('button', { name: /调整布局|音量/ }).count(), 0)
    // MV mode: loop or play once (looping by default).
    assert.deepEqual(await page.getByRole('radio').allInnerTexts(), ['循环播放', '播放一次'])
    assert.equal(await page.getByRole('radio', { name: '循环播放' }).getAttribute('aria-checked'), 'true')
    await button('关闭').click()

    // Media Session: metadata with the scene thumbnail, and every action handler.
    assert.deepEqual(await metadata(), { title: 'Miku Miku Playlist v3.9', artist: 'みくみくにしてあげる♪【してやんよ】（把你MIKUMIKU掉♪）', album: 'Miku Miku Playlist',
      artwork: [{ src: `${url}scenes/00-thumb.webp`, sizes: '192x192', type: 'image/webp' }] })
    const actions = await page.evaluate(() => Object.keys(window.mediaActions).filter(action => window.mediaActions[action]))
    assert.deepEqual(actions.sort(), ['nexttrack', 'pause', 'play', 'previoustrack', 'seekbackward', 'seekforward', 'seekto'])

    // MV must not depend on a separate HTTP round trip per icon. All four
    // transport/slider images and the CSS heart come from the same decoded pack.
    await page.waitForFunction(() => {
      const icons = document.querySelectorAll('.transport img, .progress .knob')
      return icons.length === 4 && [...icons].every(img => img.src.startsWith('blob:') && img.complete && img.naturalWidth)
        && getComputedStyle(document.querySelector('.like .icon')).backgroundImage.includes('blob:')
    })
    // MV mode: the scene follows the audio clock, one scene per second.
    await button('播放').click()
    await page.waitForFunction(() => document.querySelector('audio').currentTime > .35)
    assert.equal(await page.evaluate(() => navigator.mediaSession.playbackState), 'playing')
    await button('暂停').click(); await page.waitForFunction(() => document.querySelector('audio').paused) // the pause fades out first
    await page.waitForFunction(() => navigator.mediaSession.playbackState === 'paused')
    assert.equal(await page.evaluate(() => window.positionState.duration > 38 && window.positionState.position > .35), true)
    await mediaAction('seekto', { seekTime: 3.5 })
    near(await audioTime(), 3.5, 'seekto')
    await sceneIs(3)
    await mediaAction('seekforward')
    near(await audioTime(), 13.5, 'seekforward')
    await mediaAction('seekbackward')
    near(await audioTime(), 3.5, 'seekbackward')
    assert.equal(await page.evaluate(() => window.positionState.position), 3.5)
    assert.equal(await audioPaused(), true)
    await page.locator('audio').evaluate(a => { a.currentTime = 14.5 })
    await sceneIs(14)
    await canvas.waitFor()
    assert.equal(await item('ODDS&ENDS').getAttribute('aria-current'), 'true')
    if (!mobile) await page.waitForFunction(() => {
      // The current scene is scrolled into the sidebar's view.
      const current = document.querySelector('.playlist .item[aria-current=true]').getBoundingClientRect()
      const list = document.querySelector('.playlist-items').getBoundingClientRect()
      return current.top >= list.top - 1 && current.bottom <= list.bottom + 1
    })
    await slider('播放进度').click()
    assert.ok(Math.abs(await audioTime() - 19.5) < .5)
    await sceneIs(19)
    await pickItem('ぽっぴっぽー')
    await sceneIs(5)
    assert.equal(Math.floor(await audioTime()), 5)
    await playlist.waitFor({ state: mobile ? 'hidden' : 'visible' })
    await button('下一场景').click()
    await sceneIs(6)
    await canvas.waitFor()

    assert.equal(await button('锁定场景').count(), 0)
    assert.doesNotMatch(await playlist.textContent(), /场景\s*\d+/)
    await button('播放').click()
    await page.waitForFunction(() => document.querySelector('audio').currentTime > 7.2)
    await button('暂停').click(); await page.waitForFunction(() => document.querySelector('audio').paused) // the pause fades out first
    await sceneIs(Math.floor(await audioTime()))

    // The playlist button collapses the sidebar (persisted on desktop) or opens the phone drawer.
    const playerCenter = async () => { const box = await page.locator('.player').boundingBox(); return box.x + box.width / 2 }
    if (!mobile) {
      assert.ok(await playerCenter() > 1360 / 2 + 50, 'the player makes room for the sidebar')
      await listToggle.click()
      await playlist.waitFor({ state: 'hidden' })
      await page.waitForFunction(() => { const box = document.querySelector('.player').getBoundingClientRect(); return Math.abs(box.left + box.width / 2 - innerWidth / 2) < 1 })
      await page.reload()
      await canvas.waitFor()
      assert.equal(await listToggle.getAttribute('aria-expanded'), 'false')
      assert.equal(await playlist.isVisible(), false)
      await listToggle.click()
      await playlist.waitFor({ state: 'visible' })
      await page.reload()
      await canvas.waitFor()
      assert.equal(await listToggle.getAttribute('aria-expanded'), 'true')
      await playlist.waitFor({ state: 'visible' })
    } else {
      const center = await playerCenter()
      await listToggle.click()
      await playlist.waitFor({ state: 'visible' })
      assert.equal(await page.locator('.scrim').isVisible(), true)
      assert.equal(await playerCenter(), center, 'the drawer covers the player')
      await closeDrawer()
      await page.reload()
      await canvas.waitFor()
      assert.equal(await listToggle.getAttribute('aria-expanded'), 'false')
    }
    await pickItem('砂の惑星')
    await sceneIs(28)
    await canvas.waitFor()

    // Local music locks the scene and the transport switches tracks.
    await page.locator('[type=file]').setInputFiles('public/playlist.m4a')
    await button('暂停').waitFor()
    assert.equal(await button('锁定场景').count(), 0)
    await sceneIs(28)
    await button('下一首').waitFor()
    await openList()
    await playlist.locator('.group').filter({ hasText: '曲目' }).waitFor()
    assert.equal(await item('playlist.m4a').getAttribute('aria-current'), 'true')
    assert.equal(await items.count(), 39 + 2)
    if (mobile) await closeDrawer()

    // Songs mode: one song per scene, picked up from the scene on screen.
    const frameOf = async () => Number(await page.locator('main').getAttribute('data-frame'))
    const audioSrc = () => page.locator('audio').evaluate(a => a.src)
    // Logs every data-frame change from here on.
    const watchFrames = () => page.evaluate(() => {
      const main = document.querySelector('main')
      window.frameLog?.disconnect()
      window.frameChanges = []
      window.frameLog = new MutationObserver(() => window.frameChanges.push([performance.now(), Number(main.dataset.frame), main.dataset.mode]))
      window.frameLog.observe(main, { attributes: true, attributeFilter: ['data-frame', 'data-mode'] })
    })
    const frameChanges = () => page.evaluate(() => window.frameChanges)
    // A switch plays the 30 frames once (about one second) and rests on the hold frame.
    const playsIntro = async (id, action) => {
      await watchFrames()
      await action()
      await sceneIs(id)
      await page.waitForFunction(rest => {
        const changes = window.frameChanges, start = changes.findLastIndex(([, n]) => n === 0)
        return start >= 0 && changes.length > start + 1 && changes.at(-1)[1] === rest
      }, hold(id))
      await page.waitForTimeout(500)
      assert.equal(await frameOf(), hold(id))
      const changes = await frameChanges()
      // Frames after the switch to frame 0 (an earlier intro may still have been running).
      const moving = changes.slice(changes.findLastIndex(([, n]) => n === 0) + 1).filter(([, n, mode]) => mode === 'songs' && n > 0)
      const elapsed = (moving.at(-1)[0] - moving[0][0]) / 1000
      assert.ok(elapsed > .75 && elapsed < 1.6, `intro took ${elapsed}s`)
      assert.ok(new Set(moving.map(([, n]) => n)).size >= 5, 'intro shows intermediate frames')
      assert.ok(moving.every(([, n], i) => i === 0 || n >= moving[i - 1][1] || n === hold(id)), 'frames only advance')
    }
    await playsIntro(28, () => button('歌单模式').click())
    assert.equal(await page.locator('main').getAttribute('data-mode'), 'songs')
    assert.equal(await button('歌单模式').getAttribute('aria-pressed'), 'true')
    assert.equal(await button('锁定场景').count(), 0)
    assert.match(await audioSrc(), /\/music\/28\.(mp3|m4a)(\?|$)/)

    await openList()
    assert.equal(await items.count(), 39 + 1)
    assert.equal(await playlist.locator('.item.missing').count(), 1)
    assert.match(await playlist.locator('.item.missing').innerText(), /帝国少女/)
    // The track imported in MV mode is appended after the 39 songs.
    assert.match(await items.nth(39).innerText(), /^playlist\.m4a/)
    assert.match(await item('エイリアンエイリアン').innerText(), /ナユタン星人[^]*3:02/)
    await playsIntro(24, () => item('エイリアンエイリアン').click())
    assert.match(await audioSrc(), /\/music\/24\.(mp3|m4a)(\?|$)/)
    await page.waitForFunction(() => {
      const a = document.querySelector('audio'), bar = document.querySelector('[aria-label="播放进度"]')
      return a.duration > 0 && Number(bar.max) === a.duration
    })
    assert.equal(await item('エイリアンエイリアン').getAttribute('aria-current'), 'true')
    // No song name under the progress bar (the list, lyrics sheet and Media Session show it).
    assert.match(await page.locator('.progress').innerText(), /^\d+:\d{2}\n\d+:\d{2}$/)
    assert.deepEqual(await metadata(), { title: 'エイリアンエイリアン（外星人外星人）', artist: 'ナユタン星人, 初音ミク', album: 'Miku Miku Playlist',
      artwork: [{ src: `${url}scenes/24-thumb.webp`, sizes: '192x192', type: 'image/webp' }] })

    // Bilingual by default; open players follow the admin storage event.
    const titleEvent = value => page.evaluate(value => window.dispatchEvent(new StorageEvent('storage', { key: 'miku-title-lang', newValue: value })), value)
    await item('エイリアンエイリアン').locator('.zh').filter({ hasText: '外星人外星人' }).waitFor({ state: 'attached' })
    assert.equal((await metadata()).title, 'エイリアンエイリアン（外星人外星人）')
    await titleEvent('ja')
    // Every bilingual title (list, card, sheets) follows, not only the first row.
    await page.waitForFunction(() => document.querySelectorAll('.zh').length === 0)
    assert.equal((await metadata()).title, 'エイリアンエイリアン')

    // Pausing, seeking and a layout change from another document keep the hold frame.
    await watchFrames()
    await button('暂停').click(); await page.waitForFunction(() => document.querySelector('audio').paused) // the pause fades out first
    await slider('播放进度').click()
    const layoutEvent = value => page.evaluate(value => window.dispatchEvent(new StorageEvent('storage', { key: 'miku-layout-v2', newValue: value })), value)
    await layoutEvent('{"character": 90}')
    await page.locator('main[data-character-scale="90"]').waitFor()
    await layoutEvent(null)
    await page.locator('main[data-character-scale="100"]').waitFor()
    await page.waitForTimeout(300)
    assert.equal(await frameOf(), hold(24))
    assert.deepEqual(await frameChanges(), [])

    // Lyrics follow the audio time (scene 24's lyric_offset is 1 s); clicking a line seeks to t + offset.
    const column = page.locator('aside.lyrics-panel')
    const currentLine = column.locator('li button[aria-current=true]')
    if (!mobile) {
      const lines = column.locator('li button')
      assert.equal(await lines.count(), 2)
      await lines.nth(1).click()
      near(await audioTime(), 2 + 1, 'second line')
      assert.equal(await audioPaused(), true)
      assert.equal(await lines.nth(1).getAttribute('aria-current'), 'true')
      assert.equal(await page.locator('.progress .times span').first().innerText(), '0:03')
      await lines.nth(0).click()
      near(await audioTime(), 0 + 1, 'first line')
      assert.equal(await lines.nth(0).getAttribute('aria-current'), 'true')
      assert.equal(await page.locator('.lyric').count(), 0, 'no single line on desktop')
      // Scrolling the lyrics shows a centre guide with the time of the line under it; its button seeks there.
      const list = column.locator('.lyrics-list'), guide = column.locator('.aim-guide')
      const area = await list.boundingBox()
      await page.mouse.move(area.x + area.width / 2, area.y + area.height / 2)
      await page.mouse.wheel(0, 70)
      await guide.waitFor()
      const target = (await column.locator('li button.aim span').innerText() === 'second line' ? 2 : 0) + 1
      assert.equal(await guide.locator('.aim-time').innerText(), `0:0${target}`)
      await button('跳到这句歌词').click()
      near(await audioTime(), target, 'scroll to seek')
      await guide.waitFor({ state: 'detached' })
    } else assert.equal(await column.count(), 0, 'no lyrics column on phones')
    const lyricShows = text => (mobile ? page.locator('.lyric p').first() : currentLine.locator('span')).filter({ hasText: text }).waitFor()
    await page.locator('audio').evaluate(a => { a.currentTime = 2.2 })
    await button('播放').click()
    await lyricShows('first line')
    // With lyric_offset 1, 'second line' (t = 2) shows from about 2.85 s of audio.
    await lyricShows('second line')
    await button('暂停').click(); await page.waitForFunction(() => document.querySelector('audio').paused) // the pause fades out first
    // The single line hides 10 s after the last line starts (t = 2 + offset 1 + 10); the column keeps it.
    await page.locator('audio').evaluate(a => { a.currentTime = 13.5 })
    await button('播放').click()
    if (mobile) await page.locator('.lyric p').first().waitFor({ state: 'detached' })
    else {
      await page.waitForFunction(() => document.querySelector('audio').currentTime > 13.6)
      assert.equal(await currentLine.innerText(), 'second line\n第二行')
    }
    await button('暂停').click(); await page.waitForFunction(() => document.querySelector('audio').paused) // the pause fades out first
    await page.locator('audio').evaluate(a => { a.currentTime = 3.2 })
    await button('播放').click()
    await lyricShows('second line')
    await button('暂停').click(); await page.waitForFunction(() => document.querySelector('audio').paused) // the pause fades out first
    if (mobile) {
      assert.equal(await page.locator('.lyric .tr').textContent(), '第二行')
      // The single line opens the full-screen lyrics; clicking a line seeks and keeps the pause.
      await button('展开歌词').click()
      const sheet = page.getByRole('dialog', { name: '歌词' })
      const lines = sheet.locator('li button')
      await sheet.waitFor()
      assert.equal(await lines.count(), 2)
      assert.equal(await lines.nth(1).getAttribute('aria-current'), 'true')
      await lines.nth(0).click()
      near(await audioTime(), 0 + 1, 'first line')
      assert.equal(await audioPaused(), true)
      assert.equal(await lines.nth(0).getAttribute('aria-current'), 'true')
      await lines.nth(1).click()
      near(await audioTime(), 2 + 1, 'second line')
      assert.equal(await lines.nth(1).getAttribute('aria-current'), 'true')
      // Scrolling works here too.
      const area = await sheet.locator('.lyrics-list').boundingBox()
      await page.mouse.move(area.x + area.width / 2, area.y + area.height / 2)
      await page.mouse.wheel(0, 70)
      await sheet.locator('.aim-guide').waitFor()
      await button('跳到这句歌词').click()
      await sheet.locator('.aim-guide').waitFor({ state: 'detached' })
      await button('关闭歌词').click()
      await sheet.waitFor({ state: 'detached' })
    } else assert.equal(await currentLine.locator('small').textContent(), '第二行')
    // The settings pick 双语 / 仅原文 / 仅翻译 / 关闭.
    const translations = mobile ? page.locator('.lyric .tr') : column.locator('li.line small')
    const lyricOption = name => page.getByRole('radiogroup', { name: '歌词' }).getByRole('radio', { name })
    await button('更多选项').click()
    await lyricOption('仅原文').click()
    await translations.first().waitFor({ state: 'detached' })
    await lyricOption('关闭').click()
    await (mobile ? page.locator('.lyric') : column).waitFor({ state: 'detached' })
    await lyricOption('双语').click()
    await button('关闭').click()
    await translations.first().waitFor()

    // Next / previous / auto-advance skip scene 25, whose song has no audio.
    await playsIntro(26, () => button('下一首').click())
    await button('上一首').click()
    await sceneIs(24)
    await button('更多选项').click()
    await page.getByRole('radio', { name: '单曲循环' }).click()
    assert.equal(await page.locator('audio').evaluate(a => a.loop), true)
    await page.getByRole('radio', { name: '列表循环' }).click()
    assert.equal(await page.locator('audio').evaluate(a => a.loop), false)
    await button('关闭').click()
    await page.locator('audio').evaluate(a => { a.currentTime = a.duration - .4 })
    await sceneIs(26)
    assert.match(await audioSrc(), /\/music\/26\.(mp3|m4a)(\?|$)/)

    // A song without audio only switches the picture.
    await pickItem('帝国少女')
    await sceneIs(25)
    assert.match(await page.getByRole('status').innerText(), /没有音频/)
    assert.match(await audioSrc(), /\/music\/26\.(mp3|m4a)(\?|$)/)
    // The square cover and each control keep advancing together after the intro.
    await canvas.waitFor()
    await page.locator('main[data-loop="true"]').waitFor()
    const playIcon = page.locator('.transport.skinned .play img')
    await button('暂停').click(); await page.waitForFunction(() => document.querySelector('audio').paused) // the pause fades out first
    await page.locator('.play img[src*="25-play-loop.webp"]').waitFor()
    await page.locator('.progress input').fill('10')
    await button('播放').click()
    await page.locator('.play img[src*="25-pause-loop.webp"]').waitFor()
    assert.equal(await playIcon.evaluate(async img => {
      await img.decode()
      return img.naturalHeight
    }), 30 * 60)
    await page.waitForFunction(() => performance.getEntriesByType('resource').some(entry => /\/25-loop\.webp(\?|$)/.test(entry.name)))
    const firstCell = await frameOf()
    await page.waitForFunction(first => {
      const frame = Number(document.querySelector('main').dataset.frame)
      const y = getComputedStyle(document.querySelector('.motion-line')).backgroundPositionY
      const heart = getComputedStyle(document.querySelector('.like .icon')).backgroundPositionY
      const pause = getComputedStyle(document.querySelector('.transport .play img')).objectPosition.split(' ')[1]
      return frame !== first && frame >= 5 && frame <= 27 && y === heart && y === pause && Math.abs(parseFloat(y) - frame * 100 / 29) < .01
    }, firstCell)
    await pickItem('命に嫌われている。')
    await sceneIs(30)
    const ink = page.locator('.like .icon.scribble')
    await ink.waitFor()
    for (const target of [100, 0]) {
      await button('喜欢').click()
      await page.waitForFunction(() => {
        const x = parseFloat(getComputedStyle(document.querySelector('.like .scribble')).backgroundPositionX)
        return x > 0 && x < 100
      })
      await page.waitForFunction(x => parseFloat(getComputedStyle(document.querySelector('.like .scribble')).backgroundPositionX) === x, target)
    }
    // エイリアンエイリアン: the white heart turns into a plain outline when liked.
    await pickItem('エイリアンエイリアン')
    await sceneIs(24)
    const whiteInside = () => page.evaluate(() => getComputedStyle(document.querySelector('.like .reveal'), '::after').opacity)
    assert.equal(await whiteInside(), '1')
    await button('喜欢').click()
    await page.waitForFunction(() => getComputedStyle(document.querySelector('.like .reveal'), '::after').opacity === '0')
    await button('喜欢').click()
    await page.waitForFunction(() => getComputedStyle(document.querySelector('.like .reveal'), '::after').opacity === '1')
    // 気まぐれメルシィ: the liked heart fades away.
    await pickItem('気まぐれメルシィ')
    await sceneIs(26)
    await button('喜欢').click()
    await page.waitForFunction(() => getComputedStyle(document.querySelector('.like .vanish')).opacity === '0')
    await button('喜欢').click()
    await page.waitForFunction(() => getComputedStyle(document.querySelector('.like .vanish')).opacity === '1')
    // ヒバナ: liking it shakes the player and blood spreads inside the heart.
    await pickItem('ヒバナ')
    await sceneIs(29)
    await page.locator('.like .icon.bleed').waitFor()
    await button('喜欢').click()
    await page.locator('.player.hit').waitFor()
    await page.waitForFunction(() => +document.querySelector('main').dataset.frame >= 14 && +document.querySelector('main').dataset.frame < 29)
    await page.waitForFunction(() => document.querySelector('main').dataset.frame === '29')
    await page.waitForFunction(() => parseFloat(getComputedStyle(document.querySelector('.like .bleed'), '::after').getPropertyValue('--bleed')) > 0)
    await page.locator('.player.hit').waitFor({ state: 'detached' })
    await button('喜欢').click()
    assert.equal(await button('喜欢').getAttribute('aria-pressed'), 'false')
    // ホワイトハッピー: 愛 splits vertically while 心 expands on both axes.
    await pickItem('ホワイトハッピー')
    await sceneIs(27)
    const kanji = page.locator('.like .kanji')
    await kanji.waitFor()
    await kanji.evaluate(el => Promise.all([...el.children].map(img => img.decode())))
    await button('喜欢').click()
    await page.waitForFunction(() => {
      const layer = part => getComputedStyle(document.querySelector('.kanji .' + part))
      const core = new DOMMatrix(layer('core').transform)
      return layer('kokoro').opacity === '1' && layer('core').opacity === '0' && core.a > 1.45 && core.d > 3 && ['top', 'bottom'].every((part, i) =>
        layer(part).opacity === '0' && new DOMMatrix(layer(part).transform).f * (i ? 1 : -1) > 0)
    })
    await button('喜欢').click()
    await page.waitForFunction(() => [...document.querySelectorAll('.kanji img:not(.kokoro)')].every(img =>
      getComputedStyle(img).opacity === '1' && getComputedStyle(img).transform === 'none'))
    await pickItem('ぽっぴっぽー')
    await sceneIs(5)
    assert.equal(await page.locator('.motion-line').count(), 0)
    assert.match(await audioSrc(), /\/music\/05\.(mp3|m4a)(\?|$)/)

    // Local music in songs mode goes to the end of the list, bound to the current scene.
    await page.locator('[type=file]').setInputFiles('public/playlist.m4a')
    await sceneIs(5)
    assert.match(await audioSrc(), /^blob:/)
    await openList()
    assert.equal(await items.count(), 39 + 2)
    assert.equal(await items.nth(40).getAttribute('aria-current'), 'true')
    if (mobile) await closeDrawer()

    // Likes persist by scene; 已点赞的歌曲 plays only the liked songs, in list order, wrapping around.
    const liked = () => page.evaluate(() => JSON.parse(localStorage.getItem('miku-liked')))
    const likedEntry = playlist.locator('.liked-entry')
    await pickItem('メルト')
    await sceneIs(1)
    await button('喜欢').click()
    assert.equal(await button('喜欢').getAttribute('aria-pressed'), 'true')
    await pickItem('1925')
    await sceneIs(7)
    await button('喜欢').click()
    assert.deepEqual(await liked(), [1, 7])
    await openList()
    assert.match(await likedEntry.innerText(), /已点赞的歌曲[^]*2 首/)
    await likedEntry.click()
    await sceneIs(1)
    assert.equal(await likedEntry.getAttribute('aria-pressed'), 'true')
    await button('下一首').click()
    await sceneIs(7)
    await button('下一首').click()
    await sceneIs(1)
    await button('上一首').click()
    await sceneIs(7)
    // Picking a song from the list returns to the whole list.
    await pickItem('メルト')
    await sceneIs(1)
    assert.equal(await likedEntry.getAttribute('aria-pressed'), 'false')
    await button('下一首').click()
    await sceneIs(2)

    // The mode and the current song are restored after a reload (paused); the first
    // play of a loaded song runs the intro.
    await page.reload()
    // Likes come back once songs.json has loaded.
    await likedEntry.filter({ hasText: '2 首' }).waitFor({ state: 'attached' })
    await sceneIs(2)
    assert.equal(await button('歌单模式').getAttribute('aria-pressed'), 'true')
    assert.equal(await audioPaused(), true)
    await canvas.waitFor()
    await playsIntro(2, () => button('播放').click())
    await button('MV 模式').click()
    assert.equal(await page.locator('main').getAttribute('data-mode'), 'mv')
    assert.match(await audioSrc(), /\/playlist\.m4a(\?|$)/)
    await button('暂停').click(); await page.waitForFunction(() => document.querySelector('audio').paused) // the pause fades out first
    // In MV mode the heart likes the song of the scene on screen.
    const mvScene = await sceneId()
    await button('喜欢').click()
    assert.ok((await liked()).includes(mvScene))
    await button('喜欢').click()
    assert.ok(!(await liked()).includes(mvScene))

    // admin.html edits the global layout; the open player applies it without reloading.
    if (!mobile) {
      const admin = await newPage()
      const control = name => admin.getByRole('slider', { name, exact: true })
      const adminButton = name => admin.getByRole('button', { name, exact: true })
      const stored = () => admin.evaluate(() => JSON.parse(localStorage.getItem('miku-layout-v2')))
      const status = admin.locator('p.status')
      await admin.goto(`${url}admin.html`)
      await admin.getByRole('heading', { name: '布局管理' }).waitFor()
      const embedded = admin.frameLocator('iframe')
      await embedded.locator('main[data-scene]').waitFor()
      assert.equal(await embedded.locator('aside.playlist').count(), 0, 'the preview hides the sidebar')
      assert.equal(await embedded.locator('audio').evaluate(a => a.paused), true, 'the preview does not autoplay')
      await admin.getByRole('combobox', { name: '预览场景' }).selectOption('28')
      await embedded.locator('main[data-scene="28"]').waitFor()
      assert.equal(await control('人物大小').inputValue(), '100')
      await control('人物大小').fill('80')
      assert.equal((await stored()).character, 80)
      // Switch away from the bilingual default before testing synchronization.
      await admin.locator('.segmented label').filter({ hasText: /^日文$/ }).click()
      await page.locator('.zh').first().waitFor({ state: 'detached' })
      await admin.locator('.segmented label').filter({ hasText: /^日文 \+ 中文$/ }).click()
      assert.equal(await admin.getByRole('radio', { name: '日文 + 中文' }).isChecked(), true)
      assert.equal(await admin.evaluate(() => localStorage.getItem('miku-title-lang')), 'ja-zh')
      await page.locator('.zh').first().waitFor({ state: 'attached' })
      await admin.locator('.segmented label').filter({ hasText: /^日文$/ }).click()
      await page.locator('.zh').first().waitFor({ state: 'detached' })
      await page.locator('main[data-character-scale="80"]').waitFor()
      await embedded.locator('main[data-character-scale="80"]').waitFor()
      // Import validates the JSON and clamps every field to its range.
      const pasted = admin.getByRole('textbox', { name: '布局 JSON' })
      await pasted.fill('not json')
      await adminButton('导入粘贴的 JSON').click()
      assert.match(await status.innerText(), /不是有效的 JSON/)
      await pasted.fill('{"character": 999, "x": -1000, "controls": "big"}')
      await adminButton('导入粘贴的 JSON').click()
      assert.match(await status.innerText(), /已修正/)
      assert.deepEqual(await stored(), { character: 140, controls: 100, progress: 100, x: -240, y: 0, cardSize: 44 })
      assert.equal(await control('水平位置').inputValue(), '-240')
      await page.locator('main[data-character-scale="140"]').waitFor()
      const [download] = await Promise.all([admin.waitForEvent('download'), adminButton('下载 JSON').click()])
      assert.deepEqual(JSON.parse(readFileSync(await download.path(), 'utf8')), await stored())
      await admin.locator('input[type=file]').setInputFiles({ name: 'layout.json', mimeType: 'application/json', buffer: Buffer.from('{"character": 90, "y": 12}') })
      await page.locator('main[data-character-scale="90"]').waitFor()
      assert.equal(await control('人物大小').inputValue(), '90')
      assert.equal(await control('垂直位置').inputValue(), '12')
      // 卡片大小 sets the player card relative to the window height (850 px here: 30% = 255 px).
      await control('卡片大小').fill('30')
      await page.waitForFunction(() => Math.round(document.querySelector('.player').getBoundingClientRect().width) === 255)
      await adminButton('恢复默认').click()
      assert.equal(await control('人物大小').inputValue(), '100')
      assert.equal(await control('卡片大小').inputValue(), '44')
      await page.locator('main[data-character-scale="100"]').waitFor()
      await admin.close()
    }
    await context.close()
    console.log(mobile ? 'Mobile viewport / Canvas OK' : 'Desktop viewport / PixiJS OK')
  }
  assert.deepEqual(errors, [])
} finally {
  await browser?.close()
  server.httpServer.close()
}
