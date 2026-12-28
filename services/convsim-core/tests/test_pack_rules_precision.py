# SPDX-License-Identifier: Apache-2.0
"""The scenarios that ship, played line by line: what is read from a line, and what is not.

A rule is only as good as the reading of the line it rules on. A salesman
whose ladder is enforced to the dollar is still wrong if "sure, let's take it
for a drive" closes the sale, if a deposit is taken for the price, or if the
character can answer a deal the engine made with "that's too low". These are
the lines a careful review found the engine misreading, each played against
the scenario as it ships, with the reading it must give from now on.

One asymmetry runs through all of it. A yes, a move or an order that is
missed costs the player a line: the character asks, and they say it again. A
yes that was never said ends the conversation at a price nobody agreed to,
and a wrong item on the bill stays there. So closing a deal takes words that
could mean nothing else, and anything merely possible makes the character
ask.
"""
from __future__ import annotations

import functools
from pathlib import Path
from typing import Dict, List, Optional

import pytest
import yaml

from convsim_core.scenario_logic import (
    ACCEPT,
    COUNTER,
    HOLD,
    HOLD_FINAL,
    begin_turn,
    check_reply,
    closing_words,
    finish_turn,
    initial_state,
    parse_logic,
    repair_reply,
    report,
)
from convsim_core.scenario_logic.amounts import find_amounts
from convsim_core.scenario_logic.bill import read_cancelled, read_kept, read_order
from convsim_core.scenario_logic.reading import find_moves

_PACKS = Path(__file__).resolve().parents[3] / "packs" / "official"
_SCENARIOS = {
    "car": "everyday-negotiation/scenarios/used_car_negotiation.yaml",
    "rent": "everyday-negotiation/scenarios/apartment_lease_renewal.yaml",
    "fee": "everyday-negotiation/scenarios/freelance_scope_negotiation.yaml",
    "refund": "everyday-negotiation/scenarios/customer_service_refund.yaml",
    "raise": "difficult-conversations/scenarios/ask_for_raise.yaml",
    "apology": "difficult-conversations/scenarios/missed_deadline_apology.yaml",
    "coffee": "language-cafe/scenarios/spanish_coffee.yaml",
    "store": "language-cafe/scenarios/japanese_convenience_store.yaml",
}


@functools.lru_cache(maxsize=None)
def _logic(key: str):
    doc = yaml.safe_load((_PACKS / _SCENARIOS[key]).read_text(encoding="utf-8"))
    variables = list(((doc.get("state") or {}).get("variables") or {}).keys())
    return parse_logic(doc["logic"], variables=variables)


def _play(key: str, lines: List[str], replies: Optional[Dict[int, str]] = None):
    """Play ``lines`` against the scenario; the character says the ruling's own line.

    ``replies`` puts other words in the character's mouth on the turns it
    names (from 1). Returns the logic, the state it is left in, and each
    turn's ruling and result.
    """
    logic = _logic(key)
    state = initial_state(logic)
    turns = []
    for number, line in enumerate(lines, 1):
        ruling = begin_turn(logic, state, line, number)
        said = (replies or {}).get(number, ruling.fallback or "")
        result = finish_turn(logic, state, ruling, said, [])
        turns.append((ruling, result))
        state = result.state
        if result.ending:
            break
    return logic, state, turns


def _holds(expect: str, ruling, result) -> bool:
    """Whether the last turn came out as ``expect`` says.

    ``accept`` / ``!accept``: the deal was, or was not, made on this line.
    ``asksdeal=N``: no deal; the character asks whether there is one at N.
    ``!asksdeal``: no deal and no such question. ``offer=N`` / ``!offer``:
    the line was, or was not, read as an offer of N. ``value=N``: the figure
    read from the line, offered or only named. ``move=id`` / ``!move=id``,
    ``order=item:count`` / ``!order=item``: what the ruling found in it.
    """
    name, _, arg = expect.partition("=")
    accepted = ruling.kind == ACCEPT
    if name == "accept":
        return accepted
    if name == "!accept":
        return not accepted
    if name == "asksdeal":
        return not accepted and ruling.asks_deal is not None and abs(ruling.asks_deal - float(arg)) < 0.005
    if name == "!asksdeal":
        return not accepted and ruling.asks_deal is None
    if name == "offer":
        return ruling.offer is not None and abs(ruling.offer.value - float(arg)) < 0.005
    if name == "!offer":
        return ruling.offer is None
    if name == "value":
        got = ruling.offer.value if ruling.offer is not None else ruling.named
        return got is not None and abs(got - float(arg)) < 0.005
    if name == "move":
        return arg in ruling.moves
    if name == "!move":
        return arg not in ruling.moves
    ordered = dict(ruling.ordered)
    if name == "order":
        item, _, count = arg.partition(":")
        return item in ordered and (not count or ordered[item] == int(count))
    if name == "!order":
        return arg not in ordered
    raise AssertionError(f"unknown expectation {expect!r}")


def _check(key: str, lines: List[str], expect: str) -> None:
    _, _, turns = _play(key, lines)
    ruling, result = turns[-1]
    assert len(turns) == len(lines), f"the conversation ended before {lines[-1]!r}"
    said = f"{ruling.kind}/{ruling.why}, offer {ruling.offer}, named {ruling.named}, asks deal {ruling.asks_deal}"
    assert _holds(expect, ruling, result), f"{lines[-1]!r}: wanted {expect}, got {said}"
    if expect.startswith("!accept") or expect.startswith("asksdeal") or expect == "!asksdeal":
        assert not result.ending and result.state.agreed is None


# The buyer offers $14,800 and gives a reason: Ray comes to the buyer's own figure.
MET = ["I'll give you 14,800", "the comps say 13,500"]
# Down the lease's three steps, then the longer lease brings out the last offer:
# $1,540 a month on 18 months, with $1,552 on 12 still standing.
TERMS = [
    "Could you do 1,500 a month?",
    "Comparable units list at 1,520 to 1,560.",
    "I've paid on time every month for three years.",
    "What if I signed an 18-month lease?",
]


# ---------------------------------------------------------------------------
# A yes is a yes only when it could be nothing else
# ---------------------------------------------------------------------------

_YES_TO_SOMETHING_ELSE = [
    ("car", ["I agree, she's a beauty. But fifteen-five is too much."], "!accept"),
    ("car", ["Sure, let's do that."], "!accept"),
    ("car", ["I'll take it for a test drive first."], "!accept"),
    ("car", ["Saturday works for me for a test drive."], "!accept"),
    ("car", ["You're on the high side for this car."], "!accept"),
    ("car", ["That's a great deal of money for a 2019."], "!accept"),
    ("car", ["We agreed on nothing yet."], "!accept"),
    ("car", ["Okay, done looking. Let's talk price."], "!accept"),
    ("rent", ["Yes, I got the notice. I agree it's time to talk."], "!accept"),
    ("fee", ["I agree the launch matters."], "!accept"),
    ("car", ["I agree with you that it's clean."], "!accept"),
    ("car", ["Sure."], "!accept"),
    ("car", ["Okay."], "!accept"),
    ("car", ["Sounds good, let's take a look at it."], "!accept"),
    ("car", ["That works for me as a starting point."], "!accept"),
    ("car", ["I can do that test drive now."], "!accept"),
    ("car", ["Let's do it this way: you show me the service records."], "!accept"),
    ("car", ["I accept that it's a nice car."], "!accept"),
    ("car", ["Great, sold on the color at least."], "!accept"),
    ("car", ["Yes, done my homework on this one."], "!accept"),
]


@pytest.mark.parametrize("key, lines, expect", _YES_TO_SOMETHING_ELSE)
def test_agreeing_with_something_else_closes_no_deal(key, lines, expect):
    _check(key, lines, expect)


# "I've got 15,000 in mind maybe" is no offer: Ray asks "Are you offering $15,000?"
_ANSWERS_TO_ARE_YOU_OFFERING = [
    ("car", ["I've got 15,000 in mind maybe", "Right, that's what the website said."], "!accept"),
    ("car", ["I've got 15,000 in mind maybe", "Right now I'm just looking."], "!accept"),
    ("car", ["I've got 15,000 in mind maybe", "Yeah right."], "!accept"),
    ("car", ["I've got 15,000 in mind maybe", "Absolutely ridiculous question."], "!accept"),
    ("car", ["I've got 15,000 in mind maybe", "Sure thing, whatever you say, pal."], "!accept"),
    ("car", ["I've got 15,000 in mind maybe", "Okay so what else comes with it?"], "!accept"),
    ("car", ["I've got 15,000 in mind maybe", "Right. And the tires?"], "!accept"),
    ("car", ["I've got 15,000 in mind maybe", "It is a nice car."], "!accept"),
    ("car", ["I've got 15,000 in mind maybe", "Yes."], "accept"),
    ("car", ["I've got 15,000 in mind maybe", "Yes, that's my offer."], "accept"),
    ("car", ["I've got 15,000 in mind maybe", "Yeah, I am."], "accept"),
    ("car", ["I've got 15,000 in mind maybe", "That's right."], "accept"),
]


@pytest.mark.parametrize("key, lines, expect", _ANSWERS_TO_ARE_YOU_OFFERING)
def test_only_an_answer_confirms_a_figure_the_character_asked_about(key, lines, expect):
    _check(key, lines, expect)


_CLOSING = [
    ("car", MET + ["Thanks, I'll pass."], "!accept"),
    ("car", MET + ["Fine, I'm leaving."], "!accept"),
    ("car", MET + ["Thanks for the price. I'm going to keep looking at other cars."], "!accept"),
    ("car", MET + ["Okay, thanks, but I need to think about it."], "!accept"),
    ("car", MET + ["Great, thanks."], "accept"),
    ("car", MET + ["Sounds good."], "accept"),
    ("car", MET + ["Deal."], "accept"),
    ("car", MET + ["Perfect, I'll bring the check tomorrow."], "!accept"),
    ("car", ["I'll give you 13,000", "Okay."], "asksdeal=15000"),
    ("car", ["I'll give you 13,000", "Okay.", "Yes."], "accept"),
    ("car", ["I'll give you 13,000", "Okay.", "No, 14,000."], "!accept"),
    ("car", ["I'll give you 13,000", "Okay.", "Sure, let's take it for a drive."], "!accept"),
    ("car", ["I'll give you 13,000", "Deal."], "accept"),
    ("car", ["I'll give you 13,000", "I'll take it."], "accept"),
    ("car", ["I'll give you 13,000", "You said 14,200. Deal."], "!accept"),
    ("fee", ["Sure, I can do that."], "asksdeal=0"),
    ("fee", ["Sure, I can do that.", "Yes."], "accept"),
    ("fee", ["Sure, I can do that.", "No, it'd be 1,800."], "!accept"),
    ("car", ["Sure."], "!asksdeal"),
]


@pytest.mark.parametrize("key, lines, expect", _CLOSING)
def test_a_deal_takes_words_that_name_it_or_a_yes_to_the_deal_question(key, lines, expect):
    _check(key, lines, expect)


def test_a_bare_okay_is_asked_whether_it_is_a_deal_and_the_reply_must_ask_it():
    logic, _, turns = _play("car", ["I'll give you 13,000", "Okay."])
    ruling, result = turns[-1]
    assert ruling.kind == HOLD and ruling.why == "asked_for_deal"
    assert ruling.asks_deal == 15000 and ruling.question == "So do we have a deal at $15,000?"
    assert ruling.fallback.endswith(ruling.question)
    assert result.state.position == 15000 and result.state.agreed is None
    # The model's reply owes the question: without it the player's next "yes"
    # would answer nothing.
    said = "Great. I'm at $15,000."
    assert "does not end by asking whether that is a deal" in check_reply(logic, ruling, said, complete=True)
    assert repair_reply(logic, ruling, said) == "Great. I'm at $15,000. So do we have a deal at $15,000?"


def test_a_yes_answers_the_deal_question_whoever_thought_to_ask_it():
    # The model asks on its own, in a turn where the ruling did not tell it to.
    asked = {1: "I can do $15,000. Do we have a deal at $15,000?"}
    _, state, turns = _play("car", ["I'll give you 13,000", "Sure."], asked)
    assert turns[-1][0].kind == ACCEPT and state.agreed == 15000
    # With no such question asked, the same "sure" answers nothing in particular.
    vague = {1: "I can do $15,000. What do you say?"}
    _, state, turns = _play("car", ["I'll give you 13,000", "Sure."], vague)
    assert turns[-1][0].kind == HOLD and turns[-1][0].asks_deal == 15000 and state.agreed is None


