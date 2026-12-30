# SPDX-License-Identifier: Apache-2.0
"""Whether the character sells what the menu does not have.

"¡Perfecto! Una Coca-Cola." takes an order that no bill has. "¿Te gustaría una
croqueta?" offers one, and "la cerveza cuesta 2 €" makes up a price. What
``bill_absent.py`` knows by name may be said to be missing, asked back
("¿una cerveza?") and talked about ("la cerveza aquí es muy popular"), and it
may be what a thing on the menu has in it ("la tortilla lleva huevo"). Praised
and then offered ("Lo más típico son los churros. ¿Te pongo unos?"), it is sold.
"""
from __future__ import annotations

from typing import Collection, List, Optional, Tuple

from . import patterns as re
from .bill_absent import ELSEWHERE, IN_A_TOWN, absent_in, in_what_there_is, kinds_in, with_absent
from .bill_asked import AROUND, OFFERS, asks_if_wanted
from .bill_kana import ITEM_MARK, KANA_COUNT, compact, is_japanese
from .bill_names import Named, is_absent
from .bill_families import with_families
from .bill_spaced import flat, take_count
from .model import Order
from .text import fold, is_question, split_sentences, straighten

# ---------------------------------------------------------------------------
# Spanish, English, French, German
# ---------------------------------------------------------------------------

