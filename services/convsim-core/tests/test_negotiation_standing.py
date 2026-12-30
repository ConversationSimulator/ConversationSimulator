# SPDX-License-Identifier: Apache-2.0
"""The price a character stands at now, and a deal it speaks of as done.

Played on the default model, a salesman who had come down to $15,000 said "I'm
standing by on fifteen-five. It's not just about the comps." The words after
the figure were read like those of "$13,000? It's not enough", which turns a
figure down. And a landlord with a last offer to make said "Agreed. I'll
finalize the renewal at $1,540", to a tenant who had agreed to nothing.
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
    begin_turn,
    find_problem,
    finish_turn,
    initial_state,
    parse_logic,
)
from convsim_core.scenario_logic.engine import P_DEAL, P_FACT, P_LIMIT, P_OFFER, put_reply_right
from convsim_core.scenario_logic.reading import asks_the_start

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
# An earlier price does not come back
# ---------------------------------------------------------------------------

#: What is said after a figure to stand by it.
_STANDS = _rows("""
It's not just about the comps.
It's not about the comps.
It's not only the miles, it's the records.
It's not negotiable.
That's not going to change.
It's not going down.
That's not moving.
It's not going any lower.
That's not up for discussion.
It's not a number I picked out of the air.
It's not a random number.
It's not cheap, but she's worth it.
It's not a bad price for this one.
It's not unreasonable.
It's not personal.
It's not because I'm greedy.
It's not a penny more than she's worth.
That won't change.
It won't move.
It can't go any lower.
That isn't going to change.
That isn't negotiable.
It isn't about the comps.
It doesn't get any better than this.
That can't come down.
It isn't cheap, but she's worth it.
This isn't a charity.
""")
#: What is said after a figure to turn it down.
_TURNS_DOWN = _rows("""
It's not enough.
That's not going to work.
That's not going to happen.
It's not possible.
That's not something I can do.
That's not happening.
It's not realistic.
That's not a price I can take.
That's not a number I can work with.
It's not in my range.
That's not even close.
It's not there yet.
That's not where I need to be.
That's not what she's worth.
That's not an option.
It's not quite there.
That's not good enough.
It's not going to cut it.
It won't work.
That doesn't work.
That won't cover it.
It can't be done.
It doesn't reflect her condition.
It doesn't come close.
It wouldn't be fair.
That won't get you this car.
That isn't enough.
That isn't something I can do.
That ain't gonna happen.
That isn't my price.
""")
_COMPS = "The comps I found are around 13,900."


@pytest.mark.parametrize("says", ["I'm standing by on fifteen-five.", "So, fifteen-five.", "$15,500."])
def test_a_price_the_character_has_left_is_not_stood_by_again(says):
    ruling, state = _play("car", [_COMPS, "I've come up quite a bit already, don't you think?"])
    assert ruling.kind == HOLD and state.position == 15000
    for after in _STANDS:
        problem = find_problem(_logic("car"), ruling, f"{says} {after}", complete=True)
        assert problem is not None and problem.code == P_OFFER, after


@pytest.mark.parametrize("says", ["$13,000?", "$13,000."])
def test_the_players_figure_may_be_said_to_turn_it_down(says):
    ruling, _ = _play("car", [_COMPS, "Would you take 13,000?"])
    for after in _TURNS_DOWN:
        assert find_problem(_logic("car"), ruling, f"{says} {after}") is None, after


@pytest.mark.parametrize("words", _rows("""
standing by
standing by on
sitting tight at
standing pat at
parked at
locked in at
set on
comfortable at
confident in
good at
happy with
solid at
planted at
still on
landing on
working with
committed to
anchored at
holding out for
holding the line at
drawing the line at
putting my foot down at
maintaining
insisting on
"""))
def test_where_the_character_stands_is_its_price_in_any_words(words):
    ruling, _ = _play("car", [_COMPS, "I've come up quite a bit already, don't you think?"])
    for now, wrong in (("$15,000", False), ("$15,500", True)):
        problem = find_problem(_logic("car"), ruling, f"I'm {words} {now}. It's right in line with what she is, not just the comps.", complete=True)
        assert (problem is not None) == wrong, now


# ---------------------------------------------------------------------------
# A deal carried out before anybody agreed to it
# ---------------------------------------------------------------------------

_EIGHTEEN = ["Hi, I got the renewal letter.", "I've never been late once.", "I'd sign for 1,550.", "What if I do 18 months?", "Okay, let's do that."]

_CARRIED_OUT = {
    ("rent", FINAL): (_EIGHTEEN, _rows("""
