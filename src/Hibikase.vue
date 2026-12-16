<script setup lang="ts">
// Extra layers for ヒビカセ only. The original 30-frame intro remains on the
// main stage; after it settles this canvas uses the same design-space pivot.
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { asset } from './assets'
import { cq } from './controls'
import type { Layout } from './layout'

const props = defineProps<{ frame: number, layout: Layout, loaded: boolean }>()
const surface = ref<HTMLCanvasElement>()
const running = ref(false)
const style = computed(() => {
  const { character, x, y } = props.layout
  const scale = character / 100
  return { width: cq(1080 * scale), left: cq(364 - 540 * scale + x),
    top: cq(.065 * 1.56 * 728 + 364 - (830 - 440) * scale + y), transform: 'none' }
})
// Left edge of the blue ponytail at the seek bar, measured from frames 630–659.
const edges = [928,853,818,792,772,754,738,724,711,700,689,680,673,668,667,
  668,670,674,680,685,691,698,705,712,718,725,730,733,732,722]
const TAU = 2 * Math.PI
const sweep = 1.52 // seconds per bottom-to-top pass
const rotation = 6.4 // seconds per full turn, counter-clockwise
const pair = sweep * 3 // two diminishing swings, then rest
function swing(seconds: number) {
  if (seconds < 0) return 0
  const t = (seconds % pair) / 2.65
  return t >= 1 ? 0 : -Math.sin(TAU * 2 * t) * Math.sin(Math.PI * t) ** .7 * (1.38 - t)
}

// The head curves away from the right edge; the trailing hair crosses the
// exposed black background at y=1150. Both layers share the same hair root.
function rootX(seconds: number) {
  return 763 + 12*swing(seconds) + 15*swing(seconds - .09)
}
function behindHair(c: CanvasRenderingContext2D, body: HTMLImageElement, seconds: number) {
  const right = rootX(seconds) + 76
  c.save()
  c.beginPath()
  c.moveTo(871, 1098)
  c.bezierCurveTo(860, 1125, 842, 1140, right - 8, 1155)
  c.quadraticCurveTo(right - 5, 1178, right, 1191)
  c.lineTo(871, 1191)
  c.closePath()
  c.clip()
  // Sample the unobstructed black corner of the source card.
  c.drawImage(body, 665, 6, 48, 60, 780, 1098, 91, 93)
  c.restore()
}

function hair(c: CanvasRenderingContext2D, seconds: number, intro: number | undefined) {
  // Delayed motion increases towards the tip. This is opaque hair sampled
  // from the blue page, not a hole in the artwork. Controls remain interactive.
  const left = intro === undefined ? 722 : edges[intro]
  const root = rootX(seconds) + (left - 722) * .66
  const mid = left + 83 + 70 * swing(seconds - .16)
  const tip = left + 106 + 144 * swing(seconds - .34)
  // Frame 7–25 exposes both ends of the gap in the bar: 164–172 px.
  // The single lock fans slightly past the tie, tapering below the bar.
  const bend = (tip - root) * .16
  c.fillStyle = '#0000f5'
  c.beginPath()
  c.moveTo(root - 58, 1191)
  c.bezierCurveTo(root - 43, 1260, mid - 84 - bend, 1312, mid - 83, 1372)
  c.bezierCurveTo(mid - 82 + bend, 1432, tip - 57, 1496, tip - 65, 1550)
  c.bezierCurveTo(tip + 47, 1488, mid + 86 + bend, 1432, mid + 83, 1372)
  c.bezierCurveTo(mid + 80 - bend, 1312, root + 91, 1250, root + 76, 1191)
  c.closePath()
  c.fill()
}

// Alternating short horizontal displacements, like the source's broken rows.
const bands = [[0,3,3],[3,6,7],[9,3,2],[12,5,-6],[17,3,-3],[20,7,-7],[27,2,2],[29,4,4],[33,2,1]]
function scan(c: CanvasRenderingContext2D, image: HTMLCanvasElement, seconds: number) {
  // Start at the last intro frame's glitch position rather than restarting below.
  const y = Math.round(1580 - ((seconds / sweep + .75) % 1) * 1210)
  const top = Math.max(0, Math.min(image.height, y - 440))
  const end = Math.max(0, Math.min(image.height, y + 35 - 440))
  if (top) c.drawImage(image, 0,0,1080,top, 0,0,1080,top)
  if (end < image.height) c.drawImage(image, 0,end,1080,image.height-end, 0,end,1080,image.height-end)
  for (const [dy, h, dx] of bands) {
    const row = y + dy - 440
    if (row+h <= 0 || row >= image.height) continue
    c.drawImage(image, 0,row,1080,h, dx,row,1080,h)
    if (Math.abs(dx) > 4) {
      c.globalAlpha = .16
      c.globalCompositeOperation = 'lighter'
      c.drawImage(image, 0,row,1080,h, -dx,row,1080,h)
      c.globalCompositeOperation = 'source-over'
      c.globalAlpha = 1
    }
  }
}

let raf = 0
onMounted(() => {
  const canvas = surface.value!
  const out = canvas.getContext('2d')!
  const buffer = document.createElement('canvas')
  buffer.width = canvas.width; buffer.height = canvas.height
  const c = buffer.getContext('2d')!
  const [body, ring] = ['body','ring'].map(key => {
    const img = new Image(); img.src = asset(`scenes/21-${key}.webp`); return img
  })
  let ready = false, start = 0, previous = -101
  Promise.all([body.decode(), ring.decode()]).then(() => { ready = true }).catch(() => {})
  function paint(now: number) {
    raf = requestAnimationFrame(paint)
    const intro = props.frame < 29 || !ready || !props.loaded
    if (intro) start = 0
    else if (!start) start = now
    const tick = intro ? props.frame - 30 : Math.floor((now-start)*30/1000)
    if (tick === previous) return
    previous = props.loaded ? tick : -100
    running.value = !intro
    out.clearRect(0,0,canvas.width,canvas.height)
    if (!props.loaded) return
    if (intro) {
      out.save(); out.translate(0,-440)
      hair(out, 0, props.frame)
      out.restore()
      return
    }
    const seconds = tick/30
    c.setTransform(1,0,0,1,0,-440)
    c.clearRect(0,440,buffer.width,buffer.height)
    c.drawImage(body,151,471)
    behindHair(c, body, seconds)
    c.save()
    c.translate(768 + 12*swing(seconds),1166)
    c.transform(1,-.009,-.153,1,0,0)
    c.rotate(-TAU * seconds / rotation)
    c.drawImage(ring,-142,-142)
    c.restore()
    hair(c, seconds, undefined)
    scan(out,buffer,seconds)
  }
  raf = requestAnimationFrame(paint)
})
onUnmounted(() => cancelAnimationFrame(raf))
</script>

<template>
  <canvas ref="surface" :style="style" class="hibikase" :class="{ running }" width="1080" height="1120" aria-hidden="true" />
</template>

<style>
.player canvas.hibikase { visibility: visible }
.player canvas.hibikase.running + canvas.visible { visibility: hidden }
</style>
