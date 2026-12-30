# SPDX-License-Identifier: Apache-2.0
"""Prices the way speech-to-text writes them, put back the way they were said.

People say a price short: "thirteen eight" for 13,800. The speech engine does
not know that it is hearing a price, and writes "13/8", "13-8", "138",
"13,000-8", "14, too" or "38". Read as written, each of those is some other
figure: an offer of 13,800 would be taken for 13,000, or for 8,000 and turned
down as a joke. So a transcript is put right before anybody acts on it, and
the player, the rules and the model all see "13,800".

Only speech comes through here. A typed line stays the way it was typed.

It is done for a scenario with a negotiation, which says how big its figures
are (``scale``) and which figures are on the table. That settles what a short
form can stand for: in a talk about a 15,500 car "13/8" is 13,800, and nothing
is turned into a figure the two sides could not be talking about.

What else a form could be decides how much has to speak for a price before it
is changed. "13,000-8" is nothing but one. "12/5" can be a date and "10:30" a
time, "14, 2" the start of a list, and "138" a plain number: those are changed
only where the words around them are the words of a price. When in doubt the
words stay as they were heard, and the character asks.
"""
from __future__ import annotations

from typing import Callable, List, Match, Optional, Pattern, Tuple

from . import patterns as re
from .amounts import (
    _AFTER_COUNT, _AFTER_NON_PRICE, _AFTER_PERCENT, _NAMED_BEFORE, _PLACED_BEFORE, SCALE_HUNDREDS, SCALE_THOUSANDS,
    _relative, find_amounts, no_money,
)
from .model import Negotiation, ScenarioLogic
from .offering import puts_forward
from .reading import (
    _AUX_LEAD, _CAP_BEFORE, _CITE_BEFORE, _CONCLUDES, _LEADS, _MARKET_WORD, _OFFER_BEFORE, _REFUSE_BEFORE, _clause_before,
)

#: How far past the figures of the talk a figure can be and still belong to it.
_NEAR_BELOW, _NEAR_ABOVE = 0.7, 1.1

_START = r"(?<![\w.,/:$€£-])(?P<cur>[$€£]\s?)?"
#: Not in the middle of a longer number, a word or a date.
_STOP = r"(?![\w%°]|[.,/:-]\d)"
_THOUSAND = r"(?:,000|\s?(?:thousand|grand|k)\b)"

