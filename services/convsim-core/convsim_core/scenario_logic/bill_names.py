# SPDX-License-Identifier: Apache-2.0
"""The items a sentence names, and what it can say of each.

Shared by the two readers of an order: ``bill_spaced.py`` for writing with
spaces (Spanish, English, French, German) and ``bill_kana.py`` for Japanese.
Each turns one sentence into a list of ``Said`` and ``Loose``, in the order
they are said, and ``bill.py`` keeps the bill by them.
"""
from __future__ import annotations

import functools
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple, Union

from . import patterns as re
from .model import Order, OrderItem
from .text import fold, phrase_pattern

#: The most of one item a line can order. A number past it is not a quantity
#: the bill takes ("300 cortados"): the character asks.
MOST_OF_ONE = 20

#: How many, in the languages the official packs are played in.
QUANTITIES: Dict[str, int] = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
    "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
    "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20,
    "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "sept": 7, "huit": 8, "neuf": 9, "dix": 10,
    "onze": 11, "douze": 12, "treize": 13, "quatorze": 14, "quinze": 15, "seize": 16, "vingt": 20,
    "ein": 1, "eine": 1, "einen": 1, "zwei": 2, "drei": 3, "vier": 4, "funf": 5, "sechs": 6, "sieben": 7,
    "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwolf": 12, "zwanzig": 20,
}
NUMBER = r"(?:\d{1,3}|" + "|".join(sorted(QUANTITIES, key=len, reverse=True)) + r")"

_KIN = (
    r"(?:amig[oa]|mujer|marido|espos[oa]|novi[oa]|hij[oa]|madre|padre|mama|papa|herman[oa]|pareja|companer[oa]|colega"
    r"|jef[ea]|abuel[oa]|ti[oa]|prim[oa]|nin[oa]|peque|senora?)"
)
_KIN_ENGLISH = (
    r"(?:friend|wife|husband|partner|son|daughter|mother|father|mom|mum|dad|brother|sister|colleague|boss|girlfriend"
    r"|boyfriend|kid|child)"
)
#: Who else something can be for: "mi amiga", "los niños", "my wife".
PEOPLE = (
    rf"(?:(?:mi|mis|tu|tus|su|sus|nuestr[oa]s?|el|la|los|las) {_KIN}s?|(?:my|our|his|her|your) {_KIN_ENGLISH}s?)"
)
#: Just one of them.
ONE_PERSON = rf"(?:(?:mi|tu|su|nuestr[oa]|el|la) {_KIN}|(?:my|our|his|her|your) {_KIN_ENGLISH})"

# What a sentence does with an item it names.
WANT = "want"  #: puts it on the bill
KEEP = "keep"  #: speaks of it as something on the bill; never adds it
DROP = "drop"  #: takes it off
NO = "no"      #: turns it down
NAME = "name"  #: only names it

# Why an item that was asked for is not on the bill all the same.
WHICH = "which"          #: one of several: "un cruasán o una napolitana"
HOW_MANY = "how many"    #: "unos cruasanes", "300 cortados"
NOT_SOLD = "not sold"    #: "zumo de manzana", where the menu's is orange
NOT_ON_MENU = "not on menu"  #: "una cerveza", where the menu has coffee (``bill_absent.py``)
IN_PLACE = "in place"    #: "mejor un té": in place of something on the bill, or as well as it?
WHICH_OFF = "which off"  #: "quita el café", with two kinds of coffee on the bill

#: What the id of an item that the menu does not have opens with (``bill_absent.py``). No id on a menu does.
ABSENT = "!"

#: In place of a word that several items share, where the character asks what
#: to take off ("¿qué te quito?"): any of what is on the bill.
ANY = "*"


def is_absent(item_id: str) -> bool:
    return item_id.startswith(ABSENT)


