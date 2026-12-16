// Submission server (投稿与审核): receives song packages from submit.html, lets the admin
// review them on review.html and publishes approved ones under /u/ (catalog.json + files),
// which the player reads. No database: one folder per submission with a meta.json.
//
// Built locally into server/dist/miku-submit.mjs (npm run build:server, esbuild bundles
// busboy and the shared package rules from src/submit/spec.ts) and run by Node 24 on the
// server behind nginx (deploy/). API reference: docs/API.md.
//
//   node miku-submit.mjs                 serve (environment below)
//   node miku-submit.mjs setup-token     print a one-time link token to set the admin password
//
// Environment: MIKU_DATA (default /var/lib/miku-submit), MIKU_PORT (8787), MIKU_HOST
// (127.0.0.1), MIKU_ORIGIN (https://miku.oqwqo.com, checked on admin writes),
// MIKU_MAX_PACKAGE_MB / MIKU_MAX_AUDIO_MB, MIKU_MIN_FREE_GB (2), MIKU_PER_HOUR (6), MIKU_PER_DAY (20).
// MIKU_DEV=1 (local development and scripts/submit_test.mjs only): also serves /u/ and accepts
// http://127.0.0.1 / localhost origins; in production nginx serves /u/.
import { createServer, type IncomingMessage, type ServerResponse } from 'node:http'
import { createHash, randomBytes, scrypt as scryptCb, timingSafeEqual } from 'node:crypto'
import { createReadStream, createWriteStream, existsSync, mkdirSync, statfsSync } from 'node:fs'
import { mkdir, open, readdir, readFile, rename, rm, stat, writeFile } from 'node:fs/promises'
import { execFile } from 'node:child_process'
import { join, dirname } from 'node:path'
import { promisify } from 'node:util'
import busboy from 'busboy'
import { LIMITS, checkLyrics, checkPackage, fileKind, type PackageFile, type SongSpec } from '../src/submit/spec'

const env = process.env
const DATA = env.MIKU_DATA || '/var/lib/miku-submit'
const PORT = Number(env.MIKU_PORT || 8787), HOST = env.MIKU_HOST || '127.0.0.1'
const ORIGIN = env.MIKU_ORIGIN || 'https://miku.oqwqo.com'
const limits = { ...LIMITS }
if (env.MIKU_MAX_PACKAGE_MB) limits.package = Number(env.MIKU_MAX_PACKAGE_MB) * 2 ** 20
if (env.MIKU_MAX_AUDIO_MB) limits.audio = Number(env.MIKU_MAX_AUDIO_MB) * 2 ** 20
const MIN_FREE = Number(env.MIKU_MIN_FREE_GB || 2) * 2 ** 30
const PER_HOUR = Number(env.MIKU_PER_HOUR || 6), PER_DAY = Number(env.MIKU_PER_DAY || 20)
const DEV = env.MIKU_DEV === '1'
const FIRST_ID = 1001
const SESSION_DAYS = 30
const SUBS = join(DATA, 'submissions'), PUBLIC = join(DATA, 'public'), TMP = join(DATA, 'tmp')
const scrypt = promisify(scryptCb) as (password: string, salt: Buffer, len: number) => Promise<Buffer>

type Status = 'pending' | 'approved' | 'rejected' | 'withdrawn' | 'removed'
interface Meta {
  id: number, code: string, status: Status, created: string, updated: string
  song: SongSpec, files: Record<string, string | string[] | undefined> & { audio: string, card: string, thumb: string, controls?: string[] }
  size: number, duration?: number, audio?: { codec?: string, bitrate?: number, sampleRate?: number }
  contact?: string, client: string, reason?: string, published?: string, warnings?: string[]
}

// ---------- small helpers ----------