#: What each of these stands for when it is heard after the thousands.
_SOUNDS_LIKE = {
    "one": 1, "won": 1, "two": 2, "to": 2, "too": 2, "three": 3, "tree": 3, "four": 4, "for": 4, "fore": 4, "or": 4,
    "far": 4, "fall": 4, "five": 5, "six": 6, "sicks": 6, "sex": 6, "seven": 7, "eight": 8, "ate": 8, "eat": 8, "eats": 8, "nine": 9,
    "ones": 1, "twos": 2, "threes": 3, "fours": 4, "fives": 5, "sixes": 6, "sevens": 7, "eights": 8, "nines": 9,
}
_TEENS = {
    word: value for value, word in enumerate(
        "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), start=10
    )
}
_TIES = {word: value for value, word in enumerate("thirty forty fifty sixty seventy eighty ninety".split(), start=3)}
#: The price ends here, or goes on the way a price does.
_ENDS = r"\s*(?:$|[.,;:!?…—–])"
_ENDS_OR_GOES_ON = re.compile(
    rf"(?:{_ENDS}|\s+(?:and|but|if|then|cash|today|tonight|now|right\s+(?:now|here)|flat|is|was|that's|it\s+is|works?|would|out\s+the\s+door"
    r"|this\s+(?:morning|afternoon|evening|week)|tomorrow|do\s+(?:it|the\s+trick)|no\s+(?:more|less))\b)",
    re.IGNORECASE,
)
_ENDS_THERE = re.compile(rf"(?:{_ENDS}|\s+(?:and|is|that's|today|tonight|no\s+(?:more|less))\b)", re.IGNORECASE)
#: What can follow a number that is a price, and does not follow a count of things.
_PRICE_AFTER = re.compile(
    rf"(?:{_ENDS}|\s*-|\s+(?:and|or|but|if|then|to|up\s+to|cash|today|tonight|now|right\s+(?:now|here)|flat|even|total|tops|max(?:imum)?|all\s+in"
    r"|this\s+(?:morning|afternoon|evening|week)|it\s+is|fits?|sounds|altogether|in\s+(?:all|total)|all\s+(?:over|around)|(?:with|on)\s+me"
    r"|is|was|isn't|that's|it's|works?|would|sounds?|seems|out\s+the\s+door|with|plus|as|my|we|i|you|because|since|so"
    r"|do\s+(?:it|the\s+trick)|get\s+it\s+done|be\s+(?:okay|ok|fair|fine|enough|acceptable)|doable|possible|acceptable|workable|enough|fair|reasonable|in\s+cash"
    r"|including|included|before|after|firm|final|no\s+(?:more|less)|which|when|unless|instead|though|give\s+or\s+take|on\s+it"
    r"|okay|ok|please|here|around\s+(?:here|town)|in\s+(?:the|this)\s+area|locally|online|elsewhere|everywhere|these\s+days"
    r"|at\s+(?:the\s+)?most|on\s+the\s+table"
    r"|on\s+(?:the|an?|this|that)\s+(?:(?:\d+|six|twelve|eighteen|one|two)[-\s](?:month|year)\s+|new\s+|longer\s+)?(?:lease|renewal|contract|deal)"
    r"|for\s+(?:it|her|him|them|that|this|everything|both"
    r"|(?:the|these|those)\s+(?:(?:new|extra|additional|added|whole|entire|three|same)\s+)?(?:car|vehicle|truck|house|home|place"
    r"|unit|apartment|lease|job|role|position|whole|lot|thing|deal|contract|project|work|scope|pages|changes|year)))\b)",
    re.IGNORECASE,
)
#: "135 a month": a payment, where the talk is about the whole price.
_A_RATE = re.compile(
    r"\s*(?:/|(?:a|an|per|each|every)\s+)(?P<unit>month|week|day|hour|year)\b|\s+(?P<adverb>month|week|year|hour)ly\b",
    re.IGNORECASE,
)
_OF_THEM = re.compile(r"\s+of\s+(?:them|those|these|the|my|your|our)\b", re.IGNORECASE)
_RANGE_BEFORE = re.compile(r"\d\s*(?:to|and|or|-|–|(?:all\s+the\s+way\s+)?up\s+to)\s*$", re.IGNORECASE)
#: "The listing says 155": a price somebody else has put on it.
_SAYS_BEFORE = re.compile(
    r"\b(?:listing|ad|advert|sign|tag|sticker|website|site|page|paper|manager|boss|wife|husband|partner|dad|mom|brother|sister|friend)"
    r"\s+(?:says|said|shows|showed|has\s+it\s+at)\s*$",
    re.IGNORECASE,
)
#: "I'd buy it today for 138", "I'm at 138".
_FOR_BEFORE = re.compile(r"\b(?:for|at)\s*$", re.IGNORECASE)
#: "Would 143 work?", "is 152 doable?"
_ASKED_AFTER = re.compile(
    r"\s+(?:works?|be|do|sound|fly|fit|get|doable|possible|acceptable|workable|enough|fair|reasonable|okay|ok)\b", re.IGNORECASE
)
#: "They run from 151 to 155", "listed at 151 up to 155": the second of the two figures.
_FROM_BEFORE = re.compile(r"\b(?:from|(?:listed|going|priced|selling|sell|go|are)\s+(?:at|for))\s*$", re.IGNORECASE)
_UP_TO_AFTER = re.compile(r"\s*(?:to|and|-|–|up\s+to)\s*[$€£]?[1-9]\d\d?(?:th\s+[1-9])?(?![\w%°]|[.,/:-]\d)", re.IGNORECASE)
#: The talk is of a loan: "can you do 48?" is about its months.
_OF_A_LOAN = re.compile(r"\b(?:months?|monthly|financ\w+|loans?|installments?|payments?|terms?|apr)\b", re.IGNORECASE)
_LOAN_MONTHS = frozenset({36, 48, 60, 72, 84})
#: "How many miles to the gallon? 38?", "How old am I? 35.": the number answers that.
_ASKED_A_COUNT = re.compile(
    r"\b(?:how\s+(?:many(?!\s+times)|old|long|big|fast|tall|few|often|far(?!\s+(?:can|could|would|will|are|do)\s+(?:you|we|they)\b))"
    r"|what\s+(?:year|size|age|speed|exit)|mileage|mpg|gallon|highway|horsepower)\b"
    r"[^.!?]{0,60}\?\s*(?:(?:like|about|around|maybe|is\s+it|what)\b,?\s*){0,2}$",
    re.IGNORECASE,
)
#: "I can pay cash today, 135.": the price is all that is left of a sentence about paying it.
_OF_PAYING = re.compile(
    r"\b(?:cash|pay|paying|deal|offer|number|price|budget|middle|split|today|tonight|right\s+now|final)\b[^.!?]*,\s*$", re.IGNORECASE
)
_ALL_THAT_IS_LEFT = re.compile(r"\s*(?:$|[.!?;])")

