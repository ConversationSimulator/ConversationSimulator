# SPDX-License-Identifier: Apache-2.0
"""An order that only asked what it comes to, and what the next line makes of it.

"Un café con leche y dos cruasanes, ¿cuánto cuesta?" puts nothing on the bill:
it may be a question and no more. But whoever says it that way has as good as
ordered. "Vale.", "Aquí tienes." and "y un té" go on from there, "solo un
cruasán" wants it with one croissant, and "uf, qué caro" leaves it. So the
next line is read as if all that was priced stood on the bill already, and
where it goes on from there, what it makes of the bill is what it orders.

"¿Cuánto cuesta un cruasán?" only asks. Of that a line has to say more to take
it ("ponme uno"), or put the money down.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Callable, Dict, Mapping, Optional

from . import patterns as re
from .bill import BillRead, is_no, says_enough
from .bill_corrected import ALL, KIND, MORE, asks_for
from .bill_families import with_families
from .bill_kana import KANA_SOME, compact, is_japanese
from .bill_names import HOW_MANY, NUMBER
from .bill_prices import asks_a_price, counts_in, kana_counts_in
from .bill_quote import Items, asks_price_at
from .bill_spaced import flat
from .model import Order
from .text import fold, is_question, split_sentences, straighten

#: Reads the player's line against a bill.
Reads = Callable[[Mapping[str, int]], BillRead]

#: All that stands before the first thing in an order that asks its price: "Hola, perdona, un café y un té, ¿cuánto cuesta?"
_OPENS = re.compile(
    r"^(?: (?:[¿¡,.…]|hola|buenas|buenos dias|buenas tardes|perdon[ae]?|disculp[ae]|oye|oiga|a ver|eh|pues|entonces|y|vale|bueno|si|por favor|rosa"
    r"|hi|hello|excuse me|sorry|so|well|okay|ok|please|and))* $"
)
_SMALL = r"(?:un|una|uno|one|a|an)"

_ACCEPT = (
    r"(?:vale|ok|okay|okey|bien|muy bien|esta bien|(?:me )?parece (?:muy )?bien|perfecto|genial|estupendo|fenomenal|fantastico|claro(?: que si)?"
    r"|de acuerdo|venga|si|correcto|exacto|eso es|por supuesto|desde luego|suena bien|hecho|adelante|yes|yeah|yep|right|all right|alright|good|great"
    r"|fine|perfect|sure|sounds (?:good|great|fine)|d'accord|parfait|gut|oui|ja)"
)
#: "Vale.", "Perfecto, gracias.": and nothing else. A thank-you alone takes nothing.
_ACCEPTS = re.compile(
    rf"^(?=.* {_ACCEPT} )(?: (?:{_ACCEPT}|[,.!…¡;—]|gracias|muchas gracias|por favor|porfa|entonces|pues|bueno|ah|oh|eh|ay|mm+|hm+|rosa"
    r"|thanks|thank you|please|then|well|merci|danke|bitte))+ $"
)
_ACCEPTS_AND = re.compile(rf"^(?: (?:{_ACCEPT}|[,.!…¡;]|gracias|pues|bueno|entonces))* {_ACCEPT}(?: (?:[,.!…¡;]|gracias|entonces))* (?:y|e|and) ")
_THAT = r"(?:es[oa]s?|esto|todo(?: es[oa])?|it(?: all)?|that|them|those|everything|all of (?:it|that|them))"
_TAKES = re.compile(
    r"(?<![a-z'])(?:(?:me|nos) l[oa]s? (?:llevo|llevamos|quedo|quedamos|pones?|das?|traes?|tomo|tomamos|pido)"
    rf"|(?:me|nos) (?:quedo|quedamos|llevo|llevamos) (?:con )?{_THAT}"
    rf"|(?:pon|ponga|da|de|trae|traiga|sirve|sirva|prepara|prepare)(?:me|nos)(?:l[oa]s?| {_THAT})"
    rf"|{_THAT} (?:quiero|queremos|me llevo)|(?:quiero|queremos|quisiera|tomo|tomare|pido) {_THAT}|l[oa]s? (?:quiero|queremos|tomo|tomamos)"
    rf"|i'll (?:take|have) {_THAT}|(?:i|we) want {_THAT}|(?:give|get|bring) (?:me|us) {_THAT}|(?:let's|we'll) (?:take|have) {_THAT})(?![a-z'])"
)
_NOT = re.compile(r"(?<![a-z'])(?:no|ya no|todavia no|aun no|tampoco|nunca|not|don't|sin|si|if|cuando|when)(?: (?:me|te|se|nos|lo|la))? $")
#: Puts the money down, or holds the card out.
_PAYS = re.compile(
    r"(?<![a-z'])(?:aqui (?:tienes?|esta|van?|lo tienes?)|tom[ae](?= [,.!…])|(?:lo |te |le )?(?:pago|pagamos|pagare)(?= )|con (?:la )?tarjeta|en (?:efectivo|metalico)"
    r"|con (?:el )?(?:movil|telefono)|qued(?:ate|ese) con (?:el cambio|la vuelta)|here (?:you (?:go|are)|it is)|keep the change|(?:by|with|in) (?:card|cash))(?![a-z'])"
)
_KANA_PAYS = re.compile(r"どうぞ|カード|現金|クレジット|電子マネー|スイカ|ペイペイ|会計|払い|これで(?:お願い)?")
#: Said once the total is known: how it is paid, or that this is all. Not where the line asks for the bill once more.
_KANA_KNOWS = re.compile(r"どうぞ|カード|現金|クレジット|電子マネー|スイカ|ペイペイ|以上|これで|それで")
_KANA_ASKS_AGAIN = re.compile(r"会計|勘定|いくら|合計|もう一度|もう一回")
_KNOWS = re.compile(r"(?<![a-z'])(?:(?:kaado|genkin|kurejitto) de|ijo?u? desu|(?:kore|sore) de)(?![a-z'])")
_ASKS_AGAIN = re.compile(r"(?<![a-z'])(?:la cuenta|cobra\w*|otra vez|repet\w+|repit\w+|(?:the )?(?:bill|check)|again|(?:o)?kaikei|ikura|mou ichido)(?![a-z'])")
#: Leaves it: too dear, to be thought over, or only asked.
_LEAVES = re.compile(
    r"(?<![a-z'])(?:(?:solo|solamente|nada mas|simplemente) (?:preguntaba|preguntabamos|pregunto|miraba|estoy mirando|estaba mirando|por curiosidad"
    r"|era (?:una pregunta|curiosidad|(?:por|para) saber(?:lo)?)|quer(?:ia|iamos) (?:saber|preguntar|ver)|quiero saber)"
    r"|era (?:solo |nada mas )?(?:una pregunta|(?:por|para) saber(?:lo)?|(?:por )?curiosidad)"
    r"|(?:que|muy|demasiado|un poco|un pelin|bastante|tan|super) car[oa]s?|carisim[oa]s?|es (?:mucho|demasiado|car[oa])(?: dinero)?"
    r"|(?:dejame|dejeme|deja que|tengo que|voy a|necesito|quiero|lo tengo que) (?:lo )?pens(?:ar|arl[oa]|arme|armel[oa])|(?:me )?lo (?:pienso|pensare)"
    r"|no (?:lo )?se(?= [,.!…?])|no estoy segur[oa]|no (?:me )?l[oa]s? (?:quiero|queremos|llevo|pongas?)|no quiero (?:nada|eso|esto)"
    r"|(?:entonces|pues|mejor|ahora|hoy|de momento|por ahora) no|mejor nada|dejal[oa]|olvidal[oa]|olvidate|dejemosl[oa]"
    r"|no (?:tengo|llevo) (?:tanto|suficiente|bastante)|no me (?:llega|alcanza)|no me lo puedo permitir"
    r"|(?:only|just) (?:asking|wondering|curious|looking)|(?:that's|it's|that is|it is) (?:too much|expensive|a lot)|(?:too|so|very) (?:much|expensive|dear)"
    r"|let me think|(?:i'll|i have to|i need to) think|not sure|never ?mind|forget it|i don't want (?:it|that|them))(?![a-z'])"
)
#: ...and takes back what was ordered in the same breath as its price was asked.
_TAKES_BACK = re.compile(
    r"(?<![a-z'])(?:(?:solo|solamente|nada mas|simplemente) (?:preguntaba|preguntabamos|pregunto|era (?:una pregunta|curiosidad|(?:por|para) saber(?:lo)?)"
    r"|quer(?:ia|iamos) (?:saber|preguntar|ver))|era (?:solo |nada mas )?(?:una pregunta|(?:por|para) saber(?:lo)?|(?:por )?curiosidad)"
    r"|(?:ya )?no (?:me )?l[oa]s? (?:quiero|queremos|llevo|pongas?)|(?:ya )?no quiero (?:nada|eso|esto)|dejal[oa]|olvidal[oa]|olvidate|dejemosl[oa]"
    r"|(?:only|just) (?:asking|wondering)|never ?mind|forget it|i don't want (?:it|that|them))(?![a-z'])"
)
#: The same, unless it answers a question: "¿algo más?" "Mejor no."
_BETTER_NOT = re.compile(r"^(?: (?:[,.!…¡;]|no|uf|ay|ah|eh|bueno|pues))* (?:entonces no|pues no|mejor no|mejor nada|better not|then no)(?: (?:[,.!…;]|gracias|muchas gracias|thanks|thank you))* $")
_KANA_TAKES_BACK = re.compile(r"やめ(?:ます|ておきます|とく)|聞いただけ|きいただけ")
_KANA_LEAVES = re.compile(r"高い|たかい|高すぎ|やめ(?:ます|ておきます|とく|る)|いりません|要りません|いらない|結構です|けっこうです|考え|聞いただけ|きいただけ|また今度|また来")
_KANA_ACCEPTS = re.compile(
    r"^(?=.*(?:はい|ええ|うん|(?:わか|分か)りました|了解|いいですね|いいですよ|オーケー|それで|お願い|おねがい))"
    r"(?:はい|ええ|うん|じゃあ|では|あ|(?:わか|分か)りました|了解です?|いいです[ねよ]|オーケー(?:です)?|それ(?:で|を)|お願い(?:します|いたします)?|おねがいします"
    r"|ありがとうございます|どうも|[、。！!…\s])+$"
)
_KANA_TAKES = re.compile(r"(?:それ|これ|そちら|全部|ぜんぶ|両方)[をで]?(?:ください|下さい|お願い|おねがい|いただき|もらい|にします)|(?:買い|もらい|いただき)ます")
#: "Y un té.", "también un té", "un té también": besides what there is.
_BESIDES = re.compile(
    rf"^(?: (?:{_ACCEPT}|[,.!…¡;]|gracias|pues|bueno|entonces|ah|oh))* (?:y|e|and|mas|plus) |(?<![a-z'])(?:tambien|ademas|aparte|also|too|as well|plus)(?![a-z'])"
)
_KANA_BESIDES = re.compile(r"それと|それから|あと|追加|ほかに|他に|も(?:ください|下さい|お願い|おねがい|$|。)|と$")
#: How it is wanted, or how it will be paid: nobody is asked that of what they have not ordered.
_OF_AN_ORDER = re.compile(
    r"(?<![a-z'])(?:para (?:llevar|aqui|tomar(?: aqui)?|comer aqui)|tarjeta|efectivo|metalico|bolsas?|calient[a-z]+|templad[oa]s?|servilletas?|ticket|recibo"
    r"|a nombre de|en (?:la )?(?:mesa|barra)|(?:for )?here or to go|card|cash|bags?|receipt|warm(?:ed)? up)(?![a-z'])|袋|温め|箸|スプーン|カード|現金|レシート|ポイント"
)


def like_an_order(order: Order, text: str) -> bool:
    """Whether the player's ``text`` asks a price the way one orders: "Un café y dos cruasanes, ¿cuánto cuesta?", "おにぎり二つとお茶、いくらですか。".

    Each thing with its number, and the price asked after all of them. Not
    "el té, ¿cuánto cuesta?", nor "¿cuánto cuestan un té y un zumo?".
    """
    for sentence in split_sentences(straighten(text)):
        folded = fold(sentence)
        if is_japanese(order, folded):
            line, names = compact(order, folded)
            asks = asks_price_at(line, japanese=True)
            if asks < 0 or not names or any(name.other for name in names) or re.search(KANA_SOME, line):
                continue
            counts = [count for _, count in kana_counts_in(line, names)]
            return "は" not in line[:asks] and (len(names) > 1 or bool(counts[0])) and "もう" not in line
        line = flat(folded)
        asks = asks_price_at(line, japanese=False)
        named = with_families(order, line)
        if asks < 0 or not named:
            continue
        counts = [count for _, count in counts_in(line, named)]
        lead = re.sub(rf" (?:{_SMALL}|\d+|[a-z]+) $", " ", line[: named[0].start])
        return named[-1].end <= asks and all(counts) and _OPENS.match(lead) is not None and all(
            order.item(name.item.id) is not None for name in named
        )
    return False


def goes_on(reply: str) -> bool:
    """Whether the character's ``reply`` ends by asking what one asks of an order: "¿Algo más?", "¿Para llevar?", "¿Con tarjeta?"."""
    if asks_for(reply) in (MORE, ALL, KIND):
        return True
    last = (split_sentences(straighten(reply)) or [""])[-1]
    return is_question(last) and _OF_AN_ORDER.search(flat(fold(last))) is not None


