# SPDX-License-Identifier: Apache-2.0
"""English as Britain spells it: "new tyres" are "new tires".

A player writes one way or the other, and speech-to-text writes now one and
now the other, whoever speaks. The patterns of this package are spelled the
American way. So the player's line is read in that spelling
(``as_america_spells``), and a scenario's own phrase is found in both, whichever
its author wrote (``in_either_spelling``).

Only what is one word spelled two ways is here. "Flat" and "apartment" are
two words, and a scenario names the ones it means.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

from . import patterns as re

#: What the word begins with, how America and how Britain goes on, and what may follow. Beginnings are listed: "advise",
#: "promise" and "raise" have one spelling, and so has "hour".
_ENDINGS: Tuple[Tuple[str, str, str, str], ...] = (
    (
        "arm|behavi|col|endeav|fav|flav|harb|hon|hum|lab|neighb|od|parl|rum|sav|vap|vig", "or", "our",
        "|s|ed|ing|able|ably|al|ful|less|hoods?|ly|ites?|ers?|y",
    ),
    (
        "apolog|author|capital|categor|character|critic|custom|digit|emphas|energ|familiar|final|formal|general|harmon|incentiv|item"
        "|jeopard|legal|maxim|memor|minim|modern|monet|normal|optim|organ|penal|personal|priorit|public|rational|real|recogn|reorgan"
        "|scrutin|social|special|stabil|standard|subsid|summar|sympath|synchron|util|visual", "iz", "is",
        "e|es|ed|ing|ers?|ations?|able",
    ),
    ("anal|catal|paral", "yz", "ys", "e|ed|ing|ers?"),
    ("cent|fib|lit|met|theat", "er", "re", "|s"),
    ("defen|licen|offen|preten", "se", "ce", "|s"),
)
#: One word at a time: as America spells it, and as Britain does.
_WORDS: Dict[str, str] = {
    "tire": "tyre", "tires": "tyres", "check": "cheque", "checks": "cheques", "checkbook": "chequebook", "gray": "grey",
    "program": "programme", "programs": "programmes", "installment": "instalment", "installments": "instalments",
    "practice": "practise", "practices": "practises", "practiced": "practised", "practicing": "practising",
    "learned": "learnt", "while": "whilst", "among": "amongst", "mom": "mum", "moms": "mums", "math": "maths",
    "judgment": "judgement", "judgments": "judgements", "aging": "ageing", "skeptical": "sceptical", "skillful": "skilful",
    "fulfill": "fulfil", "fulfills": "fulfils", "fulfillment": "fulfilment", "enroll": "enrol", "enrollment": "enrolment",
    "inquiry": "enquiry", "inquiries": "enquiries", "inquire": "enquire", "curb": "kerb", "mold": "mould", "jewelry": "jewellery",
}
_AMERICAN = {british: american for american, british in _WORDS.items()}
#: "Cancelled" and "travelling" are good American too, so a line keeps them: only a phrase is found in both.
_DOUBLED = "cancel|counsel|fuel|label|level|model|signal|total|travel"

_FAMILIES: List[Tuple["re.Pattern[str]", str, str]] = [
    (re.compile(rf"(?P<begins>{begins})(?:{american}|{british})(?P<ends>{ends})"), american, british)
    for begins, american, british, ends in _ENDINGS
]
_TWICE = (re.compile(rf"(?P<begins>{_DOUBLED})l?(?P<ends>ed|ing|ers?|ors?)"), "", "l")


def _both(word: str, families: List[Tuple["re.Pattern[str]", str, str]]) -> Tuple[str, str]:
    """``word``, in small letters, as America and as Britain spells it: the same twice where they agree."""
    if word in _WORDS:
        return word, _WORDS[word]
    if word in _AMERICAN:
        return _AMERICAN[word], word
    for family, american, british in families:
        found = family.fullmatch(word)
        if found is not None:
            return f"{found['begins']}{american}{found['ends']}", f"{found['begins']}{british}{found['ends']}"
    return word, word


def as_america_spells(text: str) -> str:
    """``text`` with its British spellings written the American way, and everything else as it was."""
    def spelled(found: "re.Match[str]") -> str:
        word = found.group()
        american = _both(word.lower(), _FAMILIES)[0]
        if american == word.lower():
            return word
        return american.upper() if word.isupper() else american.capitalize() if word[0].isupper() else american

    return re.sub(r"(?<![^\W_])[A-Za-z]{3,}(?![^\W_])", spelled, text)


def in_either_spelling(pattern: str) -> str:
    """``pattern``, which spells its words out in small letters, with both spellings of each of them that has two."""
    def spelled(found: "re.Match[str]") -> str:
        american, british = _both(found.group(), [*_FAMILIES, _TWICE])
        return found.group() if american == british else f"(?:{american}|{british})"

    return re.sub(r"(?<![\\a-z])[a-z]{3,}(?![a-z])", spelled, pattern)
