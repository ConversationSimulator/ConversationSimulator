# SPDX-License-Identifier: Apache-2.0
"""A customer who has been given the bill, and is not done: "Gracias, pero quiero algo más."

A visit to a counter ends on a line that pays, says thank you, or only nods.
What such a line goes on with is owed an answer before the character says
goodbye. ``unfinished`` says whether there is any such thing in it, and what:
something else that is wanted, a moment, something wrong with the bill, or a
"but" of any other kind. What names an item of the menu is read elsewhere
(``bill.py``), and so is a question (``reading.waits_for_answer``).
"""
from __future__ import annotations


from . import patterns as re
from .bill_kana import compact, is_japanese
from .bill_spaced import flat
from .model import Order
from .text import fold, straighten

MORE = "more"    #: wants something else, and has not said what
MOMENT = "moment"  #: "espera", "un momento"
WRONG = "wrong"  #: "hay un error"
OTHER = "other"  #: "pero no tengo dinero"


def _said(*words: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![a-z'])(?:{'|'.join(words)})(?![a-z'])")


_MORE = _said(
    r"otras? cosas?(?! no(?: |$))", r"(?:una|un par de|unas) cosas?(?: (?:, )?(?:mas|por favor))", r"una cosita(?: mas)?", r"algo mas(?! (?:, )?no(?: |$))",
    r"algo (?:dulce|salado|frio|caliente|ligero|rapido|de (?:comer|beber|picar|postre)|para (?:comer|beber|llevar|picar|tomar|merendar"
    r"|desayunar|mi|el|ella|mis? [a-z]+))",
    r"(?:me|nos) faltan? (?:algo|otra|una cosa|unas cosas|pedir|por pedir)", r"falta algo",
    r"(?:se )?(?:me|nos) (?:he |ha |hemos |habia )?olvid(?:e|o|a|aba|ado|amos)(?: de)?(?! (?:la cartera|el dinero|el monedero|la tarjeta))",
    r"(?:quiero|quisiera|queria|querria|queremos|me gustaria|voy a|puedo|podria|podemos) (?:pedir|tomar|comer|beber|comprar|llevarme"
    r"|probar) (?:algo|otr[oa]|mas|una cosa)",
    r"quiero mas", r"(?:todavia|aun) (?:quiero|queremos|me falta|no he (?:terminado|acabado))", r"no (?:he|hemos) (?:terminado|acabado)",
    # English
    r"(?:something|anything) else", r"(?:one|another|a few) (?:more )?things?", r"something (?:sweet|savou?ry|cold|hot|warm|to (?:eat|drink|go))",
    r"i (?:almost |nearly )?forgot(?! my)", r"(?:i'm|i am|we're) not (?:done|finished)", r"i(?:'d| would)? (?:also |still )?(?:like|want|need) (?:more|some)",
    # French, German
    r"autre chose", r"(?:encore )?quelque chose", r"noch (?:etwas|was)",
)
#: "Otra cosa... no, nada."
_NEVER_MIND = _said(r"no (?:, )?nada", r"nada", r"dejal[oa]", r"no importa", r"mejor no", r"da igual", r"olvidal[oa]", r"never ?mind", r"nothing")
_MOMENT = _said(
    r"espera(?:me|te|d)?", r"esper[ae]me", r"espere",
    r"(?<!en )(?<!hace )(?<!dentro de )un (?:momento|momentito|momentin|segundo|segundito|minuto|minutito)",
    r"(?:todavia|aun) no", r"wait", r"hold on", r"hang on", r"(?:just )?(?:a|one) (?:moment|second|sec|minute)", r"not yet", r"attendez", r"un instant",
    r"moment mal", r"warten sie",
)
_WRONG = _said(
    r"(?:hay|es|tiene|veo|ha habido|tienes|tiene) (?:un |una |algun |alguna )?(?:error|errores|equivocacion|fallo|problema|confusion)",
    r"(?:esta|estan|esto esta|eso esta|la cuenta esta) (?:muy )?(?:mal|equivocad[oa]s?)", r"te (?:has|habras) (?:equivocado|confundido)",
    r"se ha (?:equivocado|confundido)",
    r"(?:(?:eso|esto|la cuenta|el total) )?no (?:es|esta|parece|puede ser|me parece) (?:correct[oa]|bien|ciert[oa]|asi|verdad|es[oa]"
    r"|lo que (?:he pedido|pedi|queria))",
    r"no (?:me )?(?:cuadran?|salen? las cuentas)", r"(?:la cuenta|el total|el precio) es incorrect[oa]",
    r"there(?:'s| is| must be) (?:a|an|some) (?:mistake|error|problem)", r"(?:that's|it's|this is|that is) (?:wrong|not right|incorrect|a mistake)",
    r"you(?:'ve| have)? made a mistake", r"(?:doesn't|does not) (?:add up|look right|seem right)",
)
#: The money: too much, or none there.
_CANNOT_PAY = _said(
    r"no (?:tengo|llevo|traigo|tenemos) (?:(?:el|tanto|mucho|suficiente|bastante|mas) )?(?:dinero|suficiente|tanto|bastante|efectivo|cambio|suelto"
    r"|la cartera|la tarjeta|nada)",
    r"no me (?:llega|alcanza)", r"no puedo pagar(?:lo)?", r"(?:he |me he |me )?(?:olvidado|olvide|perdido|dejado) (?:la cartera|el dinero|el monedero|la tarjeta)",
    r"(?:es|son|esta|me parece|que|sale) (?:demasiado |muy |un poco |tan |mas |bastante )?car[oa]s?", r"too (?:expensive|much|pricey)",
    r"(?:i )?(?:don't|do not) have (?:enough|any|the|that much)(?: (?:money|cash))?", r"(?:left|forgot|lost) my (?:wallet|card|money|purse)", r"can't (?:pay|afford)",
)
_BUT = _said(r"pero", r"but", r"sin embargo", r"however", r"mais", r"aber")
#: ...and what may follow one all the same: a farewell, a compliment, the money.
_BUT_DONE = re.compile(
    r"^ (?:, )?(?:ya |ahora |si |bueno |creo que |que )*(?:(?:me|nos) (?:voy|vamos|marcho|tengo que ir|tenemos que ir)|(?:tengo|tenemos) (?:que ir(?:me|nos)|prisa)"
    r"|(?:es|eso es) todo|nada mas|ya esta|(?:muchas )?gracias|no (?:hace falta|quiero nada|necesito|gracias)|por hoy|de momento"
    r"|(?:(?:todo|el [a-z ]+|la [a-z ]+) )?(?:esta(?:ba)?|estuvo|es|era|ha estado) (?:todo )?(?:muy |tan |buenisim|riquisim)?(?:ric|buen|delicios|perfect|genial)"
    r"|bueno (?:[,.!]|$)|(?:i )?(?:have to|must|need to) (?:go|run)|that's (?:all|it)|(?:it was|that was) (?:good|great|delicious|lovely)|thank)"
)
#: Pays, whatever was said before it: "Un momento... aquí tienes."
_PAYS = _said(
    r"aqui (?:tienes?|esta|van?|lo tienes?)", r"tom[ae]", r"tenga", r"(?:con|la) tarjeta", r"en efectivo", r"qued(?:ate|ese) (?:con )?el cambio",
    r"(?:here|there) (?:you go|it is|you are)", r"by card", r"in cash", r"cash", r"(?:keep|have) the change", r"me l[oa]s? (?:llevo|quedo)", r"esta bien",
)
_NOT = re.compile(r"(?<![a-z'])(?:no|ni|nunca|sin|tampoco|not|don't|dont|nothing|never|without|kein|pas)(?: [a-z']+){0,3} $")
#: "Dame una bolsa.", "ponme el ticket": asked for, and on no menu.
_A_THING = r"(?:un|una|unos|unas|el|la|los|las|dos|tres|mas|otr[oa]s?|a|an|the|some|another|more|my)"
_ABOUT_PAYING = _said(
    r"cuentas?", r"nota", r"factura", r"cobr[a-z]+", r"pag[a-z]+", r"tarjetas?", r"efectivo", r"cambio", r"propina", r"gracias", r"buen[oa]?s?", r"feliz", r"vuelta",
    r"bill", r"check", r"pay", r"card", r"cash", r"change", r"tip", r"thank[a-z]*", r"good",
)

