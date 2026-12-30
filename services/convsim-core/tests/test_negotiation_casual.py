# SPDX-License-Identifier: Apache-2.0
"""Offers and reasons the way people type them: in a hurry, in few words, without an apostrophe.

"u take 14k?" was no offer to the engine, and the figure in it passed for what
somebody else pays. "My wife would kill me if I paid 15,000." was a comparable
listing, and brought the price down. Whole sentences were read well all along;
these are the lines that the last play-throughs showed were not.
"""
from __future__ import annotations

import functools
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import begin_turn, finish_turn, initial_state, parse_logic
from convsim_core.scenario_logic.casual import spelled_out

_PACKS = Path(__file__).resolve().parents[3] / "packs" / "official" / "everyday-negotiation" / "scenarios"
_FILES = {
    "car": "used_car_negotiation.yaml",
    "rent": "apartment_lease_renewal.yaml",
    "fee": "freelance_scope_negotiation.yaml",
}


@functools.lru_cache(maxsize=None)
def _logic(key):
    return parse_logic(yaml.safe_load((_PACKS / _FILES[key]).read_text(encoding="utf-8"))["logic"])


def _rule(key, *lines):
    """The ruling on the last of ``lines``, the character saying the ruling's own words to each before it."""
    logic = _logic(key)
    state = initial_state(logic)
    for turn, line in enumerate(lines, 1):
        ruling = begin_turn(logic, state, line, turn)
        state = finish_turn(logic, state, ruling, ruling.fallback, []).state
    return ruling


