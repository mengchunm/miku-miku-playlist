"""Match each of the 39 scenes to its song on NetEase Cloud Music and download the audio.

The NCM cookie is only read from stdin and is only sent to the player-URL endpoint:

    cat ncm_cookies.txt \
        | python3 -I scripts/fetch_songs.py [scene ...]

scripts/song_hints.json maps scene -> {query, ncm_id}. A non-null ncm_id is used as is; otherwise the
first search result whose name contains the first word of the query and whose duration is within
TOLERANCE seconds of the video is taken, preferring one with a full source. A matched song without a
full source (trial clip or VIP only) is recorded as trial_only; not_found means no song matched.
Audio goes to public/music/NN.mp3 (existing files are kept; delete one to re-download it) and
public/songs.json is rewritten with the processed scenes replaced.
"""
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HINTS_PATH = ROOT / 'scripts' / 'song_hints.json'
SONGS_PATH = ROOT / 'public' / 'songs.json'
MUSIC_DIR = ROOT / 'public' / 'music'
API = 'https://music.163.com'
LEVELS = ('exhigh', 'higher', 'standard')
TOLERANCE = 3
RATE_LIMIT_CODES = (405, 406)

TITLES = [
    'Miku Miku ni Shite Ageru', 'Melt', 'Koi wa Sensou', 'Hatsune Miku no Shoushitsu', 'World is Mine',
    'Popipo', 'Romeo to Cinderella', '1925', 'Matryoshka', 'Shinkai Shoujo', 'Strobe Last',
    'Karakuri Pierrot', 'Senbonzakura', 'Tell Your World', 'ODDS&ENDS', 'Naishou Sakuretsu Girl',
    'Kami no Manimani', 'Umiyuri Kaiteitan', 'Slowmotion', 'Renai Saiban', 'Tsugihagi Staccato',
    'Hibikase', 'Aishite Aishite Aishite', 'Ghost Rule', 'Alien Alien', 'Teikoku Shoujo',
    'Kimagure Mercy', 'White Happy', 'Suna no Wakusei', 'Hibana', 'Inochi ni Kirawarete iru.',
    'Unknown Mother Goose', 'Shoujorei', 'Bitter Choco Decoration', 'Darling Dance', 'Vampire',
    'Kamippoi na', 'Anonymous M', 'HERO',
]

# Total length shown right of the progress bar in .work/NNN.png, frame s*30+15; None = covered by the figure.
VIDEO_DURATIONS = [
    99, 256, 236, 287, 255, 334, 280, 197, 200, 217, 316, 294, 244, 273, 354, 191, 254, 238, None, 221,
    251, 256, 250, 206, 182, 255, 208, 229, 239, None, 273, 285, 289, 197, 207, 180, 204, 160, None,
]


def parse_cookie(raw):
    """Netscape cookie file (163.com rows) or a single 'Cookie:' header line, as in the parser plugin."""
    lines = [line for line in raw.splitlines() if line.strip()]
    if any('\t' in line for line in lines):
        pairs = []
        for line in lines:
            line = line.strip().removeprefix('#HttpOnly_')
            if line.startswith('#'):
                continue
            fields = line.split('\t')
            if len(fields) >= 7 and fields[0].lstrip('.').endswith('163.com'):
                pairs.append(f'{fields[5]}={fields[6]}')
        return '; '.join(pairs)
    return re.sub(r'^cookie:\s*', '', ' '.join(line.strip() for line in lines), flags=re.I)


def api_get(path, params, cookie=None):
    headers = {'User-Agent': 'Mozilla/5.0', 'Referer': API}
    if cookie:
        headers['Cookie'] = cookie
    request = urllib.request.Request(f'{API}{path}?{urllib.parse.urlencode(params)}', headers=headers)
    for wait in (10, 20, 40, 80, None):
        time.sleep(1)
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                body = json.load(response)
        except (OSError, ValueError) as error:
            reason = type(error).__name__
        else:
            if body.get('code') not in RATE_LIMIT_CODES:
                return body
            reason = f'rate limited ({body.get("code")})'
        if wait is None:
            break
        print(f'  {path}: {reason}, retrying in {wait}s', file=sys.stderr)
        time.sleep(wait)
    raise SystemExit(f'{path}: giving up after repeated failures')


def search(query):
    body = api_get('/api/search/get/web', {'s': query, 'type': 1, 'limit': 30})
    return (body.get('result') or {}).get('songs') or []


def song_detail(ncm_id):
    songs = api_get('/api/song/detail', {'ids': f'[{ncm_id}]'}).get('songs') or []
    return songs[0] if songs else None


def full_audio_url(ncm_id, cookie):
    """Return (url, level) for the first full mp3 source in LEVELS order, or (None, None).

    Sources with freeTrialInfo are trial clips; VIP-only songs return no url (code -110) for vipType 0.
    """
    for level in LEVELS:
        body = api_get('/api/song/enhance/player/url/v1/',
                       {'ids': f'[{ncm_id}]', 'level': level, 'encodeType': 'mp3'}, cookie)
        item = (body.get('data') or [{}])[0]
        if item.get('url') and not item.get('freeTrialInfo') and (item.get('type') or '').lower() == 'mp3':
            return item['url'], level
    return None, None


