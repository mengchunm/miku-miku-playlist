"""Scene 20 (ツギハギスタッカート): the video only shows the right half of a heart line.

New idea: that half is a rope of two strands. Liking pulls one strand out of the top, at the
notch: it runs over the left lobe and down the left side to the bottom tip, where the heart
line is complete. A small knot marks the pulling point and fades as it arrives. The rope is drawn
here from the arc's own centre line (measured from the video cutout), with its twist
fixed to the rope material, so the twist slides along as the strand is pulled.
"""
import cv2
import numpy as np

AXIS = 5          # x of the vertical axis the two ends of the arc touch (cutout px)
CENTRE_Y = 30     # vertical centre of the heart in the cutout
PAD = 26          # columns added on the left for the pulled-out half
FRAMES = 40
SS = 6            # supersampling
WIDTH = 3.4       # rope thickness in px
PERIOD = 3.0      # length of one twist in px
STEP = .04
LIGHT, MID, DARK = np.array([138, 133, 144]), np.array([94, 89, 98]), np.array([58, 54, 64])


def centre_line(arc):
    """Centre line of the arc, from the bottom tip to the notch, in cutout px."""
    h, w = arc.shape[:2]
    ys, xs = np.nonzero(arc[..., 3] > 60)
    wt = arc[ys, xs, 3].astype(np.float64)
    dx, dy = xs + .5 - AXIS, CENTRE_Y - (ys + .5)
    theta = np.degrees(np.arctan2(dy, dx))
    r = np.hypot(dx, dy)
    bins = np.round(theta).astype(int)
    pts = []
    for b in range(bins.min(), bins.max() + 1):
        pick = bins == b
        if pick.sum() < 1:
            continue
        mean_r = np.average(r[pick], weights=wt[pick])
        t = np.radians(b)
        pts.append((AXIS + mean_r * np.cos(t), CENTRE_Y - mean_r * np.sin(t)))
    pts = np.array(pts)
    k = np.ones(5) / 5
    pad = np.pad(pts, ((2, 2), (0, 0)), mode='edge')
    smooth = np.stack([np.convolve(pad[:, i], k, 'valid') for i in range(2)], axis=1)
    smooth[0], smooth[-1] = pts[0], pts[-1]
    return smooth


def resample(pts, step):
    seg = np.hypot(*np.diff(pts, axis=0).T)
    s = np.concatenate([[0], np.cumsum(seg)])
    t = np.arange(0, s[-1], step)
    return np.stack([np.interp(t, s, pts[:, 0]), np.interp(t, s, pts[:, 1])], axis=1), t, s[-1]


def rope_colour(m, d):
    q = (m / PERIOD + .55 * d / (WIDTH / 2)) % 1
    col = np.where((q < .5)[:, None], LIGHT, MID).astype(np.float32)
    groove = (np.minimum(q, np.abs(q - .5)) < .07) | (q > .93)
    col[groove] = DARK
    return col * (1 - .3 * (2 * d / WIDTH) ** 2)[:, None]


def splat(canvas, pts, arclength, material, length):
    """Draw the rope along pts (px), up to `length` px from its start."""
    n = int(length / STEP)
    if n < 2:
        return
    pts, arclength = pts[:n], arclength[:n]
    tangent = np.gradient(pts, axis=0)
    tangent /= np.maximum(np.hypot(*tangent.T), 1e-6)[:, None]
    normal = np.stack([-tangent[:, 1], tangent[:, 0]], axis=1)
    for d in np.arange(-WIDTH / 2, WIDTH / 2 + 1e-6, STEP * 1.5):
        dd = np.full(len(pts), d)
        pos = (pts + normal * d) * SS
        x, y = np.round(pos[:, 0]).astype(int), np.round(pos[:, 1]).astype(int)
        ok = (x >= 0) & (x < canvas.shape[1]) & (y >= 0) & (y < canvas.shape[0])
        col = rope_colour(material[:n], dd)
        canvas[y[ok], x[ok], :3] = col[ok]
        canvas[y[ok], x[ok], 3] = 255


def knot(canvas, at, radius):
    if radius > .05:
        cv2.circle(canvas, (int(round(at[0] * SS * 16)), int(round(at[1] * SS * 16))), int(radius * SS * 16),
                   (*[int(v) for v in DARK], 255), -1, cv2.LINE_AA, 4)


def draw_sheet(arc):
    """arc: RGBA cutout of the visible half. Returns (sheet, pad, width).
    The first cell is the right half alone, the last the finished heart."""
    h, w = arc.shape[:2]
    width = PAD + w + 2
    line = centre_line(arc) + [PAD, 0]
    mirror = line.copy()
    mirror[:, 0] = 2 * (PAD + AXIS) - line[:, 0]
    right, s_r, total = resample(line, STEP)
    left, s_l, _ = resample(mirror[::-1], STEP)   # from the notch down to the bottom tip
    cells = []
    for i in range(FRAMES):
        p = i / (FRAMES - 1)
        canvas = np.zeros((h * SS, width * SS, 4), np.uint8)
        # Right strand: twist measured from the notch, as the finished left one is.
        splat(canvas, right, s_r, total - s_r, total)
        pulled = p * total
        # Left strand: twist fixed to the rope, so it slides with the tip until it stops.
        splat(canvas, left, s_l, s_l - pulled + total, pulled)
        if 0 < p < 1:
            tip = left[min(len(left) - 1, int(pulled / STEP))]
            big = canvas.astype(np.uint8)
            fade = min(1, (1 - p) / .12) * min(1, p / .05)
            knot_img = np.ascontiguousarray(canvas)
            knot_layer = np.zeros_like(canvas)
            knot(knot_layer, tip, .85 * WIDTH * fade)
            m = knot_layer[..., 3] > 0
            knot_img[m] = knot_layer[m]
            canvas = knot_img
        a = canvas[..., 3:].astype(np.float32) / 255
        pre = np.dstack([canvas[..., :3] * a, a])
        small = cv2.resize(pre, (width, h), interpolation=cv2.INTER_AREA)
        alpha = small[..., 3:]
        rgb = small[..., :3] / np.maximum(alpha, 1e-3)
        cells.append(np.dstack([np.clip(rgb, 0, 255), np.clip(alpha * 255, 0, 255)]).astype(np.uint8))
    return np.hstack(cells), PAD, width
