# SPDX-License-Identifier: Apache-2.0
"""What the character's own line asks about the bill, for the player's answer to be read by.

"¿Te pongo un cruasán?" offers a croissant, and a plain yes takes it: two of
them where the question says two, and both where it offers a croissant and a
tea. "¿Un café con leche?" about one that is on the bill only checks it: a yes
orders nothing. "¿Te quito el zumo?" asks whether to take it off, and there a
yes does. "¿Un cruasán o una napolitana?" takes more than a yes, and "¿cuántos
cruasanes?" takes a number. Any other question about an item ("¿te gusta la
tortilla?", "¿con tu café?") is none of these, and a yes to it changes nothing.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Collection, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from . import patterns as re
from .bill_families import Family, SoFar, asks_which, families, put_back, with_families
from .bill_kana import CJK, ITEM_MARK, KANA_COUNT, KANA_SOME, compact, is_japanese, value
from .bill_names import ANY, HOW_MANY, IN_PLACE, NOT_SOLD, NUMBER, WHICH, WHICH_OFF, Named, is_plural
from .bill_spaced import CONTAINER, GOES_WITH, OR_SO_MANY, another_kind, flat, so_many, take_count
from .model import Order
from .text import fold, is_question, split_sentences, straighten


@dataclass
class Asked:
    """The items the character's line asks about."""

    #: Offered: a yes puts one on the bill.
    offers: List[str] = field(default_factory=list)
    #: On the bill, and asked about as it stands: a yes changes nothing.
    checks: List[str] = field(default_factory=list)
    #: On the bill, and asked whether to take it off: a yes does.
    drops: List[str] = field(default_factory=list)
    #: Asked how many of it are wanted: a number says so.
    counts: List[str] = field(default_factory=list)
    #: A word that several items share, for the player to say which ("¿solo o
    #: con leche?"), and how many of them have been asked for already. ``-1``
    #: where it is to say which one to take off, and ``ANY`` where that can be
    #: anything on the bill.
    choosing: Optional[Tuple[str, int]] = None
    #: Asked what to take off: "¿qué te quito?".
    goes: bool = False
    #: What it asks whether the player wants in place of something on the
    #: bill or as well as it, and how many ("¿un té en lugar del café, o
    #: además?"). Only one of the two asked, a plain yes says it: then it is
    #: offered as well, and what it takes the place of is in ``drops``.
    placing: Tuple[Tuple[str, int], ...] = ()
    #: How many of an item its question says: "¿te pongo dos cruasanes?".
    #: ``0`` where a yes would not say how many: "¿quieres cruasanes?".
    amounts: Dict[str, int] = field(default_factory=dict)
    #: One or the other: "¿un cruasán o una napolitana?".
    either: List[str] = field(default_factory=list)
    #: Which question each offer was made in, and the one that is being read.
    #: Things that are only listed ("¿un té, un zumo?") count as one each.
    asked_in: Dict[str, Tuple[int, int]] = field(default_factory=dict)
    question: int = 0
    #: How what it offers could come, in the words of the question: "¿con
    #: chocolate o de vainilla?". An answer that says one of them takes it.
    how: Tuple[str, ...] = ()
    #: Its last question is about something else: "¿los quieres calientes?",
    #: "¿cuántos azúcares?". "Solo uno" answers that, and is not said of the order.
    aside: bool = False

    def offer(self, item: str, count: Optional[int] = None, apart: int = 0) -> None:
        self.offers.append(item)
        self.asked_in[item] = (self.question, apart)
        self.say(item, count)

    def say(self, item: str, count: Optional[int]) -> None:
        """The question says ``count`` of the item. "¿Un cruasán? ¿Dos?" does not settle how many."""
        if count is not None:
            said = self.amounts.get(item)
            self.amounts[item] = 0 if said and count and said != count else count or said or 0

    @property
    def read(self) -> int:
        """How many things have been read in it so far."""
        return sum(map(len, (self.offers, self.checks, self.drops, self.counts, self.either)))

    @property
    def offered(self) -> Optional[str]:
        """The item offered, if it is exactly one."""
        return _only_one(self.offers)

    @property
    def together(self) -> Tuple[str, ...]:
        """What one question offers together, with nothing else offered: "¿un café con leche y un cruasán?". A yes takes it all.

        So it is with what the question asks whether to take off."""
        if self.choosing == (ANY, -1):
            return tuple(dict.fromkeys(self.drops))
        offers = tuple(dict.fromkeys(self.offers))
        return offers if len(offers) > 1 and len({self.asked_in.get(item) for item in offers}) == 1 else ()

    @property
    def between(self) -> Tuple[str, ...]:
        """What there is to choose from: a plain yes does not say which."""
        items = tuple(dict.fromkeys(self.either or ([] if self.together else self.offers)))
        return items if len(items) > 1 else ()

    @property
    def so_many(self) -> Tuple[Tuple[str, int], ...]:
        """``amounts``, of what a yes would do something with."""
        about = {*self.offers, *self.checks, *self.drops}
        return tuple((item, count) for item, count in self.amounts.items() if item in about)

    @property
    def checked(self) -> Tuple[str, ...]:
        return tuple(dict.fromkeys(self.checks))

    @property
    def dropping(self) -> Optional[str]:
        return _only_one(self.drops)

    def what_goes(self) -> None:
        """Settle what is asked about taking off where that is not one thing: "¿el cruasán o el café?"."""
        if self.goes or not self.offers and len(set(self.drops)) > 1:
            self.offers, self.checks, self.counts, self.choosing = [], [], [], (ANY, -1)

    @property
    def counting(self) -> Optional[str]:
        """The item a bare number is said of. With several offered at once, the one the player asked for some of."""
        item = _only_one(self.counts)
        return item if not self.offers or item in self.together else None


def _only_one(items: Sequence[str]) -> Optional[str]:
    return items[0] if len(set(items)) == 1 else None


# ---------------------------------------------------------------------------
# Spanish, English, French, German
# ---------------------------------------------------------------------------

