# SPDX-License-Identifier: Apache-2.0
"""An item asked for by the second half of its name: "la de queso", where the menu has "tarta de queso".

Nobody says over what the talk is of. "¿Tienes tarta de manzana?" "No, lo
siento." "Pues la de queso.", "¿Me pones uno de naranja?", and at a Japanese
till 「ホットを一つ」 is a hot coffee. The first half is put back here, before
anything reads the line, so that the rest of the rules sees the whole name.

A half may be another thing's: in "un bocadillo de jamón y uno de queso" the
second is a sandwich as well, and not the cheesecake that the menu has.
"""
from __future__ import annotations

import functools
import unicodedata
from typing import Collection, Dict, List, Pattern, Set, Tuple

from . import patterns as re
from .bill_absent import absent_in, with_absent
from .bill_families import families
from .bill_kana import KANA_COUNT, is_japanese
from .bill_names import ABSENT, NUMBER, Named, is_absent, items_named
from .bill_spaced import flat
from .model import Order
from .text import CJK, fold, split_sentences

_HE = r"(?:uno?|el|los|unos|al|del|otros?|est[eo]s?|es[eo]s?)"
_SHE = r"(?:una|las?|unas|otras?|estas?|esas?)"
#: What the half stands right after when it is a name by itself: "la de queso", "dos con tomate".
_BEFORE = rf"(?P<one>{_HE}|{_SHE}|one|the|another|{NUMBER})"
#: What may stand around it where the line says nothing else: "Pues de queso, por favor."
_BESIDE_BEFORE = (
    r"(?:[¡!¿,.…]|pues|bueno|vale|entonces|si|no|ah|oh|y|e|claro|perfecto|venga|ok|okay|genial|mejor|quiero|quisiera|querria|ponme|pongame|dame|deme"
    r"|well|then|so|yes|and|i'll have|solo|solamente|unicamente|only|just|(?:(?:la|lo|las|los) )?(?:tenemos|tengo|hay)|we (?:only )?have)"
)
_BESIDE_AFTER = r"(?:[¡!?,.…]|lo siento|sorry|entonces|pues|mejor|tambien|por favor|porfa|gracias|please|thanks|then|esta bien|va bien|me vale|vale|mismo|natural)"
_KANA_BESIDE = r"(?:じゃあ|では|それでは|それじゃあ?|なら|はい|ええ|あの|えっと|すみません|、|。)"
#: Another thing's own second half, right after its name: "un cruasán de jamón y otro...".
_OF_IT = re.compile(r"\s*(?P<of>de|con|of|with)\s+[a-z']")
#: ...or after a stop, and any others like it: "dos bocadillos, uno de queso y uno...".
_IN_A_ROW = re.compile(
    rf"^\s*[,.;:?!](?:[\s,.;:?!¿¡]|(?:y|e|o|u|and|or)\s|(?:{_HE}|{_SHE}|another|(?!una?\s|uno\s){NUMBER})\s+(?:de|con|of|with)\s+[a-z']+)*$"
)
_NO = re.compile(r"^[\s¡!,.]*(?:no|mejor|prefiero|nope|rather)(?![a-z'])")
#: Of what the menu does not have, what comes in many kinds. A beer is not "de queso", and "una cerveza y una de tortilla" are two things.
_IN_KINDS = frozenset(ABSENT + fold(label) for label in (
    "bocadillos", "sándwiches", "hamburguesas", "pizza", "ensaladas", "sopa", "croquetas", "empanadas", "tapas", "tacos", "pasta", "helados",
    "batidos", "granizados", "refrescos", "yogur", "flan", "bizcocho", "donuts", "galletas", "bollos", "tortitas", "gofres", "crepes", "pasteles",
    "palmeras", "berlinas", "caramelos", "chicles", "infusiones", "buñuelos", "sandwiches", "burgers", "soup", "salads", "smoothies",
    "milkshakes", "soda", "ice cream", "yoghurt", "muffins", "doughnuts", "cookies", "bagels", "pancakes", "waffles",
))


