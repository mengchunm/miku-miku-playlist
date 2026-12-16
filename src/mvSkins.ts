import { shallowReactive } from 'vue'
import paths from 'virtual:mv-skins'
import { registerControls } from './controls'

// Pending scenes keep the player's built-in vector controls. Switch the whole
// skin together after decoding, even when a seek skips the prefetch window.
const ready = shallowReactive(new Set<string>())
const requested = new Set<string>()
const decoded: HTMLImageElement[] = []
export const hasSkin = (id: number) => !paths[id] || ready.has(paths[id])
export const hasPack = (id: number) => requested.has(paths[id])

async function load(path: string) {
  const images: HTMLImageElement[] = []
  const skins = new Map<number, Record<string, string>>()
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), 10000)
  try {
    const res = await fetch(import.meta.env.BASE_URL + path, { signal: controller.signal, priority: 'high' })
    if (!res.ok) throw new Error(`skin ${res.status}`)
    const data = new DataView(await res.arrayBuffer())
    const decoder = new TextDecoder()
    let at = 0
    while (at < data.byteLength) {
      const length = data.getUint8(at++)
      const name = decoder.decode(new Uint8Array(data.buffer, at, length))
      at += length
      const size = data.getUint32(at)
      at += 4
      const id = Number(name.slice(0, 2))
      if (paths[id] !== path || !size) throw new Error('Invalid skin record')
      const type = name.endsWith('.svg') ? 'image/svg+xml' : 'image/webp'
      const blob = new Blob([new Uint8Array(data.buffer, at, size)], { type })
      at += size
      const image = new Image()
      image.src = `${URL.createObjectURL(blob)}#controls/${name}`
      images.push(image)
      if (!skins.has(id)) skins.set(id, {})
      skins.get(id)![name.slice(3).replace(/\.webp$/, '')] = image.src
    }
    await Promise.all(images.map(image => image.decode()))
    for (const [id, urls] of skins) registerControls(id, urls)
    decoded.push(...images)
  } catch {
    // Missing pack (e.g. an old page after a deploy): use original file URLs.
    for (const image of images) URL.revokeObjectURL(image.src.split('#')[0])
  } finally {
    clearTimeout(timer)
    ready.add(path)
  }
}

export function warmSkins(id: number, count: number, playing: boolean) {
  // Give the large animated skins two batches of lead time during playback.
  const ahead = playing ? 8 : 4
  for (let i = 0; i <= ahead; i++) {
    const path = paths[(id + i) % count]
    if (!path || requested.has(path)) continue
    requested.add(path)
    void load(path)
  }
}
