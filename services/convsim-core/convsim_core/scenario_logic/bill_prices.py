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

from typing import Collection, List, Mapping, NamedTuple, Optional, Sequence, Set, Tuple

from . import patterns as re
from .amounts import format_amount, same
from .bill_asked import joined_on
from .bill_families import families, with_families
from .bill_kana import ITEM_MARK, KANA_COUNT, compact, is_japanese, value
from .bill_names import NUMBER, Named
from .bill_said import Misstated, one_of
from .bill_spaced import CONTAINER, another_kind, flat, so_many, take_count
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


class Quote(NamedTuple):
    """What the player asks the price of, and what it comes to."""

    #: Each thing, how many of it, and what those are. A word that several
    #: things share ("dos cafés") is each of them in turn.
    rows: Tuple[Tuple[OrderItem, int, float], ...]
    #: All of it together, or None where the line does not say which things.
    total: Optional[float]
    #: What the bill would come to with it: "¿cuánto sería con un cruasán?"
    added: Optional[float] = None

    @property
    def answer(self) -> Optional[float]:
        """The one figure that answers the question, if one does."""
        return self.total if self.added is None else self.added

    @property
    def figures(self) -> Tuple[float, ...]:
        """Every sum that the reply may give for it, the one that answers it last."""
        return tuple(dict.fromkeys(
            each for each in (*(price for _, _, price in self.rows), self.total, self.added) if each is not None
        ))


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
    r"^(?: (?:,|:|=|son|es|eso|seran?|serian?|suman|hacen|salen?|cuestan|valen|a|por|is|are|come to|comes to|for|cost|makes?|that's"
    r"|that'll be|that|it's))+ $"
)
#: So many, and what they come to, with nothing named: "dos son 3,60 €", "two for 3.60".
_SO_MANY_ARE = re.compile(
    rf"(?<![a-z0-9'])(?P<all>(?:los|las|the|all) )?(?P<count>un par|a couple|a pair|{NUMBER})"
    r"(?: (?:de (?:ell|es|est)[oa]s|of (?:them|those|these)|unidades|piezas|juntos|juntas|en total|in total))?"
    r"(?: (?:,|:|=|eso|son|seran|serian|suman|hacen|salen|cuestan|valen|por|are|come to|for|cost|would|will|be|that's|that))+"
    rf" {_MARK}(?= )(?! (?:,|\()? ?(?:cada|la unidad|each|apiece)(?![a-z']))"
)
#: Between two prices that are for one thing each: "el té y el cruasán son 1,60 € y 1,80 €".
_AND = re.compile(r"^(?: (?:,|y|e|and|und|et|\+|mas|plus))+ $")
_APIECE = re.compile(r"(?<![a-z'])(?:cada|unidad|each|apiece)(?![a-z'])")
#: Between a price and the item after it: "1,80 € el cruasán", "1,80 € por cada cruasán".
_OF_THE_NEXT = re.compile(
    r"^(?: (?:cada|por|el|la|los|las|un|una|de|del|al|for|each|per|the|a|an))+ $"
)
#: ...or all of several: "3,60 € por el café con leche y el cruasán".
_FOR_ALL = re.compile(rf"^(?: (?:en total|in total|,|:|por|de|for|of|todo|el|la|los|las|the|tus?|your|{NUMBER}|{CONTAINER} (?:de|of)))+ $")
#: Named beside the total, and no part of it: "...y te regalo una magdalena", "3,60 €, sin el té".
_NO_PART = re.compile(
    r"(?<![a-z'])(?:regal[a-z]+|de regalo|invit[a-z]+|gratis|corre de|sin|no|menos|falta[a-z]*|falto|quit[a-z]+|cambi[a-z]+|otr[oa]s?|que viene"
    r"|proxim[oa]|manana|free|on the house|without|not|less|next|como|tanto)(?![a-z'])"
)
#: "Son 1,60 € de vuelta": what is given back, and no total.
_NO_TOTAL = r"(?! (?:de |in )?(?:vuelta|cambio|propina|descuento|mas|menos|change|back|off|more|less|tip)(?![a-z']))"
#: A sentence that is a price and says of nothing what for: "Son 1,80 €.", "Vale, me debes 3,40 €.", "OK, that'll be $7."
_PRICE_ALONE = re.compile(
    r"^(?: (?:,|:|¡|y|pues|si|vale|claro|mira|mire|perfecto|genial|estupendo|bueno|bien|muy|entonces|ahora|por supuesto|gracias|solo|eso|son|es"
    r"|seran?|serian?|van? a ser|hacen?|suman?|cuestan?|valen|salen?|quedan?|estan|a|por|te|le|os|me|debes?|cobro"
    r"|(?:el|su|un) precio(?: de)?|precio|es de|hoy|aqui|ahora mismo|l[oa]s? (?:tengo|tenemos|vendo|vendemos)|(?:lo|las?|los)(?= (?:cobro|dejo))|dejo(?: en)?|tiene[ns]?(?= un precio)"
    r"|recien (?:hech|salid|sacad)[oa]s?(?: del horno)?"
    r"|cada un[oa]|un[oa]|est[ea]|es[ea]|the price|its price|each one|one|here|today|we (?:sell|have) (?:it|them)(?: for| at)?"
    r"|and|so|well|then|yes|ok|okay|sure|right|alright|great|perfect|certainly|of course|thanks|thank you|it's|that's|that'll"
    r"|they're|it|that|this|they|is|are|will|would|be|comes?|to|costs?|only|just|you|owe))*"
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


#: On top of the bill: "¿cuánto sería con un cruasán?", "...si añado dos cruasanes?"
_ON_TOP = re.compile(
    r" (?:con|with|(?:anad|agreg|sum)[a-z]*|(?:add|adding)(?: on)?|if i (?:also )?(?:get|have|take)|mas|plus|avec|mit) $"
)


def is_on_top(text: str, name: Named) -> bool:
    """Whether ``text`` (``flat``) has ``name`` added to something: "con un cruasán", "si añades dos cruasanes"."""
    return _ON_TOP.search(take_count(text[: name.start])[2]) is not None


def counts_in(text: str, named: Sequence[Named]) -> Counted:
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
        elif not waiting and after is not None and after[0].start < until and any(
            words.match(text[end: after[0].start]) for words in (_OF_THE_NEXT, _FOR_ALL)
        ):
            listed = [after]
            for one in names[names.index(after) + 1:]:
                if one[0].start > until or not joined_on(text[listed[-1][0].end: one[0].start]):
                    break
                listed.append(one)
            if len(listed) > 1:
                taken = listed[-1][0].end
                if not any(another_kind(name, text[name.end:]) for name, _ in listed):
                    out.append(_Priced(tuple(listed), prices[which], True))
                continue
            if _OF_THE_NEXT.match(text[end: after[0].start]):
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
    rf"^(?:は|が|も|を|で|、|：|:|・|（|\(|お(?!{KANA_COUNT}|値段|価格|代金)|の?お?(?:値段|価格|代金)|税込み?|こちら|今|なら|でしたら|だったら|だと|ですと|(?P<count>{KANA_COUNT}))*$"
)
_KANA_OF_THE_NEXT = re.compile(rf"^の(?=お?{ITEM_MARK})")
#: "二つと", "と1本の": from one item to the next that the same price is for...
_KANA_AND = re.compile(rf"^(?:を|は|が)?(?P<count>{KANA_COUNT})?(?:と|や|、|も|・)+(?:{KANA_COUNT}の)?お?$")
_KANA_AFTER = re.compile(rf"^(?:を|は|が|も|、)?(?P<count>{KANA_COUNT})")
#: ...and a count before the first: "2つのおにぎりと".
_KANA_SO_MANY = re.compile(rf"(?P<count>{KANA_COUNT})の?お?$")
#: "300円でございます。", with nothing said of what for.
_KANA_PRICE_ALONE = re.compile(
    rf"^(?:はい|では|それでは|ありがとうございます|かしこまりました|承知いたしました|(?:お|ご)?(?:値段|価格|代金)(?:は|が)|税込み?(?:で|の)?|こちら(?:は|が|で)?"
    rf"|そちら(?:は|が|で)?|それ(?:は|が|で)|これ(?:は|が|で)|ただいま|現在|お?(?:一つ|1つ|ひとつ|一個|1個|一本|1本|一杯|1杯)(?:で|は|が|あたり)?|本日は?|今なら|、|,|！|!)*"
    rf"{_MARK}円(?:です|で(?:ござい|い)ます|に(?:なり|て|なって)|と(?:なり|なって)|、?お願い|、?いただき|、?頂戴)"
)
#: "一つ150円です。": for one of them.
_KANA_APIECE = re.compile(rf"(?:一つ|1つ|ひとつ|一個|1個|一本|1本|一杯|1杯)(?:あたり|につき)?(?:で|は|が|、)?{_MARK}円")
#: "千円いただきます", "千円ですね、お預かりします": the money that the player holds out.
_KANA_TAKES = re.compile(r"円(?:、?お願い|、?いただき|、?頂戴)|預か")
#: "2つで320円になります": so many, and what they come to.
_KANA_SO_MANY_ARE = re.compile(rf"(?P<count>{KANA_COUNT})(?:で|だと|なら|ですと|でしたら)(?:、|合計|合わせて|全部で)*{_MARK}円(?!＋|\+)")
_KANA_TOTAL = re.compile(rf"(?:合計|お?会計|合わせて|全部で|ご請求|総額)[^q]{{0,24}}{_MARK}円")


