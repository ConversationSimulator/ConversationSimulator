# SPDX-License-Identifier: Apache-2.0
"""What the character says something costs, held to the menu and to the bill.

Every price on the menu may be said, and a model mixes them up all the same:
"el cruasán cuesta 1,60 €", which is what the tea costs. Nor is a total just
any figure that may be said: "el total es 1,60 €", of a bill of 3,40 €. So a
price is held to the item it is said of, where the sentence leaves no doubt
which one that is, and to the bill where it is called the total. Anything less
plain is left alone: a price wrongly refused costs the player a good line.
"""
from __future__ import annotations

import re
from typing import Collection, List, Mapping, NamedTuple, Optional, Sequence, Set, Tuple

from .amounts import format_amount, same
from .bill_asked import joined_on
from .bill_families import families, with_families
from .bill_kana import ITEM_MARK, KANA_COUNT, compact, is_japanese, value
from .bill_names import Named
from .bill_said import Misstated
from .bill_spaced import another_kind, flat, take_count
from .model import NumberGuard, Order, OrderItem
from .reading import npc_figures
from .text import fold, is_question, split_sentences, straighten

#: What a line can say of a price.
PRICE = "price"
TOTAL = "total"

#: What stands for a price while names are read: "qzpa", "qzpb". No word of any language here.
_MARK = r"qzp(?P<n>[a-z])"
_LIKE_A_MARK = re.compile(r"qzp(?=[a-z])", re.IGNORECASE)
_UNIT = re.compile(r"^\s*(?:€|euros?\b|eur\b|円|えん|yen\b)", re.IGNORECASE)


#: Of a word that several items share, more than this many are not added up in every way they can be.
_MANY = 6

#: Items, and how many of each the line says: 0 where it does not.
Counted = Tuple[Tuple[Named, int], ...]


class _Priced(NamedTuple):
    """A price said of one item, or of several together, and how many of each the line says that is for."""

    names: Counted
    price: float
    #: It is for all of them, and not for each: "dos cruasanes son 3,60 €".
    whole: bool = False


def _marked(sentence: str, guard: NumberGuard, japanese: bool) -> Tuple[str, List[float]]:
    """``sentence`` with each price in it a word of its own, and the prices."""
    sentence = _LIKE_A_MARK.sub("", sentence)
    out: List[str] = []
    prices: List[float] = []
    at = 0
    for amount in npc_figures(sentence, guard):
        if amount.start < at or amount.percent is not None or len(prices) == 26:
            continue
        unit = _UNIT.match(sentence[amount.end:])
        # In Japanese it keeps its 円: a Latin word right before a name would be a part of the name.
        out += [sentence[at:amount.start], f" qzp{chr(97 + len(prices))}{'円' if japanese else ''} "]
        prices.append(amount.value)
        at = amount.end + (unit.end() if unit is not None else 0)
    return "".join([*out, sentence[at:]]), prices


# ---------------------------------------------------------------------------
# Spanish, English, French, German
# ---------------------------------------------------------------------------

