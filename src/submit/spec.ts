// The song package (投稿资源包) format, shared by the submit page (src/submit), the review
// page and the server (server/server.ts): one place decides what a package may contain.
// Spec for people: docs/SUBMIT.md. Keep the two in step.
//
// A package is a folder (or a .zip of it) with song.json and the files it names by
// convention; geometry is in the design space of the original video (1080×1920, the
// cover square at [176, 466], 728 px wide), like public/controls/manifest.json.

export const SPEC_VERSION = 1

/** Upload limits in bytes. The server can lower or raise them (MIKU_MAX_* environment). */
export const LIMITS = {
  package: 500 * 2 ** 20,
  audio: 300 * 2 ** 20,
  card: 80 * 2 ** 20,
  loop: 80 * 2 ** 20,
  thumb: 4 * 2 ** 20,
  control: 8 * 2 ** 20,
  lyrics: 4 * 2 ** 20,
  json: 256 * 2 ** 10,
  controls: 48,
  /** Atlas side in pixels: phones and older GPUs cannot hold larger textures. */
  atlasSide: 4096,
  thumbSide: 512,
  controlSide: 2048,
  /** The switch animation: frames played once at 30 fps. */
  cardFrames: 30,
  loopFrames: 120,
  lyricLines: 3000,
}

/** Like (点赞) effects a package may use. Each one is drawn by the player's own CSS, from
 *  the package's images; packages cannot bring code. Values: files the effect needs. */
export const LIKE_EFFECTS = {
  fill: ['heart', 'heart-on'],
  tint: ['heart'],
  reveal: ['heart-off', 'heart'],
  fillin: ['heart-off', 'heart'],
  water: ['heart', 'heart-fill'],
  drain: ['heart', 'heart-blood', 'heart-dots'],
  censor: ['heart'],
  stripes: ['heart-off-anim', 'heart-anim'],
  scribble: ['heart-scribble'],
} as const
export type LikeEffect = keyof typeof LIKE_EFFECTS
export const LIKE_LABELS: Record<LikeEffect | 'none', string> = {
  none: '无（只有轻微弹跳）', fill: '换图（未点赞图 → 点赞图）', tint: '染色（按图形染成粉色或指定颜色）',
  reveal: '淡出（点赞后未点赞图淡出）', fillin: '填充（轮廓 → 淡入实心）', water: '注水（水面从下往上涨满）',
  drain: '吸干（颜色从上往下被吸走）', censor: '揭开（遮挡方块淡出）', stripes: '条纹（淡入循环动画）', scribble: '手绘（逐帧画出，序列帧）',
}

export interface Box { x: number, y: number, w: number, h: number }
export interface ToolSpec extends Box { frames?: number, liked?: LikeEffect, tintColor?: string, scribbleFrames?: number, scribbleMs?: number }
export interface ControlsSpec {
  bar: number
  strip: { y: number, h: number }
  knob: { x: number, y: number, r: number, left: number, top: number, w: number, h: number }
  buffer?: number
  buttons: Record<'prev' | 'play' | 'pause' | 'next', Box>
  tools?: Partial<Record<'list' | 'heart' | 'plus', ToolSpec>>
}
export interface TimeSpec { color?: string, end?: string, bold?: boolean, italic?: boolean, glow?: boolean, blur?: boolean, hideEnd?: boolean }
export interface SongSpec {
  spec: 1
  title: string
  title_zh?: string
  composer: string[]
  singer?: string[]
  colors: { paper: string, ink: string }
  /** card.* image: cols × rows frames, played once at 30 fps on a song switch, then `hold`. */
  card?: { cols?: number, rows?: number, hold?: number, box?: [number, number, number, number] }
  // card.box and controls are in cover coordinates: the cover square is [0, 0]–[728, 728].
  /** loop.* image: frames looping after the switch animation. */
  loop?: { cols: number, rows: number, frames?: number }
  lyric_offset?: number
  time?: TimeSpec
  controls?: ControlsSpec
  /** Shown to reviewers only. */
  note?: string
}

// ---------- files ----------

