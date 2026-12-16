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
const MAX_FILES = 220 // atlases are 1–5 MB; about the playlist's worth plus controls

self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    for (const name of await caches.keys()) if (name !== PAGES && name !== FILES) await caches.delete(name)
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
  const cache = await caches.open(FILES)
  const hit = await cache.match(event.request)
  if (hit) return hit
  const response = await fetch(event.request)
  if (response.ok && response.status === 200 && response.type === 'basic') {
    event.waitUntil(cache.put(event.request, response.clone()).then(prune).catch(() => {}))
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
