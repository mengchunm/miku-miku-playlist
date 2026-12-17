<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { ChevronDown, ChevronsLeft, Code, Download, Share, SquarePlus, EllipsisVertical, Eye, EyeOff, FolderOpen, Heart, ListMusic, Maximize, Minimize, Pause, Plus, X, Play, Music2 } from 'lucide-vue-next'
import { cardPan } from './cardPan'
import { createAtlasWarmer, limitedLink } from './atlasWarmer'
import { createFader } from './fade'
import { atlasRequested, createStage, fetchAtlas, setIntroRunning, geometry as stageGeometry, holdFrame, loadScenes, sceneFile, stageWidth, warmStage, type Scene, type Stage } from './stage'
import { onLayoutChange, onResumeIntroChange, onTitleLangChange, readLayout, readResumeIntro, readTitleLang, type Layout } from './layout'
import LyricsList, { type LyricHead, type LyricLine } from './LyricsList.vue'
import Hibikase from './Hibikase.vue'
import BackgroundEffects from './BackgroundEffects.vue'
import MeltLights from './MeltLights.vue'
import BlossomHeart from './BlossomHeart.vue'
import { bufferedAhead, keepWarm, preloadImages, setBusy, warmAudio, whenIdle } from './preload'
import { hasPack, hasSkin, warmSkins } from './mvSkins'
import { asset } from './assets'
import { canPrompt, ios, promptInstall, standalone } from './install'
import { MV_LIKED, TIMES, controlFile, cq, loadControls, registerControls, type Box, type ControlManifest, type ToolName } from './controls'
import { fileUrl, loadUserCatalog, userControls, userScene, USER_ID_BASE, type UserEntry } from './usersongs'

const audio = ref<HTMLAudioElement>()
const canvas = ref<HTMLCanvasElement>()
const files = ref<HTMLInputElement>()
const listBox = ref<HTMLElement>()
const panel = ref<'more' | 'share' | ''>('')
// 专注歌词 (top-left button, songs mode): desktop shrinks the card to the side and makes
// the lyrics column the main area; phones open the full-screen lyrics.
const focus = ref(false), loaded = ref(false)
const notice = ref('')
let timer = 0
function message(text: string) {
  notice.value = text
  clearTimeout(timer)
  timer = window.setTimeout(() => notice.value = '', 2600)
}
// ?embed=1 is the live preview inside admin.html: no sidebar, no Media Session,
// preferences are read but never written, and the scene is picked by postMessage.
const embed = new URLSearchParams(location.search).get('embed') === '1'
function store(key: string, value: string) {
  if (embed) return
  try { localStorage.setItem(key, value) } catch { /* session only */ }
}
function stored(key: string) {
  try { return localStorage.getItem(key) } catch { return null /* private browsing */ }
}
// The global layout is edited in admin.html (src/layout.ts); a storage event applies its changes here.
const layout = reactive<Layout>(readLayout())
// Desktop layout (`wide`): playlist sidebar on the left, lyrics column on the right.
// It is used from 1000 px wide on any screen, and from 640 px on screens driven by
// a mouse or trackpad, so a smaller desktop browser window still counts as desktop.
// Touch screens below 1000 px and windows under 420 px tall get the phone layout:
// sidebar drawer and a single lyric line.
// `roomy` (>= 1100 px): the open sidebar takes its own column. Narrower desktop
// windows keep the lyrics column and float the sidebar over the player instead,
// closed by default.
const wideQuery = matchMedia('(min-width: 1000px), (hover: hover) and (pointer: fine) and (min-width: 640px)')
const shortQuery = matchMedia('(max-height: 419px)')
const roomyQuery = matchMedia('(min-width: 1100px)')
const wide = ref(false), roomy = ref(false)
function measure() {
  wide.value = wideQuery.matches && !shortQuery.matches
  roomy.value = wide.value && roomyQuery.matches
}
measure()
// The user's choice is remembered for roomy windows only; elsewhere the sidebar starts closed.
const sidebarKey = 'miku-sidebar'
const sidebarDefault = () => !embed && roomy.value && stored(sidebarKey) !== 'closed'
const sidebarOpen = ref(sidebarDefault())
// Playlist thumbnails load once the list has been shown: in the closed phone
// drawer (just off-screen, so lazy loading still fetched them) 39 thumbnails
// competed with the first card's poster and atlas.
const listSeen = ref(sidebarOpen.value)
watch(sidebarOpen, open => { if (open) listSeen.value = true })
watch([wide, roomy], () => { sidebarOpen.value = sidebarDefault() })
function toggleSidebar() {
  if (embed) return
  // From 隐藏界面 the list button brings the interface back with the list open.
  if (clean.value) { clean.value = false; sidebarOpen.value = true; return }
  sidebarOpen.value = !sidebarOpen.value
  panel.value = ''
  if (roomy.value) store(sidebarKey, sidebarOpen.value ? 'open' : 'closed')
}
// MV mode plays playlist.m4a against the 39-second MV; songs mode plays one
// song per scene from public/songs.json.
type Mode = 'mv' | 'songs'
const modeKey = 'miku-mode'
// Songs mode by default (lyrics and likes live there); a stored choice wins.
const mode = ref<Mode>(stored(modeKey) === 'mv' ? 'mv' : 'songs')

// `src` is null for songs whose audio was not downloaded. `scene` is the scene
// shown while the track plays in songs mode.
// `title` is the Japanese name; `titleZh` the Chinese one, shown when admin.html sets 日文 + 中文.
// `credits` (submitted songs): the 作曲 / 演唱 rows above the lyrics, given by the package.
interface Track { key: string, title: string, titleZh?: string, artist: string, src: string | null, scene: number, duration?: number, lyrics?: string | null, lyricOffset?: number, liked: boolean, credits?: [string, string][] }
// One entry of public/songs.json, written by scripts/fetch_songs.py; `lyrics` by scripts/fetch_lyrics.py.
interface SongEntry { scene: number, title: string, title_ja?: string, title_zh?: string, artist: string, duration: number, file: string | null, lyrics?: string | null, lyric_offset?: number }
// The project on GitHub (MIT), linked from the settings sheet and the submit page.
const REPO = 'https://github.com/mengchunm/miku-miku-playlist'
const mvTrack = reactive<Track>({ key: 'mv', title: 'Miku Miku Playlist v3.9', artist: '', src: asset('playlist.m4a'), scene: 0, liked: false })
const catalog = reactive<Track[]>([])
const titleLang = ref(readTitleLang())
// Admin setting (off by default): pause → play replays the card's intro.
let resumeIntro = readResumeIntro()
// The Chinese name when it is shown and differs from the Japanese one.
// Playlist titles stay on one line; hovering a row scrolls a title that does not fit.
function marquee(event: Event) {
  const title = (event.target as HTMLElement).closest('.item')?.querySelector<HTMLElement>('.title')
  if (!title) return
  const over = title.scrollWidth - title.clientWidth
  title.style.setProperty('--shift', over > 1 ? `-${over + 4}px` : '0px')
  title.style.setProperty('--marquee', `${Math.max(2.5, over / 25)}s`)
  title.classList.toggle('overflowing', over > 1)
}
function zh(item: Track) { return titleLang.value === 'ja-zh' && item.titleZh && item.titleZh !== item.title ? item.titleZh : '' }
function fullTitle(item: Track) { return zh(item) ? `${item.title}（${zh(item)}）` : item.title }
// Lookups by scene id: the playlist calls them for every row on every render.
const songByScene = computed(() => new Map(catalog.map(item => [item.scene, item])))
function songOf(scene: number) { return songByScene.value.get(scene) }
// Imported local files; they belong to both queues and are bound to the scene shown when imported.
const imported = reactive<Track[]>([])
const queue = computed(() => mode.value === 'mv' ? [mvTrack, ...imported] : [...catalog, ...imported])
const track = ref<Track>(mvTrack)

// Likes (the heart). Songs from songs.json are remembered in localStorage by scene
// number; likes of imported files last for the session. In MV mode the heart likes
// the song of the scene on screen.
const likedKey = 'miku-liked'
const likedScenes = new Set<number>((() => {
  try { const v = JSON.parse(stored(likedKey) || '[]'); return Array.isArray(v) ? v.filter(Number.isInteger) : [] } catch { return [] }
})())
watch(() => catalog.filter(item => item.liked).map(item => item.scene).join(','), list => {
  if (!catalog.length) return
  const ids = list ? list.split(',').map(Number) : []
  // Submitted tracks can still be loading, or unavailable offline.
  for (const id of likedScenes) if (id >= USER_ID_BASE && !songOf(id)) ids.push(id)
  store(likedKey, JSON.stringify(ids))
})
const likedTracks = computed(() => [...catalog, ...imported].filter(item => item.liked && item.src))
// Set by the 已点赞的歌曲 entry: previous / next / auto-advance stay within the liked
// songs. Picking any song from the list returns to the whole list.
const likedOnly = ref(false)
const playOrder = computed(() => mode.value === 'songs' && likedOnly.value ? likedTracks.value : queue.value)
const time = ref(0), duration = ref(39), playing = ref(false)
// Play order. Songs mode: 'list' loops the list, 'one' repeats the song, 'shuffle'
// picks a random playable song (上一首 goes back through the shuffle history).
// MV mode: mvLoop repeats the 39-second MV (or the imported track).
type Order = 'list' | 'one' | 'shuffle'
const orderKey = 'miku-order'
const orders: [Order, string][] = [['list', '列表循环'], ['one', '单曲循环'], ['shuffle', '随机播放']]
const order = ref<Order>(orders.map(([value]) => value).find(value => value === stored(orderKey)) ?? 'list')
watch(order, value => store(orderKey, value))
const mvLoop = ref(true)
const repeat = computed(() => mode.value === 'mv' ? mvLoop.value : order.value === 'one')
let shuffleHistory: Track[] = []
// The next random song is picked ahead of time so it can be preloaded.
let shuffleNext: Track | undefined
function shuffled() {
  const list = playOrder.value.filter(item => item.src && item !== track.value)
  const pick = shuffleNext && list.includes(shuffleNext) ? shuffleNext : list[Math.floor(Math.random() * list.length)]
  shuffleNext = undefined
  return pick
}
// The song 下一首 / auto-advance will play (songs mode), for preloading.
function upcomingTrack(): Track | undefined {
  if (mode.value !== 'songs') return
  if (order.value === 'shuffle') {
    const list = playOrder.value.filter(item => item.src && item !== track.value)
    if (!shuffleNext || !list.includes(shuffleNext)) shuffleNext = list[Math.floor(Math.random() * list.length)]
    return shuffleNext
  }
  return neighbor(1, true)
}
async function loadSongs(resumeUser: boolean) {
  const response = await fetch(asset('songs.json'))
  if (!response.ok) throw new Error(`songs ${response.status}`)
  const list: SongEntry[] = await response.json()
  catalog.push(...list.map(song => ({ key: `song-${song.scene}`, title: song.title_ja || song.title, titleZh: song.title_zh, artist: song.artist,
    src: song.file && asset(song.file), scene: song.scene, duration: song.duration,
    lyrics: song.lyrics && asset(song.lyrics), lyricOffset: song.lyric_offset ?? 0, liked: likedScenes.has(song.scene) })))
  if (embed) return
  // Only restoring a submission needs the optional catalogue on the startup path.
  const users = loadUserCatalog().then(entries => {
    if (disposed) return
    for (const entry of entries) {
      try { addUserSong(entry) } catch { /* one malformed submission must not block the built-in list */ }
    }
  })
  if (resumeUser) await users
}
// A submitted song (src/usersongs.ts): its scene, controls and time style join the player's
// tables under its own id, and it is listed after the video's songs. Returns its track.
function addUserSong(entry: UserEntry) {
  const scene = userScene(entry), skin = userControls(entry), song = entry.song
  extraScenes.value = [...extraScenes.value.filter(s => s.id !== entry.id), scene]
  if (skin) {
    registerControls(entry.id, skin.urls)
    controlSet.value = { ...controlSet.value, [entry.id]: skin.geometry }
  }
  if (song.time) TIMES[entry.id] = song.time
  const credits: [string, string][] = [['作曲', song.composer.join(' / ')]]
  if (song.singer?.length) credits.push(['演唱', song.singer.join(' / ')])
  const item: Track = { key: `user-${entry.id}`, title: song.title, titleZh: song.title_zh, artist: [...song.composer, ...song.singer ?? []].join(', '),
    src: fileUrl(entry, entry.files.audio), scene: entry.id, duration: entry.duration, lyrics: entry.files.lyrics ? fileUrl(entry, entry.files.lyrics) : null,
    lyricOffset: song.lyric_offset ?? 0, liked: likedScenes.has(entry.id), credits }
  const at = catalog.findIndex(t => t.scene === entry.id)
  if (at >= 0) catalog.splice(at, 1, item)
  else catalog.push(item)
  return item
}