_INFINITIVE = (
    r"(?:(?:probar|tomar|anadir|pedir|comer|beber|llevar|agregar|tener|try|have|add|order|get|take|drink|eat|gouter"
    r"|prendre|ajouter|probieren|nehmen|bestellen)(?:te|me|se)?|acompanarl[oa] con|empezar con|animarte con)"
)
_SUBJUNCTIVE = (
    r"(?:que )?(?:te |le |os |les )?(?:ponga|traiga|sirva|prepare|anada|apunte|agregue|de|anote|sume)(?:mos)?"
)
#: Words that offer the item after them.
OFFERS = (
    r"(?:"
    r"(?:te |le |os |les |me )?(?:pongo|ponemos|sirvo|traigo|preparo|doy|anado|apunto|anoto|agrego|sumo|saco)"
    r"|(?:te|le|os|les) (?:apetecen?|apetecerian?|gustarian?|interesan?|interesarian?|provocan?|animas (?:a|con)|parece"
    r"|valen?|sirven?|va bien"
    r"|puedo (?:poner|ofrecer|servir|traer|preparar|anadir|tentar con|recomendar))"
    rf"|(?:quieres?|quereis|quieren|querrias?|desea[sn]?|prefieres?|prefieren|tomas?|tomaras?"
    rf"|vas a (?:tomar|querer|pedir|probar)|necesitas?)(?: {_SUBJUNCTIVE})?"
    r"|que (?:tal|te parece)(?: si)?(?: (?:prueba[sn]?|probamos|tomas?|tomamos|pides?|pedimos|comes?|comemos|anadimos|anades?"
    r"|compartimos|(?:te |le |os )?(?:pongo|anado)))?|por que no (?:pruebas?|tomas?|pides?)"
    r"|que (?:pasa con|hay de|me dices de)"
    r"|would you (?:like|prefer|care for)(?: (?:me )?to)?|do you (?:want|need)(?: (?:me )?to)?|(?:can|could|may) i"
    r" (?:get|bring|offer|give|make|tempt|interest)(?: you)?(?: (?:with|in))?|(?:shall|should) i"
    r" (?:add|bring|get|make|put (?:you )?(?:down for|in for))(?: you)?|how about|what about|(?:you )?want|fancy"
    r"|will you (?:have|take)|are you having"
    r"|(?:voulez|desirez|prenez) vous|vous (?:voulez|desirez|prenez)|je vous (?:mets|sers|apporte|prepare|donne)"
    r"|ca vous (?:dit|dirait|tente)|(?:mochten|wollen|nehmen|hatten) sie(?: gerne?)?|darf(?: es| ich ihnen)?"
    r")"
)
#: "¿Un cruasán, señor?"
_YOU_THERE = (
    r"(?:senor(?:a|ita)?|caballero|amig[oa]|cielo|carino|guap[oa]|corazon|reina|majo|maja|sir|madam|ma'am|my friend"
    r"|dear|monsieur|madame|mademoiselle)"
)
AROUND = (
    r"(?:y|e|o|u|and|or|et|ou|und|oder|entonces|pues|bueno|vale|perfecto|genial|muy bien|claro|estupendo|so|then|well"
    r"|ok|okay|great|alors|dann|tambien|ademas|also|too|aussi|auch|algo mas|anything else|something else|tal vez"
    r"|quizas?|a lo mejor|mejor|maybe|perhaps|solo|only|just|no|si|hoy|ahora|today|now|primero|de nuevo|a ver"
    r"|lo de siempre|the usual|perdona|perdone|perdon|disculpa|disculpe|sorry"
    r"|(?:para|de) (?:beber|comer|desayunar|desayuno|merendar|acompanar(?:l[oa])?|empezar|terminar|postre|picar|tomar)"
    r"|(?:to|for) (?:drink|eat|start|dessert|breakfast)|por ejemplo|for example|usted|tu|vosotros|you"
    r"|con (?:el|la|tu|su|eso|esto)(?: (?:cafe|bebida|desayuno))?|with (?:that|it|your coffee)|por aqui"
    r"|para (?:(?:tu|su|vuestr[oa]|la|el) [a-z]+|ella|ellos|ellas|el|ti|usted|ustedes)|for (?:your [a-z]+|her|him|them|you)"
    rf"|{_YOU_THERE})"
)
#: How many words of no weight are looked past in a row. Some can be read in two ways ("para él, y", "para el y..."), and
#: a line stuck on them would have every way tried, were there no end to it.
_SOME = "{0,16}"
#: Said of the order as it stands.
_CHECKS = (
    r"(?:(?:era|eran|es|son|seria|serian|has pedido|ha pedido|habias pedido|pediste|tienes|tiene|tengo|llevas"
    r"|(?:te |le )?confirmo|confirmamos|decias|dijiste|has dicho|it was|that was|you (?:said|ordered|have|wanted)"
    r"|that's|it's|c'est|c'etait|das (?:ist|war|waren))|(?:tu|su|your) (?:pedido|order)(?: (?:es|era|is|was))?|:)"
)
_DROPS = (
    r"(?:(?:te |le |os |me |lo )?(?:quito|quitamos|retiro|cancelo|anulo|borro|elimino|descuento)"
    r"|(?:quieres|quiere|prefieres|deseas) (?:que (?:te |le )?(?:quite|retire|cancele|anule|borre|elimine|saque)"
    r"|(?:quitar|cancelar|anular|retirar|eliminar|borrar))|(?:puedo|quieres que) (?:quitar|cancelar|quite)|sin"
    r"|(?:shall|should|can) i (?:take off|remove|cancel)|(?:do you want|would you like)(?: me)? to"
    r" (?:take off|remove|cancel)|without)"
)
#: "¿Qué te quito?", "¿cuál quieres que quite, el solo o el café con leche?"
_WHAT_GOES = (
    r"(?:que(?: cosa)?|cual(?:es)?(?: de (?:l[oa]s dos|ell[oa]s|es[oa]s))?|what|which(?: one| of (?:them|those))?)"
    rf" {_DROPS}"
)
#: "¿Te cambio el zumo por un té?"
_SWAPS = (
    r"(?:(?:te |le |os )?(?:cambio|cambiamos)|(?:quieres|quiere|prefieres) (?:que (?:te |le |os )?(?:cambie|cambiemos)"
    r"|cambiar)|(?:shall|should|can) i (?:swap|change|replace)|(?:do you want|would you like)(?: me)? to (?:swap|change"
    r"|replace))"
)
_SWAPS_IT = (
    r"(?:(?:te |le |os )?l[oa] (?:cambio|cambiamos)|(?:quieres|quiere|prefieres) (?:que (?:te |le |os )?l[oa]"
    r" (?:cambie|cambiemos)|cambiarl[oa])|(?:shall|should|can) i (?:swap|change|replace) it) (?:por|for|with)"
)
_FOR_IT = r"(?:por|for|with|to)"
_INSTEAD_OF = r"(?:, )?(?:en vez de|en lugar de|instead of|rather than)"
_LEAD_OFFERS = re.compile(rf"^(?: (?:{AROUND}|,|:)){_SOME}(?: {OFFERS})(?: (?:{AROUND}|{_INFINITIVE}|,)){_SOME} $")
_LEAD_BARE = re.compile(rf"^(?: (?:{AROUND}|,|:)){_SOME} $")
_LEAD_CHECKS = re.compile(rf"^(?: (?:{AROUND}|,)){_SOME}(?: {_CHECKS})(?: (?:{AROUND}|,|apuntad[oa]s?)){_SOME} $")
#: "¿Tienes un té ya?" asks what the player has, and "¿has dicho un té?" what they want.
_LEAD_HAS = re.compile(r" (?:tienes|tiene|tengo|llevas|you have)(?= )")
_LEAD_DROPS = re.compile(rf"^(?: (?:{AROUND}|,|:)){_SOME}(?: {_DROPS}) $")
_ASKS_WHAT_GOES = re.compile(rf"^(?: (?:{AROUND}|,|:|¿)){_SOME} {_WHAT_GOES}(?= )")
_LEAD_SWAPS = re.compile(rf"^(?: (?:{AROUND}|,|:)){_SOME}(?: {_SWAPS}) $")
_LEAD_SWAPS_IT = re.compile(rf"^(?: (?:{AROUND}|,|:)){_SOME}(?: {_SWAPS_IT}) $")
_LEAD_FOR_IT = re.compile(rf"^ {_FOR_IT} $")
_LEAD_INSTEAD = re.compile(rf"^ {_INSTEAD_OF} $")
_HOW_MANY = (
    r"(?:cuant[oa]s|que cantidad(?: de)?|how many|what quantity(?: of)?|combien(?: de)?|quelle quantite(?: de)?|wie viele?)"
)
#: "¿Cuántos cruasanes te pongo?", up to the name. "¿Cuántos azúcares en el té?" asks for no number of teas.
_LEAD_HOW_MANY = re.compile(
    rf"^(?: (?:{AROUND}|,|¿)){_SOME} {_HOW_MANY}(?: (?:mas|more|{CONTAINER} (?:de|of)|de (?:l[oa]s|es[oa]s|est[oa]s)"
    r"|of (?:the|those|these)))* $"
)
#: "¿Cuántos te pongo?", "¿uno o dos?"
_HOW_MANY_OF_IT = re.compile(
    rf"^(?: (?:{AROUND}|,|¿)){_SOME} {_HOW_MANY}(?: (?:{AROUND}|{OFFERS}|{_INFINITIVE}|{_SUBJUNCTIVE}|{CONTAINER}|mas|more|en"
    r"|de (?:es[oa]s|est[oa]s|ell[oa]s)|of (?:them|those|these)|en total|in total|apetecen|gustarian"
    rf"|seran?|serian?|son|van a ser|querias|would (?:that|it) be|will (?:that|it) be|por favor|please|,)){_SOME} \? $"
)
_ONE_OR_TWO = re.compile(
    rf"^(?: (?:{AROUND}|{OFFERS}|{_INFINITIVE}|,|¿)){_SOME} {NUMBER}(?:(?: ,| o| u| or)+ {NUMBER})+(?: o mas| or more)? \? $"
)
#: "Cruasanes, muy bien. ¿Uno?", "¿Serán dos, entonces?"
_JUST_SO_MANY = re.compile(
    rf"^(?: (?:{AROUND}|,|¿|son|seran?|serian?)){_SOME} (?:un par|a couple|a pair|{NUMBER})(?: (?:,|solo|only|entonces|then|por favor|please))* \? $"
)
#: "¿Uno o dos cruasanes?"
_LEAD_ONE_OR_TWO = re.compile(
    rf"(?<![a-z0-9']){NUMBER}(?: ,)? (?:o|u|or|ou|oder) {NUMBER}(?: (?:{CONTAINER} )?(?:de|of|von))? $"
)
#: What joins a second item to the first in the question.
_LEAD_LISTED = re.compile(r"^(?: (?:,|y|e|and|et|und|tambien|also|ademas))+ $")
_LEAD_AND = re.compile(r"^(?: ,)* (?:y|e|and|et|und)(?: (?:,|tambien|also|ademas))* $")
#: "¿Una tostada con un té?": both, where the second has a number of its own. "Con tu té" is said of one there is.
_LEAD_WITH = re.compile(r"^(?: (?:,|y|and))* (?:con|with|avec|mit) $")
_LEAD_OR = re.compile(r"^(?! , $)(?: (?:,|o|u|or|ou|oder|prefieres|quizas?|tal vez|mejor))+ $")

#: A question that only asks for a nod to what the sentence says before it.
NOD = re.compile(
    r"^ (?:, )?(?:¿ )?(?:vale|correcto|verdad|no|si|ok|okay|de acuerdo|(?:te|le) parece(?: bien)?|esta bien|cierto|right"
    r"|correct|is that (?:right|correct|ok|all)|yes|isn't it|d'accord|c'est ca|richtig|oder|es asi|es correcto"
    r"|eso es(?: todo)?|confirmado|confirmas|lo confirmas|algo mas|anything else|nada mas|es todo)(?: \?)? $"
)
#: After the item, in a question that only names it.
_TAIL_PLAIN = re.compile(
    r"^(?: (?:,|\?|por favor|please|tambien|entonces|too|also|then|mas|more|solo|nada mas|para (?:ti|usted|vosotros"
    r"|empezar|acompanar(?:l[oa])?|llevar|tomar aqui|beber|comer|terminar)|for you|recien (?:hech[oa]s?|hornead[oa]s?)"
    r"|calentit[oa]s?|calientes?|grandes?|normal(?:es)?|natural(?:es)?|casera?s?|de la casa|a la vez|o no|or not"
    r"|(?:con (?:tu|su|el|ese|la)|with (?:your|that|the)) [a-z]+(?: [a-z]+)*(?! ?[a-z])"
    rf"|(?:con|sin|with|without) (?:un poco de |a bit of )?{GOES_WITH}(?: (?:y|and) {GOES_WITH})?"
    rf"|hoy|ahora|{_YOU_THERE}|(?:vale|verdad|no|si|correcto)"
    r"|se quedan?|o (?:prefieres |quieres )?(?:otra cosa|algo (?:mas|distinto|diferente))|or (?:something|anything) else))* $"
)
#: What makes even an offer say something else: a second thing to choose, or a statement about the item.
_OTHERWISE = (
    r"(?:no|not|(?:prefieres |prefiere |quieres |would you prefer |do you prefer )?(?:otra cosa|algo (?:mas|distinto"
    r"|diferente)|something else|anything else)) \?"
)
_TAIL_ELSE = re.compile(
    rf" (?:o|or|ou|oder) (?!{_OTHERWISE})| (?:ya )?(?:esta|estan|cuesta|cuestan|es|son|lleva|llevan) "
)

#: How one thing comes, which makes no second thing of it: "con chocolate", "frío", "without sugar".
_COMES = (
    r"(?:(?:con|sin|with|without|avec|sans|mit|ohne)"
    r" (?!algo |otr[oa]s? |something |l[oa]s? |el |un[oa]? |tu |su |the |a |an |your |[ou]r? |[ye] |and )[a-z]+"
    r"(?: de [a-z]+)?|(?:con o sin|sin o con|with or without) [a-z]+"
    r"|calientes?|fri[oa]s?|templad[oa]s?|natural(?:es)?|normal(?:es)?|sol[oa]s?|grandes?|pequen[oa]s?|median[oa]s?"
    r"|rellen[oa]s?|tostad[oa]s?|hot|cold|iced|warm|plain|toasted|large|small|medium|big)"
)
#: ...to the end of the question, one way or another: "con chocolate o de vainilla".
_WAYS = re.compile(
    rf"(?: (?:,|{_COMES}))* {_COMES}(?P<or> (?:o|u|or|ou|oder) (?:(?P<kind>(?:de|of) [a-z]+)|{_COMES}))? \? $"
)
_OWN_WAY = re.compile(rf"^ (?P<name>.+?)(?P<way> {_COMES})$")
_NO_WAY = frozenset(("con", "sin", "with", "without", "avec", "sans", "mit", "ohne", "de", "of", "o", "u", "or", "ou", "oder"))


def _how(order: Order, item: str, tail: str, said: str = "") -> Tuple[str, ...]:
    """The words for how the item could come, where that is all that ``tail``, the end of a question, says.

    ``said`` is the name before it. "Té con leche" is one of the names of the
    tea, and so is "té": of that, "con leche" is only how it comes.
    """
    of = order.item(item)
    if of is None:
        return ()
    own = _OWN_WAY.match(f" {said}")
    if own is not None and own.group("name") in {fold(name) for name in (of.label, *of.phrases)}:
        tail = own.group("way") + tail
    found = _WAYS.match(tail)
    if found is None or found.group("kind") and " de " in fold(of.label):
        return ()  # "¿Zumo natural o de bote?": which of two kinds, where the menu's own name says one
    return tuple(word for word in re.findall(r"[a-z']+", found.group(0)) if word not in _NO_WAY)


