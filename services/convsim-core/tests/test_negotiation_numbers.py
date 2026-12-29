# SPDX-License-Identifier: Apache-2.0
"""Which numbers in a negotiation are prices, and that a price is one however it is written.

A buyer who asks "can we meet at 10 tomorrow?" has not offered $10,000 for the
car, and "my number is 555-4321" is no bid. Taken for one, it is a lowball the
player never made, and the character takes offence at it.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import begin_turn, find_problem, initial_state, parse_logic

_SCENARIOS = Path(__file__).resolve().parents[3] / "packs/official/everyday-negotiation/scenarios"


def _logic(scenario_id: str):
    path = _SCENARIOS / f"{scenario_id}.yaml"
    return parse_logic(yaml.safe_load(path.read_text(encoding="utf-8"))["logic"])


_LOGIC = {
    "car": _logic("used_car_negotiation"),
    "rent": _logic("apartment_lease_renewal"),
    "fee": _logic("freelance_scope_negotiation"),
}


def _ruling(talk: str, line: str):
    return begin_turn(_LOGIC[talk], initial_state(_LOGIC[talk]), line, 1)


#: Lines about when, or whom to call. None of them offers anything, and the
#: character does not ask what was offered either.
WHEN = """Can we meet at 10:30?
Can we meet at 10:30 tomorrow?
How about 10:30?
How about 5:30?
How about 3:30 tomorrow?
Let's say 10:30 tomorrow.
Does 12:30 work?
Would 11:15 work for you?
I can do 3:15.
I'll be there at 10:30.
I get off work at 5:30.
Can I come by at 10 tomorrow?
Can we talk at 230?
Call me at 1130.
I'm off work at 515.
The bank is open until 530.
Can we meet at 10 tomorrow?
Can we meet at 10 o'clock?
How about 10 tomorrow morning?
How about 3 tomorrow afternoon?
Can we do between 10 and 12 tomorrow?
I'm free after 5.
Let's do 3 pm.
Let's do 3pm.
Let's say 4 p.m.
Does ten thirty work?
Can we meet at ten thirty?
How about ten thirty tomorrow?
Can we meet at ten tomorrow?
The bank closes at 5.
Can you hold it till 3:30?
I need an answer by 5.
I need to leave in 10.
Take 5.
I'm here 24/7.
Call me 24/7, I'm flexible.
10-4.
Sounds good, 10-4.
I need it by 12-5.
I need it by 12/5.
I get paid on 12-5.
I get paid on 12/15.
Can we sign on 11-20?
Can we do the paperwork on 12/5?
My lease ends on 12-31.
My birthday is on 10/12.
How about the 12th?
Can we do Saturday the 14th?
Let's do it on December 14.
How about December 14?
Can we close by Dec. 15?
Tomorrow at 10 works for me.
Tomorrow at 10:30 works for me.
Saturday at 11?
I can come Saturday at 11.
I'll pick it up at 4 on Friday.
I work 9 to 5.
Call me at 555-4321.
My number is 555-4321.
You can reach me at (312) 555-4321.
Text me at 312.555.4321 if you change your mind.""".splitlines()

#: Numbers that name or measure something.
NAMED = """I live at 1450 Oak Street.
I'm at 1520 Main.
I'm in unit 1520.
I'm in apartment 1520.
It's on Route 1520.
My office is at 1540 Lake Street, suite 1200.
It's 1,500 square feet.
It's a 1500 square foot place.
It's got a 1500 watt inverter.
My credit score is 1520.
I'm on floor 14.
Page 12 says it was serviced.
I'm a size 12.
Gate 14 was open.
It's got a 13.2 gallon tank.
It has 158 horsepower.
I'm staying in room 1450.
I'm on flight 1520.""".splitlines()


@pytest.mark.parametrize("line", WHEN + NAMED)
@pytest.mark.parametrize("talk", sorted(_LOGIC))
def test_a_number_that_is_no_price_offers_nothing(talk, line):
    ruling = _ruling(talk, line)
    assert ruling.offer is None and ruling.asks is None, (ruling.kind, ruling.offer, ruling.asks)
    assert ruling.kind != "lowball"