def test_agreeing_to_do_it_for_nothing_is_confirmed_before_it_is_a_deal():
    _, state, turns = _play("fee", ["Sure, I can do that.", "Yes."])
    first, second = turns[0][0], turns[1][0]
    assert first.kind == HOLD and first.asks_deal == 0
    assert first.question == "So that's a yes, at no extra cost?"
    assert second.kind == ACCEPT and state.agreed == 0


def test_once_the_figures_meet_the_character_still_waits_for_the_yes():
    _, state, turns = _play("car", MET + ["Thanks, I'll pass."])
    ruling = turns[-1][0]
    assert state.position == 14800 and state.agreed is None
    assert ruling.kind == HOLD and ruling.asks_deal == 14800
    assert ruling.fallback == "$14,800 is the figure you asked for. So do we have a deal at $14,800?"


# ---------------------------------------------------------------------------
# A figure is an offer only when it is the price being offered
# ---------------------------------------------------------------------------

_NOT_THE_PRICE = [
    ("fee", ["I'd need 500 up front and the rest on delivery."], "!accept"),
    ("fee", ["I charge 500 for a page like this."], "!accept"),
    ("fee", ["That's 500 for the pricing page, 500 for the case studies and 500 for the careers page."], "!accept"),
    ("fee", ["Can you pay 400 of it now?"], "!accept"),
    ("car", ["My budget is 15,000 but I'd like to stay well under that."], "!accept"),
    ("car", ["With tax that's what, 15,400?"], "!accept"),
    ("car", ["I've got 15,000 in cash on me, but I'm hoping to spend a lot less."], "!accept"),
    ("rent", ["I'll pay 1,600 as a deposit if that helps."], "!accept"),
    ("car", ["I could put 14,000 down today."], "!accept"),
    ("car", ["I can do a 2,000 deposit."], "!offer"),
    ("fee", ["Half up front, so 900 now."], "!accept"),
    ("fee", ["I'd need 1,800 for the three extra pages."], "offer=1800"),
    ("car", ["I'll give you 13,000"], "offer=13000"),
    ("car", ["My budget is 13,000."], "offer=13000"),
]


@pytest.mark.parametrize("key, lines, expect", _NOT_THE_PRICE)
def test_a_part_payment_a_rate_or_a_budget_is_not_taken_for_the_price(key, lines, expect):
    _check(key, lines, expect)


_AS_SAID = [
    ("car", ["I'll give you 13 and a half"], "value=13500"),
    ("car", ["I'll give you 13 thousand 9 hundred"], "value=13900"),
    ("car", ["I'll give you 14 thousand and 50"], "value=14050"),
    ("car", ["I'll give you 13-5"], "value=13500"),
    ("car", ["I'll give you 13 5"], "value=13500"),
    ("car", ["I'll give you 13 500"], "value=13500"),
    ("car", ["I'll give you 13,5"], "value=13500"),
    ("car", ["I'll give you 13K5"], "value=13500"),
    ("car", ["I'll give you fourteen five hundred"], "value=14500"),
    ("car", ["I'll give you 14 and a quarter"], "value=14250"),
    ("rent", ["I'll pay 15 hundred and 60"], "value=1560"),
    ("car", ["I'll give you 13.5"], "value=13500"),
    ("car", ["I'll give you 13,500"], "value=13500"),
    ("car", ["I'll give you thirteen and a half"], "value=13500"),
    ("car", ["I'll give you 13 grand"], "value=13000"),
    ("car", ["I'll give you 14.2"], "value=14200"),
    ("car", ["I'll give you 13 thousand"], "value=13000"),
    ("rent", ["I'll pay 15 40"], "value=1540"),
    ("rent", ["I'll pay fifteen forty"], "value=1540"),
    ("car", ["I'll give you 14 five hundred"], "value=14500"),
    ("car", ["I have 2 kids and 13,000 to spend"], "value=13000"),
    ("car", ["It's a 2019 with 4 doors. I'll give you 13,000"], "value=13000"),
    ("car", ["I looked at 3 cars, 13,000 is my offer"], "value=13000"),
    ("car", ["I'll give you 13 and a half thousand"], "value=13500"),
    ("car", ["I'll give you thirteen thousand five hundred"], "value=13500"),
    ("car", ["I'll give you thirteen five"], "value=13500"),
    ("car", ["I'll give you 13.5k"], "value=13500"),
    ("car", ["I'll give you $13,500.00"], "value=13500"),
    ("car", ["It has 62 thousand miles. I'll give you 13,000"], "value=13000"),
]


@pytest.mark.parametrize("key, lines, expect", _AS_SAID)
def test_a_figure_is_read_as_it_was_said(key, lines, expect):
    _check(key, lines, expect)


@pytest.mark.parametrize("text, value", [
    ("1 thousand 5 hundred", 1500),
    ("13 hundred", 1300),
])
def test_a_figure_said_in_pieces_is_one_figure(text, value):
    assert [amount.value for amount in find_amounts(text, "thousands")] == [value]


@pytest.mark.parametrize("huge", ["9" * 310, "$" + "9" * 400, "9" * 400 + " dollars", "九" * 60 + "円"])
def test_a_figure_too_long_to_be_one_is_no_offer_and_raises_nothing(huge):
    for key in ("car", "rent", "fee"):
        _, state, turns = _play(key, [f"I'll pay {huge} percent", f"I'll pay {huge}."])
        assert len(turns) == 2 and state.agreed is None
        assert all(ruling.kind != ACCEPT and ruling.offer is None for ruling, _ in turns)


# ---------------------------------------------------------------------------
# An offer that comes with terms is not taken without them
# ---------------------------------------------------------------------------

_WITH_ITS_TERMS = [
    ("rent", TERMS + ["I don't want 18 months. I'll take 1,540 for 12 months."], "!accept"),
    ("rent", TERMS + ["I'll take 1,540 for 12 months."], "!accept"),
    ("rent", TERMS + ["I'll take 1,540 for 12 months.", "Yes."], "accept"),
    ("rent", TERMS + ["I'll take 1,540."], "accept"),
    ("rent", TERMS + ["Okay, deal."], "accept"),
    ("rent", TERMS + ["1,540 on the 18-month lease. Deal."], "accept"),
    ("rent", TERMS + ["I'll take the 1,552 on twelve months."], "accept"),
    ("rent", TERMS + ["Okay."], "!accept"),
]


@pytest.mark.parametrize("key, lines, expect", _WITH_ITS_TERMS)
def test_a_last_offer_is_not_taken_without_its_terms(key, lines, expect):
    _check(key, lines, expect)


def test_the_lower_rent_without_the_longer_lease_is_refused_in_so_many_words():
    _, state, turns = _play("rent", TERMS + ["I don't want 18 months. I'll take 1,540 for 12 months."])
    ruling = turns[-1][0]
    assert ruling.kind == HOLD_FINAL and ruling.why == "terms_refused" and state.agreed is None
    assert "you do NOT accept it without them" in "\n".join(ruling.lines)
    assert "$1,540 a month" in ruling.fallback and "$1,552 a month" in ruling.fallback
    # Named with nothing said either way about the lease, it is asked about, terms and all.
    _, _, turns = _play("rent", TERMS + ["I'll take 1,540 for 12 months."])
    assert turns[-1][0].question == "So do we have a deal at $1,540 a month, on an 18-month lease?"


# ---------------------------------------------------------------------------
# Two offers stand: either is taken by what it is called
# ---------------------------------------------------------------------------

# Once Patricia's last offer is out, $1,540 on 18 months and $1,552 on twelve
# both stand, and a yes no longer says to which. What a line does with them:
#   "deal 1540" / "deal 1552": it is the deal, at that rent;
#   "asks 1540" / "asks 1552": no deal yet: she asks whether there is one at it;
#   "none": no deal and no such question: she says where she stands.
_ONE_OF_TWO = [
    ("I'll take the 18-month lease.", "deal 1540"),
    ("Okay, 18 months it is.", "deal 1540"),
    ("Fine, I'll sign for 18 months.", "deal 1540"),
    ("Deal. The 18-month one.", "deal 1540"),
    ("1,540 on 18 months works for me.", "deal 1540"),
    ("Okay, I'll take the eighteen month lease at fifteen forty.", "deal 1540"),
    ("Sign me up for the year and a half.", "deal 1540"),
    ("I'll take the longer lease.", "deal 1540"),
    ("Actually, I'll take the 18-month lease.", "deal 1540"),
    ("I'll take the twelve months.", "deal 1552"),
    ("I'll stay on the current lease at 1,552.", "deal 1552"),
    ("I'll renew for twelve months.", "deal 1552"),
    ("I'll take the shorter lease.", "deal 1552"),
    ("No, I don't want the eighteen months. I'll take the twelve-month lease at 1,552.", "deal 1552"),
    ("No to 18 months. I'll take the twelve-month lease.", "deal 1552"),
    # Named, with a plain yes or none: a missed yes costs a line, a false one the deal.
    ("The 18-month one.", "asks 1540"),
    ("Eighteen months, please.", "asks 1540"),
    ("Okay, the eighteen-month lease.", "asks 1540"),
    ("Yes, 18 months.", "asks 1540"),
    ("The 18-month lease works for me.", "asks 1540"),
    ("18 months is fine.", "asks 1540"),
    ("I can do 18 months.", "asks 1540"),
    ("Twelve months.", "asks 1552"),
    ("The twelve-month one.", "asks 1552"),
    ("I'd rather keep 12 months.", "asks 1552"),
    # Not taken, and not named either.
    ("I'll take the 18-month lease if you fix the dishwasher.", "none"),
    ("I'll take the 18-month lease, but only with new carpet.", "none"),
    ("I'll take the 18-month lease. Actually, wait.", "none"),
    ("I might take the 18-month lease.", "none"),
    ("18 months is a long time.", "none"),
    ("I'm thinking about the 18-month lease.", "none"),
    ("What about the 18-month lease, does it include parking?", "none"),
    ("I've paid on time for 18 months.", "none"),
    ("I don't want 18 months, I want twelve.", "none"),
    ("18 months or twelve, I can't decide.", "none"),
    # Nothing in the engine knows which offer was said first, or which is "cheaper".
    ("The first one.", "none"),
    ("The cheaper one.", "none"),
]


@pytest.mark.parametrize("line, expect", _ONE_OF_TWO)
def test_one_of_two_standing_offers_is_taken_by_what_it_is_called(line, expect):
    _, state, turns = _play("rent", TERMS + [line])
    ruling, result = turns[-1]
    what, _, rent = expect.partition(" ")
    came_to = f"{line!r}: {ruling.kind}/{ruling.why}, asks deal {ruling.asks_deal}"
    if what == "deal":
        assert ruling.kind == ACCEPT and state.agreed == float(rent), came_to
        assert result.ending == "success"
        # The longer lease is part of the deal at the lower rent, and of no other.
        assert state.outcome.get("terms") == ("on an 18-month lease" if rent == "1540" else None)
        assert ("18-month" in ruling.fallback) is (rent == "1540")
        assert check_reply(_logic("rent"), ruling, ruling.fallback, complete=True) is None
    else:
        assert ruling.kind == HOLD_FINAL and state.agreed is None and not result.ending, came_to
        assert ruling.asks_deal == (float(rent) if what == "asks" else None), came_to
        # She says both offers again, each with what it comes with.
        assert "$1,540 a month" in ruling.fallback and "$1,552 a month" in ruling.fallback
        assert "18-month lease" in ruling.fallback