# "¿Quieres otro?", "¿te gustaría probarlo?": the item is the one just named.
_ONE_MORE = (
    rf"(?:otr[oa]s? {NUMBER}(?: mas)?|{NUMBER} (?:mas|more)|another {NUMBER}|otr[oa](?: igual| mas)?|another(?: one)?"
    r"|un(?:e)? autre|noch ein(?:e|en|s)?)"
    r"(?: (?:de (?:es[oa]s|est[oa]s|los mismos|las mismas|l[oa] mism[oa]|(?:es[ea] |est[ea] )?mism[oa] (?:tipo|clase))"
    r"|del mismo(?: tipo)?|igual(?:es)?|como (?:es[ea]|est[ea])|like (?:it|that)|of (?:those|the same)))?"
)
_ONE = (
    rf"(?:(?:un par|a couple|a pair|{NUMBER})(?: {CONTAINER})?(?: (?:de (?:es[oa]s|est[oa]s|ell[oa]s)"
    r"|of (?:those|them|these)))?|algun[oa]|some)"
)
_IT = (
    r"(?:(?:probar|tomar|pedir|anadir|agregar|llevar)(?:te)?l[oa]|(?:try|have|add) (?:it|one|some)"
    r"|que (?:te |le )?l[oa] (?:ponga|traiga|sirva|prepare|anada|apunte))"
)
_THAT = (
    r"(?:(?:te |le |os )?l[oa]s? (?:quieres?|quereis|pongo|anado|apunto|sirvo|traigo|preparo|tomas|pruebas)"
    r"|(?:shall|should) i (?:add|bring|get) (?:it|one)|(?:do you )?want (?:it|one)|would you like (?:it|one))"
)
_THEM = re.compile(r" l[oa]s (?=quier|quer|pongo|anado|apunto|sirvo|traigo|preparo|tomas|pruebas)")
_NAMELESS_TAIL = (
    r"(?: (?:tambien|too|also|entonces|then|para (?:ti|acompanar(?:l[oa])?|empezar|probar|llevar|tomar aqui|comer|beber)"
    r"|con (?:tu|el|su|la) [a-z]+(?: [a-z]+)*(?! ?[a-z])|hoy|ahora|mas|por favor|for you|o no|,))* \? $"
)
_NAMELESS_MORE = re.compile(rf"^ (?:(?:{AROUND}|{OFFERS}|{_INFINITIVE}|,|¿) ){_SOME}{_ONE_MORE}{_NAMELESS_TAIL}")
_HOW_TO_SERVE = re.compile(r" (?:para (?:llevar|tomar aqui|aqui)|to go|for here)(?= )")
#: "Te recomiendo la napolitana. ¿Te animas?"
_NAMELESS_WISH = re.compile(
    r"^ (?:(?:y|entonces|pues|que ,|¿|,) )*(?:(?:te|le|os) (?:animas?|apetece|apeteceria|tienta|gustaria|interesa|vale|sirve)"
    r"|quieres?|quereis|que (?:me dices|dices|te parece)|(?:are you )?(?:interested|tempted)|would you like that) \? $"
)
_NAMELESS_ONE = re.compile(
    rf"^ (?:(?:{AROUND}|,|¿) ){_SOME}(?:{OFFERS} (?:(?:{AROUND}|{_INFINITIVE}) ){_SOME}(?:{_ONE}|{_IT})|{_THAT}){_NAMELESS_TAIL}"
)
#: "¿Te pongo unos?", "¿te apetecen?", "¿quieres probarlos?": of things there are several of.
_ANY_OF_THEM = re.compile(
    rf"^ (?:(?:{AROUND}|,|¿) ){_SOME}(?:{OFFERS}(?: {_INFINITIVE})? (?:un[oa]s|algun[oa]s?|un poco|some)"
    r"|(?:te|le|os) (?:apetecen|apetecerian|gustarian|interesan|tientan|pongo)|(?:quieres?|quereis|te gustaria|te apetece) (?:probar|tomar|pedir)l[oa]s"
    r"|(?:te |le |os )?l[oa]s (?:quieres?|quereis|pongo|traigo|sirvo|probamos)|(?:te |le |os )?l[oa]s? (?:quieres?|quereis) (?:probar|tomar|pedir|comer|beber)"
    rf"){_NAMELESS_TAIL}"
)
#: Asks after the player, or for a nod: what is being talked about stays the same.
_SMALL_TALK = re.compile(
    r"^ (?:(?:y|pues|entonces|bueno|vale|¿|,) )*(?:algo mas|anything else|que tal|como estas|vale|verdad|sabes|eh|no|si|ok"
    r"|okay|de verdad|en serio|seguro|te gustan?(?: mucho)?|l[oa]s? conoces|l[oa]s? has probado(?: ya)?|has probado"
    r"|algo de (?:comer|beber)|something to (?:eat|drink)|alguna cosa mas|y tu|really|right|have you tried (?:it|one))"
    r"(?: (?:ya|alguna vez|antes|,|tu|usted))* \? $"
)
#: What is counted at a counter, and is not on the menu: "¿Azúcar? ¿Uno o dos?"
_SIDE_THING = re.compile(
    r"(?<![a-z'])(?:azucar(?:es|ill[oa]s?)?|sacarina|edulcorante|miel|hielos?|cubitos?|sobre(?:cito)?s"
    r"|cuchar(?:a|ada|adita|illa|ita)s?|servilletas?|bolsas?|cubiertos|tenedor(?:es)?|cuchillos?|pajitas?|personas?"
    r"|mesas?|sillas?|sugars?|sweeteners?|honey|ice|cubes?|napkins?|bags?|spoons?|forks?|straws?|people|tables?|sucres?"
    r"|glacons?|zucker|tuten?|servietten?)(?![a-z'])"
)
#: "¿Cómo quieres el café?", "¿qué café te pongo?"
_WHICH_KIND = re.compile(
    rf"^(?: (?:{AROUND}|,|¿)){_SOME} (?:como|que (?:tipo|clase) de|que|cual(?:es)?|how|what (?:kind|sort|type) of|which)"
    rf"(?= )(?:.* )?(?:{OFFERS}|quieres?|quereis|gustaria|pongo|preparo|sirvo|prefieres?|would you like|do you (?:want|take))"
    r"(?![a-z'])"
)
_NAMELESS_DROP = re.compile(
    r"^ (?:(?:y|entonces|pues|vale|so|then|¿|,) )*(?:(?:te |le |os )?l[oa] (?:quito|cancelo|anulo|retiro|borro|elimino)"
    rf"|(?:te |le |os )?(?:quito|cancelo|anulo|retiro|borro|elimino) (?:l[oa]s )?{NUMBER}"
    rf"|(?:shall|should) i (?:take off|remove|cancel) {NUMBER}"
    rf"|quieres? (?:quitar|cancelar|anular|retirar|que (?:te |le )?(?:quite|cancele|anule|retire)) (?:l[oa]s )?{NUMBER}"
    r"|quieres? que (?:te |le )?l[oa] (?:quite|cancele|anule|retire|borre|elimine)|quieres? (?:quitar|cancelar|anular"
    r"|retirar)l[oa]|(?:shall|should) i (?:take it off|remove it|cancel it))(?: (?:entonces|del pedido|de la cuenta"
    r"|then))* \? $"
)


#: "...un té y dos magdalenas. ¿Es correcto?": asks for a nod to the sentence before it.
_IS_RIGHT = re.compile(
    r"^ (?:(?:y|entonces|¿|,) )*(?:(?:es|esta) (?:todo )?(?:correcto|bien|asi)|(?:asi |todo )?(?:correcto|bien|esta bien)"
    r"|vale|ok|okay|de acuerdo|(?:te|le|os) parece(?: bien)?|verdad|es asi|me (?:equivoco|falta algo)|(?:is|does) (?:that|it|this) (?:right|correct|sound right)|right|correct) \? $"
)
#: The character speaks of something that is not on the menu: "también hay bocadillos".
_SOMETHING_ELSE = re.compile(
    r"(?<![a-z'])(?:hay|tenemos|tengo|(?:nos |me )?quedan?|we have|we've got|there's|there (?:is|are))(?![a-z'])"
)
_GENDERED = re.compile(
    rf"(?<![a-z])(?:(?:otr|un)(?P<one>[oa])(?! {CONTAINER})|(?:probar|tomar|pedir|anadir|agregar|llevar)(?:te)?l(?P<it>[oa])"
    r"|l(?P<that>[oa])s? (?=quieres?|quereis|pongo|anado|apunto|sirvo|traigo|preparo|tomas|pruebas|ponga|traiga|cambi))"
)


#: "Una magdalena, que es solo 1,20 €, o un cruasán": said of it by the way.
_BY_THE_WAY = re.compile(
    r" , que (?:solo |ya |hoy )?(?:es|son|esta|estan|cuestan?|valen?|salen?|llevan?|tienen?|vienen?|acaban? de|hacemos|te (?:va|van) a)"
    r"(?: (?![,?¿!.…](?: |$))[^ ]+){0,9}(?= (?:,|\?))"
)


def _spans(text: str) -> List[Tuple[str, str]]:
    """The questions of a ``flat`` sentence, each with what the sentence says before it."""
    out: List[Tuple[str, str]] = []
    at = 0
    while True:
        end = text.find(" ? ", at)
        if end < 0:
            break
        opening = text.find("¿", at, end)
        if opening >= 0:
            out.append((text[at:opening].rstrip() + " ", " " + text[opening + 1: end + 3].strip() + " "))
        else:
            out.append((" ", text[at: end + 3]))
        at = end + 2
    return out


def joined_on(between: str) -> bool:
    """Whether what stands ``between`` two names only joins them: "un té y un cruasán"."""
    return _LEAD_LISTED.match(take_count(between)[2]) is not None


def _in_question(order: Order, question: str, named: Sequence[Named], bill: Mapping[str, int], out: Asked) -> bool:
    """Read the items ``question`` names into ``out``. Returns whether it leaves a choice between them."""
    opening = question[: named[0].start]
    if _LEAD_HOW_MANY.match(opening) or _LEAD_ONE_OR_TWO.search(opening):
        out.counts.append(named[0].item.id)
        return False
    does = ""
    either = False
    at = 0
    # "¿Un té, un zumo?" gives a choice, and "¿un té, un zumo y un cruasán?" does not.
    joins = [take_count(question[a.end: b.start]) for a, b in zip(named, named[1:])]
    joined = any(_LEAD_AND.match(lead) or count and _LEAD_WITH.match(lead) for count, _, lead in joins)
    listed: List[str] = []
    for index, name in enumerate(named):
        until = named[index + 1].start if index + 1 < len(named) else len(question)
        tail = question[name.end: until]
        count, more, lead = take_count(question[at: name.start])
        at = name.end
        item, left = name.item.id, bill.get(name.item.id, 0)
        how = _how(order, item, tail, name.name) if index + 1 == len(named) else ()
        if index and _LEAD_OR.match(lead):
            either = True
            listed.append(item)
            if does in ("offer", "name", "drop"):
                out.either.extend(listed)
                out.goes = out.goes or does == "drop"
            continue
        follows = _LEAD_LISTED.match(lead) or count and does != "drop" and _LEAD_WITH.match(lead)
        listed = [*(listed if index and follows else ()), item]
        if len(listed) > 1:
            pass  # what is asked of the one before it is asked of this one
        elif index and _LEAD_FOR_IT.match(lead) and does == "swap":
            does = "offer"  # "¿Te cambio el zumo por un té?"
        elif index and _LEAD_INSTEAD.match(lead) and does in ("offer", "name"):
            does = "drop"  # "¿Prefieres un té en vez del zumo?"
        elif _LEAD_SWAPS.match(lead):
            does = "swap"
        elif _LEAD_DROPS.match(lead):
            does = "drop"
        elif _LEAD_OFFERS.match(lead):
            does = "offer"
        elif _LEAD_BARE.match(lead) and (
            index + 1 < len(named) or how or _TAIL_PLAIN.match(tail) or OR_SO_MANY.match(tail)
        ):
            does = "name"
        elif _LEAD_CHECKS.match(lead):
            does = "check"
        else:
            does = ""
        if not does or another_kind(name, tail):
            continue
        if index + 1 == len(named) and OR_SO_MANY.match(tail) and does in ("offer", "name"):
            out.counts.append(item)  # "¿Te pongo un cruasán o dos?"
            continue
        if index + 1 == len(named) and not how and _TAIL_ELSE.search(tail):
            if re.search(r" (?:o|or|ou|oder) ", tail):
                either = True
            continue
        more = more or re.match(r"^ (?:mas|more)(?= |$)", tail) is not None
        if does in ("drop", "swap"):
            if left and count != 0:
                out.drops.append(item)
                out.say(item, count if count is not None and count < left else None)  # one of the two
        elif left and not (more and does in ("offer", "name")):
            out.checks.append(item)
            out.say(item, count or None)
            out.aside = bool(how) and not count  # "¿Quieres el café con azúcar?"
        elif does != "check" or not _LEAD_HAS.search(question[: name.start]):
            # "¿Quieres cruasanes?" does not say how many.
            so_many = count or (0 if count == 0 or is_plural(name.name, name.item) else None)
            out.offer(item, so_many, 0 if joined else index)
            out.how = how
    return either