#: "320円＋160円": one price for each of the things before them.
_KANA_ONE_EACH = re.compile(r"(?:＋|\+|と|、|プラス|plus|\s)+")


def _kana(text: str, named: Sequence[Named], prices: Sequence[float]) -> List[_Priced]:
    places = [found.start() for found in re.finditer(ITEM_MARK, text)]
    marks = list(re.finditer(rf"{_MARK}円", text))
    out: List[_Priced] = []
    taken = -1
    for mark, found in enumerate(marks):
        if found.start() < taken:
            continue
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
            last = mark
            while len(together) > 1 and last + 1 < len(marks) and _KANA_ONE_EACH.fullmatch(text, marks[last].end(), marks[last + 1].start()):
                last += 1
            taken = marks[last].end()
            if last > mark:
                # "サンドイッチとお茶は320円＋160円でございます"
                if last - mark + 1 == len(together) and not any(name.other for name, _ in together):
                    out += [_Priced((each,), prices[ord(one.group("n")) - 97]) for each, one in zip(together, marks[mark:])]
                continue
            if not any(name.other for name, _ in together):
                gap = text[places[before[-1]] + 1: found.start()]
                out.append(_Priced(tuple(together), price, re.search(rf"{KANA_COUNT}で$", gap) is not None))
            continue
        following = _KANA_OF_THE_NEXT.match(text[found.end():])
        index = next((index for index, at in enumerate(places) if at >= found.end()), None)
        if following is not None and index is not None and not named[index].other:
            out.append(_Priced(((named[index], 0),), price))
    return out


