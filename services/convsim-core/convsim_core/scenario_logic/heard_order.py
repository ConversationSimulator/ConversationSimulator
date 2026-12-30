# SPDX-License-Identifier: Apache-2.0
"""Orders in Spanish the way speech-to-text writes them, put back the way they were said.

"Quita la tostada" and "quítala tostada" are one sound, and the speech engine
writes the second. "Zumo" is "sumo" in most of the Spanish-speaking world,
"un té" comes back as "un T", "cruasanes" as "croazanes", and a question loses
its marks. Read as written, the toast stays on the bill, the tea never gets
there, and nothing was asked. So a transcript is put right before anybody acts
on it, and the player, the rules and the model all see what was said.

Only speech comes through here, in a conversation in Spanish whose scenario
keeps a bill (``heard.py`` does the same for the prices of a negotiation). A
typed line stays the way it was typed. What is rewritten could not be
anything else in front of a counter; whatever could be stays as it was heard,
and the character asks.
"""
from __future__ import annotations

from typing import Collection, FrozenSet, Match, Optional

from . import patterns as re
from .model import Order, ScenarioLogic
from .text import fold, split_sentences

_NUMBERS = r"(?:dos|tres|cuatro|cinco|seis)"

#: What says that the word before it was a greeting.
_GREETED = (
    r"(?=[^\w?]*(?:(?:buen[oa]s|muy\s+buenas|qu[eé]\s+tal|rosa|una?|otr[oa]|quer[ií]a|quiero|quisiera|querr[ií]a|puedo|podr[ií]as?|puedes?"
    r"|ponme|póngame|tienes?|tienen|ten[eé]is|hay|cu[aá]nto|d[oó]nde)\b|me\s+(?:pon|tra|d[aá]|sirv|prepar|cobr|pued|podr|gustar|apetec)))"
)

