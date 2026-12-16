"""Transparent album layers for seconds 20–27 and 29."""

import cv2
import numpy as np


META = {
    20: ('牵线纸杯', '#f7f3f7', '#60595f', 12),
    21: ('蓝色电波', '#0000f5', '#58f4ff', 15),
    22: ('绯红漩涡', '#0a000c', '#ff4465', 15),
    23: ('倒悬霓虹', '#1b0f5e', '#ff64f5', 8),
    24: ('红底速写', '#ec3e3f', '#211f1f', 15),
    25: ('夜色剪影', '#000012', '#93aaff', 15),
    26: ('倒挂皇冠', '#d4265b', '#07152a', 12),
    27: ('黑白红线', '#000000', '#ffffff', 15),
    29: ('失焦镜头', '#090008', '#e9ccd7', 15),
}

# Horizontal easing at the start and end of each second, in source pixels.
_SHIFT = (29, 15, 9, 6, 4, 3, 2, 1, 1, 0, 0, 0, 0, 0, 0,
          0, 0, 0, 0, 0, -1, -1, -2, -3, -4, -6, -8, -12, -18, -30)


def _expand(mask, radius):
    size = 2 * radius + 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
    return cv2.dilate(mask.astype(np.uint8), kernel).astype(bool)


def _cup(rgb, rgba):
    # The cord and controls share an ink color. Track the cord from the
    # bottom of the cover, and recover the cup from its two enclosed fills.
    green = rgb[1196:1480, 100:485, 1]
    _, labels, stats, _ = cv2.connectedComponentsWithStats((green > 169).astype(np.uint8))
    left, top, width, height, area = stats.T
    inside = ((area > 150) & (left > 0) & (top > 0)
              & (left + width < green.shape[1]) & (top + height < green.shape[0]))
    cup = inside[labels]
    y, x = np.ogrid[:green.shape[0], :green.shape[1]]
    # Above the cup the music icon is always to the left of the cord.
    right = green.shape[1] - 1 - np.argmax(green[:84, ::-1] < 165, axis=1)
    slope, intercept = np.polyfit(np.arange(len(right)), right, 1)
    cord = (np.abs(x - (slope * y + intercept - 2.5)) < 5) & (y < 148)
    layer = rgba[1196:1480, 100:485]
    edge = (_expand(cup, 6) | cord) & ~cup
    opacity = np.clip((243 - green.astype(np.float32)) * (255 / 153), 0, 255)
    layer[:, :, 3] = np.where(cup, 255, np.where(edge, opacity, 0))
    layer[edge, :3] = (95, 90, 95)


def _figure(rgb, alpha, s, t, dx):
    top, bottom = (370, 1210) if s == 24 else (455, 1550)
    r, g, b = cv2.split(rgb[top:bottom])
    if s == 24:
        shape = (r < 179) | (g > 106)
        shape[:65, :350] = False
        shape[:65, 860:] = False
    else:
        shape = (r < 155) | (g > 78) | (b > 145)
        # Restrict the regions crossed by the original controls to blue
        # hair or orange crown and their ink outlines.
        y, x = np.ogrid[top:bottom, :1080]
        x = x - dx
        icons = (y >= 1225) & (y < 1290)
        hair = (r < 112) & (g > 82) & (g < 160) & (b > 120)
        crown = (r > 180) & (g > 96) & (b < 145)
        ink = (g < 22) & (b < 50)
        near_hair = _expand(hair, 6)
        near_crown = _expand(crown, 6)
        shape &= (~icons | (x < 500) | (x > 580) | near_hair)
        shape &= (~((icons & (x < 235)) | (y > 1340)) | (near_hair & (g < 160)))
        shape &= (~(icons & (x > 840)) | near_crown | ink)
        # Discard isolated codec fringes at the original playhead.
        _, labels, stats, _ = cv2.connectedComponentsWithStats(shape.astype(np.uint8))
        shape &= stats[labels, cv2.CC_STAT_AREA] > 140

    # Restore pink lettering and costume trim, and the brief red sketch
    # over the white character, without filling gaps between the pigtails.
    _, labels, stats, _ = cv2.connectedComponentsWithStats((~shape).astype(np.uint8))
    if s == 26:
        fill = (stats[:, 4] < 3600) & (stats[:, 1] + top < 1190)
    else:
        fill = (stats[:, 4] < 16000) & (stats[:, 2] > 100) & (21 <= t <= 23)
    shape |= fill[labels]
    alpha[top:bottom] = cv2.GaussianBlur(shape.astype(np.uint8) * 255, (3, 3), 0.6)


def cut(rgb, s, t):
    """Return a straight-alpha RGBA layer in the source coordinate system."""
    dx = _SHIFT[t]
    rgba = cv2.cvtColor(rgb, cv2.COLOR_RGB2RGBA)
    alpha = rgba[:, :, 3]
    alpha.fill(0)
    if s in (24, 26):
        _figure(rgb, alpha, s, t, dx)
        if s == 26:
            # Feather with the outline color where the white track or the
            # navy playhead would otherwise bleed through the hair edge.
            tail = rgba[1340:1550]
            feather = (tail[:, :, 3] > 0) & (tail[:, :, 3] < 128)
            tail[feather, :3] = (3, 0, 18)
    else:
        bg = tuple(bytes.fromhex(META[s][1][1:]))
        diff = cv2.absdiff(rgb[445:1210], bg).max(axis=2)
        if s == 29:
            # Preserve the soft edges of the light and the defocused image.
            glow = np.clip((diff.astype(np.int16) - 2) * 24, 0, 255).astype(np.uint8)
            # Fill dark details enclosed by the glow at reduced resolution.
            small = cv2.resize(glow, (270, 192), interpolation=cv2.INTER_AREA)
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))
            small = cv2.morphologyEx(small, cv2.MORPH_CLOSE, kernel, borderValue=0)
            contours, _ = cv2.findContours(small, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(small, contours, -1, 255, cv2.FILLED)
            soft = cv2.resize(cv2.GaussianBlur(small, (9, 9), 2), (1080, 765))
            alpha[445:1210] = cv2.max(soft, cv2.GaussianBlur(glow, (11, 11), 2))
        else:
            alpha[468:1194, 177 + dx:903 + dx] = 255
            band = alpha[445:1196]
            band[diff[:len(band)] > (10 if s == 22 else 19)] = 255
            if s == 20:
                _cup(rgb, rgba)
            elif s == 21:
                # The remaining cyan plus sign touches the magenta frame.
                r, g, b = cv2.split(rgb[1196:1350, 595:])
                frame = (((r > 35) & (r > g)) | ((g < 20) & (b < 200))).astype(np.uint8)
                kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
                frame = cv2.morphologyEx(frame, cv2.MORPH_OPEN, kernel)
                # Both sides of the prop cross the cover's bottom edge.
                _, labels = cv2.connectedComponents(frame)
                attached = np.bincount(labels[0], minlength=labels.max() + 1) > 0
                attached[0] = False
                alpha[1196:1350, 595:] = attached[labels] * 255
            elif s == 23:
                # The lock of hair below the square ends between two icons.
                strip = rgb[1196:1255, 510 + dx:850 + dx]
                hair = (strip[:, :, 2] > 125) & (strip[:, :, 0] < 65)
                hair[30:, :75] = False
                alpha[1196:1255, 510 + dx:850 + dx] = hair * 255
    return rgba