def kana_counts_in(text: str, named: Sequence[Named]) -> Counted:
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
            if told == 1 and whole:
                many = {1}  # "un cruasán son 3,60 €", with two on the bill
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
    # Together, or only the last, which is all that may be meant: "un té y una magdalena, 1,20 €". Or each: "1,80 € el café y el cruasán".
    if any(same(price, fit) for fit in (*sums, *fits[-1])) or all(any(same(price, fit) for fit in each) for each in fits):
        return None
    shown, called = format_amount(price, order.unit), " + ".join(name.item.label for name, _ in names)
    named = {item.id for items, _ in said for item in items}
    if same(price, order.total(tab)):
        rest = ", ".join(item.label for item in order.items if tab.get(item.id) and item.id not in named)
        if not rest:
            if len(names) == 1 and not (names[0][1] and whole) or any(len(items) > 1 for items, _ in said):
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


def _not_the_bill(
    order: Order, members: Mapping[str, Sequence[str]], tab: Mapping[str, int], line: str, counted: Counted, price: float,
) -> Optional[Misstated]:
    """What is wrong with a sentence that gives the bill's total, a ``price``, for things that are not the bill.

    "Tres tostadas son 5,00 €", with two of them on it: the figure is right,
    and the customer has had two.
    """
    for name, told in counted:
        there = sum(tab.get(item, 0) for item in members.get(name.item.id, (name.item.id,)))
        told = told or int(ITEM_MARK not in line and one_of(line[: name.start], name))
        if told in (0, there) and there:
            continue
        shown, label = format_amount(price, order.unit), name.item.label
        has = ", ".join(f"{count} × {item.label}" for item in order.items for count in [tab.get(item.id, 0)] if count)
        return Misstated(
            TOTAL, name.item.id.lstrip("*"), f"the reply gives {shown} for {told or 1} × {label}, and what comes to that is the bill: {has}",
        )
    return None