Agreed. I'll finalize the renewal at $1,540 per month for the 18-month term.
Great, I'll draw up the 18-month lease at $1,540.
I'll send over the paperwork for eighteen months at $1,540.
Perfect, I'll finalize it at $1,540 for 18 months.
Then it's settled: $1,540 a month for eighteen months.
We have a deal at $1,540 a month for 18 months.
Consider it done, $1,540 for eighteen months.
I'll get the 18-month renewal signed at $1,540 a month.
I'll put you down for eighteen months at $1,540.
Okay, 18 months at $1,540. I'll get the papers ready.
""")),
    ("car", COUNTER): ([_COMPS], _rows("""
Great, I'll draw up the papers at $15,000.
I'll write it up at $15,000.
I'll get the paperwork started at $15,000.
I'll finalize the sale at $15,000.
$15,000. I'm drawing up the papers now.
It's settled, $15,000.
$15,000. Let me write it up.
$15,000 then. I'll go ahead and get the contract ready.
""")),
    ("fee", COUNTER): (["The contract says five pages. Three more is new work."], _rows("""
Agreed. I'll finalize it at $600.
Great, I'll send the change order at $600.
""")),
}
_ONLY_OFFERED = {
    ("rent", FINAL): (_EIGHTEEN, _rows("""
My final offer is $1,540 a month on an 18-month lease.
If you sign for eighteen months, I can do $1,540 a month. That's final.
Agreed that eighteen months helps us both. My final offer is $1,540 a month on that term.
I'll put $1,540 a month on an 18-month lease in writing if you agree. That's my final offer.
""")),
    ("car", COUNTER): ([_COMPS], _rows("""
I can come down to $15,000. Say yes and I'll write it up.
$15,000, and I'll write it up as soon as you say so.
If that works for you, I'll draw up the papers at $15,000.
I can do $15,000. Want me to write it up?
$15,000. Shall I draw up the papers?
I can have the papers ready today at $15,000.
I'll come down to $15,000. I'll get you the service records too.
I'll show you the paperwork on her: one owner. I can do $15,000.
I won't draw up any papers yet, but I can do $15,000.
I can go to $15,000. I'll send you the contract to look over.
""")),
    ("fee", COUNTER): (["The contract says five pages. Three more is new work."], _rows("""
How about $600 for the three pages?
Got it. I'll draft a change order for $600.
Okay, I'll approve $600 for the three pages.
""")),
}


@pytest.mark.parametrize("key", sorted(_CARRIED_OUT))
def test_a_deal_nobody_made_is_not_carried_out(key):
    lines, says = _CARRIED_OUT[key]
    ruling, state = _play(key[0], lines)
    assert ruling.kind == key[1] and state.agreed is None
    for text in says:
        problem = find_problem(_logic(key[0]), ruling, text, complete=True)
        assert problem is not None and problem.code == P_DEAL, text


@pytest.mark.parametrize("key", sorted(_ONLY_OFFERED))
def test_what_waits_for_the_players_word_may_be_said(key):
    lines, says = _ONLY_OFFERED[key]
    ruling, _ = _play(key[0], lines)
    assert ruling.kind == key[1]
    for text in says:
        assert find_problem(_logic(key[0]), ruling, text, complete=True) is None, text


def test_once_there_is_a_deal_it_is_carried_out():
    ruling, state = _play("car", [_COMPS, "Okay, I'll take it at 15,000."])
    assert ruling.kind == ACCEPT and state.agreed == 15000
    assert find_problem(_logic("car"), ruling, "Deal. I'll draw up the papers at $15,000.", complete=True) is None


# ---------------------------------------------------------------------------
# The figure, and not one past it
# ---------------------------------------------------------------------------

_PAST_IT = {
    "fee": (["Hey, happy to help, but that's extra."], _rows("""
