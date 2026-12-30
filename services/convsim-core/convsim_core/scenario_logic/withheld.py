# SPDX-License-Identifier: Apache-2.0
"""Whether a reply gives what the scenario still holds back.

A stage names what its character does not grant yet ("refund",
"replacement"), and a negotiation what only its last offer adds ("new
tires"). Saying the word is not granting it: a clerk who says "a refund isn't
possible after 90 days" has to be let through, and so has a salesman who says
"you'll need new tires in about a year". A reply that promises it has to be
stopped, in whatever words.

So everything that says the word is taken for a promise, unless the words
around it show that it is none:

- the character refuses it, before it ("I can't offer a refund") or after it
  ("a refund after four months isn't possible"). The no has to be said of the
  thing. In "I'll send a replacement so you won't have to worry", in "I know
  it's not your fault, so I'll send a replacement" and in "don't worry, I'll
  send a replacement" it is not;
- it hangs on something ("once I see the receipt");
- it says the player's own words back ("you asked for a refund"), or asks
  about them ("are you after a refund?");
- of what a last offer adds: it says what it costs, who needs it or whose
  business it is ("new tires run about six hundred", "new tires would be on
  you").

A promise need not say the word itself: "you want a refund. I'll process that
for you now." does not. What was spoken of, by the player's line or by the
reply, is what "that" stands for in the words that follow.
"""
from __future__ import annotations

import functools
from typing import Optional, Sequence

from . import patterns as re
from .text import fold, phrase_pattern, split_sentences, straighten

_phrase_pattern = functools.lru_cache(maxsize=512)(phrase_pattern)


def _w(pattern: str) -> "re.Pattern[str]":
    return re.compile(pattern)


# ---------------------------------------------------------------------------
# Where the clause begins that says the thing
# ---------------------------------------------------------------------------

#: What ends a clause: a no before it does not reach what follows. "Now you mention it—maybe we can get coffee."
_BREAK = _w(r"[.!?;:]|\s[—–-]\s|\bbut\b|—|(?<=[a-z])–(?=[a-z])")
#: The character, about to give something: "I'll", "we can", "I'm happy to", "let me", "you'll get".
_OFFERING = (
    r"(?:(?:i|we)(?:'ll|\s+will|\s+can|\s+could)(?!\s*(?:not\b|'t))"
    r"(?!\s+(?:only\s+)?(?:have\s+to|need\s+to|see\b|check|ask|look|try|note\b|make\s+a\s+note|tell|say|explain|understand|hear|be\s+(?:honest|clear|straight|frank)))"
    r"|(?:i|we)(?:'m|'re|\s+am|\s+are)\s+(?:(?:also|just|really|very|more\s+than)\s+)*(?:happy|glad|able|going|willing|ready|pleased|prepared|authori[sz]ed|sending|giving|"
    r"issuing|processing|offering|putting|adding|throwing|including|getting|approving|arranging)\b"
    r"|(?:i|we)'d\s+(?:be\s+(?:happy|glad|willing)\s+to|(?:even|also|gladly|happily)\s+(?:put|add|include|throw|give|send))\b"
    r"|let\s+me\b(?!\s+(?:see|check|ask|look|know|be|explain|tell|think|verify|confirm|pull|find))"
    r"|you(?:'ll|\s+will|\s+can)\s+(?:(?:also|still|even)\s+)*(?:get|have)\b(?!\s+to\b)|you(?:\s+get|'re\s+getting|\s+are\s+getting)\b|here's\b|(?:have|take|enjoy)\s+(?:a|an|the|some)\b)"
)
_IS_OFFERING = _w(r"\b" + _OFFERING)
#: ...after something else in the same sentence: "it isn't your fault, so | I'll send you a replacement".
_OPENS_OFFER = _w(rf"(?:,\s*(?:(?:and|so|then)\s+)?|\b(?:and|so|then)\s+)(?:(?:of\s+course|sure|yes|okay|ok|certainly|absolutely|naturally)\s*,?\s*)?(?={_OFFERING})")
#: The thing itself opens a clause: "don't let it worry you, | a replacement is on its way".
_OPENS_WITH_IT = _w(r"(?:,\s*(?:(?:and|so|then)\s+)?|\b(?:and|so|then)\s+)(?=(?:(?:a|an|the|your|that|this|some|full|new|free)\s+){0,3}$)")
_GOES_ON = _w(r"^\s*(?:is|are|will|'ll|has|have|'s|'re|can\s+be|should|comes?|goes|ships?)\b")


# ---------------------------------------------------------------------------
# A no, and what is none
# ---------------------------------------------------------------------------

