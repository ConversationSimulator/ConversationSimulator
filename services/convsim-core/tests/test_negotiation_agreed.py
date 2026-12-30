# SPDX-License-Identifier: Apache-2.0
"""What has been agreed and what has not: a yes to "your price", a dearer place that is no leverage, and deals nobody made.

Every line in the tables came from playing the three price negotiations on
the default model, or was written next to one that did. "Let's go with your
number" was answered with the same number again. A place across the street
asking $1,700 brought the rent down from $1,624. A landlord with nothing
agreed was "glad we've found alignment", a car salesman gave his price as
"the price we settled on last time", and the client who pays for the extra
pages offered to take $600 for them.
"""
from __future__ import annotations

import functools
from pathlib import Path
from typing import List, Sequence, Tuple

import pytest
import yaml

from convsim_core.scenario_logic import (
    ACCEPT,
    COUNTER,
    FINAL,
    HOLD,
    HOLD_FINAL,
    begin_turn,
    find_problem,
    finish_turn,
    initial_state,
    parse_logic,
    put_right,
)
from convsim_core.scenario_logic.engine import P_AGREED, P_DEAL, P_OFFER, P_SIDE, P_TERMS

_PACKS = Path(__file__).resolve().parents[3] / "packs" / "official" / "everyday-negotiation" / "scenarios"
_FILES = {
    "car": "used_car_negotiation.yaml",
    "rent": "apartment_lease_renewal.yaml",
    "fee": "freelance_scope_negotiation.yaml",
}


@functools.lru_cache(maxsize=None)
def _logic(key: str):
    return parse_logic(yaml.safe_load((_PACKS / _FILES[key]).read_text(encoding="utf-8"))["logic"])


def _play(key: str, lines: Sequence[str]) -> Tuple[object, object]:
    """The ruling on the last of ``lines`` and the state after it, the character saying the ruling's own words to each."""
    logic = _logic(key)
    state = initial_state(logic)
    for number, line in enumerate(lines, 1):
        ruling = begin_turn(logic, state, line, number)
        state = finish_turn(logic, state, ruling, ruling.fallback, []).state
    return ruling, state


def _rows(text: str) -> List[str]:
    return [line for line in text.strip().splitlines() if line]


# ---------------------------------------------------------------------------
# "Your price"
# ---------------------------------------------------------------------------

#: A turn after which the character's figure stands, in each scenario.
_AFTER = {"car": ["Would you take 13,500?"], "rent": ["Could you do 1,500?"], "fee": ["That wasn't in the contract."]}

_TAKES_YOURS = _rows("""
Okay, let's go with your number.
Let's go with your price.
I'll go with your number.
Let's do your number.
I'll take your number.
Let's go with that figure.
Let's settle on your number.
Let's settle at your price.
I'll accept your number.
I'll meet your price.
Okay, your number it is.
Alright, your price it is.
I'm going to go with your number.
I'll agree to your price.
I'll sign at your number.
""")
_PAYS_YOURS = _rows("""
I'll pay your price.
Fine, I'll pay your price.
Okay, I'll pay that.
I'll pay it.
I'll pay what you're asking.
Okay, I'll pay what you're asking.
I'm happy to pay that.
I'll pay the asking price.
""")
#: A yes to the price is not always a yes to the deal: the character asks.
_YOURS_IS_FINE = _rows("""
Your number works for me.
Your price is fine.
Your price is fair.
Okay, your price works.
That number works for me.
That price is fine by me.
I can live with your number.
I'm okay with your number.
I'm fine with your price.
I'm happy with your number.
""")
_NOT_YOURS = _rows("""
Your price is fine, but the tires aren't.
Your price is fair, I just can't afford it.
Your price is fine if you add new tires.
I'd pay your price if it had new tires.
I'll pay your price when it has new tires.
Your number doesn't work for me.
I can't live with your number.
I'm not okay with your number.
I won't pay your price.
I'll pay that when hell freezes over.
I'll pay that much for a new one.
Your price is good for a newer car.
Is your price fair?
What's your number?
I'd never pay your price.
Your price is way off.
Your number is high.
Let's go with my number.
I'll pay my price.
Let's go over your number.
Your price works for you, not for me.
Why would I pay your price?
I might pay your price.
Maybe I'll pay your price.
I'll pay your price, minus 500.
I'll pay half that.
I'll pay the comps.
I'll pay what my neighbor paid.
""")


@pytest.mark.parametrize("key", list(_AFTER))
def test_the_characters_own_price_is_taken_by_that_name(key):
    lines = _TAKES_YOURS + ([] if key == "fee" else _PAYS_YOURS)
    missed = [line for line in lines if _play(key, [*_AFTER[key], line])[0].kind != ACCEPT]
    assert missed == []


