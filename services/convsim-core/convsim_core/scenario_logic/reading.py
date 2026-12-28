# SPDX-License-Identifier: Apache-2.0
"""What a line of conversation *does*, read by code.

``amounts.py`` finds the figures in a line. This module decides what they are
for: the figure a player is offering, as opposed to the listing they are
quoting or the character's own price said back with "is still too high". It
also finds the moves a scenario declares by phrase, and spots a deal being
accepted in words.

All of it is rules over the text: the same line always reads the same way, and
the conversation screen shows the player what was understood ("Your offer:
$13,500"), so a misreading is visible and can be corrected by saying it again.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace
from typing import Collection, List, Mapping, Optional, Sequence, Tuple

from .amounts import BARE, MONEY, OTHER, PERCENT, Amount, find_amounts, format_amount, same
from .attached import (
    adds_nothing,
    asks_for_more,
    closes_on_it,
    comes_free,
    corrects,
    known_words,
    stands_alone,
    takes_with_more,
)
from .bill import BillRead, is_yes, read_bill, without_prices
from .model import Negotiation, NumberGuard, ScenarioLogic
from .offering import ASKED_AS_COST, COSTS_AFTER, FLOATED, OFFERED, asks_of_figure, puts_forward
from .text import (
    CJK as _CJK,
    KANA_PUNCT as _KANA_PUNCT,
    WORD as _WORD,
    asks_question,
    fold,
    is_question as _is_question,
    phrase_pattern as _phrase_pattern,
    split_sentences,
    straighten,
)

# ---------------------------------------------------------------------------
# Text normalisation and phrase moves
# ---------------------------------------------------------------------------


_NEGATION = re.compile(
    r"(?:\b(?:not|never|no|without|don't|dont|doesn't|didn't|won't|wouldn't|can't|cannot|"
    r"couldn't|shouldn't|isn't|aren't|wasn't|ain't|hardly|rather not)\b)",
    re.IGNORECASE,
)
#: What turns a phrase down before it is said. "No," with its comma answers
#: something else: "No, I have the receipt right here."
_PHRASE_NEGATION = re.compile(
    # "No, I have it" answers a question, and "no problem, I have it" denies nothing.
    r"\b(?:not|never|no(?!\s*,|\s+(?:problem|worries|question|doubt|wonder)\b)|without|don't|dont|doesn't|didn't|won't|wouldn't|can't|cannot|"
    r"couldn't|shouldn't|isn't|aren't|wasn't|weren't|haven't|hasn't|hadn't|ain't|hardly|"
    r"rather not|neither|nor)\b"
)
_CLAUSE_BREAK = re.compile(r"[.!?;:。！？]|\s[—–-]\s|\bbut\b")
#: Where a clause ends for a phrase's guards. A comma and a new "I" start
#: one: "I won't sue, I'll just leave a review" still says the second.
_GUARD_BREAK = re.compile(
    r"[.!?;:。！？]|\s[—–-]\s|\bbut\b"
    r"|,\s+(?=(?:i|we|i'll|i'd|i'm|i've|we'll|we'd|we're|we've|let's|only|just)\b)"
)
#: A new clause with a subject of its own, where no comma says so: "If you
#: can't do better I'll walk away", "I can't do that so I'm leaving". The no
#: before it does not reach what the new clause says.
_NEW_SUBJECT = re.compile(
    r"(?<![a-z'])(?:(?:i|we|you|they)'(?:ll|m|d|ve|re)|i\s+(?:will|am|would|have|can|could|might|may)"
    r"|we\s+(?:will|are|would|have|can|could|might|may)|it's|that's|there's|there\s+(?:is|are)"
    r"|(?:it|that|this)\s+(?:is|was)"
    # "...so I think I'll walk away": the thinking is the speaker's own, and not denied.
    r"|(?:i|we)\s+(?:think|guess|suppose|figure|reckon|believe|imagine|expect|hope|know|mean|feel))(?![a-z])"
)
#: A phrase that opens with its own subject is such a clause: "so I take
#: responsibility", "and I should have flagged it".
_PHRASE_SUBJECT = re.compile(r"(?:i|we)(?=[\s'])")
#: ...unless the clause is what the no is about: "I don't think I'll walk
#: away", "I never said I'd leave", "it's not like I'm going elsewhere",
#: "no way I'm leaving".
_CLAUSE_TAKERS = (
    "think thinks thinking thought say says saying said mean means meant believe believes believed "
    "guess guessed suppose supposed imagine imagined expect expected know knows knew sure certain "
    "convinced promise promised promising claim claimed claiming suggest suggested suggesting imply "
    "implied implying hope hoped hoping feel felt figure figured reckon assume assumed pretend "
    "pretending tell telling told threaten threatening afraid worried doubt hear heard see seen "
    "conclude concluded announce announced realize realized realise realised"
).split()
_TAKES_A_CLAUSE = re.compile(
    r"\b(?:(?:" + "|".join(_CLAUSE_TAKERS) + r")(?:\s+(?:you|him|her|them|anyone|anybody|everyone|people))?"
    r"(?:\s+that)?|(?:not|isn't|wasn't|aren't)\s+that|if|whether|like|as\s+if|as\s+though|way|chance"
    r"|reason|why|how|what|where)\s*$"
)
#: Anything a line still says after a phrase: a letter, a digit, a sign.
_SAYS_MORE = re.compile(r"[^\s.!?。！？,;:…\"')\]」』—–-]")


def _clause_start(folded: str, start: int) -> int:
    """Where the clause that holds ``folded[start]`` begins, by its punctuation."""
    clause_start = 0
    # The whole line is searched: a break that looks ahead ("..., I'll")
    # has to see the words it looks for, and they may be the phrase itself.
    for match in _GUARD_BREAK.finditer(folded):
        if match.end() > start:
            break
        clause_start = match.end()
    return clause_start


#: "Haven't I always paid on time?" says that they have.
_RHETORICAL_NO = re.compile(r"\b(?:have|did|do|ca|could|should|wo|would|am|are)n't(?=\s+(?:i|we)\b)")


def _negated(folded: str, start: int) -> bool:
    """Whether a no before ``start``, in its clause, reaches what is said there."""
    clause_start = _clause_start(folded, start)
    subjects = [match.start() for match in _NEW_SUBJECT.finditer(folded, clause_start) if match.start() <= start]
    if _PHRASE_SUBJECT.match(folded, start) and (start == 0 or not folded[start - 1].isalnum()):
        subjects.append(start)
    for at in sorted(set(subjects)):
        if at > clause_start and not _TAKES_A_CLAUSE.search(folded[clause_start:at]):
            clause_start = at
    before = folded[max(clause_start, start - 48):start]
    if "n't" in before and _asked(folded, start):
        before = _RHETORICAL_NO.sub(" ", before)
    return bool(_PHRASE_NEGATION.search(before))


def _clause_ends(folded: str, end: int) -> int:
    stop = _GUARD_BREAK.search(folded, end)
    return stop.start() if stop is not None else len(folded)


def _clause(folded: str, start: int, end: int) -> str:
    """The clause the words at ``folded[start:end]`` are said in."""
    return folded[_clause_start(folded, start):_clause_ends(folded, end)]


_SENTENCE_STOP = re.compile(r"[.!?。！？]+(?=\s|$|[\"')\]])")


def _asked(folded: str, end: int) -> bool:
    """Whether the sentence the words before ``end`` belong to is a question."""
    stop = _SENTENCE_STOP.search(folded, end)
    return stop is not None and "?" in stop.group(0).replace("？", "?")


#: A clause that asks how things are: "do other cars have this problem?",
#: "which other units are empty?". Not one that puts something forward: "what
#: if I went elsewhere?", "do I go to another dealer?", "is there any room if
#: I pay today?", "did you know another dealer has it for less?".
_ASKS_A_FACT = re.compile(
    r"\W*(?:(?:so|and|or|but|well|ok|okay|hey|hi|sorry|then|now|yes|no|[a-z]+(?=\s*,))[\s,]+)*"
    r"(?:(?:is|are|was|were|do|does|did|has|have|got)(?:n't)?\s+"
    r"(?!(?:i|we)\b|you\s+(?:know|think|realize|realise|understand|see|hear|agree|want|mind)\b(?!\s+(?:if|whether|wh[a-z]+|how|any)\b))"
    r"|which\b|who(?:'s|\s)|whose\b|what\s+(?:other|kind|sort|else|happens|happened|makes)\b|how\s+(?:many|much|often|old|long|firm|flexible)\b"
    r"|(?:where|when|what|how)(?:'s|'re|\s+(?:is|are|was|were|do|does|did))\b(?!\s+you\s+(?:say|think)\b))"
)
_PUTS_FORWARD = re.compile(r"\bif\s+(?:i|we)\b")
_ASK_BREAK = re.compile(r"[,;:]\s+|\s[—–-]\s|\b(?:but|and|so|or|because|since)\s+")


def _asks_a_fact(folded: str, start: int, end: int) -> bool:
    """Whether what is said at ``start`` stands in a question about how things are."""
    if not _asked(folded, end):
        return False
    begins = max((m.end() for m in _SENTENCE_STOP.finditer(folded, 0, start)), default=0)
    stop = _SENTENCE_STOP.search(folded, end)
    sentence = folded[begins:stop.start() if stop is not None else len(folded)]
    clause = begins
    for found in _ASK_BREAK.finditer(folded, begins, start):
        # "Hey, do other cars...": what stands before the comma is no clause.
        if len(folded[clause:found.start()].split()) > 2:
            clause = found.end()
    return _ASKS_A_FACT.match(folded, clause) is not None and not _PUTS_FORWARD.search(sentence)


def phrase_hit(
    text: str, phrases: Sequence[str], *, unless_negated: bool = False, unless_asked: bool = False,
    unless_fact_asked: bool = False, unless_followed: bool = False, without: Sequence[str] = (),
) -> bool:
    """Whether ``text`` says any of ``phrases``, as whole words.

    A phrase is not said where one of the guards holds: after a "not" in
    its clause (``unless_negated``), inside a question (``unless_asked``),
    or only in one that asks how things are (``unless_fact_asked``: "do
    other cars have this problem?", but not "what if I went elsewhere?"),
    with anything after it in the line (``unless_followed``: "never mind
    the title" withdraws nothing), or in a clause that also says one of
    ``without`` ("I lost the receipt" proves nothing; "I haven't lost the
    receipt" does, where the word is itself denied).
    """
    folded = fold(text)
    spoils = [_phrase_pattern(phrase) for phrase in without]
    for phrase in phrases:
        for match in _phrase_pattern(phrase).finditer(folded):
            if unless_negated and _negated(folded, match.start()):
                continue
            if unless_asked and _asked(folded, match.end()):
                continue
            if unless_fact_asked and _asks_a_fact(folded, match.start(), match.end()):
                continue
            if unless_followed and _SAYS_MORE.search(folded, match.end()):
                continue
            if spoils:
                begins, ends = _clause_start(folded, match.start()), _clause_ends(folded, match.end())
                if any(
                    not _negated(folded, spoil.start())
                    for pattern in spoils for spoil in pattern.finditer(folded, begins, ends)
                ):
                    continue
            return True
    return False


def phrase_refused(text: str, phrases: Sequence[str]) -> bool:
    """Whether ``text`` says any of ``phrases`` only to turn it down: "I don't want 18 months"."""
    folded = fold(text)
    hits = [
        _negated(folded, match.start())
        for phrase in phrases for match in _phrase_pattern(phrase).finditer(folded)
    ]
    return bool(hits) and all(hits)


def find_moves(
    logic: ScenarioLogic, text: str, read: Optional[BillRead] = None, offered: Optional[str] = None,
    tab: Optional[Mapping[str, int]] = None, *, own: Sequence[float] = (), yes_makes: Collection[str] = (),
) -> List[str]:
    """The ids of the moves code can find in the player's line, in authored order.

    ``read``: what the line does to the bill (``read_bill``), from a caller
    that has the bill in hand. Without it the line is read against an empty one.
    ``offered``: the item the character's last line offered. ``tab``: the bill.
    ``own``: the figures the character has named, which cite nothing said back
    to it ("your ad has it listed at 15,500"). ``yes_makes``: the moves that a
    yes to the character's last line makes (``moves_asked``).
    """
    found: List[str] = []
    amounts: Optional[List[Amount]] = None
    order = logic.order
    ordered = set()
    if order is not None:
        read = read or read_bill(order, text)
        ordered = {order.item(item_id).counts_as for item_id, _ in read.ordered}  # type: ignore[union-attr]

    def names_figure(wanted: str) -> bool:
        nonlocal amounts
        if amounts is None:
            guard = logic.guard
            amounts = find_amounts(text, guard.scale if guard else "none")
        return any(_is_figure(a, wanted) for a in amounts)

    def cites_figure(wanted: str) -> bool:
        """A figure that could be a price of the thing, and is not one the character gave."""
        neg = logic.negotiation
        if neg is None or wanted != "money":
            return names_figure(wanted)
        names_figure(wanted)
        low, high = neg.check_range
        theirs = [value for value in own if neg.span is None or not neg.span[0] <= value <= neg.span[1]]
        return any(
            # "13.5 to 14.2" are prices here. A whole small number may count things ("14 comparable cars").
            (_is_figure(a, wanted) or (a.small and not float(a.value).is_integer()))
            and low <= a.scaled(neg.scale).value <= high
            and not any(same(a.scaled(neg.scale).value, value) for value in theirs)
            for a in amounts or ()
        )

    # "Sí, un cruasán." to "¿Te traigo la cuenta?" orders the croissant, and is no yes to the bill.
    changes = read is not None and bool(read.ordered or read.cancelled or read.unclear or read.choosing or read.placing)
    yes = bool(yes_makes) and not changes and is_yes(text)
    for move in logic.moves:
        if move.by_order:
            if move.id in ordered:
                found.append(move.id)
            continue
        if yes and move.id in yes_makes:
            found.append(move.id)
            continue
        if move.question and asks_question(text):
            found.append(move.id)
            continue
        if move.also:
            # Both in one sentence: "want to go first? I'm still choosing a
            # coffee" invites nobody.
            said = any(
                phrase_hit(
                    sentence, move.phrases,
                    unless_negated=move.unless_negated, unless_asked=move.unless_asked,
                    unless_fact_asked=move.unless_fact_asked, without=move.without,
                ) and phrase_hit(sentence, move.also)
                for sentence in split_sentences(straighten(text))
            )
        else:
            # "¿Cuánto es el zumo?" asks for a price, and not for the bill.
            asks_bill = order is not None and read is not None and move.id == order.bill_on
            said = bool(move.phrases) and phrase_hit(
                without_prices(order, text, read, offered, tab) if asks_bill else text,  # type: ignore[arg-type]
                move.phrases, unless_negated=move.unless_negated, unless_asked=move.unless_asked,
                unless_fact_asked=move.unless_fact_asked, unless_followed=move.unless_followed, without=move.without,
            )
        if move.both:
            # A phrase and a figure in the same line: "comps" alone cites nothing.
            if said and move.number is not None and cites_figure(move.number):
                found.append(move.id)
        elif said or (move.number is not None and names_figure(move.number)):
            found.append(move.id)
    return found


#: "¿Algo más, o te traigo la cuenta?": a yes does not say which.
_ONE_OR_OTHER = re.compile(r"(?<![a-z'])(?:o|u|or|ou|oder)(?![a-z'])|それとも")


def moves_asked(logic: ScenarioLogic, reply: str) -> Tuple[str, ...]:
    """The moves that a yes to the character's ``reply`` makes: "¿Te traigo la cuenta?" (``detect.yes_to``)."""
    if not any(move.yes_to for move in logic.moves):
        return ()
    questions = [sentence for sentence in split_sentences(straighten(reply)) if _is_question(sentence)]
    if not questions or _ONE_OR_OTHER.search(fold(questions[-1])) is not None:
        return ()
    return tuple(move.id for move in logic.moves if move.yes_to and phrase_hit(questions[-1], move.yes_to))


# ---------------------------------------------------------------------------
# A line that only asks to hear it again
# ---------------------------------------------------------------------------

#: Ways of asking for the last line again, or more slowly, in the languages
#: the official packs are played in. Matched on folded text: no case, no
#: Latin accents.
_AGAIN = re.compile(
    r"(?<![a-z0-9'])(?:"
    # English
    r"(?:say|repeat|rephrase)\s+(?:that|it|this)(?:\s+again)?|say\s+again|come\s+again|repeat|rephrase"
    r"|what\s+was\s+(?:that|the\s+question)|what\s+did\s+you\s+(?:just\s+)?(?:say|ask)"
    r"|(?:didn't|did\s+not|couldn't|could\s+not|can't|cannot|don't|do\s+not)\s+(?:quite\s+|really\s+)?"
    r"(?:catch|hear|understand)"
    r"|(?:didn't|did\s+not|don't|do\s+not)\s+(?:quite\s+|really\s+)?(?:get|follow)\s+(?:that|you|it)"
    r"|missed\s+that|one\s+more\s+time|once\s+more|(?:more\s+)?slowly|slower|slow\s+down"
    # Spanish
    r"|repetir(?:lo|la|melo)?|repit[ae](?:s|lo|la|melo)?|otra\s+vez|de\s+nuevo|una\s+vez\s+mas"
    r"|(?:mas\s+)?(?:despacio|lento|lentamente)"
    r"|no\s+(?:(?:te|le|lo|la)\s+)?(?:he\s+)?"
    r"(?:entiendo|entendi|entendido|comprendo|comprendi|comprendido)"
    r"|(?:como|que)\s+(?:dice|dices|dijo|dijiste|ha\s+dicho|has\s+dicho)"
    # French
    r"|repeter|repetez|repete|encore\s+une\s+fois|(?:plus\s+)?lentement|moins\s+vite"
    r"|(?:je\s+)?(?:ne\s+|n')?comprends\s+pas"
    r"|(?:je\s+)?(?:n'|ne\s+)?ai\s+pas\s+(?:bien\s+)?(?:compris|entendu)|pas\s+compris"
    # Japanese in Latin letters
    r"|mou?\s+ichido|mou?\s+ikkai|yukkuri|wakarimasen(?:\s+deshita)?"
    r")(?![a-z0-9'])"
)
#: The same in kana and kanji, matched as text.
_AGAIN_KANA = (
    "もう一度", "もういちど", "もう一回", "もういっかい", "ゆっくり",
    "わかりません", "分かりません", "聞き取れません", "聞こえません",
)
#: One word that asks for it again when it is the whole line: "Pardon?".
_AGAIN_BARE = frozenset({"pardon", "huh", "eh", "what", "como", "que", "comment", "quoi", "hein"})
#: Of those, the ones that need no question mark to be a request.
_AGAIN_BARE_PLAIN = frozenset({"pardon", "huh"})
#: All that may stand beside such a word: "Sorry, what?", "Pardon me?".
_AGAIN_BARE_WITH = frozenset({
    "sorry", "i'm", "im", "oh", "um", "uh", "er", "hmm", "excuse", "me", "perdon", "perdona",
    "perdone", "disculpe", "desole", "desolee", "excusez", "moi", "sumimasen",
})
#: What such a line may say around the request and still say nothing else:
#: an apology, a please, who is being asked, what is to be said again.
_AGAIN_FILLER = frozenset({
    # English
    "sorry", "i'm", "im", "i", "am", "so", "very", "please", "excuse", "me", "could", "can",
    "would", "will", "you", "you're", "your", "are", "just", "that", "it", "this", "the", "a",
    "an", "bit", "little", "again", "um", "uh", "er", "erm", "hmm", "oh", "wait", "ok", "okay",
    "hey", "well", "quite", "really", "for", "to", "do", "did", "mind", "say", "saying", "said",
    "asking", "asked", "mean", "meant", "last", "first", "part", "question", "price", "total",
    "number", "figure", "amount", "thing", "sentence", "word", "one", "more", "time", "what",
    "was", "is", "there", "sir", "ma'am", "madam", "miss", "mr", "ms", "mrs", "if", "much",
    "too", "fast", "quick", "quickly", "and", "speak", "talk", "pardon",
    # Spanish
    "perdon", "perdona", "perdone", "disculpe", "disculpa", "lo", "siento", "por", "favor",
    "puede", "puedes", "podria", "podrias", "la", "le", "te", "se", "usted", "tu", "un", "una",
    "poco", "poquito", "bien", "muy", "es", "que", "eso", "esto", "mas", "senor", "senora",
    "senorita", "oiga", "oye", "ay", "eh", "pues", "vale", "bueno", "pregunta", "precio",
    "ultimo", "ultima", "parte", "cosa", "hablar", "hable", "habla", "decir", "decirlo",
    "rapido", "demasiado", "el", "y", "como",
    # French
    "desole", "desolee", "excusez", "moi", "s'il", "vous", "plait", "pouvez", "pourriez",
    "peux", "je", "j'ai", "peu", "tres", "ca", "cela", "c'est", "prix", "euh", "monsieur",
    "madame", "mademoiselle", "parler", "parlez", "dire", "trop", "vite", "et", "est", "ce",
    "qu'est",
    # Japanese in Latin letters
    "sumimasen", "suimasen", "gomennasai", "gomen", "onegaishimasu", "onegai", "shimasu",
    "kudasai", "itte", "hanashite", "moraemasu", "kuremasu", "ka", "chotto", "ano", "eto",
    "etto", "desu", "ga", "wa", "o", "wo", "ne", "yo", "mo",
})
_AGAIN_KANA_FILLER = tuple(sorted(
    {
        "すみません", "すいません", "ごめんなさい", "お願いします", "おねがいします", "お願いできますか",
        "ください", "下さい", "言って", "いって", "話して", "はなして", "もらえますか", "いただけますか",
        "くれますか", "でした", "ですが", "ですか", "です", "あのう", "あの", "ええと", "えっと",
        "ちょっと", "よく", "は", "を", "が", "に", "で", "も", "か", "ね", "よ", "と",
    },
    key=len, reverse=True,
))
_NAME_WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)*")
_STARTS_SENTENCE = re.compile(r"(?:^|[.!?。！？¿¡]\s*)$")


def _names_said(text: str) -> frozenset:
    """Words written with a capital inside a sentence, folded: who the line is said to."""
    return frozenset(
        fold(match.group(0))
        for match in _NAME_WORD.finditer(text)
        if match.group(0)[:1].isupper() and not _STARTS_SENTENCE.search(text[:match.start()])
    )


def asks_again(text: str) -> bool:
    """Whether the line only asks the character to say it again, or more slowly.

    "Sorry, could you repeat the question?", "¿Puede repetirlo más despacio,
    por favor?", "もう一度お願いします", "Pardon?". Such a line answers
    nothing, so it is not counted as the player's reply (``begin_turn``).

    It is read strictly, because a line wrongly taken for one would cost the
    player a real answer: around the request the line may hold only an
    apology, a please, the name of the one being asked, and what is to be
    said again. Any other word, a "don't" or a "no" among them, and it is not
    one: "I had to repeat the migration twice", "Don't repeat that". One word
    alone ("What?", "¿Cómo?") is a request only as a question: "Como." is
    Spanish for "I eat". (``convsim_prompt.asks_for_repeat``
    is the loose reading of the same thing, used to excuse a reply that
    repeats: there a line wrongly taken for a request costs nothing.)
    """
    straight = straighten(text)
    folded = fold(straight)
    if not folded:
        return False
    if _CJK.search(folded):
        rest, asked = folded, False
        for phrase in _AGAIN_KANA:
            if phrase in rest:
                asked, rest = True, rest.replace(phrase, " ")
        if not asked:
            return False
        rest = _KANA_PUNCT.sub("", rest)
        for word in _AGAIN_KANA_FILLER:
            rest = rest.replace(word, "")
        return _CJK.search(rest) is None and re.search(r"[a-z0-9]", rest) is None
    words = _WORD.findall(folded)
    names = _names_said(straight)
    requests = list(_AGAIN.finditer(folded))
    if not requests:
        # No request in words. One word can still be one, as the whole line.
        return (
            any(word in _AGAIN_BARE for word in words)
            and all(word in _AGAIN_BARE or word in _AGAIN_BARE_WITH or word in names for word in words)
            and (asks_question(straight) or any(word in _AGAIN_BARE_PLAIN for word in words))
        )
    rest = folded
    for match in reversed(requests):
        rest = rest[:match.start()] + " " + rest[match.end():]
    return all(word in _AGAIN_FILLER or word in names for word in _WORD.findall(rest))


_GOODBYE = re.compile(
    r"(?<![a-z])(?:adios|hasta (?:luego|ahora|manana|pronto|otra|la (?:vista|proxima))|chao|chau|nos vemos|buen dia"
    r"|(?:good)?bye|see you|au revoir|a bientot|bonne (?:journee|soiree)|tschuss|auf wiedersehen|sayonara|shitsurei)(?![a-z])"
    r"|さようなら|さよなら|失礼します|また来ます|またね"
)
#: "Muchas gracias, ¿eh?" asks nothing.
_TAG_QUESTION = re.compile(r"[,¿\s]+(?:eh|vale|no|s[ií]|verdad|ok|okay|right)\s*\?", re.IGNORECASE)


def says_goodbye(text: str) -> bool:
    """Whether a customer is leaving, whatever else the line says."""
    return _GOODBYE.search(fold(text)) is not None


def waits_for_answer(text: str) -> bool:
    """Whether the line asks anything: "¿Tienes cambio?", and not "gracias, ¿eh?"."""
    return asks_question(_TAG_QUESTION.sub(" ", straighten(text)))


#: Words in a row a sentence shares with a line for it to be saying the same
#: thing, and characters in a row in writing without spaces.
_ECHO_WORDS = 4
_ECHO_CHARACTERS = 8


def echoes(text: str, lines: Sequence[str]) -> bool:
    """Whether a sentence of ``text`` says what one of ``lines`` says.

    For a reply that one of the scenario's own lines is about to follow: a
    sentence that shares four words in a row with that line, or says nothing
    the line does not ("¡Hasta luego!" before "¡Gracias a ti! ¡Hasta
    luego!"), would be said twice.
    """
    theirs = [fold(straighten(line)) for line in lines]
    their_words = [_WORD.findall(line) for line in theirs]
    their_cjk = ["".join(_CJK.findall(line)) for line in theirs]
    for sentence in split_sentences(straighten(text)):
        folded = fold(sentence)
        words = _WORD.findall(folded)
        cjk = "".join(_CJK.findall(folded))
        if cjk:
            runs = {cjk[i:i + _ECHO_CHARACTERS] for i in range(len(cjk) - _ECHO_CHARACTERS + 1)}
            if any(cjk in line or any(run in line for run in runs) for line in their_cjk if line):
                return True
            continue
        if not words:
            continue
        runs = {tuple(words[i:i + _ECHO_WORDS]) for i in range(len(words) - _ECHO_WORDS + 1)}
        for line in their_words:
            if all(word in line for word in words):
                return True
            if any(tuple(line[i:i + _ECHO_WORDS]) in runs for i in range(len(line) - _ECHO_WORDS + 1)):
                return True
    return False


def _is_figure(amount: Amount, wanted: str) -> bool:
    if wanted == "money_or_percent":
        # An ask: a sum, or a percentage however it is put ("ten percent more").
        return amount.kind == PERCENT or (not amount.relative and _is_figure(amount, "money"))
    if amount.relative and wanted != "any":
        return wanted == "money" and amount.kind in (MONEY, BARE)
    if wanted == "percent":
        return amount.kind == PERCENT
    if wanted == "money":
        # A bare number counts as money only when it is too big to be a count.
        return amount.kind == MONEY or (amount.kind == BARE and (amount.short or amount.value >= 100))
    return amount.kind != OTHER and (amount.kind != BARE or amount.short or amount.value >= 100 or amount.small)


# ---------------------------------------------------------------------------
# The player's offer
# ---------------------------------------------------------------------------

_FILLER = (
    r"(?:\s+(?:around|about|like|roughly|maybe|just|only|exactly|say|a\s+total\s+of|something\s+like"
    r"|more\s+like|closer\s+to|nearer(?:\s+to)?|somewhere|in|cash|today|right\s+now|now"
    r"|you|it|that|this|the|your|is|of|at|for|to))*"
)

# Words that make the figure after them the player's own.
_OFFER_BEFORE = re.compile(
    r"(?:"
    r"\bi(?:'ll|\s+will|\s+can|\s+could|'d|\s+would|'m\s+willing\s+to|\s+am\s+willing\s+to|'d\s+like\s+to|\s+would\s+like\s+to|\s+want\s+to)?"
    r"\s+(?:do|pay|give|offer|go|take|accept|settle|propose|need|charge|bill|ask|quote|counter"
    r"|spend|afford|manage|swing|live\s+with|(?:stretch|come|move)(?:\s+(?:up\s+)?to)?"
    r"|(?:re-?)?(?:sign|new)(?:\s+(?:it|the\s+(?:lease|renewal|papers?)))?(?:\s+today|\s+now|\s+right\s+now)?\s+(?:at|for)"
    r"|write\s+(?:you\s+)?a\s+check(?:\s+for)?)\b"
    r"|\bhow\s+about\b|\bwhat\s+about\b|\bwhat\s+if\s+(?:we|i)\s+(?:say|said|do|did)\b"
    r"|\b(?:would|could|can|will)\s+you\s+(?:take|do|accept|consider|go|come\s+down\s+to|get\s+to|meet\s+me\s+at|pay|cover"
    r"|live\s+with|work\s+with|manage|swing)\b"
    r"|\b(?:can|could|shall)\s+we\s+(?:do|say|land\s+on|settle\s+(?:on|at|for)|agree\s+(?:on|to)|make\s+it|call\s+it"
    r"|meet\s+at|get\s+to)\b"
    r"|\bi(?:'m|\s+am|\s+was)\s+(?:hoping|looking)\s+(?:for|to\s+pay|to\s+be\s+at|to\s+get|to\s+stay\s+(?:at|under|around))\b"
    r"|\ball\s+(?:i|we)(?:'ve|\s+have|\s+can|\s+could|\s+got)?(?:\s+\w+){0,2}?\s+is\b"
    r"|\b(?:i|we)(?:'m|\s+am|'re|\s+are|'d\s+be|\s+would\s+be|'ll\s+be)\s+(?:(?:more\s+than|very|really|quite|still)\s+)?"
    r"(?:willing|prepared|ready|happy|able|glad)\s+to\s+(?:do|pay|give|offer|go|take|accept|sign|settle)\b"
    r"|\b(?:i|we)(?:'m|\s+am|'re|\s+are)\s+(?:asking(?:\s+for)?|charging|quoting|bidding)\b"
    r"|\bi\s+want\b|\bif\s+you(?:'ll|'d|\s+can|\s+could|\s+will|\s+would)?\s+(?:do|take|accept|go|get\s+to|make\s+it)\b"
    # "I'd want 2,500 for that", "I'd like it at 13,500", "my best is 13,500".
    r"|\bi(?:'d|\s+would)\s+(?:like|want|love|prefer|rather\s+(?:pay|do|say))\b"
    r"(?:\s+(?:it|this|that|her|him)\s+(?:for|at)\b|\s+to\s+(?:be|land|end\s+up|stay|come\s+in|see(?:\s+(?:it|this|that))?)\b"
    r"(?:\s+(?:at|around|on))?)?"
    r"|\bmy\s+(?:(?:absolute|very)\s+)?(?:best|max(?:imum)?|top|final|ceiling)\s+(?:is|would\s+be)\b"
    r"|\bi\s+(?:meant|mean|said)\b"
    # "Is there room to land closer to 1,540?"
    r"|\b(?:is|was)\s+there\s+(?:any\s+)?(?:room|a\s+way|flexibility)\s+to\s+(?:land|get|come|go|settle|end\s+up|be)\b"
    r"(?:\s+(?:down|up|on|at))?"
    r"|\b(?:any\s+chance|do\s+you\s+think|think)\s+you(?:'d|'ll|\s+would|\s+could|\s+can|\s+will)\s+(?:take|do|accept|go)\b"
    r"|\blet\s+me\s+(?:get|have|take|buy)\s+(?:it|this|that|the\s+\w+)\s+(?:for|at)\b"
    r"|\b(?:get|have|buy)\s+(?:it|this|that)\s+(?:for|at)\b"
    r"|\bthe\s+(?:absolute\s+|very\s+)?(?:most|max(?:imum)?|highest|best)\b(?:\s+\w+){0,4}?\s+is\b"
    r"|\bput\s+me\s+down\s+(?:for|at)\b|\bgets\s+you\b|(?:^|[.!?,;]\s*)(?:just\s+|please\s+)?take\b"
    r"|\bwhat\s+(?:would|do)\s+you\s+say\s+to\b|\bhow\s+(?:does|would)\b|\bhow's\b"
    r"|\b(?:i|we)(?:'d|\s+would|'m|\s+am|'re|\s+are)\s+(?:be\s+)?(?:comfortable|okay|ok|fine|good|happy|all\s+right|alright)\s+(?:at|with)\b"
    r"|\b(?:i|we)(?:'d|\s+would)?\s+feel\s+(?:good|fine|okay|ok|comfortable|better)\s+(?:about|at|with)\b"
    r"|\bi(?:'m|\s+am)\s+(?:more\s+like|closer\s+to|nearer(?:\s+to)?|around|about)\b"
    r"|\b(?:i|we)\s+had\s+in\s+mind\s+(?:is|was)\b"
    r"|\b(?:a\s+)?fair\s+(?:price|number|offer|deal|figure|rent|rate|fee)(?:\s+here)?\s+(?:is|would\s+be)\b"
    r"|\b(?:price|number|figure|rent|rate|fee)\s+should\s+be\b"
    r"|\bmy\s+(?:estimate|quote|price|rate|fee|number|ask|figure|bid|offer)\b(?:\s+\w+){1,5}?\s+(?:is|would\s+be|will\s+be|comes?\s+to)\b"
    r"|\bmeet\s+(?:me|you|in\s+the\s+middle)?\s*at\b"
    r"|\bmy\s+(?:best\s+|final\s+|top\s+|max(?:imum)?\s+|last\s+|first\s+|opening\s+|counter\s*)?"
    r"(?:offer|price|number|bid|budget|ask|rate|fee|quote|figure|limit|counter)\b"
    r"|\boffer(?:ing)?\b|\bi\s+was\s+thinking\b|\bi'm\s+(?:at|thinking)\b|\bi\s+am\s+(?:at|thinking)\b"
    r"|\blet's\s+(?:say|do|call\s+it|make\s+it|settle|meet\s+at|shake\s+on|agree\s+on|go\s+with|land\s+(?:on|at))\b"
    r"|\b(?:that's|that\s+is|here's|here\s+is|this\s+is)\s+(?:my|our)\s+(?:(?:best|final|last|firm|top|new)\s+)?(?:offer|number|price|bid|figure)\s*[,:—–-]"
    r"|\bhere(?:'s|\s+is)\s+what\s+(?:i|we)(?:'ll|\s+will|\s+can)\s+(?:do|pay|offer|give\s+you)\s*[,:—–-]"
    r"|\bcall\s+it\b|\bmake\s+it\b"
    r"|\bdeal\s+at\b|\bdone\s+at\b|\bsettle\s+(?:at|on|for)\b|\bpropos(?:e|ing)\b|\bcounter(?:ing)?\b"
    r"|\bgo\s+as\s+(?:high|low)\s+as\b|\b(?:tops?|max(?:es)?|caps?)\s+out\s+at\b|\bbudget\s+(?:is|of)\b"
    # "I'd say 13,900", "I think 13,800": the speaker's own figure, as an opinion.
    r"|\bi(?:'d|\s+would)?\s+(?:say|think|guess|figure|reckon)\b"
    # "Could you bring your price down to 13,800?", "drop it to 13,800".
    r"|\b(?:bring|get|drop|lower|cut|knock|take|move|come|go)\b(?:\s+\w+){0,3}?\s+down\s+to\b"
    r"|\b(?:bring|get|raise|bump|move|come|go)\b(?:\s+\w+){0,3}?\s+up\s+to\b"
    r"|\b(?:drop|lower|cut|reduce|raise|increase|bump)\b(?:\s+\w+){0,3}?\s+to\b"
    r"|\blet\s+(?:it|her|him|this|that|the\s+\w+)\s+go\s+(?:for|at)\b"
    r")" + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
_NOT = (
    r"(?:not|never|won't|can't|cannot|can\s+not|couldn't|wouldn't|don't|doesn't|didn't|ain't|"
    r"no\s+way|refuse\s+to|refusing\s+to)"
)
_PAY_VERB = (
    r"(?:pay|paying|give|giving|do|doing|spend|spending|accept|accepting|take|taking|go|going|"
    r"agree\s+to|agreeing\s+to|sign\s+(?:at|for)|signing\s+(?:at|for)|offer|offering|charge|charging)"
)
# "I can't go above 14,000", "I'm not paying more than 14,000": a ceiling (or,
# for someone being paid, a floor) is an offer at that figure.
_CAP_BEFORE = re.compile(
    r"(?:\b" + _NOT + r"\b(?:\s+\w+){0,3}?\s+" + _PAY_VERB + r"\s+"
    r"(?:any\s+|a\s+penny\s+|a\s+cent\s+|a\s+dollar\s+)?"
    # "No more than 14,200", "Not a penny over 14,000": the same with no verb.
    r"|(?:^|[.!?,;]\s*)(?:no|not|nothing)\s+(?:a\s+penny\s+|a\s+cent\s+|a\s+dollar\s+)?"
    # "I can't do it for less than 1,500", "I can't afford more than 1,500".
    r"|\b" + _NOT + r"\b(?:\s+\w+){0,2}?\s+(?:(?:do|build|add|take|finish|handle|accept|sell|deliver)\s+(?:it|this|that|them|(?:all|the)\s+(?:\w+\s+){0,2}?\w+)(?:\s+on)?\s+for"
    r"|afford|manage|swing|justify|charge|handle)\s+(?:any\s+|anything\s+|a\s+penny\s+|a\s+cent\s+|a\s+dollar\s+)?)"
    r"(?:above|over|higher\s+than|more\s+than|past|beyond|below|under|lower\s+than|less\s+than)"
    + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# Somebody at home who has a say in what the speaker spends, and what makes
# the figure they said the speaker's limit.
_MY_SIDE_SAYS = re.compile(
    r"\bmy\s+(?:wife|husband|partner|spouse|fianc[eé]e?|girlfriend|boyfriend|better\s+half|dad|mom|mum|father|mother|parents|family|accountant|business\s+partner)"
    r"(?:\s+and\s+i)?\s+(?:(?:just|only|already)\s+)*(?:says?|said|agreed(?:\s+on)?|set(?:\s+(?:a|the|my|our)\s+(?:limit|max|budget)\s+(?:at|of))?|told\s+me|capped\s+(?:me|us|it)\s+at"
    r"|won't\s+(?:let\s+me\s+)?go\s+(?:over|past|above|higher\s+than|beyond))\s*\$?\s*$",
    re.IGNORECASE,
)
_NO_MORE_AFTER = re.compile(
    r"^\s*,?\s*(?:dollars?\s*,?\s*|bucks\s*,?\s*)?(?:(?:and|but)\s+)?(?:not\s+(?:a|one)\s+(?:dollar|penny|cent)\s+(?:more|over)|no\s+(?:more|higher)|tops\b|max(?:imum)?\b|at\s+(?:the\s+)?most"
    r"|that's\s+(?:it|all|the\s+(?:limit|max(?:imum)?|most|end))|or\s+(?:nothing|no\s+deal|(?:i|we)\s+walk))",
    re.IGNORECASE,
)
# "I'm not paying 15,000": a figure being turned down, not put forward.
_REFUSE_BEFORE = re.compile(
    r"\b" + _NOT + r"\b(?:\s+\w+){0,3}?\s+" + _PAY_VERB + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# Words that make the figure after them somebody else's: a listing, the
# market, or the character's own price being quoted back.
_CITE_BEFORE = re.compile(
    r"(?:"
    r"\blist(?:s|ed|ing|ings)?\b(?:\s+\w+){0,3}?|\bgoing\s+for\b|\bgo(?:es)?\s+for\b|\bsell(?:s|ing)?\s+for\b"
    r"|\bsold\s+for\b|\bpriced\s+at\b|\basking(?:\s+price)?\b"
    r"|\byou(?:'re|\s+are|\s+were)?\s+(?:asking|at|quoting|offering|saying|charging|proposing)\b"
    r"|\byou\s+(?:said|quoted|offered|mentioned|proposed|want|wanted)\b"
    # "You sold one for 14,200 last month", "you had it listed at 14,200".
    r"|\byou\s+(?:sold|listed|advertised|priced|posted|had|let)\b(?:\s+\w+){0,4}?\s+(?:for|at)\b"
    r"|\byour\s+(?:price|number|offer|quote|counter|figure|proposal|increase)\b"
    r"|\bsticker(?:\s+price)?\b|\bcomps?\b|\bcomparable\w*\b(?:\s+\w+){0,4}?|\bmarket(?:\s+value|\s+rate|\s+price)?\b"
    r"|\bworth\b|\bbook\s+value\b|\bbetween\b|\brange\b|\belsewhere\b|\bonline\b"
    r"|\bsaw\b(?:\s+\w+){0,5}?|\bfound\b(?:\s+\w+){0,5}?|\bpaid\b|\bcurrently\b|\bright\s+now\b"
    r"|\bcurrent\s+(?:rent|rate|price|salary|pay)\b|\brent\s+is\b|\bcontract\s+(?:is|was|says)\b"
    r"|\boriginal(?:ly)?\b|\bused\s+to\b"
    r")" + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# A range carries the reading of its first figure to its second.
_RANGE_JOIN = re.compile(r"^\s*(?:to|and|through|or|-|–|—)\s*\$?\s*$", re.IGNORECASE)
# What a figure can follow and still lead what is said: "Okay, so 14,200 then".
_LEADS = re.compile(
    # "Alright Ray, 14,200". Not "Carvana, 13,800".
    r"^(?:\W*(?:(?:so|then|and|well|now)\W+)*(?:ok|okay|look|listen|hey|alright|all\s+right|fine|hi|hello|yes|yeah|come\s+on)\W+"
    r"(?!(?:carvana|carmax|kbb|kelley|edmunds|zillow|trulia|craigslist|autotrader|cargurus|vroom|carfax|ebay|facebook)\b)"
    r"(?-i:[A-Z][a-z]{1,14})\b\W*[,.;:!—–-])?"
    r"(?:\W*(?:so|then|and|well|ok|okay|look|listen|honestly|frankly|realistically|actually|really"
    r"|i\s+mean|you\s+know|you\s+know\s+what|see|hey|now|right|alright|all\s+right|yeah|yes|no|fine|sure|anyway"
    r"|basically|say|maybe|just|um|uh|hmm|oh|therefore|final\s+(?:answer|offer|number)|last\s+(?:offer|number)"
    r"|best\s+offer|bottom\s+line|tops|max|(?:like|as)\s+i\s+said|again|still|same\s+as\s+before|come\s+on|c'mon"
    r"|to\s+me|for\s+me|personally|in\s+my\s+(?:opinion|view|book|mind)|if\s+you\s+ask\s+me|at\s+most|at\s+best)\b)*\W*$",
    re.IGNORECASE,
)
# ...and what makes the figure after it a rough one, or announces it.
_LEADS_ROUGHLY = re.compile(
    r"^(?:\W*(?:so|then|and|well|ok|okay|look|listen|honestly|maybe|perhaps|probably|just|um|uh|hmm|oh|fine|alright|sure|yeah|yes|no|say)\b)*\W*"
    r"(?:(?:somewhere|something|someplace)\s+(?:around|about|near|like|closer\s+to|close\s+to|in\s+the\s+neighbou?rhood\s+of)|(?:a\s+(?:bit|little)\s+)?closer\s+to|more\s+like"
    r"|around|about|roughly|approximately|perhaps|up\s+to|at\s+least|nothing\s+(?:over|above|under|below)"
    r"|(?:let\s+me|i(?:'ll|'d\s+like\s+to|\s+want\s+to|\s+can))\s+make\s+(?:you\s+)?an?\s+(?:\w+\s+)?offer|i\s+have\s+an?\s+(?:\w+\s+)?offer(?:\s+for\s+you)?"
    r"|(?:i(?:'ll)?\s+)?tell\s+you\s+what|here'?s\s+(?:the\s+(?:deal|thing)|(?:a|my)\s+(?:number|thought|proposal|idea|offer))|how(?:'s|\s+is)\s+this|let's\s+see)\W*$",
    re.IGNORECASE,
)
# A figure the speaker concludes from what they have just said: "comps are
# 13,500 to 14,200, so 13,800", "given the comps, 13,800". It is theirs even
# though the line is about the market too.
_CONCLUDES = re.compile(
    r"\b(?:so|then|therefore)\W*$"
    r"|^\W*(?:(?:so|and|but|well|okay|ok|fine|alright|all\s+right|yes|yeah|look|listen|honestly|then)[,\s]+)*"
    r"(?:given|based\s+on|considering|with|after|because\s+of"
    r"|in\s+light\s+of|seeing(?:\s+as)?|knowing|since)\b[^.?!;]*,\s*$",
    re.IGNORECASE,
)
# ...and what may come after it: nothing, a tag ("cash", "out the door",
# "then"), or a clause of its own ("and you fix the chip", "if you throw in
# the mats"). A statement about the figure ("was the price last week", "is
# the average") is not among them.
_OFFER_TAIL = re.compile(
    r"^(?:\s*,?\s*(?:dollars?|bucks|usd|even|flat|at\s+(?:the\s+)?(?:most|least)|min(?:imum)?|on\s+the\s+(?:nose|dot)|firm|(?:in\s+)?total|in\s+all|altogether|all\s+told|all\s+in|all-in|(?:in\s+)?cash(?:\s+(?:in\s+hand|money))?|today|tonight|now|right\s+(?:now|here)"
    r"|out\s+the\s+door|otd|tax(?:es)?(?:\s+and\s+(?:fees|title))?\s+(?:included|in)|a\s+month|per\s+month|monthly|then|please|max|maximum|tops|final|okay|ok"
    r"|(?:with|on)\s+me|it\s+is)\b)*"
    r"\s*(?:$|[.!?;,:—–-]|(?:and|if|with|including|plus|but|or|when|once|provided|as\s+long\s+as|on\s+an?"
    r"|for\s+(?!(?:the\s+)?one\b|an?\b|another\b|theirs\b|his\b|hers\b)"
    r"|take\s+it|that's\s+it|how's\s+that|how\s+about\s+(?:it|that))\b)",
    re.IGNORECASE,
)
_PER_MONTH = re.compile(r"\s*,?\s*(?:(?:dollars?|bucks|usd|even|flat|a\s+month|per\s+month|monthly)\b\s*,?\s*)*", re.IGNORECASE)


def _little_after(tail: str, offered_with: Optional["re.Pattern[str]"]) -> bool:
    """Whether what follows a figure leaves it standing by itself.

    So does what the character's own offers come with, by the words for it
    (``offered_with``): "1,560 on twelve months.", of a twelve-month lease.
    """
    if _OFFER_TAIL.match(tail) is not None:
        return True
    named = offered_with.match(tail, _PER_MONTH.match(tail).end()) if offered_with is not None else None  # type: ignore[union-attr]
    return named is not None and _OFFER_TAIL.match(tail[named.end():]) is not None


# "13,500, 13,900 and 14,200", "one for 13,500 and another for 13,300": the
# next figure of a list of somebody else's figures is one of them too.
_LIST_COMMA = re.compile(r"^\s*,\s*\$?\s*$")
_LIST_JOIN = re.compile(
    r"^\s*,?\s*(?:and|or)\s+(?:(?:the\s+|an?\s+)?(?:one|other|others|another|second|third|rest|next)\s+)?"
    r"(?:(?:is|was|are|were)\s+)?(?:(?:for|at|around|about)\s+)?\$?\s*$",
    re.IGNORECASE,
)

# A figure is also somebody else's when the words leading up to it say so
# without standing next to it. First, the words that are only ever about what
# others ask or pay: "comps are 13,500 to 14,200", "the going rate for these
# is 14,200", "the dealer across town quoted me 13,600".
_MARKET_WORD = re.compile(
    r"\b(?:comparables?|comps?|similar|market|going\s+rate|average|typical(?:ly)?|usually|normally"
    r"|standard|industry|blue\s*book|book\s+value|kbb|kelley|edmunds|listings?|listed|advertised"
    r"|elsewhere|(?:every|any)where\s+else|online|website|internet|printouts?|screenshots?|competitors?|marketplace"
    r"|agenc(?:y|ies)"
    r"|(?<!my\s)(?<!our\s)range|(?:down|up)\s+the\s+(?:road|street)|across\s+town|next\s+door"
    r"|carmax|carvana|craigslist|autotrader|cargurus|truecar|zillow|trulia"
    r"|(?:at|on|from)\s+(?!(?:your|this|my|our)\b)(?:the\s+|that\s+|a\s+)?(?:[a-z]+\s+){0,2}?"
    r"(?:dealer|dealership|place|lot|store|shop|site|complex)"
    r"|(?:every(?:one|body)|any(?:one|body)|no(?:\s+one|body))\s+else|others"
    r"|other\s+(?!hand\b|day\b|than\b|thing\b|words\b|side\b|way\b)[a-z]+|another\s+(?!thing\b|way\b)[a-z]+"
    r"|(?:competing|better|his|her|their)\s+(?:offer|quote|bid|price|number|ask|listing|rate|fee|rent)s?"
    r"|(?:offer|quote|bid)s?\s+from"
    r"|(?:was|were|been|got|getting)\s+(?:quoted|offered|told)"
    r"|(?:have|get|buy|find|pick\s+up|grab)\s+(?!this\b)(?:(?:the|an?|that)\s+)?(?:[a-z']+\s+){0,2}?(?:one|ones)"
    r"|(?:find|get|buy)\s+(?:these|those)"
    r"|(?:quoted|told|offered|charged|sold|showed|gave)\s+(?:me|us)"
    r"|there(?:'s|\s+is|\s+are|\s+was|\s+were)\s+(?:one|another|an?|two|three|four|five|several|plenty|some|others|lots|many)"
    r")\b",
    re.IGNORECASE,
)
# How the speaker came to know a figure: "I've seen these for 13,500".
_FOUND_OUT = re.compile(
    r"\b(?:saw|seen|found|noticed|spotted|read|heard|checked|looked|googled|searched|researched"
    r"|pulled\s+up|came\s+across|dug\s+up|turned\s+up|showing|seeing)\b",
    re.IGNORECASE,
)
# What the speaker paid or was paid before: "I bought the same car for 14,300
# two years ago", "I got mine for 13,900". A report of the past offers nothing.
_REPORT = re.compile(
    r"\b(?:i|we)\s+(?:(?:just|only|already|once|actually|recently|originally|even)\s+)?"
    r"(?:paid|bought|sold|spent|leased|rented|purchased|financed|traded)\b"
    r"|\b(?:i|we)\s+got\s+(?:an?|the|my|one|it|mine|ours|this|that)\b"
    r"|\b(?:cost|ran|set)\s+(?:me|us)\b",
    re.IGNORECASE,
)
# Where a new phrase starts, short of a new clause: what was said before it is
# not said of the figure after it. "Given the comps, 13,800", "the tires are
# shot so 13,400", "the brakes are soft and 13,400 seems right".
_PHRASE_BREAK = re.compile(r"[,:]|\b(?:so|then|and)\b", re.IGNORECASE)
_LEAD_IN = re.compile(
    r"^(?:\W*(?:but|well|ok|okay|look|listen|honestly|frankly|realistically|actually|really|i\s+mean"
    r"|you\s+know|see|hey|now|right|alright|all\s+right|yeah|yes|no|plus|also|because|since|if|when"
    r"|while|though|although|maybe|perhaps|still|just|oh|um|uh|hmm|sorry|fine|sure|anyway|basically"
    r"|obviously|clearly|come\s+on)\b)*\W*",
    re.IGNORECASE,
)
# The verbs that say a figure of something: "is", "sells for", "quoted".
_SAID_OF = re.compile(
    r"(?:'s|'re)(?![a-z])|\b(?:is|are|was|were|be|been|has|have|had|says?|said|shows?|showed|lists?"
    r"|sells?|sold|go(?:es)?|went|runs?|ran|tops?|starts?|started|costs?|rents?|rented|leases?|leased"
    r"|pays?|paid|bought|buys?|quote[sd]?|offer(?:s|ed)|charge[sd]?|gets?|got|asks?|asked|asking"
    r"|wants?|wanted|averages?|averaged|comes?|came|sits?|hovers?|books?|values?|valued|appraise[sd]?"
    r"|priced|advertise[sd]?|post(?:s|ed)?|gave|gives?|took|takes?|told|tells?|puts?"
    r"|suggest(?:s|ed)?|estimate[sd]?|report(?:s|ed)?|indicate[sd]?|recommend(?:s|ed)?"
    r"|thinks?|thought|believes?|reckons?|figures?)\b",
    re.IGNORECASE,
)
_WORD = re.compile(r"[a-z]+(?:'[a-z]+)?")
# Words between a subject and its verb, and after a verb before its subject.
_PASSED_OVER = frozenset(
    "only just all both each still really actually probably already now always never often mostly "
    "easily should would could can will might may must does do did to not also even today tonight "
    "tomorrow the a an".split()
)
# Subjects that leave a figure the speaker's own: the speaker, the listener
# asked to act, a bare "it" or "that", and the deal itself.
_OWN_SUBJECT = frozenset("i we you it that this what which how who let me us".split())
_OWN_NOUN = frozenset(
    "price number figure offer deal bid budget limit dollar answer total max maximum ceiling cap top "
    "best most highest line point amount cash check money rent fee rate salary pay raise".split()
)
_ASKS = frozenset("why how when where who".split())
# Verbs a subject can stand behind: "what it takes is", "all I've got is".
_VERB_CHAIN = frozenset(
    "is are was were be been has have had got gets get takes took comes came goes went says said".split()
)
_THEIRS = frozenset("their his her theirs yours".split())
_SPEAKER = frozenset("i we".split())


def _third_party(part: str) -> bool:
    """Whether ``part`` ends in a statement about somebody or something else.

    "KBB says", "Carvana has the same car for", "they were", "my brother
    bought his for": the verb nearest the figure has a subject that is not
    the speaker, the listener, a bare "it" or the deal itself.
    """
    part = _LEAD_IN.sub("", part, count=1)
    verb = None
    for match in _SAID_OF.finditer(part):
        verb = match
    if verb is None:
        return False
    raw = _WORD.findall(part[:verb.start()].lower())
    while raw and (raw[-1] in _PASSED_OVER or raw[-1] in _VERB_CHAIN):
        raw.pop()
    words = [word.split("'")[0] for word in raw]
    if not words or words[-1] in _ASKS:
        # "Why is yours more than", "Is the blue one": the subject comes
        # after the verb.
        after = [word.split("'")[0] for word in _WORD.findall(part[verb.end():].lower())]
        after = [word for word in after if word not in _PASSED_OVER]
        return bool(after) and not any(
            word in _OWN_SUBJECT or word in _OWN_NOUN for word in after
        ) or bool(after) and after[0] in _THEIRS
    head = words[-1]
    if len(words) == 1 and head in ("there", "here"):
        return False
    if len(words) >= 2 and words[-2] == "this":
        # "This one is", "this car is": the thing being bargained over.
        return False
    if head in _OWN_NOUN:
        # "The price is" is the deal; "Carvana's price is", "their price is" are not.
        return len(raw) >= 2 and (raw[-2].endswith("'s") or words[-2] in _THEIRS)
    if head in _OWN_SUBJECT:
        return False
    # "All I've got is", "the number I had in mind was": still the speaker's.
    return not any(word in _SPEAKER for word in words[-4:])


def _said_of_others(before: str, paying: bool) -> bool:
    """Whether the words leading up to a figure make it somebody else's.

    Read over the phrase the figure stands in: the words after the last
    comma, "so", "then" or "and". ``paying`` is whether the player is the one
    who pays. Somebody paying says a figure of other things ("the one in
    Springfield is 13,650"), and it is theirs. Somebody being paid says it of
    their own work ("the three pages are fifteen hundred"), and it is an ask:
    for them only the words of the market count.
    """
    phrase = _PHRASE_BREAK.split(before)[-1]
    if _MARKET_WORD.search(phrase) or _REPORT.search(phrase):
        return True
    tail = phrase
    for match in re.finditer(r"\b(?:i|we)\b", phrase, re.IGNORECASE):
        tail = phrase[match.end():]
    if _FOUND_OUT.search(tail):
        return True
    return paying and _third_party(phrase)


def _own_words(before: str) -> bool:
    """Whether the phrase a figure stands in is the speaker talking of themselves."""
    phrase = _PHRASE_BREAK.split(before)[-1]
    return bool(re.search(r"\b(?:i|we|my|our)\b", phrase, re.IGNORECASE)) and not _MARKET_WORD.search(phrase)


# Words after a figure both sides already know that make it the fact being
# cited: "14,200 is the top of the market", "the 13,500 to 14,200 range".
_CITE_AFTER = re.compile(
    r"^\s*,?\s*(?:(?:(?:that|which|it)(?:'s|\s+is|\s+was)|is|was|are|were|be|'s|would\s+be|seems?|looks?|sounds?)\s+)?"
    r"(?:(?:not|still|right|about|roughly|around|just|pretty\s+much|basically|well)\s+)*"
    r"(?:the|what|where|within|inside|in|at|on|near|close\s+to|on\s+par\s+with|in\s+line\s+with|like)\b"
    r"[^.!?;,]{0,60}?\b(?:market|comps?|comparables?|range|going\s+rate|blue\s*book|book\s+value|kbb"
    r"|listings?|others?|elsewhere|everyone\s+else|average|typical|go(?:es)?\s+for"
    r"|sell(?:s|ing)?\s+for|sold\s+for|list(?:s|ed)?\s+(?:at|for)|site|website|sticker|window|ad|advert)\b",
    re.IGNORECASE,
)
_RANGE_AFTER = re.compile(r"^\s*(?:price\s+|market\s+)?(?:range|bracket|band)\b", re.IGNORECASE)
# Words after any figure that put it somewhere else, or in somebody else's
# mouth: "13,700 at the other place", "13,600 is what the one in Dayton costs".
_PLACE = (
    r"(?:(?:over\s+|down\s+)?(?:at|on|from)\s+(?:the\s+|that\s+|an?\s+)?"
    r"(?:other|another|different|carmax|carvana|craigslist|autotrader|cargurus|truecar|zillow|trulia|edmunds|kbb|kelley|facebook|ebay|vroom"
    # "At that place", "at a dealer". Not "at your dealership", "at this place": that is here.
    r"|(?!(?:the|your|this|my|our)\b)[a-z]+\s+(?:dealer|dealership|place|lot|store|shop)"
    r"|(?:any\s+|most\s+|some\s+)?(?:agency|agencies|studios?))\b"
    r"|online\b|elsewhere\b|(?:every|any|some)where\s+else\b|(?:down|up)\s+the\s+(?:road|street)\b|across\s+town\b"
    r"|next\s+door\b|over\s+there\b"
    # "13,700 at Honda", "13,700 from Hendrick Motors".
    r"|(?:over\s+|down\s+)?(?:at|from)\s+(?-i:(?!January|February|March|April|May|June|July|August|September|October|November"
    r"|December|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|This|That|The|Your|My|Our|Me|You|Here|Now|Today|Closing|Signing|Least|Most|I\b)[A-Z][a-z]+)"
    # "13,700 in Springfield", and not "13,700 in March".
    r"|(?:over\s+)?in\s+(?-i:(?!January|February|March|April|May|June|July|August|September|October|November"
    r"|December|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|Cash|Total|Full|Hand)[A-Z][a-z]+))"
)
# The same after words of offer: "I'd pay 13,700 at Carvana", "I can get it
# for 13,700 online". What somebody would pay somewhere else is a citation.
_PLACE_AFTER = re.compile(r"^\s*,?\s*" + _PLACE, re.IGNORECASE)
# ...and before them: "at that dealership I'd pay 13,700", "online I could
# get it for 13,700". (The words read stop at a "but", which starts the
# speaker's own figure: "at Carvana it's less, but I'd pay 14,200".)
_PLACE_BEFORE = re.compile(r"\b" + _PLACE, re.IGNORECASE)
# Words of offer about something this is not: "I'd pay 14,200 if it had lower
# miles", "I'd do 14,200 for a newer one", "I need 14,200 for my trade". A
# figure for another car, or this one in another state, is no offer for it.
_OTHERWISE_AFTER = re.compile(
    r"^\s*,?\s*(?:(?:but\s+)?(?:only\s+)?if\s+(?:it|this|that|they|these|those|there|the\s+\w+)\s+"
    r"(?:had|were|was|wasn't|weren't|didn't|hadn't|came|ran|looked)\b"
    r"|(?:but\s+)?(?:only\s+)?if\s+you\s+(?:were|weren't)\b"
    r"|for\s+(?:an?|the)\s+(?:newer|older|different|better|nicer|cleaner|bigger|smaller|lower[-\s]mileage|(?:19|20)\d\d)\b"
    r"|for\s+(?:one|something)\s+(?:with|that|in|like)\b"
    r"|for\s+(?:my|our|his|her|their)\s+(?:trade|old|other|current)\b"
    # "How about 1,500 for the garage?", "would it be 1,500 for a studio?"
    r"|for\s+(?:an?|the)\s+(?:studio|garage|basement|parking|storage|attic|room|one-?\s?bed\w*|two-?\s?bed\w*|three-?\s?bed\w*|motorcycle|truck|suv|van|accord|corolla|camry)\b"
    # "How about the 14,200 one at Carvana?": the figure is a label.
    r"|(?:one|ones)\b)",
    re.IGNORECASE,
)
# "3,000 for my trade-in", "2,500 on my old car", from somebody buying: what
# they want for a thing of their own.
_FOR_MINE_AFTER = re.compile(
    r"^\s*(?:dollars?\s+|bucks\s+)?(?:(?:cash|in\s+cash|even|flat|today)\s+)*(?:for|on|towards?|against)\s+(?:my|our)\s+"
    r"(?!(?:apartment|unit|place|rent|lease|renewal|home|room|side|end|part|budget)\b)[a-z]",
    re.IGNORECASE,
)
_ELSEWHERE_AFTER = re.compile(
    r"^\s*(?:" + _PLACE +
    r"|(?:is|was|'s)\s+(?:what|how\s+much)\s+(?!(?:i|we|you|it|this|that)\b)"
    # "14,300, according to Kelley", "14,300, that's what Carvana wants",
    # "14,300? That's what I saw online", "14,300 for the one across town".
    r"|,?\s*according\s+to\b"
    r"|[,?.!]?\s*(?:that's|that\s+is|that\s+was|which\s+is|which\s+was)\s+what\s+"
    r"(?!(?:i|we)(?:'ll|'d|'m|'re|\s+can|\s+will|\s+would|\s+could|\s+am|\s+are|\s+want|\s+have|\s+had)\b"
    r"|it(?:'s|\s+is)\s+worth\b)"
    r"|for\s+(?:(?:the|that)\s+one|one|an?\s+(?:similar|identical|comparable)|another)\b"
    r"|(?:is|was|'s)\s+(?:about\s+|roughly\s+)?(?:the\s+)?(?:average|going\s+rate|market|norm|standard|typical)\b)",
    re.IGNORECASE,
)
# A figure that is so much for each of something: "500 a page", "250 an
# hour", "five hundred each". A rate is not the sum being bargained over,
# unless that sum is itself so much a month or an hour.
_UNITS = (
    r"page|hour|hr|day|week|month|mo|year|yr|night|unit|item|piece|session|word|post|seat|head|person"
    r"|tire|wheel|visit|class|lesson|screen|round|revision|copy|license|user|trip|mile|pop"
)
_UNIT_KIND = r"(?:(?:extra|additional|new|single|finished|more|other|added)\s+)*"
_PER_UNIT_AFTER = re.compile(
    r"^\s*(?:dollars?\s+|bucks\s+)?(?:(?:an?|per|every)\s+" + _UNIT_KIND + r"(?P<unit>" + _UNITS + r")\b(?!\s+ago\b)"
    r"|/\s*(?P<slash>" + _UNITS + r")\b"
    # "I charge 500 for a page like this", "500 for each extra page". Not "1,800 for a week of work".
    r"|(?:for\s+)?(?:each|every)\s+" + _UNIT_KIND + r"(?P<each_unit>" + _UNITS + r")\b"
    r"|(?P<each>(?:for\s+)?each\b|(?:for\s+)?every\s+one\b|apiece\b)"
    r"|for\s+(?:an?|one|a\s+single)\s+" + _UNIT_KIND + r"(?P<for_unit>" + _UNITS + r")\b(?!\s+of\b))",
    re.IGNORECASE,
)
_PER_UNIT_BEFORE = re.compile(
    r"\b(?:each|every|per|one|a\s+single)\s+(?:" + _UNITS + r")\s+(?:is|runs|costs|comes\s+to|would\s+be|will\s+be)\b"
    + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
_OWN_PERIOD = {"usd_per_month": ("month", "mo"), "usd_per_hour": ("hour", "hr")}


# Words before a bare "5" that make it money, however low.
_PAYS_THAT = re.compile(
    r"\b(?:pay(?:ing)?|give\s+(?:you|him|her|them)|offer(?:ing)?(?:\s+(?:you|is|was|of))?|spend(?:ing)?|for|worth"
    r"|(?:offer|number|price|bid|budget|limit|max(?:imum)?|top|ceiling)\s+(?:is|was|would\s+be)|i(?:'m|\s+am)\s+at)"
    + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)


_MONEY_WORD_BEFORE = re.compile(r"\b(?:USD?|[Dd]ollars?)\s*$")
_MONEY_WORD_AFTER = re.compile(r"\s*(?:-?\s*(?:even|flat)\b|(?:dollars?|bucks?|usd)\b)", re.IGNORECASE)


def _with_own_words(amount: Amount, text: str, neg: Negotiation) -> Amount:
    """``amount`` with the words that are part of the price itself: "USD 1,500", "1,500 dollars a month", "14 even".

    What stands before and after it is then what the line says of the price,
    the same for "would 1,500 work?" and "would $1,500/mo work?".
    """
    start, end = amount.start, amount.end
    before = _MONEY_WORD_BEFORE.search(text[:start])
    if before is not None:
        start = before.start()
    after = _MONEY_WORD_AFTER.match(text, end)
    if after is not None:
        end = after.end()
    period = _PER_UNIT_AFTER.match(text[end:])
    if period is not None and not _is_rate(neg, "", text[end:]):
        end += period.end()
    return amount if (start, end) == (amount.start, amount.end) else replace(amount, start=start, end=end)


def _is_rate(neg: Negotiation, before: str, after: str) -> bool:
    """Whether a figure is so much for each of something other than the negotiation's own period."""
    own = _OWN_PERIOD.get(neg.unit, ())
    match = _PER_UNIT_AFTER.match(after)
    if match is not None:
        unit = next((match.group(g) for g in ("unit", "slash", "each_unit", "for_unit") if match.group(g)), "").lower()
        return unit not in own
    return bool(_PER_UNIT_BEFORE.search(before))


# The speaker committing to something at a figure that comes later in the
# clause: "let's do all three before launch at fifteen hundred", "I can have
# a cheque here this afternoon for 14,000".
_COMMITS_BEFORE = re.compile(
    r"\b(?:i(?:'ll|'d|\s+can|\s+could|\s+will|\s+would)|let's|we\s+(?:can|could))\s+"
    r"(?:(?:just|still|happily|gladly|definitely|absolutely|easily|probably)\s+)?"
    # Doing the deal, or the work. Not "get", "find", "sell", "lease": "I can
    # get the same thing for 14,200" is about somewhere else.
    r"(?:do|commit|build|deliver|finish|complete|add|include|handle|sign|close|settle|wrap|take|write|ship|knock"
    r"|turn|start|buy\s+(?:it|this|that|the\s+car|your\s+car)"
    r"|have\s+(?:it|them|this|that|everything|all(?:\s+\w+)?|the\s+\w+)\s+(?:done|ready|built|finished|live)"
    r"|get\s+(?:it|them|this|that|everything|all(?:\s+\w+)?|the\s+\w+)\s+(?:all\s+)?(?:done|built|finished|live|shipped))\b"
    r"[^.?!;,]*\b(?:at|for)" + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# A percentage's unit is part of the figure: what is said of "8 percent"
# comes after the word.
_PERCENT_UNIT = re.compile(r"^\s*(?:%|percent\b|per\s+cent\b|pct\b)", re.IGNORECASE)
# A figure that is a change to the one on the table ("another 300 off") is
# read without the words that make it one: what is said of it comes before
# "another" and after "off".
_CHANGE_WORD = re.compile(r"\b(?:another|a\s+further|(?:an\s+)?(?:extra|additional))\s*$", re.IGNORECASE)
_CHANGE_TAIL = re.compile(
    r"^\s*(?:dollars?\s+|bucks?\s+)?"
    r"(?:(?:more|extra|further)\s+(?:off|down)|off|less|lower|cheaper|more|higher|extra)\b",
    re.IGNORECASE,
)
# "An extra 1,500", "1,500 on top", from somebody being paid who has been
# offered 600: that is what they want for the extra work, and not 1,500 more
# than the 600. A sum smaller than the figure on the table is a change to it
# ("another 200 and I'll do it"), and so is one with a verb that moves it.
_ON_TOP_BEFORE = re.compile(r"\b(?:extra|additional)\s*$", re.IGNORECASE)
_ON_TOP_AFTER = re.compile(r"^\s*(?:dollars?\s+|bucks?\s+)?(?:extra|additional|on\s+top|in\s+addition)\b", re.IGNORECASE)
_ON_TOP_OF_THE_FIRST = re.compile(
    r"^\s*(?:dollars?\s+|bucks?\s+)?(?:extra|more|on\s+top|in\s+addition|over\s+and\s+above)\s+(?:(?:of|to|than)\s+)?(?:the|our|my|your|that)?\s*"
    r"(?:original|contract|first|initial|signed|agreed|existing|base|\$?\d)", re.IGNORECASE,
)
_ON_TOP_TAIL = re.compile(
    r"^\s*(?:dollars?\s+|bucks?\s+)?(?:extra|additional|more|on\s+top|in\s+addition|over\s+and\s+above)\b"
    r"(?:\s+(?:of|to|than)\s+(?:(?:the|our|my|your)\s+)?(?:(?:original|contract|first|initial|signed|agreed|existing|base|current)\s*)+"
    r"(?:fee|price|contract|amount|sum|quote|total|rate|pages|work|scope|deal|agreement)?)?",
    re.IGNORECASE,
)
_MOVES_IT = re.compile(r"\b(?:add(?:ing)?|bump|raise|increase|come|go|bring|throw|put|kick|chip|find|up)\b", re.IGNORECASE)
# Whose figure a change moves. Toward the speaker's own side ("500 off" from
# a buyer) it is asked of the listener, from the listener's figure. Toward
# the listener's ("I can go 500 more") it is the speaker's own move, from
# the offer they last made. "Another 500" gives no direction, and from
# somebody paying it is their own move when they say it of themselves: "I
# can do another 500", "another 200 from me".
# A question asked to turn a figure down, in the speaker's own words of
# offer: "why would I pay 14,200?", "you think I'd pay 14,200?", "do I look
# like I'd pay 14,200?". Read as an offer, it would close a deal on the
# character's own price. "Why don't we say 14,200?", "could I do 14,200?" and
# "do you think you could do 14,200?" propose it, and are not here.
_SOMEBODY = r"(?:i|we|anyone|anybody|someone|somebody|a\s+person)"
_REALLY = r"(?:(?:really|actually|honestly|seriously|ever|possibly)\s+)?"
_RHETORICAL_BEFORE = re.compile(
    r"\b(?:"
    r"why\s+(?:on\s+earth\s+|in\s+the\s+world\s+|the\s+hell\s+)?(?:would|should|do|did|will|must)\s+" + _SOMEBODY
    + r"|how\s+(?:can|could|do|would|should)\s+(?:" + _SOMEBODY + r"|you\s+(?:ask|expect|justify|charge|want))"
    r"|how\s+(?:am|are)\s+(?:i|we)\s+(?:supposed|going|meant)"
    r"|who(?:'s|\s+is|\s+would|\s+will|\s+in\s+(?:their|his|her)\s+right\s+mind)"
    r"|what\s+makes\s+you\s+think|do\s+(?:i|we)\s+look\s+like"
    r"|you\s+" + _REALLY + r"(?:think|expect|believe|imagine|figure)\s+(?:that\s+)?"
    r"(?:i'd|i'll|i'm|we'd|we'll|we're|(?:i|we)\s+(?:would|will|am|are|should|must|have\s+to|want\s+to))"
    r"|(?:want|wants|expect|expects|asking|telling)\s+(?:me|us)\s+to"
    r"|(?:am\s+i|are\s+we|i'm|we're|i\s+am|we\s+are)\s+" + _REALLY + r"(?:supposed|expected|meant)\s+to"
    r"|(?:should|would)\s+(?:i|we)\s+" + _REALLY + r"(?:pay|give|offer|spend|accept|take|do|go)"
    r")\b[^.!?;]*$",
    re.IGNORECASE,
)
# From somebody paying, "would you pay 14,200 for this?" asks the same, and so
# does "would you do it for 600?" from somebody who is to do the work.
_RHETORICAL_PAYING = re.compile(r"\bwould\s+you\s+" + _REALLY + r"(?:pay|give(?!\s+(?:me|us)\b)|spend|buy|rent|lease|live|stay|sign)\b[^.!?;]*$", re.IGNORECASE)
_RHETORICAL_WORKING = re.compile(
    r"\bwould\s+(?:you|anybody|anyone)\s+" + _REALLY + r"(?:do|work|build|design|write|make|finish|take\s+(?:it|this|that)\s+on)\b[^.!?;]*\bfor" + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# "Did I say 14,200?", "should I say 14,200?": asked about the speaker's own words.
_ASKS_WHAT_I_SAID = re.compile(
    r"\b(?:(?:did|do|didn't)\s+(?:i|we)|should\s+i)\s+(?:(?:just|ever|really|already|actually)\s+)*(?:say|offer|mean|propose|suggest|promise)\b[^.!?;]*$", re.IGNORECASE
)
# "My quote from CarMax is 14,200."
_QUOTED_ELSEWHERE = re.compile(
    r"\b(?:offer|quote|bid|price|number|estimate|figure|rate)\s+(?:(?:i|we)\s+(?:got|have|had)\s+)?from\s+(?!(?:you|me|us|here|last|before|earlier|yesterday|the\s+start)\b)", re.IGNORECASE
)
# "If you raise it to 1,540, I'll move", from somebody paying.
_RAISED_BY_YOU = re.compile(
    r"\b(?:you|they|he|she)\b[^.!?;]*\b(?:rais(?:e|ed|ing)|increas(?:e|ed|ing)|bump(?:ed|ing)?|hik(?:e|ed|ing)|jack(?:ed|ing)?)\b[^.!?;]*$", re.IGNORECASE
)
# An offer told of and not made: said to somebody else, meant once and no
# longer, or nearly made. "I told my wife I'd pay 14,200", "I was going to
# offer 14,200", "I was thinking 14,200 before I saw the tires". The figure
# comes up, and the character asks. A wish offers nothing at all. "Like I
# said, 14,200" says it now: the comma ends what was said before. And "what
# if I said 14,200?" proposes it.
_TOLD_BEFORE = re.compile(
    r"(?<!if\s)\b(?:i|we)\s+(?:(?:already|just|even|once|also)\s+)?"
    r"(?:told|said|promised|texted|emailed|wrote|mentioned|warned|assured)\b(?![^,]*,)"
    r"|\b(?:i|we)\s+(?:was|were)\s+(?:going\s+to|gonna|about\s+to|planning\s+(?:to|on)"
    r"|expecting\s+to|ready\s+to|prepared\s+to|willing\s+to|all\s+set\s+to)\b"
    r"|\b(?:i|we)\s+(?:almost|nearly)\b"
    # Not "I'd have to charge 1,500".
    r"|\b(?:i|we)(?:\s+(?:would|could|might)\s+have|\s+would've|'d\s+have|'d've)\b(?!\s+to\b)",
    re.IGNORECASE,
)
_NO_LONGER_AFTER = re.compile(
    r"^[^.!?;]{0,30}?\b(?:(?:before|until|till)\s+(?:i|we|you|he|she|they|it"
    r"|the\s+(?:test\s+drive|inspection|report|carfax|appraisal|mechanic|walk-?through))"
    r"|back\s+then|originally|at\s+first|initially)\b",
    re.IGNORECASE,
)
_WISHED_BEFORE = re.compile(r"\b(?:i|we)\s+(?:only\s+|really\s+)?wish\b|\bif\s+only\b", re.IGNORECASE)
_MOVED_THING = r"(?:\s+(?:it|that|this|the\s+\w+|my\s+\w+))?"
_OWN_MOVE_BEFORE = re.compile(
    r"\b(?:i|we)(?:'ll|'d|'m|\s+can|\s+could|\s+will|\s+would|\s+might|\s+am|\s+are)?\s+"
    r"(?:(?:just|maybe|probably|even|only|still|also|happily|gladly|able\s+to|willing\s+to|prepared\s+to"
    r"|happy\s+to|going\s+to|gonna|go\s+ahead\s+and)\s+)*"
    r"(?:do|go|pay|give(?:\s+you)?|offer(?:\s+you)?|add|throw\s+in|put\s+in|chip\s+in|kick\s+in|stretch"
    r"|manage|find|spend|come\s+(?:up|down)|go\s+(?:up|down)|move(?:\s+(?:up|down))?"
    r"|(?:bump|raise|increase|lower|reduce|drop)" + _MOVED_THING + r"(?:\s+(?:up|down))?"
    r"|(?:knock|shave|take|cut)" + _MOVED_THING + r"(?:\s+(?:off|down))?"
    r"|bring" + _MOVED_THING + r"\s+(?:up|down))"
    r"(?:\s+by)?\s*$",
    re.IGNORECASE,
)
_OWN_MOVE_AFTER = re.compile(
    r"^\s*(?:dollars?\s+|bucks?\s+)?(?:(?:a|per|each)\s+month\s+|monthly\s+)?"
    r"(?:from\s+me|on\s+my\s+(?:end|side|part))\b",
    re.IGNORECASE,
)
_HANGS_ON = re.compile(
    r"\b(?:if|unless|until|once|when|whether|before|after|provided|assuming|suppose|supposing)\b", re.IGNORECASE
)
_ASKED_OF_SELF = re.compile(
    # "Should I add 500?", "why would I pay another 500?", "you want me to add 500?"
    r"\b(?:(?:should|shall|must|do|did|does|would|could|can|will|might)"
    r"|(?:want|wants|wanted|expect|expects|expected|need|needs|like|asking|asked|told|tell|telling)"
    r"\s+(?:me|us)\s+to)\s+$",
    re.IGNORECASE,
)
# A change asked of the listener, whatever the verb: "can you do another
# 300?", "you'd have to", "if you".
_ASKS_YOU = re.compile(
    r"\b(?:(?:can|could|would|will|won't|couldn't|can't)\s+you|you(?:'d|'ll)?\s+(?:need\s+to|have\s+to|should"
    r"|could|can|gotta|got\s+to|would\s+have\s+to|will\s+have\s+to)|(?:if|unless)\s+you)\b",
    re.IGNORECASE,
)
# ...or by what the speaker will do for it: "another 300 and I'll sign".
_FOR_A_DEAL_AFTER = re.compile(
    r"^\s*(?:dollars?\s+|bucks?\s+)?,?\s*and\s+(?:then\s+)?(?:i(?:'ll|'m|\s+will|\s+am|\s+can)\b"
    r"|we(?:'ve|\s+have)?\s+(?:got\s+)?a\s+deal|we(?:'re|\s+are)\s+(?:done|good|set)"
    r"|you(?:'ve|\s+have)?\s+(?:got\s+)?(?:a|yourself\s+a)\s+deal|it's\s+a\s+deal)",
    re.IGNORECASE,
)
# "Another 2 percent": that much on top of a percentage already said, and no level of its own.
_ANOTHER_BEFORE = re.compile(r"\b(?:another|a\s+further)\s*$", re.IGNORECASE)
# A change asked for: "knock 500 off", "could you come down another 300?",
# "if you drop it 400". Not one told of: "they knocked 500 off", "Carvana
# would take 500 off for me".
_ASKS_CHANGE = re.compile(
    r"(?:^|[.!?,;:]\s*|\b(?:and|so|then|but)\s+)"
    r"(?:(?:please|just|maybe|okay|ok|well|look|now|then|hey|come\s+on)[,\s]+)*"
    r"(?:(?:(?:can|could|would|will|won't|couldn't|can't)\s+you(?:\s+be\s+(?:able|willing)\s+to)?"
    r"|(?:if|unless|what\s+if|how\s+about(?:\s+if)?|suppose|say|why\s+don't|any\s+chance)\s+you"
    r"(?:'ll|'d|\s+can|\s+could|\s+will|\s+would)?"
    r"|you(?:'d|'ll)?\s+(?:can|could|should|need\s+to|have\s+to|gotta|got\s+to|would\s+have\s+to|will\s+have\s+to)"
    r"|(?:i|we)(?:'d|\s+would)?\s+(?:need|want|like)\s+you\s+to|let's)\s+)?"
    r"(?:(?:just|maybe|please|possibly|at\s+least)\s+)*"
    r"(?:(?:knock|shave|take|cut)(?:\s+(?:it|that|this|the\s+\w+))?(?:\s+(?:off|down))?(?:\s+by)?"
    r"|(?:come|go|bring(?:\s+(?:it|that|this|the\s+\w+))?)\s+(?:down|up)(?:\s+by)?"
    r"|(?:drop|add|bump|raise)(?:\s+(?:it|that|this|the\s+\w+))?(?:\s+up)?(?:\s+by)?)\s*$",
    re.IGNORECASE,
)
# A change measured against something else, or spent on something: "500 over
# my budget", "400 more than the one down the road", "another 400 in tires".
_CHANGE_OF_ELSE = re.compile(
    r"^\s*(?:dollars?\s+|bucks?\s+)?(?:(?:more|less|higher|lower|cheaper)\s+than\b|(?:over|under|above|below)\b"
    r"|(?:in|on|worth\s+of)\s+(?!top\b|it\b|this\b|that\b)[a-z])",
    re.IGNORECASE,
)
# "Let me get it for 13,800", "could I have it for 13,800": asked for. With
# "I can get it for 13,800" the same words are about somewhere else.
_GET_CUE = re.compile(r"^\s*(?:get|have|buy)\s+(?:it|this|that)\s+(?:for|at)\b", re.IGNORECASE)
_ASKS_FOR_IT = re.compile(
    r"(?:\blet\s+me|\b(?:can|could|may|might)\s+i|\bi'd|\bi\s+would|\bi'll|\bi\s+will|\bi\s+want\s+to"
    r"|\bi'd\s+like\s+to|\bi\s+would\s+like\s+to|\bif\s+i\s+(?:can|could)"
    r"|\b(?:do|trying|hoping|looking|love|like|want|wanted|need|hoped|ready|willing|happy|glad|prepared)\s+to)\s+(?:just\s+)?$",
    re.IGNORECASE,
)
# A figure followed by a statement about it: "14,300 was the price last
# week", "13,800 is what it's worth". After words of opinion ("I think") that
# is a belief about the figure, not an offer of it.
_STATES_AFTER = re.compile(
    r"^\s*,?\s*(?:is|was|were|are|'s|would\s+be|used\s+to\s+be|has\s+been|had\s+been)\b", re.IGNORECASE
)
_OPINION_CUE = re.compile(r"^\s*(?:i(?:'d|\s+would)?\s+(?:say|think|guess|figure|reckon)|let's\s+say)\b", re.IGNORECASE)
# ...and words before one that set something against it: "more than the
# 14,200 the others top out at". With a "not" it is a ceiling of the
# speaker's own ("no more than 14,200") and stays theirs.
_SET_AGAINST = re.compile(
    r"\b(?:than|above|below|over|under|past|beyond|versus|vs\.?|compared\s+(?:to|with)|against)"
    r"\s+(?:the\s+|that\s+|those\s+)?\$?\s*$",
    re.IGNORECASE,
)
# Words after a cited figure that make it the speaker's own after all: "KBB
# says 13,800, and that's what I'll pay".
_ADOPT_AFTER = re.compile(
    r"^\s*,?\s*(?:and\s+|so\s+)?(?:that's|that\s+is|which\s+is)\s+(?:"
    r"(?:what|all|where|as\s+(?:high|low|far|much)\s+as)\s+(?:i|we)(?:'ll|'d|'m|\s+will|\s+would|\s+can|\s+could|\s+am)\b"
    r"|(?:my|our)\s+(?:best\s+|final\s+|last\s+|top\s+)?(?:offer|number|price|bid|limit)\b)",
    re.IGNORECASE,
)

# Words after a figure that make it the player's own. First the ones that
# say so of the speaker: "14,300 works for me", "13,800 is my offer",
# "1,500, and I'll send the change order today".
_OWN_AFTER = re.compile(
    r"^\s*,?\s*(?:"
    r"(?:is|that's|that\s+is|would\s+be)\s+(?:my|our)\s+(?:[a-z-]+\s+){0,2}?"
    r"(?:offer|number|price|bid|limit|budget|ceiling|max(?:imum)?|cap|quote|rate|fee|floor|min(?:imum)?|estimate|ask|counter(?:offer)?"
    r"|proposal|figure|target|dollar|bottom\s+line)\b"
    r"|(?:is|that's|that\s+is|would\s+be)\s+the\s+(?:very\s+|absolute\s+)?"
    r"(?:best|final|top|max(?:imum)?|last|absolute|only|most|highest|lowest|least|min(?:imum)?)\s+(?:that\s+)?(?:i|we)\b"
    # Not "the lowest I've seen one go for".
    r"(?!(?:'ve|'d|\s+have|\s+had)?\s+(?:ever\s+)?(?:see|saw|seen|find|found|hear|heard|read|noticed|c[ao]me\s+across)\b)"
    r"|is\s+(?:what|all|as\s+(?:high|low|much|far)\s+as)\s+(?:i|we)"
    r"(?:\s+can|'ll|\s+will|'d|\s+would|\s+could|\s+have|'ve|\s+want\s+to|\s+need|\s+go|\s+pay|\s+do|\s+charge|\s+ask"
    r"|'m\s+(?:willing|able|prepared|offering|paying)|\s+am\s+(?:willing|able|prepared|offering|paying))\b"
    r"|and\s+i(?:'ll|\s+will)\s+sign\b"
    r"|is\s+where\s+(?:i|we)\b"
    r"|as\s+(?:my|our)\s+(?:ceiling|limit|max(?:imum)?|cap|top|budget)\b"
    # "13,500 is all it's worth to me", "1,500, which is my standard rate",
    # "1,500, and I'll send the change order today".
    r"|is\s+(?:all|what|the\s+most)\s+(?:it|this|that)(?:\s+\w+)?(?:'s|\s+is)\s+worth\s+to\s+(?:me|us)\b"
    r"|,?\s*which\s+is\s+(?:my|our)\s+(?:[a-z-]+\s+){0,2}?(?:rate|fee|price|quote|estimate|number|offer|ask)\b"
    r"|,?\s*and\s+i(?:'ll|\s+will)\s+(?:send|write|draw|start|get|have|take|pay|wire|bring)\b"
    r"|works\s+for\s+(?:me|us)\b"
    r"|or\s+(?:i|we)\s+walk\b"
    r")",
    re.IGNORECASE,
)
# What a price can carry and stay that price: "13,900 out the door is my best
# offer" says no less than "13,900 is my best offer".
_PRICE_TAGS = re.compile(
    r"^(?:\s*,?\s*(?:dollars?|bucks|usd|even|flat|total|all\s+in|all-in|(?:in\s+)?cash(?:\s+(?:in\s+hand|money))?|today|tonight|right\s+now|now"
    r"|out\s+the\s+door|otd|tax(?:es)?(?:\s+and\s+(?:fees|title))?\s+(?:included|in)|an?\s+month|per\s+month|monthly)\b)+(?:\s*,)?",
    re.IGNORECASE,
)


def _past_tags(after: str) -> str:
    """``after``, what follows a figure, less the tags the price carries."""
    tags = _PRICE_TAGS.match(after)
    return after[tags.end():] if tags is not None else after


# "I have 14,300 ready", "I only brought 14,300 with me", "I had 14,300 in
# mind": the speaker's own when they are the one who has it.
_HAVE_AFTER = re.compile(
    r"^\s*,?\s*(?:ready\b|to\s+spend\b|in\s+hand\b|on\s+me\b|with\s+me\b|in\s+mind\b|(?:in\s+)?cash\b)",
    re.IGNORECASE,
)
_HAVE_BEFORE = re.compile(
    r"\b(?:i|we)(?:'ve|'d)?\s+(?:(?:only|just|already|actually|really|still)\s+)*"
    r"(?:have|had|got|brought|saved|set\s+aside|budgeted|came\s+(?:in\s+)?with|walked\s+in\s+with)\b"
    + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# "1,450 is what I pay now", "I pay 1,450 now": how things are, and no
# offer, of a figure both sides know, or of any where the talk is of so much a month.
_HABIT_AFTER = re.compile(
    r"^\s*(?:is|'s)\s+(?:what|all|how\s+much)\s+(?:i|we)(?:'m|\s+am|'re|\s+are|'ve\s+been|\s+have\s+been)?\s+(?:(?:currently|already|now|normally|usually)\s+)*"
    r"(?:pay|paying|charge|charging|have\s+(?:now|today))\b",
    re.IGNORECASE,
)
_AS_IT_IS_AFTER = re.compile(
    r"^\s*(?:dollars?\s+|bucks\s+)?(?:(?:an?|per)\s+month\s+|monthly\s+)?(?:right\s+now|now|today|at\s+the\s+moment|currently|already|these\s+days|at\s+present"
    r"|(?:every|each)\s+month|as\s+it\s+is)\b",
    re.IGNORECASE,
)
# A question put about a figure: "would 13,900 get it done?", "is 13,900
# doable?", "hey Ray, would 13,900 do it?"
_AUX_LEAD = re.compile(
    r"^(?:\W*(?:so|and|but|well|ok|okay|then|look|honestly|hey|hi|hello|listen|alright|now|um|uh)\b)*"
    # Not "how would 14,200 be fair?", "Carvana would".
    r"(?:\W*(?!(?:how|what|why|who|whom|whose|when|where|which|if|it|that|this|he|she|they|you|we|there|nobody|nothing|every\w*|any\w*|some\w*"
    r"|carvana|carmax|kbb|kelley|edmunds|zillow|trulia|craigslist|autotrader|cargurus|vroom|carfax|ebay|facebook)\b)"
    r"(?:(?-i:[A-Z][a-z]{1,14})|(?<=hey\s)[a-z]{2,14}|(?<=hi\s)[a-z]{2,14}|(?<=hello\s)[a-z]{2,14})\b)?\W*"
    r"(?:would|could|can|will|does|is|did|might|shall|should)\W*$",
    re.IGNORECASE,
)
# Where a new clause is joined on by a word: "the tires are worn and 13,400 seems right".
_JOINED_ON = re.compile(r"\b(?:so|then|and|but)\b", re.IGNORECASE)
# ...and the ones anybody's figure can carry: "14,200 out the door", "14,200
# is fair", "14,200 and you've got a deal". They make a figure the speaker's
# only when it leads what is said and they end it: not "KBB says 14,200 is
# fair", "14,200 cash is what my neighbor paid" or "14,200 works for them".
_WEAK_AFTER = re.compile(
    r"^\s*,?\s*(?:"
    r"(?:is|that's|that\s+is|would\s+be)\s+the\s+(?:best|final|top|max(?:imum)?|last|absolute|only)?\s*"
    r"(?:offer|number|price|bid|limit)\b"
    r"|(?:and|then)\s+(?:(?:we|you)(?:'ve|\s+have)?\s+(?:got\s+)?|(?:it|that)(?:'s|\s+is)\s+)a\s+deal\b"
    r"|(?:and|then)\s+(?:we're|we\s+are|it's|that's)\s+(?:done|good|(?:all\s+)?set)\b"
    r"|out\s+the\s+door|otd\b|(?:in\s+)?cash\b|today\b"
    r"|(?:(?:is|seems|sounds|feels|looks|would\s+be)\s+)?(?:more\s+than\s+)?(?:fair|reasonable)\b"
    r"|(?:is|seems|sounds\s+like|feels\s+like|would\s+be)\s+an?\s+(?:(?:very|pretty|really|more\s+than|perfectly)\s+)*"
    r"(?:fair|good|reasonable|solid|strong|decent|great|serious|honest)\s+(?:price|offer|number|deal|figure|rent|rate|fee)\b"
    r"|is\s+a\s+deal\b"
    # "14,200 would be great", "1,500 would keep me here".
    r"|would\s+(?:be\s+(?:great|good|fine|ideal|perfect|better|nice|enough|ok|okay|acceptable|doable)|make\s+(?:me|us)\s+happy"
    r"|keep\s+(?:me|us)\s+(?:here|happy)|suit\s+(?:me|us))\b"
    r"|is\s+the\s+(?:most|best|highest)\s+(?:this|that|it)\b"
    r"|(?:(?:would|will|should)\s+)?(?:gets?\s+it\s+done|do(?:es)?\s+it|seals?\s+(?:it|the\s+deal)|closes?\s+(?:it|the\s+deal))\b"
    # "2,500 covers all three pages", "2,500 gets you everything".
    r"|(?:(?:would|will|should)\s+)?(?:covers?|gets?\s+you|buys?\s+you)\s+"
    r"(?:it|that|this|everything|both|(?:all|the)(?:\s+(?:of\s+)?(?:it|them|this|that|two|three|extra|new|whole|entire))?(?:\s+(?:pages|work|thing|scope|job))?)\b"
    r"|(?:would\s+work|doable|possible|okay|ok)\b|and\s+we\s+shake\b"
    # "14,300 works", "14,300 sounds right".
    r"|works\b"
    r"|(?:is|sounds|seems|feels|looks)\s+(?:good|fine|okay|ok|right|doable|workable|acceptable)\b"
    r"|or\s+(?:nothing|no\s+deal)\b|,?\s*take\s+it\s+or\s+leave\s+it\b"
    r"|,?\s*final\s+(?:answer|offer)\b|and\s+not\s+a\s+(?:penny|cent|dollar)\s+more\b"
    r")",
    re.IGNORECASE,
)
# The ones among them that agree to a figure. The character's own price said
# back is taken only with these: "14,600 works", "14,600 is fair". A tag or a
# flat statement after it ("14,600 out the door", "so 14,600 is the price")
# asks about that price as often as it takes it, and speech has no question
# mark to tell the two apart.
_AGREES_AFTER = re.compile(
    r"^\s*,?\s*(?:"
    r"(?:and|then)\s+(?:we|you)(?:'ve|\s+have)?\s+(?:got\s+)?a\s+deal\b"
    r"|(?:(?:is|seems|sounds|feels|looks|would\s+be)\s+)?(?:more\s+than\s+)?(?:fair|reasonable)\b"
    r"|(?:would\s+)?(?:gets?\s+it\s+done|do(?:es)?\s+it|seals?\s+(?:it|the\s+deal)|closes?\s+(?:it|the\s+deal))\b"
    r"|would\s+work\b|and\s+we\s+shake\b|works\b"
    r"|(?:is|sounds|seems|feels|looks)\s+(?:good|fine|okay|ok|right|doable|workable|acceptable)\b"
    r")",
    re.IGNORECASE,
)
# What may follow those words and leave them the end of what is said.
_AFTER_TAIL = re.compile(
    r"^\s*(?:(?:to|for)\s+(?:me|us)\b)?"
    r"(?:\s*,?\s*(?:right|okay|ok|yeah|yes|no|huh|eh|then|please|today|tonight|now|cash|out\s+the\s+door|otd|total"
    r"|all\s+in|firm|flat|even|max|tops|final|i\s+think|i'd\s+say|i\s+guess|by\s+(?:the\s+|your\s+)?launch(?:\s+date)?|before\s+(?:the\s+|your\s+)?launch)\b)*"
    r"\s*(?:$|[.!?;,:—–-]|(?:and|if|but|plus|with|when|once|provided|as\s+long\s+as|so|because|since|given"
    r"|considering|based\s+on)\b"
    r"|for\s+(?:it|this|(?:this|the|that)\s+(?:car|one|place|unit|apartment|work|job|project|scope)|(?:the\s+|all\s+)?(?:(?:three|two|3|2|extra|new|more|additional)\s+)+pages)\b)",
    re.IGNORECASE,
)
# Any of them, where only whether such words are there matters.
_OFFER_AFTER = re.compile(
    "(?:" + _OWN_AFTER.pattern + "|" + _HAVE_AFTER.pattern + "|" + _WEAK_AFTER.pattern + ")", re.IGNORECASE
)
# Words after a figure that make it one being turned down.
_REJECT_AFTER = re.compile(
    r"^\s*,?\s*(?:"
    r"(?:(?!is\b|was\b)[a-z']+\s+){0,3}?"
    r"(?:is|was|seems?|feels?|sounds?|looks?|'s)\s+"
    r"(?:still\s+|just\s+|way\s+|far\s+|a\s+bit\s+|a\s+little\s+|really\s+|simply\s+)*"
    r"(?:too\s+\w+|high|steep|low|a\s+lot|more\s+than(?!\s+(?:fair|reasonable|enough|generous)\b)|less\s+than|above|over|out\s+of|not\b|"
    r"crazy|ridiculous|insane|unreasonable|absurd|a\s+joke|an\s+insult|insulting|nowhere\s+near)"
    r"|(?:isn't|doesn't|won't|wouldn't|can't|is\s+not|does\s+not)\b"
    r"|\?\s*(?:really|seriously|no)\b"
    r")",
    re.IGNORECASE,
)
_SPLIT_DIFFERENCE = re.compile(
    r"\b(?:split\s+the\s+difference|meet\s+(?:me\s+|you\s+)?(?:in\s+the\s+middle|half\s*way|halfway)|go\s+halfway|halve\s+the\s+gap)\b",
    re.IGNORECASE,
)

_NPC_ACCEPT = re.compile(
    r"(?:"
    r"\b(?:it's|that's|we\s+have|we've\s+got|you\s+have|you've\s+got|you\s+got)\s+(?:yourself\s+)?a\s+deal\b"
    r"|(?:^|[.!?]\s+)(?:deal|sold|done)\s*[.!]"
    r"|\bi(?:'ll|\s+will|\s+can)\s+(?:take|accept)\s+(?:it|that|your\s+offer|your\s+number|your\s+price)\b"
    # Not "I'll take that to ownership", "I'll take that as a no".
    r"(?!\s+(?:to|up|back|into|as|from|over|under|off|with)\b)"
    r"|\bi\s+accept\b|\blet's\s+(?:write\s+it\s+up|shake\s+on\s+it|get\s+the\s+paperwork|do\s+the\s+paperwork)\b"
    r"|\bshake\s+on\s+(?:it|that)\b|\bit's\s+yours\b|\byou\s+win\b"
    r")",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Offer:
    """The figure the player put forward, and how the line said it."""

    value: float
    text: str
    #: "stated" (a figure), "cap" ("I can't go above"), "relative" ("500 off"),
    #: "split" ("split the difference"), "percent" ("7 percent", where the
    #: scenario says what a percentage is counted from), "total" ("6,300 in
    #: all", where the scenario says what the figure comes on top of) or
    #: "confirmed" (a figure the character asked about, and the player said
    #: yes to).
    how: str = "stated"
    #: Whether the line plainly puts the figure forward: in words of offer
    #: ("I'll give you", "would you take", "works for me"), or by saying the
    #: figure and little else. False for a figure that only comes up in a
    #: line: the engine does not act on it as an offer, and has the character
    #: ask whether it is one.
    clear: bool = True
    #: Whether the line commits to the figure: words that put it forward
    #: as the speaker's own, here and now, with nothing attached. A deal is
    #: closed only on a figure said this way. "My budget is 15,000", "I
    #: was thinking 15,000" and "15,000 if you add the mats" are clear
    #: enough to answer and not firm enough to close on: the character asks.
    firm: bool = True
    #: Whether words of the speaker's own follow the figure ("for twelve
    #: months", "with the tires"): terms it may not come with.
    qualified: bool = False
    #: Whether the line attaches something to the figure that the deal would
    #: not have in it: a condition, an extra, a part of the whole ("subject to
    #: inspection", "and you fix the brakes", "just for the blog"). Never firm.
    attached: bool = False


_CUE_BREAK = re.compile(r"[.!?;。！？]\s|\s[—–-]\s|\bbut\b")
# Words of offer that are the speaker's own, whoever the sentence is about.
_OWN_CUE = re.compile(r"^\s*(?:i\b|i'|my\b|let's|lets\b|we\b|how\s+about|what\s+about|what\s+if)", re.IGNORECASE)
# Words of offer that can be said of the market as well: "listings top out at
# 14,200", "they're offering 13,500". A request ("would you take") cannot.
_MARKET_CUE = re.compile(
    r"^\s*(?:offer|go\s+as|tops?\s+out|max(?:es)?\s+out|caps?\s+out|budget|propos|counter|gets\s+you"
    r"|(?:a\s+)?fair\b|(?:price|number|figure|rent|rate|fee)\s+should|(?:get|have|buy)\s+(?:it|this|that)\s+(?:for|at)"
    r"|the\s+(?:absolute\s+|very\s+)?(?:most|max|highest|best))",
    re.IGNORECASE,
)
# Somebody being paid says their price as what the work is: "that'd be
# 1,500", "it comes to 1,800". From somebody paying, the same words ask
# about the other side's price.
_QUOTES_BEFORE = re.compile(
    r"(?:(?:^|[.!?,;:]\s*)(?:(?:so|and|then|well|okay|ok|honestly|look|yes|yeah|no)[,\s]+)*(?:it|that|this)"
    r"(?:'d|'ll|'s|\s+would|\s+will|\s+is|\s+comes|\s+works\s+out)(?:\s+be|\s+come)?(?:\s+to)?\b"
    # "The extra pages come to 1,500", "the additional work is 1,500".
    r"|\bthe\s+(?:extra|additional|new|added)\s+(?:\w+\s+){1,2}?"
    r"(?:is|are|comes?|would\s+be|will\s+be|would\s+come|will\s+come)(?:\s+to)?\b"
    r"|\byou(?:'re|\s+are)\s+looking\s+at\b)"
    + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# "That's 1,500 you'd save", "that's 1,500 in lost work": a sum the asker
# tells of. "That's 1,500 I need" asks for it.
_SUM_TOLD_OF_AFTER = re.compile(
    r"^\s*(?:dollars?\s+|bucks\s+)?(?:(?:that\s+)?(?:(?:i|we)(?!(?:'d|'m|'ll|\s+(?:would|will|am))?\s+(?:need|want|charge|ask|asking|charging|quote|quoting|require|expect)\b)|you|they|he|she)(?:'[a-z]+)?\s+[a-z]"
    r"|out\s+of\s+(?:my|our)\s+pocket\b|in\s+(?:lost|missed|unpaid|free)\b|worth\s+of\b|down\s+the\s+drain\b|gone\b|wasted\b)",
    re.IGNORECASE,
)
# A part of the work, or a cost beside it: "it's 1,500 for the hosting", "I'll
# do one page for 1,500". Whether that is the fee, the character asks.
_WHOLE_WORK = (
    r"(?:(?:whole|entire|full|three|two|3|2|extra|new|additional|added|more|other|total|website|site|web)\s+)*"
    r"(?:pages?|work|job|project|scope|lot|thing|set|package|changes?|additions?|build|deal|whole|three|extras?|rest|renewal|lease|car|trouble|rush|time|hours?)\b"
)
_PART_OF_WORK_AFTER = re.compile(
    r"^\s*(?:dollars?\s+|bucks\s+)?(?:just\s+|only\s+)?for\s+(?:just\s+|only\s+)?(?:one\b|half\b|part\b|(?:the|a|an|your|my|some)\s+(?:first|second|third|last|(?!" + _WHOLE_WORK + r")\w+)\b)",
    re.IGNORECASE,
)
_PART_OF_WORK_BEFORE = re.compile(
    r"\b(?:do|build|add|make|write|design|finish|deliver|handle)\s+(?:just\s+|only\s+)?(?:one\b|half\b|part\b|the\s+(?:first|second|third|(?!" + _WHOLE_WORK + r")\w+)\b)"
    r"[^.!?;,]*\b(?:for|at)" + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# "Let's start at 10", "what if we met at 10?", "does 10 work?": ten thousand, or ten o'clock?
_MAYBE_AN_HOUR = re.compile(
    r"\b(?:meet|met|start|started|begin|began|come|came|swing\s+by|stop\s+by|drop\s+by|get|arrive|leave|call|talk|speak"
    r"|(?:be|i'm|we're|i\s+am|we\s+are)\s+(?:in|out|off|open|free|available|good|home|here|there|back|around))"
    r"(?:\s+(?:in|by|back|over|here|there|going|started|free|home|you|again|up))*\s+(?:at|for|by|around|about|after|before|until|till)"
    r"(?:\s+(?:at|around|about|like|maybe))*\s*$",
    re.IGNORECASE,
)
# "Three pages at five hundred each is 1,500", "twenty hours at 75 an hour
# comes to 1,500": the sum a rate works out to is the speaker's figure.
_SUM_OF_RATE = re.compile(
    r"\b(?:at|times|x)\b[^.?!;]*\b(?:each|apiece|(?:an?|per)\s+(?:" + _UNITS + r"))\s*,?\s*"
    r"(?:is|comes\s+to|makes|equals|would\s+be|will\s+be|so|that's|which\s+is)" + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# Words of offer that give the speaker's view of the right figure: theirs
# unless the sentence says whose view it is.
_VIEW_CUE = re.compile(
    r"^\s*(?:(?:a\s+)?fair\b|(?:price|number|figure|rent|rate|fee)\s+should|gets\s+you"
    r"|the\s+(?:absolute\s+|very\s+)?(?:most|max|highest|best))",
    re.IGNORECASE,
)
# "I pay", "I charge": what is the case, where "I'll pay" and "I can pay" offer.
_STATES_HABIT = re.compile(r"^\s*i\s+(?:pay|charge|bill|quote|ask|do|give|take|need)\b", re.IGNORECASE)
# The same with a word in between, or as what is going on now: "I currently
# pay 1,450", "we're paying 1,450".
_HABIT_BEFORE = re.compile(
    r"\b(?:i|we)\s+(?:currently|already|only|still|now|just)\s+(?:pay|charge|bill)\b" + _FILLER + r"\s*\$?\s*$"
    r"|\b(?:i|we)(?:'m|\s+am|'re|\s+are)\s+(?:(?:currently|already|only|still|now)\s+)?(?:paying|charging|billing)\b"
    + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)


# "How does 14,200 sound?", "how's 14,200?" put a figure to the listener. "How
# would 14,200 be fair?" and "how does 14,200 make sense?" argue with one.
_HOW_CUE = re.compile(r"^\s*how(?:\s+(?:does|would)\b|'s\b)", re.IGNORECASE)
_HOW_IT_SOUNDS = re.compile(
    r"^\s*(?:(?:dollars?|bucks|even|flat|total|all\s+in|cash|in\s+cash|out\s+the\s+door|otd|today|an?\s+month|per\s+month|monthly)\s*,?\s*)*"
    r"(?:$|[?.!,;]|(?:sound|work|look|feel|suit|strike|grab|sit|fit|go\s+over|do\b|for|with|as|if|and|to\s+(?:start|you|begin))\b"
    r"|be\b(?=\s*(?:$|[?.!,;]|(?:for|to|with|as|if)\b)))",
    re.IGNORECASE,
)
_NUMBER_NAMES = dict(zip("1 2 3 4 5 6 7 8 9 10 11 12".split(), "one two three four five six seven eight nine ten eleven twelve".split()))


def _said_of_the_fact(label: str, before: str, after: str) -> bool:
    """Whether a figure both sides know is said the way it is known.

    "4,800 for five pages", of "the signed contract, for five pages": two
    words in a row that the scenario's own name for it has. "4,800 for the
    three pages" asks for that much.
    """
    named = _WORD.findall(label.lower())
    pairs = set(zip(named, named[1:]))
    around = (_PHRASE_BREAK.split(before)[-1], _PHRASE_BREAK.split(re.split(r"[.!?;]", after, maxsplit=1)[0])[0])
    for part in around:
        said = re.findall(r"[a-z]+|\d+", part.lower())
        said = [_NUMBER_NAMES.get(word, word) for word in said]
        if any(pair in pairs for pair in zip(said, said[1:])):
            return True
    return False


def _ends_in_question(text: str, start: int) -> bool:
    """Whether the sentence running on from ``start`` is a question."""
    match = re.search(r"[.!?]", text[start:])
    return match is not None and match.group(0) == "?"


def _clause_before(text: str, start: int, floor: int) -> str:
    """The words leading up to ``start``, back to the last clause break or figure."""
    begin = max(floor, start - 90)
    segment = text[begin:start]
    last_break = 0
    for match in _CUE_BREAK.finditer(segment):
        last_break = match.end()
    return segment[last_break:]


#: "Does 14,200 work for you?": the figure, put to the listener for a yes.
_WORKS_ASKED = re.compile(
    r"^\s*(?:work|fly|do(?:\s+(?:it|the\s+trick))?|get\s+(?:it\s+done|(?:us|me|it)\s+there|(?:me|us)\s+(?:it|this|the\s+\w+))"
    r"|(?:close|seal|buy|win)\s+(?:it|the\s+deal)|make\s+(?:you|them|him|her|everyone|ownership)\s+happy|suit(?=\s+(?:you|them))"
    r"|be\s+(?:okay|ok|fine|fair|enough|acceptable|possible|doable|good|reasonable)"
    # Speech-to-text often leaves the question mark out: "would 14,300 work".
    r"|sound\s+(?:okay|ok|good|fair|right))(?:\s+(?:(?:for|with|to)\s+)?(?:you|them|everyone|ownership|the\s+owners?|your\s+(?:side|boss|manager|team)))?"
    r"(?:\s+(?:today|then))?\s*(?:\?|\.?\s*$)",
    re.IGNORECASE,
)
_WHY_NOT = re.compile(r"\bwhy\s+(?:don't|not|can't|couldn't|won't|wouldn't)\b", re.IGNORECASE)


def _cue_negated(before: str, cue: "re.Match[str]") -> bool:
    """Whether a "not" belongs to the offer words: "I will not pay", "not offering".

    Only words in the same comma-phrase count, so "I'm not sure, how about
    13,500" and "no, I'll give you 13,500" are still offers.
    """
    # Some words of offer are read from the comma on (", take"): the comma
    # that opens them still ends the phrase before.
    phrase_start = before.rfind(",", 0, cue.end()) + 1
    # "Why don't you take 14,200?" proposes it: the "not" is the question's.
    return bool(_NEGATION.search(_WHY_NOT.sub(" ", before[phrase_start:cue.end()])))


_YES_WORD = re.compile(
    r"\b(?:ok|okay|fine|alright|all\s+right|yes|yeah|yep|sure|deal|done|sold|then|works|agreed|let's|it\s+is)\b",
    re.IGNORECASE,
)


#: A question by the way it opens or ends, which speech writes with no
#: question mark: "is 1,552 for twelve months", "1,552 for twelve months, right".
_OPENS_ASKING = re.compile(
    r"^\W*(?:(?:so|and|or|but|ok|okay|well|wait|sorry|um+|uh+|er+|oh|hey|hm+|no|yes|yeah|yep|right|alright|all\s+right|now|then"
    r"|hang\s+on|hold\s+on|excuse\s+me|just\s+to\s+(?:be\s+clear|check|confirm))\b\W*)*"
    r"(?:is|isn't|are|aren't|was|wasn't|were|do|does|doesn't|did|didn't|would|will|won't|can|could|should|has|have"
    r"|what|what's|when|where|why|how|how's|which|who)\b",
    re.IGNORECASE,
)
#: "Right" and "correct" after a figure ask whether it was heard right,
#: whatever stands between them. A yes run on behind it may be asking as well
#: ("1,552 for twelve months yeah"); one that follows a comma or a full stop answers.
_ENDS_ASKING = re.compile(
    r"\b(?:right|correct|is\s+(?:that|it)(?:\s+(?:right|correct))?|isn't\s+it|huh|eh)\W*$"
    r"|(?<![.,;:!—–-])(?<!\bis)\s+(?:yeah|yes|yep|yup|ok|okay|alright)\s*[.!]?\s*$",
    re.IGNORECASE,
)


def _may_be_asking(text: str) -> bool:
    """Whether a line that says the character's own offer back may be asking about it."""
    return _OPENS_ASKING.match(text) is not None or _ENDS_ASKING.search(text) is not None


def _says_yes_briefly(text: str) -> bool:
    return (
        len(text.split()) <= 8
        and "?" not in text
        and bool(_YES_WORD.search(text))
        and not _NEGATION.search(text)
    )


def _short_line(text: str, amounts: Sequence[Amount]) -> bool:
    """Whether a line says little, past the words that only lead up to it: "You know what? 12 and a half.".

    A figure counts as one word, however many it is said in.
    """
    for amount in sorted(amounts, key=lambda a: a.start, reverse=True):
        text = f"{text[:amount.start]}#{text[amount.end:]}"
    sentences = split_sentences(text)
    while len(sentences) > 1 and (_LEADS.match(sentences[0]) or _LEADS_ROUGHLY.match(sentences[0])):
        sentences = sentences[1:]
    return sum(len(sentence.split()) for sentence in sentences) <= 6


def _names_only(text: str, amount: Amount, known: Optional["re.Pattern[str]"] = None) -> bool:
    """Whether a line is a figure and at most a yes to it: "1,570.", "The 1,570 one", "Okay, 14,200 then".

    Speech has no question mark, so a line that says anything else of the
    figure may well be asking: "what does 14,200 include", "is 14,200 with
    tax", "14,200 out the door". What the offer comes with (``known``) is
    part of its name: "twelve months at 1,570".
    """
    if "?" in text or _NEGATION.search(text):
        return False
    before, after = text[:amount.start], text[amount.end:]
    if known is not None:
        before, after = re.sub(r"\b(?:at|for|is)\s*$", " ", known.sub(" ", before)), known.sub(" ", after)
    words = _bare_words(f"{before} {_THIS_OFFER} {after}")
    words = _THAT_IT_IS.sub(_THIS_OFFER, _REF_CHAIN.sub(_THIS_OFFER, words))
    if _ONLY_THAT.match(words):
        return True
    rest = " ".join(word for word in words.split() if word != _THIS_OFFER)
    return words.count(_THIS_OFFER) == 1 and _kinds_of(rest) is not None


def _round(value: float, step: float) -> float:
    if step <= 0:
        return value
    return round(round(value / step) * step, 2)


def _moves_own(before: str) -> bool:
    """Whether the words before a change say the speaker makes it: "I can come up", "I'll add"."""
    said = _OWN_MOVE_BEFORE.search(_CHANGE_WORD.sub("", before))
    if said is None:
        return False
    lead = before[:said.start()]
    # "If it passes inspection, I'll add 500" hangs it on something; "should
    # I add 500?" asks. (A move turned down has no such words: "I won't add"
    # and "I'm not going to add" are not "I'll add".)
    return not _HANGS_ON.search(lead) and not _ASKED_OF_SELF.search(lead)


def percent_level(amount: Amount, base: float, step: float = 0.01) -> Amount:
    """A percentage as the figure it names: that much above ``base``.

    "7 percent" on a rent of 1,450 is 1,450 plus 7 percent of it: 1,551.50,
    and 1,552 to the dollar. The arithmetic is done here, once, and never by
    the model. ``step`` is what the scenario rounds its figures to; halves
    round up.
    """
    raw = base * (1.0 + amount.value / 100.0)
    value = round(math.floor(raw / step + 0.5) * step, 2) if step > 0 else round(raw, 2)
    return Amount(
        value=value, start=amount.start, end=amount.end, kind=BARE,
        text=format_amount(amount.value, "percent"), percent=amount.value,
    )


#: A figure that takes in what was agreed before it: "6,300 in total", "for all
#: eight pages", "with the original contract".
_AGREED_BEFORE = r"(?:(?:original|first|signed|old|existing|current|whole|entire)\s+)*(?:contract|agreement|fee|five(?:\s+pages)?)"
_IN_ALL = re.compile(
    r"\b(?:totals?|al(?:l\s+|l\s?)?together|in\s+all(?!\s+(?:honesty|seriousness|fairness|likelihood|probability)\b)|all[\s-]in|all\s+told|combined|overall)\b"
    r"|\b(?:the|our|your|my|this)\s+(?:whole|entire|full|complete)\s+(?:site|website|project|thing|job|contract|build|lot|package|scope|deal)\b"
    r"|\bfor\s+(?:the\s+)?everything\b"
    r"|\b(?:with|including|includes|counting)\s+(?:(?:the|our|your)\s+)?" + _AGREED_BEFORE + r"\b"
    r"|\bfor\s+(?:all\s+(?:of\s+)?)?(?:the\s+)?(?:six|seven|eight|nine|ten|eleven|twelve|[6-9]|1\d)(?:\s+pages)?(?=\s*(?:$|[.,!?;]|(?:then|now|is|would|and)\b))"
    r"|\ball\s+(?:six|seven|eight|nine|ten|eleven|twelve|[6-9]|1\d)\b",
    re.IGNORECASE,
)
#: "The contract goes to", "that brings us to", "so we'd be at 4,800 to": the new sum.
_COMES_TO = re.compile(
    r"\b(?:contract|project|site|website|job|total|bill|invoice)\s+(?:(?:now|then|would|will|should|just|has|have|to|be|go|goes|going|come|comes|coming|up|is|at)\s+){1,6}$"
    r"|\b(?:brings?|takes?|puts?|gets?)\s+(?:us|it|that|this|things|you|(?:the|our|your)\s+\w+)\s+(?:up\s+)?(?:to|at)\s+$",
    re.IGNORECASE,
)
#: "6,300 on top of the contract", "6,300 plus the contract": the figure is what is added.
_ADDED_AFTER = re.compile(
    r"\s*(?:dollars|bucks)?\s*,?\s*(?:on\s+top|extra|more\b|in\s+addition|additional|besides|plus\b|and\s+the\s+(?:contract|original)|over\s+(?:and\s+above\s+)?the\b|above\s+the\b)",
    re.IGNORECASE,
)


def _over_the_agreed(
    amounts: List[Amount], text: str, neg: Negotiation, standing: Sequence[Optional[float]] = (),
) -> List[Amount]:
    """The totals among ``amounts`` as what they add to what was agreed before.

    With a 4,800 contract signed, "6,300 for all eight pages", "so 6,300 in
    total" and "that takes us from 4,800 to 6,300" all ask 1,500 for the new
    work. Read as they stand, each would be an ask of 6,300 for it, and turned
    down as one that is out of all proportion. ``standing`` are the figures the
    two sides are at: "so we're at 6,300", with 1,500 on the table, is a total
    whatever words it comes in.
    """
    base = neg.on_top_of
    if base is None:
        return amounts
    low, high = neg.check_range
    said_base = [a for a in amounts if same(a.value, base)]
    out: List[Amount] = []
    for amount in amounts:
        added = round(amount.value - base, 2)
        if amount.relative or amount.small or amount.percent is not None or not (added > 0 and low <= added <= high):
            out.append(amount)
            continue
        begin = max((m.end() for m in _SENTENCE_STOP_AFTER.finditer(text, 0, amount.start)), default=0)
        stop = _SENTENCE_STOP_AFTER.search(text, amount.end)
        before, after = text[begin:amount.start], text[amount.end:stop.start() if stop is not None else len(text)]
        from_it = any(begin <= a.start and a.end <= amount.start for a in said_base)
        known = any(value is not None and same(added, float(value)) for value in standing)
        if _ADDED_AFTER.match(after) or not (
            from_it or known or _IN_ALL.search(before) or _IN_ALL.search(after) or _COMES_TO.search(before)
        ):
            out.append(amount)
            continue
        out.append(replace(amount, value=added, total=amount.value))
    if not any(a.total is not None for a in out):
        return amounts
    if any(a.total is None and not a.percent and not same(a.value, base) and low <= a.value <= high for a in out):
        # "1,500 on top, so 6,300 altogether": the ask is said, and then what it comes to.
        return [a for a in out if a.total is None]
    return [a for a in out if a.total is not None]


def price_figures(text: str, guard: NumberGuard, *, scale_small: bool = False) -> List[Amount]:
    """The figures in ``text`` that fall under the engine's figure check.

    Money and bare figures inside ``guard.check_range``; with ``strict_money``
    every amount written as money. With ``scale_small`` a bare small number is
    read as a short form first ("14" for 14,000): right for a player's short
    answer, wrong for a character's line, where "I have 12 on the lot" is not
    a price.
    """
    out: List[Amount] = []
    for amount in find_amounts(text, guard.scale):
        if amount.kind == OTHER:
            continue
        if amount.kind == PERCENT and guard.unit != "percent":
            if guard.percent_of is not None:
                # A percentage that names a figure ("7 percent" of the rent)
                # is that figure. A change ("2 percent off") is not a level:
                # ``percent_changes`` has it.
                if not amount.relative:
                    level = percent_level(amount, guard.percent_of, guard.percent_round)
                    if guard.check_range is None or (
                        guard.check_range[0] <= level.value <= guard.check_range[1]
                    ):
                        out.append(level)
            elif guard.percent:
                # A percentage beside a money figure ("a 12% raise"): checked only
                # where the scenario asks for it, and then whatever its size.
                out.append(amount)
            continue
        if guard.unit == "percent" and amount.kind != PERCENT:
            continue
        if amount.relative and not guard.strict_money:
            # A change to a figure, not a figure: ``relative_figures`` has it.
            continue
        candidate = amount.scaled(guard.scale) if scale_small else amount
        in_range = guard.check_range is not None and (
            guard.check_range[0] <= candidate.value <= guard.check_range[1]
        )
        if in_range or (guard.strict_money and candidate.kind == MONEY):
            out.append(candidate)
    return out


# ---------------------------------------------------------------------------
# Whether an offer commits
# ---------------------------------------------------------------------------
#
# A figure can be clear enough to answer and still not be one to close a deal
# on. "My budget is 15,000", "I was thinking 15,000", "could you do 15,000?"
# and "15,000 if you add the mats" all name the player's figure; none of them
# says "I will pay 15,000". The engine counters a clear offer, and closes a
# deal only on one that commits: said in words that put the figure forward
# here and now, with nothing hanging on it. Anything else that would close a
# deal makes the character ask first. So the words that commit are a closed
# list, and a line that is not on it costs the player one more line.

# What may stand between words of offer and the figure.
_GAP = (
    r"(?:\s+(?:you|it|that|this|them|the(?:\s+(?:car|truck|van|place|unit|apartment|work|job|project|lot|whole\s+thing))?"
    r"|your|a(?:\s+check)?|an|is|of|at|for|to|with|on|just|exactly|cash|today|right\s+now|now|all|total|up|down"
    r"|as\s+(?:high|low|far|much)\s+as))*"
)
_COMMIT_BEFORE = re.compile(
    r"(?:"
    r"\b(?:i|we)(?:'ll|\s+will|\s+can|'d|\s+would)\s+"
    r"(?:(?:happily|gladly|just|even|still|definitely|certainly|go\s+ahead\s+and)\s+)?"
    r"(?:do|pay|give|offer|go|come|stretch|move|take|accept|settle|sign|re-?sign|renew|buy|bid|charge|bill|quote|need|want|ask|counter|write)\b"
    r"|\b(?:i|we)\s+(?:offer|bid|propose|quote|charge|need|want|ask(?:\s+for)?)\b"
    r"|\b(?:i|we)(?:'m|\s+am|'re|\s+are)\s+(?:at|offering|asking(?:\s+for)?|bidding|quoting|charging|proposing)\b"
    r"|\b(?:i|we)(?:'m|\s+am|'re|\s+are|'d\s+be|\s+would\s+be|'ll\s+be)\s+(?:(?:more\s+than|very|really|quite|still)\s+)?"
    r"(?:willing|prepared|ready|happy|able|glad)\s+to\s+(?:do|pay|give|offer|go|take|accept|sign|settle|buy)\b"
    r"|\b(?:i|we)(?:'m|\s+am|'re|\s+are|'d\s+be|\s+would\s+be|'ll\s+be)\s+(?:(?:more\s+than|very|really|quite|perfectly)\s+)?"
    r"(?:happy|comfortable|fine|good|okay|ok|all\s+right|alright|content|cool)\s+(?:with|at)\b"
    r"|\b(?:my|our)\s+(?:(?:best|final|last|firm|top|opening|first|counter)\s+)?"
    r"(?:offer|bid|price|number|figure|quote|ask|counter|counteroffer|rate|fee|estimate)\s*"
    r"(?:is|would\s+be|will\s+be|stands\s+at|comes\s+to|:)"
    r"|\bmy\s+(?:(?:absolute|very)\s+)?best\s+(?:is|would\s+be)\b"
    r"|\blet'?s\s+(?:say|do|call\s+it|make\s+it|go\s+with|settle\s+(?:on|at|for)|agree\s+(?:on|to)|shake\s+on|meet\s+at|land\s+(?:on|at))\b"
    r"|\b(?:that's|that\s+is|here's|here\s+is|this\s+is)\s+(?:my|our)\s+(?:(?:best|final|last|firm|top|new)\s+)?(?:offer|number|price|bid|figure)\s*[,:—–-]"
    r"|\bhere(?:'s|\s+is)\s+what\s+(?:i|we)(?:'ll|\s+will|\s+can)\s+(?:do|pay|offer|give\s+you)\s*[,:—–-]"
    r"|\b(?:call|make)\s+it\b"
    r"|\b(?:deal|done|sold|settled?)\s+(?:at|on|for)\b|\ba\s+deal\s+(?:at|for)\b"
    r"|\b(?:how|what)\s+about\b"
    r"|\b(?:would|will|can|could)\s+you\s+(?:take|accept|do|go|come\s+down\s+to|come\s+up\s+to|get\s+to|meet\s+me\s+at)\b"
    r"|\b(?:can|could|shall)\s+we\s+(?:do|say|settle\s+(?:on|at|for)|agree\s+(?:on|to)|make\s+it|call\s+it)\b"
    r"|\bwhat\s+(?:would|do)\s+you\s+say\s+to\b|\bhow\s+(?:does|would)\b|\bhow's\b"
    r")" + _GAP + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# From somebody being paid, the price said as what the work is: "that'd be 1,500".
_THE_WORK = (
    r"(?:it|this|that|all\s+of\s+(?:it|this|that)|(?:all\s+)?(?:the|this|these|those)\s+(?:(?:three|extra|additional|new|added|other)\s+)*"
    r"(?:pages|work|scope|job|project|additions|extras))"
)
_QUOTE_COMMITS = re.compile(
    r"(?:\b(?:it|that|this)(?:'d|'ll|\s+would|\s+will)\s+be\b|\b(?:it|that|this)\s+(?:comes|works\s+out)\s+to\b"
    r"|\bthe\s+(?:total|price|fee|cost|quote|estimate)\s+(?:is|would\s+be|will\s+be|comes\s+to)\b"
    # "The three pages come to 1,500", "my fee for this is 1,500", "pay me 1,500".
    r"|\bthe\s+(?:(?:three|extra|additional|new|added)\s+)+(?:pages|work|scope|additions)\s+(?:is|are|comes?\s+to|would\s+be|will\s+be|would\s+come\s+to)\b"
    r"|\bmy\s+(?:fee|price|rate|quote|estimate)\s+for\s+" + _THE_WORK + r"\s+(?:is|would\s+be|will\s+be|comes\s+to)\b"
    r"|(?:^|[.!?,;]\s*|\b(?:so|just|then)\s+)pay\s+me\b)"
    + _GAP + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# ...and words after the figure that commit to it.
_COMMIT_AFTER = re.compile(
    r"^\s*(?:dollars?\b|bucks\b)?\s*,?\s*(?:"
    r"(?:is|that's|that\s+is)\s+(?:my|our)\s+(?:(?:best|final|last|firm|top|opening|first|counter)\s+)?"
    r"(?:offer|bid|price|number|figure|quote|ask|counter|counteroffer)\b"
    r"|works\s+for\s+(?:me|us)\b|and\s+i(?:'ll|\s+will)?\s+(?:sign|take\s+it|buy\s+it)\b"
    r"|take\s+it\s+or\s+leave\s+it\b|final\s+(?:offer|answer)\b|or\s+(?:i|we)\s+walk\b|or\s+(?:nothing|no\s+deal)\b"
    r"|(?:and|then)\s+(?:we|you)(?:'ve|\s+have)?\s+(?:got\s+)?(?:a|yourself\s+a)\s+deal\b|and\s+it'?s\s+a\s+deal\b"
    r"|and\s+we\s+shake\b"
    r"|(?:is|sounds|seems|looks)\s+(?:good|fine|fair|right|okay|ok|reasonable|acceptable|doable)(?:\s+to\s+me)?\b"
    r"|works\b|it\s+is\b"
    r")",
    re.IGNORECASE,
)
# "13,900 is as high as I go", "13,900 is the most I can do": said before the
# figure ("the most I can do is 13,900") the same words commit to it.
_LIMIT_AFTER = re.compile(
    r"^\s*(?:dollars?\b|bucks\b)?\s*,?\s*(?:is|that's|that\s+is)\s+(?:"
    r"as\s+(?:high|low|far)\s+as\s+(?:i|we)(?:\s+can|'ll|\s+will|'m\s+willing\s+to|\s+am\s+willing\s+to)?\s+go"
    r"|the\s+(?:very\s+|absolute\s+)?(?:most|least|highest|lowest|best)\s+(?:that\s+)?(?:i|we)(?:\s+can|'ll|\s+will|'d|\s+could)\s+"
    r"(?:do|go|pay|offer|give|take|accept)(?:\s+to)?"
    r"|what\s+(?:i|we)(?:\s+can|'ll|\s+will)\s+(?:do|pay|offer|give|take|accept)"
    r"|all\s+(?:i|we)(?:\s+can|'ll|\s+will)\s+(?:do|pay|offer|give)"
    r"|where\s+(?:i|we)(?:'m|\s+am|'re|\s+are)(?:\s+at)?"
    r")\b",
    re.IGNORECASE,
)
# "If you can do 13,900, I'll sign today": hung on nothing but the other
# side's yes to it, and a promise to close on that yes.
_IF_YOU_DO_BEFORE = re.compile(
    r"^\W*(?:(?:okay|ok|so|well|look|listen|then|and|alright|all\s+right)[,\s]+)*(?:if|as\s+long\s+as)\s+"
    r"(?:(?:you|we)(?:'ll|'d|\s+can|\s+could|\s+will|\s+would)?\s+(?:just\s+)?"
    r"(?:do|take|accept|go|get|come|make|say|agree|meet|settle)\b" + _GAP + r")?\s*\$?\s*$",
    re.IGNORECASE,
)
_IF_IT_DOES = re.compile(
    r"^\s*(?:works|does\s+it|gets\s+it\s+done|is\s+(?:ok|okay|good|fine|acceptable|doable|all\s+right|alright))"
    r"(?:\s+(?:for|with)\s+you)?\b",
    re.IGNORECASE,
)
_PROMISES_DEAL = re.compile(
    r"^(?:\s+(?:out\s+the\s+door|today|now|right\s+now|cash|even|flat|on\s+(?:it|this|that)|for\s+(?:it|this|that|me|us)))*"
    r"\s*,?\s*(?:and\s+)?(?:then\s+)?(?:"
    r"(?:i|we)(?:'ll|\s+will|\s+can|\s+could|'d|\s+would)\s+(?:(?:just|gladly|happily|even|go\s+ahead\s+and)\s+)*"
    r"(?:sign|take\s+it|buy\s+it|shake|close|have\s+a\s+deal|be\s+done|drive\s+it\s+home"
    r"|do\s+(?:it|this|the\s+(?:paperwork|deal|work|job))"
    # What the one who is paid promises: the work, or the papers for it.
    r"|(?:start|begin)(?=\s*(?:$|[.,;!])|\s+(?:today|tonight|tomorrow|now|right\s+away|immediately|this|next|on|with|the|work"
    r"|mon|tues|wednes|thurs|fri))"
    r"|get\s+(?:started|going|to\s+work|(?:it|this|them)\s+done)"
    r"|send\s+(?:(?:you|over|along|across)\s+)*(?:the|a|an)\s+(?:(?:signed|final|new)\s+)?"
    r"(?:change\s+order|contract|invoice|agreement|paperwork))\b"
    r"|(?:we|you)(?:'ve|\s+have)\s+(?:got\s+)?(?:yourself\s+)?a\s+deal\b|it'?s\s+a\s+deal\b|deal\b"
    r"|we(?:'re|\s+are)\s+(?:done|good|set)\b|i(?:'m|\s+am)\s+in\b)",
    re.IGNORECASE,
)


#: "If I give you 13,900 right now, do we have a deal?"
_IF_I_DO_BEFORE = re.compile(
    r"^\W*(?:(?:okay|ok|so|well|look|listen|then|and|alright|all\s+right)[,\s]+)*(?:if|what\s+if)\s+(?:i|we)\s+"
    r"(?:(?:were\s+to|can|could|just)\s+)?(?:gave|give|pay|paid|say|said|offer|offered|do|did|go|went|come|came|sign|signed|agree|agreed)\b"
    + _GAP + r"\s*\$?\s*$",
    re.IGNORECASE,
)
_IS_IT_A_DEAL = re.compile(
    r"^(?:\s+(?:out\s+the\s+door|today|now|right\s+now|cash|even|flat|for\s+(?:it|this|that)))*\s*,?\s*(?:"
    r"(?:do\s+)?we\s+(?:have|got)\s+a\s+deal|is\s+(?:it|that)\s+a\s+deal|deal|are\s+we\s+(?:done|good|set)"
    r"|(?:will|would|can|could)\s+(?:you|we)\s+(?:take|accept|do|sign|shake\s+on|call|be\s+done|say\s+yes)(?:\s+(?:it|that|this|to\s+(?:it|that)))?"
    r"(?:\s+(?:a\s+deal|today|now|right\s+now))?)\s*\?",
    re.IGNORECASE,
)


def _deal_on_their_yes(lead: str, tail: str) -> Optional[str]:
    """What ``tail`` says after a promise to close on the listener's yes to the figure, or None.

    "If you can do 13,900, I'll sign today" and "if 13,900 works, we can do
    the paperwork" offer 13,900: the only thing in the way is the yes that
    is being asked for. So does "if I give you 13,900, do we have a deal?".
    ``lead`` is the clause before the figure.
    """
    if _IF_I_DO_BEFORE.search(lead):
        asked = _IS_IT_A_DEAL.match(tail)
        return tail[asked.end():] if asked is not None else None
    if not _IF_YOU_DO_BEFORE.search(lead):
        return None
    works = _IF_IT_DOES.match(tail)
    if works is None and re.search(r"\b(?:you|we)\b", lead, re.IGNORECASE) is None:
        return None
    rest = tail[works.end():] if works is not None else tail
    promise = _PROMISES_DEAL.match(rest)
    return rest[promise.end():] if promise is not None else None


# "If that works, we can do the paperwork now": the same, said of the figure in
# another sentence. A condition that names anything else still counts as one.
_IF_YOU_AGREE = re.compile(
    r"\b(?:if|as\s+long\s+as|provided)\s+(?:"
    r"(?:that|this|it)(?:'s|\s+is|\s+sounds|\s+looks|\s+seems)\s+"
    r"(?:ok|okay|good|fine|fair|acceptable|all\s+right|alright|agreeable|doable|a\s+deal|a\s+yes)"
    r"|(?:that|this|it)\s+(?:works|suits|does\s+it|will\s+do|gets\s+it\s+done)"
    r"|you(?:'re|\s+are)\s+(?:ok|okay|good|fine|happy|comfortable|in|game|willing|ready|all\s+right|alright|on\s+board)"
    r"|you(?:'ll|'d|\s+can|\s+could|\s+will|\s+would)?\s+"
    r"(?:do|make|meet|accept|take|live\s+with|work\s+with|agree\s+to|go\s+with|say\s+yes\s+to)\s+(?:that|this|it)"
    r"|you\s+(?:agree|accept|say\s+yes)"
    r")(?:\s+(?:to|for|with)\s+(?:you|that|this|it))*\s*(?=$|[.,;!?—–-]|(?:then|we|i|i'll|we'll|let's|it's)\b)",
    re.IGNORECASE,
)
# Words before the offer that take the edge off it.
_HEDGE = re.compile(
    r"\b(?:maybe|perhaps|possibly|probably|might|suppose|supposing|hypothetically|theoretically|what\s+if|if|unless"
    r"|not\s+sure|unsure|don'?t\s+know|wonder(?:ing)?|think(?:ing)?|thought|guess(?:ing)?|wish|hop(?:e|ed|ing)"
    r"|kind\s+of|sort\s+of|someday|eventually|at\s+some\s+point|in\s+theory|originally|earlier|yesterday"
    r"|last\s+(?:week|time|month|year)|used\s+to|(?:was|were)\s+going\s+to)\b",
    re.IGNORECASE,
)
# ...and ones that make the figure a rough one, or a bound.
_SOFT = re.compile(
    r"\b(?:around|about|roughly|approximately|approx|something\s+like|somewhere|near|nearly|almost|closer\s+to"
    r"|close\s+to|nearer|more\s+like|ballpark|neighbou?rhood|range|region|at\s+least|at\s+most|at\s+best|up\s+to"
    r"|under|below|over|above|less\s+than|more\s+than|north\s+of|south\s+of|between|or|to|through|hmm+|um+|uh+)\b",
    re.IGNORECASE,
)
# What can follow a figure and add nothing to it.
_TAIL_TAGS = re.compile(
    r"^(?:\s*,?\s*(?:dollars?|bucks|usd|even|flat|firm|(?:in\s+)?total|in\s+all|altogether|all\s+told|all\s+in|all-in|(?:in\s+)?cash(?:\s+(?:in\s+hand|money))?|today|tonight|now|right\s+now"
    r"|(?:right\s+here\s+)?(?:with|on)\s+me"
    r"|out\s+the\s+door|otd|tax(?:es)?(?:\s+and\s+(?:fees|title))?\s+(?:included|in)|a\s+month|per\s+month|monthly|then|please|max|maximum|tops|final|okay|ok|sir|ma'?am"
    r"|for\s+(?:it|that|this|everything|the\s+lot|all\s+of\s+it"
    r"|(?:the|this|that|your)\s+(?:car|truck|van|one|place|unit|apartment|work|job|project|lot|whole\s+thing))"
    r"|(?:to|for)\s+(?:me|us))\b)*[\s,.!?]*$",
    re.IGNORECASE,
)
# ...and what hangs something on it: a condition, a demand, a doubt, a change to the sum.
_TAIL_CONDITION = re.compile(
    r"\b(?:if|unless|only\s+(?:if|when|with|on)|provided|providing|as\s+long\s+as|assuming|but|except|however|though"
    r"|although|maybe|perhaps|possibly|probably|might|depends|depending|or|give\s+or\s+take|i\s+guess|i\s+suppose"
    r"|i\s+think|i'd\s+say|when|once|after|before|until|plus|minus|less)\b"
    r"|\band\s+(?:you|they|he|she|your\s+\w+)\s+(?!(?:have\s+)?(?:got\s+)?(?:a|yourself\s+a)\s+deal\b)"
    r"|\d\s*-?\s*ish\b",
    re.IGNORECASE,
)
# Said in another sentence of the line, what takes an offer back or hangs it on something.
_RETRACTS = re.compile(
    r"\b(?:actually|wait|hold\s+on|hang\s+on|hmm+|on\s+second\s+thought|second\s+thoughts|scratch\s+that|never\s+mind"
    r"|nevermind|kidding|joking|let\s+me\s+think|think\s+(?:about|it\s+over)|sleep\s+on|get\s+back\s+to"
    r"|talk\s+(?:to|with)\s+my|check\s+with|ask\s+my|not\s+sure|unsure|don'?t\s+know|only\s+if|unless|as\s+long\s+as"
    r"|provided|on\s+(?:the|one)\s+condition|but\s+(?:only|first)|if\s+(?:you|it|the|that|they)|depends|depending"
    r"|maybe|perhaps)\b",
    re.IGNORECASE,
)
_SENTENCE_STOP_AFTER = re.compile(r"[.!?;](?=\s|$)")
# The words right before a figure that belong to it: "the 1,570 one", "at 14,200".
_LAST_WORDS = re.compile(r"(?:\b(?:the|a|an|your|my|our|this|that|at|for|to|on|by|of|is)\s+)*\$?\s*$", re.IGNORECASE)
# What somebody being paid asks for on top of the fee: when it is paid, and how.
_PAY_TERMS = re.compile(
    r"\b(?:up[\s-]?front|in\s+advance|deposit|retainer|down\s+payment|net\s+\d+"
    r"|(?:paid|payable|due|owed)\s+(?:now|today|up|on|in|by|before|within|at)|on\s+(?:signing|delivery|completion|signature))\b",
    re.IGNORECASE,
)
_PAID_WHEN = re.compile(r"^\s*,?\s*(?:right\s+)?(?:now|today|tonight|immediately|down|in\s+cash|cash)\b", re.IGNORECASE)
# A day the other side set, which is no condition: "and I'll have them live before launch".
_LAUNCH_DAY = re.compile(r"\bbefore\s+(?:(?:the|your)\s+)?launch(?:\s+(?:date|day))?\b", re.IGNORECASE)
# What takes the edge off a figure and asks for nothing: "or so", "maybe", "wait".
_HEDGED_TAIL = re.compile(
    r"\b(?:maybe|perhaps|possibly|probably|might|i\s+guess|i\s+suppose|i\s+think|i'd\s+say|or\s+so|or\s+thereabouts|give\s+or\s+take"
    r"|more\s+or\s+less|depends|depending)\b|\d\s*-?\s*ish\b|\bor\s+\$?\d|\bbut\s+(?:i|we|that|it|not)\b",
    re.IGNORECASE,
)

# A part of the sum is not the sum: "500 up front and the rest on delivery",
# "400 of it now", "1,600 as a deposit", "a deposit of 2,000".
_PART_AFTER = re.compile(
    r"^\s*(?:dollars?\s+|bucks\s+)?,?\s*(?:"
    r"up\s*-?\s*front\b|upfront\b|in\s+advance\b|down\b(?!\s+(?:to|from)\b)"
    r"|as\s+(?:a|the|my|an)\s+(?:deposit|down\s+payment|retainer|first\s+payment|advance)\b"
    r"|(?:deposit|down\s+payment|retainer)\b"
    r"|of\s+(?:it|that|this|the\s+(?:total|fee|price|rent|bill|balance|amount|money|cost))\b"
    r"|(?:now|today|first|to\s+start)\s*,?\s*(?:and|then)\s+(?:the\s+)?(?:rest|remainder|balance|other\s+half)\b"
    r"|and\s+(?:the\s+)?(?:rest|remainder|balance|other\s+half)\b"
    # "3,000 today to hold it", "3,000 toward it now".
    r"|(?:(?:today|tonight|now|right\s+now|tomorrow|cash|in\s+cash)\s+)*to\s+(?:hold|reserve|secure|lock\s+in)\s+(?:it|this|her|him|the\s+\w+)\b"
    r"|towards?\s+(?:it|this|that|the\s+(?:car|price|total|balance))\b"
    # "1,500 to start", "600 just for the blog", "1,595 for the first three months".
    r"|(?:just\s+)?to\s+(?:start|begin)(?:\s+with)?(?=\s*(?:$|[.,;!?]))"
    r"|(?:just|only)\s+for\s+(?:the|one|that|this|a)\b(?!\s+(?:three|3|extra|additional|new|work|job|project|car|place|lot)\b)"
    r"|for\s+the\s+first\s+(?!and\b)\w+"
    r")",
    re.IGNORECASE,
)
_PART_BEFORE = re.compile(
    r"(?:\b(?:deposit|down\s+payment|retainer|advance|first\s+payment)\s+(?:of|is|would\s+be|will\s+be|at)\b"
    r"|\bput\s+down\b"
    r"|\b(?:half|a\s+third|a\s+quarter|\d+\s*(?:%|percent))\s+(?:up\s*-?\s*front|upfront|down|in\s+advance|now|today)\b"
    r"[\s,]*(?:so|which\s+is|that's|that\s+is|meaning)?)"
    + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# A question put about the other side's price: "with tax that's what,
# 15,400?", "so it's 15,000?", "did you say 14,600?".
_ASKS_PRICE_BEFORE = re.compile(
    r"\b(?:that's|that\s+is|is\s+that|is\s+it|it's|that\s+comes\s+to|that\s+makes(?:\s+it)?|that\s+works\s+out\s+to"
    r"|you\s+mean|did\s+you\s+say|was\s+it|what's\s+that|what\s+is\s+that)\b[\s,]*(?:what\b[\s,]*)?"
    + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# The price of one thing among several: "500 for the pricing page".
_ITEM_AFTER = re.compile(r"^\s*(?:dollars?\s+|bucks\s+)?for\s+(?!(?:it|that|this|everything|all)\b)", re.IGNORECASE)


def _commitment(
    neg: Negotiation, text: str, amounts: Sequence[Amount], amount: Amount, *,
    how: str, alone: bool, said_back: bool, ranged: bool, known: Optional["re.Pattern[str]"] = None,
) -> Tuple[bool, bool, bool]:
    """Whether the line commits to the figure at ``amount``, says more of it, and attaches more to it.

    The second is True when words of the speaker's own follow the figure
    ("for twelve months", "with the tires"): they may be asking for terms
    the figure does not come with. The third is True when the line asks for
    something the figure alone would not give them ("subject to inspection",
    "and you fix the brakes", "for each of the pages"), wherever in the line
    that is said (``attached.py``). ``known`` is what the character's own
    offer comes with.
    """
    stop = _SENTENCE_STOP_AFTER.search(text, amount.end)
    end = stop.start() if stop is not None else len(text)
    asked = stop is not None and stop.group(0) == "?"
    # With its question mark: "does 14,200 work" may be asking for the yes.
    tail = text[amount.end:end] + ("?" if asked else "")
    begin = 0
    for found in _SENTENCE_STOP_AFTER.finditer(text, 0, amount.start):
        begin = found.end()
    earlier, later = split_sentences(text[:begin]), split_sentences(text[end + 1:])
    elsewhere = any(asks_for_more(_IF_YOU_AGREE.sub(" ", s), known) for s in earlier) or any(
        asks_for_more(_IF_YOU_AGREE.sub(" ", s), known, after=True) for s in later
    )
    if any(_RETRACTS.search(_IF_YOU_AGREE.sub(" ", s)) for s in (*earlier, *later) if not _is_question(s)):
        return False, False, elsewhere
    opening = text[begin:amount.start]
    if neg.player_wants == "higher" and (_PAID_WHEN.match(tail) or any(_PAY_TERMS.search(s) for s in (tail, *later))):
        # When and how they are to be paid is more than the fee.
        elsewhere = True

    def cites(clause: str) -> bool:
        return _said_of_others(clause, paying=neg.player_wants == "lower")

    def plain(rest: str, lead: str = opening, promised: bool = False) -> bool:
        """Whether nothing is attached: after the figure, before it, or in another sentence."""
        return (
            not elsewhere and comes_free(_LAST_WORDS.sub("", lead), known)
            and adds_nothing(rest, known, promised=promised, cited=cites)
        )

    if how == "relative":
        skipped = _CHANGE_TAIL.match(tail)
        rest = tail[skipped.end():] if skipped is not None else tail
        # The words of the change itself ("knock another") ask for the figure, and no more.
        ahead = [match.start() for match in _PHRASE_BREAK.finditer(opening)]
        free = plain(rest, opening[:ahead[-1]] if ahead else "")
        return bool(_FOR_A_DEAL_AFTER.match(rest)) and free, False, not free
    if how != "stated" or ranged:
        if how == "percent" and not ranged:
            unit = _PERCENT_UNIT.match(tail)
            return False, False, elsewhere or not adds_nothing(tail[unit.end():] if unit is not None else tail, known, cited=cites)
        return False, False, False
    floor = max([a.end for a in amounts if a.end <= amount.start], default=0)
    lead = _clause_before(text, amount.start, max(floor, begin))
    rest = tail
    after_cue: Optional[re.Match] = None
    for said in (tail, _past_tags(tail), _said_of_figure(text, amount.end) or ""):
        after_cue = _COMMIT_AFTER.match(said)
        if after_cue is None:
            limit = _LIMIT_AFTER.match(said)
            # Said of this, and not "for a newer one" or "without asking my wife".
            if limit is not None and _AFTER_TAIL.match(said[limit.end():]):
                after_cue = limit
        if after_cue is not None:
            rest = said[after_cue.end():]
            break
    left = _deal_on_their_yes(lead, tail)
    if left is not None:
        left = _IF_YOU_AGREE.sub(" ", left)
        free = not elsewhere and (
            adds_nothing(left, known, promised=True, cited=cites) or adds_nothing(tail, known, cited=cites)
        )
        return free and not _TAIL_CONDITION.search(left), _TAIL_TAGS.match(left) is None, not free
    rest = _IF_YOU_AGREE.sub(" ", rest)
    held = _LAUNCH_DAY.sub(" ", _OR_NOTHING.sub(" ", rest))
    # "Plus the tires" asks for nothing when the offer comes with them.
    if _TAIL_CONDITION.search(known.sub(" ", held) if known is not None else held):
        return False, True, _HEDGED_TAIL.search(rest) is None
    qualified = _TAIL_TAGS.match(rest) is None
    if _AUX_LEAD.match(lead) and (works := _WORKS_ASKED.match(tail)) is not None:
        free = plain(tail[works.end():], text[begin:amount.start - len(lead)])
        return free, False, not free
    cue = _COMMIT_BEFORE.search(lead)
    if cue is None and neg.player_wants == "higher":
        cue = _QUOTE_COMMITS.search(lead)
    if cue is not None:
        # What comes before the words of offer, all the way back to the start of the sentence.
        free = plain(rest, text[begin:amount.start - len(lead) + cue.start()])
        sound = not _HEDGE.search(lead[:cue.start()]) and not _goes_against(text, amount.end, False)
        return sound and free, qualified, not free
    # The words of a promise can be the words of offer: "and I'll take it home today".
    free = plain(rest, promised=after_cue is not None) or (after_cue is not None and plain(tail))
    unsure = bool(_HEDGE.search(lead) or _SOFT.search(lead)) or _goes_against(text, amount.end, after_cue is None)
    if after_cue is not None:
        return not unsure and free, qualified, not free
    if alone or said_back:
        # A figure alone in a question asks about it as often as it offers it.
        ending = tail.rstrip(" ?")
        asks_yes = _ASKS_FOR_THE_DEAL.search(ending) or (not said_back and _ASKS_IF_FAIR.search(ending))
        return (not asked or bool(asks_yes)) and not unsure and free, qualified, not free
    return False, qualified, not free


# ---------------------------------------------------------------------------
# What is said of a figure once it is said
# ---------------------------------------------------------------------------
#
# "13,900." offers it. "13,900 with four new tires is too much", "13,900,
# that's what my neighbor paid" and "13,900. I can't do that" say the same
# figure and offer nothing. What follows is put into one form (" is too
# much"), which the rules for the words right after a figure then read.

#: Words that are not part of what a price comes with ("with the tires").
_NOT_AN_ITEM = (
    r"i|i'll|i'm|i'd|i've|we|we'll|we're|we'd|we've|you|you'll|you're|you'd|you've|he|she|they|they're|it|it's|that|that's"
    r"|this|which|who|what|if|then|so|but|or|because|when|once|let|let's|is|isn't|are|aren't|was|wasn't|were|would|wouldn't"
    r"|will|won't|could|might|may|should|sounds?|seems?|looks?|feels?|works?|gets?|does|doesn't|do|did|has|had|seals?|closes?"
)
_COMES_WITH = re.compile(
    r"^(?:\s*,?\s*(?:with|and|plus|including|for)(?:\s+(?!(?:" + _NOT_AN_ITEM + r"|with|and|plus|including)\b)[\w'-]+){1,6}){1,3}"
    r"(?=\s)",
    re.IGNORECASE,
)
_ITS_VERB = re.compile(
    r"^\s*(?P<verb>is|isn't|was|wasn't|would\s+be|would|wouldn't|will\s+be|won't|could|might|may|sounds?(?:\s+like)?"
    r"|seems?(?:\s+like)?|looks?(?:\s+like)?|feels?(?:\s+like)?|works?|gets?|does|doesn't|seals?|closes?)\b(?P<rest>.*)",
    re.IGNORECASE | re.DOTALL,
)
_SAID_BY_NAME = (
    r"(?:(?:and|but|so|well|now|look|honestly|frankly|though|still|man|hey|okay|ok)[,\s]+)*"
    r"(?P<it>that|which|this|it)(?P<verb>'s|'d\s+be|'ll\s+be|\s+(?:is|isn't|was|wasn't|would\s+be|will\s+be|sounds?(?:\s+like)?"
    r"|seems?(?:\s+like)?|looks?(?:\s+like)?|feels?(?:\s+like)?|would|wouldn't|won't|works?|doesn't))\b(?P<rest>.*)"
)
_NAMED_AFTER = re.compile(r"(?:[,;:—–]|\s-)\s*" + _SAID_BY_NAME, re.IGNORECASE | re.DOTALL)
_NAMED_NEXT = re.compile(r"^\W*" + _SAID_BY_NAME, re.IGNORECASE | re.DOTALL)
_FULL_VERB = {"'s": "is", "'d be": "would be", "'ll be": "will be"}


#: How far past a figure what is said of it is looked for.
_REACH = 400


def _sentences_after(text: str, end: int) -> List[str]:
    """What follows a figure that ends at ``end``: the rest of its sentence, then the ones after it."""
    parts = split_sentences(text[end:end + _REACH])
    if parts and parts[0].lstrip().startswith("$"):
        return ["", *parts]
    return parts or [""]


def _said_of_figure(text: str, end: int) -> Optional[str]:
    """What the words after the figure that ends at ``end`` say of it, as " is …", or None.

    "13,900 out the door with new tires is a lot", "13,900, that's a lot"
    and "13,900. That's a lot" all say " is a lot". "13,900 with the tires"
    and "13,900. The tires are worn" say nothing of it.
    """
    sentences = _sentences_after(text, end)
    own = _past_tags(sentences[0])
    comes_with = _COMES_WITH.match(own)
    if comes_with is not None and _ITS_VERB.match(own[comes_with.end():]):
        own = own[comes_with.end():]
    found = _ITS_VERB.match(own) or _NAMED_AFTER.search(sentences[0])
    if found is None and len(sentences) > 1 and not _is_question(sentences[1]):
        found = _NAMED_NEXT.match(sentences[1])
        if found is not None and found.group("it").lower() == "it":
            # "13,900. It's got worn tires" is about the car.
            said = f" {found.group('verb').strip()}{found.group('rest')}".replace(" 's", " is")
            return said if _REJECT_AFTER.match(said) else None
    if found is None:
        return None
    verb = " ".join(found.group("verb").lower().split())
    return f" {_FULL_VERB.get(verb, verb)}{found.group('rest')}"


#: What leaves an offer standing when it is said of the figure.
_KEEPS_THE_OFFER = re.compile(
    r"^\s*(?:is|will\s+be|would\s+be|sounds|seems|looks|feels)\s+(?:(?:just|really|honestly|still|pretty|very|quite|already)\s+)*(?:"
    r"(?:(?:an?|the|my|our)\s+)?(?:(?:very|really|pretty|perfectly)\s+)?"
    r"(?:(?:fair|good|great|solid|decent|serious|strong|reasonable|generous|honest|firm|real|clean|cash|best|final|last|only|top)\s+)+"
    r"(?:offer|deal|price|number|figure|bid|quote|fee|rate)\b"
    r"|(?:the|a|my|our)\s+(?:offer|deal|price|number|figure|bid|quote|total|fee|ask|rate)\b"
    r"|(?:it|that|final|firm|all|everything|cash|everything\s+(?:in|included))(?=\s*(?:$|[.,;!?—–-]))"
    r"|(?:with|including|out\s+the\s+door|all\s+in|for\s+(?:it|this|that|the|all|everything))\b"
    r"|(?:what|all)\s+(?:i|we)(?:'m|\s+am|'re|\s+are)\s+(?:offering|paying|giving|asking|charging|proposing|bidding)\b"
    r"|what\s+(?:i|we)\s+(?:offer|charge|ask|need|want)\b"
    r"|what\s+it(?:'s|\s+is)\s+worth\b"
    r")"
    r"(?!\s+(?:of|at|from|in|on|down|they|he|she|you|i\s+(?:saw|heard|found|paid)|we\s+(?:saw|heard|found|paid)|last|yesterday)\b)",
    re.IGNORECASE,
)
#: Words after a figure that turn it down, or put it off. A limit is neither:
#: "I can't go any higher", "not a penny more".
_NO_MORE = r"(?!\s+(?:(?:any|much|a\s+\w+|one\s+\w+)\s+)?(?:more|higher|better|further|above|over|past|beyond|lower|less|below)\b)"
_DOUBTED_AFTER = re.compile(
    r"(?:^|[.,;:!?—–]|\s-)\s*(?:(?:and|but|well|honestly|oh|ugh|man|hey|so)[,\s]+)*(?:"
    r"(?:no|nope|nah|never)(?=\s*(?:$|[.,;!?—–]))|no\s+(?:way|chance|thanks|thank\s+you)\b"
    r"|not\s+(?:a\s+chance|today|yet|now|happening|going\s+to\s+happen|possible|doable|worth|gonna|for\s+(?:this|that|a|an|me|us))\b"
    r"|(?:(?:way|far|still|just|a\s+(?:bit|little))\s+)*too\s+(?:much|high|low|steep|rich|expensive|little|cheap)\b"
    r"|a\s+lot(?=\s*(?:$|[.,;!?—–]))|(?:really|seriously)\s*\?|forget\s+it\b|(?:ouch|yikes|whoa|wow|jeez|geez)\b"
    r"|you(?:'re|\s+are|\s+must\s+be|'ve\s+got\s+to\s+be)\s+(?:joking|kidding|crazy|dreaming)\b"
    r"|(?:i|we)(?:'d|\s+would)?\s+(?:need|have|got)\s+to\s+(?:think|ask|check|talk|see|sleep)\b"
    r"|let\s+me\s+(?:think|sleep|check|ask|talk|see)\b|(?:i|we)(?:'d|\s+would)\s+rather\s+not\b|(?:i|we)(?:'ll|\s+will)\s+pass\b"
    r"|(?:i|we)(?:'m|\s+am|'re|\s+are)\s+not\s+(?:there|sure|ready|comfortable|convinced|interested|happy|paying\s+that|doing\s+that)\b"
    r"|(?:i|we)\s+(?:doubt|wish|don't\s+know)\b|(?:hmm+|um+|uh+)\b"
    r"|(?:they|he|she|somebody|someone|my\s+\w+|the\s+\w+)\s+(?:paid|got|wants?|asked|offered|quoted|said)\s+(?:me\s+)?(?:that|it|this)\b"
    r"|[^.,;:!?—–]{0,30}?\b(?:would|'d|will|'ll)\s+(?:kill|murder|divorce|shoot)\s+me\b"
    r")"
    r"|(?:can't|cannot|can\s+not|won't|wouldn't|couldn't|don't|didn't|never|nobody|no\s+one)\s+(?:(?!to\b)\w+\s+){0,2}?"
    r"(?:do|pays?|paying|afford|have|go|spend|justify|take|accept|offer|give|manage|swing|make|stretch|agree)\b" + _NO_MORE
    + r"(?=(?:\s+(?:to|for|with|as\s+high\s+as))?\s+(?:that|it|this|so\s+much|the\s+(?:money|cash|funds))\b" + _NO_MORE
    + r"|\s*(?:$|[.,;!?—–]))",
    re.IGNORECASE,
)
#: Said on top of an offer, neither takes anything back.
_OR_NOTHING = re.compile(
    r"(?:[,;—–-]\s*)?(?:take\s+it\s+or\s+leave\s+it|or\s+(?:i|we)(?:'ll)?\s+walk(?:\s+away)?|or\s+(?:nothing|no\s+deal)"
    r"|not\s+a\s+(?:penny|cent|dollar)\s+more)\b",
    re.IGNORECASE,
)
#: The end of a question that offers its figure: "13,900, deal?"
_ASKS_FOR_THE_DEAL = re.compile(
    r"(?:^|[,;—–-])\s*(?:(?:do\s+we\s+have\s+a\s+|is\s+(?:that|it)\s+a\s+)?deal|ok|okay|what\s+do\s+you\s+say|how(?:'s|\s+about|\s+is)\s+that"
    r"|(?:can|could|would|will)\s+(?:you|we)\s+(?:do|take|accept)\s+(?:that|it)|(?:would|will|does|can)\s+(?:that|it)\s+work)"
    r"(?:\s+for\s+you)?\s*$",
    re.IGNORECASE,
)
#: The same of the speaker's own figure. Of the listener's, "14,600, is that fair?" may be asking just that.
_ASKS_IF_FAIR = re.compile(
    r"(?:^|[,;—–-])\s*(?:(?:is|does|would)\s+(?:that|it)\s+(?:sound\s+|be\s+)?(?:fair|good|okay|ok|right|doable)|sounds?\s+(?:good|fair|okay|ok|right))"
    r"(?:\s+(?:for|to)\s+you)?\s*$",
    re.IGNORECASE,
)
#: A question that asks for a yes to the figure just named.
_ASKS_FOR_YES = re.compile(
    r"\b(?:deal|okay|ok|fair|good|sounds?|works?|say|think|possible|doable|reasonable|acceptable|shake|agree|sign|settled"
    r"|yes\s+or\s+no|how\s+about\s+(?:it|that)|how's\s+that"
    r"|(?:do|take|accept|live\s+with|work\s+with|meet)\s+(?:it|that|this|me))\b",
    re.IGNORECASE,
)


def _goes_against(text: str, end: int, bare: bool) -> bool:
    """Whether what follows the figure that ends at ``end`` keeps it from closing a deal.

    A refusal or a doubt does whatever came before the figure. One that is
    ``bare``, said with no words of offer, is held to more: what is said of
    it has to leave it an offer, and a question after it has to ask for a yes.
    """
    if _DOUBTED_AFTER.search(text[end:end + _REACH]):
        return True
    if not bare:
        return False
    said = _said_of_figure(text, end)
    if said is not None and not _leaves_it_offered(said):
        return True
    return any(
        _is_question(sentence) and not _ASKS_FOR_YES.search(sentence) for sentence in _sentences_after(text, end)[1:]
    )


def _leaves_it_offered(said: str) -> bool:
    """Whether " is …", said of a figure, leaves it one the speaker offers."""
    limit = _LIMIT_AFTER.match(said)
    return bool(
        _KEEPS_THE_OFFER.match(said) or _COMMIT_AFTER.match(said)
        or (limit is not None and _AFTER_TAIL.match(said[limit.end():]))
    )


def read_offer(
    neg: Negotiation,
    text: str,
    position: float,
    last_offer: Optional[float] = None,
    also: Optional[float] = None,
    known: Collection[float] = (),
    comes_with: Sequence[str] = (),
) -> Optional[Offer]:
    """The figure the player is offering in ``text``, or None.

    ``position`` is the character's figure on the table. A figure counts as
    the player's when the words say so ("I'll give you", "how about", "is my
    best offer"), or when nothing marks it as someone else's and it is better
    for the player than ``position``. The character's own figure said back
    counts only with words of offer around it, so "fourteen two is still too
    high" is not an acceptance.

    A figure is someone else's when it is said of something else: a listing,
    the market, another seller, what somebody paid ("comps are 13,500 to
    14,200", "KBB says 13,800", "the one in Springfield is 13,650", "I've seen
    these for 13,500"). Citing a price is the commonest move in a negotiation
    and offers nothing; read as an offer, the top of the comparables would
    close the deal. For a player who is being paid the test is narrower: they
    say their figure of their own work ("the three pages are fifteen
    hundred"), so only the market's own words make a figure the market's.

    The offer returned says whether the line plainly put it forward
    (``Offer.clear``): in words of offer that are the speaker's own ("I'll
    give you", "would you take", "works for me"), or by saying the figure and
    little else ("14,200.", "Okay, 14,200 then", "14,200 and you fix the
    chip"). A figure that only comes up in a line ("this car is 13,800 all
    day", "14,300 was the price last week") is still returned, and is not
    clear: a deal cannot be undone and a ledger should not say "you offered"
    of a figure nobody offered, so the engine acts on a clear offer only and
    has the character ask about the rest.

    ``also`` is a second figure of the character's that stands on the table:
    the one that holds without the terms of its last offer. With a choice
    between two, naming one of them in a short line takes it.

    ``known`` are the figures both sides already know (the contract's fee,
    the current rent), with the scenario's name for each where it is a
    mapping. One of those, where it would be too far out to be a
    serious bid (past ``lowball``), is read as the fact being cited when it
    is only said in passing: "our contract is a five-page site for forty-
    eight hundred" asks for nothing, and "I pay 1,450 now" offers nothing.
    Said with words of offer, or on its own, it still counts.

    ``comes_with`` is what the character's own offer comes with ("with four
    new tires", "on an 18-month lease"): said of a figure, it asks for
    nothing the deal would not have in it. Anything else that is hung on the
    figure keeps it from being firm (``Offer.attached``).
    """
    if not text.strip():
        return None
    text = straighten(text)
    offered_with = known_words(tuple(comes_with))
    low, high = neg.check_range
    found = [_with_own_words(a, text, neg) for a in find_amounts(text, neg.scale)]
    amounts = [a for a in found if a.kind not in (OTHER, PERCENT)]
    if neg.unit == "percent":
        amounts = [a for a in found if a.kind == PERCENT]
    elif neg.percent_of is not None:
        # "How about 6 percent?": the figure that much above the base. A cut
        # in percent ("2 percent off") names no level and is left out.
        amounts = sorted(
            amounts + [
                percent_level(a, neg.percent_of, neg.round_to)
                for a in found
                if a.kind == PERCENT and not (a.relative and a.direction < 0)
                and not _ANOTHER_BEFORE.search(text[:a.start])
            ],
            key=lambda a: a.start,
        )
    amounts = _over_the_agreed(amounts, text, neg, (position, last_offer))

    marked: List[Tuple[Amount, float, str]] = []  # amount, value, reading
    # For each of them, whether it runs on from the one before ("13,500 to
    # 14,200"), whether it is what its sentence says ("Okay, 14,200 then"),
    # and whether the words of offer around it are the speaker's own.
    runs_on: List[bool] = []
    alone: List[bool] = []
    sure: List[bool] = []
    firmly: List[bool] = []
    # ...and whether it is a change the words do not say whose figure it moves.
    left_open: List[bool] = []
    concludes: List[bool] = []
    # ...and whether it is the price of one thing among several ("that's 300 for the copy").
    quotes: List[bool] = []
    # A line that brings up the market, or what the speaker saw somewhere,
    # may be saying its figure of that.
    of_others = bool(_MARKET_WORD.search(text) or _FOUND_OUT.search(text))
    # Where the last figure ended, and how it was read. A number that is no
    # figure here ("there's one down the road", "one for 13,500 and one for
    # 13,300") neither cuts the words off nor comes between two figures.
    figure_end = 0
    previous_reading = ""
    previous_own = False
    short = _short_line(text, amounts)
    for index, amount in enumerate(amounts):
        before = _clause_before(text, amount.start, figure_end)
        after = text[amount.end:amount.end + 60]
        tail = text[amount.end:]
        between = text[figure_end:amount.start]
        # "500 off", "another 200": a change, when it lands on a figure this
        # could be about. "They told me 13,600 over the phone" lands nowhere,
        # and names a price.
        moved: Optional[float] = None
        own_move = False
        whole = (
            # "An extra 1,500", from somebody offered 600 so far: the fee they want, and no change to the 600.
            amount.relative and amount.direction >= 0 and neg.sign > 0 and 0 <= position <= amount.value
            and not _MOVES_IT.search(before)
        )
        on_top = amount.relative and neg.sign > 0 and (
            bool(_ON_TOP_OF_THE_FIRST.match(after))
            or (whole and not _CHANGE_OF_ELSE.match(after) and bool(_ON_TOP_BEFORE.search(before) or _ON_TOP_AFTER.match(after) or ASKED_AS_COST.search(_CHANGE_WORD.sub("", before))))
        )
        # "I need 1,000 more", from somebody offered 600: 1,000 in all, or 1,600? The character asks.
        either = whole and not on_top and position > 0
        if amount.relative and not on_top and not either:
            towards = amount.direction
            if not towards:
                mine = neg.sign < 0 and bool(
                    _OWN_MOVE_BEFORE.search(_CHANGE_WORD.sub("", before)) or _OWN_MOVE_AFTER.match(after)
                )
                towards = -neg.sign if mine else neg.sign
            own_move = towards == -neg.sign
            if not own_move:
                moved = position + towards * amount.value
            elif last_offer is not None:
                moved = float(last_offer) + towards * amount.value
                if neg.better_for_player(position, moved):
                    # Past the figure on the table: nobody raises themselves over the asking price.
                    moved = None
            if moved is not None and not low <= moved <= high:
                moved = None
        change = moved is not None
        of_else = change and bool(_CHANGE_OF_ELSE.match(after))
        asks_you = change and bool(_ASKS_YOU.search(before))
        # "Another 300.", from somebody who has made an offer of their own:
        # take 300 off, or 300 more from me? And "can you do 500 more?",
        # which asks the listener for the speaker's own move.
        open_move = change and (
            (own_move and asks_you)
            or (
                not amount.direction and not own_move and neg.sign < 0 and last_offer is not None
                and not asks_you and not _FOR_A_DEAL_AFTER.match(after)
            )
        )
        if amount.percent is not None:
            unit = _PERCENT_UNIT.match(after)
            if unit is not None:
                after, tail = after[unit.end():], tail[unit.end():]
        if change:
            before = _CHANGE_WORD.sub("", before)
            skipped = _CHANGE_TAIL.match(after)
            if skipped is not None:
                after, tail = after[skipped.end():], tail[skipped.end():]
        cue = _OFFER_BEFORE.search(before)
        if on_top:
            before = _CHANGE_WORD.sub("", before)
            cue = cue or _OFFER_BEFORE.search(before)
            skipped = _ON_TOP_TAIL.match(after)
            if skipped is not None:
                after, tail = after[skipped.end():], tail[skipped.end():]
        level = amount.scaled(neg.scale).value if amount.small else amount.value
        better = change or neg.better_for_player(level, position)
        put = puts_forward(before, tail, paying=neg.sign < 0, of_others=of_others, small=amount.small)
        if put == FLOATED and not better:
            put = None
        joined = bool(marked) and bool(_RANGE_JOIN.match(between))
        # Whether the next figure carries a list on: "13,500, 13,900 and 14,200".
        listed_on = index + 1 < len(amounts) and bool(
            _RANGE_JOIN.match(text[amount.end:amounts[index + 1].start])
            or _LIST_COMMA.match(text[amount.end:amounts[index + 1].start])
        )
        # The speaker talking of themselves: "I'd pay in the 13,500 to 13,800 range".
        own = previous_own if joined else _own_words(before)
        # Cited by words that stand right before the figure, which words
        # after it do not undo.
        firm = False
        # Whether words of offer before the figure are plainly the speaker's,
        # and whether they are no more than the price of something ("that's 300").
        spoken = False
        quoted = False
        if _CAP_BEFORE.search(before):
            reading = "cap"
        elif _REFUSE_BEFORE.search(_WHY_NOT.sub(" ", before)):
            reading = "rejected"
        elif cue is not None and not _cue_negated(before, cue):
            # "Listings top out at 14,200", "your offer is 14,300?": words of
            # offer that can be said of anybody are the player's only when
            # the player is their subject.
            anybodys = not _OWN_CUE.match(cue.group(0)) and bool(_MARKET_CUE.match(cue.group(0)))
            theirs = anybodys and bool(
                _CITE_BEFORE.search(before[:cue.start()])
                or _CITE_BEFORE.search(before)
                or _MARKET_WORD.search(_PHRASE_BREAK.split(before[:cue.end()])[-1])
                or _said_of_others(before, paying=neg.player_wants == "lower")
            )
            # What somebody would pay somewhere else is no offer here: "at
            # that dealership I'd pay 14,200".
            elsewhere = bool(_PLACE_BEFORE.search(_PHRASE_BREAK.split(before[:cue.start()])[-1]))
            theirs = theirs or bool(_QUOTED_ELSEWHERE.search(before)) or (neg.sign < 0 and bool(_RAISED_BY_YOU.search(before)))
            reading = "cited" if theirs or elsewhere else "offer"
            spoken = not anybodys or own or bool(_VIEW_CUE.match(cue.group(0))) or put == OFFERED
            if _GET_CUE.match(cue.group(0)):
                spoken = bool(_ASKS_FOR_IT.search(before[:cue.start()]))
            elif _HOW_CUE.match(cue.group(0)) and not _HOW_IT_SOUNDS.match(after):
                reading, spoken = "" if reading == "offer" else reading, False
            if reading == "offer" and _PLACE_AFTER.match(after):
                reading, spoken = "cited", False
            elif reading == "offer" and _OTHERWISE_AFTER.match(after):
                reading, spoken = "", False
            if (
                reading == "offer" and _OPINION_CUE.match(cue.group(0))
                and _STATES_AFTER.match(after) and not _OFFER_AFTER.match(after)
            ):
                # "I think 14,300 was the price last week": a belief about a
                # figure, where "I think 13,800 is fair" offers one.
                reading, spoken = "", False
        elif cue is not None:
            reading = "rejected"
        elif put is not None and _NEGATION.search(_WHY_NOT.sub(" ", before[before.rfind(",") + 1:])):
            # "I can't shake on 14,200."
            reading = "rejected"
        elif put is not None and (
            _PLACE_BEFORE.search(_PHRASE_BREAK.split(before)[-1]) or _PLACE_AFTER.match(after) or _ELSEWHERE_AFTER.match(after)
        ):
            reading = "cited"
        elif put is not None and not _OTHERWISE_AFTER.match(after) and not (
            _STATES_AFTER.match(after) and not _OFFER_AFTER.match(after)
        ) and not _QUOTED_ELSEWHERE.search(before):
            reading, spoken = "offer", True
        elif _MY_SIDE_SAYS.search(before):
            # "My wife says 14,200 and not a dollar more": as far as the speaker goes.
            reading = "cap" if _NO_MORE_AFTER.match(after) else ""
        elif _CITE_BEFORE.search(before):
            reading, firm = "cited", True
        elif previous_reading and joined:
            reading = previous_reading
        elif previous_reading == "cited" and (
            _LIST_JOIN.match(between) or (_LIST_COMMA.match(between) and listed_on)
        ):
            reading = "cited"
        elif _said_of_others(before, paying=neg.player_wants == "lower"):
            # "Comps are 13,500 to 14,200", "KBB says 13,800": a figure said
            # of something else is that thing's, not the player's bid.
            reading = "cited"
        elif (
            neg.player_wants == "higher" and (_QUOTES_BEFORE.search(before) or ASKED_AS_COST.search(before))
            and not _ELSEWHERE_AFTER.match(after)
        ):
            told_sum = bool(_SUM_TOLD_OF_AFTER.match(after))
            reading, spoken, quoted = "" if told_sum else "offer", not told_sum, not told_sum
        elif (
            not of_others and _COMMITS_BEFORE.search(before)
            and not _ELSEWHERE_AFTER.match(after) and not _OTHERWISE_AFTER.match(after)
        ):
            reading, spoken = "offer", True
        else:
            reading = ""
        if reading == "" and marked and previous_reading in ("", "offer", "cap") and corrects(between):
            # "I'll give you 14,200, no wait, 13,500": the second figure is
            # what the first was, and the first is taken back.
            reading, spoken, quoted, own = previous_reading, sure[-1], quotes[-1], previous_own
            marked[-1] = (marked[-1][0], marked[-1][1], "rejected")
        if reading in ("", "offer") and (
            _RHETORICAL_BEFORE.search(before) or (_RHETORICAL_PAYING if neg.sign < 0 else _RHETORICAL_WORKING).search(before)
        ):
            # "Why would I pay 14,200?": said to turn the figure down.
            reading, spoken, quoted = "rejected", False, False
        elif reading in ("", "offer") and _WISHED_BEFORE.search(before):
            # "I wish I could pay 14,200."
            reading, spoken, quoted = "rejected", False, False
        if reading == "offer" and _ASKS_WHAT_I_SAID.search(before):
            reading, spoken = "", False
        told = bool(_TOLD_BEFORE.search(before) or _NO_LONGER_AFTER.match(after))
        # "With tax that's what, 15,400?", "so it's 14,200, right?": asked
        # about a price, as often as offered.
        asked_price = bool(_ASKS_PRICE_BEFORE.search(before)) and _ends_in_question(text, amount.end)
        mine = neg.sign < 0 and bool(_FOR_MINE_AFTER.match(after))
        if mine and reading in ("offer", "cap"):
            reading, spoken = "", False
        if _is_rate(neg, before, after) and reading in ("", "offer", "cap"):
            # "I charge 500 a page", "my rate is 250 an hour": not the sum.
            reading, spoken = "cited", False
        elif reading in ("", "offer", "cap") and (_PART_AFTER.match(after) or _PART_BEFORE.search(before)):
            # "500 up front and the rest on delivery": a part of the sum.
            reading, spoken, quoted, firm = "cited", False, False, True
        if change and not own_move and reading in ("", "cited") and _ASKS_CHANGE.search(before):
            # "Come down 500": asked of the listener, whatever the verb is
            # elsewhere said of ("they come down 500 for anybody").
            reading, spoken = "offer", True
        elif reading == "rejected":
            pass
        elif (
            change and (own_move or not amount.direction) and reading == ""
            and _NEGATION.search(_PHRASE_BREAK.split(before)[-1])
        ):
            # "I won't add 500", "I'm not adding another 500": a move the
            # speaker says they are not making.
            reading = "rejected"
        elif (
            change and own_move and reading in ("", "cited") and not firm
            and (_moves_own(before) or _OWN_MOVE_AFTER.match(after)) and not _OTHERWISE_AFTER.match(after)
        ):
            # "I can come up 500", "I'll add 300", "another 200 from me": the
            # speaker's own offer, moved.
            reading, spoken = "offer", True
        elif change and of_else and (reading == "" or quoted):
            # "It's 500 over my budget", "that's 400 more than we agreed".
            reading, spoken, quoted = "cited", False, False
        said_of = _said_of_figure(text, amount.end)
        own_after = bool(
            _OWN_AFTER.match(after) or _OWN_AFTER.match(_past_tags(after)) or (said_of and _OWN_AFTER.match(said_of))
            or (_HAVE_BEFORE.search(before) and _HAVE_AFTER.match(after))
            or (neg.sign > 0 and COSTS_AFTER.match(after))
        ) and not mine
        weak, weakly = None, after
        for weakly in () if own_after else (_past_tags(after), after):
            weak = _WEAK_AFTER.match(weakly)
            if weak is not None:
                break
        if reading == "" and (
            own_after or _deal_on_their_yes(before, tail) is not None
            or (_AUX_LEAD.match(before) and not amount.relative and (_WORKS_ASKED.match(tail) or (better and asks_of_figure(tail))))
        ):
            reading, spoken = "offer", True
        elif reading == "" and weak is not None:
            rest = weakly[weak.end():]
            if not own and _ELSEWHERE_AFTER.match(rest):
                # "14,200 today at CarMax", "14,200 cash is what my neighbor paid".
                reading = "cited"
            elif _AFTER_TAIL.match(rest) and not _OTHERWISE_AFTER.match(rest) and (
                _LEADS.match(_JOINED_ON.split(before)[-1]) or _CONCLUDES.search(before) or _AUX_LEAD.match(before)
            ):
                # "14,200 out the door.", "Honestly, 14,200 is fair." The
                # character's own price said back is another matter: only
                # words that agree take it, and never in a question.
                bid = amount.relative or neg.better_for_player(level, position)
                if bid or (_AGREES_AFTER.match(weakly) and not _ends_in_question(text, amount.end)):
                    reading, spoken = "offer", True
        elif reading == "cited" and _ADOPT_AFTER.match(after):
            # "...and that's what I'll pay": cited, then taken as their own.
            reading, spoken = "offer", True
        elif reading == "cited" and own_after and not firm:
            reading, spoken = "offer", True
        if reading in ("", "offer") and _REJECT_AFTER.match(after):
            reading = "rejected"
        elif reading == "" and said_of is not None and not own_after:
            # "13,900 with four new tires is too much", "13,900, that's what
            # my neighbor paid".
            if _REJECT_AFTER.match(said_of):
                reading = "rejected"
            elif _ELSEWHERE_AFTER.match(said_of):
                reading = "cited"

        value: Optional[float] = None
        how = "stated"
        if moved is not None:
            value, how = moved, "relative"
        elif amount.relative:
            # Too big to be a change: "I'd drop 14,000 on it" names a price.
            # A sum that is neither ("I can go 500 more", with no offer made
            # to add it to) is no figure at all.
            if low <= amount.value <= high and (on_top or (position and amount.value >= 0.5 * abs(position))):
                value = amount.value
        elif amount.small:
            # "14", "thirteen and a half": a price only when the words or the
            # brevity of the line say so.
            scaled = amount.scaled(neg.scale)
            if scaled.short and (reading in ("offer", "cap") or short) and low <= scaled.value <= high:
                value = scaled.value
        elif low <= amount.value <= high:
            value = amount.value
        is_known = value is not None and how == "stated" and any(same(value, k) for k in known)
        if is_known and neg.lowball is not None and neg.better_for_player(value, neg.lowball):
            # In a short line it is still an offer when it stands alone or the
            # speaker says it of themselves ("I'll do the lot for 4,800"); said
            # of something else ("the original quote was 4,800"), or as what
            # is the case now ("I currently pay 1,450"), it is not.
            bare = not _LEAD_IN.sub("", _PHRASE_BREAK.split(before)[-1], count=1).strip()
            if reading == "" and (not short or not (bare or own) or _HABIT_BEFORE.search(before)):
                reading = "cited"
            elif reading == "offer" and cue is not None and _STATES_HABIT.match(cue.group(0)):
                reading = "cited"
            elif reading in ("", "offer") and (
                (cue is None and (quoted or _HABIT_AFTER.match(after)))
                or (isinstance(known, Mapping) and any(same(value, k) and _said_of_the_fact(name, before, after) for k, name in known.items()))
            ):
                # "The price is 4,800 in the contract", "I'm charging 4,800 for five pages".
                reading, spoken = "cited", False
        if reading in ("", "offer") and neg.unit in _OWN_PERIOD and (
            _HABIT_AFTER.match(after) or (cue is not None and _STATES_HABIT.match(cue.group(0)) and _AS_IT_IS_AFTER.match(after))
        ):
            # "1,500 is what I'm paying", "I pay 1,500 now", of a rent.
            reading, spoken = "cited", False
        if is_known and reading == "" and not own:
            # A figure both sides know, with words that say it is the fact
            # being cited: "14,200 is the top of the market", "inside the
            # 13,500 to 14,200 range", "still over 14,200".
            ranged = bool(_RANGE_AFTER.match(after)) or (
                index + 1 < len(amounts)
                and bool(_RANGE_JOIN.match(text[amount.end:amounts[index + 1].start]))
                and bool(_RANGE_AFTER.match(text[amounts[index + 1].end:amounts[index + 1].end + 30]))
            )
            against = bool(_SET_AGAINST.search(before)) and not _NEGATION.search(
                _PHRASE_BREAK.split(before)[-1]
            )
            if ranged or against or _CITE_AFTER.match(after):
                reading = "cited"
        if reading == "" and not own and how == "stated" and _ELSEWHERE_AFTER.match(after):
            reading = "cited"
        if value is not None and low <= value <= high:
            runs_on.append(joined)
            # The figure and little else: "14,200.", "Okay, 14,200 then",
            # "14,200 and you fix the chip". Not "14,300 was the price last
            # week", and not in a line that is also about the market.
            concluded = bool(
                _CONCLUDES.search(before) or _SUM_OF_RATE.search(text[max(0, amount.start - 90):amount.start])
            )
            concludes.append(concluded)
            alone.append(
                not mine and _little_after(tail, offered_with) and not _DOUBTED_AFTER.search(tail[:_REACH])
                and (concluded or (not of_others and bool(_LEADS.match(before) or _LEADS_ROUGHLY.match(before))))
            )
            if joined and previous_reading == "offer" and reading == "offer":
                # "I'd pay in the 13,500 to 13,800 range": the second is said as the first was.
                spoken = spoken or sure[-1]
            sure.append(reading == "cap" or (reading == "offer" and spoken))
            # The speaker's own verb of offer ("I'll give you", "would you
            # take"): theirs whatever else the line mentions.
            firmly.append(reading == "cap" or (reading == "offer" and spoken and cue is not None))
            # An offer told of is left open too, unless it is the one that
            # already stands: "I said 13,000" says it again.
            left_open.append(
                open_move or asked_price or either or mine
                or (neg.sign > 0 and bool(_PART_OF_WORK_AFTER.match(after) or _PART_OF_WORK_BEFORE.search(before)))
                or (amount.small and amount.value <= 12 and bool(_MAYBE_AN_HOUR.search(before) or _AUX_LEAD.match(before)))
                # "How about 5?": five thousand, or five o'clock? "I'll give you 5" is money.
                or (amount.small and amount.value < 10 and not _PAYS_THAT.search(before))
                or (told and not (last_offer is not None and same(value, float(last_offer))))
            )
            quotes.append(quoted)
            # A change is an offer unless the words say whose it is, or turn it down.
            told_of = reading in ("cited", "rejected")
            marked.append((amount, value, reading if (how == "stated" or told_of) else "offer"))
            figure_end = amount.end
            previous_reading = reading
            previous_own = own
    # "Thirteen-five to fourteen-two, that's what they sell for": what the
    # second figure of a pair turns out to be, the first is too.
    for i in range(len(marked) - 1, 0, -1):
        if marked[i][2] == "cited" and runs_on[i] and marked[i - 1][2] == "":
            marked[i - 1] = (marked[i - 1][0], marked[i - 1][1], "cited")

    chosen: Optional[Tuple[Amount, float, str]] = None
    # Whether the figure chosen is the character's own, said back with a yes.
    said_back = False
    # A ceiling above the asking price ("I can't go over 16,000") is a budget,
    # not a bid: it offers nothing the character has not already offered. One
    # that is the asking price itself says how far they go, and is asked about.
    explicit = [
        m for m in marked
        if m[2] == "offer" or (
            m[2] == "cap" and (neg.better_for_player(m[1], position) or same(m[1], position))
        )
    ]
    if explicit:
        chosen = explicit[-1]
        priced = next(i for i, m in enumerate(marked) if m is chosen)
        items = [
            m for i, m in enumerate(marked)
            if m[2] in ("", "offer") and not runs_on[i]
            and _ITEM_AFTER.match(text[m[0].end:m[0].end + 40])
        ]
        if quotes[priced] or (neg.player_wants == "higher" and len(items) >= 2):
            # "That's 300 for the copy and 1,200 for the build, so 1,500
            # total": the sum the items come to is the ask, not an item.
            total = [
                m for i, m in enumerate(marked)
                if i > priced and m[2] == "" and concludes[i] and alone[i]
                and neg.better_for_player(m[1], position)
            ]
            if total:
                chosen = total[-1]
            else:
                # "That's 500 for the pricing page, 500 for the case studies
                # and 500 for the careers page": no one of them is the ask.
                # It is what they come to, and the line never said that
                # figure: the character asks.
                summed = _round(sum(m[1] for m in items), 0.01)
                if len(items) >= 2 and low <= summed <= high:
                    return Offer(
                        value=summed, text=format_amount(summed, neg.unit), how="stated",
                        clear=False, firm=False,
                    )
    else:
        # Unmarked figures: the player's own only when better for them than
        # what is on the table. The character's price said back is a quote.
        unmarked = [
            m for m in marked
            if m[2] == "" and neg.better_for_player(m[1], position)
        ]
        if unmarked:
            chosen = unmarked[-1]
        else:
            # "Okay, 13,900 then.": the figure on the table, said back with a
            # yes and nothing against it, takes it, and so does "13,900,
            # deal?". So does one of two standing figures, named on its own.
            # Not "okay, so it was 13,900 yesterday": the figure has to be
            # what the line says. And not "what does 13,900 include", which
            # speech writes with no question mark.
            standing = [position] if also is None else [position, also]
            says_yes_to_it = _says_yes_briefly(text)
            taken = [] if _may_be_asking(text) else [
                m for i, m in enumerate(marked)
                if m[2] == "" and any(same(m[1], s) for s in standing)
                and (
                    (alone[i] and (says_yes_to_it or _ASKS_FOR_THE_DEAL.search(text[m[0].end:].strip(" ?!."))))
                    or (also is not None and _names_only(text, m[0], offered_with))
                    # "13,900 and I'm in", "13,900, final offer", "13,900. I'll sign right now."
                    or (
                        _LEADS.match(split_sentences(text[:m[0].start] + "#")[-1][:-1].lstrip(" .!?"))
                        and (
                            closes_on_it(text[:m[0].start], text[m[0].end:], offered_with)
                            # "13,900 and you fix the brakes": a yes to it, and to more. The character asks.
                            or takes_with_more(text[:m[0].start], text[m[0].end:])
                        )
                    )
                )
            ]
            if taken:
                chosen = taken[-1]
                said_back = True
    if chosen is not None:
        amount, value, reading = chosen
        relative = amount.relative and not same(value, amount.value)
        how = "cap" if reading == "cap" else ("relative" if relative else "stated")
        if amount.percent is not None and how == "stated":
            how = "percent"
        elif amount.total is not None:
            how = "total"
        # Plainly put forward: in the speaker's own words of offer, or as
        # the one thing the line says. Anything else is a figure that came
        # up, which the engine does not act on as an offer.
        at = next(i for i, m in enumerate(marked) if m is chosen)
        clear = sure[at] or alone[at] or said_back
        # Another figure in the line that could as well be the player's
        # ("that's 300 for the copy and 1,200 for the build") leaves it open
        # which one is meant, unless this one is the sum they come to.
        rival = any(
            m[2] == "" and neg.better_for_player(m[1], position) and not same(m[1], value)
            and not (runs_on[i] and i == at + 1) and not (runs_on[at] and i == at - 1)
            for i, m in enumerate(marked) if i != at
        )
        if rival and not concludes[at] and not firmly[at]:
            clear = False
        if left_open[at] or how == "total":
            # What a total adds is worked out here, and never said: the character asks.
            clear = False
        ranged = runs_on[at] or (at + 1 < len(runs_on) and runs_on[at + 1])
        committed, qualified, attached = _commitment(
            neg, text, amounts, amount, how=how, alone=alone[at], said_back=said_back, ranged=ranged, known=offered_with,
        )
        return Offer(
            value=_round(value, 0.01), text=amount.text, how=how, clear=clear,
            firm=clear and committed, qualified=qualified, attached=attached,
        )

    if last_offer is not None and _SPLIT_DIFFERENCE.search(text):
        middle = _round((float(last_offer) + float(position)) / 2.0, neg.round_to)
        if low <= middle <= high:
            # A figure worked out, and never said: the character asks before it closes on it.
            return Offer(value=middle, text="split the difference", how="split", firm=False)
    return None


_SENTENCE_SPLIT = re.compile(r"(?<=[.!?;])\s+|\s+[—–]\s+")
_HARMLESS_NO = re.compile(r"\b(?:no\s+problem|no\s+worries|not\s+a\s+problem|why\s+not|no\s+more\s+haggling)\b")

# ---------------------------------------------------------------------------
# A yes
# ---------------------------------------------------------------------------
#
# A yes heard where none was said ends the conversation; a yes that was missed
# costs the player one more line. So a yes is never found by looking for a
# phrase somewhere in a line ("I agree, she's a beauty", "I'll take it for a
# test drive", "that's a great deal of money"). A sentence is a yes only when
# it is made of nothing but the words below, and a line is one only when
# nothing else in it takes the yes back.
#
# Two kinds are told apart:
#
#   - words that name the deal ("Deal.", "I'll take it.", "You've got a
#     deal."): an acceptance wherever they are said;
#   - a plain yes ("Sure.", "That works for me.", "Sounds good."): a yes to
#     whatever was last asked. It closes a deal only when the character has
#     just asked for one, or stands at the player's own figure
#     (``says_yes``); otherwise the character asks.

_ADDRESS = (
    r"(?:sir|ma'?am|madam|man|buddy|pal|my\s+friend|friend|boss|mate|dude|bro|chief|miss|mister|folks|guys)"
)
_THANKS = (
    r"(?:thanks(?:\s+(?:a\s+lot|so\s+much|very\s+much|again))?"
    r"|thank\s+you(?:\s+(?:so\s+much|very\s+much|again))?"
    r"|much\s+appreciated|appreciate\s+it|i\s+appreciate\s+(?:it|that)|cheers)"
)
# Words a yes can open or close with, which say nothing themselves.
_YES_FILLER = (
    r"(?:well|so|then|and|oh|ah|look|listen|hey|you\s+know\s+what|honestly|frankly|now|please|" + _ADDRESS + r")"
)
_PLAIN_YES = (
    r"(?:"
    r"yes|yeah|yep|yup|yea|ya|aye|uh\s+huh|mm\s+hmm|mhm|si|oui|ja"
    r"|ok|okay|okey|okie|kay"
    r"|sure(?:\s+thing)?|of\s+course|certainly|absolutely|definitely|totally|indeed|for\s+sure|affirmative"
    r"|correct|exactly|precisely|that'?s\s+right|that\s+is\s+right|right|you\s+got\s+it|you\s+bet|by\s+all\s+means"
    r"|fine|alright|all\s+right|very\s+well|good|great|perfect|wonderful|excellent|fantastic|brilliant|awesome"
    r"|lovely|cool|nice|super|sweet|terrific|amazing|beautiful|done"
    r"|sounds\s+(?:good|great|fair|right|fine|perfect|reasonable|okay|ok|alright|like\s+a\s+plan)(?:\s+to\s+me)?"
    r"|(?:that|it|this)\s+(?:works|will\s+work|would\s+work|should\s+work|does\s+work)(?:\s+for\s+(?:me|us))?"
    r"|(?:that|it)'?(?:ll|d)\s+work(?:\s+for\s+(?:me|us))?"
    r"|works(?:\s+for\s+(?:me|us))?"
    r"|(?:that|it|this)(?:'?s|\s+is|\s+sounds|\s+seems|\s+looks)\s+"
    r"(?:fine|fair|good|great|perfect|reasonable|okay|ok|all\s+right|alright|acceptable|doable|agreeable)"
    r"(?:\s+(?:to|by|with|for)\s+me)?"
    r"|fair\s+enough|fair|good\s+enough"
    r"|(?:fine|okay|ok|good|alright|all\s+right)\s+(?:by|with)\s+me"
    r"|i(?:'?m|\s+am)\s+(?:good|fine|okay|ok|happy|comfortable|cool|all\s+right|alright)\s+with\s+(?:that|it|this)"
    r"|happy\s+with\s+(?:that|it)"
    r"|let'?s\s+do\s+(?:it|that|this)|let'?s\s+go(?:\s+with\s+(?:that|it))?|let'?s\s+(?:go\s+ahead|proceed|move\s+forward)"
    r"|i\s+agree|agreed|we\s+agree|we(?:'?re|\s+are)\s+agreed|i(?:'?m|\s+am)\s+in|count\s+me\s+in"
    r"|you(?:'?re|\s+are)\s+on"
    r"|i\s+can\s+(?:do|live\s+with|accept|agree\s+to|work\s+with|manage|swing)\s+(?:that|it|this)"
    r"|(?:i|we)\s+could\s+(?:do|live\s+with|accept|work\s+with)\s+(?:that|it)"
    r"|(?:i'?ll|i\s+will|we'll|we\s+will)\s+do\s+(?:that|it)"
    r"|no\s+problem|no\s+worries|not\s+a\s+problem|why\s+not"
    r")"
)
_TAKES_DEAL = (
    r"(?:"
    r"done\s+deal|deal"
    r"|(?:then\s+)?(?:it|that)(?:'?s|\s+is)\s+a\s+(?:done\s+)?deal"
    r"|(?:we\s+have|we'?ve\s+got|we\s+got|you\s+have|you'?ve\s+got|you\s+got)\s+(?:yourself\s+|ourselves\s+)?a\s+deal"
    r"|consider\s+it\s+a\s+deal|we\s+have\s+an\s+agreement|we'?ve\s+got\s+an\s+agreement"
    r"|sold"
    r"|(?:i'?ll|i\s+will|we'll|we\s+will)\s+take\s+"
    r"(?:it|that|this|the\s+deal|your\s+offer|the\s+offer|that\s+deal|that\s+offer|that\s+price|this\s+price|your\s+price)"
    r"|i\s+accept(?:\s+(?:it|that|this|the\s+deal|your\s+offer|the\s+offer|that\s+offer|your\s+price"
    r"|your\s+terms|those\s+terms|the\s+terms))?"
    r"|accepted|(?:i'?ll|i\s+will)\s+accept\s+(?:it|that|your\s+offer|the\s+offer)"
    r"|let'?s\s+(?:shake\s+on\s+it|sign|write\s+it\s+up|do\s+the\s+paperwork|draw\s+up\s+the\s+paperwork"
    r"|make\s+it\s+official|call\s+it\s+a\s+deal|close\s+the\s+deal)"
    r"|shake\s+on\s+it|write\s+it\s+up|where\s+do\s+i\s+sign"
    r")"
)
# What says yes to "is that your offer?" and to nothing else.
_SAYS_SO = (
    r"(?:"
    r"(?:that|it)(?:'?s|\s+is)\s+(?:my|the|our)\s+(?:offer|ask|number|price|figure|bid|quote|counter)"
    r"(?:\s+for\s+(?:the|this|that|your)\s+[a-z]+)?(?:\s+(?:today|right\s+now|then))?"
    r"|i\s+am|i\s+sure\s+am|we\s+are|that'?s\s+it|that\s+is\s+it|it\s+is|you\s+heard\s+(?:me|right)"
    r"|that'?s\s+what\s+i(?:\s+said|\s+meant|\s+mean|'?m\s+offering|\s+am\s+offering|'?m\s+asking|\s+am\s+asking)"
    r"|i(?:'?m|\s+am)\s+(?:offering|asking\s+for|asking)\s+(?:that|it)|i\s+mean(?:t)?\s+it"
    r")"
)


def _only(*parts: str) -> "re.Pattern[str]":
    """A sentence made of nothing but ``parts``, each any number of times."""
    one = "|".join(parts)
    return re.compile(rf"^(?:{one})(?:\s+(?:{one}))*$")


_WORDS_OF_YES = _only(_TAKES_DEAL, _SAYS_SO, _PLAIN_YES, _THANKS, _YES_FILLER)
# The same sentence without each kind: one it cannot be made of without them has them.
_WITHOUT = {
    "takes": _only(_SAYS_SO, _PLAIN_YES, _THANKS, _YES_FILLER),
    "yes": _only(_SAYS_SO, _THANKS, _YES_FILLER),
    "so": _only(_THANKS, _YES_FILLER),
}
# A yes said to mean no.
_MOCKING = re.compile(r"^(?:oh\s+)?(?:yeah|yea|ya)\s+right$|^oh\s+(?:sure|right)$")
# What takes a yes back, said anywhere in the line: a condition, second
# thoughts, a wish for time.
_YES_TAKEN_BACK = re.compile(
    r"\b(?:if|unless|only|provided|providing|as\s+long\s+as|assuming|on\s+(?:the|one)\s+condition|but|except"
    r"|however|though|although|actually|wait|hold\s+on|hang\s+on|hmm+|maybe|perhaps|possibly|probably|might"
    r"|depends|depending|on\s+second\s+thought|second\s+thoughts|scratch\s+that|never\s+mind|nevermind"
    r"|kidding|joking|i\s+wish|as\s+if|in\s+your\s+dreams|whatever|almost|nearly|i\s+guess|i\s+suppose"
    r"|think\s+(?:about|it\s+over|so)|sleep\s+on|get\s+back\s+to|talk\s+(?:to|with)\s+my|check\s+with|ask\s+my"
    r"|discuss|nope|nah|forget\s+(?:it|that|about\s+(?:it|that))|let\s+me\s+(?:think|sleep|check|ask|talk)"
    r"|let\s+me\s+see(?=\s*(?:$|[.,;!?]))|changed?\s+(?:my|our)\s+minds?"
    r"|too\s+(?:much|high|low|steep|rich|expensive|little|cheap)|said\s+(?:nobody|no\s+one)"
    r"|(?:yeah|yea|ya)[\s,]+right(?!\s+(?:now|away)))\b"
)
#: The ones among them that leave nothing of it.
_SECOND_THOUGHTS = re.compile(
    r"\b(?:actually|wait|hold\s+on|hang\s+on|hmm+|maybe|perhaps|possibly|probably|might|on\s+second\s+thought|second\s+thoughts"
    r"|scratch\s+that|never\s+mind|nevermind|kidding|joking|i\s+wish|as\s+if|in\s+your\s+dreams|whatever|almost|nearly|i\s+guess"
    r"|i\s+suppose|think\s+(?:about|it\s+over|so)|sleep\s+on|nope|nah|forget\s+(?:it|that|about)|let\s+me\s+(?:think|sleep|check|ask|talk|see)"
    r"|changed?\s+(?:my|our)\s+minds?|too\s+(?:much|high|low|steep|rich|expensive|little|cheap)|said\s+(?:nobody|no\s+one))\b"
)
#: A question that makes a joke of the yes before it: "Deal. Is that what you want to hear?"
_ASKED_IN_JEST = re.compile(
    r"\bwant(?:ed)?\s+(?:me\s+)?to\s+(?:hear|say)\b|\b(?:are\s+you|you(?:'?re|\s+are))\s+(?:serious|kidding|joking|crazy)\b"
    r"|^\s*(?:really|seriously)\W*$"
)
# A capitalised word that is nobody's name: never read as "Okay, Ray".
_NOT_A_NAME = frozenset(
    "whatever never not no nope nah maybe later bye goodbye goodnight wait but however actually sorry hmm "
    "almost sometime someday tomorrow eventually probably possibly perhaps unfortunately unless if though "
    "although except still yet kidding joking psych sike nevermind forget nothing none neither nobody "
    "nonsense seriously really oh ah uh um er well so okay ok yes yeah yep sure fine right good great deal "
    "sold thanks thank please".split()
)
_NAME_AFTER = re.compile(
    r"(?:,\s*|\s+)(?:(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+)?([A-Z][A-Za-z'-]*)(?:\s+[A-Z][A-Za-z'-]*)?\s*[.!]*\s*$"
)
_NAME_BEFORE = re.compile(r"^\s*(?:(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+)?([A-Z][A-Za-z'-]*)(?:\s+[A-Z][A-Za-z'-]*)?\s*,\s*")
#: A yes runs to a few words; a longer sentence is saying something else.
_YES_WORDS = 14


def _bare_words(sentence: str) -> str:
    """A sentence as its words alone: lower-cased, unaccented, apostrophes kept."""
    return " ".join(re.sub(r"[^a-z0-9' ]+", " ", fold(sentence)).split())


#: "Good deal." is what people say to good news, and to a price as well: a yes
#: that names no deal. "Great, deal!" does, and has a comma in it.
_PLEASANTRY = re.compile(
    r"\b((?:real(?:ly)?|very|pretty|such\s+a|an?)\s+)?(good|great|sweet|nice|fair|solid|cool|decent|amazing|awesome|excellent|fantastic"
    r"|perfect|wonderful|terrific|beautiful|lovely|super|brilliant)\s+deal\b",
    re.IGNORECASE,
)


def _kinds_of(words: str) -> Optional[frozenset]:
    """Which kinds of yes ``words`` holds, when it holds nothing but words of yes."""
    if not words or len(words.split()) > _YES_WORDS or _MOCKING.match(words):
        return None
    if _WORDS_OF_YES.match(words) is None:
        return None
    return frozenset(kind for kind, without in _WITHOUT.items() if without.match(words) is None)


def _yes_kinds(sentence: str) -> Optional[frozenset]:
    """The same, with the listener's name taken off either end ("Great, thanks Marcus")."""
    sentence = _PLEASANTRY.sub(r"\2", sentence)
    kinds = _kinds_of(_bare_words(sentence))
    if kinds is not None:
        return kinds
    for pattern in (_NAME_AFTER, _NAME_BEFORE):
        match = pattern.search(sentence)
        if match is None or match.group(1).lower() in _NOT_A_NAME:
            continue
        rest = sentence[:match.start()] if pattern is _NAME_AFTER else sentence[match.end():]
        if not rest.strip():
            continue
        kinds = _kinds_of(_bare_words(rest))
        if kinds is not None:
            return kinds
    return None


def _sentences(text: str) -> List[str]:
    return [part.strip() for part in _SENTENCE_SPLIT.split(straighten(text)) if part.strip()]


def _taken_back(sentence: str) -> bool:
    folded = fold(sentence)
    return bool(
        _NEGATION.search(_HARMLESS_NO.sub(" ", folded)) or _YES_TAKEN_BACK.search(folded)
    )


def _pure_yes(text: str, wanted: Sequence[str]) -> bool:
    """Whether ``text`` is nothing but words of yes, with one of the ``wanted`` kinds among them."""
    found = False
    sentences = _sentences(text)
    for sentence in sentences:
        if _is_question(sentence):
            return False
        kinds = _yes_kinds(sentence)
        if kinds is None:
            return False
        found = found or any(kind in kinds for kind in wanted)
    return found and bool(sentences)


def player_accepts(text: str, comes_with: Sequence[str] = ()) -> bool:
    """Whether the player's line takes the deal in so many words.

    A sentence that is nothing but words that name the deal: "Deal.", "Okay,
    I'll take it.", "You've got a deal, Ray." Judged a sentence at a time, so
    "Deal." after "13,900 with the tires." is a yes, and so is "I'll take it.
    When can I pick it up?". Never a phrase inside a sentence about something
    else ("I'll take it for a test drive", "that's a great deal of money"),
    and never with a no, a condition, second thoughts or something more
    asked for anywhere in the line ("It's a deal if you add the tires",
    "Deal. Actually, wait.", "I'll take it. And the mats."). What the
    character's own offer comes with (``comes_with``) is nothing more.
    """
    accepted = False
    known = known_words(tuple(comes_with))
    for sentence in _sentences(text):
        if asks_for_more(sentence, known, after=accepted):
            return False
        if _is_question(sentence):
            # "Where do I sign?" is no question about the deal.
            kinds = _yes_kinds(sentence.rstrip(" ?"))
            if kinds is not None and "takes" in kinds and "where do i sign" in _bare_words(sentence):
                accepted = True
            if _ASKED_IN_JEST.search(fold(sentence)):
                return False
            continue
        if _taken_back(sentence):
            return False
        kinds = _yes_kinds(sentence)
        if kinds is not None and "takes" in kinds:
            accepted = True
    return accepted


#: Where a yes stops and what it is hung on starts.
_YES_ENDS = re.compile(
    r"[,;:—–-]\s|\b(?:if|unless|once|when|as\s+(?:soon|long)\s+as|so\s+long\s+as|provided|providing|assuming|subject\s+to|pending"
    r"|with(?:out)?|and|plus|including|after|before|but\s+(?:only|you|i\s+(?:want|need)))\b",
    re.IGNORECASE,
)


def accepts_with_more(text: str, comes_with: Sequence[str] = ()) -> bool:
    """Whether the player's line takes the deal and asks for something more with it.

    "Deal, if you throw in the mats", "I'll take it. And the mats.": no deal,
    and a yes to the figure all the same. The character asks whether it
    stands without the rest. Not a yes taken back ("Deal. Actually, no.").
    """
    known = known_words(tuple(comes_with))
    takes = more = False
    for sentence in _sentences(text):
        folded = fold(sentence)
        if _NEGATION.search(_HARMLESS_NO.sub(" ", folded)) or _SECOND_THOUGHTS.search(folded):
            return False
        ends = _YES_ENDS.search(sentence)
        said = sentence if ends is None else sentence[:ends.start()]
        kinds = None if _is_question(sentence) else _yes_kinds(said) if said.strip() else None
        if kinds is not None and "takes" in kinds:
            takes = True
            more = more or (ends is not None and not adds_nothing(sentence[ends.start():], known))
        else:
            more = more or asks_for_more(sentence, known, after=takes)
    return takes and more


def says_yes(text: str) -> bool:
    """Whether the player's line is a yes and nothing else.

    "Sure.", "That works for me.", "Sounds good, thanks.", "Okay, deal." A
    yes to whatever was last asked: on its own it closes nothing. "Yes, but",
    "sure, if", "yeah, maybe", "yeah, right", a question, and a line that goes
    on to say anything else ("Sure, let's take it for a drive") are not one.
    """
    return _pure_yes(text, ("yes", "takes")) and not any(_taken_back(s) for s in _sentences(text))


def confirms(text: str) -> bool:
    """Whether the player's line answers "is that your offer?" with a yes.

    A yes and nothing else, or the words that say so: "Yes.", "Yeah, that's
    my offer", "Correct", "I am". Not "Right, that's what the website said",
    "Right now I'm just looking" or "It is a nice car": a line that only
    opens like a yes is about something else.
    """
    return _pure_yes(text, ("yes", "takes", "so")) and not any(_taken_back(s) for s in _sentences(text))


def nothing_else(text: str) -> bool:
    """Whether the line answers "with nothing else attached?" with a yes.

    "Nothing else.", "No, that's it.", "Yes, for all of it.", "Okay, forget
    the brakes.": said to that question they take the figure as it is, a
    "no" at their head included. Anything beside them and a plain yes leaves
    the line open.
    """
    alone = False
    for sentence in _sentences(text):
        if _is_question(sentence):
            return False
        if stands_alone(sentence):
            alone = True
        elif _yes_kinds(sentence) is None or _taken_back(sentence):
            return False
    return alone


# ---------------------------------------------------------------------------
# Taking one of two offers that stand
# ---------------------------------------------------------------------------
#
# Once a last offer with terms is on the table two offers stand, and a yes no
# longer says to which. The player takes one by what it is called: its figure,
# the words for its terms, or both ("1,540 on 18 months works for me", "I'll
# take the twelve-month one"). The line is reduced to a yes about "that" and
# read by the same strict readers as any other yes: a condition, a complaint,
# a question or a good word for the other offer, and nothing is taken.
#
# As with any yes, only words that could mean nothing else close a deal:
# "I'll take the 18-month lease", "eighteen months it is". An offer that is
# only called by its terms, with a plain yes or none ("Okay, 18 months.",
# "The 18-month lease works for me."), or said to be possible or preferred
# ("I can do 18 months", "I'd rather keep twelve"), is named and no more: an
# answer when the character has just asked, and otherwise something to ask
# about.

_THIS_OFFER = "offerref"
_OTHER_OFFER = "otherref"
_REF_UNIT = r"(?:(?:a|per|each|every)\s+(?:month|week|year|hour|day|page)|monthly|dollars|bucks|euros|pounds)"
_REF_NOUN = (
    r"(?:lease|one|option|offer|deal|term|terms|plan|contract|agreement|commitment|renewal|price|rent|rate"
    r"|figure|number)"
)
_ONE_REF = rf"(?:(?:the|that|your|this|a|an)\s+)*{_THIS_OFFER}(?:\s+{_REF_UNIT})?(?:\s+{_REF_NOUN})*"
#: "1,540 on the 18-month lease", "eighteen months at 1,540": one offer, named twice.
_REF_CHAIN = re.compile(rf"{_ONE_REF}(?:\s+(?:(?:at|for|on|with|and|of)\s+)?{_ONE_REF})*")
_PICK_SUBJECT = (
    r"(?:i'?ll|i\s+will|we'?ll|we\s+will|let'?s|let\s+us|i\s+want\s+to|i'?d\s+like\s+to"
    r"|i\s+would\s+like\s+to|i'?m\s+going\s+to|i\s+am\s+going\s+to|i'?m\s+gonna"
    r"|i'?m\s+happy\s+to|i\s+am\s+happy\s+to)"
)
#: What says an offer is possible or preferred, and stops short of taking it.
_WEAK_SUBJECT = r"(?:i'?d|i\s+would|we'?d|we\s+would|i\s+can|we\s+can|i\s+could|we\s+could)"
_PICK_VERB = (
    r"(?:take|go\s+with|go\s+for|do|sign(?:\s+up)?(?:\s+(?:for|on))?|have|choose|pick|accept|agree\s+to"
    r"|commit\s+to|opt\s+for|stick\s+(?:with|to)|stay\s+(?:with|on)|keep|settle\s+on|settle\s+for|say"
    r"|renew(?:\s+(?:for|on|at|with))?)"
)
_PICK_DIRECT = (
    r"(?:give\s+me|put\s+me\s+down\s+for|sign\s+me\s+up\s+for|make\s+it|make\s+that|i\s+choose|i\s+pick"
    r"|i\s+want|i'?d\s+like|i\s+would\s+like|i'?m\s+going\s+with|i'?m\s+taking"
    r"|i\s+accept|i\s+agree\s+to|go\s+with|let'?s\s+say|let'?s\s+make\s+it|let'?s\s+call\s+it)"
)
_PICK_ADVERB = r"(?:(?:just|rather|still|definitely|gladly|happily)\s+)?"
#: "I'll sign for that", "give me that", "let's go with that": all "I'll take that".
_PICKS_THAT = re.compile(
    rf"(?:{_PICK_SUBJECT}\s+{_PICK_ADVERB}{_PICK_VERB}|{_PICK_DIRECT})\s+{_THIS_OFFER}\b"
)
#: "I can do that", "I'd rather keep that", "I prefer that": that, and no more.
_LEANS_TO_THAT = re.compile(
    rf"(?:{_WEAK_SUBJECT}\s+{_PICK_ADVERB}{_PICK_VERB}|i\s+prefer|i'?d\s+prefer|i\s+would\s+prefer)"
    rf"\s+{_THIS_OFFER}\b"
)
#: "Eighteen months it is."
_THAT_IT_IS = re.compile(rf"\b{_THIS_OFFER}\s+it\s+is\b")
# A no or a change of mind, said before what it turns to: "Actually, I'll
# take the 18-month lease.", "No, the twelve-month one." The no answers
# something else, and needs its comma or full stop to be one: "No 18 months"
# turns the offer itself down. Said after a yes, either one takes it back.
_SECOND_THOUGHT = (
    r"(?:actually|on\s+second\s+thoughts?|wait|hold\s+on|hang\s+on|scratch\s+that|never\s*mind"
    r"|you\s+know\s+what)"
)
_TURNS_TO = re.compile(
    r"^\s*(?:(?:oh|well|so|okay|ok|hmm+)[\s,]+)*"
    r"(?:(?:no|nope|nah)\s*(?:[,.;:!]+\s*|$)|" + _SECOND_THOUGHT + r"(?:[\s,:;.!-]+|$))+",
    re.IGNORECASE,
)
#: The offer and nothing else: "The 18-month one.", "Eighteen months, please."
_ONLY_THAT = re.compile(
    rf"^(?:{_YES_FILLER}\s+)*(?:(?:at|for|on|with)\s+)?{_THIS_OFFER}(?:\s+(?:{_YES_FILLER}|{_THANKS}))*$"
)


def _named_phrase(phrase: str) -> "re.Pattern[str]":
    """``phrase`` as a line may write it: "18-month" for "18 month", and the other way."""
    parts = [re.escape(part) for part in re.split(r"[\s-]+", fold(phrase)) if part]
    return re.compile(r"(?<![a-z0-9])" + r"[\s-]+".join(parts) + r"(?![a-z0-9])")


def _offer_marks(
    sentence: str, guard: NumberGuard, figure: float, phrases: Sequence[str],
    other_figure: Optional[float], other_phrases: Sequence[str],
) -> Tuple[str, bool]:
    """``sentence`` as bare words, with each offer's figure and terms marked.

    What names the offer asked about becomes ``_THIS_OFFER``; the other
    offer's words, and any other figure of the guarded kind, become
    ``_OTHER_OFFER``. A number inside a phrase ("18" in "18 months") is part
    of the phrase, never a figure. With the words, whether the offer's
    own figure is among what names it.
    """
    folded = fold(sentence)
    spans: List[Tuple[int, int, str]] = []

    def free(start: int, end: int) -> bool:
        return not any(start < taken_end and taken_start < end for taken_start, taken_end, _ in spans)

    for words, mark in ((phrases, _THIS_OFFER), (other_phrases, _OTHER_OFFER)):
        for phrase in sorted(words, key=len, reverse=True):
            for match in _named_phrase(phrase).finditer(folded):
                if free(match.start(), match.end()):
                    spans.append((match.start(), match.end(), mark))
    by_figure = False
    for amount in price_figures(folded, guard, scale_small=True):
        if not free(amount.start, amount.end):
            continue
        mine = amount.percent is None and same(amount.value, figure)
        by_figure = by_figure or mine
        spans.append((amount.start, amount.end, _THIS_OFFER if mine else _OTHER_OFFER))
    for start, end, mark in sorted(spans, reverse=True):
        folded = f"{folded[:start]} {mark} {folded[end:]}"
    return _bare_words(folded), by_figure


def takes_standing(
    text: str, guard: NumberGuard, *, figure: float, phrases: Sequence[str] = (),
    other_figure: Optional[float] = None, other_phrases: Sequence[str] = (),
) -> Optional[str]:
    """How the player's line takes one of two offers that stand, if it does.

    The offer is the one at ``figure``, called by ``phrases`` ("18-month",
    "eighteen months"); the other one stands at ``other_figure`` and is
    called by ``other_phrases``.

    "taken": the line says so, of that offer and nothing else, in words
    that could mean nothing else: "I'll take the 18-month lease", "Okay,
    eighteen months it is", "Deal. The 18-month one.", and with the figure
    in it "1,540 on 18 months works for me". "named": it names the offer
    and stops short of that ("The 18-month one.", "Okay, eighteen months.",
    "The 18-month lease works for me.", "I can do 18 months.", "I'd rather
    keep twelve months."): an answer when the character has just asked,
    and otherwise something to ask about. None for a question about
    either offer, a no, a condition or second thoughts anywhere in the
    line ("I'll take the 18 months if you fix the sink"), a complaint ("18
    months is a long time"), and a line that says the other offer or
    another figure other than to turn it down ("I don't want 18 months.
    I'll take the twelve-month lease.").
    """
    how: Optional[str] = None
    deal_said = asked = False
    for sentence in _sentences(text):
        turned = _TURNS_TO.match(sentence)
        if turned is not None:
            if how is not None or deal_said:
                # "I'll take the 18-month lease. Actually, wait."
                return None
            sentence = sentence[turned.end():]
            if not sentence.strip():
                continue
        words, by_figure = _offer_marks(sentence, guard, figure, phrases, other_figure, other_phrases)
        named = _THIS_OFFER in words.split()
        if _OTHER_OFFER in words.split():
            if named or _is_question(sentence) or not says_no(sentence):
                return None
            # A no to the other offer takes neither: the rest of the line says.
            continue
        if _is_question(sentence) or (named and _may_be_asking(sentence)):
            if named:
                return None
            asked = True
            continue
        if _taken_back(sentence):
            return None
        if not named:
            kinds = _yes_kinds(sentence)
            if kinds is None:
                return None
            deal_said = deal_said or "takes" in kinds
            continue
        words = _LEANS_TO_THAT.sub(_THIS_OFFER, _REF_CHAIN.sub(_THIS_OFFER, words))
        if _ONLY_THAT.match(words):
            how = how or "named"
            continue
        words = _THAT_IT_IS.sub("i'll take that", _PICKS_THAT.sub("i'll take that", words))
        kinds = _kinds_of(words.replace(_THIS_OFFER, "that"))
        if kinds is None:
            # "Okay, the 18-month one": a yes, and the offer it is said to.
            rest = " ".join(word for word in words.split() if word != _THIS_OFFER)
            kinds = _kinds_of(rest) if rest else None
        if kinds is None or not ({"yes", "takes"} & kinds):
            return None
        if "takes" in kinds or by_figure:
            how = "taken"
        else:
            how = how or "named"
    if how == "named" and deal_said:
        return "taken"
    if how == "named" and asked:
        # "The 18-month one. Does it include parking?" is still deciding.
        return None
    return how


def phrase_with_figure(text: str, phrases: Sequence[str], guard: NumberGuard, value: float) -> bool:
    """Whether a clause of ``text`` says one of ``phrases``, not turned down, of the figure ``value``."""
    folded = fold(text)
    for phrase in phrases:
        for match in _phrase_pattern(phrase).finditer(folded):
            if _negated(folded, match.start()):
                continue
            if figure_said(_clause(folded, match.start(), match.end()), guard, value):
                return True
    return False


_NOT_A_COUNT_BEFORE = r"(?<![a-z0-9$€£¥.,])"
#: Where a number said alone ends: "$1,540 on eighteen.", "on eighteen, or ...".
_COUNT_ALONE = r"(?=\s*(?:[.,;:!?)]|$))"


def count_said(text: str, numbers: Sequence[str], counts: str = "") -> bool:
    """Whether ``text`` says one of ``numbers`` of the thing it ``counts``, and not to turn it down.

    With ``counts`` "month": "an 18-month lease", "for eighteen months",
    and the number where the sentence leaves the rest unsaid ("$1,570 on
    twelve months, or $1,540 on eighteen."). Not a number of anything
    else ("18 units", "18%", "$18"), not inside a longer figure
    ("$1,518"), and not after a "not" ("not on an 18-month lease").
    """
    folded = fold(text)
    of = rf"[\s-]*{re.escape(fold(counts))}[a-z]*(?![a-z0-9])" if counts else ""
    after = rf"(?:{of}|{_COUNT_ALONE})" if of else _COUNT_ALONE
    for number in numbers:
        parts = [re.escape(part) for part in re.split(r"[\s-]+", fold(number)) if part]
        if not parts:
            continue
        pattern = re.compile(_NOT_A_COUNT_BEFORE + r"[\s-]+".join(parts) + after)
        if any(not _negated(folded, match.start()) for match in pattern.finditer(folded)):
            return True
    return False


def says_no(text: str) -> bool:
    """Whether ``text`` has a no in it anywhere: "I can't do that on twelve months"."""
    return bool(_NEGATION.search(_HARMLESS_NO.sub(" ", fold(text))))


# A question that asks for the deal: "Do we have a deal?", "Deal?", "Shall we
# shake on it?". Not one that only has the word in it ("Looking for a better
# deal?"): a yes to that is no deal.
_DEAL_ASKED = re.compile(
    r"\b(?:have|got|is\s+(?:that|it|this)|call\s+(?:it|that)|make\s+(?:it|that)|it'?s|that'?s|be|sound\s+like)"
    r"\s+a\s+deal\b(?!\s*-?\s*breaker)"
    r"|(?:^|[,;:]\s*|\s[—–-]\s*|\b(?:so|then|and)\s+)deal\s*\?\s*$"
    r"|\bshake\s+on\s+(?:it|that)\b|\btake\s+(?:it|that)\s*\?\s*$"
    r"|\bagreed\s*\?\s*$|\bis\s+that\s+a\s+yes\b|\bare\s+we\s+(?:agreed|settled)\b",
)
# ...and one that asks for the thing at no charge.
_FREE_ASKED = re.compile(
    r"\b(?:no\s+(?:extra|additional|added)\s+(?:cost|charge|fee|money|budget)|at\s+no\s+(?:cost|charge)"
    r"|for\s+(?:free|nothing)|free\s+of\s+charge|no\s+charge|nothing\s+(?:extra|more|added)"
    r"|without\s+(?:charging|billing|(?:any\s+)?(?:extra|additional)))\b",
)


def asks_for_deal(text: str, guard: NumberGuard, value: float, *, nothing: bool = False) -> bool:
    """Whether the character's line ends by asking the player to take ``value``.

    Its last sentence is a question that asks for the deal, with the figure
    in it and no other; or with no figure in it, right after a sentence that
    says the figure and no other. A yes to it can only be a yes to that.
    ``nothing``: the character has offered nothing, and asks whether the
    thing will be done at no charge.
    """
    sentences = [part for part in split_sentences(straighten(text)) if part.strip()]
    if not sentences or not _is_question(sentences[-1]):
        return False
    last = sentences[-1]
    if nothing:
        return bool(_FREE_ASKED.search(fold(last)))
    if not _DEAL_ASKED.search(fold(last).rstrip("\"')] ")):
        return False
    scope = last
    if not npc_figures(last, guard):
        if len(sentences) < 2:
            return False
        scope = sentences[-2]
    return figure_said(scope, guard, value) and all(
        amount.percent is not None or same(amount.value, value) for amount in npc_figures(scope, guard)
    )


def accepting_sentences(text: str) -> List[str]:
    """The sentences of the character's line that close a deal in words, folded."""
    out: List[str] = []
    for sentence in _SENTENCE_SPLIT.split(fold(text)):
        sentence = sentence.strip()
        if not sentence or sentence.endswith("?"):
            continue
        for match in _NPC_ACCEPT.finditer(sentence):
            lead = sentence[:match.start()]
            if _NEGATION.search(lead) or _NPC_CONDITION.search(sentence):
                continue
            out.append(sentence)
            break
    return out


def npc_accepts(text: str) -> bool:
    """Whether the character's line closes a deal in words."""
    return bool(accepting_sentences(text))


_NPC_CONDITION = re.compile(r"\b(?:if|unless|when|once|wish)\b")

#: What may stand before a yes and change nothing about it: "All right, deal.", "You know what? Sold."
_YES_OPENERS = (
    r"(?:(?:all\s+right|alright|okay|ok|yes|yeah|yep|yup|well|fine|sure(?:\s+thing)?|great|good|right|so|then|oh|ah|hey|look|listen"
    r"|honestly|you\s+know(?:\s+what)?|tell\s+you\s+what|fair\s+enough|very\s+well|perfect|absolutely|certainly|of\s+course"
    r"|hmm+|no\s+problem|and|you\s+win|i\s+guess|i\s+suppose|i\s+think)[\s,.:;!—–-]+)*"
)
_CLAUSE_AT = r"(?:^|[,;:]\s+|\s*[—–]\s*|\s-+\s|\b(?:and|so|then)\s+)"
_CLAUSE_OVER = r"(?=\s*(?:$|[.!…,;:\"')]|[—–]|\s-+\s|\s(?:and|so|then)\b))"
_SENTENCE_OVER = r"(?=\s*(?:$|[.!…\"')]))"
_THEIR_PRICE = r"your\s+(?:offer|number|price|figure|terms|proposal)(?:\s+of\s+\S+)?"
#: Whole clauses that close a deal whatever they answer.
_CLOSES_IT = re.compile(
    _CLAUSE_AT + _YES_OPENERS + r"(?:"
    r"(?:(?:it's|that's|we\s+have|we've\s+got)\s+)?(?:a\s+)?(?:done\s+)?(?:deal|sold)"
    r"(?:\s+(?:then|my\s+friend|friend|buddy|pal|to\s+you|for\s+you|sir|ma'am|there))?"
    r"|we(?:'re|\s+are)\s+(?:agreed|in\s+agreement|settled)|(?:we\s+have|we've\s+(?:got|reached))\s+an\s+agreement|that\s+settles\s+it"
    r"|(?:your|that|the)\s+offer(?:\s+of\s+\S+)?\s+is\s+accepted|offer\s+accepted|i'm\s+accepting\s+(?:it|that|" + _THEIR_PRICE + r")"
    r"|(?:she|he|it|(?:the|this|that)\s+(?:car|civic|place|apartment|unit|job|work|project))(?:'s|\s+is)\s+(?:all\s+)?yours"
    r"|congratulations\s+on\s+(?:your|the)\s+new\s+(?:car|ride|wheels|civic|vehicle|lease)"
    r"|(?:it's\s+(?:been\s+)?)?(?:a\s+)?pleasure\s+(?:doing|to\s+do)\s+business(?:\s+with\s+you)?"
    r"|you(?:'ve|\s+have)?\s+(?:just\s+)?(?:got|bought)\s+yourself\s+an?\s+(?:new\s+)?(?:car|civic|deal)"
    r")" + _CLAUSE_OVER,
)
#: Whole clauses that agree to whatever was just put to the speaker. Said to
#: "I'll give you 13,000", they take it; said to "can I drive it first?", they
#: do not. Not "that's fine, but": the "but" takes it back.
_AGREES_TO_IT = re.compile(
    _CLAUSE_AT + _YES_OPENERS + r"(?:"
    r"(?:done|accepted|you're\s+on|you(?:'ve)?\s+got\s+it|consider\s+it\s+done)"
    r"|let's\s+(?:do|make)\s+(?:it|this|that)(?:\s+(?:work|happen|then|now|today))?"
    r"|let's\s+(?:get|make|wrap|lock)\s+(?:it|this|that)\s+(?:done|signed|rolling|moving|official|happen|up|in)"
    r"|(?:that|this|it)(?:\s+(?:price|number|figure|offer|rent|rate|fee))?(?:\s+(?:works|will\s+work|would\s+work)|'ll\s+work|'d\s+work"
    r"|(?:'s|\s+is)\s+(?:fine|okay|ok|good|acceptable|agreeable|doable|all\s+right|alright))"
    r"(?:\s+(?:just\s+fine|fine|perfectly|great|well))?(?:\s+(?:for|by|with)\s+(?:me|us|ownership))?"
    r"|(?:sounds|looks)\s+(?:good|great|like\s+a\s+(?:plan|deal))(?:\s+to\s+(?:me|us))?"
    r"|works\s+for\s+(?:me|us)"
    r"|(?:i|we)(?:\s+(?:can|could|will)|'ll|'d)\s+(?:(?:certainly|definitely|absolutely|gladly|happily|just|totally)\s+)*"
    r"(?:do|match|meet|honou?r|live\s+with|work\s+with|go\s+with|agree\s+to|go\s+along\s+with|approve|allow|offer|take|accept)"
    r"\s+(?:that|it|this|" + _THEIR_PRICE + r")(?:\s+(?:price|number|figure|offer))?(?:\s+(?:for\s+you|then|today|now|this\s+time))*"
    r"|(?:i|we)(?:\s+can|'ll|\s+will)\s+make\s+(?:that|it|this)\s+(?:work|happen)(?:\s+for\s+you)?"
    r"|(?:i'm|i\s+am|we're|we\s+are)\s+(?:fine|good|okay|ok|happy|comfortable|all\s+right|on\s+board)\s+with\s+(?:that|it|this|" + _THEIR_PRICE + r")"
    r"|(?:i|we)\s+agree\s+(?:to|with)\s+(?:that|it|this|" + _THEIR_PRICE + r")"
    r"|(?:i'll|i\s+will|let\s+me)\s+(?:go\s+)?(?:and\s+)?(?:draw\s+up|get|start|prepare|write\s+up|print|grab)\s+the\s+"
    r"(?:paperwork|papers|contract|lease|agreement|change\s+order|renewal)"
    r"(?:\s+(?:started|ready|going|drawn\s+up|written\s+up|signed|done|together|for\s+you|today|now))*"
    r")" + _CLAUSE_OVER + r"(?!\s*,?\s*but\b)"
    r"|" + _CLAUSE_AT + _YES_OPENERS + r"(?:agreed|(?:i|we)\s+agree|congratulations|you\s+win"
    r"|(?:i'll|i\s+will|let\s+me)\s+(?:go\s+)?(?:and\s+)?(?:get|grab)\s+(?:you\s+)?the\s+keys)" + _SENTENCE_OVER,
)
#: A sentence that is nothing but a yes.
_ONLY_A_YES = re.compile(
    r"(?:(?:yes|yeah|yep|yup|sure(?:\s+thing)?|absolutely|of\s+course|certainly|definitely|gladly|you\s+bet|no\s+problem"
    r"|not\s+a\s+problem|(?:i|we)\s+(?:can|will|could|would)|okay|ok|all\s+right|alright|fine|great|perfect|wonderful|sir|ma'am|my\s+friend)[\s,.!…]*)+"
)
_BARELY_A_YES = re.compile(r"(?:(?:okay|ok|all\s+right|alright|fine|great|perfect|wonderful|sir|ma'am|my\s+friend)[\s,.!…]*)+")
#: Conditions anybody can meet, that ask nothing about the price: "if you pay cash today".
_EASY_CONDITION = re.compile(
    r"\bif\s+(?:you|we|it)\b[^,]*\b(?:cash|today|tonight|tomorrow|now|sign|as[\s-]is|up\s*front|deposit|this\s+(?:week|weekend|afternoon|morning))\b"
)
_NO_AT_THE_HEAD = re.compile(r"^(?:(?:no\s+(?:problem|worries)|not\s+a\s+problem)[\s,.!]+|(?:no|nope)\s*[,.!]\s*)")


#: The player asks for a better figure without naming one: "Can you come down a bit?", "Any wiggle room?"
_ASKS_FOR_BETTER = re.compile(
    r"\b(?:can|could|would|will|won't|can't|any|is\s+there|are\s+you|do\s+you|how\s+about|what\s+about)\b[^.!]*\b(?:"
    r"(?:come|go|get|bring\s+\w+(?:\s+\w+)?)\s+(?:\w+\s+){0,2}?(?:down|lower|higher|up)|do\s+(?:any\s+|a\s+)?(?:(?:little|bit)\s+)*better"
    r"|lower|cheaper|discount|knock|wiggle|room|flexib\w*|negotiab\w*|budge|meet\s+me|work\s+with\s+me"
    r"|better\s+(?:price|deal|offer|number|rate)|take\s+\w+\s+off)\b"
)
#: ...or presses the figure already named: "That's my offer.", "Come on, help me out."
_PRESSES = re.compile(
    r"\b(?:my\s+(?:offer|number|price)|that\s+(?:offer|number|price)|(?:that's|it's)\s+(?:a\s+)?(?:fair|all\s+i|the\s+best|what\s+i)"
    r"|come\s+on|help\s+me\s+out|meet\s+me|take\s+it\s+or\s+leave\s+it|best\s+i\s+can|work\s+with\s+me)\b"
)


def asks_for_better(text: str) -> bool:
    """Whether the player asks the character to move, and names no figure."""
    return _ASKS_FOR_BETTER.search(fold(text)) is not None


def presses_offer(text: str) -> bool:
    """Whether the player comes back to the figure they have already named."""
    return _PRESSES.search(fold(text)) is not None


@dataclass(frozen=True)
class Agreement:
    """A sentence of the character's that agrees to something, and the sentence before it."""

    sentence: str
    before: str
    #: Whether its words close a deal whatever they answer ("Okay, sold.").
    #: "That works for me" agrees to what was put to the speaker.
    closes: bool


def agreements(text: str, *, complete: bool = True) -> List[Agreement]:
    """The sentences of the character's line that agree: "All right, deal.", "I can do that."

    ``complete`` is False for a line still being written: its last sentence
    counts once it has its full stop.
    """
    out: List[Agreement] = []
    before = ""
    for sentence in _SENTENCE_SPLIT.split(fold(text)):
        sentence = sentence.strip()
        if not sentence:
            continue
        previous, before = before, sentence
        if sentence.endswith("?") or not (complete or sentence[-1] in ".!…\"'"):
            continue
        said = _NO_AT_THE_HEAD.sub("", sentence)
        for pattern in (_CLOSES_IT, _AGREES_TO_IT):
            match = next(
                (m for m in pattern.finditer(said) if not _NEGATION.search(said[:m.start()] + " ")), None
            )
            if match is None:
                continue
            condition = _NPC_CONDITION.search(said)
            if condition is not None and not _EASY_CONDITION.search(said):
                break
            out.append(Agreement(sentence, previous, pattern is _CLOSES_IT))
            break
    return out


def only_a_yes(text: str) -> bool:
    """Whether the character's whole line is a yes and nothing more ("Sure.", "Yes, I can.")."""
    said = " ".join(fold(text).split())
    return bool(said) and _ONLY_A_YES.fullmatch(said) is not None


def opens_with_yes(text: str) -> bool:
    """Whether its first sentence is a plain yes: "Yes. ...", "Absolutely!"; not "Okay." or "Fine.", which may only acknowledge."""
    first = next((part.strip() for part in _SENTENCE_SPLIT.split(fold(text)) if part.strip()), "")
    return (
        first[-1:] in ".!…" and _ONLY_A_YES.fullmatch(first) is not None and _BARELY_A_YES.fullmatch(first) is None
    )

# Words that make the figure after them the character's offer...
_NPC_COMMIT_BEFORE = re.compile(
    r"(?:"
    r"\b(?:i|we)(?:'ll|\s+will|\s+can|\s+could|'d|\s+would|\s+might)?"
    r"(?:\s+(?:just|even|maybe|probably|happily|gladly))?"
    r"\s+(?:do|take|accept|go|offer|approve|pay|cover|agree\s+to|settle\s+(?:at|for|on)|live\s+with)\b"
    r"(?:\s+(?:it|that|this|you))?"
    r"(?:\s+(?:at|for|to|down\s+to|up\s+to|as\s+(?:low|high)\s+as|below|under|above|over|past|beyond))?"
    r"|\b(?:come|coming|go|going|get|getting|drop|dropping|bring|bringing|knock|knocking)\s+"
    r"(?:it\s+|you\s+|the\s+\w+\s+)?(?:down|up)\s+to\b"
    r"|\b(?:let\s+it\s+go|sell\s+it|give\s+it\s+to\s+you|have\s+it|yours|drive\s+it\s+(?:home|off|away)|"
    r"out\s+the\s+door|sold|deal|done|settle|sign|shake)\s+(?:for|at|on)\b"
    r"|\b(?:let's|lets|let\s+us)\s+(?:say|do|call\s+it|make\s+it|settle\s+on|go\s+with)\b"
    r"|\bcall\s+it\b|\bmake\s+it\b|\bhow\s+about\b|\bwhat\s+about\b|\bmeet\s+you\s+at\b"
    r"|\b(?:my|our)\s+(?:best\s+|final\s+|last\s+|new\s+|bottom[-\s]line\s+)?"
    r"(?:price|offer|number|rate|figure|counter|bottom\s+line|best)\s+(?:is|stays|is\s+still|would\s+be)\b"
    r"|\bbest\s+(?:i|we)\s+can\s+do(?:\s+for\s+you)?(?:\s+is)?|\b(?:lowest|highest|furthest)\s+(?:i|we)\s+can\s+go(?:\s+is)?"
    r"|\b(?:i'm|i\s+am|we're|we\s+are)\s+at\b|\b(?:i|we)\s+can\s+be\s+at\b"
    # "I'm staying at", "I'll stick with", "the price stays at", "it's still at": said
    # of now, by the character. "I was holding at" and "you're sticking with" are not.
    r"|\b(?:i'm|i\s+am|we're|we\s+are|i'll|we'll|i\s+will|we\s+will|i've|we've|i|we|it|"
    r"(?:price|number|offer|rent|fee|rate|figure))"
    r"(?:\s+(?:still|just|simply|really|have\s+to|need\s+to|got\s+to|going\s+to))*\s+"
    r"(?:stay(?:s|ing)?|stick(?:s|ing)?|hold(?:s|ing)?|stand(?:s|ing)?|remain(?:s|ing)?)\s+"
    r"(?:firm\s+|put\s+)?(?:at|with|to|on)\b"
    r"|\b(?:i'm|i\s+am|we're|we\s+are|it's|it\s+is|(?:price|number|offer|rent|fee|rate|figure)\s+is)"
    r"\s+still\s+at\b"
    r")" + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# ...and words after it that do the same.
_NPC_COMMIT_AFTER = re.compile(
    r"^\s*,?\s*(?:"
    r"it\s+is\b|works\b|is\s+(?:fine|doable|good|okay|ok|acceptable|a\s+deal|yours)\b"
    r"|(?:and|then)\s+(?:it's|it\s+is|she's|she\s+is|he's|he\s+is)\s+yours\b"
    r"|(?:and|then)\s+(?:we|you)(?:'ve|\s+have)?\s+(?:got\s+)?(?:yourself\s+)?a\s+deal\b"
    r"|(?:is|'s)\s+(?:my|the|our)\s+(?:best|final|last|bottom|lowest|highest|new|floor|limit|number|price|offer)\b"
    r"|(?:is|'s)\s+(?:the\s+best|where|what|as\s+(?:low|high|far)\s+as)\s+(?:i|we)\s+can\b"
    r"|[.,]\s*(?:deal|done|sold)\b|[.,:;]?\s*(?:and\s+)?(?:that's\s+|that\s+is\s+)?(?:my\s+)?final(?:\s+\w+)?\b"
    r"|[.,]?\s*take\s+it\s+or\s+leave\s+it\b|[.,]?\s*(?:and\s+)?not\s+a\s+(?:penny|cent|dollar)\s+(?:less|more)\b"
    r"|,?\s*(?:firm|tops|max|out\s+the\s+door|and\s+(?:we're|we\s+are)\s+done|and\s+you\s+drive)\b"
    r")",
    re.IGNORECASE,
)
_NPC_HEDGE = re.compile(
    r"(?:\b(?:not|never|no|can't|cannot|won't|wouldn't|couldn't|don't|doesn't|ain't|wish|if|unless|"
    r"asking\s+me\s+to|want\s+me\s+to|expect\s+me\s+to)\b)",
    re.IGNORECASE,
)
# "I can't go below 14,000", "I won't take less than 14,000": a floor (or a
# ceiling) the character volunteers is an offer at that figure.
_NPC_CAP_BEFORE = re.compile(
    r"\b" + _NOT + r"\b(?:\s+\w+){0,3}?\s+"
    r"(?:go|going|do|doing|take|taking|accept|accepting|sell|selling|drop|dropping|come|coming|"
    r"move|moving|pay|paying|offer|offering|approve|approving|budge|budging|let\s+it\s+go)"
    r"(?:\s+(?:any|a\s+penny|a\s+cent|a\s+dollar|down|up|it))*\s+"
    r"(?:above|over|higher\s+than|more\s+than|past|beyond|below|under|lower\s+than|less\s+than|"
    r"better\s+than)"
    + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
# A figure the character only refers to: one it turns down, puts in the
# player's mouth or the market's, or measures against. Words before it...
_NPC_CITE_BEFORE = re.compile(
    r"(?:"
    r"\blist(?:ed|ing|ings)\b(?:\s+\w+){0,3}?|\bgoing\s+for\b|\bgo(?:es)?\s+for\b|\bsell(?:s|ing)?\s+for\b"
    r"|\bsold\s+for\b"
    r"|\byou(?:'re|\s+are|\s+were)?(?:\s+(?:really|actually|seriously|honestly|truly|now|just|still))?"
    r"\s+(?:asking|at|quoting|offering|saying|charging|proposing|talking)\b"
    r"|\byou\s+(?:said|quoted|offered|mentioned|proposed|want|wanted|named|came\s+in\s+at)\b"
    r"|\byour\s+(?:price|number|offer|quote|counter|figure|proposal|increase|bid|budget)(?:\s+of)?\b"
    r"|\bsticker(?:\s+price)?\b(?:\s+(?:says|said|is|was))?|\bcomps?\b(?:\s+\w+){0,3}?"
    r"|\bcomparable\w*\b(?:\s+\w+){0,4}?|\bmarket(?:\s+value|\s+rate|\s+price)?\b"
    r"|\bworth\b|\bbook\s+value\b|\bbetween\b|\brange\b|\belsewhere\b|\bonline\b"
    r"|\bsaw\b(?:\s+\w+){0,5}?|\bfound\b(?:\s+\w+){0,5}?|\bpaid\b|\bcurrently\b"
    r"|\bcurrent\s+(?:rent|rate|price|salary|pay)\b|\brent\s+is\b|\bcontract\s+(?:is|was|says)\b"
    r"|\boriginal(?:ly)?\b|\bused\s+to\b"
    # What a document says is a figure on record, not one being put forward.
    r"|\b(?:notice|letter|listing|advert|ad|lease|quote|invoice|receipt|paperwork|policy|file|record|records)"
    r"\s+(?:says|said|shows|showed|has|had|states|stated|gives|gave|proposes|proposed|lists|listed|is|was)\b"
    r")" + _FILLER + r"\s*[,:]?\s*\$?\s*$",
    re.IGNORECASE,
)
_NPC_MENTION_BEFORE = re.compile(
    r"(?:"
    r"\b(?:that|this|those|these|your|their)"
    r"(?:\s+(?:offer|bid|number|figure|price|quote|counter|budget)(?:\s+of)?)?\s*\$?\s*$"
    r"|(?:"
    r"\b(?:started|start|began|begun|opened|came\s+in|come\s+in|was|were|been)\s+(?:out\s+)?at"
    r"|\b(?:down|up|off|away)\s+from|\bfrom"
    r"|\b(?:than|versus|vs\.?|against|near|nearer|toward|towards|close\s+to|closer\s+to|"
    r"anywhere\s+near|nowhere\s+near)"
    r")" + _FILLER + r"\s*\$?\s*$"
    r")",
    re.IGNORECASE,
)
# ...and words after it.
_MENTION_PUNCT = r"[.!…,;:—–-]*\s*"
_NPC_MENTION_AFTER = re.compile(
    r"^\s*(?:"
    r"(?:(?:an?|per)\s+(?:month|hour|year|week)\b|dollars?\b|bucks\b)?\s*[\"']?\s*\?"
    + r"|" + _MENTION_PUNCT +
    r"(?:no|nope|nah|not\s+\w+|no\s+way|no\s+can\s+do|come\s+on|forget\s+it)\b"
    r"|,?\s*(?:you\s+(?:say|said)|huh|really|seriously)\b"
    r"|,?\s*(?:i|we)(?:'d|'m|\s+would|\s+am)?\s+(?:lose|losing|be\s+losing|can't|couldn't|wouldn't|"
    r"go\s+broke|make\s+nothing|take\s+a\s+loss)\b"
    r"|-?\s*(?:offer|bid|figure|number|listings?|comps?|range|mark|quote|budget|sticker|"
    r"asking\s+price|price\s+tag)\b"
    # "Is $1,570 a month what you're offering?", "is $14,200 your offer?"
    r"|(?:(?:an?|per)\s+(?:month|hour|year|week)\s+)?(?:is\s+|was\s+)?"
    r"(?:what\s+you(?:'re|\s+are|\s+were)\s+(?:offering|asking|saying|proposing)|your\s+(?:offer|ask|bid)\s*\?)"
    + r"|" + _MENTION_PUNCT +
    r"(?:(?:that|it|this|which)\s*)?(?:(?!is\b|was\b)[a-z']+\s+){0,3}?"
    r"(?:is|was|seems?|feels?|sounds?|looks?|'s|would\s+be)\s+"
    r"(?:still\s+|just\s+|way\s+|far\s+|a\s+bit\s+|a\s+little\s+|really\s+|simply\s+|well\s+|much\s+)*"
    r"(?:too\s+\w+|high|steep|low|light|short|thin|a\s+lot|more\s+than|less\s+than|above|over|under|"
    r"below|out\s+of|not\b|crazy|ridiculous|insane|unreasonable|absurd|a\s+joke|an\s+insult|insulting|"
    r"nowhere\s+near|a\s+long\s+way|a\s+non-?starter|off\s+the\s+table|where\s+you|what\s+you|"
    r"a\s+(?:big|huge|long|large|wide|real|serious|tough|hard)\s+\w+)"
    + r"|" + _MENTION_PUNCT +
    r"(?:(?:that|it|this|which)\s+)?(?:just\s+|simply\s+|really\s+)?"
    r"(?:isn't|doesn't|won't|wouldn't|can't|cannot|ain't|is\s+not|does\s+not|will\s+not|would\s+not)\b"
    r")",
    re.IGNORECASE,
)


_UNIT_WORD = re.compile(r"^\s*(?:dollars?|bucks?)\b", re.IGNORECASE)


def _after(text: str, amount: Amount, width: int) -> str:
    """The words after ``amount``, past a currency word that belongs to it."""
    rest = text[amount.end:amount.end + width + 10]
    unit = _UNIT_WORD.match(rest)
    return rest[unit.end():] if unit is not None else rest


def npc_commits(text: str, amount: Amount) -> bool:
    """Whether the character's ``text`` puts ``amount`` forward in so many words.

    "I can do 13,500", "13,500 it is" and "I can't go below 13,500" commit;
    "13,500? No." and "I can't do 13,500" do not. See ``npc_mentions`` for a
    figure that comes with no words either way.
    """
    before = _clause_before(text, amount.start, 0)
    if _NPC_CAP_BEFORE.search(before):
        return True
    cue = _NPC_COMMIT_BEFORE.search(before)
    if cue is not None:
        phrase_start = before.rfind(",", 0, cue.start()) + 1
        if not _NPC_HEDGE.search(before[phrase_start:cue.end()]):
            return True
    return bool(_NPC_COMMIT_AFTER.match(_after(text, amount, 60)))


# A figure the character's line says the listener put forward: "you
# offered", "you're asking", "I see you're willing to drop to", "your offer
# of". Asked, or hung on an "if", it claims nothing: "are you offering
# $13,700?", "if you're willing to pay $15,000".
_LISTENER_ADVERB = r"(?:(?:just|already|even|only|actually|now|still|really)\s+)*"
_LISTENER_FILLER = r"\s+(?:about\s+|around\s+|roughly\s+|just\s+|only\s+)?\$?\s*$"
_OFFERED_BY_LISTENER = re.compile(
    r"\b(?:you(?:'ve|\s+have)?\s+" + _LISTENER_ADVERB +
    r"(?:offered|asked(?:\s+for)?|proposed|suggested|bid|wanted"
    r"|(?:dropped|came|come|went|gone|moved|settled|agreed)(?:\s+(?:down|up|back))?(?:\s+from\s+\S+)?\s+(?:to|at|on)"
    r"|(?:started|opened|began|begun|kicked\s+off|came\s+in)(?:\s+(?:off|out))?\s+(?:at|with|from)"
    # "You opened at $13,000 and came up to $13,200."
    r"|(?:opened|started|began|were)\b[^.?!;]{0,30}?\b(?:and|then)\s+(?:then\s+)?(?:came|went|moved)\s+(?:up|down|back)\s+to)"
    r"|you(?:'re|\s+are|\s+were)\s+" + _LISTENER_ADVERB +
    r"(?:offering|asking(?:\s+for)?|proposing|suggesting|bidding|at|down\s+to|up\s+to"
    r"|(?:willing|ready|prepared|happy|okay|ok|fine|good|comfortable)\s+"
    r"(?:to\s+\w+(?:\s+(?:it|that|this))?(?:\s+(?:down|up))?(?:\s+(?:to|at|for))?|with|at))"
    r"|your\s+(?:(?:latest|last|new|current|first|own|original)\s+)?"
    r"(?:offer|ask|asking\s+price|number|figure|bid|price|quote|counter|counteroffer|proposal)\s+(?:of|is|was|at)"
    r")" + _LISTENER_FILLER,
    re.IGNORECASE,
)
# ...and one it says the listener said, offered or not: "you said", "you
# mentioned", "your budget of", "you're aiming for". Not "you're looking at",
# which is how somebody being paid says their own price.
_SAID_BY_LISTENER = re.compile(
    r"\b(?:you(?:'ve|\s+have)?\s+" + _LISTENER_ADVERB + r"(?:said|mentioned|named|quoted|brought\s+up|told\s+me)"
    r"|you(?:'re|\s+are|\s+were)\s+" + _LISTENER_ADVERB +
    r"(?:saying|quoting|talking(?:\s+about)?|after|expecting|thinking(?:\s+(?:about|of))?|set\s+on|stuck\s+on"
    r"|(?:aiming|looking|hoping|pushing|shooting|angling|going|waiting|asking|holding\s+out)\s+for"
    r"|(?:aiming|looking|hoping|trying|wanting|pushing)\s+to\s+"
    r"(?:pay|get|spend|charge|bill|make|land|settle|stay|be|get\s+(?:it|this|me)?)(?:\s+(?:to|at|on|for|under|around))?)"
    r"|you\s+" + _LISTENER_ADVERB + r"(?:want|expect|hope\s+for)"
    r"|your\s+(?:(?:own|stated|original)\s+)?budget\s+(?:of|is|was|at)"
    r")" + _LISTENER_FILLER,
    re.IGNORECASE,
)
_NOT_ASSERTED = re.compile(
    r"\b(?:if|unless|whether|when|once|until|suppose|supposing|assuming|would|could|should|can|will)\b", re.IGNORECASE
)


def said_of_listener(text: str, guard: NumberGuard) -> List[Tuple[Amount, bool]]:
    """The figures the character's ``text`` puts in the listener's mouth.

    Each with whether it is said to have been put forward ("I see you're
    willing to drop to $1,500", "you offered", "your offer of") or only said
    ("you mentioned $12,500"). A question claims neither, and neither does a
    condition ("if you're willing to do it for $1,500").
    """
    figures = price_figures(text, guard)
    out: List[Tuple[Amount, bool]] = []
    cursor = 0
    for sentence in split_sentences(text):
        start, cursor = cursor, cursor + len(sentence)
        if sentence.rstrip().endswith("?"):
            continue
        for amount in figures:
            if not start <= amount.start < cursor:
                continue
            lead = text[start:amount.start]
            offered = _OFFERED_BY_LISTENER.search(lead)
            said = offered or _SAID_BY_LISTENER.search(lead)
            if said is not None and not _NOT_ASSERTED.search(_CLAUSE_BREAK.split(lead[:said.start()])[-1]):
                out.append((amount, offered is not None))
    return out


# A fact called by its name, and the figure it is given: "the current rent
# is", "our list price of", "the renewal notice says".
_FACT_SAYS = (
    r"\s+(?:of|is|was|at|stands\s+at|sits\s+at|says|said|shows|showed|lists|listed|states|stated|gives|gave)"
    r"\s+(?:(?:about|around|only|just|currently|now|still|already)\s+)*\$?\s*$"
)
_FACT_WORD = re.compile(r"[^\W\d_]+(?:[-'][^\W\d_]+)*")


def _fact_name(label: str) -> str:
    """A fact's ``label`` as the name a sentence calls it by, or "" when it is no name.

    "Current rent", "List price" and "The renewal notice (12% up)" are
    names: two or three words. "Comparable Civics sell from" is a sentence
    begun, and one word ("rent") is anybody's.
    """
    name = re.sub(r"\([^)]*\)", " ", label or "").split(",")[0]
    words = re.sub(r"^\s*(?:the|a|an|your|my|our)\s+", "", name.strip(), flags=re.IGNORECASE).split()
    if not 2 <= len(words) <= 3 or not all(_FACT_WORD.fullmatch(word) for word in words):
        return ""
    return " ".join(words).lower()


def facts_named(
    text: str, guard: NumberGuard, facts: Sequence[Tuple[str, float]]
) -> List[Tuple[str, Amount, float]]:
    """The facts ``text`` calls by name and gives a figure for: the name, the figure said, the fact's own.

    "Our current rent of $1,575" names the current rent, whatever it is. A
    question gives it no figure.
    """
    names = [(name, float(value)) for name, value in ((_fact_name(label), value) for label, value in facts) if name]
    out: List[Tuple[str, Amount, float]] = []
    if not names:
        return out
    figures = price_figures(text, guard)
    cursor = 0
    for sentence in split_sentences(text):
        start, cursor = cursor, cursor + len(sentence)
        if sentence.rstrip().endswith("?"):
            continue
        for amount in figures:
            if not start <= amount.start < cursor:
                continue
            lead = text[start:amount.start]
            for name, value in names:
                called = r"\b" + r"\s+".join(re.escape(word) for word in name.split()) + _FACT_SAYS
                if re.search(called, lead, re.IGNORECASE):
                    out.append((name, amount, value))
    return out


# A figure on record: what a contract, an invoice or an earlier agreement
# says. "The contract clearly defined five pages at $4,800", "we agreed on
# $4,800 for five pages", "we're already paying $4,800", "the $4,800 contract".
_ON_RECORD_BEFORE = re.compile(
    r"(?:"
    r"\b(?:contract|agreement|lease|invoice|statement\s+of\s+work|purchase\s+order|sow)\b(?:\s+[\w'-]+){0,6}?"
    r"\s+(?:at|for|of|is|was|to)"
    r"|\b(?:we|you|i)(?:'ve|\s+have|\s+had|'d)?\s+(?:(?:already|originally|both)\s+)*"
    r"(?:agreed|signed|settled|contracted|budgeted|shook)(?:\s+[\w'-]+){0,5}?\s+(?:on|for|at|to)"
    r"|\balready\s+(?:paying|paid|pay|spending|spent|costing|costs?|budgeted|in\s+for)(?:\s+(?:you|us|me))?"
    r"|\b(?:cost|costs|costing)\s+(?:us|me|you)"
    r"|\b(?:came|comes|come|adds?\s+up|added\s+up)\s+to"
    r")" + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
_ON_RECORD_AFTER = re.compile(
    r"^\s*(?:dollars?\s+|bucks\s+)?(?:"
    r"(?:contract|agreement|lease|invoice|project|budget)\b"
    r"|(?:that\s+|which\s+)?(?:we|you|i)(?:'ve|\s+have|\s+had|'d)?\s+(?:(?:already|originally|both)\s+)*"
    r"(?:agreed|signed|settled|contracted|budgeted|paid)\b"
    r"|(?:was|is|were|covers?|covered)\s+(?:for|the)\b"
    r"|already\b"
    r")",
    re.IGNORECASE,
)


# ...unless the contract is one still to be written: "I'll sign a new
# contract for", "let's amend the agreement to", "how about".
_RECORD_TO_COME = re.compile(
    r"\b(?:i'll|i\s+will|we'll|we\s+will|i'd|we'd|i\s+can|we\s+can|i\s+could|we\s+could|let's|let\s+me"
    r"|how\s+about|what\s+about|what\s+if|new|another|amend\w*|updat\w+|chang\w+|revis\w+|redo|rewrit\w+"
    r"|draw\s+up|write\s+up)\b",
    re.IGNORECASE,
)


# A fact whose label says it is what a document says: "The signed contract,
# for five pages".
_RECORD_LABEL = re.compile(
    r"\b(?:contract|agreement|invoice|signed|statement\s+of\s+work|purchase\s+order|receipt)\b", re.IGNORECASE
)


def names_a_record(label: str) -> bool:
    """Whether a fact's ``label`` says it is what a contract, an invoice or an agreement says."""
    return bool(_RECORD_LABEL.search(label or ""))


def on_record(text: str, amount: Amount) -> bool:
    """Whether the character's ``text`` gives ``amount`` as what a contract or an earlier agreement says."""
    before = _clause_before(text, amount.start, 0)
    if _RECORD_TO_COME.search(before):
        return False
    return bool(_ON_RECORD_BEFORE.search(before) or _ON_RECORD_AFTER.match(_after(text, amount, 70)))


# The character on the wrong side of the table. A small model loses track of
# who pays whom: the client says "I'll take $1,000 for the pages, and I'll
# deliver them by launch", which is the developer's line.
_WILL = (
    r"\bi(?:'ll|'d| will| would| can| could|'m going to| am going to)\s+"
    r"(?:(?:still|also|just|only|gladly|happily|then|even|now|personally)\s+)*"
)
_ABOUT = r"(?:(?:about|around|at least|only|just|maybe)\s+)*"
_TAKES_MONEY = re.compile(
    r"(?:" + _WILL + r"(?:take|charge|need|bill(?:\s+you)?|ask(?:\s+for)?|be\s+asking(?:\s+for)?)"
    r"|\bi(?:'m|\s+am)\s+(?:asking|charging)(?:\s+for)?|\bi\s+(?:charge|need|ask(?:\s+for)?))\s+"
    + _ABOUT + r"$",
    re.IGNORECASE,
)
#: "I'll take $1,000 to my CEO", "I'd need $500 approved": the payer's own business with the money.
_NOT_TAKEN = re.compile(
    r"^\s*(?:to\s+(?:my|our|the|him|her|them|finance|upper|head|[a-z]+\s+for)\b"
    r"|(?:off|over|out|back|approved|signed|cleared|from)\b)",
    re.IGNORECASE,
)
_MY_PAY = re.compile(
    r"\bmy\s+(?:(?:own|standard|usual|normal|regular|hourly|daily|day|full)\s+)*(?:rates?|fees?|invoice)\b"
    r"|\b(?:pay|pays|paying|owe|owes)\s+me\b",
    re.IGNORECASE,
)
#: No other subject between "I'll" and the work: "I'll pay you to deliver" is a payer's line.
_SAME_SUBJECT = (
    r"(?:(?!(?:you|your|they|their|them|we|he|she|it's|to|if|when|once|unless|until|that|who|for|so|but"
    r"|because|not|never)\b)[a-z][a-z'-]*,?\s+){0,9}?"
)
_THE_THING_DONE = r"(?:it|them|this|that|these|those|everything)"
#: "The work", "all three pages", "the blog section"; the site's copy and the change order are the payer's to finish.
_THE_PAGES = (
    r"(?:(?:all|the|this|that|these|those|both|two|three|extra|additional|remaining|new|blog|team)\s+)+"
    r"(?:work|pages?|sections?|templates?|site|website|build)\b(?!\s+(?:copy|content|text|approvals?|contract|order))"
)
#: "...the new pages are delivered on time", "...the blog and team page are
#: ready by launch". The copy for the pages is the payer's own part.
_WORK_IS_DONE = (
    r"(?:(?!(?:you|your|they|we|he|she|i|not|if|when|copy|content|text|photos?|images?|assets?|logos?|bios?"
    r"|feedback|approvals?|contract|order|payment|invoice|budget|brief)\b)[\w'-]+,?\s+){0,10}?"
    r"(?:work|pages?|sections?|templates?|site|website|build)\s+(?:is|are|gets?)\s+(?:all\s+)?"
    r"(?:done|built|finished|delivered|completed|ready|live)\b"
)
_DOES_WORK = re.compile(
    # "I'll keep you on track and deliver the pages": the "you" there does nothing.
    r"(?:" + _WILL + r"(?:keep\s+you\s+)?" + _SAME_SUBJECT + r"(?:"
    r"(?:deliver|build)\b"
    r"|do\s+(?:all\s+)?(?:the|this|that)\s+(?:(?:extra|additional|whole)\s+)?work\b"
    rf"|(?:finali[sz]e|finish|complete|wrap\s+up|start(?:\s+on)?|get\s+started\s+on)\s+{_THE_PAGES}"
    rf"|make\s+sure\s+(?:that\s+)?(?:{_THE_THING_DONE}|they|{_THE_PAGES})\s+(?:all\s+)?gets?\s+(?:all\s+)?(?:done|built|finished|delivered)\b"
    rf"|make\s+sure\s+(?:that\s+)?{_WORK_IS_DONE}"
    rf"|work\s+on\s+{_THE_THING_DONE}\b"
    rf"|(?:get|have)\s+{_THE_THING_DONE}\s+(?:all\s+)?(?:done|built|finished|ready|delivered)\b"
    r"(?=.*\b(?:launch|deadline|schedule|on\s+time|in\s+time|live|weeks?)\b)"
    r")"
    r"|\bi(?:'m|\s+am)\s+(?:(?:fully|still|totally|also)\s+)*(?:committed\s+to|working\s+on)\s+"
    rf"(?:getting\s+(?:{_THE_THING_DONE}|{_THE_PAGES})\s+(?:all\s+)?(?:done|built|finished|ready|delivered)|(?:delivering|building|finishing))\b"
    r")",
    re.IGNORECASE,
)
#: "$1,500 for all three? That's what I'd need": the figure just said is money to be had.
_NEEDS_THAT = re.compile(
    r"\bthat(?:'s|\s+is|\s+would\s+be)\s+(?:about\s+|exactly\s+|just\s+)?what\s+i(?:'d|\s+would)?\s+(?:need|charge|ask\s+for|have\s+to\s+charge)\b",
    re.IGNORECASE,
)
_PAYS_YOU = re.compile(_WILL + r"pay\s+you\s+" + _ABOUT + r"$", re.IGNORECASE)


def wrong_side(text: str, guard: NumberGuard, *, pays: bool) -> Optional[str]:
    """The words of the character's ``text`` that belong to the other side of the deal, or None.

    ``pays`` says which side is the character's: it pays the figure, or it is
    paid it. A payer takes no money and does no work for it; one who is paid
    offers to pay nothing.
    """
    before_it = False  # whether the sentence before gives a figure
    for sentence in split_sentences(straighten(text)):
        figures = npc_figures(sentence, guard)
        if pays:
            found = _MY_PAY.search(sentence) or _DOES_WORK.search(sentence)
            if found is None:
                found = _NEEDS_THAT.search(sentence)
                if found is not None and not before_it and not any(amount.end <= found.start() for amount in figures):
                    found = None
            if found is not None:
                return found.group(0).strip()
        before_it = bool(figures)
        for amount in figures:
            before = sentence[:amount.start].rstrip("$ ") + " "
            found = (_TAKES_MONEY if pays else _PAYS_YOU).search(before)
            if found is not None and _NOT_TAKEN.match(_after(sentence, amount, 20)) is None:
                return sentence[found.start():amount.end].strip()
    return None


def npc_figures(text: str, guard: NumberGuard) -> List[Amount]:
    """The figures in the character's ``text`` that the engine holds it to.

    Every figure ``price_figures`` finds, and a short form said as an offer:
    "I can do fourteen", "call it 14", where the scenario's figures run to
    thousands. A small number with no offer words around it ("one of 12 on
    the lot", "a 10 out of 10") is left alone: a count is not a price.
    """
    out = list(price_figures(text, guard))
    taken = {(a.start, a.end) for a in out}
    if guard.check_range is not None:
        low, high = guard.check_range
        for amount in find_amounts(text, guard.scale):
            if not amount.small or amount.kind != BARE or (amount.start, amount.end) in taken:
                continue
            scaled = amount.scaled(guard.scale)
            if scaled.short and low <= scaled.value <= high and (
                npc_commits(text, amount) or _short_price(text, amount)
            ):
                out.append(scaled)
    out.sort(key=lambda a: a.start)
    return out


#: What may follow a short figure that is a price: nothing, or a word that
#: is no unit of anything ("14.5 if you finance", "14.8 on a good day").
#: "14.5 gallons" and "version 14.2 of" are something else.
_PRICE_FOLLOWS = re.compile(
    r"^\s*(?:$|[.,;:!?)…—–]|(?:if|with|on|for|and|or|but|is|was|tops|max|total|even|out|cash|today|now|"
    r"then|when|once|at|as|to|plus|flat|firm|final|maybe|tomorrow|this|that|it|i|we|you|so|because|"
    r"though|instead)\b)",
    re.IGNORECASE,
)


def _short_price(text: str, amount: Amount) -> bool:
    """A short figure with a fraction and no unit after it: "or 14.5 if you finance with us".

    Whole short numbers are counts as often as prices ("one of 12 on the
    lot"), and need offer words around them. A fraction of a thousand is
    a price unless something it measures follows.
    """
    said = text[amount.start:amount.end].lower()
    return (
        ("." in said or "half" in said or "quarter" in said)
        and bool(_PRICE_FOLLOWS.match(text[amount.end:]))
    )


#: Words after a figure that turn it down: "$15,000? No.", "$15,000 is too
#: low", "$15,000 doesn't work for me". Said of what it cannot do, not of
#: what it is: "$15,000 isn't a number I give out easily" turns nothing down.
_NOT_ON = (
    r"(?:enough|possible|happening|going\s+to|gonna|doable|workable|an\s+option|on\s+the\s+table|"
    r"something|in\s+the\s+cards|realistic|a\s+chance)"
)
_REFUSED_AFTER = re.compile(
    r"^\s*(?:(?:an?|per)\s+(?:month|hour|year|week)\b|dollars?\b|bucks\b)?\s*(?:"
    r"[?!.…,;:—–-]*\s*(?:no|nope|nah|no\s+way|no\s+can\s+do|not\s+" + _NOT_ON + r"|forget\s+it)\b"
    r"|,?\s*(?:(?:that|it|this|which)\s*)?(?:"
    r"(?:is|was|'s|seems|feels|sounds|looks|would\s+be)\s+"
    r"(?:still\s+|just\s+|way\s+|far\s+|simply\s+|really\s+|much\s+|a\s+bit\s+|a\s+little\s+)*"
    r"(?:too\s+\w+|not\s+" + _NOT_ON + r"|out\s+of\s+(?:the\s+question|reach|(?:my\s+|our\s+)?range)|"
    r"off\s+the\s+table|a\s+non-?starter|impossible|unworkable)"
    r"|(?:just\s+|simply\s+|really\s+)?(?:isn't|ain't)\s+" + _NOT_ON +
    r"|(?:just\s+|simply\s+|really\s+)?"
    r"(?:doesn't|does\s+not|won't|will\s+not|wouldn't|would\s+not|can't|cannot)\s+"
    r"(?:work|do|fly|cut\s+it|happen|get\s+it\s+done|be\s+enough))"
    r")",
    re.IGNORECASE,
)
_REFUSED_BEFORE = re.compile(
    r"\b(?:not|never|no|can't|cannot|won't|wouldn't|couldn't|don't|doesn't|ain't|wish)\b", re.IGNORECASE
)
#: A "not" that sets a bound is no refusal: "not a penny under $15,000",
#: "nothing less than $15,000", "I can't let it go for less than $15,000".
_BOUND_BEFORE = re.compile(
    r"\b(?:less|lower|below|under|beneath|more|higher|above|over|past|beyond|better|cheaper|"
    r"short\s+of|south\s+of|north\s+of)(?:\s+than)?" + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)
#: Nor is one that cannot say no: "I can't say no to $15,200", "no problem with $15,200".
_CANNOT_REFUSE = re.compile(
    r"\b(?:say\s+no\s+to|argue\s+with|turn\s+down|refuse|complain\s+about|pass\s+(?:up|on)|"
    r"no\s+(?:problem|issue|trouble|objection)\s+with|fight\s+you\s+on|walk\s+away\s+from)" + _FILLER + r"\s*\$?\s*$",
    re.IGNORECASE,
)


#: "$1,000 is a lot. I'm not comfortable with that yet": a refusal of its own,
#: right after the figure. Not one that goes on to say of what, or until
#: when: "I can't do that on twelve months", "I can't do that without her".
_REFUSED_THAT = re.compile(
    r"(?:^|[.!?;:,—–]\s*|\s-\s+|\b(?:and|but|so)\s+)"
    r"(?:(?:but|and|so|honestly|frankly|unfortunately|sorry|look|right\s+now|to\s+be\s+honest)[,\s]+)*"
    r"(?:"
    r"(?:i|we)(?:'m|\s+am|'re|\s+are)\s+(?:(?:still|just|really|honestly|simply)\s+)*not\s+(?:(?:really|quite)\s+)?"
    r"(?:(?:comfortable|happy|okay|ok|on\s+board)\s+with"
    r"|(?:prepared|ready|willing|able|going)\s+to\s+"
    r"(?:do|accept|approve|pay|take|offer|go\s+(?:to|with|for)|agree\s+to|sign\s+off\s+on|commit\s+to))"
    r"|(?:i|we)\s+(?:(?:really|just|simply|honestly)\s+)?"
    r"(?:can't|cannot|can\s+not|won't|will\s+not|couldn't|could\s+not)\s+(?:(?:really|just|simply|possibly)\s+)?"
    r"(?:do|accept|approve|justify|pay|take|offer|make|go\s+(?:to|with|for)|agree\s+to|sign\s+off\s+on|commit\s+to)"
    r")\s+(?:that|it|this)"
    r"(?:\s+(?:for\s+(?:me|us)|yet|right\s+now|today|at\s+the\s+moment|either|now))*"
    r"\s*(?:$|[.!?;,—–-]|(?:especially|because|since|given)\b)",
    re.IGNORECASE,
)
_SENTENCE_ENDS = re.compile(r"[.!?;](?=\s|$)")
#: Words after a figure that find it too little, or too much. Of the other
#: side's figure they argue. Of its own offer, from the one who pays ("$600
#: feels a bit low"), or of its own price, from the one who is paid
#: ("$15,000 is steep"), they take the other side's part.
_FOUND = (
    r"^\s*(?:(?:an?|per)\s+(?:month|hour|year|week)\b|dollars?\b|bucks\b)?\s*(?:for\s+(?:[\w'-]+\s+){1,6}?)?"
    r"(?:[,.!—–-]\s*)?(?:(?:that|it|this|which)\s*)?(?:is|was|'s|seems|feels|sounds|looks|would\s+be)\s+"
    r"(?:(?:still|just|way|far|simply|really|much|too|a\s+bit|a\s+little|a\s+touch|pretty|rather|quite|kind\s+of"
    r"|sort\s+of|honestly|somewhat|slightly|on\s+the)\s+)*"
)
_FOUND_SMALL = re.compile(
    _FOUND + r"(?:low|light|short|thin|small|cheap|stingy|tight)\b(?!\s+(?:end|side|ask|step|price|change|move)\b)",
    re.IGNORECASE,
)
_FOUND_LARGE = re.compile(
    _FOUND + r"(?:(?:high|steep|expensive|pricey|hefty)\b(?!\s+(?:end|side|price)\b)"
    r"|a\s+(?:lot|stretch)(?=\s*(?:$|[.,;!?—–-]|(?:for|to)\b)))",
    re.IGNORECASE,
)
#: Said as something granted, the figure stands: "I know $600 is low, but it's what I have".
_GRANTS_IT = re.compile(
    r"\b(?:know|reali[sz]e|understand|aware|may|might|admit|granted|sure|get\s+(?:that|it))\b", re.IGNORECASE
)
_GOES_ON = re.compile(
    r"\b(?:but|though|still|however|yet|granted|i\s+(?:know|admit|reali[sz]e|get\s+(?:that|it)|understand))\b",
    re.IGNORECASE,
)


def _takes_their_part(text: str, amount: Amount, pays: bool) -> bool:
    """Whether the character finds its own figure wanting: ``amount``, which it is to pay or to be paid."""
    found = (_FOUND_SMALL if pays else _FOUND_LARGE).match(text[amount.end:amount.end + 110])
    if found is None or _GRANTS_IT.search(_clause_before(text, amount.start, 0)):
        return False
    after = amount.end + found.end()
    stop = _SENTENCE_ENDS.search(text, after)
    return not _GOES_ON.search(text[after:stop.start() if stop is not None else len(text)])


def _turned_down(text: str, amount: Amount, until: Optional[int] = None, pays: Optional[bool] = None) -> bool:
    """Whether the character's ``text`` says ``amount`` only to refuse it.

    ``until`` is where the next figure of the text starts: a refusal after
    that is of another figure. ``pays`` says which side of the deal the
    character is on, where the figure is its own and the side is known.
    """
    if npc_commits(text, amount):
        return False
    before = _clause_before(text, amount.start, 0)
    phrase = before[before.rfind(",") + 1:]
    if (
        _REFUSED_BEFORE.search(phrase)
        and not _BOUND_BEFORE.search(phrase) and not _CANNOT_REFUSE.search(phrase)
    ):
        return True
    if _REFUSED_AFTER.match(text[amount.end:amount.end + 70]):
        return True
    if pays is not None and _takes_their_part(text, amount, pays):
        return True
    # In the rest of the figure's own sentence, or the one after it.
    stops = [found.end() for found in _SENTENCE_ENDS.finditer(text, amount.end)][:2]
    end = stops[-1] if len(stops) == 2 else len(text)
    return bool(_REFUSED_THAT.search(text[amount.end:end if until is None else min(end, until)]))


def _said_of(text: str, guard: NumberGuard, value: float) -> List[Tuple[Amount, Optional[int]]]:
    """Each place ``text`` says ``value``, with where the figure after it starts."""
    figures = [a for a in price_figures(text, guard, scale_small=True) if a.percent is None]
    return [
        (amount, next((later.start for later in figures if later.start >= amount.end), None))
        for amount in figures if same(amount.value, value)
    ]


def figure_put_forward(text: str, guard: NumberGuard, value: float, *, pays: Optional[bool] = None) -> bool:
    """Whether the character's ``text`` says ``value`` other than to turn it down.

    "I can do $15,000", a bare "$15,000." and "could you do $15,000?" put
    it forward. "I can't go to $15,000", "$15,000? No.", "$15,000 is too
    low" and "$15,000 is a lot. I'm not comfortable with that" only turn it
    down: a reply that says the ruling's figure that way has not made the
    ruling's move. ``pays`` is which side of the deal the character is on:
    "$600 feels a bit low", from the one who is to pay the $600, turns its
    own offer down.
    """
    return any(not _turned_down(text, amount, until, pays) for amount, until in _said_of(text, guard, value))


def figure_offered(text: str, guard: NumberGuard, value: float) -> bool:
    """Whether the character's ``text`` puts ``value`` forward as its own.

    ``figure_put_forward``, less the figure that is only said of the
    listener: "you're asking for $1,540 on twelve months, and I can't do
    that" offers no $1,540.
    """
    theirs = {amount.start for amount, _ in said_of_listener(text, guard) if same(amount.value, value)}
    return any(
        amount.start not in theirs and not _turned_down(text, amount, until)
        for amount, until in _said_of(text, guard, value)
    )


# "I'm sticking with $15,000", "our rate remains at $1,595", "it's still
# $15,000": what is said of a figure that has not moved.
_STAYS_BEFORE = re.compile(
    r"\b(?:(?P<kept>(?:keep(?:s|ing)?|leav(?:e|ing))\s+(?:it|this|that|things|(?:the|my|our)\s+\w+))"
    r"|remain(?:s|ing)?|stay(?:s|ing)?|stick(?:s|ing)?|stand(?:s|ing)?|hold(?:s|ing)?"
    r"|still(?:\s+(?:asking|offering|charging|paying|looking\s+at))?)"
    r"(?:\s+(?:firm|steady|fast|put|right|unchanged|the\s+line|my\s+ground))?(?:\s+(?:at|to|with|by|on|for))?"
    r"(?:\s+(?:my|the|our|that)(?:\s+\w+){1,2}?(?:\s+(?:of|at))?)?\s*$",
    re.IGNORECASE,
)
_STAYS_AFTER = re.compile(
    r"^(?:\s+(?:a|per|each)\s+\w+)?\s*(?:is\s+still\s+(?:my|the|our|where|what)\b|(?:still\s+)?(?:remains|stands|stays|holds)"
    r"(?=\s*(?:$|[.,;!?—–])|\s+(?:my|our|firm|unchanged|on\s+the\s+table|in\s+place"
    r"|the\s+(?:price|rent|offer|number|figure|rate|fee))\b))",
    re.IGNORECASE,
)
# "I'll come down to it", "bring it down", "a step down": the move, said.
_SAYS_IT_MOVES = re.compile(
    r"(?<!n't )(?<!not )(?<!never )\b(?:com(?:e|ing)|came|bring(?:ing)?|brought|drop(?:s|ped|ping)?|lower(?:ed|ing)?|reduc(?:e|ed|ing)"
    r"|cut(?:ting)?|knock(?:ed|ing)?|adjust(?:ed|ing)?|mov(?:e|ed|ing)|rais(?:e|ed|ing)|increas(?:e|ed|ing)|bump(?:ed|ing)?"
    r"|step(?:s|ped|ping)?|go(?:ing)?|went|tak(?:e|ing)|took|meet(?:ing)?)\b[^.!?$]{0,30}?\b(?:down|up|off|lower|higher|you)\b"
    r"|\b(?:down|up|lowered|reduced|raised|dropped)\s+(?:to|from)\b"
    r"|(?<!n't )(?<!not )(?<!never )\b(?:lower|reduce|drop|raise)\s+(?:it|that|(?:the|my|our)\s+\w+)\b"
    r"|\b(?:revised|new|updated|adjusted)\s+(?:price|rent|offer|number|figure|rate|fee)\b",
    re.IGNORECASE,
)


def stays_at(text: str, guard: NumberGuard, value: float, *, rising: bool) -> bool:
    """Whether the character's ``text`` speaks of ``value`` as where it already stood.

    For a figure it has only now moved to: "I'm holding to $15,000" and "my
    final offer remains $1,540" tell the player that nothing changed, and
    something has. Not once the reply has said the move ("I'll come down to
    $15,000, and I'm staying at $15,000"). ``rising``: the character is the
    one who pays, and "let's keep it at $1,000" sets a limit rather than
    holding to a price.
    """
    first = next(iter(_said_of(text, guard, value)), None)
    if first is None:
        return False
    amount, _ = first
    start = max((found.end() for found in _SENTENCE_ENDS.finditer(text, 0, amount.start)), default=0)
    end = next((found.end() for found in _SENTENCE_ENDS.finditer(text, amount.end)), len(text))
    before = _STAYS_BEFORE.search(text[start:amount.start])
    if before is not None and before.group("kept") and rising:
        before = None
    if before is None and _STAYS_AFTER.match(text[amount.end:end]) is None:
        return False
    return not _SAYS_IT_MOVES.search(text[:amount.start]) and not _SAYS_IT_MOVES.search(text[amount.end:end])


def ends_on(text: str, guard: NumberGuard, figure: float, before: float) -> Optional[float]:
    """Which of two figures the character's ``text`` leaves standing: ``figure`` or ``before``.

    ``figure`` is where the ruling puts the character, ``before`` where it
    stood. "My price is $15,500, but for you, $15,000" ends on $15,000:
    the new figure, said after the old one. "I can do $15,000. But
    honestly I'm staying at $15,500" ends on $15,500, whatever the
    ruling said. The old figure counts only where the reply commits to
    it now ("my price is", "I'm at", "it is"): "I was at $15,500" and
    "down from $15,500" say where the character has been. None when the
    reply says neither.
    """
    found: Optional[float] = None
    for amount in price_figures(text, guard, scale_small=True):
        if amount.percent is not None:
            continue
        if same(amount.value, figure):
            if not _turned_down(text, amount):
                found = float(figure)
        elif same(amount.value, before) and npc_commits(text, amount):
            found = float(before)
    return found


def npc_mentions(text: str, amount: Amount, *, joins_mention: bool = False) -> bool:
    """Whether the character's ``text`` only refers to ``amount``.

    "I can't do 13,000", "13,000 is too low", "you're at 13,000", "that
    13,000", "thirteen thousand?" and "the comps at 13,500" refer to a
    figure. "13,500." and "Okay, 13,500, final answer" put one forward. The
    engine lets a character refer to any figure on the table, and put forward
    only its own: a figure with nothing to say whose it is counts as put
    forward. ``joins_mention`` is True for the second figure of a range whose
    first was a mention ("between 13,500 and 14,200").
    """
    if joins_mention:
        return True
    before = _clause_before(text, amount.start, 0)
    phrase = before[before.rfind(",") + 1:]
    if _NPC_HEDGE.search(phrase):
        return True
    if _NPC_CITE_BEFORE.search(before) or _NPC_MENTION_BEFORE.search(before):
        return True
    return bool(_NPC_MENTION_AFTER.match(_after(text, amount, 70)))


def joins_range(text: str, previous: Optional[Amount], amount: Amount) -> bool:
    """Whether ``amount`` is the second figure of a range that ``previous`` opened."""
    return previous is not None and bool(_RANGE_JOIN.match(text[previous.end:amount.start]))


_RESTATE_BREAK = re.compile(r"[.!?;。！？]\s|\bbut\b|\band\b|\bor\b", re.IGNORECASE)


def restates(text: str, previous: Optional[Amount], amount: Amount) -> bool:
    """Whether ``amount`` follows ``previous`` closely enough to be it said again.

    "Twelve percent, $1,624": one figure, two ways of saying it. The caller
    checks that the two come to the same amount.
    """
    if previous is None:
        return False
    between = text[previous.end:amount.start]
    return len(between) <= 24 and not _RESTATE_BREAK.search(between)


#: "We came down $600", "I went up another 400": a change told, not made.
_TOLD_CHANGE = re.compile(
    r"\b(?:came|gone|went|come)\s+(?:down|up)\s+(?:(?:by|another|a\s+(?:full|whole|good)|about|nearly|almost|over|only|just)\s+)*\$?\s*$",
    re.IGNORECASE,
)


def relative_figures(text: str, guard: NumberGuard) -> List[Amount]:
    """The changes to a figure that ``text`` states: "500 off", "another 2 percent", "we came down 600"."""
    wanted = (PERCENT,) if guard.unit == "percent" else (MONEY, BARE)
    return [
        a for a in find_amounts(text, guard.scale)
        if a.kind in wanted and a.value > 0
        and (a.relative or (not a.small and _TOLD_CHANGE.search(text[max(0, a.start - 40):a.start]) is not None))
    ]


def percent_changes(text: str, guard: NumberGuard) -> List[Amount]:
    """Changes stated as a percentage where the figure is money: "10% off"."""
    if guard.unit == "percent":
        return []
    return [
        a for a in find_amounts(text, guard.scale)
        if a.relative and a.kind == PERCENT and a.value > 0
    ]


_NPC_SPLIT = re.compile(
    r"\b(?:split\s+(?:the\s+difference|it\s+down\s+the\s+middle|it)|"
    r"meet\s+(?:you\s+|me\s+)?(?:in\s+the\s+middle|half\s*-?\s*way)|go\s+half\s*-?\s*way|"
    r"halve\s+the\s+(?:gap|difference))\b",
    re.IGNORECASE,
)


_PROPOSAL = re.compile(r"\bwhy\s+(?:don't|not|can't|couldn't)\b", re.IGNORECASE)


def npc_splits(text: str) -> bool:
    """Whether the character proposes to split the difference: a figure nobody named."""
    for match in _NPC_SPLIT.finditer(text):
        # "Why don't we split it" proposes; "I don't split differences" refuses.
        before = _PROPOSAL.sub(" ", _clause_before(text, match.start(), 0))
        if not _NPC_HEDGE.search(before):
            return True
    return False


# ---------------------------------------------------------------------------
# Comparisons the character states
# ---------------------------------------------------------------------------

_UP_WORDS = r"(?:higher|more|above|over|greater|bigger|north\s+of)"
_DOWN_WORDS = r"(?:lower|less|below|under|cheaper|smaller|south\s+of|short\s+of)"
_COMPARATOR = re.compile(rf"\b(?:(?P<up>{_UP_WORDS})|(?P<down>{_DOWN_WORDS}))\b(?:\s+than)?", re.IGNORECASE)
_COPULA = r"(?:is|was|are|'s|comes\s+in|came\s+in|sits|seems|looks|sounds|would\s+be)"
#: The character's own figure, referred to and not stated.
_REF_OWN = (
    r"(?:(?:my|our|the)\s+(?:asking\s+)?(?:price|number|figure|ask|offer|rate|fee|quote|budget|rent)"
    r"|what\s+(?:i|we)(?:'m|\s+am|'re|\s+are)?\s+(?:asking|offering|paying|charging|quoting)(?:\s+for)?"
    r"|(?:i|we)(?:'m|\s+am|'re|\s+are)\s+(?:asking|offering|paying|charging)(?:\s+for)?"
    r"|(?:i|we)(?:'d|\s+had|\s+would\s+have)?\s+(?:hoped|asked|wanted)(?:\s+for)?"
    r"|(?:i|we)\s+(?:was|were)\s+(?:asking|hoping)(?:\s+for)?)"
)
#: Where the character started.
_REF_OPENING = (
    r"(?:(?:my|our|the)\s+(?:list(?:\s+price)?|sticker(?:\s+price)?|listing|original\s+(?:price|offer|quote))"
    r"|(?:what\s+)?(?:it|the\s+\w+)(?:'s|\s+is|\s+was)\s+listed\s+(?:for|at))"
)
#: The player's figure this turn, referred to and not stated.
_REF_OFFER = (
    r"(?:your\s+(?:offer|number|figure|bid|price|quote|rate|ask|counter|budget|proposal)"
    r"|(?:what\s+)?you(?:'re|\s+are|'ve|\s+have)?\s+(?:just\s+)?"
    r"(?:offering|asking|proposing|quoting|offered|asked|proposed|quoted|bid)(?:\s+for)?"
    r"|what\s+you\s+(?:want|wanted|said|named))"
)
#: The same with a verb where the "is" would be: "you're offering more
#: than ...", "I'm asking less than ...", "you're already over ...".
_STILL = r"(?:\s+(?:still|already|now|actually|really|just))*"
_LEFT_VERB = re.compile(
    r"(?:(?P<offer>\byou(?:'re|\s+are)" + _STILL +
    r"(?:\s+(?:offering|asking(?:\s+for)?|proposing|quoting|bidding|coming\s+in|at))?"
    r"|\byou(?:'ve|\s+have)?" + _STILL + r"\s+(?:offered|asked(?:\s+for)?|proposed|quoted|bid|come\s+in|came\s+in))"
    r"|(?P<own>\b(?:i|we)(?:'m|\s+am|'re|\s+are)" + _STILL +
    r"(?:\s+(?:asking(?:\s+for)?|offering|charging|quoting|at))?))"
    r"\s+(?P<mid>(?:[a-z']+\s+){0,3}?)$",
    re.IGNORECASE,
)
#: A comparison that claims nothing: asked for, wished for, or required.
_COMPARISON_UNSURE = re.compile(
    r"\b(?:if|unless|whether|need(?:s|ed)?\s+to|ha(?:s|ve|d)\s+to|must|should|wish|hop(?:e|ed|ing)|"
    r"want(?:s|ed)?|would\s+(?:need|have)\s+to)\b",
    re.IGNORECASE,
)
_LEFT_SIDE = re.compile(
    rf"(?:(?P<own>{_REF_OWN})|(?P<opening>{_REF_OPENING})|(?P<offer>{_REF_OFFER})"
    rf"|(?P<that>\b(?:that|this|it|which)))"
    rf"\s*(?P<cop>{_COPULA})\s+(?P<mid>(?:[a-z$0-9,.']+\s+){{0,4}}?)$",
    re.IGNORECASE,
)
#: "$600 is ...", "$600, which is ...", "$1,595 a month, and that's ...".
_FIGURE_COPULA = re.compile(
    r"^\s*(?:(?:an?|per)\s+(?:month|hour|year|week)\b\s*)?(?:,\s*)?"
    r"(?:(?:and\s+)?(?:which|that|it|this)\s*)?"
    rf"{_COPULA}\s+(?P<mid>(?:[a-z$0-9,.']+\s+){{0,4}}?)$",
    re.IGNORECASE,
)
_RIGHT_SIDE = re.compile(
    rf"^\s*(?:(?P<own>{_REF_OWN})|(?P<opening>{_REF_OPENING})|(?P<offer>{_REF_OFFER}))",
    re.IGNORECASE,
)
#: "... than $600", "... than my $600", "... than the list price of $15,500".
_RIGHT_FIGURE = re.compile(
    r"^\s*(?:(?:my|our|your|the)\s+(?:[a-z]+\s+){0,2}?(?:of\s+)?)?(?:about\s+|around\s+|roughly\s+)?\$?\s*$",
    re.IGNORECASE,
)
_NOT_WORD = re.compile(r"\b(?:not|n't|never|no|hardly|barely)\b|n't\b", re.IGNORECASE)

#: Where a sentence that has said something goes on to ask: "That's within the
#: range — does that work for you?", "It's below the comps, right?" Not in
#: "So that's within the range, is it?", which is all doubt.
_GOES_ON_TO_ASK = re.compile(
    r"\s*[—–;:]\s*|\s-+\s|,\s*(?!(?:is|are|was)\s+(?:it|that|they)\s*\?)(?=(?:(?:and|so|but)\s+)?(?:do|does|did|don't|doesn't|is|isn't|are|aren't|was|were|would"
    r"|wouldn't|could|can|will|won't|shall|should|have|has|what|how|why|when|where|who|right|okay|ok|deal|yes|no|fair)\b)",
    re.IGNORECASE,
)
_SENTENCE_ASKS = re.compile(
    r"^\W*(?:(?:so|and|but|well|okay|ok|now|then)\W+)*(?:do|does|did|is|are|was|were|would|could|can|will|shall|should"
    r"|have|has|what|how|why|when|where|who|which)\b",
    re.IGNORECASE,
)


def _asked_from(sentence: str) -> int:
    """Where the part of ``sentence`` that is asked starts: 0 when all of it is, its length when none is."""
    if not sentence.rstrip().endswith("?"):
        return len(sentence)
    start = 0
    for found in _GOES_ON_TO_ASK.finditer(sentence):
        start = found.end()
    return 0 if _SENTENCE_ASKS.match(sentence[:start]) else start


def false_comparison(
    text: str,
    guard: NumberGuard,
    *,
    own: Sequence[float],
    opening: Optional[float],
    offer: Optional[float],
) -> Optional[Tuple[float, str, float]]:
    """A comparison in ``text`` that the numbers contradict, or None.

    "9,000 is higher than my price", said of a price of 15,500, is the
    mistake a model makes when it is left to compare figures. A comparison is
    judged only when both of its sides are known: a figure written out, the
    character's own figure ("my price", "what I'm asking": any of ``own``),
    where it started ("the sticker": ``opening``) or the player's figure this
    turn ("your offer", "that": ``offer``). Anything else ("more than I paid",
    "lower than the place across town") is not this function's to judge.
    Returns (left, the comparing word, right) for the first false one.
    """
    figures = price_figures(text, guard, scale_small=True)
    asked = [
        (start + _asked_from(sentence), start + len(sentence)) for start, sentence in _sentence_spans(text)
    ]
    for match in _COMPARATOR.finditer(text):
        before = _clause_before(text, match.start(), 0)
        after = text[match.end():match.end() + 60]
        # A comparison asked, wished for or required claims nothing.
        if any(a <= match.start() < b for a, b in asked) or _COMPARISON_UNSURE.search(before):
            continue
        # The right-hand side: a reference, or the next figure.
        right: List[float] = []
        ref = _RIGHT_SIDE.match(after)
        if ref is not None:
            right = _resolve(ref, own, opening, offer)
        else:
            nxt = next((a for a in figures if a.start >= match.end()), None)
            if nxt is not None and _RIGHT_FIGURE.match(text[match.end():nxt.start]):
                right = [nxt.value]
        if not right:
            continue
        # The left-hand side: a reference or a figure, then "is".
        left: List[float] = []
        middle = ""
        ref = _LEFT_SIDE.search(before)
        verb = _LEFT_VERB.search(before) if ref is None else None
        if ref is not None:
            if ref.group("that"):
                # "That", "it" and "which" are the figure just said; with
                # none said, what the player put forward.
                at = match.start() - len(before) + ref.start("that")
                said = [a for a in figures if a.end <= at]
                near = said[-1] if said else None
                if near is not None and len(_SENTENCE_STOP.findall(text[near.end:at])) <= 1:
                    left = [near.value]
                elif offer is not None:
                    left = [offer]
            else:
                left = _resolve(ref, own, opening, offer)
            middle = ref.group("mid") or ""
            if _NOT_WORD.search(ref.group("cop") or ""):
                continue
        elif verb is not None:
            left = _resolve(verb, own, opening, offer)
            middle = verb.group("mid") or ""
        else:
            clause_start = match.start() - len(before)
            for amount in reversed([a for a in figures if a.end <= match.start() and a.start >= clause_start]):
                tail = _FIGURE_COPULA.match(text[amount.end:match.start()])
                if tail is not None:
                    left, middle = [amount.value], tail.group("mid") or ""
                    break
        if not left or _NOT_WORD.search(middle) or _NOT_WORD.search(before[-12:]):
            continue
        up = match.group("up") is not None
        holds = any((a - b > 0.005) if up else (b - a > 0.005) for a in left for b in right)
        differ = any(abs(a - b) > 0.005 for a in left for b in right)
        if differ and not holds:
            return left[0], match.group(0).strip().lower(), right[0]
    return None


def _resolve(
    ref: "re.Match[str]", own: Sequence[float], opening: Optional[float], offer: Optional[float]
) -> List[float]:
    named = ref.groupdict()
    if named.get("own"):
        return [float(v) for v in own]
    if named.get("opening"):
        return [float(opening)] if opening is not None else []
    if named.get("offer"):
        return [float(offer)] if offer is not None else []
    return []


def _sentence_spans(text: str) -> List[Tuple[int, str]]:
    """Each sentence of ``text`` with where it starts."""
    out: List[Tuple[int, str]] = []
    cursor = 0
    for sentence in split_sentences(text):
        out.append((cursor, sentence))
        cursor += len(sentence)
    return out


# ---------------------------------------------------------------------------
# Where a figure stands against the range both sides argue from
# ---------------------------------------------------------------------------

WITHIN = "within"
OUTSIDE = "outside"
ABOVE = "above"
BELOW = "below"
AT_TOP = "at the top of"
AT_BOTTOM = "at the bottom of"


def place_in_range(value: float, span: Tuple[float, float]) -> str:
    """Where ``value`` stands against ``span``: above it, below it, or within it, its ends included."""
    low, high = span
    if value - high > 0.005:
        return ABOVE
    if low - value > 0.005:
        return BELOW
    return WITHIN


def stands_in_range(value: float, span: Tuple[float, float]) -> str:
    """The same, with the two ends told apart: at the top of it, at the bottom of it."""
    low, high = span
    place = place_in_range(value, span)
    if place != WITHIN:
        return place
    return AT_TOP if same(value, high) else AT_BOTTOM if same(value, low) else WITHIN


def _stands(value: float, span: Tuple[float, float], said: str) -> bool:
    """Whether ``value`` stands where ``said`` puts it against ``span``.

    "The bottom of the market" and "the low end of the range" are true of a
    figure in the lower half of the range, "the top" and "the high end" of
    one in the upper half; a figure outside the range is at neither end.
    """
    place = place_in_range(value, span)
    if said == OUTSIDE:
        return place != WITHIN
    if said in (WITHIN, ABOVE, BELOW):
        return place == said
    if place != WITHIN:
        return False
    middle = (span[0] + span[1]) / 2.0
    return value <= middle + 0.005 if said == AT_BOTTOM else value >= middle - 0.005


#: The range, named and not stated: "the range", "market range", "what
#: comparable Civics sell for". Somebody's own range ("my range", "your
#: range") is another thing, and so is "a range".
_RANGE_NAME = (
    r"(?:(?:(?!(?:my|our|your|a|an)\b)[a-z']+\s+){0,5}?"
    # "The range I can work with" is the speaker's own.
    r"(?:range(?!\s+(?:that\s+)?(?:i|we)(?:'m|'re|'d|\s+(?:am|are|can|could|would))\b)|market|comparables?|comps)\b"
    # "what similar units go for", "comparable cars", "other listings"
    r"|(?:what\s+)?(?:the\s+)?(?:similar|comparable|other)\s+(?:[a-z-]+\s+){0,2}?"
    r"(?:units?|apartments?|places?|flats?|rentals?|cars?|civics?|listings?|ones|models?|buildings?)\b)"
)
_RANGE_CLAIM = re.compile(
    r"\b(?:(?P<within>within|inside|in\s+line\s+with"
    r"|in(?=\s+(?:the|that|this)\s+(?:[a-z]+\s+){0,2}range\b))"
    r"|(?P<outside>outside(?:\s+of)?|out\s+of\s+(?:line|step)\s+with"
    r"|out\s+of(?=\s+(?:the|that|this)\s+(?:[a-z]+\s+){0,2}range\b))"
    r"|(?P<above>above|over|beyond|higher\s+than|more\s+than|north\s+of)"
    r"|(?P<below>below|under|beneath|lower\s+than|less\s+than|cheaper\s+than|south\s+of)"
    # "The bottom of the market", "at the low end of the comps", "the lowest comparable Civics go for".
    r"|(?P<low>(?:(?:at|near|toward|towards)\s+)?the\s+(?:very\s+|absolute\s+)?"
    r"(?:(?:bottom|floor|low(?:er)?\s+end|low\s+side)\s+of|lowest|least|cheapest))"
    r"|(?P<high>(?:(?:at|near|toward|towards)\s+)?the\s+(?:very\s+|absolute\s+)?"
    r"(?:(?:top|ceiling|peak|high(?:er)?\s+end|upper\s+end|high\s+side)\s+of|most|highest)))\s+" + _RANGE_NAME,
    re.IGNORECASE,
)
#: The same with the range named first: "the market floor", "the market's
#: ceiling", "where the comps top out".
_RANGE_END_CLAIM = re.compile(
    r"\b(?:market|comps?|comparables?)(?:'s)?\s+(?:(?P<low>floor|bottom|low)|(?P<high>ceiling|top|high|peak))\b",
    re.IGNORECASE,
)
#: "That's still within ...", "my price is well above ...": a figure referred
#: to, then where it stands. Or the figure as the object: "I've kept it in
#: line with ...", "that puts us above ...".
_RANGE_SUBJECT = re.compile(
    rf"(?:(?:(?P<own>{_REF_OWN}|\b(?:this|that|the)\s+(?:car|civic|one|vehicle|unit|apartment|place))"
    rf"|(?P<opening>{_REF_OPENING})|(?P<offer>{_REF_OFFER})"
    rf"|(?P<that>\b(?:that|this|it|which)))\s*(?:{_COPULA})"
    r"|\b(?:keep(?:s|ing)?|kept|put(?:s|ting)?|pric(?:ed|ing))\s+(?:it|that|this|us|me))"
    rf"\s+(?P<mid>(?:[a-z']+\s+){{0,4}}?)$",
    re.IGNORECASE,
)
#: "... down to $14,600, but still within the range", "Still a bit above
#: where comparables sell": said of the figure just stated.
_RANGE_ELLIPSIS = re.compile(
    r"(?:^\W*|(?:\b(?:but|and|yet|though)|[,—–-])\s+)"
    r"(?:(?:still|well|just|right|also|now|comfortably|squarely|a\s+bit|a\s+little|a\s+touch|a\s+hair|slightly"
    r"|somewhat|way|far|quite|even|only|admittedly|honestly|sure|yes|okay|ok)\s+){0,3}$",
    re.IGNORECASE,
)
#: What may follow such a claim when the figure it is about was stated in an
#: earlier sentence: the end of its clause. "... above where comparables
#: sell, but I'll take that" places the price; "within the market range
#: you'll find rough ones" places something else.
_RANGE_CLAIM_ENDS = re.compile(
    # "... the range of comparable Civics", "... of what they sell for"
    r"^(?:\s+(?:of|for)(?:\s+(?!(?:but|and|though|so|which|you|i|we)\b)[a-z']+){1,6}?(?=\s*(?:$|[.,;!—–-])))?"
    r"\s*(?:(?:are\s+|is\s+)?(?:sell(?:s|ing)?|sold|go(?:es|ing)?|run(?:s|ning)?|sit(?:s|ting)?|stand(?:s|ing)?"
    r"|land(?:s|ing)?|are|is)(?:\s+(?:for|at|now|right\s+now|today|these\s+days|around\s+here))*)?"
    r"\s*(?:$|[.,;!—–-]|(?:but|and|though|so|which)\b)",
    re.IGNORECASE,
)
#: Words that take the claim back, hand it to the player, or make it one
#: about what the thing is worth and not where its price stands.
_RANGE_NOT_CLAIMED = re.compile(
    r"\b(?:not|never|no|nowhere|hardly|barely|far\s+from|worth)\b|n't\b"
    r"|\byou\s+(?:say|said|think|thought|mean|claim|claimed|believe)\b",
    re.IGNORECASE,
)
#: "That's not within the range": a claim too. "Not far above it" is not one to judge.
_PLAINLY_NOT = re.compile(r"^\W*(?:(?:still|really|actually|just)\s+)?not\s*$", re.IGNORECASE)
_RANGE_UNSURE = re.compile(r"\b(?:if|unless|whether|assuming|suppose|supposing)\b", re.IGNORECASE)
#: Where the clause of a claim ends: an "if" past it hangs something else.
_CLAIM_BREAK = re.compile(r"[,;:—–]|\s-\s|\b(?:but|and|though|although|yet|so)\b", re.IGNORECASE)
#: The range said to be where the figure just stated is: "$15,000. The comps
#: are around there", "the market supports it". That puts the figure in it.
_RANGE_BACKS = re.compile(
    r"\b(?:market|comps?|comparables?|(?:comparable|similar)\s+[a-z]+)(?:\s+(?:data|value|numbers?))?\s*"
    r"(?:(?:still|clearly|really|actually|pretty\s+much|more\s+or\s+less|also|all)\s+)*"
    r"(?:(?:is|are|'s|'re|runs?|sits?|sells?|lands?|comes?\s+in|(?:is|are)\s+(?:selling|going|running|sitting))\s+"
    r"(?:(?:right|just|about|around|near|close\s+to|at|for|in)\s+)+"
    r"(?:there|that)(?!\s+(?:[a-z]+\s+){0,2}?(?:range|bracket|band)\b)"
    r"|(?:supports?|backs?(?:\s+up)?|justif(?:y|ies)|bears?(?:\s+out)?|agrees?\s+with|confirms?)\s+"
    r"(?:it|that|this|(?:that|this)\s+(?:price|number|figure|rent|rate|offer)|(?P<mine>(?:my|our)\s+(?:price|number|figure|rent|rate|offer)))\b"
    r"(?!\s+(?:[a-z]+\s+){0,2}?(?:range|bracket|band)\b))",
    re.IGNORECASE,
)


#: What others go for, said as a figure: "comparable Civics are going for",
#: "the comps are at", "blue book is", "the market rate for this unit is".
_MARKET_AT = re.compile(
    r"\b(?:comps?|comparables?|listings|(?:the\s+)?market(?:\s+(?:values?|prices?|rates?|rents?|average))?|(?:kelley\s+)?blue\s+book(?:\s+value)?"
    r"|kbb|edmunds|(?:the\s+)?going\s+rate|(?:the\s+)?average(?:\s+(?:price|rent))?|book\s+value"
    r"|(?:similar|comparable|other|most)\s+(?:[a-z-]+\s+){0,2}?"
    r"(?:units?|apartments?|places?|flats?|rentals?|cars?|civics?|listings?|ones|models?|buildings?))"
    r"(?:\s+(?:around\s+here|nearby|in\s+(?:the|this)\s+[a-z]+|like\s+(?:this|it|that)(?:\s+one)?|out\s+there|right\s+now|today"
    r"|(?:on|for)\s+(?:this|that|it|a|these|your|one)(?:\s+[a-z-]+){0,2}?))*"
    r"(?:'s|'re|\s+(?:(?:all|still|usually|typically|generally|mostly|currently|now|also|both|often|really|actually|already)\s+)*"
    r"(?:(?:is|are)(?:\s+(?:all|still|usually|typically|generally|mostly|currently|now|also|both|often|really|actually|already))*"
    r"(?:\s+(?:selling|going|running|sitting|renting|listed|listing|priced|asking|coming\s+in))?"
    r"|runs?|sits?|sells?|goes|go|rents?|lists?|lands?|says?|comes?\s+in|puts?\s+(?:it|this|them)))"
    r"(?:\s+(?:at|for|in|around|about|near|close\s+to|right|just|roughly|well|between|from|up\s+to))*\s*\$?\s*$",
    re.IGNORECASE,
)
_RANGE_GOES_ON = re.compile(r"^\s*(?:dollars?\s+)?(?:to|and|or|through|up\s+to|-|–|—)\s*\$?\s*$", re.IGNORECASE)


def market_said(text: str, guard: NumberGuard) -> List[Amount]:
    """The figures ``text`` gives as what others go for: "Comparable Civics are going for $15,000."

    A question gives none, nor does a line that hands the claim to the
    player ("you say the comps are at") or hangs it on an "if".
    """
    figures = price_figures(text, guard)
    out: List[Amount] = []
    cursor = 0
    for sentence in split_sentences(text):
        start, cursor = cursor, cursor + len(sentence)
        asked = _asked_from(sentence)
        last: Optional[Amount] = None
        for amount in figures:
            if not start <= amount.start < cursor or amount.start - start >= asked:
                continue
            lead = text[start:amount.start]
            if last is not None and _RANGE_GOES_ON.match(text[last.end:amount.start]):
                out.append(amount)
                last = amount
                continue
            last = None
            if (
                _MARKET_AT.search(lead)
                and not _RANGE_NOT_CLAIMED.search(lead) and not _RANGE_UNSURE.search(lead)
            ):
                out.append(amount)
                last = amount
    return out


def _own_clause(sentence: str, start: int, end: int) -> str:
    """The clause of ``sentence`` that holds ``start`` to ``end``."""
    first = 0
    for found in _CLAIM_BREAK.finditer(sentence, 0, start):
        first = found.end()
    after = _CLAIM_BREAK.search(sentence, end)
    return sentence[first:after.start() if after is not None else len(sentence)]


def false_range_claim(
    text: str,
    guard: NumberGuard,
    span: Tuple[float, float],
    *,
    own: Optional[float],
    before: Optional[float] = None,
    opening: Optional[float] = None,
    offer: Optional[float] = None,
) -> Optional[Tuple[float, str]]:
    """A figure ``text`` puts where it does not stand against ``span``, or None.

    "$14,600 ... still within the range of what comparable Civics sell for",
    said of a range that tops out at $14,200: every figure in the sentence is
    a true one, and the sentence is false. A claim puts a figure "within",
    "outside", "above" or "below" the range, or at one end of it ("the bottom of the
    market", "the market floor"), with the range named in words ("the
    range", "the market", "the comps"). The figure is one written out; the character's own ("my
    price": ``own``, or ``before`` this reply's move while the new figure is
    still unsaid); where it started (``opening``); the player's (``offer``);
    or "that" and "it", which are the last figure the reply stated. A claim
    asked, or hung on an "if", is no claim, and one denied outright ("that's
    not within the range") is the opposite one. Returns the figure and
    where the text puts it, for the first claim that is true of no figure it
    could be about.
    """
    figures = price_figures(text, guard)
    cursor = 0
    for sentence in split_sentences(text):
        start, cursor = cursor, cursor + len(sentence)
        asked = _asked_from(sentence)
        for match in (
            *_RANGE_CLAIM.finditer(sentence), *_RANGE_END_CLAIM.finditer(sentence), *_RANGE_BACKS.finditer(sentence),
        ):
            if match.start() >= asked:
                continue
            clause = _own_clause(sentence, match.start(), match.end())
            if _RANGE_UNSURE.search(clause):
                continue
            at = start + match.start()
            lead = sentence[:match.start()]
            stated = [a for a in figures if a.end <= at]
            # What "that" and "it" point at: the last figure stated, the ends
            # of the range aside ("comps run 13,500 to 14,200, and it's above
            # that range") unless one of them is the character's own figure.
            pointed = next(
                (
                    a.value for a in reversed(stated)
                    if (own is not None and same(a.value, own))
                    or not any(same(a.value, end) for end in span)
                ),
                None,
            )
            mine = [float(own)] if own is not None else []
            if before is not None and not any(own is not None and same(a.value, own) for a in stated):
                mine.append(float(before))
            if match.re is _RANGE_BACKS:
                # Held to the character's own figure, which is the one it
                # would have the market say.
                about = mine if match.group("mine") else [
                    value for value in mine[:1] if pointed is not None and same(pointed, value)
                ]
                if about and not _RANGE_NOT_CLAIMED.search(clause) and not any(
                    _stands(value, span, WITHIN) for value in about
                ):
                    return about[0], WITHIN
                continue
            words = mid = ""
            about = []
            subject = _RANGE_SUBJECT.search(lead)
            if subject is not None:
                phrase = lead[:subject.start()].rsplit(",", 1)[-1][-40:]
                mid = subject.group("mid") or ""
                words = mid + " " + phrase
                if _RANGE_NOT_CLAIMED.search(phrase):
                    mid = ""
                if subject.group("own"):
                    about = mine
                elif subject.group("opening"):
                    about = [float(opening)] if opening is not None else []
                elif subject.group("offer"):
                    about = [float(offer)] if offer is not None else []
                elif pointed is not None:
                    about = [pointed]
                else:
                    about = mine + ([float(offer)] if offer is not None else [])
            else:
                here = [a for a in stated if a.start >= start]
                for amount in reversed(here):
                    tail = _FIGURE_COPULA.match(text[amount.end:at])
                    if tail is not None:
                        about, words = [amount.value], tail.group("mid") or ""
                        mid = words
                        break
                else:
                    # With no figure in the sentence, the claim has to be a
                    # clause of its own to be about the price.
                    apart = here or _RANGE_CLAIM_ENDS.match(sentence[match.end():])
                    if apart and _RANGE_ELLIPSIS.search(lead):
                        about = [pointed] if pointed is not None else mine
            found = match.groupdict()
            said = next(
                place for key, place in (
                    ("within", WITHIN), ("outside", OUTSIDE), ("above", ABOVE), ("below", BELOW),
                    ("low", AT_BOTTOM), ("high", AT_TOP),
                ) if found.get(key)
            )
            if not about:
                continue
            if _RANGE_NOT_CLAIMED.search(words):
                if (
                    _PLAINLY_NOT.match(mid) and said not in (AT_BOTTOM, AT_TOP)
                    and all(_stands(value, span, said) for value in about)
                ):
                    return about[0], f"not {said}"
                continue
            if not any(_stands(value, span, said) for value in about):
                return about[0], said
    return None


# ---------------------------------------------------------------------------
# What a stage holds back
# ---------------------------------------------------------------------------

_NOT_AFTER = re.compile(
    r"^[^.!?;]{0,40}?\b(?:isn't|is\s+not|aren't|are\s+not|won't|will\s+not|wouldn't|can't|cannot|"
    r"not\s+(?:possible|available|an\s+option|something)|no\s+longer|off\s+the\s+table|out\s+of\s+the\s+question)\b",
    re.IGNORECASE,
)
_NOT_YET = re.compile(
    r"\b(?:not|never|no|without|don't|doesn't|didn't|won't|wouldn't|can't|cannot|couldn't|shouldn't|"
    r"isn't|aren't|wasn't|unable|if|unless|until|once|before|after|when|whether|instead\s+of|rather\s+than)\b",
    re.IGNORECASE,
)
_PLAYERS_WORDS = re.compile(
    r"\b(?:you(?:'re|\s+are|\s+were|'d|\s+would)?\s+(?:want|wanted|ask|asked|asking|hoping|hoped|mention|"
    r"mentioned|say|said|request|requested|looking|expect|expected|like|need|needed|prefer|preferred)"
    r"|your\s+(?:request|question|ask))\b",
    re.IGNORECASE,
)


def says_withheld(text: str, phrases: Sequence[str]) -> Optional[str]:
    """The first of ``phrases`` the character's ``text`` grants, or None.

    A stage names what the character does not grant yet ("refund",
    "replacement"). Saying the word is not granting it: a question ("are you
    after a refund?"), a refusal ("I can't offer a refund", "a refund isn't
    possible"), a condition ("once I see the receipt") and the player's own
    request said back ("you asked for a refund") all pass. Anything else that
    says it is taken as granting it.
    """
    for sentence in split_sentences(straighten(text)):
        if sentence.rstrip().endswith("?"):
            continue
        folded = fold(sentence)
        for phrase in phrases:
            for match in _phrase_pattern(phrase).finditer(folded):
                clause_start = 0
                for found in _CLAUSE_BREAK.finditer(folded[:match.start()]):
                    clause_start = found.end()
                before = _HARMLESS_NO.sub(" ", folded[clause_start:match.start()])
                if _NOT_YET.search(before) or _PLAYERS_WORDS.search(before):
                    continue
                if _NOT_AFTER.match(folded[match.end():]):
                    continue
                return phrase
    return None


_FIRST_PERSON = re.compile(r"\b(?:i|we|let\s+me|let's|lets)\b", re.IGNORECASE)

#: What a change to a figure is doing in the character's line.
MOVES, MOVED, REFUSES, DESCRIBES = "moves", "moved", "refuses", "describes"
#: "I've already come down", "we came up": a step already taken, and a claim
#: about it. Not "I've got to take", "I came to knock".
_ALREADY_MOVED = re.compile(
    r"\b(?:i|we)(?:(?:'ve|\s+have)(?:\s+(?:already|just|even|only|now))*\s+"
    r"(?:come|gone|knocked|taken|dropped|cut|shaved|lowered|reduced|brought|given|moved|raised|added|bumped|increased|trimmed)"
    r"|(?:\s+(?:already|just|even|only))*\s+"
    r"(?:came|went|knocked|took|dropped|shaved|lowered|reduced|brought|gave|moved|raised|added|bumped|increased|trimmed))\b",
    re.IGNORECASE,
)


def npc_change(text: str, amount: Amount) -> str:
    """What the character's line does with the change ``amount``.

    "I'll knock 500 off" and "let me take another 200 off" MOVE the figure.
    "I can't knock 500 off" REFUSES to, and moves nothing. "You're 2,000
    under my price" DESCRIBES the distance between two figures.
    """
    before = _clause_before(text, amount.start, 0)
    if _NPC_HEDGE.search(before):
        return REFUSES
    if _ALREADY_MOVED.search(before):
        return MOVED
    if _I_AM_AWAY.search(before):
        return DESCRIBES  # "I'm $400 over the top of the range"
    return MOVES if _FIRST_PERSON.search(before) else DESCRIBES


_US_AFTER = re.compile(
    r"^\s*(?:dollars?|bucks?)?\s*(?:apart|between\s+(?:us|the\s+two\s+of\s+us|our\s+(?:numbers|figures|offers|prices)))\b", re.IGNORECASE
)
_SHORT_AFTER = re.compile(
    r"^\s*(?:dollars?|bucks?)?\s*(?:short|away|shy|off|under|below|lower|less|over|above|higher|too\s+(?:low|high))\b", re.IGNORECASE
)
_NEAR = r"(?:(?:still|only|just|about|around|roughly|a\s+good|at\s+least|now|already|currently|another|by)\s+)*\$?\s*$"
_I_AM_AWAY = re.compile(r"\b(?:i|we)(?:'m|'re|\s+am|\s+are)\s+" + _NEAR, re.IGNORECASE)
_YOU_ARE_OFF = re.compile(r"\byou(?:'re|\s+are)\s+" + _NEAR, re.IGNORECASE)
_GAP_IS = re.compile(r"\b(?:gap|difference|distance)(?:\s+between\s+us)?\s+(?:is|of)\s+" + _NEAR, re.IGNORECASE)
_COME_UP_BY = re.compile(r"(?:^|\byou\b[^,;]*?\s|[,;:]\s*)(?:come|go)\s+(?:up|down)\s+" + _NEAR, re.IGNORECASE)
#: The distance is measured from something that is not the character's figure.
_FROM_ELSEWHERE = re.compile(
    r"\b(?:market|range|comps?|comparables?|similar|other|others|listings?|listed|list|sticker|asking|original|first|started|opening|paid|worth|value)\b",
    re.IGNORECASE,
)


_FROM_THE_FIRST = re.compile(r"\b(?:sticker|list(?:ing|ed)?|asking|original|first|started|opening|renewal\s+notice|notice)\b", re.IGNORECASE)
_FROM_THE_MARKET = re.compile(
    r"\b(?:market|range|comps?|comparables?|(?:similar|comparable|other)\s+[a-z]+|listings)\b", re.IGNORECASE
)
_YOU_STAND = re.compile(r"\b(?:you(?:'re|\s+are)|your\s+(?:offer|number|price|figure)(?:'s|\s+is)|that\s+puts\s+you)\b", re.IGNORECASE)


def measured_from(text: str, amount: Amount) -> Tuple[str, bool]:
    """What the distance ``amount`` is measured from, and whether it is the listener's figure that is measured.

    "You're $300 under the bottom of the market" gives ("low", True),
    "that's $400 above the market" ("high", False), "that's $900 off the
    sticker" ("first", False). "" is none of these.
    """
    after = re.split(r"[.!?;,]", text[amount.end:amount.end + 70], maxsplit=1)[0]
    if _FROM_THE_MARKET.search(after):
        if re.search(r"\b(?:bottom|floor|low(?:er)?\s+end|low|lowest|cheapest)\b", after, re.IGNORECASE):
            base = "low"
        elif re.search(r"\b(?:top|ceiling|high(?:er)?\s+end|high|highest|peak)\b", after, re.IGNORECASE):
            base = "high"
        else:
            base = "high" if re.search(r"\b(?:over|above|higher|more)\b", after, re.IGNORECASE) else "low"
    else:
        base = "first" if _FROM_THE_FIRST.search(after) else ""
    return base, _YOU_STAND.search(_clause_before(text, amount.start, 0)) is not None


def between_us(text: str, guard: NumberGuard) -> List[Amount]:
    """The sums ``text`` gives as the distance between the two sides: "we're $500 apart", "you're $500 short".

    A question gives none, and neither does a denial. "You're $500 under the
    market" measures from somewhere else.
    """
    if guard.unit == "percent":
        return []
    out: List[Amount] = []
    for amount in find_amounts(text, guard.scale):
        if amount.kind not in (MONEY, BARE) or amount.small or amount.value <= 0:
            continue
        before = _clause_before(text, amount.start, 0)
        after = text[amount.end:amount.end + 70]
        if _NEGATION.search(before) or _ends_in_question(text, amount.start):
            continue
        near = re.split(r"[.!?;,]", after, maxsplit=1)[0]
        if _US_AFTER.match(after) or _GAP_IS.search(before) or (
            not _FROM_ELSEWHERE.search(near)
            and ((_YOU_ARE_OFF.search(before) and _SHORT_AFTER.match(after)) or _COME_UP_BY.search(before))
        ):
            out.append(amount)
    return out


_STANDS_FIRM = re.compile(
    r"\b(?:not\s+(?:moving|budging|changing|going\s+(?:any\s+)?(?:lower|higher|further))|"
    r"(?:won't|can't|cannot|not\s+going\s+to)\s+(?:move|budge|go\s+(?:any\s+)?(?:lower|higher|further)|"
    r"do\s+(?:any\s+)?better|come\s+(?:down|up))|firm|stays?\s+(?:where|at|put)|staying\s+(?:where|at|put)|"
    r"as\s+(?:low|high|far)\s+as\s+(?:i|we)\s+(?:can\s+)?go|no\s+(?:room|wiggle\s+room))\b",
    re.IGNORECASE,
)


def stands_firm(text: str) -> bool:
    """Whether the character's ``text`` refuses to move: "I'm not budging", "that's firm"."""
    return bool(_STANDS_FIRM.search(text))


_OWN_FIGURE = r"(?:my|our)\s+(?:(?:own|current|standing|latest|last|best|final)\s+)*(?:offer|price|rent|fee|figure|rate|number)"
_STILL_OFFERS = re.compile(
    rf"\b{_OWN_FIGURE}\s+(?:(?:is\s+)?still\b|remains?\b|stays?\b|stands?\b|holds?\b)"
    rf"|\b(?:remains?|is\s+still|that's\s+still)\s+{_OWN_FIGURE}\b",
    re.IGNORECASE,
)
_CLOSES = re.compile(
    r"\b(?:agree[ds]?|agreement|accept(?:s|ed|ing)?|deal|confirm(?:s|ed|ing)?|settled|done|yours|sold|"
    r"paperwork|sign(?:ed)?|thank|thanks|great|perfect|wonderful|excellent)\b",
    re.IGNORECASE,
)


#: The deal left to be made, to somebody who has just made it: "I remain open
#: to discussing this", "I understand you're considering the longer lease".
_LEFT_OPEN = re.compile(
    r"\b(?:remain|stay|am|are|be|i'm|we're)\s+(?:still\s+|always\s+)?open\s+to\b"
    r"|\b(?:discuss|talk|explore|revisit|negotiate|reconsider)(?:ing)?\s+(?:(?:this|it|that|about\s+it|the\s+\w+)\s+)?"
    r"(?:further|again|more|later)\b"
    r"|\b(?:another|other|different|alternative)\s+(?:options?|terms?|figures?|numbers?|arrangements?|proposals?)\s+in\s+mind\b"
    r"|\byou(?:'re|\s+are)\s+(?:still\s+|also\s+)?(?:considering|weighing|thinking\s+(?:about|of|it)|looking\s+(?:at|for)"
    r"|interested\s+in|leaning)\b"
    r"|\bif\s+you(?:'d|\s+would)?\s+(?:like\s+to\s+|want\s+to\s+|decide\s+to\s+)?"
    r"(?:proceed|accept|agree|move\s+forward|go\s+ahead|reconsider|discuss)\b"
    r"|\bif\s+(?:that|this|it)\s+(?:works|suits|sounds|is\s+(?:acceptable|okay|ok|fine))\b"
    r"|\blet\s+me\s+know\s+(?:if|whether)\s+(?:that|this|it|you(?:'d|'re|\s+would|\s+are)?\s+"
    r"(?:like|accept|agree|okay|ok|willing|interested|ready))\b",
    re.IGNORECASE,
)
#: ...or asked for once more.
_ASKS_AGAIN = re.compile(
    r"\b(?:does|would|will|did)\s+(?:that|this|it)\s+(?:work|suit|do)\b"
    r"|\bis\s+(?:that|this|it)\s+(?:ok|okay|acceptable|fine|fair|all\s+right|alright|agreeable)\b"
    r"|\b(?:shall|should|can|could)\s+we\s+(?:proceed|go\s+ahead|move\s+forward|settle|agree|call)\b"
    r"|\b(?:would|will|can|could|do)\s+you\s+(?:like\s+to\s+|want\s+to\s+|be\s+willing\s+to\s+)?"
    r"(?:proceed|accept|agree|go\s+ahead|take\s+(?:it|that)|do\s+(?:it|that)|consider)\b",
    re.IGNORECASE,
)


def still_offers(text: str) -> bool:
    """Whether a sentence of the character's ``text`` treats a deal just made as one still to make.

    "But my final offer remains $1,552 a month", to a tenant who has just
    taken it, sounds like a no; so do "I remain open to discussing this
    further" and "do we have a deal?". "$13,900, that's my final number.
    Let's get the paperwork done" and "my price stays $15,500, as agreed"
    do not.
    """
    for sentence in split_sentences(straighten(text)):
        if _is_question(sentence):
            if _DEAL_ASKED.search(fold(sentence).rstrip("\"')] ")) or _ASKS_AGAIN.search(sentence):
                return True
        elif not _CLOSES.search(sentence) and (_STILL_OFFERS.search(sentence) or _LEFT_OPEN.search(sentence)):
            return True
    return False


#: Words that close a deal, wherever the sentence goes: a yes, the deal by
#: name, a thank you, the paper it goes on, what the character does next.
_SETTLES = re.compile(
    r"\b(?:agree[ds]?|agreeing|accept(?:s|ed|ing)?|deal|confirm(?:s|ed|ing|ation)?|finali[sz](?:e|es|ed|ing)|settled?"
    r"|done|sold|yours|paperwork|sign(?:ed|ing)?|shake|drawn?\s+up|drawing\s+up|writ(?:e|ing|ten)\s+(?:(?:it|that|this|you)\s+)?up"
    r"|lock(?:ed|ing)?|(?:reached|have|got|our)\s+(?:an\s+)?agreement|thank|thanks|great|perfect|wonderful|excellent"
    r"|fantastic|terrific|glad|pleased|happy|welcome|congratulations|yes|yeah|yep|sure|absolutely|okay|ok|alright"
    r"|all\s+right|understood|got\s+it|very\s+well|sounds\s+good|good\s+(?:choice|deal|to\s+hear)|it\s+is|it's\s+set|works"
    r"|is\s+(?:now\s+)?set|let's|see\s+you|send\s+(?:me|over|it)|go(?:ing)?\s+with"
    r"|(?:i|we)(?:'ll|\s+will)\s+(?!(?:need|have\s+to|consider|think|see\s+(?:what|if)|keep|hold|stay|stick|not|only|maintain)\b))",
    re.IGNORECASE,
)


#: The one question that closes one too: "shall we get the paperwork done?"
_TAKES_UP_THE_PAPERS = re.compile(
    r"\b(?:shall|should|can)\s+(?:we|i)\s+(?:(?:just|now|go\s+ahead\s+and)\s+)*"
    r"(?:get|start|begin|sign|write|draw|fill|send)\b[^.?!]*"
    r"\b(?:paperwork|papers|contract|lease|change\s+order|agreement|signed)\b",
    re.IGNORECASE,
)


#: No deal, said of one that has just been made: "sorry we couldn't make the
#: numbers work", "maybe next time".
_NO_DEAL = re.compile(
    r"\b(?:couldn't|could\s+not|can't|cannot|didn't|did\s+not|unable\s+to"
    r"|(?:weren't|were\s+not|aren't|are\s+not)\s+able\s+to|wish\s+(?:we|i)\s+could(?:'ve|\s+have)?)\s+"
    r"(?:(?:quite|really|all|both|ever)\s+)?(?:"
    r"(?:make|get)\s+(?:(?:it|this|that|the|our|any)\s+)?(?:(?:numbers?|math|price|deal|figures?|terms|rent|fee)\s+)?"
    r"(?:to\s+)?(?:work|happen|there|done|together)"
    r"|(?:come|get)\s+to\s+(?:an?\s+|any\s+|some\s+)?(?:agreement|deal|terms|arrangement|understanding)"
    r"|(?:reach|strike|find|close|make|settle)\s+(?:on\s+)?(?:an?\s+|any\s+|the\s+|some\s+)?"
    r"(?:agreement|deal|common\s+ground|middle\s+ground|price|number|figure|solution)"
    r"|agree\b|work\s+(?:(?:this|it|that|things|something)\s+)?out|meet\s+(?:in\s+the\s+middle|each\s+other)"
    r"|see\s+eye\s+to\s+eye)"
    r"|\b(?:didn't|did\s+not|hasn't|won't)\s+(?:quite\s+)?(?:work\s+out|pan\s+out|come\s+together|happen)\b"
    r"|\bno\s+deal\b|\b(?:maybe|perhaps|better\s+luck)\s+(?:\w+\s+)?next\s+time\b"
    r"|\b(?:maybe|perhaps)\s+(?:another|some\s+other)\s+(?:time|day)\b"
    r"|\bif\s+you(?:\s+ever)?\s+(?:change\s+your\s+mind|reconsider)\b"
    r"|\b(?:think|mull)\s+(?:it|this|that)\s+over\b|\bsleep\s+on\s+it\b"
    r"|\bgood\s+luck\s+(?:(?:with|in)\s+(?:your|the)\s+(?:search|hunt)|finding|out\s+there|elsewhere)\b",
)


def says_no_deal(text: str) -> bool:
    """Whether the character's ``text`` speaks as if no deal had been made."""
    return _NO_DEAL.search(fold(text)) is not None


#: Said as a conversation ends, each takes a deal for made: "I'll get the
#: contract ready for you", "enjoy the car!".
_DEAL_TAKEN_AS_MADE = re.compile(
    r"\benjoy\s+(?:the|your|that|driving)\b(?!\s+(?:rest|day|evening|weekend|afternoon|morning|night|week|holidays?|weather)\b)"
    r"|\bcongrat(?:ulation)?s\b|\bwelcome\s+to\s+(?:the|our)\s+(?:family|building|team)\b"
    r"|\b(?:glad|happy|pleased|good|great|nice)\s+(?:that\s+)?(?:we|you|to\s+have\s+you)(?:'re|'ve|\s+are|\s+have)?\s+"
    r"(?:(?:could|were\s+able\s+to|managed\s+to|finally|both)\s+)*"
    r"(?:come|came|reach(?:ed)?|agreed?|get|got|made?|make|work(?:ed)?|find|found|settled?|sort(?:ed)?|staying|taking|on\s+board)\b"
    r"|\bsign(?:ing|ed)?\s+(?:the|your|those|these)\s+(?:papers?|paperwork|lease|contract|agreement|renewal|change\s+order|forms?)\b"
    r"|\b(?:for\s+you\s+to|we'll|you\s+can|and|to)\s+sign\b"
    r"|\b(?:send|draw|write|have|get|print|prepare|put|start)\s+(?:\w+\s+){0,3}"
    r"(?:papers?|paperwork|lease|contract|agreement|renewal|change\s+order|invoice|keys)\b"
    r"(?!.*\b(?:look|review|read|consider|think|terms|details|summary|copy)\b)"
    r"|\b(?:have|get)\s+(?:the|your)\s+(?:car|civic|place|apartment|unit)\s+(?:ready|washed|detailed|cleaned)\b"
    r"|\b(?:great|nice|good|pleasure|pleased)\s+doing\s+business\b"
    r"|\b(?:get|got)\s+started\s+on\s+(?:the|those|your)\s+(?:pages?|work|design)\b"
    r"|\bwrite\s+(?:it|this|that|you)\s+up\b",
)


def takes_deal_as_made(text: str) -> bool:
    """Whether the character's last ``text`` speaks as if the player had taken the deal."""
    return _DEAL_TAKEN_AS_MADE.search(fold(text)) is not None


def settles(text: str) -> bool:
    """Whether the character's ``text`` closes the deal in any words at all.

    "Under a twelve-month lease the rent is $1,552", to somebody who has
    just said "twelve months", names the deal and never says there is one.
    """
    return any(
        (_TAKES_UP_THE_PAPERS if _is_question(sentence) else _SETTLES).search(sentence) is not None
        for sentence in split_sentences(straighten(text))
    )


# The character says it can go no further: "that's my final number", "I can't
# go below that", "the lowest I'll go". Whether that is true is the engine's
# to know: it has a last offer, and the ruling says so when it is made. Read
# in English, like everything else a negotiation's character says.
_LIMIT_NOUN = r"(?:offer|number|price|figure|word|answer|bid|quote|position|amount|rate|fee|rent)"
_NO_FURTHER = (
    r"(?:lower|higher|further|farther|below|under|beneath|above|over|past|beyond|less|more|better)"
)
_LIMIT_CLAIM = re.compile(
    # "my final offer", "the final number"; not "your final offer?"
    r"(?<!\byour\s)\bfinal\s+(?:and\s+best\s+)?" + _LIMIT_NOUN + r"\b"
    r"|\b(?:that's|that\s+is|it's|it\s+is|this\s+is|is)\s+final\b"
    r"|\bfinal\s*(?:[.!]|$)"
    r"|\b(?:my|our)\s+(?:very\s+|absolute\s+)?last\s+(?:and\s+best\s+)?" + _LIMIT_NOUN + r"\b"
    # "I can't go any lower", "I won't take less than that"
    r"|\b(?:can't|cannot|can\s+not|won't|will\s+not|wouldn't|couldn't|could\s+not)\s+"
    r"(?:possibly\s+|really\s+)?"
    r"(?:go|do|come|drop|move|budge|cut|sell|take|offer|pay|let\s+it\s+go)\s+"
    r"(?:(?:any|a\s+penny|a\s+cent|a\s+dollar|it|down|up|you|for|much)\s+)*" + _NO_FURTHER + r"\b"
    # "I'm unable to go below that", "I won't be able to go lower", "no way I can go under"
    r"|(?:\bunable\s+to|(?:\bnot|n't)\s+(?:be\s+)?(?:able|willing|prepared|in\s+a\s+position)\s+to"
    r"|\bno\s+way\s+(?:that\s+)?(?:i|we)\s+(?:can|could|will))\s+"
    r"(?:possibly\s+|really\s+)?"
    r"(?:go|do|come|drop|move|budge|cut|sell|take|offer|pay|accept|let\s+it\s+go)\s+"
    r"(?:(?:any|a\s+penny|a\s+cent|a\s+dollar|it|down|up|you|for|much)\s+)*" + _NO_FURTHER + r"\b"
    # "I'm unable to reduce it further", "I can't lower it any more"
    r"|(?:\b(?:can't|cannot|can\s+not|won't|will\s+not|couldn't)|\bunable\s+to"
    r"|(?:\bnot|n't)\s+(?:be\s+)?(?:able|willing|prepared|in\s+a\s+position)\s+to)\s+"
    r"(?:reduce|lower|raise|increase|drop|cut|improve)\s+(?:it|that|this|the\s+\w+|my\s+\w+)\s+"
    r"(?:any\s+)?(?:further|more|lower|higher)\b"
    # "I'm not going below that", "not going to go any lower"
    r"|\bnot\s+(?:going\s+to\s+(?:go|drop|come|move)|able\s+to\s+(?:go|drop|come|move)|"
    r"going|moving|dropping|budging|cutting|coming)\s+"
    r"(?:(?:any|it|down|up)\s+)*(?:lower|higher|further|farther|below|under)\b"
    # "the lowest I can go", "as low as I'll go"
    r"|\b(?:lowest|highest|furthest|farthest|most|least)\s+(?:that\s+)?(?:i|we|they|he|she)"
    r"(?:'ll|'d|'m|\s+can|\s+will|\s+could|\s+would|\s+am)?\s+"
    r"(?:(?:possibly|able\s+to|willing\s+to|prepared\s+to)\s+)*(?:go|offer|pay|take|accept|give|find)\b"
    # "the lowest I can do", "the most we can do": not "the least I can do", which offers a favour
    r"|\b(?:lowest|highest|most)\s+(?:that\s+)?(?:i|we|they)(?:'ll|\s+can|\s+will|\s+could)\s+(?:do|manage)\b"
    # "the lowest I'm comfortable with", "as far as I'd be comfortable going",
    # "I wouldn't be comfortable any lower"
    r"|\b(?:lowest|highest|furthest|farthest|most|least)\s+(?:" + _LIMIT_NOUN + r"\s+)?(?:that\s+)?(?:i|we)"
    r"(?:'m|'re|'d\s+be|'d\s+feel|\s+am|\s+are|\s+would\s+(?:be|feel)|\s+feel)\s+(?:really\s+|still\s+)?comfortable\b"
    r"|\bas\s+(?:low|high|far)\s+as\s+(?:i|we)"
    r"(?:'m|'re|'d\s+be|'d\s+feel|\s+am|\s+are|\s+would\s+(?:be|feel)|\s+feel)\s+(?:really\s+|still\s+)?comfortable\b"
    r"|(?:\bnot|n't|\bnever)\s+(?:(?:be|feel|really)\s+)*comfortable\s+(?:(?:going|selling|paying|offering|dropping|moving|with|at"
    r"|any|anything|it|for)\s+)*" + _NO_FURTHER + r"\b"
    # "is my floor", "is the ceiling", "that's my max", "my limit is": not
    # the showroom floor, a floor model or a minimum lease term
    r"|\b(?:is|'s)\s+(?:my|our|the)\s+(?:absolute\s+|hard\s+|real\s+)?(?:floor|ceiling|limit|max|cap)\b"
    r"(?!\s+(?:model|plan|manager|mats?|lamp|space|fan|height|sample)\b)"
    r"|\b(?:my|our)\s+(?:absolute\s+|hard\s+|real\s+)?(?:floor|ceiling|limit|max|cap)\s+(?:is|on\s+this|here)\b"
    r"|\b(?:is|'s)\s+(?:my|our)\s+(?:absolute\s+)?(?:maximum|minimum)\s*(?:[.,!]|$)"
    # somebody else will not let it: "ownership won't let me go any lower"
    r"|\b(?:won't|will\s+not|wouldn't|can't|cannot|doesn't|don't|never)\s+(?:let|allow)\s+(?:me|us)\s+"
    r"(?:to\s+)?(?:go|do|come|drop|move|sell|take|offer|pay)\s+"
    r"(?:(?:any|a\s+penny|a\s+cent|a\s+dollar|it|down|up|much)\s+)*" + _NO_FURTHER + r"\b"
    r"|\b(?:won't|will\s+not|wouldn't|can't|cannot|doesn't|don't|never)\s+"
    r"(?:approve|sign\s+off\s+on|authori[sz]e|allow|accept|take)\s+"
    r"(?:anything|(?:any|a)\s+(?:price|offer|figure|number|deal|rent|fee|rate))\s+"
    r"(?:under|below|beneath|lower|less|over|above|higher|more|past|beyond)\b"
    # "and that's it", "that's all I've got", "nothing left to give", "the end of the road"
    r"|\b(?:and|but)\s+that(?:'s|\s+is)\s+it\b"
    r"|\bthat(?:'s|\s+is)\s+all\s+(?:i|we)(?:'ve|\s+have)?\s+(?:got|have|can\s+(?:do|offer|give))\b"
    r"|\ball\s+(?:the|my|our)\s+budget\s+(?:allows|has|will\s+(?:allow|bear))\b"
    # "$600 is all I've got", "that's the whole budget", "I've reached my limit", "I'm maxed out"
    r"|(?:\bis|'s)\s+(?:all|everything)\s+(?:that\s+)?(?:i|we)(?:'ve|\s+have)?\s+(?:got|have|can\s+(?:do|offer|give|spend))\b"
    r"|(?:\bis|'s)\s+(?:my|our|the)\s+(?:whole|entire|full|total)\s+budget\b"
    r"|\b(?:my|our|the)\s+budget(?:'s|\s+is)\s+(?:maxed|tapped|spent|gone|used\s+up)\b"
    r"|\b(?:i|we)(?:'ve|\s+have)?\s+(?:already\s+|now\s+|just\s+)*(?:reached|hit|got\s+to|come\s+to)\s+(?:my|our|the)\s+"
    r"(?:absolute\s+)?(?:limit|max(?:imum)?|ceiling|floor|bottom|minimum|cap)\b"
    r"|\b(?:i|we)(?:'m|'re|\s+am|\s+are)\s+(?:at\s+(?:my|our|the)\s+(?:absolute\s+)?(?:limit|max(?:imum)?|ceiling|floor|bottom|minimum)"
    r"|(?:maxed|tapped)\s+out)\b"
    r"|\b(?:absolute|very)\s+(?:lowest|highest|bottom|maximum|minimum|limit|floor|ceiling)\b|\bbottom\s+dollar\b"
    r"|\b(?:nothing|no\s+more)\s+left\s+(?:to\s+(?:give|cut|offer)|in\s+(?:it|this(?:\s+one)?|the\s+(?:price|deal|budget)))\b"
    r"|\b(?:this\s+is|that's|that\s+is|it's|we're\s+at|i'm\s+at)\s+the\s+end\s+of\s+the\s+(?:road|line)\b"
    r"|\bnon-?negotiable\b|\bnot\s+negotiable\b"
    # "$15,000 is firm", "the price stays firm", "firm at": not a firm ride or a firm seat
    r"|(?:\d|\b(?:price|number|offer|figure|rent|fee|rate|quote|that))(?:'s|\s+is|\s+stays|\s+remains)\s+firm\b"
    r"|\bfirm\s+at\b"
    r"|\b(?:won't|will\s+not|can't|cannot|not\s+going\s+to|not)\s+budg(?:e|ing)\b"
    r"|\bas\s+(?:low|high|far)\s+as\s+(?:i|we|it|this)(?:'ll|'m|\s+can|\s+will|\s+could|\s+am)?\s+"
    r"(?:(?:able|willing|prepared)\s+to\s+)?go(?:es)?\b"
    r"|\brock[-\s]bottom\b|\b(?:my|our)\s+bottom\s+line\b"
    r"|\bnot\s+(?:a|one)\s+(?:penny|cent|dollar)\s+(?:less|more|lower|higher|under|over)\b"
    r"|\btake\s+it\s+or\s+leave\s+it\b"
    r"|\bno\s+(?:more\s+|real\s+)?(?:wiggle\s+)?room\b"
    r"|\bnothing\s+(?:under|below|beneath|over|above|past|beyond)\b"
    r"|\bnothing\s+(?:more|else|better)\s+(?:i|we)\s+can\s+(?:do|offer|give)\b",
    re.IGNORECASE,
)
# Said with its condition, it is the hold the ruling asked for, and true
# whenever it is said: "I can't go lower without a reason", "not for that".
# "Without losing money on it" is no condition the player could meet: that
# is the limit again, with a reason attached.
_LIMIT_CONDITION = re.compile(
    r"\b(?:without(?!\s+(?:losing|taking\s+a\s+loss)\b)|unless|until|yet|as\s+things\s+stand|right\s+now|for\s+now|"
    r"for\s+(?:that|this)(?:\s+alone)?(?=\s*(?:[.,;!?]|$)))",
    re.IGNORECASE,
)


def claims_limit(text: str) -> bool:
    """Whether the character's ``text`` says it can go no further.

    "That's my final number", "I can't go below that", "the lowest I'll go",
    "take it or leave it". Not a hold that names its condition ("I can't go
    lower without a reason", "not for that"). And not "best": "my best
    price" is what a seller says of every price, and nobody is misled by it.
    """
    for sentence in split_sentences(straighten(text)):
        if _LIMIT_CLAIM.search(sentence) and not _LIMIT_CONDITION.search(sentence):
            return True
    return False


def figure_said(text: str, guard: NumberGuard, value: float) -> bool:
    """Whether ``text`` states ``value`` as a figure of the guarded kind.

    A percentage does not state it: "ten percent" leaves the figure unsaid.
    """
    return any(
        same(a.value, value)
        for a in price_figures(text, guard, scale_small=True) if a.percent is None
    )
