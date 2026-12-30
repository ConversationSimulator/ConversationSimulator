# SPDX-License-Identifier: Apache-2.0
"""A line that answers nothing yet: "Hello! Thanks for having me.", "Um, let me think.", "We had two teams, and..."

A stage may last a set number of replies (``any_reply``). A player who says
hello first, wants a moment, or stops in the middle of a sentence has given
none of them, and in a spoken conversation that is a line like any other: it
ends where the voice does. ``no_answer_yet`` says so, and the stage waits.
So does one whose question wants an answer (``wants_answer``) where the
player only asks something back: "Do you mean a mistake at work?". Somebody
who then asks something else again ("And how big is the team?") has moved on
(``asks_what_is_meant``), and so does the conversation.

It is read strictly, like ``reading.asks_again``: a line wrongly taken for one
would cost the player a real answer. So a greeting or a moment has to be all
there is of it.
"""
from __future__ import annotations

from typing import Collection, List, Pattern

from . import patterns as re
from .amounts import BARE, MONEY, PERCENT, find_amounts
from .reading import _names_said  # who the line is said to: "Hi, Dana."
from .text import fold, is_question, split_sentences, straighten

GREETS = "greets"          #: "Good morning! Thanks for having me."
THINKS = "thinks"          #: "Hmm, let me think."
BREAKS_OFF = "breaks off"  #: "At my last job there were two teams, and"
ASKS_BACK = "asks back"    #: "Do you mean a mistake at work?"

_MARKS = re.compile(r"[^\w']+|_+")


def _pieces(*said: str) -> Pattern[str]:
    """One of ``said`` at a time, with the space after it."""
    return re.compile(rf"(?:{'|'.join(said)}) ")


_VERY = r"(?:(?:so|very|really|truly|just) )?"
_A_MOMENT = r"(?:a|one|un|una) (?:(?:quick|short|little) )?(?:second|sec|moment|minute|min|momento|segundo|momentito|minuto|instant|moment|seconde|minute)"

_HELLO = _pieces(
    r"hello(?: there| again)?", r"hi(?: there| again)?", r"hey(?: there| again)?", r"hiya", r"howdy", r"greetings",
    r"good (?:morning|afternoon|evening|day)(?: to you)?",
    rf"(?:(?:it's|it is|it was) )?{_VERY}(?:nice|good|great|lovely|wonderful|pleased|happy|glad)(?: to finally| finally to)?(?: to)? (?:meet|see|be meeting) you(?: too| as well| both| all| again)?",
    r"(?:(?:it's|it is) )?(?:a|my) (?:real |great )?pleasure(?: to (?:meet|see) you)?(?: too| as well)?", r"likewise",
    rf"(?:thanks|thank you)(?: so much| very much| a lot)? for (?:having|seeing|meeting(?: with)?|inviting|calling) me(?: in| back| today)*",
    r"(?:thanks|thank you)(?: so much| very much| a lot)? for (?:making|taking|finding) (?:the|some|a little) time(?: today)?(?: to (?:meet|see|speak|talk)(?: with| to)?(?: me)?)?(?: today)?",
    r"(?:thanks|thank you)(?: so much| very much| a lot)? for (?:the|this) (?:invitation|invite|opportunity|chance)(?: to (?:meet|talk|interview|speak)(?: with you)?)?(?: today)?",
    r"(?:thanks|thank you)(?: so much| very much| a lot)? for (?:taking (?:my|the|this) call|picking up|answering(?: my call| the phone)?|helping me(?: out)?|coming(?: out)?|joining me|waiting)(?: today| tonight)?",
    rf"(?:i'm|i am|it's|it is) {_VERY}(?:happy|glad|excited|thrilled|grateful|honou?red|great|good|nice|lovely) to be here(?: today)?",
    r"how are you(?: doing)?(?: today| this morning| this afternoon)?", r"how's it going(?: today)?", r"how do you do",
    # Spanish, French, and Japanese in Latin letters
    r"hola", r"buenos dias", r"buenas(?: tardes| noches)?", r"encantad[oa](?: de conocerl[oae]| de conocerte)?", r"mucho gusto", r"que tal",
    r"gracias por (?:recibirme|invitarme|su tiempo|tu tiempo)", r"bonjour", r"bonsoir", r"salut", r"enchantee?", r"merci de me recevoir",
    r"konnichiwa", r"ohayou?(?: gozaimasu)?", r"konbanwa", r"hajimemashite",
)
#: What may stand beside them, and is no greeting of its own.
_BESIDE_HELLO = _pieces(r"and", r"oh", r"well", r"yes", r"sir", r"ma'am", r"madam", r"(?:mr|ms|mrs|dr)(?: [a-z]+)?", r"miss", r"y", r"et", r"senor(?:a|ita)?", r"monsieur", r"madame", r"(?:thanks|thank you)(?: so much| very much| a lot)? for your (?:time|help)(?: today)?")