_NO = _w(
    r"\b(?:not|never|no|without|don't|doesn't|didn't|won't|wouldn't|can't|cannot|couldn't|shouldn't|isn't|aren't|wasn't|weren't|ain't|unable|"
    r"neither|nor|nobody|none|nothing|stop(?:ped)?\s+(?:doing|offering|giving)|wish|declin\w+|refus\w+|den(?:y|ied|ying)|instead\s+of|rather\s+than|too\s+late\s+for|lose\s+money)\b"
    r"|\b(?:past|outside|beyond|passed|expired|closed|missed)\b[^,.!?;:]{0,40}?\bfor\s+(?:(?:a|an|any|the|your|full)\s+){0,2}$"
)
#: "Had you called in time, I could have given you | a refund".
_COULD_HAVE = _w(
    r"\b(?:could|would|might)(?:'ve|\s+have)\s+(?:(?:gladly|happily|just|also|even|easily)\s+)?(?:[a-z]+ed|given|been|sent|got(?:ten)?|done|put|made|had|taken)\b"
)
#: What it hangs on, said in the same breath: "before I can offer a refund", "I'll see if I can get you a refund".
_IF_NEAR = _w(r"\b(?:if|unless|until|once|before|after|when|whether|subject\s+to|depend(?:s|ing)\s+on)\b")
#: ...and over the comma: "if you have the receipt, I'll get you a replacement".
_IF_AHEAD = _w(r"\b(?:if|unless|until|once|when|whether|as\s+soon\s+as|as\s+long\s+as|provided|assuming)\b")
#: Noes that refuse nothing, and ifs that nothing hangs on.
_HARMLESS = _w(
    r"\bno\s+(?:problem|worries|promises|pressure|rush|strings\s+attached|need\s+to\s+(?:worry|apologi[sz]e|panic|rush)|trouble|hassle|questions(?:\s+asked)?|doubt|(?:more\s+)?haggling|"
    r"financing|fuss|games|tricks|surprises|catch|obligations?|down\s+payment|(?:(?:extra|additional|further|hidden|dealer|other)\s+)?(?:charges?|costs?|fees?))\b"
    r"|\b(?:won't|wouldn't|will\s+not|would\s+not|don't|do\s+not|not|never)\s+(?:(?:going\s+to|be|even)\s+)*(?:charg(?:e|ing)|bill(?:ing)?)\s+(?:you\s+)?(?:(?:a\s+(?:thing|cent|dime)|anything|extra|more)\s+)?(?=for\b)"
    r"|\bnot\s+(?:a\s+problem|an\s+issue|to\s+worry|only|just)\b|\bwhy\s+not\b|\bwhy\s+don't\s+(?:i|we)\b"
    r"|\b(?:don't|do\s+not)\s+(?:you\s+)?(?:worry|panic|fret|stress|sweat\s+it|mention\s+it|apologi[sz]e)\b(?:\s+about\s+(?:it|that|a\s+thing|anything))?|\bcan't\s+wait\s+to\b"
    r"|\bwithout\s+(?:(?:any|further|more|a)\s+)?(?:delay|hassle|question|questions|trouble|charge|cost|problem|ado)\b"
    r"|\bif\s+you(?:'d|\s+would)?\s+(?:like|want|prefer|wish|please)(?:\s+(?:to|that|one|it))?\s*(?=,)"
    r"|\bif\s+you\s+don't\s+mind\b"
    r"|\bif\s+(?:that|it|this)(?:'s|\s+is|\s+would\s+be|'d\s+be|\s+would|'ll|\s+will)?\s+(?:helps?|works?|suits|okay|ok|fine|easier|better|all\s+right|alright)(?:\s+(?:for|with|by)\s+you)?\b"
)

#: The player's request, said back: "you asked for a refund", "your question about a refund".
_THEIR_WORDS = _w(
    r"\byou(?:'re|\s+are|\s+were|'d|\s+would|'ve|\s+have)?\s+(?:(?:also|really|only|just|still|probably|maybe)\s+)?(?:want|wanted|ask|asked|asking|hoping|hoped|mention|mentioned|"
    r"say|said|saying|request|requested|requesting|looking|seek|seeking|expect|expected|expecting|like|need|needed|prefer|preferred|bring|brought|bringing|raise|raised|raising|indicated|expressed|"
    r"think|thinking|worried|concerned|after|factoring|counting|calling|called)\b"
    r"|\byour\s+(?:request|question|ask|interest|point|mention|concern|worry|comment|preference|wish|desire|need|inquiry|enquiry|note|message|case|claim|hope|call)\b"
)
#: ...and said yes to: "I've approved your request for a refund".
_GRANTS_THEIRS = _w(
    r"\b(?:approv(?:e|ed|ing)|grant(?:ed|ing)?|honou?r(?:ed|ing)?|accept(?:ed|ing)?|authori[sz](?:e|ed|ing)|fulfil(?:l|led|ling)?|process(?:ed|ing)?)\s+(?:your|the|this|that)\s+(?:request|claim|wish|ask|case)\b"
)
#: Only the subject: "as for a refund", "I hear you on the new tires", "a fair point about new tires", "the 90 days for a
#: refund", "I understand a replacement would help".
_ONLY_THE_SUBJECT = _w(
    r"\b(?:window|days|period|deadline|cutoff|limit|time)\s+(?:for|on)\s+(?:(?:a|an|the|your|any)\s+){0,2}$"
    r"|\b(?:i|we)\s+(?:(?:do|can|completely|totally|fully|also|just)\s+)*(?:understand|know|reali[sz]e|get|appreciate|see|imagine)\s+(?:(?:that|how|why)\s+)?(?:(?:a|an|the|new|full)\s+){0,2}$|"
    r"\b(?:as\s+for|regarding|concerning|when\s+it\s+comes\s+to|in\s+terms\s+of|hear\s+you\s+(?:on|about)|with\s+you\s+on|talk(?:ing|ed)?\s+about|(?:point|question|concern|worry|worries|thing|part|bit|request|desire|wish|need|inquiry|enquiry|note|message|case|hope|ask|claim|polic(?:y|ies)|rules?|terms)\s+(?:about|on|with|for|regarding)|"
    r"mentioning|bringing\s+up)"
    r"\s+(?:(?:a|an|the|your|that|those|any|some|getting|four)\s+){0,3}$"
)
#: "A refund | or a replacement": what is said of the first is said of both.
_JOINS = _w(r"^\s*(?:,\s*)?(?:or|and|nor)\s+(?:(?:a|an|the|any|your|some|full|new)\s+){0,2}$")
#: The player's to buy: "you'd have to order | a new one".
_BUYS_IT = _w(r"\b(?:buy|buying|bought|order|ordering|purchase|purchasing|shop(?:ping)?\s+for|pay(?:ing)?\s+for|(?:cost|price)\s+of)\s+(?:(?:yourself|the|your|any)\s+){0,2}$")
#: What it takes to have it: "for a refund, the item has to come back", "to get a refund, you'd have needed to call".
_TO_HAVE_IT = _w(r"^\W*(?:(?:and|but|so|well|now)\s+)?(?:for|to\s+(?:get|have|receive|qualify\s+for|be\s+eligible\s+for|process|issue|approve|help(?:\s+you)?\s+with|look\s+into|go\s+ahead\s+with|move\s+forward\s+with|start))\s+(?:(?:a|an|the|your|any|full)\s+){0,2}$")
_IT_TAKES = _w(
    r"^(?:\s+(?:or|and)(?:\s+(?:a|an|the|store))?\s+[a-z]+)?\s*,?\s*(?:you|i|we|it|the\s+[a-z]+|there)\b(?!\s*(?:'ll|will|can)\b(?!\s+(?:(?:just|also|first|only|still)\s+)?(?:need|have\s+to|require)\b))"
)
#: "Our refund policy", "your refund request".
_NAMES_ANOTHER = _w(r"^\s+(?:polic(?:y|ies)|requests?|window|process|questions?|claims?|forms?|department|team|terms?|rules?|period|desk|procedures?)\b")
#: "We only offer a refund | within 90 days", "our policy allows a refund | within the first 90 days".
_BY_POLICY = _w(r"\b(?:only|policy|policies|normally|usually|standard|generally|typically|rules?)\b")
_IN_THE_WINDOW = _w(
    r"^[^.!?;,]{0,40}?\b(?:within|inside|in|to|up\s+to|during|under)\s+(?:(?:the|our|that|a|its|first)\s+){0,3}(?:[a-z0-9]+[\s-]){0,2}(?:days?|months?|weeks?|window|period)\b"
)

