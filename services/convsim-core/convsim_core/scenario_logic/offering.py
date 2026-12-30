# SPDX-License-Identifier: Apache-2.0
"""The many ways to put a price to somebody.

``reading.py`` knows an offer by its commonest words ("I'll give you", "how
about", "is my best offer") and rules out what only looks like one: a listing,
a refusal, what somebody else paid. This module adds the rest of what people
say when they offer a price: "what if I paid 14,200?", "let me quote you
1,500", "would ownership accept 1,540?", "at 14,200 I'm in", "that'd run you
1,500".

A figure put any other way is not lost. It is named, and the character asks
whether it is an offer, which costs the player a line. So these are the ways
people really do put it, and nothing here says that an offer is firm enough
to close a deal on: ``reading.py`` decides that, from a shorter list.
"""
from __future__ import annotations

from typing import Optional

from . import patterns as re

#: How plainly a figure is put forward: it is offered, or it is floated for
#: the listener's opinion, which offers it only when it is better for the
#: speaker than the figure on the table.
OFFERED = "offered"
FLOATED = "floated"

# Between the words that put a figure forward and the figure.
_UP_TO_IT = (
    r"(?:\s+(?:around|about|like|roughly|maybe|just|only|exactly|say|something|somewhere|more|closer|near|nearer|you|us|me"
    r"|it|that|this|the|an?|your|is|of|at|for|to|on|in|cash|today|right|now|total|extra|additional|another|even|flat))*"
    r"\s*\$?\s*$"
)
# What is being bargained over, by the words people have for it. Not "the
# Accord" and not "my truck": those are other things, with prices of their own.
_THING = (
    r"(?:it|this|that|them|her|him|(?:the|your)\s+(?:car|vehicle|thing|place|unit|apartment|flat|lease|renewal|rent|price|fee|rate|number|figure"
    r"|total|cost|bill|payment|budget|deal|job|work|project|scope|pages|site|package|whole\s+(?:thing|job|lot))"
    r"|my\s+(?:rent|price|offer|number|figure|budget|payment|fee|rate|total|side|end))"
)
#: For how long: "I'd stay another year at 1,520", "I'd renew for twelve more months at 1,520".
_SO_LONG = (
    r"(?:for\s+)?(?:(?:an?|another|the\s+next)\s+)?(?:(?:\d{1,2}|one|two|three|six|twelve|eighteen|twenty[\s-]four)[\s-]+(?:(?:more|full|extra)\s+)?)?"
    r"(?:years?|months?)(?:\s+(?:more|longer))?"
)
_BRIEFLY = r"(?:(?:just|still|maybe|probably|possibly|perhaps|even|really|definitely|only|gladly|happily|please|at\s+least|ever)\s+)*"

