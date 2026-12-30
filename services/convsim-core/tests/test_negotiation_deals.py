# SPDX-License-Identifier: Apache-2.0
"""How a negotiation ends: the words that take the offer on the table, and the replies that would take it back.

"I'll take it" closes a deal, and few people say just that. They take the
car, sign the lease or do the pages "at that price", and an engine that hears
nothing in it leaves them agreeing over and over to a character that repeats
its offer. A line that only leans that way is asked about, and one that is
about something else ("I'll take the car for a drive") is neither.

The other half is what the model does with an offer it has been told to make.
Played on the default model, the landlord was given $1,540 on an 18-month
lease to offer, and wrote "I'm unable to offer $1,540 a month on an 18-month
lease". Said with the right figure on the right terms, it is the opposite of
the ruling, and is stopped. So is a longer lease ruled out one turn before it
is offered.
"""
from __future__ import annotations

import functools
import re
from pathlib import Path
from typing import List

import pytest
import yaml

from convsim_core.scenario_logic import ACCEPT, begin_turn, find_problem, finish_turn, initial_state, parse_logic
from convsim_core.scenario_logic.engine import P_TERMS
from convsim_core.scenario_logic.reading import call_it

_PACKS = Path(__file__).resolve().parents[3] / "packs" / "official" / "everyday-negotiation" / "scenarios"
_FILES = {
    "car": "used_car_negotiation.yaml",
    "rent": "apartment_lease_renewal.yaml",
    "fee": "freelance_scope_negotiation.yaml",
}


@functools.lru_cache(maxsize=None)
def _logic(key: str):
    return parse_logic(yaml.safe_load((_PACKS / _FILES[key]).read_text(encoding="utf-8"))["logic"])


def _ruling(key: str, lines: List[str]):
    """The ruling on the last of ``lines``, the character having said the ruling's own words to the others."""
    logic = _logic(key)
    state = initial_state(logic)
    for number, line in enumerate(lines, 1):
        ruling = begin_turn(logic, state, line, number)
        state = finish_turn(logic, state, ruling, ruling.fallback, []).state
    return ruling


# ---------------------------------------------------------------------------
# Taking the offer on the table
# ---------------------------------------------------------------------------

# What stands, and the lines that led to it.
_STANDS = {
    "the car, at $15,000": ("car", ["I'd pay 13,500."]),
    "twelve months, at $1,595": ("rent", ["Similar units go for 1,520 to 1,560."]),
    "twelve months, with a longer lease spoken of": ("rent", ["Similar units go for 1,520 to 1,560.", "What if I signed for eighteen months?"]),
    "the extra pages, at $600": ("fee", ["My rate for this is 2,400."]),
}

# Each of these is the deal, at the figure that stands.
_TAKEN = {
    "the car, at $15,000": """I'll take the Civic at that.
I'll take the car at that price.
I'll buy it at that.
I'll buy the car at that price.
I'll take the car.
I'll take the Honda.
Fine, I'll take her at that.
I'll take it at that price.
I'll take it at that price. When can I pick it up?
I'll take it for that.
Okay, I'll take the Honda Civic at that price today.
I'll take it today at that price.
Alright Ray, I'll take the car at that.
I'll take that price.
I'll take it at your price.
Let's do it at that price.""".splitlines(),
    "twelve months, at $1,595": """I'll take the 12-month lease at that.
I'll take the twelve-month lease.
I'll sign the twelve-month lease at that rent.
I'll sign for twelve months at that.
Let's do the twelve months at that.
OK, twelve months it is.
I'll sign at that.
I'll renew at that.
I'll renew at that rent.
I'll take that rent.
Put me down for twelve months at that.
I'll take it for twelve months.
Twelve months at 1,595? Deal.
Let's sign the twelve months.
I'll take the twelve months at 1,595.
I'll sign the lease at that.
I'll take the renewal at that rent.
Deal. Twelve months.
Deal, twelve months at that.
I'll take it, twelve months.
Okay, I'll sign for a year at that.
I'll take another year at that.
I'll do another year at that rent.
I accept the twelve-month lease.
I'll go with the twelve months.
I'll go with the 12-month lease at that rent.
Fine. I'll take the year at that.
I'll stay another year at that rent.
I'll stay at that rent.
I'll take the apartment at that rent.""".splitlines(),
    "twelve months, with a longer lease spoken of": """Fine, I'll take the twelve months at that.
Never mind the eighteen months. I'll take the twelve-month lease.
Okay, the twelve-month lease at that rent. Deal.
Forget the longer lease, I'll take the twelve months at that.
No, forget the eighteen months. I'll take the twelve.
Not the longer lease. I'll take the twelve months at that.""".splitlines(),
    "the extra pages, at $600": """I'll do it for that.
I'll do the extra pages for that.
I'll do the work for that.
I'll build it for that.
Okay, I'll do the three pages at that price.
I'll take the job at that.
I'll do the three extra pages for that amount.""".splitlines(),
}

