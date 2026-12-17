"""Tidy public/lyrics/*.json and public/songs.json after scripts/fetch_lyrics.py / fetch_songs.py.

    .work/env/bin/python -I scripts/clean_lyrics.py      # needs opencc-python-reimplemented

Keep community translations, supplementing missing lines from the sources listed below.
- Fix imported simplified characters and remove ordinary reading aids, keeping special readings.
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
# Match whole lines, never timestamps. Keep sung spellings, wordplay and ad-libs.
# Public lyric sources for missing cues and corrected translations (simplified,
# combined where the source wraps one sung line, short glosses on the Chinese side).
TRANSLATIONS = {
    # https://rapzh.com/songs/150930 (same passage, different line breaks)
    1: {
        '「どうしたの？」って': '「你怎么了？」',
        '聞かれたくて': '期待着你会问一句',
        'ピンクのスカート お花の髪飾り': '穿上粉红的裙子 插上花朵的头饰',
        'さして 出かけるの': '就这样出门了',
    },
    # https://zh.moegirl.org.cn/初音未来的消失
    3: {'モウ・・いちど・だ・け・・・': '再……一次……就……好……'},
    # https://zh.moegirl.org.cn/蔬菜汁 (Japanese / English version)
    5: {
        "Let's take. You're lovin' it.": '一起喝吧 你是喜欢的吧',
        '"Vegetable juice."': '蔬菜果汁',
        'You must love this drink, I decided now.': '你一定会喜欢上的 我现在选好了',
        'So take now. with my true heart.': '所以喝吧 带着我的真心',
        'It costs just 2 dollars.': '只要2美元',
        "（come on! come on! Let's dance）": '（来吧！来吧！一起跳吧！）',
        'Mellow and mellow vegetable juice.': '香醇浓厚的蔬菜果汁',
        'Creamy and creamy vegetable juice.': '香软绵柔的蔬菜果汁',
        'I guess you should like the best this one.': '我觉得你会选择这个最好的',
        '"big pale blue juice!"': '“郁蓝色果汁！”',
        'We are Vegetarian.': '我们是素食主义者',
        'Every Vegetarian.': '每个素食主义者',
        'Happy Vegetarian.': '都是快乐的素食主义者',
        'Y.A.S.A.I love you, so and I love you.': '蔬菜喜欢你 所以我也喜欢你！！',
    },
    # https://zh.moegirl.org.cn/千本樱 (note 3)
    12: {'悪霊退散 ICBM': '恶灵退散 ICBM（洲际弹道导弹）'},
    # https://home.gamer.com.tw/artwork.php?sn=5788037 (music terms)
    # https://w.atwiki.jp/vocaloidchly/pages/7702.html (音時)
    # https://www.marumaru-x.com/japanese-song/play-94ogjgko0j
    # Leave disputed names unglossed, especially Makina and Pablo.
    25: {
        '雑踏の中息衝いたTrap ChiptuneとNeon アラカルト': '喧嚣之中混杂的 Trap（陷阱音乐）、Chiptune（芯片音乐）与霓虹 目眩神迷',
        'フラついた夜のミームとメロディ': '回荡在夜里的模因与旋律',
        '喧騒の中色褪せぬVaporwave Makina エトセトラ': '在喧嚣中也不褪色的 Vaporwave（蒸汽波）、Makina 等等',
        '私をちょっと狂わせるPUSHER Wave Pablo エトセトラ': '让我有些发狂的 PUSHER、Wave、Pablo 等等',
    },
    # https://rapzh.com/songs/11719554 and https://rapzh.com/songs/150983
    29: {
        'Knock knock! Let me go in and get the ace': '叩叩！让我进去攻坚擒王',
        "You'll paint your face with tears that don't feel the same": '你将用不同感受的泪水伪装自己',
        "Now Heart Reinforce's up to end this game": '现在心脏增援部队就要去结束这场战役',
        "You'd better give up and throw your MP5 away": '你最好赶紧丢掉你的 MP5（冲锋枪）并弃械投降',
    },
}


def spacing(text):
    # Preserve phrase breaks, including beats between repeated syllables.
    text = ' '.join(text.split())
    return re.sub(r'(?<=[「【（]) | (?=[，、。！？：；）】」])', '', text)


def polish(scene, line):
    text = line['text'] = spacing(clean_japanese(scene, line['text']))
    tr = TRANSLATIONS.get(scene, {}).get(text, line.get('tr'))
    if tr:
        line['tr'] = spacing(tr)

SINGERS = ['初音ミク', '鏡音リン', '巡音ルカ', 'GUMI', 'ARuFa']
# NetEase credits some producers by another name; use their VOCALOID (P) names.
PRODUCER = {'米津玄師': 'ハチ', 'Giga': 'ギガ', 'P*Light': '八王子P', 'supercell': 'ryo (supercell)', 'livetune': 'kz (livetune)'}


# Reviewed per song. General Chinese conversion would change valid Japanese kanji.
JA_CHARS = {
    1: ('闻饰报伞鸣离愿时间远', '聞飾報傘鳴離願時間遠'),
    5: ('饮决', '飲決'),
    8: ('过谁头针时记忆顶键马调飞闻敌溃', '過誰頭針時記憶頂鍵馬調飛聞敵潰'),
    17: ('饮迹呜缒杀暧终', '飲跡嗚縋殺曖終'),
    26: ('带', '帯'),
    29: ('优夺还踌谈呜厌头终爱时义选乐', '優奪還躊談嗚厭頭終愛時義選楽'),
}
JA_TABLES = {scene: str.maketrans(*pair) for scene, pair in JA_CHARS.items()}
JA_FIXES = {
    0: [('あのね早 く', 'あのね早く')],
    8: [('フロイト?ケロイド?', 'フロイト？ケロイド？'), ('パレイド?', 'パレイド？')],
    9: [('拐(さら)', '拐')],
    12: [('禅定門（ぜんじょうもん）', '禅定門')],
    13: [('穿（うが）', '穿')],
    19: [('「 有罪 (ギルティ)」', '「有罪（ギルティ）」'), ('宿命 (さだめ)', '宿命（さだめ）'), ('ねえ、 ずっと', 'ねえ、ずっと')],
    23: [('よ  EGO', 'よ EGO')],
    29: [('孤黙する声で目眩', '孤黙する声に目眩')],
    31: [('なお、 このゆめ', 'なお、このゆめ')],
    32: [('谺(こだま)', '谺'), ('口吻(kiss)', '口吻（kiss）')],
    36: [('“\u00a0Gott ist tot "', '“Gott ist tot”'), ('“Gott ist tot"', '“Gott ist tot”'), ('それ 　', 'それ　')],
}


def clean_japanese(scene, text):
    text = text.lstrip('\ufeff').strip()
    if scene in JA_TABLES:
        text = text.translate(JA_TABLES[scene])
    if scene == 17:  # This source annotates nearly every kanji with its reading.
        text = re.sub(r'(?<=[一-龯])（[ぁ-ゖー]+）', '', text)
    for before, after in JA_FIXES.get(scene, ()):
        text = text.replace(before, after)
    return text


def clean_lines(scene, lines):
    out = []
    for line in lines:
        text = line['text'].strip()
        if JUNK.match(text) or text in TITLE_LINE.get(scene, ()):
            continue
        if 'tr' in line:
            tr = cc.convert(NOTE.sub('', line['tr'])).strip()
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
        polish(scene, line)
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
