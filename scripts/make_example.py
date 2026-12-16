"""Builds the example song package examples/song-template/ (and song-template.zip) from
scratch: a drawn 6x5 card animation, a short synthesized tune, bilingual LRC lyrics and a
full set of custom controls with the 'fill' like effect. Everything is generated here, so
the example carries no one else's work. It is the template linked from docs/SUBMIT.md and
the fixture of scripts/submit_test.mjs.

    .work/env/bin/python -I scripts/make_example.py      # needs Pillow and ffmpeg
"""
import json
import math
import shutil
import subprocess
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'examples' / 'song-template'
PAPER, INK, ACCENT = (250, 246, 238), (34, 40, 52), (57, 197, 187)
CELL, COLS, ROWS = 640, 6, 5
S = 4  # supersampling for smooth edges


def smooth(size, draw_fn, mode='RGBA'):
    """Draws at S x the size and scales down (anti-aliased shapes)."""
    w, h = size
    big = Image.new(mode, (w * S, h * S), (0, 0, 0, 0) if mode == 'RGBA' else PAPER)
    draw_fn(ImageDraw.Draw(big), S)
    return big.resize((w, h), Image.LANCZOS)


def card_frame(t):
    """Frame t of 30: a ring grows and a dot orbits in, resting from frame 24."""
    p = min(1, t / 24)
    ease = 1 - (1 - p) ** 3

    def paint(d, k):
        c = CELL * k / 2
        d.rectangle([0, 0, CELL * k, CELL * k], fill=PAPER)
        r = 220 * k * ease
        d.ellipse([c - r, c - r, c + r, c + r], outline=INK, width=int(18 * k))
        angle = -math.pi / 2 + 2 * math.pi * ease
        x, y = c + 220 * k * ease * math.cos(angle), c + 220 * k * ease * math.sin(angle)
        d.ellipse([x - 34 * k, y - 34 * k, x + 34 * k, y + 34 * k], fill=ACCENT)
        bar = 300 * k * ease
        d.rounded_rectangle([c - bar / 2, c - 12 * k, c + bar / 2, c + 12 * k], radius=12 * k, fill=INK)
    return smooth((CELL, CELL), paint, 'RGB')


def heart(d, k, w, h, fill, outline):
    """A heart from two circles and a triangle, filling the w x h box."""
    r = w * k / 4
    pts = [(0, r), (w * k / 2, h * k), (w * k, r)]
    if fill:
        d.ellipse([0, 0, 2 * r, 2 * r], fill=fill)
        d.ellipse([w * k - 2 * r, 0, w * k, 2 * r], fill=fill)
        d.polygon([(2, r * 1.25), (w * k / 2, h * k - 2), (w * k - 2, r * 1.25), (w * k / 2, r)], fill=fill)
    if outline:
        lw = int(4 * k)
        d.arc([lw / 2, lw / 2, 2 * r, 2 * r], 140, 360, fill=outline, width=lw)
        d.arc([w * k - 2 * r, lw / 2, w * k - lw / 2, 2 * r], 180, 40, fill=outline, width=lw)
        d.line([(r * .22, r * 1.55), pts[1], (w * k - r * .22, r * 1.55)], fill=outline, width=lw, joint='curve')