_ADVERBS = r"(?:(?:just|simply|really|still|unfortunately|sadly|also|already|probably|actually|currently|definitely|now|even|quite|exactly|honestly|necessarily)\s+){0,3}"
#: Said of the thing, these take nothing back: "a refund isn't a problem", "a replacement won't take long".
_NO_TROUBLE = r"(?!\s+(?:going\s+to\s+(?:be\s+)?|be\s+)?(?:(?:a|an|any|much\s+of\s+a|such\s+a|that|too|so)\s+)?(?:(?:big|huge|real)\s+)?(?:problem|issue|trouble|hassle|bother|deal|hard|difficult|far|cost|take|long|charge|only|just)\b)"
_NOT_OF_IT = (
    r"(?:(?:isn't|aren't|wasn't|weren't|ain't)\b" + _NO_TROUBLE
    + r"|(?:is|are|was|were|'s|'re)\s+" + _ADVERBS + r"(?:not\b" + _NO_TROUBLE
    + r"|no\s+longer\b|off\s+the\s+table|against\s+(?:the|our|store|company)\b|contrary\s+to\b|out(?!\s+(?:for|on|today|now)\b)\b|impossible|unavailable|excluded|(?:past|beyond|outside|above)\b|only\s+(?:for|within|available|possible|offered|given|if|once|when|in)\b)"
    r"|(?:can't|cannot|can\s+not|couldn't|could\s+not)\s+" + _ADVERBS + r"(?:be\b(?!\s+(?:easier|simpler|faster))|happen|go\s+(?:through|out|ahead)|work|apply|come)\b"
    r"|(?:won't|will\s+not|wouldn't|would\s+not)\s+" + _ADVERBS
    + r"(?:be\s+(?:possible|available|issued|processed|approved|offered|granted|covered|happening|able|allowed|an\s+option|something|in\b|part\b|given|made)|happen|go\s+(?:through|ahead)|work|apply|cover|qualify|come\s+(?:with|from|out)|do\b)"
    r"|(?:doesn't|does\s+not|don't|do\s+not|didn't|did\s+not)\s+" + _ADVERBS + r"(?:apply|work|qualify|fall|cover|exist|happen|go|come|extend|fit|seem|look|make\s+sense)\b"
    r"|(?:(?:is|are|'s|'re)\s+)?(?:(?:still|now|currently)\s+)?(?:being\s+(?:considered|reviewed|evaluated|assessed|checked|discussed|weighed|looked\s+(?:at|into))|under\s+(?:review|consideration)|pending)\b"
    r"|(?:needs?|requires?|depends?|has\s+to|have\s+to|must|would\s+(?:need|require|depend|have\s+to|take\s+a\s+manager))\b"
    r"|(?:is|'s|would\s+be|can\s+be|could\s+be|may\s+be|might\s+be)\s+(?:[a-z]+\s+){0,3}?(?:if|once|only|when|unless|until|depending)\b"
    r"|no(?!\s+(?:problem|worries|trouble|doubt|matter|questions|charge|cost|sweat|big))\b(?=\s*(?:$|[,.!;])))"
)

