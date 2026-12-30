# SPDX-License-Identifier: Apache-2.0
"""What a character says of its own figure in words alone.

"I can do $15,000. That's what they go for", of cars that top out at $14,200.
"$1,595 a month, and that's lower than your current rent", of a rent of
$1,450. Every figure in those lines is a true one and both of them are false,
with nothing in the sentence to compare by its number: the range is "they",
and the rent in force "what you pay now".

``reading.py`` judges the claims that name the range ("within the range",
"below the market"). This reads the ones that point at it, the ones that say
what others do ("other dealers ask more"), and the ones about what is paid
today. A claim is judged only where it is plain whose figure it is about: the
character's own, said right before it or meant by "this one", "we're" and
"you'd be paying". Asked, denied or hung on an "if", it claims nothing.

Pure text in, the first false claim out. ``engine.py`` asks.
"""
from __future__ import annotations

from typing import Callable, List, Optional, Sequence, Tuple

from . import patterns as re
from .amounts import Amount
from .text import split_sentences

Span = Tuple[float, float]

#: Words that give the range, so that "that", "those" and "them" may point at it.
_NAMES_OTHERS = re.compile(
    r"\b(?:market|comps?|comparables?|similar|range|others|listings?|average|typical(?:ly)?|(?:other|most)\s+(?:dealers|sellers|cars|civics|units|places|apartments|buildings))\b",
    re.IGNORECASE,
)
_ENDS = r"(?=\s*(?:[.,;:!?…—–]|-\s|$)|\s+(?:and|but|so|which|though|for|with|at|on|given|considering|because|since|right|already)\b)"
_THEM = r"(?:those|them|these|that)(?:\s+(?:numbers|prices|figures|ones|listings|rents|others))?"
_MUCH = r"(?:(?:a\s+lot|a\s+bit|a\s+little|much|even|way|far|quite\s+a\s+bit|slightly|well|significantly|considerably|still|always)\s+)*"
#: Those the figure is held against, where they are what the sentence is about: "other dealers", "most of these".
_OTHERS = (
    r"(?:others|(?:any|every)(?:one|body)\s+else|(?:(?:the\s+)?(?:other|most(?:\s+other)?)|similar|comparable)\s+(?:used\s+)?(?:dealers|dealerships|sellers|landlords|buildings|places|lots|properties"
    r"|civics|hondas|cars|vehicles|units|apartments|ones|listings)(?:\s+(?:like\s+(?:this|it|these)(?:\s+one)?|around\s+here|nearby|in\s+(?:the|this)\s+[a-z]+))?"
    r"|(?:most|many|all|the\s+rest)\s+of\s+(?:them|these|those|the\s+(?:others|comps))|(?:the\s+)?(?:comps|comparables))"
)
_THEY_DO = r"(?:(?:'d|'ll|'re|'s)|\s+(?:are|is|will|would|do|usually|typically|generally|all|actually|often|only|really|just|be|probably|always))*"
_ASK = r"(?:sell(?:ing)?|go(?:ing)?|rent(?:ing)?|cost(?:ing)?|charg(?:e|ing)|ask(?:ing)?|want(?:ing)?|list(?:ed|ing)?|run(?:ning)?|fetch(?:ing)?|pric(?:ed|ing)|get(?:ting)?|pay(?:ing)?)"

WITHIN, TOP, BELOW, ABOVE = "within", "top", "below", "above"
#: "Others go for more", "for less": what is said of them puts the figure below them, or above.
_OTHERS_MORE, _OTHERS_LESS, _NONE_CHEAPER = "others more", "others less", "none cheaper"

