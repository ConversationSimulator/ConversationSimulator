# SPDX-License-Identifier: Apache-2.0
"""How the rules look at a line of text: folded for comparing, and cut into sentences.

Shared by ``reading.py`` (figures, moves, a deal said in words) and
``bill.py`` (what a line orders).
"""
from __future__ import annotations

import functools
import unicodedata
from typing import List

from . import patterns as re
from .spelling import in_either_spelling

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


_BLANKS = re.compile(r"[^\S\n]{2,}")


def single_spaced(text: str) -> str:
    """``text`` with every run of blanks made one: a line pasted from a table can hold hundreds, and they say nothing."""
    return _BLANKS.sub(" ", text)


#: One to six words said five times or more in a row, the first three times apart from the rest, and the same in a
#: script that puts no space between words.
_STUCK = re.compile(r"(?<!\S)((\S+(?:\s+\S+){0,5}?)(?:\s+\2){2})(?:\s+\2){2,}(?!\S)", re.IGNORECASE)
_STUCK_KANA = re.compile(r"(([぀-ヿ㐀-鿿、。]{1,12}?)\2{2})\2{2,}")
#: A number, in figures or in words. "Un té y un té y un té y..." is that many teas, and "1 000 000 000 000 000" with
#: some of it left out is another number: neither is shortened.
_ANY_NUMBER = re.compile(
    r"[\d〇一二三四五六七八九十百千万]|ひと|ふた|みっつ|よっつ|いつつ"
    r"|(?<![^\W_])(?:un[aeo]?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|cien|mil|otr[oa]s?|an?|another|one|two|three|four|five"
    r"|six|seven|eight|nine|ten|\w+teen|twenty|thirty|forty|fifty|hundred|thousand|grand|deux|trois|quatre|cinq|sept|huit|neuf|dix"
    r"|eine?[ns]?|zwei|drei|vier|funf|fünf|sechs|sieben|acht|neun|zehn)(?![^\W_])", re.IGNORECASE
)


def unstuck(text: str) -> str:
    """``text`` with what it says over and over in a row said three times: "vale vale vale vale vale vale" is "vale vale vale".

    A speech recognizer gets stuck like that, and so does a small model. It
    says no more than three times would, and a pattern that can take such a
    word in two ways would have to try them all, every time it comes.
    """
    def thrice(said: "re.Match[str]") -> str:
        return said.group(0 if _ANY_NUMBER.search(said.group(2)) else 1)

    return _STUCK_KANA.sub(thrice, _STUCK.sub(thrice, text))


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


#: The choices a phrase leaves open: "(buy|sign) it (today|now|)".
_CHOICES = re.compile(r"\(([^()|]*(?:\|[^()|]*)+)\)")
#: The words of a phrase, a set of choices counting as one: "walk(|ing)", "(right now|today)".
_PARTS = re.compile(r"(?:\([^()|]*(?:\|[^()|]*)+\)|\S)+")


#: A number, as "<number>" in a phrase stands for one: "20", "1,500", "twenty-five", "two and a half", "two or three".
_ONES = "one|two|three|four|five|six|seven|eight|nine"
_A_NUMBER = (
    rf"(?:[$€£¥]?\d+(?:[.,]\d+)*|(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[\s-]+(?:{_ONES}))?"
    r"|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen"
    rf"|(?:(?:a|{_ONES})\s+)?(?:hundred|thousand)|{_ONES})"
)
_NUMBER = rf"{_A_NUMBER}(?:\s+and\s+a\s+half)?(?:(?:\s+(?:to|or)\s+|\s*[-–]\s*){_A_NUMBER})?"
#: The end of a word run together with the verb after it: "the full amount's ready" says "full amount ... ready".
_RUN_ON = r"(?:'(?:s|re|ll|d|ve))?"
#: "..." in a phrase: up to four words of the same clause, or none.
_GAP = _RUN_ON + r"(?:\s+[^\s.,;:!?…]+(?:[.,]\d+)*){0,4}?"


def _any_of(choices: str) -> str:
    """The words between the bars, as a pattern. An empty choice is left to the caller."""
    said = [r"\s+".join(re.escape(word) for word in choice.split()) for choice in choices.split("|")]
    return "|".join(choice for choice in said if choice)


def _phrase_body(folded: str) -> str:
    """The pattern for a phrase, with the choices it leaves open. "" where it says nothing for certain."""
    body = ""
    early: List[str] = []  # words that may be left out, before the first that may not
    parts = _PARTS.findall(folded)
    if parts and "..." in (parts[0], parts[-1]):
        raise ValueError('cannot begin or end with "...": it stands for the words between two others')
    if "|" in _CHOICES.sub("", folded):
        raise ValueError('has a "|" outside a bracket of its own: "(a|b) c", and no brackets inside brackets')
    for part in parts:
        if part == "...":
            body += _GAP
            continue
        whole = _CHOICES.fullmatch(part)
        optional = False
        if whole is not None:
            optional = any(not choice.strip() for choice in whole.group(1).split("|"))
            said = f"(?:{_any_of(whole.group(1))})"
        else:
            said, at = "", 0
            for found in _CHOICES.finditer(part):
                missing = "?" if any(not choice.strip() for choice in found.group(1).split("|")) else ""
                said += re.escape(part[at:found.start()]) + f"(?:{_any_of(found.group(1))}){missing}"
                at = found.end()
            said += re.escape(part[at:])
        if not body:
            if optional:
                early.append(rf"(?:{said}\s+)?")
            else:
                body = "".join(early) + said
        else:
            body += rf"(?:{_RUN_ON}\s+{said})?" if optional else rf"{_RUN_ON}\s+{said}"
    return body.replace("<number>", _NUMBER)


@functools.lru_cache(maxsize=8192)
def phrase_pattern(phrase: str) -> re.Pattern[str]:
    """``phrase`` as whole words, found in a folded line.

    It may leave choices open in brackets, one of which has to be said:
    "(buy|sign) it (today|right now)". An empty choice makes the words
    optional, or an ending: "sign (it|) today", "walk(|ing) away". A bracket
    with no bar in it is a bracket, and choices hold no choices of their
    own (ValueError). "<number>" is any number ("<number>
    hours"), and "..." up to four words of the same clause: "not ... for
    free" finds "I'm not doing three pages for free". A word that Britain
    spells another way is found in both: "new tires" finds "new tyres".
    """
    folded = fold(phrase)
    if not folded:
        return re.compile("")
    body = _phrase_body(folded)
    if not body:
        raise ValueError("says nothing for certain: every word of it may be left out")
    body = in_either_spelling(body)
    # Every word of it is escaped, so it will compile. Installing the packs
    # makes the phrases of every scenario there is and looks for few of them.
    if all(ord(c) < 0x250 for c in folded):
        return re.compile_later(rf"(?<![a-z0-9]){body}(?![a-z0-9])")
    # Scripts written without spaces have no word boundary to ask for.
    return re.compile_later(body)


def first_wording(phrase: str) -> str:
    """``phrase`` with the first of each set of choices it leaves open: "maybe we could", for "(maybe|perhaps) we (could|can)"."""
    return " ".join(_CHOICES.sub(lambda found: found.group(1).split("|")[0], phrase).split())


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
