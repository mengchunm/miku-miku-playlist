// The global character/controls layout, shared by the player (read-only) and
// admin.html (editor). Stored as JSON in localStorage under layoutKey.
export const layoutKey = 'miku-layout-v2'
// cardSize: the player card's height as a percentage of the window height (relative, so a
// high-resolution small screen and a large one show it at the same proportion).
export const layoutDefaults = { character: 100, controls: 100, progress: 100, x: 0, y: 0, cardSize: 44 }
export type Layout = typeof layoutDefaults
export type LayoutKey = keyof Layout
// [key, label, min, max]; x and y are design-space pixels, the rest percentages.
export const layoutFields: readonly (readonly [LayoutKey, string, number, number])[] = [
  ['character', '人物大小', 50, 140], ['controls', '按钮大小', 75, 145], ['progress', '进度条宽度', 60, 115],
  ['x', '水平位置', -240, 240], ['y', '垂直位置', -300, 300], ['cardSize', '卡片大小', 30, 60],
]

// Clamps every known field into range and rounds it; missing or non-numeric
// fields fall back to the defaults. `found` counts the fields taken from input.
export function parseLayout(input: unknown): { layout: Layout, found: number } {
  const layout = { ...layoutDefaults }
  let found = 0
  if (input && typeof input === 'object' && !Array.isArray(input)) {
    for (const [key, , low, high] of layoutFields) {
      const n = (input as Record<string, unknown>)[key]
      if (typeof n !== 'number' || !Number.isFinite(n)) continue
      layout[key] = Math.round(Math.min(high, Math.max(low, n)))
      found++
    }
  }
  return { layout, found }
}

function parseStored(text: string | null) {
  try { return parseLayout(JSON.parse(text || '{}')).layout } catch { return { ...layoutDefaults } }
}

export function readLayout(): Layout {
  try { return parseStored(localStorage.getItem(layoutKey)) } catch { return { ...layoutDefaults } /* private browsing */ }
}

export function saveLayout(layout: Layout) {
  try { localStorage.setItem(layoutKey, JSON.stringify(parseLayout(layout).layout)) } catch { /* session only */ }
}

// Fires when another document of this origin (admin.html, another tab) saves a layout.
export function onLayoutChange(callback: (layout: Layout) => void) {
  const listener = (e: StorageEvent) => {
    if (e.key === layoutKey || e.key === null) callback(parseStored(e.newValue))
  }
  window.addEventListener('storage', listener)
  return () => window.removeEventListener('storage', listener)
}

// How song names are shown: Japanese only or Japanese with the Chinese
// name (default). Set in admin.html; open players follow through the storage event.
export type TitleLang = 'ja' | 'ja-zh'
export const titleLangKey = 'miku-title-lang'
export const titleLangs: readonly (readonly [TitleLang, string])[] = [['ja', '日文'], ['ja-zh', '日文 + 中文']]

export function readTitleLang(): TitleLang {
  try { return localStorage.getItem(titleLangKey) === 'ja' ? 'ja' : 'ja-zh' } catch { return 'ja-zh' }
}

export function saveTitleLang(value: TitleLang) {
  try { localStorage.setItem(titleLangKey, value) } catch { /* session only */ }
}

export function onTitleLangChange(callback: (value: TitleLang) => void) {
  const listener = (e: StorageEvent) => {
    if (e.key === titleLangKey || e.key === null) callback(e.newValue === 'ja' ? 'ja' : 'ja-zh')
  }
  window.addEventListener('storage', listener)
  return () => window.removeEventListener('storage', listener)
}

// Pause → play replays the card's intro (songs mode). Off unless turned on in
// admin.html; open players follow through the storage event.
export const resumeIntroKey = 'miku-resume-intro'

export function readResumeIntro(): boolean {
  try { return localStorage.getItem(resumeIntroKey) === '1' } catch { return false }
}

export function saveResumeIntro(on: boolean) {
  try { localStorage.setItem(resumeIntroKey, on ? '1' : '0') } catch { /* session only */ }
}

export function onResumeIntroChange(callback: (on: boolean) => void) {
  const listener = (e: StorageEvent) => {
    if (e.key === resumeIntroKey || e.key === null) callback(e.newValue === '1')
  }
  window.addEventListener('storage', listener)
  return () => window.removeEventListener('storage', listener)
}
