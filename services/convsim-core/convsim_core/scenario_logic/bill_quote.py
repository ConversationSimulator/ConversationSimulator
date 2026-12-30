# SPDX-License-Identifier: Apache-2.0
"""What the player asks about without ordering it: what it comes to, and how the next line may take it.

"¿Cuánto cuestan dos cruasanes?" orders nothing, and no price on the menu
answers it. Left to add it up, a model gives the price of one. So the sum is
worked out here: the ruling states it, and the reply is held to it.

What was asked about is then within reach. "Un cruasán cuesta 1,80 €." offers
nothing, and "vale, ponme uno" is said of it all the same. "Vale, gracias" is
only a nod.
"""
from __future__ import annotations

from typing import Collection, List, Mapping, NamedTuple, Optional, Sequence, Tuple

from . import patterns as re
from .bill_asked import items_in, names_side_thing, says_none_left
from .bill_families import families, with_families
from .bill_kana import KANA_COUNT, KANA_SOME, compact, is_japanese, value
from .bill_names import NUMBER, Named, is_plural
from .bill_prices import Quote, counts_in, is_on_top, kana_counts_in
from .bill_spaced import another_kind, flat, so_many
from .model import Order, OrderItem
from .text import fold, is_question, split_sentences, straighten

#: Items, and how many of each: ``0`` where that is not said.
Items = Tuple[Tuple[str, int], ...]