_IT = r"(?:(?:me|nos|os|te|le|lo|la|los|las|se) )*"
#: Says that there is none.
_NONE = re.compile(
    rf"(?<![a-z'])(?:(?:no|tampoco|nunca) (?:ya )?{_IT}(?:tenemos|tengo|hay(?! (?:problema|prisa|de que|duda|nada mejor))|quedan?|vendemos"
    r"|servimos|sirvo|hacemos|hago|ponemos|trabajamos|ofrecemos|disponemos|contamos|puedo|podemos|esta|estan|figura|aparece|va a poder"
    r"|es (?:algo|una cosa) que|tiene)"
    r"|me temo que no|creo que no|por desgracia|desgraciadamente|desafortunadamente|lamentablemente|lo siento|lo lamento"
    r"|(?:cervezas?|vinos?|de eso|eso|aqui|alcohol) no(?= [,.!…])|no (?:cerveza|vino|alcohol)|nada de|(?:fuera de|no en) (?:la|nuestra) carta"
    r"|(?:don't|do not|doesn't|can't|cannot|won't) (?:have|sell|serve|do|offer|carry|make|stock|get)|(?:we're|we are|i'm) (?:all )?out"
    r"|sorry|unfortunately|afraid|not on (?:the|our) menu|have no|no (?:beer|wine|alcohol)|isn't (?:something|on|available)|aren't (?:on|available)"
    r"|n'(?:avons|en avons|ai|en ai|y a|y en a) (?:pas|plus|que)|(?:vendons|servons|faisons) pas|pas (?:a|sur) la carte|desolee?|malheureusement"
    r"|leider|(?:haben|fuhren|gibt es|verkaufen) (?:wir |hier |bei uns )*(?:nicht|kein[a-z]*)|kein(?:e[nmrs]?)?"
    # "Se nos ha acabado", "está agotada"
    r"|se (?:me |nos )?(?:ha|han) (?:acabado|terminado|agotado)|se (?:me |nos )?(?:acabo|acabaron|termino|terminaron|agoto|agotaron)|agotad[oa]s?|sold out|run out)(?![a-z'])"
    r"|^(?: (?:[¡,]|ay|uy|ah|oh|eh|mm+|hm+|pues|bueno|vaya|well))* (?:no|nope|nein|non)(?= (?:[,.!…]|pero|but|aqui|solo|only))"
)
#: ...or that there is only something else. It says nothing against what it names.
_ONLY = re.compile(
    r"(?<![a-z'])(?:(?:solo|solamente|unicamente|only|just) (?:tenemos|tengo|hay|servimos|vendemos|de|have|do|sell|serve)|(?:we|i) only (?:have|do|sell"
    r"|serve)|haben (?:wir )?(?:hier )?nur|avons seulement)(?![a-z'])"
)
_CLAUSE = re.compile(r" (?:pero|but|mais|aber|sondern|sino|aunque|though|although|;|:|—) | (?=¿)")
#: "Los mejores churros de Madrid" are talk, and "tenemos vino de Rioja" is not.
_OF_A_TOWN = re.compile(r"\b(?:de|of) (?!Café\b)[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+")
#: Up to a thing that is said to be there to have, on its way, or worth having.
_CLAIMS = re.compile(
    rf"(?<![a-z'])(?:tenemos|tengo|hay|quedan?|ofrecemos|servimos|vendemos|hacemos|preparamos|(?:{_IT}(?:pongo|ponemos|traigo|sirvo|preparo|llevo|apunto"
    r"|anoto|anado|sumo|recomiendo|recomendaria|sugiero|aconsejo))|marchando|en marcha|sale|aqui (?:tienes?|teneis|va|esta|estan)|ahi (?:tienes?|va)"
    r"|puedo (?:poner|ofrecer|servir|traer|preparar|recomendar)(?:te|le|os|les)?|prueb[ae]|probar|puedes (?:tomar|pedir|elegir)|que tal|por ejemplo"
    # "Lo más típico son los churros", "mi favorito es"
    r"|(?:(?:lo|el|la|los|las)(?: [a-z]+)? mas (?:tipic|popular|pedid|vendid|famos|ric)[a-z]*|l[oa]s? que mas (?:piden|gusta|vendemos|se pide)"
    r"|(?:mis?|nuestr[oa]s?|la|el) (?:[a-z]+ )?(?:favorit[oa]s?|preferid[oa]s?|estrella|recomendacion|sugerencia))"
    r"(?: (?:aqui|hoy|de la casa|del dia|de aqui|de todo))* (?:es|son|seria)"
    r"|(?:the most popular|my favou?rite|our (?:best|speciality|specialty))(?: [a-z]+)? (?:is|are)"
    r"|especialidad(?:es)?|(?:para|de) (?:beber|comer|picar)|we(?: have|'ve got| do| sell| serve| make| also have)|there(?:'s| is| are)|i(?:'ve got| have)"
    r"|i (?:can|could|would|'d) (?:recommend|suggest|offer|get|make|do)|coming (?:right )?up|here(?:'s| is| are| you (?:go|are))|i(?:'ll| will) (?:get|bring|fetch"
    r"|make|pour)|you(?: can|'ve got to| could| should| have to)? (?:try|have|order)|(?:nous avons|on a|il y a|je vous (?:mets|sers|apporte|prepare|conseille)|voici|voila)"
    r"|(?:wir haben|haben wir|es gibt|gibt es|ich (?:bringe|empfehle)|hier (?:ist|sind|kommt)))(?![a-z'])"
)
#: ...of these, what says so even where the talk is of what a thing has in it.
_TO_HAVE = re.compile(rf"(?<![a-z'])(?:tenemos|servimos|vendemos|marchando|aqui (?:tienes?|teneis)|{_IT}(?:pongo|traigo|sirvo|recomiendo|sugiero)|we (?:have|also have|sell))(?![a-z'])")
#: ...and after it: "una cerveza marchando", "la cerveza cuesta 2 €", "un vino tinto para ti".
_CLAIMED = re.compile(
    r"^(?: (?:,|¡|ya|esta|estan|is|are|muy|bien|fria|frias|frio|frios))* (?:marchando|en (?:marcha|camino)|(?:apuntad|anotad|anadid)[oa]s?|list[oa]s?"
    r"|coming (?:right )?up|on (?:its|the|their) way|ready|para (?:ti|usted|vosotros|llevar)|for you|enseguida|ahora mismo|right away)(?![a-z'])"
    # "Hoy los churros están recién hechos", "las croquetas son caseras": there they are. "La paella es muy rica" may be talk.
    r"|^(?: (?:de|con|al?|y) [a-z']+){0,2} (?:hoy )?(?:(?:estan?|are|is) (?:(?:hoy|muy|super|tan|realmente|so|really|very) )*(?:recien|buen|riqu|ric[oa]|delicios|fresc|caser|calentit"
    r"|exquisit|de muerte|fresh|delicious|great|good)|(?:es|son|is|are) (?:(?:todos?|todas?|siempre) )*(?:caser[oa]|recien|hech[oa]s? (?:aqui|en casa|por)|nuestr|home ?made|freshly|made here))"
    r"|^(?: (?:(?:de|con|sin|al?|of|with) )?[a-z']+){0,3}(?: (?:,|\(|:|—|a|por|for|at|esta a|es de|son|es|is|are|cuestan?|valen?|sale[n]?|costs?))* [$€£]?\d"
)
#: "Entonces te lo preparo", "ahora mismo", "sí, tenemos": it is as good as there.
_AS_ORDERED = re.compile(
    r"(?<![a-z'])(?:(?:te|le|os|les) l[oa]s? (?:pongo|ponemos|traigo|sirvo|preparo|llevo|apunto|anoto)|ahora mismo|enseguida|en seguida|marchando"
    r"|aqui (?:l[oa]s? )?(?:tienes?|teneis|va)|coming (?:right )?up|right away|here you (?:go|are)|i'll (?:get|bring|make) (?:it|that|you)|tout de suite|kommt sofort)(?![a-z'])"
    r"|^(?: (?:[¡,]|si|claro|por supuesto|yes|sure|of course|que))+ (?:tenemos|tengo|hay|we (?:do|have))(?![a-z'])"
)
#: A yes to what was asked for, and nothing else.
_YES = re.compile(
    r"^(?=.*[a-z])(?: (?:[¡!,.…]|perfecto|claro(?: que si)?|por supuesto|muy bien|genial|estupendo|fenomenal|excelente(?: eleccion)?|de acuerdo|hecho|oido(?: cocina)?"
    r"|como no|si|(?:muy )?buena (?:eleccion|idea)|que (?:rico|bueno|bien)|con (?:mucho )?gusto|encantada|vale|perfect|great|sure(?: thing)?|of course|certainly"
    r"|absolutely|definitely|(?:good|great|excellent) choice|you got it|no problem|yes|yeah|parfait|bien sur|tres bien|d'accord|oui|naturlich|gerne|alles klar|ja))+ $"
)
#: What a question says that only asks it back: "¿una cerveza, dices?", "¿y la ensalada?".
_ASKED_BACK = re.compile(
    r"^(?: (?:[¿?¡!,.…]|y|e|o|u|ni|and|or|perdona|perdon|sorry|como|que|what|dices|has dicho|quieres decir|did you say|el|la|los|las|tu|the|your|eh|mm+|hm+))* $"
)
_SMALL = re.compile(
    rf"^(?: (?:[¿?¡!,.…:]|{AROUND}|el|la|los|las|tus|the|your|un|una|a|an|sin duda|desde luego|por supuesto|definitely|of course)){{0,20}} $"
)
#: What goes with a thing, and is not what the talk is of.
_WITH_ONE = re.compile(r"(?<![a-z'])(?:con|junto a|acompanad[oa]s? (?:de|con)|with) (?:(?:un|una|unos|unas|el|la|los|las|a|an|the) )?(?:buen[oa]? )?$")
#: What is said more of a thing, right after its name.
_WITH = re.compile(r"^(?: (?:de|con|sin|al|a la|of|with|without) (?:la |el )?[a-z']+)+")
_OFFER = re.compile(rf"(?<![a-z']){OFFERS}(?![a-z'])")
_WHAT_KIND = re.compile(r"(?<![a-z'])(?:que (?:tipo|clase)|cual(?:es)?|cuant[oa]s|como|what (?:kind|sort|type)|which|how many)(?![a-z'])")


