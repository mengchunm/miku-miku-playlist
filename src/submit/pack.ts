// Browser side of a song package (submit.html): reading a zip or a folder, filling in what
// the page can make itself (thumb, lyrics.json from LRC, a card animation from a video
// clip), checking it with the shared rules (spec.ts) and previewing it in the player.
// Files the submitter made are uploaded byte for byte; only generated ones are encoded here.
import { unzip } from 'fflate'
import { checkPackage, fileKind, normalizePaths, parseLrc, sniff, type Checked, type PackageFile, type SongSpec } from './spec'
import type { UserEntry } from '../usersongs'

export type Files = Map<string, Blob>

export function readZip(file: File): Promise<Files> {
  return file.arrayBuffer().then(buffer => new Promise((resolve, reject) => {
    unzip(new Uint8Array(buffer), { filter: entry => !entry.name.endsWith('/') && entry.originalSize < 600 * 2 ** 20 }, (error, entries) => {
      if (error) return reject(new Error('无法解压这个 zip'))
      const files: Files = new Map()
      for (const [from, to] of normalizePaths(Object.keys(entries))) files.set(to, new Blob([entries[from] as Uint8Array<ArrayBuffer>]))
      resolve(files)
    })
  }))
}
/** Files from a folder picker (webkitRelativePath) or a multi-file pick. */
export function readPicked(list: File[]): Files {
  const files: Files = new Map()
  const pairs = normalizePaths(list.map(f => f.webkitRelativePath || f.name))
  pairs.forEach(([, to], i) => files.set(to, list[i]))
  return files
}

export async function head(blob: Blob) { return new Uint8Array(await blob.slice(0, 65536).arrayBuffer()) }
export async function packageFiles(files: Files): Promise<PackageFile[]> {
  return Promise.all([...files].map(async ([path, blob]) => ({ path, size: blob.size, head: await head(blob) })))
}
export function find(files: Files, kind: string) { return [...files.keys()].find(p => fileKind(p) === kind) }

export async function imageOf(blob: Blob): Promise<HTMLImageElement> {
  const url = URL.createObjectURL(blob)
  const img = new Image()
  img.src = url
  try { await img.decode() } finally { setTimeout(() => URL.revokeObjectURL(url), 1000) }
  return img
}
function canvasBlob(canvas: HTMLCanvasElement, type = 'image/webp', quality = .95): Promise<Blob> {
  return new Promise((resolve, reject) => canvas.toBlob(b => b ? resolve(b) : reject(new Error('无法生成图片')), type, quality))
}

/** 192 px thumbnail of the card's hold frame on the page colour, as the playlist shows it. */
export async function makeThumb(card: Blob, song: SongSpec): Promise<Blob> {
  const img = await imageOf(card)
  const cols = song.card?.cols ?? 1, rows = song.card?.rows ?? 1, hold = song.card?.hold ?? cols * rows - 1
  const [bx, by, bw, bh] = song.card?.box ?? [0, 0, 728, 728]
  const cw = img.naturalWidth / cols, ch = img.naturalHeight / rows
  const canvas = Object.assign(document.createElement('canvas'), { width: 192, height: 192 })
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = song.colors.paper
  ctx.fillRect(0, 0, 192, 192)
  const k = 192 / 728
  ctx.drawImage(img, hold % cols * cw, Math.floor(hold / cols) * ch, cw, ch, bx * k, by * k, bw * k, bh * k)
  return canvasBlob(canvas, 'image/webp', .9)
}

/** Where an image of this size sits inside the cover square, kept whole (no cropping). */
export function fitBox(width: number, height: number): [number, number, number, number] {
  const k = 728 / Math.max(width, height)
  const w = Math.round(width * k * 100) / 100, h = Math.round(height * k * 100) / 100
  return [Math.round((728 - w) / 2 * 100) / 100, Math.round((728 - h) / 2 * 100) / 100, w, h]
}

/** A large still image is scaled down to the atlas limit (the only case a submitted image is re-encoded). */
export async function limitImage(blob: Blob, side: number): Promise<{ blob: Blob, scaled: boolean, width: number, height: number }> {
  const s = sniff(await head(blob))
  if (!('width' in s)) throw new Error('无法识别这张图片（支持 webp / png / jpg）')
  if (s.width <= side && s.height <= side) return { blob, scaled: false, width: s.width, height: s.height }
  const img = await imageOf(blob), k = side / Math.max(s.width, s.height)
  const canvas = Object.assign(document.createElement('canvas'), { width: Math.round(s.width * k), height: Math.round(s.height * k) })
  canvas.getContext('2d')!.drawImage(img, 0, 0, canvas.width, canvas.height)
  return { blob: await canvasBlob(canvas, 'image/webp', .97), scaled: true, width: canvas.width, height: canvas.height }
}

/** The first second of a video clip as a 6 × 5 card atlas (30 frames, cells up to 640 px). */
export async function videoAtlas(file: Blob, start = 0, onProgress?: (p: number) => void) {
  const video = document.createElement('video')
  video.muted = true
  video.playsInline = true
  video.preload = 'auto'
  const url = URL.createObjectURL(file)
  video.src = url
  try {
    await new Promise((resolve, reject) => { video.onloadeddata = resolve; video.onerror = () => reject(new Error('浏览器无法读取这个视频，请换成 mp4 / webm')) })
    const { videoWidth: vw, videoHeight: vh } = video
    const k = Math.min(1, 640 / Math.max(vw, vh))
    const w = Math.round(vw * k), h = Math.round(vh * k)
    const canvas = Object.assign(document.createElement('canvas'), { width: w * 6, height: h * 5 })
    const ctx = canvas.getContext('2d')!
    for (let i = 0; i < 30; i++) {
      video.currentTime = Math.min(start + i / 30, Math.max(0, video.duration - .01))
      await new Promise(resolve => { video.onseeked = resolve })
      ctx.drawImage(video, i % 6 * w, Math.floor(i / 6) * h, w, h)
      onProgress?.((i + 1) / 30)
    }
    return { blob: await canvasBlob(canvas, 'image/webp', .95), cols: 6, rows: 5, box: fitBox(w, h) }
  } finally { URL.revokeObjectURL(url) }
}