def knows_total(text: str) -> bool:
    """Whether the player's ``text``, once the total has been told, goes on from there: "カードで。", "はい、以上です。"."""
    said = flat(fold(straighten(text)))
    if asks_a_price(text) or any(is_question(sentence) for sentence in split_sentences(straighten(text))):
        return False
    if _KANA_ASKS_AGAIN.search(said) is not None or _ASKS_AGAIN.search(said) is not None:
        return False
    return _KANA_KNOWS.search(said) is not None or _KNOWS.search(said) is not None or pays_up(text)


def pays_up(text: str) -> bool:
    """Whether the player's ``text`` puts the money down: "Aquí tienes.", "Con tarjeta.", "はい、どうぞ。"."""
    for sentence in split_sentences(straighten(text)):
        said = flat(fold(sentence))
        found = _PAYS.search(said)
        if found is not None and _NOT.search(said[: found.start()]) is None or _KANA_PAYS.search(said) is not None:
            if not is_question(sentence):
                return True
    return False


#: Takes its leave: "hasta luego", "me voy ya". Not "me voy a tomar un té", "tengo que ir al baño".
_BYE = re.compile(
    r"(?<![a-z'])(?:adios|hasta (?:luego|manana|pronto|otra|otro dia|la (?:proxima|vista)|el (?:lunes|martes|miercoles|jueves|viernes|sabado|domingo))"
    r"|nos vemos|chao|chau|ciao|(?:me voy|me tengo que ir|tengo que irme)(?= (?:[,.!…]|ya|corriendo|que)| $)"
    r"|que (?:tengas?|pases?) (?:un )?(?:buen|feliz) (?:dia|finde|fin de semana)"
    r"|good ?bye|bye|see you|have a (?:nice|good|great) (?:day|one)|au revoir)(?![a-z'])"
)
_KANA_BYE = re.compile(r"さようなら|さよなら|(?<!ちょっと)失礼(?:いた)?します|じゃあ?ね|またね|また(?:来|き)ます|sayou?nara|shitsurei (?:ita)?shimasu")
#: Not yet: "cuando me vaya te pago", "luego te pago".
_NOT_YET = re.compile(r"(?<![a-z'])(?:cuando|si|despues|(?<!hasta )luego|mas tarde|al final|al salir|when|if|later)(?![a-z'])")


