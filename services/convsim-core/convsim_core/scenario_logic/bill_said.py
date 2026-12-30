# SPDX-License-Identifier: Apache-2.0
"""What the character's own line says of the bill that is not so.

The bill is code's, and a model can say otherwise all the same: "¡Marchando un
café solo!" to a player who has just taken it off. The total would still be
right, and the player would no longer believe it. So four things are read,
where the line says them outright: that an item is on its way, that one has
been taken off, that the bill has what is named and nothing else, and what the
order is, said over ("¡Muy bien! Un café con leche y un cruasán. ¿Algo más?").
What the line offers, recommends or gives the price of claims nothing. Nor may
it say that something is on its way, by no name, to a player who has ordered
nothing: "¿Tienes zumo?" "¡Claro! Ahora mismo te lo pongo."
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Collection, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from . import patterns as re
from .bill_asked import NOD, asks_if_wanted, joined_on, names_side_thing
from .bill_families import families, with_families
from .bill_kana import ITEM_MARK, KANA_COUNT, KANA_SOME, compact, is_japanese, led_by, value
from .bill_names import NUMBER, Named, is_plural
from .bill_sells import says_none
from .bill_spaced import another_kind, flat, take_count
from .model import Order
from .text import fold, is_question, split_sentences, straighten

#: What a line can say of the bill.
SERVES = "serves"
TAKES_OFF = "takes off"
ONLY = "only"
COUNTS = "counts"
SWAPS = "swaps"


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
    # "Entonces el cruasán será para ti", "la magdalena es tuya"
    r"|^(?: (?:,|ya|entonces|then))* (?:es|son|sera|seran|va|van|is|are|will be) (?:para (?:ti|usted|ustedes|vosotr[oa]s)|tuy[oa]s?|suy[oa]s?|for you|yours)"
    r"(?= (?:[,.!…]|entonces|then|ya)| $|$)"
)
#: "Será un cruasán.": the order said over, as "entonces" does.
_WILL_BE = r"sera|seran|va a ser|van a ser|it'll be|it will be"
#: "Un té y un cruasán, entonces.": nothing but the items, said over as the order.
_SO_BEFORE = re.compile(
    r"^(?: (?:,|¡|!|ah|oh|perfecto|vale|muy bien|genial|estupendo|de acuerdo|claro|bueno|pues|perfect|great|okay|ok|right))*"
    rf"(?P<so>(?: (?:,|entonces|asi que|so|then|{_WILL_BE}))*) $"
)
_SO_AFTER = re.compile(r"^(?P<so>(?: (?:,|entonces|then|sera|seran))*)(?: [.!…]| ?$)")
_SO = re.compile(rf" (?:entonces|asi que|so|then|{_WILL_BE})(?= |$)")
#: What goes on it or in it, and does not make it another item: "un cruasán con chocolate", "una tostada con mantequilla y mermelada".
_FILLING = (
    r"(?:chocolate|mantequilla|mermelada|nata|crema|jamon(?: york)?|queso|nutella|almendras?|azucar glas|canela|miel|tomate|aceite"
    r"|butter|jam|cream|cheese|ham|honey)"
)
_MADE_WITH = re.compile(
    r"^ (?:(?:rellen|untad)[oa]s? (?:de|con)|filled with|con|with|de)(?: (?:un poco de|mucha|mucho|extra(?: de)?))?"
    rf" {_FILLING}(?: (?:y|and) {_FILLING})?(?= )"
)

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

#: On its way, and only the talk says what: "ahora mismo te lo pongo", "te pongo uno", "ya te lo apunto".
_SERVES_IT = re.compile(
    r"(?<![a-z'])(?:(?:te|le|os|les|se) l[oa]s? (?:pongo|ponemos|traigo|sirvo|preparo|llevo|apunto|anoto|anado|sumo"
    r"|(?:he|hemos) (?:puesto|traido|anadido|apuntado|anotado|sumado)|voy (?:poniendo|preparando|trayendo|a (?:poner|traer|servir|preparar)))"
    r"|(?:te|le|os|les) (?:pongo|traigo|sirvo|preparo|llevo|apunto|anoto|anado) un[oa]s?(?= (?:[,.!…]|ahora|enseguida|ya|para|muy|bien)| $)"
    r"|l[oa]s? (?:apunto|anoto|anado)|(?:apuntad|anotad|anadid)[oa]s?|voy a (?:poner|traer|servir|preparar)(?:te|le|os|les)l[oa]s?"
    r"|i(?:'ll| will) (?:get|bring|fetch|make|pour) (?:you )?(?:it|that|one|some|them)|i(?:'ve| have) added (?:it|that|one|them))(?![a-z'])"
)
_COMING = re.compile(r"(?<![a-z'])(?:marchando|en (?:marcha|camino)|coming (?:right )?up|on (?:its|the|their) way)(?![a-z'])")
#: "Aquí tienes.", and not "aquí tienes la carta".
_HANDED = re.compile(
    r"(?<![a-z'])(?:(?:aqui|ahi) (?:l[oa]s? )?(?:tienes?|teneis|tienen|va|esta|estan)|here (?:you (?:go|are)|it is|they are))"
    r"(?= (?:[,.!…]|por favor|carino|guap[oa]|que aproveche|buen provecho|please)| $)"
)
#: How a thing is made whenever it is: "te lo preparo al momento".
_ALWAYS_SO = re.compile(
    r"(?<![a-z'])(?:al (?:momento|instante)|en el momento|cada|tod[oa]s|yo mism[oa]|recien|a mano|siempre|normalmente|fresh|every|always)(?![a-z'])"
)
#: One more of a thing: "un cruasán más". "El otro cruasán" is one that was ordered.
_MORE_AFTER = re.compile(r"^ (?:mas|more|extra)(?= )")
_THE_OTHER = re.compile(rf"(?<![a-z'])(?:el|la|los|las|tus?|sus?|the|your) (?:otr[oa]s?|other)(?: {NUMBER})? $")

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
    r"(?:tienes?|teneis|llevas?|te quedas con|te queda|te quedan|le queda|le quedan|(?:has|ha|habeis|han) (?:pedido|tomado)|you have"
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
_A_PRICE = r"[$€]?\d+(?:[.,]\d+)?(?: (?:€|euros?|eur))?"
#: "¡Muy bien! Tienes un café solo y un cruasán.": up to the first of what is said over as the order.
_OVER_BEFORE = re.compile(
    r"^(?: (?:,|¡|!|:|ah|oh|ay|uy|eh|entiendo|ya veo|perfecto|vale|muy bien|bien|genial|estupendo|de acuerdo|claro|claro que si|por supuesto|bueno|hecho|listo"
    r"|entendido|oido|buena eleccion|sin problema|si|pues|y|entonces|asi que|para (?:ti|usted)|ahora|en total|a ver|repito|te repito|para confirmar"
    r"|(?:tu|su|el) pedido|la cuenta"
    # "Son 3,60 €: un café con leche y un cruasán."
    rf"|(?:(?:son|es|serian?|total|it's|that's) )?{_A_PRICE}(?: en total| in total)?(?: por favor)?(?: (?::|,|por|for))"
    r"|perfect|great|right|alright|sure|of course|got it|very good|good|ok|okay|so|then|and|to confirm|your order|in total))*"
    rf"(?P<has>(?: (?:ya )?(?:{_HAVE}|{_YOU}(?:pondre|traere|servire|preparare)|{_YOU}voy a (?:poner|traer|servir|preparar)"
    r"|voy a (?:poner|traer|servir|preparar)(?:te|le|os|les)|es|son|queda en|is|are|you ordered|i have|i've got|i'll have))?)"
    r"(?: (?:,|:|¡|pues|entonces|then))* $"
)
_IT_IS = frozenset({"es", "son", "is", "are"})
#: ...and after the last. ``for`` is said of nothing but an order: "un cruasán para ti", "un té, como pediste".
_OVER_AFTER = re.compile(
    r"^(?P<for>(?: (?:,|para (?:ti|usted|vosotros|ustedes|llevar|tomar aqui|(?:tu|su) [a-z]+)|for you|to go|como (?:pediste|has pedido"
    r"|dijiste|me (?:pediste|dices))|as you (?:said|asked|ordered)|en total|in total|nada mas|sin mas|y nada mas|and that's (?:it|all)"
    r"|en (?:la cuenta|(?:tu|el|su) pedido)|on (?:the|your) (?:bill|order)))*)"
    r"(?: (?:,|entonces|pues|vale|claro|ahora|por favor|por ahora|de momento|tambien|then|now|too|also|as well"
    # "Dos cruasanes, muy bien.", "Two bagels, right away."
    r"|muy bien|perfecto|genial|estupendo|de acuerdo|enseguida|ahora mismo|oido|hecho|muchas gracias|gracias"
    r"|perfect|great|very good|all right|alright|okay|ok|sure|got it|right away|thank you|thanks"
    # "¡Un café solo, sin leche!", "un té bien caliente"
    r"|(?:sin|con|without|with) (?:leche|azucar|hielo|limon|espuma|sacarina|miel|canela|milk|sugar|ice|lemon)"
    r"|(?:(?:bien|muy|nice and) )?(?:calientes?|calentit[oa]s?|fri[oa]s?|fresquit[oa]s?|templad[oa]s?|cargad[oa]s?|hot|cold)))*"
    r"(?: [.!…]| ?$)"
)
#: Said of nothing but an order, before it or after: "para ti, un cruasán", "cruasán con chocolate para ti".
_FOR_YOU = re.compile(r" (?:para (?:ti|usted|ustedes|vosotros)|for you)(?= |$)")
#: "Un café con leche y un cruasán, en total 3,60 €.": what it comes to, right after it.
_OVER_FOR = re.compile(rf"^(?: (?:,|:|son|es|serian?|hacen|en total|in total|todo|por favor))* {_A_PRICE}(?: (?:en total|in total|por favor|please))*(?: [.!…,]| ?$)")
#: "Tienes dos cafés y un té, y la cuenta son 5,20 €."
_OVER_AND = re.compile(r"^(?: ,)? (?:y (?:la cuenta|el total|son|todo)|and (?:the|your) (?:bill|total)|por \d|: |son \d|en total)")
#: How each of them is named there: "un té", "el té". "Cruasanes y napolitanas" is what there is to have.
_ITS_ARTICLE = re.compile(r"(?<![a-z'])(?:el|la|los|las|tus?|sus?|the|your) $")
#: "Tu cruasán" is one of them.
_THE_ONE = re.compile(r"(?<![a-z'])(?:el|la|al|del|tu|su|the|your) $")


def one_of(lead: str, name: Named) -> bool:
    """Whether ``name`` after ``lead`` is one of it, though no number says so: "tu cruasán"."""
    return _THE_ONE.search(lead) is not None and not is_plural(name.name, name.item)


#: The next sentence, where the first is no offer: "¿Algo más?", "¿Todo bien?"
_NOW_WHAT_ELSE = re.compile(
    r"^(?: (?:y|,|¿|¡))* (?:algo mas|que mas|alguna cosa mas|(?:(?:te|le) )?(?:quieres?|pongo|deseas?|querias?|traigo|apetece|gustaria"
    r"|necesitas?) (?:algo|alguna cosa) mas|(?:eso )?es todo|nada mas|todo (?:bien|correcto)|correcto|esta (?:bien|todo)|es (?:asi|correcto)"
    r"|anything else|is that (?:all|right|everything|correct)|will that be all|something else)(?![a-z'])"
)
#: "¿Te apetece algo de comer?": about something else as well, and no word on what the first is.
_AND_BESIDES = re.compile(
    r"^(?: (?:y|,|¿|¡))* (?:(?:te|le|os) )?(?:(?:quieres?|deseas?|querias?|traigo|pongo|apetece|gustaria) )?algo (?:dulce|salado|(?:para|de) (?:comer|beber|picar|postre))(?![a-z'])"
)
#: "¿Y para comer, te gustaría un cruasán?": on to the next, whatever it names, and what came before is settled.
_ON_TO = re.compile(
    r"^(?: (?:,|¿|¡))* (?:y|and) (?:(?:algo|something) )?(?:(?:para|de) (?:comer|beber|tomar|picar|postre|merendar|desayunar|acompanar(?:l[oa]s?)?)(?! aqui)"
    r"|to (?:eat|drink|go with (?:it|that|them)))(?![a-z'])"
)
#: ...and where it is one: "¿Te apetece?", "¿Te lo pongo?", "Están recién hechos."
_AS_AN_OFFER = re.compile(
    r"^(?: (?:y|,|¿|¡|que|a ti))* (?:(?:te|le|os) (?:apetecen?|gustarian?|interesan?|l[oa]s? (?:pongo|traigo|preparo|apunto)(?=[^?]* \?)|parecen?|van?)"
    r"|(?:los?|las?) (?:quieres?|pongo|probamos)|quieres? (?:probar|uno|una|un poco)|parecen?|(?:esta|estan|son|es) (?:recien|muy|buen|delicios"
    r"|riqu|ric|nuestr|mi |mis |lo (?:mejor|que mas|mas))|(?:how|what) (?:does|do|about|would)|would you|do you want|it's|they're|sounds?)"
)
#: ...or only what the line asked the price of: "Son 3,40 €."
_COMES_TO = re.compile(r"^(?: (?:,|son|a|por|y|en total|total|seria|serian))* [$€]?\d")
#: What takes a question for answered: "¿Un café con leche y un cruasán? Perfecto. ¿Algo más?"
_TAKEN_FOR_A_YES = re.compile(
    r"^(?: (?:¡|,))* (?:perfecto|muy bien|genial|estupendo|vale|de acuerdo|hecho|oido|marchando|enseguida|ahora mismo|great|perfect|coming (?:right )?up)"
    r"(?: (?:,|!|\.|…)| $)"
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
        if out and joined_on(_MADE_WITH.sub("", text[out[-1][-1].end: name.start])):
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


@dataclass(frozen=True)
class _Beside:
    """What the player's line did, for the reply to be read by."""

    #: It asks for something, and for nothing else.
    answers: bool = False
    #: It ordered something, or named or changed what there is, or asks for the bill: a list may be that said over.
    acts: bool = True
    #: The reply gives the total.
    giving: bool = False
    #: The items it names and does not order.
    spoken: Collection[str] = ()
    #: The labels of what it only speaks of, where nothing can be on its way. See ``misstated``.
    idle: Optional[Sequence[str]] = None
    #: What is on the bill, and still to be asked about: one more of it, or that one?
    asked: Collection[str] = ()