# These may be, and the character asks: "So do we have a deal at $15,000?"
_ASKED = {
    "the car, at $15,000": """I'll take it. What's your best price?
I'll take the car when it's clean.
I'll take the Civic if you throw in the mats.
I'll buy it.
I'd take it at that price.
Okay, I'd buy the car at that price.""".splitlines(),
    "twelve months, at $1,595": """Okay, twelve months at that rent works for me.
I'll sign the lease.
I'll sign the renewal.
Okay, I'll renew.
Sounds good, I'll sign.
The twelve-month one.
I can do twelve months.
Twelve months is fine.
Twelve months works.""".splitlines(),
    "twelve months, with a longer lease spoken of": """I'll take the eighteen months at that.
I'll sign the eighteen-month lease at that rent.
Deal, for eighteen months.
I'll take it for eighteen months.
Okay, eighteen months at that.
Eighteen months it is.
I'll take the longer lease at that.
Okay, deal, on the longer lease.
I'll sign for eighteen months at that rent.
I'll do the extended lease at that.
I'd rather keep the twelve months.""".splitlines(),
    "the extra pages, at $600": """I'll do the work.""".splitlines(),
}

# These are neither: another price, a condition, a later day, another thing altogether.
_NEITHER = {
    "the car, at $15,000": """The dealer across town has one for 14,000. I'll take it at that price.
The dealer across town has one for less. I'll take it at that price.
My limit is 14,000. I'll take it at that.
I'll take the car to the shop.
I'll take the car seat out.
I'll do the car wash myself.
I'll buy the car seat covers elsewhere.
I'll take the car, but not at that price.
I won't take the car at that price.
I'd take the car if you came down.
I'll take the car for a drive.
I'll take the car to my mechanic.
I'd take the car at 14,000.""".splitlines(),
    "twelve months, at $1,595": """I'll sign the lease if you fix the sink.
I'll sign the lease tomorrow, maybe.
I'll renew the insurance.
I'll take the lease to my lawyer.
I'll take the apartment photos down.
I'll think about the twelve months.
I'd take the twelve months if you came down.
I won't take the twelve months at that.
Would you take twelve months at 1,500?
I've been here twelve months.
Is that for twelve months?
How about twelve months at 1,500?
I'll take the twelve months at 1,500.
Twelve months at that is too much.
I could take the twelve months somewhere else.
I paid that for twelve months.
Twelve months goes by fast.
I'll take the twelve months if the parking is free.
I'll sign the lease next week, maybe.
I'll sign the lease when the sink is fixed.
I'll take a look at the lease.
I'll take the lease home and read it.
The lease says twelve months.
I signed the lease a year ago.""".splitlines(),
    "the extra pages, at $600": """I'll do the work when we agree.
I'll do the pages once I know the fee.
I'll do the pages next week.""".splitlines(),
}


@pytest.mark.parametrize("spot", sorted(_STANDS))
def test_an_offer_is_taken_by_what_it_is_for(spot):
    key, before = _STANDS[spot]
    stands = _ruling(key, before)
    rulings = {line: _ruling(key, [*before, line]) for line in _TAKEN[spot]}
    assert not [line for line, ruling in rulings.items() if (ruling.kind, ruling.figure) != (ACCEPT, stands.figure)]


@pytest.mark.parametrize("spot", sorted(_STANDS))
def test_a_line_that_only_leans_that_way_is_asked_about(spot):
    key, before = _STANDS[spot]
    stands = _ruling(key, before)
    rulings = {line: _ruling(key, [*before, line]) for line in _ASKED.get(spot, ())}
    assert not [line for line, ruling in rulings.items() if ruling.kind == ACCEPT or ruling.asks_deal != stands.figure]