def takes_leave(text: str) -> bool:
    """Whether the player's ``text`` ends the visit: "Gracias, hasta luego.", "失礼します。", or puts the money down."""
    for sentence in split_sentences(straighten(text)):
        said = flat(fold(sentence))
        found = _BYE.search(said)
        if found is not None and _NOT.search(said[: found.start()]) is None or _KANA_BYE.search(said) is not None:
            if not is_question(sentence):
                return True
    return pays_up(text) and _NOT_YET.search(flat(fold(text))) is None


def leaves_it(text: str) -> bool:
    """Whether the player's ``text`` does not want what was priced: "Uf, qué caro.", "Déjame pensar.", "Solo preguntaba."."""
    said = flat(fold(straighten(text)))
    return _LEAVES.search(said) is not None or _KANA_LEAVES.search(said) is not None


def thinks_again(text: str, read: BillRead, tried: Items, tab: Mapping[str, int], asked: bool) -> BillRead:
    """``read``, the player's ``text`` after a line that ordered something (``tried``) and asked what it comes to.

    "Quiero un café y dos cruasanes, ¿cuánto cuesta?" "5,40 €." "Entonces
    solo el café.": the croissants are off, and nobody has to be asked.
    ``asked``: the character's reply ended on a question, which "mejor no"
    then answers.
    """
    there = {item: min(count, tab[item]) for item, count in tried if tab.get(item)}
    if not there or read.ordered or read.cancelled or read.unclear:
        return read
    if read.besides:
        rest = tuple((item, there[item]) for item in read.besides if item in there)
        return replace(read, cancelled=rest, besides=()) if len(rest) == len(read.besides) else read
    said = flat(fold(straighten(text)))
    if _TAKES_BACK.search(said) or _KANA_TAKES_BACK.search(said) or not asked and _BETTER_NOT.match(said):
        return replace(read, cancelled=tuple(there.items()), kept=())
    return read