#: Between an item and a price: the price is then of something else, or denied.
_OF_ANOTHER = re.compile(
    r"(?<![a-z'])(?:no|not|ni|nunca|total|cuenta|todo|toda|junt[oa]s|mas|menos|resto|cambio|vuelta|descuento|pero|o|u"
    r"|que (?!cuesta|cuestan|vale|valen|sale|salen|es |son |esta a|estan a)|en (?:lugar|vez)|con|sin|si"
    r"|y (?!cuesta|cuestan|vale|valen|sale|salen|es |son |esta a|estan a|solo |a |por )"
    r"|bill|less|more|than|rest|change|but|or|with|without|if|and (?!costs?|it's|is |are |only |just ))(?![a-z'])"
    r"|[;.!?…]"
)
#: Between the last of several items and what they come to: "un té y un cruasán son 3,40 €".
_COME_TO = re.compile(
    r"^(?: (?:,|:|=|son|es|eso|seran?|serian?|suman|hacen|salen?|a|por|is|are|come to|comes to|for|makes?|that's|that'll be|that is"
    r"|that|it's))+ $"
)
#: Between two prices that are for one thing each: "el té y el cruasán son 1,60 € y 1,80 €".
_AND = re.compile(r"^(?: (?:,|y|e|and|und|et))+ $")
_APIECE = re.compile(r"(?<![a-z'])(?:cada|unidad|each|apiece)(?![a-z'])")
#: Between a price and the item after it: "1,80 € el cruasán", "1,80 € por cada cruasán".
_OF_THE_NEXT = re.compile(
    r"^(?: (?:cada|por|el|la|los|las|un|una|de|del|al|for|each|per|the|a|an))+ $"
)
#: "Son 1,60 € de vuelta": what is given back, and no total.
_NO_TOTAL = r"(?! (?:de |in )?(?:vuelta|cambio|propina|descuento|mas|menos|change|back|off|more|less|tip)(?![a-z']))"
#: A sentence that is a price and says of nothing what for: "Son 1,80 €.", "Vale, me debes 3,40 €.", "OK, that'll be $7."
_PRICE_ALONE = re.compile(
    r"^(?: (?:,|¡|y|pues|si|vale|claro|perfecto|genial|estupendo|bueno|bien|muy|entonces|ahora|por supuesto|gracias|solo|eso|son|es"
    r"|seran?|serian?|van? a ser|hacen?|suman?|cuestan?|valen?|salen?|quedan?|estan?|a|por|te|le|os|me|debes?|cobro"
    r"|and|so|well|then|yes|ok|okay|sure|right|alright|great|perfect|certainly|of course|thanks|thank you|it's|that's|that'll"
    r"|they're|it|that|this|they|is|are|will|would|be|comes?|to|costs?|only|just|you|owe|me))*"
    rf" {_MARK}(?= )(?! (?:,|en|in|por)* ?(?:total|todo|all)){_NO_TOTAL}"
)
#: ...and says that something is that much. "¡Diez euros!" may be the note that the player held out.
_SAYS_IT_IS = re.compile(
    r"(?<![a-z'])(?:son|es|seran?|serian?|van? a ser|hacen?|suman?|cuestan?|valen?|salen?|quedan?|estan?|debes?|cobro|it's|that's|that'll"
    r"|they're|is|are|will|would|comes?|costs?|owe)(?![a-z'])"
)
#: "El total de tu pedido es 3,40 €", "la cuenta son 3,40 €", "3,40 € en total".
_TOTAL_IS = re.compile(
    rf"(?<![a-z'])(?:total(?: (?!qzp|[.!?…])[^ ]+){{0,6}}|(?:cuenta|pedido|bill|order|todo(?: junto)?)"
    rf"(?: (?:,|:|es|son|de|sale|a|asciende|is|comes|to|of))*) {_MARK}(?= )"
)
_IN_TOTAL = re.compile(
    rf"(?<![a-z']){_MARK}(?: ,)? (?:(?:en|in|de|as a) (?:total|todo|all)|por todo|todo junto|all together|altogether)(?![a-z'])"
)
#: "Si añades un cruasán, el total es 3,40 €". (A yes loses its accent, and keeps its comma.)
_IF = re.compile(r"(?<![a-z'])(?:si(?! [,.!?…])|if)(?![a-z'])")
#: The same without an if, and also just a polite way to ask for the money: "serían 3,40 €".
_WOULD_BE = re.compile(r"(?<![a-z'])(?:serian?|saldrian?|quedarian?|would|'d)(?![a-z'])")


def _counts(text: str, named: Sequence[Named]) -> Counted:
    """The items in ``text`` (``flat``), and how many of each it says."""
    starts = [0, *(name.end for name in named)]
    return tuple((name, take_count(text[at: name.start])[0] or 0) for at, name in zip(starts, named))