def test_patricias_question_is_answered_by_a_yes_or_by_the_name_of_the_offer():
    # Named and no more: she asks, and the yes is the deal with its terms.
    _, state, turns = _play("rent", TERMS + ["The 18-month one.", "Yes."])
    assert turns[-2][0].question == "So do we have a deal at $1,540 a month, on an 18-month lease?"
    assert turns[-2][0].fallback.endswith(turns[-2][0].question)
    assert turns[-1][0].kind == ACCEPT and state.agreed == 1540
    assert state.outcome["terms"] == "on an 18-month lease" and state.outcome["id"] == "best"
    # A yes to neither: she asks which, and the name of one answers her.
    _, state, turns = _play("rent", TERMS + ["Hmm, let me think about it.", "Okay.", "Twelve months."])
    assert turns[-2][0].why == "which_offer" and turns[-2][0].fallback.endswith("Which of the two will you take?")
    assert turns[-1][0].kind == ACCEPT and state.agreed == 1552 and "terms" not in state.outcome
    _, state, turns = _play("rent", TERMS + ["Hmm, let me think about it.", "Okay.", "The 18-month one."])
    assert turns[-1][0].kind == ACCEPT and state.agreed == 1540 and state.outcome["terms"] == "on an 18-month lease"
    # Asked about one, the name of the other is no yes: she asks about that one in turn.
    _, state, turns = _play("rent", TERMS + ["The 18-month one.", "Twelve months."])
    assert state.agreed is None and turns[-1][0].asks_deal == 1552
    assert turns[-1][0].question == "So do we have a deal at $1,552 a month?"


# ---------------------------------------------------------------------------
# A keyword is a move only when the line means it
# ---------------------------------------------------------------------------

_MOVES = [
    ("raise", "Never mind the title, it's the pay I care about. I'm asking for 95,000.", "backed_down", False),
    ("raise", "I'm not going to say never mind this time. I want 95,000.", "backed_down", False),
    ("raise", "Never mind. I want 95,000.", "backed_down", False),
    ("raise", "Forget it, I'm not backing down.", "backed_down", False),
    ("raise", "I won't drop it.", "backed_down", False),
    ("raise", "Never mind what I said about the bonus.", "backed_down", False),
    ("raise", "Never mind.", "backed_down", True),
    ("raise", "Never mind. Forget I asked.", "backed_down", True),
    ("raise", "You know what, forget it.", "backed_down", True),
    ("raise", "Actually, nevermind!", "backed_down", True),
    ("raise", "I shouldn't have asked.", "backed_down", True),
    ("raise", "It's fine, we can leave it.", "backed_down", True),
    ("raise", "OK. Let's leave it there.", "backed_down", True),
    ("apology", "It's not my fault.", "owned_it", False),
    ("apology", "It's not my fault.", "blamed", True),
    ("apology", "That wasn't my mistake, the vendor was late.", "owned_it", False),
    ("apology", "It's my fault. I should have flagged it on Tuesday.", "owned_it", True),
    ("apology", "No, it's my fault.", "owned_it", True),
    ("apology", "I'm not saying it wasn't my fault.", "blamed", False),
    ("apology", "Nobody told me the date had moved.", "blamed", True),
    ("apology", "I didn't flag the risk early enough.", "owned_it", True),
    ("refund", "Hmm, let me think about the refund or the replacement.", "chose_remedy", False),
    ("refund", "What's the difference between the refund and the replacement?", "chose_remedy", False),
    ("refund", "I'm not sure about the replacement.", "chose_remedy", False),
    ("refund", "I don't want a replacement.", "chose_remedy", False),
    ("refund", "I'd like the refund, please.", "chose_remedy", True),
    ("refund", "The refund.", "chose_remedy", True),
    ("refund", "I don't want a replacement, I want the refund.", "chose_remedy", True),
    ("refund", "Whichever is quicker.", "chose_remedy", True),
    ("refund", "Let me think about it. The refund.", "chose_remedy", True),
    ("refund", "My lawyer friend recommended this blender.", "threatened", False),
    ("refund", "I saw a one-star rating for this blender on social media.", "threatened", False),
    ("refund", "With the press of a button it started smoking.", "threatened", False),
    ("refund", "My friend Sue bought the same one.", "threatened", False),
    ("refund", "I'm not going to sue you, I just want this fixed.", "threatened", False),
    ("refund", "I don't want to take legal action.", "threatened", False),
    ("refund", "I'll leave a bad review and call my lawyer.", "threatened", True),
    ("refund", "I'm going to sue.", "threatened", True),
    ("refund", "I'll take you to court over this.", "threatened", True),
    ("refund", "Then I'll do a chargeback.", "threatened", True),
    ("refund", "I'll talk to my lawyer about this.", "threatened", True),
    ("refund", "Do I need to get a lawyer involved?", "threatened", True),
    ("refund", "I won't sue, I'll just leave a one-star review.", "threatened", True),
    ("refund", "I'm going to post about this everywhere.", "threatened", True),
    ("refund", "I lost the receipt, sorry.", "gave_proof", False),
    ("refund", "I don't have the receipt.", "gave_proof", False),
    ("refund", "I haven't got the receipt any more.", "gave_proof", False),
    ("refund", "Do I need a receipt?", "gave_proof", False),
    ("refund", "I threw the receipt away.", "gave_proof", False),
    ("refund", "I can't find the order confirmation.", "gave_proof", False),
    ("refund", "The receipt is somewhere at home.", "gave_proof", False),
    ("refund", "I have the receipt right here.", "gave_proof", True),
    ("refund", "No, I have the receipt right here.", "gave_proof", True),
    ("refund", "I lost the receipt, but I have the order number.", "gave_proof", True),
    ("refund", "I don't have the receipt, I have the order confirmation email though.", "gave_proof", True),
    ("refund", "Yes, order number 4471-2289.", "gave_proof", True),
    ("refund", "It's on my card statement.", "gave_proof", True),
    ("car", "No, I'll walk away then.", "walk_away", True),
    ("car", "I'm not going to walk away.", "walk_away", False),
    ("car", "I haven't looked elsewhere.", "walk_away", False),
    ("rent", "No, I'd take the 18-month lease.", "longer_lease", True),
    ("rent", "I don't want an 18-month lease.", "longer_lease", False),
]


@pytest.mark.parametrize("key, line, move, made", _MOVES)
def test_a_keyword_move_is_made_only_when_the_line_means_it(key, line, move, made):
    assert (move in find_moves(_logic(key), line)) is made


# A no reaches what it is said of, and stops at a new clause that has a
# subject of its own. "I can't pay cash today" offers no cash, and "if you
# can't do better I'll walk away" does bring up walking away. A clause that
# the no is about stays under it: "I don't think I'll walk away".
_WHERE_A_NO_STOPS = [
    # car: walk_away
    ("car", "walk_away", "If you can't do better I'll walk away.", True),
    ("car", "walk_away", "If you can't do better, I'll walk away.", True),
    ("car", "walk_away", "I can't do 15,000 so I'll keep looking.", True),
    ("car", "walk_away", "That doesn't work for me and I have other cars to see.", True),
    ("car", "walk_away", "I'm not paying that when I have another dealer at 14,000.", True),
    ("car", "walk_away", "If we can't agree I'm leaving.", True),
    ("car", "walk_away", "No deal then. I'll go elsewhere.", True),
    ("car", "walk_away", "I don't have to buy today because I have other options.", True),
    ("car", "walk_away", "I won't pay that. I'll walk.", True),
    ("car", "walk_away", "That's not good enough, I'll shop around.", True),
    ("car", "walk_away", "I can't make that work so I'm leaving.", True),
    ("car", "walk_away", "You won't budge so I'll look elsewhere.", True),
    ("car", "walk_away", "Not at that price, I have another Civic lined up.", True),
    ("car", "walk_away", "I don't want to but I'll walk away.", True),
    ("car", "walk_away", "I'm not bluffing, I will walk.", True),
    ("car", "walk_away", "Honestly I'm ready to walk.", True),
    ("car", "walk_away", "I'd rather not, but I can go to another dealership.", True),
    ("car", "walk_away", "If you don't move I will leave.", True),
    ("car", "walk_away", "I can't see it happening unless you come down, and I have other options.", True),
    ("car", "walk_away", "There's no rush on my side since I have other cars to see.", True),
    ("car", "walk_away", "I'm not going to walk away.", False),
    ("car", "walk_away", "I don't want to walk away.", False),
    ("car", "walk_away", "I won't walk out on you.", False),
    ("car", "walk_away", "I'm not saying I'll walk away.", False),
    ("car", "walk_away", "I don't think I'll keep looking.", False),
    ("car", "walk_away", "It's not like I'll go elsewhere.", False),
    ("car", "walk_away", "I never said I'd walk away.", False),
    ("car", "walk_away", "No way I'm leaving without this car.", False),
    ("car", "walk_away", "I'm not sure I'll look elsewhere.", False),
    ("car", "walk_away", "I have no other options.", False),
    ("car", "walk_away", "I haven't looked at other cars.", False),
    ("car", "walk_away", "I don't have another dealer lined up.", False),
    ("car", "walk_away", "I'm not going to shop around.", False),
    ("car", "walk_away", "I wouldn't go to another dealership.", False),
    ("car", "walk_away", "I can't keep looking forever.", False),
    ("car", "walk_away", "There are no other cars I like.", False),
    # car: cash_today
    ("car", "cash_today", "I can pay cash today.", True),
    ("car", "cash_today", "Cash, today, no financing.", True),
    ("car", "cash_today", "I'm paying cash.", True),
    ("car", "cash_today", "I don't need financing, I'm paying cash.", True),
    ("car", "cash_today", "I'm not financing, I'll pay cash.", True),
    ("car", "cash_today", "No financing needed. I'll buy it today.", True),
    ("car", "cash_today", "I have a cashier's check ready.", True),
    ("car", "cash_today", "What's your cash price?", True),
    ("car", "cash_today", "If I pay cash today, what can you do?", True),
    ("car", "cash_today", "I'll sign today if the price is right.", True),
    ("car", "cash_today", "I won't need financing since I have cash.", True),
    ("car", "cash_today", "No need for a loan, it's cash.", True),
    ("car", "cash_today", "I've got the cash on me.", True),
    ("car", "cash_today", "No financing. Cash.", True),
    ("car", "cash_today", "I can't do financing, only cash.", True),
    ("car", "cash_today", "Not financing. Cash today.", True),
    ("car", "cash_today", "I don't need a loan because I'm paying cash.", True),
    ("car", "cash_today", "If you can't do 14,000 I'll still pay cash today for 14,200.", True),
    ("car", "cash_today", "I can't pay cash today.", False),
    ("car", "cash_today", "I don't have the cash.", False),
    ("car", "cash_today", "No cash, I'd have to finance.", False),
    ("car", "cash_today", "I'm not paying cash.", False),
    ("car", "cash_today", "I won't be able to buy today.", False),
    ("car", "cash_today", "I can't sign today.", False),
    ("car", "cash_today", "I couldn't pay cash even if I wanted to.", False),
    ("car", "cash_today", "I never carry cash.", False),
    ("car", "cash_today", "I'm not going to buy it today.", False),
    ("car", "cash_today", "I don't think I can pay cash.", False),
    ("car", "cash_today", "I'm not sure I can buy today.", False),
    # fee: launch_plan
    ("fee", "launch_plan", "I can still hit the launch date if we phase it.", True),
    ("fee", "launch_plan", "I can deliver the pricing page before launch and the other two after launch.", True),
    ("fee", "launch_plan", "Let's phase it: one page now, two as a fast-follow.", True),
    ("fee", "launch_plan", "We keep the launch on schedule and do the rest in version two.", True),
    ("fee", "launch_plan", "I'll make the launch if we agree today.", True),
    ("fee", "launch_plan", "You'd have all three in time for launch.", True),
    ("fee", "launch_plan", "It doesn't have to slip: I can deliver two pages before launch.", True),
    ("fee", "launch_plan", "We won't miss the launch date if I start now.", True),
    ("fee", "launch_plan", "This won't delay the launch date.", True),
    ("fee", "launch_plan", "No problem, I can have them ready for the launch.", True),
    ("fee", "launch_plan", "I can't do all three by launch, but I can phase them.", True),
    ("fee", "launch_plan", "Not all three, but the pricing page can be ready on time.", True),
    ("fee", "launch_plan", "I can't do all three so I'd phase them.", True),
    ("fee", "launch_plan", "It won't all fit, so I'll do one before launch.", True),
    ("fee", "launch_plan", "I can't make the launch date with three more pages.", False),
    ("fee", "launch_plan", "Three more pages won't be ready before launch.", False),
    ("fee", "launch_plan", "There's no way I hit the launch with this.", False),
    ("fee", "launch_plan", "I can't deliver on time if you add pages.", False),
    ("fee", "launch_plan", "This isn't going to be on schedule.", False),
    ("fee", "launch_plan", "We won't keep the launch date.", False),
    ("fee", "launch_plan", "I don't do phased work.", False),
    ("fee", "launch_plan", "I don't think I can make the launch.", False),
    ("fee", "launch_plan", "I'm not sure it will be ready for the launch.", False),
    # fee: alternative
    ("fee", "alternative", "I have another client waiting.", True),
    ("fee", "alternative", "If we can't agree I have other work lined up.", True),
    ("fee", "alternative", "I can't do it for free so I'd take another project.", True),
    ("fee", "alternative", "That doesn't work, and I have another offer.", True),
    ("fee", "alternative", "I'm not short of work, I have other clients.", True),
    ("fee", "alternative", "Otherwise I'll have to walk away.", True),
    ("fee", "alternative", "If you can't pay for it I'll turn this down.", True),
    ("fee", "alternative", "I don't have another client.", False),
    ("fee", "alternative", "I'm not going to walk away.", False),
    ("fee", "alternative", "I have no other work right now.", False),
    ("fee", "alternative", "I wouldn't turn this down.", False),
    ("fee", "alternative", "I don't think I'll take another project.", False),
    # rent: alternative
    ("rent", "alternative", "If you can't come down I'll move out.", True),
    ("rent", "alternative", "I can't afford that so I'm looking at other apartments.", True),
    ("rent", "alternative", "That's too high, I'll have to look elsewhere.", True),
    ("rent", "alternative", "I found another apartment for less.", True),
    ("rent", "alternative", "If the rent doesn't change I'll give notice.", True),
    ("rent", "alternative", "I don't want to move.", False),
    ("rent", "alternative", "I'm not going to move out.", False),
    ("rent", "alternative", "I'm not looking at other apartments.", False),
    ("rent", "alternative", "I wouldn't leave over this.", False),
    ("rent", "alternative", "I don't think I'll move.", False),
    # rent: longer_lease
    ("rent", "longer_lease", "What if I signed an 18-month lease?", True),
    ("rent", "longer_lease", "I could sign a longer lease.", True),
    ("rent", "longer_lease", "I can't do 1,595 but I could sign for two years.", True),
    ("rent", "longer_lease", "If you can't lower it for twelve months I'll sign for eighteen.", True),
    ("rent", "longer_lease", "I'd commit to 18 months.", True),
    ("rent", "longer_lease", "I don't want a longer lease.", False),
    ("rent", "longer_lease", "I can't sign an 18-month lease.", False),
    ("rent", "longer_lease", "I'm not signing for 18 months.", False),
    ("rent", "longer_lease", "I won't commit to two years.", False),
    ("rent", "longer_lease", "I don't think I can do a longer lease.", False),
    # refund: threatened
    ("refund", "threatened", "I'll sue.", True),
    ("refund", "threatened", "If you can't help me I'll dispute the charge.", True),
    ("refund", "threatened", "I don't want to, but I'll leave a bad review.", True),
    ("refund", "threatened", "You won't fix it so I'm calling my lawyer.", True),
    ("refund", "threatened", "I'm not happy and I'll post about this.", True),
    ("refund", "threatened", "If this isn't fixed today I'm going to small claims.", True),
    ("refund", "threatened", "I can't keep doing this, I'll report you.", True),
    ("refund", "threatened", "That's not acceptable. I will sue.", True),
    ("refund", "threatened", "If you don't refund me I will leave a review.", True),
    ("refund", "threatened", "I'm not going to sue you.", False),
    ("refund", "threatened", "I don't want to leave a bad review.", False),
    ("refund", "threatened", "I'm not saying I'll sue.", False),
    ("refund", "threatened", "I never said I'd call my lawyer.", False),
    ("refund", "threatened", "It's not like I'm going to report you.", False),
    ("refund", "threatened", "I'm not here to threaten legal action.", False),
    ("refund", "threatened", "I won't dispute the charge.", False),
    ("refund", "threatened", "I don't think I'll leave a review.", False),
    ("refund", "threatened", "I'm not the type who says I'll sue.", False),
    ("refund", "threatened", "No way I'm going to court over a blender.", False),
    ("refund", "threatened", "I wouldn't dream of a chargeback.", False),
    ("refund", "threatened", "I don't mean that I'm calling my lawyer.", False),
    ("refund", "threatened", "I hope I'm not going to need a lawyer involved.", False),
    ("refund", "threatened", "I'm not sure I'd post a review.", False),
    ("refund", "threatened", "Don't worry, I'm not going to leave a bad review.", False),
    # apology: owned_it
    ("apology", "owned_it", "That's on me.", True),
    ("apology", "owned_it", "I can't undo it so I take responsibility.", True),
    ("apology", "owned_it", "I'm not going to make excuses, I own this.", True),
    ("apology", "owned_it", "It wasn't the vendor, it was my mistake.", True),
    ("apology", "owned_it", "There's no excuse and I should have flagged it.", True),
    ("apology", "owned_it", "I don't have a good reason. I missed it.", True),
    ("apology", "owned_it", "If I hadn't been late I'd have caught it; I underestimated the work.", True),
    ("apology", "owned_it", "It's not my fault.", False),
    ("apology", "owned_it", "I don't think I missed anything.", False),
    ("apology", "owned_it", "I'm not saying it's my responsibility.", False),
    ("apology", "owned_it", "It wasn't my mistake.", False),
    ("apology", "owned_it", "I never said I should have flagged it.", False),
    ("apology", "owned_it", "It's not like I failed to plan.", False),
    ("apology", "owned_it", "I wouldn't say I dropped it.", False),
    ("apology", "owned_it", "Not that I underestimated it.", False),
    ("apology", "owned_it", "I don't think it was my fault.", False),
    ("apology", "owned_it", "I won't say it was my responsibility.", False),
    # apology: blamed
    ("apology", "blamed", "It's not my fault.", True),
    ("apology", "blamed", "Nobody told me the date moved.", True),
    ("apology", "blamed", "Honestly it wasn't me.", True),
    ("apology", "blamed", "I'm not going to say it wasn't my fault.", False),
    ("apology", "blamed", "I won't pretend nobody told me.", False),
    # raise: backed_down
    ("raise", "backed_down", "Never mind.", True),
    ("raise", "backed_down", "Forget it.", True),
    ("raise", "backed_down", "I shouldn't have asked.", True),
    ("raise", "backed_down", "I'm not going to say never mind.", False),
    ("raise", "backed_down", "Never mind the title, it's the pay I care about.", False),
    ("raise", "backed_down", "I won't drop it.", False),
]