#: "12-5", "13/8", "14 2", "12, 5"; "13,000-8", "12 thousand, 5"; "$13.5".
_PAIR = re.compile(
    rf"{_START}(?P<t>[1-9]\d)(?P<thousand>{_THOUSAND})?(?P<sep>\s*[-/,]\s*|\s+|\.)(?P<h>[1-9]){_STOP}", re.IGNORECASE
)
#: "13-250", "14.250", "12, 250", "14 750".
_WITH_HUNDREDS = re.compile(rf"{_START}(?P<t>[1-9]\d)(?P<sep>\s*[-/]\s*|,\s+|\s+|\.)(?P<rest>\d{{3}}){_STOP}")
#: "14,08", "12,008", "12,0008": "fourteen thousand eight".
_ZEROS = re.compile(rf"{_START}(?P<t>[1-9]\d),0{{1,3}}(?P<h>[1-9]){_STOP}")
#: "14, too", "12,000, too", "14 for", "14 won", "12,000-eat", "13,000ate", "12th or", "fifteen to".
_SOUNDED = re.compile(
    rf"{_START}(?P<t>[1-9]\d|{'|'.join(_TEENS)})(?P<thousand>{_THOUSAND}|th)?(?:\s*[-,]\s*|\s+|(?<=000))"
    rf"(?P<word>{'|'.join(sorted(_SOUNDS_LIKE, key=len, reverse=True))})\b",
    re.IGNORECASE,
)
#: "128-155", "1280-1340", "121-49": "from twelve eight to fifteen five".
_RANGE_RUN_TOGETHER = re.compile(
    rf"{_START}(?P<t>[1-9]\d)(?P<h>[1-9])0?\s?[-–]\s?(?:(?P<t2>[1-9]\d)(?P<h2>[1-9])0?|(?P<ty>[3-9])(?P<h3>[1-9])){_STOP}"
)
#: "15 to 50": "fifteen two fifty".
_TWO_FIFTY = re.compile(rf"{_START}(?P<t>[1-9]\d)\s+(?:to|too|two)\s+(?P<rest>25|50|75){_STOP}", re.IGNORECASE)
#: "$13.50".
_CENTS = re.compile(rf"(?<![\w.,/:-])(?P<cur>[$€£])\s?(?P<t>[1-9]\d)\.(?P<rest>\d\d?){_STOP}")
#: "138": "thirteen eight". "1380": the same, or "thirteen eighty".
_RUN_TOGETHER = re.compile(rf"{_START}(?P<t>[1-9]\d)(?P<h>[1-9])0?{_STOP}")
#: "38", "forty nine": "thirteen eight", "fourteen nine", with the "teen" heard as "ty".
_TEEN_AS_TY = re.compile(
    rf"{_START}(?:(?P<t>[3-9])(?P<h>\d)|(?P<ty>{'|'.join(_TIES)})[\s-](?P<unit>one|two|three|four|five|six|seven|eight|nine)){_STOP}",
    re.IGNORECASE,
)
_ON_ME_AFTER = re.compile(r"\s+(?:with|on)\s+me\b", re.IGNORECASE)
#: "Run from 13th 3 to 15th 3". Not "I can do the 13th, 3 works".
_AS_ORDINAL = re.compile(rf"(?<!the\s)(?<!on\s){_START}(?P<t>1[1-9])th\s+(?P<h>[1-9]){_STOP}", re.IGNORECASE)
#: "2.5,000", "13.5.000": "two and a half thousand".
_HALF_THOUSAND = re.compile(rf"{_START}(?P<t>[1-9]\d?)\.(?P<h>5)[.,]000{_STOP}")
#: "A grand in a half", "for grand and a half", "15 flood": what a word or two of it was.
_REWORDED = (
    # "Alright, my number is 13/4", "Fine, 15/3 it is", "14/1 cash", "13/8" with its "eight" cut off.
    (re.compile(r"\bI'll\s+write\s+my\s+numbers?(?:\s+(?:as|is))?(?=\s+[$€£]?\d)", re.IGNORECASE), "Alright, my number is"),
    (re.compile(r"^(\W*)find(?=\s+[$€£]?\d[^.!?]{0,20}\s+it\s+is\b)", re.IGNORECASE), r"\1Fine,"),
    (re.compile(r"(?<=\d)\s+cache\b", re.IGNORECASE), " cash"),
    (re.compile(r"\b([3-9])0[\s-]*n(?:ate|eight|ight)\b", re.IGNORECASE), r"\g<1>8"),
    # "Is 152 durable?", "is 135dubble": "doable". "Noma than 139": "no more than".
    (re.compile(r"(?<=\d)[\s-]*(?:durable|double|dubb?le|duable|dubable|duible)(?=\s*(?:$|[.?!]))", re.IGNORECASE), " doable"),
    (re.compile(r"\bno\s?mar?\s+than\b", re.IGNORECASE), "No more than"),
    # "Similar ones cell for 138", "I've got 148 and cash with me", "with 13 and a half do it".
    (re.compile(r"\bcell(?=\s+for\s+[$€£]?\d)", re.IGNORECASE), "sell"),
    (re.compile(r"(?<=\d)\s+and\s+cash(?=\s+(?:with|on)\s+me\b)", re.IGNORECASE), " in cash"),
    (re.compile(r"\bwith(?=\s+[$€£]?\d[^.!?]{0,24}?\s+(?:do\s+it|works?|get\s+it\s+done)\s*(?:$|[.?!]))"), "would"),
    # "With the manager sign off on 12-4."
    (re.compile(r"^(\W*)with(?=\s+(?:the\s+|your\s+)?(?:manage(?:r|rs|s)|owners?|ownership|boss|bank)\s+(?:sign|take|accept|go|approve|agree|do)\b)", re.IGNORECASE), r"\1Would"),
    (re.compile(r"\b(grand|thousand|1[0-9])\s+in\s+a\s+half\b", re.IGNORECASE), r"\1 and a half"),
    (re.compile(r"\bfor(?=\s+grand\b)", re.IGNORECASE), "for a"),
    (re.compile(rf"\b(1[0-9])\s+flood(?={_ENDS}|\s+(?:cash|and|today)\b)", re.IGNORECASE), r"\1 flat"),
)
#: What "fourteen" comes out as now and then, before what only follows a number:
#: "farting 250", "fart in sex", "Voting 95", "fighting too", and worse. It is
#: the one number that does, and it would stand there as the player's own words.
_FOURTEEN = (
    re.compile(
        r"(?<!\ba\s)(?<!\ban\s)(?<!\bone\s)(?<!\bthe\s)(?<!\bthis\s)(?<!\bthat\s)(?<!\banother\s)(?<!\bmore\s)"
        r"(?:\bf[*u]\w*k(?:ing|in)|\bfart(?:ing|\s+in|een)|\bfat(?:ting|ty\s+in|t?een)|\bfawt(?:een|ing?)|\bv[oa]t(?:ing?|een)|\bfighting|\bfort(?:in|ing)"
        r"|(?:(?<=^)|(?<=[.,!?]\s))(?:thought|bought)\s+in)"
        rf"(?=\s+(?:(?:grand|thousand|hundred|k|even|flat)\b|(?:\d{{1,3}}|sex)(?![\w%]|[.,:/-]\d){_PRICE_AFTER.pattern}|(?:to|too|two|for|four)\s*(?:$|[.,!?]|do\s+it\b|and\b)))",
        re.IGNORECASE,
    ), "14",
)
#: "Can we meet a 12 grand?", "I'm a 12 even", "I met 14 and a half": an "at" that was not caught.
_SHORT_PRICE = r"(?=\s+[$€£]?[1-9]\d(?:,\d{3}\b|[-/]\d|\s?(?:thousand|grand|k|even|flat|and\s+a\s+(?:half|quarter))\b))"
_NO_AT = (
    (re.compile(rf"\b(meet|settle|land|i'm|i\s+am)\s+a{_SHORT_PRICE}", re.IGNORECASE), r"\1 at"),
    (re.compile(rf"\bI\s+met{_SHORT_PRICE}"), "I'm at"),
)

