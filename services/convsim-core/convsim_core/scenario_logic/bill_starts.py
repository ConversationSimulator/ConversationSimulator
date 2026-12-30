# SPDX-License-Identifier: Apache-2.0
"""A line without its false starts: "Un... eh... un café con leche" is "un café con leche".

People say "un" while they look for the word, and those who speak a language
they are learning do so all the time. After "¿te pongo un cruasán?", an "un"
that stands alone would be a yes to one of those.
"""
from __future__ import annotations

from typing import Match, Optional

from . import patterns as re
from .bill_families import with_families
from .bill_kana import is_japanese
from .bill_names import QUANTITIES
from .bill_spaced import CONTAINER
from .model import Order
from .text import fold

#: Words that cannot stand for a thing: one says "uno", and "one".
_ARTICLES = frozenset({"un", "a", "an", "unos", "unas"})
#: ...and one that can: "¿una magdalena?" "Una."
_UNA = "una"
_AGAIN = frozenset({"otro", "otra", "otros", "otras", "another"})
_COUNTS = "|".join(sorted({*QUANTITIES, "unos", "unas", *_AGAIN}, key=len, reverse=True))
#: Sounds, and what is said while a word is looked for.
_FILLER = (
    r"(?:e+h+m*|e+m+|u+h+m*|u+m+|e+r+m*|m{2,}|h+m+|a+h+|pues|bueno|este|no s[eé]|a ver|d[eé]jame (?:ver|pensar)|es que|o sea"
    r"|c[oó]mo se (?:dice|llama)|digo|perd[oó]n|well|like|let me (?:see|think)|let's see|sorry|i mean|how do you say)"
)
#: A count, what it is counted in ("un vaso de"), and the pause after it.
_START = re.compile(
    rf"(?<![\w'’])(?P<word>{_COUNTS}|\d{{1,2}})(?:\s+{CONTAINER}(?:\s+(?:de|of))?)?"
    rf"(?P<gap>(?:[\s,;…—–-]|\.(?!\d)|(?<![\w'’])(?:{_FILLER}|no(?=\s*[,.…—–-]))(?![\w'’]))+)",
    re.IGNORECASE,
)
_NEXT = re.compile(rf"(?P<word>{_COUNTS}|\d{{1,2}})(?![\w'’])", re.IGNORECASE)
#: "Tres, no, cuatro magdalenas." ("Dos, no tres" is two.)
_PUTS_RIGHT = re.compile(r"(?<![\w'’])(?:no|digo|perd[oó]n|sorry|i mean)(?![\w'’])", re.IGNORECASE)
_DOTS = re.compile(r"\.{2,}|…")
_FULL_STOP = re.compile(r"(?<!\.)\.(?!\.)")
_SAYS = re.compile(r"\w")
#: "Voy a..." is Spanish, and its "a" no article.
_GOING_TO = re.compile(r"(?<![\w'’])(?:voy|vamos|va|van|ir)\s+$", re.IGNORECASE)
_AND_BEFORE = re.compile(r"\s+(?:y|e|and|et|und)\s+$", re.IGNORECASE)
_AND_ONE = re.compile(rf"(?:y|e|and|et|und)\s+(?:{_COUNTS}|\d{{1,2}})(?![\w'’])", re.IGNORECASE)
#: What can follow a count that is the whole of it: "un, por favor" is how "uno" is heard.
_CLOSES = re.compile(
    r"(?:por|porfa|please|gracias|thanks|thank|y|e|and|para|for|con|with|sin|without|de|of|m[aá]s|more|solo|s[oó]lo|only|nada"
    r"|tambi[eé]n|too)(?![\w'’])",
    re.IGNORECASE,
)


def without_false_starts(order: Order, text: str) -> str:
    """The player's ``text``, with what they broke off and began again left out.

    A count said twice is said once ("dos... dos tés"), and one that is said
    before a pause belongs to the name after it ("un... café con leche").
    "Uno. Un té también." is no false start: "uno" is an answer by itself.
    """
    if is_japanese(order, fold(text)):
        return text
    at = 0
    while True:
        found = _START.search(text, at)
        if found is None:
            return text
        word, rest = fold(found.group("word")), text[found.end():]
        after = _NEXT.match(rest)
        verb = _GOING_TO.search(text[: found.start("word")]) if word == "a" and _pauses(found.group("gap")) else None
        if verb is not None:
            text, at = text[: verb.start()] + rest, verb.start()  # "Voy a... un café con leche"
            continue
        joined = _AND_BEFORE.search(text[: found.start()]) if _pauses(found.group("gap")) and word in (*_ARTICLES, _UNA) else None
        if joined is not None and _AND_ONE.match(rest) is not None:
            text, at = f"{text[: joined.start()]} {rest}", joined.start()  # "Dos cruasanes y un... y un té"
            continue
        if after is None and _broken_off(order, found, word, rest):
            text, at = f"{text[: found.start('gap')]} {rest}", found.start("gap")
        elif _begins_again(word, found.group("gap"), after, rest):
            text, at = text[: found.start()] + rest, found.start()
        else:
            at = found.end("word")


def _begins_again(word: str, gap: str, after: Optional[Match[str]], rest: str) -> bool:
    """Whether what follows takes the place of ``word``, or it comes to nothing."""
    dots, stop = _DOTS.search(gap) is not None, _FULL_STOP.search(gap) is not None
    if after is None:
        # "Quiero un..."
        return word in _ARTICLES and dots and _CLOSES.match(rest) is None or word == _UNA and dots and not rest.strip()
    follows = fold(after.group("word"))
    if not _pauses(gap):
        return word == follows or {word, follows} == {"un", _UNA}
    if word in _ARTICLES or _PUTS_RIGHT.search(gap) is not None and _so_many(follows):
        return True
    if stop:
        return False
    if word == _UNA:
        return follows in _ARTICLES or follows == _UNA
    return word == follows or dots and (word in _AGAIN or _so_many(word) > 1 and _so_many(follows) > 1)


def _broken_off(order: Order, found: Match[str], word: str, rest: str) -> bool:
    """Whether ``rest`` goes on with the name that ``word`` was said for: "un... café con leche"."""
    gap = found.group("gap")
    if not _pauses(gap) or word == "uno":
        return False
    if word not in _ARTICLES and (_FULL_STOP.search(gap) is not None or not (_DOTS.search(gap) or _SAYS.search(gap))):
        return False  # "Dos, café con leche..."
    lead = fold(found.group()[: -len(gap)])
    named = with_families(order, f"{lead} {fold(rest)}")
    return bool(named) and named[0].start == len(lead) + 1


def _pauses(gap: str) -> bool:
    return not gap.isspace()


def _so_many(word: str) -> int:
    return int(word) if word.isdigit() else QUANTITIES.get(word, 0)