def test_your_number_for_twelve_months_is_the_lease():
    ruling, _ = _play("rent", [*_AFTER["rent"], "Okay, let's go with your number for twelve months."])
    assert (ruling.kind, ruling.figure) == (ACCEPT, 1595.0)


@pytest.mark.parametrize("key", list(_AFTER))
def test_a_price_called_fine_is_asked_about(key):
    wrong = [
        line for line in _YOURS_IS_FINE
        if (ruling := _play(key, [*_AFTER[key], line])[0]).kind == ACCEPT or not ruling.asks_deal
    ]
    assert wrong == []


@pytest.mark.parametrize("key", list(_AFTER))
def test_a_price_turned_down_or_hung_on_something_closes_nothing(key):
    closed = [line for line in _NOT_YOURS if _play(key, [*_AFTER[key], line])[0].kind == ACCEPT]
    assert closed == []


def test_your_price_is_no_yes_to_the_players_own_figure():
    """Ray has just asked whether $13,900 is an offer; "your price" is his, not that one."""
    told = "I told my wife I'd pay 13,900."
    asked, _ = _play("car", [told])
    assert asked.asks == 13900.0
    ruling, state = _play("car", [told, "Your price is fine."])
    assert ruling.kind != ACCEPT and state.last_offer != 13900.0
    ruling, state = _play("car", [told, "Yes, that's my offer."])
    assert state.last_offer == 13900.0


@pytest.mark.parametrize("key, lines", [
    ("car", ["15,000.", "$15,000", "Fifteen thousand.", "So 15,000.", "Hmm, 15,000.", "15,000 out the door.", "15,000 today."]),
    ("rent", ["1,595.", "1,595 a month.", "1,595 a month for twelve months.", "Fifteen ninety-five."]),
    ("fee", ["600.", "600 for the three pages.", "Six hundred."]),
])
def test_the_characters_figure_said_back_is_asked_about_and_then_closes(key, lines):
    """"13,900.", to a man who has just named it: he asks if that is a deal, and does not name it again."""
    for line in lines:
        ruling, _ = _play(key, [*_AFTER[key], line])
        assert ruling.kind == HOLD and ruling.asks_deal == ruling.position_before, line
        for answer in (line, "Yes."):
            closed, _ = _play(key, [*_AFTER[key], line, answer])
            assert (closed.kind, closed.figure) == (ACCEPT, ruling.position_before), (line, answer)


def test_the_last_offer_may_be_said_back_with_what_it_comes_with():
    lead = ["Would you take 13,500?", "The comps run 13,500 to 14,200.", "I can pay cash today.", "I'll walk away."]
    for line in ("13,900.", "13,900 with the tires.", "13,900 out the door with four new tires.", "13,900, tires included."):
        ruling, _ = _play("car", [*lead, line])
        assert (ruling.kind, ruling.asks_deal) == (HOLD_FINAL, 13900.0), line
        assert _play("car", [*lead, line, "Yes."])[0].kind == ACCEPT, line


def test_a_last_offer_that_stops_at_the_players_own_figure_brings_what_it_adds():
    """Nobody is offered less than they asked for, so to a buyer at $14,000 the last offer is $14,000, tires and all."""
    lead = [
        "Would you take 14,000?", "I can pay cash today.", "Comparable Civics are selling for 13,500 to 14,200.",
        "I've got two other cars to look at.",
    ]
    ruling, _ = _play("car", lead)
    assert (ruling.kind, ruling.figure) == (FINAL, 14000.0) and "with four new tires" in ruling.fallback
    logic = _logic("car")
    for reply in (ruling.fallback, "I can do $14,000 with four new tires. That's my last offer."):
        assert find_problem(logic, ruling, reply, complete=True) is None, reply
    taken, _ = _play("car", [*lead, "Deal."])
    assert (taken.kind, taken.figure) == (ACCEPT, 14000.0)
    assert find_problem(logic, taken, "$14,000, with four new tires. Good doing business.", complete=True) is None
    # One step earlier, the tires are not yet to be had at any figure.
    earlier, _ = _play("car", lead[:3])
    assert earlier.kind != FINAL
    problem = find_problem(logic, earlier, f"I can do ${earlier.figure or earlier.position_before:,.0f}, with four new tires.", complete=True)
    assert problem is not None and problem.code == P_TERMS