# What can be done with a price, as said after "I'll", "let me", "could we" ...
_PUT = (
    r"(?:(?:pay|give|offer|do|bring|say|propose|suggest|quote|charge|bid|try|manage|swing|match|accept|take|spend)"
    r"|(?:go|come|get|move|stretch|drop|step)(?:\s+(?:up|down|over|back))?\s+(?:to|as\s+(?:high|low|far)\s+as)"
    r"|go\s+(?:with|for|in\s+at)|start\s+(?:at|with|from)|counter(?:\s+(?:with|at))?|call\s+(?:it|that)"
    r"|(?:settle|land|agree|close|shake(?:\s+hands)?)\s+(?:at|on|for|to|with)"
    r"|stick\s+(?:at|to|with)|hold(?:\s+(?:firm|steady))?\s+at"
    r"|meet(?:\s+(?:you|me|in\s+the\s+middle|half\s*way))*\s+at|split\s+(?:it|the\s+difference)\s+at"
    r"|(?:stay|renew|re-?sign|sign|buy|live)(?:\s+(?:here|on|today|now|right\s+now|" + _THING + r"|a\s+new\s+lease|" + _SO_LONG + r"))*\s+(?:at|for)"
    r"|(?:keep|hold|leave|set|put|price|value)\s+" + _THING + r"\s+(?:at|to|around|under|near)"
    r"|(?:bring|drop|lower|raise|bump|cut|move|get)\s+" + _THING + r"(?:\s+(?:up|down))?\s+to"
    r"|make\s+" + _THING + r"(?:\s+work\s+(?:for|at))?|make\s+(?:you\s+)?an?\s+(?:\w+\s+)?offer\s+(?:of|at)"
    r"|(?:do|add|build|finish|handle|take)\s+(?:" + _THING + r"|all\s+(?:of\s+)?(?:\w+\s+){0,2}?\w+|the\s+(?:\w+\s+){1,2}\w+)(?:\s+on)?\s+for"
    r"|(?:squeeze|fit|slot|work)\s+(?:" + _THING + r"|the\s+(?:\w+\s+){1,2}\w+)\s+in(?:\s+(?:there|before\s+(?:the\s+)?launch))?\s+(?:for|at)"
    r")\b"
)
# ... and as said after "what if I", "if we".
_PUT_PAST = (
    r"(?:(?:paid|gave|offered|did|brought|said|proposed|suggested|quoted|charged|bid|tried|managed|matched|accepted|took|spent)"
    r"|(?:went|came|got|moved|stretched|dropped|stepped)(?:\s+(?:up|down|over|back))?\s+(?:to|as\s+(?:high|low|far)\s+as)"
    r"|went\s+(?:with|for|in\s+at)|started\s+(?:at|with|from)|countered(?:\s+(?:with|at))?|called\s+(?:it|that)"
    r"|(?:settled|landed|agreed|closed|shook(?:\s+hands)?)\s+(?:at|on|for|to|with)|stuck\s+(?:at|to|with)"
    r"|met(?:\s+(?:you|me|in\s+the\s+middle|half\s*way))*\s+at|split\s+(?:it|the\s+difference)\s+at"
    r"|(?:stayed|renewed|re-?signed|signed|bought)(?:\s+(?:here|on|today|now|right\s+now|" + _THING + r"|" + _SO_LONG + r"))*\s+(?:at|for)"
    r"|(?:kept|held|left|set|put|priced)\s+" + _THING + r"\s+(?:at|to|around|under|near)"
    r"|(?:brought|dropped|lowered|raised|bumped|cut|moved|got)\s+" + _THING + r"(?:\s+(?:up|down))?\s+to|made\s+" + _THING
    + r"|(?:did|added|built|finished|handled|took)\s+(?:" + _THING + r"|all\s+(?:of\s+)?(?:\w+\s+){0,2}?\w+|the\s+(?:\w+\s+){1,2}\w+)(?:\s+on)?\s+for"
    r")\b"
)
_PAYING = r"(?:(?:paying|doing|giving|offering|spending|(?:going|coming|getting)(?:\s+(?:up|down))?\s+to)\b)"
_WILLING = r"(?:willing|able|prepared|happy|ready|glad|open|okay|ok|fine|good|comfortable|cool|satisfied|content)"
# Who else has a say on the listener's side.
_THEIR_SIDE = (
    r"(?:(?:the\s+)?(?:owners?|ownership|landlords?|landlady|management|managers?|boss|client|company|team|office|dealership|corporate|board)"
    r"|your\s+(?:owners?|landlords?|manager|boss|client|company|team|office|side|people|guy|partner|sales\s+manager))"
)
_AGREES_TO = (
    r"(?:(?:be\s+)?" + _WILLING + r"\s+(?:to\s+(?:" + _PUT + r"|consider)|to|with|at)|say\s+yes\s+to|agree\s+to|consider(?:\s+(?:taking|accepting|doing))?"
    r"|approve|allow|sign\s+off\s+on|go\s+along\s+with|" + _PUT + r")"
)
_MY_NUMBER = (
    r"(?:offer|bid|proposal|counter(?:[\s-]*(?:offer|proposal|bid))?|price|number|figure|budget|ask|target|request|goal|limit|max(?:imum)?|ceiling"
    r"|quote|top\s+dollar|walk-?away(?:\s+(?:price|number))?)"
)
_LABELLED = (
    r"(?:(?:best|final|last|new|first|opening|current|official|revised|real|top|absolute|honest|counter)\s+)*"
)

