# SPDX-License-Identifier: Apache-2.0
"""English as it is typed in a hurry, written out: "ill give u 14" is "I'll give you 14".

Every pattern that reads a player's line is written for spelled-out English,
with its apostrophes. A line typed the way one types a message has neither:
"u take 14k?" was then no offer, and the figure in it passed for what
somebody else pays. So the line is spelled out before anything reads it.

Only what has one meaning is touched. "Ill" and "id" are words of their own,
and stay unless a verb follows; so does "dont", which is French as well.
"""
from __future__ import annotations

from typing import Callable, Dict, List, Tuple, Union

from . import patterns as re

_IT = re.IGNORECASE
#: Before a verb, and after "I will" or "I would".
_ADVERBS = r"(?:(?:just|even|still|also|only|probably|prolly|prob|gladly|happily|definitely|def|totally|honestly|maybe|actually|really|never|not)\s+)*"
_WILL = (
    r"(?:give|pay|take|do|go|offer|sign|buy|need|be|have|make|say|get|come|meet|split|throw|walk|think|let|settle|start|stay|stick|accept|add|bring|call"
    r"|check|consider|cover|drive|grab|keep|leave|look|match|move|pass|put|see|send|renew|resign|re-sign|extend|show|stop|tell|try|wait|work|agree|hold|bite|budge|raise|bump|write|talk)"
)
_WOULD = (
    r"(?:like|love|rather|prefer|want|feel|hate|regret|expect|hope|appreciate|know|" + _WILL[3:]
)
_NEVER = r"(?:know|think|want|have|need|like|care|be|worry|get|see|really|even|do|say|tell|go|make|let|you|u|i|we|they|feel|mind|believe|understand|trust|buy|pay|agree|got)"