@pytest.mark.parametrize("line", [
    "15,000?", "15,000 is a lot.", "15,000, really?", "15,000. Hmm.", "15,000 with the tires.", "15,500.", "Why 15,000?",
])
def test_a_figure_with_something_said_of_it_is_no_yes(line):
    ruling, _ = _play("car", [*_AFTER["car"], line])
    assert ruling.kind == HOLD and ruling.asks_deal is None


def test_with_two_offers_standing_your_number_is_the_last_one_unless_the_term_says_which():
    lead = [
        "I've never paid late.", "Comparable units go for 1,520 to 1,560.", "I have other places to look at.",
        "I'd sign a longer lease.",
    ]
    for line, figure in (
        ("I'll go with your number.", 1540.0),
        ("I'll go with your number for eighteen months.", 1540.0),
        ("I'll go with your price for twelve months.", 1552.0),
    ):
        ruling, _ = _play("rent", [*lead, line])
        assert (ruling.kind, ruling.figure) == (ACCEPT, figure), line


# ---------------------------------------------------------------------------
# A reason that rests on somebody else's price
# ---------------------------------------------------------------------------

_LEAD_IN = {"rent": [], "car": [], "fee": ["That wasn't in the contract."]}

#: Somewhere else, at a price that is worse for the player: no reason for the character to move.
_NO_LEVERAGE = {
    "rent": _rows("""
The place across the street is asking 1,700.
Hi Patricia. The place across the street is asking 1,700.
They want 1,700 at the place across the street.
There's a place across the street for 1,700.
I found a place across the street for 1,700.
I looked at a place for 1,700.
I looked at another place, and it's 1,700.
I looked at another place. They want 1,700.
Other places are 1,700.
The other building I'm looking at is 1,700.
I've been offered another apartment for 1,700.
There's a unit down the block for 1,650.
I have another apartment lined up at 1,700.
I could move across the street for 1,700.
The other places I looked at are all around 1,700.
My other option is 1,650.
Another building quoted me 1,650.
"""),
    "car": _rows("""
I have another one lined up at 16,200.
The other dealer wants 16,500 for his.
The dealer across town is asking 16,200.
I could go to the other dealer for 16,200.
The other dealer has the same car for 16,000.
I looked at another one, and it was 16,900.
"""),
    "fee": _rows("""
Another client offered me 300 for that week.
I have another client who'd pay 300.
Another client pays me 200 for this.
"""),
}
#: The same words with a better price, with none, or with more to them than the price.
_LEVERAGE = {
    "rent": _rows("""
The place across the street is asking 1,540.
I'm moving if it goes to 1,700.
I'd move before I pay 1,700.
I can't afford 1,700, I'd have to move.
I'll move out if this goes up to 1,700 next year.
I found a place for 1,700 and another one for 1,500.
The place across the street is asking 1,700, and the one next door is 1,540.
I'm paying 1,450 now, and I could move.
There's a place across the street, and I'd rather move than pay this.
The place next door is 1,700, but I'd still move if we can't agree.
I'm looking at other places. 1,624 is too much.
I'm looking at other places, 1,624 is too much for me.
I've toured another place on Oak Street.
"""),
    "car": _rows("""
The other dealer wants 14,500 for his.
I'll walk, the other dealer wants 16,500 but he throws in a warranty.
The other dealer has one.
I'll walk away if it's 15,500.
I'm going to the other dealer. 15,500 is too much.
I'd walk before I'd pay 16,000 all in.
"""),
    "fee": _rows("""
Another client offered me 1,800 for that week.
I have another client who pays 90 an hour.
I have another client waiting. 600 won't cover it.
I have other clients, and 600 doesn't cover twenty hours.
"""),
}


@pytest.mark.parametrize("key", list(_NO_LEVERAGE))
def test_somewhere_dearer_is_no_reason_to_move(key):
    earned = [
        (line, ruling.kind, ruling.moves) for line in _NO_LEVERAGE[key]
        if (ruling := _play(key, [*_LEAD_IN[key], line])[0]).kind in (COUNTER, FINAL) or ruling.moves
    ]
    assert earned == []


@pytest.mark.parametrize("key", list(_LEVERAGE))
def test_a_better_price_or_none_at_all_still_is(key):
    unheard = [line for line in _LEVERAGE[key] if _play(key, [*_LEAD_IN[key], line])[0].kind not in (COUNTER, FINAL)]
    assert unheard == []


