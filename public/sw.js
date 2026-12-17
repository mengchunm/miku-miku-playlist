// Service worker: the home-screen app opens from cache, and stays usable on a
// weak connection.
// - Pages (navigations): network first, the cached copy only when offline, so
//   a deploy shows up at once.
// - Fingerprinted files (built /assets/*, and public files requested with
//   ?v=<content hash>, see src/assets.ts): cache first. Their URL changes when
//   their content does, so a cached copy is never stale.
// - Audio is left to the browser (range requests, ~10 MB files), as are the
//   submission API (/api/) and submitted songs (/u/).
const PAGES = 'miku-pages-v1'
const FILES = 'miku-files-v1'
const MAX_FILES = 220
// Hundreds of small controls must not evict the 39 main animation sheets.
const ATLASES = 'miku-atlases-v1'
const mainAtlas = url => /\/scenes\/\d{2}\.webp$/.test(url.pathname) && url.searchParams.has('v')

self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    for (const name of await caches.keys()) if (name.startsWith('miku-') && ![PAGES, FILES, ATLASES].includes(name)) await caches.delete(name)
    await self.clients.claim()
  })())
})

function bypass(request, url) {
  if (request.method !== 'GET' || url.origin !== self.location.origin) return true
  if (request.headers.has('range') || request.destination === 'audio' || request.destination === 'video') return true
  return /^\/(api|u)\//.test(url.pathname) || /\.(mp3|m4a|aac|ogg|wav|flac)$/i.test(url.pathname) || url.pathname.includes('/music/')
}

let pruning = false
async function prune() {
  if (pruning) return
  pruning = true
  try {
    const cache = await caches.open(FILES)
    const keys = await cache.keys()
    for (const key of keys.slice(0, Math.max(0, keys.length - MAX_FILES))) await cache.delete(key)
  } finally { pruning = false }
}

async function fromCacheFirst(event) {
  const url = new URL(event.request.url)
  const atlas = mainAtlas(url)
  const cache = await caches.open(atlas ? ATLASES : FILES)
  const hit = await cache.match(event.request)
  if (hit) return hit
  const response = await fetch(event.request)
  if (response.ok && response.status === 200 && response.type === 'basic') {
    event.waitUntil(cache.put(event.request, response.clone()).then(async () => {
      if (!atlas) return prune()
      const versions = await cache.keys(event.request, { ignoreSearch: true })
      for (const old of versions.slice(0, -1)) await cache.delete(old)
    }).catch(() => {}))
  }
  return response
}

async function fromNetworkFirst(event) {
  const cache = await caches.open(PAGES)
  try {
    const response = await fetch(event.request)
    if (response.ok && response.type === 'basic') event.waitUntil(cache.put(event.request, response.clone()).catch(() => {}))
    return response
  } catch (error) {
    const hit = await cache.match(event.request, { ignoreSearch: true })
    if (hit) return hit
    throw error
  }
}

self.addEventListener('fetch', event => {
  const { request } = event
  const url = new URL(request.url)
  if (bypass(request, url)) return
  if (request.mode === 'navigate') return event.respondWith(fromNetworkFirst(event))
  if (url.pathname.includes('/assets/') || url.searchParams.has('v')) return event.respondWith(fromCacheFirst(event))
  // Everything else (manifests without a version, icons): network first too.
  event.respondWith(fromNetworkFirst(event))
})
