import { asset } from './assets'
import type { Layout } from './layout'

// One entry of public/scenes/manifest.json, written by scripts/build_atlases.py.
// `box` is the atlas cell's [x, y, w, h] in the 1080×1920 design space.
// `hold` is the frame songs mode rests on after playing the 30 frames once.
export interface Scene {
  id: number
  title: string
  bg: string
  ink: string
  still: number
  hold?: number
  loop?: { first: number, last: number, box: Scene['box'], cols: number, rows: number }
  likedAtlas?: boolean
  /** Normalized centre of the sleeve blossom in each cell of 千本桜. */
  sleeve?: [number, number][]
  atlasSuffix?: string
  box: [number, number, number, number]
  cols: number
  rows: number
  /** Submitted songs (src/usersongs.ts): their own image URLs instead of scenes/NN*.webp. */
  urls?: { card: string, thumb: string, loop?: string }
}
export const holdFrame = (scene: Scene) => scene.hold ?? 29
export const sceneFile = (scene: Scene, suffix = scene.atlasSuffix ?? '') => scene.urls
  ? (suffix.endsWith('thumb') ? scene.urls.thumb : suffix === '-loop' ? scene.urls.loop ?? scene.urls.card : scene.urls.card)
  : asset(`scenes/${String(scene.id).padStart(2, '0')}${suffix}.webp`)
export async function loadScenes(): Promise<Scene[]> {
  const response = await fetch(asset('scenes/manifest.json'))
  if (!response.ok) throw new Error(`manifest ${response.status}`)
  return response.json()
}


// The overlay is registered to the same 1080×1920 design space as the HTML
// controls (the visible cover square is [176,466] to [904,1194]). Canvas
// coordinates are design coordinates shifted right by stageOffset; the margin
// leaves room for translated and enlarged characters.
export const stageWidth = 2020
const stageHeight = 2240
const stageOffset = (stageWidth - 1080) / 2
// Characters scale around this design point.
const pivotX = 540, pivotY = 830
// Atlases kept in memory: the current scene, up to four upcoming (MV mode), and spares.
// Each is ~40 MB on the GPU; phones keep fewer (the current scene, its neighbours
// and one spare) so iOS does not reclaim the page or the WebGL context.
const cacheLimit = matchMedia('(pointer: coarse)').matches ? 4 : 7
// While a song's intro plays, idle uploads only serve the scene on screen.
let introRunning = false
export function setIntroRunning(on: boolean) { introRunning = on }

export function geometry(scene: Scene, layout: Layout) {
  const scale = layout.character / 100
  const [bx, by, bw, bh] = scene.box
  const w = bw * scale, h = bh * scale
  const x = stageOffset + pivotX + (bx - pivotX) * scale + layout.x
  const y = pivotY + (by - pivotY) * scale + layout.y
  // Keep the whole cell on the canvas so extreme layouts are shifted, not cropped.
  const clamp = (v: number, size: number, limit: number) => size >= limit ? (limit - size) / 2 : Math.min(limit - size, Math.max(0, v))
  return { x: clamp(x, w, stageWidth), y: clamp(y, h, stageHeight), w, h }
}

type AtlasImage = HTMLImageElement | HTMLCanvasElement | ImageBitmap

// One download per atlas: the first one starts before the renderer exists
// (App.vue prefetch) and the renderer picks the same response up.
const atlasDownloads = new Map<string, Promise<Blob>>()
const speculative = new Map<string, AbortController>()
// Atlases downloaded in full (in the HTTP cache from then on): they can be decoded
// without taking bandwidth from the sound.
const downloaded = new Set<string>()
export const atlasPending = (url: string) => atlasDownloads.has(url)
// Downloaded or on its way: picking it up adds no download.
export const atlasRequested = (url: string) => downloaded.has(url) || atlasDownloads.has(url)
export function fetchAtlas(url: string, purpose: 'play' | 'next' | 'ahead' | 'disk' = 'play') {
  let download = atlasDownloads.get(url)
  if (!download) {
    const controller = purpose === 'play' ? undefined : new AbortController()
    if (controller) speculative.set(url, controller)
    download = fetch(url, { signal: controller?.signal, priority: purpose === 'next' || purpose === 'play' ? 'auto' : 'low' }).then(response => {
      if (!response.ok) throw new Error(`atlas ${response.status}`)
      return response.blob()
    }).then(blob => { downloaded.add(url); return blob })
    atlasDownloads.set(url, download)
    // Not picked up (e.g. the song changed): let it go after a while.
    const forget = () => {
      const release = () => { if (atlasDownloads.get(url) === download) atlasDownloads.delete(url) }
      if (purpose === 'disk') release()
      else setTimeout(release, 30000)
    }
    const finish = () => { if (speculative.get(url) === controller) speculative.delete(url) }
    download.then(() => { finish(); forget() }, () => {
      finish()
      if (atlasDownloads.get(url) === download) atlasDownloads.delete(url)
    })
  }
  return download
}