def _said_over(
    text: str, listed: Sequence[Named], named: Sequence[Named], follows: str, beside: _Beside, orders: bool, goes_on: bool,
) -> Tuple[bool, bool, bool]:
    """Whether ``text`` says the order over, whether only ``follows``, the next sentence, tells, and whether it says one more of it.

    ``goes_on``: that one is on to something else ("¿Y para comer, un cruasán?").

    One thing alone may be an offer ("¡Un cruasán! Está recién hecho."). Two
    are the order, unless what follows makes them one ("¿Te apetecen?"), or
    the line has ordered nothing ("Un cruasán, una napolitana... ¿Qué
    prefieres?"). ``orders``: the line puts something on the bill.
    """
    no = False, False, False
    if len(listed) != len(named):
        return no
    leads = [text[at: name.start] for at, name in zip([0, *(name.end for name in listed)], listed)]
    counts = [take_count(lead) for lead in leads]
    after = _MADE_WITH.sub("", text[listed[-1].end:])
    tail = _MORE_AFTER.sub("", after)
    opens, closes = _OVER_BEFORE.match(counts[0][2]), _OVER_AFTER.match(tail)
    says = opens.group("has").strip() if opens is not None else ""
    # "Es un trozo de tortilla: huevo, patata..." says what it is, where nothing is ordered.
    has = bool(says) and (says not in _IT_IS or beside.acts or beside.giving)
    paid = beside.giving and _OVER_FOR.match(tail) is not None
    if opens is None or closes is None and not (paid or has and _OVER_AND.match(tail)):
        return no
    if closes is not None and (_FOR_YOU.search(counts[0][2]) or _FOR_YOU.search(closes.group("for"))):
        return True, False, any(more for _, more, _ in counts) or tail != after
    if any(not more and not count and _ITS_ARTICLE.search(lead) is None for lead, (count, more, _) in zip(leads, counts)):
        return no
    else_ = goes_on or _NOW_WHAT_ELSE.match(follows) is not None or _unnamed(_told(follows)) is not None
    priced = _COMES_TO.match(follows) is not None
    if not any(count for count, *_ in counts) or not else_ and _AS_AN_OFFER.match(follows) and not _AND_BESIDES.match(follows):
        return no
    if priced and not beside.giving and (not (has or orders) or all(name.item.id in beside.spoken for name in listed)):
        return no  # what they asked the price of
    more = any(more for _, more, _ in counts) or tail != after
    if has or paid or closes is not None and closes.group("for").strip(" ,"):
        return True, False, more
    if len(listed) > 1 or any((count or 0) > 1 for count, *_ in counts):
        return beside.acts or else_, not beside.acts, more
    paid = beside.giving and priced  # "Un cruasán. Son 1,80 €."
    return beside.answers or else_ or paid, not (beside.answers or paid), more