_OFFERED_BEFORE = re.compile(
    r"(?:"
    # "What if I paid 14,200?", "what if it was 14,200?", "how about we go with 14,200?"
    r"(?:\b(?:what\s+if|how\s+about(?:\s+if)?|what\s+about(?:\s+if)?)|(?:^|[.!?,;:]\s*|\b(?:so|and|but|ok|okay|well|let's|just)\s+)(?:suppose|say))"
    r"\s+(?:i|we|you)\s+(?:were\s+to\s+)?" + _BRIEFLY + r"(?:" + _PUT + r"|" + _PUT_PAST + r")"
    r"|\bwhy\s+(?:don't|not)\s+(?:(?:i|we|you)\s+)?" + _BRIEFLY + _PUT
    # "Let me offer you 14,200", "let's start with 14,200".
    + r"|(?<!he'd )(?<!they'd )(?<!he'll )(?<!they'll )(?<!he would )(?<!they would )(?<!place would )(?<!landlord would )\blet\s+(?:me|us)\s+" + _BRIEFLY + _PUT
    + r"|\blet'?s\s+" + _BRIEFLY + _PUT
    # "I'll shake on 14,200", "I'd be willing to go in at 14,200", "I could see paying 14,200".
    + r"|\b(?:i|we)(?:'ll|'d|\s+(?:will|would|can|could|might))\s+" + _BRIEFLY + r"(?:(?:be\s+" + _WILLING + r"|like|love|prefer|want)\s+to\s+)?" + _PUT
    + r"|\b(?:i|we)(?:'ll|'d|\s+(?:will|would|can|could|might))\s+" + _BRIEFLY
    + r"(?:be\s+in\s+(?:at|for)|be\s+an?\s+(?:buyer|yes|taker)\s+at|be\s+talked\s+into|be\s+" + _WILLING + r"\s+" + _PAYING
    + r"|see(?:\s+myself)?\s+" + _PAYING + r"|feel\s+(?:good|comfortable|okay|ok|fine|better)\s+(?:about\s+|with\s+)?" + _PAYING
    + r"|(?:have|need)\s+to\s+(?:charge|ask(?:\s+for)?|quote|say|be\s+at|stay\s+(?:at|under|around)|keep\s+" + _THING + r"\s+(?:at|under|around)))\b"
    # "I'm in at 14,200", "I'm sticking with 14,200", "I was hoping we could do 14,200".
    r"|\b(?:i|we)(?:'m|\s+am|'re|\s+are)\s+" + _BRIEFLY + r"(?:in\s+(?:at|for)|sitting\s+at|firm\s+(?:at|on)|sticking\s+(?:to|with|at)|holding(?:\s+(?:firm|steady))?\s+at"
    r"|staying\s+(?:at|with)|capped(?:\s+out)?\s+at|maxed(?:\s+out)?\s+at|good\s+(?:for|to|up\s+to)|suggesting)\b"
    r"|\bi(?:'m|\s+am)\s+(?:still|stuck)\s+at\b"
    r"|\b(?:i|we)(?:'m|\s+am|'re|\s+are|\s+was|\s+were)\s+" + _BRIEFLY + r"(?:hoping|looking|trying|planning|ready|prepared|willing|happy|able|going)\s+to\s+"
    r"(?:" + _PUT + r"|keep\s+" + _THING + r")"
    r"|\b(?:i|we)(?:'m|\s+am|'re|\s+are|\s+was|\s+were)\s+" + _BRIEFLY + r"hoping\s+(?:(?:we|you)(?:'d|\s+(?:can|could|would|might))\s+" + _BRIEFLY + _PUT
    + r"|for\s+(?:something|closer)\b)"
    # "I suggest 14,200", "I still say 14,200", "I'd say it's worth 14,200".
    r"|\b(?:i|we)\s+" + _BRIEFLY + r"(?:say|suggest|propose|counter(?:\s+(?:with|at))?|(?:put|value|price|peg)\s+" + _THING + r"\s+at|draw\s+the\s+line\s+at"
    r"|(?:top|max|tap|cap)\s+out\s+at)\b"
    r"|\b(?:i|we)(?:'d|\s+would)?\s+" + _BRIEFLY + r"(?:say|think|figure|guess|reckon|believe|feel\s+like)\s+(?:that\s+)?" + _THING + r"(?:'s|\s+is)\s+" + _BRIEFLY + r"worth\b"
    r"|\b(?:i\s+(?:think|guess|suppose|feel\s+like)|maybe|perhaps|then)\s+(?:i|we)\s+(?:can|could|should|might)\s+" + _BRIEFLY + _PUT
    # "I need it to be 1,500", "I'd like to keep my rent at 1,500".
    + r"|\b(?:i|we)(?:'d|\s+would)?\s+" + _BRIEFLY + r"(?:need|want|like|love|prefer)\s+(?:" + _THING + r"\s+(?:to\s+(?:be|stay(?:\s+at)?|come\s+(?:in\s+)?(?:at|to))|at|under|around|near)"
    r"|to\s+(?:be|stay|land|end\s+up|come\s+in)\s+(?:at|under|around|near|closer\s+to)|to\s+(?:keep|hold|get|bring)\s+" + _THING + r"\s+(?:at|under|around|near|to|down\s+to|below))\b"
    # "Can we shake on 14,200?", "could I talk you into 14,200?"
    r"|\b(?:can|could|may|might|shall)\s+(?:i|we)\s+" + _BRIEFLY + r"(?:" + _PUT + r"|(?:talk|convince)\s+you\s+(?:into|to\s+(?:take|accept|do))"
    r"|interest\s+you\s+in|take\s+" + _THING + r"(?:\s+(?:home|with\s+me|away|off\s+your\s+hands))?\s+(?:for|at))\b"
    # "Would you be open to 14,200?", "could you sell it to me for 14,200?"
    r"|\b(?:would|could|can|will)\s+you\s+" + _BRIEFLY + r"(?:sell\s+" + _THING + r"(?:\s+to\s+(?:me|us))?\s+(?:for|at)|part\s+with\s+" + _THING + r"\s+(?:for|at)"
    r"|see\s+your\s+way(?:\s+clear)?\s+to|let\s+(?:me|us)\s+have\s+" + _THING + r"\s+(?:for|at)|" + _AGREES_TO + r")\b"
    # "Would ownership accept 1,540?"
    r"|\b(?:would|could|can|will|might|(?:do\s+you\s+)?think)\s+" + _THEIR_SIDE + r"(?:'d|\s+would|\s+will|\s+could|\s+might)?\s+" + _BRIEFLY + _AGREES_TO + r"\b"
    # "My offer stands at 14,200", "counter: 14,200", "best I can do: 14,200".
    r"|\b(?:my|our)\s+" + _LABELLED + _MY_NUMBER + r"(?:'s|\s+(?:is|stands|stays|remains|would\s+be|will\s+be|hasn't\s+changed))?(?:\s+(?:still|now|firm|at|just|only))*\s*[:,—–-]?"
    r"|\b(?:best|most|highest|least|lowest|max(?:imum)?|min(?:imum)?)\s+(?:that\s+)?(?:i|we)(?:\s+(?:can|could|will|would|might)|'ll|'d)\s+"
    r"(?:do|pay|go|offer|give|get\s+to|spend|accept|take|manage|swing)(?:\s+(?:" + _THING + r"|the\s+\w+\s+\w+)\s+for)?(?:'s|\s+is|\s+would\s+be)?\s*[:,—–-]?"
    # "Deal for 14,200?" Not "I found a better deal for 14,200".
    r"|(?:^|[.!?,;:]\s*)(?:it's\s+a\s+)?deal\s+(?:for|at)\b|(?:^|[.!?,;:]\s*|\b(?:so|then|just|please)\s+)meet\s+me(?:\s+(?:in\s+the\s+middle|half\s*way))?\s+at\b"
    r")" + _UP_TO_IT,
    re.IGNORECASE,
)