#: Each is one word or two that the speech engine hears for another.
_REWORDED = tuple(
    (re.compile(pattern, re.IGNORECASE), put) for pattern, put in (
        # The "h" of "hola" is silent, and the speech engine writes a sound it did not hear: "vola", "cola", "sola".
        # Some of those are words. They are a greeting when another follows, or an order does.
        (r"^\W*\w?ola\s?(?:qu?[eéi]|k[eéi])t?\s?t(?:a[lou]?)\b[.,?!]*", "Hola, ¿qué tal?"),
        (r"^([^\w¿]*)(?:[bgjtvw]?[oó]l[aá]|solá)(?=[^\w?]*$)", r"\1hola"),
        (r"^([^\w¿]*¡)col[aá](?=!\W*$)", r"\1hola"),
        (rf"^([^\w¿]*)(?:[bcdgjlstvw]?[oó]l[aá]|d[oó]lar){_GREETED}", r"\1hola"),
        (r"^(\W*)o la(?=\W+(?:rosa|buen[oa]s|quer[ií]a\s+una?)\b)", r"\1hola"),
        # What is ordered. "A lo sumo" is "at most".
        (r"(?<!\blo )(?<!\byo )\bsumo(s?)\b", r"zumo\1"),
        (r"\b[zs]umbo(?=\s+(?:de|natural)\b)", "zumo"),
        (r"\bcr(?:oa|ua|oi|ui|uoa)(?:[sz]{1,2}|ch)[aá]n(?=es\b)", "cruasan"),
        (r"\bcr(?:oa|ua|oi|ui|uoa)(?:[sz]{1,2}|ch)[aá]n\b", "cruasán"),
        (r"\b(un|otro|el|del|(?:vaso|taza) de)\s+t\b(?![.'’]\w)", r"\1 té"),
        (rf"\b({_NUMBERS})\s+t(?:['’]?s)?\b(?![.'’]\w)", r"\1 tés"),
        (r"\bt(?=\s+(?:con|sin|verde|negro|rojo)\b)", "té"),
        (r"\bte\s?[bv]erde\b", "té verde"),
        (r"\btenegros?\b", "té negro"),
        (r"\bt[eé]con?(?=\s?(?:lim[oó]n|leche)\b)", "té con"),
        (r"\bcon(?=(?:tomate|leche|lim[oó]n|az[uú]car|hielo|cebolla)\b)", "con "),
        (r"\bsin(?=(?:leche|az[uú]car|hielo|cebolla|lactosa)\b)", "sin "),
        (r"\b(?:cotado|cortador|cortao)\b", "cortado"),
        (r"\bmagda\s+(?=lenas?\b)", "magda"),
        (r"\buna?\s+a?politana\b", "una napolitana"),
        (r"\bpin(?:cio|txo|xo|so|che)(s?)(?=\s+de\s+tortilla\b)", r"pincho\1"),
        (r"\btustada(s?)\b", r"tostada\1"),
        (r"\bun\s+a(?=(?:tostada|magdalena|napolitana|tarta)\b)", "una "),
        (r"\btarda(?=\s+de\s+queso\b)", "tarta"),
        (rf"\b({_NUMBERS})\s+caf[eé]\s+es\b", r"\1 cafés"),
        (r"\b((?:lo\s+de|como)\s+siempre),?\s+(?=(?:una?|dos|tres)\s)", r"\1: "),
        (r"\b(amig[ao]|hij[ao]|madre|padre|herman[ao]|mujer|marido|novi[ao])\s+a\s+(?=una?\s)", r"\1 "),
        # How it is asked for.
        (r"\bp(?:om|[oó]nam)e\b", "ponme"),
        (r"\bp(?:[uú]n|[aá]l|[aá]n|[uú]l|on)game?\b", "póngame"),
        (r"\b(?:quero|quiro|cuero|cuiero)\b(?=\s+(?:una?|dos|tres|cuatro|otr[oa]|pagar|pedir|tomar|probar|desayunar|comer|beber)\b)", "quiero"),
        (r"\b(?:quisiero|quiciera|quisera|quisierra|kisiera)\b", "quisiera"),
        (r"\bqu[ei]\s+(?:ser[aá](?=\s+una?\s)|siera\b)", "quisiera"),
        (r"^(\W*)en\s?caf[eé]\b", r"\1un café"),
        (r"\bapet[eé]\s?s[eé]\b", "apetece"),
        (r"\bque\s+r[ií]a(?=\s+(?:una?|dos)\s)", "querría"),
        (r"\bcambiam(?=\s+(?:el|las?|los)\b)", "cámbiame"),
        (r"\bquitam(?=\s+(?:el|las?|los)\b)", "quítame"),
        (r"\bcobra\s+me\b", "cóbrame"),
        (r"\bm[aá]s\s+de\s+espacio\b", "más despacio"),
        (r"\binefectivo\b", "en efectivo"),
        (r"^(\W*)ay(?=\s+(?:algo|alg[uú]n|alguna)\b)", r"\1hay"),
        (r"\btar[gj][ei]ta\b", "tarjeta"),
        (r"(,?)\s+que\s?run(a?)(?=\s?(?:t[eé]z?|caf[eé]|cortado|zumo|cruas[aá]n|tostada|magdalena|tarta|pincho)\b)\s?", r", quiero un\2 "),
        (r"(?<=\bquiero\sun\s)tez?\b", "té"),
        (r"\bm[ei]\s?tr(?:[aá]is|ay|ai|á)(?=\s)", "me traes"),
        # "Me llamo Alex. ¿Y tú?"
        (r"(\b(?:me\s+llamo|soy|estoy|bien|encantad[oa])\b[^.?!¿]{0,40}?)[,.]?\s+[ye]\s?(?:2|ii|t[uú])\s*[.?!]*$", r"\1. ¿Y tú?"),
    )
)
#: "Quítala tostada", "tráemela cuenta": an order to do something with the, and what comes after "the".
_VERBS = {
    fold(verb): verb for verb in (
        "quita", "quítame", "cancela", "cancélame", "saca", "elimina", "borra", "cambia", "cámbiame", "trae", "tráeme",
        "tráigame", "pon", "ponme", "póngame", "da", "dame", "deme", "cobra", "cóbrame", "sirve", "sírveme",
    )
}
_WITH_THE = re.compile(rf"\b({'|'.join(sorted(_VERBS, key=len, reverse=True))})(las?|los)$")
_WORD = re.compile(r"[^\W\d_]+")
_LETTER = re.compile(r"[^\W\d_]")
_GLUED = ("una", "un", "otra", "otro", "dos", "las", "los", "el", "la")

