"""Fetch synced lyrics for public/songs.json from the official NetEase Cloud Music lyric API.

    python3 -I scripts/fetch_lyrics.py [scene ...]                # no cookie needed for most songs
    cat ncm_cookies.txt | python3 -I scripts/fetch_lyrics.py  # optional cookie on stdin

Writes public/lyrics/NN.json = {"id", "lines": [{"t", "text", "tr"?, "ro"?}], "nolyric"?} and sets the
`lyrics` field of each entry in public/songs.json (fetch_songs.py keeps it while the ncm_id is unchanged).
A song whose NetEase entry has no lyrics gets `lyrics: null`. `tr` is the Chinese translation, `ro` the romaji, when
NetEase has them. Existing files are rewritten. The cookie is only sent with the request, never stored.
public/lyrics/ is git-ignored like public/music/: personal use only.
"""
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SONGS = ROOT / 'public' / 'songs.json'
OUT = ROOT / 'public' / 'lyrics'
STAMP = re.compile(r'\[(\d+):(\d+(?:\.\d+)?)\]')
CREDIT = re.compile(r'^\s*(作词|作曲|编曲|制作人|混音|母带|和声|吉他|贝斯|鼓|弦乐|词|曲|Lyrics|Music|Arrange[rd]?|Vocal|Illust|Movie|Mix)\s*[:：]', re.I)


def parse_cookie(raw):
    lines = [line for line in raw.splitlines() if line.strip()]
    if any('\t' in line for line in lines):
        pairs = []
        for line in lines:
            line = line.strip().removeprefix('#HttpOnly_')
            fields = line.split('\t')
            if not line.startswith('#') and len(fields) >= 7 and fields[0].lstrip('.').endswith('163.com'):
                pairs.append(f'{fields[5]}={fields[6]}')
        return '; '.join(pairs)
    return re.sub(r'^cookie:\s*', '', ' '.join(line.strip() for line in lines), flags=re.I)


def fetch(ncm_id, cookie):
    headers = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://music.163.com'}
    if cookie:
        headers['Cookie'] = cookie
    query = urllib.parse.urlencode({'id': ncm_id, 'lv': -1, 'tv': -1, 'rv': -1})
    request = urllib.request.Request(f'https://music.163.com/api/song/lyric?{query}', headers=headers)
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def parse_lrc(text):
    """Return {seconds: line}; credits, JSON credit lines and empty lines are dropped."""
    lines = {}
    for raw in (text or '').splitlines():
        if raw.lstrip().startswith('{'):
            continue
        stamps = STAMP.findall(raw)
        body = STAMP.sub('', raw).strip()
        if not stamps or not body or CREDIT.match(body):
            continue
        for minutes, seconds in stamps:
            lines[round(int(minutes) * 60 + float(seconds), 2)] = body
    return lines


def nearest(table, t):
    if t in table:
        return table[t]
    close = [key for key in table if abs(key - t) <= 0.3]
    return table[min(close, key=lambda key: abs(key - t))] if close else None


def build(payload, ncm_id):
    if payload.get('nolyric') or payload.get('uncollected'):
        return {'id': ncm_id, 'nolyric': True, 'lines': []}
    main = parse_lrc((payload.get('lrc') or {}).get('lyric'))
    trans = parse_lrc((payload.get('tlyric') or {}).get('lyric'))
    roma = parse_lrc((payload.get('romalrc') or {}).get('lyric'))
    lines = []
    for t in sorted(main):
        line = {'t': t, 'text': main[t]}
        if (tr := nearest(trans, t)) and tr != main[t]:
            line['tr'] = tr
        if (ro := nearest(roma, t)) and ro != main[t]:
            line['ro'] = ro
        lines.append(line)
    return {'id': ncm_id, 'lines': lines} if lines else {'id': ncm_id, 'nolyric': True, 'lines': []}


def main():
    cookie = '' if sys.stdin.isatty() else parse_cookie(sys.stdin.read())
    songs = json.loads(SONGS.read_text(encoding='utf-8'))
    wanted = {int(arg) for arg in sys.argv[1:]}
    OUT.mkdir(parents=True, exist_ok=True)
    for song in songs:
        scene, ncm_id = song['scene'], song.get('ncm_id')
        if (wanted and scene not in wanted) or not ncm_id:
            continue
        # Hand-made lyrics (lyrics_source: manual, e.g. 15 脳漿炸裂ガール) are not overwritten.
        if song.get('lyrics_source') == 'manual':
            continue
        data = build(fetch(ncm_id, cookie), ncm_id)
        path = OUT / f'{scene:02}.json'
        path.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        song['lyrics'] = None if data.get('nolyric') else f'lyrics/{scene:02}.json'
        extra = sum('tr' in line for line in data['lines'])
        print(f'{scene:2} {len(data["lines"]):3} lines, {extra:3} translated  {song.get("title_ja") or song["title"]}')
    # Same layout as scripts/fetch_songs.py: one entry per line.
    rows = (json.dumps(song, ensure_ascii=False) for song in songs)
    SONGS.write_text('[\n ' + ',\n '.join(rows) + '\n]\n', encoding='utf-8')


if __name__ == '__main__':
    main()