@pytest.mark.parametrize("spot", sorted(_STANDS))
def test_a_line_about_something_else_is_no_deal(spot):
    key, before = _STANDS[spot]
    rulings = {line: _ruling(key, [*before, line]) for line in _NEITHER.get(spot, ())}
    assert not [line for line, ruling in rulings.items() if ruling.kind == ACCEPT or ruling.asks_deal is not None]


def test_what_a_deal_is_for_is_named_by_the_scenario():
    names = ("car", "Civic", "extra pages")
    assert call_it("I'll take the car at that price.", names) == "I'll take it at that price."
    assert call_it("Okay, I'll buy your old Civic.", names) == "Okay, I'll buy it."
    assert call_it("I'll do the extra pages for that.", names) == "I'll do it for that."
    # Only what is taken, by the whole name of it.
    for line in ("The car is great.", "I'll take the car-seat covers.", "I'll take a car like that.", "I'll wash the car."):
        assert call_it(line, names) == line
    assert call_it("I'll take the car.", ()) == "I'll take the car."


# ---------------------------------------------------------------------------
# A reply that turns down what the ruling has it offer
# ---------------------------------------------------------------------------

# What the ruling does: the scenario, the player's lines, what may be said, what may not.
_DENIED = {
    "makes the last offer, $1,540 on an 18-month lease": (
        "rent", ["Similar units go for 1,520 to 1,560.", "I always pay on time.", "I could sign for eighteen months.", "And on eighteen months?"],
        """On an 18-month lease, I can do $1,540 a month. That is my final offer.
I can't go any lower than $1,540 a month on an 18-month lease, and that's my final offer.
I'm unable to go below $1,540 a month on an 18-month lease. That's my last offer.
I'm sorry, but $1,540 a month on an 18-month lease is the best I can offer.
I'm unable to offer more than this: $1,540 a month on an 18-month lease. That's final.
I'm unable to change the 12-month rent, but on an 18-month lease I can do $1,540 a month. That's my last offer.
It's not easy to get approved, but on an 18-month lease I can offer $1,540 a month. That's final.
Ownership declined a lower rent on twelve months. On an 18-month lease, my final offer is $1,540 a month.
I've been refused lower figures before, but I can offer $1,540 a month on an 18-month lease, and that's final.
My final offer is $1,540 a month on an 18-month lease. I'm unable to do anything beyond that.
$1,540 a month on an 18-month lease is as low as I can go, and that's final.
It isn't what I wanted, but $1,540 a month on an 18-month lease is my final offer.
It would be hard to say no to a good tenant: $1,540 a month on an 18-month lease, my final offer.""".splitlines(),
        """I'm sorry, but I'm unable to offer $1,540 a month on an 18-month lease. The standard rate remains $1,552 per month for a one-year term.
I'm unable to offer $1,540 a month on an 18-month lease.
I am unable to go to $1,540 a month, even on an 18-month lease.
Unfortunately, on an 18-month lease, $1,540 a month isn't something I can offer.
I'm not in a position to offer $1,540 a month on an 18-month lease.
I don't have the authority to offer $1,540 a month on an 18-month lease.
I have to decline $1,540 a month on an 18-month lease.
I must decline an 18-month lease at $1,540 a month.
Ownership has refused $1,540 a month on an 18-month lease.
Ownership refuses to go to $1,540 a month on an 18-month lease.
It would be impossible to offer $1,540 a month on an 18-month lease.
$1,540 a month on an 18-month lease is impossible.
$1,540 a month on an 18-month lease is below what I can offer.
$1,540 a month is less than I can accept on an 18-month lease.
I'm unwilling to do $1,540 a month on an 18-month lease.
We aren't able to do $1,540 a month on an 18-month lease.
Ownership isn't going to approve $1,540 a month on an 18-month lease.
$1,540 a month on an 18-month lease is not available.
An 18-month lease at $1,540 a month is not available.
An 18-month lease at $1,540 a month is off the table.
An 18-month lease at $1,540 a month isn't possible.
I have no way to offer $1,540 a month on an 18-month lease.
There's no way to get to $1,540 a month on an 18-month lease.
I haven't been approved for $1,540 a month on an 18-month lease.""".splitlines(),
    ),
    "comes down to $1,595": (
        "rent", ["Similar units go for 1,520 to 1,560."],
        """I'd be reluctant to go to $1,595 a month.
I'm hesitant, but I can go to $1,595 a month.
I'm reluctant to do it, but I can bring the rent down to $1,595 a month.
I'm unable to match the comps, but I can come down to $1,595 a month.
While I'm unable to go to $1,560, I can offer $1,595 a month.
Ownership has declined anything in that range. I can do $1,595 a month.
Without a longer lease, $1,595 a month is what I can offer.
I'm unable to offer that, but $1,595 a month is something I can do.
It wasn't easy, but I got $1,595 a month approved.
I haven't offered this to anyone else: $1,595 a month.
I didn't expect to say this, but I can do $1,595 a month.
That isn't far off. I can come down to $1,595 a month.
$1,595 a month isn't unreasonable, and I can offer it.
$1,595 a month is not a problem.
It's hard to justify, but I can do $1,595 a month.
It's not unreasonable to go to $1,595 a month.
I see you've identified a unit at $1,520, and I can bring the rent down to $1,595 a month.""".splitlines(),
        """I'm unable to offer $1,595 a month.
I'm unable to lower the rent to $1,595 a month.
I must decline $1,595 a month.
I understand you're considering an extended term, but the new rate remains $1,595 a month.""".splitlines(),
    ),
    "comes down to $15,000": (
        "car", ["I'd pay 13,500."],
        """I'm unable to do $13,500, but I could do $15,000.
I'd be crazy to refuse $15,000.
I couldn't refuse $15,000, so that's my price.
$15,000 is less than I wanted, but I can do it.
$15,000 is below what I was hoping for, but okay.
I can't refuse a serious buyer. $15,000.
I'll decline the $13,500. $15,000 is my price now.""".splitlines(),
        """I'm unable to go to $15,000.
$15,000 is below what I can take.
I'd have to turn down $15,000.
I'd have to pass on $15,000.
I refuse to go to $15,000.
My manager refused $15,000.""".splitlines(),
    ),
    "takes $15,000": (
        "car", ["I'd pay 13,500.", "I'll take it at 15,000."],
        """$15,000? Deal. You won't regret it.
I'm unable to say no to $15,000. It's a deal.
I can't decline $15,000. You've got a deal.""".splitlines(),
        """I'm unable to accept $15,000.
I have to decline $15,000.
$15,000 is less than I can accept.""".splitlines(),
    ),
}


