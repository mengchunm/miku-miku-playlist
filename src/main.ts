import { createApp } from 'vue'
import App from './App.vue'
import './style.css'

createApp(App).mount('#app')

// Offline / instant reopen for the home-screen app (public/sw.js). Production
// only; not inside the admin preview iframe.
if (import.meta.env.PROD && 'serviceWorker' in navigator && isSecureContext
  && new URLSearchParams(location.search).get('embed') !== '1') {
  addEventListener('load', () => { navigator.serviceWorker.register('./sw.js', { scope: './' }).catch(() => {}) })
}

// iOS Safari only applies :active (the press feedback) when a touchstart
// listener exists.
document.addEventListener('touchstart', () => {}, { passive: true })
