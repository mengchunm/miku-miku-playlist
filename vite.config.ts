import { createHash } from 'node:crypto'
import { gzipSync } from 'node:zlib'
import { readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { join, relative, resolve, sep } from 'node:path'
import { defineConfig, type Plugin } from 'vite'
import vue from '@vitejs/plugin-vue'
import { marked } from 'marked'

// Content fingerprints of public/ (scenes, controls, music, lyrics, manifests). The player
// asks for `file?v=<hash>` (src/assets.ts) and the server caches such URLs for a year, so a
// returning visitor loads nothing again, and a changed file gets a new URL (no stale icons).
// Development uses plain URLs.
function assetVersions(): Plugin {
  const id = 'virtual:asset-versions'
  let build = false
  return {
    name: 'asset-versions',
    configResolved(config) { build = config.command === 'build' },
    resolveId(source) { return source === id ? '\0' + id : undefined },
    load(source) {
      if (source !== '\0' + id) return
      const versions: Record<string, string> = {}
      const walk = (dir: string) => {
        for (const name of readdirSync(dir)) {
          const path = join(dir, name)
          if (statSync(path).isDirectory()) walk(path)
          else if (!name.startsWith('.')) versions[relative('public', path).split(sep).join('/')] = createHash('md5').update(readFileSync(path)).digest('hex').slice(0, 8)
        }
      }
      if (build) walk('public')
      return `export default ${JSON.stringify(versions)}`
    },
  }
}

// First visit: the player's manifests and PixiJS start downloading with the
// HTML, not after the main script has run (they were ~0.7 s later on a phone).
// Same URLs the app requests (src/assets.ts ?v=, the PixiJS chunk).
function firstPreloads(): Plugin {
  const manifests = ['scenes/manifest.json', 'controls/manifest.json', 'songs.json']
  return {
    name: 'first-preloads',
    apply: 'build',
    transformIndexHtml(html, ctx) {
      if (!ctx.filename.endsWith('index.html') || !ctx.bundle) return
      const tags = manifests.map(name => {
        const v = createHash('md5').update(readFileSync(join('public', name))).digest('hex').slice(0, 8)
        return { tag: 'link', attrs: { rel: 'preload', as: 'fetch', crossorigin: 'anonymous', href: `./${name}?v=${v}` }, injectTo: 'head' as const }
      })
      for (const chunk of Object.values(ctx.bundle)) {
        if (chunk.type === 'chunk' && chunk.isDynamicEntry && !chunk.fileName.includes('webworker') && chunk.moduleIds.some(id => id.includes('/node_modules/pixi.js/'))) {
          tags.push({ tag: 'link', attrs: { rel: 'modulepreload', crossorigin: '', href: `./${chunk.fileName}` } as never, injectTo: 'head' })
        }
      }
      return tags
    },
  }
}

// Four seconds of MV controls in one cacheable file. Each record is a name length,
// UTF-8 name, big-endian byte length and the original image, without re-encoding.
function mvSkins(): Plugin {
  const id = 'virtual:mv-skins'
  const devFiles = new Map<string, Buffer>()
  let dev = false
  return {
    name: 'mv-skins',
    configureServer(server) {
      dev = true
      server.middlewares.use((req, res, next) => {
        const bytes = devFiles.get(req.url ?? '')
        if (!bytes) return next()
        res.setHeader('Content-Type', 'application/octet-stream')
        res.end(bytes)
      })
    },
    resolveId(source) { return source === id ? '\0' + id : undefined },
    load(source) {
      if (source !== '\0' + id) return
      const manifest = 'public/controls/manifest.json'
      this.addWatchFile(resolve(manifest))
      const scenes: Record<string, { files: string[] }> = JSON.parse(readFileSync(manifest, 'utf8'))
      const urls: Record<string, string> = {}
      const ids = Object.keys(scenes).map(Number).sort((a, b) => a - b)
      for (let i = 0; i < ids.length; i += 4) {
        const batch = ids.slice(i, i + 4)
        const files = new Set(batch.flatMap(n => scenes[n].files))
        if (batch.includes(27)) files.add('27-heart-kokoro.svg')
        const data = Buffer.concat([...files].flatMap(name => {
          const path = join('public/controls', name)
          this.addWatchFile(resolve(path))
          const bytes = readFileSync(path), label = Buffer.from(name), size = Buffer.alloc(4)
          size.writeUInt32BE(bytes.length)
          return [Buffer.from([label.length]), label, size, bytes]
        }))
        const hash = createHash('sha256').update(data).digest('hex').slice(0, 12)
        const fileName = `assets/skin-${i}-${hash}.bin`
        if (dev) devFiles.set('/' + fileName, data)
        else this.emitFile({ type: 'asset', fileName, source: data })
        for (const n of batch) urls[n] = fileName
      }
      return `export default ${JSON.stringify(urls)}`
    },
  }
}

// docs/SUBMIT.md, the package spec, rendered for the 规范教程 tab of submit.html (one source).
function submitGuide(): Plugin {
  const id = 'virtual:submit-guide', file = 'docs/SUBMIT.md'
  return {
    name: 'submit-guide',
    resolveId(source) { return source === id ? '\0' + id : undefined },
    load(source) {
      if (source !== '\0' + id) return
      this.addWatchFile(resolve(file))
      // Links to other docs are repository files, not pages of the site.
      const md = readFileSync(file, 'utf8').replace(/\[([^\]]+)\]\((?!https?:|submit\/)[^)]+\.md\)/g, '$1')
      return `export default ${JSON.stringify(marked.parse(md, { async: false }))}`
    },
  }
}

// Precompress only immutable JS/CSS. A stale sidecar for a mutable manifest
// could otherwise mask a newer release during an incremental deployment.
function compressedAssets(): Plugin {
  return {
    name: 'compressed-assets',
    apply: 'build',
    enforce: 'post',
    writeBundle(options, bundle) {
      if (!options.dir) return
      for (const file of Object.keys(bundle)) {
        if (!/^assets\/.+\.(js|css)$/.test(file)) continue
        // Vite rewrites imports late in generateBundle. Use the final bytes.
        const path = join(options.dir, file)
        const input = readFileSync(path)
        if (input.length >= 1024) writeFileSync(`${path}.gz`, gzipSync(input, { level: 9 }))
      }
    },
  }
}

// Pages: the player (index.html), the layout admin (admin.html), song submission
// (submit.html) and its review (review.html), relative to the project root.
const api = `http://127.0.0.1:${process.env.MIKU_PORT || 8787}`
export default defineConfig({
  plugins: [vue(), assetVersions(), mvSkins(), submitGuide(), firstPreloads(), compressedAssets()], base: './',
  // /api and /u go to the submission server (server/server.ts, MIKU_DEV=1) in development and tests.
  server: { proxy: { '/api': api, '/u/': api } },
  preview: { proxy: { '/api': api, '/u/': api } },
  build: { rollupOptions: { input: { main: 'index.html', admin: 'admin.html', submit: 'submit.html', review: 'review.html' } } },
})