def _unnamed(told: str, handed: bool = False) -> Optional[str]:
    """What in a ``told`` sentence, which names nothing, says that something is on its way. ``handed``: "aquí tienes" is that too."""
    found = _COMING.search(told) or _SERVES_IT.search(told) or (_HANDED.search(told) if handed else None)
    if found is None or _IF.search(told) is not None or _NOT.search(told[: found.start()]) is not None:
        return None
    return None if _ALWAYS_SO.search(told) is not None and _COMING.search(told) is None else found.group(0)


def _spaced(
    order: Order, text: str, bill: Mapping[str, int], moved: Collection[str], opened: Collection[str], leaving: Collection[str],
    ordered: Optional[Mapping[str, int]], follows: str = "", beside: _Beside = _Beside(), goes_on: bool = False,
) -> Optional[Misstated]:
    members = {family.id: set(family.members) for family in families(order)}

    def ids(name: Named) -> Set[str]:
        return members.get(name.item.id, {name.item.id})

    def so_many(name: Named) -> Optional[int]:
        """How many of it are said, where that is said, and not only how many more."""
        count, more, _ = take_count(text[: name.start])
        if count is None and not more and one_of(text[: name.start], name):
            count = 1
        return None if more or _MORE_AFTER.match(text[name.end:]) is not None else count or None

    def one_more(name: Named) -> bool:
        """Whether it says one more of what the line orders none of: "¡Marchando otro cruasán!"."""
        lead = text[: name.start]
        more = take_count(lead)[1] and _THE_OTHER.search(lead) is None or _MORE_AFTER.match(text[name.end:]) is not None
        return more and ordered is not None and not any(ordered.get(item) or item in opened for item in ids(name)) and name.item.id not in opened

    named = [name for name in with_families(order, text) if not another_kind(name, text[name.end:])]
    for listed in _lists(text, named):
        first, last = listed[0], listed[-1]
        count, more, lead = take_count(text[: first.start])
        tail = _MADE_WITH.sub("", text[last.end:])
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
        over = by_next = more = False
        if coming is None and comes is None:
            opens, closes = _SO_BEFORE.match(lead), _SO_AFTER.match(tail)
            if opens is None or closes is None or _SO.search(opens.group("so") + " " + closes.group("so")) is None:
                over, by_next, more = _said_over(text, listed, named, follows, beside, bool(ordered), goes_on)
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
            if name.item.id in beside.asked and (not over or more) and _ALREADY.search(text[: name.start]) is None:
                return _still_asked(name, by_next)
            if one_more(name) and (not over or more):
                return _not_one_more(name, by_next)
        if over and beside.giving and not (ordered or more) and (_COMES_TO.match(follows) or _OVER_FOR.match(tail) or re.search(_A_PRICE, lead)):
            # "Un café con leche. Son 3,60 €.", with a croissant on the bill too.
            said = {item for name in named for item in ids(name)}
            rest = [item for item in bill if item not in said and item not in opened]
            if rest:
                return Misstated(ONLY, "", f"the reply gives the total for less than the bill has: {_labels(order, rest)} is on it as well")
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