#: "1500 and 40", "$1,500 and $20", "150040": "fifteen hundred and forty".
_AND_THE_REST = re.compile(
    rf"{_START}(?P<t>[1-9]\d?),?(?P<h>\d)00(?:\s+and\s+[$€£]?|\s?)(?P<u>[1-9]\d){_STOP}", re.IGNORECASE
)
#: "50-90", "$50.90", "5090", "50 and 90": "fifteen ninety", with the "teen" heard as "ty".
_TEEN_AS_TY_PAIR = re.compile(
    rf"{_START}(?P<t>[3-9])(?:,?0|0(?:\s*[-/,.]\s*|\s+(?:and\s+)?))(?P<u>[1-9]\d){_STOP}", re.IGNORECASE
)
#: "$5.90": the same, with the "teen" lost.
_TEEN_LOST = re.compile(rf"(?<![\w.,/:-])(?P<cur>[$€£])\s?(?P<t>[3-9])\.(?P<u>[1-9]\d){_STOP}")
#: "30200", "30-200": "thirty-two hundred".
_TENS_AND_HUNDREDS = re.compile(rf"{_START}(?P<t>[2-9])0(?:\s*[-/,]\s*|\s+)?(?P<h>[1-9])00{_STOP}")
#: "I need to grand for it", "the work is too grand".
_TO_GRAND = re.compile(rf"\b(?:to|too)(?=\s+grand{_PRICE_AFTER.pattern})", re.IGNORECASE)
#: "15-20", "15/20", "15 20", "$15.20", "15:20": "fifteen twenty".
_TWO_PAIRS = re.compile(rf"{_START}(?P<t>[1-9]\d)(?P<sep>\s*[-/,:]\s*|\s+|\.)(?P<u>\d\d){_STOP}")