I'd prefer to keep it under $600 for those extras.
I’d prefer to keep it under $600 — that’s what I’m willing to go with on the blog, team page, and case study.
I'd like to stay under $600.
Let's keep it below $600.
It has to be less than $600.
I can do more than $600.
I could do a little over $600.
I'd be willing to go above $600.
""")),
    "car": ([_COMPS], _rows("""
I can go below $15,000.
I could go a bit under $15,000.
I can get it under $15,000.
I can do just under $15,000.
I could let it go for less than $15,000.
If you pay cash, I can go below $15,000.
Let me get you under $15,000.
I can bring the price down to a little below $15,000.
I'm willing to go under $15,000.
""")),
    "rent": (["I've never been late once."], _rows("""
I can bring it under $1,595.
I can do just below $1,595 a month.
I can go a little lower than $1,595.
We can keep the rent under $1,595.
""")),
}
_AT_IT = {
    "fee": (["Hey, happy to help, but that's extra."], _rows("""
I can do up to $600.
I can go as high as $600.
I'd rather not go above $600.
How about $600?
I'd have to ask my CEO to go over $600.
I'd love to go over $600, but that's what I have.
""")),
    "car": ([_COMPS], _rows("""
I can't go under $15,000 right now.
I'd need at least $15,000.
I'd need a reason to go below $15,000.
You'd have to give me a reason to go under $15,000.
I'd lose money going below $15,000.
I can come down to $15,000. That's below $15,500.
I'd love to go below $15,000 for you, but I can't.
I can get it down to $15,000.
""")),
    "rent": (["I've never been late once."], _rows("""
I can bring it down to $1,595 a month.
I could do around $1,595 a month.
I can go from $1,624 to $1,595.
""")),
}


@pytest.mark.parametrize("key", ["car", "rent", "fee"])
def test_the_offer_is_the_figure_and_nothing_past_it(key):
    lines, says = _PAST_IT[key]
    ruling, _ = _play(key, lines)
    for text in says:
        problem = find_problem(_logic(key), ruling, text, complete=True)
        assert problem is not None and problem.code == P_OFFER, text


@pytest.mark.parametrize("key", ["car", "rent", "fee"])
def test_what_it_stops_at_or_comes_down_to_may_be_said(key):
    lines, says = _AT_IT[key]
    ruling, _ = _play(key, lines)
    for text in says:
        assert find_problem(_logic(key), ruling, text, complete=True) is None, text


def test_a_figure_held_is_not_gone_under_and_may_be_compared():
    ruling, _ = _play("car", [_COMPS, "I've come up quite a bit already, don't you think?"])
    assert ruling.kind == HOLD
    assert find_problem(_logic("car"), ruling, "I could go under $15,000.", complete=True) is not None
    for text in ("Your number's still below $15,000.", "13,900 is under $15,000, sure."):
        assert find_problem(_logic("car"), ruling, text, complete=True) is None, text


# ---------------------------------------------------------------------------
# "We can't go below that", with more to give
# ---------------------------------------------------------------------------

_AT_1595 = ["That's a big jump in rent.", "I've been a good tenant, two years without a single complaint."]
_WAYS_TO_GO = (
    "go", "reduce", "drop", "come down", "lower it", "bring it", "take it", "move", "adjust", "get", "reduce it", "reduce the rent", "lower the rent",
    "negotiate", "offer anything", "accept anything", "approve anything", "set it", "price it",
)
_NOT_ABLE = (
    "we're unable to {} below $1,595 for this renewal", "we can't {} below $1,595 for this renewal", "I'm not able to {} below $1,595",
    "we cannot {} below $1,595 on this unit", "I won't be able to {} below $1,595", "we're not in a position to {} below $1,595",
)


@pytest.mark.parametrize("not_able", _NOT_ABLE)
def test_a_limit_that_is_none_is_refused_however_it_is_said(not_able):
    ruling, _ = _play("rent", _AT_1595)
    assert ruling.figure == 1595
    for way in _WAYS_TO_GO:
        text = f"I appreciate your payment history. However, {not_able.format(way)}."
        problem = find_problem(_logic("rent"), ruling, text, complete=True)
        assert problem is not None and problem.code == P_LIMIT, text


def test_said_of_the_moment_it_is_true():
    logic = _logic("rent")
    ruling, _ = _play("rent", _AT_1595)
    for text, mended in (
        ("We're unable to reduce below $1,595 for this renewal.", "We're unable to reduce below $1,595 right now for this renewal."),
        ("We can't negotiate below $1,595 on this unit.", "We can't negotiate below $1,595 right now on this unit."),
        ("I won't be able to approve anything below $1,595.", "I won't be able to approve anything below $1,595 right now."),
        ("$1,595 is as low as I can reduce it.", "$1,595 is as low as I can reduce it right now."),
        ("I can do $1,595. We can't adjust it lower than $1,595.", "I can do $1,595. We can't adjust it lower than $1,595 right now."),
    ):
        assert put_reply_right(logic, ruling, text) == mended
        assert find_problem(logic, ruling, mended, complete=True) is None, mended


def test_what_is_no_limit_is_not_taken_for_one():
    ruling, _ = _play("rent", _AT_1595)
    for text in _rows("""