#: Claims that point at a range named before them.
_POINTING: Sequence[Tuple[str, "re.Pattern[str]"]] = tuple(
    (what, re.compile(words + _ENDS, re.IGNORECASE)) for what, words in (
        (TOP, r"\b(?:at|near|toward|towards)\s+the\s+(?:very\s+)?(?:top|high(?:er)?\s+end|top\s+end|upper\s+end)(?:\s+of\s+(?:it|" + _THEM + r"))?"),
        (WITHIN, r"\b(?:in|at|near|around)\s+the\s+(?:very\s+)?middle(?:\s+of\s+(?:it|" + _THEM + r"))?"),
        (WITHIN, r"\bright\s+in\s+there|\bright\s+(?:up\s+)?there\s+with\s+(?:the\s+others|" + _THEM + r")"),
        (WITHIN, r"\bin\s+line(?:\s+with\s+" + _THEM + r")?|\bwithin\s+" + _THEM + r"|\bright\s+around\s+" + _THEM),
        (BELOW, r"\b(?:below|under|less\s+than|lower\s+than|cheaper\s+than)\s+" + _THEM),
        (ABOVE, r"\b(?:above|over|more\s+than|higher\s+than)\s+" + _THEM),
    )
)
#: Claims that say by themselves what others go for.
_TELLING: Sequence[Tuple[str, "re.Pattern[str]"]] = tuple(
    (what, re.compile(words, re.IGNORECASE)) for what, words in (
        # "That's what they go for", "that's what everyone's getting for these"
        (WITHIN, r"\b(?:what|where)\s+(?:these|they|those|everyone|everybody|others|(?:the\s+)?(?:other\s+)?(?:dealers|sellers|landlords))" + _THEY_DO + r"\s+" + _ASK
         + r"\b(?:\s+(?:for|at|to))?(?:\s+(?:these|them|one|it|this))?" + _ENDS),
        (WITHIN, r"\bpriced\s+(?:right\s+)?(?:to|at)\s+(?:the\s+)?market\b"),
        (WITHIN, r"\b(?:the\s+)?(?:market|comps|comparables)" + _THEY_DO + r"\s+(?:backs?|supports?|agrees?\s+with)\s+(?:me|us)\b"),
        (WITHIN, r"(?<=\bthat's )(?:about|pretty|right|roughly|just)\s+average\b(?!\s+(?:miles|mileage|condition|wear))"),
        (WITHIN, r"\b(?:in|within|inside)\s+(?:your\s+range|(?:what|the\s+(?:numbers|prices|figures|listings)|those\s+(?:numbers|prices|figures|listings))\s+you(?:'ve|\s+have)?\s+(?:just\s+)?(?:found|brought|shown|showed|seen|saw|quoted|cited|gave|given|mentioned))\b"),
        # "Less than most of them"
        (BELOW, r"\b(?:less|lower|cheaper)\s+than\s+(?:most|many|the\s+rest)(?:\s+of\s+(?:them|these|those|the\s+others))?" + _ENDS + r"|\b(?:below|under)\s+(?:most|many)\s+of\s+(?:them|these|those|the\s+others)\b"),
        # "You'd pay more anywhere else", "other dealers ask more"
        (_OTHERS_MORE, r"\byou(?:'d|'ll|\s+would|\s+will)\s+(?:(?:probably|likely|definitely|certainly|always|easily|only)\s+)*(?:pay|be\s+paying|spend)\s+" + _MUCH
         + r"more\s+(?:anywhere|elsewhere|somewhere|everywhere|across\s+town|at\s+(?:any|another|the\s+other)|down\s+the|for\s+(?:one|another))\b"),
        (_OTHERS_MORE, r"\b" + _OTHERS + _THEY_DO + r"\s+" + _ASK + r"\s+(?:(?:for|at|you|it\s+for|them\s+for)\s+)?" + _MUCH + r"(?:more|higher)\b(?!\s+(?:than|miles|mileage|money\s+down|[a-z]+\s+than))"),
        (_OTHERS_LESS, r"\b" + _OTHERS + _THEY_DO + r"\s+" + _ASK + r"\s+(?:(?:for|at|you|it\s+for|them\s+for)\s+)?" + _MUCH + r"(?:less|lower|cheaper)\b(?!\s+(?:than|miles|mileage))"),
        # "The comps are higher than that"
        (_OTHERS_MORE, r"\b" + _OTHERS + r"(?:'re|\s+(?:are|come\s+in|run|sit|land|start))\s+(?:(?:all|usually|typically|generally|mostly)\s+)*" + _MUCH + r"(?:higher|pricier|more\s+expensive|above|over)(?:\s+(?:than\s+)?(?:that|this|mine|it))?" + _ENDS),
        (_OTHERS_LESS, r"\b" + _OTHERS + r"(?:'re|\s+(?:are|come\s+in|run|sit|land|start))\s+(?:(?:all|usually|typically|generally|mostly)\s+)*" + _MUCH + r"(?:lower|cheaper|less\s+expensive|below|under)(?:\s+(?:than\s+)?(?:that|this|mine|it))?" + _ENDS),
        (_NONE_CHEAPER, r"\byou\s+(?:won't|will\s+not|can't|cannot|wouldn't|couldn't)\s+(?:find|get|see|beat)\s+(?:(?:it|one|this|this\s+one|another(?:\s+one)?|anything|them)\s+(?:for\s+)?(?:less|cheaper|lower)"
         r"|a\s+(?:better|lower|cheaper)\s+(?:price|deal|number|offer|rent|rate))\s+(?:anywhere|elsewhere|somewhere\s+else|at\s+(?:any|another)|around\s+here|in\s+(?:town|the\s+area))\b"),
    )
)
#: "We're priced below the comps", "you'd be paying less than market": said of the character's figure by who says it.
_SPEAKING = re.compile(
    r"\b(?:(?:i'm|i\s+am|we're|we\s+are|(?:i|we)\s+price(?:\s+(?:it|this|these|them|ours))?)|you(?:'d|'ll|\s+would|\s+will)\s+(?:be\s+)?(?:pay(?:ing)?|get(?:ting)?\s+(?:it|this(?:\s+one)?|her)))\s+"
    r"(?:(?:still|well|right|actually|already|just|now|priced|way|far|a\s+bit|a\s+little|sitting|coming\s+in|at)\s+)*"
    r"(?:(?P<below>below|under|less\s+than|lower\s+than|cheaper\s+than)|(?P<above>above|over|more\s+than|higher\s+than)|(?P<within>at|within|inside|in\s+line\s+with))\s+"
    r"(?:the\s+|current\s+|fair\s+)*(?:market(?:\s+(?:value|price|rate|rent)s?)?|comps?|comparables?|(?:market\s+)?range|average|going\s+rate|others|what\s+(?:they|others|comparable\s+[a-z]+|similar\s+[a-z]+|(?:other\s+)?(?:dealers|sellers))\b)\b"
    r"(?!\s+(?:on|for|in)\s+(?:miles|mileage|wear))",
    re.IGNORECASE,
)

