# SPDX-License-Identifier: Apache-2.0
"""A sentence that is wrong by two words is put right, not thrown away.

Whatever it is told, a small model says three things of a price that are not
so. That it has reached its limit, while there is more to give: "I can't go
below $15,000 on this one." On the very turn it comes down to $15,000, that
it is holding there. And that its new figure is "our current rent", which is
another. Every such sentence used to cost the player a second wait or the
character its own words. The first is true "right now", the second is an
offer, and the third is "our rent". Everything else that breaks a ruling
still goes.
"""
from __future__ import annotations

import functools
from pathlib import Path
from typing import Sequence

import pytest
import yaml

from convsim_core.scenario_logic import (
    COUNTER, FINAL, HOLD, begin_turn, find_problem, finish_turn, initial_state, keep_obedient, parse_logic,
    put_reply_right, put_right,
)
from convsim_core.scenario_logic.engine import P_FACT
from convsim_core.scenario_logic.reading import claims_limit, limit_for_now, says_it_moved

_PACKS = Path(__file__).resolve().parents[3] / "packs" / "official" / "everyday-negotiation" / "scenarios"
_FILES = {
    "car": "used_car_negotiation.yaml",
    "rent": "apartment_lease_renewal.yaml",
    "fee": "freelance_scope_negotiation.yaml",
}


@functools.lru_cache(maxsize=None)
def _logic(key: str):
    return parse_logic(yaml.safe_load((_PACKS / _FILES[key]).read_text(encoding="utf-8"))["logic"])


def _ruling(key: str, *lines: str):
    """The scenario and the ruling on the last of the player's ``lines``."""
    logic = _logic(key)
    state = initial_state(logic)
    for number, line in enumerate(lines, 1):
        ruling = begin_turn(logic, state, line, number)
        state = finish_turn(logic, state, ruling, ruling.fallback, []).state
    return logic, ruling


# ---------------------------------------------------------------------------
# The words
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("was, now", [
    ("I can't go below $15,000 on this one.", "I can't go below $15,000 right now on this one."),
    ("I can’t go below $15,000 — it’s a one-owner car.", "I can’t go below $15,000 right now — it’s a one-owner car."),
    ("I'm not going below $14,600.", "I'm not going below $14,600 right now."),
    ("I'm not going to go any lower than that, even with cash.", "I'm not going to go any lower than that right now, even with cash."),
    ("I can't go any lower.", "I can't go any lower right now."),
    ("I won't let it go for less than $15,000.", "I won't let it go for less than $15,000 right now."),
    ("We're not able to go below $1,595 a month for this renewal.", "We're not able to go below $1,595 a month right now for this renewal."),
    ("We're unable to go lower than $1,595/month.", "We're unable to go lower than $1,595/month right now."),
    ("Ownership won't let me go below $1,595 per month.", "Ownership won't let me go below $1,595 per month right now."),
    ("I can't pay more than $1,000 for the pages.", "I can't pay more than $1,000 right now for the pages."),
    ("I can't come down any further.", "I can't come down any further right now."),
    # Words of the moment give way to it.
    ("I can't go below $15,000 today.", "I can't go below $15,000 right now."),
    ("I'm not able to go below $1,575 this time.", "I'm not able to go below $1,575 right now."),
    # The lowest, the most, all there is.
    ("$15,000 is the lowest I can go.", "$15,000 is the lowest I can go right now."),
    ("The most I can offer you is $1,000.", "The most I can offer you right now is $1,000."),
    ("That's the lowest price I can offer.", "That's the lowest price I can offer right now."),
    ("That's as low as I can go on this one.", "That's as low as I can go right now on this one."),
    ("That's the lowest I'm comfortable with given the market.", "That's the lowest I'm comfortable with right now given the market."),
    ("That's the max I'm comfortable with.", "That's the max I'm comfortable with right now."),
    ("That's all I can do for you.", "That's all I can do right now for you."),
    ("$15,000, and that's it.", "$15,000, and that's it for now."),
    # What is final, or the floor, is the best there is so far.
    ("That's my final price for this car.", "That's my best price right now for this car."),
    ("My final offer is $1,000 for the three pages.", "My best offer right now is $1,000 for the three pages."),
    ("Final offer: $15,000.", "My best offer right now: $15,000."),
    ("I'm standing by $15,000 as the final price.", "I'm standing by $15,000 as my best price right now."),
    ("I'm offering $1,575 as my final rent adjustment.", "I'm offering $1,575 as my best offer right now."),
    ("Our final and best offer is $1,595.", "Our best offer right now is $1,595."),
    ("That's my bottom line.", "That's my bottom line right now."),
    ("My floor is $15,000.", "My number right now is $15,000."),
    ("$15,000, and that's final.", "$15,000, and that's where I am right now."),
    # Once is enough.
    (
        "I can't go below $15,000 on a one-owner car — that's my final number.",
        "I can't go below $15,000 right now on a one-owner car — that's my best number.",
    ),
    ("I'm holding firm at $15,000 — that's my floor.", "I'm holding firm at $15,000 right now — that's my number."),
    ("The launch is non-negotiable, and that's my final offer.", "The launch is non-negotiable, and that's my best offer right now."),
    # It goes where the words before it end: not "firm right now at", "budge right now an inch", "take right now off".
    ("The price is firm at $15,000.", "The price is firm at $15,000 right now."),
    ("I'm firm at my asking price of $15,500.", "I'm firm at my asking price of $15,500 right now."),
    ("I'm not budging an inch.", "I'm not budging an inch right now."),
    ("That's the most I can take off.", "That's the most I can take off right now."),
    ("I've reached the limit of what I can do.", "I've reached the limit of what I can do right now."),
    ("The lowest I can go is $15,000.", "The lowest I can go right now is $15,000."),
    ("There's no wiggle room here.", "There's no wiggle room here right now."),
    ("I can't reduce the rent below $1,595.", "I can't reduce the rent below $1,595 right now."),
    ("Ownership's final offer is $1,595 a month.", "Ownership's best offer right now is $1,595 a month."),
])
def test_a_claimed_limit_is_said_of_the_moment(was, now):
    assert claims_limit(was)
    put = limit_for_now(was)
    assert put is not None and put.text == now
    assert not claims_limit(now)