def _spaced(text: str, names: Counted, prices: Sequence[float]) -> List[_Priced]:
    """The prices ``text`` (``flat``) says of one of ``names`` or of several, whichever of the two comes first."""
    marks = [(found.start(), found.end(), ord(found.group("n")) - 97) for found in re.finditer(_MARK, text)]
    out: List[_Priced] = []
    taken = -1  # where the last name ends that a price before it was said of
    for at, (start, end, which) in enumerate(marks):
        if start < taken:
            continue
        waiting = [each for each in names if taken <= each[0].start < start]
        if len(waiting) > 1 and _COME_TO.match(text[waiting[-1][0].end: start]) and all(
            joined_on(text[one.end: two.start]) for (one, _), (two, _) in zip(waiting, waiting[1:])
        ):
            last = at
            while last + 1 < len(marks) and _AND.match(text[marks[last][1]: marks[last + 1][0]]):
                last += 1
            taken = marks[last][1]
            if any(another_kind(name, text[name.end:]) for name, _ in waiting):
                continue
            if last == at:
                out.append(_Priced(tuple(waiting), prices[which]))
            elif last - at + 1 == len(waiting):
                out += [_Priced((each,), prices[mark[2]]) for each, mark in zip(waiting, marks[at:])]
            continue
        after = next((each for each in names if each[0].start >= end), None)
        until = min((mark[0] for mark in marks if mark[0] > start), default=len(text))
        said_of: Optional[Tuple[Named, int]] = None
        whole = False
        if len(waiting) == 1:
            between = text[waiting[0][0].end: start]
            if len(between.split()) <= 8 and _OF_ANOTHER.search(between) is None:
                said_of = waiting[0]
                # "Dos cruasanes a 1,80 €" is the price of each.
                whole = _COME_TO.match(between) is not None and " a " not in between and _APIECE.search(text[end: until]) is None
        elif not waiting and after is not None and after[0].start < until and _OF_THE_NEXT.match(text[end: after[0].start]):
            said_of, taken = after, after[0].end
        if waiting:
            taken = max(taken, end)
        if said_of is not None and not another_kind(said_of[0], text[said_of[0].end:]):
            out.append(_Priced((said_of,), prices[which], whole))
    return out


# ---------------------------------------------------------------------------
# Japanese
# ---------------------------------------------------------------------------

#: From an item to its price: "は150円", "二つで300円", "のお値段は150円".
_KANA_TO_PRICE = re.compile(
    rf"^(?:は|が|も|を|で|、|：|:|・|（|\(|お|の?お?(?:値段|価格|代金)|税込み?|こちら|今|(?P<count>{KANA_COUNT}|[一二三四五六七八九1-9]つ))*$"
)
_KANA_OF_THE_NEXT = re.compile(rf"^の(?=お?{ITEM_MARK})")
#: "二つと", "と1本の": from one item to the next that the same price is for...
_KANA_AND = re.compile(rf"^(?:を|は|が)?(?P<count>{KANA_COUNT})?(?:と|や|、|も|・)+(?:{KANA_COUNT}の)?お?$")
_KANA_AFTER = re.compile(rf"^(?:を|は|が|も|、)?(?P<count>{KANA_COUNT})")
#: ...and a count before the first: "2つのおにぎりと".
_KANA_SO_MANY = re.compile(rf"(?P<count>{KANA_COUNT})の?お?$")
#: "300円でございます。", with nothing said of what for.
_KANA_PRICE_ALONE = re.compile(
    rf"^(?:はい|では|それでは|ありがとうございます|かしこまりました|承知いたしました|、|,|！|!)*{_MARK}円(?:です|で(?:ござい|い)ます|に(?:なり|て)|となり|、?お願い|、?いただき|、?頂戴)"
)
#: "千円いただきます", "千円ですね、お預かりします": the money that the player holds out.
_KANA_TAKES = re.compile(r"円(?:、?お願い|、?いただき|、?頂戴)|預か")
_KANA_TOTAL = re.compile(rf"(?:合計|お?会計|合わせて|全部で|ご請求|総額)[^q]{{0,24}}{_MARK}円")


def _kana(text: str, named: Sequence[Named], prices: Sequence[float]) -> List[_Priced]:
    places = [found.start() for found in re.finditer(ITEM_MARK, text)]
    out: List[_Priced] = []
    for found in re.finditer(rf"{_MARK}円", text):
        price = prices[ord(found.group("n")) - 97]
        before = [index for index, at in enumerate(places) if at < found.start()]
        link = _KANA_TO_PRICE.match(text[places[before[-1]] + 1: found.start()]) if before else None
        if link is not None:
            # "おにぎりとお茶で310円" is what the two come to, and no price of the tea.
            together: List[Tuple[Named, int]] = []
            counted = link.group("count")
            for index in reversed(before):
                gap = text[places[index - 1] + 1 if index else 0: places[index]]
                ahead = _KANA_SO_MANY.search(gap)
                many = counted or ahead and ahead.group("count")
                together.insert(0, (named[index], value(many) if many else 0))
                joined = _KANA_AND.match(gap) if index else None
                if joined is None:
                    break
                counted = joined.group("count")
            if not any(name.other for name, _ in together):
                gap = text[places[before[-1]] + 1: found.start()]
                out.append(_Priced(tuple(together), price, re.search(rf"{KANA_COUNT}で$", gap) is not None))
            continue
        following = _KANA_OF_THE_NEXT.match(text[found.end():])
        index = next((index for index, at in enumerate(places) if at >= found.end()), None)
        if following is not None and index is not None and not named[index].other:
            out.append(_Priced(((named[index], 0),), price))
    return out


