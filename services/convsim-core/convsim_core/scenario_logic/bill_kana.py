# SPDX-License-Identifier: Apache-2.0
"""What a Japanese sentence orders, takes back or only mentions.

Japanese names the item first and says what is done with it after: a
particle, how many, and the verb ("おにぎりを二つください"). Items joined by と
or a comma share the verb of the last one, so a list is read from its end. As
in ``bill_spaced.py``, a verb that is not known does nothing: "お弁当を温めて
ください" orders no lunch.

Lines in Latin letters ("onigiri wo futatsu kudasai") have their small words
put back in kana first, and are then read the same way.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Sequence, Tuple

from . import patterns as re
from .bill_names import (
    BACK, CLEAR, DECLINE, DROP, HOW_MANY, INSTEAD_OF_IT, KEEP, LESS, MORE, MOST_OF_ONE, NAME, NO, NOT_SOLD, SET, TAKE,
    WAIT, WANT, WHAT, WHICH, YES, Heard, Loose, Named, Said, items_named,
)
from .model import Order
from .text import CJK, WORD, fold

#: Stands in a sentence for each item it names.
ITEM_MARK = "\ue000"

# ---------------------------------------------------------------------------
# Latin letters
# ---------------------------------------------------------------------------

_ROMAJI: Dict[str, str] = {
    word: kana
    for kana, words in {
        # Particles
        "を": "wo o", "は": "wa", "が": "ga", "も": "mo", "と": "to", "や": "ya", "に": "ni", "で": "de", "の": "no",
        "か": "ka", "ね": "ne", "よ": "yo", "だけ": "dake", "ずつ": "zutsu", "じゃ": "ja",
        # How many
        "ひとつ": "hitotsu", "ふたつ": "futatsu", "みっつ": "mittsu", "よっつ": "yottsu", "いつつ": "itsutsu",
        "むっつ": "muttsu", "ななつ": "nanatsu", "やっつ": "yattsu", "ここのつ": "kokonotsu",
        "1個": "ikko", "2個": "niko", "3個": "sanko", "4個": "yonko", "5個": "goko", "6個": "rokko", "7個": "nanako",
        "8個": "hakko", "9個": "kyuuko kyuko", "10個": "jukko jikko juukko",
        "1本": "ippon", "3本": "sanbon", "4本": "yonhon", "5本": "gohon", "6本": "roppon", "7本": "nanahon",
        "8本": "happon", "9本": "kyuuhon", "10本": "juppon", "1杯": "ippai", "2杯": "nihai", "3杯": "sanbai",
        "日本": "nihon",  # "two of them", and the country
        # Verbs and what goes with them
        "ください": "kudasai", "お願いします": "onegaishimasu", "お願い": "onegai", "します": "shimasu",
        "できます": "dekimasu", "買います": "kaimasu", "買いません": "kaimasen", "買いました": "kaimashita",
        "もらいます": "moraimasu", "もらえます": "moraemasu", "もらえません": "moraemasen",
        "いただきます": "itadakimasu", "いただけます": "itadakemasu", "ほしい": "hoshii", "です": "desu",
        "食べたい": "tabetai", "飲みたい": "nomitai", "食べました": "tabemashita", "飲みました": "nomimashita",
        "頼みました": "tanomimashita", "いりません": "irimasen", "いらない": "iranai", "結構": "kekkou kekko",
        "大丈夫": "daijoubu daijobu", "いい": "ii", "なし": "nashi", "なくて": "nakute", "じゃなくて": "janakute",
        "では": "dewa", "やめます": "yamemasu", "やめる": "yameru", "やめて": "yamete", "おきます": "okimasu",
        "キャンセル": "kyanseru", "減らして": "herashite", "戻します": "modoshimasu", "変えて": "kaete",
        "代わり": "kawari", "温めて": "atatamete", "あります": "arimasu", "ありません": "arimasen",
        "おいしい": "oishii", "いかが": "ikaga", "して": "shite", "よろしい": "yoroshii", "でしょう": "deshou desho",
        "違います": "chigaimasu", "いや": "iya", "いえ": "ie",
        # The rest
        "いくら": "ikura", "どこ": "doko", "何": "nan nani", "はい": "hai", "ええ": "ee", "いいえ": "iie",
        "すみません": "sumimasen", "あの": "ano", "えっと": "eto etto eeto", "じゃあ": "jaa", "それ": "sore",
        "これ": "kore", "あと": "ato", "もう": "mou mo-", "追加": "tsuika", "おかわり": "okawari",
        "やっぱり": "yappari", "昨日": "kinou kino", "明日": "ashita", "さっき": "sakki", "友達": "tomodachi",
        "袋": "fukuro", "お箸": "ohashi hashi", "お会計": "okaikei", "全部": "zenbu", "一緒": "issho",
    }.items()
    for word in words.split()
}
#: Words that say nothing the reader needs, and that a name can follow.
_KNOWN_ROMAJI = frozenset(
    "kono sono ano watashi boku ore kyou atsui atatakai tsumetai ookii chiisai oishii hotto zenbu ja jya soshite"
    " sorekara soreto tada toriaezu mazu ichiban san chan kun hitotsu".split()
)
#: Words no other language here has: one of them makes a line Japanese.
_ONLY_JAPANESE = frozenset(
    "kudasai onegaishimasu onegai shimasu desu wo kaimasu kaimasen moraimasu moraemasu itadakimasu itadakemasu hoshii"
    " irimasen iranai yamemasu yamete kekkou daijoubu daijobu hitotsu futatsu mittsu yottsu ikura doko arimasu"
    " sumimasen yappari kyanseru herashite modoshimasu janakute tsuika okawari".split()
)


#: Two words for one: "ni ko", "san bon".
_COUNTER_APART = re.compile(r"(?<![a-z])(ni|san|yon|go|nana|kyuu) (ko|hon|bon|hai|bai)(?![a-z])")
#: A bare number at the start, before the name: "san onigiri kudasai".
_NUMBERS_ROMAJI = ("ichi", "ni", "san", "yon", "go", "roku", "nana", "hachi", "kyuu", "juu")
_NUMBER_OPENS = re.compile(rf"^(?:(?:sumimasen|ano|eto|etto|jaa)[ ,]+)*({'|'.join(_NUMBERS_ROMAJI)}) $")


def is_japanese(order: Order, folded: str) -> bool:
    """Whether ``folded`` is Japanese, in kana or in Latin letters."""
    if CJK.search(folded):
        return True
    if not any(CJK.search(item.label) for item in order.items):
        return False
    words = WORD.findall(folded)
    if any(word in _ONLY_JAPANESE for word in words):
        return True
    names = {word for item in order.items for phrase in item.phrases for word in fold(phrase).split()}
    return bool(words) and any(word in _ROMAJI for word in words) and all(
        word in _ROMAJI or word in names for word in words
    )


#: Kanji and katakana, or a word in Latin letters, right before a name: the
#: two are one longer name ("アイスコーヒー", "炭酸水", "aisu koohii")...
_JOINED_ON = re.compile(r"(?:[\u30a1-\u30fa\u30fc\u4e00-\u9fff]+|(?<![a-z])[a-z']+ )$")
#: ...unless the first is a word of its own.
_ITS_OWN_WORD = re.compile(
    r"(?:[つ個本杯枚点人]|パック|セット|全部|全て|今日|明日|昨日|今回|今度|毎日|毎朝|今|私|僕|俺|彼|彼女|友達|友人|以上|以外|追加|注文"
    r"|一応|普通|会計|場合|結構|大丈夫|分|方|後|前|円|キャンセル|ホット|レジ|本日|当店|人気|定番|名物|自慢|商品|合計|確認|様|番|限定|[一二三四五六七八九十])$"
)


def _part_of_another(before: str) -> bool:
    """Whether the name after ``before`` is the end of a longer one."""
    found = _JOINED_ON.search(before)
    if found is None:
        return False
    word = found.group(0).strip()
    return word not in _ROMAJI and word not in _KNOWN_ROMAJI if word.isascii() else _ITS_OWN_WORD.search(word) is None


def longer_name(folded: str, name: Named) -> str:
    """The whole of the name that ``name`` is the end of: "アイスコーヒー"."""
    before = re.sub(r"[お御]$", "", folded[: name.start])
    found = _JOINED_ON.search(before)
    return folded[found.start() if found is not None else name.start: name.end]


def compact(order: Order, folded: str) -> Tuple[str, List[Named]]:
    """``folded`` in kana and without spaces, each item in it one ``ITEM_MARK``, and the items."""
    folded = _COUNTER_APART.sub(r"\1\2", folded.replace(ITEM_MARK, ""))
    named = items_named(order, folded)
    out, at = [], 0
    for name in [*named, None]:
        words = folded[at: name.start if name is not None else len(folded)]
        if name is not None:
            words = re.sub(r"(?:(?<![a-z])o-|[お御])$", "", words)  # "o-mizu", "お水": still water
            number = _NUMBER_OPENS.match(words) if not at else None
            if number is not None:
                words = f"{_NUMBERS_ROMAJI.index(number.group(1)) + 1}個"
            if _part_of_another(words):
                name.other, words = True, _JOINED_ON.sub("", words)
        out.append(re.sub(r"[a-z]+-?", lambda m: _ROMAJI.get(m.group(0), m.group(0)), words))
        if name is not None:
            out.append(ITEM_MARK)
            at = name.end
    return re.sub(r"\s+", "", "".join(out)).replace(",", "、").replace("，", "、"), named


# ---------------------------------------------------------------------------
# Words
# ---------------------------------------------------------------------------

_KANA_NUMBERS = ("ひとつ", "ふたつ", "みっつ", "よっつ", "いつつ", "むっつ", "ななつ", "やっつ", "ここのつ")
_DIGITS = "一二三四五六七八九"
#: The counters as speech-to-text may spell them. "いっぱい" is a cup of it, or a lot of it.
_KANA_COUNTERS: Dict[str, int] = {
    word: value
    for value, words in enumerate((
        "いっぱい", "いっこ いっぽん", "にこ にほん にはい 日本", "さんこ さんぼん さんばい", "よんこ よんほん", "ごこ ごほん",
        "ろっこ ろっぽん", "ななこ ななほん", "はっこ はっぽん", "きゅうこ きゅうほん", "じゅっこ じゅっぽん",
    ))
    for word in words.split()
}
#: What such a counter, or a bare figure, is read before: "おにぎりをにこください", and not "お弁当にこれも".
_GOES_ON = r"(?=(?:くだ|下さ|お願|おねが|もら|いただ|頂|ほし|欲し|追加|[、。！!と]|$))"
KANA_COUNT = (
    rf"(?:お?(?:{'|'.join(_KANA_NUMBERS)})"
    rf"|お?(?:[0-9０-９]*[{_DIGITS}十]*[百千万][{_DIGITS}十百千]*|[0-9０-９]{{1,4}}|[{_DIGITS}]?十[{_DIGITS}]?|[{_DIGITS}])"
    r"(?:つ|個|こ|コ|ケ|本|杯|枚|点|パック|人前|人分|セット)"
    rf"|(?:{'|'.join(word for word in _KANA_COUNTERS if word != '日本')}|[0-9０-９]{{1,2}}){_GOES_ON})"
)
_COUNTERS = r"(?:つ|個|こ|コ|ケ|本|杯|枚|点|パック|人前|人分|セット)"
#: "いくつか", "二、三個", "二つか三つ", "たくさん": some, and not how many.
KANA_SOME = (
    r"(?:いくつか|いくらか|何(?:個|本|杯|枚|点|つ)か|数(?:個|本|杯|枚|点|つ)|少し|少々|たくさん"
    rf"|(?:[0-9０-９]{{1,2}}[、~〜～-]|[{_DIGITS}][、~〜～-]?)(?:[0-9０-９]{{1,2}}|[{_DIGITS}]){_COUNTERS}"
    rf"|{KANA_COUNT}(?:か|、?から|、?または|[~〜～-])、?{KANA_COUNT}|{KANA_COUNT}(?=ほど|くらい|ぐらい|前後))"
    r"(?:ほど|くらい|ぐらい|前後)?"
)
_COUNTED = rf"(?:{KANA_SOME}|{KANA_COUNT})"
#: Speech-to-text writes 二本 as 日本. It is a number only right after a name.
_COUNT_AFTER = rf"(?:{_COUNTED}|日本{_GOES_ON})"
_FILLING_KANJI = r"鮭|さけ|しゃけ|梅|うめ|昆布|こんぶ|明太子|おかか|たらこ|塩"
_FILLING = rf"(?:{_FILLING_KANJI}|サケ|ツナマヨ|ツナ)"
_COLD, _WARM = r"(?:冷たい|つめたい)", r"(?:温かい|暖かい|あたたかい|あったかい|熱い|あつい)"
_BIG, _SMALL = r"(?:大きい|おおきい|大きな)", r"(?:小さい|ちいさい|小さな)"
_SORT = (
    rf"(?:の(?:{_FILLING}|ホット|アイス|[sml](?:サイズ)?"
    rf"|(?:{_COLD}|{_WARM}|{_BIG}|{_SMALL})(?:の|やつ|方|ほう)?|大|中|小))"
)
#: What tells one sort of an item from another, before its name: "梅の", "ハムの", "冷たい".
#: One in katakana is any such word: named twice over, a list of them would be read 2**n ways.
_FILLED = rf"(?:{_FILLING_KANJI}|たまご|玉子|卵|からあげ|唐揚げ|(?<![ァ-ヺー])(?!サービス|レジ)[ァ-ヺー]{{2,10}})"
_SORTED = rf"(?:(?:{_FILLED}(?:と|や|、))*{_FILLED}の|(?:{_COLD}|{_WARM}|{_BIG}|{_SMALL})(?:の)?)"
#: The same sort, in its other spellings.
_ONE_SORT: Dict[str, str] = {
    word: sort
    for sort, words in {
        "鮭": "さけ しゃけ サケ シャケ サーモン sake shake", "梅": "うめ 梅干し 梅干 ウメ ume", "昆布": "こんぶ コンブ konbu kombu",
        "ツナ": "ツナマヨ tsuna tsunamayo", "明太子": "めんたいこ メンタイコ mentaiko", "卵": "たまご 玉子 タマゴ tamago",
        "ハム": "hamu", "からあげ": "唐揚げ から揚げ karaage",
        "冷": "冷たい つめたい アイス", "温": "温かい 暖かい あたたかい あったかい 熱い あつい ホット",
        "大": "大きい おおきい 大きな l lサイズ", "小": "小さい ちいさい 小さな s sサイズ", "中": "m mサイズ",
    }.items()
    for word in words.split()
}
#: Any words that lead up to a name, and leave the list it is in as it is: "おにぎりと、この冷たいお茶を".
_LED_BY = re.compile(
    rf"(?:この|その|あの|普通の|ふつうの|いつもの|(?:こっち|そっち|あっち|こちら|そちら|あちら|さっき)の|おいしい|美味しい|安い|新しい)*"
    rf"(?:{_SORTED}|(?<![{_DIGITS}十0-9一-鿿])(?!{_COUNTED})(?!同じ|代)[一-鿿]{{1,4}}の"
    r"|(?:この|その|あの|普通の|ふつうの|いつもの|(?:こっち|そっち|あっち|こちら|そちら|あちら|さっき)の|おいしい|美味しい|安い|新しい))$"
)
#: "お茶を、なければお水をください."
_IF_NONE = r"(?:もし、?)?(?:なければ|無ければ|なかったら|無かったら|ないなら|無いなら|(?:ない|無い)場合は?)"
#: "二つおにぎりを", "三つのお茶", "一つはお茶で", "もう一つ、おにぎりを": the number before the name.
_COUNT_BEFORE = re.compile(rf"(?P<more>(?:もう|あと|追加で)、?)?(?P<n>{_COUNTED})(?P<of>の|は|、)?$")
#: Between two names it belongs to the second only after these.
_JOINS_COUNT = re.compile(r"(?:と|や|も|あと|それと|それから|そして)$")
#: "鮭とツナマヨの": two sorts of it.
_SORTS_BEFORE = re.compile(r"(?:^|、)((?:[^、。とや]{1,6}(?:と|や|、))+[^、。とや]{1,6})の$")
_KNOWN_SORTS = re.compile(rf"(?:^|(?<=[、とんあは]))(?P<sorts>{_FILLED}(?:(?:と|、){_FILLED})+)の$")
#: "それと、梅のおにぎりを": listed with what was asked for before it.
_BESIDES = re.compile(r"^(?:(?:はい|ええ|うん|あ|えっと|ええと|すみません|じゃあ|では)、?)*(?:それと|それから|あと|そして|また)、?")
#: "肉まんですね。": what the player sees, or was told. Nobody orders by it.
_NOTICED = re.compile(r"^(?:なん)?(?:です|だ)よ?ね(?:[、。！!…]+|$)")
#: How many of the item, right after its name.
_HOW_MANY = re.compile(
    rf"^(?P<sort>{_SORT})?(?:の(?:ほう|方))?(?P<first>を|は|も(?![らうっ])|が|なら|だけ|って)?、?(?P<total>全部で|合わせて)?"
    rf"(?:(?P<more>もう|あと|追加で)?(?P<count>{_COUNT_AFTER})(?P<each>ずつ)?(?:だけ)?"
    rf"(?:、?(?:じゃなくて|ではなくて|ではなく|じゃなく|いや|いえ|やっぱり)、?(?P<instead>{KANA_COUNT}))?)?"
    r"(?P<second>を|は|も(?![らうっ])|が)?"
)
#: Joins an item to the next one, both for the same verb. A comma alone joins less than と does.
_JOINED = re.compile(
    r"^(?:と|や|も|・|、|,|&|＆|それと|それから|あと|そして|また|プラス|で(?=、)|あ(?=、)|えっと|ええと|えーと|あのう|あの|その|うーん|やっぱり"
    rf"|(?:^|(?<=[と、]))(?:できれば|よければ|あれば|一緒に|いっしょに|{_IF_NONE}))+"
    r"(?:(?:飲み物|のみもの|食べ物|デザート|おやつ)(?:は|に))?$"
)
_FIRMLY = re.compile(r"と|や|も|・|&|＆|それと|それから|あと|そして|また|プラス")
_EITHER = re.compile(r"^、?(?:か|または|それとも|もしくは|か、?それとも)、?$")
#: Changes nothing between the item and its verb.
_ON_THE_WAY = re.compile(
    r"^(?:、|やっぱり|やはり|とりあえず|一緒に|いっしょに|私に|わたしに|僕に|今日は|一応|先に|できれば|よければ|(?:もし)?あれば"
    r"|(?:もし)?あったら|(?:冷たい|温かい|あたたかい|大きい|小さい)(?:の|やつ|方|ほう)(?:で|を)?|(?:ホット|アイス)で"
    r"|(?:お?持ち帰り|テイクアウト|店内)で|ここで|(?:全部|両方(?:とも)?|どちらも|どっちも)(?=[くおやキ])"
    rf"|{_FILLING}(?:(?:と|や|、){_FILLING})*で"
    # "高いので、", "おいしかったから、": why, before what is done with it.
    rf"|(?![^、。]*(?:いりませ|いらな|要りませ|要らな|結構|やめ|キャンセル))[^、。？?{ITEM_MARK}]{{1,14}}(?:ので|から|んで|けど|ですが)、)"
)
_SOMEONE = re.compile(
    r"(?:友達|友人|ともだち|彼女|彼氏|彼|妻|奥|夫|旦那|主人|子供|こども|息子|娘|お?母|お?父|姉|妹|兄|弟|家族|同僚|先輩|後輩)"
    r"(?:さん|ちゃん|くん)?"
    r"(?:の分(?:の|に|も|と)?|にも|に|も)"
)
#: "私はお茶だけで": the rest is for somebody else.
_FOR_ONE_OF_US = re.compile(r"私|わたし|僕|ぼく|俺|おれ|自分|こちら|こっち|友達|友人|ともだち|彼|妻|奥さん|夫|旦那|主人|子供|こども|息子|娘|母|父|姉|妹|兄|弟")
#: "お茶でいいです", "コーヒーで大丈夫です": that will do.
_WILL_DO = r"で(?:いい|大丈夫|だいじょうぶ|結構|けっこう|十分|じゅうぶん)(?:です)?(?=[、。！!…よ]|$)"
#: "一つでいいです", "一つにしてください": that many, and no more.
_THAT_MANY = re.compile(r"^(?:に(?:し|変え|減ら)|で(?:いい|十分|じゅうぶん|結構|けっこう|大丈夫))")
#: "一つにして、お茶を…"
_MADE_THAT_MANY = re.compile(r"^に(?:して|減らして|変えて)、?$")
#: "一つしかいりません."
_NO_MORE_THAN = re.compile(
    r"^しか(?:いりません|いらない|要りません|要らない|買いません|買わない|食べません|食べない|飲みません|飲まない|必要(?:ありません|ない))"
)
#: What a counter gives with an order, and sells to nobody.
_GIVEN_WITH_IT = (
    r"(?:お|ご)?(?:レジ袋|ビニール袋|紙袋|袋|割り箸|箸|はし(?!ょ)|スプーン|フォーク|ストロー|おしぼり|しぼり|おてふき|手拭き|ナプキン|からし|ソース|醤油|しょうゆ"
    r"|ケチャップ|マヨネーズ|砂糖|ミルク|シロップ|氷|レシート|領収書)"
)
#: Said while a word is looked for, between commas: "おにぎりを、えっと、二つください".
_SEARCHING = re.compile(
    r"(?<=[^、。])、(?:(?:えっと|ええっと|ええと|えーと|えーっと|えと|あのう?|そのう?|う?ん[ーん]*|うーんと?|まあ?|そうですね|なんだっけ)(?:、|…+|\.{2,}))+"
)
#: ...and without them, as speech-to-text writes it.
_SEARCHING_ON = re.compile(r"(?<=[をはがとも])(?:えっと|ええっと|ええと|えーと|えーっと|うーんと?|んー+)、?")
#: A request asks for the item in a question too, and on any day.
_REQUESTED = (
    r"(?:くださいますか|くださいませんか|くださいな?|下さい|ちょうだい|頂戴|くれますか|くれませんか"
    r"|(?:で)?(?:お願い|おねがい)(?:いた)?(?:します|できますか|したいです)?"
    r"|もらえますか|もらえませんか|もらって(?:も)?いいですか|いただけますか|いただけませんか|頂けますか"
    r"|もらおうかな|いただこうかな"
    r"|いただいて(?:も)?いいですか|(?:取って|とって|つけて|付けて)(?:ください|もらえますか|いただけますか))"
)
_WANTED = (
    r"(?:買います|買いたい|買おう|買う(?!の)|に(?:します|する|しよう|しましょう)|もらいます|もらいたい|もらう|もらおう"
    r"|いただきます|いただきたい|いただく|頂きます|ほしい(?!か)|欲しい(?!か)|頼みます|頼みたい|頼もう|注文します|注文したい"
    r"|注文(?=[。、！!]|$)|食べたい|飲みたい|でいい(?:です)?(?=[。、！!…よ]|$))"
)
_MORE_WANTED = r"(?:追加|おかわり|増やし|ふやし|足し)"
_DROPPED = (
    r"(?:お?やめ(?!な|ま?せん)|キャンセル(?!しな|しま?せん)|取り消|とりけ|取りやめ|減ら(?!さ)|へらし|戻し|戻す|もどし|もどす"
    r"|返し|返す|外し|はずし|抜いて|なくして)"
)
_REFUSED = (
    r"(?:いりません|いらない|要りません|要らない|いらん|(?:結構|けっこう)(?=です|だ|[、。！!…]|$)|なし|無し|買いません"
    r"|買わない|かいません|必要(?:ありません|ない)|不要|ほしくない|欲しくない|食べません|飲みません|違います|ちがいます)"
)
#: "お茶は大丈夫です", "お茶はいいです": a no only after は. "お茶がいいです" asks for the tea.
_REFUSED_TOPIC = r"(?:(?:いい|大丈夫|だいじょうぶ)(?:です)?(?![ねかな])(?=[、。！!…よ]|$))"
_NEVER_ORDERED = r"(?:(?:頼んで|注文して)(?:い)?(?:ません|ない))"
_BEFORE_NOW = r"(?:(?:買い|食べ|飲み|頼み|注文し|もらい|いただき)ました|(?:食べ|飲ん|買っ|頼ん|注文し|もらっ)[ただ](?!い)|でした)"
_FOR_ANOTHER = r"(?:の(?:代わり|かわり)に?)"
_BUT_THIS = r"(?:じゃなくて|ではなくて|でなくて|じゃなく|ではなく)"
_CHANGED_TO = re.compile(r"^(?:に|へ)(?:変え|替え|換え|かえ|変更|交換|チェンジ|して(?:ください|もら|いただ))")
#: "(それを)お茶に変えてください": in place of what is there.
_CHANGED_TO_THIS = re.compile(r"^(?:に|へ)(?:(?:変え|替え|換え|かえ)(?:て|ら)|交換(?:し|で|を?お願い)|変更(?:し|で|を?お願い)|チェンジ)")
_ABOUT_THAT = re.compile(
    r"^(?:すみません|すいません|ごめんなさい|あの|あ|え|えっと|ええと|じゃあ|では|やっぱり|やはり|いや|いえ|いいえ|、|…"
    r"|(?:それ|これ|さっきの|今の)(?:を|は)?|(?:代わり|かわり)に)*$"
)
#: "やっぱりお茶にします", "お茶のほうがいいです", "お茶にしてください": in place of something, most likely.
_RATHER = re.compile(r"やっぱり|やはり")
_RATHER_AFTER = re.compile(r"^(?:の(?:ほう|方)が(?:いい|よい|良い|よさ)|(?:に)して(?:ください|もら|いただ))")
_INSTEAD_OF_THAT = re.compile(r"(?:代わり|かわり)に、?$")
_PAYMENT = r"の?(?:お?会計|お?勘定|お?支払い)"
_NOTHING_MORE = re.compile(r"^(?:です|だ|で|ね|よ|な|、|。|！|!|…|\.|,|お会計|以上|それだけ)*$")
#: Another day: "明日お弁当を買います" orders none today.
_ANOTHER_TIME = re.compile(r"明日|あした|明後日|来週|今度|次回|また今度|後で|あとで|いつも|毎日|毎朝|普段")
#: Words a sentence may hold besides the item, and still be the order itself.
_FILLER = re.compile(
    rf"{_IF_NONE}|"
    r"すみません|すいません|ええと|えっと|えーと|あのう|あの|じゃあ|じゃ|では|それから|それと|あと|はい|ええ|うん|これ|お会計"
    r"|いいえ|いえ|いや|違います|ちがいます|やっぱり|やはり|飲み物|のみもの|食べ物|デザート|おやつ"
    r"|(?:です|だけ|以上|全部|まず|私|僕|と|も|を|で|に|が|は|の|ね|よ|な|だ|あ|え)|[、。・,.!！…「」『』()（）]"
)
_FIXING = re.compile(
    r"^(?:すみません|すいません|ごめんなさい|あの|あ|え|えっと|ええと|、|…|。)*"
    r"(?:いや|いえ|いいえ|違います|ちがいます|間違えました|まちがえました|やっぱり|やはり|じゃなくて|ではなくて)"
)
#: "じゃあ、おにぎりにします": decided on, in place of what was asked for before it in the line.
_THEN = re.compile(r"(?:じゃあ|じゃ|では|それなら|なら|それじゃあ?)、?$")
_DECIDES = re.compile(r"^に(?:します|する|しよう|しましょう)")
#: "おにぎりは一つです": how many there are.
_THERE_ARE = re.compile(r"^(?:です|だ|でした)(?!か)")
#: "おにぎりを全部ください", with nothing else named: all there are, and not how many.
_ALL_OF_IT = re.compile(r"^[をは]?、?全部(?!で)")
#: A no among them, which answers the character: "いえ、お水です。"
_REFUSING = re.compile(r"^(?:あ|え|えっと|ええと|すみません|、|…)*(?:いや|いえ|いいえ|違います|ちがいます|違う|ちがう)")
#: Where a sentence turns round, and goes on with a name or a number: "おにぎりを二つ、あ、やっぱり三つください".
_TURNS_ROUND = re.compile(
    r"(?<=[^とやもはをがのにで、…])(?:、|…+)(?=(?:(?:あ|あっ|いや|いえ|やっぱり|やはり|違います|ちがいます|違う|じゃ)、?)+"
    rf"(?:{KANA_COUNT}|{_SORTED}?{ITEM_MARK}))"
)
#: "いえ、一つで十分です": no more than there are.
_ENOUGH = re.compile(rf"{KANA_COUNT}(?:だけ)?で(?:十分|じゅうぶん|結構|けっこう)")
#: Nothing but that: "いや。", "あ、やっぱり。"
_ONLY_FIXING = re.compile(_FIXING.pattern + r"(?:すみません|すいません|ごめんなさい|[、。！!…,.\s])*$")
_THIS_IS = re.compile(r"(?:これ|それ|あれ|こちら)(?:は|が|って)$")
#: "お茶は何と言いますか", "「お茶をください」は丁寧ですか". "お茶と言いました" says what was ordered.
_HOW_TO_SAY = re.compile(
    r"(?:何|なん|どう)(?:と|て|って)?(?:言|い)(?:い|う|え|っ)|(?:と|って)(?:言|い)(?:えば|って(?:も)?(?:いい|大丈夫))"
    r"|[」』](?:は|って|で)(?:正し|丁寧|合って|あって|いい|大丈夫)|どういう意味|(?:ください|お願いします)(?:は|って)(?:正し|丁寧|合って)"
)
#: "間違えました、お茶をください": what was ordered was a mistake.
_SAID_WRONG = re.compile(r"間違(?:え|い|って)|まちがえ|まちがい|違います|違いました|ちがいます|違う|ちがう|訂正")
#: "すみません、お茶です。", "いいえ、お茶です。": and asks for nothing.
_APOLOGY = re.compile(r"^(?:あの?|あっ|えっと|ええと|、)*(?:すみません|すいません|ごめんなさい|いいえ|いえ|いや)、?(?:すみません|すいません|ごめんなさい|、)*$")

_CLEARING = (
    r"(?:すみません|すいません|ごめんなさい|あの|あ|え|えっと|ええと|じゃあ|では|やっぱり|やはり|いや|いえ|いいえ|違います|ちがいます"
    r"|(?:もし)?(?:あったら|あれば|あるなら|ありましたら)|、|…)*"
)
_CLOSING = (
    r"(?:(?:で|に(?:して|変えて|します))?(?:ください|下さい|お願いします|おねがいします|です|ね|よ|、|。|！|!|…)*"
    rf"|{_WILL_DO}(?:よ|ね|、|。|！|!|…)*)$"
)
_SAME_AGAIN = r"(?:同じ|おなじ)(?:もの|の|やつ)を?"
_LOOSE: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    (CLEAR, re.compile(rf"全部(?:を|は)?、?(?:{_DROPPED}|いりません|いらない)|注文(?:を|は)(?:全部)?{_DROPPED}")),
    (LESS, re.compile(rf"^{_CLEARING}(?P<n>{KANA_COUNT})(?:を|だけ)?(?:減ら|へらし|少なく|{_DROPPED})")),
    (BACK, re.compile(
        rf"^{_CLEARING}(?:(?:それ|これ|今の|さっきの|両方)(?:は|を|も)?、?(?:{_DROPPED}|{_REFUSED})|{_DROPPED})"
    )),
    (WAIT, re.compile(r"^(?:あ|いや|いえ|いいえ|すみません|、|…)*(?:ちょっと)?(?:待って|待った|お待ち)")),
    (MORE, re.compile(
        rf"^{_CLEARING}(?:はい、?)?(?P<same>{_SAME_AGAIN})?(?:(?:もう|あと|追加で)(?P<n>{KANA_COUNT})(?P<each>ずつ)?|おかわり)"
        rf"{_CLOSING}"
    )),
    (MORE, re.compile(
        rf"^{_CLEARING}(?:はい、?)?(?P<bare>{_SAME_AGAIN})(?:ください|下さい|お願いします|おねがいします|もらえますか|いただけますか)[、。！!…]*$"
    )),
    (WHAT, re.compile(r"^(?:それ|これ)?(?:は|って)?(?:何|なん)(?:です)?か")),
    (SET, re.compile(
        rf"^(?P<opening>{_CLEARING})(?:はい、?)?(?:(?P<was>{KANA_COUNT}){_BUT_THIS}、?)?(?P<n>{KANA_COUNT})(?P<only>だけ)?"
        rf"{_CLOSING}"
    )),
)
_SAYS_YES = re.compile(
    r"^(?:じゃあ、?|では、?|えっと、?|ええと、?|あ、?)*"
    r"(?:はい|ええ|うん|(?:それ(?:で|を|に)?、?)?(?:お願いします|おねがいします|ください|下さい|いただきます|もらいます|します)"
    r"|それも(?:お願いします|おねがいします|ください|下さい|もらいます|いただきます)|それで|それを|ぜひ|いいですね|いいね|そうします"
    r"|そうしましょう|食べたいです|飲みたいです|ほしいです|そうです(?!ね|か)|その通り)"
)
_SAYS_NO = re.compile(
    r"いいえ|いえ|結構|けっこう|いりません|いらない|要りません|大丈夫|だいじょうぶ|やめ|また今度|いいです(?!ね)|ちがいます|違います|まだ"
)


def value(said: str) -> int:
    """A Japanese count as a number; ``0`` is one the bill does not take, or none at all ("いくつか")."""
    if re.fullmatch(KANA_SOME, said):
        return 0
    if said in _KANA_COUNTERS:
        return _KANA_COUNTERS[said]
    said = said.lstrip("お")
    if said in _KANA_NUMBERS:
        return _KANA_NUMBERS.index(said) + 1
    number = re.match(rf"[0-9０-９]+|[{_DIGITS}十]+", said)
    if number is None or re.search(r"[百千万]", said):
        return 0
    digits = number.group(0)
    if digits[0].isdigit() and not digits[0] in _DIGITS:
        value = int(digits)
    else:
        tens, ten, ones = digits.rpartition("十")
        value = (_DIGITS.find(tens) + 1 or 1) * 10 * bool(ten) + (_DIGITS.find(ones) + 1 if ones else 0)
    return value if 0 < value <= MOST_OF_ONE else 0


# What the words after an item turn out to be, besides what ``Said`` can do.
_LINK, _OR, _END, _UNKNOWN, _INSTEAD, _SWAPPED = "link", "or", "end", "unknown", "instead", "swapped"


@dataclass
class _After:
    kind: str = _UNKNOWN
    count: Optional[int] = None
    each: bool = False
    more: bool = False
    only: bool = False
    #: "お茶は": it stands on its own, against what was said before.
    topic: bool = False
    also: bool = False
    #: Joined by と and not only by a comma.
    firmly: bool = False
    request: bool = False
    mistaken: bool = False
    #: "お茶じゃなくて": the item after it is the one that is wanted.
    contrast: bool = False
    #: "追加で": said of the whole list.
    added: bool = False
    #: "全部で四つ": how many in all, of everything it is said of.
    total: Optional[int] = None
    #: "おにぎりを一つ、": taken up, for what the next name makes of it.
    taken: bool = False
    #: "お茶に変えて": in place of something.
    changed: bool = False
    #: "お茶にします."
    decides: bool = False
    #: "おにぎりの鮭を": which sort of it.
    sort: str = ""
    #: Where the words about the item end.
    end: int = 0


def led_by(gap: str) -> str:
    """The words at the end of ``gap`` that belong to the name after it: "梅の" of "を二つと、梅の"."""
    found = _LED_BY.search(gap) if _COUNT_BEFORE.search(gap) is None else None
    return found.group(0) if found is not None else ""


def _one_sort(words: str) -> str:
    """The sort that ``words`` name, in one spelling: "しゃけの" is "鮭". Empty for two of them, or for none."""
    word = re.sub(r"(?:の(?:やつ|方|ほう)?|やつ|方|ほう)$", "", words.strip())
    return _ONE_SORT.get(word, word if re.fullmatch(_FILLED, word) else "")


class KanaReader:
    """Reads the Japanese sentences of a line, with the scenario's own words added to the usual ones."""

    def __init__(self, order: Order):
        self.order = order
        frames = [compact(order, fold(frame))[0].rstrip("?？") for frame in order.frames]
        frames = [frame for frame in frames if CJK.search(frame)]
        requests = [re.escape(frame) for frame in frames if frame.endswith("か")]
        wants = [re.escape(frame) for frame in frames if not frame.endswith("か")]
        self.requested = re.compile("^(?:" + "|".join([_REQUESTED, *requests]) + ")")
        self.wanted = re.compile("^(?:" + "|".join([_WANTED, *wants]) + ")")
        #: "お弁当とお箸をください": asked for along with something that is not on the menu.
        self.with_another = re.compile(
            rf"^(?:(?:と|も|、)+{_GIVEN_WITH_IT}(?:を|も|は)?、?(?:{KANA_COUNT})?(?:も)?(?:{_REQUESTED})"
            rf"|(?:と|も)、?[^、。か{ITEM_MARK}]{{1,8}}?(?:を|も)(?:{KANA_COUNT})?(?:{_REQUESTED}))"
        )

    def _sort_in(self, name: Named) -> str:
        """The sort that is part of the name itself: "鮭" of "鮭おにぎり"."""
        shorter = [fold(phrase) for phrase in name.item.phrases]
        led = [name.name[: -len(phrase)] for phrase in shorter if name.name != phrase and name.name.endswith(phrase)]
        return _one_sort(min(led, key=len)) if led else ""

    def read(self, folded: str, question: bool) -> List[List[Heard]]:
        """What the sentence ``folded`` does, in the order it says it: a list for each turn it takes."""
        text, named = compact(self.order, folded)
        text = _SEARCHING_ON.sub("", _SEARCHING.sub("、", text))
        if not named:
            return [loose(text)]
        if self._says_how(text):
            return [[Said(name.item.id, NAME) for name in named]]
        out: List[List[Heard]] = []
        parts = _TURNS_ROUND.split(text)
        for index, part in enumerate(parts):
            here, named = named[: part.count(ITEM_MARK)], named[part.count(ITEM_MARK):]
            asks = question if index + 1 == len(parts) else re.search(r"か(?:な)?$", part) is not None
            out.append(self._part(part, here, asks) if here else loose(part))
        return out

    def _says_how(self, text: str) -> bool:
        """"「お茶をください」と言えばいいですか？": asked about the words, and no tea wanted."""
        return _HOW_TO_SAY.search(text) is not None

    def _part(self, text: str, named: Sequence[Named], question: bool) -> List[Heard]:
        places = [match.start() for match in re.finditer(ITEM_MARK, text)]
        gaps = [text[at + 1: until] for at, until in zip(places, [*places[1:], len(text)])]
        opening = text[: places[0]]
        #: How many, where it is said before the name, and the words between that and the name.
        leads: List[str] = [led_by(opening)]
        ahead = opening[: len(opening) - len(leads[0])]
        numbers: List[Optional[re.Match[str]]] = [_COUNT_BEFORE.search(ahead)]
        for index, gap in enumerate(gaps[:-1]):
            leads.append(led_by(gap))
            gaps[index] = gap = gap[: len(gap) - len(leads[-1])]
            found = _COUNT_BEFORE.search(gap)
            if found is not None:
                led = gap[: found.start()]
                of = found.group("of") if found.group("of") != "、" or found.group("more") else None
                if not (_JOINS_COUNT.search(led) and found.group("of") != "、" or led.endswith("、") and of):
                    found = None  # "おにぎり二つお茶三つ": the first number is the first one's
                else:
                    gaps[index] = led
            numbers.append(found)
        afters = [self._after(gap, index + 1 < len(gaps), question) for index, gap in enumerate(gaps)]
        bare = not _FILLER.sub("", re.sub(KANA_COUNT, "", re.sub(ITEM_MARK, "", self._without_sorts(text))))
        another_time = _ANOTHER_TIME.search(text) is not None
        said: List[Said] = []
        swapped = False
        kinds: List[str] = [""] * len(named)
        for index in range(len(named) - 1, -1, -1):
            kinds[index] = self._kind(index, afters, kinds)
        # "いや、やっぱり二つとサンドイッチを": the number is for what was said before.
        recount = re.match(rf"^(?P<opening>{_CLEARING})(?P<n>{KANA_COUNT})と$", ahead)
        if recount is not None and _FIXING.search(recount.group("opening")) is None:
            recount = None
        ends = self._list_ends(afters)
        for index, name in enumerate(named):
            after, kind, number, last = afters[index], kinds[index], numbers[index], ends[index]
            before = ahead if not index else gaps[index - 1][afters[index - 1].end:]
            fixes = _FIXING.search(before) is not None and not after.also and (index > 0 or recount is None)
            fixes = fixes or after.decides and not index and _THEN.search(before) is not None
            alone = not index and not after.also and recount is None and _SOMEONE.search(before) is None
            instead = alone and _INSTEAD_OF_THAT.search(before) is not None
            made = alone and _RATHER_AFTER.match(gaps[index]) is not None
            rather = made or instead or alone and _RATHER.search(before) is not None
            if made and kind == _END:
                kind = WANT  # "お茶にしてください"
            swaps = alone and _CHANGED_TO_THIS.match(gaps[index]) is not None and _ABOUT_THAT.match(before) is not None
            besides = not index and (recount is not None or _BESIDES.fullmatch(before) is not None)
            entry = Said(
                name.item.id, NAME, after.count,
                more=after.more or _SOMEONE.search(before) is not None, only=after.only,
                joined=bool(index) and (afters[index - 1].firmly or after.also) or besides,
                fixes=fixes or after.changed or rather, refuses=fixes and _REFUSING.search(before) is not None,
                instead=after.changed and not made or instead or after.only and _RATHER.search(before) is not None,
                rather=rather, sort=after.sort or _one_sort(leads[index]) or self._sort_in(name),
                also=not index and (after.also or besides and recount is None),
                wrong=alone and _SAID_WRONG.search(before) is not None,
                sorry=alone and _APOLOGY.match(before) is not None and _THERE_ARE.match(gaps[index]) is not None,
                detailed=_FOR_ONE_OF_US.search(before) is not None,
            )
            entry.fixes = entry.fixes or entry.sorry
            led = before if not index else gaps[index - 1] + before
            entry.if_none = INSTEAD_OF_IT if re.search(rf"{_IF_NONE}、?$", led) is not None else ""
            if swaps:
                # "お茶に変えてください": the same as "cámbiamelo por un té".
                said.append(replace(entry, does=WANT, more=True, fixes=False, refuses=False, instead=False, rather=False))
                swapped = True
                continue
            if number is not None and after.count is None and recount is None:
                entry.count = value(number.group("n"))
                entry.more = entry.more or number.group("more") is not None and number.group("of") != "は"
            if after.total is not None and len(named) == 1:
                entry.count = after.total
            if entry.count is None and len(named) == 1 and _ALL_OF_IT.match(gaps[index]):
                entry.count = 0
            if (after.also or besides) and entry.sort:
                entry.more = True  # "梅のおにぎりも一つ", "それと、梅のおにぎりを": of another sort than the first
            several = _KNOWN_SORTS.search(before + leads[index])
            if several is not None and entry.count is None and not (after.each or last.each):
                entry.count = len(re.split("[と、]", several.group("sorts")))  # "鮭と梅のおにぎりをください"
            if after.each and len(named) == 1:
                # "鮭とツナマヨのおにぎりを一つずつ": one of each sort.
                sorts = _SORTS_BEFORE.search(before + leads[index])
                entry.count = (after.count or 0) * len(re.split("[とや、]", sorts.group(1))) if sorts is not None else 0
            elif last.each and (after.each or kind == WANT and after.count is None):
                entry.count = entry.count or last.count
            if kind == _END:
                follows = index and (
                    kinds[index - 1] in (WANT, _END) and said[index - 1].does == WANT or afters[index - 1].contrast
                )
                asked = question and not after.request
                following = afters[index + 1] if after.kind == _LINK else None
                if following is not None and following.topic and following.count is None and entry.count:
                    asked = False  # "おにぎりを一つ、お茶はありますか。"
                if not asked and not _THIS_IS.search(before) and (entry.count is not None or bare or follows):
                    kind = WANT
            if kind == WANT and last.added:
                entry.more = True
            if kind == WANT and another_time and not last.request:
                kind = NAME
            if name.other:
                entry.unclear, entry.other = NOT_SOLD if kind == WANT else "", True
            elif kind == WANT and (entry.count == 0 or self._in_all_of_them(index, afters)):
                entry.unclear = HOW_MANY
            elif kind in (WANT, KEEP, DROP, NO):
                entry.does = kind
                entry.plain = kind == NO and not entry.more and not question
            elif kind == _INSTEAD:
                entry.does = DROP
            said.append(entry)
        self._settle(afters, kinds, said)
        self._other_sorts(leads, afters, said)
        out: List[Heard] = []
        if swapped:
            out.append(Loose(BACK, one=True, swaps=True))
        if recount is not None:
            out.append(Loose(SET, value(recount.group("n"))))
        if re.match(r"^(?:はい|ええ|うん)、?(?:それと|それから|あと)", opening) or (
            re.match(r"^(?:はい|ええ|うん)、?$", opening) and afters[0].also
        ):
            out.append(Loose(YES, firm=True))
        out.extend(said)
        return out

    @staticmethod
    def _without_sorts(text: str) -> str:
        return re.sub(rf"(?<={ITEM_MARK}){_SORT}|{_SORTED}(?={ITEM_MARK})", "", text)

    @staticmethod
    def _in_all_of_them(index: int, afters: Sequence[_After]) -> bool:
        """"おにぎりとお茶を全部で三つ": how many of each is not said, unless it is one."""
        first = index
        while first and afters[first - 1].kind == _LINK:
            first -= 1
        until = next((at for at in range(index, len(afters)) if afters[at].kind != _LINK), len(afters) - 1)
        total = afters[until].total
        return total is not None and first < until and total != until - first + 1

    @staticmethod
    def _other_sorts(leads: Sequence[str], afters: Sequence[_After], said: Sequence[Said]) -> None:
        """"鮭のおにぎりを二つと梅のおにぎりを一つ": of two sorts of one item in a list, the second is as many more."""
        begins = 0  # where the list the entry is in begins
        for index, entry in enumerate(said):
            if index and afters[index - 1].kind not in (_LINK, WANT):
                begins = index
            here = entry.sort or leads[index]
            if not here or entry.does != WANT or entry.fixes:
                continue
            others = [at for at in range(begins, index) if said[at].item == entry.item and said[at].does == WANT]
            if others and all((said[at].sort or leads[at]) not in ("", here) for at in others):
                entry.more = True
                bare = [said[at] for at in others if said[at].count is None]
                if bare and (entry.count or 1) > 1 and not (afters[index].each or afters[-1].each):
                    # "鮭のおにぎりと梅のおにぎりを二つ": two in all, or two of the second?
                    for one in (*(said[at] for at in others), entry):
                        one.does, one.unclear = NAME, HOW_MANY

    @staticmethod
    def _list_ends(afters: Sequence[_After]) -> List[_After]:
        """For each item, what is said after the last one of the list it is in: "おにぎりとお茶を二つずつ"."""
        out: List[_After] = []
        for after in reversed(afters):
            out.append(out[-1] if after.kind == _LINK and not after.each and out else after)
        return out[::-1]

    def _after(self, gap: str, follows: bool, question: bool) -> _After:
        """What ``gap``, the words from an item up to the next one, says of it."""
        out = _After()
        head = _HOW_MANY.match(gap)
        assert head is not None  # every part of it is optional
        first, second = head.group("first"), head.group("second")
        if head.group("count") and head.group("total"):
            out.total = value(head.group("count"))
        elif head.group("count"):
            out.count = value(head.group("instead") or head.group("count"))
            out.more, out.each = head.group("more") is not None, head.group("each") is not None
        particle = second or first
        out.sort = _one_sort((head.group("sort") or "")[1:])
        out.topic, out.also = particle == "は", "も" in (first, second)
        out.only = "だけ" in head.group(0)
        rest = gap[head.end():]
        out.end = head.end()
        if follows:
            # Both particles are taken: "おにぎりと" leaves と, "おにぎりも、お茶も" a comma.
            joined = rest or (particle if particle == "も" else "")
            if _EITHER.match(rest):
                out.kind, out.end = _OR, len(gap)
                return out
            if joined and _JOINED.match(joined) or not rest and first is None and second is None:
                out.kind, out.end = _LINK, len(gap)
                out.firmly = _FIRMLY.search(joined) is not None
                out.taken = first == "を" and rest == "、"
                return out
            if out.count is not None and _MADE_THAT_MANY.match(rest):
                out.kind, out.only, out.end = WANT, True, len(gap)
                return out
            if not rest and particle in ("を", "が", "は"):
                out.kind = _SWAPPED if particle == "を" else _UNKNOWN
                return out
        paused = False
        while True:
            paused = paused or rest.startswith("、")
            way = _ON_THE_WAY.match(rest)
            someone = _SOMEONE.match(rest)
            if way is None and someone is None:
                break
            out.more = out.more or someone is not None
            step = (someone or way).end()  # type: ignore[union-attr]
            rest, out.end = rest[step:], out.end + step
        counted = re.match(rf"^(?P<more>もう|あと)?(?P<n>{_COUNTED})(?:を|も)?", rest)
        if counted is not None and out.count is None:
            out.count, out.more = value(counted.group("n")), out.more or counted.group("more") is not None
            rest, out.end = rest[counted.end():], out.end + counted.end()
        while out.count:
            # "私に一つ、友達に二つ"
            theirs = re.match(rf"^、?{_SOMEONE.pattern}(?P<n>{KANA_COUNT})(?:を|も)?", rest)
            if theirs is None:
                break
            count = value(theirs.group("n"))
            out.count = out.count + count if count and out.count + count <= MOST_OF_ONE else 0
            rest, out.end = rest[theirs.end():], out.end + theirs.end()
        if out.count is not None and _THAT_MANY.match(rest):
            out.only = True
        if out.count and out.topic and _THERE_ARE.match(rest) and not question:
            out.kind, out.only, out.end = WANT, True, len(gap) if not follows else out.end
            return out
        noticed = _NOTICED.match(rest) if not (out.count or follows) else None
        if noticed is not None and self.requested.match(rest[noticed.end():]) is None:
            return out  # "あ、肉まんですね。"
        rest = rest[noticed.end():] if noticed is not None else rest  # "お茶ですね、お願いします。"
        out.decides = _DECIDES.match(rest) is not None
        found = _NO_MORE_THAN.match(rest) if out.count else None
        if found is not None:
            out.kind, out.only, out.end = WANT, True, out.end + found.end()
            return out
        found = re.match("^" + _WILL_DO, rest)
        if found is not None and not question:
            out.kind, out.end = WANT, out.end + found.end()
            return out
        if out.count is not None and second == "も" and re.match("^" + _REFUSED, rest):
            return out  # "二つもいりません": not as many as two, and not how many
        for pattern, kind in (
            (re.compile("^" + _FOR_ANOTHER), _INSTEAD),
            (re.compile("^" + _BUT_THIS), NO),
            (_CHANGED_TO, _END),
            (re.compile("^" + _NEVER_ORDERED), NO),
            (re.compile("^(?:で)?" + _DROPPED), DROP),
            (re.compile("^(?:で)?" + _REFUSED), NO),
            (re.compile("^" + _BEFORE_NOW), KEEP),
            (re.compile("^" + _PAYMENT), KEEP),
        ):
            found = pattern.match(rest)
            if found is not None:
                out.kind, out.changed = kind, pattern is _CHANGED_TO
                out.mistaken = pattern.pattern.startswith("^" + _NEVER_ORDERED)
                out.contrast = pattern.pattern.startswith("^" + _BUT_THIS)
                out.end += found.end()
                return out
        found = re.match(_REFUSED_TOPIC, rest)
        if found is not None and out.topic:
            out.kind, out.end = NO, out.end + found.end()
            return out
        found = re.match("^" + _MORE_WANTED, rest)
        if found is not None:
            out.kind, out.added, out.request, out.end = WANT, True, True, out.end + found.end()
            return out
        found = self.requested.match(rest) or self.with_another.match(rest)
        if found is None and particle != "は":
            found = re.match(r"^、?いいですか", rest)  # "肉まん一ついいですか"
        if found is not None:
            out.kind, out.request, out.end = WANT, True, out.end + found.end()
            late = re.match(rf"^、?(?P<n>{KANA_COUNT})(?:で|です|だけ|ね|、|。|！|!)*$", rest[found.end():])
            if late is not None and out.count is None and not follows:
                out.count = value(late.group("n"))  # "おにぎりお願いします、二つ"
            return out
        found = self.wanted.match(rest)
        if found is None and particle == "が":
            found = re.match(r"^いい(?:です)?(?=[。、！!…よな]|$)", rest)
        if found is not None and not question:
            out.kind, out.end = WANT, out.end + found.end()
            return out
        # What comes past a comma is about something else: "お弁当一つ、お箸は二膳お願いします".
        ended = re.split(r"[。、！!]", rest)[0] if not follows else rest
        if paused or _NOTHING_MORE.match(ended) and (ended == rest or not follows):
            out.kind = _END
        return out

    @staticmethod
    def _kind(index: int, afters: Sequence[_After], kinds: Sequence[str]) -> str:
        """What item ``index`` comes to: a list takes the verb of the item it leads to."""
        after = afters[index]
        if after.kind == _OR:
            return _OR
        changed = index + 1 < len(afters) and afters[index + 1].changed
        if after.kind == _SWAPPED or after.taken and changed:
            return _SWAPPED if changed else _UNKNOWN  # "コーヒーをお茶に変えて", "おにぎりを一つ、お茶に変えて"
        if after.kind != _LINK:
            return after.kind
        led = kinds[index + 1]
        if after.firmly or led in (WANT, _END, KEEP):
            return led
        # "おにぎりを二つ、お茶はいりません": the tea stands on its own.
        return _END if afters[index + 1].topic or led in (NO, DROP, _INSTEAD) else led

    @staticmethod
    def _settle(afters: Sequence[_After], kinds: Sequence[str], said: Sequence[Said]) -> None:
        """What two items make of each other: alternatives, and one for another."""
        for index, after in enumerate(afters):
            follows = index + 1 < len(said)
            if after.kind == _OR and follows:
                wanted = said[index + 1].does in (WANT, KEEP) or said[index + 1].unclear == WHICH
                for either in (said[index], said[index + 1]):
                    if wanted or either.unclear == WHICH:
                        either.does, either.unclear = NAME, WHICH
            if kinds[index] == _SWAPPED and follows:
                wanted = said[index + 1]
                said[index].does = DROP
                wanted.does, wanted.more, wanted.fixes, wanted.instead = WANT, True, False, False
            if after.kind == _INSTEAD:
                if follows and said[index + 1].does == WANT:
                    said[index + 1].more = True
            if after.mistaken:
                said[index].plain = True