#: "Lo quiero con leche", "me lo llevo mañana": taken some other way than as it is.
_SOME_OTHER_WAY = re.compile(
    r"^ (?:con(?! (?:la )?tarjeta)|sin|pero|si|cuando|manana|luego|despues|mas tarde|otro dia|with|without|but|if|when|tomorrow|later)(?![a-z'])"
)


def _takes(text: str) -> bool:
    said = flat(fold(straighten(text)))
    return _KANA_TAKES.search(said) is not None or any(
        _NOT.search(said[: found.start()]) is None and _SOME_OTHER_WAY.match(said[found.end():]) is None for found in _TAKES.finditer(said)
    )


def _accepts(text: str) -> bool:
    """Whether ``text`` says yes to the price, whatever it goes on with: "Vale.", "Perfecto. ¿Tienes wifi?", "vale, y la cuenta"."""
    for sentence in split_sentences(straighten(text)):
        said = flat(fold(sentence))
        if not is_question(sentence) and (_ACCEPTS.match(said) or _ACCEPTS_AND.match(said) or _KANA_ACCEPTS.match("".join(said.split()))):
            return True
    return False


def _besides(text: str) -> bool:
    said = flat(fold(straighten(text)))
    return _BESIDES.search(said) is not None or _KANA_BESIDES.search("".join(said.split())) is not None