export type FileKind = 'json' | 'audio' | 'card' | 'thumb' | 'loop' | 'lyrics' | 'lrc' | 'control'
export const AUDIO_EXT = ['mp3', 'm4a', 'aac', 'ogg', 'opus', 'flac', 'wav']
const IMAGE_EXT = ['webp', 'png', 'jpg', 'jpeg']
const RULES: [RegExp, FileKind][] = [
  [/^song\.json$/, 'json'],
  [new RegExp(`^audio\\.(${AUDIO_EXT.join('|')})$`), 'audio'],
  [new RegExp(`^card\\.(${IMAGE_EXT.join('|')})$`), 'card'],
  [new RegExp(`^thumb\\.(${IMAGE_EXT.join('|')})$`), 'thumb'],
  [new RegExp(`^loop\\.(${IMAGE_EXT.join('|')})$`), 'loop'],
  [/^lyrics\.json$/, 'lyrics'],
  [/^(lyrics|translation)\.lrc$/, 'lrc'],
  [/^controls\/[a-z0-9]+(-[a-z0-9]+)*\.(webp|png)$/, 'control'],
]
/** The kind of a package path, or undefined when it is not allowed. */
export function fileKind(path: string): FileKind | undefined {
  return RULES.find(([pattern]) => pattern.test(path))?.[1]
}
export const controlName = (path: string) => path.replace(/^controls\//, '').replace(/\.\w+$/, '')

/** Package paths as found in a zip or folder: lower-case extensions, the common top folder
 *  and system junk (__MACOSX, .DS_Store) dropped. Returns [original, normalized] pairs. */
export function normalizePaths(paths: string[]): [string, string][] {
  const clean = paths.map(p => p.replace(/\\/g, '/').replace(/^\/+/, ''))
    .filter(p => p && !p.endsWith('/') && !/(^|\/)(__MACOSX|\.DS_Store|Thumbs\.db|\._)/.test(p))
  const tops = new Set(clean.map(p => p.includes('/') ? p.split('/')[0] : ''))
  const strip = tops.size === 1 && !tops.has('') && !clean.some(p => p.split('/')[0] === 'controls') ? [...tops][0] + '/' : ''
  return clean.map(p => [p, p.slice(strip.length).replace(/\.([A-Za-z0-9]+)$/, (_, ext: string) => '.' + ext.toLowerCase())])
}

// ---------- sniffing ----------

export type Sniffed = { type: 'png' | 'webp' | 'jpeg', width: number, height: number } | { type: 'audio', format: string } | { type: 'unknown' }
const ascii = (b: Uint8Array, at: number, n: number) => String.fromCharCode(...b.subarray(at, at + n))
/** Type (and image size) from a file's first bytes; 64 KB are enough. */
export function sniff(b: Uint8Array): Sniffed {
  const u16 = (at: number) => b[at] << 8 | b[at + 1]
  const le16 = (at: number) => b[at] | b[at + 1] << 8
  const le24 = (at: number) => b[at] | b[at + 1] << 8 | b[at + 2] << 16
  const u32 = (at: number) => (b[at] << 24 | b[at + 1] << 16 | b[at + 2] << 8 | b[at + 3]) >>> 0
  if (b.length >= 24 && b[0] === 0x89 && ascii(b, 1, 3) === 'PNG') return { type: 'png', width: u32(16), height: u32(20) }
  if (b.length >= 30 && ascii(b, 0, 4) === 'RIFF' && ascii(b, 8, 4) === 'WEBP') {
    const chunk = ascii(b, 12, 4)
    if (chunk === 'VP8X') return { type: 'webp', width: le24(24) + 1, height: le24(27) + 1 }
    if (chunk === 'VP8L') { const v = b[21] | b[22] << 8 | b[23] << 16 | b[24] << 24; return { type: 'webp', width: (v & 0x3fff) + 1, height: (v >> 14 & 0x3fff) + 1 } }
    if (chunk === 'VP8 ') return { type: 'webp', width: le16(26) & 0x3fff, height: le16(28) & 0x3fff }
  }
  if (b.length > 4 && b[0] === 0xff && b[1] === 0xd8) {
    let at = 2
    while (at + 9 < b.length) {
      if (b[at] !== 0xff) { at++; continue }
      const marker = b[at + 1]
      if (marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker)) return { type: 'jpeg', width: u16(at + 7), height: u16(at + 5) }
      at += 2 + u16(at + 2)
    }
    return { type: 'unknown' }
  }
  if (b.length >= 12 && ascii(b, 0, 4) === 'RIFF' && ascii(b, 8, 4) === 'WAVE') return { type: 'audio', format: 'wav' }
  if (ascii(b, 0, 4) === 'fLaC') return { type: 'audio', format: 'flac' }
  if (ascii(b, 0, 4) === 'OggS') return { type: 'audio', format: 'ogg' }
  if (b.length >= 12 && ascii(b, 4, 4) === 'ftyp') return { type: 'audio', format: 'm4a' }
  if (ascii(b, 0, 3) === 'ID3') return { type: 'audio', format: 'mp3' }
  if (b.length > 2 && b[0] === 0xff && (b[1] & 0xe0) === 0xe0) return { type: 'audio', format: (b[1] & 0x06) === 0 ? 'aac' : 'mp3' }
  return { type: 'unknown' }
}
const SNIFF_OF: Record<string, string> = { png: 'png', webp: 'webp', jpg: 'jpeg', jpeg: 'jpeg' }
const AUDIO_OF: Record<string, string[]> = { mp3: ['mp3'], aac: ['aac', 'mp3'], m4a: ['m4a'], ogg: ['ogg'], opus: ['ogg'], flac: ['flac'], wav: ['wav'] }