def within_tolerance(song, video_duration):
    return video_duration is None or abs(round(song['duration'] / 1000) - video_duration) <= TOLERANCE


def choose_song(scene, hint, cookie):
    """Return (song, url, level); song is None when nothing matches, url is None without a full source."""
    if hint.get('ncm_id'):
        song = song_detail(hint['ncm_id'])
        if song is None:
            return None, None, None
        return (song, *full_audio_url(song['id'], cookie))
    title_word = hint['query'].split()[0].lower()
    candidates = [song for song in search(hint['query'])
                  if title_word in song['name'].lower() and within_tolerance(song, VIDEO_DURATIONS[scene])]
    for song in candidates[:5]:
        url, level = full_audio_url(song['id'], cookie)
        if url:
            return song, url, level
    return (candidates[0] if candidates else None), None, None


def download(url, path):
    partial = path.with_suffix('.part')
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=60) as response:
        partial.write_bytes(response.read())
    head = partial.read_bytes()[:3]
    if head != b'ID3' and not (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        partial.unlink()
        raise SystemExit(f'{path.name}: downloaded data is not mp3')
    partial.replace(path)


def process(scene, hint, cookie):
    path = MUSIC_DIR / f'{scene:02}.mp3'
    song, url, level = choose_song(scene, hint, cookie)
    entry = {'scene': scene, 'title': TITLES[scene], 'title_ja': None, 'artist': None, 'ncm_id': None,
             'duration': None, 'video_duration': VIDEO_DURATIONS[scene], 'file': None, 'status': 'not_found'}
    if song is None:
        return entry, '-'
    # Display names: hint title_ja / title_zh (hand-curated) win over NetEase's name.
    entry.update(title_ja=hint.get('title_ja') or song['name'], title_zh=hint.get('title_zh'), artist=', '.join(a['name'] for a in song.get('artists') or song.get('ar') or []),
                 ncm_id=song['id'], duration=round(song.get('duration', song.get('dt', 0)) / 1000))
    if path.exists():
        note = 'kept existing file'
    elif url:
        download(url, path)
        note = f'downloaded {level}'
    else:
        entry['status'] = 'trial_only'
        return entry, 'no full source (trial or VIP only)'
    entry.update(file=f'music/{scene:02}.mp3', status='ok')
    return entry, f'{note}, {path.stat().st_size / 1e6:.1f}MB'


def main():
    scenes = [int(arg) for arg in sys.argv[1:]] or list(range(len(TITLES)))
    if any(not 0 <= scene < len(TITLES) for scene in scenes):
        raise SystemExit(f'scenes must be 0..{len(TITLES) - 1}')
    # The cookie is optional: free songs download without a login; VIP songs need a VIP account.
    cookie = '' if sys.stdin.isatty() else parse_cookie(sys.stdin.read())
    account = api_get('/api/nuser/account/get', {}, cookie) if cookie else {}
    if account.get('profile'):
        print(f'logged in, vipType={(account.get("account") or {}).get("vipType")}')
    else:
        print('not logged in: only free songs get full audio (pipe a logged-in cookie for VIP songs)')

    hints = json.loads(HINTS_PATH.read_text())
    MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    existing = json.loads(SONGS_PATH.read_text()) if SONGS_PATH.exists() else []
    by_scene = {entry['scene']: entry for entry in existing}
    for scene in scenes:
        entry, note = process(scene, hints[str(scene)], cookie)
        old = by_scene.get(scene) or {}
        # Lyrics belong to scripts/fetch_lyrics.py; keep them while the song is the same.
        if old.get('lyrics') and old.get('ncm_id') == entry.get('ncm_id'):
            entry['lyrics'] = old['lyrics']
        # Audio replaced by scripts/fetch_pv.py stays; NN.mp3 is still fetched as its lyric reference.
        if hints[str(scene)].get('pv') and (old.get('source') or {}).get('site') in ('bilibili', 'youtube'):
            for key in ('file', 'duration', 'status', 'source', 'lyric_offset'):
                entry[key] = old[key]
        by_scene[scene] = entry
        print(f'{scene:2} {entry["status"]:10} {entry["title_ja"]} / {entry["artist"]} '
              f'{entry["duration"]}s (video {entry["video_duration"]}) {note}')
        rows = (json.dumps(by_scene[s], ensure_ascii=False) for s in sorted(by_scene))
        SONGS_PATH.write_text('[\n ' + ',\n '.join(rows) + '\n]\n')
    counts = {}
    for entry in by_scene.values():
        counts[entry['status']] = counts.get(entry['status'], 0) + 1
    print('status:', ', '.join(f'{status} {count}' for status, count in sorted(counts.items())))


if __name__ == '__main__':
    main()