// Synced lyrics (public/lyrics/NN.json), songs mode only: a column right of the
// player on desktop; on phones one line below the controls that opens a full-screen list.
// lyricMode: 'both' = original + Chinese translation, 'main' = original only,
// 'tr' = translation only (lines without one show the original).
type LyricMode = 'both' | 'main' | 'tr' | 'off'
const lyricKey = 'miku-lyrics'
const lyricModes: LyricMode[] = ['both', 'main', 'tr', 'off']
const lyricLabels: Record<LyricMode, string> = { both: '双语', main: '仅原文', tr: '仅翻译', off: '关闭' }
const lyricMode = ref<LyricMode>(lyricModes.find(item => item === stored(lyricKey)) ?? 'both')
watch(lyricMode, value => store(lyricKey, value))
const lyrics = ref<LyricLine[]>([])
const lyricsLoading = ref(false)
let lyricRequest = 0
async function loadLyrics(src?: string | null) {
  const request = ++lyricRequest
  lyrics.value = []
  lyricsLoading.value = !!src
  if (!src) return
  try {
    const response = await fetch(src)
    const data = response.ok ? await response.json() : undefined
    if (request === lyricRequest) lyrics.value = data?.lines ?? []
  } catch { /* lyrics are optional */ } finally {
    if (request === lyricRequest) lyricsLoading.value = false
  }
}
// Song name and credits above the lyrics. songs.json `artist` lists the producer(s)
// first, then the singers (scripts/clean_lyrics.py).
const SINGERS = ['初音ミク', '鏡音リン', '巡音ルカ', 'GUMI', 'ARuFa']
const lyricHead = computed<LyricHead | undefined>(() => {
  const item = track.value
  if (!item || item === mvTrack) return
  if (item.credits) return { title: item.title, zh: item.titleZh && item.titleZh !== item.title ? item.titleZh : undefined, rows: item.credits }
  const names = item.artist.split(',').map(name => name.trim()).filter(Boolean)
  const rows: [string, string][] = []
  const makers = names.filter(name => !SINGERS.includes(name)), singers = names.filter(name => SINGERS.includes(name))
  if (makers.length) rows.push(['作曲', makers.join(' / ')])
  if (singers.length) rows.push(['演唱', singers.join(' / ')])
  return { title: item.title, zh: item.titleZh && item.titleZh !== item.title ? item.titleZh : undefined, rows }
})
const showLyrics = computed(() => mode.value === 'songs' && lyricMode.value !== 'off')
// 隐藏界面 (settings): only the card, its controls and ⋮ stay; the playlist, lyrics and the
// MV / 歌单 switch are hidden until it is turned off again in the settings (miku-clean).
const cleanKey = 'miku-clean'
const clean = ref(stored(cleanKey) === '1')
watch(clean, value => { store(cleanKey, value ? '1' : '0'); if (value) { focus.value = false; lyricsOpen.value = false } })
const lyricsColumn = computed(() => wide.value && showLyrics.value && !clean.value)
// The phone's full-screen lyrics layer.
const lyricsOpen = ref(false)
watch(() => showLyrics.value && !wide.value, shown => { if (!shown) lyricsOpen.value = false })
// One audio offset per song aligns its first sung line. Only the display leads
// the voice, so tapping a line still seeks to the actual vocal onset. Short
// phrases keep at least 70% of their interval before the next cue takes over.
const lyricCues = computed(() => {
  const offset = track.value.lyricOffset ?? 0
  return lyrics.value.map((line, i, lines) => {
    const lead = i === 0 ? .45 : Math.min(.45, (line.t - lines[i - 1].t) * .3)
    return Math.max(0, line.t + offset - lead)
  })
})
const lyricIndex = computed(() => {
  const list = lyricCues.value, t = time.value
  if (!playing.value && t === 0) return -1 // keep the song title before play
  let low = 0, high = list.length - 1, found = -1
  while (low <= high) {
    const mid = (low + high) >> 1
    if (list[mid] <= t) { found = mid; low = mid + 1 } else high = mid - 1
  }
  return found
})
// The phone's single line: the last line fades out after 10 s, since some PV audio
// runs on past the lyrics (scene 5). The full lists keep it highlighted.
const lyric = computed(() => {
  if (!showLyrics.value) return undefined
  const line = lyrics.value[lyricIndex.value]
  const last = lyricIndex.value === lyrics.value.length - 1
  return line && !(last && time.value - (track.value.lyricOffset ?? 0) - line.t > 10) ? line : undefined
})
function seekLyric(line: LyricLine) { seekTo(line.t + (track.value.lyricOffset ?? 0)) }

// MV mode shows scene floor(currentTime) (one scene per second, as in the
// original video). A locked scene loops its 30 frames regardless of time.
// Songs mode shows the current song's scene (songScene).
const scenes = ref<Scene[]>([])
// Scenes of submitted songs (ids from USER_ID_BASE): songs mode only, never in the MV.
const extraScenes = ref<Scene[]>([])
function sceneById(id: number) { return id >= USER_ID_BASE ? extraScenes.value.find(s => s.id === id) : scenes.value[id] }
const locked = ref(false), lockedIndex = ref(0), songScene = ref(0)
// The MV second (songs mode: the song's scene when it is one of the video's).
const index = computed(() => {
  const last = Math.max(0, scenes.value.length - 1)
  if (mode.value === 'songs') return songScene.value >= USER_ID_BASE ? 0 : Math.min(songScene.value, last)
  if (locked.value) return Math.min(lockedIndex.value, last)
  return Math.min(last, Math.max(0, Math.floor(time.value)))
})
const scene = computed<Scene | undefined>(() => (mode.value === 'songs' && sceneById(songScene.value)) || scenes.value[index.value])
// Progress bar and buttons cut out of the video for each scene (src/controls.ts,
// scripts/build_controls.py). Without the manifest the plain controls are shown.
const controlSet = ref<ControlManifest>({})
const geometry = computed(() => {
  const id = scene.value?.id
  if (id === undefined || (mode.value === 'mv' && !hasSkin(id))) return
  return controlSet.value[id]
})
const offsets = computed(() => geometry.value?.offsets)
const motionStyle = computed(() => offsets.value && ({
  '--cell': `${frame.value * 100 / (offsets.value.length - 1)}%`,
  '--sheet': `${offsets.value.length * 100}%`,
}))
function skinFile(id: number, name: string) {
  return controlFile(id, offsets.value ? name + '-loop' : name)
}
const timeStyle = computed(() => (scene.value && TIMES[scene.value.id]) || {})
// The cover starts 6.5% of the player's height (1.56 x its width) from the top.
const ART_TOP = 6.5 * 1.56
const at = (px: number) => `calc(${ART_TOP}cqw + ${cq(px)})`
const progressStyle = computed(() => {
  const style: Record<string, string | number> = { width: `${layout.progress}%` }
  const g = geometry.value
  if (!g) return style
  const k = g.knob
  return { ...style, top: at(g.bar), '--u': `calc(${layout.progress}cqw / 728)`,
    '--strip-top': g.strip.y - g.bar, '--strip-h': g.strip.h,
    '--buffer': (g.buffer ?? 0) + k.r, '--knob-x': k.x - k.left, '--knob-y': k.top - g.bar - (scene.value?.id === 30 ? 4.5 : 0), '--knob-w': k.w, '--knob-h': k.h,
    '--time': timeStyle.value.color ?? scene.value?.ink ?? 'currentColor',
    '--time-end': timeStyle.value.end ?? timeStyle.value.color ?? scene.value?.ink ?? 'currentColor' }
})
// A button is drawn at its place in the video; its hit area is at least 80 design px.
function buttonStyle(box: Box) {
  const w = Math.max(box.w, 80), h = Math.max(box.h, 80)
  return { left: cq(box.x + box.w / 2 - w / 2), top: at(box.y + box.h / 2 - h / 2), width: cq(w), height: cq(h), '--img-w': cq(box.w), '--img-h': cq(box.h) }
}
// Playlist / like / add icons cut out of the video, at their place in it. Icons
// the artwork hides in the video use scene 0's place and the plain icon.
function tool(name: ToolName) { return geometry.value?.tools?.[name] }
function toolStyle(name: ToolName) {
  const s = scene.value
  if (name === 'heart' && s?.sleeve) {
    // Follow the flower through the intro and respect custom character sizing.
    const n = loaded.value ? frame.value : frame.value === holdFrame(s) ? holdFrame(s) : 0
    const [u, v] = s.sleeve[n]
    const { x, y, w, h } = stageGeometry(s, artLayout.value)
    const size = Math.max(100, w * .19)
    return { left: cq(x + (728 - stageWidth) / 2 + w*u - size/2),
      top: `calc(-34.52% + ${cq(y + h*v - size/2)})`, width: cq(size), height: cq(size) }
  }
  const box = tool(name) ?? controlSet.value[0]?.tools?.[name]
  return box ? buttonStyle(box) : {}
}
// The icon as a background (animated ones step through their frames); a liked
// heart shows its filled version, or the icon's shape in pink.
function iconStyle(name: ToolName, liked = false) {
  const icon = tool(name)!
  if (icon.scribbleFrames) return {
    width: cq(icon.w), height: cq(icon.h),
    backgroundImage: `url(${skinFile(scene.value!.id, 'heart-scribble')})`,
    backgroundSize: `${icon.scribbleFrames * 100}% 100%`,
    backgroundPositionX: inkFrame.value === null
      ? (liked ? '100%' : '0%')
      : `${inkFrame.value * 100 / (icon.scribbleFrames - 1)}%`,
  }
  const on = liked && icon.liked === 'fill' ? '-on' : ''
  const url = `url(${skinFile(scene.value!.id, `${name}${icon.frames ? '-anim' : ''}${on}`)})`
  const size = icon.frames ? `${icon.frames * 100}% 100%` : '100% 100%'
  const style: Record<string, string | number> = { width: cq(icon.w), height: cq(icon.h), '--frames': icon.frames ?? 1 }
  if (icon.liked === 'bleed') style['--heart'] = url
  if (icon.liked === 'water') Object.assign(style, { '--fill': `url(${skinFile(scene.value!.id, 'heart-fill')})`, '--ih': cq(icon.h), backgroundImage: url, backgroundSize: '100% 100%' })
  if (icon.liked === 'stripes') return { ...style, backgroundImage: `url(${skinFile(scene.value!.id, 'heart-off-anim')})`, backgroundSize: `${icon.frames! * 100}% 100%`, '--on': url, '--size': `${icon.frames! * 100}% 100%` }
  if (icon.liked === 'censor') return { ...style, '--cover-square': url }
  if (icon.liked === 'drain') return { ...style, backgroundImage: url, backgroundSize: '100% 100%', '--blood': `url(${skinFile(scene.value!.id, 'heart-blood')})`, '--dots': `url(${skinFile(scene.value!.id, 'heart-dots')})`, '--ih': cq(icon.h) }
  if (icon.liked === 'reveal' || icon.liked === 'fillin') return { ...style, backgroundImage: `url(${skinFile(scene.value!.id, 'heart-off')})`, backgroundSize: '100% 100%', '--on': url }
  if (liked && icon.liked === 'tint') Object.assign(style, icon.tintColor ? { '--tint': icon.tintColor } : {}, { maskImage: url, WebkitMaskImage: url, maskSize: size, WebkitMaskSize: size })
  else Object.assign(style, { backgroundImage: url, backgroundSize: offsets.value ? '100% var(--sheet)' : size, backgroundPositionY: offsets.value ? 'var(--cell)' : '0%' })
  return style
}
// Text colour for the sidebar, lyrics and song name: the scene's ink when it reads
// well on the scene's paper (WCAG contrast >= 4.5), else black or white, whichever
// contrasts more. The player controls keep the original ink.
function luminance(hex: string) {
  const [r, g, b] = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map(c => c <= .03928 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4)
  return .2126 * r + .7152 * g + .0722 * b
}
function contrast(a: string, b: string) {
  const [x, y] = [luminance(a), luminance(b)].sort((m, n) => n - m)
  return (x + .05) / (y + .05)
}
const readable = computed(() => {
  const paper = theme.value.paper, ink = theme.value.ink
  if (contrast(ink, paper) >= 4.5) return ink
  return contrast('#000000', paper) >= contrast('#ffffff', paper) ? '#111316' : '#ffffff'
})
const songFrame = ref(29)
const looping = ref(false)
const loopScene = computed(() => {
  const current = scene.value
  if (mode.value !== 'songs' || !current?.loop) return
  return { ...current, ...current.loop, atlasSuffix: '-loop' }
})
const frame = computed(() => {
  if (mode.value === 'songs') return songFrame.value
  return locked.value && !playing.value ? scene.value?.still ?? 0 : Math.floor(time.value * 30) % 30
})

