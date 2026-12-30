# SPDX-License-Identifier: Apache-2.0
"""When a line puts right what was ordered before it: "Perdona, me he equivocado. Un cortado."

Read as an order like any other, that is a second coffee. What it is depends
on what it says, and on what the character had just asked:

- it says outright that the order was wrong ("quería decir…", "間違えました"):
  the new thing is in place of the only one there is;
- it only opens with a no or an apology ("No, un cortado.", "Perdón, un
  té."): in place of something or as well, and the character has to ask. Not
  where the no has something else to answer: "¿Te traigo la cuenta?" "No, un
  cortado." is one thing more.
"""
from __future__ import annotations


from . import patterns as re
from .bill_kana import CJK
from .bill_spaced import CHANGED_MIND, SAID_WRONG, flat
from .text import fold, is_question, split_sentences, straighten

#: What a sentence that names nothing says of the order so far.
WRONG = "wrong"        #: "me he equivocado"
CHANGED = "changed"    #: "he cambiado de opinión", "quiero cambiar mi pedido"
NO = "no"              #: "no, no"

#: "Quiero decir gracias" says something else.
_SAYS_WRONG = re.compile(rf"(?<![a-z'])(?:{SAID_WRONG})(?![a-z'])(?! (?:gracias|hola|adios|buen[oa]s?|algo|la verdad|thank|hello|that)(?![a-z']))")
_SAYS_CHANGED = re.compile(
    rf"(?<![a-z'])(?:{CHANGED_MIND}|(?:quiero|quisiera|quer(?:r)?ia|me gustaria|puedo|podria|necesito|tengo que|voy a) cambiar(?:lo|la)?"
    r"|cambio (?:mi|el) pedido|(?:can|could|may) i (?:please )?change|i(?:'d like| would like| want| need|'m going) to change)(?![a-z'])"
)
_ONLY_NO = re.compile(r"^(?: (?:[,.!¡…]|ay|uy|ah|oh|eh|espera|perdon|perdona|wait|sorry|no|non|nein))* (?:no|non|nein)(?: [,.!¡…])* $")
KANA_WRONG = r"間違(?:え|い|って)|まちがえ|まちがい|違います|違いました|ちがいます|違う|ちがう|訂正"
_KANA_SAYS_WRONG = re.compile(KANA_WRONG)
_KANA_SAYS_CHANGED = re.compile(r"(?:注文|オーダー)を?(?:変え|かえ|変更)|変更(?:し|を?お願い)|気が変わ")
_KANA_ONLY_NO = re.compile(r"^(?:あの|あっ?|えっと|ええと|すみません|[、。！!…\s])*(?:いいえ|いえ|いや)(?:いいえ|いえ|いや|[、。！!…\s])*$")


def says_of_the_order(sentence: str) -> str:
    """What a ``sentence`` that names no item says of what was ordered before it: ``WRONG``, ``CHANGED``, ``NO``, or nothing."""
    folded = fold(straighten(sentence))
    if is_question(sentence) and "cambiar" not in folded and "change" not in folded:
        return ""
    if CJK.search(folded) is not None:
        if _KANA_ONLY_NO.match(folded) is not None:
            return NO
        return WRONG if _KANA_SAYS_WRONG.search(folded) is not None else CHANGED if _KANA_SAYS_CHANGED.search(folded) is not None else ""
    text = flat(folded)
    if _ONLY_NO.match(text) is not None:
        return NO
    return WRONG if _SAYS_WRONG.search(text) is not None else CHANGED if _SAYS_CHANGED.search(text) is not None else ""


#: What the character's reply ends by asking.
NOTHING = "nothing"    #: nothing, or nothing that a no answers: "¿qué te pongo?"
MORE = "more"          #: "¿algo más?": a no to that names nothing
ALL = "all"            #: "¿eso es todo?", "¿te traigo la cuenta?": a no to that has more to come
KIND = "kind"          #: "¿algo para beber?": a no to that is a no to a drink
ELSE = "else"          #: "¿te caliento el cruasán?": a no to that says nothing of what else there is to be

_ASKS_IF_ALL = re.compile(
    r"(?<![a-z'])(?:(?:es|seria|sera|esta) todo|nada mas|(?:la|tu|su) cuenta|cobr[a-z]+|pagar|(?:is )?that(?:'s| is)? (?:all|it|everything)|(?:the|your) (?:bill|check))(?![a-z'])"
    r"|よろしい|以上|会計|これで|大丈夫"
)
_ASKS_FOR_MORE = re.compile(
    r"(?<![a-z'])(?:algo|alguna cosa|otra cosa|que mas|mas cosas|anything|something|what else)(?![a-z'])|ほか|他に|何か|なにか|追加|注文"
)
#: "¿Algo para beber?", "¿y para comer?", "¿algo dulce?": a no answers that.
_ASKS_FOR_A_KIND = re.compile(
    r"(?<![a-z'])(?:(?:para|de) (?:beber|comer|tomar|picar|desayunar|merendar|acompanar(?:lo|la)?|postre)(?! aqui)|dulce|salado|calient[a-z]+|fri[oa]|fresc[oa]"
    r"|bebida|comida|postre|to (?:drink|eat|go with)|sweet|savou?ry|hot|cold)(?![a-z'])|飲み物|お飲み|食べ物|デザート|甘い|温め|袋|箸|スプーン"
)


#: "¿Qué te pongo?": no answer to that begins with a no.
_ASKS_WHAT = re.compile(
    r"(?<![a-z'])(?:que (?:(?:te|le|os|les) (?:pongo|sirvo|traigo|doy|apetece|preparo|gustaria)|(?:vas?|vais|van) a (?:tomar|pedir|querer)|quieres?|quereis|quieren|deseas?"
    r"|desean|tomas?|va a ser|sera)|en que (?:te|le) (?:puedo )?ayud[a-z]+|what (?:can|may|could|shall) i (?:get|bring|do)|what (?:would|will|do) you (?:like|have|want)"
    r"|what'll it be)(?![a-z'])|何に(?:なさ|いた|し)"
)


def asks_for(reply: str) -> str:
    """What the character's ``reply`` ends by asking, for a "no" in the next line to answer."""
    questions = [sentence for sentence in split_sentences(straighten(reply)) if is_question(sentence)]
    if not questions:
        return NOTHING
    folded = fold(questions[-1])
    last = folded if CJK.search(folded) is not None else flat(folded)
    if _ASKS_FOR_A_KIND.search(last) is not None:
        return KIND if _ASKS_FOR_MORE.search(last) is not None or re.search(r"^[ ¿,]*(?:y )?(?:para|de) ", last) is not None else ELSE
    if _ASKS_IF_ALL.search(last) is not None:
        return ALL
    return MORE if _ASKS_FOR_MORE.search(last) is not None else NOTHING if _ASKS_WHAT.search(last) is not None else ELSE