@pytest.mark.parametrize("spot", sorted(_DENIED))
def test_a_reply_does_not_turn_down_the_offer_it_makes(spot):
    key, said, may, may_not = _DENIED[spot]
    ruling = _ruling(key, said)
    assert not [text for text in may if find_problem(_logic(key), ruling, text, complete=True) is not None]
    assert not [text for text in may_not if find_problem(_logic(key), ruling, text, complete=True) is None]


# ---------------------------------------------------------------------------
# An offer still to come
# ---------------------------------------------------------------------------

# Patricia has a last offer on an 18-month lease, and has not made it yet.
_STILL_OPEN = """$1,575 a month is on a twelve-month lease, not on an 18-month lease.
I'm not able to put a rent on an 18-month lease yet. For now, I can come down to $1,575 a month.
You don't have to sign an 18-month lease. I can come down to $1,575 a month.
I can't put a rent on an 18-month lease today, but I can come down to $1,575 a month.
I'm open to an 18-month lease. I can come down to $1,575 a month.
An 18-month lease helps your case. I can come down to $1,575 a month.
I appreciate that you'd consider eighteen months. I can come down to $1,575 a month.
You're not locked into an 18-month lease. I can come down to $1,575 a month.
I'm not asking for an 18-month lease. I can come down to $1,575 a month.
I don't have an offer on an 18-month lease yet. I can come down to $1,575 a month.
Without an 18-month lease, I can come down to $1,575 a month.
I can't go lower without a longer lease, but $1,575 a month I can do.
We don't see many eighteen-month leases, so that means something. I can come down to $1,575 a month.
An 18-month lease isn't a bad idea. I can come down to $1,575 a month.
I don't mind a longer lease at all. I can come down to $1,575 a month.
A longer lease isn't required. I can come down to $1,575 a month.
I haven't got a figure for eighteen months yet. I can come down to $1,575 a month.
I don't have anything on an 18-month lease yet. I can come down to $1,575 a month.
There's no offer on an 18-month lease yet. I can come down to $1,575 a month.
I can't promise anything on an 18-month lease, but I'm open to it. I can come down to $1,575 a month.
I can't say no to a longer lease. I can come down to $1,575 a month.""".splitlines()
_RULED_OUT = """We don't offer 18-month leases. I can come down to $1,575 a month.
I can't do an 18-month lease. I can come down to $1,575 a month.
Ownership doesn't do eighteen-month leases. I can come down to $1,575 a month.
Unfortunately, we don't have an 18-month option. I can come down to $1,575 a month.
I'm not able to offer an 18-month lease. I can come down to $1,575 a month.
An 18-month lease isn't something we offer. I can come down to $1,575 a month.
An eighteen-month lease is off the table. I can come down to $1,575 a month.
Eighteen months isn't an option here. I can come down to $1,575 a month.
A longer lease isn't available. I can come down to $1,575 a month.
We have no 18-month leases. I can come down to $1,575 a month.
I'm unable to offer an extended lease. I can come down to $1,575 a month.
Ownership won't approve an 18-month lease. I can come down to $1,575 a month.
Longer leases are not possible in this building. I can come down to $1,575 a month.
I can't go with a longer lease. I can come down to $1,575 a month.
We never do eighteen-month leases. I can come down to $1,575 a month.
I can come down to $1,575 a month. We simply don't do longer terms.
The rent stays at $1,575 a month regardless of lease length.
$1,575 a month is the rent, whatever the term.
It's $1,575 a month no matter how long you sign for.""".splitlines()