#: What is paid today: "your current rent", "what you pay now", "you're paying now".
_NOW = r"(?:now|today|currently|right\s+now|at\s+the\s+moment)"
_PAID_NOW = (
    r"(?:(?:your|the|our)\s+(?:current|present|existing)\s+(?:monthly\s+)?(?:rent|rate|pay|fee|lease|salary)|your\s+rent\s+" + _NOW + r"|today's\s+rent"
    r"|what\s+you(?:'re|\s+are)?\s+(?:already\s+)?pay(?:ing)?(?:\s+" + _NOW + r")?|you(?:'re|\s+are)?\s+(?:already\s+)?pay(?:ing)?\s+" + _NOW + r"|what\s+you\s+have\s+now)"
)
_AGAINST_NOW: Sequence[Tuple[str, "re.Pattern[str]"]] = tuple(
    (what, re.compile(words, re.IGNORECASE)) for what, words in (
        (BELOW, r"\b(?:(?:lower|less|cheaper)\s+than|below|under)\s+" + _PAID_NOW),
        (BELOW, r"\ba\s+(?:[a-z]+\s+)?(?:step\s+down|reduction|decrease|drop|cut|discount|savings?)\s+(?:from|in|on|off|of|compared\s+(?:to|with)|against)\s+(?:" + _PAID_NOW + r"|your\s+rent\b)"),
        (BELOW, r"\byour\s+rent\s+(?:(?:would|will|is|'s|actually|even)\s+)*(?:goes|go|going|comes|come|coming|drops|drop|dropping)\s+(?:down|lower)\b"),
        (BELOW, r"\byou(?:'d|'ll|\s+would|\s+will)\s+(?:(?:be\s+)?sav(?:e|ing)\b[^.?!;]*?\b(?:compared\s+(?:to|with)|over|from|against)\s+(?:" + _PAID_NOW + r"|" + _NOW + r")|(?:be\s+paying|pay)\s+(?:even\s+)?less\s+than\s+(?:" + _PAID_NOW + r"|you\s+(?:do|are)\b|"
         + _NOW + r"|before))"),
        (WITHIN, r"\b(?:the\s+)?same\s+as\s+" + _PAID_NOW + r"|(?:(?<=that's )|(?<=which is )|(?<=it's )|(?<=that's exactly )|(?<=that's just ))what\s+you(?:'re|\s+are)?\s+pay(?:ing)?\s+" + _NOW),
        (WITHIN, r"\bkeep(?:s|ing)?\s+your\s+rent\s+(?:exactly\s+|right\s+)?(?:the\s+same|where\s+it\s+is|as\s+it\s+is|unchanged|flat|level|steady)\b"),
        (WITHIN, r"\b(?:no|without\s+an?y?|without|zero)\s+(?:rent\s+|real\s+)?(?:increase|raise|hike)(?:\s+(?:at\s+all|whatsoever))?(?=\s*(?:[.,;!…—–]|-\s|$)|\s+for\s+you\b)"),
        (ABOVE, r"\b(?:(?:higher|more)\s+than|above|over)\s+" + _PAID_NOW),
    )
)
#: "A $50 increase", "$95 more than now": how far the figure is above what is paid today.
_RISES_AFTER = re.compile(
    r"\s*(?:(?:a|per|each)\s+month\s+|monthly\s+)?(?:(?:rent\s+)?(?:increase|raise|hike|bump|jump)\b(?!\s+(?:from|over|on)\s+(?:the\s+)?(?:last|first|original|opening))|(?:more|higher|extra|above|over)\s+(?:than\s+)?(?:"
    + _PAID_NOW + r"|" + _NOW + r"|you\s+(?:do|are)\b))",
    re.IGNORECASE,
)