def _as_ordered(read: BillRead, items: Items, tab: Mapping[str, int], there: Mapping[str, int]) -> BillRead:
    """``read``, a line read as if ``there`` were the bill, as what it does to ``tab``: what is left of the rest is ordered."""
    after: Dict[str, int] = dict(there)
    for item, count in read.cancelled:
        after[item] = 0 if count is None else max(0, after.get(item, 0) - count)
    for item in read.besides:
        after[item] = tab.get(item, 0)  # "solo el café": none of the others
    for item, count in read.ordered:
        after[item] = after.get(item, 0) + count
    unknown = [item for item, count in items if not count and after.get(item) == 1 and item not in dict(read.ordered)]
    ordered = tuple((item, count - tab.get(item, 0)) for item, count in after.items() if count > tab.get(item, 0) and item not in unknown)
    return replace(
        read, ordered=ordered, cancelled=tuple(pair for pair in read.cancelled if tab.get(pair[0])), kept=tuple(item for item in read.kept if tab.get(item)),
        unclear=(*read.unclear, *((item, HOW_MANY) for item in unknown)), besides=(),
    )


#: What was offered or priced, pointed at: "ponme esa", "me quedo con ese también".
_POINTING = (
    r"(?:me (?:pones?|das?|traes?|sirves?)|ponme|pon|ponga(?:me)?|dame|deme|quiero|quisiera|queria|querria|traeme|traigame|tomare|tomo|pido|probare|pruebo"
    r"|me (?:quedo|llevo)(?: con)?|i'll (?:have|take|try)|give me)"
)
_POINTED = rf"(?:{_POINTING} )?(?:es[aeo]s?|est[aeo]s?|(?:that|this) one)(?: mism[oa]s?)?(?: (?:tambien|por favor|please|too))?"
#: Said last, a bare "y eso" is "and that's it".
_POINTED_LAST = (
    rf"(?:{_POINTING} (?:es[aeo]s?|est[aeo]s?)|es[ae]s?|es[oa]s|est[ae]s?|(?:eso|esto)(?= tambien)|(?:that|this) one)(?: mism[oa]s?)?(?:(?: ,)? (?:tambien|por favor|please|too|gracias))*"
)
_POLITELY = r"(?: (?:si|yes|vale|pues|bueno|genial|perfecto|gracias|hola|buenas|venga|ok|[,.!¡]))*"
#: "Ponme esa, y un cortado", and "un cortado y esa": something else is asked for with it. Not "eso y nada más".
_THAT_AND = re.compile(rf"^{_POLITELY} {_POINTED} (?:[,.!] |(?=(?:y|and|mas|con) ))(?:(?:y|and|mas|con) )?(?=(?:me pones? |ponme |quiero |also |tambien )?(?:{NUMBER}|otr[oa]s?) )")
_AND_THAT = re.compile(rf"(?<=[a-z]) (?:, )?(?:y|and) (?:tambien |also )?{_POINTED_LAST}(?= (?:[.!,] )*$)")