#: Asks what something costs, and not how many there are or how long it takes.
_ASKS_PRICE = re.compile(
    r"(?<![a-z'])(?:cuanto (?:(?:me|te|nos|os|le|les|se|todo|eso|esto) )*(?:cuestan?|costarian?|costaran?|valen?|valdrian?|salen?"
    r"|saldrian?|es|son|sera|seran|serian?|van? a ser|cobras?|cobrais|cobran?|cobrarias?|debo|deberia|hacen?|suman?|por)"
    r"|(?:que|lo que) (?:cuestan?|valen?)|precios?|a (?:cuanto|como) (?:me |te |nos )?(?:esta|estan|son|sale|salen|va|van)"
    r"|how much (?:is|are|does|do|for|would|will)|what (?:does|do|would|will|is|are) .* (?:cost|come to)|combien|wie ?viel|was kosten?)"
    r"(?![a-z'])"
)
_KANA_ASKS_PRICE = re.compile(r"いくら|幾ら|値段|価格|何円")
#: The same with not a word on what: "¿cuánto es?", "¿y cuánto cuesta cada uno?", "how much is it?".
_PRICE_OF_IT = re.compile(
    r"^(?: (?:[¿?¡!,.…]|y|e|pues|vale|bueno|ah|oh|oye|perdon[ae]?|disculp[ae]|entonces|genial|perfecto|gracias|si|muy bien|ok|okay|and|so|well|great"
    r"|sorry|excuse me|yes|no))*"
    r" (?:cuanto|que|lo que|a cuanto|a como|how much|what|combien|wie viel|wieviel|was)"
    r"(?: (?:[¿?¡!,.…]|me|te|se|es|son|sera|seran|serian?|cuestan?|costarian?|valen?|salen?|estan|precio|precios|tienen?|es[oa]s?|est[oa]s?|cada|un[oa]"
    r"|cosa|los dos|las dos|is|are|do|does|would|will|be|it|that|this|they|them|those|these|each|one|cost|the price|por favor|please|aqui|here|then|entonces"
    r"|coute|coutent|ca|c'est|est|s'il vous plait|kostet|kosten|das|bitte))* $"
)
_KANA_PRICE_OF_IT = re.compile(
    r"^(?:じゃあ|すみません|あの|はい|それ|これ|そちら|こちら|は|で|、|一つ|ひとつ)*(?:お?いくら|幾ら|お?値段|価格|何円)"
    r"(?:は|が|で|ですか|でしょうか|になりますか|くらい|ぐらい|いくら|、)*[。?？!！]*$"
)
_EACH = re.compile(r"(?<![a-z'])(?:cada (?:un[oa]|cosa)|la unidad|por unidad|each|apiece)(?![a-z'])|それぞれ|一つずつ|ひとつずつ|各")
#: ...and of one of them apart: "¿cuánto cuesta cada uno?", "一つおいくらですか".
_OF_ONE_APART = re.compile(r"(?<![a-z'])(?:cada|un[oa]|each|one|l[oa]s dos)(?![a-z'])|一つ|ひとつ")
#: Asks whether there is any, with or without the marks of a question, which speech-to-text drops.
_ASKS_FOR_ANY = re.compile(
    r"^(?: (?:[¿¡,]|hola|buenas|perdona|perdone|perdon|disculpa|disculpe|oye|y|no|hello|hi|excuse me|sorry|and))*"
    r" (?:tiene[ns]?|teneis|hay|queda[n]?|venden?|do you (?:have|sell)|have you got|is there|are there|got any)(?![a-z'])"
)
#: "No quiero el té, ¿vale?": named, and not asked about.
_NOT_WANTED = re.compile(
    r"(?<![a-z'])(?:no(?! (?:tiene[ns]?|teneis|hay|queda[n]?|venden?))|sin|ni|nada de|not|without|don't|no more)(?![a-z'])"
)
_KANA_NOT_WANTED = re.compile(r"いりません|いらない|要りません|要らない|結構|けっこう|やめ|じゃなく|ではなく|なしで")
#: On top of the bill: "お茶も足すといくらですか"
_KANA_ON_TOP = re.compile(r"追加|足し|足す|加え")
#: So many of what the talk is of: "¿cuánto cuestan dos?", "how much for three of them?"
_SO_MANY_OF_IT = re.compile(
    rf"(?<![a-z0-9'])(?P<all>(?:los|las|the|both|all) )?(?P<n>un par|a couple|a pair|{NUMBER})(?= (?:[?,.!…]|de (?:ell|es|est)[oa]s"
    r"|of (?:them|those|these)|juntos|juntas|unidades|piezas|en total|in total|por favor|please|cuanto|cuestan|costarian|son|serian"
    r"|would|will|cost|come))"
)
_BOTH = re.compile(r"(?<![a-z'])(?:amb[oa]s|both)(?![a-z'])")
_KANA_OF_IT = re.compile(rf"(?P<n>{KANA_COUNT})(?=とも|で|だと|だった|なら|は|を|の|、|買|お?いくら|おいくら|$)")
_KANA_BOTH = re.compile(rf"両方|{KANA_COUNT}とも")
#: A number and nothing else, right after a price: "¿Y dos?", "三つは？"
_AND_SO_MANY = re.compile(rf"^(?: (?:[¿,]|y|e|and|entonces|pues|then))* (?:un par|a couple|{NUMBER}) \? $")
_KANA_AND_SO_MANY = re.compile(rf"^(?:じゃあ|では|それでは|、)*{KANA_COUNT}(?:は|だと|なら|で|でしたら|だったら)?、?[?？]$")
#: More of a thing than this is no question for a counter.
_MOST = 99