#: What is only ever one word, and what it stands for.
_WORDS: Dict[str, str] = {
    "u": "you", "ur": "your", "youre": "you're", "youll": "you'll", "youd": "you'd", "youve": "you've", "wud": "would", "wuld": "would", "cud": "could",
    "culd": "could", "shud": "should", "wanna": "want to", "gonna": "going to", "gotta": "got to", "gimme": "give me", "lemme": "let me", "dunno": "don't know",
    "cuz": "because", "coz": "because", "cus": "because", "bc": "because", "pls": "please", "plz": "please", "thx": "thanks", "rn": "right now", "tho": "though",
    "tmrw": "tomorrow", "tmw": "tomorrow", "2moro": "tomorrow", "2morrow": "tomorrow", "2day": "today", "2nite": "tonight", "idk": "I don't know",
    "nvm": "never mind", "b4": "before", "prolly": "probably", "ppl": "people", "sry": "sorry", "im": "I'm", "ive": "I've", "cant": "can't", "wont": "won't",
    "didnt": "didn't", "doesnt": "doesn't", "isnt": "isn't", "arent": "aren't", "wasnt": "wasn't", "werent": "weren't", "havent": "haven't", "hasnt": "hasn't",
    "hadnt": "hadn't", "couldnt": "couldn't", "wouldnt": "wouldn't", "shouldnt": "shouldn't", "thats": "that's", "whats": "what's", "hows": "how's",
    "theres": "there's", "heres": "here's", "whos": "who's", "theyre": "they're", "theyll": "they'll", "theyd": "they'd", "theyve": "they've", "weve": "we've",
    "yessir": "yes sir", "yuh": "yeah", "itd": "it'd", "itll": "it'll", "thatd": "that'd", "thatll": "that'll", "abt": "about", "alr": "alright", "aight": "alright", "ight": "alright", "imma": "I'm going to", "ima": "I'm going to", "tbh": "to be honest", "yr": "year", "yrs": "years",
    "mos": "months", "woulda": "would have", "coulda": "could have", "shoulda": "should have", "yea": "yeah", "yeh": "yeah", "yah": "yeah", "yass": "yes",
}
#: Of these, what is something else in capitals: "I'm an RN", "a clinic in Vancouver, BC".
_NAMES_TOO = {"bc", "rn", "im", "mos", "ppl"}
_WORD = re.compile(rf"(?<![\w'’/@.-])(?:{'|'.join(sorted(_WORDS, key=len, reverse=True))})(?![\w'’/@-])", _IT)
_RULES: List[Tuple[re.Pattern[str], Union[str, Callable[[re.Match[str]], str]]]] = [
    # "How bout", "how 'bout"
    (re.compile(r"(?<=\bhow )'?bout\b|(?<=\bwhat )'?bout\b", _IT), "about"),
    (re.compile(r"\bw/o(?!\w)", _IT), "without"),
    (re.compile(r"(?<=[a-zA-Z] )w(?= \S)|(?<=\d )w(?= [a-z])"), "with"),  # and not "George W Bush"
    (re.compile(r"(?:(?<=^)|(?<=[.!?]\s))ye(?=\s*(?:[.,!]|$))", _IT), "yes"),
    # "K, 14", "the tires r bald", "ill do it 4 1800", "18 mo", "prob 14"
    (re.compile(r"(?:(?<=^)|(?<=[.!?,;]\s))kk?(?=[\s,.!]|$)", _IT), "ok"),
    (re.compile(r"(?<=\bthe )st\b", _IT), "street"),
    (re.compile(r"(?<=\bone )4(?=\s+\$?\d)|(?<=\bit )4(?=\s+\$?\d)", _IT), "for"),
    (re.compile(r"(?<=[a-z] )4(?=\s+(?:u|you|me|us|it|that|the|this|all|sure|now|\$?\d{3,}|\$?\d{1,2}k)\b)", _IT), "for"),
    (re.compile(r"(?<=\d )mo(?=\W|$)|(?<=\d)mo(?=\W|$)", _IT), "month"),
    (re.compile(r"(?<!\bno )(?<!\bthe )(?<!\ba )(?<![\w'])prob(?=\s+(?!is\b|with\b)\w)", _IT), "probably"),
    (re.compile(r"\b(think|go|look|do|ask|pay|gett|sell|buy|offer|noth|someth|tak|giv|mak|com|hop|try|start|talk|say|leav|walk|sign|spend|tell|wait|work|kidd|jok|mess|play)in'?(?![\w'])", _IT), r"\1ing"),
    (re.compile(r"\bw/(?=\s|\w)", _IT), "with "),
    # A capital only where a sentence begins: "I argued with R about factor levels"
    (re.compile(r"(?<![\w'])(?:r|(?:(?<=^)|(?<=[.!?,;]\s))R)(?=\s+(?:[Yy]ou|YOU|[Uu]|[Ww]e|WE|[Tt]hey|THEY)\b)|(?<=[a-zA-Z] )r(?= [a-zA-Z])"), "are"),
    # "I'll", "I'd": not "my id", "he is ill"
    (re.compile(rf"(?<!\bam )(?<!'m )(?<!\bis )(?<!\bwas )(?<!\bso )(?<!\bbe )(?<!\bfeel )(?<!\bfelt )(?<![\w'])ill(?=\s+{_ADVERBS}{_WILL}\b)", _IT), "I'll"),
    (re.compile(rf"(?<!\bmy )(?<!\byour )(?<!\bthe )(?<!\ban )(?<!\bno )(?<!\bphoto )(?<!\bvalid )(?<![\w'])id(?=\s+{_ADVERBS}{_WOULD}\b)", _IT), "I'd"),
    (re.compile(rf"(?<![\w'])dont(?=\s+{_NEVER}\b)", _IT), "don't"),
    # "Give ya", "would ya", "ya take"
    (re.compile(r"(?<=\bgive )ya\b|(?<=\bpay )ya\b|(?<=\boffer )ya\b|(?<=\btell )ya\b|(?<=\bwould )ya\b|(?<=\bcould )ya\b|(?<=\bcan )ya\b|(?<=\bwill )ya\b"
                r"|(?<=\bdo )ya\b|(?<=\bare )ya\b|(?<=\bthank )ya\b|(?<![\w'])ya(?=\s+(?:take|do|think|want|got|know|gotta|go|have|need|could|would|can)\b)", _IT), "you"),
    # "Lets say 14", and not "he lets me"
    (re.compile(r"(?<!\bhe )(?<!\bshe )(?<!\bit )(?<!\bthat )(?<!\bwho )(?<!\bthis )(?<![\w'])lets(?=\s+(?:just\s+)?(?:say|do|go|make|call|meet|split|get|see|talk|try|start|settle|shake|agree|be|not|look|work"
                r"|figure|move|sign|keep|stick|wrap|close|lock|have|take|compromise)\b)", _IT), "let's"),
    # "My offers 14": the figure is what it is
    (re.compile(r"(?<=\bmy )(offer|budget|limit|max|price|number|ceiling)'?s(?=\s+\$?\d)", _IT), lambda found: f"{found.group(1)} is"),
    (re.compile(r"(?<![\w'])its(?=\s+(?:a|an|the|not|too|worth|over|under|only|just|still|\$?\d|been|got|going|done|fine|ok|okay|more|less|about|yours|mine|all)\b)", _IT), "it's"),
]
#: How many of the rules come before the words: "4 u" and "r u" are read by what follows.
_FIRST = next(i for i, (_, full) in enumerate(_RULES) if full == "I'll")


def _written(found: re.Match[str]) -> str:
    short = found.group(0)
    if short.isupper() and short.lower() in _NAMES_TOO and any(letter.islower() for letter in found.string):
        return short
    full = _WORDS[short.lower()]
    return full[0].upper() + full[1:] if short[0].isupper() else full


def spelled_out(text: str) -> str:
    """``text`` with the short forms of typed English written out, and everything else as it was."""
    if not text.isascii() and not re.search(r"[a-z]", text, _IT):
        return text
    for pattern, full in _RULES[:_FIRST]:
        text = pattern.sub(full, text)
    text = _WORD.sub(_written, text)
    for pattern, full in _RULES[_FIRST:]:
        text = pattern.sub(full, text)
    return text