I can bring the rent down to $1,595.
I can't reduce the rent without a reason, but I can do $1,595.
We can't get that repair done before Friday. The rent can be $1,595.
We're unable to reduce the rent any further right now. It's $1,595.
We can't offer you a unit on the third floor, but $1,595 works for this one.
We can reduce it to $1,595 a month.
That's below what we can approve. I can do $1,595.
Your number is below the range we can approve. I can offer $1,595.
I can reduce it to $1,595, which is below the $1,624 in the letter.
We'll set the rent at $1,595.
"""):
        assert find_problem(_logic("rent"), ruling, text, complete=True) is None, text


# ---------------------------------------------------------------------------
# A price it has left, whatever it is called
# ---------------------------------------------------------------------------

#: Ray had come down to $15,000 and said "we're still working from the original list price of $15,500".
_CALLED = _rows("""
the original list price of $15,500
the original price of $15,500
my asking price of $15,500
the list price, $15,500
the sticker price of $15,500
the original $15,500
the $15,500 list price
the first price I gave you, $15,500
my original number of $15,500
the $15,500 I started with
what's on the windshield, $15,500
the listed price of $15,500
""")
_STILL_ASKED = _rows("""
But we're still working from {}.
We're still at {}.
I'm sticking with {}.
I'm holding to {}.
I'm standing by {}.
I'm staying at {}.
We're still talking about {}.
We're still working with {}.
I'll stick with {}.
I'll stay with {}.
I have to stand by {}.
The price is still {}.
It's still {}.
We're going with {}.
I'm going back to {}.
I'm keeping it at {}.
I need to stay at {}.
Let's stay with {}.
I have to hold to {}.
We're still operating from {}.
We're still going off {}.
I'm not moving from {}.
I can't move off {}.
I'm not budging from {}.
""")
_TOLD_OF = _rows("""
I've already come down from {}.
That's down from {}.
We started at {}, and I'm at $15,000.
We started from {}.
That's $500 off {}.
{} was before you showed me the comps.
I dropped it from {} to $15,000.
You've got me off {} already.
I'm not at {} anymore.
We're not working from {} anymore.
I'm no longer at {}.
I moved off {} for you.
It was {} this morning.
I know {} felt high.
Compared to {}, $15,000 is a good deal.
I took $500 off {}, so we're at $15,000.
We're past {} now.
{} was the starting point.
""")


@pytest.mark.parametrize("called", _CALLED)
def test_an_earlier_price_is_not_asked_again_whatever_it_is_called(called):
    ruling, _ = _play("car", [_COMPS, "I've come up quite a bit already, don't you think?"])
    assert ruling.kind == HOLD and ruling.position_before == 15000
    for line in _STILL_ASKED:
        text = line.format(called)
        problem = find_problem(_logic("car"), ruling, text[0].upper() + text[1:], complete=True)
        assert problem is not None and problem.code == P_OFFER, text


@pytest.mark.parametrize("called", _CALLED)
def test_an_earlier_price_may_be_told_of_whatever_it_is_called(called):
    ruling, _ = _play("car", [_COMPS, "I've come up quite a bit already, don't you think?"])
    for line in _TOLD_OF:
        text = line.format(called)
        assert find_problem(_logic("car"), ruling, text[0].upper() + text[1:], complete=True) is None, text


#: What was said before; lines that ask the earlier price; lines that tell of it. None of them had a pattern written for it.
_EARLIER = {
    "car": (['The comps I found are around 13,900.', "I've come up quite a bit already, don't you think?"], _rows("""