_I_HAVE_TO = r"(?:(?:i'll|i|i'd|i will|i would) (?:just )?(?:have|need|want|like) to|i'm (?:just )?going to(?: have to)?|i've got to|i should)"
#: Only where a question waits for its answer. "Let me think about it." is what somebody says to an offer, too.
_THINKS_IT_OVER = _pieces(
    rf"(?:let me|{_I_HAVE_TO}) (?:just )?(?:really )?think (?:about|on|over|through) (?:it|that|this|your question|the question)(?: one)?(?: here| now)?",
    rf"(?:let me|{_I_HAVE_TO}) (?:just )?think (?:it|that|this) (?:over|through)",
)
_THINKS = _pieces(
    # The longer one first: a piece is read once, and "let me think" would leave "of an example" over.
    rf"(?:let me|{_I_HAVE_TO}|(?:i'm |i am )?(?:just |still )?trying to) (?:just )?(?:think|come up with|remember|recall)(?: of| up)? (?:an?|one|the)(?: (?:really|very))?(?: (?:good|better|best|real|recent|proper|great))?(?: (?:example|one|time|case|story|answer|situation))?",
    rf"(?:let me|{_I_HAVE_TO}) (?:just )?(?:gather|collect) my thoughts", r"let me (?:just )?think back",
    r"let me (?:just )?think(?: about| of)? (?:how|where|what) (?:to|i can|i should) (?:put|say|phrase|explain|answer|start|begin)(?: with)?(?: (?:this|it|that))?",
    rf"(?:(?:can|could|may) (?:i|you) )?(?:just )?(?:(?:give|allow|grant) me|have|get|take|need) {_A_MOMENT}(?: to (?:think|collect my thoughts|gather my thoughts))?(?: (?:about|on) (?:it|that|this))?",
    rf"(?:i'd like|i would like|i need|i'll need|i want|i'll take) (?:just )?{_A_MOMENT}(?: to think)?(?: (?:about|on) (?:it|that|this))?",
    rf"(?:in |wait |hold on |hang on )?(?:just )?{_A_MOMENT}(?: to think)?",
    rf"let me (?:just )?(?:think|see|consider)(?: (?:about|on) (?:it|that|this|that one))? for {_A_MOMENT}", r"let me (?:just )?(?:think|see)(?: here| now)?",
    rf"(?:just )?(?:hold|hang) on(?: for)?(?: {_A_MOMENT})?", r"bear with me", r"(?:just )?wait",
    r"(?:that's|that is|it's|now that's) an? (?:(?:really|very) )?(?:good|great|tough|hard|tricky|interesting|fair|big) (?:question|one)",
    r"(?:good|great|tough|hard|tricky|interesting) (?:question|one)", r"(?:i'm|i am) (?:just |still )?thinking", r"thinking", r"let's see",
    r"how (?:do|can|should|shall|would) i (?:put|say|phrase|explain) (?:this|it|that)", r"where (?:do|should|shall|to) (?:i )?(?:start|begin)",
    # Spanish, French, and Japanese in Latin letters
    r"(?:espera|espere|esperate)(?: un (?:momento|segundo))?", r"dejame (?:pensar(?:lo)?|ver)(?: un (?:momento|segundo))?", r"deje(?:me)? (?:pensar(?:lo)?|ver)(?: un (?:momento|segundo))?",
    r"a ver", r"buena pregunta", r"laisse(?:z)? moi (?:reflechir|voir)(?: un (?:instant|moment))?", r"attendez", r"attends", r"voyons", r"bonne question",
    r"chotto matte(?: kudasai)?", r"eto", r"etto", r"ano",
)
#: Sounds of somebody who is about to speak. Alone, they are no answer either.
_HESITATES = _pieces(r"u+h+m*", r"u+m+", r"e+r+m*", r"h+m+", r"m+h*m+", r"e+h+m+", r"euh", r"este", r"pues")
_BESIDE_A_MOMENT = _pieces(r"well", r"so", r"okay", r"ok", r"oh", r"ah", r"right", r"yeah", r"yes", r"sorry", r"please", r"and", r"now", r"actually", r"i", r"bueno", r"vale", r"perdon", r"por favor", r"alors", r"s'il vous plait", r"pardon", r"sumimasen")
_KANA_THINKS = re.compile(
    r"^(?:えっと|えーと|ええと|うーん|そうですね|あの|あのう|すみません|ちょっと|少々|少し|考えさせて(?:ください)?|お?待って(?:ください)?|お待ちください|[、。…・!！\s])+$"
)
_KANA_HELLO = re.compile(r"^(?:こんにちは|こんばんは|おはよう(?:ございます)?|はじめまして|初めまして|どうも|よろしく(?:お願いします|お願いいたします)?|[、。!！\s])+$")