// One shared decoding worker (src/decodeWorker.ts); null where workers or their
// createImageBitmap are missing, then decoding falls back to the main thread.
let decoder: Worker | null | undefined
let decodeId = 0
const decoding = new Map<number, (bitmap?: ImageBitmap) => void>()
function startDecoder() {
  if (decoder === undefined) {
    try {
      decoder = new Worker(new URL('./decodeWorker.ts', import.meta.url), { type: 'module' })
      decoder.onmessage = (event: MessageEvent<{ id: number, bitmap?: ImageBitmap }>) => {
        decoding.get(event.data.id)?.(event.data.bitmap)
        decoding.delete(event.data.id)
      }
      decoder.onerror = () => {
        decoder = null
        for (const done of decoding.values()) done()
        decoding.clear()
      }
    } catch { decoder = null }
  }
}
function decodeInWorker(blob: Blob): Promise<ImageBitmap | undefined> {
  startDecoder()
  if (!decoder) return Promise.resolve(undefined)
  const id = ++decodeId
  return new Promise(resolve => {
    decoding.set(id, resolve)
    decoder!.postMessage({ id, blob })
  })
}

async function loadAtlas(scene: Scene, next: boolean): Promise<AtlasImage> {
  // Decoded off the main thread into a bitmap that stays decoded: an <img>
  // after decode() may still be decoded again (synchronously, ~40 MB of lossless
  // WebP) the first time its pixels are read. Same pixels either way.
  async function decode(url: string): Promise<HTMLImageElement | ImageBitmap> {
    if (typeof createImageBitmap === 'function') {
      try {
        const blob = await fetchAtlas(url, next ? 'next' : 'play')
        atlasDownloads.delete(url)
        return await decodeInWorker(blob) ?? await createImageBitmap(blob)
      } catch (error) {
        // A cancelled speculative request must not restart as an image load.
        if (error instanceof DOMException && error.name === 'AbortError') throw error
      }
    }
    const image = new Image()
    image.src = url
    await image.decode()
    return image
  }
  if (scene.atlasSuffix !== '-sleeve') return decode(sceneFile(scene))
  // Composite once, before either renderer displays the first frame.
  const [base, patch] = await Promise.all([decode(sceneFile(scene, '')), decode(sceneFile(scene))])
  const sheet = document.createElement('canvas')
  sheet.width = base.width
  sheet.height = base.height
  // CPU-backed, so cutting cells from it needs no GPU read-back.
  const ctx = sheet.getContext('2d', { willReadFrequently: true })!
  ctx.drawImage(base, 0, 0)
  ctx.drawImage(patch, 0, 0)
  free(base)
  free(patch)
  return sheet
}

function free(image: AtlasImage) {
  if (image instanceof HTMLImageElement) image.src = ''
  else if (image instanceof HTMLCanvasElement) image.width = 0
  else image.close()
}

interface Backend<R> {
  prepare(image: AtlasImage, scene: Scene): R
  release(resource: R): void
  paint(resource: R, scene: Scene, frame: number, rect: ReturnType<typeof geometry>): void
}

interface Entry<R> { scene: Scene, resource?: R, pending: Promise<void>, dropped: boolean }