#: How many there are to be, and not a word on what: "dos, por favor", "mejor que sean tres", "dos de esos".
_ONLY_SO_MANY = re.compile(
    r"^(?: (?:[¡!,.…]|ah|ay|eh|oh|no|pues|bueno|vale|perdon|perdona|perdone|mejor|quiero|querria|quisiera|ponme|pongame|me pone[ns]?|dame|deme|me das?"
    r"|que sean|seran?|serian|que|son|actually|sorry|wait|i'll (?:have|take)|i(?:'d like| want)|give me|make (?:it|that)|let's make (?:it|that)))*"
    rf" (?:un par|a couple|{NUMBER})(?: (?:[!,.…]|de (?:ell|es|est)[oa]s|of (?:them|those|these)|por favor|porfa|please|gracias|thanks|thank you|mejor|instead))* $"
)
_KANA_ONLY_SO_MANY = re.compile(
    r"^(?:あ|あの|えっと|えーと|すみません|はい|じゃあ|では|やっぱり|やはり|いえ|いや|、|。)*"
    rf"{KANA_COUNT}(?:で|に|を|、)*(?:お願い(?:し|いたし)ます|お願い|ください|下さい|にしてください|にします|です|いただけますか|もらえますか)?[。！!、]*$"
)
#: Asks for anything more, and for nothing in particular: "¿algo más?", "¿eso es todo?".
_ANYTHING_ELSE = re.compile(
    r"^(?=.*(?<![a-z'])(?:mas|todo|otra cosa|bien|correcto|vale|else|all|it|right|correct)(?![a-z']))(?: (?:[¿?¡!,.…]|y|e|o|entonces|pues|bueno|vale|perfecto|genial"
    r"|muy bien|claro|te|le|quieres?|pongo|traigo|deseas?|querias?|apetece|gustaria|necesitas?|va|a|ser|por ahora|de momento|hoy|algo|alguna cosa|que|mas|otra cosa"
    r"|nada|todo|bien|correcto|es|eso|esta|asi|anything|something|else|is|that|it|all|will|be|would|you|like|can|i|get|what|okay|ok|right|correct|for you))+ $"
)
_KANA_ANYTHING_ELSE = re.compile(r"ほか|他に|他は|以上|よろしい|お決まり|追加")

#: What only takes in the answer: "Vale, gracias." In front of an order it says nothing more: "Vale, ponme uno."
_NODS = re.compile(
    r"^(?: (?:[,.!…¡;—]|si|vale|ok|okay|bien|muy bien|esta bien|(?:me )?parece bien|perfecto|genial|estupendo|fenomenal|claro|bueno"
    r"|gracias|muchas gracias|muy amable|entiendo|entendido|ya|ya veo|ah|oh|ay|mm+|hm+|de acuerdo|que bien|no esta mal|barato|que barato"
    r"|correcto|exacto|exactamente|eso es|asi es|por supuesto|desde luego|suena bien|a(?= [,.!…])"
    r"|yes|yeah|yep|right|all right|alright|good|great|fine|cool|nice|sure|i see|got it|thanks|thank you|thank you very much"
    r"|correct|exactly|that's (?:right|correct)|of course|absolutely|definitely|sounds (?:good|great|fine)"
    r"|d'accord|merci|danke|gut|oui|ja))+(?= )"
)
_KANA_NODS = re.compile(
    r"^(?:ありがとう(?:ございます)?|はい|ええ|うん|あっ|あ|そうですか|そうなんですね|なるほど|(?:わか|分か)りました|了解です?|どうも|いいですね"
    r"|安いですね|、|。|！|!|\s)+"
)
#: "Por favor", and not a word on what: a yes to whatever was asked.
_ONLY_PLEASE = re.compile(r"^(?: (?:[,.!…¡]|por favor|porfa|please|s'il vous plait|bitte))* $")
_KANA_ONLY_PLEASE = re.compile(r"^(?:お願い(?:します|いたします|致します)?|、|。|！|!|\s)*$")


def asks_price_at(line: str, japanese: bool) -> int:
    """Where ``line`` (``flat``, or ``compact`` if Japanese) asks what something costs, or -1."""
    found = (_KANA_ASKS_PRICE if japanese else _ASKS_PRICE).search(line)
    return found.start() if found is not None else -1


def _of_it(line: str, japanese: bool, about: Collection[str]) -> Optional[Tuple[int, bool]]:
    """How many of what the talk is of a question names, and whether that is one of each of them."""
    each = (_KANA_BOTH if japanese else _BOTH).search(line) is not None
    found = (_KANA_OF_IT if japanese else _SO_MANY_OF_IT).search(line)
    if found is None:
        return (2, True) if each and len(about) == 2 else None
    count = value(found.group("n")) if japanese else so_many(f" {found.group('n')} ") or 0
    each = each or not japanese and found.group("all") is not None
    return (count, each and count == len(about)) if count else None