#: What can stand before a question in the same sentence.
_LEADS_IN = (
    r"^\W*(?:(?:hola|perdon[ae]|perd[oó]n|disculp[ae]|oye|oiga|mira|gracias|no(?:\s+(?:entiendo|comprendo))?|s[ií]|vale|bueno|pues|ok|okay|muy\s+bien|perfecto"
    r"|buenos\s+d[ií]as|buenas(?:\s+(?:tardes|noches))?|y|entonces|rosa|por\s+favor|ah|eh|a\s+ver)\b[,.!…]?\s*)*"
)
#: What a counter can bring that is not on the menu.
_BRINGS = r"cuenta|carta|men[uú]|agua|vasos?|servilletas?|az[uú]car|hielo|sal|cuchar(?:as?|illas?)|tenedor|recibo|ticket|factura|cambio"
_CAN_DO = (
    r"(?:pagar|pedir|tomar|probar|sentarme|ver|usar|repetir(?:lo|melo|me)?|hablar|traerme|ponerme|decirme|darme|explicarme|ayudarme|cobrarme)"
)


def heard_order(text: str, logic: Optional[ScenarioLogic], language: Optional[str]) -> str:
    """``text``, a transcript of speech in ``language``, with a spoken order written the way it was said.

    Nothing changes for a scenario that keeps no bill, or in another language.
    """
    order = logic.order if logic is not None else None
    if order is None or not text or not (language or "").strip().lower().startswith("es"):
        return text
    for pattern, put in _REWORDED:
        text = pattern.sub(lambda match, put=put: _in_the_same_case(match, match.expand(put)), text)
    menu = _first_words(order)
    text = _apart(text, menu)
    asks = _asks(menu)
    return "".join(_with_its_marks(sentence, asks) for sentence in split_sentences(text))


def _in_the_same_case(match: Match[str], put: str) -> str:
    """"Pome un cortado" → "Ponme un cortado", "¡Cola!" → "¡Hola!"."""
    was, now = _LETTER.search(match.group(0)), _LETTER.search(put)
    if was is None or now is None or not was.group().isupper():
        return put
    return put[:now.start()] + now.group().upper() + put[now.end():]


def _first_words(order: Order) -> FrozenSet[str]:
    """The words the names on the menu begin with, folded, one of them and more: "cafe", "cafes", "tostada"."""
    out = set()
    for item in order.items:
        for name in (item.label, *item.phrases):
            first = fold(name).split()[0]
            if first not in _GLUED and first not in ("quiero", "quisiera"):
                out.update((first, first + ("s" if first[-1] in "aeiou" else "es")))
    return frozenset(out)


def _apart(text: str, menu: Collection[str]) -> str:
    """``text`` with the words that were run together taken apart: "uncortado", "quítala tostada"."""
    words = list(_WORD.finditer(text))
    for index in range(len(words) - 1, -1, -1):
        word = words[index]
        folded = fold(word.group(0))
        follows = fold(words[index + 1].group(0)) if index + 1 < len(words) else ""
        put = ""
        runs_on = follows and text[word.end():words[index + 1].start()].isspace()
        with_the = _WITH_THE.search(folded) if runs_on and (follows in menu or follows == "cuenta") else None
        if with_the is not None:
            put = f"{_VERBS[with_the.group(1)]} {with_the.group(2)}"
        elif folded not in menu:
            for article in _GLUED:
                rest = folded[len(article):]
                # "Un latte" is a coffee, and no "la té".
                if folded.startswith(article) and (rest in menu or (article, rest) == ("la", "cuenta")) and (rest != "te" or article == "un"):
                    put = f"{word.group(0)[:len(article)]} {word.group(0)[len(article):].lower()}"
                    break
        if put:
            if word.group(0)[0].isupper():
                put = put[0].upper() + put[1:]
            text = text[:word.start()] + put + text[word.end():]
    return text