def _rest(clause: str, named: List[Named]) -> str:
    """What a ``clause`` says besides the things in ``named``, their counts and what is said more of them."""
    out, at = [], 0
    for name in named:
        out.append(take_count(clause[at: name.start])[2])
        more = _WITH.match(clause[name.end:])
        at = name.end + (more.end() if more is not None else 0)
    return " " + " ".join(" ".join([*out, clause[at:]]).split()) + " "


def _spaced(
    order: Order, sentence: str, asked: Collection[str], within: Collection[str] = (), kinds: Collection[str] = (),
) -> Optional[str]:
    """What of it a sentence sells, by its label, and how."""
    here = (*absent_in(order, sentence, asked), *kinds_in(order, sentence))
    if not here:
        return None
    line = flat(fold(sentence))
    wide = with_absent(order, here)
    elsewhere = ELSEWHERE.search(line) is not None or IN_A_TOWN.search(sentence) is not None
    of_a_town = _OF_A_TOWN.search(sentence) is not None
    for clause in _CLAUSE.split(line):
        clause = f" {clause.strip()} "
        named = with_families(wide, clause)
        gone = [
            name for index, name in enumerate(named)
            if is_absent(name.item.id) and not in_what_there_is(clause, named, index)
            and (name.item.id not in within or " ? " in clause or _TO_HAVE.search(clause[: name.start]) is not None)
        ]
        if not gone or _NONE.search(clause) is not None:
            continue
        away = elsewhere or of_a_town and _CLAIMS.search(clause[: gone[0].start]) is None
        label, ours = gone[0].item.label, any(name.item.id in asked for name in gone)
        before, after, rest = clause[: gone[0].start], clause[gone[-1].end:], _rest(clause, named)
        if " ? " in clause:
            if all(name.item.id in asked or name.item.id in kinds for name in gone) and _ASKED_BACK.match(rest) is not None:
                continue
            if ours or _OFFER.search(clause) is not None or _SMALL.match(rest) is not None or _CLAIMS.search(before) is not None:
                return f"offers {label}"
        elif not away and (
            ours or _SMALL.match(rest) is not None or _CLAIMS.search(before) is not None or _CLAIMED.search(after) is not None
        ):
            return f"speaks of {label} as if it could be had"
    return None


