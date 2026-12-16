"""Full-resolution loading posters, cut losslessly from the scene atlases.

While a scene's atlas downloads, the card shows one of its own cells instead of
the 192 px thumbnail, so it is never blurred and never changes when the atlas
arrives: NN-first.webp (frame 0, where a song switch starts) and NN-last.webp
(the hold frame, for a paused reload). Liked atlases get NN-liked-first/last.

Usage: python scripts/make_posters.py [scene ...]   (run after build_atlases.py)
"""
from pathlib import Path
import json
import sys

from PIL import Image

out = Path(__file__).resolve().parent.parent / 'public' / 'scenes'


def make(entry):
    s, cols, rows = entry['id'], entry['cols'], entry['rows']
    variants = ['']
    if entry.get('likedAtlas'):
        variants.append('-liked')
    if entry.get('sleeve'):
        variants.append('-sleeve')
    for suffix in variants:
        sheet = Image.open(out / f'{s:02}{suffix}.webp').convert('RGBA')
        if suffix == '-sleeve':
            sheet = Image.alpha_composite(Image.open(out / f'{s:02}.webp').convert('RGBA'), sheet)
        w, h = sheet.width // cols, sheet.height // rows
        for name, f in (('first', 0), ('last', entry.get('hold', cols * rows - 1))):
            x, y = f % cols * w, f // cols * h
            sheet.crop((x, y, x + w, y + h)).save(out / f'{s:02}{suffix}-{name}.webp', lossless=True, method=6)


def main(args):
    manifest = json.loads((out / 'manifest.json').read_text())
    wanted = {int(arg) for arg in args}
    for entry in manifest:
        if not wanted or entry['id'] in wanted:
            make(entry)


if __name__ == '__main__':
    main(sys.argv[1:])