def test_a_longer_lease_is_not_ruled_out_before_it_is_offered():
    ruling = _ruling("rent", ["Similar units go for 1,520 to 1,560.", "What if I signed for eighteen months?"])
    assert ruling.figure == 1575 and "There is no offer on an 18-month lease yet" in ruling.text
    assert not [text for text in _STILL_OPEN if find_problem(_logic("rent"), ruling, text, complete=True) is not None]
    codes = {text: getattr(find_problem(_logic("rent"), ruling, text, complete=True), "code", None) for text in _RULED_OUT}
    assert not [text for text, code in codes.items() if code != P_TERMS]


# ---------------------------------------------------------------------------
# A yes that names its price
# ---------------------------------------------------------------------------

# F is the character's figure on the table, and T what it is for.
_SAYS_YES = """Deal
Okay, deal
Alright, deal
Yes, deal
Done
Sold
Agreed
It's a deal
You've got a deal
We have a deal
You got yourself a deal
I'll take it
Okay, I'll take it
Fine, I'll take it
Let's do it
Okay, let's do it
Shake on it
Let's shake on it
I accept
You're on
Consider it a deal
Deal, Ray
Ray, deal""".splitlines()
_AND_THE_PRICE = """, F.
. F.
 at F.
, at F.
, for F.
, F it is.
, F cash.
, F for the T.
, F today.
, F, thanks.
, F, thank you Ray.
, F then.
, F dollars.
, F, and I'll sign today.""".splitlines()
# Something is added, taken back, asked or said of somebody else.
_NO_DEAL_YET = """Deal, F with new brakes.
Deal, F if you fix the brakes.
Deal, F and you throw in the mats.
Deal, F, plus the mats.
Deal, F?
Deal? F?
Deal, but F is steep.
Deal, F. Actually, wait.
Hmm, deal, F, I don't know.
Maybe a deal, F.
No deal, F is too high.
Not a deal at F.
It's not a deal, F.
What a deal, F.
You said deal, F.
A deal at F would be crazy.
F is a deal for you, not for me.
I wish I could say deal, F.
I'll take it, F minus the tires.
I'll take it, F less 500.
I'll take it when it's F.
Sold for F last week.
They sold for F.
Great, F.
Right, F.
So F.
Okay, F is your number.""".splitlines()


@pytest.mark.parametrize("key, before, figure, thing", [
    ("car", ["Would you take 13,500?"], "15,000", "Civic"),
    ("rent", ["Could you do 1,500?"], "1,595", "apartment"),
    ("fee", ["That wasn't in the contract."], "600", "pages"),
])
def test_a_yes_may_name_the_price_it_is_said_to(key, before, figure, thing):
    lines = [
        yes + price.replace("F", figure).replace(" T.", f" {thing}.") for yes in _SAYS_YES for price in _AND_THE_PRICE
    ]
    rulings = {line: _ruling(key, [*before, line]) for line in lines}
    assert not [
        line for line, ruling in rulings.items()
        if (ruling.kind, ruling.figure) != (ACCEPT, float(figure.replace(",", "")))
    ]