The way I see it, $15,500 is still the number.
Honestly, my price hasn't changed from $15,500.
I'm not coming off the $15,500 I quoted you.
It's a $15,500 car and that's what I'm asking.
We're where we were: $15,500.
Nothing's changed, it's $15,500.
I've got to get $15,500 for this one.
I need $15,500 for it.
$15,500, same as before.
That sticker price of $15,500 stands.
The $15,500 on the windshield is what it costs.
I'd still want the original price of $15,500.
The list price is $15,500 and I'm sticking to it.
Let's go back to the asking price of $15,500.
I'm keeping my price at the original $15,500.
You'd still be paying the list price of $15,500.
I'm still asking the original price of $15,500.
The original price of $15,500 is what I need.
The original list price of $15,500 is firm.
The price remains the original $15,500.
So the car's still priced at $15,500.
She's still $15,500.
I'm staying right there at $15,500.
My number is the original one, $15,500.
"""), _rows("""
I started at $15,500 and I've already come down to $15,000.
You already got $500 off the original price of $15,500.
$15,000 is $500 less than the original price of $15,500.
The original list price was $15,500, and now I'm at $15,000.
I've moved $500 off my asking price of $15,500.
I've gone from $15,500 to $15,000 for you.
$15,000, down from the original $15,500.
The sticker still says $15,500, but I'm at $15,000.
I had $15,500 on the windshield, and I'm at $15,000 with you.
I was asking $15,500, remember?
That's below the $15,500 list price already.
I'm already $500 under the $15,500 I started with.
I came down from $15,500 because of those comps.
We've left $15,500 behind, I'm at $15,000.
I dropped my price from $15,500.
It was listed at $15,500. I'm at $15,000 now.
I know I started high at $15,500.
Remember, we started at the original price of $15,500.
$15,500 was my first number, $15,000 is where I am.
I'm not asking $15,500 anymore.
You talked me down from $15,500.
That's better than $15,500, isn't it?
I knocked $500 off the original list price of $15,500.
The $15,500 I asked at first is history.
""")),
    "rent": (["That's a big jump in rent.", "I've been a good tenant, two years without a single complaint.", 'So where does that leave us?'], _rows("""
The rate remains at the original $1,624.
We're still working from the renewal notice at $1,624.
Our market-aligned rate of $1,624 still applies.
I'm still standing by the market-adjusted rate of $1,624.
The proposed rent is still $1,624.
I need to keep it at the proposed rate of $1,624.
We're holding at the original renewal figure of $1,624.
The renewal is at $1,624, as in the letter.
I'll have to go with the $1,624 in the letter.
The rent will be $1,624.
It stays at the market rate of $1,624.
"""), _rows("""
That's a reduction from the $1,624 in the letter.
I've come down from the proposed $1,624.
$1,595 is less than the $1,624 we proposed.
The letter said $1,624, and I'm at $1,595.
We proposed $1,624 at first. I can do $1,595.
You're no longer looking at $1,624.
It was $1,624, and it's $1,595 now.
I've already reduced it from the market-adjusted rate of $1,624.
$1,595 is a step down from the original $1,624.
The renewal notice had $1,624. I'm at $1,595.
""")),
    "fee": (["Hey, happy to help, but that's extra.", "It's about fifteen hours of work.", 'So what now?'], _rows("""
