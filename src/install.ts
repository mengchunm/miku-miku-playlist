// 添加到主屏幕 (settings): Android / desktop Chrome and Edge offer an install prompt
// (beforeinstallprompt), which the button opens. iOS has no such API, so the button shows
// the Safari steps instead. Hidden when the page already runs from the home screen.
import { ref } from 'vue'

interface InstallPrompt extends Event { prompt(): Promise<void>, userChoice: Promise<{ outcome: string }> }
let deferred: InstallPrompt | undefined
export const canPrompt = ref(false)
export const standalone = ref(matchMedia('(display-mode: standalone)').matches || (navigator as Navigator & { standalone?: boolean }).standalone === true)
export const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)

window.addEventListener('beforeinstallprompt', e => {
  e.preventDefault()
  deferred = e as InstallPrompt
  canPrompt.value = true
})
window.addEventListener('appinstalled', () => { canPrompt.value = false; deferred = undefined })
matchMedia('(display-mode: standalone)').addEventListener('change', e => { standalone.value = e.matches })

/** Opens the browser's install prompt; false when there is none (show the steps instead). */
export async function promptInstall() {
  if (!deferred) return false
  await deferred.prompt()
  await deferred.userChoice.catch(() => undefined)
  deferred = undefined
  canPrompt.value = false
  return true
}