def heard_figures(text: str, logic: Optional[ScenarioLogic]) -> str:
    """``text``, a transcript of speech, with the prices in it written in full.

    Nothing changes for a scenario without a negotiation, or one that does
    not say how big its figures are.
    """
    neg = logic.negotiation if logic is not None else None
    if neg is None or neg.unit in ("percent", "number") or not text:
        return text
    if neg.scale == SCALE_THOUSANDS:
        steps = _THOUSANDS_STEPS
        rewordings = _REWORDED + _NO_AT
        if _on_the_table(14500, neg):
            rewordings = (_FOURTEEN, *rewordings)
    elif neg.scale == SCALE_HUNDREDS:
        steps = _HUNDREDS_STEPS
        rewordings = _REWORDED
        if _on_the_table(2000, neg):
            rewordings += ((_TO_GRAND, "two"),)
        if _on_the_table(1450, neg):
            rewordings = (_FOURTEEN, *rewordings)
    else:
        return text
    for pattern, put in rewordings:
        text = pattern.sub(put, text)
    for pattern, read in steps:
        text = _rewritten(text, pattern, read, neg)
    return _in_full(text, neg)


def _rewritten(text: str, pattern: Pattern[str], read: "_Reader", neg: Negotiation) -> str:
    """``text`` with one kind of short form written out, but for the times, dates and phone numbers in it."""
    elsewhere = no_money(text, neg.scale, spoken=True)

    def put(match: Match[str]) -> str:
        if any(match.start() < end and start < match.end() for start, end in elsewhere):
            return match.group(0)
        return read(match, neg) or match.group(0)

    return pattern.sub(put, text)


def _write(value: float) -> str:
    return f"{int(round(value)):,}"