@functools.lru_cache(maxsize=32)
def _halves(order: Order) -> Tuple[Tuple[str, str, str], ...]:
    """The second halves that only one item on the menu has: (the half, the first one, the item).

    "Con leche" is a coffee's, a tea's and a word that several items share
    (``bill_families``): it is nobody's half.
    """
    found: Dict[str, Set[Tuple[str, str]]] = {}
    shared = {
        " ".join(words[1:3]) for item in order.items for name in (item.label, *item.phrases)
        for words in [fold(name).split()] if len(words) > 2 and any(item.id in family.members for family in families(order))
    }
    for item in order.items:
        label = fold(item.label)
        words = label.split()
        if len(words) > 2 and words[1] in ("de", "con", "of", "with"):
            found.setdefault(f"{words[1]} {words[2]}", set()).add((item.label.split()[0], item.id))
        for name in item.phrases:
            # 「ホットコーヒー」 and 「コーヒー」 are one thing, and 「ホット」 is what tells it from others.
            half = label[: -len(fold(name))] if label.endswith(fold(name)) else ""
            if len(half) > 1 and re.fullmatch(r"[ァ-ヺー一-鿿]+", half) and not any(
                half in fold(other) for each in order.items if each is not item for other in (each.label, *each.phrases)
            ):
                found.setdefault(half, set()).add((name, item.id))
    return tuple((half, *next(iter(of))) for half, of in found.items() if len(of) == 1 and half not in shared)


@functools.lru_cache(maxsize=32)
def _finders(order: Order) -> Tuple[Tuple[Pattern[str], Pattern[str], str, str], ...]:
    """For each half: where it stands for the whole, where it does if the talk is of it, what goes before it, and the item."""
    out: List[Tuple[Pattern[str], Pattern[str], str, str]] = []
    for half, first, item in _halves(order):
        if CJK.search(half):
            out.append((
                re.compile(rf"(?<![ァ-ヺー一-鿿]){half}(?=を?{KANA_COUNT}|を(?:くだ|下|お願|おね|もら|いただ))"),
                re.compile(
                    rf"^{_KANA_BESIDE}*(?P<half>{half})(?:で|に|を|が|なら|、)*"
                    r"(?:いいです|結構です|お願い|おねがい|ください|下さい|します|大丈夫です|ある|あり|もら|いただ|[。！!、]|$)"
                ),
                first, item,
            ))
            continue
        of, word = half.split()
        out.append((
            re.compile(rf"(?<![a-z']){_BEFORE}\s+(?={of}\s+(?:(?:el|la|los|las|the)\s+)?{word}(?![a-z']))"),
            re.compile(rf"^(?: {_BESIDE_BEFORE})* {of} (?:(?:el|la|los|las|the) )?{word}(?: {_BESIDE_AFTER})* $"),
            first, item,
        ))
    return tuple(out)


def _gender(word: str) -> str:
    """"m" or "f", as a Spanish article or noun says it, or "" where it does not."""
    if re.fullmatch(_HE, word):
        return "m"
    if re.fullmatch(_SHE, word):
        return "f"
    return "m" if re.search(r"os?$", word) else "f" if re.search(r"as?$", word) else ""


def _agrees(one: str, before: str, name: str) -> bool:
    """Whether "una" (``one``) can be said of ``name``, which stands after ``before``: not of "un bocadillo"."""
    article = re.search(r"([a-z']+)\s+$", before)
    said = _gender(article.group(1)) if article is not None and re.fullmatch(rf"{_HE}|{_SHE}", article.group(1)) else _gender(name.split()[0])
    return "" in (said, _gender(one) if re.fullmatch(rf"{_HE}|{_SHE}", one) else "") or said == _gender(one)


_POINTS_AT = re.compile(r"(?<![a-z'])(un[oa]|es[ea]|est[ea])(?= (?:[,.!…]|por favor|porfa|gracias|entonces|tambien|mismo|misma|para)| $)")