def _nameless(question: str) -> str:
    """What a question without a name asks about what is being talked about."""
    if _SIDE_THING.search(question):
        return ""
    for asks, pattern in (
        ("count", _HOW_MANY_OF_IT), ("count", _ONE_OR_TWO), ("drop", _NAMELESS_DROP), ("more", _NAMELESS_MORE),
        ("one", _NAMELESS_ONE), ("one", _JUST_SO_MANY), ("wish", _NAMELESS_WISH), ("right", _IS_RIGHT),
        ("talk", _SMALL_TALK),
    ):
        if pattern.match(question):
            return asks
    return "serve" if _HOW_TO_SERVE.search(question) else ""


#: What a counter gives with an order, or besides it: on no menu, and no order.
_GIVEN_FREELY = re.compile(
    r"(?<![a-z'])(?:agua|vasos?|vasitos?|carta|menu|cuenta|wifi|clave|contrasena|bano|aseos?|servicios?|lavabo|enchufe|periodico|bandeja"
    r"|platos?|platitos?|terraza|barra|water|glass(?:es)?|bill|check|password|toilet|bathroom|restroom|tray)(?![a-z'])"
)


def names_side_thing(text: str) -> bool:
    """Whether ``text`` speaks of what a counter gives and sells to nobody: a napkin, a glass of water, the menu, a bag."""
    said = flat(fold(text))
    return any(pattern.search(said) is not None for pattern in (_SIDE_THING, _GIVEN_FREELY, _KANA_SIDE_THING))


def asks_if_wanted(sentence: str) -> bool:
    """Whether a ``sentence`` of the character's asks if the player wants what it has just spoken of: "¿te pongo unos?", "いかがですか"."""
    text = flat(fold(sentence))
    if CJK.search(text) is not None:
        return is_question(sentence) and _KANA_ONE.match("".join(text.split())) is not None
    return any(_nameless(question) in ("one", "wish", "more", "count") or _ANY_OF_THEM.match(question) for _, question in _spans(text))


def _feminine(order: Order, item_id: str) -> Optional[bool]:
    """Whether the item's name is feminine, by its ending: "una tarta", "un zumo". ``None`` where that does not tell."""
    item = order.item(item_id) or next((family.item for family in families(order) if family.id == item_id), None)
    ending = fold(item.label).split()[0][-1:] if item is not None else ""
    return {"a": True, "o": False}.get(ending)


#: "Te recomiendo la napolitana", up to the name.
_LEAD_RECOMMENDS = re.compile(
    r"(?<![a-z'])(?<!no )(?:(?:te|le|os|les) (?:recomiendo|recomendamos|recomendaria|sugiero|sugerimos|sugeriria|aconsejo|aconsejaria)"
    r"|(?:mi|nuestra) (?:recomendacion|sugerencia) es|(?:i|we)(?:'d| would)? (?:recommend|suggest)|je vous (?:recommande|conseille|suggere)"
    # "Tienes que probar la tarta."
    r"|(?:(?:tienes?|teneis|tienen|hay) que|deberias?|deberiais|deberian|no (?:te|se) (?:vayas?|puedes?|puede) (?:ir )?sin) probar|no (?:te|se|os) (?:pierdas?|perdais)|prueb[ae]|probad"
    r"|you(?:'ve got to| have to| should| must|'ll have to) try"
    rf"|(?:ich )?empfehle(?: ich)? ihnen)(?: (?:{AROUND}|{_INFINITIVE}|que pruebes?|que tomes?|trying)){_SOME} $"
)
#: "Tengo un cruasán que es muy rico", up to the name: an offer after "¿y algo para comer?".
_LEAD_THERE_IS = re.compile(
    r"(?<![a-z'])(?<!no )(?:tengo|tenemos|hay|(?:nos |me )?quedan?|(?:i|we) have|(?:i|we)'ve got|there's|there (?:is|are)|nous avons|il y a|wir haben|es gibt)"
    rf"(?: (?:{AROUND}|muy|unos|unas|algun[oa]?s?|recien hech[oa]s?|fresc[oa]s?|buen(?:as?|os)|ric[oa]s?|delicios[oa]s?|fresh|nice|lovely|some)){_SOME} $"
)
#: "Nuestro cruasán es delicioso, te lo recomiendo."
_RECOMMENDS_IT = re.compile(
    r"(?<![a-z'])(?<!no )(?:(?:te|os|se) l[oa]s? (?:recomiendo|recomendamos|recomendaria|sugiero|aconsejo)|(?:i|we)(?:'d| would)? (?:recommend|suggest) it)(?![a-z'])"
)
#: "¿Y para comer? Un cruasán es delicioso.": a word for one thing, after a question for more.
_LEAD_NAMES = re.compile(
    r"^(?: (?:[,¡!]|pues|mira|aqui|hoy|el|la|los|las|un(?:[oa]s?|e)?|nuestr[oa]s?|well|today|the|a|an|our|some|le|les|der|die|das|ein|eine|unser|unsere))* $"
)
_PRAISED = re.compile(
    r"^(?: (?:de la casa|del dia|recien hech[oa]s?|(?:que|,|aqui|hoy)))*"
    r" (?:es|son|esta|estan|va|van|queda|quedan|sale|salen|is|are|goes|go|est|sont|ist|sind)(?: (?:muy|realmente|siempre|super|tan|very|really|always|tres|sehr))*"
    r" (?:delicios|ric[oa]|riquisim|buen|perfect|bien|genial|ideal|estupend|fantastic|exquisit|popular|recien|fresc|una? (?:delicia|buen|maravilla|clasico)|lo mejor|nuestr"
    r"|la especialidad|great|good|lovely|nice|excellent|the best|our|well with|lecker|gut)"
)
#: What takes a recommendation back in the same breath: "pero hoy no queda", "but we're out of it".
_TAKEN_BACK = re.compile(
    r"(?<![a-z'])(?:pero|aunque|lastima|agotad[oa]s?|no (?:hay|quedan?|tenemos)|se (?:ha|han) acabado|but|though|out of|mais|aber)(?![a-z'])"
)
#: "¿Te gusta lo dulce?" is asked of what was recommended, and a yes to it says no more than that.
_ASKS_TASTE = re.compile(
    r"^ (?:(?:y|¿|,) )*(?:te|le|os) gustan? (?:mucho )?(?:(?:el|la|lo|los|las) )?(?:(?:sabor(?:es)?|cosas?|comidas?) )?"
    r"(?:dulces?|salad[oa]s?|chocolate|bolleria)(?: \?)* $"
)


_ARTICLES_BEFORE = re.compile(r"(?: (?:el|la|los|las|un(?:[oa]s?|e)?|nuestr[oa]s?|the|a|an|our|some|le|les|der|die|das|den|ein(?:en?)?))+ $")


def _recommended(text: str, named: Sequence[Named], bill: Mapping[str, int], open_to: bool) -> Optional[Tuple[str, Optional[int]]]:
    """What a statement recommends, and how many of it: one thing, that is not on the bill. None where it does not.

    "Te recomiendo un cruasán, que cuesta 1,80 €." is an offer, though it asks
    nothing: "sí, por favor" and "quiero uno" both take it. ``open_to``: the
    character has just asked for something more, and "tengo un cruasán" says
    what that could be.
    """
    if not named or named[0].other or bill.get(named[0].item.id) or _TAKEN_BACK.search(text):
        return None
    if any(not bill.get(name.item.id) for name in named[1:]):
        return None  # "Te recomiendo una napolitana y un zumo", and not "un cruasán con tu café"
    count, _, _ = take_count(text[: named[0].start])
    if _RECOMMENDS_IT.search(text[named[0].end:]) is not None:
        return named[0].item.id, count
    lead = _ARTICLES_BEFORE.sub(" ", text[: named[0].start])
    if _LEAD_RECOMMENDS.search(lead):
        return named[0].item.id, count
    if open_to and _LEAD_NAMES.match(lead) and _PRAISED.match(text[named[0].end:]):
        # "¿Y para comer? Los cruasanes están muy ricos.": how many is still to be said.
        return named[0].item.id, 0 if is_plural(named[0].name, named[0].item) else count
    if open_to and _LEAD_THERE_IS.search(lead):
        return named[0].item.id, 0 if count is None and is_plural(named[0].name, named[0].item) else count
    return None


