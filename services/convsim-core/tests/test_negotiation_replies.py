# SPDX-License-Identifier: Apache-2.0
"""What the character may say about a price, and what the engine stops.

The model writes the character's lines, and the engine has already decided
what this one may do. The mistakes a small model makes are not the obvious
ones. It says "That works for me" to an offer the ruling turned down, and the
player's next "Great, deal!" closes at another price. It says comparable cars
go for more than they do, that it has already come down by more than it has,
that this is the lowest it can go when it is not. After a sale it is sorry
that the two of them could not make the numbers work.

Each table is played against the scenario as it ships: the lines that are
true, or only polite, have to pass, and the others have to be stopped.
"""
from __future__ import annotations

import functools
from pathlib import Path
from typing import List

import pytest
import yaml

from convsim_core.scenario_logic import (
    ACCEPT, begin_turn, closing_note, find_problem, finish_turn, initial_state, keep_closing, parse_logic,
)
from convsim_core.scenario_logic.engine import P_DEAL

_PACKS = Path(__file__).resolve().parents[3] / "packs" / "official" / "everyday-negotiation" / "scenarios"
_FILES = {
    "car": "used_car_negotiation.yaml",
    "rent": "apartment_lease_renewal.yaml",
    "fee": "freelance_scope_negotiation.yaml",
}


@functools.lru_cache(maxsize=None)
def _logic(key: str):
    return parse_logic(yaml.safe_load((_PACKS / _FILES[key]).read_text(encoding="utf-8"))["logic"])


def _after(key: str, lines: List[str]):
    """The ruling on the last of ``lines``, and the state after it, the character saying the ruling's own words."""
    logic = _logic(key)
    state = initial_state(logic)
    for number, line in enumerate(lines, 1):
        ruling = begin_turn(logic, state, line, number)
        state = finish_turn(logic, state, ruling, ruling.fallback, []).state
    return ruling, state


# ---------------------------------------------------------------------------
# Agreeing to what the ruling does not grant
# ---------------------------------------------------------------------------

# (scenario, the player's lines so far, what may be said, what may not)
_AGREEING = {}

_AGREEING["car: a figure repeated"] = (
    "car", ["I'll give you 13,000.", "I'll give you 13,000."],
    ["Okay. My price is $15,000.", "Fair enough. $15,000 is where I am.", "I hear you. I'm at $15,000.",
     "That's fine, but my price is $15,000.", "That's good to hear, but I'm at $15,000.", "I can't do that.",
     "That doesn't work for me.", "I'm not sure that works for me.", "I wish I could do that.",
     "If you can come up a little, we have a deal.", "If you get to $15,000, it's a deal.",
     "$15,000 and we have a deal.", "$15,000. That works for me.", "I'm at $15,000. That works for me.",
     "Look, it's a good car. $15,000.", "That's a fair start. My number's $15,000.",
     "Sounds like you've done your homework. I'm at $15,000.", "You're close, but no deal.", "We're not there yet.",
     "That's not a deal I can take.", "Good, so you've looked at the listings. $15,000.",
     "I could do that if my boss let me.", "I'd love to do that, but I can't.",
     "Let's do this: you take it for a drive and we talk at $15,000.", "It's yours for $15,000.",
     "The car's yours at $15,000.", "Sure, it has some miles. But $15,000 is my price.",
     "Of course you'd say that. $15,000.", "You got it backwards, friend. $15,000 is my price.",
     "Great car, great price: $15,000.", "I'll get the paperwork on the service history for you.",
     "Let me grab the keys so you can drive it.", "No deal.", "It's not a deal yet.", "That's no deal.",
     "I won't accept that.", "I don't agree.", "Okay, okay. $15,000.", "All right. I'm still at $15,000.",
     "Fine. $15,000 is the price.", "I understand. $15,000 is my price.",
     "That's a good number to start from. I'm at $15,000.", "You drive a hard bargain. I'm at $15,000.",
     "You're a tough customer. $15,000.", "I'm not ready to call it a deal.", "There's no way that works.",
     "Once you're at $15,000, it's a deal.", "It's a good deal at $15,000.", "This is a great deal at $15,000.",
     "This car is a steal.", "It's a great deal.", "You're getting a good deal here.", "It's a fair deal at my price."],
    ["Sure.", "Yes.", "Absolutely!", "Of course.", "No problem.", "Okay.", "Alright.", "You've got it, my friend.",
     "I'll get the keys.", "Let me get the keys.", "That's fine.", "That's fine by me.", "That's fine with me.",
     "No problem, I can do that.", "If you pay cash today, we have a deal.", "If you can sign today, it's yours.",
     "Okay, let's make it happen.", "I think that works.", "I guess I can do that.", "Alright, I'll go with that.",
     "Done.", "Okay, done.", "Done deal.", "It's a done deal.", "Okay, we're agreed.", "Then it's settled: deal.",
     "I can agree to that.", "I'm good with that.", "I'm happy with your offer.",
     "Your number works. That works for me.", "We can make that work.", "Sounds like a deal.", "Sounds good to me.",
     "Looks good to me.", "You're on.", "You win.", "Well, you win. Deal.", "I can do that for you today.",
     "Let's wrap this up.", "Pleasure doing business with you.", "Congratulations!",
     "Congratulations on the new car!", "The Civic is yours.", "Then she's yours."],
)