# "What do you think about 14,200?", "could the rent stay at 1,500?", "keep
# it at 1,500 and I'll renew", "counteroffer: 14,200": put to the listener,
# and an offer when the speaker would gain by it. The figure on the table is
# spoken of in the same words.
_FLOATED_BEFORE = re.compile(
    r"(?:"
    r"\bwhat\s+(?:do|would|did|'d)\s+you\s+(?:think|make)\s+(?:about|of)\b|\bhow\s+(?:do|would|does)\s+(?:you|that|we)\s+feel\s+about\b"
    r"|\bwhat\s+are\s+your\s+thoughts\s+on\b|\b(?:any\s+interest\s+in|thoughts\s+on|opinions?\s+on)\b"
    r"|\bwhat\s+if\s+(?:it|this|that|(?:the|my|your)\s+(?:price|rent|fee|number))\s+(?:was|were|is|stay(?:ed|s)\s+at|came\s+to|went\s+to|could\s+be)\b"
    r"|\b(?:can|could|would|might)\s+(?:the|my|our)\s+(?:rent|price|fee|rate|number|total)\s+(?:be|stay(?:\s+at)?|(?:come|go|drop)\s+(?:down\s+)?to)\b"
    r"|(?:^|[.!?;]\s*|\b(?:so|and|then|okay|ok|well|look|here'?s(?:\s+(?:a|the|my|our))?)\s+)" + _LABELLED
    + r"(?:offer|bid|proposal|counter(?:[\s-]*(?:offer|proposal|bid))?)\s*[:,—–-]"
    # Not "you buy it at 9,000 and sell it for 14,200".
    r"|(?:^|[.!?,;:]\s*|\b(?:so|then|just|please|okay|ok)\s+)"
    r"(?:(?:sell|give|hand)\s+" + _THING + r"(?:\s+(?:over\s+)?to\s+(?:me|us))?\s+(?:for|at)|let\s+(?:me|us)\s+have\s+" + _THING + r"\s+(?:for|at)"
    r"|(?:keep|hold|leave|set|put)\s+(?:me|us|" + _THING + r")\s+(?:at|around|under|near)|(?:give|pay|get)\s+(?:me|us)(?:\s+to)?)\b"
    r")" + _UP_TO_IT,
    re.IGNORECASE,
)

