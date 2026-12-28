# SPDX-License-Identifier: Apache-2.0
"""What the character's own line says of the bill that is not so.

The bill is code's, and a model can say otherwise all the same: "¡Marchando un
café solo!" to a player who has just taken it off. The total would still be
right, and the player would no longer believe it. So four things are read,
where the line says them outright: that an item is on its way, that one has
been taken off, that the bill has what is named and nothing else, and what the
order is, said over ("¡Muy bien! Un café con leche y un cruasán. ¿Algo más?").
What the line offers, recommends or gives the price of claims nothing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Collection, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from .bill_asked import NOD, joined_on
from .bill_families import families, with_families
from .bill_kana import ITEM_MARK, KANA_COUNT, KANA_SOME, compact, is_japanese, led_by, value
from .bill_names import Named
from .bill_spaced import another_kind, flat, take_count
from .model import Order
from .text import fold, is_question, split_sentences, straighten

#: What a line can say of the bill.
SERVES = "serves"
TAKES_OFF = "takes off"
ONLY = "only"
COUNTS = "counts"


@dataclass(frozen=True)
class Misstated:
    """Something the line says of the bill that is not so. ``item`` is what it is said of, where that is one item.

    ``earlier``: it takes the next sentence to know what this one says. "¡Una
    napolitana!" may be an offer, and is none before "¿Algo más?".
    """

    says: str
    item: str
    text: str
    earlier: bool = False


# ---------------------------------------------------------------------------
# Spanish, English, French, German
# ---------------------------------------------------------------------------

_YOU = r"(?:(?:te|le|os|les) )?"
#: Up to an item that is on its way: "marchando", "aquí tienes", "enseguida te traigo".
_SERVES_BEFORE = re.compile(
    r"(?<![a-z'])(?:marchando|en marcha|sale|aqui (?:tienes?|teneis|tienen|va|esta|estan)|ahi (?:tienes?|va)"
    rf"|{_YOU}(?:pongo|ponemos|traigo|sirvo|preparo|llevo|apunto|anoto|anado|sumo)"
    rf"|{_YOU}(?:he|hemos) (?:puesto|anadido|apuntado|anotado|sumado)|(?:apuntad|anotad|anadid)[oa]s?"
    r"|coming (?:right )?up|here(?:'s| is| are| you (?:go|are))|i(?:'ll| will) (?:get|bring|fetch|make|pour)(?: you)?"
    r"|i(?:'ve| have) (?:added|put (?:in|down))|voici|voila|je vous (?:apporte|mets|sers|prepare)"
    r"|hier (?:ist|sind|kommt)|ich bringe(?: ihnen)?)"
    r"(?: (?:,|:|¡|tambien|also|aqui|entonces|then|pues|ya))* $"
)
#: ...and after it: "un cruasán, marchando", "one bagel coming right up".
_SERVES_AFTER = re.compile(
    r"^(?: (?:,|¡|ya|esta|estan|is|are))* (?:marchando|en (?:marcha|camino)|(?:apuntad|anotad|anadid)[oa]s?"
    r"|coming (?:right )?up|on (?:its|the|their) way)(?![a-z'])"
    # "El café solo está listo", "your bagel is ready"
    r"|^(?: (?:,|ya))* (?:esta|estan|is|are)(?: (?:ya|casi|now|already|almost))* (?:list[oa]s?|preparad[oa]s?|servid[oa]s?"
    r"|ready|served)(?![a-z'])"
)
#: "Un té y un cruasán, entonces.": nothing but the items, said over as the order.
_SO_BEFORE = re.compile(
    r"^(?: (?:,|¡|!|perfecto|vale|muy bien|genial|estupendo|de acuerdo|claro|bueno|perfect|great|okay|ok|right))*"
    r"(?P<so>(?: (?:,|entonces|so|then))*) $"
)
_SO_AFTER = re.compile(r"^(?P<so>(?: (?:,|entonces|then))*)(?: [.!…]| ?$)")
_SO = re.compile(r" (?:entonces|so|then)(?= |$)")

_OFF = r"(?:quitad|cancelad|anulad|eliminad|retirad|borrad)[oa]s?"
_OFF_BEFORE = re.compile(
    rf"(?<![a-z'])(?:sin|fuera|{_OFF}|{_YOU}(?:quito|quitamos|cancelo|anulo|elimino|retiro|borro)"
    rf"|{_YOU}(?:he|hemos) (?:quitado|cancelado|anulado|eliminado|retirado|borrado)|without|no more"
    r"|i(?:'ve| have)? (?:taken off|took off|removed|cancel(?:l)?ed)|i took)(?: (?:,|:|¡|ya|now))* $"
)
_OFF_AFTER = re.compile(
    rf"^(?: (?:,|¡|ya|esta|estan|queda|quedan|is|are|now))* (?:{_OFF}|fuera|taken off|removed|cancel(?:l)?ed|off (?:the|your)"
    r"|no (?:esta|estan|va|van) en (?:el|tu|su|la) (?:pedido|cuenta))(?![a-z'])"
)
#: "I took the bagel": away, and not to the table.
_TOOK = re.compile(r"(?<![a-z'])i took(?: |$)")
_AWAY = re.compile(r"^(?: (?:off|away))(?![a-z'])")

#: What makes it something that is only said to be possible, or denied.
_IF = re.compile(
    r"(?<![a-z'])(?:si (?:quier|querei|te |le |os |lo |prefier|gust|dese|necesit)[a-z]*|cuando (?:quiera|guste|dig)[a-z]*"
    r"|puedo|podemos|podria|if you|whenever you|i can|i could|when you)(?![a-z'])"
)
_NOT = re.compile(
    r"(?<![a-z'])(?:no|nunca|ni|todavia no|aun no|not|never|don't|won't|can't|haven't|hasn't|isn't)"
    r"(?: (?:te|le|os|les|lo|la|los|las|he|hemos|yet|added|i))* ?$"
)

#: "Solo tienes la napolitana", "just the bagel, then": up to the name.
_HAVE = (
    r"(?:tienes?|teneis|llevas?|te quedas con|te queda|te quedan|le queda|le quedan|has pedido|ha pedido|you have"
    r"|you've got|that leaves(?: you with)?|you're left with)"
)
_ONLY_WORD = r"(?:solo|solamente|unicamente|nada mas que|just|only)"
_ARTICLE = r"(?: (?:un|una|unos|unas|el|la|los|las|tu|tus|su|sus|a|an|the|your|\d{1,2}|dos|tres|two|three))*"
_ONLY_BEFORE = re.compile(
    rf"(?<![a-z'])(?:(?:{_ONLY_WORD}(?: {_HAVE})?|you {_ONLY_WORD} have|{_HAVE} {_ONLY_WORD}){_ARTICLE}"
    # "Solo queda el té"; and not "solo queda una tarta", which is what there is to sell.
    rf"|{_ONLY_WORD} (?:quedan?|there's|there is) (?:el|la|los|las|tus?|sus?|the|your)) $"
)
#: ...and nothing after it that says of what: "solo tienes la napolitana para comer".
_ONLY_AFTER = re.compile(
    r"^(?: (?:,|entonces|pues|vale|ahora|then|now|en (?:la cuenta|(?:tu|el|su) pedido)|on (?:the|your) (?:bill|order)"
    # "...por 1,60 €"
    r"|nada mas|por ahora|de momento|(?:(?:a|por|for|at|que (?:son|es|cuesta)) )?[$€]?\d+(?:[.,]\d+)?(?: (?:€|euros?|eur))?))*"
    r"(?: [.!…]| ?$)"
)
#: "¡Muy bien! Tienes un café solo y un cruasán.": up to the first of what is said over as the order.
_OVER_BEFORE = re.compile(
    r"^(?: (?:,|¡|!|:|perfecto|vale|muy bien|bien|genial|estupendo|de acuerdo|claro|claro que si|por supuesto|bueno|hecho|listo"
    r"|entendido|si|pues|y|entonces|ahora|en total|a ver|repito|te repito|para confirmar|(?:tu|su|el) pedido|la cuenta"
    r"|perfect|great|right|alright|sure|of course|got it|very good|good|ok|okay|so|then|and|to confirm|your order|in total))*"
    rf"(?P<has>(?: (?:ya )?(?:{_HAVE}|{_YOU}(?:pondre|traere|servire|preparare)|{_YOU}voy a (?:poner|traer|servir|preparar)"
    r"|voy a (?:poner|traer|servir|preparar)(?:te|le|os|les)|es|son|queda en|is|are|you ordered|i have|i've got|i'll have))?)"
    r"(?: (?:,|:|¡|pues|entonces|then))* $"
)
#: ...and after the last. ``for`` is said of nothing but an order: "un cruasán para ti", "un té, como pediste".
_OVER_AFTER = re.compile(
    r"^(?P<for>(?: (?:,|para (?:ti|usted|vosotros|ustedes|llevar|tomar aqui|(?:tu|su) [a-z]+)|for you|to go|como (?:pediste|has pedido"
    r"|dijiste|me (?:pediste|dices))|as you (?:said|asked|ordered)|en total|in total|nada mas|sin mas|y nada mas|and that's (?:it|all)"
    r"|en (?:la cuenta|(?:tu|el|su) pedido)|on (?:the|your) (?:bill|order)))*)"
    r"(?: (?:,|entonces|pues|vale|claro|ahora|por favor|por ahora|de momento|tambien|then|now|too|also|as well))*"
    r"(?: [.!…]| ?$)"
)
#: "Tienes dos cafés y un té, y la cuenta son 5,20 €."
_OVER_AND = re.compile(r"^(?: ,)? (?:y (?:la cuenta|el total|son|todo)|and (?:the|your) (?:bill|total)|por \d|: |son \d|en total)")
#: How each of them is named there: "un té", "el té". "Cruasanes y napolitanas" is what there is to have.
_ITS_ARTICLE = re.compile(r"(?<![a-z'])(?:el|la|los|las|tus?|sus?|the|your) $")
#: The next sentence, where the first is no offer: "¿Algo más?", "¿Todo bien?"
_NOW_WHAT_ELSE = re.compile(
    r"^(?: (?:y|,|¿|¡))* (?:algo mas|que mas|alguna cosa mas|(?:(?:te|le) )?(?:quieres?|pongo|deseas?|querias?|traigo|apetece|gustaria"
    r"|necesitas?) (?:algo|alguna cosa) mas|(?:eso )?es todo|nada mas|todo (?:bien|correcto)|correcto|esta (?:bien|todo)|es (?:asi|correcto)"
    r"|anything else|is that (?:all|right|everything|correct)|will that be all|something else)(?![a-z'])"
)
#: ...and where it is one: "¿Te apetece?", "Están recién hechos."
_AS_AN_OFFER = re.compile(
    r"^(?: (?:y|,|¿|¡|que|a ti))* (?:(?:te|le|os) (?:apetecen?|gustarian?|interesan?|l[oa]s? (?:pongo|traigo|preparo|apunto)|parecen?|van?)"
    r"|(?:los?|las?) (?:quieres?|pongo|probamos)|quieres? (?:probar|uno|una|un poco)|parecen?|(?:esta|estan|son|es) (?:recien|muy|buen|delicios"
    r"|riqu|ric|nuestr|mi |mis |lo mejor)|(?:how|what) (?:does|do|about|would)|would you|do you want|it's|they're|sounds?)"
    r"|^(?: (?:,|son|a|por|y))* [$€]?\d"
)
#: "Un té de naranja natural": what kind of it, up to the price or the end.
_OF_WHAT_KIND = re.compile(r"^ de [a-z']+(?: natural(?:es)?)?(?= )")


def _told(sentence: str) -> str:
    """What a ``flat`` sentence says and does not ask: "solo la napolitana, ¿vale?" says the first part."""
    out = " " + " ".join(re.sub(r" ¿[^?]*\?(?= )", " ", sentence).split()) + " "
    if " ? " not in out:
        return out
    before, _, last = out[: out.rindex(" ? ")].rpartition(" , ")
    return f"{before} " if before and "?" not in before and NOD.match(f" {last} ") else " "


def _lists(text: str, named: List[Named]) -> List[List[Named]]:
    """The items ``text`` names, those that "y" and commas join in one list each."""
    out: List[List[Named]] = []
    for name in named:
        if out and joined_on(text[out[-1][-1].end: name.start]):
            out[-1].append(name)
        else:
            out.append([name])
    return out


#: "Un cruasán para ti y otro para tu amiga": more of it to come, unnamed.
_AND_ANOTHER = re.compile(
    r"(?<![a-z'])(?:y|and|et|und|plus|mas) (?:(?:el|la|the) )?(?:otr[oa]s?|un[oa]|another|one|un autre|une autre|noch)(?![a-z'])"
)


def _miscounted(
    counts: Sequence[Tuple[Named, Optional[int]]], members: Mapping[str, Set[str]], bill: Mapping[str, int],
    ordered: Mapping[str, int], opened: Collection[str],
) -> Optional[Misstated]:
    """An item that is said to be on its way in another number than the bill has of it, or the line ordered.

    ``counts`` is what one list names, each with how many of it: None where
    that is left open ("los cruasanes", "unos churros", "otro té"). "¡Marchando
    un cruasán y dos cruasanes!" is three.
    """
    sums: Dict[str, Optional[int]] = {}
    names: Dict[str, Named] = {}
    for name, count in counts:
        before = sums.get(name.item.id, 0)
        sums[name.item.id] = None if count is None or before is None else before + count
        names.setdefault(name.item.id, name)
    for item, count in sums.items():
        these = members.get(item, {item})
        if count is None or item in opened or not these.isdisjoint(opened):
            continue
        have, new = (sum(tab.get(each, 0) for each in these) for tab in (bill, ordered))
        if count not in (have, new):
            label = names[item].item.label
            return Misstated(
                COUNTS, item.lstrip("*"), f"the reply says that {count} × {label} are on their way, and the bill has {have} × {label}",
            )
    return None


def _said_over(text: str, listed: Sequence[Named], named: Sequence[Named], follows: str) -> Tuple[bool, bool]:
    """Whether ``text`` says the order over, and whether only ``follows``, the next sentence, tells.

    One thing alone may be an offer ("¡Un cruasán! Está recién hecho."). Two
    are the order, unless what follows makes them one ("¿Te apetecen?").
    """
    if len(listed) != len(named):
        return False, False
    leads = [text[at: name.start] for at, name in zip([0, *(name.end for name in listed)], listed)]
    counts = [take_count(lead) for lead in leads]
    tail = text[listed[-1].end:]
    opens, closes = _OVER_BEFORE.match(counts[0][2]), _OVER_AFTER.match(tail)
    has = opens is not None and bool(opens.group("has").strip())
    if opens is None or closes is None and not (has and _OVER_AND.match(tail)):
        return False, False
    if any(more or not count and _ITS_ARTICLE.search(lead) is None for lead, (count, more, _) in zip(leads, counts)):
        return False, False
    if not any(count for count, *_ in counts) or _AS_AN_OFFER.match(follows):
        return False, False
    if has or closes is not None and closes.group("for").strip(" ,") or len(listed) > 1 or any((count or 0) > 1 for count, *_ in counts):
        return True, False
    return _NOW_WHAT_ELSE.match(follows) is not None, True


def _spaced(
    order: Order, text: str, bill: Mapping[str, int], moved: Collection[str], opened: Collection[str], leaving: Collection[str],
    ordered: Optional[Mapping[str, int]], follows: str = "",
) -> Optional[Misstated]:
    members = {family.id: set(family.members) for family in families(order)}

    def ids(name: Named) -> Set[str]:
        return members.get(name.item.id, {name.item.id})

    def so_many(name: Named) -> Optional[int]:
        """How many of it are said, where that is said, and not only how many more."""
        count, more, _ = take_count(text[: name.start])
        return None if more else count or None

    named = [name for name in with_families(order, text) if not another_kind(name, text[name.end:])]
    for listed in _lists(text, named):
        first, last = listed[0], listed[-1]
        count, more, lead = take_count(text[: first.start])
        tail = text[last.end:]
        if _IF.search(text) is not None:
            continue
        if _ONLY_BEFORE.search(text[: first.start]) is not None and _ONLY_AFTER.match(_OF_WHAT_KIND.sub("", tail)) is not None:
            said = {item for name in named for item in ids(name)}
            rest = [item for item in bill if item not in said]
            if rest:
                return Misstated(ONLY, "", f"the reply says that is all on the bill, and it has {_labels(order, rest)} as well")
            for name in listed:
                if not any(bill.get(item) or item in opened for item in ids(name)) and name.item.id not in opened:
                    return Misstated(
                        SERVES, name.item.id.lstrip("*"), f"the reply says that {name.item.label} is on the bill, and it is not",
                    )
            continue
        taken = _OFF_BEFORE.search(lead)
        off = taken is not None or _OFF_AFTER.match(tail) is not None
        if taken is not None and _TOOK.search(taken.group(0)) is not None:
            off = _AWAY.match(tail) is not None
        if off:
            if more or taken is not None and _NOT.search(lead[: taken.start()]) is not None:
                continue
            for name in listed:
                still = [item for item in ids(name) if bill.get(item)]
                if name.item.id not in members and still and name.item.id not in moved:
                    return Misstated(
                        TAKES_OFF, name.item.id,
                        f"the reply says that {name.item.label} is off the bill, and it is still on it",
                    )
            continue
        coming, comes = _SERVES_BEFORE.search(lead), _SERVES_AFTER.match(tail)
        if coming is not None and _NOT.search(lead[: coming.start()]) is not None:
            continue
        over = by_next = False
        if coming is None and comes is None:
            opens, closes = _SO_BEFORE.match(lead), _SO_AFTER.match(tail)
            if opens is None or closes is None or _SO.search(opens.group("so") + " " + closes.group("so")) is None:
                over, by_next = _said_over(text, listed, named, follows)
                if not over:
                    continue
        if not over and re.match(r"^ (?:\(|a |por |son |, )?\d", tail) or (
            not over and comes is None and re.match(r"^ (?:son|es|cuestan?|sale|salen|is|are) ", tail)
        ):
            continue  # "Aquí tienes: cruasán, 1,80 €": what is on the menu
        for name in listed:
            if not any(bill.get(item) or item in opened for item in ids(name)) and name.item.id not in opened:
                says = "part of the order" if over else "on its way"
                return Misstated(
                    SERVES, name.item.id.lstrip("*"),
                    f"the reply says that {name.item.label} is {says}, and it is not on the bill", earlier=by_next,
                )
            if len(named) == 1 and leaving and ids(name) <= set(leaving):
                return _on_its_way_out(name)
        if ordered is not None and _AND_ANOTHER.search(tail) is None:
            wrong = _miscounted([(name, so_many(name)) for name in listed], members, bill, ordered, opened)
            if wrong is not None:
                # "Un cruasán para ti y un cruasán para tu amiga": two in all.
                there = {name.item.id for name in listed}
                every = [name for name in named if name.item.id in there]
                if len(every) > len(listed):
                    wrong = _miscounted([(name, so_many(name)) for name in every], members, bill, ordered, opened)
            if wrong is not None:
                return wrong
    return None


def _on_its_way_out(name: Named) -> Misstated:
    return Misstated(
        SERVES, name.item.id.lstrip("*"),
        f"the reply says that {name.item.label} is on its way, and the customer is taking something off the bill "
        "that may be just that",
    )


# ---------------------------------------------------------------------------
# Japanese
# ---------------------------------------------------------------------------

_KANA_DONE = r"(?:し|いたし)?(?:ます|ました)"
_KANA_SERVES = re.compile(
    rf"^(?:を|も)?(?:{KANA_COUNT})?(?:を)?、?(?:どうぞ|(?:お持ち|ご用意|お渡し|お入れ|お取り|お付け|追加)(?:し|いたし)(?:ます|ました)|承り)"
    r"|^(?:が|は|も)?(?:もう)?でき(?:あがり)?ました"
    # "お茶を二本でございます", said over as the order.
    rf"|^(?:を|が|は|も)?{KANA_COUNT}(?:で(?:ございます|す|したら)|ですね|になります|、?(?:以上|かしこまりました|承知|(?:で|が)?、?ご注文))"
)
#: "おにぎり二つですね？": the order said over, and only then a question.
_KANA_IS_IT = re.compile(rf"{KANA_COUNT}(?:(?:です|でございます)ね|、?以上で)[^。?？]*[?？]?$")
#: "二つのおにぎりでございます": the count before the name, and what ends the line after it.
_KANA_SO_MANY_OF = re.compile(rf"(?:{KANA_COUNT})の$")
_KANA_IS = re.compile(r"^(?:で(?:ございます|す|したら)|になります)")
_KANA_OFF = re.compile(
    rf"^(?:を|は)?(?:{KANA_COUNT})?(?:を|は)?、?(?:お?(?:キャンセル|取り消|取りやめ)|お?外|お?下げ){_KANA_DONE}"
)
_KANA_ONLY = re.compile(rf"^(?:{KANA_COUNT})?だけ(?:です|でございます|になります)")
_KANA_LISTED = re.compile(rf"^(?:を|は)?(?:{KANA_COUNT})?(?:と|や|、|も|・)+$")


#: How many, before the name ("二つのおにぎり") or after it ("おにぎりを二つ").
_KANA_COUNT_BEFORE = re.compile(rf"(?P<n>{KANA_COUNT})の$")
_KANA_COUNT_AFTER = re.compile(rf"^(?:を|が|は|も)?(?:(?P<some>{KANA_SOME})|(?P<n>{KANA_COUNT}))")


def _kana(
    order: Order, folded: str, bill: Mapping[str, int], moved: Collection[str], opened: Collection[str], leaving: Collection[str],
    ordered: Optional[Mapping[str, int]],
) -> Optional[Misstated]:
    text, named = compact(order, folded)
    if not named:
        return None
    places = [found.start() for found in re.finditer(ITEM_MARK, text)]
    gaps = [text[at + 1: until] for at, until in zip(places, [*places[1:], len(text)])]
    gaps = [gap[: len(gap) - len(led_by(gap))] for gap in gaps[:-1]] + gaps[-1:]  # "おにぎりを二つと、梅の"
    said = {name.item.id for name in named}
    praised = re.search(r"おすすめ|お勧め|オススメ|人気", text) is not None
    if _KANA_ONLY.match(gaps[-1]) and "残" not in text:
        rest = [item for item in bill if item not in said]
        if rest:
            return Misstated(ONLY, "", f"the reply says that is all on the bill, and it has {_labels(order, rest)} as well")
        return None
    for index, name in enumerate(named):
        until = index
        while until + 1 < len(named) and _KANA_LISTED.match(gaps[until]):
            until += 1  # "おにぎりとお茶をどうぞ": what is said of the last is said of both
        if name.other:
            continue
        item, label = name.item.id, name.item.label
        if _KANA_OFF.match(gaps[until]) and bill.get(item) and item not in moved:
            return Misstated(TAKES_OFF, item, f"the reply says that {label} is off the bill, and it is still on it")
        counted = until == index and _KANA_SO_MANY_OF.search(text[: places[index]]) and _KANA_IS.match(gaps[index])
        if (counted or _KANA_SERVES.match(gaps[until])) and not praised and item not in opened:
            if not bill.get(item):
                return Misstated(SERVES, item, f"the reply says that {label} is on its way, and it is not on the bill")
            if len(named) == 1 and item in leaving:
                return _on_its_way_out(name)
            if ordered is not None:
                # "鮭のおにぎりを二つと、梅のおにぎりを一つですね。": three in all.
                these = [(other, _kana_count(text[: places[at]], gaps[at])) for at, other in enumerate(named) if other.item.id == item]
                wrong = _miscounted(these, {}, bill, ordered, opened)
                if wrong is not None:
                    return wrong
    return None


def _kana_count(ahead: str, behind: str) -> Optional[int]:
    """How many of an item its line says, before its name or after it. None where that is not said, or said twice."""
    before, after = _KANA_COUNT_BEFORE.search(ahead), _KANA_COUNT_AFTER.match(behind)
    count = value(before.group("n")) if before is not None else 0
    if after is not None and after.group("n") is not None:
        count = 0 if count else value(after.group("n"))
    return count or None


def _labels(order: Order, items: Collection[str]) -> str:
    return ", ".join(item.label for item in order.items if item.id in items)


def _follows(order: Order, sentence: str) -> str:
    """The sentence after another (``flat``), where it may say what that one is. Empty where it names an item of its own."""
    text = flat(fold(sentence))
    return "" if with_families(order, text) else text


def misstated(
    order: Order, text: str, tab: Mapping[str, int], moved: Collection[str] = (), opened: Collection[str] = (),
    leaving: Collection[str] = (), ordered: Optional[Mapping[str, int]] = None,
) -> Optional[Misstated]:
    """The first thing the character's ``text`` says of the bill that is not so, or None.

    ``tab`` is the bill once the player's line is taken in. ``moved`` is what
    that line took off, of which some may be left: "sin el cruasán" is then
    right with one still there. ``opened`` is what the reply has yet to ask
    about: "¡Marchando un té!" is put right by the question that follows it.
    ``leaving`` is what the player may want off, where the line does not say
    which: "quita el café", with two kinds on the bill. ``ordered`` is what
    the line put on it: of two on the bill, "¡marchando un cruasán!" is right
    where the line ordered one more. Without it, no count is looked at.
    """
    bill = {item: count for item, count in tab.items() if count}
    sentences = split_sentences(straighten(text))
    for index, sentence in enumerate(sentences):
        folded = fold(sentence)
        if is_japanese(order, folded):
            told = not is_question(sentence) or _KANA_IS_IT.search(folded) is not None
            found = _kana(order, folded, bill, moved, opened, leaving, ordered) if told else None
        else:
            follows = _follows(order, sentences[index + 1]) if index + 1 < len(sentences) else ""
            found = _spaced(order, _told(flat(folded)), bill, moved, opened, leaving, ordered, follows)
        if found is not None:
            return found
    return None
