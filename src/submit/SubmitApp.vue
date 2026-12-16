<script setup lang="ts">
// submit.html: send a song (audio, card, optional lyrics and controls) for review.
// 快速投稿 builds the package from a form; 上传资源包 takes a folder or zip made to
// docs/SUBMIT.md (shown under 规范教程). Either way the package is checked here with the
// server's own rules (spec.ts) and previewed in the real player before it is uploaded.
import { computed, onMounted, onUnmounted, reactive, ref, shallowRef, watch } from 'vue'
import guide from 'virtual:submit-guide'
import { LIMITS, type Checked, type SongSpec } from './spec'
import { audioDuration, check, complete, find, fitBox, limitImage, previewEntry, readPicked, readZip, suggestColors, upload, videoAtlas, type Files } from './pack'

type Tab = 'quick' | 'package' | 'guide' | 'mine'
const tab = ref<Tab>(location.hash.startsWith('#code=') ? 'mine' : 'quick')

// ---------- quick form ----------
const form = reactive({ title: '', titleZh: '', composer: '', singer: '初音ミク', paper: '#fcfcfc', ink: '#111316', offset: 0, note: '',
  cardKind: 'image' as 'image' | 'video' | 'atlas', cols: 6, rows: 5, videoStart: 0 })
const quick = reactive<{ audio?: File, card?: File, lrc?: File, tr?: File }>({})
const busy = ref(''), progress = ref(0)
const colorsTouched = ref(false)
function pickFile(key: keyof typeof quick, e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0]
  quick[key] = file
  if (key === 'audio' && file && !form.title) form.title = file.name.replace(/\.[^.]+$/, '')
  if (key === 'card' && file && !colorsTouched.value && form.cardKind !== 'video')
    suggestColors(file, form.cardKind === 'atlas' ? form.cols : 1, form.cardKind === 'atlas' ? form.rows : 1).then(c => { form.paper = c.paper; form.ink = c.ink }).catch(() => {})
}
const names = (text: string) => text.split(/[,，、/]/).map(s => s.trim()).filter(Boolean)

async function buildQuick(): Promise<{ files: Files, song: SongSpec }> {
  if (!quick.audio) throw new Error('请选择音频文件')
  if (!quick.card) throw new Error(form.cardKind === 'video' ? '请选择视频片段' : '请选择卡片图片')
  const ext = (f: File) => (f.name.split('.').pop() ?? '').toLowerCase()
  const files: Files = new Map()
  files.set(`audio.${ext(quick.audio) === 'jpeg' ? 'jpg' : ext(quick.audio)}`, quick.audio)
  const song: SongSpec = { spec: 1, title: form.title.trim(), composer: names(form.composer), colors: { paper: form.paper, ink: form.ink } }
  if (form.titleZh.trim()) song.title_zh = form.titleZh.trim()
  if (names(form.singer).length) song.singer = names(form.singer)
  if (form.offset) song.lyric_offset = Number(form.offset)
  if (form.note.trim()) song.note = form.note.trim()
  if (form.cardKind === 'video') {
    busy.value = '正在从视频截取 30 帧…'
    const atlas = await videoAtlas(quick.card, Number(form.videoStart) || 0, p => { progress.value = p })
    files.set('card.webp', atlas.blob)
    song.card = { cols: atlas.cols, rows: atlas.rows, box: atlas.box }
    if (!colorsTouched.value) Object.assign(form, await suggestColors(atlas.blob, 6, 5)), song.colors = { paper: form.paper, ink: form.ink }
  } else {
    const cols = form.cardKind === 'atlas' ? Number(form.cols) : 1, rows = form.cardKind === 'atlas' ? Number(form.rows) : 1
    const limited = await limitImage(quick.card, LIMITS.atlasSide)
    if (limited.scaled) warnings.value.push(`卡片图大于 ${LIMITS.atlasSide} px，已等比缩小到 ${limited.width}×${limited.height}`)
    files.set(limited.scaled ? 'card.webp' : `card.${ext(quick.card) === 'jpeg' ? 'jpg' : ext(quick.card)}`, limited.blob)
    song.card = { cols, rows, box: fitBox(limited.width / cols, limited.height / rows) }
  }
  if (quick.lrc) files.set('lyrics.lrc', quick.lrc)
  if (quick.tr) files.set('translation.lrc', quick.tr)
  return { files, song }
}