def _spaced(
    order: Order, sentences: Sequence[str], bill: Mapping[str, int], about: Sequence[str],
    choosing: Optional[Tuple[str, int]] = None, wanted: Mapping[str, int] = {},
) -> Asked:
    out = Asked()
    shared = {family.id: family for family in families(order)}
    #: The words that name none of the items they are said of, until the player says which.
    opened: Set[str] = {choosing[0]} & set(shared) if choosing else set()
    #: The families that a question asks to choose from.
    which: Set[str] = set()

    def names(text: str) -> List[Named]:
        found = with_families(order, text)
        for name in found:
            family = shared.get(name.item.id)
            only = family.only_one_on(bill) if family is not None and family.id not in opened else None
            item = order.item(only) if only is not None else None
            if item is not None:
                name.item = item  # "¿Quieres otro café?": the one on the bill
            elif family is not None:
                opened.add(family.id)
        return found

    either = elsewhere = False
    topic: List[str] = []
    #: The last sentence that named items and asked nothing: a recap, if a nod to it is asked for.
    stated = ""
    #: What the reply has recommended, as long as nothing after it is about something else.
    tip: Optional[Tuple[str, Optional[int]]] = None
    #: ...and what before that: "Te recomiendo un café con leche. ¿Y para comer? Un cruasán es delicioso."
    first_tip = ""
    #: Its last question asks for something more, and names nothing: "¿y algo para comer?".
    open_to = False
    for sentence in sentences:
        text = flat(fold(sentence))
        if " ? " in text:
            text = _BY_THE_WAY.sub("", text)
        of = topic or ([] if elsewhere else list(about))
        for word in asks_which(order, text):
            # "¿Solo o con leche?", unless it is said of the tea.
            if all(item == word or item in shared[word].members for item in of):
                opened.add(word)
        text = put_back(order, text, SoFar(opened=opened))
        here = names(text)
        asked: List[str] = []
        for before, question in _spans(text):
            out.question += 1
            out.aside = False
            said_before = _ids(names(before))
            named = names(question)
            if not named and said_before and NOD.match(question):
                # "Un cruasán, ¿vale?" asks about the croissant.
                question = before.rstrip(" ,") + " ? "
                named = names(question)
            open_to = not named and _SIDE_THING.search(question) is None and (
                _SOMETHING_MORE.search(question) is not None or _TO_GO_WITH.search(question) is not None
            )
            if _ASKS_WHAT_GOES.match(question):
                ids = _ids(named)
                out.goes, topic = True, ids
                out.either = [item for item in bill if any(item == one or one in _kinds_of(shared, [item]) for one in ids)]
                continue
            if _WHICH_KIND.match(question):
                which.update(_kinds_of(shared, _ids(named) or list(opened)))
            if named:
                ids = _ids(named)
                if re.match(r"^ (?:o|u|or) ", question) and any(item not in ids for item in topic):
                    either = True  # "¿Un cruasán? ¿O prefieres la tarta?"
                    first = out.offers or ([tip[0]] if tip is not None else [])
                    out.either.extend([*first, *ids] if first else [])
                    continue
                tip = None
                count, _, lead = take_count(question[: named[0].start])
                if _LEAD_SWAPS_IT.match(lead):
                    # "El pincho va a tardar. ¿Te lo cambio por una tostada?"
                    gone = _one_of(order, said_before or topic or about, question, about)
                    if gone is not None and bill.get(gone) and len(ids) == 1:
                        out.drops.append(gone)
                        out.offer(ids[0], count)
                    continue
                offers, read = len(out.offers), out.read
                choice = _in_question(order, question, named, bill, out)
                out.aside = out.aside or not choice and out.read == read  # "¿Te gusta la tortilla?"
                if choice and len(out.offers) > offers or opened.intersection(ids):
                    which.update(_kinds_of(shared, ids if choice else [item for item in ids if item in shared]))
                either = choice or either
                topic = asked = ids
                if _side(question, named):
                    topic, elsewhere, out.aside = [], True, True  # "¿Quieres azúcar en el té? ¿Uno o dos?"
                continue
            if re.match(rf"^ (?:o|u|or) (?!{_OTHERWISE})", question) and out.offers:
                if _JUST_SO_MANY.match(question) and out.offered is not None:
                    out.counts, out.offers = [out.offers[0]], []  # "¿Te pongo un cruasán? ¿O dos?"
                    continue
                either = True  # "¿Quieres otro? ¿O algo más para comer?"
                continue
            told = said_before or topic
            new = [item for item in told if not bill.get(item)]
            if len(new) > 1 and (_ASKS_WHICH.search(question) or _AS_WHAT.match(question)) and not _SIDE_THING.search(question):
                either = True  # "Tenemos cruasanes y napolitanas. ¿Cuál prefieres?"
                out.either.extend(new)
                which.update(_kinds_of(shared, new))
                continue
            asks, how = _nameless(question), None
            if tip is not None:
                # "Te recomiendo un cruasán. ¿Te gusta lo dulce?" "Sí.": how many is still to be said.
                if open_to:
                    first_tip = first_tip or tip[0]
                tip = (tip[0], 0) if _ASKS_TASTE.match(question) else None
            if not asks:
                how = _WAYS.search(question)  # "Hay cruasanes. ¿Quieres uno con chocolate o de vainilla?"
                plain = question[: how.start()] + " ? " if how is not None else ""
                asks = _nameless(plain) if _JUST_SO_MANY.match(plain) is None else ""
                asks = asks if asks in ("one", "more") else ""
            out.aside = asks in ("", "serve") or how is not None
            if not asks:
                topic, elsewhere = [], True  # it is about something else, and so may be what follows
                continue
            if asks == "right":
                recap = before if said_before else stated
                if recap and not either:
                    # "Un café con leche y dos cruasanes. ¿Es correcto?"
                    recap = recap.rstrip(" ,.!") + " ? "
                    _in_question(order, recap, names(recap), bill, out)
                    stated = ""
                out.checks.extend(item for item in (said_before or topic) if bill.get(item))
                continue
            subject = told or ([] if elsewhere else list(dict.fromkeys(about)))
            if not subject and asks == "more" and not elsewhere:
                subject = list(bill)  # "Me alegro de que te guste. ¿Quieres otro?"
            item = _one_of(order, subject, question, about)
            if asks in ("one", "wish") and len(set(subject)) > 1 and so_many(question) is None and all(
                wanted.get(one) and not bill.get(one) for one in subject
            ):
                for one in dict.fromkeys(subject):
                    out.offer(one, wanted[one])  # "¿Cuánto es un té y un cruasán?" "3,40 €. ¿Te los pongo?"
                out.aside = False
                continue
            comes = _how(order, item, how.group(0)) if item is not None and how is not None else ()
            if item is None or how is not None and not comes:
                continue
            count = so_many(question)
            if count is None and _THEM.search(question):
                count = wanted.get(item, 0)  # "¿Los quieres?"
            if asks == "count":
                out.counts.append(item)
            elif asks == "drop":
                if bill.get(item):
                    out.drops.append(item)
                    out.say(item, count if count and count < bill[item] else None)
            elif asks == "more":
                out.offer(item, count)
                out.how = comes
            elif bill.get(item) and _HOW_TO_SERVE.search(question):
                out.aside = True  # "Un cruasán, apuntado. ¿Lo quieres para llevar?"
            elif asks == "one" or asks == "wish" and (told or item in wanted):  # "¿Cuánto cuesta el cruasán?" "1,80 €. ¿Te apetece?"
                if not bill.get(item):
                    out.offer(item, count)
                    out.how, out.aside = comes, False
                    continue
                out.checks.append(item)
                out.say(item, count)
        if _side(text, here):
            topic, elsewhere = [], True
        elif here:
            topic = asked or _ids(here)  # "Un té, ¿y el cruasán? ¿Lo quieres?"
            stated = "" if is_question(sentence) else text
            tip = tip if is_question(sentence) else _recommended(text, here, bill, open_to)
        elif _SOMETHING_ELSE.search(text):
            elsewhere, tip = True, None
    if tip is not None and not (out.read or out.goes or either or which or tip[0] in shared):
        if first_tip not in ("", tip[0]):
            either = True  # a yes to one of them, or to both
            out.either.extend([first_tip, tip[0]])
        else:
            out.offer(*tip)
        out.aside = False
    if choosing is not None and choosing[0] in shared and choosing[1]:
        # "Un café para mi amiga." "¿También con leche?" asks about hers, not about the one on the bill.
        hers = [item for item in out.checks if item in shared[choosing[0]].members]
        out.checks = [item for item in out.checks if item not in hers]
        for item in hers:
            out.offer(item)
    if either:
        out.offers, out.drops = [], []
    members = {item for family in shared.values() for item in family.members}
    if members.intersection(out.offers):
        out.offers = [item for item in out.offers if item not in shared]  # "¿Un café? ¿Con leche?"
    if choosing is not None and choosing[0] in which | set(_kinds_of(shared, [*out.offers, *out.counts])):
        out.choosing = choosing
    elif which:
        out.choosing = (min(which), 0)
    return out


def _kinds_of(shared: Mapping[str, Family], items: Sequence[str]) -> List[str]:
    """The families that ``items`` are of, or are the words of."""
    return [word for word, family in shared.items() if any(item == word or item in family.members for item in items)]


def _side(text: str, named: Sequence[Named]) -> bool:
    """Whether ``text`` ends on something that is counted at a counter and is not on the menu."""
    return _SIDE_THING.search(text, max((name.end for name in named), default=0)) is not None


def _one_of(order: Order, items: Sequence[str], question: str, about: Sequence[str]) -> Optional[str]:
    """The one of ``items`` that a question without a name is about, if it can be only one of them.

    "Hay zumo y tarta. ¿La quieres?" is about the tart. "¿Quieres uno?" is
    also "one of them", so there the player has to have named it (``about``),
    and not the other one too. After "Sí, y tarta de queso", "¿te pongo uno?"
    is about something else.
    """
    fits = list(dict.fromkeys(items))
    found = _GENDERED.search(question)
    feminine = None if found is None else (found.group("one") or found.group("it") or found.group("that")) == "a"
    if len(fits) == 1:
        agrees = feminine is None or _feminine(order, fits[0]) in (None, feminine)
        return fits[0] if agrees else None
    named = [item for item in fits if item in about]
    if feminine is not None:
        fits = [item for item in fits if bool(_feminine(order, item)) == feminine]
        if feminine and len(fits) == 1:
            return fits[0]
    return named[0] if len(named) == 1 and named[0] in fits else None


def _ids(named: Sequence[Named]) -> List[str]:
    return list(dict.fromkeys(name.item.id for name in named))


# ---------------------------------------------------------------------------
# Japanese
# ---------------------------------------------------------------------------

_KANA_COUNTED = rf"(?:(?P<more>もう|あと)?(?P<count>{KANA_SOME}|{KANA_COUNT})(?:ほど)?)?"
#: How many of the item before it.
_KANA_SO_MANY = re.compile(rf"^(?:も|は|を|が|なら|、)*(?:もう|あと)?(?P<n>{KANA_SOME}|{KANA_COUNT})")
_KANA_NUMBER = re.compile(rf"{KANA_SOME}|{KANA_COUNT}")
_KANA_OFFER = re.compile(
    rf"^(?:も|は|を|が|なら|、)*{_KANA_COUNTED}(?:(?:も|は|が)?(?:ございます|あります)(?:が|けど|ので)、?)?"
    r"(?:も|は|を|が|で|、|以上|合計)*(?:一緒に|ご一緒に|いっしょに)?"
    r"(?:も|、)*(?P<says>いかが|どう(?:です|でしょう)|よろしい|(?:追加|ご注文|注文)(?:され|し|なさい|で)|お?付け|つけ|お持ちし|お取りし"
    r"|ご用意し|に(?:し|なさい|され)ます?|ですか|ですね|でしょうか|で(?:よろしい|いい|大丈夫)|(?:お)?買い|ご?希望|ほしい|欲しい|召し上が"
    r"|お?いり(?:ます|よう)|要ります|ご?入り?用|ご?利用|お?間違い(?:ない|ございません|ありません)|[?？]|$)"
)
#: Asks for a nod to all that it names: "おにぎり、お茶でよろしいですか".
_KANA_AS_SAID = re.compile(r"よろしい|で(?:よろしい|いい|大丈夫)|ですか|ですね|でしょうか|お?間違い")
#: "お茶はよろしいですか": is it all right without? A yes there wants none.
_KANA_WITHOUT = re.compile(r"^は、?よろしい")
_KANA_CANCEL = r"(?:お?(?:キャンセル|取り消|取りやめ|やめ)|外し|はずし|減らし|なし(?:で|に))"
_KANA_DROP = re.compile(rf"^(?:は|を|も|、)*{_KANA_COUNTED}(?:を|は|、)*{_KANA_CANCEL}")
#: "どれをお取り消ししますか"
_KANA_WHAT_GOES = re.compile(rf"(?:どれ|どちら|どっち|何|なに)を?、?{_KANA_CANCEL}")
_KANA_OPENING = r"(?:では|じゃあ|それでは|それじゃ|はい|よろしければ|よかったら|ご一緒に|、|。)*"
_KANA_MORE = re.compile(
    rf"^{_KANA_OPENING}(?:もう|あと)(?:{KANA_COUNT})(?:、)*(?:いかが|追加|どう|お?付け|ご用意|お持ち|よろしい|ほしい|欲しい)"
)
#: "お一ついかがですか", "お付けしますか", "一本でよろしいですか": about the item just named.
_KANA_ONE = re.compile(
    rf"^{_KANA_OPENING}(?:こちら|それ)?(?:も|は|を)?(?:{KANA_COUNT})?(?:も|は|を|、)*(?:いかが|どう(?:です|でしょう)|お?付けし"
    r"|追加|ご用意し|お持ちし|召し上が|お?買い(?:上げ|にな|求め)|お求め|ご?購入|になさいます|で(?:よろしい|いい|大丈夫)(?:です|でしょう))"
)
#: "150円です。よろしいですか？", to somebody who has asked what it costs.
_KANA_WILL_IT_DO = re.compile(rf"^{_KANA_OPENING}(?:(?:こちら|これ|それ|そちら)(?:は|で)?、?)?(?:よろしい|いい|大丈夫)(?:です|でしょう)")
_KANA_DROP_IT = re.compile(rf"^{_KANA_OPENING}(?:こちら|それ)?(?:は|を|も)?{_KANA_CANCEL}")
#: "いくつお付けしますか", of the item just named: "お砂糖はいくつ" asks for no number of coffees.
_KANA_HOW_MANY = re.compile(
    rf"^{_KANA_OPENING}(?:こちら|それ|そちら|ご注文|(?:の)?(?:数|個数|本数))?(?:を|は|が|も|、)*(?:全部で|合計で?|合わせて)?、?"
    r"(?:お?いくつ|何(?:個|本|杯|枚|点|つ|人前)|なん(?:こ|ぼん|ばい|まい))"
)
_KANA_SIDE_THING = re.compile(
    r"砂糖|シュガー|ミルク|シロップ|氷|袋|箸|はし(?!ょ)|スプーン|フォーク|ストロー|おしぼり|おてふき|ナプキン|からし|ソース|しょうゆ|醤油"
    r"|ケチャップ|マヨネーズ|ポイント|カード|名様|何人"
)
#: Asks for a nod to the order as a whole.
_KANA_IS_RIGHT = re.compile(
    rf"^{_KANA_OPENING}(?:(?:以上|ご注文|こちら|これ|それ|全部)(?:は|で)?、?)*(?:よろしい|いい|大丈夫|お?間違い|合って)"
)
_KANA_JOINED = re.compile(rf"^(?:を|は|が)?(?:{KANA_COUNT})?(?:と|や|、|も|・)+$")
_KANA_EITHER = re.compile(rf"^(?:{KANA_COUNT})?(?:か|それとも|または|、|ですか)+$")
#: "お茶をお水に変更いたしますか", "コーヒーをキャンセルして、お茶でよろしいですか".
_KANA_SWAPPED = re.compile(rf"^(?:を|は)、?(?:お?{_KANA_CANCEL}[^、。]{{0,6}}、?)?$")
_KANA_CHANGED = re.compile(r"^(?:に|へ)、?(?:ご?変更|お?取り替え|交換|(?:お)?(?:変え|替え|換え|かえ))")