@pytest.mark.parametrize("key, line, value", [
    ("car", "how bout 13 8", 13800),
    ("car", "how bout 13.8", 13800),
    ("car", "how bout 14", 14000),
    ("car", "How 'bout 14,000?", 14000),
    ("car", "what about 14 2", 14200),
    ("car", "id do 14", 14000),
    ("car", "i'd do 14", 14000),
    ("car", "ill give u 14", 14000),
    ("car", "ill give ya 13800", 13800),
    ("car", "wud u take 14", 14000),
    ("car", "would u take 14", 14000),
    ("car", "can u do 14", 14000),
    ("car", "could u do 14k", 14000),
    ("car", "u take 14k?", 14000),
    ("car", "14 cash rn", 14000),
    ("car", "id pay 14", 14000),
    ("car", "ill do 14 if u throw in the tires", 14000),
    ("car", "lets say 14", 14000),
    ("car", "let's say 14,000", 14000),
    ("car", "i can do 14", 14000),
    ("car", "im at 14", 14000),
    ("car", "i'm at 14,000", 14000),
    ("car", "ill go 14", 14000),
    ("car", "gimme it for 14", 14000),
    ("car", "Give it to me for 14,000.", 14000),
    ("car", "lemme have it for 14", 14000),
    ("car", "14 and we're done", 14000),
    ("car", "wanna do 14?", 14000),
    ("car", "ill pay u 14k cash", 14000),
    ("car", "best i can do is 14", 14000),
    ("car", "max i can do is 14", 14000),
    ("car", "ok 14", 14000),
    ("car", "14?", 14000),
    ("car", "sell it to me for 14", 14000),
    ("car", "14 grand", 14000),
    ("car", "would ya take 14", 14000),
    ("car", "ya take 14?", 14000),
    ("car", "hows 14 sound", 14000),
    ("car", "how's 14 sound?", 14000),
    ("car", "how does 14 sound", 14000),
    ("car", "ill offer 14", 14000),
    ("car", "i offer u 14", 14000),
    ("car", "my offers 14", 14000),
    ("car", "my offer is 14", 14000),
    ("car", "tell u what, 14", 14000),
    ("car", "deal at 14?", 14000),
    ("rent", "how bout 1550", 1550),
    ("rent", "id do 1550", 1550),
    ("rent", "can u do 1550", 1550),
    ("rent", "ill sign for 1550", 1550),
    ("rent", "would u take 1550", 1550),
    ("rent", "ill pay 1550", 1550),
    ("rent", "how bout we say 1550", 1550),
    ("rent", "1550?", 1550),
    ("rent", "could u go down to 1550", 1550),
    ("rent", "u think u could do 1550", 1550),
    ("fee", "how bout 2k", 2000),
    ("fee", "id do it for 1800", 1800),
    ("fee", "ill do it for 1800", 1800),
    ("fee", "can u do 1800", 1800),
    ("fee", "i need 1800", 1800),
    ("fee", "gimme 1800 and its done", 1800),
    ("fee", "1800 for the 3 pages", 1800),
    ("fee", "how bout 1800 for all 3", 1800),
    ("car", "yo id go 14 on it", 14000),
    ("car", "k 14 final", 14000),
    ("car", "ill meet u at 14", 14000),
    ("car", "14 flat", 14000),
    ("car", "ur price is high, ill do 14", 14000),
    ("car", "nah 14", 14000),
    ("car", "i got 14 cash", 14000),
    ("car", "ive got 14k cash rn", 14000),
    ("car", "ill bring 14 cash tmrw", 14000),
    ("car", "u cool w/ 14?", 14000),
    ("car", "u good with 14?", 14000),
    ("car", "you good with 14?", 14000),
    ("car", "14 sound good?", 14000),
    ("car", "14 work for u?", 14000),
    ("car", "does 14 work", 14000),
    ("car", "how abt 14", 14000),
    ("car", "thinkin 14", 14000),
    ("car", "im thinking 14", 14000),
    ("car", "i was thinkin like 14", 14000),
    ("car", "i can swing 14", 14000),
    ("car", "cant do more than 14", 14000),
    ("car", "no more than 14", 14000),
    ("car", "14 tops", 14000),
    ("car", "14 max", 14000),
    ("car", "14 out the door", 14000),
    ("car", "14 otd", 14000),
    ("car", "prob 14", 14000),
    ("car", "somewhere around 14", 14000),
    ("car", "like 14?", 14000),
    ("car", "maybe 14?", 14000),
    ("car", "lets do 14", 14000),
    ("car", "lets call it 14", 14000),
    ("car", "split it at 14?", 14000),
    ("car", "ill sign rn for 14", 14000),
    ("car", "take 14 and im out ur hair", 14000),
    ("car", "14 or i walk", 14000),
    ("car", "id take it for 14", 14000),
    ("car", "id take it at 14", 14000),
    ("car", "itd have to be 14", 14000),
    ("car", "would need to be 14", 14000),
    ("car", "need it at 14", 14000),
    ("car", "want it for 14", 14000),
    ("car", "ok so 14 then", 14000),
    ("car", "fine 14", 14000),
    ("car", "alr 14", 14000),
    ("car", "$14k", 14000),
    ("car", "14,000 pls", 14000),
    ("rent", "id stay for 1550", 1550),
    ("rent", "ill renew at 1550", 1550),
    ("rent", "ill resign for 1550", 1550),
    ("rent", "u good w 1550?", 1550),
    ("rent", "1550 a month and ill sign", 1550),
    ("rent", "1550/mo?", 1550),
    ("rent", "can we do 1550", 1550),
    ("rent", "cud we do 1550", 1550),
    ("rent", "ill go 1550 for a yr", 1550),
    ("rent", "1550 and im in", 1550),
    ("rent", "best i can do is 1550", 1550),
    ("rent", "max 1550", 1550),
    ("fee", "ill do it 4 1800", 1800),
    ("fee", "1800 total", 1800),
    ("fee", "ill take 1800", 1800),
    ("fee", "1800 and u got a deal", 1800),
    ("fee", "make it 1800", 1800),
    ("fee", "need at least 1800", 1800),
    ("fee", "not going under 1800", 1800),
    ("fee", "1800 is my price", 1800),
    ("fee", "ill do 1800 for the extra pages", 1800),
    ("fee", "was thinking 1800", 1800),
    ("car", "No, 14,000.", 14000),
    ("car", "Nope, 14,000.", 14000),
    ("car", "Nah, 14,000.", 14000),
    ("car", "Okay, 14,000 final.", 14000),
    ("car", "Alright, 14,000.", 14000),
    ("car", "Probably 14,000.", 14000),
    ("car", "Like, 14,000?", 14000),
    ("car", "Thinking 14,000.", 14000),
    ("car", "Was thinking 14,000.", 14000),
    ("car", "I was thinking like 14,000.", 14000),
    ("car", "Need it at 14,000.", 14000),
    ("car", "Want it for 14,000.", 14000),
    ("car", "I need it at 14,000.", 14000),
    ("car", "I want it for 14,000.", 14000),
    ("car", "You good with 14,000?", 14000),
    ("car", "Are you good with 14,000?", 14000),
    ("car", "You okay with 14,000?", 14000),
    ("car", "14,000 work for you?", 14000),
    ("car", "14,000 sound good?", 14000),
    ("car", "14,000 sound fair?", 14000),
    ("car", "14,000 okay?", 14000),
    ("car", "It'd have to be 14,000.", 14000),
    ("car", "It would have to be 14,000.", 14000),
    ("car", "It'd need to be 14,000.", 14000),
    ("car", "Would need to be 14,000.", 14000),
    ("car", "It has to be 14,000.", 14000),
    ("car", "Has to be 14,000.", 14000),
    ("car", "Split it at 14,000?", 14000),
    ("car", "Let's split it at 14,000.", 14000),
    ("car", "How about we split it at 14,000?", 14000),
    ("car", "14,000, final offer.", 14000),
    ("car", "14,000 final.", 14000),
    ("car", "14,000, last offer.", 14000),
    ("car", "14,000 even.", 14000),
    ("car", "An even 14,000.", 14000),
    ("car", "14,000 straight.", 14000),
    ("car", "A flat 14,000.", 14000),
    ("car", "Say 14,000.", 14000),
    ("car", "Say, 14,000?", 14000),
    ("car", "Try 14,000.", 14000),
    ("car", "More like 14,000.", 14000),
    ("car", "Closer to 14,000.", 14000),
    ("car", "Hmm, 14,000.", 14000),
    ("car", "Well, 14,000.", 14000),
    ("car", "Come on, 14,000.", 14000),
    ("car", "Look, 14,000.", 14000),
    ("car", "Listen, 14,000 cash.", 14000),
    ("car", "Best I got is 14,000.", 14000),
    ("car", "All I got is 14,000.", 14000),
    ("car", "I only got 14,000.", 14000),
    ("car", "I only have 14,000.", 14000),
    ("car", "14,000 is all I got.", 14000),
    ("car", "14,000 is what I got.", 14000),
    ("car", "Got 14,000 cash.", 14000),
    ("car", "Can you get to 14,000?", 14000),
    ("car", "Get it to 14,000 and I'll sign.", 14000),
    ("car", "Knock it down to 14,000.", 14000),
    ("car", "Take it down to 14,000.", 14000),
    ("car", "Bring it to 14,000.", 14000),
    ("car", "Make it an even 14,000.", 14000),
    ("car", "You'd have to get to 14,000.", 14000),
    ("car", "You need to be at 14,000.", 14000),
])
def test_an_offer_typed_in_a_hurry_is_heard(key, line, value):
    ruling = _rule(key, line)
    assert ruling.offer is not None and ruling.offer.value == value
    assert ruling.asks is None