// ?stabilize=0 previews the original framing without changing stored layout.
const stabilize = new URLSearchParams(location.search).get('stabilize') !== '0'
const artLayout = computed(() => {
  const s = scene.value
  if (!stabilize || mode.value !== 'songs' || !s || s.urls || offsets.value) return layout
  // Petal replays already hold cell 8. Loop cells have their own framing.
  const dx = looping.value || petalOpening.value ? 0 : cardPan(s.id, frame.value)
  return dx ? { ...layout, x: layout.x + dx * layout.character / 100 } : layout
})

let renderer: Stage | undefined
let raf = 0, disposed = false
function render(force = false) {
  if (!renderer || !scene.value) return
  // Keep the original source frame number for the synchronized control sheets.
  const loop = loopScene.value
  if (looping.value && loop && renderer.draw(loop, frame.value - loop.first, layout, force)) {
    loaded.value = true
    return
  }
  // Fall back to the original atlas if the loop is still loading.
  const shift = mode.value === 'songs' ? offsets.value?.[frame.value] : 0
  const position = shift ? { ...layout, x: layout.x + shift * layout.character / 100 } : artLayout.value
  const current = activeArt.value ?? scene.value
  // Keep the current frame visible during a live toggle if the other atlas is loading.
  const cell = petalOpening.value ? 8 : frame.value
  loaded.value = renderer.draw(current, cell, position, force)
    || (loaded.value && (!!current.sleeve || !!current.likedAtlas) && !roseCard.value)
}

// Songs mode: every song switch plays the scene's 30 frames once at 30 fps on
// the wall clock, then holds unless the scene loops. Frame 0 starts when the
// atlas is on screen; until then the loading poster is shown. Pausing, seeking and
// layout changes only redraw the current frame.
let intro: 'waiting' | 'running' | 'done' = 'done'
let introStart = 0, introRaf = 0, introFrom = 0
// Set when a song is loaded without playing: the intro runs on its first play.
let introOnPlay = false
function rest() { return scene.value ? holdFrame(scene.value) : 29 }
// Plays the scene's frames from `from` (default: the whole switch animation) to the hold frame.
// 神のまにまに uses a separate opening for the one-second like replay.
const petalReplay = ref(false)
const petalProgress = ref(0)
const petalFrom = ref(0)
const petalPhase = computed(() => {
  const target = Number(heartLiked.value)
  return petalReplay.value ? petalFrom.value + (target - petalFrom.value) * petalProgress.value : target
})
// The entry pan is only for switching songs. Replay the first eight petal
// frames behind the aligned pose, then continue with the original atlas.
const petalOpening = computed(() => petalReplay.value && mode.value === 'songs' && scene.value?.id === 16 && frame.value < 8)
const petalStyle = computed(() => {
  if (!petalOpening.value || !scene.value || !loaded.value) return
  const { x, y, w, h } = stageGeometry(scene.value, artLayout.value)
  const n = frame.value
  return {
    left: cq(x + (728 - stageWidth) / 2), top: `calc(-34.52% + ${cq(y)})`, width: cq(w), height: cq(h),
    backgroundImage: `url(${sceneFile(scene.value, '-petals')})`, backgroundSize: '400% 200%',
    backgroundPosition: `${n % 4 * 100 / 3}% ${Math.floor(n / 4) * 100}%`,
  }
})
function replay(from = 0, petals = false) {
  petalReplay.value = petals
  if (petals) petalProgress.value = 0
  cancelAnimationFrame(introRaf)
  swaying.value = false
  looping.value = false
  intro = 'waiting'
  introFrom = from
  songFrame.value = from
  introRaf = requestAnimationFrame(animate)
}
// Keep background GPU uploads out of the current intro.
let introBusy = false
function settleIntro() {
  if (!introBusy) return
  introBusy = false
  setIntroRunning(false)
  setTimeout(prefetch, 250)
}
function animate(now: number) {
  introRaf = 0
  if (mode.value !== 'songs') { intro = 'done'; settleIntro(); return }
  if (intro === 'waiting') {
    render()
    if (!loaded.value) return // the stage's onReady resumes
    intro = 'running'
    introBusy = true
    setIntroRunning(true)
    introStart = now - introFrom * 1000 / 30
  }
  const elapsed = (now - introStart) / 1000
  if (petalReplay.value) petalProgress.value = Math.min(1, elapsed)
  const n = Math.floor(elapsed * 30)
  const loop = loopScene.value
  if (n < 30 || loop) {
    looping.value = n >= 30
    if (n >= 30) settleIntro()
    songFrame.value = n >= 30 && loop ? loop.first + (n - 30) % (loop.last - loop.first + 1) : n
    introRaf = requestAnimationFrame(animate)
  } else {
    songFrame.value = rest()
    intro = 'done'
    settleIntro()
    petalReplay.value = false
    swaying.value = false
  }
}
function showScene(i: number, animated: boolean) {
  petalReplay.value = false
  looping.value = false
  songScene.value = i
  introOnPlay = !animated
  if (animated) return replay()
  cancelAnimationFrame(introRaf)
  intro = 'done'
  settleIntro()
  songFrame.value = rest()
}

// Phones keep fewer decoded atlases (each is tens of MB once decoded).
const coarse = matchMedia('(pointer: coarse)').matches
// Sound first: after picking a song, the new scene's atlas (about 1 MB) waits until the
// audio plays (at most 3 s); on a slow link both together kept the audio silent for seconds.
let soundFirst = false, soundTimer = 0
function soundStarted() {
  if (!soundFirst) return
  soundFirst = false
  clearTimeout(soundTimer)
  prefetch()
}
// The play button pulses while the audio is loading (it shows what was asked for, pause).
// Audio that receives no data for 9 s is requested again (at most twice per song); a slow
// but moving download is left alone (each 'progress' event restarts the wait).
const buffering = ref(false)
let stallTimer = 0, retries = 0
function audioProgress() { if (buffering.value) waitingAudio() }
function waitingAudio() {
  const a = audio.value!
  buffering.value = !a.paused
  clearTimeout(stallTimer)
  if (a.paused) return
  const at = a.currentTime
  stallTimer = window.setTimeout(() => {
    if (a.paused || a.readyState >= 3 || a.currentTime !== at || retries >= 2) return
    retries++
    a.load()
    if (at > 0) a.currentTime = at
    play()
  }, 9000)
}
// The atlas files a scene's art is drawn from (千本桜's sleeve variant composites two).
const artFiles = (art: Scene) => art.atlasSuffix === '-sleeve' ? [sceneFile(art), sceneFile(art, '')] : [sceneFile(art)]
// The art a song shows when switched to (its liked / sleeve variant).
function songArt(next: Scene) {
  const liked = songOf(next.id)?.liked
  if (next.sleeve && !liked) return plainSleeve(next)
  return next.likedAtlas && liked ? likedArt(next) : next
}
// The renderer owns the next download. Only once it has decoded do we
// speculate further, so the previous song never competes with the next one.
let nextReady = false
const warmer = createAtlasWarmer(() => {
  const a = audio.value
  return !!a && mode.value === 'songs' && nextReady && !introBusy && !soundFirst && !buffering.value
    && (a.paused || bufferedAhead(a) >= 15 || a.currentTime + bufferedAhead(a) >= a.duration - 1)
})
const { enabled: cachingArt, complete: artCached, pausedForNetwork } = warmer
const cacheLabel = computed(() => {
  if (artCached.value) return '主动画已缓存'
  if (!cachingArt.value) return '缓存主动画（约 33 MB）'
  return pausedForNetwork.value ? '等待网络 · 点按取消' : '暂停缓存主动画'
})
function prefetch() {
  const list = scenes.value
  const art = activeArt.value ?? scene.value
  if (!art || !list.length || disposed) return
  nextReady = false
  if (!renderer) {
    const urls = artFiles(art)
    if (typeof createImageBitmap === 'function') { urls.forEach(url => void fetchAtlas(url).catch(() => {})); return }
    return preloadImages(urls, true)
  }
  if (soundFirst && !loaded.value && !artFiles(art).every(url => atlasRequested(url) || warmer.cached(url))) return
  const mv = mode.value === 'mv'
  const next = !mv && loaded.value && !buffering.value && !document.hidden ? upcomingTrack() : undefined
  const nextScene = next && sceneById(next.scene)
  const upcoming = mv ? (coarse ? [1, 2] : [1, 2, 3, 4]).map(d => list[(index.value + d) % list.length]) : []
  if (nextScene) preloadControls([nextScene.id])
  if (loopScene.value) upcoming.unshift(loopScene.value)
  if (art.sleeve) upcoming.unshift(art.atlasSuffix ? scene.value! : plainSleeve(art))
  if (art.likedAtlas) upcoming.unshift(art.atlasSuffix ? scene.value! : likedArt(art))
  void renderer.want(art, upcoming, nextScene && songArt(nextScene)).then(async ready => {
    if (!ready || mv || disposed || document.hidden || !loaded.value || soundFirst || buffering.value) return
    nextReady = true
    // The second track needs only its compressed bytes. Start them even
    // during the current intro so a quick double skip can reuse the response.
    if (!next || limitedLink()) return
    if (next.lyrics && next.scene < USER_ID_BASE) warmLyrics(next.lyrics)
    if (order.value === 'shuffle') return
    const second = neighbor(1, true, 2)
    if (!second || second === track.value || second === next) return
    const more = sceneById(second.scene)
    if (!more) return
    preloadControls([more.id])
    const urls = artFiles(songArt(more)).filter(url => !atlasRequested(url))
    await Promise.allSettled(urls.map(url => fetchAtlas(url, 'ahead')))
  })
}
const warmedLyrics = new Set<string>()
function warmLyrics(url: string) {
  if (warmedLyrics.has(url)) return
  warmedLyrics.add(url)
  void fetch(url, { priority: 'low' }).then(response => {
    if (!response.ok) warmedLyrics.delete(url)
    return response.arrayBuffer()
  }).catch(() => warmedLyrics.delete(url))
}
watch(buffering, busy => {
  if (!busy && renderer && mode.value === 'songs' && loaded.value) prefetch()
})
function resumePrefetch() { if (!document.hidden) prefetch() }
watch([order, likedOnly, () => catalog.length, () => likedOnly.value && likedTracks.value.length], () => {
  if (renderer && mode.value === 'songs') prefetch()
})
// Control images (buttons, icons, progress bar) of the current scene first, then the
// upcoming ones; all of them once the page is idle.
function sceneFiles(id: number) {
  if (hasPack(id)) return []
  return (controlSet.value[id]?.files ?? []).map(name => /^(https?|blob):/.test(name) ? name : asset(`controls/${name}`))
}
function preloadControls(ids: number[]) { preloadImages(ids.flatMap(sceneFiles)) }
watch([mode, index, () => scenes.value.length, playing], ([current, id, count, running]) => {
  if (current === 'mv') warmSkins(id, count || 39, running)
}, { immediate: true })
watch([mode, () => scene.value?.id, controlSet], ([current, id]) => {
  if (current === 'songs' && id !== undefined) preloadImages(sceneFiles(id), true)
  if (current === 'songs' && id === 16) preloadImages([asset('scenes/16-petals.webp')])
  if (current === 'songs' && id === 1) preloadImages([asset('scenes/01-swipe.webp')])
})
// Scrolls the sidebar's current item into view if it is not.
function revealCurrent(smooth: boolean) {
  const box = listBox.value, item = box?.querySelector<HTMLElement>('[aria-current=true]')
  if (!box || !item) return
  const top = item.offsetTop, bottom = top + item.offsetHeight
  if (top >= box.scrollTop && bottom <= box.scrollTop + box.clientHeight) return
  box.scrollTo({ top: top - (box.clientHeight - item.offsetHeight) / 2, behavior: smooth ? 'smooth' : 'instant' })
}
watch([index, track, mode], () => revealCurrent(true), { flush: 'post' })
watch(sidebarOpen, open => { if (open) revealCurrent(false) }, { flush: 'post' })
watch([frame, looping], () => render())
watch([offsets, mode], () => render(true))
watch(layout, () => render(true))
// The phone drawer closes once something is picked.
function closeDrawer() { if (!wide.value) sidebarOpen.value = false }
// Between 1000 and 1100 px the list floats over the player and can cover its list
// button: a click outside it or Escape closes it (as does its own collapse button).
const floatingList = computed(() => wide.value && !roomy.value && sidebarOpen.value)
function choose(i: number) {
  panel.value = ''
  closeDrawer()
  if (mode.value === 'songs') {
    const song = catalog.find(item => item.scene === i)
    if (song?.src) return load(song, true)
    showScene(i, true)
    message(song ? `「${song.title}」没有音频，只切换画面` : '这个场景没有对应歌曲')
  } else if (locked.value) lockedIndex.value = i
  else seekTo(i)
}
// Songs from songs.json behave like their scene; imported files and the MV track just play.
function pick(item: Track) {
  likedOnly.value = false
  if (catalog.includes(item)) return choose(item.scene)
  closeDrawer()
  load(item, true)
}
const likeTarget = computed<Track | undefined>(() => track.value === mvTrack ? (scene.value && songOf(scene.value.id)) || undefined : track.value)
// While the MV plays, the heart looks as in the video (MV_LIKED), until it is clicked in
// that scene. Only the look: the stored likes stay the listener's own.
const heartTouched = ref(-1)
const mvHeart = computed(() => mode.value === 'mv' && track.value === mvTrack && playing.value && !!scene.value && heartTouched.value !== scene.value.id)
const heartLiked = computed(() => mvHeart.value ? MV_LIKED.has(scene.value!.id) : !!likeTarget.value?.liked)
// Only clicks move the pen. On song changes use the saved endpoint immediately.
const inkFrame = ref<number | null>(null)
function blendPaper(from: number[], to: string, p: number) {
  const t = p*p*(3-2*p)
  return '#' + from.map((c, i) => {
    const target = parseInt(to.slice(1 + 2*i, 3 + 2*i), 16)
    return Math.round(c + (target - c)*t).toString(16).padStart(2, '0')
  }).join('')
}
// ダーリンダンス: the sleeve pink and the original scene background, timed to the drip.
// Use the same frame on reversal, including when clicked mid-animation.
const theme = computed(() => {
  const s = scene.value
  // Sampled from the falling petal in 16-first.webp.
  if (s?.id === 16 && mode.value === 'songs') {
    const p = petalPhase.value
    return { paper: blendPaper([252, 245, 232], s.bg, 1 - p), ink: s.ink }
  }
  if (s?.id !== 34) return { paper: s?.bg ?? '#fcfcfc', ink: s?.ink ?? '#111316' }
  const last = (tool('heart')?.scribbleFrames ?? 65) - 1
  const p = inkFrame.value === null ? Number(heartLiked.value) : inkFrame.value / last
  const paper = blendPaper([252, 183, 225], s.bg, p)
  return { paper, ink: '#ffffff' }
})
let inkRaf = 0
function stopInk() {
  cancelAnimationFrame(inkRaf)
  inkFrame.value = null
}
function plainSleeve(s: Scene): Scene { return { ...s, atlasSuffix: '-sleeve' } }
function likedArt(s: Scene): Scene { return { ...s, atlasSuffix: '-liked' } }
const activeArt = computed(() => {
  const s = scene.value
  // As the heart shows it: while the MV plays, the video's own art.
  if (s?.sleeve && !heartLiked.value) return plainSleeve(s)
  return s?.likedAtlas && heartLiked.value ? likedArt(s) : s
})
// 31 liked: the canvas is hidden while its liked atlas loads, so the card stays rose.
const roseCard = computed(() => mode.value === 'songs' && activeArt.value?.id === 31 && activeArt.value.atlasSuffix === '-liked')
// While an atlas downloads the card shows one of its own cells at full resolution
// (scripts/make_posters.py: NN[-liked]-first / -last), placed exactly where the stage
// draws it, so nothing is blurred and nothing moves when the atlas arrives.
// Submitted songs have no posters and keep their thumbnail.
const poster = computed(() => {
  const art = activeArt.value
  if (loaded.value || !art || art.urls) return
  const { x, y, w, h } = stageGeometry(art, artLayout.value)
  return {
    src: sceneFile(art, `${art.atlasSuffix ?? ''}-${frame.value === holdFrame(art) ? 'last' : 'first'}`),
    style: { left: cq(x + (728 - stageWidth) / 2), top: `calc(-34.52% + ${cq(y)})`, width: cq(w), height: cq(h) },
  }
})
function thumb(s: Scene, liked?: boolean) {
  if (s.sleeve && !liked) return sceneFile(s, '-sleeve-thumb')
  return sceneFile(s, s.likedAtlas && liked ? '-liked-thumb' : '-thumb')
}
// Start the first speculative download as soon as the current art is visible.
// The worker decodes off-thread and GPU uploads still wait for the intro.
watch(loaded, ready => { if (ready && mode.value === 'songs') prefetch() }, { flush: 'post' })
watch([activeArt, mode], ([current], [previous]) => {
  if (current?.id !== previous?.id) {
    loaded.value = false
    if (current && renderer && mode.value === 'songs') {
      const next = upcomingTrack()
      const following = next && sceneById(next.scene)
      renderer.prioritize(current, following && songArt(following))
    }
  }
  prefetch()
  render()
})
watch([scene, likeTarget], stopInk)
watch(() => scene.value?.id, () => { heartTouched.value = -1 })
onUnmounted(stopInk)