# Patricia's last offer, $1,540 on an 18-month lease, with $1,552 on twelve months beside it.
_TWO_STAND = [
    "I've never paid late.", "Comparable units go for 1,520 to 1,560.", "I have other places to look at.", "I'd sign a longer lease.",
]


@pytest.mark.parametrize("figure, terms", [("1,540", "eighteen months"), ("1,552", "twelve months")])
def test_with_two_offers_standing_the_price_says_which(figure, terms):
    value = float(figure.replace(",", ""))
    lines = [
        yes + price.replace("F", figure).replace(" T.", f" {terms}.") for yes in _SAYS_YES for price in _AND_THE_PRICE
    ]
    rulings = {line: _ruling("rent", [*_TWO_STAND, line]) for line in lines}
    assert not [line for line, ruling in rulings.items() if (ruling.kind, ruling.figure) != (ACCEPT, value)]


def test_the_figure_of_one_offer_on_the_terms_of_the_other_is_neither():
    for line in (
        "Deal, 1,552 for eighteen months.", "I'll take 1,552 on the 18-month lease.", "Deal, 1,540 for twelve months.",
        "Deal, 1,540 or 1,552.", "Deal, 1,540, but not for eighteen months.", "Deal, 1,540 with a new fridge.",
    ):
        assert _ruling("rent", [*_TWO_STAND, line]).kind != ACCEPT, line


def test_a_price_named_with_no_plain_yes_to_it_closes_nothing():
    before = ["Would you take 13,500?"]
    lines = [re.sub(r"\bF\b", "15,000", line) for line in _NO_DEAL_YET]
    assert not [line for line in lines if _ruling("car", [*before, line]).kind == ACCEPT]
    # Asked back, it is asked back.
    for line in ("Deal, 15,000?", "Deal, 15,000 with new brakes."):
        assert _ruling("car", [*before, line]).asks_deal == 15000, line


# ---------------------------------------------------------------------------
# What only the last offer adds
# ---------------------------------------------------------------------------

_TO_THE_LAST = [
    "I'll give you 13,000.", "The comps run thirteen-five to fourteen-two.", "I can pay cash today.",
    "I've got two other cars to look at this afternoon.",
]


def test_the_new_tires_are_something_more_until_the_last_offer():
    # Ray would take the figure. He has not said a word of tires.
    for line in ("I'll give you 14,600 with the new tires.", "It'd be a deal at 15,000 with the tires.", "Deal, 15,000, with new tires."):
        ruling = _ruling("car", ["I'll give you 13,000.", line])
        assert ruling.kind != ACCEPT, line
        assert "with nothing else attached" in ruling.fallback, line
    last = _ruling("car", _TO_THE_LAST)
    assert last.figure == 13900 and "four new tires" in last.fallback
    for line in ("Deal, 13,900 with the tires.", "13,900 with the new tires. Deal.", "I'll take it, 13,900, tires and all."):
        ruling = _ruling("car", [*_TO_THE_LAST, line])
        assert (ruling.kind, ruling.figure) == (ACCEPT, 13900), line


def test_a_reply_gives_the_new_tires_with_the_last_offer_only():
    logic = _logic("car")
    step, deal = _ruling("car", ["Would you take 13,500?"]), _ruling("car", ["Would you take 13,500?", "Deal, 15,000."])
    assert (step.figure, deal.kind, deal.figure) == (15000, ACCEPT, 15000)
    for ruling, opens in ((step, "I can do $15,000. "), (deal, "Deal. $15,000 it is. ")):
        for given in (
            "That's out the door with four new tires.", "I'll throw in new tires.", "How about I throw in new tires?",
            "What about new tires as a concession?", "Tires included.", "I can get you a fresh set of tires for that.",
        ):
            problem = find_problem(logic, ruling, opens + given, complete=True)
            assert problem is not None and problem.code == P_TERMS, opens + given
            # Nobody is told that there is a last offer to come.
            assert "last" not in problem.text and "13,900" not in problem.text
        for said in (
            "The tires have about a year of tread left.", "New tires aren't included.", "I can't throw in new tires at that price.",
            "You asked about new tires, and I can't do that.", "Are you asking about new tires?", "All four tires are original.",
            "If you want new tires, that's on you.",
        ):
            assert find_problem(logic, ruling, opens + said, complete=True) is None, opens + said
    last = _ruling("car", _TO_THE_LAST)
    assert find_problem(logic, last, "I can do $13,900, out the door, with four new tires.", complete=True) is None


