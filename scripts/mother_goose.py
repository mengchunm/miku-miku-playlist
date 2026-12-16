"""アンノウン・マザーグース (scene 31): the liked atlas. The faceted grey heart the girl
holds turns to the rose and peach of the user's reference (backup/2026-12-15/
mother-goose-before-liked-*/reference.png): each grey level of the facets, the swirl and the
checker maps to a colour of that palette, so the facets keep their light and shade. The
black ink and the white of the drawing are left as they are, as is the original atlas.

    .work/env/bin/python -I scripts/mother_goose.py      # writes 31-liked.webp, 31-liked-thumb.webp
"""
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SCENES = ROOT / 'public' / 'scenes'
ID = 31

# Grey level of the drawing -> colour (the reference's dark rose, rose, light rose, peach).
# Below 55 (ink) and above 246 (paper white) the original is kept, with a soft ramp.
ANCHORS = [
    (55, (55, 55, 55)),
    (95, (168, 87, 108)),
    (120, (180, 100, 118)),
    (145, (200, 118, 126)),
    (175, (214, 152, 146)),
    (205, (232, 187, 171)),
    (232, (243, 211, 195)),
    (246, (246, 246, 246)),
]
LUT = np.stack([np.interp(np.arange(256), [a for a, _ in ANCHORS], [c[i] for _, c in ANCHORS]) for i in range(3)], axis=1)


def recolour(rgba, scale):
    """rgba: an image of the scene at `scale` × video pixels."""
    out = rgba.copy()
    rgb = rgba[..., :3].astype(np.float32)
    grey = rgb.mean(axis=2)
    opaque = rgba[..., 3] > 200 if rgba.shape[2] == 4 else np.ones(grey.shape, bool)
    # The heart: large areas of mid grey. Thin grey lines (antialiasing between the black and
    # white of the drawing) are opened away, small pieces dropped.
    mid = ((grey > 70) & (grey < 242) & opaque).astype(np.uint8)
    # The checker's small grey squares are first joined (close), then thin lines opened away.
    j = max(3, int(round(17 * scale)) | 1)
    mid = cv2.morphologyEx(mid, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (j, j)))
    k = max(3, int(round(9 * scale)) | 1)
    mid = cv2.morphologyEx(mid, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mid)
    keep = [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] > 2500 * scale * scale]
    heart = np.isin(labels, keep).astype(np.uint8)
    # Close the checker's white squares and the edges into the heart, then a soft border.
    c = max(3, int(round(15 * scale)) | 1)
    heart = cv2.morphologyEx(heart, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (c, c)))
    # Only grey that is a patch of its own (facets, checker squares) inside the heart is
    # coloured: thin grey lines of the cuffs and boxes that the closing reached stay grey.
    f = max(3, int(round(6 * scale)) | 1)
    patches = cv2.morphologyEx(((grey > 70) & (grey < 242) & opaque).astype(np.uint8), cv2.MORPH_OPEN, np.ones((f, f), np.uint8))
    heart = cv2.dilate(heart & patches, np.ones((3, 3), np.uint8))
    weight = cv2.GaussianBlur(heart.astype(np.float32), (0, 0), max(.6, 1.2 * scale))[..., None]
    coloured = LUT[np.clip(grey, 0, 255).astype(np.uint8)]
    out[..., :3] = np.clip(rgb * (1 - weight) + coloured * weight, 0, 255).astype(np.uint8)
    return out


def main():
    entry = next(e for e in json.loads((SCENES / 'manifest.json').read_text()) if e['id'] == ID)
    atlas = np.array(Image.open(SCENES / f'{ID}.webp').convert('RGBA'))
    cell_w = atlas.shape[1] / entry['cols']
    Image.fromarray(recolour(atlas, cell_w / entry['box'][2])).save(SCENES / f'{ID}-liked.webp', quality=92, method=6, alpha_quality=95)
    thumb = np.array(Image.open(SCENES / f'{ID}-thumb.webp').convert('RGB'))
    Image.fromarray(recolour(thumb, 192 / 728)).save(SCENES / f'{ID}-liked-thumb.webp', quality=90)
    from make_posters import make
    make(entry)                                  # 31-liked-first / -last loading posters
    print('wrote', SCENES / f'{ID}-liked.webp')


if __name__ == '__main__':
    main()