#: "おにぎりがおすすめです。": an offer, as it is in Spanish. ("おすすめしません" is none.)
_KANA_RECOMMENDS = re.compile(r"(?:おすすめ|お勧め|お薦め|オススメ|おススメ|人気)(?!.*(?:しません|できません|ではな|じゃな|ではあり|売り切れ|品切れ))")


#: "お食事はいかがですか。": asks for something more, and names nothing...
_KANA_ANYTHING = re.compile(r"何か|なにか|ほか|他|お?食事|食べ物|お?飲み物")
#: ..."おにぎりがございます。": and this is what it could be.
_KANA_THERE_IS = re.compile(rf"^(?:も|が|は)?(?:{KANA_COUNT})?(?:も|が)?(?:ございます|あります)(?!か)")


def _kana(
    order: Order, sentences: Sequence[str], bill: Mapping[str, int], about: Sequence[str], wanted: Mapping[str, int] = {},
) -> Asked:
    out = Asked()
    topic: List[str] = []
    #: The one thing it recommends: an offer, unless it goes on to something else.
    tip: Optional[str] = None
    open_to = elsewhere = False
    #: Said and not asked ("おにぎり二つですね。"): stands until a question about something else.
    told: List[str] = []
    for sentence in sentences:
        text, named = compact(order, fold(sentence))
        asks = is_question(sentence)
        if asks or named:
            only = _ids(named) if not asks and not any(name.other for name in named) else []
            offers = _KANA_RECOMMENDS.search(text) or open_to and _KANA_THERE_IS.match(text[text.rfind(ITEM_MARK) + 1:])
            tip = only[0] if len(only) == 1 and not bill.get(only[0]) and offers else None
        if asks:
            open_to = not named and _KANA_ANYTHING.search(text) is not None and _KANA_SIDE_THING.search(text) is None
        out.question += asks
        out.aside = out.aside and not asks
        if not named:
            subject = topic or ([] if elsewhere else list(dict.fromkeys(about)))
            if _KANA_SIDE_THING.search(text):
                topic, elsewhere = [], True  # "袋はご利用ですか。何枚ですか。"
                out.aside = out.aside or asks
                told = [] if asks else told
                continue
            if not asks:
                continue
            if _KANA_WHAT_GOES.search(text):
                out.goes = True
                continue
            item = subject[0] if len(subject) == 1 else None
            if item in wanted and not bill.get(item) and _KANA_WILL_IT_DO.match(text):  # type: ignore[arg-type]
                out.offer(item, wanted[item] or None)  # type: ignore[arg-type, index]
                out.aside = False
                continue
            if _KANA_IS_RIGHT.match(text):
                continue
            # "温めますか。"
            out.aside = not any(asked.search(text) for asked in (
                _KANA_ELSE, _ASKS_WHICH, _KANA_HOW_MANY, _KANA_MORE, _KANA_DROP_IT, _KANA_ONE,
            ))
            new = [one for one in topic if not bill.get(one)]
            if len(new) > 1 and _ASKS_WHICH.search(text) is not None:
                out.either.extend(new)  # "おすすめはおにぎりとお茶です。どちらになさいますか。"
                continue
            told = []
            if item is None:
                continue
            number = _KANA_NUMBER.search(text)
            count = value(number.group(0)) if number is not None else None
            if _KANA_HOW_MANY.search(text):
                out.counts.append(item)
            elif _KANA_MORE.match(text):
                out.offer(item, count)
            elif _KANA_DROP_IT.match(text):
                if bill.get(item):
                    out.drops.append(item)
            elif _KANA_ONE.match(text):
                if not bill.get(item):
                    out.offer(item, wanted.get(item) or None if count is None else count)
                    continue
                out.checks.append(item)
                out.say(item, count)
            continue
        topic = _ids(named)
        if not asks and not text.rstrip("。、！!").endswith("ですね"):
            continue
        told = [] if asks else told
        read = out.read
        if asks and _KANA_WHAT_GOES.search(text):
            out.goes, out.either = True, [item for item in topic if bill.get(item)]
            continue
        places = [found.start() for found in re.finditer(ITEM_MARK, text)]
        gaps = [text[at + 1: until] for at, until in zip(places, [*places[1:], len(text)])]
        last = gaps[-1]
        if len(named) == 2 and _KANA_SWAPPED.match(gaps[0]) and not any(name.other for name in named):
            gone, instead = topic[0], topic[-1]
            if bill.get(gone) and (_KANA_CHANGED.match(last) or len(gaps[0]) > 2 and _KANA_OFFER.match(last)):
                out.drops.append(gone)
                so_far = _KANA_SO_MANY.match(last)
                out.offer(instead, value(so_far.group("n")) if so_far is not None else None)
                continue
        either = [gap for gap in gaps[:-1] if _KANA_EITHER.match(gap)]
        if any(gap.strip("、") for gap in either) or either and _ASKS_WHICH.search(text) is not None:
            out.either.extend(topic)  # one or the other: the player has to say which
            continue
        if _KANA_HOW_MANY.search(last):
            out.counts.append(topic[-1])
            continue
        if _KANA_WITHOUT.match(last):
            continue
        listed = 1
        for gap in reversed(gaps[:-1]):
            if not _KANA_JOINED.match(gap):
                break
            listed += 1
        dropped, offered = _KANA_DROP.match(last), _KANA_OFFER.match(last)
        # "おにぎりやお茶はいかがですか" gives a choice, and "おにぎりとお茶は…" does not.
        joined = any(re.search(r"[ともで]$", gap.rstrip("、")) for gap in gaps[-listed:-1])
        joined = joined or offered is not None and _KANA_AS_SAID.match(offered.group("says")) is not None
        for index, name in enumerate(named[-listed:]):
            if name.other:
                continue
            item = name.item.id
            gap = gaps[len(named) - listed + index]
            number = _KANA_SO_MANY.match(gap)
            count = value(number.group("n")) if number is not None else None
            if dropped is not None:
                if bill.get(item) and count != 0:
                    out.drops.append(item)
                    out.say(item, count if count is not None and count < bill[item] else None)
            elif offered is not None:
                more = re.match(rf"^(?:も|は|を|が|、)*(?:もう|あと)(?:{KANA_COUNT})", gap) is not None
                more = more or offered.group("says").startswith("追加") and bill.get(item, 0) > 0
                if not asks:
                    told.extend([item] if bill.get(item) else [])
                elif more or not bill.get(item):
                    out.offer(item, count, 0 if joined else index)
                else:
                    out.checks.append(item)
                    out.say(item, count or None)
        out.aside = asks and out.read == read  # "おにぎりは温めますか。"
    out.checks = [*told, *out.checks]
    if tip is not None:
        out.offer(tip, wanted.get(tip) or None)
    return out