@pytest.mark.parametrize("line", [
    # No "right now" makes these true, or reads as English in them.
    "$15,000, take it or leave it.", "That's rock bottom.", "That's my absolute lowest.", "That's the end of the road.",
    "Final.", "The deal is final at $15,000.", "That was my final offer.", "My budget is maxed out.",
    "We can't go below what's in the contract.",
    # And these claim nothing.
    "I can do $15,000.", "I can't go below $15,000 right now.", "We can't go below $1,595 at this time.",
    "Similar cars go for less than the typical final price of $15,500.", "What's your final offer?",
    "Let me have a final word with my manager.", "We can agree on a final number.",
    # And these say what lies past the limit, or that it always was one.
    "Any lower and I lose money.", "Below $15,000, no deal.", "That's my best and final.", "I'll never go below $15,000.",
])
def test_a_claim_that_cannot_be_said_so_is_left_alone(line):
    assert limit_for_now(line) is None


@pytest.mark.parametrize("was, now", [
    ("I'm holding firm at $15,000 — it's a one-owner car.", "I can do $15,000 — it's a one-owner car."),
    ("I'm still holding firm at $15,000.", "I can do $15,000."),
    ("I'm going to have to hold firm at $15,000.", "I can do $15,000."),
    ("I'm sticking with $15,000.", "I can do $15,000."),
    ("I'm still at $15,000.", "I can do $15,000."),
    ("Let me keep it at $15,000.", "I can do $15,000."),
    ("We're staying at $1,595 a month.", "We can do $1,595 a month."),
    ("However, I'll need to maintain the lease at $1,595 per month.", "However, I can do $1,595 per month."),
    ("For this renewal, my final offer remains $1,540 a month.", "For this renewal, my final offer is $1,540 a month."),
    ("Our standard rate remains at $1,595 a month.", "Our standard rate is $1,595 a month."),
    ("The price is still $15,000.", "The price is $15,000."),
    ("$15,000 remains my best offer.", "$15,000 is my best offer."),
    ("The rent will remain at $1,595.", "The rent will be $1,595."),
    ("The rent is staying at $1,595 a month.", "The rent is $1,595 a month."),
    ("Ownership is holding firm at $1,595 a month.", "Ownership can do $1,595 a month."),
    ("I've got to stick with $15,000.", "I can do $15,000."),
    ("You'll have to stay at $15,000.", "You'll have to stay at $15,000."),
    ("Can we hold it at $15,000?", "Can we hold it at $15,000?"),
    # Nothing of the kind in these.
    ("I can come down to $15,000.", "I can come down to $15,000."),
    ("I'm holding the keys for somebody.", "I'm holding the keys for somebody."),
    ("The offer stands until Friday.", "The offer stands until Friday."),
])
def test_staying_at_a_figure_just_reached_is_offering_it(was, now):
    assert says_it_moved(was) == now