def _asks(menu: Collection[str]) -> "re.Pattern[str]":
    """How a question to somebody behind a counter begins, when nothing else begins that way.

    "Me pones un cortado" asks for one; "me pones nervioso" does not.
    """
    of_the_menu = "|".join(sorted(menu, key=len, reverse=True)).replace("cafe", "caf[eé]").replace("cruasan", "cruas[aá]n")
    asks_me = (
        rf"(?:pones?|traes?|das?|sirves?|preparas?)(?=[^.,;]{{0,24}}\b(?:{of_the_menu}|{_BRINGS})\b)"
        r"|cobras?(?!\s+(?:de\s+m[aá]s|demasiado|mucho|muy))|(?:puedes?|podr[ií]as?)(?=\s+\w+r\b)"
        r"|(?:recomiendas?|aconsejas?)(?=\s*(?:[.,!]|$|(?:algo|alg[uú]n|alguna|una?)\b))"
        r"|dices?(?=\s+(?:cu[aá]nto|d[oó]nde|cu[aá]l|c[oó]mo|qu[eé]\s+(?:es|hay|lleva)|tu\s+nombre|la\s+(?:hora|clave|contrase[nñ]a))\b)"
    )
    return re.compile(
        rf"(?P<lead>{_LEADS_IN})(?P<asks>"
        r"cu[aá]nt[oa]s?\s+(?:es|son|cuestan?|valen?|salen?|ser[ií]an?|te\s+debo|le\s+debo|os\s+debo|debo|tarda)"
        r"|qu[eé]\s+(?:me\s+(?:recomiendas?|aconsejas?|sugieres?)|recomiendas?|es\s+(?:una?|el|la|eso|esto)|son\s+(?:los|las|unos|unas)"
        r"|tienes?|tienen|ten[eé]is|hay|llevan?|significa|quiere\s+decir|tal|(?:te|le)\s+debo|hora\s+es)"
        r"|(?:a|de)\s+qu[eé]\s+(?:hora|es|son|tienes?|tienen|hay)"
        r"|cu[aá]l(?:es)?\s+(?:es|son|(?:me\s+)?recomiendas?|prefieres?)"
        r"|d[oó]nde\s+(?:est[aá]n?|hay|puedo)|cu[aá]ndo\s+(?:abren|cierran|abr[ií]s|cerr[aá]is)"
        r"|c[oó]mo\s+(?:se\s+(?:dice|llama|pronuncia|hace)|est[aá]s?|te\s+llamas)|por\s+qué"
        r"|(?:tienes?|tienen|ten[eé]is)(?=\s+(?!raz[oó]n|que|much[oa]s?|buen[oa]?|suerte|toda)\w)(?![^.]*\bmuy\b)"
        rf"|hay\s+(?:algo(?!\s+que\s+no\b)|alg[uú]n|alguna|churros|leche|az[uú]car|agua|wifi|{of_the_menu})(?!\s+en\s+(?:la|el|mi)\b)"
        rf"|(?:puedo|podr[ií]a|puedes?|podr[ií]as)\s+{_CAN_DO}|est[aá]n?\s+reci[eé]n"
        rf"|me\s+(?:{asks_me})|(?:eres|es\s+usted)\s+de|te\s+gustan?|hablas"
        rf"|(?:el|la|los|las)\s+(?:{of_the_menu})\b[^.,;]{{0,24}}?\s+llevan?(?!\s+much)"
        r"|y\s+(?:tú|usted)\s*$)(?![^\W\d_])",
        re.IGNORECASE,
    )


def _with_its_marks(sentence: str, asks: "re.Pattern[str]") -> str:
    """The sentence, with the marks of the question it begins as: "Cuánto es." → "¿Cuánto es?"."""
    if "?" in sentence or "¿" in sentence:
        return sentence
    match = asks.match(sentence)
    if match is None:
        return sentence
    start, body = match.start("asks"), sentence.rstrip()
    ends = sentence[len(body):]
    return f"{sentence[:start]}¿{body[start:].rstrip('.…!')}?{ends}"