#: The character's figure by another name than its number.
_OWN_BY_NAME = re.compile(
    r"\b(?:i'm|i\s+am|we're|we\s+are|this(?:\s+(?:one|car|civic|unit|apartment|place|price|number|figure|offer|rent))?(?:'s|\s+is)|(?:my|our)\s+(?:[a-z]+\s+)?(?:price|number|figure|offer|rent|rate)(?:'s|\s+is)|mine(?:'s|\s+is))\b",
    re.IGNORECASE,
)
_THAT_IS = re.compile(r"\b(?:that|which|it|this)(?:'s|\s+is|\s+(?:would|will)\s+be|'d\s+be|\s+(?:puts|keeps|leaves|makes|means|comes|falls|sits|lands|fits))\b|\b(?:so|with|and)\b|^\W*$", re.IGNORECASE)
#: What has to stand right before a claim that points: "is right at the top", "$15,000, right in the middle".
_IS_THERE = re.compile(
    r"(?:(?:'s|'m|'re|\bis|\bam|\bare|\bwas|\bbe|\bsits?|\bfalls?|\blands?|\bputs?\s+(?:us|me|it|this|you)|\bcomes?\s+in|\bstays?|\bkeeps?\s+(?:us|me|it))\s+|[,—–-]\s*|^\W*)"
    r"(?:(?:still|just|right|about|well|pretty\s+much|actually|really|already|only|even|exactly|comfortably|almost|basically|squarely|priced|a\s+(?:bit|little|touch|hair)|slightly)\s+)*$",
    re.IGNORECASE,
)
_NOT_CLAIMED = re.compile(
    r"\b(?:not|never|no|nowhere|hardly|barely|if|unless|whether|assuming|wish|used\s+to|last\s+(?:year|month|week|time)|you\s+(?:say|said|think|thought|mean|claim|want|wanted|asked|mentioned)"
    r"|you(?:'re|\s+are)\s+(?:saying|asking|hoping|looking))\b|n't\b",
    re.IGNORECASE,
)
_CLAUSE = re.compile(r"[,;:—–]|\s-\s|\b(?:but|and|though|although|so|because|since|which|while)\b", re.IGNORECASE)


