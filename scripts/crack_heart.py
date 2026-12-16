"""Scene 19 (恋愛裁判): the video's heart is already broken (pink, a lightning crack).

Before a like the heart is whole and dark, like the scene's other controls. Liking waits for the hammer in the
cover animation, then opens a crack from the middle of the existing one outwards, the two halves jolt apart and settle,
and the colour turns to the video's pink. The last cell is the video's own heart.
"""
import cv2
import numpy as np

FRAMES = 33
HIT = 23           # frame at which the hammer lands (30 fps, like the cover)
DARK = np.array([77, 48, 69], np.float32)      # played line / play button of this scene
MS = 1100                                      # playing time of the whole sheet


def smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def crack_sheet(still):
    h, w = still.shape[:2]
    alpha = still[..., 3].astype(np.float32)
    mask = (alpha > 110).astype(np.uint8)
    closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    whole = closed > 0
    gap = whole & (alpha < 128)
    # The whole heart is the video's own outline (so its edge is as round as the finished
    # heart's) with the crack filled in solid, then made symmetric: the left half is mirrored
    # over the right, which carries a small bump in the video.
    soft_whole = np.maximum(alpha, (cv2.dilate(gap.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0) * whole * 255.0)
    cols = np.nonzero(alpha[2:5].max(axis=0) > 128)[0]
    axis = (cols.min() + cols.max() + 1) / 2
    flipped = np.zeros_like(soft_whole)
    for x in range(w):
        t = int(round(2 * axis - 1 - x))
        if 0 <= t < w:
            flipped[:, t] = soft_whole[:, x]
    soft_whole = np.where((np.arange(w) + .5 < axis)[None, :], soft_whole, flipped)
    # Round the lobe tops and corners: blur at 4x, then cut with a soft ramp.
    big = cv2.GaussianBlur(cv2.resize(soft_whole, (w * 4, h * 4), interpolation=cv2.INTER_CUBIC), (0, 0), 6.5)
    soft_whole = cv2.resize(np.clip((big - 118) * 2.2, 0, 255), (w, h), interpolation=cv2.INTER_AREA)
    ys, xs = np.nonzero(gap)
    cx, cy = xs.mean(), ys.mean()
    yy, xx = np.mgrid[:h, :w]
    dist = np.hypot(xx + .5 - cx, yy + .5 - cy)
    dmax = dist[gap].max()
    zone = cv2.dilate(gap.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    pink = np.median(still[alpha > 200][:, :3], axis=0).astype(np.float32)
    rgb_final = np.where((alpha > 30)[..., None], still[..., :3].astype(np.float32), pink)
    cells = []
    for i in range(FRAMES):
        # Intact until the hammer of the cover animation lands (cover frame 23 = this cell),
        # then the crack opens, a burst of scale, and the colour turns pink.
        crack = smooth((i - HIT) / 6)
        colour = smooth((i - HIT + 1) / (FRAMES - HIT))
        beat = 0
        burst = .06 * np.sin(np.pi * np.clip((i - HIT) / 7, 0, 1))
        jolt = beat + burst
        reach = crack * 1.15 * dmax
        rev = np.clip((reach - dist) / (.2 * dmax), 0, 1)
        base = soft_whole * (1 - colour) + alpha * colour       # the stray bump melts into the video's shape
        a = np.where(zone, soft_whole * (1 - rev) + alpha * rev, base)
        rgb = DARK * (1 - colour) + rgb_final * colour
        pre = np.dstack([rgb * (a / 255)[..., None], a])
        if jolt > .002:
            # Scale about the centre: heartbeats, then a burst as it breaks.
            m = np.float32([[1 + jolt, 0, -jolt * w / 2], [0, 1 + jolt, -jolt * h / 2]])
            pre = cv2.warpAffine(pre.astype(np.float32), m, (w, h), flags=cv2.INTER_LINEAR)
        al = np.clip(pre[..., 3:], 0, 255)
        out = np.dstack([pre[..., :3] / np.maximum(al / 255, 1e-3), al])
        cells.append(np.clip(out, 0, 255).astype(np.uint8))
    cells[-1] = still.copy()
    return np.hstack(cells)