_KANA_MORE = re.compile(
    r"(?:もう(?:一つ|ひとつ|1つ|一個|1個|一本|1本|少し|ちょっと)|まだ|(?:ほか|他)に?も?|別の|あと)[^、。]{0,8}(?:買い|買う|欲し|ほし|あります(?!か)|お願い|おねがい|ください|下さい|いただ|もらい|見たい)"
    r"|(?:買い|選び|見)(?:たい|忘れ)|忘れ(?:ました|てい?ました|た|物|もの)|まだ(?:です|終|おわ)"
)
_KANA_MOMENT = re.compile(r"待って|待った|お?待ち(?:を|くだ|下さ|いただ)|少々|(?:^|[、。])(?:あ、?)?ちょっと(?:すみません)?[。、！!…]*$")
_KANA_WRONG = re.compile(
    r"(?:お?(?:会計|計算|値段|金額|合計)|数)[^、。]{0,4}(?:おかし|違|ちが)|間違(?!いあ?りません|いない)(?:い|え|っ)|まちが(?!いない)(?:い|え|っ)|違(?:います|いますよ|う(?!か)|くないですか)|ちが(?:います|う)"
    r"|おかしい|(?:買って|頼んで|注文して|取って|もらって)(?:い)?(?:ません|ない)"
)
_KANA_CANNOT_PAY = re.compile(r"お金が?(?:ない|あ?りません|足り)|足りま?せ?(?:ん|ない)|払えま?せ?(?:ん|ない)|高(?:すぎ|い(?:です)?(?:ね|よ|な|。|$))|財布")
_KANA_BUT = re.compile(r"(?:^|[、。])(?:でも|けど|けれど|しかし|ただ)、?(?=[^、。\s])|(?:です|ます)(?:が|けど)、")
#: Asked for, and not on the menu: "袋もください", "レシートをお願いします".
_KANA_A_THING = re.compile(r"(?:を|も)(?:\d|[一二三]|つ|枚|膳|本)*(?:ください|下さい|お願い|おねがい|もらえますか|いただけますか|もらいます|いただきます)")
_KANA_ABOUT_PAYING = re.compile(r"会計|勘定|カード|現金|支払|払い|レジ|これ|それ")
_KANA_PAYS = re.compile(r"カードで|現金で|(?:これ|こちら)(?:で|を)|はい、?どうぞ|(?:^|[、。])どうぞ")
_KANA_THANKS = re.compile(r"ありがとう|どうも|さようなら|また来")