class _Asked(NamedTuple):
    """One sentence of the player's line, and the items it asks about."""

    items: Items
    price: bool
    #: Besides what is on the bill.
    on_top: bool
    #: The price of one of each, and not of all together: "¿cuánto cuesta cada uno?".
    apart: bool = False


#: From the verb straight to what costs that: "un té y un zumo, ¿cuánto cuesta el zumo?" asks it of the juice alone.
_OF_THESE = re.compile(
    rf"^(?: (?:me|te|nos|cada|el|la|los|las|unos|unas|est[ea]|es[ea]|est[oa]s|es[oa]s|solo|the|this|that|these|those|just|{NUMBER}))* $"
)


def _asked(order: Order, text: str, about: Sequence[str], again: bool) -> List[_Asked]:
    """What each sentence of ``text`` asks about: the items it names, or those that "¿cuánto cuestan dos?" is said of."""
    out: List[_Asked] = []
    talk: Tuple[str, ...] = tuple(dict.fromkeys(about))
    for sentence in split_sentences(straighten(text)):
        folded = fold(sentence)
        japanese = is_japanese(order, folded)
        named: List[Tuple[Named, int]]
        if japanese:
            line, names = compact(order, folded)
            some = re.search(KANA_SOME, line) is not None
            named = [(name, count or (0 if some else 1)) for name, count in kana_counts_in(line, names)]  # "おにぎりとお茶": one of each
            price, on_top = _KANA_ASKS_PRICE.search(line) is not None, _KANA_ON_TOP.search(line) is not None
            only_so_many = again and _KANA_AND_SO_MANY.match(line) is not None
            asks = price or is_question(sentence)
            refused = _KANA_NOT_WANTED.search(line) is not None
            unknown = any(name.other for name in names)
        else:
            line = flat(folded)
            named = [
                (name, count or (0 if is_plural(name.name, name.item) else 1))  # "el cruasán" is one, "los cruasanes" are not
                for name, count in counts_in(line, with_families(order, line))
            ]
            how_much = _ASKS_PRICE.search(line)
            price = how_much is not None
            if how_much is not None:
                after = [each for each in named if each[0].start >= how_much.end()]
                if after and len(after) < len(named) and _OF_THESE.match(line[how_much.end(): after[0][0].start]) is not None:
                    named = after
            on_top = bool(named) and is_on_top(line, named[0][0])
            only_so_many = again and _AND_SO_MANY.match(line) is not None
            asks = price or is_question(sentence) or _ASKS_FOR_ANY.match(line) is not None
            refused = bool(named) and _NOT_WANTED.search(line[: named[0][0].start]) is not None
            unknown = any(another_kind(name, line[name.end:]) for name, _ in named)
        items = [(name.item.id, count) for name, count in named]
        if named:
            talk = tuple(dict.fromkeys(item for item, _ in items))
        elif price or only_so_many:
            price = True
            some = _of_it(line, japanese, talk)
            if some is not None and some[1]:
                items = [(item, 1) for item in talk]
            elif some is not None and len(talk) == 1:
                items = [(talk[0], some[0])]
        if items and (asks or only_so_many) and not refused and not unknown:
            out.append(_Asked(tuple(items), price, on_top, _EACH.search(line) is not None))
    return out


def asked_about(order: Order, text: str, about: Sequence[str] = (), again: bool = False) -> Items:
    """The items that the player's ``text`` asks about, and how many of each: "¿tienen cruasanes?", "¿cuánto cuesta un té?".

    ``about`` is what the talk was of before the line, which "¿cuánto cuestan
    dos?" is said of, and ``again`` that it was asked about: then "¿y dos?" is
    as well. A word that several items share is none of them yet.
    """
    counts: "dict[str, int]" = {}
    for asked in _asked(order, text, about, again):
        for item, count in asked.items:
            counts[item] = count or counts.get(item, 0)
    return tuple((item, count) for item, count in counts.items() if order.item(item) is not None)


