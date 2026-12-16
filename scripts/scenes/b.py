"""Transparent album artwork for seconds 11 through 19, in source coordinates."""

import cv2
import numpy as np


META = {
    11: ('小丑舞台', '#731c2e', '#221012', 15),
    12: ('樱花振袖', '#fcdfab', '#341308', 15),
    13: ('缤纷对白', '#000011', '#ffffff', 7),
    14: ('猫耳音箱', '#f2bc3b', '#020000', 15),
    15: ('挥棒起跑', '#f0f0f0', '#000000', 12),
    16: ('梅枝金簪', '#fdf4c6', '#591f2a', 15),
    17: ('泡泡浴', '#c1f6fe', '#12468f', 5),
    18: ('薄荷体温', '#bcfdd8', '#08928c', 17),
    19: ('碎心木槌', '#fceeed', '#502f48', 24),
}


def _disc(radius):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1,) * 2)


def _solid(mask):
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(mask, contours, -1, 255, cv2.FILLED)


def _largest(mask):
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    return max(contours, key=cv2.contourArea, default=None)


def _silhouette(mask):
    result = np.zeros_like(mask)
    contour = _largest(mask)
    if contour is not None:
        cv2.drawContours(result, [contour], -1, 255, cv2.FILLED)
    return result


def _cat(rgb, alpha, t):
    # The chevron touches the left ear for three frames during the slide in.
    dots_x, _, dots_w, _ = cv2.boundingRect(alpha[:440, 775:])
    plus_x = 775 + dots_x + dots_w // 2 - 20
    alpha[:440, 775:] = 0
    if t == 0:
        alpha[:433, :266] = 0
    elif t <= 3:
        x, y = ((232, 397), (206, 404), (189, 408))[t - 1]
        alpha[:y, :280] = 0
        alpha[y:420, :x] = 0
        for row in range(y, 420):
            alpha[row, x + 5 + (row - y):280] = 0
    else:
        # The ear tip to the left of the chevron moves up to y=409.
        x, _, _, _ = cv2.boundingRect(alpha[418:419, :275])
        alpha[:408, :275] = 0
        for row in range(408, 418):
            alpha[row, x + 4 + (row - 408):275] = 0

    # Track both orange speakers through the yellow colour key. Their
    # top highlights are only about 25 RGB levels darker than the field.
    alpha[850:1100, 285:555] |= cv2.inRange(
        rgb[850:1100, 285:555], (180, 100, 20), (234, 174, 96))
    # The arm and hair cover the player. Recover the black outline only
    # within a stroke's width of a coloured fill, even on the black buttons.
    lower = rgb[1200:1590]
    paint = cv2.inRange(lower, (0, 76, 88), (225, 222, 218))
    paint[226:] = cv2.inRange(lower[226:], (0, 76, 88), (255, 255, 255))
    paint = cv2.morphologyEx(paint, cv2.MORPH_OPEN, _disc(2))
    # The speaker cone is nearly the same ochre as the background. Its
    # rectangular casing encloses both the cone and its black rim.
    casing = cv2.inRange(lower[:270, :600], (105, 112, 93), (225, 221, 214))
    casing = cv2.morphologyEx(casing, cv2.MORPH_OPEN, _disc(2))
    sleeve = _largest(casing)
    if sleeve is not None:
        hull = cv2.convexHull(sleeve)
        cv2.fillConvexPoly(paint, hull, 255)
        cv2.fillConvexPoly(alpha[1200:], hull, 255)
    _solid(paint)
    edge = cv2.dilate(paint, _disc(6))
    edge[163:179][lower[163:179, :, 1] > 226] = 0
    # Keep the pointed hair beyond the plus sign at the far right.
    alpha[1228:1286, :plus_x + 30] &= edge[28:86, :plus_x + 30]
    alpha[1228:1286, 460:625][rgb[1228:1286, 460:625, 1] > 238] = 0
    alpha[1348:1419] &= edge[148:219]
    alpha[1433:1500] &= edge[233:300]


def _mint_hair(rgb, alpha):
    # Isolate the light mint fill from the white seek bar and the timer.
    tail = rgb[1196:1485, 630:]
    inside = cv2.inRange(tail, (202, 220, 221), (242, 255, 255))
    inside = cv2.morphologyEx(inside, cv2.MORPH_OPEN, _disc(2))
    inside = _silhouette(inside)
    outline = cv2.dilate(inside, _disc(6))
    # Do not key out the occasional white highlights inside the lock.
    bar = slice(164, 185)
    outline[bar][(tail[bar, :, 0] > 242) & (inside[bar] == 0)] = 0
    alpha[1196:, :630] = 0
    alpha[1196:1485, 630:] &= outline


def cut(rgb, s, t):
    """Return an independent straight-alpha RGBA frame without the player UI."""
    top = 375 if s == 14 else 450
    bottom = {12: 1310, 14: 1590, 18: 1485, 19: 1320}.get(s, 1210)
    bg = tuple(bytes.fromhex(META[s][1][1:]))
    tol = {12: 8, 13: 14, 14: 36, 15: 4, 16: 22, 18: 14}.get(s, 12)
    alpha = np.zeros(rgb.shape[:2], np.uint8)
    art = alpha[top:bottom]
    art[:] = cv2.bitwise_not(cv2.inRange(rgb[top:bottom],
                                        tuple(v - tol for v in bg),
                                        tuple(v + tol for v in bg)))
    if s == 12:
        alpha[1220:, :320] = 0
        alpha[1220:, 800:] = 0
    elif s == 13:
        # The dark outlines and speech balloons share the background colour.
        # Bridge the ink and keep the solid lower part of the moving square.
        x, _, w, _ = cv2.boundingRect(alpha[1100:1192])
        alpha[860:1192, x:x + w] = 255
        art[:] = cv2.morphologyEx(art, cv2.MORPH_CLOSE, _disc(7))
        _solid(art)
    elif s == 14:
        _cat(rgb, alpha, t)
    elif s == 18:
        _mint_hair(rgb, alpha)
    elif s == 19:
        # All the controls are detached from the moving sleeve and mallet.
        art[:] &= _silhouette(art)

    art[:] = cv2.morphologyEx(art, cv2.MORPH_CLOSE, _disc(1))
    if s in (11, 16):
        # The kimono sleeve is the same yellow as the surrounding field.
        _solid(art)
    return np.dstack((rgb, alpha))