@dataclass
class Said:
    """One item a sentence names, and what the sentence does with it."""

    item: str
    does: str
    #: How many, where the sentence says. ``0`` is a number the bill does not take.
    count: Optional[int] = None
    #: One more of it, whatever is on the bill: "otro", "para mi amiga", "en vez de".
    more: bool = False
    #: Listed with the item before it ("y un cortado"): the two add up.
    joined: bool = False
    #: "Solo un cortado": there are to be no more than that.
    only: bool = False
    #: "Un cortado solo": one of it, said of the number and of nothing else.
    single: bool = False
    #: For somebody else: "un café para mi amiga".
    theirs: bool = False
    #: Only the rest of its name was said: "con leche" (``bill_families.py``).
    part: bool = False
    #: As many as are left of what was asked for: "y el otro solo".
    rest: bool = False
    #: Said to put right what was said just before: "perdón, un té".
    fixes: bool = False
    #: After a no of its own, which answers the character: "No, un té."
    refuses: bool = False
    #: After a yes of its own: "Sí, el zumo."
    affirmed: bool = False
    #: A no to the item itself, which takes it off the bill.
    plain: bool = False
    #: Wanted in place of something the line does not name: "ay, no, mejor un té".
    instead: bool = False
    #: The same, less surely: "mejor un té", "prefiero un té".
    rather: bool = False
    #: It says that what was ordered was a mistake: "quería decir un té".
    wrong: bool = False
    #: It opens with an apology, and asks for nothing: "Perdón, un té."
    sorry: bool = False
    #: Named as if there were only the one: "el café solo".
    the: bool = False
    #: Which sort of it, where the menu has them all under one name: "鮭" of "鮭のおにぎり".
    sort: str = ""
    #: Named in the plural, without a number: "los cruasanes".
    several: bool = False
    #: Only listed, with nothing that asks for it: "Y la tarta."
    listed: bool = False
    #: "Y también un cruasán": as well as what there is, and named first in what is said.
    also: bool = False
    #: "Y si no hay, un té": wanted if there is none of what was named before it
    #: (``INSTEAD_OF_IT``), or of the item named here ("si no hay zumo, un té").
    if_none: str = ""
    #: "En vez del zumo", and nothing is named that is wanted in its place.
    place: bool = False
    #: It is a product the menu does not have, whatever is said of it.
    other: bool = False
    #: Why it is not ordered, for the character to ask about.
    unclear: str = ""
    #: Named, and not wanted: "quiero una tarta, pero estoy a dieta", "no me gusta el té".
    unwanted: bool = False
    #: It says more of the item than its name: "solo el té con limón", "para mí solo el té".
    detailed: bool = False
    #: Its clause goes on, and not with how it is wanted: "el té me sienta mal".
    goes_on: bool = False


#: "Y si no hay, un té", of the item just before it.
INSTEAD_OF_IT = "*"

# What a sentence can say without naming an item.
SET = "set"        #: "no, mejor cuatro": how many there are to be
TAKE = "take"      #: "ponme dos", "me lo llevo": asks for what is being talked about
MORE = "more"      #: "y otro para ella"
LESS = "less"      #: "quítame uno"
BACK = "back"      #: "quítalo", "quita eso"
CLEAR = "clear"    #: "cancela todo"
WAIT = "wait"      #: "no, espera"
WHAT = "what"      #: "¿qué es eso?"
YES = "yes"        #: a yes to what was asked, or after a no
DECLINE = "decline"  #: a no to what was asked


@dataclass
class Loose:
    """Something a sentence says that names no item."""

    does: str
    #: How many, as in ``Said``.
    count: Optional[int] = None
    #: "Quítalo" goes back to one item, "quita eso" to all that was just said.
    one: bool = False
    #: Said outright ("sí", "claro", "por favor"), not only "vale" or "bueno".
    firm: bool = False
    #: "...bueno, sí": a yes that takes back the line's own no.
    after_all: bool = False
    #: "Son dos, no tres": the number it puts right.
    was: Optional[int] = None
    #: "Yo quiero uno también": besides the one before it.
    also: bool = False
    #: "Quita todo menos el té": what is spared.
    but: Tuple[str, ...] = ()
    #: "Quita lo demás": all but what the sentence names is spared from it.
    rest: bool = False
    #: "Uno para mi hija", "uno para llevar": whose it is, or where it goes. Of two that are ordered, it is one of them.
    whose: bool = False
    #: "Uno con leche": how it is to come. Of two that are ordered, it is one of them.
    how: bool = False
    #: "Lo mismo para mi amiga", "lo mismo otra vez": one more of each. "Los dos".
    many: bool = False
    #: "Lo mismo, por favor.": the same, unless it answers a question.
    bare: bool = False
    #: "Cámbiamelo por un té", "en su lugar": one makes way for the other.
    swaps: bool = False
    #: "いえ、一つで十分です": that many will do, and no more is wanted.
    enough: bool = False
    #: After a no of its own: "No, los dos."
    refuses: bool = False
    #: After a yes of its own: "Sí, solo uno."
    affirmed: bool = False
    #: "Solo uno", "uno nada más": no more than that.
    only: bool = False
    #: In words that ask for it: "quiero uno", "me lo llevo". They never say yes to taking something off.
    asks: bool = False