def only_turns(order: Order, folded: str) -> bool:
    """Whether the sentence ``folded`` says nothing but that the next one puts something right."""
    text, named = compact(order, folded)
    return not named and _ONLY_FIXING.match(text) is not None


#: "お茶はいくらですか。それをください。"
_THAT_ONE = re.compile(
    rf"^{_CLEARING}(?:(?:はい|ええ|うん)、?)?(?:それ|これ|そちら|こちら)(?:を|に|で|も)、?"
    r"(?:ください|下さい|お願いします|おねがいします|もらいます|もらえますか|いただきます|いただけますか|買います|します)[よね、。！!…]*$"
)
#: "コーヒーの代わりですか、それとも両方ですか。" "代わりに。" "両方お願いします。"
_PLACE_OR_BOTH = re.compile(
    rf"^{_CLEARING}(?:(?:はい|ええ|うん)、?)?(?:(?P<swaps>(?:代わり|かわり)(?:に|で)?|(?:それ|これ)?(?:を|に)?(?:変えて|替えて|交換して|変更して))"
    r"|(?P<both>両方(?:とも)?|どちらも|どっちも|二つとも|ふたつとも|(?:それぞれ)?(?:一つ|ひとつ|1つ|一個|1個)ずつ)|追加(?:で|して)?)(?:、|を|で)?"
    r"(?:ください|下さい|お願いします|おねがいします|もらえますか|いただけますか|です|ね|よ|[、。！!…])*$"
)