def _kana_counts(text: str, named: Sequence[Named]) -> Counted:
    """The items in ``text``, and how many of each it says."""
    out: List[Tuple[Named, int]] = []
    rest = text.split(ITEM_MARK)
    for index, name in enumerate(named):
        ahead, after = _KANA_SO_MANY.search(rest[index]), _KANA_AFTER.match(rest[index + 1])
        many = after or ahead
        out.append((name, value(many.group("count")) if many is not None else 0))
    return tuple(out)


# ---------------------------------------------------------------------------
# Both
# ---------------------------------------------------------------------------


def _what_come_to(items: Sequence[OrderItem], many: int) -> Set[float]:
    """What ``many`` of ``items`` come to, whichever they are: "los dos cafés", one black and one with milk."""
    sums = {0.0}
    for _ in range(many):
        sums = {round(before + item.price, 4) for before in sums for item in items}
    return sums


def _not_so(
    order: Order, members: Mapping[str, Sequence[str]], tab: Mapping[str, int], said_so: _Priced,
) -> Optional[Misstated]:
    """What is wrong with a price, if anything."""
    names, price, whole = said_so
    said: List[Tuple[List[OrderItem], int]] = []
    #: What each of them may come to: one of it, as many as the line says, or as many as the bill has.
    fits: List[Set[float]] = []
    for name, told in names:
        items = [item for item in order.items if item.id in members.get(name.item.id, (name.item.id,))]
        there = sum(tab.get(item.id, 0) for item in items)
        count = told or 1
        if len(names) == 1:
            many = {count} if whole and count > 1 else {1, count, there or 1}  # "dos cruasanes son 3,60 €", or 1,80 € each
        else:
            many = {count} if told else {1, there or 1}
        if len(items) > 1 and max(many) > _MANY:
            return None
        said.append((items, count))
        fits.append(set().union(*(_what_come_to(items, each) for each in many)))
    sums = {0.0}
    for each in fits:
        sums = {before + one for before in sums for one in each}
        if len(sums) > 5000:
            return None
    # Together, or only the last, which is all that may be meant: "un té y una magdalena, 1,20 €".
    if any(same(price, fit) for fit in (*sums, *fits[-1])):
        return None
    shown, called = format_amount(price, order.unit), " + ".join(name.item.label for name, _ in names)
    named = {item.id for items, _ in said for item in items}
    if same(price, order.total(tab)):
        rest = ", ".join(item.label for item in order.items if tab.get(item.id) and item.id not in named)
        if not rest:
            if len(names) == 1 or any(len(items) > 1 for items, _ in said):
                return None
            # "Tres cafés con leche y un cruasán, 5,40 €.", with two of them on the bill.
            has = ", ".join(f"{count} × {item.label}" for item in order.items for count in [tab.get(item.id, 0)] if count)
            over = " + ".join(f"{count} × {name.item.label}" for name, (_, count) in zip((name for name, _ in names), said))
            return Misstated(TOTAL, "", f"the reply says that {over} is {shown}, and what comes to that is the bill: {has}")
        return Misstated(TOTAL, "", f"the reply says that {called} is {shown}, and that is the whole bill, with {rest}")
    if len(names) > 1:
        return Misstated(PRICE, "", f"the reply says that {called} is {shown}, and it is not")
    costs = " or ".join(format_amount(each, order.unit) for each in dict.fromkeys(item.price for item in said[0][0]))
    each = " each" if said[0][1] > 1 else ""
    return Misstated(
        PRICE, names[0][0].item.id.lstrip("*"), f"the reply says that {called} is {shown}, and it is {costs}{each}",
    )


#: What asks for a price, of whatever it is that the talk is of.
_HOW_MUCH = re.compile(
    r"(?<![a-z'])(?:cuantos?|precios?|cuestan?|valen?|a como|how much|price[ds]?|costs?|combien|prix|wie viel|preis|ikura)(?![a-z'])"
    r"|いくら|値段|価格|何円"
)
#: How many of each thing a price may be for, where nothing says.
_UP_TO = 6