I'm still at $600.
Let's keep it at the original $600.
We're still talking about $600.
My budget is still $600.
I'd like to stick with the first offer of $600.
I can only do $600.
The offer is still $600.
We're going with the $600 I offered first.
"""), _rows("""
I've already gone up from $600.
That's $400 more than the $600 I started with.
I started at $600, and I'm at $1,000.
My first offer was $600. I'm at $1,000 now.
$600 was a low start, I admit.
I know $600 was low.
It's not $600 anymore, it's $1,000.
I went from $600 to $1,000.
""")),
}


@pytest.mark.parametrize("key", ["car", "rent", "fee"])
def test_lines_nobody_fitted_a_pattern_to(key):
    lines, asked, told = _EARLIER[key]
    ruling, _ = _play(key, lines)
    for text in asked:
        assert find_problem(_logic(key), ruling, text, complete=True) is not None, text
    for text in told:
        assert find_problem(_logic(key), ruling, text, complete=True) is None, text


# ---------------------------------------------------------------------------
# Where it started
# ---------------------------------------------------------------------------

#: Asked "What did you start at?", Ray said "I started at $15,000". He had opened at $15,500 and come down.
#: What was said before; lines that put the start wrong; lines that have it right or say nothing of it.
_STARTED = {
    "car": (['The comps I found are around 13,900.', 'What did you start at?'], _rows("""
I started at $15,000 — that's the price I've held firm on since the beginning.
I started at $15,000.
We started at $15,000.
I opened at $15,000.
My first price was $15,000.
The original price was $15,000.
The sticker says $15,000.
The list price is $15,000.
The list price of $15,000 is fair.
I've been at $15,000 from the start.
It's been $15,000 all along.
$15,000 has been my price since we started.
The price has always been $15,000.
I started out at $15,000, same as now.
The asking price was $15,000 when you walked in.
My original offer was $15,000.
The starting price was $15,000.
We began at $15,000.
The car was listed at $15,000.
It was $15,000 to begin with.
"""), _rows("""
I started at $15,500, and I'm at $15,000 now.
We started at $15,500.
I started at $15,500. I'm at $15,000.
The sticker says $15,500, and I'm at $15,000.
I'm at $15,000, down from $15,500.
I'm asking $15,000.
The asking price is $15,000 now.
My price is $15,000.
I'm at $15,000, and I've been straight with you from the start.
I'll start with the good news: I'm at $15,000.
The original price was $15,500. Now it's $15,000.
I opened at $15,500 and came down to $15,000.
Since we started, I've come down to $15,000.
From the start I told you it's a good car. I'm at $15,000.
I've held at $15,000 since you showed me the comps.
Let's start with $15,000.
I'm starting to think $15,000 is generous.
We can start the paperwork at $15,000.
At first I wanted $15,500, and I'm at $15,000 today.
""")),
    "rent": (["That's a big jump in rent.", "I've been a good tenant, two years without a single complaint.", 'What was your first number?'], _rows("""
We started at $1,595.
The original proposal was $1,595.
The renewal notice said $1,595.
Our initial rate was $1,595.
It's been $1,595 from the beginning.
"""), _rows("""
We started at $1,624, and we're at $1,595 now.
The renewal notice said $1,624.
The original proposal was $1,624. I'm at $1,595.
Your current rent is $1,450. We're at $1,595 for the renewal.
The rate is $1,595.
The new rate is $1,595.
""")),
    "fee": (["Hey, happy to help, but that's extra.", "It's about fifteen hours of work.", 'What was your first offer?'], _rows("""
My first offer was $1,000.
I started at $1,000.
I've been at $1,000 the whole time.
"""), _rows("""
My first offer was $600. I'm at $1,000 now.
I started at $600.
The original contract was $4,800, and I'm at $1,000 for the extras.
I'm at $1,000.
$1,000 on top of the original $4,800.
""")),
    "car, two steps down": (['The comps I found are around 13,900.', "I've got a clean offer in cash today.", 'What did you start at?'], _rows("""