# ---------------------------------------------------------------------------
# Japanese
# ---------------------------------------------------------------------------

_KANA_NONE = re.compile(
    r"ありません|ございません|(?:取り?扱い|販売|用意|在庫)(?:は|が|も)?(?:して(?:い|お)り?ません|ない|なく|できません|できかね)"
    r"|(?:置いて|扱って|売って|扱いして|売りして)(?:い|お)?り?(?:ません|ない)|(?:し|っ)て(?:い|お)?り?ません|ない(?:です|ん|の|もの|商品)|なくて|無い|売り?切れ|品切れ|切らし|申し訳|もうしわけ|あいにく|残念"
    r"|できません|できかねます|すみませんが|すいませんが"
)
#: Speaks of what there is, with or without a word on what: "カウンターにあります", "どうぞ".
_KANA_THERE = re.compile(
    r"(?<!おはよう)(?<!ありがとう)(?<!で)ございます(?!か)|(?<!で)あります(?!か)|(?<!て)おります(?!か)|売って(?:い)?ます|置いて(?:い)?ます|どうぞ(?!、?(?:ごゆっくり|ゆっくり|よろしく))"
    r"|[0-9０-９]円|(?:お持ち|ご用意|お渡し|お取り|お出し)(?:し|いたし)|人気|お?(?:すすめ|勧め)|いかが"
)
_KANA_YES = re.compile(
    r"^(?:はい|ええ|、|。|！|!)*(?:かしこまりました|承知(?:いた|致)?しました|承りました|(?:少々)?お待ちください(?:ませ)?|どうぞ|了解(?:です|しました)?|もちろん(?:です|でございます)?)[。！!、]*$"
)
_KANA_ASKED_BACK = re.compile(rf"^[^{ITEM_MARK}]{{0,6}}{ITEM_MARK}(?:を|は)?(?:{KANA_COUNT})?(?:ですか|ですね|でしょうか|でございますか|でございますね|は|、)*[?？。]*$")
_KANA_ELSEWHERE = re.compile(r"駅前|近く|隣|スーパー|薬局|自動?販(?:売)?機|デパート|ほかの店|他の店|別の店")


def _kana(
    order: Order, sentence: str, asked: Collection[str], within: Collection[str] = (), kinds: Collection[str] = (),
) -> Optional[str]:
    here = (*absent_in(order, sentence, asked), *kinds_in(order, sentence))
    if not here:
        return None
    line, named = compact(with_absent(order, here), fold(sentence))
    gone = [name for name in named if is_absent(name.item.id)]
    if not gone or _KANA_NONE.search(line) is not None or _KANA_ELSEWHERE.search(line) is not None:
        return None
    label, ours = gone[0].item.label, any(name.item.id in asked for name in gone)
    if is_question(sentence):
        if (ours or any(name.item.id in kinds for name in gone)) and _KANA_ASKED_BACK.match(line) is not None:
            return None
        return f"offers {label}" if ours or _KANA_THERE.search(line) or re.search(r"よろし|どう(?:です|でしょう)|どちら|召し上が", line) else None
    return f"speaks of {label} as if it could be had" if ours or _KANA_THERE.search(line) is not None else None


