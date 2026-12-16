"""Transparent artwork for seconds 30 through 38 of the 1080 × 1920 source."""

import cv2
import numpy as np


META = {
    30: ('横线纸速写', '#c8c8c8', '#101010', 3),
    31: ('黑白倒影', '#f9f9f9', '#353535', 18),
    32: ('蓝色碎片', '#aeddfc', '#435fab', 2),
    33: ('橘衣抱膝', '#282828', '#ffffff', 15),
    34: ('粉色光环', '#fc009f', '#feecf4', 12),
    35: ('红幕绷带', '#e60012', '#fefcfb', 15),
    36: ('红瞳修女', '#8d8d8d', '#000000', 9),
    37: ('倒立双马尾', '#17eff2', '#000000', 15),
    38: ('蓝夜独坐', '#030baf', '#1ee9fe', 15),
}

# The artwork slides horizontally by the same amount in each one-second clip.
_LEFT = (206, 192, 186, 183, 181, 180, 179, 178, 178, 177,
         177, 177, 177, 177, 177, 177, 177, 177, 177, 176,
         176, 176, 175, 174, 173, 171, 169, 165, 159, 147)


def _ramp(delta, low, high):
    table = np.clip((np.arange(256) - low) * 255 / (high - low), 0, 255)
    return cv2.LUT(delta, table.astype(np.uint8))


def _ink(gray):
    # Estimate the local paper brightness across the vignette, including hatching.
    paper = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((51, 51), np.uint8))
    shade = cv2.subtract(paper, gray)
    shade[shade < 20] = 0
    return cv2.divide(shade, paper, scale=255)


def _monochrome(gray, left, t):
    # The music note sometimes touches the left lock. Find the first broad
    # dark stroke on each scanline and smooth past the note's thin bars.
    clean = gray.copy()
    note = clean[1225:1290, left-8:left+200]
    wide = cv2.erode((note < 38).astype(np.uint8), np.ones((1, 25), np.uint8))
    edge = np.argmax(wide, axis=1) - 12
    # Fit only rows above, between and below the UI strokes. The note head
    # joins the hair in some frames and would bias a fit over the entire edge.
    rows = np.arange(1225, 1290)
    clear = (rows < 1235) | ((rows > 1242) & (rows < 1246)) | (rows > 1280)
    curve = np.polyval(np.polyfit(rows[clear], edge[clear], 2), rows)
    border = np.arange(note.shape[1]) - curve[:, None]
    restore = border < 2
    note[restore] = 249 - 221 * np.clip(border[restore] + 1.5, 0, 1)
    clean[1225:, left+665:] = 249

    # Reconstruct just the taper where the playhead and line cover the tip.
    # Offsets are measured from the left edge of the last unobscured row.
    start = np.argmax(clean[1352] < 120)
    tip = (43, 39, 38, 37, 36, 34, 34, 34, 33, 33,
           33, 33, 33, 33, 33, 35, 36, 36, 38, 38,
           38, 38, 38, 38, 38, 38, 38, 38, 37, 38)[t]
    h = np.arange(1, 34)[:, None]
    wind = (tip - 38) * h / 33
    lo = np.interp(h, [0, 10, 18, 23, 28, 31, 33], [0, 5, 12, 17, 25, 31, 38]) + wind
    hi = np.interp(h, [0, 10, 18, 23, 28, 31, 33], [19, 21, 24, 28, 32, 35, 38]) + wind
    x = np.arange(50)
    clean[1353:] = 249
    clean[1353:1386, start:start+50] = 249 - 221 * np.clip(np.minimum(x-lo+1, hi-x), 0, 1)

    # White clothing and checkerboard highlights are close to the background.
    dark = cv2.subtract(249, clean)
    alpha = _ramp(dark, 8, 205)
    upper = alpha[:1194]
    white = cv2.medianBlur(clean[:1194], 5) > 251
    upper[white] = 255
    # Keep the enclosed light checks solid, without filling the gap in the hair.
    checks = upper[450:1030]
    checks[:] = cv2.morphologyEx(checks, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8))
    checks[checks > 25] = 255
    upper[:] = cv2.morphologyEx(upper, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    return alpha, clean


def _color_alpha(src, bg, s, left):
    diff = cv2.absdiff(src, bg)
    red, green, blue = cv2.split(diff)
    delta = cv2.max(cv2.max(red, green), blue)
    low, high = {32: (6, 32), 34: (12, 95), 35: (12, 90),
                 36: (9, 25), 37: (13, 95), 38: (9, 47)}[s]
    alpha = _ramp(delta, low, high)
    if s in (32, 37):
        # Fill the blue reflections inside the shard and the cyan hair and soles
        # that match the backdrop. Keep the blurred outside edges translucent.
        contours, _ = cv2.findContours((alpha > 150).astype(np.uint8),
                                       cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        solid = np.zeros_like(alpha)
        cv2.drawContours(solid, contours, -1, 255, cv2.FILLED)
        if s == 32:
            # Leave the soft perimeter of the moving shard at its original alpha.
            solid = cv2.erode(solid, np.ones((5, 5), np.uint8))
        alpha = cv2.max(alpha, solid)
    elif s == 38:
        alpha[468:1194, left:left+726] = 255
        alpha[:440, :left+220] = 0
        alpha[:433, left+701:] = 0
        alpha[1218:, :left+392] = 0
        alpha[1218:, left+665:] = 0
    return alpha


def cut(rgb, s, t):
    """Return a straight-alpha RGBA frame without modifying the input."""
    left = _LEFT[t]
    rgba = np.zeros((*rgb.shape[:2], 4), np.uint8)
    if s == 33:
        square = np.s_[468:1194, left:left+726]
        rgba[square] = cv2.cvtColor(rgb[square], cv2.COLOR_RGB2RGBA)
        return rgba

    top, bottom = {30: (455, 1223), 31: (455, 1390), 37: (455, 1223),
                   38: (380, 1560)}.get(s, (455, 1208))
    src = rgb[:bottom]
    dst = rgba[top:bottom]
    if s == 30:
        dst[:, :, 3] = _ink(src[top:, :, 0])
        return rgba

    bg = tuple(bytes.fromhex(META[s][1][1:]))
    if s == 31:
        alpha, gray = _monochrome(src[:, :, 0], left, t)
        dst[:, :, :3] = gray[top:, :, None]
    else:
        alpha = _color_alpha(src, bg, s, left)
        dst[:, :, :3] = src[top:]
    alpha = alpha[top:]
    dst[:, :, 3] = alpha
    # Undo the original matte on partially covered pixels.
    edge = (alpha > 0) & (alpha < 255)
    color = dst[:, :, :3]
    matte = np.asarray(bg, np.float32)
    color[edge] = np.clip(matte + (color[edge] - matte) * (255 / alpha[edge, None].astype(np.float32)), 0, 255)
    color[alpha == 0] = 0
    return rgba