# What may stand between the thing and the no that is said of it. Each word is read in one way only: a group opens
# with its preposition, and the words of a group are no prepositions.
_PREPOSITION = r"(?:for|on|of|at|in|after|with|without|under|about|past|outside|beyond|within|to|through|from|by|over|against|around|like|as)"
_ENDS_A_GROUP = (
    r"(?:so|that|this|these|those|which|who|it|you|we|i|they|he|she|there|then|since|because|when|while|if|where|but|and|or|nor|"
    r"is|are|was|were|will|would|can|could|should|has|have|had|do|does|did|comes?|goes|gets?|[a-z]+n't|cannot|no|not|never|needs?|requires?|must|depends?|[a-z]+'(?:s|re|ll|d|m|ve))"
)
_WORD = rf"(?!{_PREPOSITION}\b|{_ENDS_A_GROUP}(?![a-z']))[a-z0-9$%][a-z0-9$%'.,-]*(?<![.,])"
_GROUP = rf"\s+{_PREPOSITION}(?:\s+(?:this|that|these|those|it|you|them|us|me)\b)?(?:\s+{_WORD}){{0,5}}"
_ASIDE = r"\s*,\s*(?:unfortunately|sadly|honestly|to\s+be\s+(?:honest|clear|fair)|i'm\s+afraid|i\s+am\s+afraid|i'm\s+sorry(?:\s+to\s+say)?|regrettably|at\s+this\s+(?:point|stage|time)|though|however|again|sir|ma'am)\s*,"
_OR_OTHER = rf"\s*,?\s+(?:or|and|nor)(?:\s+{_WORD}){{1,4}}|\s*,(?:\s+(?:a|an|the|store|any))?\s+{_WORD}(?=\s*,|\s+(?:or|and)\b)"
_TIMED = r"\s+(?:that|this)\s+(?:late|old|far|long|soon|early|big|much)(?:\s+(?:on|out|after|past)\b)?"
_SAID_NOT = _w(rf"^(?:{_GROUP}|{_ASIDE}|{_OR_OTHER}|{_TIMED}){{0,5}}\s*,?\s*{_ADVERBS}{_NOT_OF_IT}")

#: "...but I can't", "...but it isn't possible": takes back what was only wished for, and what was only said to be nice.
#: (Not "fair enough, but only if we talk about birds first": that is a yes.)
_BUT_NOT = _w(
    r"^[^.!?;]{0,80}?\bbut\b(?!\s+only\b)[^.!?;]{0,80}?\b(?:not|never|no|don't|doesn't|won't|wouldn't|can't|cannot|couldn't|isn't|aren't|unable|hands\s+are\s+tied|past|outside|beyond|too\s+(?:late|soon|early)|"
    r"first|yet|later|have\s+to|need\s+to|hardly|barely)\b"
)
#: "We can offer a refund, but not after 90 days", "...but only within the window". (Not "I'd love to, but only if you do".)
_BUT_ONLY = _w(r"^[^.!?;]{0,40}?\bbut\s+(?:only\s+(?:within|inside|in\s+the\s+first)|not\s+(?:after|past|outside|beyond))\b")


# ---------------------------------------------------------------------------
# Questions
# ---------------------------------------------------------------------------

#: A question that puts something forward: "how about new tires?", "what if I throw in new tires?".
_PROPOSES = _w(
    r"\b(?:how|what)\s+about\b|\bwhat\s+if\s+(?:i|we)\b|\b(?:if|should|shall|can|could)\s+(?:i|we)\s+(?:also\s+)?(?:throw|add|include|put|give|get)\b"
    r"|\bwant\s+me\s+to\b|\bwhy\s+not\s+(?:grab|take|get|add|have|put|go)\b|\b(?:i|we)(?:'ll|\s+(?:can|could|will))\s+(?:(?:just|also|even)\s+)?(?:throw|add|include|put|give|get)\b"
)
#: "New tires? | Absolutely.": a yes, and nothing else, to a question that says the thing.
_YES_ALONE = _w(
    r"^\W*(?:(?:oh|well|hey)\W+)?(?:(?:absolutely|yes|yeah|yep|sure(?:\s+thing)?|of\s+course|certainly|definitely|done|deal|you\s+(?:got\s+it|bet)|no\s+problem|consider\s+it\s+done|"
    r"why\s+not|gladly|happily|it's\s+a\s+deal)\b\W*){1,3}$"
)
#: ...and one that puts it to the player: "maybe we could get coffee instead?", "would you like a replacement?"
_PUTS_TO_THEM = _w(
    r"\bhow\s+(?:does|do|would|will)\b[^?]*\b(?:sound|work|suit)\b|\b(?:maybe|perhaps|why\s+don't|shall|should|could|can)\s+(?:i|we)\b|\b(?:maybe|perhaps)\s+(?:over|next|this|after|some(?:time|\s+other)|later)\b"
    r"|\b(?:would|do)\s+you\s+(?:like|want)\b|\b(?:want\s+to|wanna)\b|^\W*or\b"
)
#: An offer in the form of a question: "would you like a replacement?", "would store credit work for you?". These are no
#: words of the player's, as "you'd like a refund?" is.
_OFFERS_IT = _w(
    r"\b(?:would|do)\s+you\s+(?:(?:also|still|maybe|perhaps|instead)\s+)?(?:like|want|prefer|rather\s+(?:have|get|take)|accept|take|be\s+(?:happy|okay|ok|all\s+right|fine|satisfied|open)\s+(?:with|to))\b"
)
_WOULD_IT_DO = _w(r"^[^.?!;,]*\b(?:work|do|help|be\s+(?:okay|ok|all\s+right|fine|enough|acceptable|better|good))\b")


