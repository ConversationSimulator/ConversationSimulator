# SPDX-License-Identifier: Apache-2.0
"""How the rules look at a line of text: folded for comparing, and cut into sentences.

Shared by ``reading.py`` (figures, moves, a deal said in words) and
``bill.py`` (what a line orders).
"""
from __future__ import annotations

import re
import unicodedata
from typing import List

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


def phrase_pattern(phrase: str) -> re.Pattern[str]:
    folded = fold(phrase)
    body = r"\s+".join(re.escape(part) for part in folded.split())
    if folded and all(ord(c) < 0x250 for c in folded):
        return re.compile(rf"(?<![a-z0-9]){body}(?![a-z0-9])")
    # Scripts written without spaces have no word boundary to ask for.
    return re.compile(body)


def asks_question(text: str) -> bool:
    """Whether ``text`` asks anything: a sentence that ends in a question mark."""
    return any(is_question(sentence) for sentence in split_sentences(straighten(text)))


#: Japanese marks a question with か and often writes no question mark
#: ("おにぎりはどこですか。", "doko desu ka").
_KA_QUESTION = re.compile(r"(?:か|かな|かしら|(?<![a-z])ka)$", re.IGNORECASE)


def is_question(sentence: str) -> bool:
    body = sentence.strip().rstrip("\"')]”’」』")
    if body.endswith(("?", "？")) or "¿" in body:
        return True
    return _KA_QUESTION.search(body.rstrip("。.! ！")) is not None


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


#: Kana and kanji: writing without spaces, read by what is left of a sentence
#: once the names are out of it, not word by word.
CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
KANA_PUNCT = re.compile(r"[\s、。・,.!！?？…「」『』()（）]+")
#: A word in a folded line.
WORD = re.compile(r"[a-z0-9']+")

_FEW_WORDS = re.compile(r"\W*(?:[^\W\d]+\W*){1,3}")


def only_opens(text: str) -> bool:
    """Whether ``text`` is what a reply opens with, and no reply by itself.

    "¡Perfecto!", "Yes, of course.", "はい、かしこまりました。": a few words
    with no figure in them, and no question.
    """
    if asks_question(text) or _FEW_WORDS.fullmatch(text) is None:
        return False
    return len(text.strip()) <= (12 if CJK.search(text) else 24)
