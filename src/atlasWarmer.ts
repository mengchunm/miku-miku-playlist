// Network Information is absent on Safari. Only automatically fill the disk
// cache on an explicitly reported Wi-Fi or wired link. A manual request lasts
// for this tab only. No audio or submitted content is queued here.
import { ref } from 'vue'
import { atlasPending, fetchAtlas, sceneFile, type Scene } from './stage'

type Connection = { type?: string, effectiveType?: string, saveData?: boolean, downlink?: number }
const connection = (navigator as Navigator & { connection?: Connection }).connection
export function limitedLink() {
  return connection?.saveData || /^(slow-2g|2g|3g)$/.test(connection?.effectiveType ?? '') || (connection?.downlink ?? Infinity) < 2
}

export function createAtlasWarmer(canStart: () => boolean) {
  const enabled = ref(['wifi', 'ethernet'].includes(connection?.type ?? '') && !limitedLink())
  const complete = ref(false)
  const pausedForNetwork = ref(false)
  const onDisk = new Set<string>()
  const supported = 'serviceWorker' in navigator && 'caches' in window
  let manual = false, stopped = false, timer = 0, running = false
  let queue: string[] = []
  let failures = 0
  function schedule(delay: number) {
    clearTimeout(timer)
    if (!stopped && enabled.value && queue.length && !running) timer = window.setTimeout(tick, delay)
  }
  function ready() {
    pausedForNetwork.value = !navigator.onLine || limitedLink()
      || (!manual && !['wifi', 'ethernet'].includes(connection?.type ?? ''))
    return enabled.value && !stopped && !document.hidden && !pausedForNetwork.value
      && navigator.serviceWorker.controller && canStart()
  }
  async function tick() {
    if (!ready()) return schedule(4000)
    running = true
    let delay = 1500
    try {
      // The service worker saves fingerprinted downloads. Check disk first so
      // returning visitors need not read every cached response into RAM.
      const url = queue[0]
      if (!await caches.match(url)) {
        if (!ready() || atlasPending(url)) return
        await fetchAtlas(url, 'disk')
        // cache.put consumes the SW's cloned response asynchronously. Use the
        // normal inter-download pause before checking that the write finished.
        await new Promise(resolve => setTimeout(resolve, delay))
        delay = 100
        if (!await caches.match(url)) {
          if (++failures >= 4) enabled.value = false
          delay = 4000
          return
        }
      } else delay = 100
      failures = 0
      onDisk.add(url)
      queue.shift()
      if (!queue.length) complete.value = true
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') return
      // Offline, private mode or quota pressure: don't retry in a tight loop.
      if (++failures >= 4) enabled.value = false
      delay = 30000
    } finally {
      running = false
      schedule(delay)
    }
  }
  return {
    enabled, complete, supported, pausedForNetwork,
    cached: (url: string) => onDisk.has(url),
    start(scenes: Scene[]) {
      if (!supported) return
      queue = scenes.map(s => sceneFile(s))
      // Read only URL keys, including on Safari where automatic filling is off.
      // This also lets a cached random pick render before its audio arrives.
      if (navigator.serviceWorker.controller) {
        void caches.open('miku-atlases-v1').then(cache => cache.keys()).then(keys => {
          const known = new Set(keys.map(key => key.url))
          for (const url of queue) if (known.has(new URL(url, document.baseURI).href)) onDisk.add(url)
          if (!running) queue = queue.filter(url => !onDisk.has(url))
          complete.value = !queue.length
        }).catch(() => {})
      }
      schedule(10000)
    },
    toggle() {
      enabled.value = !enabled.value
      manual = enabled.value
      failures = 0
      pausedForNetwork.value = false
      schedule(100)
    },
    stop() { stopped = true; clearTimeout(timer) },
  }
}