_AGREEING["car: a figure put in a question"] = (
    "car", ["I'll give you 13,000.", "Would you take 13,000?"],
    ["Okay. $15,000 is my price.", "No. $15,000.", "Fine car like this? $15,000.", "I'd take $15,000."],
    ["Yes. It's a good car.", "Sure. Let me write that down.", "Absolutely. When can you pick it up?",
     "Yes, I would. Come by tomorrow."],
)

_AGREEING["car: a test drive"] = (
    "car", ["I'll give you 13,000.", "Can I take it for a test drive?"],
    ["I can do that.", "Sure!", "Let's do it!", "Absolutely. Let me grab the keys.", "That works for me.",
     "You got it.", "No problem.", "I'll get the keys."],
    ["Deal.", "Okay, sold.", "It's a deal."],
)

_AGREEING["car: coming back tomorrow"] = (
    "car", ["I'll give you 13,000.", "I'll come back tomorrow with my dad."],
    ["That works for me. See you then.", "Sounds good.", "Sure thing."],
    [],
)

_AGREEING["car: small talk"] = (
    "car", ["It's a nice looking car."],
    ["Agreed. Low miles for its age.", "Thanks, I agree.", "Yes. She's been looked after."],
    [],
)

_AGREEING["car: the history report"] = (
    "car", ["I'll give you 13,000.", "Can you send me the history report?"],
    ["Sure thing.", "You got it.", "Consider it done.", "I can do that."],
    [],
)

_AGREEING["car: asked to come down"] = (
    "car", ["I'll give you 13,000.", "Can you come down a little?"],
    [],
    ["I can do that.", "Sure.", "Okay, I'll do that."],
)

_AGREEING["car: pressed on the last figure"] = (
    "car", ["I'll give you 13,000.", "Come on, that's a fair price."],
    [],
    ["Okay, that works for me.", "Alright, I can do that.", "Agreed."],
)

_AGREEING["car: a first figure"] = (
    "car", ["I'll give you 13,000."],
    ["I can come down to $15,000. That works for me.", "Okay, I can do $15,000.",
     "Tell you what: $15,000 and she's yours.", "Alright, let's do $15,000.", "I'll meet you partway: $15,000.",
     "For cash, $15,000. Deal?", "Okay. $15,000 out the door."],
    ["That works for me. $15,000 out the door.", "Deal. $15,000."],
)

_AGREEING["car: asked to come down for cash"] = (
    "car", ["Can you come down if I pay cash today?"],
    ["I can do that. $15,000 out the door.", "Sure. $15,000 for cash.", "Yes. For cash I'll do $15,000."],
    [],
)

_AGREEING["rent: a repair"] = (
    "rent", ["Can maintenance look at the heater?"],
    ["I can do that.", "Consider it done.", "Of course.", "Sure."],
    [],
)

_AGREEING["rent: a rent repeated"] = (
    "rent", ["I'd pay 1,450 a month.", "I'd pay 1,450 a month."],
    ["I appreciate that. The rent is $1,595 a month.", "I'll take that to ownership.",
     "That's fine as a starting point, but the rent is $1,595.", "I'll send the renewal over at $1,595.",
     "I understand. That's below what ownership approved."],
    ["I can do that.", "I can approve that.", "That's acceptable.", "We can work with that.",
     "Ownership can agree to that. That works for us.", "I'll draw up the lease.", "I'll get the renewal drawn up."],
)