def asks_a_price(text: str) -> bool:
    """Whether the player's line asks what something costs."""
    return _HOW_MUCH.search(fold(straighten(text))) is not None


def _could_cost(order: Order, talk: Collection[str], price: float) -> bool:
    """Whether ``price`` could be what some of the items the talk is of come to."""
    sums = {0.0}
    for item in order.items:
        if item.id in talk:
            sums = {round(before + item.price * many, 4) for before in sums for many in range(_UP_TO + 1)}
            if len(sums) > 5000:
                return True
    return any(same(price, each) for each in sums if each)


def mispriced(
    order: Order, text: str, guard: NumberGuard, tab: Mapping[str, int], *, giving: bool = False, facts: Sequence[float] = (),
    talk: Optional[Collection[str]] = None, heard: Sequence[float] = (),
) -> Optional[Misstated]:
    """The first price in the character's ``text`` that is not the item's, or total that is not the bill's.

    ``tab`` is the bill once the player's line is taken in, and ``giving``
    that this reply is to give its total: "son 1,60 €" is then said of that.
    ``facts`` are the figures the scenario states beside its menu. "Two
    croissants for 3 €" is not twice the price of one, and is no mistake.
    ``talk`` is the items that the player's line is about. "Son 1,80 €" may be
    the price of one of those, and is the total otherwise; where ``talk`` is
    not known, it is only read so in a reply that is ``giving`` the total.
    ``heard`` are the figures the player has said: "¡Diez euros! Gracias." is
    the note that was held out.
    """
    members = {family.id: family.members for family in families(order)}
    total = order.total(tab)
    #: What the sentence before named, and whether it asked about it.
    about: Counted = ()
    asked = False
    for sentence in split_sentences(straighten(text)):
        japanese = is_japanese(order, fold(sentence))
        marked, prices = _marked(sentence, guard, japanese)
        folded = fold(marked)
        if japanese:
            line, named = compact(order, folded)
            called, said = _KANA_TOTAL.search(line), _kana(line, named, prices)
            alone, apiece = _KANA_PRICE_ALONE.match(line), False
            told = _KANA_TAKES.search(fold(text)) is None
            counted = _kana_counts(line, named)
        else:
            line = flat(folded)
            counted = _counts(line, with_families(order, line))
            said = _spaced(line, counted, prices)
            counted = tuple(each for each in counted if not another_kind(each[0], line[each[0].end:]))
            named = [name for name, _ in counted]
            maybe = _IF.search(line) is not None or not giving and _WOULD_BE.search(line) is not None
            called = None if maybe else _TOTAL_IS.search(line) or _IN_TOTAL.search(line)
            alone, apiece = None if maybe else _PRICE_ALONE.match(line), _APIECE.search(line) is not None
            told = alone is not None and _SAYS_IT_IS.search(line[: alone.end()]) is not None
        price = prices[ord(alone.group("n")) - 97] if alone is not None else 0.0
        # "¡Marchando un té! Son 3,40 €.", with a croissant there already, is what it all comes to by now.
        if alone is not None and not told and any(same(price, figure) for figure in heard):
            alone = None
        if alone is not None and called is None and not named and not same(price, total):
            if giving and not asked and not apiece:
                called = alone
            elif talk is not None and not (about or asked or apiece) and not any(same(price, fact) for fact in facts):
                called = None if _could_cost(order, talk, price) else alone
            elif len(about) == 1 or len(about) > 1 and len(prices) == 1 and not asked and not apiece and all(
                tab.get(name.item.id) for name, _ in about
            ):
                said = [_Priced(about, price)]
        if called is not None and not any(same(price, total) for price in prices):
            shown = format_amount(prices[ord(called.group("n")) - 97], order.unit)
            comes = f"the bill comes to {format_amount(total, order.unit)}" if total else "nothing is on the bill yet"
            return Misstated(TOTAL, "", f"the reply gives {shown} as the total, and {comes}")
        for each in said:
            if any(same(each.price, fact) for fact in facts):
                continue
            wrong = _not_so(order, members, tab, each)
            if wrong is not None:
                return wrong
        if named:
            about, asked = counted, is_question(sentence)
        elif prices or is_question(sentence):
            about, asked = (), False
    return None