@pytest.mark.parametrize("key, line, value", [
    ("car", "nah man 14", 14000),
    ("car", "hbu do 14", 14000),
    ("car", "14 bucks... jk 14k", 14000),
    ("car", "Ray, 14,000.", 14000),
])
def test_one_that_may_be_an_offer_is_asked_about(key, line, value):
    ruling = _rule(key, line)
    assert ruling.offer is None and ruling.asks == value and ruling.earned_by is None


@pytest.mark.parametrize("key, line", [
    ("car", "i cant do 14"),
    ("car", "cant pay 14"),
    ("car", "14 is too much"),
    ("car", "u said 14"),
    ("car", "u said 15 earlier"),
    ("car", "whats ur lowest"),
    ("car", "whats the lowest ull go"),
    ("car", "why is it 15,500"),
    ("car", "is 15,500 firm"),
    ("car", "idk 15500 seems high"),
    ("car", "15,500 is nuts"),
    ("car", "who pays 15,500 for this lol"),
    ("car", "is that with the tires"),
    ("car", "does it come w/ tires"),
    ("car", "how many miles u got on it"),
    ("car", "my id is in the car"),
    ("car", "im ill today sorry"),
    ("car", "whats the vin"),
    ("car", "had it 14 months?"),
    ("car", "its got 14 dings on it"),
    ("rent", "1624 is a lot"),
    ("rent", "why 1624"),
    ("rent", "is 1624 firm"),
    ("rent", "whats included"),
    ("rent", "ive been here 3 yrs"),
    ("rent", "can u fix the sink"),
    ("fee", "is it 3 pages"),
    ("fee", "when do u need it"),
    ("fee", "whats the deadline"),
    ("car", "No, 14,000 is too much."),
    ("car", "It has to be 14,000 miles by now."),
    ("car", "It would have to be worth 14,000 first."),
    ("car", "Probably 14,000 miles on it."),
    ("car", "More like 14,000 miles."),
])
def test_a_line_that_offers_nothing_moves_nothing(key, line):
    ruling = _rule(key, line)
    assert (ruling.offer, ruling.asks, ruling.earned_by) == (None, None, None)