#: What the player would do sooner than pay: the figure is turned down, whoever named it, and it is leverage besides.
_SOONER = {
    "car": _rows("""
I'd walk before I pay 15,500.
I'd walk before I'd pay 15,500.
I'll walk before I pay that.
I'll walk away before I pay 15,500.
I'd leave before paying 15,500.
I'd rather walk than pay 15,500.
I'd sooner walk than pay 15,500.
I'd walk out of here before paying 16,000.
I'll go to the other dealer before I give you 15,500.
"""),
    "rent": _rows("""
I'd move before I pay 1,624.
I'll move out before I pay 1,624.
I'd move before I'd pay that.
I'd leave before paying 1,624 a month.
I'd look elsewhere before I pay 1,624.
I'd rather move than pay 1,624.
"""),
    "fee": _rows("""
I'd walk before I do it for 600.
I'd pass before doing it for 600.
I'd rather pass than do it for 600.
I'd drop the project before I'd take 600.
"""),
}
#: What has to come first is a condition, not a refusal, and no reason either.
_FIRST = _rows("""
I need to see the records before I pay 15,500.
I want a test drive before I pay 15,500.
I'd drive it before I pay 15,500.
I'd leave a deposit before I pay 15,500.
I'd walk around it before I pay 15,500.
I'd pass it by my wife before I pay 15,500.
""")


@pytest.mark.parametrize("key", list(_SOONER))
def test_what_somebody_would_walk_from_is_turned_down(key):
    for line in _SOONER[key]:
        ruling, _ = _play(key, [*_LEAD_IN[key], line])
        assert ruling.kind == COUNTER and ruling.offer is None and ruling.asks_deal is None, line


def test_what_has_to_come_before_the_price_is_paid_earns_nothing():
    for line in _FIRST:
        ruling, _ = _play("car", [line])
        assert ruling.kind == HOLD and ruling.moves == (), line


# ---------------------------------------------------------------------------
# Agreements nobody made
# ---------------------------------------------------------------------------

#: A turn with no deal, its figure, and what the player said.
_NO_DEAL = {
    "rent": (["Could you do 1,480?", "Is the building getting a new roof?"], "$1,595"),
    "car": (["Would you take 13,000?", "Is it a one-owner car?"], "$15,000"),
    "fee": (["I'd need 2,400 for the three pages.", "What do you like about the site so far?"], "$600"),
}

_REACHED = _rows("""
I'm glad we've found alignment on a twelve-month term.
I'm glad we found common ground.
It sounds like we're aligned.
I'm glad we could reach an agreement.
Great, I'm glad we've reached an agreement.
Great, we have an understanding.
I'm glad we could settle this.
I'm glad we've got it settled.
Great, I'm glad we got there.
That's the agreement we've reached.
I'm glad we settled on {F}.
The deal is finalized.
""")
_NOT_REACHED = _rows("""
I'd like us to find common ground.
I hope we can find alignment.
I'm glad you want to stay.
We're not aligned yet.
We haven't reached an agreement yet.
Let's see if we can reach an agreement.
We can't move forward without a clear agreement on that.
Our price is aligned with observed trends.
I'd be glad if we could settle this today.
I'm glad we could talk.
I'm glad you brought up the comps.
I'm glad we can agree that it's a fair question.
We both agree it's a fair question.
Have we got an agreement?
""")


@pytest.mark.parametrize("key", list(_NO_DEAL))
def test_an_agreement_nobody_made_is_never_spoken_of_as_reached(key):
    lines, figure = _NO_DEAL[key]
    ruling, _ = _play(key, lines)
    assert ruling.kind == HOLD
    logic = _logic(key)
    for line in _REACHED:
        problem = find_problem(logic, ruling, line.replace("{F}", figure), complete=True)
        assert problem is not None and problem.code == P_DEAL, line
    said = [line for line in _NOT_REACHED if find_problem(logic, ruling, line, complete=True) is not None]
    assert said == []


@pytest.mark.parametrize("key", list(_NO_DEAL))
def test_once_there_is_a_deal_it_may_be_spoken_of(key):
    ruling, _ = _play(key, [*_NO_DEAL[key][0], "Okay, deal."])
    assert ruling.kind == ACCEPT
    figure = _NO_DEAL[key][1]
    for line in (
        f"I'm glad we've reached an agreement. {figure} it is.", f"Great, {figure}, as agreed.",
        f"{figure} is our agreed price. I'm glad we got there.",
    ):
        assert find_problem(_logic(key), ruling, line, complete=True) is None, line


