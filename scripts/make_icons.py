"""App icons for "add to home screen" (iOS apple-touch-icon, the web app manifest):
the cover square of scene 0's resting frame from the original video, scaled down only.

    .work/env/bin/python -I scripts/make_icons.py
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIDEO = next(ROOT.glob('mikumikuplaylist*.mkv'))
OUT = ROOT / 'public' / 'icons'
FRAME = 29  # scene 0 rests on frame 29

OUT.mkdir(exist_ok=True)
for name, size in [('apple-touch-icon', 180), ('icon-192', 192), ('icon-512', 512)]:
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', str(VIDEO),
                    '-vf', f"select='eq(n,{FRAME})',crop=728:728:176:466,scale={size}:{size}:flags=lanczos",
                    '-frames:v', '1', str(OUT / f'{name}.png')], check=True)
print('wrote', OUT)