Heard = Union[Said, Loose]


@dataclass
class Named:
    """Where a sentence names an item."""

    start: int
    end: int
    item: OrderItem
    #: The name as it was said, folded, without its article or quantity.
    name: str
    #: It is the end of a longer name, which the menu does not have: "アイスコーヒー".
    other: bool = False


#: What a menu phrase may open with that is not part of the name: "un té",
#: "taza de té".
_BEFORE_THE_NAME = re.compile(
    r"(?:(?:un|una|uno|unos|unas|dos|tres|otro|otra|el|la|los|las|a|an|the|one|two|another|une?|deux|le|les"
    r"|eine?n?|zwei|der|die|das) )?(?:[a-z]+ (?:de|of) )?(?=[a-z0-9])"
)


#: Where a pronoun cannot stand: "Té, por favor", "ni té ni zumo", "té con limón".
_NO_PRONOUN = (
    r"(?=\s*(?:[,.;:!?…]|$)|\s+(?:por favor|please|gracias|y|e|o|u|ni|con|sin|para|verde|negro|rojo|caliente|frio|helado"
    r"|and|or|with|without)(?![a-z]))"
)
#: ...nor after these: "el precio del té", "tenemos té a 1,60 €". ("Este te gusta" and "tú te vas" are why there are no more.)
_NO_PRONOUN_AFTER = ("del", "al", "cada", "su", "nuestro", "tengo", "tenemos")


@functools.lru_cache(maxsize=1024)
def name_pattern(phrase: str) -> re.Pattern[str]:
    """``phrase`` as the menu writes it, or in the plural: "tarta" is also "tartas", "café solo" also "cafés solos".

    A name of two letters is a small word too, once its accent is folded
    ("té", "te"). It is the item only where that word cannot stand.
    """
    words = fold(phrase).split()
    if len(words) == 1 and re.fullmatch(r"[a-z]{1,2}", words[0]):
        after = "|".join(rf"(?<=(?<![a-z]){word} {words[0]})" for word in _NO_PRONOUN_AFTER)
        return re.compile(rf"(?<![a-z0-9]){words[0]}(?![a-z0-9'])(?:{_NO_PRONOUN}|{after})")
    if not all(re.fullmatch(r"[a-z']+", word) for word in words):
        return phrase_pattern(phrase)
    parts = [
        word + ("(?:e?s)?" if at in (0, len(words) - 1) and len(word) > 2 and not word.endswith("s") else "")
        for at, word in enumerate(words)
    ]
    return re.compile(r"(?<![a-z0-9])" + r"\s+".join(parts) + r"(?![a-z0-9])")


def items_named(order: Order, text: str) -> List[Named]:
    """The items ``text`` (folded) names, in order: the longest name where two overlap."""
    spans: List[Tuple[int, int, OrderItem]] = []
    for item in order.items:
        for phrase in item.phrases:
            spans.extend((m.start(), m.end(), item) for m in name_pattern(phrase).finditer(text))
    taken: List[Tuple[int, int, OrderItem]] = []
    covered = bytearray(len(text))
    for start, end, item in sorted(spans, key=lambda s: (s[0] - s[1], s[0])):
        if not any(covered[start:end]):
            taken.append((start, end, item))
            covered[start:end] = b"\1" * (end - start)
    out: List[Named] = []
    for start, end, item in sorted(taken, key=lambda s: s[0]):
        words = text[start:end]
        label = fold(item.label)
        if words != label and not label.startswith(words):
            # An article written into the phrase says how many, or which.
            opening = _BEFORE_THE_NAME.match(words)
            if opening is not None and opening.end() < len(words):
                rest = words[opening.end():]
                if label.startswith(rest.rstrip("s")) or opening.group(0).count(" ") == 1:
                    start += opening.end()
        out.append(Named(start, end, item, text[start:end]))
    return out


def is_plural(name: str, item: OrderItem) -> bool:
    """Whether ``name`` is a plural of one of the item's names: "cruasanes", "cafés con leche"."""
    known = {fold(item.label), *(fold(phrase) for phrase in item.phrases)}
    words = name.split()
    singles = {name}
    for at in {0, len(words) - 1}:
        for ending in ("s", "es"):
            singles |= {
                " ".join([*single.split()[:at], single.split()[at][: -len(ending)], *single.split()[at + 1:]])
                for single in singles
                if single.split()[at].endswith(ending) and len(single.split()[at]) > len(ending) + 1
            }
    return any(single in known for single in singles - {name})