_SOME = re.compile(rf" (?:{NUMBER}|otr[oa]s?) ")
#: All that was put forward: "los dos", "uno de cada", "両方", "一つずつ".
_EVERY = r"(?:l[oa]s dos(?: cosas)?|amb[oa]s(?: cosas)?|un[oa] de cada(?: un[oa]| cosa)?|both(?: of them)?|one (?:of )?each)"
_KINDLY = r"(?:(?: ,)? (?:tambien|por favor|please|too|gracias))*"
_EVERY_AND = re.compile(
    rf"^{_POLITELY} (?:{_POINTING} )?{_EVERY}{_KINDLY} (?:[,.!] |(?=(?:y|and|mas|con) ))(?:(?:y|and|mas|con) )?"
    rf"(?=(?:me pones? |ponme |quiero |also |tambien )?(?:{NUMBER}|otr[oa]s?) )"
)
_AND_EVERY = re.compile(rf"(?<=[a-z]) (?:, )?(?:y|and) (?:tambien |also )?(?:{_POINTING} )?{_EVERY}{_KINDLY}(?= (?:[.!,] )*$)")
_KANA_EVERY_AND = re.compile(
    r"^(?:じゃあ|では|はい|ええ|うん|すみません|、|。)*(?:両方(?:とも)?|どちらも|どっちも|(?:二つ|ふたつ)とも|(?:それぞれ)?(?:一つ|ひとつ|1つ|一個|1個)ずつ)"
    r"(?:を|で)?(?:、|と、?|(?:ください|下さい|お願いします|おねがいします|もらいます|もらえますか)[。、!！]+)(?=.*(?:ください|下さい|お願い|おねがい|もら))"
)
#: "No quiero los dos, solo el cruasán.", "Solo el cruasán, no los dos.": what is left of it is the order.
_NOT_EVERY = re.compile(
    rf"^(?: (?:no|nah|,|\.|pues|mejor|bueno))* (?:no (?:(?:l[oa]s|me|nos) )?(?:(?:quiero|queremos|necesito|pongas?) )?|not |(?:i|we) (?:don't|do not) (?:want|need) )"
    rf"{_EVERY}{_KINDLY} [,.;] (?:pero |sino |but )?"
    r"(?=(?:mejor |quiero |ponme |me pones? |dame |me quedo |i'll |i want )?(?:solo|solamente|nada mas|only|just|con|mejor|prefiero|el|la|un[oa]?|the|one|a) )"
)
_NOT_EVERY_AFTER = re.compile(rf"(?<=[a-z]) , (?:y |pero |and |but )?no(?:t)? {_EVERY}{_KINDLY}(?= (?:[.!,] )*$)")
_ONE_AND = re.compile(
    rf"^{_POLITELY} (?:{_POINTING} )?(?:un[oa]|one)(?: (?:de es[oa]s|of (?:those|them)))?{_KINDLY} (?:[,.!] |(?=(?:y|and) ))(?:(?:y|and) )?(?=(?:{NUMBER}|otr[oa]s?) )"
)
_KANA_ONE_AND = re.compile(
    r"^(?:じゃあ|では|はい|ええ|うん|すみません|、|。)*(?:それ|これ|そちら|こちら|(?:一つ|ひとつ|1つ|一個|1個))(?:(?:を|で|に(?:します)?)?、?"
    r"(?:ください|下さい|お願いします|おねがいします|もらいます|もらえますか)?)[。!！]+(?=.*(?:ください|下さい|お願い|おねがい|もら))"
)