def _so_many_are(line: str, prices: Sequence[float], japanese: bool) -> List[Tuple[int, float, bool]]:
    """Each "dos son 3,60 €" in ``line``: how many, what they come to, and whether it is said of "los dos"."""
    out: List[Tuple[int, float, bool]] = []
    for found in (_KANA_SO_MANY_ARE if japanese else _SO_MANY_ARE).finditer(line):
        count = value(found.group("count")) if japanese else so_many(f" {found.group('count')} ") or 0
        if count > 1:
            out.append((count, prices[ord(found.group("n")) - 97], not japanese and found.group("all") is not None))
    return out


def _so_many_not_so(
    order: Order, line: str, prices: Sequence[float], japanese: bool, candidates: Collection[str], total: float,
) -> Optional[Misstated]:
    """What is wrong with a price said of so many with nothing named: "two are 1,80 €", of croissants at 1,80 € each.

    ``candidates`` are the items the talk is of, any of which it may be said
    of; where there is none, it may be of anything on the menu.
    """
    items = [item for item in order.items if item.id in candidates] or list(order.items)
    for count, price, each_of_them in _so_many_are(line, prices, japanese):
        if count > _MANY * 2 or same(price, total):
            continue
        if each_of_them and any(same(price, item.price) for item in items):
            continue  # "los dos cuestan 1,80 €": each of the two
        if not any(same(price, fit) for fit in _what_come_to(items, count)):
            shown = format_amount(price, order.unit)
            costs = ", ".join(f"{item.label} is {format_amount(item.price, order.unit)}" for item in items[:4])
            return Misstated(PRICE, "", f"the reply says that {count} come to {shown}, and they do not: one {costs}")
    return None


class _Sentence(NamedTuple):
    """A sentence of the character's, and what it says of its prices."""

    text: str
    japanese: bool
    #: As it is read: each price a mark, and in Japanese each name as well.
    line: str
    counted: Counted
    said: List[_Priced]
    prices: List[float]


def _sentences(order: Order, text: str, guard: NumberGuard) -> List[_Sentence]:
    out: List[_Sentence] = []
    for sentence in split_sentences(straighten(text)):
        japanese = is_japanese(order, fold(sentence))
        marked, prices = _marked(sentence, guard, japanese)
        if japanese:
            line, named = compact(order, fold(marked))
            counted, said = kana_counts_in(line, named), _kana(line, named, prices)
        else:
            line = flat(fold(marked))
            counted = counts_in(line, with_families(order, line))
            said = _spaced(line, counted, prices)
        out.append(_Sentence(sentence, japanese, line, counted, said, prices))
    return out


def rightly_added(order: Order, text: str, guard: NumberGuard, talk: Collection[str]) -> Tuple[float, ...]:
    """The sums that the character's ``text`` works out by itself, and gets right: "dos son 3,60 €", of croissants.

    ``talk`` is the items it may be said of. Only what the text says is for so
    many: "son 3,60 €" does not say what for.
    """
    items = [item for item in order.items if item.id in talk]
    out: List[float] = []
    for sentence in _sentences(order, text, guard) if items else ():
        for count, price, _ in _so_many_are(sentence.line, sentence.prices, sentence.japanese):
            if any(same(price, item.price * count) for item in items):
                out.append(price)
        for each in sentence.said:
            name, count = each.names[0]
            if len(each.names) == 1 and count > 1 and any(
                item.id == name.item.id and same(each.price, item.price * count) for item in items
            ):
                out.append(each.price)
    return tuple(out)


#: What asks for a price, of whatever it is that the talk is of. "Vale, un cortado" asks nothing.
_HOW_MUCH = re.compile(
    r"(?<![a-z'])(?:cuantos?|precios?|cuestan?|valen|(?:que|cuanto) vale|a como|how much|price[ds]?|costs?|combien|prix|wie viel|preis"
    r"|ikura)(?![a-z'])"
    r"|いくら|値段|価格|何円"
)
#: How many of each thing a price may be for, where nothing says.
_UP_TO = 6


def asks_a_price(text: str) -> bool:
    """Whether the player's line asks what something costs."""
    return _HOW_MUCH.search(fold(straighten(text))) is not None