def _table(neg: Negotiation) -> Tuple[float, float]:
    """The lowest and the highest figure that belong in this talk."""
    figures: List[float] = [neg.opening, *neg.ladder, *(neg.span or ())]
    figures += [value for value in (neg.lowball, neg.target, neg.limit, neg.percent_of) if value is not None]
    if neg.final is not None:
        figures.append(neg.final.value)
    figures = [value for value in figures if value > 0]
    low, high = neg.check_range
    return max(low, _NEAR_BELOW * min(figures)), min(high, _NEAR_ABOVE * max(figures))


def _on_the_table(value: float, neg: Negotiation) -> bool:
    low, high = _table(neg)
    return low <= value <= high


def _fits(value: float, neg: Negotiation) -> bool:
    low, high = neg.check_range
    return low <= value <= high


def _counts(text: str, start: int, end: int) -> bool:
    """Whether the number counts or names something: "14, 2 tires", "12, 5 of them", "13-5 percent", "unit 12-30"."""
    after = text[end:end + 32]
    return bool(
        _AFTER_NON_PRICE.match(after) or _AFTER_COUNT.match(after) or _AFTER_PERCENT.match(after)
        or _OF_THEM.match(after) or _NAMED_BEFORE.search(text[:start]) or _PLACED_BEFORE.search(text[:start])
    )


def _goes_on(text: str, start: int, end: int, neg: Negotiation) -> bool:
    """Whether what follows is what follows a price: "14, 2 and I'll sign", and not "14, 2 keys"."""
    if _counts(text, start, end):
        return False
    after = text[end:end + 48]
    rate = _A_RATE.match(after)
    if rate is not None:
        # "1,590 a month" is the rent itself; "135 a month" is no price for a car.
        if neg.unit != f"usd_per_{(rate.group('unit') or rate.group('adverb')).lower()}":
            return False
        after = after[rate.end():]
    return bool(_PRICE_AFTER.match(after))


def _said_as_price(text: str, start: int, end: int, neg: Negotiation) -> bool:
    """Whether the words around a plain number make it a price.

    "I'll give you 138", "they sell for 138 to 142", "155 is too much", and
    not "it has 138 horsepower", "138 people" or "knock off 125".
    """
    if not _goes_on(text, start, end, neg):
        return False
    before, after = _clause_before(text, start, 0), text[end:end + 40]
    lately = text[max(0, start - 100):start]
    if _relative(before, after) or _ASKED_A_COUNT.search(lately):
        return False
    if _ALL_THAT_IS_LEFT.match(after) and _OF_PAYING.search(lately):
        return True
    ahead = _UP_TO_AFTER.match(after) if _FROM_BEFORE.search(before) else None
    if ahead is not None and _goes_on(text, start, end + ahead.end(), neg):
        return True
    rate = _A_RATE.match(after)
    if _AUX_LEAD.match(before) and _ASKED_AFTER.match(after[rate.end():] if rate is not None else after):
        return True
    return bool(
        _LEADS.match(before) or _RANGE_BEFORE.search(before) or _SAYS_BEFORE.search(before) or _FOR_BEFORE.search(before)
        or any(cue.search(before) for cue in (_OFFER_BEFORE, _CAP_BEFORE, _REFUSE_BEFORE, _CITE_BEFORE, _CONCLUDES))
        or puts_forward(before, text[end:], paying=neg.sign < 0, of_others=bool(_MARKET_WORD.search(text)))
    )


def _at(match: Match[str]) -> Tuple[str, int, int]:
    return match.string, match.start(), match.end()


def _pair(match: Match[str], neg: Negotiation) -> Optional[str]:
    thousands, hundreds = int(match.group("t")), int(match.group("h"))
    sep = match.group("sep").strip()
    value = thousands * 1000 + hundreds * 100
    if not _fits(value, neg) or _counts(*_at(match)):
        return None
    joined = sep in ("-", "/")
    if match.group("thousand"):
        said = joined or _goes_on(*_at(match), neg)  # "13,000-8", and "13,000, 8" but not "13,000, 2 keys"
    elif joined and thousands > 12:
        said = True  # no month and no hour: "13/8" and "13-8" are nothing else
    elif joined:
        said = _goes_on(*_at(match), neg)
    elif sep == "." and match.group("cur"):
        said = _goes_on(*_at(match), neg)
    else:
        said = _said_as_price(*_at(match), neg)  # "13 8", "13, 8", "13.8"
    return _write(value) if said else None


