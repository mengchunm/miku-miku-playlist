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
const cacheLimit = 7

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

type AtlasImage = HTMLImageElement | HTMLCanvasElement

async function loadAtlas(scene: Scene): Promise<AtlasImage> {
  async function decode(url: string) {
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
  const ctx = sheet.getContext('2d')!
  ctx.drawImage(base, 0, 0)
  ctx.drawImage(patch, 0, 0)
  return sheet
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
  let disposed = false

  function ensure(scene: Scene) {
    const key = sceneFile(scene)
    const cached = cache.get(key)
    if (cached) {
      cache.delete(key)
      cache.set(key, cached)
      return cached.pending
    }
    const entry: Entry<R> = { scene, dropped: false, pending: Promise.resolve() }
    entry.pending = loadAtlas(scene).then(image => {
      if (entry.dropped || disposed) return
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
    want(current: Scene, upcoming: Scene[]) {
      const keep = new Set([current, ...upcoming].map(scene => sceneFile(scene)))
      ensure(current).finally(() => {
        if (disposed) return
        upcoming.forEach(ensure)
        evict(keep)
      })
      evict(keep)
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
    release: image => { if (image instanceof HTMLImageElement) image.src = ''; else image.width = 0 },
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
export function warmStage() { webglPixi()?.catch(() => {}) }

export async function createStage(canvas: HTMLCanvasElement, onReady: (scene: Scene) => void): Promise<Stage> {
  const loading = webglPixi()
  if (!loading) return canvasStage(canvas, onReady)
  const { Application, Rectangle, Sprite, Texture } = await loading
  const app = new Application()
  await app.init({ canvas, width: stageWidth, height: stageHeight, backgroundAlpha: 0,
    autoStart: false, preference: 'webgl', eventMode: 'none', resolution: .8 })
  const sprite = new Sprite()
  app.stage.addChild(sprite)
  type Atlas = { atlas: InstanceType<typeof Texture>, frames: InstanceType<typeof Texture>[] }
  return cachedStage<Atlas>({
    prepare(image, scene) {
      const atlas = Texture.from(image, true)
      const { source, width, height } = atlas
      // Upload now so the first frame of a prefetched scene does not stall.
      app.renderer.texture.initSource(source)
      const w = width / scene.cols, h = height / scene.rows
      const frames = Array.from({ length: scene.cols * scene.rows }, (_, i) => new Texture({
        source, frame: new Rectangle(i % scene.cols * w, Math.floor(i / scene.cols) * h, w, h),
      }))
      return { atlas, frames }
    },
    release({ atlas, frames }) {
      if (frames.includes(sprite.texture)) sprite.texture = Texture.EMPTY
      frames.forEach(frame => frame.destroy(false))
      atlas.destroy(true)
    },
    paint({ frames }, _scene, frame, { x, y, w, h }) {
      sprite.texture = frames[frame]
      sprite.position.set(x, y)
      sprite.width = w
      sprite.height = h
      app.render()
    },
  }, onReady, () => app.destroy(false, { children: true }))
}