// ---------- checking ----------

export interface PackageFile { path: string, size: number, head: Uint8Array }
export interface Checked { spec?: SongSpec, errors: string[], warnings: string[], files: string[] }

const isHex = (v: unknown) => typeof v === 'string' && /^#[0-9a-fA-F]{6}$/.test(v)
const isNum = (v: unknown, lo: number, hi: number) => typeof v === 'number' && Number.isFinite(v) && v >= lo && v <= hi
const isInt = (v: unknown, lo: number, hi: number) => Number.isInteger(v) && isNum(v, lo, hi)
const text = (v: unknown, max: number) => typeof v === 'string' && v.trim().length > 0 && v.length <= max && !/[\u0000-\u001f]/.test(v)
const mb = (n: number) => `${Math.round(n / 2 ** 20)} MB`

/** Required control images for a spec's controls (names without extension). */
export function requiredControls(controls?: ControlsSpec): string[] {
  if (!controls) return []
  const need = ['rest', 'done', 'knob', 'prev', 'play', 'pause', 'next']
  if (controls.buffer) need.push('buffer')
  for (const [name, tool] of Object.entries(controls.tools ?? {}) as [string, ToolSpec][]) {
    if (!tool) continue
    const base = name + (tool.frames ? '-anim' : '')
    if (name !== 'heart' || !tool.liked) { need.push(base); continue }
    const files: readonly string[] = LIKE_EFFECTS[tool.liked]
    // The effect's own images; 'fill' with an animated heart uses heart-anim / heart-anim-on.
    need.push(...files.map(f => tool.frames && f.startsWith('heart') && !f.includes('anim') && ['heart', 'heart-on'].includes(f) ? f.replace('heart', 'heart-anim') : f))
  }
  return [...new Set(need)]
}