@pytest.mark.parametrize("key, line", [
    ("car", "My wife would kill me if I paid 15,000."),
    ("car", "I'd be crazy to pay 15,000."),
    ("car", "If I paid 15,000 I couldn't afford the insurance."),
    ("car", "I can't pay 15,000."),
    ("car", "I'd feel ripped off paying 15,000."),
    ("car", "There's no way I'm paying 15,000."),
    ("car", "My dad would laugh at me if I paid 15,000 for this."),
    ("car", "If I pay 15,000, I'll have nothing left for repairs."),
    ("car", "I'd regret paying 15,000."),
    ("car", "My husband would never let me pay 15,000."),
    ("car", "My wife said if I paid 15,000 she'd leave me."),
    ("car", "If I paid 15,000 for this, my friends would laugh."),
    ("car", "She'd kill me if we paid 14,000."),
    ("car", "I'd be a fool if I paid you 15,000."),
    ("car", "My wife would kill me if I spent 15,000."),
    ("car", "If we spent 15,000 we'd have nothing left."),
    ("car", "My wife will kill me if I come home having paid 15,000."),
    ("rent", "My wife would kill me if I paid 1,600."),
    ("rent", "If I paid 1,600 I couldn't afford groceries."),
    ("rent", "I'd be crazy to pay 1,600."),
    ("rent", "If we paid 1,580 we'd have to cancel daycare."),
    ("rent", "I can't pay 1,600."),
    ("fee", "My boss would kill me if I took 1,000."),
    ("fee", "I'd lose money if I did it for 1,000."),
    ("fee", "If I charged 1,000 I'd be working for free."),
    ("fee", "I'd be crazy to do it for 1,000."),
])
def test_a_price_that_is_only_dreaded_is_no_reason(key, line):
    """What the player would never pay says nothing of what the thing is worth."""
    ruling = _rule(key, line)
    assert ruling.earned_by is None and ruling.offer is None and ruling.figure is None


@pytest.mark.parametrize("key, line", [
    ("car", "My brother paid 14,000 for the same car."),
    ("car", "My wife's sister paid 14,000 for one just like it."),
    ("car", "A friend of mine paid 13,800 for a 2019 last month."),
    ("car", "People pay 14,000 for these."),
    ("car", "If you look online, these go for 14,000."),
    ("car", "My buddy paid 14,000 for his, and I'd be crazy to pay more."),
    ("car", "I'd be crazy to pay 15,500 when the same car is 14,000 across town."),
    ("car", "If I paid 14,000 for the same one last year, why would I pay more now?"),
    ("car", "I paid 14,000 for one just like it last year."),
    ("car", "If my brother paid 14,000 for his, why should I pay more?"),
    ("rent", "My neighbor pays 1,540 for the same unit."),
    ("rent", "If you look online, similar units go for 1,540."),
])
def test_and_one_that_somebody_pays_still_is(key, line):
    assert _rule(key, line).earned_by == "cited_comps"


@pytest.mark.parametrize("key, line, reason", [
    ("car", "kbb says 14", "cited_comps"),
    ("car", "kbb has it at 14200", "cited_comps"),
    ("car", "my bro paid 14 for his", "cited_comps"),
    ("car", "theres one on craigslist for 14", "cited_comps"),
    ("car", "saw the same one for 13900 online", "cited_comps"),
    ("car", "ill pay cash today", "cash_today"),
    ("car", "i got cash rn", "cash_today"),
    ("car", "i can buy it 2day", "cash_today"),
    ("car", "i can take it home today", "cash_today"),
    ("car", "ill just go somewhere else then", "walk_away"),
    ("car", "imma walk", "walk_away"),
    ("car", "guess ill look elsewhere", "walk_away"),
    ("rent", "my neighbor pays 1540", "cited_comps"),
    ("rent", "the unit downstairs is 1540", "cited_comps"),
    ("rent", "saw one on zillow for 1540", "cited_comps"),
    ("rent", "ill sign for 18 months", "longer_lease"),
    ("rent", "id sign 2 yrs", "longer_lease"),
    ("rent", "ive always paid on time", "payment_record"),
    ("rent", "never been late on rent", "payment_record"),
    ("fee", "thats 3 extra pages", "cited_contract"),
    ("fee", "thats not in the contract", "cited_contract"),
    ("fee", "the contract only covers 5 pages", "cited_contract"),
    ("fee", "its outside the scope", "cited_contract"),
    ("fee", "thats extra work", "cited_contract"),
])
def test_a_reason_typed_in_a_hurry_counts(key, line, reason):
    assert _rule(key, line).earned_by == reason