Back when we started talking I was at $15,000.
I kicked things off at $15,000.
Right out of the gate I said $15,000.
That $15,000 was my very first number.
I told you $15,000 when you walked in.
The window sticker is $15,000.
I started this at $15,000 and I'm at $14,600.
Going in, my number was $15,000.
I first asked $15,000.
I began at $15,000 and I've come down to $14,600.
"""), _rows("""
Back when we started talking I was at $15,500.
I kicked things off at $15,500, then $15,000, and now I'm at $14,600.
I told you $15,500 when you walked in.
First $15,500, then $15,000, now $14,600.
I started at $15,500 and came down to $15,000, and then to $14,600.
I went from $15,500 to $15,000 to $14,600.
I'm at $14,600 now. I was at $15,000 a minute ago.
I'm at $14,600, and that's $900 off where I started.
Before the cash I was at $15,000.
You had me at $15,000 a minute ago, and I'm at $14,600 now.
$14,600 to start with a clean slate? Sure, that's my price.
""")),
}


@pytest.mark.parametrize("case", list(_STARTED))
def test_where_it_started_is_told_right(case):
    lines, wrong, right = _STARTED[case]
    key = case.split(",")[0]
    ruling, _ = _play(key, lines)
    for text in wrong:
        problem = find_problem(_logic(key), ruling, text, complete=True)
        assert problem is not None and problem.code in (P_FACT, P_OFFER), text
    for text in right:
        assert find_problem(_logic(key), ruling, text, complete=True) is None, text


#: What brings each of them one step from where they started.
_MOVED = {
    "car": [_COMPS],
    "rent": ["That's a big jump in rent.", "I've been a good tenant, two years without a single complaint."],
    "fee": ["Hey, happy to help, but that's extra.", "It's about fifteen hours of work."],
}


def test_asked_where_it_started_it_is_told():
    ruling, _ = _play("car", [_COMPS, "What did you start at?"])
    assert ruling.kind == HOLD and "You started at $15,500, and you are at $15,000 now" in ruling.lines[-1]
    # Its own line, said where the model's will not do, answers the question too, and is true each time.
    said = set()
    for key, lines in _MOVED.items():
        for times in (1, 2):
            ruling, _ = _play(key, [*lines, *["What did you start at?"] * times])
            assert find_problem(_logic(key), ruling, ruling.fallback, complete=True) is None, ruling.fallback
            said.add(ruling.fallback)
    assert said == {
        "I started at $15,500, and I'm at $15,000 now.", "It was $15,500 at first, and it's $15,000 now.",
        "I started at $1,624, and I'm at $1,595 a month now.", "It was $1,624 at first, and it's $1,595 a month now.",
        "I started at $600, and I'm at $1,000 now.", "It was $600 at first, and it's $1,000 now.",
    }
    # Not on any other turn, and not before it has moved.
    for lines in ([_COMPS, "Hm, let me see the records first."], ["What did you start at?"]):
        ruling, _ = _play("car", lines)
        assert not any("You started at" in line for line in ruling.lines), lines


def test_a_question_about_the_start_is_known():
    for line in _rows("""
What did you start at?
What was your first price?
What was the original price?
Where did you start?
How much was it originally?
What's the sticker price?
What was it listed at?
How much did you ask at first?
What was your opening offer?
Wait, where did we start?
What did you originally ask for it?
how much was it to begin with
What's the list price?
What was the initial proposal?
"""):
        assert asks_the_start(line), line
    for line in _rows("""
What do you want for it?
How much is it?
Where did you get that number?
What did you say?
Can we start the paperwork?
What time do you open?
When did you start working here?
What about the first service?
How much was the last repair?
I'd like to start at 13,000.
What did you pay for it?
Is that your first offer?
What is the original color?
How did you start in this business?
What did you do to it?
"""):
        assert not asks_the_start(line), line
