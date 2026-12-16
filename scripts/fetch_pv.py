"""Replace a scene's NetEase audio with a matching video upload (usually the original PV).

Scenes opt in through scripts/song_hints.json with a "pv" entry:
    "NN": {..., "pv": {"site": "youtube", "id": "VIDEO_ID"}}
    "NN": {..., "pv": {"site": "bilibili", "bvid": "BV...", "page": 1}}
For each of them this script

1. downloads the audio-only stream with yt-dlp to public/music/NN.m4a (AAC, for browser/WebView support);
2. aligns it with the NetEase version public/music/NN.mp3 (kept as the reference; NetEase lyrics are
   timed against it) and stores the difference as `lyric_offset` seconds: a lyric line at t in the
   NetEase timing plays at t + lyric_offset in the new audio;
3. points the entry in public/songs.json at the new file: file, duration, source, lyric_offset.

    .work/env/bin/python -I scripts/fetch_pv.py \
        --bili-cookies ~/path/to/bilibili_credential.json \
        --yt-cookies ~/path/to/youtube-cookies.txt  [scene ...]

Cookies are optional per site but in practice required: Bilibili caps audio at 67k without a login, and
YouTube asks anonymous clients to sign in. --bili-cookies takes a
bilibili_credential.json (a JSON object) or a Netscape cookies.txt; --yt-cookies a Netscape cookies.txt or
a `k=v; k2=v2` header. Each is copied to a private temporary file for yt-dlp and deleted afterwards; the
originals are never modified. Alignment needs numpy (installed in .work/env); without it the offset is 0
and a warning is printed. fetch_songs.py keeps these entries when it rewrites songs.json.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SONGS = ROOT / 'public' / 'songs.json'
HINTS = ROOT / 'scripts' / 'song_hints.json'
MUSIC = ROOT / 'public' / 'music'
COOKIE_NAMES = {'sessdata': 'SESSDATA', 'bili_jct': 'bili_jct', 'buvid3': 'buvid3', 'buvid4': 'buvid4',
                'dedeuserid': 'DedeUserID'}


def cookie_file(raw, folder, domain):
    """Write cookies for yt-dlp to a private file in `folder`; None when `raw` is empty."""
    raw = raw.strip()
    if not raw:
        return None
    expires = str(int(time.time()) + 86400)
    if raw.startswith('{'):
        rows = {COOKIE_NAMES[key.lower()]: str(value) for key, value in json.loads(raw).items()
                if key.lower() in COOKIE_NAMES and value}
    elif '\t' not in raw:
        rows = dict(part.strip().partition('=')[::2] for part in raw.split(';') if '=' in part)
    else:
        rows = None
    if rows is not None:
        raw = '# Netscape HTTP Cookie File\n' + ''.join(
            f'{domain}\tTRUE\t/\t{"TRUE" if name.startswith("__Secure") else "FALSE"}\t{expires}\t{name}\t{value}\n'
            for name, value in rows.items())
    path = Path(folder) / f'{domain.strip(".")}.txt'
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as handle:
        handle.write(raw if raw.endswith('\n') else raw + '\n')
    return path


def download(pv, target, cookies):
    if pv['site'] == 'youtube':
        url, formats = f"https://www.youtube.com/watch?v={pv['id']}", '140/bestaudio[ext=m4a]'
    elif pv['site'] == 'bilibili':
        url, formats = f"https://www.bilibili.com/video/{pv['bvid']}?p={int(pv.get('page', 1))}", '30280/30232/bestaudio'
    else:
        raise SystemExit(f"unknown pv site {pv['site']!r}")
    command = ['yt-dlp', '-q', '--no-warnings', '--no-playlist', '-f', formats, '--force-overwrites', '-o', str(target), url]
    if cookies.get(pv['site']):
        command[1:1] = ['--cookies', str(cookies[pv['site']])]
    subprocess.run(command, check=True)


def probe(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration:format=bit_rate',
                          '-of', 'json', str(path)], check=True, capture_output=True, text=True).stdout
    fmt = json.loads(out)['format']
    return float(fmt['duration']), int(fmt.get('bit_rate') or 0) // 1000


def envelope(path, np):
    """Onset strength at 100 Hz: positive change of the log RMS over 10 ms frames."""
    pcm = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-ac', '1', '-ar', '8000', '-f', 'f32le', '-'],
                         check=True, capture_output=True).stdout
    samples = np.frombuffer(pcm, dtype=np.float32)
    frames = samples[:len(samples) // 80 * 80].reshape(-1, 80)
    level = np.log(1e-4 + np.sqrt((frames ** 2).mean(axis=1)))
    onset = np.maximum(np.diff(level, prepend=level[0]), 0)
    return (onset - onset.mean()) / (onset.std() or 1)


def best_lag(a, b, np, limit=9000):
    """Lag k (frames) maximising sum a[t] * b[t + k], and its z-score among lags within +-limit."""
    n = 1 << (len(a) + len(b)).bit_length()
    corr = np.fft.irfft(np.fft.rfft(b, n) * np.conj(np.fft.rfft(a, n)), n)
    lags = np.concatenate([np.arange(0, limit + 1), np.arange(-limit, 0)])
    values = corr[lags % n]
    i = int(values.argmax())
    return int(lags[i]), float((values[i] - values.mean()) / (values.std() or 1))


def align(reference, target):
    try:
        import numpy as np
    except ImportError:
        print('  numpy missing: lyric_offset = 0 (run with .work/env/bin/python)')
        return 0.0
    a, b = envelope(reference, np), envelope(target, np)
    lag, score = best_lag(a, b, np)
    # Check that both halves of the reference agree, i.e. the PV is the same arrangement.
    half = len(a) // 2
    early = best_lag(np.concatenate([a[:half], np.zeros(len(a) - half)]), b, np)[0]
    late = best_lag(np.concatenate([np.zeros(half), a[half:]]), b, np)[0]
    note = '' if max(abs(early - lag), abs(late - lag)) <= 30 else \
        f'  WARNING halves disagree ({early / 100:+.2f}s / {late / 100:+.2f}s): lyrics may drift'
    print(f'  offset {lag / 100:+.2f}s (z={score:.1f}){note}')
    return round(lag / 100, 2)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('scenes', nargs='*', type=int)
    parser.add_argument('--bili-cookies', type=Path)
    parser.add_argument('--yt-cookies', type=Path)
    args = parser.parse_args()
    hints = json.loads(HINTS.read_text(encoding='utf-8'))
    songs = json.loads(SONGS.read_text(encoding='utf-8'))
    by_scene = {song['scene']: song for song in songs}
    wanted = set(args.scenes) or {int(k) for k, v in hints.items() if v.get('pv')}
    with tempfile.TemporaryDirectory() as folder:
        cookies = {
            'bilibili': args.bili_cookies and cookie_file(args.bili_cookies.read_text(), folder, '.bilibili.com'),
            'youtube': args.yt_cookies and cookie_file(args.yt_cookies.read_text(), folder, '.youtube.com'),
        }
        print('logins:', ', '.join(f'{site} {"yes" if path else "no"}' for site, path in cookies.items()))
        for scene in sorted(wanted):
            pv = hints[str(scene)].get('pv')
            if not pv:
                print(f'{scene:2} no "pv" hint, skipped')
                continue
            target = MUSIC / f'{scene:02}.m4a'
            print(f'{scene:2} {pv} -> {target.name}')
            download(pv, target, cookies)
            duration, kbps = probe(target)
            reference = MUSIC / f'{scene:02}.mp3'
            offset = align(reference, target) if reference.exists() else 0.0
            entry = by_scene[scene]
            entry.update(file=f'music/{scene:02}.m4a', duration=round(duration), status='ok',
                         source=dict(pv), lyric_offset=offset)
            print(f'  {duration:.0f}s ({entry.get("video_duration")} in the video), {kbps} kbps')
            rows = (json.dumps(by_scene[s], ensure_ascii=False) for s in sorted(by_scene))
            SONGS.write_text('[\n ' + ',\n '.join(rows) + '\n]\n', encoding='utf-8')


if __name__ == '__main__':
    main()