def _with_hundreds(match: Match[str], neg: Negotiation) -> Optional[str]:
    value = int(match.group("t")) * 1000 + int(match.group("rest"))
    # "12/122" is not a price anybody says.
    if not _fits(value, neg) or (value % 10 and value % 25) or _counts(*_at(match)):
        return None
    joined = match.group("sep").strip() in ("-", "/")
    return _write(value) if joined or _said_as_price(*_at(match), neg) else None


def _zeros(match: Match[str], neg: Negotiation) -> Optional[str]:
    value = int(match.group("t")) * 1000 + int(match.group("h")) * 100
    return _write(value) if _fits(value, neg) and not _counts(*_at(match)) else None


def _as_ordinal(match: Match[str], neg: Negotiation) -> Optional[str]:
    value = int(match.group("t")) * 1000 + int(match.group("h")) * 100
    return _write(value) if _on_the_table(value, neg) and _said_as_price(*_at(match), neg) else None


def _half_thousand(match: Match[str], neg: Negotiation) -> Optional[str]:
    value = int(match.group("t")) * 1000 + 500
    return _write(value) if _fits(value, neg) and not _counts(*_at(match)) else None


def _sounded(match: Match[str], neg: Negotiation) -> Optional[str]:
    word, after = match.group("word").lower(), match.string[match.end():match.end() + 32]
    hung = (match.group("thousand") or "").lower()
    # "14 for cash" is said as well; "14 for." is not.
    if not (_ENDS_THERE if word in ("for", "or") else _ENDS_OR_GOES_ON).match(after):
        return None
    # "Fourteen, or…" is somebody thinking aloud; "12th or" is "twelve four".
    if (hung == "th" and word not in ("or", "fall", "far")) or (word == "or" and hung != "th"):
        return None
    thousands = match.group("t").lower()
    value = (_TEENS.get(thousands) or int(thousands)) * 1000 + _SOUNDS_LIKE[word] * 100
    if not _on_the_table(value, neg):
        return None
    return _write(value) if hung or _said_as_price(*_at(match), neg) else None


def _two_fifty(match: Match[str], neg: Negotiation) -> Optional[str]:
    value = int(match.group("t")) * 1000 + 200 + int(match.group("rest"))
    # "15 to 50" is no range of prices here; "50" would be one far off the table.
    other = int(match.group("rest")) * 1000
    if not _on_the_table(value, neg) or _on_the_table(other, neg):
        return None
    return _write(value) if _said_as_price(*_at(match), neg) else None


def _cents(match: Match[str], neg: Negotiation) -> Optional[str]:
    unit = 1000 if neg.scale == SCALE_THOUSANDS else 100
    rest = match.group("rest")
    value = float(f"{match.group('t')}.{rest}") * unit
    if not _on_the_table(value, neg):
        return None
    # "$15.3" is no sum of dollars and cents, "$15.30" is.
    said = _goes_on(*_at(match), neg) if len(rest) == 1 else _said_as_price(*_at(match), neg)
    return _write(value) if said else None


def _run_together(match: Match[str], neg: Negotiation) -> Optional[str]:
    value = int(match.group("t")) * 1000 + int(match.group("h")) * 100
    if _fits(float(re.sub(r"\D", "", match.group(0))), neg) or not _on_the_table(value, neg):
        return None
    return _write(value) if _said_as_price(*_at(match), neg) else None


def _range_run_together(match: Match[str], neg: Negotiation) -> Optional[str]:
    low = int(match.group("t")) * 1000 + int(match.group("h")) * 100
    if match.group("ty"):
        high = (10 + int(match.group("ty"))) * 1000 + int(match.group("h3")) * 100
    else:
        high = int(match.group("t2")) * 1000 + int(match.group("h2")) * 100
    if not (low < high and _on_the_table(low, neg) and _on_the_table(high, neg)):
        return None
    return f"{_write(low)} to {_write(high)}" if _said_as_price(*_at(match), neg) else None