function drawInk(liked: boolean, frames: number, ms = 1500) {
  const last = frames - 1
  const start = inkFrame.value ?? (liked ? 0 : last)
  const end = liked ? last : 0
  stopInk()
  if (start === end || matchMedia('(prefers-reduced-motion: reduce)').matches) return
  // Reverse from the displayed cell at the same speed, never between cells.
  const began = performance.now()
  inkFrame.value = start
  function advance(now: number) {
    const steps = Math.floor(Math.max(0, now - began) * last / ms)
    if (steps >= Math.abs(end - start)) {
      inkFrame.value = null
      return
    }
    inkFrame.value = start + (liked ? steps : -steps)
    inkRaf = requestAnimationFrame(advance)
  }
  inkRaf = requestAnimationFrame(advance)
}

// A heart with liked 'bleed' (ヒバナ) shakes the whole player when it is liked.
// A like during the intro waits for the last key to settle. Restoring a saved
// like never replays the sweep.
const meltSweep = ref(false)
watch([scene, mode, likeTarget], () => { meltSweep.value = false })
const hit = ref(false)
// While the like replays the swing, the player follows the cover's pan; afterwards it springs back.
const swaying = ref(false)
const sway = computed(() => {
  const recoil = tool('heart')?.recoil
  if (!swaying.value || !recoil || mode.value !== 'songs') return '0px'
  // % of the player's own width (728 design px), like cq() inside it.
  const px = recoil.sway[Math.min(recoil.sway.length - 1, Math.max(0, frame.value - recoil.from))]
  return `${(px / 7.28).toFixed(3)}%`
})
let hitTimer = 0
function toggleLike() {
  const item = likeTarget.value
  if (!item) return
  // From the video's look, a click flips what is shown, and the heart becomes the listener's.
  const shown = heartLiked.value
  const blossom = scene.value?.id === 16 && mode.value === 'songs'
  if (blossom) petalFrom.value = petalPhase.value
  if (mvHeart.value) heartTouched.value = scene.value!.id
  item.liked = !shown
  if (blossom) {
    introOnPlay = false
    replay(0, true)
  }
  if (scene.value?.id === 1 && mode.value === 'songs') meltSweep.value = item.liked
  const frames = tool('heart')?.scribbleFrames
  if (frames) drawInk(item.liked, frames, tool('heart')?.scribbleMs)
  if (item.liked && tool('heart')?.replayCover && mode.value === 'songs' && intro === 'done' && !loopScene.value) replay(0)
  if (item.liked && tool('heart')?.liked === 'bleed') {
    // The recoil also replays the scope's last swing from the switch animation.
    const recoil = tool('heart')?.recoil
    if (recoil && mode.value === 'songs' && intro === 'done' && !loopScene.value) {
      replay(recoil.from)
      swaying.value = true
    }
    clearTimeout(hitTimer)
    hit.value = false
    requestAnimationFrame(() => { hit.value = true })
    hitTimer = window.setTimeout(() => { hit.value = false }, 600)
  }
}
// 已点赞的歌曲: plays the liked songs from the first one, in list order.
function playLiked() {
  const list = likedTracks.value
  if (!list.length) return message('还没有点赞的歌曲，点播放器上的红心即可添加')
  closeDrawer()
  if (mode.value !== 'songs') { mode.value = 'songs'; store(modeKey, 'songs') }
  likedOnly.value = true
  load(list[0], true)
}
function toggleLock() {
  if (!locked.value) lockedIndex.value = index.value
  locked.value = !locked.value
}
// The progress bar is painted every frame straight on the element; the
// reactive time (which re-renders the player) only moves as often as
// something needs it: each MV frame (30/s), otherwise every 0.1 s.
const progressEl = ref<HTMLElement>(), rangeEl = ref<HTMLInputElement>()
let scrubbing = false
// Skinned bars move on the compositor: the played / unplayed halves are clipped
// by a sliding box whose content slides back by the same amount, and the knob
// slides. Offsets are whole device pixels so nothing is resampled; no layout or
// repaint per frame (clip-path and left did both, every frame).
const barEl = ref<HTMLElement>()
let barWidth = 0, lastFrac = 0
const barObserver = typeof ResizeObserver === 'function' ? new ResizeObserver(entries => {
  barWidth = entries[0].contentRect.width
  paintBar(lastFrac)
}) : undefined
watch(barEl, (el, old) => { if (old) barObserver?.unobserve(old); if (el) { barObserver?.observe(el); barWidth = el.getBoundingClientRect().width } })
function paintBar(frac: number) {
  lastFrac = frac
  const bar = barEl.value
  // Unskinned bars and the buffered stretch (scene 37) use --frac in CSS.
  if (!bar || geometry.value?.buffer) progressEl.value?.style.setProperty('--frac', String(frac))
  if (!bar) return
  const dpr = devicePixelRatio || 1
  const px = (x: number) => `translateX(${Math.round(x * dpr) / dpr}px)`
  const played = frac * barWidth
  for (const el of bar.children as HTMLCollectionOf<HTMLElement>) {
    if (el.classList.contains('knob-track')) el.style.transform = px(played)
    else if (el.classList.contains('done-clip')) { el.style.transform = px(played - barWidth); (el.firstElementChild as HTMLElement).style.transform = px(barWidth - played) }
    else if (el.classList.contains('rest-clip')) { el.style.transform = px(played); (el.firstElementChild as HTMLElement).style.transform = px(-played) }
  }
}
function paintProgress(t: number) {
  paintBar(Math.min(1, Math.max(0, t / (duration.value || 1))))
}
// The (invisible when skinned) range input only follows the 10 Hz time.
watch([time, duration, progressEl, barEl], () => {
  if (scrubbing) return
  paintProgress(audio.value?.currentTime ?? time.value)
  // Screen readers need it about once a second; each change costs a layout.
  const v = String(Math.floor(time.value))
  if (rangeEl.value && rangeEl.value.value !== v) rangeEl.value.value = v
}, { flush: 'post' })
// WebKit's currentTime advances in coarse steps; between steps the bar is
// carried forward by the elapsed time (never more than 0.25 s ahead).
let clockT = -1, clockAt = 0
function smoothTime(a: HTMLAudioElement) {
  const t = a.currentTime, now = performance.now()
  if (t !== clockT || a.paused) { clockT = t; clockAt = now; return t }
  return t + Math.min(.25, (now - clockAt) / 1000) * a.playbackRate
}
function sync(force = false) {
  const a = audio.value!, t = a.currentTime
  if (scrubbing) return
  paintProgress(force ? t : smoothTime(a))
  const q = mode.value === 'mv' ? 30 : 10
  if (force || Math.floor(t * q) !== Math.floor(time.value * q)) time.value = t
  if (Date.now() - savedAt > 2000) saveResume()
}
// Resume after a reload: mode, track and position (miku-resume). Imported local
// files cannot come back after a reload, so they are not remembered.
const resumeKey = 'miku-resume'
interface Resume { mode: Mode, key: string, t: number, liked?: boolean }
let savedAt = 0, restoring = false
function saveResume() {
  if (embed || restoring || !audio.value) return
  savedAt = Date.now()
  const item = track.value
  if (item.key.startsWith('local-')) return
  store(resumeKey, JSON.stringify({ mode: mode.value, key: item.key, t: Math.round(audio.value.currentTime * 10) / 10, liked: likedOnly.value || undefined } satisfies Resume))
}
function readResume(): Resume | undefined {
  try { const v = JSON.parse(stored(resumeKey) || 'null'); return v && typeof v.key === 'string' && Number.isFinite(v.t) ? v : undefined } catch { return undefined }
}
// Seeks the freshly loaded track to t once its metadata is known.
function resumeAt(t: number) {
  const a = audio.value!
  if (!(t > 1)) { restoring = false; return }
  restoring = true
  const go = () => {
    restoring = false
    if (!Number.isFinite(a.duration) || t < a.duration - 2) { a.currentTime = t; time.value = t; updatePosition() }
    saveResume()
  }
  if (a.readyState >= 1) go()
  else a.addEventListener('loadedmetadata', go, { once: true })
}
function tick() {
  sync()
  if (!audio.value!.paused) raf = requestAnimationFrame(tick)
}
let warmTimer = 0
// Once the current song has a lead (or is fully loaded), buffer the start of the
// next one. A slow connection gets a larger safety margin.
function scheduleWarm(first = true) {
  clearTimeout(warmTimer)
  warmTimer = window.setTimeout(() => {
    const a = audio.value
    if (!a || a.paused) return
    const ahead = bufferedAhead(a)
    if (ahead >= (limitedLink() ? 20 : 8) || a.currentTime + ahead >= a.duration - 1) warmAudio(upcomingTrack()?.src)
    else scheduleWarm(false)
  }, first ? 600 : 1000)
}
function started() {
  buffering.value = false
  clearTimeout(stallTimer)
  soundStarted()
  // Background loading resumes a moment after the sound starts.
  setTimeout(() => setBusy(false), 1500)
  scheduleWarm()
  playing.value = true
  if (!pausing) wantPlay.value = null
  // A seek while a pause fades out also fires 'playing': not a new start.
  if (!pausing) fader?.fadeIn()
  cancelAnimationFrame(raf)
  tick()
  setPlaybackState('playing')
  if (introOnPlay && !pausing) {
    introOnPlay = false
    if (mode.value === 'songs') replay()
  }
}
function paused() {
  pausing = false
  wantPlay.value = null
  buffering.value = false
  clearTimeout(stallTimer)
  saveResume()
  playing.value = false
  cancelAnimationFrame(raf)
  setPlaybackState('paused')
}
let fader: ReturnType<typeof createFader> | undefined
function fade() { return fader ??= createFader(audio.value!) }
// Set while a pause fades out; a tap on play then cancels it.
let pausing = false
// The play / pause button shows what was asked for at once; the audio follows
// (a pause fades out, a start may wait for data).
const wantPlay = ref<boolean | null>(null)
const shownPlaying = computed(() => wantPlay.value ?? playing.value)
function play() {
  pausing = false
  wantPlay.value = true
  fade().prepare()
  fade().beforePlay()
  audio.value!.play().catch(error => {
    if (error.name === 'AbortError') return
    // Not started (e.g. the browser wants a tap): show the play button, so one tap plays.
    paused()
    message(error.name === 'NotAllowedError' ? '点播放键继续' : '无法播放，请检查音频格式')
  })
}
// A pause by the listener makes the next start replay the card's intro (songs mode).
// Stalls, track ends and song changes do not; showScene resets the flag.
function pause() {
  if (mode.value === 'songs' && resumeIntro) introOnPlay = true
  pausing = true
  wantPlay.value = false
  fade().prepare()
  void fade().pause()
}
function toggle() { if (audio.value!.paused || pausing) play(); else pause() }
// Seeking keeps the play/pause state; time and lyrics update at once.
function seekTo(t: number) {
  const a = audio.value!
  a.currentTime = Math.max(0, Number.isFinite(a.duration) ? Math.min(a.duration, t) : t)
  sync(true)
  updatePosition()
}
// Dragging only moves the bar and the clock; the audio seeks once, on release.
let scrubRaf = 0, scrubTo = 0
function scrub(e: Event) {
  scrubbing = true
  scrubTo = Number((e.target as HTMLInputElement).value)
  paintBar(Math.min(1, scrubTo / (duration.value || 1)))
  if (!scrubRaf) scrubRaf = requestAnimationFrame(() => { scrubRaf = 0; if (scrubbing) time.value = scrubTo })
}
function endScrub() {
  if (!scrubbing) return
  scrubbing = false
  cancelAnimationFrame(scrubRaf)
  scrubRaf = 0
  seekTo(scrubTo)
}
function stamp(t: number) { return `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}` }
function load(next: Track, autoplay: boolean) {
  if (!next.src) return
  // Returning from local audio restores the MV timeline without a lock button.
  if (next === mvTrack && !embed) locked.value = false
  track.value = next
  pausing = false
  fader?.reset()
  time.value = 0
  duration.value = next.duration ?? 0
  loadLyrics(next.lyrics)
  // The new song gets the connection: a warm-up of another song stops, background
  // image loading waits until it can play.
  keepWarm(next.src)
  setBusy(true)
  retries = 0
  buffering.value = autoplay
  if (autoplay && renderer) {
    soundFirst = true
    clearTimeout(soundTimer)
    soundTimer = window.setTimeout(soundStarted, 3000)
  }
  audio.value!.src = next.src
  panel.value = ''
  if (mode.value === 'songs') showScene(next.scene, autoplay)
  if (autoplay) play()
  saveResume()
}
// Walk in direction `delta`, counting only playable tracks.
function neighbor(delta: number, wrap: boolean, steps = 1) {
  const list = playOrder.value, n = list.length
  let at = list.indexOf(track.value)
  // The current track is not in the list (e.g. un-liked while playing the liked
  // songs): continue from where it sits in the whole list.
  const outside = at < 0 && n > 0
  if (outside) {
    const full = queue.value, here = full.indexOf(track.value)
    const after = list.findIndex(item => full.indexOf(item) > here)
    at = (after < 0 ? n : after) - (delta > 0 ? 1 : 0)
  }
  for (let k = 1; k < n + (outside ? 1 : 0); k++) {
    const i = at + delta * k
    if (!wrap && (i < 0 || i >= n)) return
    const item = list[(i % n + n) % n]
    if (item.src && --steps === 0) return item
  }
}
// Swipe the card left / right (touch or pen) for the next / previous song.
// The card follows the finger (compositor-only `translate` on the card layers),
// then flies out and the next song comes in, or springs back. Controls keep
// their own gestures; a mostly vertical move is left to scrolling.
const playerEl = ref<HTMLElement>()
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)')
interface Swipe { id: number, x: number, y: number, t: number, lastX: number, lastT: number, vx: number, dragging: boolean }
let swipeStart: Swipe | null = null, settleTimer = 0
function setDrag(x: number, ms = 0, ease = 'cubic-bezier(.2,.8,.2,1)') {
  const el = playerEl.value
  if (!el) return
  el.style.setProperty('--drag-ease', ms ? `translate ${ms}ms ${ease}` : 'none')
  el.style.setProperty('--drag', `${Math.round(x * devicePixelRatio) / devicePixelRatio}px`)
}
function swipeDown(e: PointerEvent) {
  const target = e.target as Element
  if (e.pointerType === 'mouse' || target.closest('button, input, a, .tools, .progress, .transport, .modes')) { swipeStart = null; return }
  swipeStart = { id: e.pointerId, x: e.clientX, y: e.clientY, t: e.timeStamp, lastX: e.clientX, lastT: e.timeStamp, vx: 0, dragging: false }
}
function swipeMove(e: PointerEvent) {
  const s = swipeStart
  if (!s || s.id !== e.pointerId) return
  const dx = e.clientX - s.x, dy = e.clientY - s.y
  if (!s.dragging) {
    if (Math.abs(dy) > 12 && Math.abs(dy) > Math.abs(dx)) { swipeStart = null; return }
    if (Math.abs(dx) < 8 || Math.abs(dx) < Math.abs(dy) * 1.2) return
    s.dragging = true
    clearTimeout(settleTimer)
    try { playerEl.value?.setPointerCapture(e.pointerId) } catch { /* already released */ }
    playerEl.value?.classList.add('dragging')
  }
  const dt = e.timeStamp - s.lastT
  if (dt > 0) s.vx = .7 * (e.clientX - s.lastX) / dt + .3 * s.vx
  s.lastX = e.clientX
  s.lastT = e.timeStamp
  if (!reducedMotion.matches) setDrag(dx)
}
function swipeUp(e: PointerEvent) {
  const s = swipeStart
  swipeStart = null
  if (!s || s.id !== e.pointerId) return
  const dx = e.clientX - s.x, dy = e.clientY - s.y
  const cancelled = e.type === 'pointercancel'
  if (!s.dragging) {
    // A fast flick can end before any move event: the plain distance test.
    if (!cancelled && e.timeStamp - s.t <= 700 && Math.abs(dx) > Math.max(48, Math.min(96, innerWidth * .12)) && Math.abs(dx) > Math.abs(dy) * 1.6) step(dx < 0 ? 1 : -1)
    return
  }
  const el = playerEl.value
  const width = el?.clientWidth || innerWidth
  // Release velocity decays if the finger rested before lifting.
  const vx = e.timeStamp - s.lastT > 90 ? 0 : s.vx
  const go = !cancelled && (Math.abs(dx) > Math.min(96, width * .22) || (Math.abs(vx) > .45 && Math.sign(vx) === Math.sign(dx) && Math.abs(dx) > 24))
  clearTimeout(settleTimer)
  if (!go) {
    setDrag(0, 260, 'cubic-bezier(.3,1.25,.5,1)')
    settleTimer = window.setTimeout(() => el?.classList.remove('dragging'), 280)
    return
  }
  const dir = dx < 0 ? 1 : -1
  // Reduced motion: the card never moved, so switch at once (no fly-out).
  if (reducedMotion.matches) {
    setDrag(0)
    el?.classList.remove('dragging')
    step(dir)
    return
  }
  // Fly out with the release speed (at least as fast as the finger moved).
  const out = -dir * width * .9
  const ms = Math.max(110, Math.min(220, Math.abs(out - dx) / Math.max(1.2, Math.abs(vx))))
  setDrag(out, ms, 'cubic-bezier(.25,.6,.4,1)')
  settleTimer = window.setTimeout(() => {
    step(dir)
    setDrag(0)
    el?.classList.remove('dragging')
  }, ms)
}
// Pull the full-screen lyrics down by their header to close them, like a native
// sheet: it follows the finger (with resistance upwards), then closes or settles.
const sheetEl = ref<HTMLElement>()
let sheetDrag: { id: number, y: number, lastY: number, lastT: number, vy: number } | null = null
function sheetDown(e: PointerEvent) {
  if ((e.target as Element).closest('button') || (e.pointerType === 'mouse' && e.button !== 0)) return
  sheetDrag = { id: e.pointerId, y: e.clientY, lastY: e.clientY, lastT: e.timeStamp, vy: 0 }
  try { (e.currentTarget as Element).setPointerCapture(e.pointerId) } catch { /* pointer already gone */ }
  sheetEl.value?.style.setProperty('transition', 'none')
}
function sheetMove(e: PointerEvent) {
  const d = sheetDrag
  if (!d || d.id !== e.pointerId) return
  const dt = e.timeStamp - d.lastT
  if (dt > 0) d.vy = .7 * (e.clientY - d.lastY) / dt + .3 * d.vy
  d.lastY = e.clientY
  d.lastT = e.timeStamp
  const dy = e.clientY - d.y
  const y = dy > 0 ? dy : -Math.sqrt(-dy) * 2
  const el = sheetEl.value
  if (el) el.style.transform = `translateY(${Math.round(y * devicePixelRatio) / devicePixelRatio}px)`
}
function sheetUp(e: PointerEvent) {
  const d = sheetDrag
  sheetDrag = null
  const el = sheetEl.value
  if (!d || d.id !== e.pointerId || !el) return
  const dy = e.clientY - d.y, vy = e.timeStamp - d.lastT > 90 ? 0 : d.vy
  const close = e.type !== 'pointercancel' && (dy > Math.min(140, el.clientHeight * .22) || (vy > .5 && dy > 16))
  const ms = close ? Math.max(140, Math.min(300, (el.clientHeight - dy) / Math.max(1.4, vy))) : 320
  el.style.transition = `transform ${Math.round(ms)}ms cubic-bezier(.32,.72,0,1)`
  el.style.transform = close ? 'translateY(100%)' : ''
  if (close) setTimeout(() => { lyricsOpen.value = false }, ms)
  else setTimeout(() => { if (!sheetDrag) el.style.transition = '' }, ms)
}
const sceneSteps = computed(() => mode.value === 'mv' && queue.value.length === 1)
function step(delta: number) {
  if (sceneSteps.value) {
    if (scenes.value.length) choose((index.value + delta + scenes.value.length) % scenes.value.length)
    return
  }
  if (mode.value === 'songs' && order.value === 'shuffle') {
    const next = delta > 0 ? shuffled() : shuffleHistory.pop() ?? neighbor(-1, true)
    if (next && delta > 0) shuffleHistory.push(track.value)
    if (next) load(next, true)
    return
  }
  const next = neighbor(delta, true)
  if (next) load(next, true)
}
function setMode(next: Mode) {
  if (mode.value === next) return
  if (next === 'songs' && !catalog.length) return message('歌单加载失败')
  const resume = !audio.value!.paused, at = index.value
  mode.value = next
  panel.value = ''
  likedOnly.value = false
  store(modeKey, next)
  if (next === 'mv') {
    // Continue the MV from the second of the scene that was on screen.
    load(mvTrack, resume)
    audio.value!.currentTime = time.value = at
    return
  }
  const song = catalog.find(item => item.scene === at)
  track.value = song ?? catalog[0]
  load(song?.src ? song : neighbor(1, true) ?? catalog[0], resume)
}
function addTracks() {
  const list = Array.from(files.value!.files || [])
  if (!list.length) return
  const first = imported.length, at = scene.value?.id ?? index.value
  for (const file of list) {
    imported.push({ key: `local-${imported.length}`, title: file.name, artist: '', src: URL.createObjectURL(file), scene: at, liked: false })
  }
  files.value!.value = ''
  closeDrawer()
  // Local music is not timed to the MV, so keep the current scene looping.
  if (mode.value === 'mv' && !locked.value) toggleLock()
  load(imported[first], true)
}
function ended() {
  if (mode.value === 'songs' && order.value === 'shuffle') return step(1)
  // 列表循环 wraps from the last song to the first; MV stops at the end unless it loops.
  const next = neighbor(1, mode.value === 'songs')
  if (next) load(next, true)
  else { paused(); sync() }
}