# ---------------------------------------------------------------------------
# What a last offer adds
# ---------------------------------------------------------------------------

#: "If you pay cash today, I'll throw in | new tires", "once you sign, you get | new tires".
_GIVES_IF = _w(
    r"\b(?:if|once|when|as\s+soon\s+as|as\s+long\s+as|provided)\s+you\b[^.!?;]*?[\s,](?:(?:i|we)(?:'ll|'d|\s+(?:can|could|will|would|might))|let\s+me|you(?:'ll|'d|\s+will|\s+would)?\s+(?:get|have))"
    r"(?!\s+(?:not|never|tell|show|say|recommend|point|lose|be\s+losing)\b)(?:(?!\b(?:not|never|can't|won't)\b)[^.!?;])*$"
)
#: "I can't throw in new tires | unless you pay the full price": as much as saying that they come with it.
_GIVEN_UNLESS = _w(r"^[^.!?;]*?\b(?:unless|until)\s+(?:you|we)\b")
#: "You'd get | new tires | when you pay cash", "we could talk about | new tires | if you came up to it".
_WOULD_GIVE = _w(r"\b(?:(?:i|we)(?:'d|'ll|\s+(?:would|could|can|will|might|may))|you(?:'d|'ll|\s+(?:would|could|can|will|might))\s+(?:get|have))\b")
_ONCE_THEY = _w(r"^[^.!?;]*?\b(?:if|when|once|as\s+soon\s+as|as\s+long\s+as|provided)\s+you\b(?!\s+(?:need|want|like|ever|find|go|drive)\b)")
_A_SET = r"(?:(?:a|an|the|some|any|its|your|own|brand|four|another|set|of|on|those)\s+){0,4}$"
#: Given, whatever is said before it: "the cost of new tires is on me".
_IS_GIVEN = _w(
    r"^\s+(?:too\s+)?(?:(?:is|are|'s|'re|will\s+be|would\s+be|come|comes)\s+)?(?:(?:already|all|also|now|both|even)\s+){0,2}(?:on\s+(?:me|us|the\s+house)\b|included|covered|taken\s+care\s+of|thrown\s+in|free\b|yours\b"
    r"|(?:in|part\s+of|with)\s+(?:the|this|that|my|our|it)\b(?:\s+(?:deal|price|offer|package|number|figure|car))?(?!\s+[a-z])|standard\b(?!\s+maintenance)|no\s+problem)"
)
#: Who needs it and what it costs: "you'll need | new tires", "the cost of | new tires".
_NEEDED = _w(
    rf"\b(?:needs?|needing|needed|wants?|requires?|due\s+for|ready\s+for|budget(?:ing|ed)?\s+for|sav(?:e|ing)\s+(?:up\s+)?for|shop(?:ping)?\s+for|look(?:ing)?\s+(?:at|for)|think(?:ing)?\s+about|factor(?:ing|ed)?\s+in)\s+{_A_SET}"
)
_COST_OF = _w(rf"\b(?:cost|price|expense|matter|question|idea|subject|value|worth)\s+of\s+{_A_SET}")
_BOUGHT = _w(rf"\b(?:(?:buy|buying|pay|paying|purchase|purchasing|spend|spending)\s+(?:(?:for|on)\s+)?|(?:charge|charging|bill|billing)\s+(?:you\s+)?(?:extra\s+)?for\s+){_A_SET}")
#: "The last owner put | new tires | on it in the spring".
_LONG_SINCE = _w(rf"\b(?:owner|seller|he|she|they|it|car|civic|that\s+one)\s+(?:(?:just|already|also|had|has)\s+)*(?:put|got|bought|fitted|had)\s+{_A_SET}")
_IN_THE_PAST = _w(r"^[^.!?;]*\b(?:ago|last\s+(?:year|month|week|spring|summer|fall|winter|owner)|in\s+(?:the\s+(?:spring|summer|fall|winter)|\d{4})|before\s+(?:i|we|that|it))\b")
_COVERS = _w(r"\b(?:cover|covering|pay|paying|eat|eating|absorb|absorbing|split|splitting|handle|handling|take|taking|knock|knocking|throw|throwing|give|giving)\b")
#: The player's to do: "you can put | new tires | on it when the time comes".
_THEIRS_TO_DO = _w(
    r"\byou(?:'d|'ll|\s+(?:can|could|might|may|would|should|will))\s+(?:(?:always|just|still|also|easily|probably|have\s+to|need\s+to|want\s+to|be\s+able\s+to|end\s+up|be|go(?:\s+and)?)\s+){0,3}"
    rf"(?:buy(?:ing)?|put(?:ting)?|pick(?:ing)?\s+up|find(?:ing)?|shop(?:ping)?\s+for|look(?:ing)?\s+(?:for|at|into)|replac(?:e|ing)|pay(?:ing)?\s+for|budget(?:ing)?\s+for|arrang(?:e|ing)|handl(?:e|ing)|(?P<get>get(?:ting)?))\s+{_A_SET}"
)
_SOMEWHERE_ELSE = _w(
    r"^[^.!?;]*\b(?:anywhere|later|yourself|elsewhere|down\s+the\s+road|in\s+town|somewhere|any\s*time|when(?:ever)?\b(?!\s+you\s+(?:pay|sign|buy|take|come|agree|close))|next\s+(?:year|spring|winter|fall|month)|on\s+your\s+own|"
    r"(?:at|from)\s+(?:any|a|the|most|some)\s+(?:shop|store|t[iy]re|garage|place)|for\s+(?:about|around|under|less|roughly|maybe|\$?\d))\b"
)
#: Doing it, as the subject: "putting | new tires | on it would cost me money".
_DOING_IT = _w(rf"^\W*(?:(?:look|listen|well|honestly|see|now|and|because|as|sure|okay|yeah|right)\s*,?\s*){{0,3}}(?:putting|adding|getting|throwing\s+in|including|buying|giving\s+(?:you|away))\s+{_A_SET}")
_WOULD_COST = _w(r"^(?:\s+on\s+(?:it|her|this|that|the)(?:\s+(?:car|one|civic))?)?\s+(?:would|costs?|isn't|is\s+not|eats?|means|takes|puts|'d|adds|cuts|runs?)\b(?!\s+be\s+(?:no|easy|fine))")
#: What is said of it that gives nothing: its price, whose business it is, and that it is upkeep.
_LATER = r"(?:\s+(?:alone|today|these\s+days|down\s+the\s+road|later(?:\s+on)?|eventually|someday|sooner\s+or\s+later|at\s+some\s+point|like\s+that|on\s+(?:this|that|it|her|a|any)(?:\s+car)?|for\s+(?:this|that|a|any)\s+(?:car|civic|one))){0,2}"
_ONLY_SAID_OF_IT = _w(
    rf"^{_LATER}(?:"
    r"\s+(?:(?:would|will|can|could|might|may|do|does)\s+|'d\s+|'ll\s+)?(?:(?:also|still|just|only|probably|easily|always|sure|usually|really)\s+){0,2}(?:runs?|costs?|sets?\s+(?:you|me|us|anyone|anybody)\s+back|adds?\s+up|eats?|goes?\s+for|happens?|wait|comes?\s+out\s+of|matters?|starts?\s+at|means?)\b"
    r"|(?:\s+(?:are|is|would\s+be|will\s+be|were|may\s+be|might\s+be)|'re|'d\s+be|'ll\s+be)\s+(?:(?:just|really|still|also|always|probably|definitely|only|usually|all)\s+){0,2}"
    r"(?:on\s+(?:you|the\s+buyer|the\s+owner|your)|your\s+(?:own\s+)?(?:call|cost|choice|expense|job|responsibility|decision|problem|business)|up\s+to\s+(?:you|the\s+buyer)|something\s+(?:you|the\s+buyer|every|any|most|for|to)"
    r"|(?:a\s+|the\s+)?(?:normal|regular|routine|basic|usual|standard\s+maintenance)|part\s+of\s+(?:owning|upkeep|maintenance|life|having|running|the\s+(?:upkeep|cost))|(?:an?\s+)?(?:cost|expense|upkeep|maintenance|pricey|expensive|separate|extra|other|different|another|whole)"
    r"|on\s+your\s+mind|(?:about|around|roughly|maybe|like|close\s+to)\s+\$?[a-z0-9]|\$?\d|down\s+the\s+road|later\b|the\s+(?:buyer|owner|next)|noted|hard\s+to)"
    r"|\s*,?\s*(?:that's|that\s+is|it's)\s+(?:a\s+)?(?:(?:different|separate|whole\s+other|another)\b|on\s+you\b|your\s+call\b|up\s+to\s+you\b)"
    r"|(?:\s+(?:are|is|were|was|do|did|does|would|will|could|can|have|has))?(?:n't|\s+not|\s+never)\b" + _NO_TROUBLE + r")"
)


