"""恋は戦争: recolour just the moving heart on the cyan armband."""
import cv2
import numpy as np
from PIL import Image

# Median RGB of the saturated threads across all 30 source frames.
THREAD = (209, 2, 88)


def liked_frame(frame, origin):
    # Locate in design coordinates before atlas downsampling. The sleeve swings
    # left by over 100 px and rotates, but the heart remains an isolated island.
    x, y = 176 + 420 - origin[0], 466 + 360 - origin[1]
    out = np.array(frame)
    patch = out[y:y+100, x:x+220, :3]
    _, labels, stats, _ = cv2.connectedComponentsWithStats((patch.max(axis=2) < 110).astype(np.uint8))
    matches = [i for i, (_, _, w, h, area) in enumerate(stats)
               if i and 45 <= w <= 54 and 40 <= h <= 48 and 1400 <= area <= 1550]
    if len(matches) != 1:
        raise ValueError(f'Expected one sleeve heart, found {len(matches)}')
    # The cyan cloth has almost no red. Recover edge coverage from its green
    # channel and replace black ink without painting over the underlying cloth.
    mask = cv2.dilate((labels == matches[0]).astype(np.uint8), np.ones((3, 3), np.uint8))
    coverage = np.clip(1 - patch[..., 1].astype(float) / 230, 0, 1) * mask
    patch[:] = np.clip(patch + coverage[..., None] * THREAD, 0, 255).astype(np.uint8)
    return Image.fromarray(out)