def loose(text: str) -> List[Heard]:
    """What ``text``, which names no item, says all the same."""
    if not text.strip("、。！!…・"):
        return []
    answers = _PLACE_OR_BOTH.search(text)
    if answers is not None:
        swaps, both = answers.group("swaps") is not None, answers.group("both") is not None
        return [Loose(YES, firm=True, swaps=swaps, also=not swaps, many=both)]
    for does, pattern in _LOOSE:
        found = pattern.search(text)
        if found is None:
            continue
        groups = found.groupdict()
        count = value(groups["n"]) if groups.get("n") else None
        if count == 0:
            return []
        if does == MORE and groups.get("bare"):
            return [Loose(MORE, many=True, bare=True)]
        if does == MORE:
            many = (groups["same"] or groups["each"]) is not None
            return [Loose(MORE, count if many else count or 1, many=many)]
        if does != SET:
            return [Loose(does, count or 1)]
        was = value(groups["was"]) if groups["was"] else None
        corrects = was or groups["only"] or _FIXING.search(groups["opening"]) is not None
        corrects = corrects or re.search(rf"に(?:して|変えて|します)|{_WILL_DO}", text) is not None
        sorry = re.search(r"すみません|すいません|ごめんなさい", groups["opening"]) is not None
        corrects = corrects or sorry and re.search(rf"{KANA_COUNT}です(?!か)", text) is not None  # "すみません、一つです。"
        enough = _REFUSING.search(groups["opening"]) is not None and _ENOUGH.search(text) is not None
        return [Loose(SET, count, was=was, enough=enough) if corrects else Loose(TAKE, count)]
    if _THAT_ONE.match(text):
        return [Loose(TAKE)]
    if _SAYS_YES.search(text) and not _SAYS_NO.search(text) and len(text) <= 24:
        counts = [value(found.group(0)) for found in re.finditer(_COUNTED, text)]
        if counts:
            return [Loose(TAKE, counts[0] if len(counts) == 1 else 0)]  # "いいですね、二つください"
        return [Loose(YES, firm=True)]
    if _SAYS_NO.search(text) and not re.search(r"^(?:はい|ええ)", text):
        return [Loose(DECLINE)]
    return []