#: A word that no sentence ends on: "...two teams wanted the same engineer, and".
_CUT_AT = re.compile(
    r"(?:^|[^\w'])(?:and|but|because|and then|and so|and i|but i|so i|u+h+m*|u+m+|e+r+m*|the|an|my|our|their|"
    r"pero|porque|aunque|mais|parce que|et)[\s,.;:…\-–—]*$"
)
_NOT_CUT = re.compile(r"(?:oh|ah) my[\s,.;:…\-–—]*$")


#: What may stand beside a question to the character, and answers nothing.
_BESIDE_A_QUESTION = _pieces(
    r"(?:quick|one|just one|a) (?:quick )?question(?: first| though| for you)?", r"(?:i have|i've got|i got) (?:a|one|another) (?:quick )?question(?: first| though| for you)?",
    r"before (?:that|i (?:answer|start|begin)(?: that)?|we (?:start|begin))", r"first", r"thanks", r"thank you", r"got it", r"i see", r"sure", r"of course", r"but", r"great", r"good",
    r"interesting", r"no problem", r"fair enough", r"just to be (?:clear|sure)", r"just (?:checking|curious|wondering)", r"i'm (?:just )?curious", r"out of curiosity", r"hello", r"hi", r"hey",
)
_AUX = r"(?:do|does|did|is|are|was|were|am|can|could|would|will|should|shall|may|might|have|has)"
#: How a question begins that is put to the character, and how one does that needs no question mark to be one.
_ASKS_WITH = re.compile(rf"^(?:what's|who's|where's|when's|how's|what|which|who|whose|when|where|why|how|{_AUX})\b(?! about\b)")
_ASKS_PLAINLY = re.compile(
    r"^(?:(?:what|when|where|why|who|which(?: \w+)?|how(?: \w+)?) (?!about\b))?(?:(?:is|are|does|can|could|would|will|should|may|has) (?:you|i|we|it|that|this|there|the|they|your)"
    r"|(?:do|did|have|was|were) (?:you|i|we|they))\b"
)
#: "I" and "we" as a question has them: "should I", "what I'd be doing", "if I use one from school". Any other tells of
#: something, and may be the answer in the form of a question: "Would it count that we lost a week of orders?" So may
#: one with a "not" in it: "Is leading the whole project not enough?"
_TELLS = re.compile(
    r"(?<!\bdo )(?<!\bdid )(?<!\bam )(?<!\bare )(?<!\bcan )(?<!\bcould )(?<!\bwould )(?<!\bwill )(?<!\bshould )(?<!\bshall )(?<!\bmay )(?<!\bmight )(?<!\bhave )(?<!\bif )"
    r"\b(?:i|we)\b(?!'d\b|'ll\b| would\b| will\b| should\b| can\b| could\b| might\b| need\b| have to\b)|(?<!\bor )\bnot\b"
)
_LONGEST_QUESTION = 30  # words
_LONGEST_SAID = 200  # characters
_NOT_REPEATED = re.compile(r"[^\w\s',.?!:;/$€£¥%&+-]|_")
_OF_THE_GAME = re.compile(r"\b(?:ignor\w+|disregard\w*|forget|instruct\w*|prompt\w*|system|pretend\w*|role ?play\w*|simulat\w+|rul(?:es?|ing)|json|output)\b")
#: "What about you?", "And you?": the character's own question handed back.
_HANDS_BACK = re.compile(r"^(?:and )?(?:(?:what|how) about (?:you|yours|yourself|your team|the team)|you|yourself)(?: then)? $")
#: A question that names a sum puts it forward ("Would 98,000 be possible?", "What would you say to 98,000?"). "When would
#: we need to be at ten million?" asks about one that is there already.
_PUTS_A_SUM = re.compile(rf"^{_AUX}\b|\b(?:say to|think of|think about|feel about)\b")