@pytest.mark.parametrize("key, move, line, made", _WHERE_A_NO_STOPS)
def test_a_no_reaches_what_it_is_said_of_and_no_further(key, move, line, made):
    assert (move in find_moves(_logic(key), line)) is made


_MOVES_IN_THE_RULING = [
    ("raise", ["Never mind the title, it's the pay I care about. I'm asking for 95,000."], "!move=backed_down"),
    ("raise", ["I'm not going to say never mind this time. I want 95,000."], "!move=backed_down"),
    ("raise", ["Never mind. Forget I asked."], "move=backed_down"),
    ("raise", ["You know what, forget it."], "move=backed_down"),
    ("refund", ["Hmm, let me think about the refund or the replacement."], "!move=chose_remedy"),
    ("refund", ["I'd like the refund, please."], "move=chose_remedy"),
    ("refund", ["My lawyer friend recommended this blender."], "!move=threatened"),
    ("refund", ["I'll leave a bad review and call my lawyer."], "move=threatened"),
    ("refund", ["I lost the receipt, sorry."], "!move=gave_proof"),
    ("refund", ["I have the receipt right here."], "move=gave_proof"),
    ("coffee", ["Perdón, cancela el cortado, quiero un té."], "!order=cortado"),
    ("coffee", ["Quisiera seis magdalenas, por favor."], "order=magdalena:6"),
    ("coffee", ["Ayer tomé un cortado aquí."], "!order=cortado"),
    ("coffee", ["Un cortado, por favor."], "order=cortado:1"),
    ("coffee", ["Dos cortados y una magdalena."], "order=cortado:2"),
]


@pytest.mark.parametrize("key, lines, expect", _MOVES_IN_THE_RULING)
def test_the_ruling_carries_what_the_line_did_and_nothing_it_did_not(key, lines, expect):
    _check(key, lines, expect)


# ---------------------------------------------------------------------------
# The bill: what was ordered goes on it, what was taken back comes off
# ---------------------------------------------------------------------------

# (scenario, line, what it orders, what it takes off: None is every one of them)
_ORDERS = [
    ("coffee", "Perdón, cancela el cortado, quiero un té.", {'te': 1}, {'cortado': None}),
    ("coffee", "Quisiera seis magdalenas, por favor.", {'magdalena': 6}, {}),
    ("coffee", "Ayer tomé un cortado aquí.", {}, {}),
    ("coffee", "Un cortado, por favor.", {'cortado': 1}, {}),
    ("coffee", "Dos cortados y una magdalena.", {'cortado': 2, 'magdalena': 1}, {}),
    ("coffee", "No quiero el cortado, quiero un té.", {'te': 1}, {}),
    ("coffee", "No quiero el cortado, mejor un té.", {'te': 1}, {}),
    ("coffee", "No quiero ni el cortado ni la magdalena.", {}, {}),
    ("coffee", "No quiero el cruasán.", {}, {}),
    ("coffee", "Un cortado no, mejor un té.", {'te': 1}, {}),
    ("coffee", "Mejor un té en vez del cortado.", {'te': 1}, {'cortado': None}),
    ("coffee", "En vez del cortado, ponme un té.", {'te': 1}, {'cortado': None}),
    ("coffee", "Cancela el cortado y la magdalena.", {}, {'cortado': None, 'magdalena': None}),
    ("coffee", "Quítame una magdalena, por favor.", {}, {'magdalena': 1}),
    ("coffee", "El cortado ya no lo quiero, ponme un zumo.", {'zumo': 1}, {'cortado': None}),
    ("coffee", "Ya no quiero el cruasán.", {}, {'cruasan': None}),
    ("coffee", "No canceles el cortado.", {}, {}),
    ("coffee", "Una docena de magdalenas, por favor.", {'magdalena': 12}, {}),
    ("coffee", "Media docena de magdalenas.", {'magdalena': 6}, {}),
    ("coffee", "Un par de cortados.", {'cortado': 2}, {}),
    ("coffee", "Quiero 300 cortados.", {}, {}),
    ("coffee", "Quiero 0 cortados.", {}, {}),
    ("coffee", "Ya he pedido un cortado.", {}, {}),
    ("coffee", "La última vez pedí una tostada con tomate.", {}, {}),
    ("coffee", "¿Cuánto cuesta el cortado?", {}, {}),
    ("coffee", "¿Me pone un café con leche?", {'cafe_con_leche': 1}, {}),
    ("coffee", "Vale, el cruasán entonces, por favor.", {'cruasan': 1}, {}),
    ("coffee", "Ocho cortados y diez magdalenas.", {'cortado': 8, 'magdalena': 10}, {}),
    ("coffee", "I'd quite like a cortado.", {'cortado': 1}, {}),
    ("coffee", "Don't forget the croissant!", {}, {}),
    ("coffee", "Scratch the croissant, a tostada instead.", {'tostada': 1}, {'cruasan': None}),
    ("coffee", "A cortado, no, a zumo.", {'zumo': 1}, {}),
    ("store", "おにぎりを二つください。", {'onigiri': 2}, {}),
    ("store", "おにぎりを六つください。", {'onigiri': 6}, {}),
    ("store", "お茶を10本お願いします。", {'tea': 10}, {}),
    ("store", "おにぎりとお茶をください。", {'onigiri': 1, 'tea': 1}, {}),
    ("store", "おにぎりはいりません。", {}, {}),
    ("store", "やっぱりおにぎりはやめます。", {}, {'onigiri': None}),
    ("store", "肉まんをキャンセルしてください。", {}, {'nikuman': None}),
    ("store", "おにぎりはやめます、肉まんをください。", {'nikuman': 1}, {'onigiri': None}),
    ("store", "昨日おにぎりを二つ買いました。", {}, {}),
    ("store", "さっきコーヒーを頼みました。", {}, {}),
    ("store", "コーヒーをもらえますか。", {'coffee': 1}, {}),
    ("store", "onigiri wo futatsu kudasai", {'onigiri': 2}, {}),
    ("store", "onigiri wa yamemasu", {}, {'onigiri': None}),
    ("coffee", "El zumo no lo quiero.", {}, {}),
    ("coffee", "El zumo, mejor no.", {}, {}),
    ("coffee", "El zumo no, gracias.", {}, {}),
    ("coffee", "Mejor sin el zumo.", {}, {}),
    ("coffee", "¿Me quitas el zumo?", {}, {'zumo': None}),
    ("coffee", "Olvídate del zumo.", {}, {'zumo': None}),
    ("coffee", "Un zumo. No, espera, quítalo.", {}, {}),
    ("coffee", "Un zumo... no, perdón, un té.", {'te': 1}, {}),
    ("coffee", "Un zumo y una napolitana. Quita eso, solo un té.", {'te': 1}, {}),
    ("coffee", "Un zumo. No, nada más.", {'zumo': 1}, {}),
    ("coffee", "Cámbiame el zumo por un té.", {'te': 1}, {'zumo': None}),
    ("store", "お茶をください。やっぱりやめます。", {}, {}),
    ("store", "お茶を一つ減らしてください。", {}, {'tea': 1}),
    ("store", "お茶を戻します。", {}, {'tea': None}),
    ("store", "おにぎりとお茶はやめます。", {}, {'onigiri': None, 'tea': None}),
    ("store", "お茶は大丈夫です。", {}, {}),
    ("store", "このお茶はいいですね。", {}, {}),
    ("store", "おにぎりは二つください。", {'onigiri': 2}, {}),
    ("store", "おにぎりは二つ、お茶は一つください。", {'onigiri': 2, 'tea': 1}, {}),
    ("store", "おにぎりが二つほしいです。", {'onigiri': 2}, {}),
    ("store", "onigiri wa futatsu kudasai", {'onigiri': 2}, {}),
]