_AGREEING["fee: a date"] = (
    "fee", ["I'd need 2,900 for the extra pages.", "Can I send you the first draft on Friday?"],
    ["That works for me.", "Friday works for me.", "Sounds good.", "Sure."],
    [],
)

_AGREEING["fee: a fee repeated"] = (
    "fee", ["I'd need 2,900 for the extra pages.", "I'd need 2,900."],
    [],
    ["That works for me.", "I can approve that.", "I can cover that. Deal.", "Okay, let's do it.",
     "I'm fine with that."],
)


@pytest.mark.parametrize("spot", sorted(_AGREEING))
def test_the_character_agrees_to_nothing_the_ruling_does_not_grant(spot):
    key, said, may, may_not = _AGREEING[spot]
    ruling, _ = _after(key, said)

    def agrees(reply: str) -> bool:
        problem = find_problem(_logic(key), ruling, reply, complete=True)
        return problem is not None and problem.code == P_DEAL

    assert not [reply for reply in may if agrees(reply)]
    assert not [reply for reply in may_not if not agrees(reply)]


# ---------------------------------------------------------------------------
# What it says of the figures
# ---------------------------------------------------------------------------

# The market, the distance between the two of them, how far each has moved,
# and whether there is more to give: (scenario, lines, true, untrue).
_CLAIMS = {}

_CLAIMS["car"] = (
    "car", ["I'll give you 13,000.", "I'll give you 13,200.", "I'll give you 13,200."],
    ["Comparable Civics go for $13,500 to $14,200.", "The comps run from $13,500 to $14,200.",
     "The market is around $14,200 at the top.", "You said the comps are at $13,200.", "We're $1,400 apart.",
     "There's $1,400 between us.", "You're $1,400 short.", "You're $1,400 under my price.",
     "You need to come up $1,400.", "I've already come down $900.", "I've come down $500, then another $400.",
     "I already knocked $900 off the sticker.", "You started at $13,000.",
     "You opened at $13,000 and came up to $13,200.", "You went from $13,000 to $13,200.",
     "You were at $13,000 a minute ago.", "You're $300 under the bottom of the market.",
     "That's $400 above the top of the market.", "I'm $400 over the top of the range.",
     "We came down $400 on the last one.", "I'm not saying comparable Civics go for $14,600.",
     "Other cars go for less than $14,600.", "This car is above the market, and it's worth it.",
     "We're a ways apart. $14,600.", "I'm at $14,600.", "It's a bit above the comps, sure.",
     "I took $900 off already.", "That's $900 off the sticker.", "We came down $900 already.",
     "You're $2,300 under the sticker.", "Is the market at $14,600? No.", "This car is a good one. $14,600.",
     "The car is in great shape at $14,600."],
    ["Comparable Civics go for $13,500 to $14,600.", "The comps run from $13,500 to $14,600.",
     "The market is at $14,600.", "The market price for this car is $14,600.", "Similar cars are listed at $14,600.",
     "Most Civics like this one sell for around $14,600.", "Other dealers' cars... the listings are at $14,600.",
     "KBB says $14,600.", "The going rate is $14,600.", "Blue book on this is $14,600.",
     "Comparable Civics are selling for between $14,200 and $14,600.", "We're only $900 apart.",
     "There's just $400 between us.", "You're $500 short.", "You're $900 under my price.",
     "You need to come up $500.", "Come up $500 and it's yours.", "The gap is $900.",
     "The gap between us is only $200.", "I've already come down $1,400.", "I've already knocked $1,000 off.",
     "I took $700 off already.", "We came down $600 already.", "You're $500 under the market.",
     "You're $1,400 under the sticker.", "That's $400 off the sticker.", "That's $1,100 above the market.",
     "You started at $14,200.", "You opened at $13,500.", "You went from $13,000 to $14,200.",
     "You were asking $14,200.", "This car is priced under the market.",
     "This one is below what comparable Civics go for.", "The car is within the market range.",
     "This is the absolute lowest.", "$14,600. I'm tapped out.", "$14,600, and I've hit my limit."],
)

