<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { geometry, stageWidth, type Scene } from './stage'
import { cq } from './controls'
import { asset } from './assets'
import type { Layout } from './layout'

const props = defineProps<{ scene: Scene, layout: Layout }>()
const emit = defineEmits<{ done: [] }>()
const surface = ref<HTMLCanvasElement>()
// Key onsets and brightness use the same 30 fps timeline as the intro.
const fps = 30
const peak = 2.14, fade = 11.33
// Interior edges and colours sampled from frame 59. Frame offsets follow the palm
// and then the cuff. The keyboard itself stays on the resting atlas throughout.
const keys: [number, string, number[]][] = [
  [0, '#fc7897', [27,74,146,17,188,24,101,84]],
  [3.16, '#fdb671', [123,86,207,29,256,33,203,94]],
  [6.02, '#fefc6f', [224,95,277,33,331,36,310,99]],
  [8.88, '#c7fd92', [333,96,347,34,403,33,418,95]],
  [11.63, '#66fcfc', [439,93,420,29,475,25,525,87]],
  [14.49, '#75affd', [546,83,493,25,540,17,625,74]],
  [17.27, '#de76fb', [650,73,563,18,600,11,714,58]],
]
const position = computed(() => {
  const { x, y, w, h } = geometry(props.scene, props.layout)
  const [bx, by, bw, bh] = props.scene.box
  return { left: cq(x + (728 - stageWidth)/2 + (101-bx)*w/bw),
    top: `calc(-34.52% + ${cq(y + (640-by)*h/bh)})`, width: cq(877*w/bw), height: cq(701*h/bh) }
})

// Bake the soft edges once, including on WebKit where SVG blur can be dropped.
function light([start, colour, points]: typeof keys[number]) {
  const tile = document.createElement('canvas')
  const left = Math.min(points[0], points[2]) - 60
  tile.width = 330
  tile.height = 244
  const ctx = tile.getContext('2d')!
  ctx.translate(-left, 68)
  ctx.beginPath()
  for (let i = 0; i < points.length; i += 2) ctx.lineTo(points[i], points[i+1])
  ctx.closePath()
  ctx.shadowColor = colour
  ctx.shadowBlur = 36
  ctx.fillStyle = colour
  ctx.fill()
  ctx.fill()
  ctx.shadowColor = 'white'
  ctx.shadowBlur = 14
  ctx.fillStyle = 'rgba(255,255,255,.9)'
  ctx.fill()
  return { tile, left, start }
}
let raf = 0
onUnmounted(() => cancelAnimationFrame(raf))
onMounted(async () => {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return emit('done')
  const arm = new Image()
  arm.src = asset('scenes/01-swipe.webp')
  try { await arm.decode() } catch { return emit('done') }
  const ctx = surface.value?.getContext('2d')
  if (!ctx) return
  const lights = keys.map(light)
  const startTime = performance.now()
  function draw(now: number) {
    const t = Math.max(0, now - startTime) * fps / 1000
    ctx!.clearRect(0, 0, 877, 701)
    const frame = Math.floor(t)
    if (frame < 18) ctx!.drawImage(arm, frame%6*480, Math.floor(frame/6)*231, 480, 231, 136, 274, 640, 308)
    // The hand starts at source frame 8. At frame 18 the original smiling
    // face is already visible on the resting atlas underneath.
    if (frame < 10) {
      const face = Math.max(0, frame - 5)
      ctx!.drawImage(arm, face*300, 693, 300, 270, 479, 0, 300, 270)
    }
    for (const { tile, left, start } of lights) {
      const age = t - start
      if (age < 0 || age > peak + fade) continue
      ctx!.globalAlpha = age < peak ? Math.sin(age/peak*Math.PI/2) : (1-(age-peak)/fade)**2
      ctx!.drawImage(tile, 40+left, 521-68)
    }
    ctx!.globalAlpha = 1
    if (t < lights[lights.length - 1].start + peak + fade) raf = requestAnimationFrame(draw)
    else emit('done')
  }
  raf = requestAnimationFrame(draw)
})
</script>

<template>
  <canvas ref="surface" class="melt" width="877" height="701" :style="position" aria-hidden="true"/>
</template>

<style scoped>
canvas.melt { transform: none; visibility: visible; z-index: 3 }
</style>