def every_and(text: str) -> Optional[str]:
    """What the player's ``text`` asks for besides all that was put forward, or None where it does not take all of it.

    "Los dos, y un cortado." gives "un cortado .", and "両方ください。お茶も
    ください。" gives "お茶もください。".
    """
    if is_question(text):
        return None
    folded = fold(text)
    kana = _KANA_EVERY_AND.match(folded)
    if kana is not None:
        return folded[kana.end():]
    said = flat(folded)
    first = _EVERY_AND.match(said)
    if first is not None:
        return said[first.end():].strip()
    last = _AND_EVERY.search(said)
    if last is None or _NOT.search(said[: last.start()]) or _SOME.search(said[: last.start()] + " ") is None:
        return None
    return (said[: last.start()] + said[last.end():]).strip()


def not_every(text: str) -> Optional[str]:
    """What is left of the player's ``text`` that turns down having both: "no quiero los dos, solo el cruasán" gives "solo el cruasan"."""
    said = flat(fold(text))
    if is_question(text):
        return None
    first, last = _NOT_EVERY.match(said), _NOT_EVERY_AFTER.search(said)
    if first is not None:
        return said[first.end():].strip()
    return None if last is None else (said[: last.start()] + said[last.end():]).strip()


def yes_and(order: Order, besides: str) -> str:
    """A yes to what was put forward, with ``besides``: "Sí, y un cortado."."""
    return f"はい、{besides}" if is_japanese(order, fold(besides)) else f"Sí, y {besides}"