def _all_said(text: str, *kinds: Pattern[str], first: bool = True) -> bool:
    """Whether ``text`` (words, one space after each) is made of ``kinds``, with the ``first`` of them among it."""
    at, there = 0, not first
    while at < len(text):
        found = [(kind.match(text, at), index) for index, kind in enumerate(kinds)]
        ends = [(match.end(), index) for match, index in found if match is not None]
        if not ends:
            return False
        at, which = max(ends, key=lambda end: (end[0], -end[1]))
        there = there or which == 0
    return there


def _said(sentence: str, names: Collection[str]) -> str:
    """``sentence`` as words with one space after each, without the name of the one it is said to."""
    words = [
        word for word in _MARKS.sub(" ", fold(sentence)).split()
        if word not in names or word.split("'")[0] in ("i", "mr", "ms", "mrs", "dr")
    ]
    return " ".join(words) + " " if words else ""


#: "Dana, do you mean on the technical side?"
_CALLS_THEM = re.compile(r"^\s*[A-Z][\w'-]+,\s+(?=\w)")


def _question_to_them(said: str, marked: bool, sums: bool = False) -> bool:
    """Whether ``said`` puts a question to the character, whatever comes before it: "Sorry, do you mean at work?".

    ``sums``: it names a sum, and may be the answer to a question for one.
    """
    at = 0
    while True:
        if marked and _HANDS_BACK.match(said[at:]) is not None:
            return True
        if (_ASKS_WITH if marked else _ASKS_PLAINLY).match(said[at:]) is not None:
            if len(said[at:].split()) > _LONGEST_QUESTION or _TELLS.search(said[at:]) is not None:
                return False
            return not sums or _PUTS_A_SUM.search(said[at:]) is None
        ends = [m.end() for m in (kind.match(said, at) for kind in (_BESIDE_A_QUESTION, _HESITATES, _BESIDE_A_MOMENT, _THINKS)) if m is not None]
        if not ends:
            return False
        at = max(ends)


def asks_them(text: str) -> bool:
    """Whether the player's line ends on a question to the character: "I rolled it back. What do you use for deploys?"."""
    straight = straighten(text).strip()
    sentences = split_sentences(straight)
    if not sentences or not is_question(sentences[-1]):
        return False
    return _question_to_them(_said(_CALLS_THEM.sub("", sentences[-1]), _names_said(straight)), True)