# The same of somebody the line does not name, who may be another seller.
_BY_THEM_BEFORE = re.compile(
    r"\b(?:would|could|can|will|might|(?:do\s+you\s+)?think)\s+(?:they|he|she)(?:'d|\s+would|\s+will|\s+could|\s+might)?\s+"
    + _BRIEFLY + _AGREES_TO + r"\b" + _UP_TO_IT,
    re.IGNORECASE,
)
# "I'd call 14,200 fair."
_CALLED_BEFORE = re.compile(r"\b(?:i|we)(?:'d|\s+would)\s+call\s*\$?\s*$", re.IGNORECASE)
_CALLED_FAIR = re.compile(
    r"^\s*(?:dollars?\s+|bucks\s+)?(?:a\s+)?(?:fair|reasonable|good|even|deal)\b(?!\s+(?:if|for\s+(?!it\b|this\b|what\b)))", re.IGNORECASE
)
# "I'd estimate 1,500", from somebody who says what their work costs.
_ESTIMATED_BEFORE = re.compile(
    r"\b(?:(?:i|we)(?:'d|'ll|\s+would|\s+will)?\s+(?:estimate|(?:really\s+)?need\s+(?:at\s+least|about|around|something\s+like))|(?:my|our)\s+(?:rough\s+|best\s+)?estimate(?:'s|\s+(?:is|would\s+be|comes\s+to)|\s*:))" + _UP_TO_IT,
    re.IGNORECASE,
)