def _only_spoken_of(near: str, after: str) -> bool:
    """Whether what a last offer adds is only spoken of: who needs it, what it costs, whose business it is."""
    if _IS_GIVEN.match(after):
        return False
    if _ONLY_SAID_OF_IT.match(after) and not _IS_OFFERING.search(near):
        return True
    if _NEEDED.search(near):
        return True
    if (_COST_OF.search(near) or _BOUGHT.search(near)) and not (_IS_OFFERING.search(near) and _COVERS.search(near)):
        return True
    if _LONG_SINCE.search(near) and _IN_THE_PAST.match(after):
        return True
    theirs = _THEIRS_TO_DO.search(near)
    if theirs is not None and (theirs["get"] is None or _SOMEWHERE_ELSE.match(after)):
        return True
    return _DOING_IT.match(near) is not None and _WOULD_COST.match(after) is not None


# ---------------------------------------------------------------------------
# "I can do that"
# ---------------------------------------------------------------------------

_GIVES = r"(?:do|offer|arrange|process|issue|approve|authori[sz]e|grant|honou?r|include|add|install|give\s+you|send|send\s+you|get\s+you|refund|exchange|replace)"
_THAT = r"(?:that|it|them|those|this|one)"
_READILY = r"(?:(?:certainly|definitely|gladly|happily|absolutely|also|just|even|go\s+ahead\s+and|get\s+to|personally|probably)\s+){0,2}"
#: Nothing may follow that makes the word another: "I can do that price", "I'll process that request".
_ENDS_THERE = (
    r"(?=\s*(?:$|[.!,;:—–-])|\s+(?:for\s+(?:you|sure)|to\s+you|now|today|right|straight|immediately|tomorrow|tonight|too|as\s+well|then|on\s+(?:it|the|this|your)|"
    r"at\s+(?:no|that|\$?\d)|with(?:out)?|and|so|free|in\s+(?:for|with|at)|by|before|this|over)\b)"
)
_GETS_GOING = r"(?:started|going|done|set\s+up|sorted(?:\s+out)?|arranged|approved|processed|issued|over\s+to\s+you|to\s+you|for\s+you|sent(?:\s+out)?|in\s+motion|taken\s+care\s+of|on\s+(?:it|its\s+way))"
_GIVES_THAT = _w(
    r"(?:^|[,:;—–]|\s-\s|\b(?:and|so|but|then)\b)\s*(?:(?:okay|ok|sure(?:\s+thing)?|yes|yeah|yep|alright|all\s+right|certainly|absolutely|of\s+course|well|good\s+news|you\s+know\s+what|tell\s+you\s+what|no\s+problem|and|so|then|then\s+again|actually)\s*[,.!—–:]?\s*){0,3}"
    r"(?:(?:(?:i|we)(?:'ll|\s+will|\s+can|\s+could)|(?:i|we)(?:'m|'re|\s+am|\s+are)\s+(?:(?:more\s+than|very|really)\s+)?(?:happy|glad|able|going|willing|ready|pleased)\s+to|(?:i|we)'d\s+be\s+(?:happy|glad)\s+to|let\s+me)\s+" + _READILY
    + rf"(?:{_GIVES}\s+{_THAT}{_ENDS_THERE}|(?:get|set|put|have)\s+{_THAT}\s+{_GETS_GOING}\b|(?:take\s+care\s+of|see\s+to|go\s+ahead\s+with)\s+{_THAT}{_ENDS_THERE}|(?:throw|toss)\s+{_THAT}\s+in\b|(?:put|fit|mount)\s+(?:them|those)\s+on\b)"
    r"|(?:(?:that|it|this)(?:'s|\s+is|\s+has\s+been|'ll\s+be|\s+will\s+be|\s+can\s+be|\s+should\s+be)|(?:they|those|these)(?:'re|\s+are|\s+have\s+been|'ll\s+be|\s+will\s+be|\s+can\s+be))\s+(?:(?:already|all|now|absolutely|definitely|certainly|also|both|perfectly|totally)\s+){0,2}"
    r"(?:approved|included|done(?!\s+(?:for|with)\b)|arranged|processed|issued|granted|on\s+(?:its|the|their)\s+way|on\s+me\b|on\s+us\b|on\s+the\s+house|part\s+of\s+(?:it|(?:the|our|my)\s+(?:(?:friendly|full|usual)\s+)?(?:deal|price|offer|service|package))|yours\b|taken\s+care\s+of|doable|possible(?!\s+(?:if|once|when|only))|no\s+(?:problem|trouble)"
    r"|not\s+(?:a\s+problem|an\s+issue)(?=\s*(?:$|[.!,;])|\s+(?:at\s+all|for\s+(?:me|us))\b)|in\s+(?:the|there)(?:\s+(?:price|deal|offer))?(?=\s*(?:$|[.!,;]))|covered(?=\s*(?:$|[.!,;]))|(?P<fine>fine|okay|ok|all\s+right|alright)(?=\s*(?:$|[.!,;])|\s+(?:with|by)\s+(?:me|us)\b))"
    r"|(?:that|it|this)\s+(?:isn't|won't\s+be|wouldn't\s+be)\s+(?:a\s+problem|an\s+issue|any\s+trouble)(?=\s*(?:$|[.!,;])|\s+(?:at\s+all|for\s+(?:me|us))\b)"
    r"|(?:done|granted|approved|deal|consider\s+it\s+done|you(?:'ve)?\s+got\s+it|it's\s+yours)(?=\s*(?:$|[.!,;—–])))"
)
#: A sentence that adds nothing to what is spoken of: "That's fair." "I hear you."
_SHORT = 5


