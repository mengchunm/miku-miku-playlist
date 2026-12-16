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


# Scene 1: the rainbow keys cast a soft glow onto the page. A hard matte cuts
# that glow into a ragged band (with bits of the baked-in icons), so below
# _GLOW_TOP the matte fades with the distance from the page colour instead.
_GLOW_TOP = 1160


def _glow(pixels, hard, ink, x, y, s):
    """Scene 1 key glow below the lowest outline: (colour, alpha, where to use them).

    Above the lowest key or character outline of each column the hard matte
    is kept. Below it there is only the soft glow and the baked-in icons; the
    icons are painted out and the alpha follows the distance from the page
    colour, so the glow fades out instead of ending in a ragged edge.
    """
    bg = np.array(list(bytes.fromhex(META[s][1][1:])), np.float32)
    r, g, b = pixels.astype(np.int16).transpose(2, 0, 1)
    diff = np.abs(pixels.astype(np.float32) - bg).max(axis=2)
    zone = (x < 259) | (abs(x - 540) < 60) | ((x > 820) & (x < 935))
    # Icon strokes are the dark teal page ink, alone or seen through the glow.
    # Key outlines are saturated (the cyan key's outline is bright blue, b > 200).
    icon = zone & (y > 1205) & (r < 120) & (g < 215) & (b < 200) & (b - g > -30)
    # Icon-coloured strokes count only where _ink kept them (it leaves out the
    # icons on the plain page, but keeps the hair outline crossing the + icon).
    strong = (diff > 78) & (hard > 0) & (y >= _GLOW_TOP) & (~icon | ink)
    rows = np.arange(pixels.shape[0])
    lowest = np.where(strong.any(axis=0), (strong * rows[:, None]).max(axis=0), 0)
    below = (rows[:, None] > lowest[None, :] + 1) & (y >= _GLOW_TOP)
    paint = cv2.dilate((icon & below).astype(np.uint8), np.ones((5, 5), np.uint8))
    clean = cv2.inpaint(np.ascontiguousarray(pixels), paint, 5, cv2.INPAINT_TELEA)
    clean = cv2.morphologyEx(clean, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    clean = cv2.GaussianBlur(clean, (5, 5), 1.5)
    soft = np.clip((np.abs(clean.astype(np.float32) - bg).max(axis=2) - 10) / 50, 0, 1)
    # Un-mix the page colour so the glow keeps its hue when semi-transparent.
    a = np.maximum(soft, 1e-3)[:, :, None]
    color = np.clip(bg + (clean.astype(np.float32) - bg) / a, 0, 255).astype(np.uint8)
    return color, (soft * 255).round().astype(np.uint8), below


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
        color, soft, below = _glow(pixels, mask, ink, x, y, s)
        region = rgba[y0:y1, x0:x1]
        region[below] = np.dstack([color, soft])[below]
    if s == 28:
        rgba[460:1200, 540:920] = _over(rgba[460:1200, 540:920], _backdrop(rgb))
    return rgba
