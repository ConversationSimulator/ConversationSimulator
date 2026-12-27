# SPDX-License-Identifier: Apache-2.0
"""What a line of conversation *does*, read by code.

``amounts.py`` finds the figures in a line. This module decides what they are
for: the figure a player is offering, as opposed to the listing they are
quoting or the character's own price said back with "is still too high". It
also finds the moves a scenario declares by phrase, and spots a deal being
accepted in words.

All of it is rules over the text: the same line always reads the same way, and
the conversation screen shows the player what was understood ("Your offer:
$13,500"), so a misreading is visible and can be corrected by saying it again.
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from .amounts import (
    BARE, MONEY, OTHER, PERCENT, SCALE_THOUSANDS, Amount, find_amounts, format_amount, same,
)
from .model import Move, Negotiation, NumberGuard, Order, ScenarioLogic

# ---------------------------------------------------------------------------
# Text normalisation and phrase moves
# ---------------------------------------------------------------------------


_QUOTES = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u02bc": "'", "\uff07": "'", "\u201b": "'",
    "\u201c": '"', "\u201d": '"', "\uff02": '"',
})


def straighten(text: str) -> str:
    """``text`` with typographic quotes made plain, character for character.

    A phone keyboard writes "can’t" with a curly apostrophe, and so do some
    models. Every pattern here is written with the plain one, so a line is
    straightened before anything reads it: otherwise "I can’t pay 15,000"
    loses its "can't" and reads as an offer of 15,000. The length does not
    change, so a position in the result is a position in the original.
    """
    return text.translate(_QUOTES)


def fold(text: str) -> str:
    """``text`` lower-cased, with Latin accents and typographic quotes removed.

    Speech-to-text and a keyboard without accents both drop them ("cafe",
    "por favor", "s'il vous plait"), so phrases are compared without. Only
    Latin letters are folded: the marks on kana and other scripts change the
    letter, not its accent.
    """
    out: List[str] = []
    for ch in text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"'):
        if ord(ch) < 0x250:
            decomposed = unicodedata.normalize("NFKD", ch)
            out.append("".join(c for c in decomposed if not unicodedata.combining(c)))
        else:
            out.append(ch)
    return " ".join("".join(out).lower().split())


_NEGATION = re.compile(
    r"(?:\b(?:not|never|no|without|don't|dont|doesn't|didn't|won't|wouldn't|can't|cannot|"
    r"couldn't|shouldn't|isn't|aren't|wasn't|ain't|hardly|rather not)\b)",
    re.IGNORECASE,
)
_CLAUSE_BREAK = re.compile(r"[.!?;:。！？]|\s[—–-]\s|\bbut\b")


def _phrase_pattern(phrase: str) -> re.Pattern[str]:
    folded = fold(phrase)
    body = r"\s+".join(re.escape(part) for part in folded.split())
    if folded and all(ord(c) < 0x250 for c in folded):
        return re.compile(rf"(?<![a-z0-9]){body}(?![a-z0-9])")
    # Scripts written without spaces have no word boundary to ask for.
    return re.compile(body)


def _negated(folded: str, start: int) -> bool:
    """Whether the words just before ``start`` in its clause negate what follows."""
    clause_start = 0
    for match in _CLAUSE_BREAK.finditer(folded[:start]):
        clause_start = match.end()
    return bool(_NEGATION.search(folded[max(clause_start, start - 48):start]))


_SENTENCE_STOP = re.compile(r"[.!?。！？]+(?=\s|$|[\"')\]])")


def _asked(folded: str, end: int) -> bool:
    """Whether the sentence the words before ``end`` belong to is a question."""
    stop = _SENTENCE_STOP.search(folded, end)
    return stop is not None and "?" in stop.group(0).replace("？", "?")


def phrase_hit(
    text: str, phrases: Sequence[str], *, unless_negated: bool = False, unless_asked: bool = False,
) -> bool:
    """Whether ``text`` says any of ``phrases``, as whole words."""
    folded = fold(text)
    for phrase in phrases:
        for match in _phrase_pattern(phrase).finditer(folded):
            if unless_negated and _negated(folded, match.start()):
                continue
            if unless_asked and _asked(folded, match.end()):
                continue
            return True
    return False


def asks_question(text: str) -> bool:
    """Whether ``text`` asks anything: a sentence that ends in a question mark."""
    return any(_is_question(sentence) for sentence in split_sentences(straighten(text)))


#: Japanese marks a question with か and often writes no question mark
#: ("おにぎりはどこですか。", "doko desu ka").
_KA_QUESTION = re.compile(r"(?:か|かな|かしら|(?<![a-z])ka)$", re.IGNORECASE)


def _is_question(sentence: str) -> bool:
    body = sentence.strip().rstrip("\"')]”’」』")
    if body.endswith(("?", "？")) or "¿" in body:
        return True
    return _KA_QUESTION.search(body.rstrip("。.! ！")) is not None


#: How many, said before the item, in the languages the official packs are
#: played in.
_QUANTITY_BEFORE = {
    "a": 1, "an": 1, "one": 1, "another": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "un": 1, "una": 1, "uno": 1, "otro": 1, "otra": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
    "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5,
    "ein": 1, "eine": 1, "einen": 1, "zwei": 2, "drei": 3, "vier": 4,
}


def _quantities_after() -> Dict[str, int]:
    """How many, said after the item, the way Japanese counts ("おにぎりを二つ").

    One to five, with the counters a shop hears (つ, 個, 本, 杯, 枚), the digit
    written in ASCII, full width or kanji, and the same in kana and romaji.
    "nihon" is left out: it is also the country.
    """
    kana = ("ひとつ", "ふたつ", "みっつ", "よっつ", "いつつ")
    romaji = (
        ("hitotsu", "ikko", "ippon", "ippai"), ("futatsu", "niko", "nihai"),
        ("mittsu", "sanko", "sanbon", "sanbai"), ("yottsu", "yonko", "yonhon"),
        ("itsutsu", "goko", "gohon"),
    )
    out: Dict[str, int] = {}
    for n in range(1, 6):
        for digit in (str(n), chr(0xFF10 + n), "一二三四五"[n - 1]):
            for counter in ("つ", "個", "こ", "コ", "本", "杯", "枚", "点"):
                out[f"{digit}{counter}"] = n
        out[kana[n - 1]] = n
        for word in romaji[n - 1]:
            out[word] = n
    return out


#: And after it, where the language puts it there.
_QUANTITY_AFTER = _quantities_after()
_COUNT_AFTER = re.compile(
    r"\s*(?:を|も|、|,|\bw?o\b|\bmo\b)?\s*("
    + "|".join(sorted((re.escape(word) for word in _QUANTITY_AFTER), key=len, reverse=True))
    + ")"
)
_LAST_WORD = re.compile(r"([a-z0-9]+)\s*$")
#: A sentence that asks about an item orders nothing.
_ASKS_ABOUT = (
    "how much is", "how much are", "how much does", "how much for", "do you have", "is there",
    "are there", "what is", "what's in", "what's a",
    "cuanto cuesta", "cuanto cuestan", "cuanto vale", "cuanto valen", "que precio", "que lleva",
    "que es", "tienen", "tiene", "tienes", "hay",
    "combien coute", "c'est combien", "c'est quoi", "avez-vous", "vous avez",
    "いくら", "ありますか", "何ですか", "どこ", "どちら", "ikura", "arimasu ka", "nan desu ka", "doko",
)


def _quantity(folded: str, start: int, end: int) -> Optional[int]:
    """How many of the item at ``folded[start:end]`` the words around it ask for, if they say."""
    first = folded[start:end].split(" ", 1)[0]
    if first in _QUANTITY_BEFORE:
        return _QUANTITY_BEFORE[first]  # the name was written with its article: "un té"
    before = _LAST_WORD.search(folded[:start])
    if before is not None:
        word = before.group(1)
        if word.isdigit():
            return int(word) if 0 < int(word) <= 20 else None
        if word in _QUANTITY_BEFORE:
            return _QUANTITY_BEFORE[word]
    after = _COUNT_AFTER.match(folded[end:])
    return _QUANTITY_AFTER[after.group(1)] if after is not None else None


#: Words that order nothing and ask nothing: with only these around an item's
#: name, the sentence is the order ("Vale, el cruasán entonces, por favor.").
_ORDER_FILLER = frozenset({
    "y", "e", "o", "and", "et", "und", "el", "la", "los", "las", "lo", "unos", "unas", "the",
    "le", "les", "des", "du", "de", "der", "die", "das", "si", "vale", "claro", "pues", "entonces",
    "mejor", "tambien", "ok", "okay", "yes", "yeah", "sure", "please", "also", "too", "then",
    "oui", "ja", "bitte", "por", "favor", "s'il", "vous", "te", "plait", "para", "mi", "for", "me",
    "pour", "moi", "just", "solo", "perfecto", "bueno", "well",
    # Romaji particles and pauses: "onigiri to ocha", "jaa, nikuman de".
    "to", "mo", "wo", "hai", "sumimasen", "ano", "eto", "etto", "jaa", "kore",
}) | frozenset(_QUANTITY_BEFORE)
#: Saying yes to what was offered ("¿te pongo un cruasán?" "Sí, por favor.").
_ORDER_YES = frozenset({
    "si", "vale", "claro", "ok", "okay", "yes", "yeah", "yep", "sure", "please", "oui", "ja",
    "bitte", "perfecto", "eso", "ese", "esa", "favor", "venga",
    "hai", "onegaishimasu", "onegai", "shimasu", "kudasai",
})
_ORDER_THANKS = frozenset({"gracias", "muchas", "thanks", "thank", "you", "merci", "danke"})
_ORDER_NO = re.compile(
    r"(?<![a-z])(?:no|not|ni|nunca|never|don't|dont|doesn't|kein|keine|pas|sin|without)(?![a-z])(?!\s*,)"
)
_ORDER_WORD = re.compile(r"[a-z0-9']+")
#: A yes in Japanese opens the line: "はい、お願いします". Inside another word
#: (入ります) the same kana say nothing of the kind.
_YES_KANA = (
    "はい", "ええ", "うん", "お願いします", "おねがいします", "ください", "それで", "それを",
    "じゃあお願いします", "じゃあそれ", "いただきます", "もらいます",
)
_NO_KANA = ("いいえ", "結構", "けっこう", "いりません", "いらない", "やめ")
#: Kana and kanji: writing without spaces, read by what is left of a sentence
#: once the item names are out of it, not word by word.
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
_KANA_PUNCT = re.compile(r"[\s、。・,.!！?？…「」『』()（）]+")
#: What a Japanese sentence may say around an item's name and still be the
#: order: particles, a call for attention, a pause, how many ("じゃあ、肉まんで").
_KANA_FILLER = tuple(sorted(
    {
        "すみません", "すいません", "ええと", "えっと", "えーと", "あのう", "あの", "じゃあ", "じゃ",
        "では", "それから", "それと", "あと", "はい", "これ", "と", "も", "を", "で", "に", "ね", "よ",
    } | {word for word in _QUANTITY_AFTER if not word.isascii()},
    key=len, reverse=True,
))
#: Japanese turns an item down after naming it ("おにぎりはいりません").
_NO_AFTER = re.compile(
    r"\s*(?:は|を|も|が|wa|w?o|mo|ga)?\s*(?:いりません|いらない|要りません|要らない|結構|けっこう|"
    r"じゃなくて|ではなくて|じゃない|ではない|やめ|なし|irimasen|iranai|kekkou|kekko|ja nakute|janakute)"
)


def _framed(folded: str, frames: Sequence[re.Pattern[str]]) -> bool:
    """Whether ``folded`` uses one of the order's frames to ask for an item.

    "ください" after a verb's て form asks for something to be done
    ("お弁当を温めてください"), not for the item to be handed over.
    """
    for pattern in frames:
        for match in pattern.finditer(folded):
            word = folded[match.start():match.end()]
            before = folded[:match.start()].rstrip()
            if word in ("ください", "下さい") and before.endswith(("て", "で")):
                continue
            if word == "kudasai" and re.search(r"[a-z]te$", before):
                continue
            return True
    return False


def _says_nothing_more(rest: str) -> bool:
    """Whether a sentence in kana, its item names taken out, is left with only filler."""
    left = _KANA_PUNCT.sub("", rest)
    for word in _KANA_FILLER:
        left = left.replace(word, "")
    return _CJK.search(left) is None


def items_named(order: Order, folded: str) -> List[Tuple[int, int, str]]:
    """The items ``folded`` names, as (start, end, item id): the longest name where two overlap."""
    spans: List[Tuple[int, int, str]] = []
    for item in order.items:
        for phrase in item.phrases:
            spans.extend(
                (m.start(), m.end(), item.id) for m in _phrase_pattern(phrase).finditer(folded)
            )
    taken: List[Tuple[int, int, str]] = []
    for start, end, item_id in sorted(spans, key=lambda s: (s[0] - s[1], s[0])):
        if not any(start < e and s < end for s, e, _ in taken):
            taken.append((start, end, item_id))
    return sorted(taken)


def item_offered(order: Order, text: str) -> Optional[str]:
    """The one item the character's ``text`` offers in a question, if it offers exactly one.

    "¿Te pongo un cruasán?" offers the croissant, and a plain yes takes it.
    "¿El cruasán o la tarta?" offers two: the player has to say which.
    """
    offered = {
        item_id
        for sentence in split_sentences(straighten(text)) if _is_question(sentence)
        for _, _, item_id in items_named(order, fold(sentence))
    }
    return next(iter(offered)) if len(offered) == 1 else None


def _says_yes(text: str) -> bool:
    """Whether the line is a plain yes and nothing more."""
    folded = fold(text)
    if any(word in folded for word in _NO_KANA) or _ORDER_NO.search(folded):
        return False
    words = _ORDER_WORD.findall(folded)
    if not words:
        said = _KANA_PUNCT.sub("", folded)
        return 0 < len(said) <= 14 and said.startswith(_YES_KANA) and not asks_question(text)
    return (
        len(words) <= 6
        and any(word in _ORDER_YES for word in words)
        and all(word in _ORDER_YES or word in _ORDER_THANKS or word in _ORDER_FILLER for word in words)
    )


def read_order(order: Order, text: str, offered: Optional[str] = None) -> List[Tuple[str, int]]:
    """What the player's line puts on the bill: (item id, how many), as said.

    A sentence orders the items it names when it says how many ("un cortado",
    "two croissants"), uses one of the order's ``frames`` ("quisiera"), or
    says little else ("Vale, el cruasán entonces, por favor."). A question
    orders only with a quantity and a frame ("¿me pone un café?"): "is that a
    croissant?" orders nothing. A frame that is itself a question
    ("コーヒーをもらえますか") needs no quantity: Japanese has no article to
    give one. Nor does a sentence order that asks about an item ("how much
    is", "¿tienen...?", "どこですか") or turns it down ("no quiero el
    cruasán", "おにぎりはいりません"). The longest name wins where two
    overlap: "café con leche" is not also a "café".

    ``offered`` is the one item the character's last line offered in a
    question: a plain yes to it orders it.
    """
    added: Dict[str, int] = {}
    asking = [_phrase_pattern(p) for p in (*_ASKS_ABOUT, *order.asking)]
    frames = [_phrase_pattern(p) for p in order.frames]
    requests = [
        _phrase_pattern(p) for p in order.frames if fold(p).rstrip("?？ ").endswith(("か", " ka"))
    ]
    for sentence in split_sentences(straighten(text)):
        folded = fold(sentence)
        if not folded or any(pattern.search(folded) for pattern in asking):
            continue
        named = items_named(order, folded)
        if not named:
            continue
        framed = _framed(folded, frames)
        question = _is_question(sentence)
        # What is left of the sentence once the items' names are taken out.
        rest = folded
        for start, end, _ in reversed(named):
            rest = rest[:start] + " " + rest[end:]
        bare = (
            all(word in _ORDER_FILLER or word.isdigit() for word in _ORDER_WORD.findall(rest))
            and _says_nothing_more(rest)
        )
        requested = any(pattern.search(folded) for pattern in requests)
        for start, end, item_id in named:
            clause_start = 0
            for found in _CLAUSE_BREAK.finditer(folded[:start]):
                clause_start = found.end()
            if _ORDER_NO.search(folded[clause_start:start]) or _NO_AFTER.match(folded[end:]):
                continue
            count = _quantity(folded, start, end)
            if question:
                ordered = framed and (count is not None or requested)
            else:
                ordered = count is not None or framed or bare
            if ordered:
                added[item_id] = added.get(item_id, 0) + (count or 1)
    if not added and offered is not None and order.item(offered) is not None and _says_yes(text):
        added[offered] = 1
    return list(added.items())


def find_moves(logic: ScenarioLogic, text: str, offered: Optional[str] = None) -> List[str]:
    """The ids of the moves code can find in the player's line, in authored order.

    ``offered``: the item the character's last line offered (``read_order``).
    """
    found: List[str] = []
    amounts: Optional[List[Amount]] = None
    order = logic.order
    ordered = (
        {order.item(item_id).counts_as for item_id, _ in read_order(order, text, offered)}  # type: ignore[union-attr]
        if order is not None else set()
    )

    def names_figure(wanted: str) -> bool:
        nonlocal amounts
        if amounts is None:
            guard = logic.guard
            amounts = find_amounts(text, guard.scale if guard else "none")
        return any(_is_figure(a, wanted) for a in amounts)

    for move in logic.moves:
        if move.by_order:
            if move.id in ordered:
                found.append(move.id)
            continue
        if move.question and asks_question(text):
            found.append(move.id)
            continue
        if move.also:
            # Both in one sentence: "want to go first? I'm still choosing a
            # coffee" invites nobody.
            said = any(
                phrase_hit(
                    sentence, move.phrases,
                    unless_negated=move.unless_negated, unless_asked=move.unless_asked,
                ) and phrase_hit(sentence, move.also)
                for sentence in split_sentences(straighten(text))
            )
        else:
            said = bool(move.phrases) and phrase_hit(
                text, move.phrases, unless_negated=move.unless_negated, unless_asked=move.unless_asked,
            )
        if move.both:
            # A phrase and a figure in the same line: "comps" alone cites nothing.
            if said and move.number is not None and names_figure(move.number):
                found.append(move.id)
        elif said or (move.number is not None and names_figure(move.number)):
            found.append(move.id)
    return found


# ---------------------------------------------------------------------------
# A line that only asks to hear it again
# ---------------------------------------------------------------------------

#: Ways of asking for the last line again, or more slowly, in the languages
#: the official packs are played in. Matched on folded text: no case, no
#: Latin accents.
_AGAIN = re.compile(
    r"(?<![a-z0-9'])(?:"
    # English
    r"(?:say|repeat|rephrase)\s+(?:that|it|this)(?:\s+again)?|say\s+again|come\s+again|repeat|rephrase"
    r"|what\s+was\s+(?:that|the\s+question)|what\s+did\s+you\s+(?:just\s+)?(?:say|ask)"
    r"|(?:didn't|did\s+not|couldn't|could\s+not|can't|cannot|don't|do\s+not)\s+(?:quite\s+|really\s+)?"
    r"(?:catch|hear|understand)"
    r"|(?:didn't|did\s+not|don't|do\s+not)\s+(?:quite\s+|really\s+)?(?:get|follow)\s+(?:that|you|it)"
    r"|missed\s+that|one\s+more\s+time|once\s+more|(?:more\s+)?slowly|slower|slow\s+down"
    # Spanish
    r"|repetir(?:lo|la|melo)?|repit[ae](?:s|lo|la|melo)?|otra\s+vez|de\s+nuevo|una\s+vez\s+mas"
    r"|(?:mas\s+)?(?:despacio|lento|lentamente)"
    r"|no\s+(?:(?:te|le|lo|la)\s+)?(?:he\s+)?"
    r"(?:entiendo|entendi|entendido|comprendo|comprendi|comprendido)"
    r"|(?:como|que)\s+(?:dice|dices|dijo|dijiste|ha\s+dicho|has\s+dicho)"
    # French
    r"|repeter|repetez|repete|encore\s+une\s+fois|(?:plus\s+)?lentement|moins\s+vite"
    r"|(?:je\s+)?(?:ne\s+|n')?comprends\s+pas"
    r"|(?:je\s+)?(?:n'|ne\s+)?ai\s+pas\s+(?:bien\s+)?(?:compris|entendu)|pas\s+compris"
    # Japanese in Latin letters
    r"|mou?\s+ichido|mou?\s+ikkai|yukkuri|wakarimasen(?:\s+deshita)?"
    r")(?![a-z0-9'])"
)
#: The same in kana and kanji, matched as text.
_AGAIN_KANA = (
    "もう一度", "もういちど", "もう一回", "もういっかい", "ゆっくり",
    "わかりません", "分かりません", "聞き取れません", "聞こえません",
)
#: One word that asks for it again when it is the whole line: "Pardon?".
_AGAIN_BARE = frozenset({"pardon", "huh", "eh", "what", "como", "que", "comment", "quoi", "hein"})
#: Of those, the ones that need no question mark to be a request.
_AGAIN_BARE_PLAIN = frozenset({"pardon", "huh"})
#: All that may stand beside such a word: "Sorry, what?", "Pardon me?".
_AGAIN_BARE_WITH = frozenset({
    "sorry", "i'm", "im", "oh", "um", "uh", "er", "hmm", "excuse", "me", "perdon", "perdona",
    "perdone", "disculpe", "desole", "desolee", "excusez", "moi", "sumimasen",
})
#: What such a line may say around the request and still say nothing else:
#: an apology, a please, who is being asked, what is to be said again.
_AGAIN_FILLER = frozenset({
    # English
    "sorry", "i'm", "im", "i", "am", "so", "very", "please", "excuse", "me", "could", "can",
    "would", "will", "you", "you're", "your", "are", "just", "that", "it", "this", "the", "a",
    "an", "bit", "little", "again", "um", "uh", "er", "erm", "hmm", "oh", "wait", "ok", "okay",
    "hey", "well", "quite", "really", "for", "to", "do", "did", "mind", "say", "saying", "said",
    "asking", "asked", "mean", "meant", "last", "first", "part", "question", "price", "total",
    "number", "figure", "amount", "thing", "sentence", "word", "one", "more", "time", "what",
    "was", "is", "there", "sir", "ma'am", "madam", "miss", "mr", "ms", "mrs", "if", "much",
    "too", "fast", "quick", "quickly", "and", "speak", "talk", "pardon",
    # Spanish
    "perdon", "perdona", "perdone", "disculpe", "disculpa", "lo", "siento", "por", "favor",
    "puede", "puedes", "podria", "podrias", "la", "le", "te", "se", "usted", "tu", "un", "una",
    "poco", "poquito", "bien", "muy", "es", "que", "eso", "esto", "mas", "senor", "senora",
    "senorita", "oiga", "oye", "ay", "eh", "pues", "vale", "bueno", "pregunta", "precio",
    "ultimo", "ultima", "parte", "cosa", "hablar", "hable", "habla", "decir", "decirlo",
    "rapido", "demasiado", "el", "y", "como",
    # French
    "desole", "desolee", "excusez", "moi", "s'il", "vous", "plait", "pouvez", "pourriez",
    "peux", "je", "j'ai", "peu", "tres", "ca", "cela", "c'est", "prix", "euh", "monsieur",
    "madame", "mademoiselle", "parler", "parlez", "dire", "trop", "vite", "et", "est", "ce",
    "qu'est",
    # Japanese in Latin letters
    "sumimasen", "suimasen", "gomennasai", "gomen", "onegaishimasu", "onegai", "shimasu",
    "kudasai", "itte", "hanashite", "moraemasu", "kuremasu", "ka", "chotto", "ano", "eto",
    "etto", "desu", "ga", "wa", "o", "wo", "ne", "yo", "mo",
})
_AGAIN_KANA_FILLER = tuple(sorted(
    {
        "すみません", "すいません", "ごめんなさい", "お願いします", "おねがいします", "お願いできますか",
        "ください", "下さい", "言って", "いって", "話して", "はなして", "もらえますか", "いただけますか",
        "くれますか", "でした", "ですが", "ですか", "です", "あのう", "あの", "ええと", "えっと",
        "ちょっと", "よく", "は", "を", "が", "に", "で", "も", "か", "ね", "よ", "と",
    },
    key=len, reverse=True,
))
_NAME_WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)*")
_STARTS_SENTENCE = re.compile(r"(?:^|[.!?。！？¿¡]\s*)$")


def _names_said(text: str) -> frozenset:
    """Words written with a capital inside a sentence, folded: who the line is said to."""
    return frozenset(
        fold(match.group(0))
        for match in _NAME_WORD.finditer(text)
        if match.group(0)[:1].isupper() and not _STARTS_SENTENCE.search(text[:match.start()])
    )


def asks_again(text: str) -> bool:
    """Whether the line only asks the character to say it again, or more slowly.

    "Sorry, could you repeat the question?", "¿Puede repetirlo más despacio,
    por favor?", "もう一度お願いします", "Pardon?". Such a line answers
    nothing, so it is not counted as the player's reply (``begin_turn``).

    It is read strictly, because a line wrongly taken for one would cost the
    player a real answer: around the request the line may hold only an
    apology, a please, the name of the one being asked, and what is to be
    said again. Any other word, a "don't" or a "no" among them, and it is not
    one: "I had to repeat the migration twice", "Don't repeat that". One word
    alone ("What?", "¿Cómo?") is a request only as a question: "Como." is
    Spanish for "I eat". (``convsim_prompt.asks_for_repeat``
    is the loose reading of the same thing, used to excuse a reply that
    repeats: there a line wrongly taken for a request costs nothing.)
    """
    straight = straighten(text)
    folded = fold(straight)
    if not folded:
        return False
    if _CJK.search(folded):
        rest, asked = folded, False
        for phrase in _AGAIN_KANA:
            if phrase in rest:
                asked, rest = True, rest.replace(phrase, " ")
        if not asked:
            return False
        rest = _KANA_PUNCT.sub("", rest)
        for word in _AGAIN_KANA_FILLER:
            rest = rest.replace(word, "")
        return _CJK.search(rest) is None and re.search(r"[a-z0-9]", rest) is None
    words = _ORDER_WORD.findall(folded)
    names = _names_said(straight)
    requests = list(_AGAIN.finditer(folded))
    if not requests:
        # No request in words. One word can still be one, as the whole line.
        return (
            any(word in _AGAIN_BARE for word in words)
            and all(word in _AGAIN_BARE or word in _AGAIN_BARE_WITH or word in names for word in words)
            and (asks_question(straight) or any(word in _AGAIN_BARE_PLAIN for word in words))
        )
    rest = folded
    for match in reversed(requests):
        rest = rest[:match.start()] + " " + rest[match.end():]
    return all(word in _AGAIN_FILLER or word in names for word in _ORDER_WORD.findall(rest))


#: Words in a row a sentence shares with a line for it to be saying the same
#: thing, and characters in a row in writing without spaces.
_ECHO_WORDS = 4
_ECHO_CHARACTERS = 8


def echoes(text: str, lines: Sequence[str]) -> bool:
    """Whether a sentence of ``text`` says what one of ``lines`` says.

    For a reply that one of the scenario's own lines is about to follow: a
    sentence that shares four words in a row with that line, or says nothing
    the line does not ("¡Hasta luego!" before "¡Gracias a ti! ¡Hasta
    luego!"), would be said twice.
    """
    theirs = [fold(straighten(line)) for line in lines]
    their_words = [_ORDER_WORD.findall(line) for line in theirs]
    their_cjk = ["".join(_CJK.findall(line)) for line in theirs]
    for sentence in split_sentences(straighten(text)):
        folded = fold(sentence)
        words = _ORDER_WORD.findall(folded)
        cjk = "".join(_CJK.findall(folded))
        if cjk:
            runs = {cjk[i:i + _ECHO_CHARACTERS] for i in range(len(cjk) - _ECHO_CHARACTERS + 1)}
            if any(cjk in line or any(run in line for run in runs) for line in their_cjk if line):
                return True
            continue
        if not words:
            continue
        runs = {tuple(words[i:i + _ECHO_WORDS]) for i in range(len(words) - _ECHO_WORDS + 1)}
        for line in their_words:
            if all(word in line for word in words):
                return True
            if any(tuple(line[i:i + _ECHO_WORDS]) in runs for i in range(len(line) - _ECHO_WORDS + 1)):
                return True
    return False


def _is_figure(amount: Amount, wanted: str) -> bool:
    if wanted == "money_or_percent":
        # An ask: a sum, or a percentage however it is put ("ten percent more").
        return amount.kind == PERCENT or (not amount.relative and _is_figure(amount, "money"))
    if amount.relative and wanted != "any":
        return wanted == "money" and amount.kind in (MONEY, BARE)
    if wanted == "percent":
        return amount.kind == PERCENT
    if wanted == "money":
        # A bare number counts as money only when it is too big to be a count.
        return amount.kind == MONEY or (amount.kind == BARE and (amount.short or amount.value >= 100))
    return amount.kind != OTHER and (amount.kind != BARE or amount.short or amount.value >= 100 or amount.small)


# ---------------------------------------------------------------------------
# The player's offer
# ---------------------------------------------------------------------------

_FILLER = (
    r"(?:\s+(?:around|about|like|roughly|maybe|just|only|exactly|say|a\s+total\s+of|something\s+like"
    r"|more\s+like|closer\s+to|nearer(?:\s+to)?|somewhere|in|cash|today|right\s+now|now"
    r"|you|it|that|this|the|your|is|of|at|for|to))*"
)

# Words that make the figure after them the player's own.
_OFFER_BEFORE = re.compile(
    r"(?:"
    r"\bi(?:'ll|\s+will|\s+can|\s+could|'d|\s+would|'m\s+willing\s+to|\s+am\s+willing\s+to|'d\s+like\s+to|\s+would\s+like\s+to|\s+want\s+to)?"
    r"\s+(?:do|pay|give|offer|go|take|accept|settle|propose|need|charge|bill|ask|quote|counter"
    r"|spend|afford|manage|swing|live\s+with|stretch(?:\s+to)?|sign(?:\s+today|\s+now|\s+right\s+now)?\s+(?:at|for)"
    r"|write\s+(?:you\s+)?a\s+check(?:\s+for)?)\b"
    r"|\bhow\s+about\b|\bwhat\s+about\b|\bwhat\s+if\s+(?:we|i)\s+(?:say|said|do|did)\b"
    r"|\b(?:would|could|can|will)\s+you\s+(?:take|do|accept|consider|go|come\s+down\s+to|get\s+to|meet\s+me\s+at|pay|cover"
    r"|live\s+with|work\s+with|manage|swing)\b"
    r"|\b(?:can|could|shall)\s+we\s+(?:do|say|land\s+on|settle\s+(?:on|at|for)|agree\s+(?:on|to)|make\s+it|call\s+it"
    r"|meet\s+at|get\s+to)\b"
    r"|\bi(?:'m|\s+am|\s+was)\s+(?:hoping|looking)\s+(?:for|to\s+pay|to\s+be\s+at|to\s+get|to\s+stay\s+(?:at|under|around))\b"
    r"|\ball\s+(?:i|we)(?:'ve|\s+have|\s+can|\s+could|\s+got)?(?:\s+\w+){0,2}?\s+is\b"
    r"|\bi\s+want\b|\bif\s+you(?:'ll|'d|\s+can|\s+could|\s+will|\s+would)?\s+(?:do|take|accept|go|get\s+to|make\s+it)\b"
    r"|\bi\s+(?:meant|mean|said)\b"
    # "Is there room to land closer to 1,540?"
    r"|\b(?:is|was)\s+there\s+(?:any\s+)?(?:room|a\s+way|flexibility)\s+to\s+(?:land|get|come|go|settle|end\s+up|be)\b"
    r"(?:\s+(?:down|up|on|at))?"
    r"|\b(?:any\s+chance|do\s+you\s+think|think)\s+you(?:'d|'ll|\s+would|\s+could|\s+can|\s+will)\s+(?:take|do|accept|go)\b"
    r"|\blet\s+me\s+(?:get|have|take|buy)\s+(?:it|this|that|the\s+\w+)\s+(?:for|at)\b"
    r"|\b(?:get|have|buy)\s+(?:it|this|that)\s+(?:for|at)\b"
    r"|\bthe\s+(?:absolute\s+|very\s+)?(?:most|max(?:imum)?|highest|best)\b(?:\s+\w+){0,4}?\s+is\b"
    r"|\bput\s+me\s+down\s+(?:for|at)\b|\bgets\s+you\b|(?:^|[.!?,;]\s*)(?:just\s+|please\s+)?take\b"
    r"|\bwhat\s+(?:would|do)\s+you\s+say\s+to\b|\bhow\s+(?:does|would)\b|\bhow's\b"
    r"|\b(?:i|we)(?:'d|\s+would|'m|\s+am|'re|\s+are)\s+(?:be\s+)?(?:comfortable|okay|ok|fine|good|happy|all\s+right|alright)\s+(?:at|with)\b"
    r"|\b(?:i|we)(?:'d|\s+would)?\s+feel\s+(?:good|fine|okay|ok|comfortable|better)\s+(?:about|at|with)\b"
    r"|\bi(?:'m|\s+am)\s+(?:more\s+like|closer\s+to|nearer(?:\s+to)?|around|about)\b"
    r"|\b(?:i|we)\s+had\s+in\s+mind\s+(?:is|was)\b"
    r"|\b(?:a\s+)?fair\s+(?:price|number|offer|deal|figure|rent|rate|fee)(?:\s+here)?\s+(?:is|would\s+be)\b"
    r"|\b(?:price|number|figure|rent|rate|fee)\s+should\s+be\b"
    r"|\bmy\s+(?:estimate|quote|price|rate|fee|number|ask|figure|bid|offer)\b(?:\s+\w+){1,5}?\s+(?:is|would\s+be|will\s+be|comes?\s+to)\b"
    r"|\bmeet\s+(?:me|you|in\s+the\s+middle)?\s*at\b"
    r"|\bmy\s+(?:best\s+|final\s+|top\s+|max(?:imum)?\s+|last\s+|first\s+|opening\s+|counter\s*)?"
    r"(?:offer|price|number|bid|budget|ask|rate|fee|quote|figure|limit|counter)\b"
    r"|\boffer(?:ing)?\b|\bi\s+was\s+thinking\b|\bi'm\s+(?:at|thinking)\b|\bi\s+am\s+(?:at|thinking)\b"
    r"|\blet's\s+(?:say|do|call\s+it|make\s+it|settle)\b|\bcall\s+it\b|\bmake\s+it\b"
    r"|\bdeal\s+at\b|\bdone\s+at\b|\bsettle\s+(?:at|on|for)\b|\bpropos(?:e|ing)\b|\bcounter(?:ing)?\b"
    r"|\bgo\s+as\s+(?:high|low)\s+as\b|\b(?:tops?|max(?:es)?|caps?)\s+out\s+at\b|\bbudget\s+(?:is|of)\b"
    # "I'd say 13,900", "I think 13,800": the speaker's own figure, as an opinion.
    r"|\bi(?:'d|\s+would)?\s+(?:say|think|guess|figure|reckon)\b"
    # "Could you bring your price down to 13,800?", "drop it to 13,800".
    r"|\b(?:bring|get|drop|lower|cut|knock|take|move|come|go)\b(?:\s+\w+){0,3}?\s+down\s+to\b"
    r"|\b(?:bring|get|raise|bump|move|come|go)\b(?:\s+\w+){0,3}?\s+up\s+to\b"
    r"|\b(?:drop|lower|cut|reduce|raise|increase|bump)\b(?:\s+\w+){0,3}?\s+to\b"
    r"|\blet\s+(?:it|her|him|this|that|the\s+\w+)\s+go\s+(?:for|at)\b"
    r")" + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
_NOT = (
    r"(?:not|never|won't|can't|cannot|can\s+not|couldn't|wouldn't|don't|doesn't|didn't|ain't|"
    r"no\s+way|refuse\s+to|refusing\s+to)"
)
_PAY_VERB = (
    r"(?:pay|paying|give|giving|do|doing|spend|spending|accept|accepting|take|taking|go|going|"
    r"agree\s+to|agreeing\s+to|sign\s+(?:at|for)|signing\s+(?:at|for)|offer|offering|charge|charging)"
)
# "I can't go above 14,000", "I'm not paying more than 14,000": a ceiling (or,
# for someone being paid, a floor) is an offer at that figure.
_CAP_BEFORE = re.compile(
    r"(?:\b" + _NOT + r"\b(?:\s+\w+){0,3}?\s+" + _PAY_VERB + r"\s+"
    r"(?:any\s+|a\s+penny\s+|a\s+cent\s+|a\s+dollar\s+)?"
    # "No more than 14,200", "Not a penny over 14,000": the same with no verb.
    r"|(?:^|[.!?,;]\s*)(?:no|not|nothing)\s+(?:a\s+penny\s+|a\s+cent\s+|a\s+dollar\s+)?)"
    r"(?:above|over|higher\s+than|more\s+than|past|beyond|below|under|lower\s+than|less\s+than)"
    + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# "I'm not paying 15,000": a figure being turned down, not put forward.
_REFUSE_BEFORE = re.compile(
    r"\b" + _NOT + r"\b(?:\s+\w+){0,3}?\s+" + _PAY_VERB + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# Words that make the figure after them somebody else's: a listing, the
# market, or the character's own price being quoted back.
_CITE_BEFORE = re.compile(
    r"(?:"
    r"\blist(?:s|ed|ing|ings)?\b(?:\s+\w+){0,3}?|\bgoing\s+for\b|\bgo(?:es)?\s+for\b|\bsell(?:s|ing)?\s+for\b"
    r"|\bsold\s+for\b|\bpriced\s+at\b|\basking(?:\s+price)?\b"
    r"|\byou(?:'re|\s+are|\s+were)?\s+(?:asking|at|quoting|offering|saying|charging|proposing)\b"
    r"|\byou\s+(?:said|quoted|offered|mentioned|proposed|want|wanted)\b"
    # "You sold one for 14,200 last month", "you had it listed at 14,200".
    r"|\byou\s+(?:sold|listed|advertised|priced|posted|had|let)\b(?:\s+\w+){0,4}?\s+(?:for|at)\b"
    r"|\byour\s+(?:price|number|offer|quote|counter|figure|proposal|increase)\b"
    r"|\bsticker(?:\s+price)?\b|\bcomps?\b|\bcomparable\w*\b(?:\s+\w+){0,4}?|\bmarket(?:\s+value|\s+rate|\s+price)?\b"
    r"|\bworth\b|\bbook\s+value\b|\bbetween\b|\brange\b|\belsewhere\b|\bonline\b"
    r"|\bsaw\b(?:\s+\w+){0,5}?|\bfound\b(?:\s+\w+){0,5}?|\bpaid\b|\bcurrently\b|\bright\s+now\b"
    r"|\bcurrent\s+(?:rent|rate|price|salary|pay)\b|\brent\s+is\b|\bcontract\s+(?:is|was|says)\b"
    r"|\boriginal(?:ly)?\b|\bused\s+to\b"
    r")" + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# A range carries the reading of its first figure to its second.
_RANGE_JOIN = re.compile(r"^\s*(?:to|and|through|or|-|–|—)\s*\$?\s*$", re.IGNORECASE)
# What a figure can follow and still lead what is said: "Okay, so 14,200 then".
_LEADS = re.compile(
    r"^(?:\W*(?:so|then|and|well|ok|okay|look|listen|honestly|frankly|realistically|actually|really"
    r"|i\s+mean|you\s+know|you\s+know\s+what|see|hey|now|right|alright|all\s+right|yeah|yes|no|fine|sure|anyway"
    r"|basically|say|maybe|just|um|uh|hmm|oh|therefore|final\s+(?:answer|offer|number)|last\s+(?:offer|number)"
    r"|best\s+offer|bottom\s+line|tops|max|(?:like|as)\s+i\s+said|again|still|same\s+as\s+before"
    r"|to\s+me|for\s+me|personally|in\s+my\s+(?:opinion|view|book|mind)|if\s+you\s+ask\s+me|at\s+most|at\s+best)\b)*\W*$",
    re.IGNORECASE,
)
# A figure the speaker concludes from what they have just said: "comps are
# 13,500 to 14,200, so 13,800", "given the comps, 13,800". It is theirs even
# though the line is about the market too.
_CONCLUDES = re.compile(
    r"\b(?:so|then|therefore)\W*$"
    r"|^\W*(?:(?:so|and|but|well|okay|ok|fine|alright|all\s+right|yes|yeah|look|listen|honestly|then)[,\s]+)*"
    r"(?:given|based\s+on|considering|with|after|because\s+of"
    r"|in\s+light\s+of|seeing(?:\s+as)?|knowing|since)\b[^.?!;]*,\s*$",
    re.IGNORECASE,
)
# ...and what may come after it: nothing, a tag ("cash", "out the door",
# "then"), or a clause of its own ("and you fix the chip", "if you throw in
# the mats"). A statement about the figure ("was the price last week", "is
# the average") is not among them.
_OFFER_TAIL = re.compile(
    r"^(?:\s*,?\s*(?:dollars?|bucks|usd|even|flat|firm|total|all\s+in|all-in|cash|today|tonight|now|right\s+now"
    r"|out\s+the\s+door|otd|a\s+month|per\s+month|monthly|then|please|max|maximum|tops|final|okay|ok"
    r"|it\s+is)\b)*"
    r"\s*(?:$|[.!?;,:—–-]|(?:and|if|with|plus|but|or|when|once|provided|as\s+long\s+as|on\s+an?"
    r"|for\s+(?!(?:the\s+)?one\b|an?\b|another\b|theirs\b|his\b|hers\b)"
    r"|take\s+it|that's\s+it|how's\s+that|how\s+about\s+(?:it|that))\b)",
    re.IGNORECASE,
)
# "13,500, 13,900 and 14,200", "one for 13,500 and another for 13,300": the
# next figure of a list of somebody else's figures is one of them too.
_LIST_COMMA = re.compile(r"^\s*,\s*\$?\s*$")
_LIST_JOIN = re.compile(
    r"^\s*,?\s*(?:and|or)\s+(?:(?:the\s+|an?\s+)?(?:one|other|others|another|second|third|rest|next)\s+)?"
    r"(?:(?:is|was|are|were)\s+)?(?:(?:for|at|around|about)\s+)?\$?\s*$",
    re.IGNORECASE,
)

# A figure is also somebody else's when the words leading up to it say so
# without standing next to it. First, the words that are only ever about what
# others ask or pay: "comps are 13,500 to 14,200", "the going rate for these
# is 14,200", "the dealer across town quoted me 13,600".
_MARKET_WORD = re.compile(
    r"\b(?:comparables?|comps?|similar|market|going\s+rate|average|typical(?:ly)?|usually|normally"
    r"|standard|industry|blue\s*book|book\s+value|kbb|kelley|edmunds|listings?|listed|advertised"
    r"|elsewhere|(?:every|any)where\s+else|online|website|internet|printouts?|screenshots?|competitors?|marketplace"
    r"|agenc(?:y|ies)"
    r"|(?<!my\s)(?<!our\s)range|(?:down|up)\s+the\s+(?:road|street)|across\s+town|next\s+door"
    r"|carmax|carvana|craigslist|autotrader|cargurus|truecar|zillow|trulia"
    r"|(?:at|on|from)\s+(?!(?:your|this|my|our)\b)(?:the\s+|that\s+|a\s+)?(?:[a-z]+\s+){0,2}?"
    r"(?:dealer|dealership|place|lot|store|shop|site|complex)"
    r"|(?:every(?:one|body)|any(?:one|body)|no(?:\s+one|body))\s+else|others"
    r"|other\s+(?!hand\b|day\b|than\b|thing\b|words\b|side\b|way\b)[a-z]+|another\s+(?!thing\b|way\b)[a-z]+"
    r"|(?:competing|better|his|her|their)\s+(?:offer|quote|bid|price|number|ask|listing|rate|fee|rent)s?"
    r"|(?:offer|quote|bid)s?\s+from"
    r"|(?:was|were|been|got|getting)\s+(?:quoted|offered|told)"
    r"|(?:have|get|buy|find|pick\s+up|grab)\s+(?!this\b)(?:(?:the|an?|that)\s+)?(?:[a-z']+\s+){0,2}?(?:one|ones)"
    r"|(?:find|get|buy)\s+(?:these|those)"
    r"|(?:quoted|told|offered|charged|sold|showed|gave)\s+(?:me|us)"
    r"|there(?:'s|\s+is|\s+are|\s+was|\s+were)\s+(?:one|another|an?|two|three|four|five|several|plenty|some|others|lots|many)"
    r")\b",
    re.IGNORECASE,
)
# How the speaker came to know a figure: "I've seen these for 13,500".
_FOUND_OUT = re.compile(
    r"\b(?:saw|seen|found|noticed|spotted|read|heard|checked|looked|googled|searched|researched"
    r"|pulled\s+up|came\s+across|dug\s+up|turned\s+up|showing|seeing)\b",
    re.IGNORECASE,
)
# What the speaker paid or was paid before: "I bought the same car for 14,300
# two years ago", "I got mine for 13,900". A report of the past offers nothing.
_REPORT = re.compile(
    r"\b(?:i|we)\s+(?:(?:just|only|already|once|actually|recently|originally|even)\s+)?"
    r"(?:paid|bought|sold|spent|leased|rented|purchased|financed|traded)\b"
    r"|\b(?:i|we)\s+got\s+(?:an?|the|my|one|it|mine|ours|this|that)\b"
    r"|\b(?:cost|ran|set)\s+(?:me|us)\b",
    re.IGNORECASE,
)
# Where a new phrase starts, short of a new clause: what was said before it is
# not said of the figure after it. "Given the comps, 13,800", "the tires are
# shot so 13,400", "the brakes are soft and 13,400 seems right".
_PHRASE_BREAK = re.compile(r"[,:]|\b(?:so|then|and)\b", re.IGNORECASE)
_LEAD_IN = re.compile(
    r"^(?:\W*(?:but|well|ok|okay|look|listen|honestly|frankly|realistically|actually|really|i\s+mean"
    r"|you\s+know|see|hey|now|right|alright|all\s+right|yeah|yes|no|plus|also|because|since|if|when"
    r"|while|though|although|maybe|perhaps|still|just|oh|um|uh|hmm|sorry|fine|sure|anyway|basically"
    r"|obviously|clearly|come\s+on)\b)*\W*",
    re.IGNORECASE,
)
# The verbs that say a figure of something: "is", "sells for", "quoted".
_SAID_OF = re.compile(
    r"(?:'s|'re)(?![a-z])|\b(?:is|are|was|were|be|been|has|have|had|says?|said|shows?|showed|lists?"
    r"|sells?|sold|go(?:es)?|went|runs?|ran|tops?|starts?|started|costs?|rents?|rented|leases?|leased"
    r"|pays?|paid|bought|buys?|quote[sd]?|offer(?:s|ed)|charge[sd]?|gets?|got|asks?|asked|asking"
    r"|wants?|wanted|averages?|averaged|comes?|came|sits?|hovers?|books?|values?|valued|appraise[sd]?"
    r"|priced|advertise[sd]?|post(?:s|ed)?|gave|gives?|took|takes?|told|tells?|puts?"
    r"|suggest(?:s|ed)?|estimate[sd]?|report(?:s|ed)?|indicate[sd]?|recommend(?:s|ed)?"
    r"|thinks?|thought|believes?|reckons?|figures?)\b",
    re.IGNORECASE,
)
_WORD = re.compile(r"[a-z]+(?:'[a-z]+)?")
# Words between a subject and its verb, and after a verb before its subject.
_PASSED_OVER = frozenset(
    "only just all both each still really actually probably already now always never often mostly "
    "easily should would could can will might may must does do did to not also even today tonight "
    "tomorrow the a an".split()
)
# Subjects that leave a figure the speaker's own: the speaker, the listener
# asked to act, a bare "it" or "that", and the deal itself.
_OWN_SUBJECT = frozenset("i we you it that this what which how who let me us".split())
_OWN_NOUN = frozenset(
    "price number figure offer deal bid budget limit dollar answer total max maximum ceiling cap top "
    "best most highest line point amount cash check money rent fee rate salary pay raise".split()
)
_ASKS = frozenset("why how when where who".split())
# Verbs a subject can stand behind: "what it takes is", "all I've got is".
_VERB_CHAIN = frozenset(
    "is are was were be been has have had got gets get takes took comes came goes went says said".split()
)
_THEIRS = frozenset("their his her theirs yours".split())
_SPEAKER = frozenset("i we".split())


def _third_party(part: str) -> bool:
    """Whether ``part`` ends in a statement about somebody or something else.

    "KBB says", "Carvana has the same car for", "they were", "my brother
    bought his for": the verb nearest the figure has a subject that is not
    the speaker, the listener, a bare "it" or the deal itself.
    """
    part = _LEAD_IN.sub("", part, count=1)
    verb = None
    for match in _SAID_OF.finditer(part):
        verb = match
    if verb is None:
        return False
    raw = _WORD.findall(part[:verb.start()].lower())
    while raw and (raw[-1] in _PASSED_OVER or raw[-1] in _VERB_CHAIN):
        raw.pop()
    words = [word.split("'")[0] for word in raw]
    if not words or words[-1] in _ASKS:
        # "Why is yours more than", "Is the blue one": the subject comes
        # after the verb.
        after = [word.split("'")[0] for word in _WORD.findall(part[verb.end():].lower())]
        after = [word for word in after if word not in _PASSED_OVER]
        return bool(after) and not any(
            word in _OWN_SUBJECT or word in _OWN_NOUN for word in after
        ) or bool(after) and after[0] in _THEIRS
    head = words[-1]
    if len(words) == 1 and head in ("there", "here"):
        return False
    if len(words) >= 2 and words[-2] == "this":
        # "This one is", "this car is": the thing being bargained over.
        return False
    if head in _OWN_NOUN:
        # "The price is" is the deal; "Carvana's price is", "their price is" are not.
        return len(raw) >= 2 and (raw[-2].endswith("'s") or words[-2] in _THEIRS)
    if head in _OWN_SUBJECT:
        return False
    # "All I've got is", "the number I had in mind was": still the speaker's.
    return not any(word in _SPEAKER for word in words[-4:])


def _said_of_others(before: str, paying: bool) -> bool:
    """Whether the words leading up to a figure make it somebody else's.

    Read over the phrase the figure stands in: the words after the last
    comma, "so", "then" or "and". ``paying`` is whether the player is the one
    who pays. Somebody paying says a figure of other things ("the one in
    Springfield is 13,650"), and it is theirs. Somebody being paid says it of
    their own work ("the three pages are fifteen hundred"), and it is an ask:
    for them only the words of the market count.
    """
    phrase = _PHRASE_BREAK.split(before)[-1]
    if _MARKET_WORD.search(phrase) or _REPORT.search(phrase):
        return True
    tail = phrase
    for match in re.finditer(r"\b(?:i|we)\b", phrase, re.IGNORECASE):
        tail = phrase[match.end():]
    if _FOUND_OUT.search(tail):
        return True
    return paying and _third_party(phrase)


def _own_words(before: str) -> bool:
    """Whether the phrase a figure stands in is the speaker talking of themselves."""
    phrase = _PHRASE_BREAK.split(before)[-1]
    return bool(re.search(r"\b(?:i|we|my|our)\b", phrase, re.IGNORECASE)) and not _MARKET_WORD.search(phrase)


# Words after a figure both sides already know that make it the fact being
# cited: "14,200 is the top of the market", "the 13,500 to 14,200 range".
_CITE_AFTER = re.compile(
    r"^\s*,?\s*(?:(?:(?:that|which|it)(?:'s|\s+is|\s+was)|is|was|are|were|be|'s|would\s+be|seems?|looks?|sounds?)\s+)?"
    r"(?:(?:not|still|right|about|roughly|around|just|pretty\s+much|basically|well)\s+)*"
    r"(?:the|what|where|within|inside|in|at|on|near|close\s+to|on\s+par\s+with|in\s+line\s+with|like)\b"
    r"[^.!?;,]{0,60}?\b(?:market|comps?|comparables?|range|going\s+rate|blue\s*book|book\s+value|kbb"
    r"|listings?|others?|elsewhere|everyone\s+else|average|typical|go(?:es)?\s+for"
    r"|sell(?:s|ing)?\s+for|sold\s+for|list(?:s|ed)?\s+(?:at|for)|site|website|sticker|window|ad|advert)\b",
    re.IGNORECASE,
)
_RANGE_AFTER = re.compile(r"^\s*(?:price\s+|market\s+)?(?:range|bracket|band)\b", re.IGNORECASE)
# Words after any figure that put it somewhere else, or in somebody else's
# mouth: "13,700 at the other place", "13,600 is what the one in Dayton costs".
_PLACE = (
    r"(?:(?:over\s+|down\s+)?(?:at|on|from)\s+(?:the\s+|that\s+|an?\s+)?"
    r"(?:other|another|different|carmax|carvana|craigslist|autotrader|cargurus|truecar|zillow|trulia"
    # "At that place", "at a dealer". Not "at your dealership", "at this place": that is here.
    r"|(?!(?:the|your|this|my|our)\b)[a-z]+\s+(?:dealer|dealership|place|lot|store|shop)"
    r"|(?:any\s+|most\s+|some\s+)?(?:agency|agencies|studios?))\b"
    r"|online\b|elsewhere\b|(?:every|any|some)where\s+else\b|(?:down|up)\s+the\s+(?:road|street)\b|across\s+town\b"
    r"|next\s+door\b|over\s+there\b"
    # "13,700 in Springfield", and not "13,700 in March".
    r"|(?:over\s+)?in\s+(?-i:(?!January|February|March|April|May|June|July|August|September|October|November"
    r"|December|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|Cash|Total|Full|Hand)[A-Z][a-z]+))"
)
# The same after words of offer: "I'd pay 13,700 at Carvana", "I can get it
# for 13,700 online". What somebody would pay somewhere else is a citation.
_PLACE_AFTER = re.compile(r"^\s*,?\s*" + _PLACE, re.IGNORECASE)
# ...and before them: "at that dealership I'd pay 13,700", "online I could
# get it for 13,700". (The words read stop at a "but", which starts the
# speaker's own figure: "at Carvana it's less, but I'd pay 14,200".)
_PLACE_BEFORE = re.compile(r"\b" + _PLACE, re.IGNORECASE)
# Words of offer about something this is not: "I'd pay 14,200 if it had lower
# miles", "I'd do 14,200 for a newer one", "I need 14,200 for my trade". A
# figure for another car, or this one in another state, is no offer for it.
_OTHERWISE_AFTER = re.compile(
    r"^\s*,?\s*(?:(?:but\s+)?(?:only\s+)?if\s+(?:it|this|that|they|these|those|there|the\s+\w+)\s+"
    r"(?:had|were|was|wasn't|weren't|didn't|hadn't|came|ran|looked)\b"
    r"|(?:but\s+)?(?:only\s+)?if\s+you\s+(?:were|weren't)\b"
    r"|for\s+(?:an?|the)\s+(?:newer|older|different|better|nicer|cleaner|bigger|smaller|lower[-\s]mileage|(?:19|20)\d\d)\b"
    r"|for\s+(?:one|something)\s+(?:with|that|in|like)\b"
    r"|for\s+(?:my|our|his|her|their)\s+(?:trade|old|other|current)\b"
    # "How about the 14,200 one at Carvana?": the figure is a label.
    r"|(?:one|ones)\b)",
    re.IGNORECASE,
)
_ELSEWHERE_AFTER = re.compile(
    r"^\s*(?:" + _PLACE +
    r"|(?:is|was|'s)\s+(?:what|how\s+much)\s+(?!(?:i|we|you|it|this|that)\b)"
    # "14,300, according to Kelley", "14,300, that's what Carvana wants",
    # "14,300? That's what I saw online", "14,300 for the one across town".
    r"|,?\s*according\s+to\b"
    r"|[,?.!]?\s*(?:that's|that\s+is|that\s+was|which\s+is|which\s+was)\s+what\s+"
    r"(?!(?:i|we)(?:'ll|'d|'m|'re|\s+can|\s+will|\s+would|\s+could|\s+am|\s+are|\s+want|\s+have|\s+had)\b"
    r"|it(?:'s|\s+is)\s+worth\b)"
    r"|for\s+(?:(?:the|that)\s+one|one|an?\s+(?:similar|identical|comparable)|another)\b"
    r"|(?:is|was|'s)\s+(?:about\s+|roughly\s+)?(?:the\s+)?(?:average|going\s+rate|market|norm|standard|typical)\b)",
    re.IGNORECASE,
)
# A figure that is so much for each of something: "500 a page", "250 an
# hour", "five hundred each". A rate is not the sum being bargained over,
# unless that sum is itself so much a month or an hour.
_UNITS = (
    r"page|hour|hr|day|week|month|mo|year|yr|night|unit|item|piece|session|word|post|seat|head|person"
    r"|tire|wheel|visit|class|lesson|screen|round|revision|copy|license|user|trip|mile|pop"
)
_PER_UNIT_AFTER = re.compile(
    r"^\s*(?:dollars?\s+|bucks\s+)?(?:(?:an?|per|every)\s+(?P<unit>" + _UNITS + r")\b(?!\s+ago\b)"
    r"|/\s*(?P<slash>" + _UNITS + r")\b|(?P<each>each|apiece)\b)",
    re.IGNORECASE,
)
_PER_UNIT_BEFORE = re.compile(
    r"\b(?:each|every|per|one|a\s+single)\s+(?:" + _UNITS + r")\s+(?:is|runs|costs|comes\s+to|would\s+be|will\s+be)\b"
    + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
_OWN_PERIOD = {"usd_per_month": ("month", "mo"), "usd_per_hour": ("hour", "hr")}


def _is_rate(neg: Negotiation, before: str, after: str) -> bool:
    """Whether a figure is so much for each of something other than the negotiation's own period."""
    own = _OWN_PERIOD.get(neg.unit, ())
    match = _PER_UNIT_AFTER.match(after)
    if match is not None:
        unit = (match.group("unit") or match.group("slash") or "").lower()
        return unit not in own
    return bool(_PER_UNIT_BEFORE.search(before))


# The speaker committing to something at a figure that comes later in the
# clause: "let's do all three before launch at fifteen hundred", "I can have
# a cheque here this afternoon for 14,000".
_COMMITS_BEFORE = re.compile(
    r"\b(?:i(?:'ll|'d|\s+can|\s+could|\s+will|\s+would)|let's|we\s+(?:can|could))\s+"
    r"(?:(?:just|still|happily|gladly|definitely|absolutely|easily|probably)\s+)?"
    # Doing the deal, or the work. Not "get", "find", "sell", "lease": "I can
    # get the same thing for 14,200" is about somewhere else.
    r"(?:do|commit|build|deliver|finish|complete|add|include|handle|sign|close|settle|wrap|take|write|ship|knock"
    r"|turn|start|buy\s+(?:it|this|that|the\s+car|your\s+car)"
    r"|have\s+(?:it|them|this|that|everything|all(?:\s+\w+)?|the\s+\w+)\s+(?:done|ready|built|finished|live)"
    r"|get\s+(?:it|them|this|that|everything|all(?:\s+\w+)?|the\s+\w+)\s+(?:all\s+)?(?:done|built|finished|live|shipped))\b"
    r"[^.?!;,]*\b(?:at|for)" + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# A percentage's unit is part of the figure: what is said of "8 percent"
# comes after the word.
_PERCENT_UNIT = re.compile(r"^\s*(?:%|percent\b|per\s+cent\b|pct\b)", re.IGNORECASE)
# A figure that is a change to the one on the table ("another 300 off") is
# read without the words that make it one: what is said of it comes before
# "another" and after "off".
_CHANGE_WORD = re.compile(r"\b(?:another|an\s+extra|a\s+further|extra)\s*$", re.IGNORECASE)
_CHANGE_TAIL = re.compile(
    r"^\s*(?:dollars?\s+|bucks?\s+)?"
    r"(?:(?:more|extra|further)\s+(?:off|down)|off|less|lower|cheaper|more|higher|extra)\b",
    re.IGNORECASE,
)
# Whose figure a change moves. Toward the speaker's own side ("500 off" from
# a buyer) it is asked of the listener, from the listener's figure. Toward
# the listener's ("I can go 500 more") it is the speaker's own move, from
# the offer they last made. "Another 500" gives no direction, and from
# somebody paying it is their own move when they say it of themselves: "I
# can do another 500", "another 200 from me".
# A question asked to turn a figure down, in the speaker's own words of
# offer: "why would I pay 14,200?", "you think I'd pay 14,200?", "do I look
# like I'd pay 14,200?". Read as an offer, it would close a deal on the
# character's own price. "Why don't we say 14,200?", "could I do 14,200?" and
# "do you think you could do 14,200?" propose it, and are not here.
_SOMEBODY = r"(?:i|we|anyone|anybody|someone|somebody|a\s+person)"
_REALLY = r"(?:(?:really|actually|honestly|seriously|ever|possibly)\s+)?"
_RHETORICAL_BEFORE = re.compile(
    r"\b(?:"
    r"why\s+(?:on\s+earth\s+|in\s+the\s+world\s+|the\s+hell\s+)?(?:would|should|do|did|will|must)\s+" + _SOMEBODY
    + r"|how\s+(?:can|could|do|would|should)\s+(?:" + _SOMEBODY + r"|you\s+(?:ask|expect|justify|charge|want))"
    r"|how\s+(?:am|are)\s+(?:i|we)\s+(?:supposed|going|meant)"
    r"|who(?:'s|\s+is|\s+would|\s+will|\s+in\s+(?:their|his|her)\s+right\s+mind)"
    r"|what\s+makes\s+you\s+think|do\s+(?:i|we)\s+look\s+like"
    r"|you\s+" + _REALLY + r"(?:think|expect|believe|imagine|figure)\s+(?:that\s+)?"
    r"(?:i'd|i'll|i'm|we'd|we'll|we're|(?:i|we)\s+(?:would|will|am|are|should|must|have\s+to|want\s+to))"
    r"|(?:want|wants|expect|expects|asking|telling)\s+(?:me|us)\s+to"
    r"|(?:am\s+i|are\s+we|i'm|we're|i\s+am|we\s+are)\s+" + _REALLY + r"(?:supposed|expected|meant)\s+to"
    r"|(?:should|would)\s+(?:i|we)\s+" + _REALLY + r"(?:pay|give|offer|spend|accept|take|do|go)"
    r")\b[^.!?;]*$",
    re.IGNORECASE,
)
# From somebody paying, "would you pay 14,200 for this?" asks the same.
_RHETORICAL_PAYING = re.compile(r"\bwould\s+you\s+" + _REALLY + r"(?:pay|give|spend)\b[^.!?;]*$", re.IGNORECASE)
# An offer told of and not made: said to somebody else, meant once and no
# longer, or nearly made. "I told my wife I'd pay 14,200", "I was going to
# offer 14,200", "I was thinking 14,200 before I saw the tires". The figure
# comes up, and the character asks. A wish offers nothing at all. "Like I
# said, 14,200" says it now: the comma ends what was said before. And "what
# if I said 14,200?" proposes it.
_TOLD_BEFORE = re.compile(
    r"(?<!if\s)\b(?:i|we)\s+(?:(?:already|just|even|once|also)\s+)?"
    r"(?:told|said|promised|texted|emailed|wrote|mentioned|warned|assured)\b(?![^,]*,)"
    r"|\b(?:i|we)\s+(?:was|were)\s+(?:going\s+to|gonna|about\s+to|planning\s+(?:to|on)|hoping\s+to"
    r"|expecting\s+to|ready\s+to|prepared\s+to|willing\s+to|all\s+set\s+to)\b"
    r"|\b(?:i|we)\s+(?:almost|nearly)\b"
    r"|\b(?:i|we)(?:\s+(?:would|could|might)\s+have|\s+would've|'d\s+have|'d've)\b",
    re.IGNORECASE,
)
_NO_LONGER_AFTER = re.compile(
    r"^[^.!?;]{0,30}?\b(?:(?:before|until|till)\s+(?:i|we|you|he|she|they|it"
    r"|the\s+(?:test\s+drive|inspection|report|carfax|appraisal|mechanic|walk-?through))"
    r"|back\s+then|originally|at\s+first|initially)\b",
    re.IGNORECASE,
)
_WISHED_BEFORE = re.compile(r"\b(?:i|we)\s+(?:only\s+|really\s+)?wish\b|\bif\s+only\b", re.IGNORECASE)
_MOVED_THING = r"(?:\s+(?:it|that|this|the\s+\w+|my\s+\w+))?"
_OWN_MOVE_BEFORE = re.compile(
    r"\b(?:i|we)(?:'ll|'d|'m|\s+can|\s+could|\s+will|\s+would|\s+might|\s+am|\s+are)?\s+"
    r"(?:(?:just|maybe|probably|even|only|still|also|happily|gladly|able\s+to|willing\s+to|prepared\s+to"
    r"|happy\s+to|going\s+to|gonna|go\s+ahead\s+and)\s+)*"
    r"(?:do|go|pay|give(?:\s+you)?|offer(?:\s+you)?|add|throw\s+in|put\s+in|chip\s+in|kick\s+in|stretch"
    r"|manage|find|spend|come\s+(?:up|down)|go\s+(?:up|down)|move(?:\s+(?:up|down))?"
    r"|(?:bump|raise|increase|lower|reduce|drop)" + _MOVED_THING + r"(?:\s+(?:up|down))?"
    r"|(?:knock|shave|take|cut)" + _MOVED_THING + r"(?:\s+(?:off|down))?"
    r"|bring" + _MOVED_THING + r"\s+(?:up|down))"
    r"(?:\s+by)?\s*$",
    re.IGNORECASE,
)
_OWN_MOVE_AFTER = re.compile(
    r"^\s*(?:dollars?\s+|bucks?\s+)?(?:(?:a|per|each)\s+month\s+|monthly\s+)?"
    r"(?:from\s+me|on\s+my\s+(?:end|side|part))\b",
    re.IGNORECASE,
)
_HANGS_ON = re.compile(
    r"\b(?:if|unless|until|once|when|whether|before|after|provided|assuming|suppose|supposing)\b", re.IGNORECASE
)
_ASKED_OF_SELF = re.compile(
    # "Should I add 500?", "why would I pay another 500?", "you want me to add 500?"
    r"\b(?:(?:should|shall|must|do|did|does|would|could|can|will|might)"
    r"|(?:want|wants|wanted|expect|expects|expected|need|needs|like|asking|asked|told|tell|telling)"
    r"\s+(?:me|us)\s+to)\s+$",
    re.IGNORECASE,
)
# A change asked of the listener, whatever the verb: "can you do another
# 300?", "you'd have to", "if you".
_ASKS_YOU = re.compile(
    r"\b(?:(?:can|could|would|will|won't|couldn't|can't)\s+you|you(?:'d|'ll)?\s+(?:need\s+to|have\s+to|should"
    r"|could|can|gotta|got\s+to|would\s+have\s+to|will\s+have\s+to)|(?:if|unless)\s+you)\b",
    re.IGNORECASE,
)
# ...or by what the speaker will do for it: "another 300 and I'll sign".
_FOR_A_DEAL_AFTER = re.compile(
    r"^\s*(?:dollars?\s+|bucks?\s+)?,?\s*and\s+(?:then\s+)?(?:i(?:'ll|'m|\s+will|\s+am|\s+can)\b"
    r"|we(?:'ve|\s+have)?\s+(?:got\s+)?a\s+deal|we(?:'re|\s+are)\s+(?:done|good|set)"
    r"|you(?:'ve|\s+have)?\s+(?:got\s+)?(?:a|yourself\s+a)\s+deal|it's\s+a\s+deal)",
    re.IGNORECASE,
)
# "Another 2 percent": that much on top of a percentage already said, and no level of its own.
_ANOTHER_BEFORE = re.compile(r"\b(?:another|a\s+further)\s*$", re.IGNORECASE)
# A change asked for: "knock 500 off", "could you come down another 300?",
# "if you drop it 400". Not one told of: "they knocked 500 off", "Carvana
# would take 500 off for me".
_ASKS_CHANGE = re.compile(
    r"(?:^|[.!?,;:]\s*|\b(?:and|so|then|but)\s+)"
    r"(?:(?:please|just|maybe|okay|ok|well|look|now|then|hey|come\s+on)[,\s]+)*"
    r"(?:(?:(?:can|could|would|will|won't|couldn't|can't)\s+you(?:\s+be\s+(?:able|willing)\s+to)?"
    r"|(?:if|unless|what\s+if|how\s+about(?:\s+if)?|suppose|say|why\s+don't|any\s+chance)\s+you"
    r"(?:'ll|'d|\s+can|\s+could|\s+will|\s+would)?"
    r"|you(?:'d|'ll)?\s+(?:can|could|should|need\s+to|have\s+to|gotta|got\s+to|would\s+have\s+to|will\s+have\s+to)"
    r"|(?:i|we)(?:'d|\s+would)?\s+(?:need|want|like)\s+you\s+to|let's)\s+)?"
    r"(?:(?:just|maybe|please|possibly|at\s+least)\s+)*"
    r"(?:(?:knock|shave|take|cut)(?:\s+(?:it|that|this|the\s+\w+))?(?:\s+(?:off|down))?(?:\s+by)?"
    r"|(?:come|go|bring(?:\s+(?:it|that|this|the\s+\w+))?)\s+(?:down|up)(?:\s+by)?"
    r"|(?:drop|add|bump|raise)(?:\s+(?:it|that|this|the\s+\w+))?(?:\s+up)?(?:\s+by)?)\s*$",
    re.IGNORECASE,
)
# A change measured against something else, or spent on something: "500 over
# my budget", "400 more than the one down the road", "another 400 in tires".
_CHANGE_OF_ELSE = re.compile(
    r"^\s*(?:dollars?\s+|bucks?\s+)?(?:(?:more|less|higher|lower|cheaper)\s+than\b|(?:over|under|above|below)\b"
    r"|(?:in|on|worth\s+of)\s+(?!top\b|it\b|this\b|that\b)[a-z])",
    re.IGNORECASE,
)
# "Let me get it for 13,800", "could I have it for 13,800": asked for. With
# "I can get it for 13,800" the same words are about somewhere else.
_GET_CUE = re.compile(r"^\s*(?:get|have|buy)\s+(?:it|this|that)\s+(?:for|at)\b", re.IGNORECASE)
_ASKS_FOR_IT = re.compile(
    r"(?:\blet\s+me|\b(?:can|could|may|might)\s+i|\bi'd|\bi\s+would|\bi'll|\bi\s+will|\bi\s+want\s+to"
    r"|\bi'd\s+like\s+to|\bi\s+would\s+like\s+to|\bif\s+i\s+(?:can|could)"
    r"|\b(?:do|trying|hoping|looking|love|like|want|wanted|need|hoped)\s+to)\s+(?:just\s+)?$",
    re.IGNORECASE,
)
# A figure followed by a statement about it: "14,300 was the price last
# week", "13,800 is what it's worth". After words of opinion ("I think") that
# is a belief about the figure, not an offer of it.
_STATES_AFTER = re.compile(
    r"^\s*,?\s*(?:is|was|were|are|'s|would\s+be|used\s+to\s+be|has\s+been|had\s+been)\b", re.IGNORECASE
)
_OPINION_CUE = re.compile(r"^\s*i(?:'d|\s+would)?\s+(?:say|think|guess|figure|reckon)\b", re.IGNORECASE)
# ...and words before one that set something against it: "more than the
# 14,200 the others top out at". With a "not" it is a ceiling of the
# speaker's own ("no more than 14,200") and stays theirs.
_SET_AGAINST = re.compile(
    r"\b(?:than|above|below|over|under|past|beyond|versus|vs\.?|compared\s+(?:to|with)|against)"
    r"\s+(?:the\s+|that\s+|those\s+)?\$?\s*$",
    re.IGNORECASE,
)
# Words after a cited figure that make it the speaker's own after all: "KBB
# says 13,800, and that's what I'll pay".
_ADOPT_AFTER = re.compile(
    r"^\s*,?\s*(?:and\s+|so\s+)?(?:that's|that\s+is|which\s+is)\s+(?:"
    r"(?:what|all|where|as\s+(?:high|low|far|much)\s+as)\s+(?:i|we)(?:'ll|'d|'m|\s+will|\s+would|\s+can|\s+could|\s+am)\b"
    r"|(?:my|our)\s+(?:best\s+|final\s+|last\s+|top\s+)?(?:offer|number|price|bid|limit)\b)",
    re.IGNORECASE,
)

# Words after a figure that make it the player's own. First the ones that
# say so of the speaker: "14,300 works for me", "13,800 is my offer",
# "1,500, and I'll send the change order today".
_OWN_AFTER = re.compile(
    r"^\s*,?\s*(?:"
    r"(?:is|that's|that\s+is|would\s+be)\s+(?:my|our)\s+(?:[a-z-]+\s+){0,2}?"
    r"(?:offer|number|price|bid|limit|budget|ceiling|max(?:imum)?|cap)\b"
    r"|(?:is|that's|that\s+is|would\s+be)\s+the\s+(?:best|final|top|max(?:imum)?|last|absolute|only|most|highest)\s+"
    r"(?:that\s+)?(?:i|we)\b"
    r"|is\s+(?:what|all|as\s+(?:high|low|much|far)\s+as)\s+(?:i|we)"
    r"(?:\s+can|'ll|\s+will|'d|\s+would|\s+could|\s+have|'ve|\s+want\s+to|\s+need|\s+go|\s+pay|\s+do"
    r"|'m\s+(?:willing|able|prepared|offering|paying)|\s+am\s+(?:willing|able|prepared|offering|paying))\b"
    r"|and\s+i(?:'ll|\s+will)\s+sign\b"
    r"|is\s+where\s+(?:i|we)\b"
    r"|as\s+(?:my|our)\s+(?:ceiling|limit|max(?:imum)?|cap|top|budget)\b"
    # "13,500 is all it's worth to me", "1,500, which is my standard rate",
    # "1,500, and I'll send the change order today".
    r"|is\s+(?:all|what|the\s+most)\s+(?:it|this|that)(?:\s+\w+)?(?:'s|\s+is)\s+worth\s+to\s+(?:me|us)\b"
    r"|,?\s*which\s+is\s+(?:my|our)\s+(?:[a-z-]+\s+){0,2}?(?:rate|fee|price|quote|estimate|number|offer|ask)\b"
    r"|,?\s*and\s+i(?:'ll|\s+will)\s+(?:send|write|draw|start|get|have|take|pay|wire|bring)\b"
    r"|works\s+for\s+(?:me|us)\b"
    r"|or\s+(?:i|we)\s+walk\b"
    r")",
    re.IGNORECASE,
)
# "I have 14,300 ready", "I only brought 14,300 with me", "I had 14,300 in
# mind": the speaker's own when they are the one who has it.
_HAVE_AFTER = re.compile(
    r"^\s*,?\s*(?:ready\b|to\s+spend\b|in\s+hand\b|on\s+me\b|with\s+me\b|in\s+mind\b|(?:in\s+)?cash\b)",
    re.IGNORECASE,
)
_HAVE_BEFORE = re.compile(
    r"\b(?:i|we)(?:'ve|'d)?\s+(?:(?:only|just|already|actually|really|still)\s+)*"
    r"(?:have|had|got|brought|saved|set\s+aside|budgeted|came\s+(?:in\s+)?with|walked\s+in\s+with)\b"
    + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# A question put about a figure: "would 13,900 get it done?", "is 13,900 doable?"
_AUX_LEAD = re.compile(
    r"^(?:\W*(?:so|and|but|well|ok|okay|then|look|honestly)\b)*\W*"
    r"(?:would|could|can|will|does|is|did|might|shall|should)\W*$",
    re.IGNORECASE,
)
# Where a new clause is joined on by a word: "the tires are worn and 13,400 seems right".
_JOINED_ON = re.compile(r"\b(?:so|then|and|but)\b", re.IGNORECASE)
# ...and the ones anybody's figure can carry: "14,200 out the door", "14,200
# is fair", "14,200 and you've got a deal". They make a figure the speaker's
# only when it leads what is said and they end it: not "KBB says 14,200 is
# fair", "14,200 cash is what my neighbor paid" or "14,200 works for them".
_WEAK_AFTER = re.compile(
    r"^\s*,?\s*(?:"
    r"(?:is|that's|that\s+is|would\s+be)\s+the\s+(?:best|final|top|max(?:imum)?|last|absolute|only)?\s*"
    r"(?:offer|number|price|bid|limit)\b"
    r"|(?:and|then)\s+(?:we|you)(?:'ve|\s+have)?\s+(?:got\s+)?a\s+deal\b"
    r"|out\s+the\s+door|otd\b|(?:in\s+)?cash\b|today\b"
    r"|(?:(?:is|seems|sounds|feels|looks|would\s+be)\s+)?(?:more\s+than\s+)?(?:fair|reasonable)\b"
    r"|is\s+the\s+(?:most|best|highest)\s+(?:this|that|it)\b"
    r"|(?:would\s+)?(?:gets?\s+it\s+done|do(?:es)?\s+it|seals?\s+(?:it|the\s+deal)|closes?\s+(?:it|the\s+deal))\b"
    r"|(?:would\s+work|doable|possible|okay|ok)\b|and\s+we\s+shake\b"
    # "14,300 works", "14,300 sounds right".
    r"|works\b"
    r"|(?:is|sounds|seems|feels|looks)\s+(?:good|fine|okay|ok|right|doable|workable|acceptable)\b"
    r"|or\s+(?:nothing|no\s+deal)\b|,?\s*take\s+it\s+or\s+leave\s+it\b"
    r"|,?\s*final\s+(?:answer|offer)\b|and\s+not\s+a\s+(?:penny|cent|dollar)\s+more\b"
    r")",
    re.IGNORECASE,
)
# The ones among them that agree to a figure. The character's own price said
# back is taken only with these: "14,600 works", "14,600 is fair". A tag or a
# flat statement after it ("14,600 out the door", "so 14,600 is the price")
# asks about that price as often as it takes it, and speech has no question
# mark to tell the two apart.
_AGREES_AFTER = re.compile(
    r"^\s*,?\s*(?:"
    r"(?:and|then)\s+(?:we|you)(?:'ve|\s+have)?\s+(?:got\s+)?a\s+deal\b"
    r"|(?:(?:is|seems|sounds|feels|looks|would\s+be)\s+)?(?:more\s+than\s+)?(?:fair|reasonable)\b"
    r"|(?:would\s+)?(?:gets?\s+it\s+done|do(?:es)?\s+it|seals?\s+(?:it|the\s+deal)|closes?\s+(?:it|the\s+deal))\b"
    r"|would\s+work\b|and\s+we\s+shake\b|works\b"
    r"|(?:is|sounds|seems|feels|looks)\s+(?:good|fine|okay|ok|right|doable|workable|acceptable)\b"
    r")",
    re.IGNORECASE,
)
# What may follow those words and leave them the end of what is said.
_AFTER_TAIL = re.compile(
    r"^\s*(?:(?:to|for)\s+(?:me|us)\b)?"
    r"(?:\s*,?\s*(?:right|okay|ok|yeah|yes|no|huh|eh|then|please|today|tonight|now|cash|out\s+the\s+door|otd|total"
    r"|all\s+in|firm|flat|even|max|tops|final|i\s+think|i'd\s+say|i\s+guess)\b)*"
    r"\s*(?:$|[.!?;,:—–-]|(?:and|if|but|plus|with|when|once|provided|as\s+long\s+as|so|because|since|given"
    r"|considering|based\s+on)\b"
    r"|for\s+(?:it|this|(?:this|the|that)\s+(?:car|one|place|unit|apartment|work|job|project))\b)",
    re.IGNORECASE,
)
# Any of them, where only whether such words are there matters.
_OFFER_AFTER = re.compile(
    "(?:" + _OWN_AFTER.pattern + "|" + _HAVE_AFTER.pattern + "|" + _WEAK_AFTER.pattern + ")", re.IGNORECASE
)
# The ones that only tag a figure: next to somebody else's figure they are
# part of what is being cited ("Carvana has it for 13,700 today").
_TAG_AFTER = re.compile(r"^\s*,?\s*(?:out\s+the\s+door|otd\b|cash\b|today\b)", re.IGNORECASE)
# ...and words after it that make it a figure being turned down.
_REJECT_AFTER = re.compile(
    r"^\s*,?\s*(?:"
    r"(?:(?!is\b|was\b)[a-z']+\s+){0,3}?"
    r"(?:is|was|seems?|feels?|sounds?|looks?|'s)\s+"
    r"(?:still\s+|just\s+|way\s+|far\s+|a\s+bit\s+|a\s+little\s+|really\s+|simply\s+)*"
    r"(?:too\s+\w+|high|steep|low|a\s+lot|more\s+than(?!\s+(?:fair|reasonable|enough|generous)\b)|less\s+than|above|over|out\s+of|not\b|"
    r"crazy|ridiculous|insane|unreasonable|absurd|a\s+joke|an\s+insult|insulting|nowhere\s+near)"
    r"|(?:isn't|doesn't|won't|wouldn't|can't|is\s+not|does\s+not)\b"
    r"|\?\s*(?:really|seriously|no)\b"
    r")",
    re.IGNORECASE,
)
_SPLIT_DIFFERENCE = re.compile(
    r"\b(?:split\s+the\s+difference|meet\s+(?:me\s+|you\s+)?(?:in\s+the\s+middle|half\s*way|halfway)|go\s+halfway|halve\s+the\s+gap)\b",
    re.IGNORECASE,
)

_PLAYER_ACCEPT = re.compile(
    r"(?:"
    r"\b(?:it's|its|that's|we\s+have|we've\s+got|you\s+have|you've\s+got|you\s+got)\s+(?:yourself\s+)?a\s+deal\b"
    r"(?!\s*-?\s*(?:breaker|killer|i\b|that\b|you\b|we\b|for\b|only\b))"
    r"|\b(?:ok(?:ay)?|fine|alright|all\s+right|yes|yeah|yep|sure|great)[,.!]?\s+(?:deal|sold|done)\b"
    r"|^\s*(?:deal|sold|done\s+deal)\s*[.!]*\s*$"
    r"|\bi(?:'ll|\s+will)\s+take\s+(?:it|that|the\s+deal|your\s+offer)\b"
    r"|\bi\s+accept\b|\blet's\s+(?:do\s+it|do\s+that|shake\s+on\s+it|sign|write\s+it\s+up|do\s+the\s+paperwork)\b"
    r"|\bthat\s+works\s+for\s+me\b|\bworks\s+for\s+me\b|\bi\s+can\s+(?:do|live\s+with|accept|agree\s+to)\s+that\b"
    r"|\bwe\s+have\s+an\s+agreement\b|\bi\s+agree\b|\bagreed\b|\byou're\s+on\b|\bwhere\s+do\s+i\s+sign\b"
    r")",
    re.IGNORECASE,
)
_CONDITION = re.compile(
    r"\b(?:if|unless|only|provided|as\s+long\s+as|once|when|after|but)\b", re.IGNORECASE
)
_NPC_ACCEPT = re.compile(
    r"(?:"
    r"\b(?:it's|that's|we\s+have|we've\s+got|you\s+have|you've\s+got|you\s+got)\s+(?:yourself\s+)?a\s+deal\b"
    r"|(?:^|[.!?]\s+)(?:deal|sold|done)\s*[.!]"
    r"|\bi(?:'ll|\s+will|\s+can)\s+(?:take|accept)\s+(?:it|that|your\s+offer|your\s+number|your\s+price)\b"
    r"|\bi\s+accept\b|\blet's\s+(?:write\s+it\s+up|shake\s+on\s+it|get\s+the\s+paperwork|do\s+the\s+paperwork)\b"
    r"|\bshake\s+on\s+(?:it|that)\b|\bit's\s+yours\b|\byou\s+win\b"
    r")",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Offer:
    """The figure the player put forward, and how the line said it."""

    value: float
    text: str
    #: "stated" (a figure), "cap" ("I can't go above"), "relative" ("500 off"),
    #: "split" ("split the difference"), "percent" ("7 percent", where the
    #: scenario says what a percentage is counted from) or "confirmed" (a
    #: figure the character asked about, and the player said yes to).
    how: str = "stated"
    #: Whether the line plainly puts the figure forward: in words of offer
    #: ("I'll give you", "would you take", "works for me"), or by saying the
    #: figure and little else. False for a figure that only comes up in a
    #: line: the engine does not act on it as an offer, and has the character
    #: ask whether it is one.
    clear: bool = True


_CUE_BREAK = re.compile(r"[.!?;。！？]\s|\s[—–-]\s|\bbut\b")
# Words of offer that are the speaker's own, whoever the sentence is about.
_OWN_CUE = re.compile(r"^\s*(?:i\b|i'|my\b|let's|lets\b|we\b|how\s+about|what\s+about|what\s+if)", re.IGNORECASE)
# Words of offer that can be said of the market as well: "listings top out at
# 14,200", "they're offering 13,500". A request ("would you take") cannot.
_MARKET_CUE = re.compile(
    r"^\s*(?:offer|go\s+as|tops?\s+out|max(?:es)?\s+out|caps?\s+out|budget|propos|counter|gets\s+you"
    r"|(?:a\s+)?fair\b|(?:price|number|figure|rent|rate|fee)\s+should|(?:get|have|buy)\s+(?:it|this|that)\s+(?:for|at)"
    r"|the\s+(?:absolute\s+|very\s+)?(?:most|max|highest|best))",
    re.IGNORECASE,
)
# Somebody being paid says their price as what the work is: "that'd be
# 1,500", "it comes to 1,800". From somebody paying, the same words ask
# about the other side's price.
_QUOTES_BEFORE = re.compile(
    r"(?:(?:^|[.!?,;:]\s*)(?:(?:so|and|then|well|okay|ok|honestly|look|yes|yeah|no)[,\s]+)*(?:it|that|this)"
    r"(?:'d|'ll|'s|\s+would|\s+will|\s+is|\s+comes|\s+works\s+out)(?:\s+be|\s+come)?(?:\s+to)?\b"
    # "The extra pages come to 1,500", "the additional work is 1,500".
    r"|\bthe\s+(?:extra|additional|new|added)\s+(?:\w+\s+){1,2}?"
    r"(?:is|are|comes?|would\s+be|will\s+be|would\s+come|will\s+come)(?:\s+to)?\b"
    r"|\byou(?:'re|\s+are)\s+looking\s+at\b)"
    + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# "Three pages at five hundred each is 1,500", "twenty hours at 75 an hour
# comes to 1,500": the sum a rate works out to is the speaker's figure.
_SUM_OF_RATE = re.compile(
    r"\b(?:at|times|x)\b[^.?!;]*\b(?:each|apiece|(?:an?|per)\s+(?:" + _UNITS + r"))\s*,?\s*"
    r"(?:is|comes\s+to|makes|equals|would\s+be|will\s+be|so|that's|which\s+is)" + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# Words of offer that give the speaker's view of the right figure: theirs
# unless the sentence says whose view it is.
_VIEW_CUE = re.compile(
    r"^\s*(?:(?:a\s+)?fair\b|(?:price|number|figure|rent|rate|fee)\s+should|gets\s+you"
    r"|the\s+(?:absolute\s+|very\s+)?(?:most|max|highest|best))",
    re.IGNORECASE,
)
# "I pay", "I charge": what is the case, where "I'll pay" and "I can pay" offer.
_STATES_HABIT = re.compile(r"^\s*i\s+(?:pay|charge|bill|quote|ask|do|give|take|need)\b", re.IGNORECASE)
# The same with a word in between, or as what is going on now: "I currently
# pay 1,450", "we're paying 1,450".
_HABIT_BEFORE = re.compile(
    r"\b(?:i|we)\s+(?:currently|already|only|still|now|just)\s+(?:pay|charge|bill)\b" + _FILLER + r"\s*\$?\s*$"
    r"|\b(?:i|we)(?:'m|\s+am|'re|\s+are)\s+(?:(?:currently|already|only|still|now)\s+)?(?:paying|charging|billing)\b"
    + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)


def _ends_in_question(text: str, start: int) -> bool:
    """Whether the sentence running on from ``start`` is a question."""
    match = re.search(r"[.!?]", text[start:])
    return match is not None and match.group(0) == "?"


def _clause_before(text: str, start: int, floor: int) -> str:
    """The words leading up to ``start``, back to the last clause break or figure."""
    begin = max(floor, start - 90)
    segment = text[begin:start]
    last_break = 0
    for match in _CUE_BREAK.finditer(segment):
        last_break = match.end()
    return segment[last_break:]


_WHY_NOT = re.compile(r"\bwhy\s+(?:don't|not|can't|couldn't|won't|wouldn't)\b", re.IGNORECASE)


def _cue_negated(before: str, cue: "re.Match[str]") -> bool:
    """Whether a "not" belongs to the offer words: "I will not pay", "not offering".

    Only words in the same comma-phrase count, so "I'm not sure, how about
    13,500" and "no, I'll give you 13,500" are still offers.
    """
    # Some words of offer are read from the comma on (", take"): the comma
    # that opens them still ends the phrase before.
    phrase_start = before.rfind(",", 0, cue.end()) + 1
    # "Why don't you take 14,200?" proposes it: the "not" is the question's.
    return bool(_NEGATION.search(_WHY_NOT.sub(" ", before[phrase_start:cue.end()])))


_YES_WORD = re.compile(
    r"\b(?:ok|okay|fine|alright|all\s+right|yes|yeah|yep|sure|deal|done|sold|then|works|agreed|let's|it\s+is)\b",
    re.IGNORECASE,
)


def _says_yes_briefly(text: str) -> bool:
    return (
        len(text.split()) <= 8
        and "?" not in text
        and bool(_YES_WORD.search(text))
        and not _NEGATION.search(text)
    )


def _short_line(text: str) -> bool:
    return len(text.split()) <= 6


def _names_briefly(text: str) -> bool:
    """A short line with nothing against the figure in it: "1,570.", "The 1,570 one"."""
    return _short_line(text) and "?" not in text and not _NEGATION.search(text)


def _round(value: float, step: float) -> float:
    if step <= 0:
        return value
    return round(round(value / step) * step, 2)


def _moves_own(before: str) -> bool:
    """Whether the words before a change say the speaker makes it: "I can come up", "I'll add"."""
    said = _OWN_MOVE_BEFORE.search(_CHANGE_WORD.sub("", before))
    if said is None:
        return False
    lead = before[:said.start()]
    # "If it passes inspection, I'll add 500" hangs it on something; "should
    # I add 500?" asks. (A move turned down has no such words: "I won't add"
    # and "I'm not going to add" are not "I'll add".)
    return not _HANGS_ON.search(lead) and not _ASKED_OF_SELF.search(lead)


def percent_level(amount: Amount, base: float, step: float = 0.01) -> Amount:
    """A percentage as the figure it names: that much above ``base``.

    "7 percent" on a rent of 1,450 is 1,450 plus 7 percent of it: 1,551.50,
    and 1,552 to the dollar. The arithmetic is done here, once, and never by
    the model. ``step`` is what the scenario rounds its figures to; halves
    round up.
    """
    raw = base * (1.0 + amount.value / 100.0)
    value = round(math.floor(raw / step + 0.5) * step, 2) if step > 0 else round(raw, 2)
    return Amount(
        value=value, start=amount.start, end=amount.end, kind=BARE,
        text=format_amount(amount.value, "percent"), percent=amount.value,
    )


def price_figures(text: str, guard: NumberGuard, *, scale_small: bool = False) -> List[Amount]:
    """The figures in ``text`` that fall under the engine's figure check.

    Money and bare figures inside ``guard.check_range``; with ``strict_money``
    every amount written as money. With ``scale_small`` a bare small number is
    read as a short form first ("14" for 14,000): right for a player's short
    answer, wrong for a character's line, where "I have 12 on the lot" is not
    a price.
    """
    out: List[Amount] = []
    for amount in find_amounts(text, guard.scale):
        if amount.kind == OTHER:
            continue
        if amount.kind == PERCENT and guard.unit != "percent":
            if guard.percent_of is not None:
                # A percentage that names a figure ("7 percent" of the rent)
                # is that figure. A change ("2 percent off") is not a level:
                # ``percent_changes`` has it.
                if not amount.relative:
                    level = percent_level(amount, guard.percent_of, guard.percent_round)
                    if guard.check_range is None or (
                        guard.check_range[0] <= level.value <= guard.check_range[1]
                    ):
                        out.append(level)
            elif guard.percent:
                # A percentage beside a money figure ("a 12% raise"): checked only
                # where the scenario asks for it, and then whatever its size.
                out.append(amount)
            continue
        if guard.unit == "percent" and amount.kind != PERCENT:
            continue
        if amount.relative and not guard.strict_money:
            # A change to a figure, not a figure: ``relative_figures`` has it.
            continue
        candidate = amount.scaled(guard.scale) if scale_small else amount
        in_range = guard.check_range is not None and (
            guard.check_range[0] <= candidate.value <= guard.check_range[1]
        )
        if in_range or (guard.strict_money and candidate.kind == MONEY):
            out.append(candidate)
    return out


def read_offer(
    neg: Negotiation,
    text: str,
    position: float,
    last_offer: Optional[float] = None,
    also: Optional[float] = None,
    known: Sequence[float] = (),
) -> Optional[Offer]:
    """The figure the player is offering in ``text``, or None.

    ``position`` is the character's figure on the table. A figure counts as
    the player's when the words say so ("I'll give you", "how about", "is my
    best offer"), or when nothing marks it as someone else's and it is better
    for the player than ``position``. The character's own figure said back
    counts only with words of offer around it, so "fourteen two is still too
    high" is not an acceptance.

    A figure is someone else's when it is said of something else: a listing,
    the market, another seller, what somebody paid ("comps are 13,500 to
    14,200", "KBB says 13,800", "the one in Springfield is 13,650", "I've seen
    these for 13,500"). Citing a price is the commonest move in a negotiation
    and offers nothing; read as an offer, the top of the comparables would
    close the deal. For a player who is being paid the test is narrower: they
    say their figure of their own work ("the three pages are fifteen
    hundred"), so only the market's own words make a figure the market's.

    The offer returned says whether the line plainly put it forward
    (``Offer.clear``): in words of offer that are the speaker's own ("I'll
    give you", "would you take", "works for me"), or by saying the figure and
    little else ("14,200.", "Okay, 14,200 then", "14,200 and you fix the
    chip"). A figure that only comes up in a line ("this car is 13,800 all
    day", "14,300 was the price last week") is still returned, and is not
    clear: a deal cannot be undone and a ledger should not say "you offered"
    of a figure nobody offered, so the engine acts on a clear offer only and
    has the character ask about the rest.

    ``also`` is a second figure of the character's that stands on the table:
    the one that holds without the terms of its last offer. With a choice
    between two, naming one of them in a short line takes it.

    ``known`` are the figures both sides already know (the contract's fee,
    the current rent). One of those, where it would be too far out to be a
    serious bid (past ``lowball``), is read as the fact being cited when it
    is only said in passing: "our contract is a five-page site for forty-
    eight hundred" asks for nothing, and "I pay 1,450 now" offers nothing.
    Said with words of offer, or on its own, it still counts.
    """
    if not text.strip():
        return None
    text = straighten(text)
    low, high = neg.check_range
    found = find_amounts(text, neg.scale)
    amounts = [a for a in found if a.kind not in (OTHER, PERCENT)]
    if neg.unit == "percent":
        amounts = [a for a in found if a.kind == PERCENT]
    elif neg.percent_of is not None:
        # "How about 6 percent?": the figure that much above the base. A cut
        # in percent ("2 percent off") names no level and is left out.
        amounts = sorted(
            amounts + [
                percent_level(a, neg.percent_of, neg.round_to)
                for a in found
                if a.kind == PERCENT and not (a.relative and a.direction < 0)
                and not _ANOTHER_BEFORE.search(text[:a.start])
            ],
            key=lambda a: a.start,
        )

    marked: List[Tuple[Amount, float, str]] = []  # amount, value, reading
    # For each of them, whether it runs on from the one before ("13,500 to
    # 14,200"), whether it is what its sentence says ("Okay, 14,200 then"),
    # and whether the words of offer around it are the speaker's own.
    runs_on: List[bool] = []
    alone: List[bool] = []
    sure: List[bool] = []
    firmly: List[bool] = []
    # ...and whether it is a change the words do not say whose figure it moves.
    left_open: List[bool] = []
    concludes: List[bool] = []
    # ...and whether it is the price of one thing among several ("that's 300 for the copy").
    quotes: List[bool] = []
    # A line that brings up the market, or what the speaker saw somewhere,
    # may be saying its figure of that.
    of_others = bool(_MARKET_WORD.search(text) or _FOUND_OUT.search(text))
    # Where the last figure ended, and how it was read. A number that is no
    # figure here ("there's one down the road", "one for 13,500 and one for
    # 13,300") neither cuts the words off nor comes between two figures.
    figure_end = 0
    previous_reading = ""
    previous_own = False
    short = _short_line(text)
    for index, amount in enumerate(amounts):
        before = _clause_before(text, amount.start, figure_end)
        after = text[amount.end:amount.end + 60]
        tail = text[amount.end:]
        between = text[figure_end:amount.start]
        # "500 off", "another 200": a change, when it lands on a figure this
        # could be about. "They told me 13,600 over the phone" lands nowhere,
        # and names a price.
        moved: Optional[float] = None
        own_move = False
        if amount.relative:
            towards = amount.direction
            if not towards:
                mine = neg.sign < 0 and bool(
                    _OWN_MOVE_BEFORE.search(_CHANGE_WORD.sub("", before)) or _OWN_MOVE_AFTER.match(after)
                )
                towards = -neg.sign if mine else neg.sign
            own_move = towards == -neg.sign
            if not own_move:
                moved = position + towards * amount.value
            elif last_offer is not None:
                moved = float(last_offer) + towards * amount.value
                if neg.better_for_player(position, moved):
                    # Past the figure on the table: nobody raises themselves over the asking price.
                    moved = None
            if moved is not None and not low <= moved <= high:
                moved = None
        change = moved is not None
        of_else = change and bool(_CHANGE_OF_ELSE.match(after))
        asks_you = change and bool(_ASKS_YOU.search(before))
        # "Another 300.", from somebody who has made an offer of their own:
        # take 300 off, or 300 more from me? And "can you do 500 more?",
        # which asks the listener for the speaker's own move.
        open_move = change and (
            (own_move and asks_you)
            or (
                not amount.direction and not own_move and neg.sign < 0 and last_offer is not None
                and not asks_you and not _FOR_A_DEAL_AFTER.match(after)
            )
        )
        if amount.percent is not None:
            unit = _PERCENT_UNIT.match(after)
            if unit is not None:
                after, tail = after[unit.end():], tail[unit.end():]
        if change:
            before = _CHANGE_WORD.sub("", before)
            skipped = _CHANGE_TAIL.match(after)
            if skipped is not None:
                after, tail = after[skipped.end():], tail[skipped.end():]
        cue = _OFFER_BEFORE.search(before)
        joined = bool(marked) and bool(_RANGE_JOIN.match(between))
        # Whether the next figure carries a list on: "13,500, 13,900 and 14,200".
        listed_on = index + 1 < len(amounts) and bool(
            _RANGE_JOIN.match(text[amount.end:amounts[index + 1].start])
            or _LIST_COMMA.match(text[amount.end:amounts[index + 1].start])
        )
        # The speaker talking of themselves: "I'd pay in the 13,500 to 13,800 range".
        own = previous_own if joined else _own_words(before)
        # Cited by words that stand right before the figure, which words
        # after it do not undo.
        firm = False
        # Whether words of offer before the figure are plainly the speaker's,
        # and whether they are no more than the price of something ("that's 300").
        spoken = False
        quoted = False
        if _CAP_BEFORE.search(before):
            reading = "cap"
        elif _REFUSE_BEFORE.search(_WHY_NOT.sub(" ", before)):
            reading = "rejected"
        elif cue is not None and not _cue_negated(before, cue):
            # "Listings top out at 14,200", "your offer is 14,300?": words of
            # offer that can be said of anybody are the player's only when
            # the player is their subject.
            anybodys = not _OWN_CUE.match(cue.group(0)) and bool(_MARKET_CUE.match(cue.group(0)))
            theirs = anybodys and bool(
                _CITE_BEFORE.search(before[:cue.start()])
                or _CITE_BEFORE.search(before)
                or _MARKET_WORD.search(_PHRASE_BREAK.split(before[:cue.end()])[-1])
                or _said_of_others(before, paying=neg.player_wants == "lower")
            )
            # What somebody would pay somewhere else is no offer here: "at
            # that dealership I'd pay 14,200".
            elsewhere = bool(_PLACE_BEFORE.search(_PHRASE_BREAK.split(before[:cue.start()])[-1]))
            reading = "cited" if theirs or elsewhere else "offer"
            spoken = not anybodys or own or bool(_VIEW_CUE.match(cue.group(0)))
            if _GET_CUE.match(cue.group(0)):
                spoken = bool(_ASKS_FOR_IT.search(before[:cue.start()]))
            if reading == "offer" and _PLACE_AFTER.match(after):
                reading, spoken = "cited", False
            elif reading == "offer" and _OTHERWISE_AFTER.match(after):
                reading, spoken = "", False
            if (
                reading == "offer" and _OPINION_CUE.match(cue.group(0))
                and _STATES_AFTER.match(after) and not _OFFER_AFTER.match(after)
            ):
                # "I think 14,300 was the price last week": a belief about a
                # figure, where "I think 13,800 is fair" offers one.
                reading, spoken = "", False
        elif cue is not None:
            reading = "rejected"
        elif _CITE_BEFORE.search(before):
            reading, firm = "cited", True
        elif previous_reading and joined:
            reading = previous_reading
        elif previous_reading == "cited" and (
            _LIST_JOIN.match(between) or (_LIST_COMMA.match(between) and listed_on)
        ):
            reading = "cited"
        elif _said_of_others(before, paying=neg.player_wants == "lower"):
            # "Comps are 13,500 to 14,200", "KBB says 13,800": a figure said
            # of something else is that thing's, not the player's bid.
            reading = "cited"
        elif (
            neg.player_wants == "higher" and _QUOTES_BEFORE.search(before)
            and not _ELSEWHERE_AFTER.match(after)
        ):
            reading, spoken, quoted = "offer", True, True
        elif (
            not of_others and _COMMITS_BEFORE.search(before)
            and not _ELSEWHERE_AFTER.match(after) and not _OTHERWISE_AFTER.match(after)
        ):
            reading, spoken = "offer", True
        else:
            reading = ""
        if reading in ("", "offer") and (
            _RHETORICAL_BEFORE.search(before) or (neg.sign < 0 and _RHETORICAL_PAYING.search(before))
        ):
            # "Why would I pay 14,200?": said to turn the figure down.
            reading, spoken, quoted = "rejected", False, False
        elif reading in ("", "offer") and _WISHED_BEFORE.search(before):
            # "I wish I could pay 14,200."
            reading, spoken, quoted = "rejected", False, False
        told = bool(_TOLD_BEFORE.search(before) or _NO_LONGER_AFTER.match(after))
        if _is_rate(neg, before, after) and reading in ("", "offer", "cap"):
            # "I charge 500 a page", "my rate is 250 an hour": not the sum.
            reading, spoken = "cited", False
        if change and not own_move and reading in ("", "cited") and _ASKS_CHANGE.search(before):
            # "Come down 500": asked of the listener, whatever the verb is
            # elsewhere said of ("they come down 500 for anybody").
            reading, spoken = "offer", True
        elif reading == "rejected":
            pass
        elif (
            change and (own_move or not amount.direction) and reading == ""
            and _NEGATION.search(_PHRASE_BREAK.split(before)[-1])
        ):
            # "I won't add 500", "I'm not adding another 500": a move the
            # speaker says they are not making.
            reading = "rejected"
        elif (
            change and own_move and reading in ("", "cited") and not firm
            and (_moves_own(before) or _OWN_MOVE_AFTER.match(after)) and not _OTHERWISE_AFTER.match(after)
        ):
            # "I can come up 500", "I'll add 300", "another 200 from me": the
            # speaker's own offer, moved.
            reading, spoken = "offer", True
        elif change and of_else and (reading == "" or quoted):
            # "It's 500 over my budget", "that's 400 more than we agreed".
            reading, spoken, quoted = "cited", False, False
        own_after = bool(
            _OWN_AFTER.match(after) or (_HAVE_BEFORE.search(before) and _HAVE_AFTER.match(after))
        )
        weak = None if own_after else _WEAK_AFTER.match(after)
        if reading == "" and own_after:
            reading, spoken = "offer", True
        elif reading == "" and weak is not None:
            rest = after[weak.end():]
            if not own and _ELSEWHERE_AFTER.match(rest):
                # "14,200 today at CarMax", "14,200 cash is what my neighbor paid".
                reading = "cited"
            elif _AFTER_TAIL.match(rest) and (
                _LEADS.match(_JOINED_ON.split(before)[-1]) or _CONCLUDES.search(before) or _AUX_LEAD.match(before)
            ):
                # "14,200 out the door.", "Honestly, 14,200 is fair." The
                # character's own price said back is another matter: only
                # words that agree take it, and never in a question.
                level = amount.scaled(neg.scale).value if amount.small else amount.value
                bid = amount.relative or neg.better_for_player(level, position)
                if bid or (_AGREES_AFTER.match(after) and not _ends_in_question(text, amount.end)):
                    reading, spoken = "offer", True
        elif reading == "cited" and _ADOPT_AFTER.match(after):
            # "...and that's what I'll pay": cited, then taken as their own.
            reading, spoken = "offer", True
        elif reading == "cited" and own_after and not firm:
            reading, spoken = "offer", True
        if reading in ("", "offer") and _REJECT_AFTER.match(after):
            reading = "rejected"

        value: Optional[float] = None
        how = "stated"
        if moved is not None:
            value, how = moved, "relative"
        elif amount.relative:
            # Too big to be a change: "I'd drop 14,000 on it" names a price.
            # A sum that is neither ("I can go 500 more", with no offer made
            # to add it to) is no figure at all.
            if low <= amount.value <= high and position and amount.value >= 0.5 * abs(position):
                value = amount.value
        elif amount.small:
            # "14", "thirteen and a half": a price only when the words or the
            # brevity of the line say so.
            scaled = amount.scaled(neg.scale)
            if scaled.short and (reading in ("offer", "cap") or short) and low <= scaled.value <= high:
                value = scaled.value
        elif low <= amount.value <= high:
            value = amount.value
        is_known = value is not None and how == "stated" and any(same(value, k) for k in known)
        if is_known and neg.lowball is not None and neg.better_for_player(value, neg.lowball):
            # In a short line it is still an offer when it stands alone or the
            # speaker says it of themselves ("I'll do the lot for 4,800"); said
            # of something else ("the original quote was 4,800"), or as what
            # is the case now ("I currently pay 1,450"), it is not.
            bare = not _LEAD_IN.sub("", _PHRASE_BREAK.split(before)[-1], count=1).strip()
            if reading == "" and (not short or not (bare or own) or _HABIT_BEFORE.search(before)):
                reading = "cited"
            elif reading == "offer" and cue is not None and _STATES_HABIT.match(cue.group(0)):
                reading = "cited"
        if is_known and reading == "" and not own:
            # A figure both sides know, with words that say it is the fact
            # being cited: "14,200 is the top of the market", "inside the
            # 13,500 to 14,200 range", "still over 14,200".
            ranged = bool(_RANGE_AFTER.match(after)) or (
                index + 1 < len(amounts)
                and bool(_RANGE_JOIN.match(text[amount.end:amounts[index + 1].start]))
                and bool(_RANGE_AFTER.match(text[amounts[index + 1].end:amounts[index + 1].end + 30]))
            )
            against = bool(_SET_AGAINST.search(before)) and not _NEGATION.search(
                _PHRASE_BREAK.split(before)[-1]
            )
            if ranged or against or _CITE_AFTER.match(after):
                reading = "cited"
        if reading == "" and not own and how == "stated" and _ELSEWHERE_AFTER.match(after):
            reading = "cited"
        if value is not None and low <= value <= high:
            runs_on.append(joined)
            # The figure and little else: "14,200.", "Okay, 14,200 then",
            # "14,200 and you fix the chip". Not "14,300 was the price last
            # week", and not in a line that is also about the market.
            concluded = bool(
                _CONCLUDES.search(before) or _SUM_OF_RATE.search(text[max(0, amount.start - 90):amount.start])
            )
            concludes.append(concluded)
            alone.append(
                bool(_OFFER_TAIL.match(tail))
                and (concluded or (not of_others and bool(_LEADS.match(before))))
            )
            if joined and previous_reading == "offer" and reading == "offer":
                # "I'd pay in the 13,500 to 13,800 range": the second is said as the first was.
                spoken = spoken or sure[-1]
            sure.append(reading == "cap" or (reading == "offer" and spoken))
            # The speaker's own verb of offer ("I'll give you", "would you
            # take"): theirs whatever else the line mentions.
            firmly.append(reading == "cap" or (reading == "offer" and spoken and cue is not None))
            # An offer told of is left open too, unless it is the one that
            # already stands: "I said 13,000" says it again.
            left_open.append(
                open_move or (told and not (last_offer is not None and same(value, float(last_offer))))
            )
            quotes.append(quoted)
            # A change is an offer unless the words say whose it is, or turn it down.
            told_of = reading in ("cited", "rejected")
            marked.append((amount, value, reading if (how == "stated" or told_of) else "offer"))
            figure_end = amount.end
            previous_reading = reading
            previous_own = own
    # "Thirteen-five to fourteen-two, that's what they sell for": what the
    # second figure of a pair turns out to be, the first is too.
    for i in range(len(marked) - 1, 0, -1):
        if marked[i][2] == "cited" and runs_on[i] and marked[i - 1][2] == "":
            marked[i - 1] = (marked[i - 1][0], marked[i - 1][1], "cited")

    chosen: Optional[Tuple[Amount, float, str]] = None
    # Whether the figure chosen is the character's own, said back with a yes.
    said_back = False
    # A ceiling above the asking price ("I can't go over 16,000") is a budget,
    # not a bid: it offers nothing the character has not already offered.
    explicit = [
        m for m in marked
        if m[2] == "offer" or (m[2] == "cap" and neg.better_for_player(m[1], position))
    ]
    if explicit:
        chosen = explicit[-1]
        priced = next(i for i, m in enumerate(marked) if m is chosen)
        if quotes[priced]:
            # "That's 300 for the copy and 1,200 for the build, so 1,500
            # total": the sum the items come to is the ask, not an item.
            total = [
                m for i, m in enumerate(marked)
                if i > priced and m[2] == "" and concludes[i] and alone[i]
                and neg.better_for_player(m[1], position)
            ]
            if total:
                chosen = total[-1]
    else:
        # Unmarked figures: the player's own only when better for them than
        # what is on the table. The character's price said back is a quote.
        unmarked = [
            m for m in marked
            if m[2] == "" and neg.better_for_player(m[1], position)
        ]
        if unmarked:
            chosen = unmarked[-1]
        elif _says_yes_briefly(text) or (also is not None and _names_briefly(text)):
            # "Okay, 13,900 then.": the figure on the table, said back with a
            # yes and nothing against it, takes it. So does one of two
            # standing figures, named on its own. Not "okay, so it was 13,900
            # yesterday": the figure has to be what the line says.
            standing = [position] if also is None else [position, also]
            taken = [
                m for i, m in enumerate(marked)
                if m[2] == "" and any(same(m[1], s) for s in standing)
                and (alone[i] or (also is not None and _names_briefly(text)))
            ]
            if taken:
                chosen = taken[-1]
                said_back = True
    if chosen is not None:
        amount, value, reading = chosen
        relative = amount.relative and not same(value, amount.value)
        how = "cap" if reading == "cap" else ("relative" if relative else "stated")
        if amount.percent is not None and how == "stated":
            how = "percent"
        # Plainly put forward: in the speaker's own words of offer, or as
        # the one thing the line says. Anything else is a figure that came
        # up, which the engine does not act on as an offer.
        at = next(i for i, m in enumerate(marked) if m is chosen)
        clear = sure[at] or alone[at] or said_back
        # Another figure in the line that could as well be the player's
        # ("that's 300 for the copy and 1,200 for the build") leaves it open
        # which one is meant, unless this one is the sum they come to.
        rival = any(
            m[2] == "" and neg.better_for_player(m[1], position) and not same(m[1], value)
            and not (runs_on[i] and i == at + 1) and not (runs_on[at] and i == at - 1)
            for i, m in enumerate(marked) if i != at
        )
        if rival and not concludes[at] and not firmly[at]:
            clear = False
        if left_open[at]:
            clear = False
        return Offer(value=_round(value, 0.01), text=amount.text, how=how, clear=clear)

    if last_offer is not None and _SPLIT_DIFFERENCE.search(text):
        middle = _round((float(last_offer) + float(position)) / 2.0, neg.round_to)
        if low <= middle <= high:
            return Offer(value=middle, text="split the difference", how="split")
    return None


_SENTENCE_SPLIT = re.compile(r"(?<=[.!?;])\s+|\s+[—–]\s+")
_BARE_ACCEPT = re.compile(
    r"^\W*(?:ok(?:ay)?\W+|fine\W+|alright\W+|all\s+right\W+|yes\W+|yeah\W+|sure\W+)?"
    r"(?:deal|sold|done\s+deal|it's\s+a\s+deal|you\s+got\s+it)\W*$"
)


_HARMLESS_NO = re.compile(r"\b(?:no\s+problem|no\s+worries|why\s+not|no\s+more\s+haggling)\b")


def player_accepts(text: str) -> bool:
    """Whether the player's line takes the figure on the table, with no condition.

    Judged a sentence at a time: "Deal." after "13,900 with the tires." is a
    yes; "It's a deal if you add the tires", "no deal" and "that's not a deal
    I can take" are not. A missed yes costs the player one more line; a yes
    heard where none was said ends the conversation, so doubt reads as no.
    """
    for sentence in _SENTENCE_SPLIT.split(fold(text)):
        sentence = sentence.strip()
        if not sentence or sentence.endswith("?"):
            continue
        if _BARE_ACCEPT.match(sentence):
            return True
        if not _PLAYER_ACCEPT.search(sentence):
            continue
        if _NEGATION.search(_HARMLESS_NO.sub(" ", sentence)):
            continue
        if _CONDITION.search(sentence):
            continue
        return True
    return False


_CONFIRMS = re.compile(
    r"^\W*(?:yes|yeah|yep|yup|ya|correct|right|that's\s+right|that\s+is\s+right|exactly|it\s+is|sure"
    r"|uh[\s-]?huh|mm[\s-]?hmm|absolutely|indeed|affirmative|i\s+am|that's\s+it"
    r"|that(?:'s|\s+is)\s+(?:my|the|our)\s+(?:offer|ask|number|price|figure|bid)|ok(?:ay)?|si|oui|ja)\b"
)
#: A yes to a question runs to a few words; a longer line is saying something else.
_CONFIRMS_WORDS = 12


def confirms(text: str) -> bool:
    """Whether the player's line answers "is that your offer?" with a yes.

    A line that opens with one and holds nothing back: "Yes.", "Yeah, that's
    my offer", "Correct". "Yes, but...", "sure, if you throw in the mats" and
    "No" are not, and neither is a line long enough to be about something
    else.
    """
    folded = fold(straighten(text)).strip()
    if not folded or len(folded.split()) > _CONFIRMS_WORDS or asks_question(text):
        return False
    return (
        bool(_CONFIRMS.match(folded)) and not _NEGATION.search(folded)
        and not _HOLDS_BACK.search(folded) and not _CONDITION.search(folded)
    )


_LOOSE_YES = re.compile(
    r"\b(?:perfect|great|wonderful|excellent|fantastic|brilliant|fine|ok(?:ay)?|alright|"
    r"all\s+right|yes|yeah|yep|sure|thanks|thank\s+you|done|deal|works|agreed|settled|"
    r"fair\s+enough|sounds\s+good|happy\s+with|let's\s+do|i'll\s+take)\b"
)
# Anything that holds a yes back: an objection, a wish for more, a wish for time.
_HOLDS_BACK = re.compile(
    r"\b(?:but|however|though|although|still|actually|instead|rather|wait|hold\s+on|hmm+|"
    r"more|higher|lower|less|better|another|else|think|consider|sleep\s+on|unsure|maybe|"
    r"perhaps|might|later|tomorrow|get\s+back|talk\s+to|check\s+with|ask\s+my|discuss|"
    r"need\s+to|have\s+to|unless|except|depends|too\s+(?:low|high|little|much))\b"
)
_LOOSE_YES_WORDS = 30


def player_agrees_loosely(text: str) -> bool:
    """Whether the player's line is a yes, where the two figures on the table already match.

    Once the character has come to the player's own figure there is nothing
    left to agree but the handshake, and "Perfect, I'll send it over" is one.
    Any objection, condition, question or wish for time anywhere in the line
    still reads as no: a missed yes costs the player one more line, and a yes
    heard where none was said ends the conversation.
    """
    folded = fold(text)
    if len(folded.split()) > _LOOSE_YES_WORDS:
        return False
    said_yes = False
    for sentence in _SENTENCE_SPLIT.split(folded):
        sentence = sentence.strip()
        if not sentence:
            continue
        if sentence.endswith("?"):
            return False
        cleaned = _HARMLESS_NO.sub(" ", sentence)
        if _NEGATION.search(cleaned) or _CONDITION.search(cleaned) or _HOLDS_BACK.search(cleaned):
            return False
        if _LOOSE_YES.search(sentence):
            said_yes = True
    return said_yes


# Kana and kanji are written without a space after the stop.
_SENTENCE_END = re.compile(
    r"[.!?]+[\"'”’)\]]*(?:\s+|$)|[。！？][.!?。！？]*[\"'”’)\]」』]*\s*"
)


def split_sentences(text: str) -> List[str]:
    """``text`` as its sentences, each with the space after it: joined, they are ``text``.

    A full stop inside a figure ("$89.99", "13.5") has no space after it and
    does not end a sentence.
    """
    out: List[str] = []
    start = 0
    for match in _SENTENCE_END.finditer(text):
        out.append(text[start:match.end()])
        start = match.end()
    if start < len(text):
        out.append(text[start:])
    return [part for part in out if part]


def npc_accepts(text: str) -> bool:
    """Whether the character's line closes a deal in words."""
    for sentence in _SENTENCE_SPLIT.split(fold(text)):
        sentence = sentence.strip()
        if not sentence or sentence.endswith("?"):
            continue
        for match in _NPC_ACCEPT.finditer(sentence):
            lead = sentence[:match.start()]
            if _NEGATION.search(lead) or _NPC_CONDITION.search(sentence):
                continue
            return True
    return False


_NPC_CONDITION = re.compile(r"\b(?:if|unless|when|once|wish)\b")

# Words that make the figure after them the character's offer...
_NPC_COMMIT_BEFORE = re.compile(
    r"(?:"
    r"\b(?:i|we)(?:'ll|\s+will|\s+can|\s+could|'d|\s+would|\s+might)?"
    r"(?:\s+(?:just|even|maybe|probably|happily|gladly))?"
    r"\s+(?:do|take|accept|go|offer|approve|pay|cover|agree\s+to|settle\s+(?:at|for|on)|live\s+with)\b"
    r"(?:\s+(?:it|that|this|you))?"
    r"(?:\s+(?:at|for|to|down\s+to|up\s+to|as\s+(?:low|high)\s+as|below|under|above|over|past|beyond))?"
    r"|\b(?:come|coming|go|going|get|getting|drop|dropping|bring|bringing|knock|knocking)\s+"
    r"(?:it\s+|you\s+|the\s+\w+\s+)?(?:down|up)\s+to\b"
    r"|\b(?:let\s+it\s+go|sell\s+it|give\s+it\s+to\s+you|have\s+it|yours|drive\s+it\s+(?:home|off|away)|"
    r"out\s+the\s+door|sold|deal|done|settle|sign|shake)\s+(?:for|at|on)\b"
    r"|\b(?:let's|lets|let\s+us)\s+(?:say|do|call\s+it|make\s+it|settle\s+on|go\s+with)\b"
    r"|\bcall\s+it\b|\bmake\s+it\b|\bhow\s+about\b|\bwhat\s+about\b|\bmeet\s+you\s+at\b"
    r"|\b(?:my|our)\s+(?:best\s+|final\s+|last\s+|new\s+|bottom[-\s]line\s+)?"
    r"(?:price|offer|number|rate|figure|counter|bottom\s+line|best)\s+(?:is|stays|is\s+still|would\s+be)\b"
    r"|\bbest\s+(?:i|we)\s+can\s+do(?:\s+for\s+you)?(?:\s+is)?|\b(?:lowest|highest|furthest)\s+(?:i|we)\s+can\s+go(?:\s+is)?"
    r"|\b(?:i'm|i\s+am|we're|we\s+are)\s+at\b|\b(?:i|we)\s+can\s+be\s+at\b"
    r")" + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# ...and words after it that do the same.
_NPC_COMMIT_AFTER = re.compile(
    r"^\s*,?\s*(?:"
    r"it\s+is\b|works\b|is\s+(?:fine|doable|good|okay|ok|acceptable|a\s+deal|yours)\b"
    r"|(?:and|then)\s+(?:it's|it\s+is|she's|she\s+is|he's|he\s+is)\s+yours\b"
    r"|(?:and|then)\s+(?:we|you)(?:'ve|\s+have)?\s+(?:got\s+)?(?:yourself\s+)?a\s+deal\b"
    r"|(?:is|'s)\s+(?:my|the|our)\s+(?:best|final|last|bottom|lowest|highest|new|floor|limit|number|price|offer)\b"
    r"|(?:is|'s)\s+(?:the\s+best|where|what|as\s+(?:low|high|far)\s+as)\s+(?:i|we)\s+can\b"
    r"|[.,]\s*(?:deal|done|sold)\b|[.,:;]?\s*(?:and\s+)?(?:that's\s+|that\s+is\s+)?(?:my\s+)?final(?:\s+\w+)?\b"
    r"|[.,]?\s*take\s+it\s+or\s+leave\s+it\b|[.,]?\s*(?:and\s+)?not\s+a\s+(?:penny|cent|dollar)\s+(?:less|more)\b"
    r"|,?\s*(?:firm|tops|max|out\s+the\s+door|and\s+(?:we're|we\s+are)\s+done|and\s+you\s+drive)\b"
    r")",
    re.IGNORECASE,
)
_NPC_HEDGE = re.compile(
    r"(?:\b(?:not|never|no|can't|cannot|won't|wouldn't|couldn't|don't|doesn't|ain't|wish|if|unless|"
    r"asking\s+me\s+to|want\s+me\s+to|expect\s+me\s+to)\b)",
    re.IGNORECASE,
)
# "I can't go below 14,000", "I won't take less than 14,000": a floor (or a
# ceiling) the character volunteers is an offer at that figure.
_NPC_CAP_BEFORE = re.compile(
    r"\b" + _NOT + r"\b(?:\s+\w+){0,3}?\s+"
    r"(?:go|going|do|doing|take|taking|accept|accepting|sell|selling|drop|dropping|come|coming|"
    r"move|moving|pay|paying|offer|offering|approve|approving|budge|budging|let\s+it\s+go)"
    r"(?:\s+(?:any|a\s+penny|a\s+cent|a\s+dollar|down|up|it))*\s+"
    r"(?:above|over|higher\s+than|more\s+than|past|beyond|below|under|lower\s+than|less\s+than)"
    + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# A figure the character only refers to: one it turns down, puts in the
# player's mouth or the market's, or measures against. Words before it...
_NPC_CITE_BEFORE = re.compile(
    r"(?:"
    r"\blist(?:ed|ing|ings)\b(?:\s+\w+){0,3}?|\bgoing\s+for\b|\bgo(?:es)?\s+for\b|\bsell(?:s|ing)?\s+for\b"
    r"|\bsold\s+for\b"
    r"|\byou(?:'re|\s+are|\s+were)?(?:\s+(?:really|actually|seriously|honestly|truly|now|just|still))?"
    r"\s+(?:asking|at|quoting|offering|saying|charging|proposing|talking)\b"
    r"|\byou\s+(?:said|quoted|offered|mentioned|proposed|want|wanted|named|came\s+in\s+at)\b"
    r"|\byour\s+(?:price|number|offer|quote|counter|figure|proposal|increase|bid|budget)(?:\s+of)?\b"
    r"|\bsticker(?:\s+price)?\b(?:\s+(?:says|said|is|was))?|\bcomps?\b(?:\s+\w+){0,3}?"
    r"|\bcomparable\w*\b(?:\s+\w+){0,4}?|\bmarket(?:\s+value|\s+rate|\s+price)?\b"
    r"|\bworth\b|\bbook\s+value\b|\bbetween\b|\brange\b|\belsewhere\b|\bonline\b"
    r"|\bsaw\b(?:\s+\w+){0,5}?|\bfound\b(?:\s+\w+){0,5}?|\bpaid\b|\bcurrently\b"
    r"|\bcurrent\s+(?:rent|rate|price|salary|pay)\b|\brent\s+is\b|\bcontract\s+(?:is|was|says)\b"
    r"|\boriginal(?:ly)?\b|\bused\s+to\b"
    # What a document says is a figure on record, not one being put forward.
    r"|\b(?:notice|letter|listing|advert|ad|lease|quote|invoice|receipt|paperwork|policy|file|record|records)"
    r"\s+(?:says|said|shows|showed|has|had|states|stated|gives|gave|proposes|proposed|lists|listed|is|was)\b"
    r")" + _FILLER + r"\s*[,:]?\s*\$?\s*$",
    re.IGNORECASE,
)
_NPC_MENTION_BEFORE = re.compile(
    r"(?:"
    r"\b(?:that|this|those|these|your|their)"
    r"(?:\s+(?:offer|bid|number|figure|price|quote|counter|budget)(?:\s+of)?)?\s*\$?\s*$"
    r"|(?:"
    r"\b(?:started|start|began|begun|opened|came\s+in|come\s+in|was|were|been)\s+(?:out\s+)?at"
    r"|\b(?:down|up|off|away)\s+from|\bfrom"
    r"|\b(?:than|versus|vs\.?|against|near|nearer|toward|towards|close\s+to|closer\s+to|"
    r"anywhere\s+near|nowhere\s+near)"
    r")" + _FILLER + r"\s*\$?\s*$"
    r")",
    re.IGNORECASE,
)
# ...and words after it.
_MENTION_PUNCT = r"[.!…,;:—–-]*\s*"
_NPC_MENTION_AFTER = re.compile(
    r"^\s*(?:"
    r"(?:(?:an?|per)\s+(?:month|hour|year|week)\b|dollars?\b|bucks\b)?\s*[\"']?\s*\?"
    + r"|" + _MENTION_PUNCT +
    r"(?:no|nope|nah|not\s+\w+|no\s+way|no\s+can\s+do|come\s+on|forget\s+it)\b"
    r"|,?\s*(?:you\s+(?:say|said)|huh|really|seriously)\b"
    r"|,?\s*(?:i|we)(?:'d|'m|\s+would|\s+am)?\s+(?:lose|losing|be\s+losing|can't|couldn't|wouldn't|"
    r"go\s+broke|make\s+nothing|take\s+a\s+loss)\b"
    r"|-?\s*(?:offer|bid|figure|number|listings?|comps?|range|mark|quote|budget|sticker|"
    r"asking\s+price|price\s+tag)\b"
    # "Is $1,570 a month what you're offering?", "is $14,200 your offer?"
    r"|(?:(?:an?|per)\s+(?:month|hour|year|week)\s+)?(?:is\s+|was\s+)?"
    r"(?:what\s+you(?:'re|\s+are|\s+were)\s+(?:offering|asking|saying|proposing)|your\s+(?:offer|ask|bid)\s*\?)"
    + r"|" + _MENTION_PUNCT +
    r"(?:(?:that|it|this|which)\s*)?(?:(?!is\b|was\b)[a-z']+\s+){0,3}?"
    r"(?:is|was|seems?|feels?|sounds?|looks?|'s|would\s+be)\s+"
    r"(?:still\s+|just\s+|way\s+|far\s+|a\s+bit\s+|a\s+little\s+|really\s+|simply\s+|well\s+|much\s+)*"
    r"(?:too\s+\w+|high|steep|low|light|short|thin|a\s+lot|more\s+than|less\s+than|above|over|under|"
    r"below|out\s+of|not\b|crazy|ridiculous|insane|unreasonable|absurd|a\s+joke|an\s+insult|insulting|"
    r"nowhere\s+near|a\s+long\s+way|a\s+non-?starter|off\s+the\s+table|where\s+you|what\s+you|"
    r"a\s+(?:big|huge|long|large|wide|real|serious|tough|hard)\s+\w+)"
    + r"|" + _MENTION_PUNCT +
    r"(?:(?:that|it|this|which)\s+)?(?:just\s+|simply\s+|really\s+)?"
    r"(?:isn't|doesn't|won't|wouldn't|can't|cannot|ain't|is\s+not|does\s+not|will\s+not|would\s+not)\b"
    r")",
    re.IGNORECASE,
)


_UNIT_WORD = re.compile(r"^\s*(?:dollars?|bucks?)\b", re.IGNORECASE)


def _after(text: str, amount: Amount, width: int) -> str:
    """The words after ``amount``, past a currency word that belongs to it."""
    rest = text[amount.end:amount.end + width + 10]
    unit = _UNIT_WORD.match(rest)
    return rest[unit.end():] if unit is not None else rest


def npc_commits(text: str, amount: Amount) -> bool:
    """Whether the character's ``text`` puts ``amount`` forward in so many words.

    "I can do 13,500", "13,500 it is" and "I can't go below 13,500" commit;
    "13,500? No." and "I can't do 13,500" do not. See ``npc_mentions`` for a
    figure that comes with no words either way.
    """
    before = _clause_before(text, amount.start, 0)
    if _NPC_CAP_BEFORE.search(before):
        return True
    cue = _NPC_COMMIT_BEFORE.search(before)
    if cue is not None:
        phrase_start = before.rfind(",", 0, cue.start()) + 1
        if not _NPC_HEDGE.search(before[phrase_start:cue.end()]):
            return True
    return bool(_NPC_COMMIT_AFTER.match(_after(text, amount, 60)))


# A figure the character's line says the listener put forward: "you
# offered", "you're asking", "I see you're willing to drop to", "your offer
# of". Asked, or hung on an "if", it claims nothing: "are you offering
# $13,700?", "if you're willing to pay $15,000".
_LISTENER_ADVERB = r"(?:(?:just|already|even|only|actually|now|still|really)\s+)*"
_LISTENER_FILLER = r"\s+(?:about\s+|around\s+|roughly\s+|just\s+|only\s+)?\$?\s*$"
_OFFERED_BY_LISTENER = re.compile(
    r"\b(?:you(?:'ve|\s+have)?\s+" + _LISTENER_ADVERB +
    r"(?:offered|asked(?:\s+for)?|proposed|suggested|bid|wanted"
    r"|(?:dropped|came|come|went|gone|moved|settled|agreed)(?:\s+(?:down|up|back))?\s+(?:to|at|on))"
    r"|you(?:'re|\s+are)\s+" + _LISTENER_ADVERB +
    r"(?:offering|asking(?:\s+for)?|proposing|suggesting|bidding|at|down\s+to|up\s+to"
    r"|(?:willing|ready|prepared|happy|okay|ok|fine|good|comfortable)\s+"
    r"(?:to\s+\w+(?:\s+(?:it|that|this))?(?:\s+(?:down|up))?(?:\s+(?:to|at|for))?|with|at))"
    r"|your\s+(?:(?:latest|last|new|current|first|own|original)\s+)?"
    r"(?:offer|ask|asking\s+price|number|figure|bid|price|quote|counter|counteroffer|proposal)\s+(?:of|is|was|at)"
    r")" + _LISTENER_FILLER,
    re.IGNORECASE,
)
# ...and one it says the listener said, offered or not: "you said", "you
# mentioned", "your budget of".
_SAID_BY_LISTENER = re.compile(
    r"\b(?:you(?:'ve|\s+have)?\s+" + _LISTENER_ADVERB + r"(?:said|mentioned|named|quoted|brought\s+up|told\s+me)"
    r"|you(?:'re|\s+are)\s+" + _LISTENER_ADVERB + r"(?:saying|quoting|talking(?:\s+about)?)"
    r"|your\s+(?:(?:own|stated|original)\s+)?budget\s+(?:of|is|was|at)"
    r")" + _LISTENER_FILLER,
    re.IGNORECASE,
)
_NOT_ASSERTED = re.compile(
    r"\b(?:if|unless|whether|when|once|until|suppose|supposing|assuming|would|could|should|can|will)\b", re.IGNORECASE
)


def said_of_listener(text: str, guard: NumberGuard) -> List[Tuple[Amount, bool]]:
    """The figures the character's ``text`` puts in the listener's mouth.

    Each with whether it is said to have been put forward ("I see you're
    willing to drop to $1,500", "you offered", "your offer of") or only said
    ("you mentioned $12,500"). A question claims neither, and neither does a
    condition ("if you're willing to do it for $1,500").
    """
    figures = price_figures(text, guard)
    out: List[Tuple[Amount, bool]] = []
    cursor = 0
    for sentence in split_sentences(text):
        start, cursor = cursor, cursor + len(sentence)
        if sentence.rstrip().endswith("?"):
            continue
        for amount in figures:
            if not start <= amount.start < cursor:
                continue
            lead = text[start:amount.start]
            offered = _OFFERED_BY_LISTENER.search(lead)
            said = offered or _SAID_BY_LISTENER.search(lead)
            if said is not None and not _NOT_ASSERTED.search(_CLAUSE_BREAK.split(lead[:said.start()])[-1]):
                out.append((amount, offered is not None))
    return out


# A fact called by its name, and the figure it is given: "the current rent
# is", "our list price of", "the renewal notice says".
_FACT_SAYS = (
    r"\s+(?:of|is|was|at|stands\s+at|sits\s+at|says|said|shows|showed|lists|listed|states|stated|gives|gave)"
    r"\s+(?:(?:about|around|only|just|currently|now|still|already)\s+)*\$?\s*$"
)
_FACT_WORD = re.compile(r"[^\W\d_]+(?:[-'][^\W\d_]+)*")


def _fact_name(label: str) -> str:
    """A fact's ``label`` as the name a sentence calls it by, or "" when it is no name.

    "Current rent", "List price" and "The renewal notice (12% up)" are
    names: two or three words. "Comparable Civics sell from" is a sentence
    begun, and one word ("rent") is anybody's.
    """
    name = re.sub(r"\([^)]*\)", " ", label or "").split(",")[0]
    words = re.sub(r"^\s*(?:the|a|an|your|my|our)\s+", "", name.strip(), flags=re.IGNORECASE).split()
    if not 2 <= len(words) <= 3 or not all(_FACT_WORD.fullmatch(word) for word in words):
        return ""
    return " ".join(words).lower()


def facts_named(
    text: str, guard: NumberGuard, facts: Sequence[Tuple[str, float]]
) -> List[Tuple[str, Amount, float]]:
    """The facts ``text`` calls by name and gives a figure for: the name, the figure said, the fact's own.

    "Our current rent of $1,575" names the current rent, whatever it is. A
    question gives it no figure.
    """
    names = [(name, float(value)) for name, value in ((_fact_name(label), value) for label, value in facts) if name]
    out: List[Tuple[str, Amount, float]] = []
    if not names:
        return out
    figures = price_figures(text, guard)
    cursor = 0
    for sentence in split_sentences(text):
        start, cursor = cursor, cursor + len(sentence)
        if sentence.rstrip().endswith("?"):
            continue
        for amount in figures:
            if not start <= amount.start < cursor:
                continue
            lead = text[start:amount.start]
            for name, value in names:
                called = r"\b" + r"\s+".join(re.escape(word) for word in name.split()) + _FACT_SAYS
                if re.search(called, lead, re.IGNORECASE):
                    out.append((name, amount, value))
    return out


# A figure on record: what a contract, an invoice or an earlier agreement
# says. "The contract clearly defined five pages at $4,800", "we agreed on
# $4,800 for five pages", "we're already paying $4,800", "the $4,800 contract".
_ON_RECORD_BEFORE = re.compile(
    r"(?:"
    r"\b(?:contract|agreement|lease|invoice|statement\s+of\s+work|purchase\s+order|sow)\b(?:\s+[\w'-]+){0,6}?"
    r"\s+(?:at|for|of|is|was|to)"
    r"|\b(?:we|you|i)(?:'ve|\s+have|\s+had|'d)?\s+(?:(?:already|originally|both)\s+)*"
    r"(?:agreed|signed|settled|contracted|budgeted|shook)(?:\s+[\w'-]+){0,5}?\s+(?:on|for|at|to)"
    r"|\balready\s+(?:paying|paid|pay|spending|spent|costing|costs?|budgeted|in\s+for)(?:\s+(?:you|us|me))?"
    r"|\b(?:cost|costs|costing)\s+(?:us|me|you)"
    r"|\b(?:came|comes|come|adds?\s+up|added\s+up)\s+to"
    r")" + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
_ON_RECORD_AFTER = re.compile(
    r"^\s*(?:dollars?\s+|bucks\s+)?(?:"
    r"(?:contract|agreement|lease|invoice|project|budget)\b"
    r"|(?:that\s+|which\s+)?(?:we|you|i)(?:'ve|\s+have|\s+had|'d)?\s+(?:(?:already|originally|both)\s+)*"
    r"(?:agreed|signed|settled|contracted|budgeted|paid)\b"
    r"|(?:was|is|were|covers?|covered)\s+(?:for|the)\b"
    r"|already\b"
    r")",
    re.IGNORECASE,
)


# ...unless the contract is one still to be written: "I'll sign a new
# contract for", "let's amend the agreement to", "how about".
_RECORD_TO_COME = re.compile(
    r"\b(?:i'll|i\s+will|we'll|we\s+will|i'd|we'd|i\s+can|we\s+can|i\s+could|we\s+could|let's|let\s+me"
    r"|how\s+about|what\s+about|what\s+if|new|another|amend\w*|updat\w+|chang\w+|revis\w+|redo|rewrit\w+"
    r"|draw\s+up|write\s+up)\b",
    re.IGNORECASE,
)


# A fact whose label says it is what a document says: "The signed contract,
# for five pages".
_RECORD_LABEL = re.compile(
    r"\b(?:contract|agreement|invoice|signed|statement\s+of\s+work|purchase\s+order|receipt)\b", re.IGNORECASE
)


def names_a_record(label: str) -> bool:
    """Whether a fact's ``label`` says it is what a contract, an invoice or an agreement says."""
    return bool(_RECORD_LABEL.search(label or ""))


def on_record(text: str, amount: Amount) -> bool:
    """Whether the character's ``text`` gives ``amount`` as what a contract or an earlier agreement says."""
    before = _clause_before(text, amount.start, 0)
    if _RECORD_TO_COME.search(before):
        return False
    return bool(_ON_RECORD_BEFORE.search(before) or _ON_RECORD_AFTER.match(_after(text, amount, 70)))


def npc_figures(text: str, guard: NumberGuard) -> List[Amount]:
    """The figures in the character's ``text`` that the engine holds it to.

    Every figure ``price_figures`` finds, and a short form said as an offer:
    "I can do fourteen", "call it 14", where the scenario's figures run to
    thousands. A small number with no offer words around it ("one of 12 on
    the lot", "a 10 out of 10") is left alone: a count is not a price.
    """
    out = list(price_figures(text, guard))
    taken = {(a.start, a.end) for a in out}
    if guard.check_range is not None:
        low, high = guard.check_range
        for amount in find_amounts(text, guard.scale):
            if not amount.small or amount.kind != BARE or (amount.start, amount.end) in taken:
                continue
            scaled = amount.scaled(guard.scale)
            if scaled.short and low <= scaled.value <= high and npc_commits(text, amount):
                out.append(scaled)
    out.sort(key=lambda a: a.start)
    return out


def npc_mentions(text: str, amount: Amount, *, joins_mention: bool = False) -> bool:
    """Whether the character's ``text`` only refers to ``amount``.

    "I can't do 13,000", "13,000 is too low", "you're at 13,000", "that
    13,000", "thirteen thousand?" and "the comps at 13,500" refer to a
    figure. "13,500." and "Okay, 13,500, final answer" put one forward. The
    engine lets a character refer to any figure on the table, and put forward
    only its own: a figure with nothing to say whose it is counts as put
    forward. ``joins_mention`` is True for the second figure of a range whose
    first was a mention ("between 13,500 and 14,200").
    """
    if joins_mention:
        return True
    before = _clause_before(text, amount.start, 0)
    phrase = before[before.rfind(",") + 1:]
    if _NPC_HEDGE.search(phrase):
        return True
    if _NPC_CITE_BEFORE.search(before) or _NPC_MENTION_BEFORE.search(before):
        return True
    return bool(_NPC_MENTION_AFTER.match(_after(text, amount, 70)))


def joins_range(text: str, previous: Optional[Amount], amount: Amount) -> bool:
    """Whether ``amount`` is the second figure of a range that ``previous`` opened."""
    return previous is not None and bool(_RANGE_JOIN.match(text[previous.end:amount.start]))


_RESTATE_BREAK = re.compile(r"[.!?;。！？]\s|\bbut\b|\band\b|\bor\b", re.IGNORECASE)


def restates(text: str, previous: Optional[Amount], amount: Amount) -> bool:
    """Whether ``amount`` follows ``previous`` closely enough to be it said again.

    "Twelve percent, $1,624": one figure, two ways of saying it. The caller
    checks that the two come to the same amount.
    """
    if previous is None:
        return False
    between = text[previous.end:amount.start]
    return len(between) <= 24 and not _RESTATE_BREAK.search(between)


def relative_figures(text: str, guard: NumberGuard) -> List[Amount]:
    """The changes to a figure that ``text`` states: "500 off", "another 2 percent"."""
    wanted = (PERCENT,) if guard.unit == "percent" else (MONEY, BARE)
    return [
        a for a in find_amounts(text, guard.scale)
        if a.relative and a.kind in wanted and a.value > 0
    ]


def percent_changes(text: str, guard: NumberGuard) -> List[Amount]:
    """Changes stated as a percentage where the figure is money: "10% off"."""
    if guard.unit == "percent":
        return []
    return [
        a for a in find_amounts(text, guard.scale)
        if a.relative and a.kind == PERCENT and a.value > 0
    ]


_NPC_SPLIT = re.compile(
    r"\b(?:split\s+(?:the\s+difference|it\s+down\s+the\s+middle|it)|"
    r"meet\s+(?:you\s+|me\s+)?(?:in\s+the\s+middle|half\s*-?\s*way)|go\s+half\s*-?\s*way|"
    r"halve\s+the\s+(?:gap|difference))\b",
    re.IGNORECASE,
)


_PROPOSAL = re.compile(r"\bwhy\s+(?:don't|not|can't|couldn't)\b", re.IGNORECASE)


def npc_splits(text: str) -> bool:
    """Whether the character proposes to split the difference: a figure nobody named."""
    for match in _NPC_SPLIT.finditer(text):
        # "Why don't we split it" proposes; "I don't split differences" refuses.
        before = _PROPOSAL.sub(" ", _clause_before(text, match.start(), 0))
        if not _NPC_HEDGE.search(before):
            return True
    return False


# ---------------------------------------------------------------------------
# Comparisons the character states
# ---------------------------------------------------------------------------

_UP_WORDS = r"(?:higher|more|above|over|greater|bigger|north\s+of)"
_DOWN_WORDS = r"(?:lower|less|below|under|cheaper|smaller|south\s+of|short\s+of)"
_COMPARATOR = re.compile(rf"\b(?:(?P<up>{_UP_WORDS})|(?P<down>{_DOWN_WORDS}))\b(?:\s+than)?", re.IGNORECASE)
_COPULA = r"(?:is|was|are|'s|comes\s+in|came\s+in|sits|seems|looks|sounds|would\s+be)"
#: The character's own figure, referred to and not stated.
_REF_OWN = (
    r"(?:(?:my|our|the)\s+(?:asking\s+)?(?:price|number|figure|ask|offer|rate|fee|quote|budget|rent)"
    r"|what\s+(?:i|we)(?:'m|\s+am|'re|\s+are)?\s+(?:asking|offering|paying|charging|quoting)(?:\s+for)?"
    r"|(?:i|we)(?:'m|\s+am|'re|\s+are)\s+(?:asking|offering|paying|charging)(?:\s+for)?"
    r"|(?:i|we)(?:'d|\s+had|\s+would\s+have)?\s+(?:hoped|asked|wanted)(?:\s+for)?"
    r"|(?:i|we)\s+(?:was|were)\s+(?:asking|hoping)(?:\s+for)?)"
)
#: Where the character started.
_REF_OPENING = r"(?:(?:my|our|the)\s+(?:list(?:\s+price)?|sticker(?:\s+price)?|listing|original\s+(?:price|offer|quote)))"
#: The player's figure this turn, referred to and not stated.
_REF_OFFER = (
    r"(?:your\s+(?:offer|number|figure|bid|price|quote|rate|ask|counter|budget|proposal)"
    r"|what\s+you(?:'re|\s+are)?\s+(?:offering|asking|proposing|quoting)(?:\s+for)?)"
)
_LEFT_SIDE = re.compile(
    rf"(?:(?P<own>{_REF_OWN})|(?P<opening>{_REF_OPENING})|(?P<offer>{_REF_OFFER})|(?P<that>\b(?:that|this)))"
    rf"\s*(?P<cop>{_COPULA})\s+(?P<mid>(?:[a-z$0-9,.']+\s+){{0,4}}?)$",
    re.IGNORECASE,
)
_FIGURE_COPULA = re.compile(rf"^\s*{_COPULA}\s+(?P<mid>(?:[a-z$0-9,.']+\s+){{0,4}}?)$", re.IGNORECASE)
_RIGHT_SIDE = re.compile(
    rf"^\s*(?:(?P<own>{_REF_OWN})|(?P<opening>{_REF_OPENING})|(?P<offer>{_REF_OFFER}))",
    re.IGNORECASE,
)
_RIGHT_FIGURE = re.compile(r"^\s*(?:about\s+|around\s+|roughly\s+)?\$?\s*$", re.IGNORECASE)
_NOT_WORD = re.compile(r"\b(?:not|n't|never|no|hardly|barely)\b|n't\b", re.IGNORECASE)


def false_comparison(
    text: str,
    guard: NumberGuard,
    *,
    own: Sequence[float],
    opening: Optional[float],
    offer: Optional[float],
) -> Optional[Tuple[float, str, float]]:
    """A comparison in ``text`` that the numbers contradict, or None.

    "9,000 is higher than my price", said of a price of 15,500, is the
    mistake a model makes when it is left to compare figures. A comparison is
    judged only when both of its sides are known: a figure written out, the
    character's own figure ("my price", "what I'm asking": any of ``own``),
    where it started ("the sticker": ``opening``) or the player's figure this
    turn ("your offer", "that": ``offer``). Anything else ("more than I paid",
    "lower than the place across town") is not this function's to judge.
    Returns (left, the comparing word, right) for the first false one.
    """
    figures = price_figures(text, guard, scale_small=True)
    for match in _COMPARATOR.finditer(text):
        before = _clause_before(text, match.start(), 0)
        after = text[match.end():match.end() + 60]
        # The right-hand side: a reference, or the next figure.
        right: List[float] = []
        ref = _RIGHT_SIDE.match(after)
        if ref is not None:
            right = _resolve(ref, own, opening, offer)
        else:
            nxt = next((a for a in figures if a.start >= match.end()), None)
            if nxt is not None and _RIGHT_FIGURE.match(text[match.end():nxt.start]):
                right = [nxt.value]
        if not right:
            continue
        # The left-hand side: a reference or a figure, then "is".
        left: List[float] = []
        middle = ""
        ref = _LEFT_SIDE.search(before)
        if ref is not None:
            left = [offer] if ref.group("that") and offer is not None else _resolve(ref, own, opening, offer)
            middle = ref.group("mid") or ""
            if _NOT_WORD.search(ref.group("cop") or ""):
                continue
        else:
            clause_start = match.start() - len(before)
            for amount in reversed([a for a in figures if a.end <= match.start() and a.start >= clause_start]):
                tail = _FIGURE_COPULA.match(text[amount.end:match.start()])
                if tail is not None:
                    left, middle = [amount.value], tail.group("mid") or ""
                    break
        if not left or _NOT_WORD.search(middle) or _NOT_WORD.search(before[-12:]):
            continue
        up = match.group("up") is not None
        holds = any((a - b > 0.005) if up else (b - a > 0.005) for a in left for b in right)
        differ = any(abs(a - b) > 0.005 for a in left for b in right)
        if differ and not holds:
            return left[0], match.group(0).strip().lower(), right[0]
    return None


def _resolve(
    ref: "re.Match[str]", own: Sequence[float], opening: Optional[float], offer: Optional[float]
) -> List[float]:
    if ref.group("own"):
        return [float(v) for v in own]
    if ref.group("opening"):
        return [float(opening)] if opening is not None else []
    if ref.group("offer"):
        return [float(offer)] if offer is not None else []
    return []


# ---------------------------------------------------------------------------
# Where a figure stands against the range both sides argue from
# ---------------------------------------------------------------------------

WITHIN = "within"
ABOVE = "above"
BELOW = "below"
AT_TOP = "at the top of"
AT_BOTTOM = "at the bottom of"


def place_in_range(value: float, span: Tuple[float, float]) -> str:
    """Where ``value`` stands against ``span``: above it, below it, or within it, its ends included."""
    low, high = span
    if value - high > 0.005:
        return ABOVE
    if low - value > 0.005:
        return BELOW
    return WITHIN


def stands_in_range(value: float, span: Tuple[float, float]) -> str:
    """The same, with the two ends told apart: at the top of it, at the bottom of it."""
    low, high = span
    place = place_in_range(value, span)
    if place != WITHIN:
        return place
    return AT_TOP if same(value, high) else AT_BOTTOM if same(value, low) else WITHIN


def _stands(value: float, span: Tuple[float, float], said: str) -> bool:
    """Whether ``value`` stands where ``said`` puts it against ``span``.

    "The bottom of the market" and "the low end of the range" are true of a
    figure in the lower half of the range, "the top" and "the high end" of
    one in the upper half; a figure outside the range is at neither end.
    """
    place = place_in_range(value, span)
    if said in (WITHIN, ABOVE, BELOW):
        return place == said
    if place != WITHIN:
        return False
    middle = (span[0] + span[1]) / 2.0
    return value <= middle + 0.005 if said == AT_BOTTOM else value >= middle - 0.005


#: The range, named and not stated: "the range", "market range", "what
#: comparable Civics sell for". Somebody's own range ("my range", "your
#: range") is another thing, and so is "a range".
_RANGE_NAME = (
    r"(?:(?!(?:my|our|your|a|an)\b)[a-z']+\s+){0,5}?"
    r"(?:range|market|comparables?|comps)\b"
)
_RANGE_CLAIM = re.compile(
    r"\b(?:(?P<within>within|inside|in\s+line\s+with"
    r"|in(?=\s+(?:the|that|this)\s+(?:[a-z]+\s+){0,2}range\b))"
    r"|(?P<above>above|over|higher\s+than|more\s+than|north\s+of)"
    r"|(?P<below>below|under|beneath|lower\s+than|less\s+than|cheaper\s+than|south\s+of)"
    # "The bottom of the market", "at the low end of the comps", "the lowest comparable Civics go for".
    r"|(?P<low>(?:(?:at|near|toward|towards)\s+)?the\s+(?:very\s+|absolute\s+)?"
    r"(?:(?:bottom|floor|low(?:er)?\s+end|low\s+side)\s+of|lowest|least|cheapest))"
    r"|(?P<high>(?:(?:at|near|toward|towards)\s+)?the\s+(?:very\s+|absolute\s+)?"
    r"(?:(?:top|ceiling|peak|high(?:er)?\s+end|upper\s+end|high\s+side)\s+of|most|highest)))\s+" + _RANGE_NAME,
    re.IGNORECASE,
)
#: The same with the range named first: "the market floor", "the market's
#: ceiling", "where the comps top out".
_RANGE_END_CLAIM = re.compile(
    r"\b(?:market|comps?|comparables?)(?:'s)?\s+(?:(?P<low>floor|bottom|low)|(?P<high>ceiling|top|high|peak))\b",
    re.IGNORECASE,
)
#: "That's still within ...", "my price is well above ...": a figure referred
#: to, then where it stands. Or the figure as the object: "I've kept it in
#: line with ...", "that puts us above ...".
_RANGE_SUBJECT = re.compile(
    rf"(?:(?:(?P<own>{_REF_OWN})|(?P<opening>{_REF_OPENING})|(?P<offer>{_REF_OFFER})"
    rf"|(?P<that>\b(?:that|this|it|which)))\s*(?:{_COPULA})"
    r"|\b(?:keep(?:s|ing)?|kept|put(?:s|ting)?|pric(?:ed|ing))\s+(?:it|that|this|us|me))"
    rf"\s+(?P<mid>(?:[a-z']+\s+){{0,4}}?)$",
    re.IGNORECASE,
)
#: "... down to $14,600, but still within the range", "Still a bit above
#: where comparables sell": said of the figure just stated.
_RANGE_ELLIPSIS = re.compile(
    r"(?:^\W*|(?:\b(?:but|and|yet|though)|[,—–-])\s+)"
    r"(?:(?:still|well|just|right|also|now|comfortably|squarely|a\s+bit|a\s+little|a\s+touch|a\s+hair|slightly"
    r"|somewhat|way|far|quite|even|only|admittedly|honestly|sure|yes|okay|ok)\s+){0,3}$",
    re.IGNORECASE,
)
#: What may follow such a claim when the figure it is about was stated in an
#: earlier sentence: the end of its clause. "... above where comparables
#: sell, but I'll take that" places the price; "within the market range
#: you'll find rough ones" places something else.
_RANGE_CLAIM_ENDS = re.compile(
    r"^\s*(?:(?:are\s+|is\s+)?(?:sell(?:s|ing)?|sold|go(?:es|ing)?|run(?:s|ning)?|sit(?:s|ting)?|stand(?:s|ing)?"
    r"|land(?:s|ing)?|are|is)(?:\s+(?:for|at|now|right\s+now|today|these\s+days|around\s+here))*)?"
    r"\s*(?:$|[.,;!—–-]|(?:but|and|though|so|which)\b)",
    re.IGNORECASE,
)
#: Words that take the claim back, hand it to the player, or make it one
#: about what the thing is worth and not where its price stands.
_RANGE_NOT_CLAIMED = re.compile(
    r"\b(?:not|never|no|nowhere|hardly|barely|far\s+from|worth)\b|n't\b"
    r"|\byou\s+(?:say|said|think|thought|mean|claim|claimed|believe)\b",
    re.IGNORECASE,
)
_RANGE_UNSURE = re.compile(r"\b(?:if|unless|whether|assuming|suppose|supposing)\b", re.IGNORECASE)


def false_range_claim(
    text: str,
    guard: NumberGuard,
    span: Tuple[float, float],
    *,
    own: Optional[float],
    before: Optional[float] = None,
    opening: Optional[float] = None,
    offer: Optional[float] = None,
) -> Optional[Tuple[float, str]]:
    """A figure ``text`` puts where it does not stand against ``span``, or None.

    "$14,600 ... still within the range of what comparable Civics sell for",
    said of a range that tops out at $14,200: every figure in the sentence is
    a true one, and the sentence is false. A claim puts a figure "within",
    "above" or "below" the range, or at one end of it ("the bottom of the
    market", "the market floor"), with the range named in words ("the
    range", "the market", "the comps"). The figure is one written out; the character's own ("my
    price": ``own``, or ``before`` this reply's move while the new figure is
    still unsaid); where it started (``opening``); the player's (``offer``);
    or "that" and "it", which are the last figure the reply stated. A claim
    denied, asked, or hung on an "if" is no claim. Returns the figure and
    where the text puts it, for the first claim that is true of no figure it
    could be about.
    """
    figures = price_figures(text, guard)
    cursor = 0
    for sentence in split_sentences(text):
        start, cursor = cursor, cursor + len(sentence)
        if sentence.rstrip().endswith("?") or _RANGE_UNSURE.search(sentence):
            continue
        for match in (*_RANGE_CLAIM.finditer(sentence), *_RANGE_END_CLAIM.finditer(sentence)):
            at = start + match.start()
            lead = sentence[:match.start()]
            stated = [a for a in figures if a.end <= at]
            # What "that" and "it" point at: the last figure stated, the ends
            # of the range aside ("comps run 13,500 to 14,200, and it's above
            # that range") unless one of them is the character's own figure.
            pointed = next(
                (
                    a.value for a in reversed(stated)
                    if (own is not None and same(a.value, own))
                    or not any(same(a.value, end) for end in span)
                ),
                None,
            )
            mine = [float(own)] if own is not None else []
            if before is not None and not any(own is not None and same(a.value, own) for a in stated):
                mine.append(float(before))
            words = ""
            about: List[float] = []
            subject = _RANGE_SUBJECT.search(lead)
            if subject is not None:
                phrase = lead[:subject.start()].rsplit(",", 1)[-1][-40:]
                words = (subject.group("mid") or "") + " " + phrase
                if subject.group("own"):
                    about = mine
                elif subject.group("opening"):
                    about = [float(opening)] if opening is not None else []
                elif subject.group("offer"):
                    about = [float(offer)] if offer is not None else []
                elif pointed is not None:
                    about = [pointed]
                else:
                    about = mine + ([float(offer)] if offer is not None else [])
            else:
                here = [a for a in stated if a.start >= start]
                for amount in reversed(here):
                    tail = _FIGURE_COPULA.match(text[amount.end:at])
                    if tail is not None:
                        about, words = [amount.value], tail.group("mid") or ""
                        break
                else:
                    # With no figure in the sentence, the claim has to be a
                    # clause of its own to be about the price.
                    apart = here or _RANGE_CLAIM_ENDS.match(sentence[match.end():])
                    if apart and _RANGE_ELLIPSIS.search(lead):
                        about = [pointed] if pointed is not None else mine
            if not about or _RANGE_NOT_CLAIMED.search(words):
                continue
            found = match.groupdict()
            said = next(
                place for key, place in (
                    ("within", WITHIN), ("above", ABOVE), ("below", BELOW), ("low", AT_BOTTOM), ("high", AT_TOP),
                ) if found.get(key)
            )
            if not any(_stands(value, span, said) for value in about):
                return about[0], said
    return None


# ---------------------------------------------------------------------------
# What a stage holds back
# ---------------------------------------------------------------------------

_NOT_AFTER = re.compile(
    r"^[^.!?;]{0,40}?\b(?:isn't|is\s+not|aren't|are\s+not|won't|will\s+not|wouldn't|can't|cannot|"
    r"not\s+(?:possible|available|an\s+option|something)|no\s+longer|off\s+the\s+table|out\s+of\s+the\s+question)\b",
    re.IGNORECASE,
)
_NOT_YET = re.compile(
    r"\b(?:not|never|no|without|don't|doesn't|didn't|won't|wouldn't|can't|cannot|couldn't|shouldn't|"
    r"isn't|aren't|wasn't|unable|if|unless|until|once|before|after|when|whether|instead\s+of|rather\s+than)\b",
    re.IGNORECASE,
)
_PLAYERS_WORDS = re.compile(
    r"\b(?:you(?:'re|\s+are|\s+were|'d|\s+would)?\s+(?:want|wanted|ask|asked|asking|hoping|hoped|mention|"
    r"mentioned|say|said|request|requested|looking|expect|expected|like|need|needed|prefer|preferred)"
    r"|your\s+(?:request|question|ask))\b",
    re.IGNORECASE,
)


def says_withheld(text: str, phrases: Sequence[str]) -> Optional[str]:
    """The first of ``phrases`` the character's ``text`` grants, or None.

    A stage names what the character does not grant yet ("refund",
    "replacement"). Saying the word is not granting it: a question ("are you
    after a refund?"), a refusal ("I can't offer a refund", "a refund isn't
    possible"), a condition ("once I see the receipt") and the player's own
    request said back ("you asked for a refund") all pass. Anything else that
    says it is taken as granting it.
    """
    for sentence in split_sentences(straighten(text)):
        if sentence.rstrip().endswith("?"):
            continue
        folded = fold(sentence)
        for phrase in phrases:
            for match in _phrase_pattern(phrase).finditer(folded):
                clause_start = 0
                for found in _CLAUSE_BREAK.finditer(folded[:match.start()]):
                    clause_start = found.end()
                before = _HARMLESS_NO.sub(" ", folded[clause_start:match.start()])
                if _NOT_YET.search(before) or _PLAYERS_WORDS.search(before):
                    continue
                if _NOT_AFTER.match(folded[match.end():]):
                    continue
                return phrase
    return None


_FIRST_PERSON = re.compile(r"\b(?:i|we|let\s+me|let's|lets)\b", re.IGNORECASE)

#: What a change to a figure is doing in the character's line.
MOVES, REFUSES, DESCRIBES = "moves", "refuses", "describes"


def npc_change(text: str, amount: Amount) -> str:
    """What the character's line does with the change ``amount``.

    "I'll knock 500 off" and "let me take another 200 off" MOVE the figure.
    "I can't knock 500 off" REFUSES to, and moves nothing. "You're 2,000
    under my price" DESCRIBES the distance between two figures.
    """
    before = _clause_before(text, amount.start, 0)
    if _NPC_HEDGE.search(before):
        return REFUSES
    return MOVES if _FIRST_PERSON.search(before) else DESCRIBES


_STANDS_FIRM = re.compile(
    r"\b(?:not\s+(?:moving|budging|changing|going\s+(?:any\s+)?(?:lower|higher|further))|"
    r"(?:won't|can't|cannot|not\s+going\s+to)\s+(?:move|budge|go\s+(?:any\s+)?(?:lower|higher|further)|"
    r"do\s+(?:any\s+)?better|come\s+(?:down|up))|firm|stays?\s+(?:where|at|put)|staying\s+(?:where|at|put)|"
    r"as\s+(?:low|high|far)\s+as\s+(?:i|we)\s+(?:can\s+)?go|no\s+(?:room|wiggle\s+room))\b",
    re.IGNORECASE,
)


def stands_firm(text: str) -> bool:
    """Whether the character's ``text`` refuses to move: "I'm not budging", "that's firm"."""
    return bool(_STANDS_FIRM.search(text))


# The character says it can go no further: "that's my final number", "I can't
# go below that", "the lowest I'll go". Whether that is true is the engine's
# to know: it has a last offer, and the ruling says so when it is made. Read
# in English, like everything else a negotiation's character says.
_LIMIT_NOUN = r"(?:offer|number|price|figure|word|answer|bid|quote|position|amount|rate|fee|rent)"
_NO_FURTHER = (
    r"(?:lower|higher|further|farther|below|under|beneath|above|over|past|beyond|less|more|better)"
)
_LIMIT_CLAIM = re.compile(
    # "my final offer", "the final number"; not "your final offer?"
    r"(?<!\byour\s)\bfinal\s+(?:and\s+best\s+)?" + _LIMIT_NOUN + r"\b"
    r"|\b(?:that's|that\s+is|it's|it\s+is|this\s+is|is)\s+final\b"
    r"|\bfinal\s*(?:[.!]|$)"
    r"|\b(?:my|our)\s+(?:very\s+|absolute\s+)?last\s+(?:and\s+best\s+)?" + _LIMIT_NOUN + r"\b"
    # "I can't go any lower", "I won't take less than that"
    r"|\b(?:can't|cannot|can\s+not|won't|will\s+not|wouldn't|couldn't|could\s+not)\s+"
    r"(?:possibly\s+|really\s+)?"
    r"(?:go|do|come|drop|move|budge|cut|sell|take|offer|pay|let\s+it\s+go)\s+"
    r"(?:(?:any|a\s+penny|a\s+cent|a\s+dollar|it|down|up|you|for|much)\s+)*" + _NO_FURTHER + r"\b"
    # "I'm unable to go below that", "I won't be able to go lower", "no way I can go under"
    r"|(?:\bunable\s+to|(?:\bnot|n't)\s+(?:be\s+)?(?:able|willing|prepared|in\s+a\s+position)\s+to"
    r"|\bno\s+way\s+(?:that\s+)?(?:i|we)\s+(?:can|could|will))\s+"
    r"(?:possibly\s+|really\s+)?"
    r"(?:go|do|come|drop|move|budge|cut|sell|take|offer|pay|accept|let\s+it\s+go)\s+"
    r"(?:(?:any|a\s+penny|a\s+cent|a\s+dollar|it|down|up|you|for|much)\s+)*" + _NO_FURTHER + r"\b"
    # "I'm unable to reduce it further", "I can't lower it any more"
    r"|(?:\b(?:can't|cannot|can\s+not|won't|will\s+not|couldn't)|\bunable\s+to"
    r"|(?:\bnot|n't)\s+(?:be\s+)?(?:able|willing|prepared|in\s+a\s+position)\s+to)\s+"
    r"(?:reduce|lower|raise|increase|drop|cut|improve)\s+(?:it|that|this|the\s+\w+|my\s+\w+)\s+"
    r"(?:any\s+)?(?:further|more|lower|higher)\b"
    # "I'm not going below that", "not going to go any lower"
    r"|\bnot\s+(?:going\s+to\s+(?:go|drop|come|move)|able\s+to\s+(?:go|drop|come|move)|"
    r"going|moving|dropping|budging|cutting|coming)\s+"
    r"(?:(?:any|it|down|up)\s+)*(?:lower|higher|further|farther|below|under)\b"
    # "the lowest I can go", "as low as I'll go"
    r"|\b(?:lowest|highest|furthest|farthest|most|least)\s+(?:that\s+)?(?:i|we)"
    r"(?:'ll|'d|'m|\s+can|\s+will|\s+could|\s+would|\s+am)?\s+"
    r"(?:(?:possibly|able\s+to|willing\s+to|prepared\s+to)\s+)*(?:go|offer|pay|take|accept)\b"
    r"|\bas\s+(?:low|high|far)\s+as\s+(?:i|we|it|this)(?:'ll|'m|\s+can|\s+will|\s+could|\s+am)?\s+"
    r"(?:(?:able|willing|prepared)\s+to\s+)?go(?:es)?\b"
    r"|\brock[-\s]bottom\b|\b(?:my|our)\s+bottom\s+line\b"
    r"|\bnot\s+(?:a|one)\s+(?:penny|cent|dollar)\s+(?:less|more|lower|higher|under|over)\b"
    r"|\btake\s+it\s+or\s+leave\s+it\b"
    r"|\bno\s+(?:more\s+|real\s+)?(?:wiggle\s+)?room\b"
    r"|\bnothing\s+(?:under|below|beneath|over|above|past|beyond)\b"
    r"|\bnothing\s+(?:more|else|better)\s+(?:i|we)\s+can\s+(?:do|offer|give)\b",
    re.IGNORECASE,
)
# Said with its condition, it is the hold the ruling asked for, and true
# whenever it is said: "I can't go lower without a reason", "not for that".
# "Without losing money on it" is no condition the player could meet: that
# is the limit again, with a reason attached.
_LIMIT_CONDITION = re.compile(
    r"\b(?:without(?!\s+(?:losing|taking\s+a\s+loss)\b)|unless|until|yet|as\s+things\s+stand|right\s+now|for\s+now|"
    r"for\s+(?:that|this)(?:\s+alone)?(?=\s*(?:[.,;!?]|$)))",
    re.IGNORECASE,
)


def claims_limit(text: str) -> bool:
    """Whether the character's ``text`` says it can go no further.

    "That's my final number", "I can't go below that", "the lowest I'll go",
    "take it or leave it". Not a hold that names its condition ("I can't go
    lower without a reason", "not for that"). And not "best": "my best
    price" is what a seller says of every price, and nobody is misled by it.
    """
    for sentence in split_sentences(straighten(text)):
        if _LIMIT_CLAIM.search(sentence) and not _LIMIT_CONDITION.search(sentence):
            return True
    return False


def figure_said(text: str, guard: NumberGuard, value: float) -> bool:
    """Whether ``text`` states ``value`` as a figure of the guarded kind.

    A percentage does not state it: "ten percent" leaves the figure unsaid.
    """
    return any(
        same(a.value, value)
        for a in price_figures(text, guard, scale_small=True) if a.percent is None
    )