#: Asks whether one thing makes way for another...
_IN_PLACE_OF = re.compile(
    r"(?<![a-z'])(?:en (?:lugar|vez|su lugar)|instead|in (?:its|their) place|in place|l[oa]s? cambi[a-z]+|cambi[a-z]+l[oa]s?"
    r"|(?:a la|sa|leur) place|au lieu|plutot que|(?:an)?statt(?:dessen)?|anstelle"
    r"|(?:cambi|sustitu|reemplaz)[a-z]*(?= .* por )|(?:swap|replace|change)(?= .* (?:for|with|to) )"
    r"|(?:swap|replace) (?:it|them))(?![a-z'])|代わり|かわり|(?:変|替|換|か)え|変更|交換"
)
#: Asks about taking something off, which makes way too.
_OFF_THE_BILL = re.compile(
    r"(?<![a-z'])(?:(?:quit|cancel|anul|retir|elimin|borr)[a-z]*|remove|take (?:off|away)|leave out|scratch)(?![a-z'])"
    r"|取り消|とりけ|取りやめ|キャンセル|やめ|外し"
)
#: "Quita el café." "¿Y el otro?" asks about what stays, if it asks anything.
_THE_OTHER = re.compile(
    r"^(?: [¿,])* (?:y|and|et|und) |(?<![a-z'])(?:otr[oa]s?|other|tambien|too|also|as well)(?![a-z'])|もう(?:一|ひと)|ほか|他"
)
#: ...or is wanted as well as it.
_AS_WELL_AS = re.compile(
    r"(?<![a-z'])(?:ademas|tambien|aparte|l[oa]s dos|amb[oa]s|as well|too|also|in addition|both|en plus|aussi|les deux"
    r"|zusatzlich|dazu|ausserdem|beides?|auch)(?![a-z'])|両方|どちらも|追加"
)
#: "¿O además?", "¿los dos?": about what is being talked about, and no more than that.
_JUST_AS_WELL = re.compile(
    rf"^ (?:(?:¿|,|{AROUND}|{OFFERS}|l[oa]s?) ){_SOME}(?:ademas|tambien|aparte|l[oa]s dos|amb[oa]s|as well"
    r"|too|also|both)(?: (?:,|cosas|entonces|then|por favor|please))* \? $"
)
#: "¿Además del café?": the coffee is what there is already.
_BESIDES = re.compile(
    r"(?<![a-z'])(?:(?:ademas|aparte) (?:de(?:l| l[oa]s?| un[oa]?| tu| su| es[ea])?)|as well as|in addition to|besides"
    r"|on top of)(?: (?:the|a|your|that))? $"
)
_SOMETHING_MORE = re.compile(r"(?<![a-z'])(?:algo|alguna cosa|otra cosa|que mas|anything|something|what else)(?![a-z'])")
#: ...or for something that goes with it: "¿y para comer?".
_TO_GO_WITH = re.compile(r"(?<![a-z'])(?:(?:para|de) (?:comer|beber|tomar|picar|merendar|desayunar|acompanar)|to (?:eat|drink|go with))(?![a-z'])")
#: "ほかに追加はございますか": something else again.
_KANA_ELSE = re.compile(r"他|ほか|何か|なにか")
_ASKS_WHICH = re.compile(
    r"(?<![a-z'])(?:cual(?:es)?(?! (?:es|era) (?:tu|su|el (?:nombre|plan|problema)))|que (?:tipo|clase)|which"
    r"|what (?:kind|sort|type))(?![a-z'])|どちら|どれ|どの|どんな|どっち"
)
#: "¿Cómo lo quieres?", "¿qué prefieres?": and not "¿qué quieres comer?".
_AS_WHAT = re.compile(
    rf"^(?: (?:{AROUND}|,|¿)){_SOME} (?:(?:como|how)(?: (?:te|le|os|l[oa]s?))*(?: {OFFERS}| gusta| do you (?:take|like|have))"
    r"(?: (?:it|that|them|one))?"
    r"|que(?: (?:te|le|os))? prefier[a-z]+|what (?:would|do) you prefer)"
    r"(?: (?:,|tu|usted|por favor|please|entonces|then|hoy|today))* \? $"
)
_ASKS_HOW_MANY = re.compile(rf"(?<![a-z']){_HOW_MANY}(?![a-z'])|いくつ|何(?:個|本|杯|枚|点|つ)")
#: Says that the menu does not have it.
_HAVE_NONE = re.compile(
    r"(?<![a-z'])(?:(?:no|ya no) (?:(?:me|nos|lo|la|los|las) )?(?:tenemos|tengo|hay(?! (?:problema|prisa|de que|duda|nada mejor))|quedan?|vendemos"
    r"|servimos|hacemos|trabajamos)|(?:solo|solamente|unicamente) (?:tenemos|tengo|hay|servimos|de)|lo siento|sorry|(?:don't|do not) (?:have"
    r"|sell|serve|do)|(?:only|just) (?:have|do)|(?:we're|we are) out|n'(?:avons|en avons|ai|en ai) (?:pas|plus|que)"
    r"|(?:avons|ai) seulement|desole|haben wir (?:leider |hier )?nicht|haben (?:leider )?(?:kein[a-z]*|nur)|leider)(?![a-z'])"
    r"|ありません|ございません|(?:置いて|扱って)(?:い|お)?り?ません|申し訳|あいにく|(?:だけ|のみ)(?:です|と|で|の)"
)
#: Asks what the player would like: "¿quieres el solo o el café con leche?" does not say which of them goes.
_ASKS_WHAT_IS_WANTED = re.compile(
    rf"(?<![a-z']){OFFERS}(?![a-z'])|(?<![a-z'])(?:quier[a-z]*|quer[a-z]*|prefier[a-z]*|prefer|want|like)(?![a-z'])"
    r"|なさい|よろし|いかが|(?:ほし|欲し)い|ご用意|お持ち"
)


@dataclass
class _Question:
    """A sentence that asks something, ``flat``, and the items it names."""

    text: str
    named: Set[str]
    #: Those of them it only takes as given: "¿un zumo, además del té?".
    besides: Set[str]


def _questions(order: Order, sentences: Sequence[str], opened: Collection[str] = ()) -> List[_Question]:
    """The sentences that ask something. ``opened`` are the shared words whose rest may stand alone: "¿con leche?"."""
    out: List[_Question] = []
    for sentence in sentences:
        if not is_question(sentence):
            continue
        folded = fold(sentence)
        if is_japanese(order, folded):
            out.append(_Question(flat(folded), set(_ids(compact(order, folded)[1])), set()))
            continue
        text = put_back(order, flat(folded), SoFar(opened=set(opened)))
        named = with_families(order, text)
        besides = {name.item.id for name in named if _BESIDES.search(text[: name.start]) is not None}
        out.append(_Question(text, set(_ids(named)), besides))
    return out


def _asks_place(
    questions: Sequence[_Question], wanted: Collection[str], there: Optional[Collection[str]] = None,
) -> Tuple[bool, bool]:
    """Whether it is asked if the ``wanted`` items are in place of something, and if they are as well as it.

    ``there`` is what is on the bill, where that is known: "¿quito la
    napolitana?" is about nothing that could make way if there is none.
    """
    instead = also = False
    for asked in questions:
        text, others = asked.text, asked.named - asked.besides
        swaps = (_IN_PLACE_OF.search(text) or _OFF_THE_BILL.search(text)) is not None
        if swaps and there is not None and asked.named and asked.named.isdisjoint({*wanted, *there}):
            continue
        instead = instead or swaps
        if not asked.besides.isdisjoint(wanted):
            continue  # "¿Un zumo, además del té?" asks about the juice
        if asked.besides and others <= set(wanted) and _SOMETHING_MORE.search(text) is None:
            also = True  # "¿Además del café?"
        elif _AS_WELL_AS.search(text) is not None and _KANA_ELSE.search(text) is None:
            # "¿Quieres algo más también?" asks about something else.
            also = also or swaps or not asked.named.isdisjoint(wanted) or not asked.named and (
                CJK.search(text) is not None or _JUST_AS_WELL.match(text) is not None
            )
    return instead, also


#: "Ya tienes un cruasán. ¿Quieres otro?", "¿te refieres al que has pedido, o quieres otro?": of what was named last.
_ASKS_ONE_MORE = re.compile(
    r"(?<![a-z'])(?:otr[oa]s?(?: mas)?|un[oa] mas|another(?: one)?|one more)"
    r"(?= (?:[?,.]|(?:por favor|entonces|tambien|aparte|ademas|para|please|as well|too)(?![a-z']))| $)"
    r"|(?:もう|あと|追加で)、?(?:一|1|ひと)(?:つ|個|本|杯)|全部で、?(?:二|2|ふた|三|3)(?:つ|個|本|杯)"
)


def _asks_how_many(order: Order, sentences: Sequence[str], questions: Sequence[_Question], items: Set[str]) -> bool:
    """Whether it is asked how many are wanted of ``items``: "¿cuántos te pongo?", "¿uno o dos?", or "¿te pongo dos?"."""
    # "¿Cuántas unidades de té te pongo?": where the name is a small word too, "how many of" says that it is the name.
    names = {fold(phrase) for item in order.items if item.id in items for phrase in (item.label, *item.phrases)}
    of_it = re.compile(rf" {_HOW_MANY}(?: [a-z]+ (?:de|of))? (?:{'|'.join(map(re.escape, sorted(names))) or '(?!)'}) ")
    for asked in questions:
        if _ASKS_HOW_MANY.search(asked.text) is None or _SIDE_THING.search(asked.text) is not None:
            continue
        if not asked.named.isdisjoint(items) or not asked.named and CJK.search(asked.text) is not None:
            return True
        if of_it.search(asked.text) is not None:
            return True
    for index, sentence in enumerate(sentences):
        folded = fold(sentence)
        japanese = is_japanese(order, folded)
        line = compact(order, folded)[0] if japanese else flat(folded)
        if is_question(sentence) and _ASKS_ONE_MORE.search(line) is not None and _SIDE_THING.search(line) is None:
            spoken = next((ids for ids in (set(items_in(order, each)) for each in reversed(sentences[: index + 1])) if ids), set())
            if spoken and spoken <= items:
                return True
    read = _kana if any(is_japanese(order, fold(sentence)) for sentence in sentences) else _spaced
    out = read(order, sentences, {}, sorted(items))
    said = {item for item in (*out.offers, *out.checks) if out.amounts.get(item)}
    return not items.isdisjoint(said.union(out.counts))


def asks_about(order: Order, text: str, why: str, items: Collection[str]) -> bool:
    """Whether the character's ``text`` asks what the player's line left open.

    ``why`` is one of the reasons in ``BillRead.unclear``, and ``items`` are
    what it is said of. Where the menu does not have it, saying so will do.
    A question that is missed costs one question more. One that is taken for
    asked and was not leaves the order open with nobody to ask.
    """
    sentences = split_sentences(straighten(text))
    if why == NOT_SOLD:
        reply, ours = flat(fold(" ".join(sentences))), Asked()
        for item in items:
            _offers_ours(order, reply, item, ours)  # "El zumo es de naranja. ¿Te apetece?"
        if ours.offers or _HAVE_NONE.search(reply) is not None:
            return True
    words = {family.id for family in families(order) if not set(family.members).isdisjoint(items)}
    questions = [
        asked for asked in _questions(order, sentences, words if why in (WHICH, WHICH_OFF) else ())
        if not _aside(asked.text, asked.named)
    ]
    if why == IN_PLACE:
        return any(_asks_place(questions, {*items, *words}))
    if why == HOW_MANY:
        whole = {family.id for family in families(order) if set(family.members) <= set(items)}
        return _asks_how_many(order, sentences, questions, whole or set(items))
    if why == WHICH and wrong_choice(order, text, items) is not None:
        return False
    for asked in questions:
        if why == WHICH_OFF and _OFF_THE_BILL.search(asked.text) is None:
            if _ASKS_WHAT_IS_WANTED.search(asked.text) is not None:
                continue
            if _ASKS_WHICH.search(asked.text) is None and len(asked.named & set(items)) < 2 and _THE_OTHER.search(asked.text):
                continue  # "¡Marchando un café solo! ¿Y el otro café con leche?"
        if not asked.named.isdisjoint(items) or not words.isdisjoint(asks_which(order, asked.text)):
            return True
        if why == NOT_SOLD:
            continue
        if _ASKS_WHICH.search(asked.text) is not None or not asked.named and _AS_WHAT.match(asked.text) is not None:
            return True
        if not asked.named.isdisjoint(words) and _WHICH_KIND.match(asked.text) is not None:
            return True
        if why == WHICH_OFF and _OFF_THE_BILL.search(asked.text) is not None and not asked.named:
            return True
    return False


_OR = re.compile(r" (?:o|u|or|ou|oder) ")


def wrong_choice(order: Order, text: str, items: Collection[str]) -> Optional[str]:
    """What the character's ``text`` offers two kinds of, where the choice is between ``items``.

    "Un té o un zumo." "¿Te gustaría el té de naranja o el té verde?" leaves
    out the juice, and "los dos" would then be two of nothing on the menu.
    """
    for sentence in split_sentences(straighten(text)):
        words = flat(fold(sentence))
        if not is_question(sentence) or is_japanese(order, fold(sentence)) or _OR.search(words) is None:
            continue
        named = [name for name in with_families(order, words) if name.item.id in items]
        if len(named) > 1 and len({name.item.id for name in named}) == 1 and _OR.search(words[named[0].end: named[-1].start]):
            return named[0].item.label
    return None


def _aside(asked: str, named: Collection[str]) -> bool:
    """Whether a question is about something that is on no menu: "¿cuántos azúcares?"."""
    return not named and (_SIDE_THING.search(asked) or _KANA_SIDE_THING.search(asked)) is not None


