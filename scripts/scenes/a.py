"""Transparent artwork for seconds 2 through 10, in original frame coordinates."""

import cv2
import numpy as np


META = {
    2: ('红线与袖口', '#c0d1e1', '#000000', 15),
    3: ('像素碎片', '#deebd2', '#697a78', 10),
    4: ('皇冠与长发', '#c21ba1', '#2c1f3b', 8),
    5: ('两百日元', '#e0fcf4', '#000000', 15),
    6: ('苹果平衡术', '#fc4893', '#000000', 2),
    7: ('电车吊环', '#d8e2e2', '#000000', 15),
    8: ('双手比耶', '#fd9900', '#000000', 19),
    9: ('沉入深蓝', '#d2e8f2', '#448fb4', 20),
    10: ('耳机与画笔', '#f9f2ab', '#5d5944', 15),
}


def _outline(core):
    # The illustrated black strokes are about six pixels wide. The UI can
    # touch those strokes, so connectivity alone cannot separate the two.
    core = cv2.morphologyEx(core, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    return cv2.dilate(core, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)))


def _sleeve(rgb, mask, left):
    area = rgb[1200:1510]
    grey = cv2.inRange(area, (30, 30, 33), (65, 65, 73))
    sleeve = _outline(grey)
    # Only the swinging sleeve crosses the progress bar and transport row.
    mask[1350:1365, :380] = 0
    # Keep the turquoise trim where the sleeve swings past the back button.
    trim = cv2.inRange(area[260:], (0, 120, 120), (110, 255, 255))
    sleeve[260:] |= _outline(trim)
    mask[1365:1498] &= sleeve[165:298]
    # The glove and the red thread can also pass over the heart and plus.
    cyan = cv2.inRange(area, (0, 125, 125), (100, 255, 255))
    thread = cv2.inRange(area, (125, 0, 45), (255, 120, 200))
    keep = sleeve | _outline(cyan) | thread
    for x in (left + 330, left + 674):
        mask[1225:1289, x:x + 70] &= keep[25:89, x:x + 70]
    mask[1225:1289, :left + 65] = 0


def cut(rgb, s, t):
    """Return a full-size straight-alpha RGBA frame. The input is read-only."""
    bottom = {2: 1612, 4: 1357, 6: 1290, 10: 1250}.get(s, 1210)
    roi = rgb[450:bottom]
    delta = cv2.absdiff(roi, tuple(map(int, rgb[0, 0])))
    diff = cv2.max(cv2.max(delta[:, :, 0], delta[:, :, 1]), delta[:, :, 2])
    # The train passenger's face and the pale yellow canvas are very close
    # to their backgrounds. Reject codec speckles before keying those colors.
    threshold = {5: 14, 7: 8, 9: 13, 10: 9}.get(s, 24)
    if s in (7, 9, 10):
        diff = cv2.medianBlur(diff, 3)
    mask = np.zeros(rgb.shape[:2], np.uint8)
    art = mask[450:bottom]
    cv2.threshold(diff, threshold, 255, cv2.THRESH_BINARY, art)

    if s in (2, 4, 6, 10):
        # The whole player shifts horizontally near both ends of each second.
        left = int(mask[1230:1246, :300].any(axis=0).argmax())
        if s == 2:
            _sleeve(rgb, mask, left)
        elif s == 4:
            hair = cv2.inRange(rgb[1200:1300], (10, 90, 100), (85, 165, 190))
            mask[1225:1290] &= _outline(hair)[25:90]
            mask[1354:1357, :left + 165] = 0
        else:
            # A single lock of hair or headphone cable hangs between icons.
            mask[1225:, :left + 70] = 0
            mask[1225:, left + 335:] = 0
    elif s == 5:
        # The nearly white wrapper spans both ends of the top printed rule.
        xs = np.flatnonzero(mask[925])
        if xs.size:
            mask[925:1158, xs[0]:xs[-1] + 1] = 255

    # Preserve detached animation details and discard isolated codec noise.
    _, labels, stats, _ = cv2.connectedComponentsWithStats(art)
    keep = stats[:, cv2.CC_STAT_AREA] >= (200 if s == 2 else 36)
    keep[0] = False
    art[:] = keep[labels] * np.uint8(255)
    _, holes, stats, _ = cv2.connectedComponentsWithStats(255 - art)
    # The irises (8) and cheek shading (10) match the background, as does
    # a broad band through the apple's gradient (6).
    fill = stats[:, cv2.CC_STAT_AREA] < {8: 600, 10: 500}.get(s, 90)
    if s == 6:
        fill |= (stats[:, cv2.CC_STAT_WIDTH] > 90) & (stats[:, cv2.CC_STAT_HEIGHT] < 60)
    fill[0] = False
    art[fill[holes]] = 255

    # At a partially covered edge, estimate coverage from the local contrast
    # and remove the baked-in background before returning straight alpha.
    rgba = np.zeros((*mask.shape, 4), np.uint8)
    out = rgba[450:bottom]
    out[:, :, :3] = cv2.bitwise_and(roi, roi, mask=art)
    out[:, :, 3] = art
    edge = cv2.subtract(art, cv2.erode(art, np.ones((5, 5), np.uint8)))
    peak = cv2.dilate(diff, np.ones((7, 7), np.uint8))
    y, x = np.nonzero(edge)
    coverage = np.clip(diff[y, x] / np.maximum(peak[y, x] * 0.93, 1), 0.05, 1)
    bg = rgb[0, 0].astype(np.float32)
    out[y, x, :3] = np.clip(bg + (roi[y, x] - bg) / coverage[:, None], 0, 255)
    out[y, x, 3] = np.rint(coverage * 255)
    return rgba
