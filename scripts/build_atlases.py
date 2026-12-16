"""Build the per-second scene atlases, thumbnails and manifest from the original MKV.

Usage: python scripts/build_atlases.py [scene ...]

Without arguments every scene is rebuilt and the audio track is re-extracted.
With scene numbers (0-38) only those atlases and thumbnails are rebuilt; the
other entries of public/scenes/manifest.json are kept.
"""
from concurrent.futures import ProcessPoolExecutor
from io import BytesIO
from pathlib import Path
import json
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from scenes import a, b, base, c, d  # noqa: E402

work = root / '.work'
out = root / 'public' / 'scenes'
MODULES = {s: module for module in (base, a, b, c, d) for s in module.META}
SCENES = 39
FPS = 30
COLS, ROWS = 6, 5
MAX_SIDE = 4096
PAD = 4
# Design px -> atlas px. The player shows the 728 px cover at roughly 450 CSS
# px (0.62 CSS px per design px) and the WebGL stage renders at 0.8 device px
# per design px. Atlases shrink towards MIN_SCALE to approach TARGET_BYTES, and
# may stay larger than the target rather than go below MIN_SCALE.
MAX_SCALE = .75
MIN_SCALE = .62
TARGET_BYTES = 720_000
# Lossy alpha (quantised levels) roughly halves the size of sketchy, soft-edged
# mattes with no visible difference at player size.
ALPHA_QUALITY = 60
COVER = (176, 466, 904, 1194)