// System media controls. Artwork is the current scene's thumbnail; in MV mode the
// scene changes every second, so scene-only changes rebuild the metadata at most
// once per artworkInterval.
const hasMediaSession = 'mediaSession' in navigator && !embed
const mediaAlbum = 'Miku Miku Playlist'
const artworkInterval = 5000
const seekStep = 10
let metadataAt = 0, metadataTimer = 0
function updateMetadata() {
  clearTimeout(metadataTimer)
  metadataAt = performance.now()
  const title = fullTitle(track.value), { artist } = track.value, cover = scene.value
  try {
    navigator.mediaSession.metadata = new MediaMetadata({ title, album: mediaAlbum,
      // MV mode: the song of the scene on screen stands in for the artist line.
      artist: track.value === mvTrack ? (cover && songOf(cover.id) ? fullTitle(songOf(cover.id)!) : cover?.title ?? '') : artist,
      artwork: cover ? [{ src: new URL(sceneFile(cover, '-thumb'), location.href).href, sizes: '192x192', type: 'image/webp' }] : [] })
  } catch { /* MediaMetadata unsupported */ }
}
watch([track, () => scene.value?.id], ([next, id], [previous, previousId]) => {
  if (!hasMediaSession || id === undefined) return
  clearTimeout(metadataTimer)
  const wait = next === previous && previousId !== undefined ? metadataAt + artworkInterval - performance.now() : 0
  if (wait > 0) metadataTimer = window.setTimeout(updateMetadata, wait)
  else updateMetadata()
})
// Names come from songs.json, which may load after the first metadata.
watch([titleLang, () => catalog.length], () => { if (hasMediaSession && scene.value) updateMetadata() })
function updatePosition() {
  if (!hasMediaSession) return
  const a = audio.value!, total = a.duration
  if (!Number.isFinite(total) || total <= 0) return
  try {
    navigator.mediaSession.setPositionState({ duration: total, playbackRate: a.playbackRate || 1, position: Math.min(total, Math.max(0, a.currentTime)) })
  } catch { /* invalid state while loading */ }
}
function setPlaybackState(state: MediaSessionPlaybackState) {
  if (hasMediaSession) navigator.mediaSession.playbackState = state
  updatePosition()
}
const mediaActions: [MediaSessionAction, MediaSessionActionHandler][] = [
  ['play', play], ['pause', pause], ['previoustrack', () => step(-1)], ['nexttrack', () => step(1)],
  ['seekto', details => { if (details.seekTime !== undefined) seekTo(details.seekTime) }],
  ['seekbackward', () => seekTo(audio.value!.currentTime - seekStep)],
  ['seekforward', () => seekTo(audio.value!.currentTime + seekStep)],
]
function bindMediaSession(bind: boolean) {
  if (!hasMediaSession) return
  for (const [action, handler] of mediaActions) {
    try { navigator.mediaSession.setActionHandler(action, bind ? handler : null) } catch { /* unsupported action */ }
  }
}
function durationChanged() {
  // A new src first reports NaN; keep the songs.json duration until metadata arrives.
  const total = audio.value!.duration
  if (Number.isFinite(total) && total > 0) duration.value = total
  updatePosition()
}