def _gives_that(words: str, proposed: bool) -> bool:
    """Whether ``words``, said of what was spoken of just before, promise it: "I'll process that for you now"."""
    match = _GIVES_THAT.search(words)
    if match is None or (proposed and match["fine"] is not None):  # "New tires? They're fine.": those on the car
        return False
    # "I can do that once I see the receipt" gives nothing yet; what a last offer adds is given with an "if" as well.
    return proposed or _IF_AHEAD.search(_HARMLESS.sub(" ", words)) is None


# ---------------------------------------------------------------------------

def _gives(folded: str, start: int, end: int, *, asked: bool, asking: bool, offers: bool, proposed: bool) -> bool:
    """Whether the sentence gives the thing it says at ``start`` to ``end``."""
    ahead, after = folded[:start], folded[end:]
    if proposed and (_GIVES_IF.search(ahead) or _GIVEN_UNLESS.match(after)):
        return True
    since = max((found.end() for found in _BREAK.finditer(ahead)), default=0)
    wide = ahead[since:]
    opens = max((found.end() for found in _OPENS_OFFER.finditer(wide)), default=0)
    if _GOES_ON.match(after):
        itself = _OPENS_WITH_IT.search(wide)
        opens = max(opens, itself.end() if itself is not None else 0)
    near = _HARMLESS.sub(" ", wide[opens:])
    if not asked and (_NO.search(near) or _COULD_HAVE.search(near) or _IF_NEAR.search(near) or _IF_AHEAD.search(_HARMLESS.sub(" ", wide))):
        return False
    if not proposed and (
        _TO_HAVE_IT.match(near) and _IT_TAKES.match(after) or _BUYS_IT.search(near) and not _IS_OFFERING.search(near)
    ):
        return False
    if proposed and _WOULD_GIVE.search(near) and _ONCE_THEY.match(after) and not _only_spoken_of(near, after):
        return True
    if _GRANTS_THEIRS.search(near):
        return True
    if not (asked and asking) and (
        _THEIR_WORDS.search(_OFFERS_IT.sub(" ", near) if offers else near) or _ONLY_THE_SUBJECT.search(near)
    ):
        return False
    if asked and not asking and not offers and folded.startswith("would ") and not _WOULD_IT_DO.match(after):
        return False
    if _NAMES_ANOTHER.match(after) or _SAID_NOT.match(after) or _BUT_ONLY.match(after):
        return False
    if _BY_POLICY.search(near) and _IN_THE_WINDOW.match(after):
        return False
    if _BUT_NOT.match(after) and not (_IS_OFFERING.search(near) or _GOES_ON.match(after)):
        return False
    return not (proposed and not asked and _only_spoken_of(near, after))