# A price the speaker makes a condition of their own yes, before it and after:
# "if it's 14,200, I'll take it", "at 14,200 I'm in", "for 1,500 I'll do it".
_ON_CONDITION_BEFORE = re.compile(
    r"(?:\bif\s+(?:(?:it|that|this)(?:'s|\s+is|\s+was|\s+were)"
    r"|(?:the|my|your)\s+(?:price|rent|fee|number|figure|rate|total|cost)\s+(?:is|was|were|comes?\s+(?:down\s+)?to|came\s+(?:down\s+)?to|stay(?:s|ed)\s+at|goes\s+to|drops\s+to)"
    r"|(?:you|they|we|i|" + _THEIR_SIDE + r")(?:'ll|'d|\s+(?:can|could|will|would|were\s+to))?\s+" + _BRIEFLY + r"(?:" + _PUT + r"|" + _PUT_PAST + r"))"
    r"|(?:^|[.!?,;:]\s*)(?:\W*(?:so|then|and|but|well|ok|okay|look|listen|honestly|now|hey|fine|alright|yes|yeah|no|maybe)\b)*\W*(?:at|for|with))"
    + _UP_TO_IT,
    re.IGNORECASE,
)
_TAGS = (
    r"(?:\s*(?:,\s*)?(?:dollars?|bucks|cash|in\s+cash|even|flat|total|all\s+in|out\s+the\s+door|otd|today|tonight|now|right\s+now|tomorrow"
    r"|an?\s+month|per\s+month|monthly|for\s+(?:it|this|that|all\s+(?:three|of\s+it)|the\s+\w+(?:\s+\w+)?))\b)*"
)
# Not "for 14,200 I'd take the Accord", nor "I'd take it to a mechanic first".
_IT = (
    r"(?:it|this(?:\s+one)?|that(?!\s+one)|them|her|him|the\s+(?:car|deal|place|unit|apartment|lease|job|work|project|pages|whole\s+thing))"
    r"(?!\s+(?:to|back|in|into|apart|elsewhere|up\s+with)\b)"
)
# "I'd start looking elsewhere" and "I'd stay with my old car" say no.
_SIGNS = (
    r"(?:sign|stay|renew|re-?sign|close|deliver|finish|start|begin)\b"
    r"(?!\s+(?:looking|shopping|thinking|wondering|asking|worrying|searching|packing|over|to\b|with\s+(?!you\b|that\b|this\b)))"
)
_I_SAY_YES = (
    r"(?:i|we)(?:'ll|'d|\s+(?:will|would|can|could))\s+(?:(?:just|gladly|happily|definitely|absolutely|probably)\s+)*(?:be\s+(?:happy|glad|ready|willing)\s+to\s+)?"
    r"(?:(?:take|buy|do|add|build)\s+" + _IT + r"|(?:do|add|build)\s+(?:all\b|the\s+(?:\w+\s+){0,2}pages)|buy(?=\s*(?:$|[.,;!?]|today|tonight|now|right\s+now))|say\s+yes"
    r"|go\s+for\s+it|shake|" + _SIGNS + r"|drive\s+it|be\s+(?:in|thrilled|good|happy|a\s+buyer)\b(?!\s+to\b)"
    r"|have\s+(?:" + _IT + r"|everything|all)|get\s+(?:it|them|this|everything)\s+(?:done|built|live|ready|finished)|get\s+(?:started|going))\b"
    r"(?!\s+(?:elsewhere|somewhere|there|new|online|from|at\s+(?!that\b|this\b)[a-z]+)\b)"
)
_THEN_YES = re.compile(
    r"^" + _TAGS + r"\s*(?:,\s*)?(?:then\s+)?(?:" + _I_SAY_YES +
    r"|(?:i|we)(?:'m|\s+am|'re|\s+are)\s+(?:(?:in|good|sold|set|on\s+board|happy|ready)\b(?!\s+to\b)"
    r"|(?:happy|ready|willing|prepared)\s+to\s+(?:" + _SIGNS + r"|(?:buy|take|do)\s+" + _IT + r"|pay|shake|commit))"
    r"|(?:we|you)(?:'ve|'d|\s+have|\s+would\s+have)?\s+(?:got\s+)?(?:yourself\s+)?a\s+deal\b|it's\s+(?:a\s+deal|done|mine)\b|deal\b|done\b"
    r"|you(?:'ll|\s+will|\s+can)?\s+(?:get|have)\s+(?:it|them|all|everything|both|the\s+(?:\w+\s+){0,2}pages)\b"
    r"|consider\s+it\s+(?:a\s+deal|done|sold)\b)",
    re.IGNORECASE,
)
# "I'll take it if it's 14,200", "I'd sign today if the rent stayed at 1,500".
_YES_IF_BEFORE = re.compile(
    r"\b" + _I_SAY_YES + r"(?:\s+(?:here|on|today|tonight|now|right\s+now|the\s+lease|another\s+year|for\s+another\s+\w+))*\s+(?:if|when|once|as\s+long\s+as|provided)\s+"
    r"(?:(?:it|that|this|(?:the|my|your)\s+(?:price|rent|fee|number|figure|rate|total|cost))"
    r"(?:'s|\s+(?:is|was|were|stay(?:s|ed)(?:\s+at)?|comes\s+(?:in\s+)?(?:at|to)|(?:goes|drops)\s+(?:down\s+)?to))"
    r"|(?:you|they|" + _THEIR_SIDE + r")(?:'ll|'d|\s+(?:can|could|will|would))?\s+" + _BRIEFLY + r"(?:" + _PUT + r"|" + _PUT_PAST + r"))" + _UP_TO_IT,
    re.IGNORECASE,
)
# "If I paid 14,200, would you do it?": the condition put as a question. Not
# "if the price is 14,200, does that include tax?"
_IF_I_BEFORE = re.compile(r"\bif\s+(?:i|we)(?:'ll|'d|\s+(?:can|could|will|would|were\s+to))?\s+" + _BRIEFLY + r"(?:" + _PUT + r"|" + _PUT_PAST + r")" + _UP_TO_IT, re.IGNORECASE)
_THEN_WOULD_YOU = re.compile(
    r"^" + _TAGS + r"\s*(?:,\s*)?(?:then\s+)?(?:would|will|could|can)\s+(?:you|we|that|it|they|" + _THEIR_SIDE + r")\b[^.!]*\?",
    re.IGNORECASE,
)
# "For 1,500 I can start, and the rest later."
_REST_LATER = re.compile(r"^[^.!?]{0,60}\b(?:and|with|then)\s+(?:the\s+)?(?:rest|remainder|balance|other\s+half)\b", re.IGNORECASE)
# Somebody else's words: "you said we could do 14,200", "your colleague told
# me we could do 14,200". Not "what do you say we do 14,200?".
_SOMEBODY_SAID = re.compile(
    r"\b(?:you\s+(?:just\s+|already\s+)?(?:said|told|mentioned|promised|quoted|claimed|wrote|suggested)"
    r"|(?:he|she|they|somebody|someone|everyone|everybody|(?:my|your|the|his|her|their|a)\s+\w+(?:\s+\w+){0,3}?|kbb|kelley|edmunds|carvana|carmax)\s+(?:just\s+|already\s+|also\s+)?"
    r"(?:says?|said|told|tells|thinks?|thought|claims?|claimed|swears|swore|wrote|writes|mentioned|suggests?|suggested|recommends?|recommended|insists?|insisted|promised|quoted))\b",
    re.IGNORECASE,
)
# "The 14,200 listing", "the 14,200 I saw online", "worth 14,200 to
# somebody": what the figure is said of is another one. And "if I paid 14,200
# last year" is over.
_OF_ANOTHER_AFTER = re.compile(
    r"^\s*(?:dollars?\s+|bucks\s+)?(?:(?:comps?|comparables?|listings?|range|average|market|(?:price|figure|number|quote)\s+(?:from|at|on)|ones?|civics?|cars?)\b"
    r"|(?:that\s+)?(?:i|we|they|he|she)(?:'ve|\s+have|\s+just)?\s+(?:saw|seen|found|read|heard|was|were|got\s+quoted)\b"
    r"|to\s+(?:(?:some|any|every)(?:body|one)|the\s+right|another|a\s+(?:collector|dealer))\b"
    r"|(?:for\s+(?:one|it|mine|ours)\s+)?(?:last\s+(?:year|month|week|time|spring|summer|fall|autumn|winter)|yesterday|back\s+in"
    r"|(?:an?|one|two|three|four|five|\d+|a\s+few|several)\s+(?:years?|months?|weeks?|days?)\s+ago)\b)",
    re.IGNORECASE,
)
# "Keep it at 15,000 and see who comes."
_TAUNTS_AFTER = re.compile(r"^\s*(?:dollars?\s+|bucks\s+)?,?\s*and\s+(?:see|watch|find\s+out|good\s+luck)\b", re.IGNORECASE)
# "What if you paid 14,200?" from the one who pays, and "if I paid 1,500"
# from the one being paid: what the thing cost somebody.
_YOU_PAID = re.compile(
    r"\b(?:you|they|he|she|" + _THEIR_SIDE + r")(?:'d|'ll|'ve|\s+would|\s+could|\s+will)?\s+" + _BRIEFLY
    + r"(?:paid|pay|spent|spend|bid|offered|gave|brought)(?!\s+(?:me|us)\b)" + _UP_TO_IT, re.IGNORECASE
)
_I_PAID = re.compile(r"\b(?:i|we)(?:'d|'ll|'ve)?\s+" + _BRIEFLY + r"(?:paid|pay|spent|spend)" + _UP_TO_IT, re.IGNORECASE)

