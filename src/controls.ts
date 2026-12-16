import { asset } from './assets'
// Each song in the original video has its own player skin. The progress bar
// and the previous / play / next buttons are cut out of the video by
// scripts/build_controls.py into public/controls/ (images plus manifest.json
// with their geometry); the player draws those images. Only the times are
// live text, styled from TIMES below.
//
// Geometry is in design px: the cover is 728 px wide with its top-left corner
// at (0, 0). The player converts it with 1 cqw = 7.28 design px.

export interface Box { x: number, y: number, w: number, h: number }

export interface ControlGeometry {
  /** Horizontal corrections for the looping cover, one per control sheet cell. */
  offsets?: number[]
  /** Every image file of the scene (scripts/build_controls.py), for preloading. */
  files?: string[]
  /** Centre row of the bar. */
  bar: number
  /** Line images (NN-done / NN-rest): 728 px wide, `h` tall, top at `y`. */
  strip: { y: number, h: number }
  /** Knob image (NN-knob): centre (x, y) in the video frame, image `w` x `h` with its top-left at (left, top). */
  knob: { x: number, y: number, r: number, left: number, top: number, w: number, h: number, ring?: number }
  /** Buffered stretch shown after the knob (NN-buffer, scene 37): its length in design px from the knob's edge. */
  buffer?: number
  buttons: Record<'prev' | 'play' | 'next' | 'pause', Box>
  /** Playlist / like / add icons (NN-list, NN-heart, NN-plus). Missing ones are
   *  hidden by the artwork in the video; the player draws its own there. */
  tools?: Partial<Record<ToolName, ToolIcon>>
}

export type ToolName = 'list' | 'heart' | 'plus'
export interface ToolIcon extends Box {
  /** Animated (a wobble, a glitch): NN-name-anim holds this many frames side by side. */
  frames?: number
  /** Heart only. 'fill': NN-heart-on is the icon filled in; 'tint': the icon is tinted pink. */
  tintColor?: string
  liked?: 'fill' | 'tint' | 'scribble' | 'bleed' | 'kanji' | 'vanish' | 'reveal' | 'water' | 'stripes' | 'fillin' | 'drain' | 'censor'
  // 'bleed' only: frames replayed on a like, and the cover's pan per frame (design px).
  recoil?: { from: number, sway: number[] }
  scribbleFrames?: number
  scribbleMs?: number
  // Liking also replays the scene's 30 switch frames (恋愛裁判).
  replayCover?: boolean
}

export type ControlManifest = Record<string, ControlGeometry>

/** Style of the elapsed time and the duration under the bar, by scene. */
export interface TimeStyle {
  color?: string
  /** Colour of the duration when it differs (scene 23 fades magenta to purple). */
  end?: string
  bold?: boolean
  italic?: boolean
  /** The original shows no duration (scene 38). */
  hideEnd?: boolean
  /** The original is out of focus (scene 29) or glows (21, 38). */
  blur?: boolean
  glow?: boolean
}

// Colours read from the video (frame 20 of each second). A scene left out uses its ink.
export const TIMES: Record<number, TimeStyle> = {
  0: { color: '#000' },
  1: { color: '#00888c' },
  2: { color: '#000' },
  3: { color: '#7f8b85' },
  4: { color: '#2c1f3b' },
  5: { color: '#000' },
  6: { color: '#000' },
  7: { color: '#000' },
  8: { color: '#000', bold: true },
  9: { color: '#6599ac' },
  10: { color: '#5d5944' },
  11: { color: '#251113', end: '#fff7e9' },
  12: { color: '#341308', bold: true, italic: true },
  13: { color: '#fff' },
  14: { color: '#020000' },
  15: { color: '#000', bold: true },
  16: { color: '#59202a' },
  17: { color: '#285b82' },
  18: { color: '#001600' },
  19: { color: '#4c2f45' },
  20: { color: '#5f5a5f' },
  21: { color: '#62c6ff', glow: true },
  22: { color: '#c9042e' },
  23: { color: '#f42cf8', end: '#6e1aef' },
  24: { color: '#3a1d18' },
  25: { color: '#0a0a6a' },
  26: { color: '#0f2147', bold: true },
  27: { color: '#fff', bold: true },
  28: { color: '#3d343a' },
  29: { color: '#2f2a2f', blur: true },
  30: { color: '#4d4d4d' },
  31: { color: '#2d2d2d' },
  32: { color: '#4b73a4' },
  33: { color: '#fff' },
  34: { color: '#fff' },
  35: { color: '#fff', bold: true },
  36: { color: '#000', bold: true },
  37: { color: '#002633' },
  38: { color: '#22e7ff', hideEnd: true, glow: true },
}

// Submitted songs register their control images by name (src/usersongs.ts).
const userControlUrls = new Map<number, Record<string, string>>()
export function registerControls(id: number, urls: Record<string, string>) { userControlUrls.set(id, urls) }

// Scenes whose heart is drawn liked in the original video (checked frame by frame against
// the 'liked' effects). While the MV plays, the heart shows the video's state; the
// listener's own likes are unchanged.
export const MV_LIKED = new Set([4, 5, 8, 12, 15, 19, 21, 30, 32, 34, 35, 36, 38])

export function controlFile(id: number, name: string) {
  const user = userControlUrls.get(id)
  if (user) return user[name] ?? ''
  if (name === 'heart-kokoro.svg') return asset('controls/27-heart-kokoro.svg')
  // Absolute: these URLs also go into CSS custom properties (url(...) in --on, --fill …), which a
  // built stylesheet would otherwise resolve against /assets/ instead of the page.
  return new URL(asset(`controls/${String(id).padStart(2, '0')}-${name}.webp`), document.baseURI).href
}

export async function loadControls(): Promise<ControlManifest> {
  const response = await fetch(asset('controls/manifest.json'))
  return response.ok ? response.json() : {}
}

/** Design px to a CSS length in the player (1 cqw = 7.28 design px). */
export const cq = (px: number) => `${(px / 7.28).toFixed(3)}cqw`
