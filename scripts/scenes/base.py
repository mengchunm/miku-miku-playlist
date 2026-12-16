"""Transparent artwork for seconds 0, 1 and 28, in original frame coordinates."""

import cv2
import numpy as np


META = {
    0: ('纯白', '#fcfcfc', '#111316', 11),
    1: ('青绿', '#54f3ea', '#055971', 25),
    28: ('暖沙', '#ebc497', '#42343c', 15),
}

# Source region that contains the character in every frame of the scene.
_BOX = {0: (120, 440, 960, 1240), 1: (120, 440, 960, 1336), 28: (0, 440, 720, 1530)}


def _ink(pixels, s, t, x, y):
    r, g, b = pixels.astype(np.int16).transpose(2, 0, 1)
    # Use the outline to preserve enclosed areas matching the page colour.
    if s == 0:
        return ((r < 213) | (g < 213)) & (y < 1229)
    if s == 1:
        ink = (g < 204) | (r > 121) | (b < 179)
        # Remove the baked-in icons below the moving hand and keyboard.
        icons = (x < 259) | (abs(x - 540) < 60) | ((x > 847) & (x < 910))
        ui = icons & (y > 1228) & (r < 101) & (g > 86) & (g < 216) & (b - g < 54)
        if t < 9:
            ui &= (x < 260) | (x > 830) | ((x > 508) & (g > 100))
        # The + icon drifts left during the scene; by then nothing else is there.
        if t >= 20:
            # Its stem under the purple key's glow is bluer than the plain icon.
            ui |= (x > 818) & (x < 862) & (y > 1228) & (r < 101) & (g > 86) & (g < 216) & (b - g < 80)
        # Cyan keys match the background almost exactly. Preserve their
        # blue outlines so the fill step also retains their interiors.
        if t >= 23:
            ink |= (x > 535) & (y > 1170) & (b > 215) & ((b - g > 22) | (g > 235) & (b > 243))
        return ink & ~ui
    # Only the dark border of the seated character is needed. The blurred
    # figure in the background is composited separately by _backdrop.
    ink = ((r < 52) & (g < 50) & (b < 60)) | ((r < 74) & (g < 115) & (y < 1200))
    ink |= (r > g + 25) & (b > g + 5) & (r < 135) & (y < 1200)
    ink |= (r > 110) & (b > r + 3) & (x > 225) & (x < 485) & (y > 1370)
    ink &= ~((y > 1230) & (x < 221))
    ink &= ~((y > 1330) & (x < 224))
    ink &= ~((y > 1420) & (x > 500))
    ink &= ~((y > 1350) & (r > 45) & (r > g - 5))
    return ink


def _backdrop(rgb):
    """Softened plate of the defocused figure behind the scene 28 character."""
    plate = rgb[460:1200, 540:920].copy()
    # The seated character covers the left edge of the plate.
    plate[:, :108] = plate[:, 108:109]
    plate = cv2.GaussianBlur(plate, (21, 21), 5)
    w = plate.shape[1]
    ramp = np.interp(np.arange(w) / w, (0, .15, .92, 1), (0, 1, 1, 0))
    alpha = np.broadcast_to(ramp * 255, plate.shape[:2]).astype(np.uint8)
    return np.dstack([plate, alpha])


def _over(top, bottom):
    """Straight-alpha source-over of two RGBA uint8 images."""
    ta = top[:, :, 3:].astype(np.float32) / 255
    ba = bottom[:, :, 3:].astype(np.float32) / 255
    a = ta + ba * (1 - ta)
    color = top[:, :, :3] * ta + bottom[:, :, :3] * ba * (1 - ta)
    color = np.divide(color, a, out=np.zeros_like(color), where=a > 0)
    return np.dstack([color, a * 255]).round().astype(np.uint8)


# Frame-by-frame centres of the source heart. All three baked controls move
# together, independently of the hand and the illuminated keys above them.
_HEART_X = [566,552,547,544,542,540,540,539,538,538,538,538,537,537,537,
            537,537,537,537,537,537,536,536,535,534,532,530,526,520,509]


