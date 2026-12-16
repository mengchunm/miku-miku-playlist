<script setup lang="ts">
// review.html: the admin's review of submitted songs (server/server.ts, docs/API.md).
// One password; the first one is set from a one-time link (#setup=…, made on the server
// with `node miku-submit.mjs setup-token`).
import { computed, onMounted, reactive, ref, watch } from 'vue'
import type { UserEntry } from '../usersongs'

interface Row { id: number, status: string, title: string, title_zh?: string, composer: string[], singer?: string[], created: string, updated: string, size: number, duration?: number, reason?: string }
interface Detail { id: number, status: string, created: string, updated: string, size: number, duration?: number, contact?: string, reason?: string, warnings?: string[],
  audio?: { codec?: string, bitrate?: number, sampleRate?: number }, files: Record<string, unknown>, song: UserEntry['song'] }

const api = (path: string) => new URL(`api/${path}`, document.baseURI).href
async function call<T = Record<string, unknown>>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const r = await fetch(api(path), { method, credentials: 'same-origin', cache: 'no-store', headers: body ? { 'Content-Type': 'application/json' } : {}, body: body ? JSON.stringify(body) : undefined })
  const data = await r.json().catch(() => ({}))
  if (r.status === 401 && path !== 'admin/login') signedIn.value = false
  if (!r.ok) throw new Error(data.error || `请求失败（${r.status}）`)
  return data as T
}