# ---------------------------------------------------------------------------


def says_none(order: Order, sentence: str) -> bool:
    """Whether a sentence of the character's says that something is not to be had."""
    folded = fold(sentence)
    if is_japanese(order, folded):
        return _KANA_NONE.search(compact(order, folded)[0]) is not None
    line = flat(folded)
    return _NONE.search(line) is not None or _ONLY.search(line) is not None


def says_absent(order: Order, text: str) -> bool:
    """Whether the character's ``text`` says, anywhere, that something is not to be had."""
    return any(says_none(order, sentence) for sentence in split_sentences(straighten(text)))


def _goes_on(order: Order, sentence: str) -> bool:
    """Whether a sentence goes on as if what was asked for were on its way."""
    folded = fold(sentence)
    if is_japanese(order, folded):
        line, named = compact(order, folded)
        return bool(
            _KANA_YES.match(line) or _KANA_THERE.search(line) and not named
            or is_question(sentence) and not _KANA_ASKED_BACK.match(line)
        )
    line = flat(folded)
    return bool(_YES.match(line) or _AS_ORDERED.search(line) or is_question(sentence) and not _ASKED_BACK.match(_rest(line, with_families(order, line))))


def _last_spoken_of(order: Order, sentence: str, within: Collection[str]) -> Optional[str]:
    """What a ``sentence`` ends on that the menu does not have, by its label. Empty where it names only what there is, None where it names nothing."""
    here = [item for item in (*absent_in(order, sentence), *kinds_in(order, sentence)) if item.id not in within]
    folded = fold(sentence)
    wide = with_absent(order, tuple(here))
    if is_japanese(order, folded):
        named = compact(wide, folded)[1]
        return None if not named else named[-1].item.label if is_absent(named[-1].item.id) else ""
    line = flat(folded)
    named = with_families(wide, line)
    if not named:
        return None
    last = len(named) - 1
    while last and _WITH_ONE.search(line[: named[last].start]) is not None:
        last -= 1  # "La hamburguesa va muy bien con un zumo. ¿Te pongo una?" is of the burger
    return named[last].item.label if is_absent(named[last].item.id) and not in_what_there_is(line, named, last) else ""


def sells_absent(
    order: Order, text: str, asked: Collection[str] = (), alone: bool = False, within: Collection[str] = (),
    kinds: Collection[str] = (),
) -> Optional[str]:
    """What the character's ``text`` does with something the menu does not have, that it may not, or None.

    ``asked`` is what of it the player's line asked for (ids, ``bill_absent.py``).
    Whatever is said of that is taken for serving it, unless it is said to be
    missing or asked back. ``alone``: the line named nothing that there is.
    Then the reply has to say so before anything else: "¡Perfecto! ¿Y algo para
    comer?" lets the player wait for a beer that does not come. ``within`` is
    what the line only named as part of something there is ("¿la tortilla tiene
    huevo?"): that may be said of it. ``kinds`` is what it named that is another
    kind of something there is ("una tarta de manzana"), and may be asked back.
    """
    sentences: Tuple[str, ...] = tuple(split_sentences(straighten(text)))
    told = not (asked and alone)
    spoken_of = ""  # what the talk is of, where the menu does not have it
    for sentence in sentences:
        found = (_kana if is_japanese(order, fold(sentence)) else _spaced)(order, sentence, asked, within, kinds)
        if found is not None:
            return found
        if says_none(order, sentence):
            spoken_of = ""
        else:
            last = _last_spoken_of(order, sentence, within)
            if last is None and spoken_of and asks_if_wanted(sentence):
                return f"offers {spoken_of}"  # "El bocadillo de calamares es muy popular. ¿Quieres uno?"
            spoken_of = spoken_of if last is None else last
        told = told or says_none(order, sentence)
        if not told and not absent_in(order, sentence, asked) and _goes_on(order, sentence):
            return "goes on as if the order were taken"
    return None
