<script setup lang="ts">
import { onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { layoutDefaults, layoutFields, layoutKey, onLayoutChange, onTitleLangChange, parseLayout, readLayout, readTitleLang, saveLayout,
  saveTitleLang, titleLangs, readResumeIntro, saveResumeIntro, onResumeIntroChange, type Layout } from '../layout'
import { loadScenes, type Scene } from '../stage'

// Every change is saved at once; open players (and the preview iframe) pick it up
// through the storage event.
const layout = reactive<Layout>(readLayout())
watch(layout, () => saveLayout(layout))
// Song-name language for the player: 日文 or 日文 + 中文 (default).
const titleLang = ref(readTitleLang())
watch(titleLang, value => saveTitleLang(value))
const resumeIntro = ref(readResumeIntro())
watch(resumeIntro, value => saveResumeIntro(value))
const status = ref<{ text: string, error: boolean }>()
function report(text: string, error = false) { status.value = { text, error } }
function reset() {
  Object.assign(layout, layoutDefaults)
  report('已恢复默认布局')
}

function exported() { return JSON.stringify(layout, null, 2) }
function download() {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([exported()], { type: 'application/json' }))
  link.download = 'miku-layout.json'
  link.click()
  URL.revokeObjectURL(link.href)
  report('已下载 miku-layout.json')
}
async function copy() {
  try {
    await navigator.clipboard.writeText(exported())
    report('已复制到剪贴板')
  } catch { report('无法写入剪贴板，请改用下载', true) }
}

const importText = ref('')
const importFile = ref<HTMLInputElement>()
function importLayout(text: string) {
  let input: unknown
  try { input = JSON.parse(text) } catch { return report('不是有效的 JSON', true) }
  const { layout: next, found } = parseLayout(input)
  if (!found) return report(`没有找到可用的布局字段（${layoutFields.map(([key]) => key).join('、')}）`, true)
  const source = input as Record<string, unknown>
  const adjusted = layoutFields.filter(([key]) => key in source && source[key] !== next[key]).map(([, label]) => label)
  Object.assign(layout, next)
  importText.value = ''
  report(adjusted.length ? `已导入；${adjusted.join('、')}超出范围或无效，已修正` : `已导入 ${found} 项设置`)
}
async function importChosenFile() {
  const file = importFile.value?.files?.[0]
  if (!file) return
  importLayout(await file.text())
  importFile.value!.value = ''
}

// Preview: the player in an iframe (?embed=1); the scene is sent by postMessage.
const preview = ref<HTMLIFrameElement>()
const scenes = ref<Scene[]>([])
const previewScene = ref(0)
// The cover square spans [176, 466]–[904, 1194] in design space; atlas boxes reaching
// well past it are the characters that stick out of the cover.
function sticksOut({ box: [x, y, w, h] }: Scene) { return x < 136 || y < 426 || x + w > 944 || y + h > 1234 }
function sendScene() { preview.value?.contentWindow?.postMessage({ previewScene: previewScene.value }, location.origin) }
watch(previewScene, sendScene)
let stopLayoutSync = () => {}, stopTitleSync = () => {}, stopIntroSync = () => {}
onMounted(async () => {
  stopLayoutSync = onLayoutChange(next => Object.assign(layout, next))
  stopTitleSync = onTitleLangChange(next => { titleLang.value = next })
  stopIntroSync = onResumeIntroChange(next => { resumeIntro.value = next })
  try {
    scenes.value = await loadScenes()
    previewScene.value = scenes.value.find(sticksOut)?.id ?? 0
  } catch { report('场景清单加载失败', true) }
})
onUnmounted(() => { stopLayoutSync(); stopTitleSync(); stopIntroSync() })
</script>