#: What stands between the two ends of a range, and right after it where the claim is about the range.
_ONE_RANGE = re.compile(r"(?:\s+(?:a|per)\s+month)?\s*(?:to|and|through|up\s+to|[-–—])\s*", re.IGNORECASE)
_IS_NEXT = re.compile(r"(?:\s+(?:a|per)\s+month)?\s*(?:,\s*)?(?:(?:which\s+)?(?:is|are|was|were)|that's|that\s+is)\b", re.IGNORECASE)


def _same(a: float, b: float) -> bool:
    return abs(a - b) <= 0.005


def _holds(what: str, value: float, span: Span) -> bool:
    """Whether a claim about ``value`` is one the range bears out."""
    low, high = span
    inside = low - 0.005 <= value <= high + 0.005
    if what == WITHIN:
        return inside
    if what == TOP:
        return inside and value >= (low + high) / 2.0 - 0.005
    if what == ABOVE:
        return value > high + 0.005
    if what == BELOW:
        return value < low - 0.005
    if what == _OTHERS_MORE:
        return value < high - 0.005
    if what == _OTHERS_LESS:
        return value > low + 0.005
    return value <= low + 0.005  # none cheaper


#: How a claim about the range is put to the author of the reply.
_SAID = {
    WITHIN: "within what others go for", TOP: "at the top of what others go for", BELOW: "below what others go for", ABOVE: "above what others go for",
    _OTHERS_MORE: "less than what others go for", _OTHERS_LESS: "more than what others go for", _NONE_CHEAPER: "the lowest price there is",
}


def _about_own(
    text: str, figures: Sequence[Amount], at: int, start: int, lead: str, mine: Sequence[float], span: Optional[Span]
) -> bool:
    """Whether a claim at ``at``, after ``lead`` in its sentence, is about the character's own figure."""
    before = [a for a in figures if a.end <= at]
    # The two ends of the range, given as one: "$13,500 to $14,200".
    if span is not None:
        ends = [
            i for i in range(1, len(before))
            if _same(before[i - 1].value, span[0]) and _same(before[i].value, span[1])
            and _ONE_RANGE.fullmatch(text[before[i - 1].end:before[i].start])
            and not any(_same(value, span[1]) for value in mine)
        ]
        if ends and ends[-1] == len(before) - 1 and _IS_NEXT.match(text[before[-1].end:at]):
            return False  # "$13,500 to $14,200 is what they go for"
        skip = {i for end in ends for i in (end - 1, end)}
        before = [a for i, a in enumerate(before) if i not in skip]
    here = [a for a in before if a.start >= start]
    if here:
        last = here[-1]
        return any(_same(last.value, value) for value in mine) or _OWN_BY_NAME.search(text[last.end:at]) is not None
    if _OWN_BY_NAME.search(lead):
        return True
    if not _THAT_IS.search(lead):
        return False
    # "That's what they go for.": of the figure said last.
    return bool(before) and any(_same(before[-1].value, value) for value in mine)