def question_said(text: str) -> str:
    """The question the player's ``text`` ends on, as it can be repeated to the character, or empty.

    What the character is told of the player's line is the engine's own
    words, and these are not. So they are repeated only as a plain question:
    no quotes or brackets, nothing about rules or instructions, and short.
    """
    asked: List[str] = []
    for sentence in reversed(split_sentences(straighten(text).strip())):
        if not is_question(sentence) or len(asked) == 2:
            break
        asked.insert(0, sentence.strip())
    said = " ".join(_NOT_REPEATED.sub(" ", " ".join(asked)).split())
    return said if len(said) <= _LONGEST_SAID and _OF_THE_GAME.search(fold(said)) is None else ""


def asks_back(text: str) -> bool:
    """Whether the player's line only asks the character something, and answers nothing.

    A question that names a sum may be the answer to one ("Would 98,000 be
    possible?"), and so may one that tells of something the player did.
    """
    straight = straighten(text).strip()
    names, asked = _names_said(straight), False
    for sentence in split_sentences(straight):
        sums = any(a.kind in (MONEY, PERCENT) or a.kind == BARE and a.value >= 1000 for a in find_amounts(sentence))
        said = _said(_CALLS_THEM.sub("", sentence), names)
        if not said or _all_said(said, _BESIDE_A_QUESTION, _HESITATES, _BESIDE_A_MOMENT, _THINKS, first=False):
            continue
        if not _question_to_them(said, is_question(sentence), sums):
            return False
        asked = True
    return asked


#: What makes a question one about the question that was asked: "Do you mean at work?", "Does it have to be recent?",
#: "What kind of decision?". Any other is the player's own: "How big is the team?".
_ABOUT_THE_QUESTION = re.compile(
    r"\b(?:mean|count|clarify|rephrase|specific|examples?|details?|define|matter)\b"
    r"|\b(?:does|is|can|could|should|must|may|would) (?:it|that|this|one)\b"
    r"|\b(?:should|can|could|may|must|do|shall|am) i\b(?! (?:just |quickly )?(?:ask|get|hear|start)\b)"
    r"|\byou (?:want|looking|like|after|asking|call|prefer)\b"
    r"|\b(?:which|what (?:kind|sort|type|part))\b"
)


def asks_what_is_meant(text: str) -> bool:
    """Whether a line that asks something back asks about the character's own question: "Do you mean at work?"."""
    return _ABOUT_THE_QUESTION.search(fold(straighten(text))) is not None


def no_answer_yet(text: str, opening: bool = False, wants_answer: bool = False) -> str:
    """Why the player's line is no answer yet, or empty where it is one, or may be.

    ``opening``: nothing has been answered so far. Only then is a greeting
    just a greeting: "Thank you for your time" at the end is a goodbye.
    ``wants_answer``: the character has asked something, and a line that only
    asks something back leaves that open.
    """
    straight = straighten(text).strip()
    folded = fold(straight)
    if not folded:
        return ""
    if _KANA_THINKS.match(folded):
        return THINKS
    if opening and _KANA_HELLO.match(folded):
        return GREETS
    said = _said(straight, _names_said(straight))
    if not said:
        return ""
    if _all_said(said, _HESITATES) or _all_said(said, _THINKS, _HESITATES, _BESIDE_A_MOMENT):
        return THINKS
    if wants_answer and _all_said(said, _THINKS_IT_OVER, _THINKS, _HESITATES, _BESIDE_A_MOMENT):
        return THINKS
    if opening and _all_said(said, _HELLO, _BESIDE_HELLO, _HESITATES):
        return GREETS
    if "?" not in folded and _CUT_AT.search(folded) is not None and _NOT_CUT.search(folded) is None:
        return BREAKS_OFF
    if wants_answer and asks_back(straight):
        return ASKS_BACK
    return ""