def _not_one_more(name: Named, by_next: bool = False) -> Misstated:
    label = name.item.label
    return Misstated(
        COUNTS, name.item.id.lstrip("*"),
        f"the reply says that one more {label} is on its way, and the customer's line orders no more of it", earlier=by_next,
    )


#: "Ya está el cruasán apuntado.": what there is, and not one more.
_ALREADY = re.compile(r"(?<![a-z'])(?:ya (?:(?:me |te |lo |la )?(?:esta|estan|tienes?|tengo|tenemos|has|hay|he))|you(?:'ve)? already|already)(?![a-z'])")


def _still_asked(name: Named, by_next: bool = False) -> Misstated:
    return Misstated(
        SERVES, name.item.id.lstrip("*"),
        f"the reply says that {name.item.label} is on its way, and the customer is still to be asked whether they want one more",
        earlier=by_next,
    )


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
    # "お水とお茶のどちらもお持ちします", "お水とお茶の両方をご用意いたします"
    rf"^(?:を|も)?(?:{KANA_COUNT})?(?:を)?(?:の|、)?(?:(?:どちら|どっち|いずれ|両方|二つ|ふたつ|すべて|全て|全部)(?:とも|も|を)?)?、?(?:どうぞ|(?:お持ち|ご用意|お渡し|お入れ|お取り|お付け|追加)(?:し|いたし)(?:ます|ました)|承り)"
    # "お水とお茶の両方をお選びください", said of two that are taken for ordered.
    r"|^の?、?(?:両方|どちらも)(?:とも|を|も)?、?お選び(?!いただけ)"
    r"|^(?:が|は|も)?(?:もう)?でき(?:あがり)?ました"
    # "お茶を二本でございます", said over as the order.
    rf"|^(?:を|が|は|も)?{KANA_COUNT}(?:で(?:ございます|す|したら)|ですね|になります|(?:を|、)?お願い(?:し|いたし)ます(?!か)|、?(?:以上|かしこまりました|承知|(?:で|が)?、?ご注文))"
)
#: "おにぎり二つですね？": the order said over, and only then a question.
_KANA_IS_IT = re.compile(rf"{KANA_COUNT}(?:(?:です|でございます)ね|、?以上で)[^。?？]*[?？]?$")
#: "はい、おにぎり二つとお茶ですね。", "おにぎり二つとお茶で、合計460円でございます。": nothing but a list, and the order said over.
_KANA_OPENS_LIST = re.compile(
    rf"(?:はい|ええ|うん|かしこまりました|承知(?:いた|し)*ました|ありがとうございます|では|それでは|それじゃ|えっと|(?:ご)?注文(?:の確認)?(?:は|が)?|お会計は"
    rf"|確認(?:いたし|し)ます|繰り返(?:し|させて)[^、。]*|(?:お?会計|合計)?は?{'[0-9０-９,，]+円'}(?:で(?:ございます|す))?|[、。！!])*(?:{KANA_COUNT}の)?"
)
_KANA_LIST_GOES_ON = re.compile(rf"(?:を|は)?(?:{KANA_COUNT})?(?:を)?(?:と|や|、|も|・|それと|あと)+(?:{KANA_COUNT}の)?")
_KANA_LIST_ENDS = re.compile(
    rf"^(?:を|が|は)?(?:{KANA_COUNT})?(?:を)?(?:の?(?:両方|どちらも)(?:とも)?)?、?(?:(?:です|でございます)ね|で(?:、|は)?(?:お?間違い|よろしい|よろしかった|大丈夫|いい)"
    r"|(?:で|に)?、?(?:お?会計|合計|全部で|合わせて|ご請求))"
)
#: "はい、どうぞ。", "ただいまお持ちします。": something is on its way, and only the talk says what.
_KANA_UNNAMED = re.compile(
    r"(?:お持ち|ご用意|お渡し|お入れ|お取り|お付け|お作り|追加)(?:し|いたし)(?:ます|ました)(?!か)|^(?:はい|ええ)(?:、|！|!)?(?:こちら、?)?どうぞ(?:[。！!、]|$)"
)
#: "おにぎりをもう一つですね。", "おにぎりをもう一つ追加しました。"
_KANA_ONE_MORE = re.compile(
    rf"^(?:を|も|は)?、?(?:もう|あと|追加で)、?{KANA_COUNT}(?:を)?、?(?:(?:です|でございます)ね|で(?:ございます|す)|かしこまりました|承|どうぞ"
    r"|(?:お持ち|ご用意|お渡し|お入れ|お取り|お付け|追加)(?:し|いたし)(?:ます|ました)(?!か))"
)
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


