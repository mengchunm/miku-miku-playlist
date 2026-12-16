<script setup lang="ts">
import { computed, ref, watch } from 'vue'

const props = defineProps<{ liked: boolean, phase: number, progress: number }>()
// Clockwise traces of 16-heart.webp and the bottom flower in 16-last.webp
// (46px crop at 48,193). Each cubic ends at the next lobe or notch.
const heart = [28,13,
  31,7, 36,4.6, 41,5.4,
  47,6, 50.8,11.1, 50.3,18.5,
  50,24, 47.3,27.5, 43.8,31.6,
  39.3,36.4, 35.6,39.7, 32.8,42,
  30.8,43.6, 29,45.1, 27.6,45,
  25.6,44.8, 23,42.7, 20.2,40.3,
  16.3,37, 12.6,33.4, 10.1,30.2,
  6.4,25, 5,20.3, 5.8,15,
  6.7,8.7, 10.3,5.2, 16.7,5.4,
  21.7,5.5, 25.8,8.9, 28,13]
const flower = [35,25,
  38.8,28.1, 39.4,32.2, 35.4,35,
  32.6,37.3, 27.3,37.1, 23.7,32.6,
  21.7,35.9, 18.7,38.6, 15,37,
  10.9,35.6, 11.7,31.9, 12.3,27.1,
  6.8,27, 3.2,25.6, 4.2,21.1,
  4.9,17.7, 8.3,15.4, 14.1,17.5,
  12.5,11.5, 14.6,7.5, 20.9,5.6,
  27.9,3.4, 31.6,6.7, 30,12.7,
  35.3,11.8, 39.5,14.4, 39.5,18.5,
  39.6,21, 37.2,23.5, 35,25]

// Both gestures turn clockwise by the same angle. Pre-rotate the target
// contour so the finished artwork is upright in either direction.
const turn = 103
const bloom = flower.map((v, i) => i % 2 ? 25.5 + (v - 21.5)*1.29 : 28 + (v - 21.8)*1.29)
function rotate(points: number[], degrees: number) {
  const r = degrees * Math.PI / 180, c = Math.cos(r), s = Math.sin(r)
  return points.map((_, i) => {
    const x = points[i & ~1] - 28, y = points[i | 1] - 25.5
    return i % 2 ? 25.5 + x*s + y*c : 28 + x*c - y*s
  })
}
// Each closed path has ten cubics. Start on the closest matching segment
// so the lobes fold into the heart without crossing the centre.
function align(source: number[], target: number[]) {
  const path = rotate(target, -turn)
  const length = path.length - 2
  let best = path, distance = Infinity
  for (let offset = 0; offset < length; offset += 6) {
    const candidate = path.map((_, i) => path[(i + offset) % length])
    const cost = candidate.reduce((sum, v, i) => sum + (v - source[i])**2, 0)
    if (cost < distance) { best = candidate; distance = cost }
  }
  return best
}
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches
const from = ref(props.liked ? heart : bloom)
const to = ref(align(from.value, props.liked ? bloom : heart))
function pose(p: number) {
  const ease = p*p*(3 - 2*p)
  const points = from.value.map((v, i) => v + (to.value[i] - v)*ease)
  return { points, angle: turn*ease }
}
watch([() => props.liked, () => props.progress], ([liked], [previous, progress]) => {
  if (liked === previous) return
  // A second tap starts at the visible contour, even halfway through a turn.
  const current = pose(progress)
  from.value = rotate(current.points, current.angle)
  to.value = align(from.value, liked ? bloom : heart)
})
const shape = computed(() => {
  const { points, angle } = pose(reduced ? 1 : props.progress)
  return { path: `M${points[0]} ${points[1]} C${points.slice(2).join(' ')}Z`,
    transform: `rotate(${angle} 28 25.5)`, fill: reduced ? Number(props.liked) : Math.min(1, props.phase*4) }
})
</script>

<template>
  <svg class="blossom" viewBox="0 0 56 51" aria-hidden="true">
    <path :d="shape.path" :transform="shape.transform" stroke="#50231e" stroke-width="4.7" stroke-linejoin="round"
      fill="#fcf5e8" :fill-opacity="shape.fill"/>
  </svg>
</template>

<style scoped>
.tools.skinned svg.blossom { width: var(--img-w); height: var(--img-h); overflow: visible }
</style>