@pytest.mark.parametrize("talk, line, offered", [
    # The same hours and days, said of a price.
    ("car", "I'll give you 12 tomorrow.", 12000),
    ("car", "I'd pay 12 on Friday.", 12000),
    ("car", "Can we meet at 13?", 13000),
    ("car", "How about 13,500 on Saturday?", 13500),
    ("car", "I can pay 13,500 by 12/5.", 13500),
    ("car", "I'll give you 13,500 if I can pick it up at 5:30.", 13500),
    ("car", "13,500, and my number is 555-4321.", 13500),
    ("car", "I can go up to 13-5 by December 14.", 13500),
    ("rent", "I'd pay fifteen thirty.", 1530),
    ("rent", "The same unit is 1,480 elsewhere. I'd pay 1,500 a month.", 1500),
    ("rent", "My number is 1500.", 1500),
    ("fee", "I'd do it for twelve fifteen.", 1215),
    ("fee", "I can have it done by 12/15 for 2,500.", 2500),
    ("fee", "2,500 covers all three pages.", 2500),
])
def test_a_price_beside_a_time_or_a_date_is_still_the_price(talk, line, offered):
    ruling = _ruling(talk, line)
    assert ruling.offer is not None and ruling.offer.value == offered


@pytest.mark.parametrize("talk, line, offered", [
    ("car", "My best is 13,500.", 13500),
    ("car", "My absolute best is 13,500.", 13500),
    ("car", "My max is 13,500.", 13500),
    ("car", "I'd like to pay 13,500.", 13500),
    ("car", "I'd like it for 13,500.", 13500),
    ("car", "I'd rather pay 13,500.", 13500),
    ("car", "13 and a half and it's a deal.", 13500),
    ("rent", "I'd like to stay at 1,500.", 1500),
    ("rent", "Would $1,500 a month work?", 1500),
    ("rent", "Does 1500 a month work for you?", 1500),
    ("fee", "I'd want 2,500 for the new scope.", 2500),
    ("fee", "2,500 would cover it.", 2500),
    ("fee", "2,500 gets you all three pages.", 2500),
    ("fee", "I can squeeze it in for 2,500.", 2500),
    ("fee", "Would 2,500 fit your budget?", 2500),
    ("car", "My wife says 13,500 and not a dollar more.", 13500),
    ("car", "My husband said 13,500 tops.", 13500),
    ("car", "My wife won't go over 13,500.", 13500),
    ("car", "Fine 13 and a half it is.", 13500),
    ("car", "13,500 cash right here right now.", 13500),
])
def test_a_plain_way_to_make_an_offer_is_one(talk, line, offered):
    ruling = _ruling(talk, line)
    assert ruling.offer is not None and (ruling.offer.value, ruling.offer.clear) == (offered, True)


@pytest.mark.parametrize("talk, line", [
    ("car", "I'd like the 13,500 one."),
    ("car", "My best friend paid 13,500."),
    ("car", "I'd like to know why 13,500 is too low."),
    ("rent", "Would $1,500 a week work?"),
    # Named, and asked about: what somebody at home says is not yet an offer.
    ("car", "My wife says 13,500."),
    ("car", "My wife says 13,500 is too much."),
    ("car", "My wife says 13,500 is what they go for at CarMax."),
])
def test_words_like_those_of_an_offer_are_not_one(talk, line):
    assert _ruling(talk, line).offer is None


@pytest.mark.parametrize("line, named", [("How about 5?", 5000), ("Can you do 9?", 9000), ("Let's say 8.", 8000)])
def test_a_bare_single_digit_is_not_taken_for_an_offer(line, named):
    """Five thousand, or five o'clock? Nothing is put on the ledger for it."""
    ruling = _ruling("car", line)
    assert (ruling.offer, ruling.kind, ruling.named) == (None, "hold", named)


@pytest.mark.parametrize("line", ["I'll give you 5 for it.", "I'd pay 5.", "My offer is 5.", "I'm at 5."])
def test_a_single_digit_with_words_that_pay_is_a_lowball(line):
    ruling = _ruling("car", line)
    assert ruling.kind == "lowball" and ruling.offer.value == 5000