/** Checks song.json against the files of the package. `limits` defaults to LIMITS. */
export function checkPackage(raw: unknown, files: PackageFile[], limits = LIMITS): Checked {
  const errors: string[] = [], warnings: string[] = []
  const fail = (m: string) => { errors.push(m) }
  const byKind = (kind: FileKind) => files.filter(f => fileKind(f.path) === kind)
  let total = 0
  for (const f of files) {
    total += f.size
    const kind = fileKind(f.path)
    if (!kind) { fail(`不允许的文件：${f.path}（文件名见规范）`); continue }
    const limit = { json: limits.json, audio: limits.audio, card: limits.card, loop: limits.loop, thumb: limits.thumb, control: limits.control, lyrics: limits.lyrics, lrc: limits.lyrics }[kind]
    if (f.size > limit) fail(`${f.path} 太大（${mb(f.size)}，上限 ${mb(limit)}）`)
    if (f.size === 0) fail(`${f.path} 是空文件`)
    const ext = f.path.split('.').pop()!
    const s = sniff(f.head)
    if (kind === 'audio') {
      if (s.type !== 'audio' || !AUDIO_OF[ext].includes(s.format)) fail(`${f.path} 不是有效的 ${ext} 音频`)
    } else if (kind === 'card' || kind === 'loop' || kind === 'thumb' || kind === 'control') {
      if (s.type !== SNIFF_OF[ext]) fail(`${f.path} 的内容和扩展名不符（应为 ${ext} 图片）`)
      else if ('width' in s) {
        const side = kind === 'thumb' ? limits.thumbSide : kind === 'control' ? limits.controlSide : limits.atlasSide
        if (s.width > side || s.height > side) fail(`${f.path} 尺寸 ${s.width}×${s.height} 超过 ${side}×${side}`)
        if (!s.width || !s.height) fail(`${f.path} 尺寸无效`)
      }
    }
  }
  if (total > limits.package) fail(`资源包总大小 ${mb(total)} 超过上限 ${mb(limits.package)}`)
  for (const kind of ['json', 'audio', 'card', 'thumb', 'loop'] as FileKind[]) if (byKind(kind).length > 1) fail(`只能有一个 ${kind} 文件：${byKind(kind).map(f => f.path).join('、')}`)
  if (byKind('control').length > limits.controls) fail(`控件图最多 ${limits.controls} 个`)
  if (!byKind('json').length) fail('缺少 song.json')
  if (!byKind('audio').length) fail('缺少音频 audio.mp3（或 m4a / flac / wav / ogg / opus / aac）')
  if (!byKind('card').length) fail('缺少卡片图 card.webp（或 png / jpg）')
  if (!byKind('thumb').length) fail('缺少缩略图 thumb.webp（投稿页会自动生成）')

  const s = raw as SongSpec
  if (!s || typeof s !== 'object' || Array.isArray(s)) { fail('song.json 不是一个 JSON 对象'); return { errors, warnings, files: files.map(f => f.path) } }
  if (s.spec !== SPEC_VERSION) fail(`song.json 的 spec 应为 ${SPEC_VERSION}`)
  if (!text(s.title, 120)) fail('title（歌名）必填，最多 120 字')
  if (s.title_zh !== undefined && !text(s.title_zh, 120)) fail('title_zh（中文名）最多 120 字')
  const names = (v: unknown) => Array.isArray(v) && v.length <= 12 && v.every(n => text(n, 60))
  if (!names(s.composer) || !s.composer.length) fail('composer（作曲/P 主）必填：字符串数组，每项最多 60 字')
  if (s.singer !== undefined && !names(s.singer)) fail('singer（演唱）应为字符串数组，每项最多 60 字')
  if (!s.colors || !isHex(s.colors.paper) || !isHex(s.colors.ink)) fail('colors.paper / colors.ink 必填，格式 #rrggbb')
  if (s.note !== undefined && (typeof s.note !== 'string' || s.note.length > 1000)) fail('note 最多 1000 字')
  if (s.lyric_offset !== undefined && !isNum(s.lyric_offset, -600, 600)) fail('lyric_offset 应为 -600 到 600 之间的秒数')

  const card = s.card ?? {}
  const cols = card.cols ?? 1, rows = card.rows ?? 1
  if (!isInt(cols, 1, 30) || !isInt(rows, 1, 30) || cols * rows > limits.cardFrames) fail(`card.cols × card.rows 最多 ${limits.cardFrames} 帧`)
  else if (card.hold !== undefined && !isInt(card.hold, 0, cols * rows - 1)) fail(`card.hold 应为 0 到 ${cols * rows - 1} 的帧号`)
  const box = card.box ?? [0, 0, 728, 728]
  if (!Array.isArray(box) || box.length !== 4 || !box.every((v, i) => isNum(v, i < 2 ? -700 : 1, i < 2 ? 1400 : 2000))) fail('card.box 应为 [x, y, w, h]（封面坐标，封面是 [0, 0, 728, 728]）')
  const cardFile = byKind('card')[0]
  const cardSize = cardFile && sniff(cardFile.head)
  if (cardSize && 'width' in cardSize && Array.isArray(box) && box.length === 4 && isInt(cols, 1, 30) && isInt(rows, 1, 30)) {
    if (cardSize.width % cols || cardSize.height % rows) fail(`card 图 ${cardSize.width}×${cardSize.height} 不能被 ${cols} 列 × ${rows} 行整除`)
    const cell = (cardSize.width / cols) / (cardSize.height / rows), want = box[2] / box[3]
    if (Math.abs(cell / want - 1) > .03) fail(`card 每帧比例 ${(cell).toFixed(3)} 和 card.box 的宽高比 ${want.toFixed(3)} 不一致`)
    if (cardSize.width / cols < 360) warnings.push(`card 每帧只有 ${cardSize.width / cols} px 宽，建议 728 px 或以上`)
  }
  if (s.loop !== undefined) {
    const l = s.loop
    if (!l || !isInt(l.cols, 1, 60) || !isInt(l.rows, 1, 60) || l.cols * l.rows > limits.loopFrames) fail(`loop.cols × loop.rows 最多 ${limits.loopFrames} 帧`)
    else if (l.frames !== undefined && !isInt(l.frames, 2, l.cols * l.rows)) fail('loop.frames 应在 2 到 cols × rows 之间')
    const loopFile = byKind('loop')[0], size = loopFile && sniff(loopFile.head)
    if (!loopFile) fail('song.json 有 loop，但缺少 loop.webp')
    else if (size && 'width' in size && l && isInt(l.cols, 1, 60) && isInt(l.rows, 1, 60) && (size.width % l.cols || size.height % l.rows)) fail(`loop 图不能被 ${l.cols} 列 × ${l.rows} 行整除`)
  } else if (byKind('loop').length) warnings.push('有 loop 图但 song.json 没有 loop 字段，它不会被使用')

  if (s.time !== undefined) {
    const t = s.time
    if (!t || typeof t !== 'object') fail('time 应为对象')
    else {
      for (const key of ['color', 'end'] as const) if (t[key] !== undefined && !isHex(t[key])) fail(`time.${key} 格式 #rrggbb`)
      for (const key of ['bold', 'italic', 'glow', 'blur', 'hideEnd'] as const) if (t[key] !== undefined && typeof t[key] !== 'boolean') fail(`time.${key} 应为 true / false`)
    }
  }

  const controls = byKind('control').map(f => controlName(f.path))
  if (s.controls !== undefined) {
    const c = s.controls
    const box = (b: unknown, where: string) => {
      const v = b as Box
      if (!v || !isNum(v.x, -400, 1500) || !isNum(v.y, -400, 2400) || !isNum(v.w, 1, 1080) || !isNum(v.h, 1, 1080)) fail(`${where} 应为 {x, y, w, h}（设计坐标）`)
    }
    if (!c || typeof c !== 'object') fail('controls 应为对象')
    else {
      if (!isNum(c.bar, -400, 2400)) fail('controls.bar 应为进度条中线的 y')
      if (!c.strip || !isNum(c.strip.y, -400, 2400) || !isNum(c.strip.h, 1, 400)) fail('controls.strip 应为 {y, h}')
      const k = c.knob
      if (!k || !['x', 'y', 'left', 'top'].every(key => isNum(k[key as keyof typeof k], -400, 2400)) || !isNum(k.r, 0, 200) || !isNum(k.w, 1, 400) || !isNum(k.h, 1, 400)) fail('controls.knob 应为 {x, y, r, left, top, w, h}')
      if (c.buffer !== undefined && !isNum(c.buffer, 0, 728)) fail('controls.buffer 应为 0 到 728')
      if (!c.buttons) fail('controls.buttons 必填')
      else for (const name of ['prev', 'play', 'pause', 'next'] as const) box(c.buttons[name], `controls.buttons.${name}`)
      for (const [name, tool] of Object.entries(c.tools ?? {}) as [string, ToolSpec][]) {
        if (!['list', 'heart', 'plus'].includes(name)) { fail(`controls.tools 只能有 list / heart / plus，没有 ${name}`); continue }
        box(tool, `controls.tools.${name}`)
        if (tool.frames !== undefined && !isInt(tool.frames, 2, 120)) fail(`controls.tools.${name}.frames 应为 2 到 120`)
        if (name !== 'heart' && (tool.liked || tool.scribbleFrames)) fail(`只有 heart 可以设置点赞特效`)
        if (tool.liked !== undefined && !(tool.liked in LIKE_EFFECTS)) fail(`不支持的点赞特效 ${tool.liked}，可选：${Object.keys(LIKE_EFFECTS).join(' / ')}`)
        if (tool.liked === 'stripes' && !tool.frames) fail('stripes 特效需要 frames（heart-anim 的帧数）')
        if (tool.liked === 'scribble' && !isInt(tool.scribbleFrames, 2, 120)) fail('scribble 特效需要 scribbleFrames（2 到 120）')
        if (tool.scribbleMs !== undefined && !isInt(tool.scribbleMs, 200, 6000)) fail('scribbleMs 应为 200 到 6000 毫秒')
        if (tool.tintColor !== undefined && !isHex(tool.tintColor)) fail('tintColor 格式 #rrggbb')
      }
      if (!errors.length) {
        const missing = requiredControls(c).filter(name => !controls.includes(name))
        if (missing.length) fail(`缺少控件图：${missing.map(n => `controls/${n}.webp`).join('、')}`)
      }
    }
  } else if (controls.length) warnings.push('有 controls/ 图片但 song.json 没有 controls 字段，将使用默认控件')
  if (!byKind('lyrics').length && !byKind('lrc').length) warnings.push('没有歌词')
  return { spec: errors.length ? undefined : s, errors, warnings, files: files.map(f => f.path) }
}