def controls():
    files = {}
    files['play'] = smooth((50, 60), lambda d, k: d.polygon([(4 * k, 2 * k), (48 * k, 30 * k), (4 * k, 58 * k)], fill=INK))
    files['pause'] = smooth((50, 60), lambda d, k: [d.rounded_rectangle([x * k, 4 * k, (x + 14) * k, 56 * k], radius=3 * k, fill=INK) for x in (6, 30)])
    files['prev'] = smooth((52, 44), lambda d, k: [d.polygon([(48 * k, 2 * k), (16 * k, 22 * k), (48 * k, 42 * k)], fill=INK), d.rectangle([4 * k, 2 * k, 12 * k, 42 * k], fill=INK)])
    files['next'] = files['prev'].transpose(Image.FLIP_LEFT_RIGHT)
    files['rest'] = smooth((728, 30), lambda d, k: d.rounded_rectangle([0, 12 * k, 728 * k, 18 * k], radius=3 * k, fill=(INK[0], INK[1], INK[2], 70)))
    files['done'] = smooth((728, 30), lambda d, k: d.rounded_rectangle([0, 11 * k, 728 * k, 19 * k], radius=4 * k, fill=ACCENT))
    files['knob'] = smooth((44, 44), lambda d, k: [d.ellipse([2 * k, 2 * k, 42 * k, 42 * k], fill=PAPER + (255,), outline=INK, width=5 * k)])
    files['heart'] = smooth((56, 50), lambda d, k: heart(d, k, 56, 50, None, INK))
    files['heart-on'] = smooth((56, 50), lambda d, k: heart(d, k, 56, 50, (235, 70, 110), None))
    files['list'] = smooth((54, 48), lambda d, k: [d.rounded_rectangle([4 * k, y * k, 50 * k, (y + 6) * k], radius=3 * k, fill=INK) for y in (8, 21, 34)])
    files['plus'] = smooth((54, 54), lambda d, k: [d.rounded_rectangle([24 * k, 4 * k, 30 * k, 50 * k], radius=3 * k, fill=INK), d.rounded_rectangle([4 * k, 24 * k, 50 * k, 30 * k], radius=3 * k, fill=INK)])
    return files


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    (OUT / 'controls').mkdir(parents=True)
    atlas = Image.new('RGB', (CELL * COLS, CELL * ROWS))
    for t in range(COLS * ROWS):
        atlas.paste(card_frame(t), (t % COLS * CELL, t // COLS * CELL))
    atlas.save(OUT / 'card.webp', lossless=True, method=6)
    for name, image in controls().items():
        image.save(OUT / 'controls' / f'{name}.webp', lossless=True)
    # A short original tune: a few sine notes.
    notes = [(523.25, 0), (659.25, 1.5), (783.99, 3), (659.25, 4.5)] * 3
    expr = '+'.join(f"0.22*sin(2*PI*{f}*t)*between(mod(t,18),{s},{s + 1.4})*exp(-2*(mod(t,18)-{s}))" for f, s in notes[:4])
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', f"aevalsrc='{expr}':s=44100:d=18",
                    '-ac', '2', '-c:a', 'libmp3lame', '-b:a', '192k', str(OUT / 'audio.mp3')], check=True)
    (OUT / 'lyrics.lrc').write_text('\n'.join([
        '[00:00.50]はじまりの音', '[00:00.50]开始的声音',
        '[00:03.00]ひかりのわ', '[00:03.00]光之环',
        '[00:06.00]もういちど', '[00:06.00]再一次',
        '[00:09.00]（間奏）',
        '[00:13.50]おしまい', '[00:13.50]结束',
    ]) + '\n', encoding='utf-8')
    song = {
        'spec': 1,
        'title': 'ひかりのわ',
        'title_zh': '光之环',
        'composer': ['示例P'],
        'singer': ['初音ミク'],
        'colors': {'paper': '#faf6ee', 'ink': '#222834'},
        'card': {'cols': COLS, 'rows': ROWS, 'hold': 29, 'box': [44, 44, 640, 640]},
        'lyric_offset': 0,
        'time': {'color': '#222834'},
        'controls': {
            'bar': 902,
            'strip': {'y': 887, 'h': 30},
            'knob': {'x': 22, 'y': 904, 'r': 18, 'left': 0, 'top': 882, 'w': 44, 'h': 44},
            'buttons': {
                'prev': {'x': 166, 'y': 978, 'w': 52, 'h': 44},
                'play': {'x': 339, 'y': 970, 'w': 50, 'h': 60},
                'pause': {'x': 339, 'y': 970, 'w': 50, 'h': 60},
                'next': {'x': 508, 'y': 978, 'w': 52, 'h': 44},
            },
            'tools': {
                'list': {'x': 0, 'y': 767, 'w': 54, 'h': 48},
                'heart': {'x': 336, 'y': 766, 'w': 56, 'h': 50, 'liked': 'fill'},
                'plus': {'x': 674, 'y': 763, 'w': 54, 'h': 54},
            },
        },
        'note': '示例资源包：全部由 scripts/make_example.py 生成。',
    }
    (OUT / 'song.json').write_text(json.dumps(song, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    with zipfile.ZipFile(OUT.parent / 'song-template.zip', 'w', zipfile.ZIP_STORED) as z:
        for path in sorted(OUT.rglob('*')):
            if path.is_file():
                z.write(path, 'song-template/' + path.relative_to(OUT).as_posix())
    # The submit page links the template: public/submit/song-template.zip.
    (ROOT / 'public' / 'submit').mkdir(exist_ok=True)
    shutil.copy(OUT.parent / 'song-template.zip', ROOT / 'public' / 'submit' / 'song-template.zip')
    print('wrote', OUT, 'and', OUT.parent / 'song-template.zip')


if __name__ == '__main__':
    main()
