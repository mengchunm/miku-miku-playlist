<script lang="ts">
// One line of public/lyrics/NN.json, written by scripts/fetch_lyrics.py.
export interface LyricLine { t: number, text: string, tr?: string, ro?: string }
// Shown above the first line: song name, Chinese name and [label, value] credits.
export interface LyricHead { title: string, zh?: string, rows: [string, string][] }
</script>

<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'

// Full synced lyrics: the current line is highlighted and kept in the vertical
// middle. Two ways to seek:
// - click a line;
// - scroll (wheel, touch, keyboard): a centre guide shows the line under it, its
//   time and a play button; the button seeks there. Without further scrolling the
//   guide hides and auto-centering resumes after idleMs.
// `offset` (lyric_offset of the track) is only used to show the target time.
const props = defineProps<{ lines: LyricLine[], index: number, translation: boolean, loading: boolean, offset?: number, head?: LyricHead, trOnly?: boolean,
  /** The phone sheet's header already names the song: the credits keep only their rows. */
  noTitle?: boolean }>()
const emit = defineEmits<{ seek: [line: LyricLine] }>()
const idleMs = 3000
const box = ref<HTMLElement>()
const aim = ref(-1)            // line under the centre guide while the user scrolls
let scrubbing = false, idleTimer = 0, guard = 0

function center(smooth = true) {
  // Before the first line the song name (credits) is centred and highlighted.
  const list = box.value, item = props.index < 0 && list?.querySelector<HTMLElement>('li.credits')
    || list?.querySelectorAll<HTMLElement>('li.line')[Math.max(0, props.index)]
  if (!list || !item) return
  guard = Date.now() + (smooth ? 700 : 80) // scroll events from this are not the user's
  list.scrollTo({ top: item.offsetTop + item.offsetHeight / 2 - list.clientHeight / 2, behavior: smooth ? 'smooth' : 'instant' })
}
function stopScrub(recenter: boolean) {
  scrubbing = false
  aim.value = -1
  centres = null
  clearTimeout(idleTimer)
  if (recenter) center()
}
// Any user scroll input starts (or extends) scrubbing.
function userInput() {
  // Stop an auto-centering animation still running, so it does not fight the user.
  const list = box.value
  if (list && Date.now() < guard) list.scrollTo({ top: list.scrollTop, behavior: 'instant' })
  scrubbing = true
  guard = 0
  clearTimeout(idleTimer)
  idleTimer = window.setTimeout(() => stopScrub(true), idleMs)
  requestAnimationFrame(updateAim)
}
// Line centres, measured once per scrub (each scroll event used to read every
// line's layout); cleared when the scrub ends or the window resizes.
let centres: number[] | null = null
const forgetCentres = () => { centres = null }
addEventListener('resize', forgetCentres)
onUnmounted(() => removeEventListener('resize', forgetCentres))
function updateAim() {
  const list = box.value
  if (!list || !scrubbing) return
  const middle = list.scrollTop + list.clientHeight / 2
  centres ??= [...list.querySelectorAll<HTMLElement>('li.line')].map(item => item.offsetTop + item.offsetHeight / 2)
  let best = -1, distance = Infinity
  centres.forEach((centre, i) => {
    const d = Math.abs(centre - middle)
    if (d < distance) { distance = d; best = i }
  })
  aim.value = best
}
function onScroll() { if (scrubbing && Date.now() >= guard) updateAim() }
function onKey(e: KeyboardEvent) { if (['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End'].includes(e.key)) userInput() }
function seekLine(line: LyricLine) {
  stopScrub(false)
  emit('seek', line)
  nextTick(() => center())
}
function stamp(t: number) {
  const s = Math.max(0, Math.floor(t))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}
watch(() => props.index, () => { if (!scrubbing) center() }, { flush: 'post' })
watch(() => [props.lines, props.translation, props.trOnly], () => { stopScrub(false); center(false) }, { flush: 'post' })
// Re-centre when the column is resized or its font grows (专注歌词, window resizes).
let resize: ResizeObserver | undefined
onMounted(() => {
  center(false)
  resize = new ResizeObserver(() => { if (!scrubbing) center(false) })
  if (box.value) resize.observe(box.value.querySelector('ol') ?? box.value)
})
onUnmounted(() => { clearTimeout(idleTimer); resize?.disconnect() })
</script>

<template>
  <div class="lyrics-wrap" :class="{ scrubbing: aim >= 0 }">
    <div ref="box" class="lyrics-list" tabindex="-1" @wheel.passive="userInput" @touchmove.passive="userInput" @keydown="onKey" @scroll.passive="onScroll">
      <ol v-if="lines.length">
        <li v-if="head && (!noTitle || head.rows.length)" class="credits" :class="{ current: index < 0 }">
          <template v-if="!noTitle"><b>{{ head.title }}</b><span v-if="head.zh">{{ head.zh }}</span></template>
          <small v-for="[label, value] in head.rows" :key="label">{{ label }}：{{ value }}</small>
        </li>
        <li v-for="(line, i) in lines" :key="i" class="line">
          <button :aria-current="i === index" :class="{ aim: i === aim }" @click="seekLine(line)">
            <span>{{ trOnly ? line.tr || line.text : line.text }}</span>
            <small v-if="translation && line.tr">{{ line.tr }}</small>
          </button>
        </li>
      </ol>
      <p v-else-if="!loading" class="empty">暂无歌词</p>
    </div>
    <div v-if="aim >= 0 && lines[aim]" class="aim-guide">
      <span class="aim-time">{{ stamp(lines[aim].t + (offset ?? 0)) }}</span>
      <button class="aim-play" aria-label="跳到这句歌词" title="跳到这句歌词" @click="seekLine(lines[aim])">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.5v13l10.5-6.5z" fill="currentColor"/></svg>
      </button>
    </div>
  </div>
</template>
