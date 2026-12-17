// Songs added through the submit page (投稿) and approved on review.html. The server lists
// them in /u/catalog.json; each one's files live under its own `base` URL. Here a catalog
// entry becomes what the player already knows: a Scene (src/stage.ts), a ControlGeometry
// (src/controls.ts) and a song entry. Ids start at USER_ID_BASE, apart from the video's 0–38.
import type { ControlGeometry, TimeStyle } from './controls'
import type { Scene } from './stage'
import type { SongSpec } from './submit/spec'

export const USER_ID_BASE = 1000

export interface UserFiles {
  audio: string
  card: string
  thumb: string
  loop?: string
  lyrics?: string
  /** Control images, file names under controls/ ('play.webp'). */
  controls?: string[]
}
export interface UserEntry {
  id: number
  /** URL prefix of the files, ending in '/'. For previews, `urls` maps each file instead. */
  base: string
  files: UserFiles
  song: SongSpec
  duration?: number
  /** Preview of a package not on the server yet: package path -> blob: URL. */
  urls?: Record<string, string>
}

export const fileUrl = (entry: UserEntry, path: string) => entry.urls?.[path] ?? new URL(entry.base + path, document.baseURI).href

export function userScene(entry: UserEntry): Scene {
  const { song, id } = entry
  const cols = song.card?.cols ?? 1, rows = song.card?.rows ?? 1
  // Cover coordinates in the package; the stage works in the video frame, where the cover is at (176, 466).
  const [x, y, w, h] = song.card?.box ?? [0, 0, 728, 728]
  const box: Scene['box'] = [x + 176, y + 466, w, h]
  const hold = song.card?.hold ?? cols * rows - 1
  const scene: Scene = { id, title: song.title, bg: song.colors.paper, ink: song.colors.ink, still: hold, hold, box, cols, rows,
    urls: { card: fileUrl(entry, entry.files.card), thumb: fileUrl(entry, entry.files.thumb) } }
  if (song.loop && entry.files.loop) {
    const frames = song.loop.frames ?? song.loop.cols * song.loop.rows
    scene.loop = { first: 30, last: 30 + frames - 1, box, cols: song.loop.cols, rows: song.loop.rows }
    scene.urls!.loop = fileUrl(entry, entry.files.loop)
  }
  return scene
}

/** Control geometry plus a name -> URL map of its images, or undefined for the plain controls. */
export function userControls(entry: UserEntry): { geometry: ControlGeometry, urls: Record<string, string> } | undefined {
  const c = entry.song.controls
  if (!c) return
  const urls: Record<string, string> = {}
  for (const file of entry.files.controls ?? []) urls[file.replace(/\.\w+$/, '')] = fileUrl(entry, `controls/${file}`)
  return { urls, geometry: { ...c, files: Object.values(urls) } as ControlGeometry }
}

export function userTime(entry: UserEntry): TimeStyle | undefined { return entry.song.time }

export async function loadUserCatalog(): Promise<UserEntry[]> {
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), 6000)
  try {
    const response = await fetch(new URL('u/catalog.json', document.baseURI), { cache: 'no-cache', signal: controller.signal })
    if (!response.ok) return []
    const data = await response.json()
    return Array.isArray(data?.songs) ? data.songs.filter((e: UserEntry) => Number.isInteger(e?.id) && e.id >= USER_ID_BASE && e.song && e.files) : []
  } catch { return [] } finally { clearTimeout(timeout) }
}