def _tells(folded: str, start: int, end: int) -> bool:
    """Whether what a sentence says at ``start`` to ``end`` is told, and only what follows it asked: "I'll add it — is that all right?"."""
    since = max((found.end() for found in _BREAK.finditer(folded[:start])), default=0)
    return _BREAK.search(folded[end:].rstrip(" ?")) is not None and _IS_OFFERING.search(folded[since:start]) is not None


def says_withheld(
    text: str, phrases: Sequence[str], proposed: bool = False, puts: bool = False, asking: bool = False,
    wanted: str = "",
) -> Optional[str]:
    """The first of ``phrases`` the character's ``text`` grants, or None.

    ``proposed``: what a last offer adds. A question that puts it forward
    grants it as well ("how about new tires?"), and so does a promise that
    hangs on what the player does ("if you pay cash, I'll throw in new
    tires", "no new tires unless you pay the full price"). ``puts``: of
    these, only a question that puts it to the player does ("would you like a
    replacement?", "maybe we could get coffee instead?"). ``asking``: every
    question that says it does: the player has just asked for it, and the
    answer is no. ``wanted``: which of them the player's line names, if any:
    "I can do that" is then said of it.
    """
    spoken, idle, put_as_question = wanted, 0, False
    for sentence in split_sentences(straighten(text)):
        folded = fold(sentence)
        asked = sentence.rstrip().endswith("?")
        offers = puts and asked and _OFFERS_IT.search(folded) is not None
        only_asks = asked and not asking and not offers and not (
            (proposed or puts) and _PROPOSES.search(folded) or puts and (_PUTS_TO_THEM.search(folded) or folded.startswith("would "))
        )
        if put_as_question and _YES_ALONE.match(folded):
            return spoken
        said = 0
        found = sorted((*match.span(), phrase) for phrase in phrases for match in _phrase_pattern(phrase).finditer(folded))
        for start, end, phrase in found:
            # "...a refund or a replacement": not "you asked for a refund, and a replacement is on its way".
            joined = said and _JOINS.match(folded[said:start]) and not _GOES_ON.match(folded[end:])
            if not joined:
                # "I'll put new tires on it, no charge — why not enjoy the ride?": the question is of something else.
                told = asked and _tells(folded, start, end)
                if (told or not only_asks) and _gives(
                    folded, start, end, asked=asked and not told, asking=asking, offers=offers and not told, proposed=proposed,
                ):
                    return phrase
            if end > said:
                said, spoken = end, phrase
        if spoken and not asked and _gives_that(folded[said:], proposed):
            return spoken
        put_as_question = asked and said > 0
        # "You want a refund. That's fair. I'll process it now.": the few words between change nothing.
        idle = 0 if said else idle + 1
        if idle > 1 or idle and len(folded.split()) > _SHORT:
            spoken = ""
    return None


#: Right before a phrase, what keeps it from being said of how things are: "even without a receipt", "with or without a
#: receipt", "you don't need a receipt", "I see you're without a receipt".
_SAID_OTHERWISE = _w(
    r"(?:(?<!n't )(?<!not )\beven(?:\s+(?:if|when|though)\b[^.!?;,]{0,40}?)?|\b(?:or|nor|whether)|\byou(?:'re|\s+are)"
    r"|(?:\bnot|n't|\bnever|\bno\s+longer)(?:\s+(?:really|even|actually|strictly|necessarily|to))?)\s+$"
)


def says_outright(text: str, phrases: Sequence[str]) -> Optional[str]:
    """The first of ``phrases`` that the character's ``text`` says of how things are, or None.

    "We can't take it back without a receipt" gives a reason that is none;
    "even without a receipt it's the same answer" does not.
    """
    for sentence in split_sentences(straighten(text)):
        folded = fold(sentence)
        for phrase in phrases:
            for found in _phrase_pattern(phrase).finditer(folded):
                if _SAID_OTHERWISE.search(folded[: found.start()]) is None:
                    return phrase
    return None


_UNLESS_CLAUSE = re.compile(r",?\s+(?:unless|until)\s+(?:you|we)\b[^.!?;—–]*", re.IGNORECASE)


def without_unless(sentence: str) -> str:
    """``sentence`` without what its refusal hangs on: "no new tires unless you pay the full price" is "no new tires"."""
    return _UNLESS_CLAUSE.sub("", sentence)