// admin.html picks the preview scene: songs mode shows it, MV mode locks it.
function previewScene(e: MessageEvent) {
  if (e.origin === location.origin && e.data?.previewSong) return previewSong(e.data.previewSong as UserEntry)
  const i = e.data?.previewScene
  if (e.origin !== location.origin || !Number.isInteger(i) || i < 0) return
  if (mode.value === 'songs') showScene(i, false)
  else { lockedIndex.value = i; locked.value = true }
}
// submit.html / review.html preview a package (blob: or review URLs) in songs mode, paused.
// A preview sent before the player has its scenes and songs waits for them.
let playerReady = false, waitingPreview: UserEntry | undefined
function previewSong(entry: UserEntry) {
  if (!playerReady) { waitingPreview = entry; return }
  if (mode.value !== 'songs') { mode.value = 'songs' }
  const item = addUserSong(entry)
  load(item, false)
}
// The + on the card: a small sheet with the repository and the ways to contribute.
function openShare() { togglePanel('share') }
// The submit page, in a new tab so the music keeps playing.
function openSubmit() {
  panel.value = ''
  if (embed) return
  window.open(new URL('submit.html', document.baseURI).href, '_blank', 'noopener')
}
function toggleFocus() {
  panel.value = ''
  clean.value = false
  // MV mode has no lyrics: switch to the song of the scene on screen first.
  if (mode.value === 'mv') { setMode('songs'); if ((mode.value as Mode) !== 'songs') return; focus.value = false }
  if (lyricMode.value === 'off') lyricMode.value = 'both'
  if (!wide.value) { lyricsOpen.value = true; return }
  focus.value = !focus.value
  // Room for the lyrics: a floating list would cover them.
  if (focus.value && !roomy.value) sidebarOpen.value = false
}
watch(mode, value => { if (value !== 'songs') focus.value = false })
// 添加到主屏幕: the browser's prompt where there is one, otherwise the steps (iOS Safari).
const installHelp = ref(false)
async function install() {
  if (await promptInstall()) panel.value = ''
  else {
    installHelp.value = !installHelp.value
    if (installHelp.value) requestAnimationFrame(() => document.querySelector('.install-help')?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }))
  }
}
watch(panel, value => { if (!value) installHelp.value = false })
// The page colour also tints the browser bar (Android, Safari) and the home-screen app.
const themeMeta = document.querySelector<HTMLMetaElement>('meta[name=theme-color]')
// Status bar colour. iOS 26+ ignores theme-color and samples the page: the
// top fixed element spanning ≥90% of the width (>10px deep), else <body>'s
// background (WebKit LocalFrameView::fixedContainerEdges). So <body> and a
// fixed strip at the top edge carry the paper colour. A colour change alone is
// not always re-sampled; a short-lived fixed element forces it (as open-webui
// does). Older iOS (≤18) and Android read the theme-color meta, refreshed by
// replacing the element.
let themeTag = themeMeta
const statusEdge = ios && !embed ? document.body.appendChild(Object.assign(document.createElement('div'), { className: 'status-edge' })) : null
statusEdge?.setAttribute('aria-hidden', 'true')
let nudgeAt = 0, nudgeTimer = 0
function nudgeStatusBar(paper: string) {
  const wait = nudgeAt + 160 - performance.now()
  clearTimeout(nudgeTimer)
  if (wait > 0) { nudgeTimer = window.setTimeout(() => nudgeStatusBar(paper), wait); return }
  nudgeAt = performance.now()
  const probe = document.body.appendChild(document.createElement('div'))
  probe.className = 'status-edge'
  probe.style.backgroundColor = paper
  requestAnimationFrame(() => requestAnimationFrame(() => probe.remove()))
}
watch(() => theme.value.paper, paper => {
  if (embed) return
  document.body.style.backgroundColor = paper
  if (statusEdge) { statusEdge.style.backgroundColor = paper; nudgeStatusBar(paper) }
  if (!themeTag || themeTag.content === paper) return
  const next = themeTag.cloneNode() as HTMLMetaElement
  next.content = paper
  themeTag.replaceWith(next)
  themeTag = next
}, { immediate: true })
function togglePanel(name: typeof panel.value) { panel.value = panel.value === name ? '' : name }
// Fullscreen of the whole page. Safari before 16.4 only has the webkit-prefixed API;
// an embedding page or app may refuse it, then the browser's own shortcut is suggested.
type FullscreenDoc = Document & { webkitFullscreenEnabled?: boolean, webkitFullscreenElement?: Element | null, webkitExitFullscreen?: () => void }
type FullscreenEl = HTMLElement & { webkitRequestFullscreen?: () => void }
const fsDoc = document as FullscreenDoc
const canFullscreen = !embed && !!(fsDoc.fullscreenEnabled || fsDoc.webkitFullscreenEnabled)
const fullscreen = ref(false)
function fsElement() { return fsDoc.fullscreenElement ?? fsDoc.webkitFullscreenElement ?? null }
function onFullscreen() { fullscreen.value = !!fsElement() }
function fullscreenHint() {
  message(/Mac/.test(navigator.platform) ? '浏览器没有允许全屏，可以按 ⌃⌘F 全屏' : '浏览器没有允许全屏，可以按 F11 全屏')
}
async function toggleFullscreen() {
  const root = document.documentElement as FullscreenEl
  try {
    if (fsElement()) await (fsDoc.exitFullscreen ? fsDoc.exitFullscreen() : fsDoc.webkitExitFullscreen?.())
    else if (root.requestFullscreen) await root.requestFullscreen()
    else root.webkitRequestFullscreen?.()
  } catch { return fullscreenHint() }
  // Some embedded browsers resolve the request without entering fullscreen.
  const entering = !fullscreen.value
  setTimeout(() => { onFullscreen(); if (entering && !fsElement()) fullscreenHint() }, 500)
}
function onKey(e: KeyboardEvent) {
  if (e.key === 'Escape') { panel.value = ''; focus.value = false; lyricsOpen.value = false; closeDrawer(); if (floatingList.value) sidebarOpen.value = false }
  if (e.target instanceof HTMLInputElement || e.target instanceof HTMLButtonElement) return
  if (e.code === 'Space') { e.preventDefault(); toggle() }
  if (e.key === 'ArrowRight') step(1)
  if (e.key === 'ArrowLeft') step(-1)
}
// Rotating or resizing the window snaps the layout (like a native app) instead of
// running the player's size / position transitions, which are for in-app moves
// (sidebar, focus mode).
const resizing = ref(false)
let resizeTimer = 0
function onResize() {
  resizing.value = true
  clearTimeout(resizeTimer)
  resizeTimer = window.setTimeout(() => { resizing.value = false }, 350)
}
let stopLayoutSync = () => {}, stopTitleSync = () => {}, stopIntroSync = () => {}
onMounted(async () => {
  warmStage()
  loadControls().then(value => {
    controlSet.value = { ...value, ...controlSet.value }
    // Phones (data and memory) only load the current and upcoming scenes' icons.
    if (!embed && !coarse) whenIdle(() => { if (mode.value === 'songs') preloadControls(Object.keys(value).map(Number)) })
  }).catch(() => {})
  window.addEventListener('keydown', onKey)
  window.addEventListener('resize', onResize)
  document.addEventListener('visibilitychange', resumePrefetch)
  document.addEventListener('fullscreenchange', onFullscreen)
  document.addEventListener('webkitfullscreenchange', onFullscreen)
  for (const query of [wideQuery, shortQuery, roomyQuery]) query.addEventListener('change', measure)
  if (embed) window.addEventListener('message', previewScene)
  stopLayoutSync = onLayoutChange(next => Object.assign(layout, next))
  stopTitleSync = onTitleLangChange(next => { titleLang.value = next })
  stopIntroSync = onResumeIntroChange(next => { resumeIntro = next })
  bindMediaSession(true)
  const resume = readResume()
  // restoring: the loads below must not overwrite the saved position with 0.
  restoring = resume?.mode === mode.value
  if (mode.value === 'mv') { load(mvTrack, false); if (resume?.mode === 'mv' && resume.key === mvTrack.key) resumeAt(resume.t) }
  window.addEventListener('pagehide', saveResume)
  const songsLoaded = loadSongs(resume?.mode === 'songs' && resume.key.startsWith('user-')).then(() => true, () => false)
  try { scenes.value = await loadScenes() } catch { message('场景清单加载失败'); return }
  if (disposed) return
  if (mode.value === 'songs') {
    const ok = await songsLoaded
    const saved = ok && resume?.mode === 'songs' ? catalog.find(item => item.key === resume.key && item.src) : undefined
    const first = saved || (ok && catalog.find(item => item.src))
    if (disposed) return
    if (saved) {
      likedOnly.value = !!resume!.liked && saved.liked
      load(saved, false)
      resumeAt(resume!.t)
    } else if (first) { restoring = false; load(first, false) }
    else if (mode.value === 'songs') {
      mode.value = 'mv'
      load(mvTrack, false)
      message('歌单加载失败，已切换到 MV 模式')
    }
  }
  playerReady = true
  if (waitingPreview) previewSong(waitingPreview)
  try {
    const stage = await createStage(canvas.value!, ready => {
      if (ready.id !== scene.value?.id) return
      if (intro === 'waiting' && !introRaf) introRaf = requestAnimationFrame(animate)
      render(true)
    })
    if (disposed) return stage.destroy()
    renderer = stage
    if (!embed) warmer.start(scenes.value)
    // iOS can drop the WebGL context under memory pressure; PixiJS restores its
    // textures, but the frame on screen must be drawn again.
    canvas.value!.addEventListener('webglcontextrestored', () => requestAnimationFrame(() => render(true)))
    prefetch()
  } catch { message('无法启动 WebGL，暂时显示静态封面') }
})
onUnmounted(() => {
  disposed = true
  cancelAnimationFrame(raf)
  cancelAnimationFrame(introRaf)
  clearTimeout(timer)
  clearTimeout(metadataTimer)
  warmer.stop()
  renderer?.destroy()
  bindMediaSession(false)
  stopLayoutSync()
  stopTitleSync()
  stopIntroSync()
  for (const item of imported) URL.revokeObjectURL(item.src!)
  window.removeEventListener('keydown', onKey)
  window.removeEventListener('resize', onResize)
  clearTimeout(resizeTimer)
  window.removeEventListener('pagehide', saveResume)
  document.removeEventListener('visibilitychange', resumePrefetch)
  document.removeEventListener('fullscreenchange', onFullscreen)
  document.removeEventListener('webkitfullscreenchange', onFullscreen)
  window.removeEventListener('message', previewScene)
  for (const query of [wideQuery, shortQuery, roomyQuery]) query.removeEventListener('change', measure)
})
</script>