function send(res: ServerResponse, status: number, body: unknown, headers: Record<string, string> = {}) {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', ...headers })
  res.end(JSON.stringify(body))
}
const fail = (res: ServerResponse, status: number, error: string, extra: object = {}) => send(res, status, { error, ...extra })
const now = () => new Date().toISOString()
const token = (bytes = 24) => randomBytes(bytes).toString('base64url')
const sha = (s: string) => createHash('sha256').update(s).digest('hex')
// Visitors are counted by a salted hash of their address; the address itself is not kept.
let clientSalt = ''
function clientOf(req: IncomingMessage) {
  const ip = String(req.headers['x-real-ip'] || req.socket.remoteAddress || '')
  return sha(clientSalt + ip).slice(0, 16)
}
async function readJson<T>(path: string, fallback: T): Promise<T> {
  try { return JSON.parse(await readFile(path, 'utf8')) } catch { return fallback }
}
async function writeJson(path: string, data: unknown) {
  const tmp = `${path}.${token(6)}.tmp`
  await writeFile(tmp, JSON.stringify(data, null, 1))
  await rename(tmp, path)
}
async function body(req: IncomingMessage, max = 64 * 1024): Promise<Record<string, unknown>> {
  let size = 0
  const chunks: Buffer[] = []
  for await (const chunk of req) {
    size += chunk.length
    if (size > max) throw new HttpError(413, '请求太大')
    chunks.push(chunk)
  }
  try { const v = JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}'); return v && typeof v === 'object' ? v : {} } catch { throw new HttpError(400, '不是有效的 JSON') }
}
class HttpError extends Error { constructor(public status: number, message: string) { super(message) } }

// Requests per client within a window (submissions, logins).
const hits = new Map<string, number[]>()
function allow(key: string, max: number, windowMs: number) {
  const t = Date.now(), list = (hits.get(key) ?? []).filter(at => t - at < windowMs)
  if (list.length >= max) { hits.set(key, list); return false }
  list.push(t)
  hits.set(key, list)
  return true
}
setInterval(() => { const t = Date.now(); for (const [k, v] of hits) if (v.every(at => t - at > 86400000)) hits.delete(k) }, 3600000).unref()

// ---------- submissions on disk ----------

const metaPath = (id: number) => join(SUBS, String(id), 'meta.json')
const filesDir = (id: number) => join(SUBS, String(id), 'files')
async function getMeta(id: number) { return Number.isInteger(id) ? readJson<Meta | null>(metaPath(id), null) : null }
async function allMetas(): Promise<Meta[]> {
  const ids = (await readdir(SUBS).catch(() => [])).map(Number).filter(Number.isInteger)
  return (await Promise.all(ids.map(getMeta))).filter((m): m is Meta => !!m).sort((a, b) => b.id - a.id)
}
let idLock = Promise.resolve()
async function nextId() {
  let id = 0
  idLock = idLock.then(async () => {
    const file = join(DATA, 'next-id')
    id = Number(await readFile(file, 'utf8').catch(() => '')) || FIRST_ID
    await writeFile(file, String(id + 1))
  })
  await idLock
  return id
}
async function head(path: string) {
  const handle = await open(path, 'r')
  try { const buf = Buffer.alloc(65536); const { bytesRead } = await handle.read(buf, 0, buf.length, 0); return new Uint8Array(buf.subarray(0, bytesRead)) } finally { await handle.close() }
}
async function packageFiles(dir: string, paths: string[]): Promise<PackageFile[]> {
  return Promise.all(paths.map(async path => ({ path, size: (await stat(join(dir, path))).size, head: await head(join(dir, path)) })))
}
function probe(file: string): Promise<{ duration?: number, codec?: string, bitrate?: number, sampleRate?: number } | null> {
  return new Promise(resolve => {
    execFile('ffprobe', ['-v', 'error', '-show_entries', 'format=duration,bit_rate:stream=codec_type,codec_name,sample_rate', '-of', 'json', file], { timeout: 30000 }, (error, stdout) => {
      if (error) return resolve((error as NodeJS.ErrnoException).code === 'ENOENT' ? {} : null)
      try {
        const info = JSON.parse(stdout), audio = (info.streams ?? []).find((s: { codec_type: string }) => s.codec_type === 'audio')
        if (!audio) return resolve(null)
        resolve({ duration: Number(info.format?.duration) || undefined, codec: audio.codec_name, bitrate: Number(info.format?.bit_rate) || undefined, sampleRate: Number(audio.sample_rate) || undefined })
      } catch { resolve(null) }
    })
  })
}
// The files a meta lists, by role (paths inside the package).
function listFiles(paths: string[]) {
  const pick = (kind: string) => paths.find(p => fileKind(p) === kind)
  return { audio: pick('audio')!, card: pick('card')!, thumb: pick('thumb')!, loop: pick('loop'), lyrics: pick('lyrics'),
    controls: paths.filter(p => fileKind(p) === 'control').map(p => p.slice('controls/'.length)) }
}
// What the player needs to show a song (src/usersongs.ts UserEntry).
function entry(meta: Meta, base: string) {
  const { note: _note, ...song } = meta.song
  return { id: meta.id, base, files: meta.files, song, duration: meta.duration }
}