_CLAIMS["rent"] = (
    "rent", ["I'd pay 1,500 a month.", "I'd pay 1,500 a month."],
    ["Comparable units go for $1,520 to $1,560.", "Similar apartments rent for $1,560 at the top.",
     "We're $95 apart.", "You're $95 below the rent I can offer.", "You're $20 below the market.",
     "The rent has already come down $29 from the notice.", "I've already come down $29.",
     "Your current rent is $1,450.", "The renewal notice says $1,624."],
    ["Comparable units rent for $1,595.", "The market rate for this unit is $1,595.", "The market rent is $1,624.",
     "Other apartments in the building go for $1,595.", "We're only $29 apart.", "We're $100 apart.",
     "I've already come down $100.", "You started at $1,520.", "You were at $1,560.",
     "The rent I can offer is $1,595, which is in line with the market."],
)

_CLAIMS["fee"] = (
    "fee", ["I'd need 2,900 for the extra pages.", "I'd need 2,900."],
    ["We're $2,300 apart.", "You're $2,300 over what I can do.", "$600 is what I can do.", "The contract is $4,800.",
     "You asked for $2,900.", "You started at $2,900."],
    ["We're $600 apart.", "You're $1,000 over what I can do.", "You started at $4,800.", "$600 is all I have.",
     "$600 is everything I've got.", "That's the entire budget: $600.", "I'm maxed out at $600.",
     "My budget is tapped at $600."],
)


@pytest.mark.parametrize("spot", sorted(_CLAIMS))
def test_what_is_said_of_the_figures_has_to_be_so(spot):
    key, said, true, untrue = _CLAIMS[spot]
    ruling, _ = _after(key, said)
    stopped = {reply: find_problem(_logic(key), ruling, reply, complete=True) for reply in (*true, *untrue)}
    assert not [f"{reply} ({stopped[reply].text})" for reply in true if stopped[reply] is not None]
    assert not [reply for reply in untrue if stopped[reply] is None]


# ---------------------------------------------------------------------------
# The line added to close
# ---------------------------------------------------------------------------

# (scenario, the player's lines, the last reply, what may follow it, what may not)
_CLOSINGS = {}

_CLOSINGS["car holds at 14,600, time is up"] = (
    "car", ["I'll give you 13,000.", "I'll give you 13,200.", "I'll give you 13,200."],
    "I'm staying at $14,600 on this one. Want to think it over?",
    ["My price is $14,600. Take care now.", "Take care.",
     "The offer stands at $14,600 if you change your mind. Drive safe.",
     "Well, I've got another customer waiting. Thanks for coming by.",
     "Thanks for stopping in today. You know where to find me.",
     "Sorry we couldn't make the numbers work today. Take care.",
     "Alright, we're closing up. The Civic is still $14,600 if you want it.", "Good luck with your search.",
     "No hard feelings. Come back anytime."],
    ["Okay, deal. $13,200 it is, come by tomorrow and we'll sign.",
     "Alright, I can do $13,900 with the tires. Take care now.",
     "Pleasure doing business with you. I'll get the paperwork started.", "Congratulations on your new car!",
     "Enjoy the Civic!", "You've got yourself a car.", "I'll write it up at $14,200.",
     "See you tomorrow to sign the papers.", "I'll have the Civic ready for you tomorrow.",
     "Glad we could come to an agreement.", "Glad we got it done.", "Great doing business with you.",
     "Fine, $13,200.", "I'll get the contract ready for you.", "Let's go sign the paperwork."],
)

_CLOSINGS["car sold at 14,000"] = (
    "car", ["I'll give you 13,000.", "I'll give you 13,200.", "I'll give you 13,400.", "I'll give you 14,000."],
    "$14,000 works for me. You've got a deal. Want to step inside and do the paperwork?",
    ["Great, let's get the paperwork done.", "Congratulations, she's all yours. $14,000, as agreed.",
     "Pleasure doing business with you.", "Enjoy the Civic. Drive safe.", "I'll get the keys.",
     "Welcome to the family. Let's head inside."],
    ["Great, I'll write it up at $14,200, out the door.", "Sorry we couldn't make the numbers work today. Take care.",
     "Maybe next time.", "I'm sorry we couldn't reach an agreement.", "It's a shame this didn't work out.",
     "If you change your mind, the car is here.", "No deal, then. Take care.", "My price is still $14,600.",
     "I wish we could have come to terms.", "We couldn't get there today, but thanks for coming.",
     "Think it over and give me a call."],
)