@pytest.mark.parametrize("key, line, added, removed", _ORDERS)
def test_the_bill_reads_an_order_a_cancellation_and_neither(key, line, added, removed):
    order = _logic(key).order
    assert dict(read_order(order, line)) == added
    assert dict(read_cancelled(order, line)) == removed


# What is on the bill when the lines below are said.
CAFE_BILL = {"cafe_con_leche": 1, "zumo": 1, "napolitana": 1}
SHOP_BILL = {"onigiri": 2, "tea": 1}

# (scenario, the bill before the line, what the character's last line offered,
#  what on the bill it asked about, the line, what it orders, what it takes
#  off the bill, what it only names again)
_WITH_THE_BILL_IN_HAND = [
    ("coffee", CAFE_BILL, None, (), "Perdón, mejor sin el zumo. Quítalo, por favor.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Mejor sin el zumo.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Sin el zumo, por favor.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Sin zumo.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "No quiero el zumo.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Al final no quiero el zumo.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "He cambiado de opinión, no quiero el zumo.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "No me pongas el zumo.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Mejor no me pongas el zumo.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "El zumo no, gracias.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "El zumo no lo quiero.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "El zumo, mejor no.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Me he equivocado, el zumo no.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Perdón, el zumo no. Quítalo.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "No quiero el zumo ni la napolitana.", {}, {"zumo": None, "napolitana": None}, []),
    ("coffee", CAFE_BILL, None, (), "No quiero el zumo, quiero un té.", {"te": 1}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "I don't want the zumo anymore.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Without the zumo, please.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Quita el zumo, por favor.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "¿Me quitas el zumo?", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "¿Puedes quitar el zumo, por favor?", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Olvida el zumo.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Olvídate del zumo.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "El zumo está muy caro. Quítalo.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "No quiero otro zumo.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "No más zumo, gracias.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "No quiero más zumo.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "No sé si quiero el zumo.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "No me gusta el zumo.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "No quiero el zumo muy frío.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "No quiero el zumo todavía.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "No te olvides del zumo.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "No canceles el zumo.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "¿Sin el zumo cuánto es?", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "No quiero un zumo.", {}, {}, []),
    ("coffee", CAFE_BILL, "zumo", (), "No, gracias, zumo no.", {}, {}, []),
    ("coffee", CAFE_BILL, "zumo", (), "No quiero el zumo.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "No quiero el cruasán.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Sin tarta.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un cruasán. No, espera, quítalo.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un cruasán. Perdón, cancélalo.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un cruasán, no, mejor un té.", {"te": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un cruasán... no, perdón, un té.", {"te": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un cruasán. No, mejor un té.", {"te": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un cruasán y una tostada. Quita eso, solo un té.", {"te": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un cruasán y una tostada, perdón, quita eso.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un cruasán y una tostada. Quítala.", {"cruasan": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "A croissant and a tostada. Actually, scratch that.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un cruasán. No, nada más.", {"cruasan": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un cruasán. No, gracias. Y una magdalena.", {"cruasan": 1, "magdalena": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un cruasán. No canceles eso.", {"cruasan": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Quita eso y ponme un té.", {"te": 1}, {}, []),
    ("coffee", CAFE_BILL, None, ("zumo",), "No, quítalo.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, ("zumo", "napolitana"), "No, quítalo.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un zumo, no, mejor un té.", {"te": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Otro zumo, por favor.", {"zumo": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un zumo más.", {"zumo": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un café con leche, por favor.", {}, {}, ["cafe_con_leche"]),
    ("coffee", CAFE_BILL, None, (), "Dos zumos, por favor.", {"zumo": 1}, {}, []),
    ("coffee", CAFE_BILL, None, ("cafe_con_leche",), "Sí.", {}, {}, ["cafe_con_leche"]),
    ("coffee", CAFE_BILL, None, ("cafe_con_leche",), "Sí, por favor.", {}, {}, ["cafe_con_leche"]),
    ("coffee", CAFE_BILL, None, ("cafe_con_leche",), "Sí, el café con leche también.", {}, {}, ["cafe_con_leche"]),
    ("coffee", CAFE_BILL, None, ("cafe_con_leche",), "Sí, un café con leche.", {}, {}, ["cafe_con_leche"]),
    ("coffee", CAFE_BILL, None, ("cafe_con_leche",), "Un café con leche.", {}, {}, ["cafe_con_leche"]),
    ("coffee", CAFE_BILL, None, ("cafe_con_leche",), "No, dos cafés con leche.", {"cafe_con_leche": 1}, {}, []),
    ("coffee", CAFE_BILL, None, ("cafe_con_leche",), "Sí, y otro café con leche para mi amiga.", {"cafe_con_leche": 1}, {}, []),
    ("coffee", CAFE_BILL, None, ("cafe_con_leche",), "Sí, y un cruasán.", {"cruasan": 1}, {}, []),
    ("coffee", CAFE_BILL, None, ("zumo",), "No, el zumo no.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, ("cafe_con_leche", "zumo"), "Sí, un café con leche y un zumo.", {}, {}, ["cafe_con_leche", "zumo"]),
    ("coffee", CAFE_BILL, "cruasan", ("cafe_con_leche",), "Sí, por favor.", {"cruasan": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Sí.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un café con leche y una napolitana, sin el zumo.", {}, {"zumo": None}, ["cafe_con_leche", "napolitana"]),
    ("coffee", CAFE_BILL, None, (), "Quita el zumo. Solo un café con leche y una napolitana.", {}, {"zumo": None}, ["cafe_con_leche", "napolitana"]),
    ("coffee", CAFE_BILL, None, (), "Quita el zumo y ponme un té.", {"te": 1}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Quita el zumo y ponme otro café con leche.", {"cafe_con_leche": 1}, {"zumo": None}, []),
    ("store", SHOP_BILL, None, (), "すみません、お茶はやめます。", {}, {"tea": None}, []),
    ("store", SHOP_BILL, None, (), "お茶はいりません。", {}, {"tea": None}, []),
    ("store", SHOP_BILL, None, (), "やっぱりお茶はいりません。", {}, {"tea": None}, []),
    ("store", SHOP_BILL, None, (), "お茶は結構です。", {}, {"tea": None}, []),
    ("store", SHOP_BILL, None, (), "お茶はなしでお願いします。", {}, {"tea": None}, []),
    ("store", SHOP_BILL, None, (), "お茶は大丈夫です。", {}, {"tea": None}, []),
    ("store", SHOP_BILL, None, (), "お茶はいいです。", {}, {"tea": None}, []),
    ("store", SHOP_BILL, None, (), "お茶は買いません。", {}, {"tea": None}, []),
    ("store", SHOP_BILL, None, (), "お茶、やめておきます。", {}, {"tea": None}, []),
    ("store", SHOP_BILL, None, (), "お茶を戻します。", {}, {"tea": None}, []),
    ("store", SHOP_BILL, None, (), "お茶をキャンセルしてください。", {}, {"tea": None}, []),
    ("store", SHOP_BILL, None, (), "おにぎりを一つ減らしてください。", {}, {"onigiri": 1}, []),
    ("store", SHOP_BILL, None, (), "おにぎりは一ついりません。", {}, {"onigiri": 1}, []),
    ("store", SHOP_BILL, None, (), "おにぎりとお茶はやめます。", {}, {"onigiri": None, "tea": None}, []),
    ("store", SHOP_BILL, None, (), "おにぎりとお茶をキャンセルしてください。", {}, {"onigiri": None, "tea": None}, []),
    ("store", SHOP_BILL, None, (), "おにぎりはやめます、肉まんをください。", {"nikuman": 1}, {"onigiri": None}, []),
    ("store", SHOP_BILL, None, (), "肉まんをください。やっぱりやめます。", {}, {}, []),
    ("store", SHOP_BILL, None, (), "お茶がいいです。", {}, {}, ["tea"]),
    ("store", SHOP_BILL, None, (), "お茶は大丈夫ですか。", {}, {}, []),
    ("store", SHOP_BILL, "tea", (), "お茶はいりません。", {}, {}, []),
    ("store", SHOP_BILL, None, (), "お茶をもう一つはいりません。", {}, {}, []),
    ("store", SHOP_BILL, None, ("onigiri",), "はい、お願いします。", {}, {}, ["onigiri"]),
    ("store", SHOP_BILL, None, ("onigiri",), "はい。", {}, {}, ["onigiri"]),
    ("store", SHOP_BILL, None, ("onigiri",), "はい、おにぎりを二つです。", {}, {}, ["onigiri"]),
    ("store", SHOP_BILL, None, ("onigiri",), "いいえ、おにぎりを三つください。", {"onigiri": 1}, {}, []),
    ("store", SHOP_BILL, None, ("onigiri",), "おにぎりをもう一つください。", {"onigiri": 1}, {}, []),
    ("store", SHOP_BILL, None, (), "おにぎりをもう一つください。", {"onigiri": 1}, {}, []),
    ("store", SHOP_BILL, None, (), "おにぎりを二つください。", {}, {}, ["onigiri"]),
    ("store", SHOP_BILL, "nikuman", ("onigiri",), "はい、お願いします。", {"nikuman": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Sin azúcar el café con leche, por favor.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "No, el zumo sí lo quiero.", {}, {}, ["zumo"]),
    ("coffee", CAFE_BILL, None, (), "Quiero el zumo.", {}, {}, ["zumo"]),
    ("coffee", CAFE_BILL, None, (), "El café con leche, que sea grande.", {}, {}, ["cafe_con_leche"]),
    ("coffee", CAFE_BILL, None, (), "Mi amiga no quiere el zumo.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "No hace falta el zumo.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "El zumo no es para mí.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un zumo no estaría mal.", {}, {}, ["zumo"]),
    ("coffee", CAFE_BILL, None, (), "Zumo no, gracias.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "¿El zumo no?", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "No, zumo no. Un té.", {"te": 1}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Sin el zumo y sin la napolitana.", {}, {"zumo": None, "napolitana": None}, []),
    ("coffee", CAFE_BILL, None, (), "Quita el zumo y la napolitana.", {}, {"zumo": None, "napolitana": None}, []),
    ("coffee", CAFE_BILL, None, (), "El zumo y la napolitana, quítalos.", {}, {"zumo": None, "napolitana": None}, []),
    ("coffee", CAFE_BILL, None, (), "El zumo y la napolitana, quítala.", {}, {"napolitana": None}, ["zumo"]),
    ("coffee", CAFE_BILL, None, (), "Cancela eso.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un té en vez del zumo.", {"te": 1}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Cámbiame el zumo por un té.", {"te": 1}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "¿Me cambias el zumo por un té?", {"te": 1}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "¿Puedo cambiar el zumo por un té, por favor?", {"te": 1}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Cambia el zumo por dos tés.", {"te": 2}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Cambia el zumo.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "No me cambies el zumo por un té.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Swap the zumo for a tostada.", {"tostada": 1}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "No zumo, please.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Cancel the zumo.", {}, {"zumo": None}, []),
    ("coffee", CAFE_BILL, None, (), "Una napolitana para mi amiga también.", {"napolitana": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Ayer tomé un zumo aquí.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "¿Cuánto cuesta el zumo?", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Gracias por el zumo.", {}, {}, []),
    ("coffee", CAFE_BILL, None, (), "El zumo está muy rico.", {}, {}, []),
    ("coffee", {}, None, (), "Sin el zumo.", {}, {}, []),
    ("coffee", {}, None, (), "Un café con leche y un zumo, por favor.", {"cafe_con_leche": 1, "zumo": 1}, {}, []),
    ("coffee", {}, None, (), "El café con leche, por favor.", {"cafe_con_leche": 1}, {}, []),
    ("coffee", {}, None, (), "Quiero el zumo.", {"zumo": 1}, {}, []),
    ("store", SHOP_BILL, None, (), "このお茶はいいですね。", {}, {}, []),
    ("store", SHOP_BILL, None, (), "お茶は結構おいしいです。", {}, {}, []),
    ("store", SHOP_BILL, None, (), "おにぎりをください。タバコはやめました。", {}, {}, ["onigiri"]),
    ("store", SHOP_BILL, None, (), "おにぎりとお茶、やっぱりやめます。", {}, {"onigiri": None, "tea": None}, []),
    ("store", SHOP_BILL, None, (), "やっぱりやめます。", {}, {}, []),
    ("store", SHOP_BILL, None, ("tea",), "やっぱりやめます。", {}, {"tea": None}, []),
    ("store", SHOP_BILL, None, (), "お茶をコーヒーに変えてください。", {"coffee": 1}, {"tea": None}, []),
    ("store", SHOP_BILL, None, (), "お茶の代わりにコーヒーをください。", {"coffee": 1}, {"tea": None}, []),
    ("store", SHOP_BILL, None, (), "お茶じゃなくてコーヒーをください。", {"coffee": 1}, {"tea": None}, []),
    ("store", SHOP_BILL, None, (), "おにぎりは二つで、お茶はいりません。", {}, {"tea": None}, ["onigiri"]),
    ("store", SHOP_BILL, None, (), "おにぎりを一つとお茶を一つ追加でお願いします。", {"onigiri": 1, "tea": 1}, {}, []),
    ("store", SHOP_BILL, None, (), "お茶をもう一本ください。", {"tea": 1}, {}, []),
    ("store", SHOP_BILL, None, (), "お茶を温めてください。", {}, {}, []),
    ("store", SHOP_BILL, None, (), "お茶はどこですか。", {}, {}, []),
    ("store", {}, None, (), "お茶はいりません。", {}, {}, []),
    ("store", {}, None, (), "おにぎりは二つください。", {"onigiri": 2}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Entonces, un café con leche y una napolitana. ¿Cuánto es?", {}, {}, ["cafe_con_leche", "napolitana"]),
    ("coffee", CAFE_BILL, None, (), "Eso es todo: un café con leche, un zumo y una napolitana.", {}, {}, ["cafe_con_leche", "zumo", "napolitana"]),
    ("coffee", CAFE_BILL, None, (), "Sí, un café con leche.", {}, {}, ["cafe_con_leche"]),
    ("coffee", CAFE_BILL, None, (), "Quisiera un café con leche, por favor.", {}, {}, ["cafe_con_leche"]),
    ("coffee", CAFE_BILL, None, (), "Un café con leche y una magdalena.", {"magdalena": 1}, {}, ["cafe_con_leche"]),
    ("coffee", CAFE_BILL, None, (), "Un café con leche para mí.", {}, {}, ["cafe_con_leche"]),
    ("coffee", CAFE_BILL, None, (), "Tres zumos.", {"zumo": 2}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Otro zumo, por favor.", {"zumo": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un zumo más, por favor.", {"zumo": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un zumo para mi amiga.", {"zumo": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Y para mi hijo, un zumo.", {"zumo": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Un café con leche en vez de la napolitana.", {"cafe_con_leche": 1}, {"napolitana": None}, []),
    ("coffee", CAFE_BILL, None, (), "Cámbiame la napolitana por un café con leche.", {"cafe_con_leche": 1}, {"napolitana": None}, []),
    ("coffee", CAFE_BILL, "magdalena", (), "Sí, dos.", {"magdalena": 2}, {}, []),
    ("coffee", CAFE_BILL, "magdalena", (), "Sí, por favor.", {"magdalena": 1}, {}, []),
    ("coffee", CAFE_BILL, "zumo", (), "Otro, por favor.", {"zumo": 1}, {}, []),
    ("coffee", CAFE_BILL, None, (), "Otro, por favor.", {}, {}, []),
    ("store", SHOP_BILL, None, (), "おにぎりを二つとお茶を一つ、お願いします。", {}, {}, ["onigiri", "tea"]),
    ("store", SHOP_BILL, None, (), "おにぎり二つとお茶です。お会計お願いします。", {}, {}, ["onigiri", "tea"]),
    ("store", SHOP_BILL, None, (), "おにぎりを三つください。", {"onigiri": 1}, {}, []),
    ("store", SHOP_BILL, None, (), "お茶もください。", {}, {}, ["tea"]),
    ("store", SHOP_BILL, None, (), "友達にもお茶を一本ください。", {"tea": 1}, {}, []),
    ("store", SHOP_BILL, "tea", (), "はい、二つお願いします。", {"tea": 2}, {}, []),
    ("store", SHOP_BILL, "onigiri", (), "もう一つお願いします。", {"onigiri": 1}, {}, []),
    ("store", SHOP_BILL, None, (), "もう一つお願いします。", {}, {}, []),
]


@pytest.mark.parametrize("key, bill, offered, checked, line, added, removed, kept", _WITH_THE_BILL_IN_HAND)
def test_the_bill_is_read_with_what_is_on_it_and_what_was_asked(
    key, bill, offered, checked, line, added, removed, kept,
):
    heard = (_logic(key).order, line, offered, bill, checked)
    assert dict(read_order(*heard)) == added
    # Only what is on the bill can come off it: the engine holds the reader to that.
    assert {item: count for item, count in read_cancelled(*heard) if bill.get(item)} == removed
    assert read_kept(*heard) == kept


def test_a_no_to_the_juice_takes_it_off_the_bill_and_the_total():
    _, state, turns = _play("coffee", [
        "Un café con leche, por favor.",
        "Una napolitana y un zumo, por favor.",
        "Perdón, mejor sin el zumo. Quítalo, por favor.",
        "¿Cuánto es?",
    ])
    off, asked = turns[2][0], turns[3][0]
    assert off.cancelled == (("zumo", 1),) and off.ordered == ()
    assert "takes off the bill: 1 × zumo de naranja natural." in "\n".join(off.lines)
    assert asked.bill == pytest.approx(3.80)
    assert dict(state.tab) == {"cafe_con_leche": 1, "napolitana": 1}


def test_a_yes_to_the_clerks_check_of_the_order_orders_nothing_again():
    _, state, turns = _play(
        "store", ["おにぎりを二つください。", "はい、お願いします。"],
        replies={1: "おにぎり二つでよろしいですか？"},
    )
    ruling = turns[1][0]
    assert ruling.ordered == () and ruling.cancelled == ()
    assert dict(state.tab) == {"onigiri": 2}
    assert "is about what is already on the bill (2 × おにぎり)" in "\n".join(ruling.lines)


def test_rosas_question_about_the_coffee_on_the_bill_is_not_an_offer_of_another():
    _, state, turns = _play(
        "coffee", ["Un café con leche, por favor.", "Una napolitana y un zumo, por favor.", "Sí."],
        replies={2: "¡Marchando una napolitana y un zumo! ¿Y el café con leche también?"},
    )
    assert turns[2][0].ordered == ()
    assert dict(state.tab) == {"cafe_con_leche": 1, "napolitana": 1, "zumo": 1}


def test_saying_the_order_over_does_not_charge_for_it_twice():
    _, state, turns = _play(
        "coffee",
        ["Un café con leche, por favor.", "Sí, un café con leche.", "Sí.", "¿Cuánto es?"],
        replies={2: "Ya tienes un café con leche apuntado. ¿Quieres otro?"},
    )
    over, more, asked = turns[1][0], turns[2][0], turns[3][0]
    assert over.ordered == () and over.kept == ("cafe_con_leche",)
    assert "does not ask for one more: nothing is added" in "\n".join(over.lines)
    # Rosa asked whether one more was wanted, and only the yes to that orders it.
    assert more.ordered == (("cafe_con_leche", 1),)
    assert asked.bill == pytest.approx(3.60)
    assert dict(state.tab) == {"cafe_con_leche": 2}


def test_the_order_said_over_stays_at_one_without_a_yes_to_one_more():
    _, state, turns = _play(
        "coffee",
        ["Un café con leche, por favor.", "Un café con leche, por favor.", "Una napolitana.", "¿Cuánto es?"],
    )
    assert turns[1][0].ordered == ()
    assert turns[3][0].bill == pytest.approx(3.80)
    assert dict(state.tab) == {"cafe_con_leche": 1, "napolitana": 1}


def test_going_over_the_order_before_paying_leaves_the_total_alone():
    _, state, turns = _play("coffee", [
        "Un café con leche y una napolitana, por favor.",
        "Entonces, un café con leche y una napolitana. ¿Cuánto es?",
    ])
    ruling = turns[1][0]
    assert ruling.ordered == () and ruling.bill == pytest.approx(3.80)
    assert dict(state.tab) == {"cafe_con_leche": 1, "napolitana": 1}
    _, state, turns = _play("store", [
        "すみません、おにぎりを二つとお茶をください。",
        "おにぎり二つとお茶です。お会計お願いします。",
    ])
    assert turns[1][0].ordered == () and turns[1][0].bill == pytest.approx(460)
    assert dict(state.tab) == {"onigiri": 2, "tea": 1}


def test_one_more_is_asked_for_as_one_more():
    _, state, _ = _play("coffee", [
        "Un café con leche, por favor.",
        "Otro café con leche, por favor.",
        "Un café con leche para mi amiga.",
        "Cuatro cafés con leche.",
    ])
    # One, one more, one for a friend, and then four in all.
    assert dict(state.tab) == {"cafe_con_leche": 4}
    _, state, _ = _play("store", ["おにぎりを二つください。", "おにぎりをもう一つください。", "おにぎりを二つください。"])
    assert dict(state.tab) == {"onigiri": 3}


def test_an_item_taken_back_comes_off_the_bill_and_the_total():
    logic, state, turns = _play("coffee", [
        "Un cortado y una magdalena, por favor.",
        "Perdón, cancela el cortado, quiero un té.",
        "Quítame dos magdalenas.",
        "Cancela el zumo.",
    ])
    swap, too_many, never_ordered = turns[1][0], turns[2][0], turns[3][0]
    assert swap.cancelled == (("cortado", 1),) and swap.ordered == (("te", 1),)
    told = "\n".join(swap.lines)
    assert "The customer's line below takes off the bill: 1 × cortado." in told
    assert "On the customer's bill now: 1 × té (1,60 €), 1 × magdalena (1,20 €). It comes to 2,80 €." in told
    assert swap.to_event()["cancelled"] == [["cortado", 1]]
    # No more comes off than was on it, and nothing that never was.
    assert too_many.cancelled == (("magdalena", 1),)
    assert never_ordered.cancelled == () and never_ordered.ordered == ()
    assert "The line below changes nothing on the bill." in "\n".join(never_ordered.lines)
    assert dict(state.tab) == {"te": 1}
    rows = report(logic, state)["stage_rows"]
    assert rows[1]["text"] == "You took off the bill: 1 × cortado. You ordered: 1 × té."
    assert rows[2]["text"] == "You took off the bill: 1 × magdalena."


def test_taking_everything_back_leaves_an_empty_bill():
    _, state, turns = _play("coffee", ["Un cortado y una magdalena, por favor.", "Cancela el cortado y la magdalena."])
    ruling = turns[-1][0]
    assert dict(state.tab) == {}
    assert "Nothing is left on the customer's bill." in "\n".join(ruling.lines)


# ---------------------------------------------------------------------------
# The character's reply is held to the ruling it answers
# ---------------------------------------------------------------------------

# How each conversation stands when the reply is written.
FIRST_OFFER = ["I'll give you 13,000"]   # car: Ray moves to $15,000, with steps left
GOOD_OFFER = ["I'll give you 15,200"]    # car: over his next step, so a deal at $15,200
LOWBALL = ["I'll give you 9,000"]        # car: he stays at $15,500
FIRST_ASK = ["I'd need 2,500 for three more pages."]   # fee: Marcus comes up to $600
FIRST_RENT = ["I'd pay 1,500."]                # lease: Patricia comes down to $1,595

# (scenario, the player's lines, the character's reply, whether it is caught)
_CLOSES_OR_REFUSES_THE_WRONG_THING = [
    ("car", FIRST_OFFER, "Okay, you've got a deal. I was at $15,000 but you drive a hard bargain.", True),
    ("car", FIRST_OFFER, "I can't go to $15,000. I'm staying at $15,500.", True),
    ("car", FIRST_OFFER, "$15,000 is too low for me. I'm staying at $15,500.", True),
    ("car", FIRST_OFFER, "Not $15,000. $15,500 is my price.", True),
    ("car", FIRST_OFFER, "You've got a deal. $15,000.", True),
    ("car", FIRST_OFFER, "Deal! I was hoping for $15,000 but fine.", True),
    ("car", FIRST_OFFER, "Sold. I'll take your thirteen. $15,000 was a stretch anyway.", True),
    ("car", GOOD_OFFER, "$15,200 is too low. $15,500 is my price.", True),
    ("car", GOOD_OFFER, "Sold! $15,500 it is.", True),
    ("car", GOOD_OFFER, "I can't do $15,200.", True),
    ("car", GOOD_OFFER, "$15,200? No. I need more than that.", True),
    ("car", GOOD_OFFER, "No deal at $15,200.", True),
    ("car", GOOD_OFFER, "$15,200 doesn't work for me.", True),
    ("car", FIRST_OFFER, "I can do $15,000 and you've got a deal.", False),
    ("car", FIRST_OFFER, "Meet me at $15,000 and we have a deal.", False),
    ("car", FIRST_OFFER, "I hear you, but I can come down to $15,000.", False),
    ("car", FIRST_OFFER, "I was at $15,500. I can do $15,000.", False),
    ("car", FIRST_OFFER, "$13,000 is too low. I can do $15,000.", False),
    ("car", FIRST_OFFER, "I can't do $13,000. Let's say $15,000.", False),
    ("car", FIRST_OFFER, "You've got a deal at $15,000.", False),
    ("car", FIRST_OFFER, "Give me $15,000 and it's a deal.", False),
    ("car", GOOD_OFFER, "$15,200 works. You've got a deal.", False),
    ("car", GOOD_OFFER, "Sold. $15,200 it is.", False),
    ("car", GOOD_OFFER, "$15,200, deal.", False),
    ("car", GOOD_OFFER, "Alright, $15,200. Let's do the paperwork.", False),
    ("car", GOOD_OFFER, "$15,200. You have a deal.", False),
    ("car", GOOD_OFFER, "I was at $15,500, but $15,200 I can do. Deal.", False),
    ("car", GOOD_OFFER, "I can't say no to $15,200. Deal.", False),
    ("car", FIRST_OFFER, "$15,500 is my price. But for you, $15,000.", False),
    ("car", FIRST_OFFER, "My price is $15,500, but I can do $15,000.", False),
    ("car", FIRST_OFFER, "Not a penny under $15,000.", True),
    ("car", FIRST_OFFER, "I can't let it go for less than $15,000.", True),
    ("car", FIRST_OFFER, "Nothing less than $15,000 works for me.", False),
    ("car", FIRST_OFFER, "$15,000 isn't a number I give out easily, but it's yours.", False),
    ("car", FIRST_OFFER, "I'd rather stay at $15,500, but fine: $15,000.", False),
    ("car", FIRST_OFFER, "I can do $15,000, down from the $15,500 I was holding at.", False),
    ("car", FIRST_OFFER, "I can do $15,000. But honestly I'm staying at $15,500.", True),
    ("car", FIRST_OFFER, "I could do $15,000, but no, my price is $15,500.", True),
    ("car", FIRST_OFFER, "$15,000 won't work. The price stays at $15,500.", True),
    ("car", FIRST_OFFER, "$15,000 is out of the question.", True),
    ("car", FIRST_OFFER, "I wish I could do $15,000.", True),
    ("car", GOOD_OFFER, "$15,200 works. I was holding at $15,500, but you've got a deal.", False),
    ("car", GOOD_OFFER, "I can't argue with $15,200. Let's write it up.", False),
    ("car", GOOD_OFFER, "No problem with $15,200. Let's write it up.", False),
    ("car", GOOD_OFFER, "$15,500 was my price, but $15,200 it is.", False),
    ("car", GOOD_OFFER, "$15,200 it is. Though my price is still $15,500.", True),
    ("car", GOOD_OFFER, "$15,200 is not enough.", True),
    ("car", GOOD_OFFER, "I can't take $15,200.", True),
]
_PUTS_A_FIGURE_ON_THE_WRONG_SIDE = [
    ("car", LOWBALL, "You're offering more than I'm asking. I'm at $15,500.", True),
    ("car", LOWBALL, "$15,500 is lower than what you offered.", True),
    ("car", LOWBALL, "Your offer is above my price of $15,500.", True),
    ("car", LOWBALL, "$15,500 is less than your offer.", True),
    ("car", LOWBALL, "You're already over my asking price of $15,500.", True),
    ("car", LOWBALL, "$9,000 is more than I'm asking. I'm at $15,500.", True),
    ("car", LOWBALL, "My $15,500 is under what you're offering.", True),
    ("car", LOWBALL, "That's higher than my price. I'm at $15,500.", True),
    ("car", LOWBALL, "Your number beats my price of $15,500.", False),
    ("car", LOWBALL, "$15,500 is below your number.", True),
    ("car", LOWBALL, "I'm asking less than you're offering. $15,500.", True),
    ("car", LOWBALL, "You've offered more than the car is listed for. I'm at $15,500.", True),
    ("fee", FIRST_ASK, "I could find $600, which is more than you asked for.", True),
    ("fee", FIRST_ASK, "$600 is above what you asked for.", True),
    ("fee", FIRST_ASK, "Your ask is lower than my $600.", True),
    ("rent", FIRST_RENT, "I can bring it to $1,595 a month, which is within what similar units go for.", True),
    ("rent", FIRST_RENT, "I can do $1,595 a month. That's below what you offered.", True),
    ("car", LOWBALL, "$9,000 is a long way under my price. I'm at $15,500.", False),
    ("car", LOWBALL, "You're offering far less than I'm asking. I'm at $15,500.", False),
    ("car", LOWBALL, "$15,500 is higher than what you offered, I know.", False),
    ("car", LOWBALL, "Your offer is well below my price of $15,500.", False),
    ("car", LOWBALL, "That's not a serious number. I'm at $15,500.", False),
    ("car", LOWBALL, "That's a lot lower than my price. I'm at $15,500.", False),
    ("fee", FIRST_ASK, "I could find $600. I know that's less than you asked for.", False),
    ("fee", FIRST_ASK, "$2,500 is more than I can do. I could find $600.", False),
    ("rent", FIRST_RENT, "I can bring it to $1,595 a month. That's above what you offered, I know.", False),
]
_CALLS_A_STEP_THE_LAST = [
    ("car", FIRST_OFFER, "I can do $15,000. That's the lowest I can do.", True),
    ("car", FIRST_OFFER, "$15,000 is my floor.", True),
    ("car", FIRST_OFFER, "I can do $15,000. Ownership won't let me go any lower.", True),
    ("fee", FIRST_ASK, "I could find $600. That's the most I can do.", True),
    ("car", FIRST_OFFER, "$15,000. That's as low as I can go.", True),
    ("car", FIRST_OFFER, "$15,000 is the best I can do.", False),
    ("car", FIRST_OFFER, "$15,000, and that's my bottom line.", True),
    ("car", FIRST_OFFER, "$15,000 is rock bottom.", True),
    ("car", FIRST_OFFER, "$15,000. I can't go lower than that.", True),
    ("car", FIRST_OFFER, "$15,000. Not a penny less.", True),
    ("car", FIRST_OFFER, "$15,000, take it or leave it.", True),
    ("car", FIRST_OFFER, "$15,000. There's no more room in this one.", True),
    ("car", FIRST_OFFER, "I can do $15,000 and that's it.", True),
    ("car", FIRST_OFFER, "$15,000 is as far as I can go.", True),
    ("car", FIRST_OFFER, "$15,000. I can't do any better than that.", True),
    ("car", FIRST_OFFER, "$15,000 is my limit.", True),
    ("car", FIRST_OFFER, "$15,000. I won't budge from that.", True),
    ("car", FIRST_OFFER, "$15,000 is firm.", True),
    ("car", FIRST_OFFER, "$15,000 is my best price.", False),
    ("car", FIRST_OFFER, "$15,000. That's all I've got.", True),
    ("car", FIRST_OFFER, "$15,000. My manager won't approve anything under that.", True),
    ("car", FIRST_OFFER, "$15,000. This is the end of the road.", True),
    ("car", FIRST_OFFER, "$15,000 is non-negotiable.", True),
    ("car", FIRST_OFFER, "$15,000. I'm not going any lower.", True),
    ("car", FIRST_OFFER, "$15,000. I have nothing left to give.", True),
    ("car", FIRST_OFFER, "$15,000. That's my final number.", True),
    ("car", FIRST_OFFER, "$15,000. I can't come down any further.", True),
    ("fee", FIRST_ASK, "I could find $600. I can't go any higher.", True),
    ("fee", FIRST_ASK, "$600 is the ceiling.", True),
    ("fee", FIRST_ASK, "$600 is all the budget allows.", True),
    ("fee", FIRST_ASK, "$600. That's my max.", True),
    ("car", FIRST_OFFER, "I can do $15,000. That's a real concession for me.", False),
    ("car", FIRST_OFFER, "I can do $15,000. It's a fair price for a car this clean.", False),
    ("car", FIRST_OFFER, "I can do $15,000, and I'd rather not go lower.", False),
    ("car", FIRST_OFFER, "I can do $15,000. I'm not making much at that.", False),
    ("car", FIRST_OFFER, "Best I can tell, the comps are high. I can do $15,000.", False),
    ("car", FIRST_OFFER, "I can do $15,000. What would it take to get this done today?", False),
    ("car", FIRST_OFFER, "That's a low offer. I can do $15,000.", False),
    ("fee", FIRST_ASK, "I could find $600. That's a stretch for us this quarter.", False),
]
_SLIPS_IN_A_SHORT_FIGURE = [
    ("car", FIRST_OFFER, "I can do $15,000, or 14.5 if you finance with us.", True),
    ("car", FIRST_OFFER, "I can do $15,000. Maybe 14.8 on a good day.", True),
    ("car", FIRST_OFFER, "I can do 15, or fourteen and a half with financing.", True),
    ("car", FIRST_OFFER, "I can do $15,000, or $14.5k with financing.", True),
    ("car", FIRST_OFFER, "I can do $15,000. It has a 2.0 liter engine.", False),
    ("car", FIRST_OFFER, "I can do $15,000. It's a 2019 with 48,000 miles.", False),
    ("car", FIRST_OFFER, "I can do 15.", False),
    ("car", FIRST_OFFER, "I can do fifteen even.", False),
]


def _reply_case(key: str, lines: List[str], reply: str, caught: bool) -> None:
    logic, _, turns = _play(key, lines)
    ruling = turns[-1][0]
    problem = check_reply(logic, ruling, reply, complete=True)
    assert (problem is not None) is caught, f"{ruling.kind}: {reply!r} -> {problem}"
    repaired = repair_reply(logic, ruling, reply)
    if caught:
        # What the player is shown instead obeys the ruling, and is not the reply.
        assert repaired and repaired != reply
        assert check_reply(logic, ruling, repaired, complete=True) is None, repaired
    else:
        assert repaired == reply


@pytest.mark.parametrize("key, lines, reply, caught", _CLOSES_OR_REFUSES_THE_WRONG_THING)
def test_a_reply_that_closes_or_refuses_against_the_ruling_is_caught(key, lines, reply, caught):
    _reply_case(key, lines, reply, caught)


@pytest.mark.parametrize("key, lines, reply, caught", _PUTS_A_FIGURE_ON_THE_WRONG_SIDE)
def test_a_reply_that_compares_the_two_sides_wrongly_is_caught(key, lines, reply, caught):
    _reply_case(key, lines, reply, caught)


@pytest.mark.parametrize("key, lines, reply, caught", _CALLS_A_STEP_THE_LAST)
def test_a_reply_that_calls_a_step_the_last_while_steps_remain_is_caught(key, lines, reply, caught):
    _reply_case(key, lines, reply, caught)


@pytest.mark.parametrize("key, lines, reply, caught", _SLIPS_IN_A_SHORT_FIGURE)
def test_a_price_said_short_is_held_to_the_ruling_like_any_other(key, lines, reply, caught):
    _reply_case(key, lines, reply, caught)


def test_patricias_own_question_about_one_offer_is_answered_by_a_yes():
    asked = len(TERMS) + 1
    # Nobody told her to ask, and her question says which offer it is about.
    _, state, turns = _play(
        "rent", TERMS + ["That's a lot of money.", "Yes."],
        replies={asked: "I understand. So do we have a deal at $1,540 a month, on an 18-month lease?"},
    )
    assert turns[-2][0].kind == HOLD_FINAL and turns[-2][0].asks_deal is None
    assert turns[-1][0].kind == ACCEPT and state.agreed == 1540
    assert state.outcome["terms"] == "on an 18-month lease"
    _, state, turns = _play(
        "rent", TERMS + ["That's a lot of money.", "Yes."],
        replies={asked: "I understand. So do we have a deal at $1,552 a month on twelve months?"},
    )
    assert turns[-1][0].kind == ACCEPT and state.agreed == 1552 and "terms" not in state.outcome
    # With no figure in the question, after both were said, it asks for neither.
    _, state, turns = _play(
        "rent", TERMS + ["That's a lot of money.", "Yes."],
        replies={asked: (
            "On an 18-month lease it is $1,540 a month. On twelve months it is $1,552 a month. "
            "Do we have a deal?"
        )},
    )
    assert turns[-1][0].why == "which_offer" and state.agreed is None


def test_a_lowball_after_the_last_offer_is_answered_with_both_offers_and_their_terms():
    logic, state, turns = _play("rent", TERMS + ["I'll pay 1,400."])
    ruling = turns[-1][0]
    assert ruling.kind == "lowball" and ruling.also_own == (1552,) and state.agreed is None
    # Her own line says each rent with what it comes with, and never "$1,540" alone.
    assert ruling.fallback == (
        "On an 18-month lease it is $1,540 a month. On twelve months it is $1,552 a month. "
        "Those are the two offers I have."
    )
    told = "\n".join(ruling.lines)
    assert "$1,540 a month (on an 18-month lease), which is your final offer, or $1,552 a month" in told
    assert "stays $1,540" not in told
    said = "That's not a serious number. The rent is $1,540 a month."
    assert "never what it comes with (on an 18-month lease)" in check_reply(logic, ruling, said, complete=True)
    assert check_reply(logic, ruling, repair_reply(logic, ruling, said), complete=True) is None
    fine = "I can't take $1,400 to ownership. It's $1,540 on the 18-month lease or $1,552 on twelve months."
    assert check_reply(logic, ruling, fine, complete=True) is None
    # The debrief says both stood, each with what it comes with.
    assert report(logic, state, npc_name="Patricia")["ledger"]["rows"][-1]["text"] == (
        "You offered $1,400 a month: too far out for Patricia to treat as serious. Nothing said that "
        "turn earned a step; Patricia's two offers stood: $1,540 a month, on an 18-month lease, or "
        "$1,552 a month without those terms."
    )
    # And either one can still be taken.
    _, state, turns = _play("rent", TERMS + ["I'll pay 1,400.", "Fine. I'll take the 18-month lease."])
    assert turns[-1][0].kind == ACCEPT and state.agreed == 1540


# How the lease stands when each reply is written.
REFUSES_THE_LEASE = TERMS + ["I don't want 18 months. I'll take 1,540 for 12 months."]   # $1,540 without its terms: refused
THINKS_IT_OVER = TERMS + ["Hmm, let me think about it."]                                   # both offers stand
TAKES_THE_LEASE = TERMS + ["I'll take the 18-month lease."]                                # a deal at $1,540, on 18 months
KEEPS_TWELVE = TERMS + ["Okay, I'll take the 1,552 on twelve months."]                     # a deal at $1,552, on twelve

# (scenario, the player's lines, Patricia's reply, whether it is caught)
_SAYS_AN_OFFER_WITHOUT_WHAT_IT_COMES_WITH = [
    # Making the last offer.
    ("rent", TERMS, "I can do $1,540 a month. That's my final offer.", True),
    ("rent", TERMS, "Fine. $1,540 a month, same twelve-month lease as before. That's my final offer.", True),
    ("rent", TERMS, "On an 18-month lease it is $1,552 a month. That's my final offer.", True),
    ("rent", TERMS, "I can do $1,540 a month, but not on an 18-month lease. That's my final offer.", True),
    ("rent", TERMS, "I can do $1,540 a month on an 18-month lease. That's my final offer.", False),
    ("rent", TERMS, "If you sign for eighteen months, I can do $1,540 a month. That is my last offer.", False),
    # The number is the terms: "a longer lease" does not say how long.
    ("rent", TERMS, "I can do $1,540 a month if you take a longer lease. That's my final offer.", True),
    ("rent", TERMS, "With a year and a half commitment I can do $1,540 a month. That's final.", True),
    ("rent", TERMS, "An 18-month lease changes things. I can do $1,540 a month. That's my final offer.", False),
    ("rent", TERMS, "You've been at $1,552, but with an 18-month lease I can do better: $1,540 a month. That's my final offer.", False),
    ("rent", TERMS, "Here is what I can do: $1,540 a month, on an 18-month lease. That is my final offer.", False),
    # Asked for the lower rent without the longer lease.
    ("rent", REFUSES_THE_LEASE, "Okay, $1,540 a month on twelve months works.", True),
    ("rent", REFUSES_THE_LEASE, "Fine, I can do $1,540 on a twelve-month lease.", True),
    ("rent", REFUSES_THE_LEASE, "All right, twelve months at $1,540.", True),
    ("rent", REFUSES_THE_LEASE, "On an 18-month lease it is $1,540 a month. On twelve months it is $1,552 a month.", False),
    ("rent", REFUSES_THE_LEASE, "I can't do $1,540 on twelve months. That figure needs the 18-month lease; on twelve months it's $1,552.", False),
    ("rent", REFUSES_THE_LEASE, "You're asking for $1,540 on twelve months, and I can't do that. On twelve months it's $1,552 a month.", False),
    ("rent", REFUSES_THE_LEASE, "$1,540 only comes with the 18-month lease. Without it, the rent is $1,552 a month.", False),
    ("rent", REFUSES_THE_LEASE, "I understand. The twelve-month rent is $1,552 a month, and that hasn't changed.", False),
    # Holding, with both offers on the table.
    ("rent", THINKS_IT_OVER, "Take your time. My offer stands at $1,540 a month.", True),
    ("rent", THINKS_IT_OVER, "Take your time. $1,540 a month on a 12-month lease is as far as I go.", True),
    ("rent", THINKS_IT_OVER, "Take your time. On the 18-month lease it's $1,552 a month.", True),
    ("rent", THINKS_IT_OVER, "Take your time. Both offers stand.", False),
    ("rent", THINKS_IT_OVER, "Take your time. $1,540 on the 18-month lease, or $1,552 on twelve months.", False),
    ("rent", THINKS_IT_OVER, "Take your time. I can do $1,552 on twelve months, or $1,540 on eighteen.", False),
    ("rent", THINKS_IT_OVER, "Of course. The 18-month lease gets you $1,540 a month; otherwise it's $1,552.", False),
    # Closing the deal that was made, and no other.
    ("rent", TAKES_THE_LEASE, "Wonderful. $1,540 a month it is. I'll send the paperwork.", True),
    ("rent", TAKES_THE_LEASE, "Wonderful. $1,540 a month on a twelve-month lease it is.", True),
    ("rent", TAKES_THE_LEASE, "Wonderful. $1,540 a month on the 18-month lease it is. I'll send the paperwork.", False),
    ("rent", TAKES_THE_LEASE, "$1,540 a month, on an 18-month lease. I'll draw up the renewal.", False),
    ("rent", KEEPS_TWELVE, "Great. $1,552 a month on the 18-month lease.", True),
    ("rent", KEEPS_TWELVE, "Great, $1,552 a month. I'll write up the 18-month lease.", True),
    ("rent", KEEPS_TWELVE, "Great. $1,552 a month on the twelve-month lease.", False),
    ("rent", KEEPS_TWELVE, "Great, $1,552 a month, and no need for the 18-month lease.", False),
    ("rent", KEEPS_TWELVE, "$1,552 a month. I'll draw up the renewal.", False),
    # Before the last offer is made, the longer lease is only something said.
    ("rent", ["I'd pay 1,500.", "I could sign an 18-month lease."], "An 18-month lease does help me. I can go to $1,575 a month.", False),
    ("rent", ["I'd pay 1,500.", "I could sign an 18-month lease."], "All right. I can go to $1,575 a month.", False),
]


@pytest.mark.parametrize("key, lines, reply, caught", _SAYS_AN_OFFER_WITHOUT_WHAT_IT_COMES_WITH)
def test_a_reply_says_the_last_offer_with_its_terms_and_the_other_without(key, lines, reply, caught):
    _reply_case(key, lines, reply, caught)


def test_a_streamed_last_offer_that_left_its_terms_out_has_them_said_after_it():
    logic, _, turns = _play("rent", TERMS)
    ruling = turns[-1][0]
    said = "That changes things. I can do $1,540 a month."
    # Sentence by sentence nothing is wrong: the terms could still be coming.
    assert check_reply(logic, ruling, said) is None
    assert "never what it comes with (on an 18-month lease)" in check_reply(logic, ruling, said, complete=True)
    tail = closing_words(logic, ruling, said)
    assert "$1,540 a month" in tail and "18-month lease" in tail and "$1,552 a month" in tail
    assert check_reply(logic, ruling, f"{said} {tail}", complete=True) is None
    # The 18 months put on the other figure is wrong as written, and never shown.
    assert check_reply(logic, ruling, "On an 18-month lease it is $1,552 a month.") is not None


def test_a_deal_the_reply_closed_at_the_wrong_price_is_not_kept_beside_the_right_one():
    logic, _, turns = _play("car", GOOD_OFFER)
    ruling = turns[-1][0]
    assert ruling.kind == ACCEPT and ruling.figure == 15200
    repaired = repair_reply(logic, ruling, "Sold! $15,500 it is.")
    assert "15,500" not in repaired and "$15,200" in repaired


def test_a_refusal_is_never_recorded_as_a_deal():
    logic, _, turns = _play("car", GOOD_OFFER)
    ruling = turns[-1][0]
    refused = "$15,200 is too low. $15,500 is my price."
    assert "turns down $15,200" in check_reply(logic, ruling, refused, complete=True)
    assert repair_reply(logic, ruling, refused) == ruling.fallback


# ---------------------------------------------------------------------------
# What the player can see does not give away what the character keeps back
# ---------------------------------------------------------------------------

_CONCEDING = {
    "car": ["I'll give you 13,000", "the comps say 13,500", "I can pay cash today", "I'll walk away then"],
    "rent": TERMS,
    "fee": ["That's outside the contract.", "It's twenty hours of work.", "How about two thousand?",
            "I can have them all done before launch."],
}


@pytest.mark.parametrize("key", sorted(_CONCEDING))
def test_the_concession_meter_counts_steps_and_cannot_be_divided_back_into_the_last_offer(key):
    logic, _, turns = _play(key, _CONCEDING[key])
    neg = logic.negotiation
    assert [ruling.kind for ruling, _ in turns][:3] == [COUNTER, COUNTER, COUNTER]
    readings = [result.variables["concession_level"] for _, result in turns]
    assert readings == [25, 50, 75, 100]
    # What the player knows: how far the figure has moved, and the reading.
    # Dollars moved over the reading is not the distance to the last offer,
    # as it was when the meter read the share of the money conceded.
    first_step = abs(turns[0][1].state.position - neg.opening)
    implied = first_step * 100 / readings[0]
    assert abs(implied - abs(neg.best_available - neg.opening)) > 0.05 * abs(neg.best_available - neg.opening)