// ---------- package ----------
const packageFiles = shallowRef<Files>()
const dragging = ref(false)
async function takePackage(list: File[]) {
  result.value = undefined
  stopPreview()
  try {
    busy.value = '正在读取资源包…'
    packageFiles.value = list.length === 1 && /\.zip$/i.test(list[0].name) ? await readZip(list[0]) : readPicked(list)
    await prepare()
  } catch (e) { error.value = (e as Error).message } finally { busy.value = '' }
}
function onPicked(e: Event) {
  const input = e.target as HTMLInputElement
  const list = Array.from(input.files ?? [])
  input.value = ''
  if (list.length) takePackage(list)
}
function onDrop(e: DragEvent) {
  dragging.value = false
  const list = Array.from(e.dataTransfer?.files ?? [])
  if (list.length) takePackage(list)
}

// ---------- check + preview ----------
const result = ref<Checked>(), error = ref(''), warnings = ref<string[]>([])
// Plain (not reactive) objects: they are posted to the preview frame, which cannot clone proxies.
const ready = shallowRef<{ files: Files, song: SongSpec }>()
const frame = ref<HTMLIFrameElement>()
let dispose = () => {}
function stopPreview() { dispose(); dispose = () => {}; ready.value = undefined }
async function prepare() {
  error.value = ''
  warnings.value = []
  stopPreview()
  try {
    let files: Files, song: SongSpec
    if (tab.value === 'quick') ({ files, song } = await buildQuick())
    else {
      files = new Map(packageFiles.value)
      const json = files.get('song.json')
      if (!json) throw new Error('资源包里没有 song.json')
      try { song = JSON.parse(await json.text()) } catch { throw new Error('song.json 不是有效的 JSON') }
    }
    busy.value = '正在检查…'
    if (song?.colors) await complete(files, song)
    result.value = await check(files, song)
    result.value.warnings.unshift(...warnings.value)
    const audio = find(files, 'audio')
    if (audio && !(await audioDuration(files.get(audio)!))) result.value.warnings.push('这个浏览器无法播放该音频格式，预览里可能没有声音（服务器会再检查一次）')
    if (result.value.errors.length) return
    ready.value = { files, song }
    showPreview()
  } catch (e) { error.value = (e as Error).message } finally { busy.value = ''; progress.value = 0 }
}
const previewLoaded = ref(false)
function showPreview() {
  if (!ready.value || !frame.value || !previewLoaded.value) return
  dispose()
  const made = previewEntry(ready.value.files, ready.value.song)
  dispose = made.dispose
  frame.value.contentWindow?.postMessage({ previewSong: made.entry }, location.origin)
}
watch(tab, () => { result.value = undefined; error.value = ''; stopPreview() })

// ---------- upload ----------
const rights = ref(false), contact = ref('')
const done = ref<{ code: string, title: string }>()
async function send() {
  if (!ready.value) return
  if (!rights.value) { error.value = '请先确认你有权分享这首歌'; return }
  error.value = ''
  busy.value = '正在上传…'
  progress.value = 0
  try {
    const { code } = await upload(ready.value.files, { rights: 'yes', contact: contact.value.trim() }, p => { progress.value = p })
    remember({ code, title: ready.value.song.title, created: new Date().toISOString() })
    done.value = { code, title: ready.value.song.title }
    stopPreview()
    result.value = undefined
  } catch (e) { error.value = (e as Error).message } finally { busy.value = ''; progress.value = 0 }
}
const total = computed(() => ready.value ? [...ready.value.files.values()].reduce((n, b) => n + b.size, 0) : 0)
const mb = (n: number) => `${(n / 2 ** 20).toFixed(1)} MB`