def read_quote(
    order: Order, text: str, about: Sequence[str] = (), tab: Optional[Mapping[str, int]] = None, again: bool = False,
    ordered: Collection[str] = (),
) -> Optional[Quote]:
    """What the player's ``text`` asks the price of, where the menu has no figure for it.

    That is several of something, or several things: a price for one thing is
    on the menu. ``tab`` is the bill, ``ordered`` what the line puts on it and
    asks nothing about, and the rest as in ``asked_about``.
    """
    shared = {family.id: family.members for family in families(order)}
    for asked in _asked(order, text, about, again):
        left = tuple(each for each in asked.items if each[0] not in ordered)
        together = asked.price and not asked.apart
        quote = _worked_out(order, asked._replace(items=left or asked.items), shared, tab or {}) if together else None
        if quote is not None:
            return quote
    return None


def _worked_out(order: Order, asked: _Asked, shared: Mapping[str, Sequence[str]], tab: Mapping[str, int]) -> Optional[Quote]:
    counts = {item: max(count, 1) for item, count in asked.items}
    on_top = asked.on_top and bool(tab)
    if max(counts.values()) > _MOST or sum(counts.values()) < 2 and not on_top:
        return None
    rows: List[Tuple[OrderItem, int, float]] = []
    for item_id, count in counts.items():
        for member in shared.get(item_id, (item_id,)):
            item = order.item(member)
            if item is not None:
                rows.append((item, count, round(item.price * count, 2)))
    if any(item in shared for item in counts):
        return Quote(tuple(rows), None)
    total = round(sum(price for _, _, price in rows), 2)
    return Quote(tuple(rows), total, round(order.total(tab) + total, 2) if on_top else None)


def priced(order: Order, text: str, about: Sequence[str], tab: Mapping[str, int]) -> Tuple[OrderItem, ...]:
    """The things whose price the player's ``text`` asks: those it names, or else those that the talk is of.

    "¿Cuánto cuesta?", after "¿quieres un té o un zumo?", asks it of both. What
    is on the bill has been ordered, and is left out where there is another.
    """
    ids = [item for asked in _asked(order, text, about, False) if asked.price for item, _ in asked.items]
    if not ids:
        for sentence in split_sentences(straighten(text)):
            folded = fold(sentence)
            japanese = is_japanese(order, folded)
            if (_KANA_PRICE_OF_IT.match(compact(order, folded)[0]) if japanese else _PRICE_OF_IT.match(flat(folded))) is not None:
                ids = [item for item in about if not tab.get(item)] or list(about)
    shared = {family.id: family.members for family in families(order)}
    wanted = {member for item in ids for member in shared.get(item, (item,))}
    return tuple(item for item in order.items if item.id in wanted)


def asks_how_much(order: Order, text: str, last: bool = False) -> bool:
    """Whether the player's ``text`` asks what it comes to, with not a word on what: "¿Cuánto cuesta?", "いくらですか。".

    ``last``: also where a sentence only ends on it: "Quiero un té y un
    cruasán, ¿cuánto cuesta?"
    """
    for sentence in split_sentences(straighten(text)):
        sentence = re.split(r"[¿,、]", sentence)[-1] if last else sentence
        folded = fold(sentence)
        line, asks = (compact(order, folded)[0], _KANA_PRICE_OF_IT) if is_japanese(order, folded) else (flat(folded), _PRICE_OF_IT)
        if asks.match(line) is not None and _OF_ONE_APART.search(line) is None:
            return True
    return False


def speaks_of_another(order: Order, text: str, items: Collection[str]) -> bool:
    """Whether ``text`` says what tells another item apart: "dos con leche", where the talk is of croissants."""
    line = flat(fold(straighten(text)))
    for name in with_families(order, line):  # "uno y un café con leche" says it of the coffee
        line = line[: name.start] + "." * (name.end - name.start) + line[name.end:]
    return any(
        f" {part} " in line and all(item.id not in items for known, item in family.named if known == name)
        for family in families(order) for part, name in family.parts if " " in part
    )


def says_so_many(order: Order, text: str) -> bool:
    """Whether the player's ``text`` is a number and nothing more: "Dos, por favor.", right after one croissant was ordered."""
    folded = fold(straighten(text))
    if is_japanese(order, folded):
        return _KANA_ONLY_SO_MANY.match(compact(order, folded)[0]) is not None
    return _ONLY_SO_MANY.match(flat(folded)) is not None


