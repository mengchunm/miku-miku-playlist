"""Build the approved fixed-body loop for 帝国少女 from the original frames."""
import cv2
import numpy as np
from PIL import Image

from build_controls import SLIDE

FIRST, LAST = 5, 27
SIZE = 726


def build_loop(load, out):
    def cover(t):
        left = SLIDE[t] + 1
        return load(750 + t)[468:1194, left:left + SIZE].copy()

    y, x = np.mgrid[:SIZE, :SIZE]
    # Trace the boundary between the waving hair and the seated silhouette.
    fixed = (y > np.interp(x, [0, 240, 375, 460, 520, 580, 665, 725],
                            [280, 320, 500, 396, 374, 400, 520, 635])) | ((x < 205) & (y > 120))
    ref_blue = cover(15)[:, :, 2]
    body = cv2.GaussianBlur(((ref_blue < 69) & fixed).astype('float32'), (5, 5), .95)

    def stabilize(src):
        # Align the roots on the head contour, tapering to zero at the right edge.
        shift = 246 - (np.argmax(src[50, 150:, 2] > 80) + 150)
        warp = x - shift * np.clip((725 - x) / 360, 0, 1)
        a = cv2.remap(src, warp.astype('float32'), y.astype('float32'), cv2.INTER_LINEAR,
                      borderMode=cv2.BORDER_REPLICATE)
        # Fill exposed margins from the nearest visible background pixel.
        dark = cv2.dilate((a[:, :, 2] < 72).astype('uint8'), np.ones((7, 7), np.uint8))
        _, labels = cv2.distanceTransformWithLabels(dark, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        # Leave the interior of the head intact along the mask boundary.
        rim = fixed & (dark > 0) & (body < 1) & (ref_blue >= 69)
        a[rim] = a[dark == 0][labels[rim] - 1]
        return (a * (1 - body[:, :, None]) + body[:, :, None] * [0, 0, 18]).astype('uint8')

    cell, cols, rows = 576, 5, 5
    atlas = Image.new('RGB', (cols * cell, rows * cell))
    for i, t in enumerate(range(FIRST, LAST + 1)):
        tile = Image.fromarray(stabilize(cover(t))).resize((cell, cell), Image.Resampling.LANCZOS)
        atlas.paste(tile, (i % cols * cell, i // cols * cell))
    atlas.save(out / '25-loop.webp', quality=93, method=5)
    return {'first': FIRST, 'last': LAST, 'box': [177, 468, SIZE, SIZE], 'cols': cols, 'rows': rows}
