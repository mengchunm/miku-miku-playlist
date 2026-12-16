<script setup lang="ts">
// Songs mode, after the 30-frame intro of 初音ミクの消失 (3) and ウミユリ海底譚 (17): the
// figure rests on a still cut from the video (scripts/background_effects.py) while only
// the effects move. The intro and the MV keep the original atlas.
// The still is PAD design px wider on the left than the cover: both cards stick out
// of the cover square there in the video.
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { asset } from './assets'
import { cq } from './controls'
import { geometry, stageWidth, type Scene } from './stage'
import type { Layout } from './layout'

const props = defineProps<{ scene: Scene, layout: Layout, settled: boolean, playing: boolean }>()
const PAD = 32, W = 728 + PAD, H = 728
const prefix = `scenes/${String(props.scene.id).padStart(2, '0')}-`
const sea = props.scene.id === 17
const still = asset(prefix + 'still.webp')
const extra = asset(prefix + (sea ? 'water' : 'glitch') + '.webp')
const ready = ref(false)
let effectImage: HTMLImageElement | undefined
onMounted(async () => {
  try {
    const images = [still, extra].map(src => Object.assign(new Image(), { src }))
    await Promise.all(images.map(image => image.decode()))
    effectImage = images[1]
    ready.value = true
  } catch { /* Keep the original hold frame if a layer is unavailable. */ }
})
const position = computed(() => {
  const { x, y, w } = geometry(props.scene, props.layout)
  const [bx, by, bw] = props.scene.box
  const scale = w / bw
  return { left: cq(x + (728 - stageWidth) / 2 + (176 - PAD - bx) * scale),
    top: `calc(-34.52% + ${cq(y + (466 - by) * scale)})`, width: cq(W * scale),
    backgroundImage: `url(${still})` }
})
const pct = (v: number, of = W) => `${(v / of * 100).toFixed(3)}%`

// ---------- 初音ミクの消失 ----------
// One fixed-resolution drawing surface prevents fractional CSS sprite offsets
// from shifting the sides of the strips as the player is scaled.
const GLITCH = { x: 30, w: 730, h: 300, cols: 5 }
let previousCell = -1
const glitchSurface = ref<HTMLCanvasElement>()