#: Asked with the total, and no invitation to order more: "¿Con tarjeta o en efectivo?", "¿Quieres que te lo lleve?", "袋はご利用ですか？".
_WHILE_PAYING = re.compile(
    r"(?<![a-z'])(?:tarjeta|efectivo|metalico|pag(?:as|a|ar|ais|an|o)|bolsa|ticket|recibo|cambio|suelto|card|cash|pay(?:ing)?|bag|receipt"
    r"|para (?:llevar|tomar aqui|comer aqui)|(?:te|le|os|les) (?:l[oa]s? )?(?:cobro|llevo|envuelvo|caliento)|cobro"
    r"|(?:quieres?|quereis|quieren) que (?:te|le|os|les|se) (?:l[oa]s? )?(?:lleve|traiga|escriba|imprima|pase|cobre|apunte|envuelva|meta|guarde|caliente)"
    r"|(?:esta|todo|(?:te|le) parece) bien|correcto|de acuerdo|to go|for here|is that (?:ok|okay|alright|all right|right))(?![a-z'])"
    r"|カード|現金|支払|袋|レシート|ポイント|温め|箸|お持ち帰り|お召し上がり|よろしいですか$"
)

#: ...unless it goes on to ask for more: "¿Te pongo algo más, o te cobro?"
_INVITES_MORE = re.compile(r"(?<![a-z'])(?:algo (?:mas|de|para)|alguna cosa|otra cosa|(?:any|some)thing else)(?![a-z'])|ほか|他に|何か")