async function publishCatalog() {
  const songs = (await allMetas()).filter(m => m.status === 'approved' && m.published).sort((a, b) => a.published!.localeCompare(b.published!))
  const list = songs.map(m => entry(m, `u/${m.published!.split('|')[1]}/`))
  await writeJson(join(PUBLIC, 'catalog.json'), { updated: now(), songs: list })
}

// ---------- submit ----------

const FILE_LIMIT: Record<string, number> = { json: limits.json, audio: limits.audio, card: limits.card, loop: limits.loop, thumb: limits.thumb, control: limits.control, lyrics: limits.lyrics }

async function submit(req: IncomingMessage, res: ServerResponse) {
  const client = clientOf(req)
  const length = Number(req.headers['content-length'] || 0)
  if (length > limits.package + 2 ** 20) return fail(res, 413, `资源包超过上限 ${limits.package / 2 ** 20} MB`)
  try { const fs = statfsSync(DATA); if (fs.bavail * fs.bsize < MIN_FREE + length) return fail(res, 507, '服务器空间不足，请稍后再试') } catch { /* statfs unsupported */ }
  if (!allow(`h:${client}`, PER_HOUR, 3600000) || !allow(`d:${client}`, PER_DAY, 86400000)) return fail(res, 429, '投稿太频繁，请稍后再试')

  const dir = join(TMP, token(9))
  await mkdir(dir, { recursive: true })
  const fields: Record<string, string> = {}
  const paths: string[] = []
  let total = 0, problem = ''
  try {
    await new Promise<void>((resolve, reject) => {
      const bb = busboy({ headers: req.headers, limits: { files: limits.controls + 10, fields: 10, fieldSize: 4096, fileSize: limits.audio + 1, parts: limits.controls + 30 } })
      const writes: Promise<void>[] = []
      bb.on('field', (name, value) => { if (['rights', 'contact'].includes(name)) fields[name] = value })
      bb.on('file', (name, stream) => {
        const kind = fileKind(name)
        if (!kind || kind === 'lrc' || paths.includes(name)) { problem ||= `不允许的文件：${name.slice(0, 80)}`; stream.resume(); return }
        const limit = FILE_LIMIT[kind]
        paths.push(name)
        const target = join(dir, name)
        mkdirSync(dirname(target), { recursive: true })
        let size = 0, cut = false
        const out = createWriteStream(target)
        // Over a limit: stop writing (the rest is read and dropped) and answer with the problem.
        const stop = (why: string) => { problem ||= why; if (!cut) { cut = true; stream.unpipe(out); out.end(); stream.resume() } }
        stream.on('data', (chunk: Buffer) => {
          size += chunk.length
          total += chunk.length
          if (size > limit) stop(`${name} 超过上限 ${Math.round(limit / 2 ** 20)} MB`)
          if (total > limits.package) stop(`资源包超过上限 ${limits.package / 2 ** 20} MB`)
        })
        stream.on('limit', () => { problem ||= `${name} 太大` })
        writes.push(new Promise((done, error) => { out.on('finish', done); out.on('error', error) }))
        stream.pipe(out)
      })
      bb.on('filesLimit', () => { problem ||= '文件太多' })
      bb.on('partsLimit', () => { problem ||= '文件太多' })
      bb.on('error', reject)
      bb.on('close', () => Promise.all(writes).then(() => resolve(), reject))
      req.on('aborted', () => reject(new HttpError(400, '上传中断')))
      req.pipe(bb)
    })
    if (problem) throw new HttpError(400, problem)
    if (fields.rights !== 'yes') throw new HttpError(400, '请确认你有权分享这首歌的音频和图片')
    const contact = (fields.contact ?? '').trim()
    if (contact.length > 100) throw new HttpError(400, '联系方式最多 100 字')

    const files = await packageFiles(dir, paths)
    let song: unknown
    try { song = JSON.parse(await readFile(join(dir, 'song.json'), 'utf8')) } catch { throw new HttpError(400, 'song.json 不是有效的 JSON') }
    const checked = checkPackage(song, files, limits)
    if (checked.errors.length) return fail(res, 400, checked.errors[0], { errors: checked.errors })
    if (paths.includes('lyrics.json')) {
      let lyrics: unknown
      try { lyrics = JSON.parse(await readFile(join(dir, 'lyrics.json'), 'utf8')) } catch { throw new HttpError(400, 'lyrics.json 不是有效的 JSON') }
      const error = checkLyrics(lyrics, limits)
      if (error) throw new HttpError(400, error)
    }
    const listed = listFiles(paths)
    const audio = await probe(join(dir, listed.audio))
    if (!audio) throw new HttpError(400, '音频无法解码，请换一个文件')
    if (audio.duration !== undefined && (audio.duration < 5 || audio.duration > 3600)) throw new HttpError(400, '音频时长应在 5 秒到 60 分钟之间')

    const id = await nextId()
    const code = token(12)
    const meta: Meta = { id, code, status: 'pending', created: now(), updated: now(), song: checked.spec!, files: listed, size: total,
      duration: audio.duration && Math.round(audio.duration * 100) / 100, audio: { codec: audio.codec, bitrate: audio.bitrate, sampleRate: audio.sampleRate },
      contact: contact || undefined, client, warnings: checked.warnings }
    await mkdir(join(SUBS, String(id)), { recursive: true })
    await rename(dir, filesDir(id))
    await writeJson(metaPath(id), meta)
    console.log(`submission ${id} "${meta.song.title}" ${(total / 2 ** 20).toFixed(1)} MB`)
    send(res, 201, { id, code, status: meta.status })
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
}

function publicStatus(meta: Meta) {
  return { id: meta.id, status: meta.status, title: meta.song.title, created: meta.created, updated: meta.updated, reason: meta.reason }
}
async function byCode(code: string) {
  if (!/^[\w-]{16}$/.test(code)) return null
  return (await allMetas()).find(m => m.code.length === code.length && timingSafeEqual(Buffer.from(m.code), Buffer.from(code))) ?? null
}

// ---------- admin ----------

interface Admin { salt: string, hash: string, changed: string }
interface Session { hash: string, expires: number }
const adminPath = () => join(DATA, 'admin.json'), sessionsPath = () => join(DATA, 'sessions.json'), setupPath = () => join(DATA, 'setup-token.json')
async function hashPassword(password: string, salt = randomBytes(16)) {
  return { salt: salt.toString('base64'), hash: (await scrypt(password, salt, 64)).toString('base64') }
}
async function checkPassword(password: string) {
  const admin = await readJson<Admin | null>(adminPath(), null)
  if (!admin) return false
  const actual = await scrypt(password, Buffer.from(admin.salt, 'base64'), 64)
  return timingSafeEqual(actual, Buffer.from(admin.hash, 'base64'))
}
const passwordProblem = (p: unknown) => typeof p !== 'string' || p.length < 10 || p.length > 200 ? '密码至少 10 个字符' : ''
function cookie(req: IncomingMessage, name: string) {
  return (req.headers.cookie ?? '').split(/;\s*/).map(c => c.split('=')).find(([k]) => k === name)?.[1]
}
const SESSION_COOKIE = 'miku_admin'
async function startSession(res: ServerResponse) {
  const value = token(32)
  const sessions = (await readJson<Session[]>(sessionsPath(), [])).filter(s => s.expires > Date.now())
  sessions.push({ hash: sha(value), expires: Date.now() + SESSION_DAYS * 86400000 })
  await writeJson(sessionsPath(), sessions.slice(-20))
  res.setHeader('Set-Cookie', `${SESSION_COOKIE}=${value}; Path=/api/; Max-Age=${SESSION_DAYS * 86400}; HttpOnly; Secure; SameSite=Strict`)
}
async function isAdmin(req: IncomingMessage) {
  const value = cookie(req, SESSION_COOKIE)
  if (!value) return false
  const sessions = await readJson<Session[]>(sessionsPath(), [])
  return sessions.some(s => s.hash === sha(value) && s.expires > Date.now())
}
// Admin writes must come from the site itself (the cookie is SameSite=Strict as well).
function sameOrigin(req: IncomingMessage) {
  const origin = req.headers.origin
  return !origin || origin === ORIGIN || (DEV && /^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(origin))
}

const TYPES: Record<string, string> = { mp3: 'audio/mpeg', m4a: 'audio/mp4', aac: 'audio/aac', ogg: 'audio/ogg', opus: 'audio/ogg', flac: 'audio/flac', wav: 'audio/wav',
  webp: 'image/webp', png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', json: 'application/json' }
// A pending submission's file for the review preview, with Range support for audio seeking.
async function serveFile(req: IncomingMessage, res: ServerResponse, id: number, path: string) {
  const meta = await getMeta(id)
  if (!meta || !fileKind(path) || path.includes('..')) return fail(res, 404, '没有这个文件')
  const file = join(filesDir(id), path)
  const info = await stat(file).catch(() => null)
  if (!info) return fail(res, 404, '没有这个文件')
  const headers: Record<string, string> = { 'Content-Type': TYPES[path.split('.').pop()!] ?? 'application/octet-stream', 'Accept-Ranges': 'bytes',
    'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff', 'Content-Security-Policy': "default-src 'none'; sandbox" }
  const range = /^bytes=(\d*)-(\d*)$/.exec(String(req.headers.range ?? ''))
  if (range && (range[1] || range[2])) {
    let start = range[1] ? Number(range[1]) : info.size - Number(range[2]), end = range[1] && range[2] ? Number(range[2]) : info.size - 1
    end = Math.min(end, info.size - 1)
    if (start < 0 || start > end) { res.writeHead(416, { 'Content-Range': `bytes */${info.size}` }); return res.end() }
    res.writeHead(206, { ...headers, 'Content-Range': `bytes ${start}-${end}/${info.size}`, 'Content-Length': String(end - start + 1) })
    return createReadStream(file, { start, end }).pipe(res)
  }
  res.writeHead(200, { ...headers, 'Content-Length': String(info.size) })
  createReadStream(file).pipe(res)
}

// Reviewers may correct the text of a song before approving it.
const EDITABLE = ['title', 'title_zh', 'composer', 'singer', 'colors', 'lyric_offset', 'time'] as const

async function admin(req: IncomingMessage, res: ServerResponse, parts: string[]) {
  const method = req.method!
  if (method !== 'GET' && !sameOrigin(req)) return fail(res, 403, '来源不对')
  const [what, idText, action] = parts
  if (what === 'setup' && method === 'POST') {
    const { token: given, password } = await body(req)
    const setup = await readJson<{ token: string, expires: number } | null>(setupPath(), null)
    if (!setup || setup.expires < Date.now() || typeof given !== 'string' || sha(given) !== setup.token) return fail(res, 403, '设置链接无效或已过期')
    const problem = passwordProblem(password)
    if (problem) return fail(res, 400, problem)
    await writeJson(adminPath(), { ...await hashPassword(password as string), changed: now() })
    await rm(setupPath(), { force: true })
    await writeJson(sessionsPath(), [])
    await startSession(res)
    return send(res, 200, { ok: true })
  }
  if (what === 'login' && method === 'POST') {
    if (!allow(`login:${clientOf(req)}`, 8, 900000)) return fail(res, 429, '尝试次数太多，15 分钟后再试')
    const { password } = await body(req)
    if (typeof password !== 'string' || !(await checkPassword(password))) return fail(res, 401, '密码不对')
    await startSession(res)
    return send(res, 200, { ok: true })
  }
  if (what === 'logout' && method === 'POST') {
    const value = cookie(req, SESSION_COOKIE)
    if (value) await writeJson(sessionsPath(), (await readJson<Session[]>(sessionsPath(), [])).filter(s => s.hash !== sha(value)))
    res.setHeader('Set-Cookie', `${SESSION_COOKIE}=; Path=/api/; Max-Age=0; HttpOnly; Secure; SameSite=Strict`)
    return send(res, 200, { ok: true })
  }
  if (what === 'me') return send(res, 200, { admin: await isAdmin(req), configured: existsSync(adminPath()) })
  if (!(await isAdmin(req))) return fail(res, 401, '请先登录')

  if (what === 'password' && method === 'POST') {
    const { old, password } = await body(req)
    if (typeof old !== 'string' || !(await checkPassword(old))) return fail(res, 401, '原密码不对')
    const problem = passwordProblem(password)
    if (problem) return fail(res, 400, problem)
    await writeJson(adminPath(), { ...await hashPassword(password as string), changed: now() })
    await writeJson(sessionsPath(), [])
    await startSession(res)
    return send(res, 200, { ok: true })
  }
  if (what === 'files' && method === 'GET') return serveFile(req, res, Number(idText), parts.slice(2).map(decodeURIComponent).join('/'))
  if (what !== 'submissions') return fail(res, 404, '没有这个接口')
  if (!idText && method === 'GET') {
    const status = new URL(req.url!, 'http://x').searchParams.get('status')
    const list = (await allMetas()).filter(m => !status || m.status === status)
    return send(res, 200, { submissions: list.map(m => ({ ...publicStatus(m), size: m.size, duration: m.duration, composer: m.song.composer, singer: m.song.singer, title_zh: m.song.title_zh })) })
  }
  const id = Number(idText)
  const meta = await getMeta(id)
  if (!meta) return fail(res, 404, '没有这个投稿')
  if (!action && method === 'GET') {
    const { code: _code, client: _client, ...rest } = meta
    // Pending files are behind the login; approved ones are public under /u/.
    const base = meta.status === 'pending' ? `api/admin/files/${id}/` : meta.status === 'approved' && meta.published ? `u/${meta.published.split('|')[1]}/` : ''
    return send(res, 200, { submission: rest, entry: base ? entry(meta, base) : undefined })
  }
  if (!action && method === 'PATCH') {
    if (meta.status !== 'pending') return fail(res, 409, '只能修改待审核的投稿')
    const changes = await body(req)
    const song = { ...meta.song } as Record<string, unknown>
    for (const key of EDITABLE) if (key in changes) song[key] = changes[key] === null ? undefined : changes[key]
    const paths = (await readdir(filesDir(id), { recursive: true, withFileTypes: true })).filter(d => d.isFile()).map(d => join(d.parentPath, d.name).slice(filesDir(id).length + 1))
    const checked = checkPackage(song, await packageFiles(filesDir(id), paths), { ...limits, package: Infinity })
    if (checked.errors.length) return fail(res, 400, checked.errors[0], { errors: checked.errors })
    Object.assign(meta, { song: checked.spec, updated: now() })
    await writeFile(join(filesDir(id), 'song.json'), JSON.stringify(checked.spec, null, 1))
    await writeJson(metaPath(id), meta)
    return send(res, 200, { ok: true })
  }
  if (method !== 'POST') return fail(res, 405, '不支持的方法')
  const { reason } = await body(req)
  const why = typeof reason === 'string' ? reason.trim().slice(0, 500) : ''
  if (action === 'approve') {
    if (meta.status !== 'pending') return fail(res, 409, '只能通过待审核的投稿')
    const folder = `${id}-${token(6).replace(/[-_]/g, 'x')}`
    // Moved, not copied: an approved song is stored once, in the public folder.
    await rename(filesDir(id), join(PUBLIC, folder))
    Object.assign(meta, { status: 'approved', updated: now(), published: `${now()}|${folder}`, reason: why || undefined })
    await writeJson(metaPath(id), meta)
    await publishCatalog()
    console.log(`approved ${id}`)
    return send(res, 200, { ok: true })
  }
  if (action === 'reject') {
    if (meta.status !== 'pending') return fail(res, 409, '只能退回待审核的投稿')
    if (!why) return fail(res, 400, '请写退回原因，投稿人能看到')
    await rm(filesDir(id), { recursive: true, force: true })
    Object.assign(meta, { status: 'rejected', updated: now(), reason: why })
    await writeJson(metaPath(id), meta)
    return send(res, 200, { ok: true })
  }
  if (action === 'unpublish') {
    if (meta.status !== 'approved') return fail(res, 409, '只能下架已上线的歌曲')
    const folder = meta.published?.split('|')[1]
    Object.assign(meta, { status: 'removed', updated: now(), reason: why || '已下架', published: undefined })
    await writeJson(metaPath(id), meta)
    await publishCatalog()
    if (folder) await rm(join(PUBLIC, folder), { recursive: true, force: true })
    await rm(filesDir(id), { recursive: true, force: true })
    return send(res, 200, { ok: true })
  }
  return fail(res, 404, '没有这个操作')
}

// ---------- routing ----------

async function route(req: IncomingMessage, res: ServerResponse) {
  const url = new URL(req.url!, 'http://x')
  const parts = url.pathname.replace(/^\/api\/?/, '').split('/').filter(Boolean)
  const method = req.method!
  if (parts[0] === 'health') return send(res, 200, { ok: true })
  if (parts[0] === 'limits') return send(res, 200, { limits })
  if (parts[0] === 'submissions') {
    if (parts.length === 1 && method === 'POST') return submit(req, res)
    const meta = parts[1] ? await byCode(parts[1]) : null
    if (!meta) return fail(res, 404, '没有找到这个投稿，请检查查询码')
    if (parts.length === 2 && method === 'GET') return send(res, 200, publicStatus(meta))
    if (parts[2] === 'withdraw' && method === 'POST') {
      if (meta.status !== 'pending') return fail(res, 409, '只能撤回待审核的投稿')
      await rm(filesDir(meta.id), { recursive: true, force: true })
      Object.assign(meta, { status: 'withdrawn', updated: now() })
      await writeJson(metaPath(meta.id), meta)
      return send(res, 200, publicStatus(meta))
    }
  }
  if (parts[0] === 'admin') return admin(req, res, parts.slice(1))
  fail(res, 404, '没有这个接口')
}

// Development: approved files as nginx serves them in production (deploy/nginx-miku.conf).
async function devPublic(req: IncomingMessage, res: ServerResponse) {
  const path = decodeURIComponent(new URL(req.url!, 'http://x').pathname.slice(3))
  if (path.split('/').some(p => p === '..' || p.startsWith('.'))) return fail(res, 404, '没有这个文件')
  const file = join(PUBLIC, path), info = await stat(file).catch(() => null)
  if (!info?.isFile()) return fail(res, 404, '没有这个文件')
  const type = TYPES[path.split('.').pop()!] ?? 'application/octet-stream'
  const range = /^bytes=(\d+)-(\d*)$/.exec(String(req.headers.range ?? ''))
  if (range) {
    const start = Number(range[1]), end = Math.min(range[2] ? Number(range[2]) : info.size - 1, info.size - 1)
    res.writeHead(206, { 'Content-Type': type, 'Content-Range': `bytes ${start}-${end}/${info.size}`, 'Content-Length': String(end - start + 1), 'Accept-Ranges': 'bytes' })
    return createReadStream(file, { start, end }).pipe(res)
  }
  res.writeHead(200, { 'Content-Type': type, 'Content-Length': String(info.size), 'Accept-Ranges': 'bytes', 'Cache-Control': 'no-cache' })
  createReadStream(file).pipe(res)
}

async function main() {
  for (const dir of [SUBS, PUBLIC, TMP]) await mkdir(dir, { recursive: true })
  if (process.argv[2] === 'setup-token') {
    const value = token(24)
    await writeJson(setupPath(), { token: sha(value), expires: Date.now() + 86400000 })
    console.log(value)
    return
  }
  const saltFile = join(DATA, 'client-salt')
  clientSalt = await readFile(saltFile, 'utf8').catch(async () => { const s = token(16); await writeFile(saltFile, s); return s })
  await rm(TMP, { recursive: true, force: true }); await mkdir(TMP, { recursive: true })
  if (!existsSync(join(PUBLIC, 'catalog.json'))) await publishCatalog()
  createServer((req, res) => {
    if (DEV && req.url?.startsWith('/u/')) return devPublic(req, res)
    route(req, res).catch(error => {
      if (res.headersSent) return res.destroy()
      if (error instanceof HttpError) return fail(res, error.status, error.message)
      console.error(error)
      fail(res, 500, '服务器出错了')
    })
  }).listen(PORT, HOST, () => console.log(`miku-submit on ${HOST}:${PORT}, data ${DATA}`))
}
main()