def _kana_over(
    text: str, named: Sequence[Named], places: Sequence[int], bill: Mapping[str, int], opened: Collection[str],
    ordered: Mapping[str, int], beside: _Beside,
) -> Optional[Misstated]:
    """What is wrong with the order as a sentence that is nothing but a list says it over, or None."""
    gaps = [text[at + 1: until] for at, until in zip(places, [*places[1:], len(text)])]
    if (
        any(name.other for name in named) or _KANA_OPENS_LIST.fullmatch(text[: places[0]]) is None
        or not all(_KANA_LIST_GOES_ON.fullmatch(gap) for gap in gaps[:-1]) or _KANA_LIST_ENDS.match(gaps[-1]) is None
    ):
        return None
    for name in named:
        item = name.item.id
        if not bill.get(item) and item not in opened and (beside.giving or item not in beside.spoken):  # "お弁当もですね", asked about
            return Misstated(SERVES, item, f"the reply says that {name.item.label} is part of the order, and it is not on the bill")
    counts = [(name, _kana_count(text[: at], gap)) for name, at, gap in zip(named, places, gaps)]
    return _miscounted([each for each in counts if bill.get(each[0].item.id)], {}, bill, ordered, opened)


def _kana(
    order: Order, folded: str, bill: Mapping[str, int], moved: Collection[str], opened: Collection[str], leaving: Collection[str],
    ordered: Optional[Mapping[str, int]], beside: _Beside = _Beside(),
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
        if ordered is not None and not ordered.get(item) and item not in opened and not praised and _KANA_ONE_MORE.match(gaps[index]):
            return _still_asked(name) if item in beside.asked else _not_one_more(name)
        counted = until == index and _KANA_SO_MANY_OF.search(text[: places[index]]) and _KANA_IS.match(gaps[index])
        if (counted or _KANA_SERVES.match(gaps[until])) and not praised and item not in opened:
            if not bill.get(item):
                return Misstated(SERVES, item, f"the reply says that {label} is on its way, and it is not on the bill")
            if len(named) == 1 and item in leaving:
                return _on_its_way_out(name)
            if item in beside.asked:
                return _still_asked(name)
            if ordered is not None:
                # "鮭のおにぎりを二つと、梅のおにぎりを一つですね。": three in all.
                these = [(other, _kana_count(text[: places[at]], gaps[at])) for at, other in enumerate(named) if other.item.id == item]
                wrong = _miscounted(these, {}, bill, ordered, opened)
                if wrong is not None:
                    return wrong
    if praised or not (ordered or ordered is not None and beside.giving):
        return None
    return _kana_over(text, named, places, bill, opened, ordered, beside)


#: "お砂糖を一つ、": something counted that is on no menu.
_KANA_STRANGER = re.compile(
    rf"(?:^|[、。と])(?:(?:はい|かしこまりました|ありがとうございます|では|それでは)、?)?(?!{ITEM_MARK})"
    rf"[^{ITEM_MARK}、。0-9０-９]{{1,10}}?(?:を|が)(?P<n>{KANA_COUNT})(?=[、。と]|でござ|です|$)"
)


def _kana_swapped(order: Order, sentences: Sequence[str], ordered: Mapping[str, int]) -> Optional[Misstated]:
    """What the last of ``sentences`` reads back as something else, or None.

    "お砂糖を一つ、お水を一本でございます", to somebody who ordered a sandwich and a
    water. Only where the list has another thing just ordered in it, and what
    is missing is missing from everything said so far: a bag or a spoon that
    comes with the order is no part of it.
    """
    read = [compact(order, fold(sentence)) for sentence in sentences]
    text, here = read[-1]
    counts = {value(found.group("n")) for found in _KANA_STRANGER.finditer(text)}
    if not counts or not any(name.item.id in ordered for name in here):
        return None
    said = {name.item.id for _, named in read for name in named}
    for item in order.items:
        if ordered.get(item.id) in counts and item.id not in said:
            return Misstated(SWAPS, item.id, f"the reply reads the order back with something else in the place of {item.label}")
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


def _follows(order: Order, sentence: str, later: str) -> Tuple[str, bool]:
    """What comes after what ``sentence`` tells, where it may say what that is, and whether it goes on to something else.

    A question it ends on ("Un cruasán, ¿y para beber?"), or the sentence
    after it (``later``). Empty where that names an item of its own.
    """
    here = re.search(r" ¿[^¿?]*\? $", flat(fold(sentence)))
    text = here.group(0) if here is not None and here.start() else flat(fold(later))
    return "" if with_families(order, text) else text, _ON_TO.match(text) is not None


def _nothing_coming(order: Order, sentence: str, before: Sequence[str], idle: Sequence[str]) -> Optional[Misstated]:
    """What is wrong with a ``sentence`` that says something is on its way, by no name, to somebody who has ordered nothing."""
    folded = fold(sentence)
    if names_side_thing(sentence):
        return None
    if is_japanese(order, folded):
        text, named = compact(order, folded)
        coming = not named and not is_question(sentence) and _KANA_UNNAMED.search(text) is not None and (bool(idle) or "どうぞ" not in text)
    else:
        line = flat(folded)
        said = _unnamed(_told(line), handed=bool(idle)) if not with_families(order, line) else None
        # "¿Te pongo uno? Te lo preparo en un momento."
        coming = said is not None and (_COMING.search(said) is not None or not any(asks_if_wanted(each) for each in before))
    if not coming:
        return None
    what = " or ".join(idle)
    return Misstated(
        SERVES, "", f"the reply says that {what} is on its way, and the customer has only asked about it" if what else
        "the reply says that something is on its way, and the customer has not ordered anything",
    )


#: What can stand around a name that is only named, and so picked: "¡Buena elección! El cruasán.", "はい、おにぎりです。"
_PICKS_BEFORE = re.compile(
    r"^(?: (?:[,¡!]|pues|entonces|asi que|vale|claro|perfecto|genial|estupendo|bueno|bien|muy bien|de acuerdo|buena eleccion|ok|okay|so|then|great|perfect|right|good choice"
    r"|el|la|los|las|un|una|the|an?))* $"
)
_PICKS_AFTER = re.compile(r"^(?: (?:,|entonces|pues|then|por favor|para (?:ti|usted|ustedes|vosotr[oa]s)|for you))*(?: [.!…])* ?$")
_KANA_PICKS_BEFORE = re.compile(r"^(?:はい|ええ|もちろん(?:です)?|かしこまりました|承知(?:いた)?しました|了解(?:しました|です)|それでは|では|じゃあ|そうですね|いいですね|[、。!！\s])*$")
_KANA_PICKS_AFTER = re.compile(
    rf"^(?:を|が)?(?:{KANA_COUNT})?(?:で、?\d+円)?(?:(?:で(?:ございます|す)|になります)ね?)?(?:、?(?:かしこまりました|承知(?:いた)?しました))?[。!！\s]*$"
)


def picks_one(order: Order, text: str, choice: Collection[str]) -> Optional[str]:
    """What the character's ``text`` settles on, where the customer has left open which of ``choice`` it is to be.

    "¿Un cruasán o una magdalena?" "Una de esas, sí." "¡Genial! El cruasán."
    """
    shared = {family.id: family.members for family in families(order)}
    among = {item for one in choice for item in shared.get(one, (one,))}
    for sentence in split_sentences(straighten(text)):
        if is_question(sentence):
            continue
        folded = fold(sentence)
        if is_japanese(order, folded):
            words, named = compact(order, folded)
            start = words.find(ITEM_MARK)
            end, before, after = start + 1, _KANA_PICKS_BEFORE, _KANA_PICKS_AFTER
        else:
            words = flat(folded)
            named = with_families(order, words)
            start, end = (named[0].start, named[-1].end) if named else (0, 0)
            before, after = _PICKS_BEFORE, _PICKS_AFTER
        if len(named) == 1 and named[0].item.id in among and before.match(words[:start]) and after.match(words[end:]):
            return named[0].item.label
    return None


def misstated(
    order: Order, text: str, tab: Mapping[str, int], moved: Collection[str] = (), opened: Collection[str] = (),
    leaving: Collection[str] = (), ordered: Optional[Mapping[str, int]] = None, answers: bool = False, *, acts: bool = True,
    giving: bool = False, spoken: Collection[str] = (), idle: Optional[Sequence[str]] = None, asked: Collection[str] = (),
    wonders: bool = False,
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
    ``answers``: the line asks for something, and for nothing else. ``acts``:
    it ordered something, named or changed what there is, or asks for the
    bill, and ``giving`` that the reply is to say what the bill comes to: a
    list may be the order said over then, and is what there is to choose from
    otherwise. ``spoken``: the items the line names and does not order. ``idle``: the labels of
    what it only speaks of, where it puts nothing on the bill, leaves nothing
    open, and none of that is there; empty where it speaks of nothing and
    nothing is there; None where something may well be on its way. ``asked``:
    what is on the bill, and the reply is to ask whether one more is wanted.
    ``wonders``: the line only asked what there is to have. "¡Un café con
    leche! ¿Y algo para comer?" is then what the character recommends.
    """
    bill = {item: count for item, count in tab.items() if count}
    sentences = split_sentences(straighten(text))
    beside = _Beside(answers, acts, giving, spoken, idle, asked)
    opened = [item for item in opened if item not in asked]
    for index, sentence in enumerate(sentences):
        folded = fold(sentence)
        found = _nothing_coming(order, sentence, sentences[:index], idle) if idle is not None else None
        if found is not None:
            return found
        if is_japanese(order, folded):
            told = not is_question(sentence) or _KANA_IS_IT.search(folded) is not None
            found = _kana(order, folded, bill, moved, opened, leaving, ordered, beside) if told else None
            if found is None and not told and (ordered or ordered is not None and giving):
                text, named = compact(order, folded)  # "ご注文はおにぎり二つとお茶でよろしいですか？"
                places = [mark.start() for mark in re.finditer(ITEM_MARK, text)]
                found = _kana_over(text, named, places, bill, opened, ordered, beside) if named else None
            if found is None and told and ordered and len(ordered) > 1:
                found = _kana_swapped(order, sentences[: index + 1], ordered)
        else:
            follows, goes_on = _follows(order, sentence, sentences[index + 1] if index + 1 < len(sentences) else "")
            goes_on = goes_on and not wonders
            line = flat(folded)
            told_line, taken = _told(line), acts and is_question(sentence) and _TAKEN_FOR_A_YES.match(follows) is not None
            if taken:
                told_line = " " + " ".join(re.sub(r"[¿?]", " ", line).split()) + " . "
            found = _spaced(order, told_line, bill, moved, opened, leaving, ordered, follows, beside, goes_on)
            if found is not None and taken:
                found = replace(found, earlier=True)
            if beside.answers and (with_families(order, line) or says_none(order, sentence)):
                beside = replace(beside, answers=False)
        if found is not None:
            return found
    return None
