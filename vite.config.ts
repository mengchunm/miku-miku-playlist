import { createHash } from 'node:crypto'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative, sep } from 'node:path'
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

// docs/SUBMIT.md, the package spec, rendered for the 规范教程 tab of submit.html (one source).
function submitGuide(): Plugin {
  const id = 'virtual:submit-guide', file = 'docs/SUBMIT.md'
  return {
    name: 'submit-guide',
    resolveId(source) { return source === id ? '\0' + id : undefined },
    load(source) {
      if (source !== '\0' + id) return
      this.addWatchFile(file)
      // Links to other docs are repository files, not pages of the site.
      const md = readFileSync(file, 'utf8').replace(/\[([^\]]+)\]\((?!https?:|submit\/)[^)]+\.md\)/g, '$1')
      return `export default ${JSON.stringify(marked.parse(md, { async: false }))}`
    },
  }
}

// Pages: the player (index.html), the layout admin (admin.html), song submission
// (submit.html) and its review (review.html), relative to the project root.
const api = `http://127.0.0.1:${process.env.MIKU_PORT || 8787}`
export default defineConfig({
  plugins: [vue(), assetVersions(), submitGuide()], base: './',
  // /api and /u go to the submission server (server/server.ts, MIKU_DEV=1) in development and tests.
  server: { proxy: { '/api': api, '/u/': api } },
  preview: { proxy: { '/api': api, '/u/': api } },
  build: { rollupOptions: { input: { main: 'index.html', admin: 'admin.html', submit: 'submit.html', review: 'review.html' } } },
})
