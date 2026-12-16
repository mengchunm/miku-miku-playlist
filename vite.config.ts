import { createHash } from 'node:crypto'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative, sep } from 'node:path'
import { defineConfig, type Plugin } from 'vite'
import vue from '@vitejs/plugin-vue'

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

// Two pages: the player (index.html) and the layout admin (admin.html), relative to the project root.
export default defineConfig({
  plugins: [vue(), assetVersions()], base: './',
  build: { rollupOptions: { input: { main: 'index.html', admin: 'admin.html' } } },
})