def one_and(text: str) -> Optional[str]:
    """What the player's ``text`` asks for besides one of several things: "Ponme uno, y un cortado.", "それをください。お茶も。"."""
    if is_question(text):
        return None
    folded = fold(text)
    kana, found = _KANA_ONE_AND.match(folded), _ONE_AND.match(flat(folded))
    return folded[kana.end():] if kana is not None else None if found is None else flat(folded)[found.end():].strip()


def points_and(text: str) -> Optional[str]:
    """What the player's ``text`` asks for besides the thing it points at, or None where it does not point at one.

    "Ponme esa, y un cortado." gives "un cortado .", and so does "Un cortado
    y esa.".
    """
    if is_question(text):
        return None
    said = flat(fold(text))
    first = _THAT_AND.match(said)
    if first is not None:
        return said[first.end():].strip()
    last = _AND_THAT.search(said)
    if last is None or _NOT.search(said[: last.start()]) or _SOME.search(said[: last.start()] + " ") is None:
        return None
    return (said[: last.start()] + said[last.end():]).strip()


def as_if_ordered(
    order: Order, text: str, items: Items, tab: Mapping[str, int], reads: Reads, plain: BillRead, *, ordered: bool, goes_on: bool, pays: bool,
    pointed: bool = False,
) -> Optional[BillRead]:
    """The player's ``text``, read as what it makes of what was priced, or None where it does not go on from there.

    ``items`` is what was priced, and how many of each (``0`` where that was
    not said). ``ordered``: it was said like an order (``like_an_order``).
    ``goes_on``: the character went on as if it were one ("¿algo más?"), so
    that a no is no no to it. ``pays``: the line asks for the bill, or pays.
    ``pointed``: it takes it, and orders something else (``points_and``).
    ``reads`` reads the line against a bill, and ``plain`` is that reading
    against the one there is.
    """
    there = {**tab, **{item: count or 1 for item, count in items}}
    read = reads(there)
    whole = _as_ordered(read, items, tab, there)
    ours = {item for item, _ in items}
    if ours.intersection(read.named):
        changed = ours.intersection([item for item, _ in (*read.cancelled, *read.ordered)] + list(read.besides))
        if changed and (ordered or not ours.intersection(item for item, _ in plain.ordered)):
            return whole  # "solo un cruasán", "sin el café", "y otro cruasán"
        if ordered and goes_on and not leaves_it(text):
            return whole
        # (Of one that was only asked about, "los cruasanes" leaves open how many.)
        picked = tuple((item, count) for item, count in items if item in read.named and (count > 1 or count and ordered))
        if picked and plain.unclear and not read.unclear and not leaves_it(text):
            # "Vale, los cruasanes.", "el café y los cruasanes": as many as were priced, and what else it asks for.
            besides = tuple(pair for pair in read.ordered if pair[0] not in ours)
            return replace(whole, ordered=(*picked, *besides), unclear=())
        return None
    if leaves_it(text):
        return None
    others = bool(read.named or read.ordered or plain.ordered or plain.unclear)
    if others:
        return whole if pointed or ordered and (goes_on or _besides(text)) else None  # "Y un té."
    if pays and (ordered or not tab):
        return whole
    if _takes(text) and not is_question(text):
        return whole  # "me lo llevo", "ponme eso"
    if not ordered:
        return None
    if goes_on or _accepts(text):
        return whole
    return whole if is_no(text) and says_enough(text) and not asks_a_price(text) and not _only_no(text) else None


def _only_no(text: str) -> bool:
    """"No, gracias.", where nothing was asked, is a no to the whole of it. "Eso es todo." and "nada más" are not."""
    said = flat(fold(straighten(text)))
    return re.search(r"(?<![a-z'])(?:es todo|nada mas|solo eso|con eso|ya esta|that's (?:all|it)|nothing else|that is all)(?![a-z'])|以上|これで|それで", said) is None

