"""Choose each scene's hold frame for songs mode and write it to public/scenes/manifest.json.

Every 1-second scene of the original video ends in a fast exit: motion grows sharply over frames
25-29 before the cut to the next song. Songs mode plays frames 0..hold once and then rests on `hold`,
so resting on frame 29 freezes the character mid-swing and reads as a jerk. This script measures, per
scene, the share of pixels that change between consecutive atlas frames and picks the calmest frame in
FIRST..LAST: the one with the least motion arriving and leaving (later frames win near-ties, to keep more
of the animation). Only the `hold` field changes; the atlases are read, never written.

    .work/env/bin/python -I scripts/pick_hold.py              # print the picks for all scenes
    .work/env/bin/python -I scripts/pick_hold.py 1 17         # only these
    .work/env/bin/python -I scripts/pick_hold.py --write      # also write them to the manifest

A hand-picked value survives reruns when the scene has "hold_locked": true in the manifest.
build_atlases.py keeps `hold` and `hold_locked` when it rebuilds a scene.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'public' / 'scenes' / 'manifest.json'
FIRST, LAST = 12, 23
THRESHOLD = 24  # max channel change (0-255) for a pixel to count as moving


def motion(scene):
    """Percentage of pixels changing from frame f-1 to f, for f = 0..29 (frame 0 is 0)."""
    atlas = np.asarray(Image.open(MANIFEST.parent / f"{scene['id']:02}.webp").convert('RGBA')).astype(np.int16)
    cols, rows = scene['cols'], scene['rows']
    width, height = atlas.shape[1] // cols, atlas.shape[0] // rows
    frames = [atlas[f // cols * height:(f // cols + 1) * height, f % cols * width:(f % cols + 1) * width]
              for f in range(cols * rows)]
    return [0.0] + [float((np.abs(frames[f] - frames[f - 1]).max(axis=2) > THRESHOLD).mean() * 100)
                    for f in range(1, len(frames))]


def pick(m):
    return min(range(FIRST, LAST + 1), key=lambda f: m[f] + m[f + 1] - 0.02 * f)


def main():
    args = [arg for arg in sys.argv[1:] if arg != '--write']
    wanted = {int(arg) for arg in args}
    data = json.loads(MANIFEST.read_text(encoding='utf-8'))
    scenes = data if isinstance(data, list) else data['scenes']
    for scene in scenes:
        if wanted and scene['id'] not in wanted:
            continue
        m = motion(scene)
        hold = scene.get('hold', 29) if scene.get('hold_locked') else pick(m)
        note = ' (locked)' if scene.get('hold_locked') else ''
        print(f"{scene['id']:2} hold {scene.get('hold', 29):2} -> {hold:2}{note}  "
              f"motion at hold {m[hold]:4.1f}/{m[hold + 1]:4.1f}%, at 29 {m[29]:4.1f}%")
        scene['hold'] = hold
    if '--write' in sys.argv:
        # Same layout as build_atlases.py: one scene per line.
        rows = (json.dumps(scene, ensure_ascii=False) for scene in scenes)
        MANIFEST.write_text('[\n ' + ',\n '.join(rows) + '\n]\n', encoding='utf-8')


if __name__ == '__main__':
    main()