// ---------- my submissions ----------
interface Mine { code: string, title: string, created: string, status?: string, reason?: string }
const mineKey = 'miku-submissions'
const mine = ref<Mine[]>((() => { try { return JSON.parse(localStorage.getItem(mineKey) || '[]') } catch { return [] } })())
function saveMine() { try { localStorage.setItem(mineKey, JSON.stringify(mine.value.map(({ code, title, created }) => ({ code, title, created })))) } catch { /* private mode */ } }
function remember(item: Mine) { mine.value = [item, ...mine.value.filter(m => m.code !== item.code)]; saveMine() }
const STATUS: Record<string, string> = { pending: '待审核', approved: '已通过，已上线', rejected: '已退回', withdrawn: '已撤回', removed: '已下架' }
async function refresh(item: Mine) {
  try {
    const r = await fetch(new URL(`api/submissions/${encodeURIComponent(item.code)}`, document.baseURI), { cache: 'no-store' })
    const data = await r.json()
    if (!r.ok) { item.status = 'unknown'; item.reason = data.error; return }
    Object.assign(item, { status: data.status, reason: data.reason, title: data.title })
  } catch { item.status = 'unknown'; item.reason = '网络错误' }
}
async function withdraw(item: Mine) {
  if (!confirm(`撤回「${item.title}」？撤回后文件会被删除。`)) return
  const r = await fetch(new URL(`api/submissions/${encodeURIComponent(item.code)}/withdraw`, document.baseURI), { method: 'POST' })
  if (r.ok) refresh(item)
  else item.reason = (await r.json().catch(() => ({}))).error
}
const lookup = ref('')
function addLookup() {
  const code = lookup.value.trim().replace(/^.*#code=/, '')
  if (!code) return
  const item: Mine = { code, title: '（查询中）', created: new Date().toISOString() }
  remember(item)
  lookup.value = ''
  refresh(mine.value[0])
}
watch(tab, value => { if (value === 'mine') mine.value.forEach(refresh) })

onMounted(() => {
  const code = location.hash.match(/^#code=([\w-]+)/)?.[1]
  if (code && !mine.value.some(m => m.code === code)) remember({ code, title: '（查询中）', created: new Date().toISOString() })
  if (tab.value === 'mine') mine.value.forEach(refresh)
})
onUnmounted(() => dispose())
</script>

<template>
  <div class="submit">
    <header>
      <div class="top"><a class="back" href="./">← 返回播放器</a><a class="back" href="https://github.com/mengchunm/miku-miku-playlist" target="_blank" rel="noopener">GitHub 开源仓库</a></div>
      <h1>投稿歌曲</h1>
      <p>上传一首歌和它的卡片、控件与点赞特效，管理员审核通过后，所有人都能在歌单里听到。</p>
      <nav role="tablist">
        <button v-for="[value, label] in ([['quick', '快速投稿'], ['package', '上传资源包'], ['guide', '规范教程'], ['mine', '我的投稿']] as [Tab, string][])" :key="value"
          role="tab" :aria-selected="tab === value" @click="tab = value; done = undefined">{{ label }}</button>
      </nav>
    </header>

    <section v-if="done" class="card done">
      <h2>已提交「{{ done.title }}」</h2>
      <p>查询码（请保存）：<code>{{ done.code }}</code></p>
      <p>审核结果可以在「我的投稿」查看，或者打开 <a :href="`submit.html#code=${done.code}`">这个链接</a>。</p>
      <button class="primary" @click="done = undefined">再投一首</button>
    </section>

    <main v-else-if="tab === 'quick' || tab === 'package'" class="work">
      <div class="left">
        <form v-if="tab === 'quick'" class="card" @submit.prevent="prepare">
          <label><span>音频 <b>*</b></span><input type="file" accept="audio/*,.mp3,.m4a,.flac,.wav,.ogg,.opus,.aac" required @change="pickFile('audio', $event)">
            <small>原样上传，不转码。最大 {{ LIMITS.audio / 2 ** 20 }} MB。</small></label>
          <div class="pair">
            <label><span>歌名（原名） <b>*</b></span><input v-model="form.title" required maxlength="120"></label>
            <label>中文名<input v-model="form.titleZh" maxlength="120"></label>
          </div>
          <div class="pair">
            <label><span>作曲 / P 主 <b>*</b></span><input v-model="form.composer" required placeholder="多人用逗号分隔"></label>
            <label>演唱<input v-model="form.singer" placeholder="多人用逗号分隔"></label>
          </div>
          <fieldset>
            <legend>卡片</legend>
            <div class="seg">
              <label><input v-model="form.cardKind" type="radio" value="image">静态图片</label>
              <label><input v-model="form.cardKind" type="radio" value="video">视频片段（截取 1 秒做动画）</label>
              <label><input v-model="form.cardKind" type="radio" value="atlas">动画拼图</label>
            </div>
            <label><span>{{ form.cardKind === 'video' ? '视频（mp4 / webm）' : '图片（webp / png / jpg）' }} <b>*</b></span>
              <input :key="form.cardKind" type="file" :accept="form.cardKind === 'video' ? 'video/*' : 'image/webp,image/png,image/jpeg'" required @change="pickFile('card', $event)"></label>
            <label v-if="form.cardKind === 'video'">从第几秒开始<input v-model.number="form.videoStart" type="number" min="0" step="0.1"></label>
            <div v-if="form.cardKind === 'atlas'" class="pair">
              <label>列数<input v-model.number="form.cols" type="number" min="1" max="30"></label>
              <label>行数<input v-model.number="form.rows" type="number" min="1" max="30"></label>
            </div>
            <small>静态图会完整放进封面，不裁剪。动画拼图的格式见「规范教程」。</small>
          </fieldset>
          <div class="pair colors">
            <label>背景色<input v-model="form.paper" type="color" @input="colorsTouched = true"></label>
            <label>文字 / 控件色<input v-model="form.ink" type="color" @input="colorsTouched = true"></label>
          </div>
          <fieldset>
            <legend>歌词（可选）</legend>
            <label>LRC 歌词（可以是双语 LRC）<input type="file" accept=".lrc,text/plain" @change="pickFile('lrc', $event)"></label>
            <label>单独的翻译 LRC<input type="file" accept=".lrc,text/plain" @change="pickFile('tr', $event)"></label>
            <label>歌词偏移（秒）<input v-model.number="form.offset" type="number" step="0.01"></label>
          </fieldset>
          <label>给审核员的备注<textarea v-model="form.note" maxlength="1000" rows="2"/></label>
          <button class="primary" type="submit" :disabled="!!busy">检查并预览</button>
        </form>

        <div v-else class="card">
          <div class="drop" :class="{ dragging }" @dragover.prevent="dragging = true" @dragleave="dragging = false" @drop.prevent="onDrop">
            <p>把资源包文件夹或 .zip 拖到这里</p>
            <div class="row">
              <label class="button">选择 zip<input type="file" accept=".zip" hidden @change="onPicked"></label>
              <label class="button">选择文件夹<input type="file" webkitdirectory hidden @change="onPicked"></label>
            </div>
            <small>格式见「规范教程」。可以先下载 <a href="submit/song-template.zip" download>示例资源包</a>。</small>
          </div>
          <button v-if="packageFiles" class="primary" :disabled="!!busy" @click="prepare">重新检查</button>
        </div>

        <p v-if="busy" class="busy">{{ busy }}<progress v-if="progress" :value="progress" max="1"/></p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <section v-if="result" class="card report">
          <h2>{{ result.errors.length ? `有 ${result.errors.length} 个问题需要修改` : '检查通过' }}</h2>
          <ul v-if="result.errors.length" class="errors"><li v-for="item in result.errors" :key="item">{{ item }}</li></ul>
          <ul v-if="result.warnings.length" class="warnings"><li v-for="item in result.warnings" :key="item">{{ item }}</li></ul>
          <template v-if="ready">
            <p class="files">共 {{ ready.files.size }} 个文件，{{ mb(total) }}：{{ [...ready.files.keys()].join('、') }}</p>
            <label class="check"><input v-model="rights" type="checkbox">我确认有权分享这首歌的音频和图片（自己的作品，或已获得授权、允许转载）。通过审核后，它会公开播放。</label>
            <label>联系方式（可选，仅审核员可见）<input v-model="contact" maxlength="100"></label>
            <button class="primary" :disabled="!!busy || !rights" @click="send">提交审核</button>
          </template>
        </section>
      </div>
      <div class="right">
        <iframe ref="frame" src="index.html?embed=1" title="播放器预览" @load="previewLoaded = true; showPreview()"/>
        <small>{{ ready ? '预览：点播放试听，点红心看点赞特效' : '检查通过后，这里用真实播放器预览' }}</small>
      </div>
    </main>

    <article v-else-if="tab === 'guide'" class="card guide" v-html="guide"/>

    <section v-else class="card mine">
      <form class="row" @submit.prevent="addLookup">
        <input v-model="lookup" placeholder="输入查询码查看投稿状态">
        <button class="primary" type="submit">查询</button>
      </form>
      <p v-if="!mine.length">还没有投稿记录。</p>
      <ul>
        <li v-for="item in mine" :key="item.code">
          <b>{{ item.title }}</b>
          <span class="status" :data-status="item.status">{{ item.status ? STATUS[item.status] ?? '查询失败' : '查询中…' }}</span>
          <small>{{ new Date(item.created).toLocaleString() }} · 查询码 <code>{{ item.code }}</code></small>
          <p v-if="item.reason" class="reason">{{ item.reason }}</p>
          <button v-if="item.status === 'pending'" @click="withdraw(item)">撤回</button>
        </li>
      </ul>
    </section>
  </div>
</template>

<style>
body { margin: 0; background: #f6f5f2; color: #1c1d21; font: 15px/1.6 -apple-system, BlinkMacSystemFont, 'Helvetica Neue', Arial, 'PingFang SC', sans-serif }
* { box-sizing: border-box }
.submit { max-width: 1180px; margin: 0 auto; padding: 28px 20px 60px }
.submit header h1 { margin: 6px 0 2px; font-size: 26px }
.submit header p { margin: 0 0 16px; opacity: .7 }
.top { display: flex; justify-content: space-between; gap: 12px }
.back { color: inherit; opacity: .6; text-decoration: none; font-size: 14px; padding: 10px 0; margin: -10px 0 } /* taller tap area, same layout */
nav { display: flex; gap: 6px; margin-bottom: 18px; overflow-x: auto; scrollbar-width: none }
nav button { white-space: nowrap }
nav button { border: 0; background: #e8e6e1; border-radius: 999px; padding: 7px 16px; font: inherit; cursor: pointer }
nav button[aria-selected=true] { background: #1c1d21; color: #fff }
.card { background: #fff; border-radius: 16px; padding: 20px; box-shadow: 0 1px 3px #0000000d; margin-bottom: 16px }
.work { display: grid; grid-template-columns: minmax(0, 1fr) 380px; gap: 20px; align-items: start }
@media (max-width: 860px) { .work { grid-template-columns: 1fr } .right { position: static } .right iframe { max-width: 420px } }
@media (max-width: 520px) {
  .submit { padding: 18px 12px 48px }
  .submit header h1 { font-size: 22px }
  nav { gap: 4px } /* all four tabs fit from 375 px wide; narrower phones scroll the row */
  nav button { padding: 6px 12px; font-size: 14px }
  .card { padding: 16px; border-radius: 14px }
  .drop { padding: 22px 12px }
  input[type=file] { font-size: 13px }
}
.right { position: sticky; top: 16px; display: grid; gap: 6px; justify-items: center }
.right iframe { width: 100%; aspect-ratio: 9 / 16; max-height: 78vh; border: 0; border-radius: 16px; background: #fff; box-shadow: 0 1px 3px #0000000d }
.right small { opacity: .6 }
label { display: grid; gap: 4px; margin-bottom: 12px; font-size: 14px }
label b { color: #d33 }
input:not([type=radio], [type=checkbox], [type=color]), textarea { font: inherit; padding: 8px 10px; border: 1px solid #d8d6d0; border-radius: 9px; background: #fff; width: 100% }
input[type=color] { width: 64px; height: 34px; border: 1px solid #d8d6d0; border-radius: 8px; padding: 2px; background: #fff }
small { opacity: .65; font-size: 12.5px }
.pair { display: grid; grid-template-columns: 1fr 1fr; gap: 12px }
.colors { grid-template-columns: auto auto; justify-content: start; gap: 24px }
fieldset { border: 1px solid #ebe9e4; border-radius: 12px; padding: 10px 14px 4px; margin: 0 0 12px }
legend { padding: 0 6px; font-size: 14px; opacity: .8 }
.seg { display: flex; flex-wrap: wrap; gap: 4px 16px; margin-bottom: 8px }
.seg label { display: flex; align-items: center; gap: 6px; margin: 0 }
.check { display: flex; align-items: flex-start; gap: 8px }
.check input { margin-top: 4px }
.primary, .button, .mine li button { border: 0; border-radius: 10px; padding: 9px 18px; font: inherit; cursor: pointer; background: #1c1d21; color: #fff; display: inline-block }
.primary:disabled { opacity: .4; cursor: default }
.button { background: #e8e6e1; color: inherit; margin: 0 }
.drop { border: 2px dashed #d8d6d0; border-radius: 14px; padding: 30px; text-align: center; margin-bottom: 12px }
.drop.dragging { border-color: #39c5bb; background: #39c5bb12 }
.drop .row { display: flex; gap: 10px; justify-content: center; margin-bottom: 10px }
.row { display: flex; gap: 10px; align-items: center }
.busy { display: flex; gap: 10px; align-items: center }
.error { color: #c22; background: #fdeeee; padding: 10px 14px; border-radius: 10px }
.report h2 { margin: 0 0 8px; font-size: 18px }
.errors li { color: #c22 }
.warnings li { color: #8a6500 }
.files { font-size: 13px; opacity: .7; word-break: break-all }
code { background: #f0eee9; padding: 2px 6px; border-radius: 6px; font-size: 13px; user-select: all }
.guide { max-width: 860px; line-height: 1.75 }
.guide table { border-collapse: collapse; margin: 10px 0; font-size: 14px; display: block; overflow-x: auto }
.guide th, .guide td { border: 1px solid #e6e4df; padding: 5px 10px; text-align: left; vertical-align: top }
.guide pre { background: #f4f3ef; padding: 12px 14px; border-radius: 10px; overflow-x: auto; font-size: 13px; line-height: 1.5 }
.guide pre code { background: none; padding: 0 }
.guide h2 { margin-top: 32px; padding-top: 10px; border-top: 1px solid #eee }
.mine ul { list-style: none; padding: 0; margin: 14px 0 0; display: grid; gap: 10px }
.mine li { border: 1px solid #ebe9e4; border-radius: 12px; padding: 12px 14px; display: grid; gap: 4px; justify-items: start }
.status { font-size: 13px; padding: 1px 10px; border-radius: 999px; background: #eee }
.status[data-status=approved] { background: #dff5e8; color: #176b3a }
.status[data-status=rejected], .status[data-status=removed] { background: #fdeeee; color: #a22 }
.status[data-status=pending] { background: #fff4d6; color: #7a5a00 }
.reason { margin: 0; font-size: 14px; background: #f6f5f2; padding: 6px 10px; border-radius: 8px }
.done code { font-size: 16px }
</style>