_FRAMES = """How about {}?
Would {} work?
Would {} work for you?
Does {} work for you?
How does {} sound?
Is {} okay?
I'll give you {}.
I'd pay {}.
I can go to {}.
I'm at {}.
Make it {} and we have a deal.
{} and I'll sign today.
{} and it's a deal.
{}, deal?
{}.
Okay, {} then.
{} is my final offer.
{} is as high as I can go.
{} works for me.
My best is {}.
My limit is {}.
Would you take {}?
If you can do {}, I'll sign.
I was hoping for {}.
I can't go above {}.
No more than {}.
{} tops.
I think {} is fair.
You're asking {}.
My neighbor pays {}.
I can't pay {}.
{} is too much.
Is {} your best price?""".splitlines()

_WRITTEN = [
    ("car", "13,500", ["$13,500", "13500", "13.5k", "13,500 dollars", "13,500 bucks", "USD 13,500", "thirteen five",
                       "thirteen thousand five hundred"]),
    ("car", "13,000", ["13k", "13 grand", "13 thousand", "13 even", "thirteen grand"]),
    ("rent", "1,500", ["$1,500", "1500", "1,500 a month", "$1,500/month", "$1,500/mo", "1500 per month", "1,500 dollars",
                       "1,500 dollars a month", "fifteen hundred", "fifteen hundred a month"]),
    ("rent", "1,540", ["1540", "$1,540 a month", "fifteen forty", "fifteen forty a month"]),
    ("fee", "2,500", ["$2,500", "2500", "2.5k", "2,500 dollars", "twenty-five hundred", "two and a half thousand"]),
]


@pytest.mark.parametrize("talk, plain, form", [(talk, plain, form) for talk, plain, forms in _WRITTEN for form in forms])
def test_a_price_says_the_same_however_it_is_written(talk, plain, form):
    def read(figure: str):
        for frame in _FRAMES:
            line = frame.format(figure)
            ruling = _ruling(talk, line[0].upper() + line[1:])
            offer = ruling.offer
            yield frame, ruling.kind, offer and (offer.value, offer.clear, offer.firm), ruling.asks, ruling.named

    assert list(read(form)) == list(read(plain))


@pytest.mark.parametrize("line", ["I'll give you 13 1/2.", "How about 13½?", "I'd go 13 1/2 thousand.", "13 1/2, deal?"])
def test_a_written_half_is_not_lost(line):
    """Read without it, 13 1/2 is an offer of $13,000."""
    ruling = _ruling("car", line)
    assert ruling.offer is not None and ruling.offer.value == 13500


#: What brings each character to its first step, and what may be said with it.
_MORE_OF = {
    "rent": ("I've paid on time for two years.", 1595, [
        "My current proposal is $1,595 per month for another twelve months.", "I can do $1,595 a month for another 12 months.",
        "I can offer $1,595 a month for a further twelve months.", "We could renew for another twelve months at $1,595.",
        "I can go to $1,595 a month, for another twelve-month term.", "I can do $1,595 a month for an additional twelve months.",
    ], ["I can go to $1,595. That's another 12 off.", "I can go to $1,595, another $12 less."]),
    "fee": ("The contract says five pages.", 600, [
        "Can we add three pages for $600?", "I'd like to add three pages. I could do $600.", "I can go to $600 for another three pages.",
        "I could find $600 for the additional three pages.", "We need another three pages, and I can do $600.",
    ], ["I can go to $600 and add another 300.", "I can go to $600, plus another 300."]),
    "car": ("I can pay cash today.", 15000, [
        "I can go to $15,000, and she has another 100,000 miles in her.", "It's got an extra 20,000 miles left on the tires. I can do $15,000.",
    ], ["I can go to $15,000 and knock off another 500."]),
}


@pytest.mark.parametrize("talk, reply, fine", [
    (talk, reply, fine) for talk, (_, _, right, wrong) in _MORE_OF.items() for replies, fine in ((right, True), (wrong, False)) for reply in replies
])
def test_another_twelve_months_is_no_twelve_dollars_more(talk, reply, fine):
    ruling = _ruling(talk, _MORE_OF[talk][0])
    assert ruling.figure == _MORE_OF[talk][1]
    problem = find_problem(_LOGIC[talk], ruling, reply, complete=True)
    assert (problem is None) == fine, problem and problem.text


