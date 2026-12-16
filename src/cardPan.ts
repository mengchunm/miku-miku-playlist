// Cumulative rightward correction in 1080px design space, frames 23–29.
// Each step cancels the median horizontal feature motion between adjacent
// atlas cells. Keep frame 29 corrected for the resting art and effect layers.
// 帝国少女 (25) already has its own offsets and a stabilized loop.
const rightByScene: number[][] = [
  [-0.0, -0.0, 0.1, 0.5, 1.8, 4.9, 13.0], // 00
  [-0.0, 0.1, 0.5, 1.3, 3.1, 6.6, 15.2], // 01
  [-0.0, -0.0, 0.0, 0.2, 1.2, 3.7, 10.3], // 02
  [0.9, 2.2, 4.0, 6.6, 10.4, 16.7, 28.5], // 03
  [1.0, 2.2, 3.7, 5.3, 7.9, 12.4, 21.6], // 04
  [0.9, 2.1, 3.8, 6.1, 9.7, 15.3, 26.3], // 05
  [0.8, 1.7, 2.7, 4.3, 7.0, 12.0, 22.1], // 06
  [1.3, 2.7, 4.3, 6.1, 8.5, 12.4, 20.5], // 07
  [1.5, 3.8, 6.8, 10.8, 16.5, 24.9, 39.1], // 08
  [0.5, 1.6, 3.0, 5.2, 8.9, 14.9, 25.9], // 09
  [1.0, 2.4, 4.2, 6.8, 10.6, 16.7, 28.4], // 10
  [1.4, 3.1, 5.2, 8.0, 11.8, 17.8, 28.9], // 11
  [0.4, 1.1, 2.1, 3.7, 6.2, 10.6, 19.4], // 12
  [0.8, 1.9, 3.4, 5.6, 9.0, 14.7, 25.6], // 13
  [0.9, 2.1, 3.7, 6.0, 9.3, 14.8, 25.0], // 14
  [0.8, 1.8, 3.2, 5.3, 8.4, 13.6, 23.6], // 15
  [0.9, 2.4, 4.5, 7.5, 11.8, 18.5, 30.5], // 16
  [0.8, 1.6, 2.3, 4.6, 8.1, 14.1, 24.5], // 17
  [0.9, 2.1, 3.7, 6.0, 9.4, 15.0, 25.6], // 18
  [0.7, 2.1, 3.8, 6.1, 9.1, 13.9, 22.9], // 19
  [1.0, 2.2, 4.5, 7.4, 11.3, 17.4, 29.3], // 20
  [0.8, 2.0, 3.6, 5.8, 9.0, 14.5, 24.8], // 21
  [1.1, 2.8, 5.0, 8.0, 12.1, 18.3, 29.9], // 22
  [0.4, 1.2, 2.4, 4.2, 7.3, 12.9, 23.8], // 23
  [-0.6, -0.1, 1.4, 3.9, 7.9, 14.6, 27.4], // 24
  [], // 25
  [1.5, 2.9, 4.6, 7.0, 10.6, 16.4, 27.4], // 26
  [0.9, 2.2, 4.0, 6.5, 10.3, 16.5, 28.2], // 27
  [0.6, 1.4, 2.5, 4.2, 6.9, 11.6, 21.1], // 28
  [1.0, 2.8, 5.6, 9.5, 15.2, 24.0, 40.0], // 29
  [0.9, 2.1, 3.8, 6.2, 10.0, 16.1, 27.7], // 30
  [0.8, 1.9, 3.5, 5.8, 9.2, 15.1, 26.1], // 31
  [1.2, 2.5, 4.2, 6.5, 9.9, 15.4, 26.1], // 32
  [1.0, 2.3, 4.0, 6.5, 10.2, 16.2, 27.5], // 33
  [1.0, 2.2, 3.8, 6.2, 9.8, 15.6, 26.5], // 34
  [0.7, 1.6, 3.0, 5.3, 8.9, 15.0, 26.4], // 35
  [1.0, 2.2, 3.9, 6.3, 10.0, 16.0, 27.6], // 36
  [1.3, 2.7, 4.5, 6.9, 10.5, 16.4, 27.5], // 37
  [0.3, 2.3, 5.5, 9.7, 15.1, 22.9, 36.0], // 38
]

// The source pans the card itself along the same path across songs. Track
// its edges, not the moving subject. These are the design-pixel corrections
// for cells 0–22 (also visible in scene 25's control offsets).
const entryPan = [-29.5, -15.3, -9.8, -6.7, -4.9, -3.6, -2.7, -2, -1.5, -1.1,
  -.8, -.6, -.5, -.4, -.3, -.2, -.1, 0, .1, .3, .6, 1, 1.5]

// ヒバナ has no fixed paper edge. Follow the portrait as the foreground moves.
const hibanaEntry = [-48.2, -29.7, -19.7, -12.5, -8, -5, -2.5, -.8]

export function cardPan(id: number, frame: number) {
  const tail = rightByScene[id]
  if (!tail?.length) return 0
  if (frame >= 23) return tail[frame - 23] ?? 0
  if (id === 29) return hibanaEntry[frame] ?? 0
  // The raw card's resting edge is 29.5 px left of centre. Match its
  // corrected position on restart, then ease into the existing end pan.
  const t = Math.max(0, (frame - 4) / 18)
  const mix = t * t * (3 - 2 * t)
  return entryPan[frame] + (tail[6] - 29.5) * (1 - mix) - entryPan[22] * mix
}
