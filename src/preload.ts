// Background loading so the deployed site does not wait on the network at a switch:
// - control images (the cut-out buttons and icons) of the current and upcoming scenes,
//   then all of them when the page is idle (about 2.3 MB in total);
// - the beginning of the next song's audio, once the current one has buffered well.
// Everything goes through the browser's HTTP cache (fingerprinted URLs, cached for a
// year), so the real <img> / <audio> later reuse it.
//
// On a slow link (~0.5 MB/s was measured) background downloads must not queue in front
// of what the listener asked for: while `busy` (a song is starting) only urgent images
// load, and background ones resume afterwards with few requests at a time.

const images = new Map<string, HTMLImageElement>()
const urgentQueue: string[] = [], backgroundQueue: string[] = []
let active = 0, busy = false
const URGENT = 16, BACKGROUND = 4

function pump() {
  while (urgentQueue.length || backgroundQueue.length) {
    const urgent = urgentQueue.length > 0
    if (active >= (urgent ? URGENT : BACKGROUND) || (!urgent && busy)) return
    const url = (urgent ? urgentQueue : backgroundQueue).shift()!
    if (images.has(url)) continue
    const img = new Image()
    img.decoding = 'async'
    images.set(url, img) // kept referenced: the decoded image stays warm
    active++
    const done = () => { active--; pump() }
    img.onload = done
    img.onerror = () => { images.delete(url); done() }
    img.src = url
  }
}

/** Loads images; `urgent` ones (the current scene's icons) go first and ignore `busy`. */
export function preloadImages(urls: string[], urgent = false) {
  const paths = [...new Set(urls)]
  if (urgent) {
    // A seek can make a queued background image the current icon.
    for (const url of paths) {
      const i = backgroundQueue.indexOf(url)
      if (i >= 0) backgroundQueue.splice(i, 1)
    }
  }
  const fresh = paths.filter(url => !images.has(url) && !urgentQueue.includes(url) && !backgroundQueue.includes(url))
  if (urgent) urgentQueue.unshift(...fresh)
  else backgroundQueue.push(...fresh)
  pump()
}

/** While a song is starting, background downloads wait. */
export function setBusy(value: boolean) {
  busy = value
  if (!value) pump()
}

/** Runs `job` when the browser is idle (after the first screen has loaded). */
export function whenIdle(job: () => void, delay = 2500) {
  setTimeout(() => {
    const idle = (window as Window & { requestIdleCallback?: (cb: () => void) => number }).requestIdleCallback
    if (idle) idle(job)
    else job()
  }, delay)
}

// One hidden, muted <audio> buffers the start of the next song (WARM_SECONDS), then
// stops: the downloaded part stays in the HTTP cache, so switching to it starts at once
// without having pulled the whole file (about 10 MB) through a slow link.
const WARM_SECONDS = 30
let warm: HTMLAudioElement | undefined
function stopWarm() {
  if (!warm) return
  warm.onprogress = null
  warm.removeAttribute('src')
  warm.load()
  warm = undefined
}
export function warmAudio(src: string | null | undefined) {
  if (!src || warm?.dataset.src === src) return
  stopWarm()
  const el = new Audio()
  el.muted = true
  el.preload = 'auto'
  el.dataset.src = src
  el.onprogress = () => {
    const b = el.buffered
    if (b.length && b.start(0) === 0 && (b.end(0) >= WARM_SECONDS || b.end(0) >= el.duration - 1)) {
      el.dataset.done = '1'
      el.onprogress = null
      el.removeAttribute('src')
      el.load()
    }
  }
  el.src = src
  warm = el
}
/** Called when a track is loaded: a warm-up for any other song is cancelled. */
export function keepWarm(src: string | null | undefined) {
  if (warm && warm.dataset.src !== src && !warm.dataset.done) stopWarm()
}

/** Seconds buffered ahead of the playback position. */
export function bufferedAhead(a: HTMLAudioElement) {
  for (let i = 0; i < a.buffered.length; i++) {
    if (a.buffered.start(i) <= a.currentTime + .5 && a.buffered.end(i) >= a.currentTime) return a.buffered.end(i) - a.currentTime
  }
  return 0
}