def _glow(pixels, x, y, t):
    """Keep the original coloured light and cyan keys, removing the source UI.

    The tips of the keys are close to the paper colour. Unmix the paper
    continuously instead of cutting a different lower edge in each column.
    """
    centre = _HEART_X[t]
    r, g, b = pixels.astype(np.int16).transpose(2, 0, 1)
    left = (abs(x - centre + 339) < 31) & (y >= 1233) & (y < 1283)
    plus = (abs(x - centre - 342) < 30) & (y >= 1228) & (y < 1287)
    plus &= (abs(x - centre - 342) <= 5) | (abs(y - 1257) <= 5)
    heart = (abs(x - centre) < 29) & (y >= 1232) & (y < 1284)
    # The dark sleeve crosses the left lobe before the fourth key appears.
    if 2 <= t <= 7:
        heart &= (y + x > [0, 0, 1762, 1795, 1813, 1811, 1778, 1735][t])
    if t >= 18:
        heart &= False
    icon = (left | plus | heart) & (g < 222) & (r < 148) & (b < 209) & (g < b + 41)
    mask = cv2.dilate(icon.astype(np.uint8), np.ones((5, 5), np.uint8))
    clean = cv2.inpaint(np.ascontiguousarray(pixels), mask, 5, cv2.INPAINT_TELEA)
    if t >= 7:
        # Keep the red rim from bleeding into the removed music-note stem.
        cx = centre - 332 - x[0, 0]
        for j in range(1236 - y[0, 0], 1282 - y[0, 0]):
            line = clean[j]
            if line[cx+14, 1] > 138:
                line[cx-11:cx+12] = np.linspace(line[cx-12], line[cx+12], 23)
    if t >= 18:
        # Only the lower point of the heart protrudes from below the green key.
        # Continue the adjacent glow through it, without blurring the rim above.
        start = [1252, 1266, 1279, 1279, 1279, 1279, 1274, 1266, 1263, 1263, 1263, 1263][t-18]
        d = (28 if t < 20 else 21)
        cx = centre - x[0, 0]
        rows = clean[start-y[0, 0]:1284-y[0, 0]]
        rows[:, cx-d:cx+d] = np.linspace(rows[:, cx-d-1], rows[:, cx+d], 2*d, axis=1)
    bg = np.array([84, 243, 234], np.float32)
    delta = clean.astype(np.float32) - bg
    diff = np.abs(delta).max(axis=2)
    alpha = np.clip((diff - 4) / 42, 0, 1)
    colour = np.clip(bg + delta / np.maximum(alpha[..., None], .01), 0, 255)
    return np.dstack((colour, alpha * 255)).round().astype(np.uint8)


def cut(rgb, s, t):
    """Return a full-size straight-alpha RGBA frame. The input is read-only."""
    x0, y0, x1, y1 = _BOX[s]
    pixels = rgb[y0:y1, x0:x1]
    y, x = np.ogrid[y0:y1, x0:x1]
    ink = _ink(pixels, s, t, x, y)
    edge = cv2.morphologyEx(ink.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(edge, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    mask = np.zeros_like(edge)
    cv2.drawContours(mask, [c for c in contours if cv2.contourArea(c) > 250], -1, 255, -1)
    if s == 28:
        # Small gaps between hair strands and between the two legs.
        r, g, b = pixels.astype(np.int16).transpose(2, 0, 1)
        mask[(r > 190) & (g > 135) & (b < g - 14) & (x < 540)] = 0
    alpha = cv2.GaussianBlur(mask, (3, 3), .75)
    rgba = np.zeros((*rgb.shape[:2], 4), np.uint8)
    rgba[y0:y1, x0:x1] = np.dstack([pixels, alpha])
    if s == 1:
        start = 1160 - y0
        rgba[1160:y1, x0:x1] = _glow(pixels[start:], x, y[start:], t)
    if s == 28:
        rgba[460:1200, 540:920] = _over(rgba[460:1200, 540:920], _backdrop(rgb))
    return rgba