def says_of_another_gender(order: Order, text: str, item_id: str) -> bool:
    """Whether "uno" or "esa" in the player's ``text`` cannot be said of an item: "ponme uno", of "la napolitana"."""
    item = order.item(item_id)
    said = {_gender(found) for found in _POINTS_AT.findall(flat(fold(text)))}
    ours = _gender(fold(item.label).split()[0]) if item is not None else ""
    return bool(ours) and bool(said) and ours not in said


def _of_another(order: Order, before: str, one: str, half: str, item: str, offered: str, asked: Collection[str]) -> bool:
    """Whether the half after ``before`` and "uno" (``one``) is said of another thing than ``item``.

    Of the one named last: "un cruasán de jamón y otro de queso", "un helado,
    uno de chocolate". Else of what was offered ("¿te pongo una tarta de
    queso?" "La de chocolate."), unless a no comes first, or of what the
    player has just asked for: "¿tienes bocadillos?" ... "Uno de queso."
    """
    names = items_named(with_absent(order, absent_in(order, before)), before)
    if names:
        last: Named = names[-1]
        rest = before[last.end:]
        if last.item.id == item or not _agrees(one, before[: last.start], last.name):
            return False
        of_it = _OF_IT.match(rest)
        if of_it is not None and of_it.group("of") == half.split()[0]:
            return True
        kinds = last.item.id in _IN_KINDS
        if is_absent(last.item.id) and not kinds:
            return False
        return _IN_A_ROW.match(rest) is not None or kinds and one.startswith("otr")
    menu = order.item(offered)
    if menu is not None and offered != item and not _NO.match(before) and _agrees(one, "", fold(menu.label)):
        return True
    return any(kind in _IN_KINDS and _agrees(one, "", kind.lstrip(ABSENT)) for kind in asked)


def in_full(order: Order, text: str, near: Collection[str] = (), offered: str = "", asked: Collection[str] = ()) -> str:
    """``text`` with the whole name of each item that it names by its second half.

    "La de queso, por favor." is "la tarta de queso, por favor". With no
    article ("pues de queso") it is that only where the talk is of it, and it
    is not on the bill: ``near``. ``offered`` is the item that the character's
    last line offered, and ``asked`` what the player's asked for that the menu
    does not have (ids): of "tarta de manzana" the talk is of our own.
    """
    finders = _finders(order)
    if not finders:
        return text
    written = unicodedata.normalize("NFC", text)
    folded = fold(written)
    if len(folded) != len(written):
        return text
    puts: Dict[int, str] = {}
    for by_itself, _, first, item in finders:
        japanese = CJK.search(first) is not None
        for found in by_itself.finditer(folded):
            left = [each for each in asked if item not in near]
            half = folded[found.end():]
            if japanese or not _of_another(order, folded[: found.start()], found.group("one"), half, item, offered, left):
                puts[found.end()] = first if japanese else f"{first} "
    if not puts:
        ours = {kind.lstrip(ABSENT).split(" ")[0] for kind in asked}
        talk = {item for item in (*near, *ours) if order.item(item) is not None}
        return _of_the_talk(order, written, talk) if talk else text
    for at in sorted(puts, reverse=True):
        written = written[:at] + puts[at] + written[at:]
    return written


def _of_the_talk(order: Order, text: str, talk: Collection[str]) -> str:
    """``in_full`` of the sentences that say a half and nothing else: "Pues de queso.", 「じゃあ、ホットで。」."""
    out: List[str] = []
    changed = False
    for sentence in split_sentences(text):
        folded = fold(sentence)
        japanese = is_japanese(order, folded)
        for (half, _, _), (_, alone, first, item) in zip(_halves(order), _finders(order)):
            if item not in talk or (CJK.search(first) is not None) != japanese:
                continue
            found = alone.match(folded if japanese else flat(folded))
            at = re.search(half if japanese else rf"(?<![a-z']){half.split()[0]}(?=\s)", folded) if found is not None else None
            if at is not None:
                put, of = (at.end(), first) if japanese else (at.start(), f"{first} ")
                sentence = sentence[:put] + of + sentence[put:]
                changed = True
                break
        out.append(sentence)
    return " ".join(out) if changed else text