def stays_with(order: Order, reply: str, item_id: str) -> bool:
    """Whether the character's ``reply`` leaves the talk with what was just ordered: "¡Un cruasán! ¿Algo más?".

    "袋は一枚でよろしいですか？" takes it elsewhere: "二枚ください" are two bags.
    """
    for sentence in split_sentences(straighten(reply)):
        if is_question(sentence) and names_side_thing(sentence):
            return False
        folded = fold(sentence)
        japanese = is_japanese(order, folded)
        line, named = compact(order, folded) if japanese else (flat(folded), with_families(order, flat(folded)))
        if any(name.item.id != item_id for name in named):
            return False
        if is_question(sentence) and not named and (_KANA_ANYTHING_ELSE.search(line) if japanese else _ANYTHING_ELSE.match(line)) is None:
            return False
    return True


def beyond_a_nod(order: Order, text: str, asked: bool) -> str:
    """The player's ``text`` without the words that only take in an answer: "Vale. Ponme uno." is "ponme uno".

    What is left may order what is within reach. ``asked``: the character's
    last line ended on a question about something else, and "sí, por favor"
    answers that.
    """
    out: List[str] = []
    for sentence in split_sentences(straighten(text)):
        folded = fold(sentence)
        if is_japanese(order, folded):
            left, please = _KANA_NODS.sub("", folded), _KANA_ONLY_PLEASE
        else:
            left, please = _NODS.sub("", flat(folded)), _ONLY_PLEASE
        if left.strip(" .!…。") and not (asked and please.match(left)):
            out.append(left.strip())
    return " ".join(out)


#: "No te lo recomiendo, el cruasán es de ayer.", "おにぎりはあまりおすすめしません。": nothing is put forward that way.
_WARNS_OFF = re.compile(
    r"(?<![a-z'])(?:no (?:te |se |os )?(?:l[oa]s? )?(?:recomiendo|aconsejo|recomendaria)|(?:es|son) de ayer|(?:wouldn't|don't|do not|not) recommend"
    r"|(?:no|not|isn't|aren't) (?:es |son |esta |estan )?(?:muy |tan |very |so )?(?:buen[oa]s?|ric[oa]s?|frescas?|frescos?|good|fresh))(?![a-z'])|あまり|おすすめ(?:でき|し)ません|昨日の"
)


def put_forward(order: Order, text: str, tab: Mapping[str, int]) -> Tuple[Tuple[str, int], ...]:
    """What is not on the bill (``tab``) and the character's ``text`` names: "La tarta de queso está muy rica."

    As one of it, or ``0`` where it speaks of several ("Los cruasanes están
    recién hechos"). Nothing where there is none of it left, where the text
    warns off it, or where it says how many there are to be.
    """
    sentences = split_sentences(straighten(text))
    left = [item for item in dict.fromkeys(items_in(order, text)) if not tab.get(item)]
    if not left or says_none_left(text) or _WARNS_OFF.search(flat(fold(straighten(text)))) is not None:
        return ()
    if any(_so_many_of(order, sentence, item) > 1 for sentence in sentences for item in left):
        return ()
    many = {name.item.id for sentence in sentences for name in with_families(order, flat(fold(sentence))) if is_plural(name.name, name.item)}
    return tuple((item, 0 if item in many else 1) for item in left)


def _so_many_of(order: Order, sentence: str, item_id: str) -> int:
    """The number that the character's ``sentence`` says of an item, or ``0``: "おにぎり二つで300円でございます。" is two."""
    folded = fold(sentence)
    if is_japanese(order, folded):
        line, named = compact(order, folded)
        counts = kana_counts_in(line, named)
    else:
        line = flat(folded)
        named = with_families(order, line)
        counts = counts_in(line, named)
    return max((count or 0 for name, (_, count) in zip(named, counts) if name.item.id == item_id), default=0)