def false_standing(
    text: str, figures: Sequence[Amount], *, own: Sequence[float], span: Optional[Span], paid_now: Optional[float],
    asked_from: Callable[[str], int],
) -> Optional[Tuple[str, float, str]]:
    """The first claim in ``text`` that is false of the character's own figure, or None.

    ``figures``: the prices ``text`` states. ``own``: the figure the reply
    ends on, and where it stood before while the new one is still unsaid.
    ``span``: the range of what others go for. ``paid_now``: what the player
    pays today. ``asked_from``: where the part of a sentence that is a
    question begins. Returns what the claim is held against ("others" or
    "now"), the figure, and what the text says of it.
    """
    start = cursor = 0
    mine = [float(value) for value in own]
    if not mine:
        return None
    for sentence in split_sentences(text):
        start, cursor = cursor, cursor + len(sentence)
        asked = asked_from(sentence)

        def claims(kinds: Sequence[Tuple[str, "re.Pattern[str]"]], sentence: str = sentence, asked: int = asked) -> List[Tuple[str, "re.Match[str]"]]:
            return [
                (what, found) for what, words in kinds for found in words.finditer(sentence)
                if found.start() < asked and not _NOT_CLAIMED.search(_CLAUSE.split(sentence[:found.start()])[-1])
            ]

        if span is not None:
            named = _NAMES_OTHERS.search(text, 0, start) is not None
            for what, found in claims(_POINTING):
                lead = sentence[:found.start()]
                if not (named or _NAMES_OTHERS.search(lead)) or not _IS_THERE.search(lead):
                    continue
                if _about_own(text, figures, start + found.start(), start, lead, mine, span) and not any(_holds(what, value, span) for value in mine):
                    return "others", mine[0], _SAID[what]
            for what, found in claims(_TELLING):
                lead = sentence[:found.start()]
                # What others ask is said of the character's figure whatever the sentence before it was about.
                alone = what in (_OTHERS_MORE, _OTHERS_LESS, _NONE_CHEAPER)
                if (alone or _about_own(text, figures, start + found.start(), start, lead, mine, span)) and not any(_holds(what, value, span) for value in mine):
                    return "others", mine[0], _SAID[what]
            for found in _SPEAKING.finditer(sentence):
                if found.start() >= asked or _NOT_CLAIMED.search(_CLAUSE.split(sentence[:found.start()])[-1]):
                    continue
                what = BELOW if found.group("below") else ABOVE if found.group("above") else WITHIN
                if not any(_holds(what, value, span) for value in mine):
                    return "others", mine[0], _SAID[what]
        if paid_now is not None:
            for what, found in claims(_AGAINST_NOW):
                lead = sentence[:found.start()]
                said = [a for a in figures if a.end <= start + found.start()]
                # "$1,450 is what you pay now". And of a figure said before: "$1,520 upstairs. It's still below our current rate."
                pointed = said and (said[-1].start >= start or _THAT_IS.search(lead))
                if pointed and not any(_same(said[-1].value, value) for value in mine) and not _OWN_BY_NAME.search(lead):
                    continue
                true = any(
                    value < paid_now - 0.005 if what == BELOW else value > paid_now + 0.005 if what == ABOVE else _same(value, paid_now)
                    for value in mine
                )
                if not true:
                    return "now", mine[0], {BELOW: "lower than", ABOVE: "higher than", WITHIN: "the same as"}[what]
    return None


#: The player moving their own figure: "you're willing to go a little lower", "you've come up", "you raised your offer".
_YOU_MOVE = re.compile(
    r"\byou(?:'re|\s+are|'ve|\s+have)?\s+(?:(?:already|just|now|even|still|actually|really|clearly|also|only)\s+)*(?:"
    r"(?:(?:willing|ready|prepared|able|open|happy)\s+to\s+)?(?:go(?:ing|ne)?|went|com(?:e|ing)|came|mov(?:e|ed|ing))\s+"
    r"(?:(?:a\s+(?:little|bit|touch|tad|hair)|even|much|slightly|somewhat|quite\s+a\s+bit)\s+)*(?P<word>lower|down|higher|up)\b(?!\s+(?:with|the\s+(?:road|street|hall)|here|there|against|for|and\s+(?:see|look))\b)"
    r"|(?:(?:willing|ready|prepared|able|open|happy)\s+to\s+)?(?P<verb>lower(?:ed|ing)?|reduc(?:e|ed|ing)|drop(?:ped|ping)?|cut(?:ting)?|rais(?:e|ed|ing)|bump(?:ed|ing)?(?:\s+up)?|increas(?:e|ed|ing)|upped)"
    r"\s+your\s+(?:offer|number|bid|price|figure|ask|fee|rate|quote)\b)",
    re.IGNORECASE,
)
#: The character moving its own: "I've come up to $14,600", from the one who sells. Not "we could go up to 18 months".
_I_MOVE = re.compile(
    r"\b(?:i|we)(?:'(?:ve|ll|d|m|re)|\s+(?:have|can|could|will|would|am|are|might))?\s+"
    r"(?:(?:already|just|now|even|still|actually|only|probably|maybe|also|(?:able|willing|ready|prepared|open|happy)\s+to)\s+)*"
    r"(?:go(?:ing|ne)?|went|com(?:e|ing)|came|mov(?:e|ed|ing))\s+(?:a\s+(?:little|bit)\s+)?(?P<word>lower|down|higher|up)\s+to\s+"
    r"(?=[$€£¥]?\s*(?P<sum>\d[\d,]*)(?![\d,]|\s*-?\s*(?:months?|years?|weeks?|days?|hours?|pages?|people|miles)\b))",
    re.IGNORECASE,
)
_DOWNWARD = re.compile(r"low|down|reduc|drop|cut", re.IGNORECASE)
_OPPOSITE = {
    "lower": "higher", "higher": "lower", "down": "up", "up": "down",
    "lowered": "raised", "lowering": "raising", "reduce": "raise", "reduced": "raised", "reducing": "raising",
    "drop": "raise", "dropped": "raised", "dropping": "raising", "cut": "raise", "cutting": "raising",
    "raise": "lower", "raised": "lowered", "raising": "lowering", "bump": "lower", "bumped": "lowered", "bumping": "lowering",
    "bump up": "lower", "bumped up": "lowered", "bumping up": "lowering", "increase": "lower", "increased": "lowered",
    "increasing": "lowering", "upped": "lowered",
}