#: How a character sees somebody off.
_SENDS_OFF = re.compile(
    r"(?<![a-z'])(?:adios|hasta (?:luego|manana|pronto|otra|la (?:vista|proxima))|chao|chau|nos vemos|vuelv[ae] (?:cuando quieras?|pronto)"
    r"|(?:que )?(?:tengas?|pases?) (?:muy |un |una )*(?:buen|buena|feliz|bonito|bonita|lindo|linda) (?:dia|tarde|noche|semana)"
    r"|(?:buen|feliz) (?:dia|tarde|fin de semana)(?! (?:,|para))|(?:good)?bye|see you|come (?:back|again)|have a (?:nice|good|great|lovely) (?:day|one|evening|afternoon)"
    r"|take care|au revoir|bonne journee|auf wiedersehen|tschuss)(?![a-z'])"
    r"|またお(?:越|こ)し|お気をつけて|さようなら|ありがとうございました(?!。?(?:ほか|他|何))|行ってらっしゃい"
)


def sends_off(text: str) -> bool:
    """Whether the character's ``text`` says goodbye, to a customer who may not be done."""
    return _SENDS_OFF.search(fold(straighten(text))) is not None


def _wanted(found: re.Match[str], text: str) -> bool:
    return _NOT.search(text[: found.start()]) is None


def unfinished(order: Order, text: str) -> str:
    """What the customer's ``text`` goes on with that has to be answered first: ``MORE``, ``MOMENT``, ``WRONG`` or ``OTHER``.

    An empty text where there is nothing of the kind: "Aquí tienes. Gracias.",
    "Un momento... aquí tienes."
    """
    folded = fold(straighten(text))
    if is_japanese(order, folded):
        return _unfinished_kana(compact(order, folded)[0])
    line = flat(folded)
    for found in _MORE.finditer(line):
        if _wanted(found, line) and _NEVER_MIND.search(line, found.end()) is None:
            return MORE
    for found in _WRONG.finditer(line):
        if _wanted(found, line) or found.group(0).startswith("no "):
            return WRONG
    for found in _MOMENT.finditer(line):
        if _PAYS.search(line, found.end()) is None:
            return MOMENT
    for found in _CANNOT_PAY.finditer(line):
        if _PAYS.search(line, found.end()) is None and _wanted(found, line):  # and not "no es caro, gracias"
            return OTHER
    for found in _BUT.finditer(line):
        rest = line[found.end():]
        if _PAYS.search(rest) is None and rest.strip(" ,.!…") and _BUT_DONE.match(rest) is None:
            return OTHER
    frames = "|".join(re.escape(flat(fold(frame).rstrip("?？ ")).strip()) for frame in order.frames if fold(frame).isascii())
    if frames:
        for found in re.finditer(rf"(?<![a-z'])(?:{frames}) (?P<what>{_A_THING} [^,.;:!?…]*)", line):
            if _wanted(found, line) and _ABOUT_PAYING.search(found.group("what")) is None:
                return OTHER
    return ""


def _unfinished_kana(line: str) -> str:
    if _KANA_MORE.search(line) is not None:
        return MORE
    if _KANA_WRONG.search(line) is not None:
        return WRONG
    found = _KANA_MOMENT.search(line)
    if found is not None and _KANA_PAYS.search(line, found.end()) is None:
        return MOMENT
    for pattern in (_KANA_CANNOT_PAY, _KANA_BUT):
        found = pattern.search(line)
        if found is not None and _KANA_PAYS.search(line, found.end()) is None and _KANA_THANKS.search(line, found.end()) is None:
            return OTHER
    for sentence in re.split(r"[。！!]", line):
        if _KANA_A_THING.search(sentence) is not None and _KANA_ABOUT_PAYING.search(sentence) is None:
            return OTHER
    return ""