// Shared atlas cache for both renderers. `want` loads the current scene first
// and then prefetches the upcoming ones; least recently wanted atlases beyond
// cacheLimit are released. `draw` returns false (leaving the previous frame on
// the canvas) until the requested scene is ready, and `onReady` fires when it is.
function cachedStage<R>(backend: Backend<R>, onReady: (scene: Scene) => void, teardown = () => {}) {
  const cache = new Map<string, Entry<R>>()
  let shown: { id: string, frame: number } | undefined
  let disposed = false, revision = 0

  function ensure(scene: Scene, next = false) {
    const key = sceneFile(scene)
    const cached = cache.get(key)
    if (cached) {
      cache.delete(key)
      cache.set(key, cached)
      return cached.pending
    }
    const entry: Entry<R> = { scene, dropped: false, pending: Promise.resolve() }
    entry.pending = loadAtlas(scene, next).then(image => {
      if (entry.dropped || disposed) { free(image); return }
      entry.resource = backend.prepare(image, scene)
      onReady(scene)
    }, () => { if (cache.get(key) === entry) cache.delete(key) })
    cache.set(key, entry)
    return entry.pending
  }

  function evict(keep: Set<string>) {
    for (const [id, entry] of cache) {
      if (cache.size <= cacheLimit) break
      if (keep.has(id) || id === shown?.id) continue
      cache.delete(id)
      entry.dropped = true
      if (entry.resource) backend.release(entry.resource)
    }
  }

  return {
    // A direct selection can skip past a large pending next-song sheet. Keep
    // any requests needed by the selection, including both sleeve layers.
    prioritize(scene: Scene, next?: Scene) {
      const keep = new Set([sceneFile(scene), sceneFile(scene, '')])
      if (next) {
        keep.add(sceneFile(next))
        keep.add(sceneFile(next, ''))
      }
      for (const [url, controller] of speculative) {
        if (keep.has(url)) continue
        controller.abort()
        speculative.delete(url)
        atlasDownloads.delete(url)
        for (const [key, entry] of cache) {
          if (entry.resource || (key !== url && sceneFile(entry.scene, '') !== url)) continue
          entry.dropped = true
          cache.delete(key)
        }
      }
    },
    want(current: Scene, upcoming: Scene[], next?: Scene) {
      const keep = new Set([current, ...upcoming].map(scene => sceneFile(scene)))
      if (next) keep.add(sceneFile(next))
      const token = ++revision
      const pending = ensure(current)
      evict(keep)
      return pending.then(async () => {
        if (disposed || token !== revision) return false
        // The current song's alternate heart/loop can still be loading
        // when the next intro is already decoded. Don't gate on those.
        const ready = next && ensure(next, true)
        upcoming.forEach(scene => ensure(scene))
        evict(keep)
        await ready
        return !disposed && token === revision && !!cache.get(sceneFile(next ?? current))?.resource
      })
    },
    draw(scene: Scene, frame: number, layout: Layout, force = false) {
      const key = sceneFile(scene)
      const resource = cache.get(key)?.resource
      if (!resource) return false
      frame = Math.max(0, Math.min(frame, scene.cols * scene.rows - 1))
      if (force || shown?.id !== key || shown.frame !== frame) {
        backend.paint(resource, scene, frame, geometry(scene, layout))
        shown = { id: key, frame }
      }
      return true
    },
    destroy() {
      disposed = true
      for (const entry of cache.values()) {
        entry.dropped = true
        if (entry.resource) backend.release(entry.resource)
      }
      cache.clear()
      teardown()
    },
  }
}

export type Stage = ReturnType<typeof cachedStage>

function canvasStage(canvas: HTMLCanvasElement, onReady: (scene: Scene) => void) {
  canvas.width = stageWidth
  canvas.height = stageHeight
  const ctx = canvas.getContext('2d')!
  return cachedStage<AtlasImage>({
    prepare: image => image,
    release: image => free(image),
    paint(image, scene, frame, { x, y, w, h }) {
      const sw = image.width / scene.cols, sh = image.height / scene.rows
      ctx.clearRect(0, 0, stageWidth, stageHeight)
      ctx.drawImage(image, frame % scene.cols * sw, Math.floor(frame / scene.cols) * sh, sw, sh, x, y, w, h)
    },
  }, onReady)
}

// WebGL (PixiJS) when the GPU holds 4096 px textures, else Canvas 2D. Decided once, and
// PixiJS (the largest download) is fetched at startup by warmStage(), in parallel with the
// manifests and the first atlas instead of after them.
let pixi: Promise<typeof import('pixi.js')> | null | undefined
function webglPixi() {
  if (pixi !== undefined) return pixi
  const probe = document.createElement('canvas').getContext('webgl2')
  const ok = !!probe && probe.getParameter(probe.MAX_TEXTURE_SIZE) >= 4096
  probe?.getExtension('WEBGL_lose_context')?.loseContext()
  return pixi = ok ? import('pixi.js') : null
}
// The decoding worker starts at the same time, so the first atlas does not wait for it.
export function warmStage() {
  webglPixi()?.catch(() => {})
  if (typeof createImageBitmap === 'function') startDecoder()
}