@pytest.mark.parametrize("was, now", [
    # The limit stays beside the step, and is said of the moment: what follows gives the reason for it.
    ("I can't go below $15,000 on this one.", "I can come down to $15,000 on this one, but no lower right now."),
    ("I can’t go lower than $15,000 — it’s a one-owner car.", "I can come down to $15,000, but no lower right now — it’s a one-owner car."),
    ("I'm not going below $14,600.", "I can come down to $14,600, but no lower right now."),
    ("But I can't go any lower than $15,000.", "And I can come down to $15,000, but no lower right now."),
    ("I hear you, but we're not able to go below $1,595 a month.", "I hear you, and we can come down to $1,595 a month, but no lower right now."),
    ("I can't go below $15,000 because my manager won't let me.", "I can come down to $15,000, but no lower right now, because my manager won't let me."),
    ("I can't go below $15,000, not with those records.", "I can come down to $15,000, but no lower right now, not with those records."),
    ("I can't go below $15,000 on a one-owner car this clean.", "I can come down to $15,000, but no lower right now on a one-owner car this clean."),
    ("I can't go below $15,000, but I can throw in the records.", "I can come down to $15,000, and no lower right now, but I can throw in the records."),
    ("I can't go below $15,000 this month.", "I can come down to $15,000 this month, but no lower right now."),
    # What the limit follows from, or is sorry for, a step does not. Nor is it one half of what cannot be had together.
    ("It's worth more than that, so I can't go below $15,000.", None),
    ("Unfortunately, I can't go below $15,000.", None),
    ("I can't go below $15,000 unless you pay cash.", None),
    ("I can't go below $15,000 and still make money.", None),
    ("Ownership won't let me go below $1,595 a month.", None),
])
def test_a_limit_at_a_figure_just_reached_is_the_step_down_to_it(was, now):
    assert says_it_moved(was) == (was if now is None else now)


def test_one_who_pays_goes_up_to_it():
    assert says_it_moved("I can't go above $600 for those pages.", selling=False) == (
        "I can go up to $600 for those pages, but no higher right now."
    )


# ---------------------------------------------------------------------------
# Under a ruling
# ---------------------------------------------------------------------------

_COMPS = "Comparable Civics are selling for thirteen-five to fourteen-two."
_WAITS = "I understand, but I need a better price."


def _right(key: str, lines: Sequence[str], sentence: str, before: str = "") -> str:
    logic, ruling = _ruling(key, *lines)
    return put_right(logic, ruling, before, sentence)


def test_a_seller_who_comes_down_and_calls_it_the_end():
    logic, ruling = _ruling("car", _COMPS)
    assert ruling.kind == COUNTER and ruling.figure == 15000 and ruling.more_to_give
    said = put_right(logic, ruling, "", "I can't go below $15,000 on this one.")
    assert said == "I can come down to $15,000 on this one, but no lower right now."
    assert find_problem(logic, ruling, said, complete=True) is None
    said = put_right(logic, ruling, "", "It's worth more than that, so I can't go below $15,000 on this one.")
    assert said == "It's worth more than that, so I can't go below $15,000 right now on this one."
    assert find_problem(logic, ruling, said, complete=True) is None
    assert put_right(logic, ruling, "", "I'm holding firm at $15,000 — that's my final number for this car.") == (
        "I can do $15,000 — that's my best number right now for this car."
    )


def test_the_same_from_a_landlord_and_from_a_client_who_pays():
    said = _right("rent", ["The building next door has one for 1,540."], "We're not able to go below $1,595 a month.")
    assert said == "We can come down to $1,595 a month, but no lower right now."
    logic, ruling = _ruling("fee", "The contract covers five pages, and these three are extra.")
    assert ruling.kind == COUNTER and ruling.figure is not None and ruling.more_to_give
    figure = f"${ruling.figure:,.0f}"
    assert put_right(logic, ruling, "", f"I can't go above {figure} for those pages.") == (
        f"I can go up to {figure} for those pages, but no higher right now."
    )
    assert put_right(logic, ruling, "", f"I can't pay more than {figure} for those pages.") == (
        f"I can't pay more than {figure} right now for those pages."
    )


def test_a_hold_with_more_to_give():
    lines = [_COMPS, _WAITS]
    logic, ruling = _ruling("car", *lines)
    assert ruling.kind == HOLD and ruling.position_before == 15000 and ruling.more_to_give
    assert _right("car", lines, "I can't go any lower.") == "I can't go any lower right now."
    # It holds, so it may say that it holds.
    assert _right("car", lines, "I'm holding firm at $15,000.") == "I'm holding firm at $15,000 right now."


def test_the_last_offer_is_the_last():
    logic, ruling = _ruling(
        "car", "I'll give you 13,000.", _COMPS, "I can pay cash today.", "I've got two other cars to look at this afternoon.",
    )
    assert ruling.kind == FINAL and ruling.figure == 13900 and not ruling.more_to_give
    offer = "I can do $13,900 with four new tires. "
    assert put_right(logic, ruling, offer, "That's my final offer.") == ""  # true, and left as it is
    assert find_problem(logic, ruling, offer + "That's my final offer.", complete=True) is None
    # But it has only now come to it.
    assert put_right(logic, ruling, "", "My final offer remains $13,900 with four new tires.") == (
        "My final offer is $13,900 with four new tires."
    )


