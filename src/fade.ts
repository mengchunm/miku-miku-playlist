// Volume ramps when the listener plays or pauses. iOS ignores
// HTMLMediaElement.volume, so there the element is routed once (on the first
// tap) through a Web Audio gain node; elsewhere the element's volume is ramped.
// All audio is same-origin (music/, /u/, blob:), so Web Audio can read it.
type AudioSessionNavigator = Navigator & { audioSession?: { type: string } }
type WebkitWindow = Window & { webkitAudioContext?: typeof AudioContext }
let generation = 0

export function createFader(el: HTMLAudioElement) {
  const settable = (() => {
    const before = el.volume
    el.volume = .5
    const ok = Math.abs(el.volume - .5) < .01
    el.volume = before
    return ok
  })()
  let ctx: AudioContext | undefined, gain: GainNode | undefined
  let timer = 0, level = 1, done: (() => void) | undefined

  // Called from a tap (play / pause) so the context is allowed to start.
  function prepare() {
    if (settable) return
    if (!ctx) {
      const Context = window.AudioContext ?? (window as WebkitWindow).webkitAudioContext
      if (!Context) return
      try {
        // Keep playing with the screen locked (Safari 16.4+).
        const session = (navigator as AudioSessionNavigator).audioSession
        if (session) session.type = 'playback'
        ctx = new Context()
        gain = ctx.createGain()
        ctx.createMediaElementSource(el).connect(gain).connect(ctx.destination)
        // An interruption (call, Siri) suspends the context; resume with the music.
        el.addEventListener('play', () => { if (ctx?.state !== 'running') ctx?.resume().catch(() => {}) })
      } catch { ctx = undefined; gain = undefined; return }
    }
    if (ctx.state !== 'running') ctx.resume().catch(() => {})
  }
  function set(v: number) {
    level = v
    if (gain) gain.gain.value = v
    else if (settable) el.volume = v
  }
  function stop() {
    clearInterval(timer)
    timer = 0
    const finish = done
    done = undefined
    finish?.()
  }
  // Eases to `to` over `ms`; resolves at the end, or at once when cut short.
  function ramp(to: number, ms: number) {
    stop()
    const from = level, start = performance.now()
    // Hidden pages throttle timers; a lock-screen pause takes effect at once.
    if (document.hidden || ms <= 0 || (!settable && !gain)) { set(to); return Promise.resolve() }
    return new Promise<void>(resolve => {
      done = resolve
      timer = window.setInterval(() => {
        const t = Math.min(1, (performance.now() - start) / ms)
        set(from + (to - from) * t * t * (3 - 2 * t))
        if (t >= 1) stop()
      }, 16)
    })
  }
  return {
    prepare,
    // Fades out, then pauses. A play during the fade cancels the pause.
    async pause(ms = 280) {
      const token = ++generation
      await ramp(0, ms)
      if (token === generation) el.pause()
    },
    // Starts silent and fades in once the sound actually starts.
    beforePlay() { generation++; if (el.paused) set(0); else void ramp(1, 200) },
    fadeIn(ms = 360) { void ramp(1, ms) },
    // Song changes, seeks from outside, etc.: full volume at once.
    reset() { generation++; stop(); set(1) },
  }
}
