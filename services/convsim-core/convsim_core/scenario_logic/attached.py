# SPDX-License-Identifier: Apache-2.0
"""What a line attaches to the figure it names.

A deal is one figure and nothing else. "I'll give you 14,200 subject to
inspection", "14,200 and you fix the brakes", "throw in the mats and I'll pay
14,200" and "I'd need 500 for the blog page" all say a figure the character
would take, and none of them offers that figure alone: closed on, the deal
would leave out what the player asked for with it.

There is no end to what somebody can attach to a price, so nothing here looks
for it in the words after a figure. What is known is the short list of words
that attach nothing ("cash", "today", "for the car", "and I'll sign now",
"because the tires are worn"), and anything else is taken for something more.
Wrongly, that costs the player one line: the character asks whether that is
the figure with nothing else attached. The other mistake ends the
conversation on a deal nobody made.

What stands before a figure, and in the sentences around it, is mostly the
player making their case ("the comps top out at 14,200, so I'll give you
that"), and is read the other way round: a statement is let through, and a
condition, a demand or an order ("fix the brakes and", "I want the mats too")
is not.

Pure text in, yes or no out. ``reading.py`` asks.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Callable, Optional, Tuple

from . import patterns as re
from .spelling import in_either_spelling
from .text import fold, is_question, straighten

#: What a condition is hung on, wherever it stands.
_HANGS = re.compile(
    r"\b(?:if(?!\s+you\s+ask\s+me\b)|unless|until|till|once|when(?:ever)?|as\s+soon\s+as|(?:as|so)\s+long\s+as|provided|providing"
    r"|assuming|suppos(?:e|ing)|subject\s+to|pending|contingent|conditional|depend(?:s|ing|ent)?"
    r"|on\s+(?:the\s+|one\s+|a\s+)?condition|(?:with|on)\s+the\s+understanding|only\s+(?:if|when|with|for|on)"
    r"|in\s+(?:exchange|return)|except|however|though|although"
    r"|after(?!\s+(?:all|looking|seeing|checking|reading|doing|talking|driving|hearing|thinking|comparing|shopping"
    r"|launch|the\s+launch)\b)"
    r"|before(?!\s+(?:launch|(?:the|your)\s+launch)\b))\b",
    re.IGNORECASE,
)
#: What a listener is told to do: "you fix the brakes", "throw in the mats".
_DOING = (
    r"(?:throw|toss|fix|replace|repair|include|add|cover|swap|change|fill|detail|install|deliver|waive|paint|guarantee"
    r"|warranty|upgrade|clean|pay|give|put|get|take|handle|do|send|bring|let|keep|leave|finish|ship|promise|provide|supply"
    r"|hold|drop|knock|lower|cut|freeze|extend|remove|make|have|refund|credit|cap|lock|write|draft|design|edit|host|push|move"
    r"|skip|shorten|proof|approve|sort|look\s+after|manage|arrange|service|wash|tow|register|transfer|buy|order|hire|find)"
)
_OF_YOU = re.compile(
    r"\b(?:you|y'all|ya)(?:'ll|'d|'re|'ve(?=\s+(?:got\s+to|gotta)\b))?"
    r"(?:\s+(?:will|would|could|can|should|must|have\s+to|need\s+to|got\s+to|gotta|just|also|guys|both|then|going\s+to"
    r"|gonna|to|still|at\s+least|please|do))*\s+" + _DOING + r"\b(?!\s+(?:a\s+(?:nice|good|great|fair|lovely|beautiful)\b"
    r"|(?:me|us)\s+(?:nuts|crazy)|it\s+(?:look|sound)))",
    re.IGNORECASE,
)
#: An order at the head of a clause. Not "take it or leave it", "let's",
#: "get back to me", "make up your mind".
_ORDERS = re.compile(
    r"^(?:(?:please|just|and|then|so|also|maybe)\s+)*"
    r"(?:throw|toss|fix|replace|repair|include|add|cover|swap|fill|detail|install|deliver|waive|paint|guarantee|upgrade|clean"
    r"|write|draft|host|push|move\s+(?:the|my|our)|extend|skip|drop\s+(?:the|my|our)"
    r"|knock|freeze|refund|pay\s+(?:the|for|my)|give\s+(?:me|us)(?!\s+a\s+(?:call|minute|second|moment|pen|hand|yes)\b)"
    r"|get\s+(?:me|us|the|it|rid)|put\s+(?:in|on|new|some|the)|change\s+(?:the|out)|make\s+sure|do\s+the|have\s+(?:the|it|them|someone)"
    r"|take\s+care|see\s+(?:to|that)|bring\s+(?:the|it)|send\s+(?:the|me|us)|keep\s+the|leave\s+the|let\s+(?:me|us)\s+(?:keep|have|use))\b",
    re.IGNORECASE,
)
#: What the speaker wants on top. "I want to buy it", "I need to know today"
#: and "I like the car" want nothing more.
_AND_NO_MORE = (
    r"(?=\s*(?:$|[.,;:!?—–-]|(?:today|tonight|now|right\s+now|done|badly|bad|so|and|but|because|gone|over|settled|off"
    r"|this\s+(?:week|month|year|morning|afternoon|evening)|for\s+(?:my|work|the\s+kids))\b))"
)
_WANTS_MORE = re.compile(
    r"\b(?:i|we)(?:'d|'ll|'m|'re|\s+am|\s+are|\s+would|\s+will|\s+do|\s+still|\s+also|\s+really|\s+just|\s+only|\s+going\s+to|\s+gonna)*"
    r"(?:\s+(?:want|need|expect|require|insist\s+on|get|keep|must\s+have|have\s+to\s+have)"
    r"|(?<='d)\s+(?:like|love|prefer)|(?<=would)\s+(?:like|love|prefer))\s+"
    r"(?!to\s+(?!have\b|get\s+(?!this\b|it\b|the\s+deal\b|home\b|going\b|started\b|out\b|back\b)|include\b|add\b|see\s+the\b)"
    r"|(?:it|(?:this|that|the)(?:\s+(?:car|place|apartment|unit|job|work|truck|project|deal))?|your\s+(?:business|answer|help)"
    r"|a\s+(?:car|deal|yes|decision|good\s+deal|fair\s+deal|place|home))\b" + _AND_NO_MORE + r")",
    re.IGNORECASE,
)
#: Words that speak of something that comes with the price.
_COMES_WITH_IT = re.compile(
    r"\b(?:(?:throw|toss)(?:s|ing|n|ed)?\s+(?:it\s+)?in|includ(?:e|es|ed|ing)(?!\s+(?:tax|taxes)\s+and\s+out)"
    r"|(?:come|comes|coming|came)\s+with(?!\s+(?:cash|a\s+check))|on\s+the\s+house|for\s+free|free\s+of\s+charge"
    r"|free\s+(?!today\b|now\b|time\b|to\b|this\b|on\b|and\b)\w+|(?:at\s+)?no\s+(?:extra|additional)\s+(?:charge|cost)|warrant(?:y|ies)|guarantee[ds]?"
    r"|trade[\s-]?in|on\s+(?:you|your\s+(?:dime|end|tab))|at\s+your\s+(?:expense|cost)|as\s+well|too(?=\s*(?:$|[,.;!]))"
    r"|on\s+top|(?:is|are|'s)\s+(?:extra|separate|additional|excluded|not\s+included)|gets?\s+(?:\w+ed|done|cut|redone|rebuilt|written))\b",
    re.IGNORECASE,
)

#: A statement has a subject at its head...
_SUBJECTS = frozenset(
    "i i'm i've i'd we we're we've we'd the it it's its that that's this there there's they they're they've he she he's "
    "she's my our your these those all every everyone everybody everything some most both others other another similar "
    "comparable comparables comps comp listings prices cars civics kbb kelley edmunds carvana carmax carfax zillow blue "
    "market you you're you've nobody none no what a an one".split()
)
#: ...and a verb in it: "the tires are worn", and not "the tires".
_VERB = re.compile(
    r"\b(?:is|isn't|are|aren't|was|wasn't|were|weren't|be|been|am|has|hasn't|have|haven't|had|do|don't|does|doesn't|did|didn't"
    r"|can|can't|could|couldn't|will|won't|would|wouldn't|says?|said|knows?|knew|thinks?|thought|likes?|loves?|wants?|needs?"
    r"|sees?|saw|seen|looks?|checks?|found|done|got|goes|go|went|comes?|came|sells?|sold|lists?|tops?|runs?|ran|costs?|shows?"
    r"|drove|drives?|rides?|feels?|felt|works?|makes?|made|reads?|heard|spoke|told|paid|pays?|rents?|lives?|stands?|means?"
    r"|takes?|took|figures?|asks?|seems?|sounds?|hates?|matters?|bothers?|burns?|leaks?|smells?|happens?|helps?|calls?|talks?"
    r"|trust|believe|imagine|try|\w+ed)\b|'(?:s|re|ve|m|d|ll)\b",
    re.IGNORECASE,
)
#: Words a clause opens with that say nothing themselves.
_OPENERS = re.compile(
    r"^(?:\W*(?:well|so|then|and|but|oh|ah|ok|okay|alright|all\s+right|right|look|listen|see|hey|honestly|frankly|really"
    r"|actually|you\s+know\s+what|you\s+know|i\s+mean|now|yes|yeah|yep|yup|sure|fine|no(?=\s*[,;.!?])|anyway|basically|realistically"
    r"|personally|obviously|clearly|again|still|plus|also|because|cause|sorry|great|good|cool|perfect|thanks|thank\s+you"
    r"|fair\s+enough|if\s+you\s+ask\s+me|to\s+be\s+(?:fair|honest|clear)|like\s+i\s+said|as\s+i\s+said|sir|ma'?am"
    r"|man|buddy|my\s+friend|tell\s+you\s+what|i'll\s+tell\s+you\s+what|here's\s+the\s+(?:thing|deal)|um+|uh+)\b)*\W*",
    re.IGNORECASE,
)
_REASON = re.compile(
    r"(?:because|'?cause|cuz|since|given|giving\s+the|considering|based\s+on|seeing(?:\s+(?:as|that|how))?|due\s+to|knowing"
    r"|as\s+(?:the|it|it's|they|there|you|i|this|that)|in\s+light\s+of|after\s+(?:looking|seeing|checking|reading|doing"
    r"|talking|driving|hearing|thinking|comparing|shopping)|for\s+(?:its|the)\s+(?:age|mileage|miles|condition|year))\b",
    re.IGNORECASE,
)
#: Where one clause ends and the next begins. The comma in "14,200" ends nothing.
_CLAUSES = re.compile(r"([,;:—–](?!\d)|\s-\s|\b(?:so|therefore|then|and|but)\b)", re.IGNORECASE)
_CLAUSE_END = re.compile(r"[,;:.!?—–](?!\d)")
_THEREFORE = frozenset({"so", "therefore"})


#: Something the speaker says they can do without: "I don't need the warranty".
_DOES_WITHOUT = re.compile(
    r"^\W*(?:and\s+|but\s+)?(?:i|we)\s+(?:don't|do\s+not|won't|will\s+not|didn't|never)\s+(?:(?:even|really|actually)\s+)?"
    r"(?:need|want|have|require|expect|use|care\s+(?:about|for))\s+(?!it\b|this\b|that\b|the\s+(?:car|place|apartment)\b)"
    r"(?:(?!with\b|without\b|if\b|unless\b|until\b|but\b|and\b)[\w'-]+\s*){1,4}\W*$",
    re.IGNORECASE,
)


def _statement(clause: str) -> bool:
    """Whether ``clause`` says how something is, and asks for nothing: "the tires are worn"."""
    if _DOES_WITHOUT.match(clause):
        return True
    words = clause.split()
    if not words or _HANGS.search(clause) or _asks_on(clause) or _SAID_OF_IT.match(clause) or _JUST_THAT.match(clause):
        return False
    first = words[0].strip("\"'(").lower()
    named = words[0][:1].isupper() and not _ORDERS.match(clause)
    return (first in _SUBJECTS or named or first[:1].isdigit() or first[:1] == "$") and _VERB.search(clause) is not None


def _asks_on(text: str) -> bool:
    """Whether ``text`` asks for something on top, whoever it says is to do it."""
    return bool(
        _OF_YOU.search(text) or _WANTS_MORE.search(text) or _COMES_WITH_IT.search(text) or _ORDERS.match(text)
    )


#: What the words of an offer can hang from: "the least" (I can take), "all" (I can do).
_OF_THE_OFFER = re.compile(
    r"(?:(?:the|my|our)\s+)?(?:(?:very|absolute|only)\s+)*(?:most|least|best|highest|lowest|max(?:imum)?|minimum|price|number|figure|rent|rate"
    r"|fee|offer|deal|all|what|anything|everything|ones?)(?:\s+(?:that|which))?|as\s+(?:high|low|far)\s+as",
    re.IGNORECASE,
)


#: "I can't go higher", "I'm not paying a penny more". Not "I'm not paying the doc fee".
_NO_FURTHER = re.compile(
    r"(?:i|we)(?:"
    r"(?:'m|\s+am)?\s*(?:\s+not|\s+can't|\s+cannot|\s+can\s+not|\s+won't|\s+will\s+not|\s+couldn't|\s+wouldn't|\s+don't)\s+(?:be\s+)?"
    r"(?:(?:able|willing|going)\s+to\s+)?(?:\w+\s+){1,3}?(?:any\s+|a\s+(?:penny|cent|dollar)\s+)?"
    r"(?:higher|lower|more|less|further|farther|better|above|below|over|under|past|beyond)\b"
    r"|(?:'m|\s+am)?\s*(?:\s+not|\s+can't|\s+cannot|\s+won't)\s+(?:going\s+to\s+)?(?:budge|budging|move|moving)\b)",
    re.IGNORECASE,
)
#: What people say of themselves next to an offer, and ask for nothing by it.
_OF_THEMSELVES = re.compile(
    r"(?:i|we)(?:"
    r"\s+(?:(?:just|really|honestly|already|still|also|even|only|both)\s+)*(?:think|mean|know|knew|believe|feel|guess|figure|reckon|swear"
    r"|promise|hope|like|love|saw|see|looked|checked|did|read|found|heard|talked|spoke|was|were|had|drove|shopped|compared|came|brought"
    r"|live|work|understand|appreciate|respect|agree|trust|said|told|asked)\b"
    r"|(?:'ve|\s+have)\s+(?:(?:just|really|already|also|even|never)\s+)*(?:\w+ed|been|seen|done|read|found|heard|told|said)\b"
    r"|(?:'m|\s+am|'re|\s+are)\s+(?:(?:just|really|honestly|dead|being|very|pretty|quite|not|already|still)\s+)*(?:serious|ready|sure"
    r"|kidding|joking|bluffing|playing|done|out|in|telling|honest|fair|reasonable|straight|firm|looking|here|happy|sorry|tired|good|fine"
    r"|set|budging|moving)\b(?!\s+(?:for|with|to\s+(?:get|have))\b))",
    re.IGNORECASE,
)
_OF_THE_FIGURE = re.compile(
    r"(?:(?:that|it|this)(?:'s|\s+is)|(?:you|they|we\s+both|everyone|everybody)\s+(?:both\s+)?(?:know|knows|see|say|says|agree|heard))\b", re.IGNORECASE
)
_FIRST_PERSON = re.compile(r"(?:i|we)(?:\b|')", re.IGNORECASE)


def _said_beside(clause: str, joined: bool) -> bool:
    """Whether a clause that goes on from the figure only says how something is.

    One that is ``joined`` to it ("14,200 and the brakes are fixed", "and I
    can have a cat") belongs to the offer, unless it is about the figure or
    the speaker's mind ("and that's fair", "and I mean it"). So does what the
    speaker says they do, have or get.
    """
    if not _statement(clause):
        return False
    if _DOES_WITHOUT.match(clause) or _OF_THEMSELVES.match(clause) or _NO_FURTHER.match(clause):
        return True
    return _OF_THE_FIGURE.match(clause) is not None if joined else _FIRST_PERSON.match(clause) is None


def comes_free(lead: str, known: Optional["re.Pattern[str]"] = None) -> bool:
    """Whether ``lead``, what a sentence says before its offer, attaches nothing to it.

    "The comps top out at 14,200, so", "Look, I've done my research and",
    "given the tires,". Not "once my loan clears", "fix the brakes and",
    "with a warranty,", "I want new mats and". ``known`` names what the
    character's own offer comes with: "with an 18-month lease,".
    """
    parts = _CLAUSES.split(lead)
    for index in range(0, len(parts), 2):
        clause = _OPENERS.sub("", parts[index], count=1).strip()
        clause = clause.strip(" \t\"'()")
        if not clause:
            continue
        if _NAME.fullmatch(clause) or _OF_THE_OFFER.fullmatch(clause) or (known is not None and known.fullmatch(clause)):
            continue  # "Ray, I'll give you", "the least I can take is"
        if _HANGS.search(clause) or _OF_YOU.search(clause):
            return False
        if _REASON.match(clause):
            continue
        joiners = {part.strip().lower() for part in parts[index + 1::2][:3]}
        if joiners & _THEREFORE and _VERB.search(clause):
            # "It needs new tires, so": the reason for the figure.
            continue
        if not _statement(clause):
            return False
    return True


# ---------------------------------------------------------------------------
# What may follow a figure and add nothing to it
# ---------------------------------------------------------------------------

#: What the figure buys, all of it.
_WHOLE = re.compile(
    r"for\s+(?:"
    # "For two pages" may be some of them; "for the two new pages" are the ones there are.
    r"(?:all\s+(?:(?:the|this|that|your|those|these|my|of\s+the)\s+)?|(?:the|this|that|your|those|these|my)\s+)"
    r"(?:(?:all|whole|entire|full|extra|additional|new|added|other|more|remaining|two|three|four|five|2|3|4|5)\s+)*"
    r"(?:car|truck|van|vehicle|thing|place|unit|apartment|flat|room|work|job|project|pages|scope|additions?|extras?|lot|package"
    r"|change\s+order|two|three|four|five|2|3|4|5)"
    r"|(?:(?:all|whole|entire|full|extra|additional|new|added|other|more|remaining)\s+)*"
    r"(?:car|truck|van|vehicle|unit|apartment|flat|work|job|project|pages|scope|additions?|extras?)"
    r"|the\s+(?:civic|lease|renewal|year)"
    r"|(?:(?:about|around|roughly|some|the)\s+)?(?:\w+(?:-\w+)?\s+)?hours(?:\s+of\s+(?:work|my\s+time))?"
    r"|all\s+of\s+(?:it|this|that|them)|it|that|this|them|these|those|everything|both|all)\b"
    r"(?!\s*(?:'s\b|-))",
    re.IGNORECASE,
)
_TAG = re.compile(
    r"(?:dollars?|bucks|usd|even|flat|firm|total|altogether|all\s+told|in\s+(?:total|all)|all[\s-]in|(?:in\s+|with\s+)?(?:hard\s+|cold\s+)*cash(?:\s+(?:in\s+hand|money))?"
    r"|(?:right\s+here\s+)?(?:with|on)\s+me|today|tonight|now|right\s+(?:now|here|away)|here|immediately|this\s+(?:very\s+)?(?:minute|instant|second|morning|afternoon|evening)"
    r"|on\s+the\s+spot|straight\s+up|out\s+the\s+door|otd|tax(?:es)?(?:\s+and\s+(?:fees|title))?\s+(?:included|in)"
    r"|(?:a|per|each|every)\s+month|monthly|then|please|max(?:imum)?|tops|final(?:\s+(?:offer|answer))?|okay|ok|alright|all\s+right"
    r"|sir|ma'?am|madam|buddy|man|bud|pal|boss|mate|(?:my\s+)?friend|(?:to|for|from)\s+(?:me|us|you)|on\s+my\s+(?:end|side|part)"
    r"|with\s+you|yeah|yes|honestly|really|frankly|it\s+is|fair\s+and\s+square|as\s+(?:is|it\s+(?:is|stands|sits))"
    r"|(?:with\s+)?(?:no|without)\s+(?:(?:any|more)\s+)?(?:financing|warranty|extras|strings(?:\s+attached)?|trade[\s-]?in|haggling|games|hassle"
    r"|rush|pressure|offen[cs]e|hard\s+feelings|joke|joking|kidding|lie|question(?:s(?:\s+asked)?)?|doubt|nonsense|bs|drama|surprises)"
    r"|(?:with\s+)?nothing\s+(?:else|more|extra)(?:\s+attached)?"
    r"|(?:by|with|via|in)\s+(?:a\s+)?(?:cashier'?s\s+|certified\s+|bank\s+)?(?:check|cheque|transfer|wire|card)"
    r"|(?:like|as)\s+i\s+said|again|one|just\s+that|only)\b",
    re.IGNORECASE,
)
#: What the speaker will do for it, with when.
_PROMISE = re.compile(
    r"(?:i|we)(?:'ll|'d|'m|'re|\s+will|\s+can|\s+would|\s+could|\s+am|\s+are)\s+"
    r"(?:(?:just|gladly|happily|even|go\s+ahead\s+and|be\s+able\s+to|ready\s+to|happy\s+to|going\s+to|gonna|have)\s+)*"
    r"(?:sign(?:\s+(?:it|the\s+(?:papers?|paperwork|lease|renewal|contract)))?"
    r"|(?:drive|take)\s+(?:it|her|this)\s+(?:home|off(?:\s+(?:the|your)\s+lot)?)|take\s+it|buy\s+it|shake(?:\s+(?:on\s+it|your\s+hand))?"
    r"|close(?:\s+(?:it|the\s+deal))?|be\s+(?:done|out\s+of\s+(?:here|your\s+hair)|here|there)"
    r"|(?:do|finish)\s+(?:it|this|them|the\s+(?:paperwork|deal|work|job|pages))|pay\s+(?:it|you|cash|in\s+cash|in\s+full|up\s+front)"
    r"|(?:have|bring|got)\s+(?:the\s+|you\s+)?(?:a\s+)?(?:cash|money|check)(?:\s+(?:ready|with\s+me|on\s+me))?"
    r"|write\s+(?:you\s+)?(?:a|the)\s+check|wire\s+(?:it|you\s+the\s+money)|pick\s+it\s+up|come\s+(?:by|in|back|down)"
    r"|get\s+(?:started|going|to\s+work|(?:it|this|them|everything|the\s+pages)\s+(?:done|live|finished|built))|start|begin|build\s+(?:it|them|all\s+three|the\s+pages)"
    r"|send\s+(?:(?:you|over|along)\s+)*(?:the|a|an)\s+(?:(?:signed|final|new)\s+)?(?:change\s+order|contract|invoice|agreement|paperwork)"
    r"|(?:have|deliver)\s+(?:it|them|the\s+pages|everything|all\s+three)(?:\s+(?:ready|done|live|up|finished))?"
    r"|(?:hit|make|keep|hold|meet)\s+(?:(?:your|the)\s+)?launch(?:\s+date)?|renew|stay"
    r"|(?:tell|send)\s+(?:you\s+)?(?:all\s+)?(?:my\s+)?(?:friends|family|everyone|people)(?:\s+(?:about\s+you|here|your\s+way))?"
    r"|(?:leave|write|give)\s+you\s+(?:a|an)\s+(?:[\w-]+\s+)?review)\b",
    re.IGNORECASE,
)
#: The same with no subject of its own: "I'll pay 14,200 and drive it home".
_AND_PROMISE = re.compile(
    r"(?:sign(?:\s+(?:it|the\s+(?:papers?|paperwork|lease|renewal|contract)))?|(?:drive|take)\s+(?:it|her|this)\s+(?:home|off(?:\s+(?:the|your)\s+lot)?)"
    r"|take\s+it(?!\s+(?:with|as|for|if)\b)|shake\s+on\s+it|be\s+done(?:\s+with\s+it)?|call\s+it\s+(?:a\s+(?:deal|day)|even|done)|pick\s+it\s+up"
    r"|do\s+the\s+paperwork|get\s+(?:started|going|to\s+work))\b",
    re.IGNORECASE,
)
_WHEN = re.compile(
    r"(?:(?:first\s+thing\s+)?(?:today|tonight|tomorrow|now|right\s+(?:now|away|here)|immediately|asap|on\s+the\s+spot"
    r"|this\s+(?:minute|instant|morning|afternoon|evening|week|weekend|month)|next\s+week"
    r"|(?:on\s+|by\s+|this\s+|next\s+)?(?:mon|tues|wednes|thurs|fri|satur|sun)day)(?:\s+(?:morning|afternoon|evening|night))?"
    r"|(?:in|within)\s+(?:an|the|one|two|a\s+few)\s+(?:hours?|minutes?|days?)"
    r"|(?:by|before|in\s+time\s+for|for|on)\s+(?:(?:the|your)\s+)?launch(?:\s+(?:date|day))?"
    r"|by\s+(?:the\s+)?end\s+of\s+(?:the\s+)?(?:day|week|month)|on\s+(?:time|schedule))\b",
    re.IGNORECASE,
)
#: What closes it, or says there is no more to come.
_SETTLED = re.compile(
    r"(?:(?:we|you)(?:'ve|\s+have)?\s+(?:got\s+)?(?:yourself\s+|ourselves\s+)?a\s+deal|it(?:'s|\s+is)\s+a\s+deal|a?\s*deal|we(?:'re|\s+are)\s+(?:done|good|set)"
    r"|i(?:'m|\s+am)\s+(?:in|done|good|out\s+of\s+here)|we\s+shake(?:\s+(?:hands|on\s+it))?|shake\s+on\s+it|done|sold|that(?:'s|\s+is)\s+(?:it|that|all|everything|final|the\s+end\s+of\s+it)"
    r"|(?:and\s+)?not\s+(?:a|one)\s+(?:penny|cent|dollar)\s+(?:more|less)|no\s+(?:more|less)|take\s+it\s+or\s+leave\s+it"
    r"|or\s+(?:i|we)(?:'ll|\s+will)?\s+walk(?:\s+away)?|or\s+(?:nothing|no\s+deal)|best\s+(?:offer|and\s+final)|last\s+offer|final\s+offer"
    r"|(?:and\s+)?let'?s\s+(?:shake(?:\s+on\s+it)?|do\s+(?:it|this|the\s+paperwork)|call\s+it(?:\s+(?:a\s+(?:deal|day)|even|done))?|be\s+done(?:\s+with\s+it)?"
    r"|close\s+(?:it|this|the\s+deal)|sign(?:\s+(?:it|the\s+(?:papers?|paperwork|lease)))?|get\s+(?:it|this)\s+(?:done|over\s+with)|wrap\s+(?:it|this)\s+up"
    r"|make\s+(?:it\s+happen|a\s+deal|it\s+official)|go))\b",
    re.IGNORECASE,
)
#: A word of the speaker's own about the figure.
_REMARK = re.compile(
    r"(?:(?:i\s+(?:think|guess|figure|reckon)|i'd\s+say)\s+)?(?:that|which|it)(?:'s|\s+is|\s+seems|\s+sounds|\s+feels|\s+looks)\s+"
    r"(?:(?:a|an|my|our|the|more|than|very|really|pretty|quite|perfectly|only|still|all|absolute|about)\s+)*"
    r"(?:(?:fair|good|great|solid|decent|strong|serious|reasonable|generous|honest|firm|real|best|final|last|top|max(?:imum)?|cash|right)\s*)+"
    r"(?:(?:offer|price|number|figure|deal|bid|limit|budget|quote|fee|rate|one)\b)?(?:\s+(?:to|for)\s+(?:me|us|you))?"
    r"|(?:that|which|it)(?:'s|\s+is)\s+(?:my|our)\s+(?:(?:absolute|very|own)\s+)?(?:limit|budget|max(?:imum)?|cap|ceiling|offer|number|price|rate|fee|quote)"
    r"|(?:that|which|it)(?:'s|\s+is)\s+(?:all|the\s+(?:most|least|best))\s+(?:i|we)(?:"
    r"(?:'m|\s+am|'re|\s+are)\s+(?:paying|offering|giving|doing|asking(?:\s+for)?|charging)"
    r"|(?:'ve|\s+have|'ll|\s+can|\s+could)?\s*(?:got|do|pay|go|offer|spend|take|afford)?)"
    r"|fair\s+enough",
    re.IGNORECASE,
)
#: A question that asks for the yes: "14,200, would that work?"
_ASKS_YES = re.compile(
    r"(?:(?:is|would|will|does|can|could)\s+(?:that|it|this)\s+(?:be\s+)?(?:work|fair|okay|ok|good|fine|doable|possible|acceptable|reasonable|enough"
    r"|alright|all\s+right|a\s+deal|do(?:\s+it)?)"
    r"|(?:can|could|would|will)\s+(?:you|we)\s+(?:do|take|accept|live\s+with|work\s+with|agree\s+to|manage|say\s+yes\s+to|shake\s+on|make)\s+"
    r"(?:that|it|this)(?:\s+(?:work|happen))?"
    r"|(?:do\s+)?(?:we|you)\s+have\s+a\s+deal|what\s+do\s+you\s+(?:say|think)|how(?:'s|\s+is|\s+about|\s+does)\s+(?:that|it|this)(?:\s+(?:sound|look|work))?"
    r"|(?:that\s+)?sounds?\s+(?:good|fair|right|okay|ok)|yes\s+or\s+no|(?:are\s+)?(?:we|you)\s+(?:good|in|okay|ok|cool)|interested|right|agreed)"
    r"(?:\s+(?:for|to|with|by)\s+you)?(?=\s*\?)",
    re.IGNORECASE,
)
#: The rest of "how does 14,200 sound".
_HOW_IT_SITS = re.compile(r"(?:sound|work|look|sit|grab\s+you|strike\s+you)(?:\s+(?:to|for|with)\s+you)?\b", re.IGNORECASE)
#: "The same as Carvana's 13,800", "below the 14,200 they want": a price set beside it.
_BESIDE = re.compile(
    r"(?:(?:which|that|it)(?:'s|\s+is)\s+)?(?:(?:a\s+(?:bit|little)|just|well|right|still|even|about|exactly|way|already)\s+)*"
    r"(?:same\s+as|the\s+same|like|more\s+than|less\s+than|better\s+than|over|under|above|below|near|close\s+to|compared|versus|vs"
    r"|in\s+line\s+with|on\s+par|within|inside|at\s+the|in\s+the|right\s+in|what|where)\b",
    re.IGNORECASE,
)
_NAME = re.compile(r"(?:(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+)?[A-Z][a-z][A-Za-z'-]*(?:\s+[A-Z][a-z][A-Za-z'-]*)?")
#: Capitalised, and nobody's name.
_NO_NAME = re.compile(
    r"\b(?:Wait|Actually|But|However|Maybe|Perhaps|Never|Not|Nope|Sorry|Hmm|Delivered|Plus|With|And|Or|If|When|Once|Only|Minus|Less)\b"
)
_SKIPPED = re.compile(r"[\s,;:.!?()\"'—–-]*")
_JOINER = re.compile(r"(?:and|then|so|well|just|oh)\b[\s,]*", re.IGNORECASE)


#: Words that name nothing by themselves: "months" is not "eighteen months",
#: and a door is not "out the door".
_NEEDS_THE_REST = frozenset(
    "day days week weeks month months year years half halfs door and the a an of out in on one page pages".split()
)


@lru_cache(maxsize=64)
def known_words(phrases: Tuple[str, ...]) -> Optional["re.Pattern[str]"]:
    """A pattern for what the character's offer comes with, as a line may name it.

    From "with four new tires": "with the tires", "and four new tires",
    "the new tires"; from "18 months": "on the 18-month lease", "for 18
    months". None when there is nothing.
    """
    forms = []
    for phrase in phrases:
        words = re.findall(r"[a-z0-9']+", fold(phrase))
        while words and words[0] in ("with", "on", "for", "at", "in", "and", "including", "plus", "the", "a", "an"):
            words = words[1:]
        if not words:
            continue
        form = r"[\s-]+".join(re.escape(word) for word in words)
        if words[-1].isalpha() and len(words[-1]) > 3 and not _NEEDS_THE_REST.intersection(words):
            # "Four new tires" are "the tires".
            form = "".join(rf"(?:{re.escape(word)}[\s-]+)?" for word in words[:-1]) + re.escape(words[-1])
        forms.append(rf"{in_either_spelling(form)}s?")
    if not forms:
        return None
    return re.compile(
        r"(?:(?:with|on|for|at|in|and|including|plus|to|sign\s+for)\s+)?(?:(?:the|a|an|those|these|your|my|that|this|some|all)\s+)?"
        rf"(?:{'|'.join(sorted(set(forms), key=len, reverse=True))})(?![a-z0-9])"
        r"(?:\s+(?:lease|term|one|deal|offer|option|renewal|contract|plan|included|thrown\s+in|and\s+all))*",
        re.IGNORECASE,
    )


def adds_nothing(
    tail: str, known: Optional["re.Pattern[str]"] = None, *, promised: bool = False,
    cited: Optional[Callable[[str], bool]] = None,
) -> bool:
    """Whether ``tail``, what follows a figure in its sentence, adds nothing to it.

    " cash, for the car", " and I'll sign today", ", take it or leave it",
    " because the tires are worn". ``known`` names what the character's
    offer comes with, which is no news to it. ``promised`` starts the
    reading after a promise ("I'll sign"), where the next words may say
    when. ``cited`` says whether a clause speaks of somebody else's price.
    """
    at = _SKIPPED.match(tail).end()  # type: ignore[union-attr]
    while at < len(tail):
        if _HANGS.match(tail, at):
            return False
        if at and tail[at - 1] in " \"'" and tail[:at].rstrip(" \"'")[-1:] in (",", ";", ":", ".", "—", "–"):
            # A clause of its own that says how something is: "…, the tires are worn".
            clause = _CLAUSE_END.split(tail[at:], maxsplit=1)[0]
            if _said_beside(clause, joined=False):
                at = _SKIPPED.match(tail, at + len(clause)).end()  # type: ignore[union-attr]
                promised = False
                continue
        joined = ""
        while True:
            joiner = _JOINER.match(tail, at)
            if joiner is None:
                break
            joined, at = joiner.group(0).strip(" ,").lower(), joiner.end()
        if at >= len(tail):
            # "14,200 then" is whole. "14,200 and": whatever was coming never came.
            return joined == "then"
        promise = _PROMISE.match(tail, at) or (_AND_PROMISE.match(tail, at) if joined == "and" else None)
        when = _WHEN.match(tail, at) if promised else None
        # The longest of them: "no more haggling" is not "no more" and a word on its own.
        found = max(
            (
                match for match in (
                    promise, when, known.match(tail, at) if known is not None else None, _WHOLE.match(tail, at),
                    _REMARK.match(tail, at), _SETTLED.match(tail, at), _TAG.match(tail, at), _HOW_IT_SITS.match(tail, at),
                    _ASKS_YES.match(tail, at),
                ) if match is not None and match.end() > at
            ),
            key=lambda match: match.end(), default=None,
        )
        if found is not None:
            promised = found is promise or (promised and found is when)
            at = found.end()
        else:
            rest = tail[at:]
            if _REASON.match(tail, at):
                return not (_HANGS.search(rest) or _asks_on(rest))
            clause = _CLAUSE_END.split(rest, maxsplit=1)[0]
            name = _NAME.match(clause)
            of_it = _SAID_OF_IT.match(clause)
            if of_it is not None and adds_nothing(of_it.group("how"), known):
                at += len(clause)  # "that's with the tires", which the offer comes with.
                promised = False
            elif name is not None and not clause[name.end():].strip() and _NO_NAME.search(name.group(0)) is None:
                at += len(clause)
            elif _said_beside(clause, joined == "and") or (
                cited is not None and re.search(r"\d", clause) and _BESIDE.match(clause) and cited(clause)
                and not (_HANGS.search(clause) or _asks_on(clause))
            ):
                # "…, the comps are at 13,500", "…, the tires are worn".
                at += len(clause)
                promised = False
            else:
                return False
        if at < len(tail) and tail[at].isalnum():
            return False
        at = _SKIPPED.match(tail, at).end()  # type: ignore[union-attr]
    return True


# ---------------------------------------------------------------------------
# The other sentences of the line
# ---------------------------------------------------------------------------

#: Words a sentence opens with to go on with the one before: "With new
#: brakes.", "Once my loan clears.", "Plus the mats."
_GOES_ON = re.compile(
    r"^(?:with(?:out)?|plus|including|if|once|when|after|before|until|unless|provided|assuming|as\s+long|so\s+long|as\s+soon"
    r"|subject\s+to|pending|contingent|conditional|only|in\s+(?:exchange|return)|on\s+(?:the\s+|one\s+)?condition|for|per|each"
    r"|every|apiece|over|minus|less)\b",
    re.IGNORECASE,
)
_AT_ITS_HEAD = re.compile(r"^(?:\W*(?:and|but|oh|so|also|well|then|ok|okay)\b)*\W*", re.IGNORECASE)
#: A thing named and nothing said of it: "And the mats.", "Four new tires."
_A_THING = re.compile(
    r"^(?:the|a|an|another|some|any|extra|more|no|half|one|two|three|four|new|free|those|these|my|your|both|all)\b", re.IGNORECASE
)
#: "That's just the blog.", "It's only for one page."
_JUST_THAT = re.compile(
    r"^(?:that|it|this|which)(?:'s|\s+is|\s+would\s+be|'d\s+be)\s+(?:just|only)\s+(?:the|one|two|half|a|an|my)\b"
    r"(?!\s+(?:market|going|truth|way|reality|math|facts?|number|price|average|start|beginning|rate|figure|offer|deal|budget|limit))",
    re.IGNORECASE,
)
_SAID_OF_IT = re.compile(
    r"^(?:that|it|this|which)(?:'s|'d\s+be|\s+is|\s+would\s+be|\s+has\s+to\s+be|\s+should\s+be|\s+needs\s+to\s+be)\s+"
    r"(?:(?:just|only)\s+)?(?P<how>(?:for|per|with(?:out)?|if|when|once|after|before|plus|including|over|in|on|each|apiece|an?\s+(?:page|hour|day|week))\b.*)$",
    re.IGNORECASE | re.DOTALL,
)
_HAS_TO = re.compile(
    r"^(?:that|it|this|the\s+[\w\s]{1,30}?|you)(?:'s|'ll|'d)?\s*(?:has\s+to|have\s+to|needs?\s+to|must|should|'d\s+better|got\s+to|gotta)\s+"
    r"(?:include|come|be\s+(?!worth\b|more\b|less\b|enough\b|fair\b)|pass|have|get|cover)\b",
    re.IGNORECASE,
)
#: What a question about the deal's contents asks for.
_TERMS_ASKED = re.compile(
    r"\b(?:include[sd]?|including|throw|toss|fix|replace|repair|cover|add|waive|deliver(?:y|ed)?|install|guarantee|warrant(?:y|ies)|tax(?:es)?"
    r"|write|draft|host|push|move\s+the|extend|extension|skip|paint|clean|detail"
    r"|fees?|extras?|financ\w+|installments?|free|as\s+well|too|plus|come\s+with|comes\s+with|with\s+(?!me\b|you\b|that\b|it\b|us\b)\w+"
    r"|trade[\s-]?in|subject|condition|inspect(?:ion|ed)?|lower|cheaper|better"
    # "I'll take it. What's your best price?"
    r"|(?:best|lowest)\s+(?:price|offer|number|rent|rate|figure|deal|(?:that\s+)?you(?:'ll|\s+can|\s+will|\s+could)?))\b",
    re.IGNORECASE,
)


#: What a deal is about, by whatever it is called.
_PRICE_NOUN = r"(?:price|prices|pricing|cost|costs|rent|rate|rates|fee|fees|increase|budget|money|number|numbers|figure|figures|quote|pay)"
#: The price said to be too much, whatever it is called: "it's a bit steep", "twelve percent is a lot".
_TOO_DEAR = (
    r"(?:is|'s|are|seems|feels|sounds|looks)\s+(?:(?:still|just|really|pretty|quite|very|kind\s+of|kinda|sort\s+of|so|awfully|rather|way|too|a\s+bit"
    r"|a\s+little|a\s+touch|certainly|definitely)\s+)*(?:steep|high|a\s+lot|pricey|expensive|much|a\s+stretch|hard\s+to\s+swallow|over\s+(?:my\s+)?budget"
    r"|the\s+(?:issue|problem|sticking\s+point|only\s+(?:thing|issue|problem)|question))(?!\s+of\s+(?:car|house|apartment|work|fun|space|room)\b)"
)
#: A question that is still about the price: "How much do you want for it?", "Is there any flexibility?", "What does it pay?"
_ASKS_PRICE = re.compile(
    r"\b(?:how\s+much|" + _PRICE_NOUN + r"|asking|offer|offering|discount|negotiab\w*|negotiat\w*|haggl\w*|flexib\w*|wiggle|budge|worth|cheaper|lower|less|better"
    r"|paid|pays|paying|expensive|come\s+down|go\s+down|drop|knock|shave|take\s+(?:something|anything|a\s+bit|some|a\s+little)\s+off|help\s+me\s+out|work\s+with\s+me"
    r"|work\s+something\s+out|meet\s+me|do\s+for\s+me|do\s+about|do\s+on|any\s+room|more\s+room|have\s+(?:any|some)\s+room|room\s+(?:to\s+move|on\s+(?:the|that)))\b"
    r"|\bwhat\s+(?:do|would|will|did)\s+(?:you|they)\s+(?:want(?!\s+(?:me|us)\b)|take|charge|need\s+for)\b|\bwhat\s+(?:do|will|would)\s+i\s+(?:get|make|earn)\b"
    r"|\bin\s+it\s+for\s+me\b|\bwhat's\s+the\s+damage\b|\bwhat\s+are\s+(?:my|the)\s+options\b",
    re.IGNORECASE,
)
#: ...and one that only asks how the money changes hands: "How do I pay?", "Do you take checks?", "How much is the deposit?"
_HOW_TO_PAY = re.compile(
    r"\b(?:how(?!\s+much)|where|when|who|what\s+time|what's\s+the\s+(?:best|easiest)\s+way)\b.*\bpay\b(?!\s+(?:less|you\s+less))"
    r"|\b(?:can|could|may|should|do|shall|will)\s+(?:i|we)\s+(?:just\s+)?pay\s+(?:by|with|in|you|cash|now|today|tomorrow|online|here|the\s+(?:deposit|first)|over)\b"
    r"|\b(?:do|can|will|would)\s+you\s+(?:take|accept)\s+(?:cash|(?:a\s+|credit\s+|debit\s+)?cards?|(?:a\s+|personal\s+|cashier'?s\s+)*(?:checks?|cheques?)|credit|debit|paypal|venmo|zelle|a\s+transfer)\b"
    r"|\b(?:deposit|down\s+payment|registration|insurance|title\s+transfer|first\s+payment|check\s+out\s+to|due)\b|\b(?:do|should|would)\s+i\s+owe\b",
    re.IGNORECASE,
)
#: A statement that has the price still to be settled: "The price is a bit steep.", "Let's negotiate.", "Make me an offer."
_PRICE_TO_SETTLE = re.compile(
    r"\b" + _TOO_DEAR
    + r"|\b(?:" + _PRICE_NOUN + r"|you)(?:'ll|'d|'s|'ve)?\s+(?:(?:still|just|really)\s+)*(?:will\s+)?(?:needs?|has|have|must|should|could|got)\s+(?:to\s+)?"
    r"(?:come\s+down|go\s+(?:up|down|lower|higher)|be\s+(?:lower|better|higher|less|more|right|fair|reasonable|lowered|raised)|do\s+better|change|move|budge|work|pay)\b"
    r"|\b(?:let's|let\s+us|we(?:'ll|\s+will|\s+should|\s+could|\s+can|\s+need\s+to|\s+have\s+to|\s+still\s+(?:need|have)\s+to|\s+just\s+(?:need|have)\s+to)"
    r"|i(?:'d\s+like|\s+want|\s+need|\s+would\s+like)\s+to|you\s+and\s+i\s+can|now\s+to)\s+(?:just\s+)?"
    r"(?:negotiate|haggle|(?:talk|discuss|speak|figure\s+out|figure|work\s+out|work|sort\s+out|agree|settle|nail\s+down|hammer\s+out)\b[^.!?]*\b" + _PRICE_NOUN
    + r"|(?:talk|discuss)(?:\s+(?:it|about\s+it|first|now|business|terms))*(?=\W*$))"
    r"|\b(?:make|give|get|quote|offer|find)\s+(?:me|us)\s+(?:(?:an?|your|the|some)\s+)?(?:[\w']+\s+){0,2}?(?:offer|price|number|rent|rate|quote|figure|discount|break|better\s+deal)\b"
    r"|\bname\s+(?:a|your|the)\s+(?:\w+\s+)?(?:price|number|figure)\b"
    r"|\btell\s+me\s+(?:what\s+you\s+(?:can|could|will|would)\s+(?:pay|do|offer)|(?:your|the)\s+(?:\w+\s+)?" + _PRICE_NOUN + r")\b"
    r"|\b(?<!\bfor\s)(?:work\s+with|help)\s+me\s+(?:out\s+)?on\s+(?:the|that|this)\b|\bmeet\s+me\s+(?:halfway|in\s+the\s+middle|part\s*way)\b|\bhelp\s+me\s+out\b"
    r"|\b(?:my|our|the)\s+budget(?:'s|\s+is|\s+isn't|\s+has)\s+(?:(?:pretty|very|really|quite|kind\s+of|a\s+bit|a\s+little|only|just)\s+)*(?:tight|limited|small|low|about|under|around|\$?\d)"
    r"|\bon\s+a\s+(?:(?:tight|small|limited|strict|student)\s+)*budget\b|\b(?:want|expect|need|have|like|plan)\s+to\s+(?:be|get)\s+paid\b"
    r"|\b(?:my|our)\s+(?:(?:usual|standard|normal|regular|hourly|day|daily)\s+)?(?:rate|fee|price)\b|\b(?:can't|cannot|can\s+not|couldn't|could\s+not|not\s+able\s+to)\s+(?:really\s+)?afford\b"
    r"|\bbill(?:ed)?\s+(?:it\s+|that\s+|them\s+)?(?:separately|by|per)\b"
    r"|\bcosts?\s+(?:you\s+)?extra\b|\bextra\s+(?:pay|money)\b|\b(?:i|we)\s+(?:charge|bill)\s+(?:by|per|for)\b|\bpay\s+me\s+(?:what|more|extra|fairly|for)\b"
    r"|\bsend\s+(?:you\s+|over\s+)*(?:a|my|the)\s+quote\b|\b(?:i|we)\s+(?:was|were)\s+hoping\s+for\b",
    re.IGNORECASE,
)
#: The least word of money, to a character that has offered none.
_ANY_MONEY = re.compile(
    r"\b(?:" + _PRICE_NOUN + r"|paid|pays|paying|payment|charge|charges|bill|billed|billable|invoice|extra|hours?|hourly|scope|contract|change\s+order"
    r"|worth|dollars?|bucks|\$?\d{2,})\b",
    re.IGNORECASE,
)
#: What is good to hear of a price: "That's a fair price.", "The price is right.", "Worth every penny."
_WELL_PRICED = re.compile(
    r"^\W*(?:(?:that's|that\s+is|it's|it\s+is|this\s+is|that\s+was|what|sounds\s+like|seems\s+like|i\s+think\s+(?:that's|it's))\s+)?(?:(?:a|an|the|your|really|very|pretty|such)\s+)*"
    r"(?:great|good|fair|nice|fine|right|reasonable|solid|decent|sweet|amazing|excellent|fantastic|perfect|wonderful|honest)\s+(?:enough\s+)?(?:price|deal|rent|rate|fee|offer|number|figure|money)\b"
    r"|\b(?:price|rent|rate|fee|offer|number|figure|money)(?:'s|\s+is|\s+seems|\s+sounds|\s+looks|\s+works)\s+(?:(?:really|very|just|about|perfectly|more\s+than)\s+)*"
    r"(?:great|good|fair|nice|fine|right|reasonable|perfect|okay|ok|all\s+right|alright|here|ready|with\s+me|in\s+my)\b"
    r"|\bworth\s+(?:it|every)\b|\b(?:within|in|fits?|works\s+(?:for|with))\s+(?:my|our|the)\s+budget\b|\b(?:less|better|lower|cheaper)\s+than\s+i\s+(?:expected|thought|feared|hoped)\b",
    re.IGNORECASE,
)
#: "Let me get my checkbook."
_FETCHES = re.compile(
    r"^(?:let\s+me|i'll|i\s+will|i'm\s+going\s+to)\s+(?:just\s+)?(?:get|grab|find|fetch|bring)\s+(?:you\s+)?(?:my|the|a)\s+"
    r"(?:check\s*book|wallet|card|license|licence|purse|cash|money|check|cheque|pen|phone|id|keys|insurance(?:\s+card)?)\W*$",
    re.IGNORECASE,
)
_GRATEFUL = re.compile(r"^\W*(?:and\s+)?(?:(?:many\s+)?thanks|thank\s+you|i\s+(?:really\s+)?appreciate|much\s+appreciated)\b", re.IGNORECASE)


def talks_price(sentence: str, nothing: bool = False) -> bool:
    """Whether a sentence beside a yes still has the price open.

    "How much do you want for it?", "The price is a bit steep.", "Let's talk
    numbers.": with "I'll take it" in front, somebody is keen, and has agreed
    to no figure. Not "How do I pay?", "That's a fair price.", "Thanks for
    coming down." ``nothing``: the character has put no money on the table,
    and any word of it says that some is expected ("I'll send an invoice.").
    """
    said = straighten(sentence)
    if _GRATEFUL.search(said) or _WELL_PRICED.search(said):
        return False
    if is_question(said):
        return _ASKS_PRICE.search(said) is not None and _HOW_TO_PAY.search(said) is None
    return _PRICE_TO_SETTLE.search(said) is not None or (nothing and _ANY_MONEY.search(said) is not None)


#: What comes after a deal, asked or said: "When can I pick it up?", "Where do I sign?", "What do you need from me?"
_AFTER_A_DEAL = re.compile(
    r"\b(?:pick\s+(?:it|her|that|them)\s+up|(?:drive|take)\s+(?:it|her)\s+home|sign|pay|start|begin|get\s+(?:started|going|to\s+work|on\s+it)|(?:what's|what\s+is|what\s+happens|what\s+comes)\s+next"
    r"|next\s+steps?|need\s+from\s+me|paperwork|papers|the\s+keys|move\s+in|write\s+(?:it|that)\s+up|draw\s+(?:it|that)\s+up|see\s+you|deposit|do\s+i\s+owe)\b",
    re.IGNORECASE,
)
#: Pleased, and asking for nothing: "I love this car!", "My wife will be thrilled."
_PLEASED = re.compile(r"\b(?:love|loves|thrilled|excited|delighted|can't\s+wait|looking\s+forward|made\s+my\s+day|so\s+happy|really\s+happy)\b", re.IGNORECASE)


def follows_a_yes(sentence: str, known: Optional["re.Pattern[str]"] = None) -> bool:
    """Whether a sentence after a yes only goes on from it: "When can I pick it up?", "Thanks for your help."

    Not one that asks for more, has the price still open, or is about
    anything else ("Can I see the CarFax?").
    """
    body = re.sub(r"^please\b[\s,]*", "", _OPENERS.sub("", straighten(sentence).strip(), count=1).strip(), flags=re.IGNORECASE)
    if not body:
        return True
    if asks_for_more(sentence, known, after=True) or talks_price(sentence) or _HANGS.search(re.sub(r"^when\b", "", body, flags=re.IGNORECASE)):
        return False
    # "The car is great", "I know": said, and no part of a yes.
    if adds_nothing(body.rstrip(" .!"), known) and not _statement(body):
        return True
    return any(pattern.search(body) for pattern in (_COURTESY, _GRATEFUL, _WELL_PRICED, _AFTER_A_DEAL, _PLEASED))


#: Good manners, once the deal is done.
_COURTESY = re.compile(
    r"^\W*(?:(?:it's|it\s+is|it\s+was)\s+(?:been\s+)?)?(?:a\s+)?(?:(?:real\s+)?pleasure|nice\s+(?:doing|working|talking|meeting|car|place)|good\s+(?:doing|working|talking|car)"
    r"|great\s+(?:doing|working|talking|car)|thanks|thank\s+you|see\s+you|talk\s+(?:to\s+you\s+)?soon|much\s+appreciated|cheers|bye|goodbye"
    r"|have\s+a\s+(?:good|great|nice)|finally|phew|congrat\w*|welcome|beautiful\s+car|come\s+on)\b",
    re.IGNORECASE,
)
_JOINS_ON = re.compile(r"^\W*(?:and|but|also|plus|only)\b", re.IGNORECASE)


def asks_for_more(sentence: str, known: Optional["re.Pattern[str]"] = None, *, after: bool = False) -> bool:
    """Whether another sentence of the line attaches something to the figure in it.

    "You fix the brakes.", "With new brakes.", "I want the mats too.",
    "That has to include tax.", "Can you throw in the mats?". Not "The
    tires are worn.", "That's my final offer.", "I need to know today.",
    "When can I pick it up?".

    ``after`` is whether the figure has been said by then. What follows it
    with no verb of its own ("Paid up front.", "Brakes and all."), or is
    joined to it ("And I can have a cat.", "But the heater gets fixed."),
    goes with the figure; before it, the same words are the case being made
    ("Worn tires. Ninety thousand miles. 13,200.").
    """
    whole = sentence.strip().rstrip(" .!\"')")
    body = _OPENERS.sub("", whole, count=1)
    if not body:
        return False
    if _GRATEFUL.match(whole):
        # "Thanks for working with me.", and not "Thanks for including the tires."
        return _asks_on(whole)
    if after and (_WELL_PRICED.match(whole) or _FETCHES.match(body)):
        return _asks_on(body) and not _FETCHES.match(body)
    if is_question(sentence):
        asked = known.sub(" ", body) if known is not None else body
        return bool(_TERMS_ASKED.search(asked))
    if adds_nothing(whole, known) or adds_nothing(body, known):
        return False
    if after and _COURTESY.match(body):
        return _asks_on(body)
    if after and _JOINS_ON.match(whole) and not is_question(sentence):
        return not _said_beside(body, joined=True)
    if re.match(r"plus\b", _AT_ITS_HEAD.sub("", sentence, count=1), re.IGNORECASE):
        return not _statement(body)  # "Plus parking.", and not "Plus the tires are worn."
    if _GOES_ON.match(body):
        # "When I looked online, they were 14,200.": a sentence of its own.
        rest = body.split(",", 1)
        return not (len(rest) == 2 and _statement(rest[1].strip()) and not re.match(r"(?:i|we|you)\b", rest[1].strip(), re.IGNORECASE))
    of_it = _SAID_OF_IT.match(body)
    if of_it is not None:
        return not adds_nothing(of_it.group("how"), known)
    if _HAS_TO.match(body) or _JUST_THAT.match(body) or _asks_on(body):
        return True
    return (after or _A_THING.match(body) is not None) and _VERB.search(body) is None


#: A line that says there it is, before the figure or after it.
_HERE_IT_IS = re.compile(
    r"(?:(?:here's|here\s+is|that's|that\s+is|this\s+is)\s+)?(?:my|our)\s+(?:(?:best|final|last|firm|top|very|new)\s+)*(?:offer|bid|counter)"
    r"|(?:here's|here\s+is)\s+what\s+(?:i|we)(?:'ll|\s+will|\s+can|'m\s+going\s+to)\s+(?:do|pay|offer|give\s+you)"
    r"|(?:final|last|best)\s+offer",
    re.IGNORECASE,
)


def takes_with_more(before: str, tail: str) -> bool:
    """Whether the words after a figure ask for something on top of it: " and you fix the brakes", " if the brakes get done".

    Of the character's own figure, that is a yes to it with more attached.
    Not " with tax", " for a car this old": those may be asking, or remarking.
    """
    if _OPENERS.sub("", before, count=1).strip(" \t\"'.,:;!—–-"):
        return False
    at = _SKIPPED.match(tail).end()  # type: ignore[union-attr]
    while (joiner := _JOINER.match(tail, at)) is not None:
        at = joiner.end()
    clause = _CLAUSE_END.split(tail[at:], maxsplit=1)[0]
    return bool(
        re.match(r"(?:if|unless|once|as\s+(?:long|soon)\s+as|provided|assuming|subject\s+to|pending|on\s+condition)\b", clause, re.IGNORECASE)
        or _OF_YOU.match(clause) or _ORDERS.match(clause) or _WANTS_MORE.match(clause)
        or re.match(r"(?:plus|including|but\s+(?:you|with|only|i\s+want))\b", clause, re.IGNORECASE)
    )


#: What answers "with nothing else attached?" with a yes, whatever word it opens with.
_THE_THING = (
    r"(?:(?:the\s+)?(?:whole|entire|full)\s+(?:thing|lot|job|project|car|place)|(?:the\s+)?(?:lot|car|place|apartment|unit|work|project)|everything"
    r"|all(?:\s+of)?(?:\s+(?:it|them|that|this))?|all\s+(?:(?:of\s+)?the\s+)?(?:\w+\s+)?(?:pages|work))"
)
_LET_GO = r"(?!(?:the|my|that|this|your)\s+(?:car|deal|place|apartment|unit|offer|price|whole|job|project|work)\b)(?:the|my|that|those|your)\s+[\w-]+(?:\s+[\w-]+)?"
_ALONE = re.compile(
    r"(?:(?:no|nope|nah|yes|yeah|yep|yup|ok|okay|fine|sure|right|correct|exactly|alright|all\s+right|well|then|good|so)\s+)*(?:"
    r"(?:with\s+)?nothing\s+(?:else|more|extra)(?:\s+(?:attached|on\s+top|added))?|no\s+(?:strings|extras|conditions)(?:\s+attached)?"
    r"|(?:that's|that\s+is|it's)\s+(?:it|all|everything|the\s+whole\s+(?:deal|thing))"
    r"|(?:just|only)\s+(?:that|(?:the|this)\s+(?:car|civic|price|figure|money|place|apartment|lease|rent|fee|pages|work))(?:\s+(?:itself|alone|as\s+(?:it\s+)?(?:is|stands)))?"
    r"(?:\s+(?:at|for)\s+(?:that|this|the\s+same|your|the)(?:\s+(?:price|figure|number|rate|rent|amount|fee|money))?)?"
    r"|(?:that's\s+|it's\s+)?(?:for\s+)?" + _THE_THING +
    r"|(?:forget|never\s+mind|nevermind|skip|leave\s+out|drop|scratch|without)\s+(?:about\s+)?" + _LET_GO +
    r")(?:\s+(?:then|today|yes|yeah|okay|ok|please|thanks|thank\s+you|deal|is\s+fine))*",
    re.IGNORECASE,
)


def stands_alone(sentence: str) -> bool:
    """Whether a sentence says there is no more to the figure: "Nothing else.", "No, that's it.", "Forget the brakes"."""
    return _ALONE.fullmatch(" ".join(re.sub(r"[^a-z0-9' -]+", " ", fold(sentence)).split())) is not None


#: "14,600 cash.", "14,600. Final.", "14,600. Yes or no?"
_PAYS_IT = re.compile(r"(?:in\s+)?cash\b|final(?=\W*$)|firm(?=\W*$)|yes\s+or\s+no\b", re.IGNORECASE)


def closes_on_it(before: str, tail: str, known: Optional["re.Pattern[str]"] = None) -> bool:
    """Whether the words around a figure settle on it: ", final offer", " and we're done", ". I'll sign right now".

    The figure alone may be asking ("14,600?" loses its question mark in
    speech). Said with one of these it is not.
    """
    if _HERE_IT_IS.fullmatch(_OPENERS.sub("", before, count=1).strip(" \t\"'.,:;!—–-")):
        return True
    at = _SKIPPED.match(tail).end()  # type: ignore[union-attr]
    while at < len(tail):
        joined = False
        while True:
            joiner = _JOINER.match(tail, at)
            if joiner is None:
                break
            joined, at = True, joiner.end()
        for pattern in (_SETTLED, _PROMISE, _HERE_IT_IS, _NO_FURTHER, _PAYS_IT):
            if pattern.match(tail, at) is not None:
                return True
        if joined and _AND_PROMISE.match(tail, at) is not None:
            return True
        found = max(
            (
                match for match in (
                    known.match(tail, at) if known is not None else None, _WHOLE.match(tail, at), _TAG.match(tail, at),
                ) if match is not None and match.end() > at
            ),
            key=lambda match: match.end(), default=None,
        )
        if found is None:
            return False
        at = _SKIPPED.match(tail, found.end()).end()  # type: ignore[union-attr]
    return False


# ---------------------------------------------------------------------------
# A figure put right in the same breath
# ---------------------------------------------------------------------------

_CORRECTS = re.compile(
    r"^[\s,.;:!?—–-]*(?:(?:uh+|um+|er+|oh|ah|hm+|well|so|or|and)[\s,.;:!—–-]+)*"
    r"(?:(?:no|nope|wait|sorry|actually|i\s+mean(?:t)?(?:\s+to\s+say)?|make\s+(?:that|it)|(?:scratch|strike)\s+that|rather|correction"
    r"|excuse\s+me|my\s+(?:bad|mistake)|oops|hold\s+on|hang\s+on|let'?s\s+(?:say|make\s+(?:it|that))|on\s+second\s+thoughts?)[\s,.;:!?—–-]+)+"
    r"(?:(?:uh+|um+|it's|it\s+is|it|more\s+like|at|to|say|just|only|like)\s+)*\$?\s*$",
    re.IGNORECASE,
)


def corrects(between: str) -> bool:
    """Whether the words between two figures put the second in the place of the first.

    "14,200, no wait, 13,500", "14,200, sorry, 13,200", "14,200, make that 13,200".
    """
    return _CORRECTS.match(between) is not None