/** Fills in lyrics.json (from LRC) and thumb (from the card); LRC files are not uploaded. */
export async function complete(files: Files, song: SongSpec) {
  const lrc = files.get('lyrics.lrc'), tr = files.get('translation.lrc')
  if (lrc && !files.has('lyrics.json')) {
    const lines = parseLrc(await lrc.text(), tr && await tr.text())
    if (lines.length) files.set('lyrics.json', new Blob([JSON.stringify({ lines })], { type: 'application/json' }))
  }
  files.delete('lyrics.lrc')
  files.delete('translation.lrc')
  const card = find(files, 'card')
  if (card && !find(files, 'thumb') && song.colors) files.set('thumb.webp', await makeThumb(files.get(card)!, song))
  files.set('song.json', new Blob([JSON.stringify(song, null, 1)], { type: 'application/json' }))
}

export async function check(files: Files, song: unknown): Promise<Checked> {
  return checkPackage(song, await packageFiles(files))
}

/** The package as the player's preview entry, with blob: URLs. Revoke them with dispose(). */
export function previewEntry(files: Files, song: SongSpec, id = 9999): { entry: UserEntry, dispose: () => void } {
  const urls: Record<string, string> = {}
  for (const [path, blob] of files) urls[path] = URL.createObjectURL(blob)
  const pick = (kind: string) => find(files, kind)
  const controls = [...files.keys()].filter(p => fileKind(p) === 'control').map(p => p.slice('controls/'.length))
  const entry: UserEntry = { id, base: '', urls, song: JSON.parse(JSON.stringify(song)),
    files: { audio: pick('audio')!, card: pick('card')!, thumb: pick('thumb') ?? pick('card')!, loop: pick('loop'), lyrics: pick('lyrics'), controls } }
  return { entry, dispose: () => Object.values(urls).forEach(u => URL.revokeObjectURL(u)) }
}

/** Uploads with progress (fetch has none for uploads). Each file's form name is its package path. */
export function upload(files: Files, fields: Record<string, string>, onProgress: (p: number) => void): Promise<{ id: number, code: string }> {
  const form = new FormData()
  for (const [name, value] of Object.entries(fields)) form.append(name, value)
  // song.json first: the server reads the parts in order.
  for (const [path, blob] of [...files].sort(([a], [b]) => (a === 'song.json' ? -1 : b === 'song.json' ? 1 : 0))) form.append(path, blob, path)
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', new URL('api/submissions', document.baseURI))
    xhr.upload.onprogress = e => e.lengthComputable && onProgress(e.loaded / e.total)
    xhr.onload = () => {
      let data: { error?: string, id?: number, code?: string } = {}
      try { data = JSON.parse(xhr.responseText) } catch { /* not json */ }
      if (xhr.status === 201 && data.code) resolve(data as { id: number, code: string })
      else reject(new Error(data.error || `上传失败（${xhr.status}）`))
    }
    xhr.onerror = () => reject(new Error('网络错误，上传没有完成'))
    xhr.send(form)
  })
}

/** Paper colour from the cover's edge pixels; ink as black or white, whichever reads better. */
export async function suggestColors(blob: Blob, cols = 1, rows = 1): Promise<{ paper: string, ink: string }> {
  const img = await imageOf(blob)
  const w = Math.round(img.naturalWidth / cols), h = Math.round(img.naturalHeight / rows)
  const canvas = Object.assign(document.createElement('canvas'), { width: 64, height: 64 })
  const ctx = canvas.getContext('2d', { willReadFrequently: true })!
  ctx.drawImage(img, 0, 0, w, h, 0, 0, 64, 64)
  const data = ctx.getImageData(0, 0, 64, 64).data
  const sum = [0, 0, 0]
  let n = 0
  for (let i = 0; i < 64; i++) for (const [x, y] of [[i, 0], [i, 63], [0, i], [63, i]]) {
    const at = (y * 64 + x) * 4
    if (data[at + 3] < 128) continue
    sum[0] += data[at]; sum[1] += data[at + 1]; sum[2] += data[at + 2]; n++
  }
  const rgb = n ? sum.map(v => Math.round(v / n)) : [250, 250, 250]
  const hex = (c: number[]) => '#' + c.map(v => v.toString(16).padStart(2, '0')).join('')
  const lum = (.2126 * rgb[0] + .7152 * rgb[1] + .0722 * rgb[2]) / 255
  return { paper: hex(rgb), ink: lum > .5 ? '#111316' : '#ffffff' }
}

/** Duration of an audio file in seconds (0 when the browser cannot read it). */
export function audioDuration(blob: Blob): Promise<number> {
  return new Promise(resolve => {
    const a = new Audio(), url = URL.createObjectURL(blob)
    a.preload = 'metadata'
    a.onloadedmetadata = () => { resolve(Number.isFinite(a.duration) ? a.duration : 0); URL.revokeObjectURL(url) }
    a.onerror = () => { resolve(0); URL.revokeObjectURL(url) }
    a.src = url
  })
}

/** A starter song.json for the template download. */
export function templateSong(): SongSpec {
  return { spec: 1, title: '歌名', title_zh: '中文名（可删）', composer: ['作曲 / P 主'], singer: ['初音ミク'], colors: { paper: '#fcfcfc', ink: '#111316' }, card: { cols: 1, rows: 1 } }
}