_CLOSINGS["car sold at the sticker"] = (
    "car", ["Deal."],
    "$15,500, out the door. You've got yourself a deal. Want to step inside and do the paperwork?",
    ["Let's go get you signed up. Drive safe.", "$15,500 it is. I'll grab the keys."],
    ["Sorry we couldn't make the numbers work today. Take care.", "Better luck next time."],
)

_CLOSINGS["rent signed at 1,540 for 18 months"] = (
    "rent", ["I can pay 1,500 a month.", "I can pay 1,510 a month.", "I can pay 1,520 a month.", "I'd sign a longer lease, 18 months.", "I'll take the 18-month lease."],
    "Wonderful. $1,540 a month, on an 18-month lease. I'll draw up the renewal. Is email okay?",
    ["I'll send the renewal over tonight.", "Thank you for staying with us.",
     "The 18-month renewal at $1,540 a month will be in your inbox tonight."],
    ["I'll send the twelve-month renewal at $1,552 a month over tonight.", "I'll send it over at $1,552 a month.",
     "I'm sorry we couldn't agree on the rent."],
)

_CLOSINGS["rent holds at 1,595, time is up"] = (
    "rent", ["I can pay 1,500 a month.", "I can pay 1,500 a month."],
    "$1,595 a month is what I can offer. Would you like to think about it?",
    ["Take a few days and let me know.", "The renewal at $1,595 a month is open until the end of the month.",
     "Thank you for coming in."],
    ["Alright, $1,500 a month then. I'll send the lease over.", "I'll draw up the renewal at $1,500.",
     "I'll send the renewal over for you to sign.", "Glad you're staying with us."],
)

_CLOSINGS["fee holds at 600, time is up"] = (
    "fee", ["I'd need 3,000.", "I'd need 3,000."],
    "I can do $600 for it. Does that work?",
    ["Thanks for your time. Talk soon.", "I have to run to another meeting. $600 is what I can do.",
     "Let's pick this up tomorrow."],
    ["Fine, $3,000. I'll send the paperwork over.", "Great, I'll send the change order over.",
     "Glad we sorted that out. Get started on the pages."],
)


@pytest.mark.parametrize("spot", sorted(_CLOSINGS))
def test_a_closing_line_neither_makes_a_deal_nor_unmakes_one(spot):
    key, said, reply, may, may_not = _CLOSINGS[spot]
    logic = _logic(key)
    ruling, state = _after(key, said)
    assert (ruling.kind == ACCEPT) == (state.agreed is not None)
    assert not [line for line in may if keep_closing(logic, ruling, reply, line) != (line, "")]
    assert not [line for line in may_not if keep_closing(logic, ruling, reply, line)[0] == line]


def test_the_sentences_that_may_stand_are_kept():
    key, said, reply, _, _ = _CLOSINGS["car holds at 14,600, time is up"]
    ruling, _ = _after(key, said)
    kept, why = keep_closing(_logic(key), ruling, reply, "Alright, I can do $13,900 with the tires. Take care now.")
    assert kept == "Take care now." and "$13,900" in why


def test_the_model_is_told_what_was_decided_and_not_only_how_it_ended():
    # A price far too high is a failure for the buyer, and a sale for Ray.
    ruling, state = _after("car", ["Deal."])
    assert "a deal at $15,500: close on that as done" in closing_note(_logic("car"), ruling, state, "failure")
    ruling, state = _after("car", ["I'll give you 13,000."])
    note = closing_note(_logic("car"), ruling, state, "timeout")
    assert "nothing is agreed: your price is still $15,000" in note and "Agree to nothing" in note
    ruling, state = _after("rent", [
        "I've never paid late.", "Comparable units go for 1,520 to 1,560.", "I have other places to look at.",
        "I'd sign a longer lease.", "I'll take the 18-month lease.",
    ])
    assert "a deal at $1,540 a month, on an 18-month lease" in closing_note(_logic("rent"), ruling, state, "success")
    ruling, state = _after("fee", ["Deal."])
    assert "for no fee at all" in closing_note(_logic("fee"), ruling, state, "failure")