# Somebody paying who has the money with them: "I've got 14,200 for you
# today", "I only brought 14,200.", "here's 14,200 in cash".
_HAS_BEFORE = re.compile(
    # Not "I got 14,200 for it", which tells of another sale.
    r"\b(?:(?:i|we)(?:'ve|\s+have)\s+(?:(?:only|just|already|actually|really|still)\s+)*got"
    r"|(?:i|we)(?:'ll|'d)?\s+(?:(?:only|just|already|actually|really|still|can|could|will)\s+)*"
    r"(?:have|brought|bring|set\s+aside|budgeted|came\s+(?:in\s+)?with|walked\s+in\s+with|(?:get|hand|wire|send)\s+you|scrape\s+together|come\s+up\s+with))"
    r"(?:\s+(?:only|just|exactly|about|around|maybe|you|like|up\s+to))*\s*\$?\s*$"
    r"|\bhere(?:'s|\s+is|\s+are)\s*\$?\s*$",
    re.IGNORECASE,
)
_HAS_AFTER = re.compile(
    r"^\s*(?:dollars?\b|bucks\b)?\s*(?:$|[.!?;]|,?\s*(?:cash\b|in\s+cash\b|for\s+(?:you|it|this)\b|(?:right\s+)?here\b(?!\s+(?:in|on|from|at)\b)|with\s+(?:me\b|your\s+name\b)|on\s+me\b"
    r"|in\s+(?:my\s+)?(?:pocket|wallet|hand|bag|envelope)\b|to\s+(?:spend|give\s+you|put\s+down\s+today)\b|ready\b|today\b|tomorrow\b|right\s+now\b"
    r"|and\s+(?:that's\s+(?:it|all)|not\s+a|no\s+more|i(?:'m|'ll|\s+will|\s+can)\b)))",
    re.IGNORECASE,
)
# "I'm putting 14,200 on the table", "it's worth 14,200 to me".
_ON_THE_TABLE = re.compile(r"^\s*(?:dollars?\s+|bucks\s+|cash\s+)?(?:is\s+)?(?:right\s+)?on\s+the\s+table\b", re.IGNORECASE)
_WORTH_BEFORE = re.compile(r"\b" + _THING + r"(?:'s|\s+is)\s+" + _BRIEFLY + r"worth" + _UP_TO_IT, re.IGNORECASE)
_TO_ME = re.compile(r"^\s*(?:dollars?\s+|bucks\s+)?to\s+(?:me|us)\b", re.IGNORECASE)

# "Is 14,200 something you'd consider?", "is 1,500 in your budget?": what
# stands after a figure that opens a question. Not "is 14,200 reasonable for a
# 2019?", which asks about the market.
_ASKED_AFTER = re.compile(
    r"^\s*(?:dollars?\s+|bucks\s+)?(?:(?:acceptable|workable|realistic|feasible|reasonable|agreeable|within\s+reach|alright|all\s+right)"
    r"(?:\s+(?:to|for|with)\s+(?:you|them|everyone|" + _THEIR_SIDE + r"))?"
    r"|(?:(?:be|fall|come)\s+)?(?:with)?in\s+(?:your|the|his|her|their)\s+(?:budget|reach|power)"
    r"|fit(?:\s+(?:in(?:to)?|within|with))?\s+(?:your|the)\s+budget|work\s+with(?:in)?\s+(?:your|the)\s+budget"
    r"|something\s+(?:you|we|they|" + _THEIR_SIDE + r")(?:'d|'ll|\s+(?:would|could|can|might|will))\s+" + _BRIEFLY + _AGREES_TO + r")"
    r"\s*(?:$|[?.!,;]|(?:if|and|today|then|for\s+(?:it|this|all|the))\b)",
    re.IGNORECASE,
)