@pytest.mark.parametrize("talk, line, offer", [
    ("rent", "I'd stay another twelve months at 1,520.", 1520), ("rent", "Another 12 months, and I pay 1,520.", 1520),
    ("fee", "I can add three pages for 2,000.", 2000), ("fee", "Another three pages is 2,000.", 2000), ("car", "I'd put another 5,000 miles on it. 13,800.", 13800),
])
def test_nor_is_it_when_the_player_says_it(talk, line, offer):
    ruling = _ruling(talk, line)
    assert ruling.offer is not None and ruling.offer.value == offer


#: The figure each line offers, or None where it is somebody else's or no offer at all.
_SO_LONG = [
    ("rent", "I'd stay another twelve months at 1,520.", 1520),
    ("rent", "I'd stay another year at 1,520.", 1520),
    ("rent", "I'd stay twelve months at 1,520.", 1520),
    ("rent", "I'd stay for another year at 1,520.", 1520),
    ("rent", "I'd stay at 1,520.", 1520),
    ("rent", "I'd stay another year for 1,520.", 1520),
    ("rent", "I'd stay twelve more months at 1,520.", 1520),
    ("rent", "I'll stay another twelve months at 1,520.", 1520),
    ("rent", "We'd stay another year at 1,520.", 1520),
    ("rent", "I would stay another year at $1,520 a month.", 1520),
    ("rent", "I'd sign another twelve months at 1,520.", 1520),
    ("rent", "I'd do another 12 months at 1,520.", 1520),
    ("rent", "I'd gladly stay another year at 1,520.", 1520),
    ("rent", "I'd happily stay at 1,520.", 1520),
    ("rent", "I'd be happy to stay another year at 1,520.", 1520),
    ("rent", "I'd renew for another year at 1,520.", 1520),
    ("rent", "I can stay another year at 1,520.", 1520),
    ("rent", "I'd stay on for 1,520.", 1520),
    ("rent", "I'd stay here another year at 1,520.", 1520),
    ("rent", "I'd stay another 18 months at 1,520.", 1520),
    ("rent", "I'm willing to stay another year at 1,520.", 1520),
    ("rent", "I'd love to stay another year at 1,520.", 1520),
    ("fee", "Another three pages is 2,000.", 2000),
    ("fee", "Three more pages is 2,000.", 2000),
    ("fee", "Another three pages would be 2,000.", 2000),
    ("fee", "Another three pages costs 2,000.", 2000),
    ("fee", "Another 3 pages will run you 2,000.", 2000),
    ("fee", "Another section is 2,000.", 2000),
    ("fee", "Another few pages is 2,000.", 2000),
    ("fee", "An extra three pages is 2,000.", 2000),
    ("fee", "An additional section is 2,000.", 2000),
    ("fee", "Another page is 2,000.", 2000),
    ("fee", "Another three pages comes to 2,000.", 2000),
    ("rent", "Would you let me stay another year at 1,520?", 1520),
    ("rent", "Let me stay another year at 1,520.", 1520),
    ("rent", "What if I stayed another year at 1,520?", 1520),
    ("rent", "What if I renewed for another year at 1,520?", 1520),
    ("rent", "Could I stay another year at 1,520?", 1520),
    ("rent", "Let me renew for twelve more months at 1,520.", 1520),
    ("rent", "My old landlord would let me stay at 1,520.", None),
    ("rent", "They'd let me renew at 1,520 across the street.", None),
    ("rent", "My neighbor stayed another year at 1,520.", None),
    ("rent", "Would I have to stay another year at 1,624?", None),
    ("rent", "I wouldn't stay another year at 1,624.", None),
    ("rent", "I'd stay another year, but not at 1,624.", None),
    ("rent", "I can't stay another year at 1,624.", None),
    ("rent", "They'd let me stay another year at 1,520 at my old place.", None),
    ("rent", "Why would I stay another year at 1,624?", None),
    ("car", "Another dealer has it for 14,000.", None),
    ("car", "Another one just like it is 14,000.", None),
    ("car", "Another Civic is 14,000.", None),
]


@pytest.mark.parametrize("talk, line, offer", _SO_LONG)
def test_an_offer_that_says_for_how_long_or_for_how_much_work(talk, line, offer):
    # "I'd stay another year at 1,520." was answered "Are you offering $1,520 a month?".
    ruling = _ruling(talk, line)
    assert (ruling.offer and ruling.offer.value) == offer