def gives_total(order: Order, text: str, guard: NumberGuard, tab: Mapping[str, int]) -> bool:
    """Whether the character's ``text`` tells what the whole bill (``tab``) comes to and asks for no more: "Son 5,40 €, por favor.".

    A price right after a name is of that: "¿El cruasán? Son 1,80 €."
    """
    total = order.total(tab)
    given = False
    #: Whether what the sentence before named is not all there is on the bill.
    of_some = False
    for sentence, japanese, line, counted, _, prices in _sentences(order, text, guard):
        if is_question(sentence) and (_WHILE_PAYING.search(line) is None or _INVITES_MORE.search(line) is not None):
            return False
        if japanese:
            says = _KANA_TOTAL.search(line) or (_KANA_PRICE_ALONE.match(line) if not of_some else None)
        else:
            alone = _PRICE_ALONE.match(line) if not of_some else None
            alone = alone if alone is not None and _SAYS_IT_IS.search(line[: alone.end()]) is not None else None
            says = None if _IF.search(line) is not None else _TOTAL_IS.search(line) or _IN_TOTAL.search(line) or alone
        given = given or says is not None and not counted and same(prices[ord(says.group("n")) - 97], total)
        if counted:
            of_some = {name.item.id for name, _ in counted} != set(tab)
    return given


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
    talk: Optional[Collection[str]] = None, heard: Sequence[float] = (), quote: Optional[Quote] = None,
    asked_of: Collection[str] = (),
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
    the note that was held out. ``quote`` is what the player asks the price of
    (``bill_quote.py``): "son 1,80 €" is no answer to what two croissants cost.
    ``asked_of`` is what it asks the price of one of, and "son 3 €" none to
    what a cortado costs, though two of those come to it.
    """
    members = {family.id: family.members for family in families(order)}
    total = order.total(tab)
    quoted = quote.figures if quote is not None else ()
    #: What may be called the total.
    in_all = (total, *(quoted if quote is None or quote.answer is None else (quote.answer,)))
    #: What the sentence before named, and whether it asked about it.
    about: Counted = ()
    asked = False
    each_one = {item.price: item for item in order.items if item.id in asked_of} if not giving else {}
    for sentence, japanese, line, counted, said, prices in _sentences(order, text, guard):
        of_talk = False
        if japanese:
            called, alone, apiece = _KANA_TOTAL.search(line), _KANA_PRICE_ALONE.match(line), _KANA_APIECE.search(line) is not None
            told = _KANA_TAKES.search(fold(text)) is None
        else:
            counted = tuple(each for each in counted if not another_kind(each[0], line[each[0].end:]))
            maybe = _IF.search(line) is not None or not giving and _WOULD_BE.search(line) is not None
            called = None if maybe else _TOTAL_IS.search(line) or _IN_TOTAL.search(line)
            alone, apiece = None if maybe else _PRICE_ALONE.match(line), _APIECE.search(line) is not None
            told = alone is not None and _SAYS_IT_IS.search(line[: alone.end()]) is not None
        maybe_alone = alone if japanese else _PRICE_ALONE.match(line)
        if quoted and maybe_alone is not None and not (counted or about or apiece):
            # "Serían 1,80 €."
            price = prices[ord(maybe_alone.group("n")) - 97]
            answers = quoted if quote is None or quote.total is None or len(prices) > 1 else tuple(
                each for each in (quote.total, quote.added) if each is not None
            )
            if not any(same(price, each) for each in (*answers, *((total,) if giving else ()), *facts, *heard)):
                shown = format_amount(price, order.unit)
                comes = " or ".join(format_amount(each, order.unit) for each in quoted[-1:])
                return Misstated(PRICE, "", f"the reply gives {shown} for what the customer asks about, and that comes to {comes}")
        of_one = maybe_alone if maybe_alone is not None and (quote is None or apiece) else None
        if of_one is not None and not counted and (not about or apiece):
            # "Cuesta 1,50 €.", "Son 1,50 € cada uno.": of the one thing that was asked about, or named just before.
            ones = each_one
            if not ones and apiece:
                these = {id_ for name, _ in about for id_ in members.get(name.item.id, (name.item.id,))} or set(talk or ()) or {
                    item.id for item, _, _ in (quote.rows if quote is not None else ())
                }
                ones = {item.price: item for item in order.items if item.id in these}
            said_of = prices[ord(of_one.group("n")) - 97]
            if ones and not any(same(said_of, each) for each in (*ones, *facts)) and (told or apiece or not any(same(said_of, each) for each in heard)):
                costs = ", ".join(f"{item.label} is {format_amount(item.price, order.unit)}" for item in ones.values())
                return Misstated(PRICE, "", f"the reply gives {format_amount(said_of, order.unit)} for what the customer asks about, and {costs}")
        price = prices[ord(alone.group("n")) - 97] if alone is not None else 0.0
        # "¡Marchando un té! Son 3,40 €.", with a croissant there already, is what it all comes to by now.
        if alone is not None and not told and any(same(price, figure) for figure in heard):
            alone = None
        if alone is not None and called is None and not counted and not same(price, total):
            if giving and not asked and not apiece:
                called = alone
            elif talk is not None and not (about or asked or apiece) and not any(same(price, fact) for fact in facts):
                called = None if _could_cost(order, talk, price) else alone
                of_talk = called is not None and bool(talk)
            elif len(about) == 1 or len(about) > 1 and len(prices) == 1 and not asked and not apiece and all(
                tab.get(name.item.id) for name, _ in about
            ):
                said = [_Priced(about, price)]
        if called is not None and not any(same(price, each) for price in prices for each in in_all):
            shown = format_amount(prices[ord(called.group("n")) - 97], order.unit)
            if of_talk and called is alone:
                # "El precio es 1,50 €.", asked about something else.
                costs = ", ".join(f"{item.label} is {format_amount(item.price, order.unit)}" for item in order.items if item.id in set(talk or ()))
                return Misstated(PRICE, "", f"the reply gives {shown} for what the customer asks about, and {costs}")
            comes = f"the bill comes to {format_amount(total, order.unit)}" if total else "nothing is on the bill yet"
            return Misstated(TOTAL, "", f"the reply gives {shown} as the total, and {comes}")
        of = {item for name, _ in (*counted, *about) for item in members.get(name.item.id, (name.item.id,))} | set(talk or ())
        many = _so_many_not_so(order, line, prices, japanese, of, total) if prices else None
        if many is not None:
            return many
        if (
            giving and quote is None and counted and len(prices) == 1 and same(prices[0], total) and not is_question(sentence)
            and (japanese or not (maybe or apiece or _NO_PART.search(line)))
        ):
            wrong = _not_the_bill(order, members, tab, line, counted, prices[0])
            if wrong is not None:
                return wrong
        for each in said:
            if any(same(each.price, fact) for fact in facts):
                continue
            if same(each.price, total) and len(each.names) == 1 and not japanese and is_on_top(line, each.names[0][0]) and (
                each.names[0][1] in (0, sum(tab.get(item, 0) for item in members.get(each.names[0][0].item.id, (each.names[0][0].item.id,))))
            ):
                continue  # "Con el café con leche, son 3,60 €": with what there was before
            if quote is not None and quote.added is not None and same(each.price, quote.added) and not japanese and (
                is_on_top(line, each.names[0][0])
            ):
                continue  # "Con dos cruasanes serían 5,40 €": with what is on the bill
            wrong = _not_so(order, members, tab, each)
            if wrong is not None:
                return wrong
        if counted:
            about, asked = counted, is_question(sentence)
        elif prices or is_question(sentence):
            about, asked = (), False
    return None