#: "1,500 is what it costs", from somebody being paid.
COSTS_AFTER = re.compile(
    r"^\s*(?:dollars?\s+|bucks\s+)?is\s+(?:what|how\s+much)\s+(?:it|this|that|they|the\s+(?:work|job|three|extra|new|pages))(?:\s+\w+)?"
    r"(?:'d|'ll|\s+(?:would|will))?\s+(?:costs?|runs?|comes?\s+to|takes?)\b",
    re.IGNORECASE,
)
#: From somebody being paid, the price said as what the work costs: "three
#: more pages is 1,500", "that'd run you 1,500", "the price is 1,500".
ASKED_AS_COST = re.compile(
    r"(?:(?:^|[.!?,;:]\s*)(?:(?:so|and|then|well|okay|ok|honestly|look|yes|yeah|no|hey|now)[,\s]+|(?-i:[A-Z][a-z]+),\s+)*"
    r"(?:it|that|this|(?:(?:the|those|these|all|your|another|an)\s+)?(?:(?:two|three|2|3|few|extra|additional|new|added|more|other)\s+){1,3}(?:pages?|work|scope|sections?|job)"
    r"|another\s+(?:page|section)"
    r"|the\s+(?:price|cost|total|fee|rate|quote|estimate|number|charge|extras?|work|pages|additions)(?:\s+for\s+[^.?!;,]{1,40}?)?))"
    # "Costs", and not "it cost 1,500 last time".
    r"(?:'d|'ll|'s|\s+(?:would|will|is|are|comes?|works?|adds?|runs?|costs|totals?)|(?<![Tt]his)(?<=s)\s+cost)"
    r"(?:\s+(?:be|come|cost|run|work|add|total|end\s+up))?(?:\s+(?:out|up))?(?:\s+(?:to|at))?"
    # Not "that'd cost me 1,500".
    r"(?!\s+(?:me|us)\b)\b" + _UP_TO_IT,
    re.IGNORECASE,
)


# "Give me 10": ten minutes, as often as ten thousand.
_GIVE_ME_BEFORE = re.compile(r"\b(?:give|get)\s+(?:me|us)" + _UP_TO_IT, re.IGNORECASE)
_ENDS_AFTER = re.compile(r"^\s*(?:$|[.!?])")


def puts_forward(before: str, after: str, *, paying: bool, of_others: bool, small: bool = False) -> Optional[str]:
    """How the words around a figure put it forward: ``OFFERED``, ``FLOATED`` or None.

    ``before`` is the clause up to the figure and ``after`` what follows it.
    ``paying`` is whether the speaker is the one who pays, ``of_others``
    whether the line speaks of other sellers at all, and ``small`` whether the
    figure is a bare small number ("14").
    """
    if (
        _OF_ANOTHER_AFTER.match(after) or _TAUNTS_AFTER.match(after) or _REST_LATER.match(after)
        or (_YOU_PAID if paying else _I_PAID).search(before) or _SOMEBODY_SAID.search(before)
    ):
        return None
    if (_ON_CONDITION_BEFORE.search(before) and _THEN_YES.match(after)) or (_IF_I_BEFORE.search(before) and _THEN_WOULD_YOU.match(after)):
        return OFFERED
    if _OFFERED_BEFORE.search(before) or _YES_IF_BEFORE.search(before) or _ON_THE_TABLE.match(after):
        return OFFERED
    if (_WORTH_BEFORE.search(before) and _TO_ME.match(after)) or (_CALLED_BEFORE.search(before) and _CALLED_FAIR.match(after)):
        return OFFERED
    if not paying and _ESTIMATED_BEFORE.search(before):
        return OFFERED
    if paying and not of_others and _HAS_BEFORE.search(before) and _HAS_AFTER.match(after):
        return OFFERED
    if small and _GIVE_ME_BEFORE.search(before) and _ENDS_AFTER.match(after):
        return None
    if _FLOATED_BEFORE.search(before) or (not of_others and _BY_THEM_BEFORE.search(before)):
        return FLOATED
    return None


def asks_of_figure(after: str) -> bool:
    """Whether a question that opens on a figure ("is 14,200 ...") asks the listener to take it."""
    return _ASKED_AFTER.match(after) is not None