<template>
  <div class="admin">
    <section class="controls">
      <h1>布局管理</h1>
      <p class="note"><a href="review.html">投稿审核 →</a></p>
      <p class="note">全局布局，所有场景共用，保存在本机 localStorage（<code>{{ layoutKey }}</code>）。已打开的播放器会立即生效。</p>
      <label v-for="[key, title, min, max] in layoutFields" :key="key" class="field">
        <span>{{ title }}</span><output>{{ layout[key] }}{{ key === 'x' || key === 'y' ? '' : key === 'cardSize' ? '% 窗口高度' : '%' }}</output>
        <input type="range" :aria-label="title" v-model.number="layout[key]" :min="min" :max="max">
      </label>
      <button class="wide" @click="reset">恢复默认</button>

      <h2>歌名显示</h2>
      <div class="segmented" role="radiogroup" aria-label="歌名显示">
        <label v-for="[value, label] in titleLangs" :key="value">
          <input type="radio" name="title-lang" :value="value" v-model="titleLang">{{ label }}
        </label>
      </div>
      <p class="note">选“日文 + 中文”时，播放列表、手机歌词页和系统媒体控制里会附上中文名。</p>

      <h2>暂停后恢复播放</h2>
      <div class="segmented" role="radiogroup" aria-label="暂停后恢复播放">
        <label><input type="radio" name="resume-intro" :value="false" v-model="resumeIntro">直接继续</label>
        <label><input type="radio" name="resume-intro" :value="true" v-model="resumeIntro">重播出场动画</label>
      </div>
      <p class="note">歌单模式下，暂停后再播放时是否重播卡片的出场动画。设置保存在本浏览器。</p>

      <h2>导出</h2>
      <div class="buttons">
        <button @click="download">下载 JSON</button>
        <button @click="copy">复制到剪贴板</button>
      </div>

      <h2>导入</h2>
      <textarea v-model="importText" aria-label="布局 JSON" rows="5" spellcheck="false" placeholder='{"character": 100, "controls": 100, "progress": 100, "x": 0, "y": 0}' />
      <div class="buttons">
        <button :disabled="!importText.trim()" @click="importLayout(importText)">导入粘贴的 JSON</button>
        <button @click="importFile?.click()">选择文件…</button>
      </div>
      <input ref="importFile" hidden type="file" accept=".json,application/json" aria-label="选择布局文件" @change="importChosenFile">
      <p v-if="status" class="status" :class="{ error: status.error }" role="status">{{ status.text }}</p>
    </section>

    <section class="preview">
      <div class="preview-bar">
        <b>实时预览</b>
        <label>场景
          <select v-model.number="previewScene" aria-label="预览场景">
            <option v-for="s in scenes" :key="s.id" :value="s.id">{{ String(s.id).padStart(2, '0') }} {{ s.title }}{{ sticksOut(s) ? ' · 伸出封面' : '' }}</option>
          </select>
        </label>
      </div>
      <iframe ref="preview" src="./?embed=1" title="播放器预览" @load="sendScene" />
    </section>
  </div>
</template>

<style>
body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, 'Helvetica Neue', Arial, 'PingFang SC', sans-serif; color: #16191b; background: #f3f5f6 }
* { box-sizing: border-box }
</style>

<style scoped>
.admin { display: grid; grid-template-columns: minmax(300px, 360px) 1fr; gap: 20px; height: 100dvh; padding: 20px }
.controls { overflow: auto; background: white; border-radius: 18px; padding: 22px 24px; box-shadow: 0 4px 24px #1c31320d }
h1 { font-size: 22px; margin: 0 0 6px }
h2 { font-size: 15px; margin: 26px 0 10px }
.note { font-size: 13px; line-height: 1.5; color: #687275; margin: 0 0 8px }
code { font-size: 12px }
.field { display: grid; grid-template-columns: 1fr auto; gap: 6px; margin-top: 16px; font-size: 14px; font-weight: 500 }
.field input { grid-column: 1 / -1; width: 100%; margin: 0; accent-color: #171d20; cursor: pointer }
output { font-variant-numeric: tabular-nums; color: #626a70 }
button { font: inherit; font-size: 14px; color: inherit; border: 0; border-radius: 10px; min-height: 38px; padding: 0 14px; background: #eef1f2; cursor: pointer }
button:hover:not(:disabled) { background: #e2e7e9 }
button:disabled { opacity: .45; cursor: default }
button:focus-visible, input:focus-visible, textarea:focus-visible, select:focus-visible { outline: 2px solid #171d20; outline-offset: 2px }
.wide { width: 100%; margin-top: 22px }
.buttons { display: flex; flex-wrap: wrap; gap: 8px }
textarea { width: 100%; font: 12px/1.5 ui-monospace, Menlo, monospace; border: 1px solid #d9dfe1; border-radius: 10px; padding: 10px; margin-bottom: 8px; resize: vertical }
.status { font-size: 13px; color: #1d7a4b; margin: 14px 0 0 }
.status.error { color: #c0392b }
.preview { display: flex; flex-direction: column; min-width: 0; background: white; border-radius: 18px; overflow: hidden; box-shadow: 0 4px 24px #1c31320d }
.preview-bar { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 16px; font-size: 14px; border-bottom: 1px solid #eef1f2 }
.preview-bar label { display: flex; align-items: center; gap: 8px }
select { font: inherit; padding: 6px 8px; border-radius: 8px; border: 1px solid #d9dfe1; background: white; max-width: 60vw }
iframe { flex: 1; width: 100%; border: 0; display: block }
@media (max-width: 800px) {
  .admin { grid-template-columns: 1fr; height: auto; padding: 12px; gap: 12px }
  .controls { overflow: visible }
  .preview iframe { flex: none; height: 80dvh }
}
.segmented { display: flex; gap: 6px; margin: 4px 0 6px }
.segmented label { flex: 1; display: flex; align-items: center; justify-content: center; gap: 6px; padding: 8px 10px; border: 1px solid #dfe4e6; border-radius: 10px; cursor: pointer; font-size: 14px }
.segmented label:has(input:checked) { border-color: #16191b; background: #16191b; color: #fff }
.segmented input { position: absolute; opacity: 0; pointer-events: none }
</style>