// ---------- lyrics ----------

export interface LyricLine { t: number, text: string, tr?: string }
const STAMP = /\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]/g
function lrcEntries(source: string) {
  const out: { t: number, text: string }[] = []
  for (const line of source.replace(/^\uFEFF/, '').split(/\r?\n/)) {
    const stamps = [...line.matchAll(STAMP)]
    if (!stamps.length) continue
    const body = line.replace(STAMP, '').trim()
    for (const [, m, s, f] of stamps) out.push({ t: +m * 60 + +s + (f ? +f / 10 ** f.length : 0), text: body })
  }
  return out.sort((a, b) => a.t - b.t)
}
/** LRC to the player's lines. Two lines with the same time: the second is the
 *  translation (the usual bilingual LRC); `translation` is a separate LRC matched by time. */
export function parseLrc(source: string, translation?: string): LyricLine[] {
  const lines: LyricLine[] = []
  for (const { t, text } of lrcEntries(source)) {
    const last = lines[lines.length - 1]
    if (last && Math.abs(last.t - t) < .005) { if (text && last.tr === undefined) last.tr = text; continue }
    if (text) lines.push({ t: Math.round(t * 1000) / 1000, text })
  }
  if (translation) {
    const tr = lrcEntries(translation)
    for (const line of lines) {
      const hit = tr.find(e => Math.abs(e.t - line.t) < .05 && e.text)
      if (hit) line.tr = hit.text
    }
  }
  return lines
}
/** Checks a lyrics.json body ({lines: [{t, text, tr?}]}); returns an error or ''. */
export function checkLyrics(data: unknown, limits = LIMITS): string {
  const lines = (data as { lines?: unknown })?.lines
  if (!Array.isArray(lines)) return 'lyrics.json 应为 {"lines": [{"t": 秒, "text": "…", "tr": "翻译"}]}'
  if (lines.length > limits.lyricLines) return `歌词最多 ${limits.lyricLines} 行`
  for (const [i, line] of lines.entries()) {
    if (!line || !isNum(line.t, 0, 36000) || typeof line.text !== 'string' || line.text.length > 500
      || (line.tr !== undefined && (typeof line.tr !== 'string' || line.tr.length > 500))) return `歌词第 ${i + 1} 行格式不对`
    if (i && line.t < lines[i - 1].t) return `歌词第 ${i + 1} 行的时间早于上一行`
  }
  return ''
}