export async function createStage(canvas: HTMLCanvasElement, onReady: (scene: Scene) => void): Promise<Stage> {
  const loading = webglPixi()
  if (!loading) return canvasStage(canvas, onReady)
  const { Application, Sprite, Texture } = await loading
  const app = new Application()
  await app.init({ canvas, width: stageWidth, height: stageHeight, backgroundAlpha: 0,
    autoStart: false, preference: 'webgl', eventMode: 'none', resolution: .8 })
  const sprite = new Sprite()
  app.stage.addChild(sprite)
  // One small texture per cell instead of the whole atlas: a whole-atlas upload
  // (about 3600×2900, 40 MB) blocked the main thread for tens of milliseconds on
  // phones, at every switch and whenever a prefetched atlas arrived. A cell is
  // cut and uploaded when first painted, the rest a few at a time when idle;
  // once all are on the GPU the decoded atlas is let go.
  type Atlas = { image: AtlasImage | null, scene: Scene, frames: (InstanceType<typeof Texture> | undefined)[], left: number, released: boolean }
  function cell(atlas: Atlas, i: number) {
    const ready = atlas.frames[i]
    if (ready || !atlas.image) return ready
    const { cols, rows } = atlas.scene
    const w = Math.round(atlas.image.width / cols), h = Math.round(atlas.image.height / rows)
    const piece = document.createElement('canvas')
    piece.width = w
    piece.height = h
    // CPU-backed: uploading a GPU canvas to WebGL first reads it back (≈200 ms on phones).
    piece.getContext('2d', { willReadFrequently: true })!.drawImage(atlas.image, i % cols * w, Math.floor(i / cols) * h, w, h, 0, 0, w, h)
    const texture = Texture.from(piece, true)
    app.renderer.texture.initSource(texture.source)
    atlas.frames[i] = texture
    if (--atlas.left === 0) dropImage(atlas)
    return texture
  }
  function dropImage(atlas: Atlas) {
    const image = atlas.image
    atlas.image = null
    if (image) free(image)
  }
  // Idle warm-up: the resting frame first, then the intro in order.
  const warmQueue: [Atlas, number][] = []
  let warming = false
  const idle = (window as Window & { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number }).requestIdleCallback
  let onScreen: Atlas | undefined
  function warmNext() {
    warming = false
    while (warmQueue.length) {
      const at = introRunning ? warmQueue.findIndex(([atlas]) => atlas === onScreen) : 0
      if (at < 0) { setTimeout(scheduleWarm, 200); return }
      const [atlas, i] = warmQueue.splice(at, 1)[0]
      if (atlas.released || atlas.frames[i]) continue
      cell(atlas, i)
      break
    }
    if (warmQueue.length) scheduleWarm()
  }
  function scheduleWarm() {
    if (warming) return
    warming = true
    // Nothing to show while the page is hidden (a song may change in the
    // background): uploads wait until it is visible again.
    if (document.hidden) {
      document.addEventListener('visibilitychange', function resume() {
        if (document.hidden) return
        document.removeEventListener('visibilitychange', resume)
        warming = false
        scheduleWarm()
      })
      return
    }
    // One cell per task: an idle callback can run several queued ones back to back.
    setTimeout(() => idle ? idle(warmNext, { timeout: 200 }) : warmNext(), 20)
  }
  return cachedStage<Atlas>({
    prepare(image, scene) {
      const count = scene.cols * scene.rows
      const atlas: Atlas = { image, scene, frames: new Array(count), left: count, released: false }
      const rest = Math.min(holdFrame(scene), count - 1)
      warmQueue.push([atlas, rest], ...Array.from({ length: count }, (_, i) => [atlas, i] as [Atlas, number]))
      scheduleWarm()
      return atlas
    },
    release(atlas) {
      atlas.released = true
      if (atlas.frames.includes(sprite.texture)) sprite.texture = Texture.EMPTY
      for (const texture of atlas.frames) texture?.destroy(true)
      atlas.frames = []
      dropImage(atlas)
    },
    paint(atlas, _scene, frame, { x, y, w, h }) {
      const texture = cell(atlas, frame)
      if (!texture) return
      onScreen = atlas
      sprite.texture = texture
      sprite.position.set(x, y)
      sprite.width = w
      sprite.height = h
      app.render()
    },
  }, onReady, () => app.destroy(false, { children: true }))
}