// ---------- ウミユリ海底譚 ----------
// Measured on the video (30 fps): white bubbles of 20–100 px inner radius, mostly 20–65
// rise 30–41 px a frame with little sideways drift, about 18 enter a second; the pale
// distant ones are 10–55 px and lie behind the figure. They enter apart; a faster bubble
// that catches up with a slower one overlaps it, and as every outline is drawn before
// every white inside, the two then read as one merged shape, as in the video.
// A burst of SPAWN s every PERIOD s.
const surface = ref<HTMLCanvasElement>()
const PERIOD = 7.5, SPAWN = 2, FIRST = .4, RIM = 4.5
const NAVY = 'rgb(31,73,132)', WHITE = 'rgb(251,253,253)', PALE_RIM = 'rgb(95,171,210)', PALE = 'rgb(230,246,254)'
interface Bubble { x: number, r: number, born: number, vy: number, vx: number }
function random(seed: number) {
  return () => {
    seed = seed + 0x6d2b79f5 | 0
    let t = Math.imul(seed ^ seed >>> 15, 1 | seed)
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t
    return ((t ^ t >>> 14) >>> 0) / 4294967296
  }
}
const at = (b: Bubble, age: number): [number, number] => [b.x + b.vx * age, H + b.r + RIM - b.vy * age]
const bursts = new Map<string, Bubble[]>()
function burst(n: number, pale: boolean) {
  const key = `${n}-${pale}`
  let list = bursts.get(key)
  if (list) return list
  const rnd = random(n * 7919 + (pale ? 31 : 17))
  list = []
  const count = pale ? 26 : 40
  for (let i = 0, tries = 0; i < count && tries < 1500; tries++) {
    const roll = rnd()
    const r = pale ? 25 + rnd() ** 1.2 * 60 : roll < .45 ? 20 + rnd() * 20 : roll < .85 ? 40 + rnd() * 25 : 65 + rnd() * 35
    const b: Bubble = { x: rnd() * W, r, born: i / count * SPAWN + rnd() * .05,
      vy: 30 * (30 + rnd() * 11), vx: (rnd() - .5) * 90 }
    // Enter apart: no overlap with any bubble already on its way at this moment.
    const [x, y] = at(b, 0)
    if (list.some(o => { const [ox, oy] = at(o, b.born - o.born); return Math.hypot(ox - x, oy - y) < o.r + r + RIM * 2 + 3 })) continue
    list.push(b)
    i++
  }
  bursts.set(key, list)
  if (bursts.size > 8) bursts.delete(bursts.keys().next().value!)
  return list
}
// Circles [x, y, r] on screen at time t.
function circles(t: number, pale: boolean) {
  const out: [number, number, number][] = []
  const now = t - FIRST
  if (now < 0) return out
  const current = Math.floor(now / PERIOD)
  for (const n of [current - 1, current]) {
    if (n < 0) continue
    for (const b of burst(n, pale)) {
      const age = now - n * PERIOD - b.born
      if (age < 0) continue
      const [x, y] = at(b, age)
      if (y > -b.r - RIM) out.push([x, y, b.r])
    }
  }
  return out
}
let back: HTMLCanvasElement | undefined
function draw(t: number) {
  if (!sea) {
    const cell = Math.floor(t * 30) % 30
    const ctx = glitchSurface.value?.getContext('2d')
    if (!ctx || !effectImage || cell === previousCell) return
    const { w, h, cols } = GLITCH
    ctx.clearRect(0, 0, w, h)
    ctx.drawImage(effectImage, cell % cols * w, Math.floor(cell / cols) * h, w, h, 0, 0, w, h)
    previousCell = cell
    return
  }
  const canvas = surface.value
  if (!canvas || !effectImage) return
  const ctx = canvas.getContext('2d')!
  const k = canvas.width / W
  ctx.setTransform(1, 0, 0, 1, 0, 0)
  ctx.clearRect(0, 0, canvas.width, canvas.height)
  const fill = (c: CanvasRenderingContext2D, list: [number, number, number][], grow: number, color: string) => {
    c.fillStyle = color
    c.beginPath()
    for (const [x, y, r] of list) { c.moveTo(x + r + grow, y); c.arc(x, y, r + grow, 0, Math.PI * 2) }
    c.fill()
  }
  // Distant bubbles: drawn apart, kept only over open water, then laid on the canvas.
  const pale = circles(t, true)
  if (pale.length) {
    back ??= document.createElement('canvas')
    back.width = canvas.width; back.height = canvas.height
    const b = back.getContext('2d')!
    b.setTransform(k, 0, 0, k, 0, 0)
    fill(b, pale, 3, PALE_RIM)
    fill(b, pale, 0, PALE)
    b.setTransform(1, 0, 0, 1, 0, 0)
    b.globalCompositeOperation = 'destination-in'
    b.drawImage(effectImage, 0, 0, canvas.width, canvas.height)
    b.globalCompositeOperation = 'source-over'
    ctx.drawImage(back, 0, 0)
  }
  ctx.setTransform(k, 0, 0, k, 0, 0)
  const front = circles(t, false)
  fill(ctx, front, RIM, NAVY)
  fill(ctx, front, 0, WHITE)
}
// The bubbles keep their own clock, which stops while the music is paused.
let clock = 0, last = 0, raf = 0
function frame(now: number) {
  if (last) clock += Math.min(.1, (now - last) / 1000)
  last = now
  draw(clock)
  raf = requestAnimationFrame(frame)
}
function size() {
  const canvas = surface.value
  if (!canvas) return
  const width = Math.round(canvas.clientWidth * Math.min(2, devicePixelRatio || 1))
  if (width && canvas.width !== width) { canvas.width = width; canvas.height = Math.round(width * H / W); draw(clock) }
}
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches
const running = computed(() => ready.value && props.settled && props.playing && !reduced)
watch(running, on => {
  cancelAnimationFrame(raf)
  last = 0
  if (on) raf = requestAnimationFrame(frame)
})
let observer: ResizeObserver | undefined
watch(glitchSurface, canvas => {
  previousCell = -1
  if (canvas && !reduced) draw(clock)
})
watch(surface, canvas => {
  observer?.disconnect()
  if (!canvas) return
  observer = new ResizeObserver(size)
  observer.observe(canvas)
  size()
  if (running.value) { cancelAnimationFrame(raf); last = 0; raf = requestAnimationFrame(frame) }
})
onUnmounted(() => { cancelAnimationFrame(raf); observer?.disconnect() })
</script>

<template>
  <!-- 消失: the still equals the intro's last frame, so it replaces it at once (a cross-fade of
       two layers a fraction of a pixel apart reads as jitter). The sea fades: its last frame has bubbles. -->
  <div v-if="ready && settled" class="ambient-art" :class="{ frozen: !playing, cut: !sea }" :style="position" aria-hidden="true">
    <canvas v-if="sea" ref="surface" class="bubbles"/>
    <canvas v-else ref="glitchSurface" class="glitch" :width="GLITCH.w" :height="GLITCH.h"
      :style="{ left: pct(GLITCH.x), width: pct(GLITCH.w), height: pct(GLITCH.h, H) }"/>
  </div>
</template>

<style scoped>
.ambient-art { position: absolute; z-index: 3; pointer-events: none; overflow: hidden; aspect-ratio: 760 / 728; background-size: 100% 100%; animation: settle .38s ease-out }
@keyframes settle { from { opacity: 0 } to { opacity: 1 } }
/* .player canvas (the stage) is hidden until loaded and offset; not this one. */
.ambient-art canvas.bubbles { position: absolute; inset: 0; width: 100%; height: 100%; top: 0; left: 0; transform: none; visibility: visible }
.ambient-art canvas.glitch { top: 0; transform: none; visibility: visible }
/* The intro atlas extends past the crop by a few pixels. Retire it after
   the dissolve so nothing of it is left around the still. */
:global(.ambient-art ~ canvas.visible) { animation: retire .38s step-end forwards }
.ambient-art.cut { animation: none }
:global(.ambient-art.cut ~ canvas.visible) { animation: none; opacity: 0 }
@keyframes retire { to { opacity: 0 } }
@media (prefers-reduced-motion: reduce) { .ambient-art { animation: none } }
</style>
