"""Tidy public/lyrics/*.json and public/songs.json after scripts/fetch_lyrics.py / fetch_songs.py.

    .work/env/bin/python -I scripts/clean_lyrics.py      # needs opencc-python-reimplemented

Only formatting: translations stay the NetEase community ones (no new wording).
- Chinese translations (`tr`) and `title_zh`: Traditional -> Simplified.
- Drops non-lyric lines: `undefined`, END markers, `B----`, `...music...`, credit lines
  (作詞：…, 翻译 : …) and title lines such as 「初音ミク丨恋は戦争」.
- Removes translator notes appended to a line (【翻译取自…】) and a wrong gloss in 帝国少女.
- ヒビカセ: a repeated line carried the next line's translation; it gets the one used
  for the same words earlier in the song.
- `artist`: producer(s) first, then the singers (初音ミク, 鏡音リン, GUMI …).
Idempotent: running it again changes nothing.
"""
import json
import re
from pathlib import Path

from opencc import OpenCC

ROOT = Path(__file__).resolve().parents[1]
SONGS = ROOT / 'public' / 'songs.json'
LYRICS = ROOT / 'public' / 'lyrics'
cc = OpenCC('t2s')

JUNK = re.compile(r'^(undefined|-?END-?|B-{3,}|\.+\s*music\s*\.+|(作詞|作曲|編曲|作词|翻译|翻譯)\s*[:：].*)$', re.I)
TITLE_LINE = {2: {'初音ミク丨恋は戦争'}, 13: {'「Tell Your World」'}, 16: {'神のまにまに - 初音未来'}, 21: {'ヒビカセ'}}
NOTE = re.compile(r'\s*【翻译取自[^】]*】')
# Translation fixes that only remove a wrong annotation.
GLOSS = {25: [('Makina(美佳牌照相机)', 'Makina')]}
SINGERS = ['初音ミク', '鏡音リン', '巡音ルカ', 'GUMI', 'ARuFa']
# NetEase credits some producers by another name; use their VOCALOID (P) names.
PRODUCER = {'米津玄師': 'ハチ', 'Giga': 'ギガ', 'P*Light': '八王子P', 'supercell': 'ryo (supercell)', 'livetune': 'kz (livetune)'}


def clean_lines(scene, lines):
    out = []
    for line in lines:
        text = line['text'].strip()
        if JUNK.match(text) or text in TITLE_LINE.get(scene, ()):
            continue
        if 'tr' in line:
            tr = cc.convert(NOTE.sub('', line['tr'])).strip()
            for a, b in GLOSS.get(scene, []):
                tr = tr.replace(a, b)
            if tr:
                line['tr'] = tr
            else:
                del line['tr']
        # 神のまにまに: one community translation spans two Japanese cues.
        # Show both clauses from the first timestamp, once, in all lyric modes.
        if (scene == 16 and text == '教えてるんだよ' and line.get('tr') and out
                and out[-1]['text'] == '素敵な人だって' and not out[-1].get('tr')):
            first = out[-1]
            first['text'] += ' ' + text
            first['tr'] = line['tr']
            if first.get('ro') and line.get('ro'):
                first['ro'] += ' ' + line['ro']
            continue
        out.append(line)
    if scene == 21:
        first = {}
        for line in out:
            if line['text'] == '見つめ合う あなたと二人':
                first.setdefault('tr', line.get('tr'))
                line['tr'] = first['tr']
    return out


def artist(names, scene):
    parts = [p.strip() for p in names.split(',') if p.strip()]
    makers = [PRODUCER.get(p, p) for p in parts if p not in SINGERS]
    singers = [s for s in SINGERS if s in parts] or ['初音ミク']
    return ', '.join(makers + singers)


def main():
    songs = json.loads(SONGS.read_text(encoding='utf-8'))
    for song in songs:
        scene = song['scene']
        if song.get('title_zh'):
            song['title_zh'] = cc.convert(song['title_zh'])
        if song.get('artist'):
            song['artist'] = artist(song['artist'], scene)
        path = LYRICS / f'{scene:02}.json'
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding='utf-8'))
        before = len(data['lines'])
        data['lines'] = clean_lines(scene, data['lines'])
        path.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        if before != len(data['lines']):
            print(f'{scene:2} {song.get("title_ja")}: {before} -> {len(data["lines"])} lines')
    rows = (json.dumps(song, ensure_ascii=False) for song in songs)
    SONGS.write_text('[\n ' + ',\n '.join(rows) + '\n]\n', encoding='utf-8')


if __name__ == '__main__':
    main()