# "That's way more than 14." names a figure that may be an offer, so he asks: "Are you offering $14,000?"
@pytest.mark.parametrize("answer", [
    "just the 14 then",
    "just the 14",
    "the 14",
    "14",
    "14 yes",
    "yeah 14",
    "14 then",
    "just 14",
    "yep",
    "ya",
    "yup 14",
    "That's right, 14.",
    "Correct.",
    "I am.",
    "Yes I am.",
    "Yes, 14,000.",
    "Right.",
    "Sure am.",
    "Yep, 14.",
    "14, yeah.",
    "That's my offer.",
    "That's the offer.",
    "Exactly.",
    "Yes sir.",
    "yeah man",
    "ye",
    "yessir",
    "mhm",
    "Uh-huh.",
    "I guess so.",
    "I suppose I am.",
    "Sure, 14,000.",
    "Yes, that's what I'm offering.",
    "14,000, yes.",
    "Only the 14,000.",
    "Fourteen, yes.",
    "Fourteen thousand.",
    "Yes, cash.",
    "That's what I said.",
    "You heard me.",
    "Yes, for the car.",
    "That's it, 14.",
    "all i got is 14",
    "ok 14 then",
])
def test_the_question_whether_it_is_an_offer_can_be_answered_in_any_words(answer):
    ruling = _rule("car", "That's way more than 14.", answer)
    assert ruling.offer is not None and ruling.offer.value == 14000


@pytest.mark.parametrize("answer", [
    "No.",
    "No, that's what KBB says.",
    "Not at all.",
    "No, I'm just saying.",
    "no way",
    "nah",
    "No, I meant miles.",
    "Not yet.",
    "Is that okay?",
    "What do you think?",
    "Why?",
    "nope thats what they go for",
])
def test_and_what_is_no_yes_makes_it_none(answer):
    ruling = _rule("car", "That's way more than 14.", answer)
    assert ruling.offer is None or ruling.offer.value != 14000


_NEIGHBOR = "My neighbor pays 1,540 for the same unit."
_ON_TIME = "I've paid on time every month for three years."
_ELSEWHERE = "The place on Oak Street has one for me at 1,530."
_LONGER = "I'd sign a longer lease."


@pytest.mark.parametrize("before", [(_LONGER, _NEIGHBOR, _ON_TIME), (_NEIGHBOR, _LONGER, _ON_TIME), (_NEIGHBOR, _ON_TIME, _LONGER)])
@pytest.mark.parametrize("line", [
    "I'll stay on the twelve-month lease, then.", "I'd rather keep it at twelve months.", "Let's keep it to a year.",
    "Twelve months is all I can do.", "I don't want eighteen months.",
])
def test_the_longer_lease_turned_down_leaves_the_rent_on_twelve_months(before, line):
    """The last offer comes only with the longer lease: a player who wants none is asked about the rent on the table."""
    ruling = _rule("rent", *before, line)
    assert ruling.figure is None and ruling.earned_by is None
    assert ruling.asks_deal == 1552


@pytest.mark.parametrize("line, says", [
    ("ill give u 14", "I'll give you 14"),
    ("id do it for 1800", "I'd do it for 1800"),
    ("how bout 13 8", "how about 13 8"),
    ("wud u take 14 cash rn", "would you take 14 cash right now"),
    ("lets say 14", "let's say 14"),
    ("my offers 14", "my offer is 14"),
    ("Imma walk", "I'm going to walk"),
    ("dealer down the st has one 4 14", "dealer down the street has one for 14"),
    ("R u firm on 14?", "are you firm on 14?"),
    ("the tires r bald", "the tires are bald"),
    ("can u do 14 w new tires", "can you do 14 with new tires"),
    ("I NEED IT RN", "I NEED IT Right now"),
])
def test_shorthand_is_spelled_out(line, says):
    assert spelled_out(line) == says


@pytest.mark.parametrize("line", [
    "My id is in the car.", "I'm ill today, sorry.", "He lets me drive it.", "Who lets you do that?", "The tires, the brakes and the paint.",
    "Voilà ce dont je parle.", "Je ne sais pas dont il parle.", "I'd say 14,000, and that's fair.", "It's got 4 new tires.",
    "I spent a week arguing with R about factor levels.", "I was an RN for five years.", "I grew up in Vancouver, BC, and moved south.",
    "George W Bush was president then.", "In R you can plot that in a line.",
    "Mi id es el 14.", "お茶を一つください。", "Un té y dos cruasanes, por favor.", "Let me think about that for a moment.",
])
def test_and_nothing_else_is_touched(line):
    assert spelled_out(line) == line