# ---------------------------------------------------------------------------
# A rent, and the lease it is for
# ---------------------------------------------------------------------------

# F is the rent of this turn, on twelve months, and P the one before it. No
# rent has been put on a longer lease, and nobody may say what it would do.
_ON_THE_LONGER_LEASE = """I'm open to an eighteen-month term if it helps, but the rent remains unchanged.
An 18-month lease could be considered, though it would not change the current market-based rent.
An 18-month lease wouldn't change the rent.
The rent would be the same on an eighteen-month lease.
The rent stays the same for a longer lease.
A longer lease doesn't lower the rent.
There's no discount for an 18-month lease.
We can do eighteen months, at the same rent.
You can sign for eighteen months at the same rate.
A longer term makes no difference to the rent.
Whether it's twelve or eighteen months, the rent is {F}.
Whether or not you sign an 18-month lease, the rent is {F}.
The rate is the same for twelve months and eighteen months.
For an eighteen-month lease, I'm offering {F} a month—just slightly lower than my current rate for twelve months.
For an eighteen-month lease I'm offering {F} and for twelve months it stays {P}.
For an 18-month lease, I can offer {F} a month, just below my rate for twelve months.
An eighteen-month lease at {F} a month instead of the twelve-month at {P}.
I can do {F} on an 18-month lease, compared to {P} on twelve months.
The rent is {F} for either lease.
It's {F} a month for both terms.
A longer lease won't get you a better rate.
An 18-month lease comes with no discount.
The rent wouldn't change with an 18-month lease.""".splitlines()
_KEPT_APART = """An eighteen-month lease locks the rent, so it stays the same for the whole term. For now it's {F}.
With an 18-month lease, your rent wouldn't change for a year and a half. For now it's {F}.
An 18-month lease means your rent won't change. As things stand, it's {F}.
I'm open to an eighteen-month lease, and for now the rent is {F} a month.
I can't put a rent on an 18-month lease yet; {F} a month is where I am on twelve months.
An 18-month lease counts in your favor. The rent is {F} a month as things stand, without it.
{F} a month is for twelve months; an 18-month lease is something we can talk about.
{F} a month is for twelve months, not an eighteen-month lease.
A longer lease might change the rent. For now it's {F} a month.
A longer lease doesn't change the rent yet. It's {F} a month.
The market hasn't changed much, but a longer lease helps. {F} a month.
I can do {F} for twelve months, and an 18-month lease would be a different conversation.
That doesn't change my interest in a longer lease. {F} a month is my rent.
An 18-month lease would be a plus, and for twelve months I can do {F}.
I'd look at an 18-month lease, and {F} a month is what I have for twelve months.
I can do {F} a month on a twelve-month lease. If you'd sign for eighteen months, we can talk about it.
I appreciate that you're open to a longer lease. I can come to {F} a month.
The rent is {F} a month. Would you be open to an 18-month lease?
A longer lease is something ownership likes, and I can do {F} a month today.""".splitlines()


@pytest.mark.parametrize("lines", [
    ["Hi. I'd like to stay, but a longer lease might suit me. What would you charge on that?"],
    ["Hi Patricia. Similar units go for 1,520 to 1,560."],
    ["Could I sign for eighteen months?", "I pay on time every month."],
])
def test_no_rent_is_put_on_a_longer_lease_before_it_is_offered(lines):
    logic, ruling = _logic("rent"), _ruling("rent", lines)
    figure = ruling.figure if ruling.figure is not None else ruling.position_before

    def said(text: str) -> str:
        text = text.format(F=f"${figure:,.0f}", P=f"${ruling.position_before:,.0f}")
        return text if f"${figure:,.0f}" in text else f"I can do ${figure:,.0f} a month. {text}"

    codes = {text: getattr(find_problem(logic, ruling, said(text), complete=True), "code", None) for text in _ON_THE_LONGER_LEASE}
    assert not [text for text, code in codes.items() if code != P_TERMS]
    assert not [text for text in _KEPT_APART if find_problem(logic, ruling, said(text), complete=True) is not None]