const signedIn = ref(false), configured = ref(true), checking = ref(true)
const setupToken = ref(location.hash.match(/^#setup=([\w-]+)/)?.[1] ?? '')
const password = ref(''), password2 = ref(''), message = ref(''), failed = ref(false)
function say(text: string, error = false) { message.value = text; failed.value = error }
async function whoami() {
  try { const me = await call<{ admin: boolean, configured: boolean }>('admin/me'); signedIn.value = me.admin; configured.value = me.configured }
  catch (e) { say((e as Error).message, true) } finally { checking.value = false }
}
async function login() {
  try { await call('admin/login', 'POST', { password: password.value }); password.value = ''; signedIn.value = true; say('') } catch (e) { say((e as Error).message, true) }
}
async function setup() {
  if (password.value !== password2.value) return say('两次输入的密码不一致', true)
  try {
    await call('admin/setup', 'POST', { token: setupToken.value, password: password.value })
    history.replaceState(null, '', location.pathname)
    setupToken.value = ''; password.value = ''; password2.value = ''
    signedIn.value = true; configured.value = true
    say('密码已设置')
  } catch (e) { say((e as Error).message, true) }
}
async function logout() { await call('admin/logout', 'POST').catch(() => {}); signedIn.value = false }

const STATUS: Record<string, string> = { pending: '待审核', approved: '已上线', rejected: '已退回', withdrawn: '已撤回', removed: '已下架' }
const filter = ref('pending')
const rows = ref<Row[]>([])
async function refresh() {
  try { rows.value = (await call<{ submissions: Row[] }>(`admin/submissions${filter.value ? `?status=${filter.value}` : ''}`)).submissions } catch (e) { say((e as Error).message, true) }
}
watch([filter, signedIn], () => { if (signedIn.value) refresh() })

const current = ref<Detail>()
const edit = reactive({ title: '', title_zh: '', composer: '', singer: '', paper: '#ffffff', ink: '#000000', lyric_offset: 0 })
const reason = ref('')
const frame = ref<HTMLIFrameElement>(), frameReady = ref(false)
let entry: UserEntry | undefined
async function open(id: number) {
  try {
    const data = await call<{ submission: Detail, entry?: UserEntry }>(`admin/submissions/${id}`)
    current.value = data.submission
    entry = data.entry
    const s = data.submission.song
    Object.assign(edit, { title: s.title, title_zh: s.title_zh ?? '', composer: s.composer.join(', '), singer: (s.singer ?? []).join(', '),
      paper: s.colors.paper, ink: s.colors.ink, lyric_offset: s.lyric_offset ?? 0 })
    reason.value = ''
    say('')
    preview()
  } catch (e) { say((e as Error).message, true) }
}
function preview() { if (entry && frameReady.value) frame.value?.contentWindow?.postMessage({ previewSong: JSON.parse(JSON.stringify(entry)) }, location.origin) }
const names = (text: string) => text.split(/[,，、/]/).map(s => s.trim()).filter(Boolean)
const changed = computed(() => {
  const s = current.value?.song
  if (!s) return false
  return edit.title !== s.title || edit.title_zh !== (s.title_zh ?? '') || edit.composer !== s.composer.join(', ') || edit.singer !== (s.singer ?? []).join(', ')
    || edit.paper !== s.colors.paper || edit.ink !== s.colors.ink || Number(edit.lyric_offset) !== (s.lyric_offset ?? 0)
})
async function save() {
  const c = current.value!
  try {
    await call(`admin/submissions/${c.id}`, 'PATCH', { title: edit.title.trim(), title_zh: edit.title_zh.trim() || null, composer: names(edit.composer),
      singer: names(edit.singer).length ? names(edit.singer) : null, colors: { paper: edit.paper, ink: edit.ink }, lyric_offset: Number(edit.lyric_offset) || null })
    await open(c.id)
    say('已保存修改')
  } catch (e) { say((e as Error).message, true) }
}
async function act(action: 'approve' | 'reject' | 'unpublish') {
  const c = current.value!
  const label = { approve: '通过并上线', reject: '退回', unpublish: '下架' }[action]
  if (action !== 'approve' && !reason.value.trim()) return say('请写原因，投稿人能看到', true)
  if (!confirm(`${label}「${c.song.title}」？`)) return
  try {
    await call(`admin/submissions/${c.id}/${action}`, 'POST', { reason: reason.value.trim() })
    say(`已${label}`)
    await open(c.id)
    refresh()
  } catch (e) { say((e as Error).message, true) }
}

const oldPassword = ref(''), newPassword = ref(''), showPassword = ref(false)
async function changePassword() {
  try { await call('admin/password', 'POST', { old: oldPassword.value, password: newPassword.value }); oldPassword.value = newPassword.value = ''; showPassword.value = false; say('密码已修改，其他设备需要重新登录') }
  catch (e) { say((e as Error).message, true) }
}
const mb = (n: number) => `${(n / 2 ** 20).toFixed(1)} MB`
const stamp = (s?: number) => s ? `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}` : '—'
onMounted(whoami)
</script>

<template>
  <div class="review">
    <header>
      <div><a class="back" href="admin.html">← 布局管理</a><h1>投稿审核</h1></div>
      <div v-if="signedIn" class="row"><button @click="showPassword = !showPassword">修改密码</button><button @click="logout">退出登录</button></div>
    </header>
    <p v-if="message" :class="failed ? 'error' : 'note'" role="status">{{ message }}</p>

    <p v-if="checking">正在连接…</p>
    <form v-else-if="setupToken && !signedIn" class="card narrow" @submit.prevent="setup">
      <h2>设置管理员密码</h2>
      <label>新密码（至少 10 个字符）<input v-model="password" type="password" autocomplete="new-password" required minlength="10"></label>
      <label>再输入一次<input v-model="password2" type="password" autocomplete="new-password" required></label>
      <button class="primary" type="submit">设置并登录</button>
    </form>
    <form v-else-if="!signedIn" class="card narrow" @submit.prevent="login">
      <h2>管理员登录</h2>
      <p v-if="!configured">还没有设置密码：请在服务器上生成设置链接（见 docs/API.md）。</p>
      <label>密码<input v-model="password" type="password" autocomplete="current-password" required></label>
      <button class="primary" type="submit">登录</button>
    </form>

    <template v-else>
      <form v-if="showPassword" class="card narrow" @submit.prevent="changePassword">
        <label>原密码<input v-model="oldPassword" type="password" autocomplete="current-password" required></label>
        <label>新密码（至少 10 个字符）<input v-model="newPassword" type="password" autocomplete="new-password" required minlength="10"></label>
        <button class="primary" type="submit">修改</button>
      </form>
      <main class="work">
        <aside class="card list">
          <div class="filters">
            <button v-for="[value, label] in [['pending', '待审核'], ['approved', '已上线'], ['rejected', '已退回'], ['', '全部']]" :key="value" :aria-pressed="filter === value" @click="filter = value">{{ label }}</button>
          </div>
          <p v-if="!rows.length" class="empty">没有投稿</p>
          <button v-for="row in rows" :key="row.id" class="row-item" :aria-current="current?.id === row.id" @click="open(row.id)">
            <b>{{ row.title }}</b><small>{{ row.composer.join(' / ') }} · {{ stamp(row.duration) }} · {{ mb(row.size) }}</small>
            <small>#{{ row.id }} · {{ STATUS[row.status] }} · {{ new Date(row.created).toLocaleString() }}</small>
          </button>
        </aside>
        <section v-if="current" class="card detail">
          <h2>#{{ current.id }} {{ current.song.title }} <span class="status" :data-status="current.status">{{ STATUS[current.status] }}</span></h2>
          <dl>
            <dt>提交</dt><dd>{{ new Date(current.created).toLocaleString() }}</dd>
            <dt>音频</dt><dd>{{ current.audio?.codec ?? '?' }} · {{ current.audio?.bitrate ? Math.round(current.audio.bitrate / 1000) + ' kbps' : '' }} · {{ current.audio?.sampleRate ?? '' }} Hz · {{ stamp(current.duration) }}</dd>
            <dt>大小</dt><dd>{{ mb(current.size) }}</dd>
            <dt>文件</dt><dd class="files">{{ Object.values(current.files).flat().filter(Boolean).join('、') }}</dd>
            <dt v-if="current.contact">联系方式</dt><dd v-if="current.contact">{{ current.contact }}</dd>
            <dt v-if="current.song.note">备注</dt><dd v-if="current.song.note" class="pre">{{ current.song.note }}</dd>
            <dt v-if="current.warnings?.length">提示</dt><dd v-if="current.warnings?.length">{{ current.warnings.join('；') }}</dd>
            <dt v-if="current.reason">原因</dt><dd v-if="current.reason">{{ current.reason }}</dd>
            <dt>特效</dt><dd>{{ current.song.controls ? `自定义控件，点赞特效：${current.song.controls.tools?.heart?.liked ?? '无'}` : '默认控件' }}{{ current.song.loop ? '，有循环动画' : '' }}</dd>
          </dl>
          <fieldset :disabled="current.status !== 'pending'">
            <legend>信息（待审核时可以修改）</legend>
            <div class="pair"><label>歌名<input v-model="edit.title"></label><label>中文名<input v-model="edit.title_zh"></label></div>
            <div class="pair"><label>作曲 / P 主<input v-model="edit.composer"></label><label>演唱<input v-model="edit.singer"></label></div>
            <div class="pair"><label>背景色<input v-model="edit.paper" type="color"></label><label>文字 / 控件色<input v-model="edit.ink" type="color"></label></div>
            <label>歌词偏移（秒）<input v-model.number="edit.lyric_offset" type="number" step="0.01"></label>
            <button class="primary" type="button" :disabled="!changed" @click="save">保存修改</button>
          </fieldset>
          <label v-if="current.status === 'pending' || current.status === 'approved'">原因（退回、下架时必填，投稿人可以看到）<textarea v-model="reason" rows="2" maxlength="500"/></label>
          <div class="row actions">
            <button v-if="current.status === 'pending'" class="primary approve" @click="act('approve')">通过并上线</button>
            <button v-if="current.status === 'pending'" class="primary reject" @click="act('reject')">退回</button>
            <button v-if="current.status === 'approved'" class="primary reject" @click="act('unpublish')">下架</button>
          </div>
        </section>
        <section v-else class="card detail empty">选择左侧的一条投稿</section>
        <div class="preview">
          <iframe ref="frame" src="index.html?embed=1" title="播放器预览" @load="frameReady = true; preview()"/>
          <small>{{ current && entry ? '预览：可以播放、点赞' : '' }}</small>
        </div>
      </main>
    </template>
  </div>
</template>

<style>
body { margin: 0; background: #f6f5f2; color: #1c1d21; font: 15px/1.55 -apple-system, BlinkMacSystemFont, 'Helvetica Neue', Arial, 'PingFang SC', sans-serif }
* { box-sizing: border-box }
.review { max-width: 1400px; margin: 0 auto; padding: 24px 20px 60px }
.review header { display: flex; justify-content: space-between; align-items: flex-end; margin-bottom: 14px }
.review h1 { margin: 4px 0 0; font-size: 24px }
.back { color: inherit; opacity: .6; text-decoration: none; font-size: 14px }
.row { display: flex; gap: 8px; align-items: center }
button { font: inherit; cursor: pointer; border: 0; border-radius: 9px; padding: 7px 14px; background: #e8e6e1; color: inherit }
.primary { background: #1c1d21; color: #fff }
.primary:disabled { opacity: .4; cursor: default }
.approve { background: #17824a }
.reject { background: #b42c2c }
.card { background: #fff; border-radius: 16px; padding: 18px; box-shadow: 0 1px 3px #0000000d }
.narrow { max-width: 420px; margin-bottom: 16px }
label { display: grid; gap: 4px; margin-bottom: 10px; font-size: 14px }
input:not([type=color]), textarea { font: inherit; padding: 7px 10px; border: 1px solid #d8d6d0; border-radius: 9px; width: 100% }
input[type=color] { width: 64px; height: 32px; border: 1px solid #d8d6d0; border-radius: 8px; padding: 2px; background: #fff }
.error { color: #c22; background: #fdeeee; padding: 9px 14px; border-radius: 10px }
.note { background: #e5f6ee; padding: 9px 14px; border-radius: 10px }
.work { display: grid; grid-template-columns: 280px minmax(0, 1fr) 340px; gap: 16px; align-items: start }
@media (max-width: 1100px) { .work { grid-template-columns: 1fr } .preview { position: static } .preview iframe { max-width: 420px } }
@media (max-width: 520px) { .review { padding: 16px 12px 48px } .pair { grid-template-columns: 1fr } dl { grid-template-columns: 64px 1fr } .review header { flex-wrap: wrap; gap: 8px } }
.list { display: grid; gap: 6px; padding: 12px }
.filters { display: flex; gap: 4px; flex-wrap: wrap; margin-bottom: 4px }
.filters button { padding: 4px 10px; font-size: 13px }
.filters button[aria-pressed=true] { background: #1c1d21; color: #fff }
.row-item { display: grid; text-align: left; gap: 1px; background: transparent; border-radius: 10px; padding: 8px 10px }
.row-item[aria-current=true] { background: #f0eee9 }
.row-item small { opacity: .6; font-size: 12px }
.empty { opacity: .55 }
.detail h2 { margin: 0 0 10px; font-size: 19px }
dl { display: grid; grid-template-columns: 80px 1fr; gap: 4px 12px; margin: 0 0 14px; font-size: 14px }
dt { opacity: .55 }
dd { margin: 0 }
.files { word-break: break-all; font-size: 12.5px }
.pre { white-space: pre-wrap }
fieldset { border: 1px solid #ebe9e4; border-radius: 12px; padding: 10px 14px; margin: 0 0 12px }
.pair { display: grid; grid-template-columns: 1fr 1fr; gap: 10px }
.actions { margin-top: 6px }
.status { font-size: 13px; padding: 1px 10px; border-radius: 999px; background: #eee; vertical-align: middle; font-weight: 400 }
.status[data-status=approved] { background: #dff5e8; color: #176b3a }
.status[data-status=rejected], .status[data-status=removed] { background: #fdeeee; color: #a22 }
.status[data-status=pending] { background: #fff4d6; color: #7a5a00 }
.preview { position: sticky; top: 16px; display: grid; gap: 6px; justify-items: center }
.preview iframe { width: 100%; aspect-ratio: 9 / 16; max-height: 80vh; border: 0; border-radius: 16px; background: #fff }
.preview small { opacity: .6 }
</style>