def _moves_wrongly(
    text: str, moves: "re.Pattern[str]", went: int, asked_from: Callable[[str], int], first: str = "",
) -> Optional["re.Match[str]"]:
    """Where ``text`` has a side move the other way than it ``went``, in the words of ``moves``.

    ``first``: the figure it opened with, which it may have come to from either side ("we went up to $1,624 this year").
    """
    start = cursor = 0
    for sentence in split_sentences(text) if went else ():
        start, cursor = cursor, cursor + len(sentence)
        for found in moves.finditer(text, start, cursor):
            if found.start() - start >= asked_from(sentence) or _NOT_CLAIMED.search(_CLAUSE.split(text[start:found.start()])[-1]):
                continue
            said = -1 if _DOWNWARD.match(found.group("word") or found.group("verb")) else 1
            if said != went and not (first and found.group("sum").replace(",", "") == first):
                return found
    return None


def wrong_way(text: str, went: int, asked_from: Callable[[str], int]) -> str:
    """The words in which ``text`` has the player moving the way they did not, or "".

    "I can see you're willing to go a little lower", to a buyer who has just
    gone from $12,500 to $13,400. ``went``: 1 where the player's figure last
    rose, -1 where it fell.
    """
    found = _moves_wrongly(text, _YOU_MOVE, went, asked_from)
    return found.group(0) if found is not None else ""


def own_way_wrong(text: str, goes: int, asked_from: Callable[[str], int], first: str = "") -> str:
    """The words in which ``text`` has the character moving its own figure the way it never does, or "".

    "I've come up to $14,600", from somebody selling a car. ``goes``: -1 for
    one who can only come down, 1 for one who can only go up. ``first``: see ``_moves_wrongly``.
    """
    found = _moves_wrongly(text, _I_MOVE, goes, asked_from, first)
    return found.group(0).strip() if found is not None else ""


def the_right_way(sentence: str, went: int, goes: int, asked_from: Callable[[str], int], first: str = "") -> str:
    """``sentence`` with each side moving the way it did: "you're a little lower" is "you're a little higher"."""
    for moves, way, opened in ((_YOU_MOVE, went, ""), (_I_MOVE, goes, first)):
        found = _moves_wrongly(sentence.replace("\u2019", "'"), moves, way, asked_from, opened)
        if found is not None:
            group = "word" if found.group("word") else "verb"
            said = re.sub(r"\s+", " ", found.group(group).lower())
            sentence = sentence[: found.start(group)] + _OPPOSITE[said] + sentence[found.end(group):]
    return sentence


def false_rise(text: str, sums: Sequence[Amount], *, own: Sequence[float], paid_now: Optional[float]) -> Optional[Amount]:
    """The first of ``sums`` that ``text`` gives as how far a figure is above what is paid now, and that is not."""
    if paid_now is None:
        return None
    for amount in sums:
        if _RISES_AFTER.match(text, amount.end) and not any(_same(abs(value - paid_now), amount.value) for value in own):
            return amount
    return None