#: Offered as something new even where no word of offer is said: "¿y para beber, un café con leche?", "¿un té también?".
_TO_HAVE = (
    r"(?:(?:para|de) (?:beber|comer|desayunar|desayuno|merendar|picar)|(?:to|for) (?:drink|eat|breakfast)"
    r"|a boire|a manger|zu trinken|zu essen)"
)
_AS_NEW = re.compile(
    rf"(?<![a-z'])(?:tambien|ademas|also|too|as well|aussi|auch|dazu|para (?:acompanar(?:l[oa])?|tomar)|{_TO_HAVE})(?![a-z'])"
)
_WHAT_TO_HAVE = re.compile(rf"(?<![a-z']){_TO_HAVE}(?![a-z'])")
#: Said of the one there is, or put as what the order comes to: "¿te traigo el café con leche?", "¿entonces quieres un té?".
_THE_ONE = re.compile(
    r" (?:el|la|los|las|tu|tus|su|sus|vuestr[oa]s?|es[ea]|est[ea]|the|your|that|this|le|les|votre|vos|der|die|das|den|ihr(?:en?)?) $"
)
_SUMS_UP = re.compile(
    r"(?<![a-z'])(?:entonces|asi que|o sea|ya|so|then|already|now|ahora|primero|first|antes|despues|alors|donc|dann|jetzt)(?![a-z'])"
)
#: For somebody else, who has ordered nothing yet.
_FOR_ANOTHER = re.compile(
    r"(?<![a-z'])(?:para (?:(?:tu|tus|su|sus|vuestr[oa]s?|la|el|l[oa]s) (?!vuelta)[a-z]+|ella|ellos|ellas|el|alguien)"
    r"|(?:tu|tus|su|sus|vuestr[oa]s?|la|el) [a-z]+ (?:tambien )?(?:quieren?|querrian?|querra|desean?|prefieren?|toman?|va a)"
    r"|for (?:your [a-z]+|her|him|them|someone|somebody|anyone)|pour (?:votre|elle|lui)|fur (?:ihre[a-z]*|sie|ihn))(?![a-z'])"
)
_KANA_SUGGESTS = re.compile(r"いかが|どう")


def offered_again(order: Order, text: str, there: Collection[str], leaving: Collection[str] = ()) -> Optional[str]:
    """What the character's ``text`` offers as if it were not ordered already, by its label, or None.

    "¡Un cruasán! ¿Y para beber, un café con leche?", to somebody whose
    coffee is on the bill: the character has forgotten the order. ``there``
    are the items on the bill that the player's line said nothing of. "¿Otro
    café con leche?", "¿te traigo ya el café con leche?", "¿un café con leche
    y un cruasán, entonces?" and "¿y para tu amiga, un café con leche?" are
    none of them that.

    ``leaving`` is what the player may want off the bill, where the line does
    not say which: "quita el café". "¿Quieres un café solo o un café con
    leche?" is no answer to that, and "el solo" would be an answer to
    something else.
    """
    shared = {family.id: family for family in families(order)}
    bill = {item: 1 for item in (*there, *leaving)}

    def on_the_bill(named: Sequence[Named], asks_off: bool) -> Optional[str]:
        """The label of what is offered, where all that is ``named`` is on the bill and is to stay there."""
        label = None
        for name in named:
            family = shared.get(name.item.id)
            item = order.item((family.only_one_on(bill) or "") if family is not None else name.item.id)
            if name.other or item is None or item.id not in bill:
                return None
            if item.id in leaving and asks_off:
                return None
            label = label or item.label
        return label

    for sentence in split_sentences(straighten(text)):
        if is_japanese(order, fold(sentence)):
            said, named = compact(order, fold(sentence))
            label = on_the_bill(named, _OFF_THE_BILL.search(said) is not None) if named and is_question(sentence) else None
            last = said[said.rfind(ITEM_MARK) + 1:]
            offered = _KANA_OFFER.match(last)
            if (
                label is not None and offered is not None and not offered.group("more")
                and _KANA_SUGGESTS.match(offered.group("says")) and _KANA_ELSE.search(said) is None
                and _KANA_SIDE_THING.search(said) is None
            ):
                return label
            continue
        for _, question in _spans(flat(fold(sentence))):
            named = with_families(order, question)
            label = on_the_bill(named, _OFF_THE_BILL.search(question) is not None) if named else None
            if label is None:
                continue
            opening, tail = question[: named[0].start], question[named[-1].end:]
            _, more, lead = take_count(opening)
            if (
                more or re.match(r"^ (?:mas|more)(?= |$)", tail)
                or _THE_ONE.search(opening) and not _WHAT_TO_HAVE.search(opening)
                or _SUMS_UP.search(question) or _FOR_ANOTHER.search(question) or _HOW_TO_SERVE.search(question)
                or _side(question, named) or NOD.match(tail) or another_kind(named[-1], tail)
            ):
                continue
            if _LEAD_OFFERS.match(lead) or _LEAD_BARE.match(lead) and _AS_NEW.search(question):
                return label
    return None


def _what_was_open(
    order: Order, sentences: Sequence[str], bill: Mapping[str, int], unclear: Sequence[Tuple[str, str]],
    placing: Sequence[Tuple[str, int]], out: Asked,
) -> None:
    """Keep what the player's line left open, where the character's reply asks about it.

    "Mejor un té." "¿En lugar del café?" "Sí.": the tea is offered, and the
    coffee is what a yes takes off. "¿En lugar del café, o además?" takes
    more than a yes. "Unos cruasanes." "¿Cuántos?" "Dos." "Un cruasán o una
    napolitana." "¿Cuál?" "Los dos." "Quita el café." "¿Cuál?" "El solo."
    """
    reply = flat(fold(" ".join(sentences)))
    wanted = [item for item, _ in placing]
    there = {*bill, *(family.id for family in families(order) if any(bill.get(item) for item in family.members))}
    instead, also = _asks_place(_questions(order, sentences), wanted, there) if wanted else (False, False)
    if instead or also:
        out.placing = tuple(placing)
        out.offers, out.asked_in = wanted if instead != also else [], {}
        out.checks, out.counts, out.drops, out.either, out.choosing = [], [], [], [], None
        if instead and not also:
            others = [item for item in bill if item not in wanted]
            if len(others) > 1:
                # "¿En lugar del café?", and not of the croissant.
                shared = {family.id: family.only_one_on(bill) for family in families(order)}
                said = {shared.get(name.item.id, name.item.id) for name in with_families(order, reply)}
                others = [item for item in others if item in said]
            out.drops = others
            if len(others) != 1:
                out.offers = []  # "¿En lugar de qué?"
    whole = " ".join(sentences)
    asked: Dict[str, List[str]] = {}
    for why in (WHICH, HOW_MANY, NOT_SOLD, WHICH_OFF):
        items = [item for item, reason in unclear if reason == why]
        if items and asks_about(order, whole, why, items):
            asked[why] = items
    if not asked:
        return
    for item in asked.get(NOT_SOLD, ()):
        _offers_ours(order, reply, item, out)
    # "¿Quieres también un zumo? ¿Cuántos cruasanes te pongo?" "Dos.": not of the juice.
    about = {item for items in asked.values() for item in items} | {item for item in wanted if out.placing}
    about |= {family.id for family in families(order) if not about.isdisjoint(family.members)}
    with_it = {out.asked_in.get(item) for item in out.offers if item in about}
    out.offers = [item for item in out.offers if item in about or out.asked_in.get(item) in with_it]
    out.checks = [item for item in out.checks if item in about]
    if not out.placing:
        out.drops = []
    if HOW_MANY in asked:
        one = next((family.id for family in families(order) if set(family.members) == set(asked[HOW_MANY])), None)
        out.counts = [one] if one is not None else asked[HOW_MANY]
        if len(out.offers) == 1 and bill.get(out.offers[0]) and any(
            is_question(sentence) and _ASKS_ONE_MORE.search(flat(fold(sentence))) for sentence in sentences
        ):
            out.amounts.setdefault(out.offers[0], 1)  # "Ya tienes un cruasán. ¿Quieres otro?"
        # "¿Te pongo dos?" is an offer of two. "¿Quieres cruasanes?" says no number.
        out.offers = [item for item in out.offers if out.amounts.get(item)]
    if WHICH in asked and not out.offers and not out.either:
        # "Un cruasán o una napolitana." "¿Cuál prefieres?"
        kinds = {item for family in families(order) if set(family.members) <= set(asked[WHICH]) for item in family.members}
        out.either = [item for item in asked[WHICH] if item not in kinds]
    off = asked.get(WHICH_OFF, [])
    if off:
        family = next((family for family in families(order) if set(off) <= set(family.members)), None)
        out.offers, out.checks, out.drops, out.counts = [], [], [], []
        out.either, out.goes = (off, True) if family is None else ([], False)
        out.choosing = (family.id if family is not None else ANY, -1)


def says_none_left(text: str) -> bool:
    """Whether the character's ``text`` says that there is none of something: "Hoy no quedan cruasanes."."""
    return any(_HAVE_NONE.search(flat(fold(sentence))) is not None for sentence in split_sentences(straighten(text)))


def _offers_ours(order: Order, reply: str, item_id: str, out: Asked) -> None:
    """"Un zumo de manzana." "Solo tenemos de naranja. ¿Te apetece?": offers the one there is."""
    item = order.item(item_id)
    names = [fold(name).partition(" ")[2] for name in (item.label, *item.phrases)] if item is not None else []
    rest = next((f" {name} " for name in sorted(names, key=len, reverse=True) if name and f" {name} " in reply), None)
    if item_id in out.offers or rest is None:
        return
    for _, question in _spans(reply):
        plain = question.replace(rest, " ")
        if _nameless(plain) in ("one", "wish", "more"):
            out.offer(item_id, so_many(plain))


def items_in(order: Order, text: str) -> Tuple[str, ...]:
    """The items that the character's ``text`` names, whatever it says of them; all that share a word it uses."""
    out: List[str] = []
    members = {family.id: family.members for family in families(order)}
    for sentence in split_sentences(straighten(text)):
        folded = fold(sentence)
        named = compact(order, folded)[1] if is_japanese(order, folded) else with_families(order, flat(folded))
        for name in named:
            out.extend(members.get(name.item.id, (name.item.id,)))
    return tuple(dict.fromkeys(out))


def read_asked(
    order: Order, text: str, tab: Optional[Mapping[str, int]] = None, about: Sequence[str] = (),
    choosing: Optional[Tuple[str, int]] = None, unclear: Sequence[Tuple[str, str]] = (),
    placing: Sequence[Tuple[str, int]] = (), wanted: Sequence[Tuple[str, int]] = (),
) -> Asked:
    """What the character's ``text`` asks about the items of ``order``.

    ``tab`` is the bill as it stands. ``about`` is what the player's line
    named, which "¿Quieres otro?" asks about where the reply names nothing,
    ``choosing`` what it asked for by a word that several items share,
    ``unclear`` what it left open and ``placing`` what of that may take the
    place of something on the bill (``BillRead``). ``wanted`` is what it asked
    about, and how many: "¿los quieres?" is said of as many.
    """
    sentences = split_sentences(straighten(text))
    bill = tab or {}
    kana = [sentence for sentence in sentences if is_japanese(order, fold(sentence))]
    out = (
        _kana(order, sentences, bill, about, dict(wanted)) if kana
        else _spaced(order, sentences, bill, about, choosing, dict(wanted))
    )
    if (unclear or placing) and any(is_question(sentence) for sentence in sentences):
        _what_was_open(order, sentences, bill, unclear, placing, out)
    out.what_goes()
    return out