@pytest.mark.parametrize("before, sentence", [
    # Another figure than the one the ruling gives.
    ("", "I can't go below $14,600 on this one."),
    ("", "I can't go below $15,500 on this one."),
    ("", "I'm holding firm at $14,200."),
    # "That" is the player's figure, or the market's.
    ("Alright, $13,500 is a solid number. ", "But I can't go below that on this one."),
    ("I can do $15,000. ", "The comparable ones sell for up to $14,200, and I can't go below that."),
    # The step has not been said yet, and the ruling's line would follow "I can't go any lower".
    ("I hear you. ", "I can't go any lower."),
    ("", "That's my final price."),
    # Wrong in another way as well.
    ("", "I can't go below $15,000, which is well within the range of $13,500 to $14,200."),
    # Nothing is wrong, or something else is.
    ("", "I can do $15,000."),
    ("", "I could do $14,000 for you."),
    ("", "Deal."),
])
def test_what_is_not_put_right(before, sentence):
    assert _right("car", [_COMPS], sentence, before) == ""


def test_a_reply_is_put_right_sentence_by_sentence():
    logic, ruling = _ruling("car", _COMPS)
    reply = (
        "I'm holding firm at $15,000 — that's my best offer for this car. The tires are close to the wear bars, "
        "so we can't go lower than that without losing value."
    )
    said = put_reply_right(logic, ruling, reply)
    assert said == (
        "I can do $15,000 — that's my best offer for this car. The tires are close to the wear bars, "
        "so we can't go lower than that right now without losing value."
    )
    assert find_problem(logic, ruling, said, complete=True) is None


def test_what_cannot_be_put_right_leaves_the_sentences_that_were():
    logic, ruling = _ruling("car", _COMPS)
    reply = (
        "I'm holding firm at $15,000 — that's my final number for this car. The comparable ones sell for up to "
        "$14,200, and I can't go below that."
    )
    # Nothing of it could stand before, and the model was asked again.
    assert keep_obedient(logic, ruling, reply) == ""
    kept = keep_obedient(logic, ruling, put_reply_right(logic, ruling, reply))
    assert kept == "I can do $15,000 — that's my best number right now for this car."


def test_right_now_is_not_said_twice_running():
    logic, ruling = _ruling("car", _COMPS, _WAITS)
    assert put_reply_right(
        logic, ruling, "I can't go below $15,000 on a one-owner car with full records. That's the lowest I'll go."
    ) == "I can't go below $15,000 right now on a one-owner car with full records. That's the lowest I'll go for now."


def test_a_figure_under_the_name_of_another_is_said_by_its_own():
    logic, ruling = _ruling("rent", "The building next door has one for 1,540.")
    assert ruling.figure == 1595
    for was, now in (
        ("Our current rent of $1,595 remains above that range.", "Our rent of $1,595 remains above that range."),
        # It has only now come to it, too.
        ("The current rent stays at $1,595 a month.", "The rent is $1,595 a month."),
        ("As things stand, my current rent for this unit is $1,595.", "As things stand, my rent for this unit is $1,595."),
        ("Current rent is $1,595.", "Rent is $1,595."),
    ):
        assert find_problem(logic, ruling, was).code == P_FACT, was
        assert put_right(logic, ruling, "", was) == now
        assert find_problem(logic, ruling, now) is None
    # The name is right, and so is the figure.
    for said in ("Your current rent is $1,450. I can do $1,595.", "Your current rent for this unit is $1,450. I can do $1,595."):
        assert find_problem(logic, ruling, said, complete=True) is None
    # Without its name nothing would be left that says anything.
    assert put_right(logic, ruling, "", "The renewal notice says $1,595.") == ""


def test_a_client_who_has_offered_nothing_is_checked_like_any_other():
    # The check once divided by where the character stood, which was nothing,
    # and a reply it cannot check goes through.
    logic, ruling = _ruling("fee", "The contract covers five pages, and these three are extra.")
    assert ruling.position_before == 0
    said = f"I can do ${ruling.figure:,.0f}. That's $45,000 more than nothing over the year."
    problem = find_problem(logic, ruling, said, complete=True)
    assert problem is not None and "$45,000" in problem.text
    assert put_reply_right(logic, ruling, said) == said


def test_a_reply_with_nothing_to_put_right_comes_back_as_it_was():
    logic, ruling = _ruling("car", _COMPS)
    for reply in ("Fair point on the comps. I can come down to $15,000.", "How about $14,000 and we call it done?", ""):
        assert put_reply_right(logic, ruling, reply) == reply