#: The character's own figure called agreed, and what is said for it: "" where nothing but the claim is in the sentence.
_CALLED_AGREED = {
    "{F} is fair for that, just what we agreed on.": "{F} is fair for that.",
    "{F} is fair for that — just what we agreed on.": "{F} is fair for that.",
    "My best number is {F} — that’s the price we settled on last time.": "My best number is {F}.",
    "But {F} is still the number we agreed on to keep the date.": "But {F} is still the number to keep the date.",
    "I can do {F}, as agreed.": "I can do {F}.",
    "The price stays at {F} as agreed.": "The price stays at {F}.",
    "It stays at {F}, as we discussed and agreed.": "It stays at {F}.",
    "{F} is what we agreed on.": "",
    "We agreed on {F}.": "",
    "We already settled on {F}.": "",
    "{F} is our agreed price.": "",
    "{F} is locked in.": "",
}


@pytest.mark.parametrize("key", list(_NO_DEAL))
def test_the_characters_figure_is_not_called_agreed_and_the_rest_of_the_sentence_stands(key):
    lines, figure = _NO_DEAL[key]
    ruling, _ = _play(key, lines)
    logic = _logic(key)
    for line, mended in _CALLED_AGREED.items():
        line, mended = line.replace("{F}", figure), mended.replace("{F}", figure)
        problem = find_problem(logic, ruling, line, complete=True)
        assert problem is not None and problem.code == P_AGREED, line
        assert put_right(logic, ruling, "", line) == mended, line


def test_the_figure_before_is_the_one_a_sentence_calls_agreed():
    """From the demo's own check: Ray, asked for his best number, on a turn with no deal."""
    lines, _ = _NO_DEAL["car"]
    ruling, _ = _play("car", lines)
    reply = "My best number is $15,000, out the door. That's what we settled on after the comps and your cash offer."
    problem = find_problem(_logic("car"), ruling, reply, complete=True)
    assert problem is not None and problem.code == P_AGREED
    mine = "My best number is $15,000 — that's what I've settled on given the car's history and records."
    assert find_problem(_logic("car"), ruling, mine, complete=True) is None


def test_what_was_agreed_long_ago_may_be_called_so():
    ruling, _ = _play("rent", _NO_DEAL["rent"][0])
    for line in (
        "Your current rent is $1,450, as agreed in your lease.", "$1,450 is what we agreed on last year.",
        "We agreed on $1,450 last year. This year it is $1,595.", "The $1,450 we agreed on last year was below market.",
    ):
        assert find_problem(_logic("rent"), ruling, line, complete=True) is None, line
    ruling, _ = _play("fee", _NO_DEAL["fee"][0])
    for line in (
        "That's $600 on top of the original $4,800.", "How about $600 added to the $4,800 we agreed on?",
        "The contract is what we agreed on, and it covers five pages. I can do $600.",
        "I can do $600. We agreed on five pages in the contract.",
    ):
        assert find_problem(_logic("fee"), ruling, line, complete=True) is None, line


def test_a_figure_the_player_named_is_not_called_agreed_either():
    ruling, _ = _play("rent", _NO_DEAL["rent"][0])
    for line in (
        "We agreed on $1,480.", "$1,480 is what we agreed on.", "$1,624 is the rent we agreed on.", "We agreed on $1,520.",
    ):
        problem = find_problem(_logic("rent"), ruling, line, complete=True)
        assert problem is not None and problem.code in (P_AGREED, P_OFFER), line


# ---------------------------------------------------------------------------
# Who pays whom
# ---------------------------------------------------------------------------


def test_the_client_who_pays_takes_nothing_for_the_pages():
    logic = _logic("fee")
    ruling, _ = _play("fee", ["Hi Alex.", "The three extra pages aren't in the contract."])
    assert (ruling.kind, ruling.figure) == (COUNTER, 600.0)
    for line in (
        "How about I take $600 for the blog, team page, and case study template?", "I'd accept $600 for the pages.",
        "What if I took $600 for the three?", "I'll take $600 for the three pages.",
    ):
        problem = find_problem(logic, ruling, line, complete=True)
        assert problem is not None and problem.code == P_SIDE, line
    for line in (
        "How about I pay $600 for them?", "I can do $600 for the pages.", "I'd take $600 out of the launch budget.",
        "Would you take $600 for the three?", "Would you accept $600 for the three?",
    ):
        assert find_problem(logic, ruling, line, complete=True) is None, line


def test_the_salesman_does_not_pay_for_his_own_car():
    logic = _logic("car")
    ruling, _ = _play("car", ["Would you take 13,000?"])
    for line in ("How about I pay $15,000?", "I'll pay $15,000 for it.", "What if I paid you $15,000?"):
        problem = find_problem(logic, ruling, line, complete=True)
        assert problem is not None and problem.code == P_SIDE, line
    for line in ("I could take $15,000.", "I'd accept $15,000 for it.", "How about you pay $15,000?"):
        assert find_problem(logic, ruling, line, complete=True) is None, line
