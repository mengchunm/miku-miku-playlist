// URL of a file in public/ ('controls/12-play.webp'), with its content hash in production
// (vite.config.ts) so it can be cached for good and a changed file is fetched again.
import versions from 'virtual:asset-versions'

export function asset(path: string) {
  const name = path.replace(/^\.?\//, '')
  const v = versions[name]
  return `${import.meta.env.BASE_URL}${name}${v ? `?v=${v}` : ''}`
}