def _teen_as_ty(match: Match[str], neg: Negotiation) -> Optional[str]:
    if match.group("ty"):
        tens, unit = _TIES[match.group("ty").lower()], _SOUNDS_LIKE[match.group("unit").lower()]
    else:
        tens, unit = int(match.group("t")), int(match.group("h"))
    digits = tens * 10 + unit
    value = (10 + tens) * 1000 + unit * 100
    if _on_the_table(digits * 1000, neg) or not _on_the_table(value, neg):
        return None
    if digits in _LOAN_MONTHS and _OF_A_LOAN.search(match.string):
        return None
    if re.match(r"-[a-z]", match.string[match.end():match.end() + 2], re.IGNORECASE):
        return None  # "30-nate": more was said than is written
    if _ON_ME_AFTER.match(match.string, match.end()):
        return None  # "I have 38 on me" can be $38 as well
    return _write(value) if _said_as_price(*_at(match), neg) else None


def _and_the_rest(match: Match[str], neg: Negotiation) -> Optional[str]:
    value = int(match.group("t") + match.group("h")) * 100 + int(match.group("u"))
    return _write(value) if _on_the_table(value, neg) and _goes_on(*_at(match), neg) else None


def _tens_and_hundreds(match: Match[str], neg: Negotiation) -> Optional[str]:
    value = int(match.group("t") + match.group("h")) * 100
    as_written = float(re.sub(r"\D", "", match.group(0)))
    if _fits(as_written, neg) or not _on_the_table(value, neg):
        return None
    return _write(value) if _said_as_price(*_at(match), neg) else None


def _teen_as_ty_pair(match: Match[str], neg: Negotiation) -> Optional[str]:
    tens, rest = int(match.group("t")), int(match.group("u"))
    value = (10 + tens) * 100 + rest
    if _on_the_table(tens * 1000 + rest, neg) or not _on_the_table(value, neg):
        return None
    if (tens, rest) == (5, 50) and not _A_RATE.match(match.string[match.end():]):
        return None  # "let's go 50-50"
    return _write(value) if _said_as_price(*_at(match), neg) else None


def _two_pairs(match: Match[str], neg: Negotiation) -> Optional[str]:
    first, rest = int(match.group("t")), int(match.group("u"))
    sep = match.group("sep").strip()
    value = first * 100 + rest
    if not _on_the_table(value, neg) or (first, rest) == (50, 50) or _counts(*_at(match)):
        return None
    return _write(value) if (_goes_on if sep == "/" else _said_as_price)(*_at(match), neg) else None


def _in_full(text: str, neg: Negotiation) -> str:
    """The short prices left in ``text``, in digits, written in full: "14 even", "14 five hundred"."""
    for amount in reversed(find_amounts(text, neg.scale)):
        if (
            amount.short and _fits(amount.value, neg) and re.search(r"\d", text[amount.start:amount.end])
            and _said_as_price(text, amount.start, amount.end, neg)
        ):
            text = text[:amount.start] + _write(amount.value) + text[amount.end:]
    return text


_Reader = Callable[[Match[str], Negotiation], Optional[str]]
_Step = Tuple[Pattern[str], _Reader]
_THOUSANDS_STEPS: Tuple[_Step, ...] = (
    (_HALF_THOUSAND, _half_thousand), (_AS_ORDINAL, _as_ordinal), (_CENTS, _cents), (_ZEROS, _zeros), (_RANGE_RUN_TOGETHER, _range_run_together), (_WITH_HUNDREDS, _with_hundreds),
    (_PAIR, _pair), (_TWO_FIFTY, _two_fifty), (_SOUNDED, _sounded), (_RUN_TOGETHER, _run_together), (_TEEN_AS_TY, _teen_as_ty),
)
_HUNDREDS_STEPS: Tuple[_Step, ...] = (
    (_HALF_THOUSAND, _half_thousand), (_CENTS, _cents), (_AND_THE_REST, _and_the_rest), (_TENS_AND_HUNDREDS, _tens_and_hundreds),
    (_TEEN_AS_TY_PAIR, _teen_as_ty_pair), (_TEEN_LOST, _teen_as_ty_pair), (_TWO_PAIRS, _two_pairs),
)