def petal_intro(folder):
    """神のまにまに like replay: let petals move behind the settled hair and sleeve.

    The first eight source frames have different entry pans on each layer.
    Frame 8 is the first aligned pose. Copy only the two moving petals into
    its transparent space, keeping the normal switch atlas untouched.
    """
    with Image.open(folder / '16.webp') as sheet:
        w, h = sheet.width // COLS, sheet.height // ROWS
        def cell(n):
            x, y = n % COLS * w, n // COLS * h
            return sheet.crop((x, y, x+w, y+h)).convert('RGBA')
        def xy(x, y):
            return round(x*w/493), round(y*h/456)
        replay = Image.new('RGBA', (4*w, 2*h))
        # Atlas coordinates. At the hairline use the nearest unobstructed
        # sample of that petal. The on-screen pose provides the occlusion.
        for n, shift in enumerate((16, 8, 5, 3, 2, 1, 1, 0)):
            frame = Image.new('RGBA', (w, h))
            if n < 3:
                left = 166 if n == 0 else 171
                patch = cell(min(n, 1)).crop((*xy(left,160), *xy(left+22,193)))
                frame.paste(patch, xy((166,171,182)[n]-shift, 160))
            if n:
                left = (0, 51, 63, 73, 87, 101, 116, 131)[n]
                src = max(n, 3)
                x = max(left, 73)
                patch = cell(src).crop((*xy(x,304), *xy(x+26,344)))
                frame.paste(patch, xy(left-shift, 304 + (0, 17, 6, 0, 0, 0, 0, 0)[n]))
            replay.paste(frame, (n % 4*w, n // 4*h))
        replay.save(folder / '16-petals.webp', lossless=True, method=6)


def source():
    return next(root.glob('*yOs73nkU_mM*.mkv'))


def ffmpeg(*args):
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', str(source()), *args], check=True)


def frame_path(n):
    return work / f'{n:03}.png'


def ensure_frames():
    if all(frame_path(n).exists() for n in range(SCENES * FPS)):
        return
    work.mkdir(exist_ok=True)
    ffmpeg('-start_number', '0', '-compression_level', '1', str(work / '%03d.png'))


def load(n):
    return cv2.cvtColor(cv2.imread(str(frame_path(n))), cv2.COLOR_BGR2RGB)


def encode(image, quality):
    data = BytesIO()
    image.save(data, 'WEBP', quality=quality, method=4, alpha_quality=ALPHA_QUALITY)
    return data.getvalue()


def build(s):
    module = MODULES[s]
    title, bg, ink, still = module.META[s]
    layers = []
    for t in range(FPS):
        rgba = module.cut(load(s * FPS + t), s, t)
        rgba[rgba[:, :, 3] == 0, :3] = 0
        layers.append(rgba)
    alpha = np.max([layer[:, :, 3] for layer in layers], axis=0)
    x, y, w, h = cv2.boundingRect(alpha)
    x0, y0 = max(0, x - PAD), max(0, y - PAD)
    x1, y1 = min(alpha.shape[1], x + w + PAD), min(alpha.shape[0], y + h + PAD)
    w, h = x1 - x0, y1 - y0
    frames = [Image.fromarray(layer[y0:y1, x0:x1]) for layer in layers]
    del layers

    scale = min(MAX_SCALE, MAX_SIDE // COLS / w, MAX_SIDE // ROWS / h)
    while True:
        cell = round(w * scale), round(h * scale)
        sheet = Image.new('RGBA', (COLS * cell[0], ROWS * cell[1]))
        for i, frame in enumerate(frames):
            sheet.paste(frame.resize(cell, Image.Resampling.LANCZOS), (i % COLS * cell[0], i // COLS * cell[1]))
        for quality in (86, 80, 75):
            data = encode(sheet, quality)
            if len(data) <= TARGET_BYTES:
                break
        if len(data) <= TARGET_BYTES or scale <= MIN_SCALE:
            break
        scale = max(MIN_SCALE, scale * .92)
    (out / f'{s:02}.webp').write_bytes(data)

    cover = Image.fromarray(load(s * FPS + still)).crop(COVER)
    cover.resize((192, 192), Image.Resampling.LANCZOS).save(out / f'{s:02}-thumb.webp', quality=90)
    print(f'{s:02} {title} box={x0},{y0},{w}x{h} scale={scale:.3f} q={quality} {len(data) / 1e6:.2f} MB', flush=True)
    extra = {}
    if s == 1:
        from melt import build as build_swipe
        build_swipe(load, out)
    if s == 2:
        from love_war import liked_frame
        # Same cells and timing as the original, so a like never restarts motion.
        for i, frame in enumerate(frames):
            liked = liked_frame(frame, (x0, y0))
            sheet.paste(liked.resize(cell, Image.Resampling.LANCZOS), (i % COLS * cell[0], i // COLS * cell[1]))
        (out / '02-liked.webp').write_bytes(encode(sheet, quality))
        liked_frame(cover, COVER[:2]).resize((192, 192), Image.Resampling.LANCZOS).save(out / '02-liked-thumb.webp', quality=90)
        extra['likedAtlas'] = True
    if s == 12:
        from senbonzakura import build as build_sleeve
        extra['sleeve'] = build_sleeve(out, COLS, ROWS)
    if s == 16:
        petal_intro(out)
    if s == 31:
        # アンノウン・マザーグース: liked, the grey heart she holds turns rose and peach.
        from mother_goose import recolour
        liked = Image.fromarray(recolour(np.array(sheet), cell[0] / w))
        (out / '31-liked.webp').write_bytes(encode(liked, 92))
        Image.fromarray(recolour(np.array(cover.resize((192, 192), Image.Resampling.LANCZOS)), 192 / 728)).save(out / '31-liked-thumb.webp', quality=90)
        extra['likedAtlas'] = True
    if s in (3, 17):
        from background_effects import build_effects
        build_effects(s, load, out)
    if s == 21:
        from hibikase import build_layers
        build_layers(load, out)
    if s == 25:
        from imperial_loop import build_loop
        extra['loop'] = build_loop(load, out)
    return {**extra, 'id': s, 'title': title, 'bg': bg, 'ink': ink, 'still': still,
            'box': [x0, y0, w, h], 'cols': COLS, 'rows': ROWS}


def main(args):
    scenes = sorted({int(arg) for arg in args}) if args else list(range(SCENES))
    if any(s not in MODULES for s in scenes):
        raise SystemExit(f'scene numbers must be 0-{SCENES - 1}')
    out.mkdir(parents=True, exist_ok=True)
    ensure_frames()
    if not args:
        # faststart: index at the front, so the browser can start playing before the file is in.
        ffmpeg('-vn', '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', str(root / 'public' / 'playlist.m4a'))
    manifest_path = out / 'manifest.json'
    previous = {}
    if manifest_path.exists():
        previous = {entry['id']: entry for entry in json.loads(manifest_path.read_text())}
    entries = dict(previous) if args else {}
    with ProcessPoolExecutor(max_workers=6) as pool:
        for entry in pool.map(build, scenes):
            # `hold` (songs-mode resting frame, chosen by scripts/pick_hold.py or by hand) survives rebuilds;
            # rerun pick_hold.py for the scene after changing its frames.
            entry['hold'] = previous.get(entry['id'], {}).get('hold', FPS - 1)
            if previous.get(entry['id'], {}).get('hold_locked'):
                entry['hold_locked'] = True
            entries[entry['id']] = entry
    manifest = [entries[s] for s in sorted(entries)]
    lines = ',\n'.join(' ' + json.dumps(entry, ensure_ascii=False) for entry in manifest)
    manifest_path.write_text(f'[\n{lines}\n]\n')
    # Loading posters: cells of the atlases just written, at their hold frames.
    from make_posters import make
    for entry in manifest:
        if entry['id'] in scenes:
            make(entry)
    total = sum((out / f'{s:02}.webp').stat().st_size for s in entries)
    print(f'{len(manifest)} scenes in manifest, atlases total {total / 1e6:.2f} MB')


if __name__ == '__main__':
    main(sys.argv[1:])