<template>
  <main :style="{ '--paper': theme.paper, '--ink': theme.ink, '--read': readable, '--buttons': layout.controls / 100, '--card': `${layout.cardSize}dvh` }"
    :class="{ 'petal-replay': petalReplay && mode === 'songs' && scene?.id === 16, focus: focus && lyricsColumn, wide, roomy, resizing, 'side-open': sidebarOpen && !clean, 'lyrics-open': lyricsColumn, clean }" :data-mode="mode" :data-scene="scene?.id" :data-frame="frame" :data-loop="looping && !!loopScene"
    :data-character-scale="layout.character" @pointerdown.self="panel = ''">
    <audio ref="audio" preload="metadata" :loop="repeat" @playing="started" @loadedmetadata="audio?.paused && setBusy(false)" @error="setBusy(false); buffering = false; soundStarted()" @waiting="waitingAudio" @stalled="waitingAudio" @progress="audioProgress" @pause="paused"
      @ended="ended" @durationchange="durationChanged" @timeupdate="sync()" @seeked="sync(true); updatePosition()" />
    <input ref="files" hidden type="file" multiple accept="audio/*" @change="addTracks">


    <Transition name="fade"><div v-if="!wide && sidebarOpen" class="scrim" @click="sidebarOpen = false" /></Transition>
    <div v-if="floatingList" class="list-catcher" @pointerdown="sidebarOpen = false" />
    <aside v-if="!embed" class="playlist" :aria-label="mode === 'songs' ? '播放列表' : 'MV 列表'">
      <div class="playlist-head"><b>{{ mode === 'songs' ? '播放列表' : 'MV' }}</b><small>{{ mode === 'songs' ? queue.length : scenes.length }}</small>
        <button class="collapse" aria-label="收起播放列表" title="收起播放列表" @click="toggleSidebar"><ChevronsLeft/></button></div>
      <ol ref="listBox" class="playlist-items" @mouseover="marquee">
        <li class="liked-row">
          <button class="item liked-entry" :aria-pressed="likedOnly" title="播放所有点过红心的歌曲" @click="playLiked">
            <span class="liked-tile"><Heart class="tile-heart"/><Play class="tile-play"/></span>
            <span class="name"><span>已点赞的歌曲</span><small>{{ likedTracks.length }} 首{{ likedOnly ? ' · 正在播放' : '' }}</small></span>
          </button>
        </li>
        <template v-if="mode === 'songs'">
          <!-- v-memo: a row re-renders only when what it shows changes, not on every frame. -->
          <li v-for="item in queue" :key="item.key" v-memo="[item === track, item.liked, item.src, item.duration, item.title, item.titleZh, item.artist, titleLang, scenes.length, extraScenes.length, listSeen]">
            <button class="item" :class="{ missing: !item.src }" :aria-current="item === track" :title="item.src ? undefined : '没有音频，只切换画面'" @click="pick(item)">
              <img v-if="sceneById(item.scene)" loading="lazy" decoding="async" :src="listSeen ? thumb(sceneById(item.scene)!, item.liked) : undefined" alt="" :style="{ background: sceneById(item.scene)!.bg }">
              <span class="name"><span class="title" :title="item.title"><i>{{ item.title }}</i></span><em v-if="zh(item)" class="zh">{{ zh(item) }}</em><small v-if="item.artist">{{ item.artist }}</small></span>
              <Heart v-if="item.liked" class="liked"/><span v-if="item.duration" class="length">{{ stamp(item.duration) }}</span>
            </button>
          </li>
        </template>
        <template v-else>
          <li v-for="(s, i) in scenes" :key="s.id" v-memo="[i === index, songOf(s.id)?.liked, songOf(s.id)?.title, titleLang, listSeen]">
            <button class="item" :aria-current="i === index" @click="choose(i)">
              <img loading="lazy" decoding="async" :src="listSeen ? thumb(s, songOf(s.id)?.liked) : undefined" alt="" :style="{ background: s.bg }">
              <span class="name"><span class="title" :title="songOf(s.id)?.title ?? s.title"><i>{{ songOf(s.id)?.title ?? s.title }}</i></span><em v-if="songOf(s.id) && zh(songOf(s.id)!)" class="zh">{{ zh(songOf(s.id)!) }}</em></span><span class="length">{{ stamp(s.id) }}</span>
            </button>
          </li>
          <template v-if="imported.length">
            <li class="group">曲目</li>
            <li v-for="item in queue" :key="item.key">
              <button class="item" :aria-current="item === track" @click="pick(item)">
                <Music2 class="icon"/><span class="name"><span class="title" :title="item.title"><i>{{ item.title }}</i></span></span><Heart v-if="item.liked" class="liked"/>
              </button>
            </li>
          </template>
        </template>
      </ol>
    </aside>

    <Transition name="fade">
      <aside v-if="lyricsColumn" class="lyrics-panel" aria-label="歌词">
        <LyricsList :lines="lyrics" :index="lyricIndex" :translation="lyricMode === 'both'" :tr-only="lyricMode === 'tr'" :loading="lyricsLoading" :offset="track.lyricOffset" :head="lyricHead" @seek="seekLyric"/>
      </aside>
    </Transition>

    <section ref="playerEl" class="player" :class="{ hit, swaying }" :style="[motionStyle || {}, { translate: sway }]" aria-label="音乐播放器" @pointerdown.self="panel = ''" @pointerdown.passive="swipeDown" @pointermove.passive="swipeMove" @pointerup.passive="swipeUp" @pointercancel="swipeUp">
      <div class="topline row">
        <button class="focus-toggle" :aria-label="focus ? '退出专注歌词' : '专注歌词'" :title="mode === 'mv' ? '专注歌词（切到歌单模式，显示这首歌的歌词）' : focus ? '退出专注歌词' : '专注歌词'" :aria-pressed="focus" @click="toggleFocus"><ChevronDown/></button>
        <button aria-label="更多选项" title="更多选项" @click="togglePanel('more')"><EllipsisVertical/></button>
      </div>
      <div class="modes" role="group" aria-label="播放模式">
        <button aria-label="MV 模式" title="MV 模式：完整 MV，每秒一个场景" :aria-pressed="mode === 'mv'" @click="setMode('mv')">MV</button>
        <button aria-label="歌单模式" title="歌单模式：每首歌对应一个场景" :aria-pressed="mode === 'songs'" @click="setMode('songs')">歌单</button>
      </div>
      <div class="art" @click="panel = ''">
        <img v-if="scene?.urls && !loaded" class="poster" :src="thumb(scene, heartLiked)" alt="">
      </div>
      <img v-if="poster" :key="poster.src" class="cell-poster" :src="poster.src" :style="poster.style" fetchpriority="high" alt="">
      <div v-if="petalStyle" class="cell-poster" :style="petalStyle" aria-hidden="true"/>
      <MeltLights v-if="meltSweep && scene?.id === 1 && loaded && frame === holdFrame(scene)" :scene="scene" :layout="artLayout" @done="meltSweep = false"/>
      <BackgroundEffects v-if="mode === 'songs' && scene && (scene.id === 3 || scene.id === 17)" :key="scene.id"
        :scene="scene" :layout="artLayout" :settled="loaded && frame === 29" :playing="playing"/>
      <Hibikase v-if="mode === 'songs' && scene?.id === 21" :frame="frame" :layout="artLayout" :loaded="loaded" />
      <canvas ref="canvas" :style="{ width: (stageWidth / 728 * 100) + '%' }" :class="{ visible: loaded }" :aria-label="`${scene?.title ?? ''}场景动画`" />
      <div class="tools" :class="geometry ? 'skinned' : 'row'">
        <button aria-label="播放列表" :title="sidebarOpen ? '收起播放列表' : '展开播放列表'" :aria-expanded="sidebarOpen" :style="geometry && toolStyle('list')" @click="toggleSidebar">
          <i v-if="tool('list')" class="icon" :class="{ anim: tool('list')?.frames }" :style="iconStyle('list')"/><ListMusic v-else/>
        </button>
        <button class="like" :class="{ drawing: tool('heart')?.scribbleFrames, mv: mvHeart }" aria-label="喜欢" :title="likeTarget?.liked ? '取消喜欢' : '喜欢'" :aria-pressed="heartLiked" :disabled="!likeTarget" :style="geometry && toolStyle('heart')" @click="toggleLike">
          <span v-if="tool('heart')?.liked === 'kanji'" class="kanji" aria-hidden="true">
            <img v-for="part in ['top', 'core', 'bottom']" :key="part" :class="part" :src="skinFile(scene!.id, 'heart-' + part)" alt="">
            <img class="kokoro" :src="controlFile(27, 'heart-kokoro.svg')" alt="">
          </span>
          <BlossomHeart v-else-if="scene?.id === 16 && mode === 'songs'" :liked="heartLiked" :phase="petalPhase" :progress="petalReplay ? petalProgress : 1"/>
          <i v-else-if="tool('heart')" :key="tool('heart')?.scribbleFrames || ['bleed', 'vanish', 'reveal', 'water', 'stripes', 'fillin', 'drain', 'censor'].includes(tool('heart')?.liked ?? '') ? 'ink' : `${scene?.id}-${heartLiked}`" class="icon" :class="{ scribble: tool('heart')?.scribbleFrames, anim: tool('heart')?.frames, tint: heartLiked && tool('heart')?.liked === 'tint', bleed: tool('heart')?.liked === 'bleed', vanish: tool('heart')?.liked === 'vanish', reveal: tool('heart')?.liked === 'reveal', fillin: tool('heart')?.liked === 'fillin', drain: tool('heart')?.liked === 'drain', censor: tool('heart')?.liked === 'censor', water: tool('heart')?.liked === 'water', stripes: tool('heart')?.liked === 'stripes' }" :style="iconStyle('heart', heartLiked)"/>
          <svg v-else-if="scene?.id === 31 && heartLiked" class="rose-heart" viewBox="0 0 24 24" aria-hidden="true">
            <!-- Sampled from the two checker tiles on the held heart. -->
            <defs>
              <pattern id="rose-checks" patternUnits="userSpaceOnUse" width="8" height="8">
                <rect width="8" height="8" fill="#fdfdfd"/>
                <path d="M0 0h4v4H0zM4 4h4v4H4z" fill="#e5b8a9"/>
              </pattern>
            </defs>
            <path d="M12 21.5 3.2 13C-3 6.5 5.7-1.8 12 5.4 18.3-1.8 27 6.5 20.8 13Z" fill="url(#rose-checks)" stroke="#c4767e" stroke-width="1" stroke-linejoin="round"/>
          </svg>
          <Heart v-else-if="!scene?.sleeve" :class="{ liked: heartLiked }"/>
        </button>
        <button aria-label="投稿歌曲" title="投稿歌曲：上传一首歌和它的卡片、特效，审核通过后上线" :style="geometry && toolStyle('plus')" :aria-expanded="panel === 'share'" @click="openShare">
          <i v-if="tool('plus')" class="icon" :class="{ anim: tool('plus')?.frames }" :style="iconStyle('plus')"/><Plus v-else/>
        </button>
      </div>
      <div ref="progressEl" class="progress" :class="{ skinned: geometry, bold: timeStyle.bold, italic: timeStyle.italic, glow: timeStyle.glow, blur: timeStyle.blur, 'hide-end': timeStyle.hideEnd }" :style="progressStyle">
        <div v-if="geometry && scene" ref="barEl" class="bar" aria-hidden="true">
          <i v-if="offsets" class="motion-line" :style="{ backgroundImage: `url(${skinFile(scene.id, 'line')})` }"/>
          <i v-else-if="scene.id === 30" class="pencil-line" :style="{ backgroundImage: `url(${controlFile(scene.id, 'rest')})` }"/>
          <span v-else class="clip rest-clip"><i class="rest" :style="{ backgroundImage: `url(${controlFile(scene.id, 'rest')})` }"/></span>
          <i v-if="geometry.buffer" class="buffer" :style="{ backgroundImage: `url(${controlFile(scene.id, 'buffer')})` }"/>
          <span v-if="!offsets && scene.id !== 30" class="clip done-clip"><i class="done" :style="{ backgroundImage: `url(${controlFile(scene.id, 'done')})` }"/></span>
          <span class="knob-track"><img class="knob" :src="skinFile(scene.id, 'knob')" alt=""></span>
        </div>
        <input ref="rangeEl" type="range" min="0" :max="duration || 1" step="0.01" aria-label="播放进度" @input="scrub" @change="endScrub" @pointerup="endScrub" @pointercancel="endScrub" @blur="endScrub">
        <div class="times"><span>{{ stamp(time) }}</span><span>{{ stamp(duration) }}</span></div>
      </div>
      <button v-if="!wide && showLyrics && lyrics.length && !clean" class="lyric" aria-label="展开歌词" title="展开歌词" :data-line="lyric ? lyricIndex : -1" @click="lyricsOpen = true; panel = ''">
        <Transition name="lyric" mode="out-in">
          <div v-if="lyric" :key="lyricIndex">
            <p>{{ lyricMode === 'tr' ? lyric.tr || lyric.text : lyric.text }}</p>
            <p v-if="lyricMode === 'both' && lyric.tr" class="tr">{{ lyric.tr }}</p>
          </div>
          <!-- Before the first line: the song name. -->
          <div v-else-if="lyricIndex < 0 && lyricHead" key="head" class="title">
            <p>{{ lyricHead.title }}</p>
            <p v-if="lyricHead.zh" class="zh">{{ lyricHead.zh }}</p>
          </div>
        </Transition>
      </button>
      <div v-if="geometry && scene" class="transport skinned">
        <button :aria-label="sceneSteps ? '上一场景' : '上一首'" :style="buttonStyle(geometry.buttons.prev)" @click="step(-1)"><img :src="skinFile(scene.id, 'prev')" alt=""></button>
        <button class="play" :class="{ buffering }" :aria-label="shownPlaying ? '暂停' : '播放'" :style="buttonStyle(geometry.buttons[shownPlaying ? 'pause' : 'play'])" @click="toggle"><img :src="skinFile(scene.id, shownPlaying ? 'pause' : 'play')" alt=""></button>
        <button :aria-label="sceneSteps ? '下一场景' : '下一首'" :style="buttonStyle(geometry.buttons.next)" @click="step(1)"><img :src="skinFile(scene.id, 'next')" alt=""></button>
      </div>
      <div v-else class="transport row">
        <button :aria-label="sceneSteps ? '上一场景' : '上一首'" @click="step(-1)"><svg viewBox="0 0 32 32"><path d="M3 6h3v9L17 7v8L29 7v18l-12-8v8L6 17v9H3z"/></svg></button>
        <button class="play" :class="{ buffering }" :aria-label="shownPlaying ? '暂停' : '播放'" @click="toggle"><Pause v-if="shownPlaying"/><Play v-else/></button>
        <button :aria-label="sceneSteps ? '下一场景' : '下一首'" @click="step(1)"><svg viewBox="0 0 32 32"><path d="M29 6h-3v9L15 7v8L3 7v18l12-8v8l11-8v9h3z"/></svg></button>
      </div>
    </section>

    <Transition name="pop">
    <aside v-if="panel === 'share'" class="sheet share" role="dialog" aria-label="参与项目">
      <div class="heading"><b>参与项目</b><button aria-label="关闭" @click="panel = ''"><X/></button></div>
      <section class="group">
        <h3>开源地址</h3>
        <a class="option" :href="REPO" target="_blank" rel="noopener"><Code/><span class="label"><b>GitHub 仓库</b><small>{{ REPO.replace('https://', '') }}</small></span></a>
      </section>
      <section class="group">
        <h3>上传方式</h3>
        <button class="option" @click="openSubmit"><Plus/><span class="label"><b>在线投稿</b><small>上传歌曲、卡片和特效，审核通过后上线</small></span></button>
        <a class="option" :href="REPO + '/blob/main/docs/SUBMIT.md'" target="_blank" rel="noopener"><FolderOpen/><span class="label"><b>投稿说明</b><small>资源包格式与制作方法</small></span></a>
      </section>
    </aside>
    <aside v-else-if="panel" class="sheet" aria-label="播放设置">
      <div class="heading"><b>设置</b><button aria-label="关闭" @click="panel = ''"><X/></button></div>
      <section class="group">
        <h3>播放模式</h3>
        <div class="segmented" role="radiogroup" aria-label="播放模式">
          <template v-if="mode === 'songs'">
            <button v-for="[value, label] in orders" :key="value" role="radio" :aria-checked="order === value" @click="order = value">{{ label }}</button>
          </template>
          <template v-else>
            <button role="radio" :aria-checked="mvLoop" @click="mvLoop = true">循环播放</button>
            <button role="radio" :aria-checked="!mvLoop" @click="mvLoop = false">播放一次</button>
          </template>
        </div>
      </section>
      <section v-if="mode === 'songs'" class="group">
        <h3>歌词</h3>
        <div class="segmented" role="radiogroup" aria-label="歌词">
          <button v-for="value in lyricModes" :key="value" role="radio" :aria-checked="lyricMode === value" @click="lyricMode = value">{{ lyricLabels[value] }}</button>
        </div>
      </section>
      <button v-if="warmer.supported && !embed" class="option" :disabled="artCached" :aria-pressed="cachingArt" @click="warmer.toggle()">
        <Download/>{{ cacheLabel }}
      </button>
      <button class="option" aria-label="添加本地音乐" @click="panel = ''; files?.click()"><FolderOpen/>添加本地音乐</button>
      <!-- Hiding closes the sheet so the result shows at once (⋮ stays to bring it back). -->
      <button class="option" :aria-pressed="clean" @click="clean = !clean; if (clean) panel = ''">
        <Eye v-if="clean"/><EyeOff v-else/>{{ clean ? '显示界面' : '隐藏界面' }}
      </button>
      <button v-if="canFullscreen" class="option" :aria-pressed="fullscreen" @click="toggleFullscreen">
        <Minimize v-if="fullscreen"/><Maximize v-else/>{{ fullscreen ? '退出全屏' : '全屏' }}
      </button>
      <button v-if="!standalone && !embed" class="option" :aria-expanded="installHelp" @click="install"><SquarePlus/>添加到主屏幕</button>
      <div v-if="installHelp" class="install-help" role="note">
        <template v-if="ios">
          <p>1. 点 Safari 的分享按钮 <Share class="inline"/>（底部或地址栏旁）</p>
          <p>2. 在列表里选「添加到主屏幕」</p>
          <p>3. 点「添加」，之后从桌面图标打开，全屏播放</p>
        </template>
        <template v-else-if="canPrompt === false">
          <p>在浏览器菜单里选「安装应用」或「添加到主屏幕」（Chrome、Edge）；Mac 上的 Safari 用「文件 → 添加到程序坞」。</p>
        </template>
      </div>
      <!-- Contributing and the repository live in the + sheet (share), not here. -->
    </aside>
    </Transition>

    <Transition name="rise">
      <section v-if="lyricsOpen" ref="sheetEl" class="lyrics-sheet" role="dialog" aria-label="歌词">
        <div class="lyrics-head" @pointerdown="sheetDown" @pointermove="sheetMove" @pointerup="sheetUp" @pointercancel="sheetUp">
          <span class="name"><b>{{ track.title }}<em v-if="zh(track)" class="zh">{{ zh(track) }}</em></b><small v-if="track.artist">{{ track.artist }}</small></span>
          <button aria-label="关闭歌词" title="关闭歌词" @click="lyricsOpen = false"><X/></button>
        </div>
        <LyricsList :lines="lyrics" :index="lyricIndex" :translation="lyricMode === 'both'" :tr-only="lyricMode === 'tr'" :loading="lyricsLoading" :offset="track.lyricOffset" :head="lyricHead" no-title @seek="seekLyric"/>
      </section>
    </Transition>
    <div v-if="notice" class="notice" role="status">{{ notice }}</div>
  </main>
</template>
