# SPDX-License-Identifier: Apache-2.0
"""What a line does to a price: hundreds of ways to say yes, and hundreds that only sound like it.

A deal is closed by the engine, on the words the player said, and it cannot be
undone. So a line closes one only where it can mean nothing else. "I'll give
you 14,200 and you fix the brakes" names a figure the salesman would take and
asks for more than the car: he asks whether the figure stands on its own. The
same goes for a question that speech wrote down without its question mark, and
for a figure said the way people say it ("fourteen thousand two"), which has
to be the figure they meant.

A line the engine misses costs the player one more line. A deal nobody made
ends the conversation. The tables below are held to that: none of the lines
that must not close may close, whatever else changes.

In the tables, F stands for the figure.
"""
from __future__ import annotations

import functools
import itertools
import re
from pathlib import Path
from typing import List

import pytest
import yaml

from convsim_core.scenario_logic import (
    ACCEPT, begin_turn, find_amounts, finish_turn, initial_state, load_state, parse_logic, report,
)

_PACKS = Path(__file__).resolve().parents[3] / "packs" / "official" / "everyday-negotiation" / "scenarios"
_FILES = {
    "car": "used_car_negotiation.yaml",
    "rent": "apartment_lease_renewal.yaml",
    "fee": "freelance_scope_negotiation.yaml",
}


@functools.lru_cache(maxsize=None)
def _logic(key: str):
    return parse_logic(yaml.safe_load((_PACKS / _FILES[key]).read_text(encoding="utf-8"))["logic"])


@functools.lru_cache(maxsize=None)
def _at(key: str, lines: tuple) -> dict:
    """Where the scenario stands after ``lines``, the character saying the ruling's own line each time."""
    logic = _logic(key)
    state = initial_state(logic)
    for number, line in enumerate(lines, 1):
        ruling = begin_turn(logic, state, line, number)
        state = finish_turn(logic, state, ruling, ruling.fallback, []).state
    return state.to_dict()


def _say(key: str, before: List[str], line: str):
    logic = _logic(key)
    state = load_state(logic, _at(key, tuple(before)))
    return begin_turn(logic, state, line, len(before) + 1)


# Where each is played from: the lines said so far, a figure of the player's
# own that the character would take, and the character's figure.
_FROM = {
    "car": (["I'll give you 13,000.", "I'll give you 13,200."], "14,200", "14,600"),
    "rent": (["I'd pay 1,500 a month.", "Comparable units go for 1,540."], "1,552", "1,575"),
    "fee": (["It's twenty hours of extra work."], "1,000", "600"),
}


# ---------------------------------------------------------------------------
# A figure, and nothing else
# ---------------------------------------------------------------------------

_TAKES_IT = {}

_TAKES_IT["car"] = """
I'll give you F.
I'll give you F
i'll give you F for it
I'll give you F for the car.
I'll give you F for this car today.
I'll give you F cash.
I'll give you F in cash today.
I'll give you F cash today
I'll give you F right now.
I'll give you F right here, right now.
I'd pay F out the door.
I'd pay F.
I can do F.
I can do F today.
I can do F, Ray.
I'll give you F, Ray.
I'll do F.
I'll go F.
How about F?
How about F
What about F?
Would you take F?
would you take F
Can you do F?
Could you do F for me?
Let's say F.
Let's call it F.
Let's call it F and shake on it.
Make it F and we have a deal.
Make it F and I'll sign today.
I'll give you F and I'll sign today.
I'll give you F and we can do the paperwork right now.
I'll give you F and I'll pay cash.
F and we have a deal.
F and you've got a deal.
F and I'll take it.
F and I'll sign today.
F, take it or leave it.
F, that's my final offer.
F. That's my final offer.
F. That's as high as I go.
F is my best offer.
F is my final offer.
F is as high as I go.
F works for me.
F and not a penny more.
My offer is F.
My best offer is F.
My final offer is F.
Look, I'll give you F.
Okay, F then.
Okay, I'll give you F.
Alright, F.
Honestly, I'll give you F.
The comps top out at 14,200, so I'll give you F.
I've seen the comps, so I'll pay F.
I've done my research and I'll pay F.
The tires are worn, so I'll give you F.
The tires need replacing, so I'll give you F.
It needs new tires, so I'll give you F.
Given the tires, I'll give you F.
Based on the comps, I'll give you F.
I'll give you F because the tires are worn.
I'll give you F given the tires.
I'll give you F considering the miles on it.
The tires are worn. I'll give you F.
The tires need replacing. I'll give you F.
I'll give you F. The tires are worn.
I'll give you F. The tires need replacing.
I'll give you F. Deal?
I'll give you F. What do you say?
I'll give you F. Do we have a deal?
F, deal?
F. Deal?
I'll give you F. That's fair.
I'll give you F, that's fair.
I'll give you F. That's a stretch for me.
I'll give you F. I can't go any higher.
I'll give you F. I need to know today.
I'll give you F. I'm paying cash.
I'll give you F. I like the car.
I'll give you F. When can I pick it up?
I'll give you F with the tires.
I'll give you F with the four new tires.
I'm willing to pay F.
I'm prepared to pay F.
I'd be willing to do F.
If you can do F, I'll sign today.
If you'll take F, we have a deal.
If F works, I'll take it today.
I want to buy it today, so I'll give you F.
You've been fair with me, so I'll give you F.
You know what, I'll give you F.
You know what? I'll give you F.
Ray, I'll give you F.
I like the car and I'll give you F.
KBB says 13,800 but I'll give you F.
I'll pay F today and drive it home.
I'll write you a check for F right now.
I'll give you F by cashier's check.
I'll sign today at F.
Fine, F it is.
F it is.
Okay you know what, F.
All right, all right. F.
Fine. F. Let's do it.
F. Let's get this done.
F and let's get this done.
F and let's do the paperwork.
Alright Ray, F, let's do the paperwork.
I can do F right now.
I can do F today, cash.
I've got cash in hand. I'll give you F.
Look, it's got ninety thousand miles on it. I'll give you F.
I like the car. I'll give you F.
I like it. F and I'll take it.
Honestly, I think it's worth F. I'll give you F.
I'll go F. That's the best I can do.
I'll go up to F.
I'll go as high as F.
I'll come up to F.
I can stretch to F.
F, final offer, Ray.
F and that's it.
F and that's my best offer.
That's my offer, F.
Here's my offer. F.
Here's what I'll do. F.
Here's what I can do: F.
Here's the thing, I'll pay F.
So F it is.
Okay, F it is.
Let's meet at F.
Let's settle at F.
Let's settle on F.
Let's shake on F.
I'd say F is fair.
How's F?
How's F sound?
How does F sound?
Does F work for you?
Does F work?
Would F work for you?
Will you take F?
Can we say F?
Can we do F?
Can we agree on F?
Can we settle at F?
Could we do F?
What do you say to F?
If I give you F right now, do we have a deal?
If I say F, do we have a deal?
F and you got yourself a deal.
You've got a deal at F.
We've got a deal at F.
Deal at F.
F, done.
F. Done.
F. Sold.
F, let's shake.
F and we shake hands.
F, I'll sign right now.
F. I'll sign right now.
F and I'll write you a check.
F and I'll write the check today.
I'll write you a check for F.
I'll write you a check for F today.
F, cash, today.
F cash in hand.
F cash money.
F in cash, right now.
F. That's as high as I'll go.
F, that's as high as I'll go.
F. I can't go higher.
F. I won't go higher than that.
F. Not a dollar more.
F. Final.
F. That's final.
F. What do you say?
F, what do you say?
F. Can you do it?
F. Can you do that?
F. Yes or no?
F. How's that?
""".strip().splitlines()

_TAKES_IT["rent"] = """
F works for me.
I can do F.
I'll pay F.
I'd pay F a month.
Okay, F.
F a month and I'll sign today.
I'll sign at F.
I'll sign today at F.
If you can do F, I'll sign today.
If you can do F, I'll sign the renewal today.
I'd renew at F.
I'll renew at F.
I'm offering F.
My offer is F.
My offer is F a month.
Let's do F.
Let's say F.
Let's call it F.
How about F?
What about F?
Could you do F?
Can you do F?
Would you take F?
Would you accept F?
F, take it or leave it.
I can go to F.
I can go up to F.
F is my offer.
F is the most I can do.
F is the best I can do.
The comps are at 1,540, so I'll pay F.
I'd pay F because the heater is old.
F, and that's my final offer.
F and we're done.
F and I'm in.
F and we have a deal.
I'd be happy with F.
I'd be comfortable with F.
Look, F and I'll sign right now.
Okay, F then.
F, deal?
F. Deal?
I'm willing to pay F.
I'm prepared to pay F.
""".strip().splitlines()

_TAKES_IT["fee"] = """
F works for me.
I can do it for F.
I'd need F.
I need F.
I'd need F for the three pages.
I'd need F for the extra pages.
I'd need F for all three pages.
I'd need F for the additional work.
I'd need F for the work.
I'd charge F.
I'd charge F for that.
I charge F for this.
It'll be F.
It would be F.
That'll be F.
That would be F.
It comes to F.
The extra pages are F.
The additional pages would be F.
My fee is F.
My fee for this is F.
My price is F.
My quote is F.
I'm asking for F.
I'm asking F.
How about F?
What about F?
Could you do F?
Can you do F?
Would F work?
Let's say F.
Let's do F.
Let's call it F.
F and I'll start today.
F and I'll start Monday.
F and I'll have them done before launch.
F and I'll send over a change order.
Pay me F and I'll get it done.
If you can do F, I'll start today.
F is my price.
F is the least I can do.
F is fair.
F, take it or leave it.
It's about 20 extra hours, so I'd need F.
Dana, I'd need F.
Okay, F.
Okay, F then.
F, deal?
F. Deal?
I'd be happy with F.
I'd accept F.
I'll take F.
I'm willing to do it for F.
I can get it done for F.
""".strip().splitlines()


# These name a figure of the player's own. Of the character's figure, they
# may only be asking ("14,600?" has no question mark when it is spoken).
_OFFERS_IT = {}

_OFFERS_IT["car"] = """
F.
F
$F.
Given the comps, F.
F with the tires.
Like I said, F.
I've got cash. F.
It's a nice car but it's got ninety thousand miles. F.
My wife loves it. F.
F. Is that okay?
F. How does that sound?
F, sound good?
F, sound fair?
""".strip().splitlines()

_OFFERS_IT["rent"] = """
F.
F on twelve months.
F a month on twelve months.
F a month, on the twelve-month lease.
F on the current lease.
I've been here two years and never paid late, so F.
Given the comps, F.
F for the apartment.
F for the unit.
F for the year.
F monthly.
F, that's fair.
F, Patricia.
""".strip().splitlines()

_OFFERS_IT["fee"] = """
F.
F for the three pages.
F for all of it.
F for everything.
F for the change order.
F total.
F flat.
F all in.
It's twenty hours of work, so F.
""".strip().splitlines()


@pytest.mark.parametrize("key", sorted(_FROM))
def test_a_figure_said_on_its_own_closes_the_deal_at_that_figure(key):
    before, own, theirs = _FROM[key]
    wrong = []
    for figure, lines in ((own, [*_TAKES_IT[key], *_OFFERS_IT[key]]), (theirs, _TAKES_IT[key])):
        for line in lines:
            said = re.sub(r"\bF\b", figure, line)
            ruling = _say(key, before, said)
            if ruling.kind != ACCEPT or ruling.figure != float(figure.replace(",", "")):
                wrong.append(f"{said} -> {ruling.kind} {ruling.figure}")
    assert not wrong


# ---------------------------------------------------------------------------
# A figure, and something more
# ---------------------------------------------------------------------------

# A condition, an extra, a part of the whole, a longer time, a change of mind,
# a question: before the figure, after it, or in the next sentence.
_WANTS_MORE = {}

_WANTS_MORE["car"] = """
I'll give you F no wait 13,100
I'll give you F sorry 13,100
I'll give you F actually 13,100
I'll give you F make that 13,100
I'll give you F I mean 13,100
I'll give you F, I mean 13,100.
I'll give you F or rather 13,100
I'll give you F. No wait, 13,100.
I'll give you F, no, 13,100
I'll give you F wait
I'll give you F hold on
I'll give you F scratch that
I'll give you F hmm let me think
I'll give you F never mind
I'll give you F no
I'll give you F I don't know
I'll give you F or so.
I'll give you F or 13,100.
I'll give you F subject to inspection.
I'll give you F pending an inspection.
I'll give you F pending inspection
I'll give you F as soon as you fix the brakes.
I'll give you F once you fix the brakes.
I'll give you F once the brakes are fixed.
I'll give you F when my loan clears.
I'll give you F after an inspection.
I'll give you F after my mechanic sees it.
I'll give you F on the condition that you replace the tires.
I'll give you F on condition you fix the brakes.
I'll give you F contingent on financing.
I'll give you F conditional on a clean title.
I'll give you F so long as the title is clean.
I'll give you F as long as the title is clean.
I'll give you F assuming it passes inspection.
I'll give you F if it passes inspection.
I'll give you F provided it passes inspection.
I'll give you F with the understanding that you fix the brakes.
I'll give you F in exchange for new brakes.
I'll give you F in return for a full tank.
I'll give you F depending on the inspection.
I'll give you F unless the title is dirty.
I'll give you F with a warranty.
I'll give you F with free oil changes.
I'll give you F with new brakes.
I'll give you F with new floor mats.
I'll give you F with financing.
I'll give you F with my trade-in.
I'll give you F including the mats.
I'll give you F including delivery.
I'll give you F plus the mats.
I'll give you F plus tax.
I'll give you F before tax.
I'll give you F and the mats.
I'll give you F and my old car.
I'll give you F and you pay the tax.
I'll give you F and you fix the brakes.
I'll give you F and a full tank of gas.
I'll give you F and I want new brakes.
I'll give you F delivered.
I'll give you F over 48 months.
I'll give you F in installments.
I'll give you F in two payments.
I'll give you F next month.
I'll give you F on Friday.
I'll give you F minus my trade-in.
I'll give you F less the tax.
I'll give you F for the car and the mats.
I'll give you F for the car and a warranty.
I'll give you F for both cars.
I'll give you F, you fix the brakes.
I'll give you F, you throw in the mats.
I'll give you F, but fix the brakes.
I'll give you F, the mats are included.
I'll give you F, with new brakes.
I'll give you F, plus the mats.
I'll give you F, mats included.
Once my mechanic has looked at it, I'll pay F.
Once my mechanic has looked at it I'll pay F.
When my loan clears I'll give you F.
When my loan clears, I'll give you F.
After an inspection I'd pay F.
Subject to inspection, I'll give you F.
Pending inspection, I'll give you F.
As soon as you fix the brakes I'll give you F.
As long as you fix the brakes I'll give you F.
You fix the brakes and I'll give you F.
You throw in the mats and I'll give you F.
Fix the brakes and I'll give you F.
Throw in the mats and I'll give you F.
Throw in the mats and we have a deal at F.
Include the mats and I'll pay F.
Replace the brakes and I'll pay F.
With new brakes I'd pay F.
With a warranty, I'll give you F.
For a warranty I'd pay F.
In exchange for new brakes, I'll give you F.
I want new brakes and I'll pay F.
I want the mats and I'll give you F.
I'd want a warranty and I'll give you F.
If you fix the brakes, I'll give you F.
Unless it fails inspection, I'll give you F.
Assuming it passes, I'll give you F.
I'll give you F. You fix the brakes.
I'll give you F. And you replace the brakes.
I'll give you F. With new brakes.
I'll give you F. Plus the mats.
I'll give you F. I want the mats too.
I'll give you F. I need new brakes.
I'll give you F. Throw in the mats.
I'll give you F. And the mats.
I'll give you F. Subject to inspection.
I'll give you F. Once my loan clears.
I'll give you F. After my mechanic sees it.
I'll give you F. If it passes inspection.
I'll give you F. That has to include tax.
I'll give you F. That includes the mats.
I'll give you F. The mats come with it.
I'll give you F. That's with new brakes.
I'll give you F. That's if it passes.
I'll give you F. Can you throw in the mats?
I'll give you F. Does that include tax?
I'll give you F. Is that with tax?
I'll give you F. Will you fix the brakes?
Fix the brakes. I'll give you F.
Throw in the mats. I'll give you F.
You fix the brakes. I'll give you F.
F with a warranty.
F with new brakes.
F and the mats.
F and you fix the brakes.
F if you fix the brakes.
F plus the mats.
F subject to inspection.
F and I want the mats.
F, and you pay the tax.
F. With new brakes.
F, mats included.
My offer is F with new brakes.
My offer is F, subject to inspection.
How about F with a warranty?
How about F and you fix the brakes?
Would you take F and throw in the mats?
Would you take F with new mats?
Can you do F and include the mats?
Make it F with a warranty and we have a deal.
Let's say F, with the mats.
F works for me if you fix the brakes.
F works for me with new brakes.
F is my final offer, with a warranty.
F is my best offer, subject to inspection.
F and I'll sign today if you fix the brakes.
F and I'll sign once the brakes are fixed.
I'll give you F and I'll sign when the brakes are done.
If you can do F with a warranty, I'll sign today.
If you can do F, I'll sign once it's inspected.
I'll give you F and you eat the doc fee.
I'll do F but I want the winter mats thrown in.
F and I need it inspected first.
F, and you've got to do something about that windshield.
Tell you what, F, and you take care of the oil change.
F if my credit union signs off.
I can do F next month.
I can do F in two payments.
I can do F, half now and half in January.
F with my Corolla as a trade.
F and my old Corolla.
I'll take it at F as long as it's detailed.
F, provided the Carfax is clean.
Put on new brakes and we're at F.
Say F and a full tank.
F and a full tank of gas.
F, and I want that in writing with the brakes done.
F but you fix the dent.
F with the dent fixed.
F, dent fixed.
F with the dent repaired by Friday.
How about F and you handle the registration?
How about F with a new battery?
Would you do F with a two-year warranty?
Would you take F if I pay cash and you replace the tires?
I'd go F if the AC gets fixed.
I'd be at F if you did the brakes.
Let's do F and you cover title and tags.
Let's say F, you pay the transfer fee.
F. You pay the transfer fee.
F. But I want new wipers.
F. I'd want the brakes looked at first though.
F. Brakes included.
F. Brakes and all.
F. Wipers too.
F, wipers too.
Okay F, but only after I drive it.
F after a test drive.
F after I've had it checked out.
F, assuming no accidents.
F, assuming the test drive goes well.
F depending on the test drive.
F for the car and the roof rack.
F for the car with a roof rack.
F for the car plus delivery.
F delivered.
F delivered to my house.
F, and you bring it to my place.
F and drop it off at my house.
F and I keep my trade.
F and three months of oil changes.
F with free oil changes for a year.
I'll give you F for it once it's been inspected.
I'll give you F for it when you've fixed the door.
F minus the cost of the tires.
F less the brakes.
F less five hundred for the brakes.
F and you knock off the doc fee.
F and knock off the doc fee.
F and we skip the doc fee.
F with no doc fee.
F, no doc fee.
F and no dealer fees.
F and I walk away with a warranty.
F if that comes with a warranty.
F is fine if the tires are new.
F works if you throw in the tires and mats.
F works for me with a new windshield.
F sounds good, with the brakes done.
F sounds good but fix the windshield.
F sounds fair if you fix the windshield.
F is my offer, brakes done.
F is my offer with the brakes done.
My offer is F contingent on financing.
My offer is F, financing permitting.
F, financing permitting.
F, weather permitting.
F, bank permitting.
F and a spare key.
F, spare key included.
F with both keys and the manuals.
Make it F and add a spare key.
Make it F with a spare key.
Deal at F if there's a spare key.
Deal at F, and I want a spare key.
F, but I get to bring it back in a week if I don't like it.
F with a seven-day return.
F with a money-back guarantee.
F, and if anything breaks in thirty days you fix it.
""".strip().splitlines()

_WANTS_MORE["rent"] = """
F if you fix the heater.
F on twelve months is too much.
F on twelve months, if you fix the heater.
F on twelve months and you paint.
F on another unit.
F on a nicer place.
F on two years.
F on six months.
F if you paint the place.
I'd pay F if you replace the carpet.
I'd pay F with parking included.
F with parking.
F with utilities.
F including parking.
F including utilities.
F plus free parking.
F and a parking spot.
F and you fix the heater.
F and you paint.
I'd pay F and you throw in parking.
F, but only if the heater gets fixed.
F as long as the heater gets fixed.
F once the heater is fixed.
F when the heater is fixed.
F after you fix the heater.
F until June.
F through June.
F for the first three months.
F for the first six months.
F for six months.
F for a six-month lease.
F on a six-month lease.
F month to month.
F on a month-to-month.
F on a two-year lease.
F on a 24-month lease.
F for two years.
F with no deposit.
F with my deposit back.
F and no pet fee.
F with a dog.
F and I keep the dog.
F and I get a parking spot.
F and I want new carpet.
F, and the first month free.
F with the first month free.
Fix the heater and I'll pay F.
Throw in parking and I'll pay F.
With parking, F.
With new carpet I'd pay F.
If you fix the heater I'll pay F.
Once the heater is fixed I'll pay F.
As long as you fix the heater, F.
I want new carpet and F.
I'd pay F starting in March.
I'd pay F starting in June.
F if my roommate agrees.
F if I can sublet.
F with the right to sublet.
F subject to my roommate.
F pending approval.
F locked in for two years.
F and no increase next year.
F with no increases next year.
F split with my roommate.
F every other month.
I'd pay F. You fix the heater.
I'd pay F. And fix the heater.
I'd pay F. With parking.
I'd pay F. Plus parking.
I'd pay F. Once the heater's fixed.
I'd pay F. That's with parking.
I'd pay F. That has to include parking.
I'd pay F. Can you throw in parking?
Fix the heater. I'll pay F.
F, no wait.
F, sorry, no.
F and you replace the carpet.
F with new carpet.
F, new carpet.
F and a new dishwasher.
F if I get a parking space.
F, and my parking stays free.
F and I keep my parking spot.
F and the parking stays the same.
F if we do month to month.
F but month to month.
F, month to month.
F for a nine-month lease.
F for the next six months.
F until I find something else.
F if you waive the renewal fee.
F and you waive the renewal fee.
F and no renewal fee.
F with the renewal fee waived.
F and I want the windows fixed.
F, and get the windows fixed.
F and let me sublet.
F if you let me have a cat.
F and I can have a cat.
F and I'm getting a cat.
F, and my brother moves in.
F with my brother on the lease.
F with an option to buy.
F and an option to renew at the same rate.
F and you lock that in for two years.
F locked for two years.
F, guaranteed for two years.
F and heat included.
F, heat included.
F with heat.
F and you pay the water bill.
F, you pay the water.
I'll sign at F if the heater is fixed by then.
I'll sign today at F if you fix the heater.
I'll sign at F when the heater's fixed.
I'd sign for F with a six-month break clause.
F with a break clause.
F and a break clause.
Keep it at F and fix the heater.
Let's say F and new paint.
Could you do F and repaint the kitchen?
Could you do F with a free month?
Would you do F with the first month free?
Can we do F and skip the deposit?
Can we do F with a smaller deposit?
F. And repaint the kitchen.
F. And a free month.
F. With heat.
F. But the heater gets fixed.
F. I'd want the heater fixed.
F. And I want the heater fixed first.
""".strip().splitlines()

_WANTS_MORE["fee"] = """
F for the blog.
F for the blog page.
F for the team page.
I'd need F for the blog.
F just for the blog.
F for one page.
F for the first page.
F per page.
F a page.
F each.
F apiece.
F an hour.
F a week.
F for each of the three pages.
F for each page.
F for every extra page.
F per extra page.
F now and the rest later.
F up front and the rest later.
F up front.
F upfront.
F to start.
F to start with.
F as a deposit.
F down.
F deposit.
F if we push the launch.
F if you push the launch.
F if I can skip the blog.
F if we drop the case study.
F without the blog.
F but not the blog.
F for two of the pages.
F for two pages.
F and we push the launch.
F and you write the copy.
F and you handle the copy.
F and an extra week.
F and another week.
F plus expenses.
F plus hosting.
F plus VAT.
F plus tax.
F on top of the contract.
F and a new deadline.
F with a new deadline.
F with a later launch.
F with more time.
F with half up front.
F, half up front.
F, half now and half later.
F as long as the copy is ready.
F as long as you write the copy.
F once the contract is signed.
F after launch.
F provided we push the launch.
F subject to a change order.
F pending a signed change order.
Push the launch and I'll do it for F.
Write the copy and I'll do it for F.
Without the blog, F.
With more time, F.
If you push the launch, F.
Once I have the copy, F.
I want more time and F.
I'd need F. And another week.
I'd need F. Plus expenses.
I'd need F. You write the copy.
I'd need F. That's without the blog.
I'd need F. That's just the blog.
I'd need F. That's per page.
I'd need F. Can you write the copy?
F, that's just the blog.
F, that's only for the blog.
F for some of the pages.
F for most of it.
F for half of it.
F words.
F words of copy.
F hours.
F, no wait.
F, sorry, no.
F minimum.
F and up.
F or more.
At least F.
More than F.
Starting at F.
From F.
F plus.
F and you supply the photos.
F and you give me two more weeks.
F, with two more weeks.
F with two extra weeks.
F if the deadline moves.
F if the deadline moves by a week.
F and the deadline moves.
F, but launch slips a week.
F and launch slips a week.
F for the blog and the team page.
F for the blog and team pages, the case studies later.
F for the design only.
F, design only.
F for design, copy is extra.
F, copy not included.
F not including copy.
F excluding copy.
F before tax.
F net.
F after fees.
F and hosting is separate.
F, hosting is separate.
F, hosting separate.
F, plus five hundred for the copy.
F plus whatever the photos cost.
F and you cover the stock photos.
F plus stock photos.
F, stock photos extra.
F for the first two pages.
F for the first draft.
F for a first draft.
F for one round of revisions.
F with one round of revisions.
F, one round of revisions.
F, no revisions.
F and no revisions.
F with no revisions.
F per milestone.
F per page, per month.
F every month.
F a month.
F to do the blog.
F just to do the blog.
F to get started.
F to get started and the rest at launch.
F now.
F now, F at launch.
F today and F at launch.
F if you pay today.
F if you pay up front.
F if it's paid up front.
F as long as it's paid up front.
F provided it's paid up front.
F and I get paid up front.
F and I want it up front.
F and I need it up front.
F paid up front.
F, paid up front.
F, payable on signing.
F, due on signing.
F on signing.
F on delivery.
F. Up front.
F. Paid up front.
F. Half up front.
F. And the copy's on you.
F. Copy's extra.
F. Not including copy.
""".strip().splitlines()


# The figure the character stands at, said back by itself, may be a question.
_ONLY_SAID_BACK = """
F.
F?
F, is that fair?
F, is that right?
F, sound fair?
So it's F.
So F, right?
F you said.
You said F.
F. I saw one for less.
F. I've seen them cheaper.
F. I think that's high.
F. That's high.
F. Hmm.
F. Let me think.
F and what else.
F with what included.
What does F include
Is F with tax
Is F your best
Is F the best you can do
Does F include the tires
F out the door
F including fees
F is what the ad said
F is what you want
F is more than KBB
F is more than I wanted to pay
Why F
Why is it F
How did you get to F
F for a car with ninety thousand miles
F for this
F for a Civic
F, seriously
F, wow
F. Okay, what about the tires.
F. I like the car.
F. I love the car.
F. My wife likes it.
F, I know.
F, I heard you.
F. I heard you the first time.
F, I mean, come on.
F and I still need tires.
F and I haven't even driven it.
F, before or after tax
F today or F tomorrow
Not F.
F is a lot.
F, that's a lot of money.
F, I don't have that.
F would be fine if it had new tires.
""".strip().splitlines()


@pytest.mark.parametrize("key", sorted(_FROM))
def test_a_figure_with_something_attached_never_closes_a_deal(key):
    before, own, theirs = _FROM[key]
    closed = [
        said for figure in (own, theirs) for line in _WANTS_MORE[key]
        if _say(key, before, said := re.sub(r"\bF\b", figure, line)).kind == ACCEPT
    ]
    assert not closed


def test_the_characters_figure_said_back_is_not_taken_for_a_yes():
    before, _, theirs = _FROM["car"]
    closed = [
        said for line in _ONLY_SAID_BACK
        if _say("car", before, said := re.sub(r"\bF\b", theirs, line)).kind == ACCEPT
    ]
    assert not closed


# What is said to "Is that $14,200, with nothing else attached?"

_YES_ON_ITS_OWN = """
Yes.
Yes, nothing else.
Nothing else.
Nothing else attached.
That's right.
That's all.
No strings attached.
Just that.
Correct, just the car.
Yeah, just the car.
Yes, that's it.
Okay, forget the brakes.
Fine, forget the brakes. F.
Alright, F, nothing else.
Yes, F.
Okay, F.
Deal.
Sure, F and that's it.
Right, nothing else.
Nope, nothing else.
No, nothing else.
No, that's it.
Nothing more.
""".strip().splitlines()
_STILL_WANTS_MORE = """
No.
No, I want the brakes fixed.
Yes, but you fix the brakes.
Yes, with the brakes fixed.
No, with the brakes.
The brakes too.
And the brakes.
What about the brakes?
Yes and the brakes.
I still want the brakes.
Well, the brakes need fixing.
Hmm.
Maybe.
I said fix the brakes.
Nothing else works for me.
""".strip().splitlines()


@pytest.mark.parametrize("asked_about, figure", [
    ("I'll give you 14,200 and you fix the brakes.", "14,200"),
    ("14,600 and you fix the brakes.", "14,600"),
])
def test_the_character_asks_whether_the_figure_stands_alone_and_the_answer_decides(asked_about, figure):
    before = [*_FROM["car"][0], asked_about]
    asked = _say("car", before[:-1], asked_about)
    assert asked.kind != ACCEPT and asked.attached
    assert f"${figure}" in asked.fallback and "nothing else attached?" in asked.fallback
    for line in _YES_ON_ITS_OWN:
        ruling = _say("car", before, re.sub(r"\bF\b", figure, line))
        assert (ruling.kind, ruling.figure) == (ACCEPT, float(figure.replace(",", ""))), line
    for line in _STILL_WANTS_MORE:
        assert _say("car", before, line).kind != ACCEPT, line


def test_the_ledger_says_that_something_was_attached():
    logic = _logic("car")

    def told(*lines: str) -> List[str]:
        return [row["text"] for row in report(logic, load_state(logic, _at("car", lines)))["ledger"]["rows"]]

    named = told(*_FROM["car"][0], "I'll give you 14,200 and you fix the brakes.")[-1]
    assert "You named $14,200 with something more attached to it, and no deal is closed on that." in named
    agreed = told("I'll give you 13,000.", "Deal, if you throw in the mats.")[-1]
    assert "with something more attached to it" in agreed


# ---------------------------------------------------------------------------
# A question that lost its question mark
# ---------------------------------------------------------------------------

# Two offers stand on the lease by then, each with terms to call it by.
_ASKED_FROM = {
    "car": (
        ["I'll give you 13,000.", "I'll give you 13,300.", "I'll give you 13,600."],
        ["14,200", "fourteen two"], ["", "out the door", "with the tires", "with tax", "for everything", "in cash"],
    ),
    "rent": (
        ["I've never paid late.", "Comparable units go for 1,520 to 1,560.", "I have other places to look at.",
         "I'd sign a longer lease."],
        ["1,552", "1,540"], ["", "for twelve months", "for eighteen months", "on a one-year lease", "with utilities"],
    ),
    "fee": (
        ["It's outside the contract.", "It's about twenty hours of work.", "I can hit the launch if we phase it."],
        ["1,500", "fifteen hundred"], ["", "for all three pages", "in total", "including revisions", "up front"],
    ),
}
_ASKS = """
is F T
is that F T
is it F T
so is F T
ok is F T
okay so is F T
wait is F T
is F the price T
does F come T
would that be F T
what's F T
what does F include T
when would F be paid T
why F T
how is F T
did you say F T
are you saying F T
sorry did you say F T
F T right
F T correct
F T is that right
F T yeah
you said F T
so that's F T
so it's F T
""".strip().splitlines()


@pytest.mark.parametrize("key", sorted(_ASKED_FROM))
def test_a_question_without_its_question_mark_takes_nothing(key):
    before, figures, tails = _ASKED_FROM[key]
    closed = []
    for asked, figure, tail in itertools.product(_ASKS, figures, tails):
        line = " ".join(re.sub(r"\bT\b", tail, re.sub(r"\bF\b", figure, asked)).split())
        if _say(key, before, line).kind == ACCEPT:
            closed.append(line)
    assert not closed


# ---------------------------------------------------------------------------
# A figure, the way it is spoken
# ---------------------------------------------------------------------------

# What each says, in a scenario whose figures run in thousands and in one whose
# figures run in hundreds. No figure at all where it counts something else.
_SPOKEN = {}

_SPOKEN["thousands"] = [
    ("fourteen thousand two", [14200]), ("fourteen thousand two fifty", [14250]), ("fourteen point two k", [14200]),
    ("fourteen point two thousand", [14200]), ("fourteen point two", [14.2]), ("fourteen point two five k", [14250]),
    ("14, 200", [14200]), ("$14, 200", [14200]), ("14 200", [14200]), ("14,200", [14200]),
    ("fourteen thousand and two", [14002]), ("fourteen thousand two hundred", [14200]),
    ("fourteen thousand two hundred fifty", [14250]), ("fourteen thousand two hundred and fifty", [14250]),
    ("fourteen thousand fifty", [14050]), ("fourteen thousand and fifty", [14050]), ("fourteen two", [14200]),
    ("fourteen two fifty", [14250]), ("fourteen five hundred", [14500]), ("thirteen nine", [13900]),
    ("14 thousand 2", [14200]), ("14 thousand 2 fifty", [14250]), ("14 thousand two", [14200]),
    ("14 thousand two fifty", [14250]), ("13 thousand five fifty", [13550]), ("13 thousand 5", [13500]),
    ("13 thousand 500", [13500]), ("13 thousand 9 hundred", [13900]), ("13 thousand 4 new tires", [13000]),
    ("13 thousand and 4 new tires", [13000]), ("13 thousand four new tires", [13000]),
    ("thirteen thousand four new tires", [13000]), ("thirteen thousand and four new tires", [13000]),
    ("fourteen thousand two tires", [14000]), ("14 thousand and 50", [14050]), ("14 point 2", [14.2]),
    ("14 point 2 k", [14200]), ("14 point 25 k", [14250]), ("$14 point 2 k", [14200]), ("two thousand five", [2500]),
    ("two thousand nineteen", [2019]), ("in two thousand nineteen", []), ("sixty two thousand miles", []),
    ("sixty-two thousand five hundred miles", []), ("62 thousand miles", []), ("sixty two thousand five miles", []),
    ("thirteen and a half", [13.5]), ("13 and a half", [13.5]), ("thirteen and a half thousand", [13500]),
    ("thirteen and three quarters", [13.75]), ("fourteen and a quarter", [14.25]), ("fourteen even", [14000]),
    ("14 even", [14000]), ("fourteen flat", [14000]), ("thirteen thousand even", [13000]),
    ("I have fourteen thousand two reasons", [14000]), ("ten thousand one", [10100]), ("13k5", [13500]),
    ("13,5", [13.5]), ("13-5", [13500]), ("thirteen-five", [13500]), ("nine thousand nine", [9900]),
    ("nine thousand nine hundred ninety nine", [9999]), ("nine thousand nine ninety nine", [9999]),
    ("thirteen thousand nine ninety five", [13995]), ("thirteen thousand nine hundred ninety five", [13995]),
    ("13 thousand 995", [13995]), ("fourteen thousand two hundred dollars", [14200]),
    ("fourteen thousand two dollars", [14200]), ("thirteen thousand three months", [13000]),
    ("fourteen thousand one last time", [14000, 1]), ("14 thousand one last time", [14000, 1]),
    ("I said fourteen thousand one more time", [14000]), ("fourteen thousand one", [14100]),
    ("fourteen thousand one fifty", [14150]), ("14 thousand one", [14100]), ("14 thousand 1", [14100]),
    ("14,200 out of pocket", [14200]), ("fourteen thousand twelve months", [14000]),
    ("fourteen thousand two years ago", [14000]), ("thirteen thousand five hundred two years ago", [13500]),
    ("fourteen thousand twenty four months", [14000]),
]

_SPOKEN["hundreds"] = [
    ("one point five k", [1500]), ("a thousand five", [1500]), ("a grand and a half", [1500]),
    ("one point five", [1.5]), ("a grand and a quarter", [1250]), ("one and a half grand", [1500]),
    ("two and a half thousand", [2500]), ("a thousand five fifty", [1550]), ("a thousand five hundred", [1500]),
    ("a thousand five hundred and fifty", [1550]), ("a thousand and five", [1005]), ("a thousand fifty", [1050]),
    ("a thousand and fifty", [1050]), ("15 hundred and 60", [1560]), ("1 grand and a half", [1500]),
    ("1.5 grand", [1500]), ("1.5k", [1500]), ("1 500", [1500]), ("1, 500", [1500]), ("twelve fifty", [1250]),
    ("fifteen hundred", [1500]), ("fifteen forty", [1540]), ("fifteen hundred and forty", [1540]), ("15 40", [1540]),
    ("fifteen hundred forty", [1540]), ("sixteen hundred", [1600]), ("six hundred", [600]),
    ("six hundred and fifty", [650]), ("a hundred and a half", [150]), ("two thousand", [2000]),
    ("two grand", [2000]), ("two k", [2000]), ("2k", [2000]), ("2 k", [2000]), ("two thousand two hundred", [2200]),
    ("two thousand two", [2200]), ("two thousand two fifty", [2250]), ("a thousand one", [1100]), ("three pages", []),
    ("500 words", []), ("5 rounds of revisions", []), ("10 images", []), ("two photos", []), ("900 square feet", []),
    ("900 sq ft", []), ("two baths", []), ("2 thousand 5", [2500]), ("one thousand two hundred", [1200]),
    ("one thousand two", [1200]), ("one thousand and two", [1002]),
    ("a thousand five hundred for a thousand words", [1500]), ("a grand and three quarters", [1750]),
    ("fifteen hundred eighteen months", [1500]), ("fifteen hundred 18 months", [1500]),
    ("15 hundred 18 months", [1500]), ("15 hundred and 18 months", [1500]), ("4.5 stars", []), ("1.5 out of 5", [5]),
    ("a thousand and fifty words", []), ("two hundred and fifty words", []), ("a hundred and twenty pages", []),
    ("fifteen hundred and twenty words", []), ("a thousand five hundred words", []), ("a thousand people", []),
    ("two thousand five hundred square feet", []), ("fifteen hundred square feet", []),
    ("two thousand twenty-five pages", [2000]), ("two thousand, twenty pages", [2000]),
    ("two and three quarters thousand", [2750]),
]


@pytest.mark.parametrize("scale", sorted(_SPOKEN))
def test_a_spoken_figure_is_the_figure_meant(scale):
    wrong = []
    for line, figures in _SPOKEN[scale]:
        read = [amount.value for amount in find_amounts(line, scale) if amount.kind != "other"]
        if read != figures:
            wrong.append(f"{line} -> {read}, not {figures}")
    assert not wrong


# ---------------------------------------------------------------------------
# What earns a step, and what only has the words in it
# ---------------------------------------------------------------------------

# A step of the price is earned by a reason. "I'm worried about the launch
# date" has the launch in it and is no plan for it; "do other cars have this
# problem?" is no other car to go to.
_EARNS, _EARNS_NOTHING = {}, {}

_EARNS["car", "cited_comps"] = """
Comparable Civics are selling for 13,500 to 14,200.
The comps are 13,500 to 14,200.
Similar cars go for about 13,900.
I've seen similar ones listed at 13,800.
Blue book is 13,900.
KBB says 13,700.
The listing says fifteen-five. Comparable Civics at this mileage are selling for thirteen-five to fourteen-two within fifty miles.
Another dealer has one for 13,900.
Same model, same miles, sold for 13,600 last week.
I did my research, and these go for 13,500 to 14,200.
Civics like this one are going for 14,000.
I found one listed for 13,750 across town.
Market value is 13,800.
The market price on these is around 14,000.
I've been looking at comps and they're around 13,800.
The same model with fewer miles was listed for 14,100.
My research says 13,500 to 14,200.
Two similar cars went for 13,900, so that's the going rate.
Listings near me show 13,650 for these.
Kelley Blue Book, KBB, puts it at 13,900.
A comparable car sold for 13,700 on Main Street.
""".strip().splitlines()
_EARNS_NOTHING["car", "cited_comps"] = """
Your ad says it's listed at 15,500.
It's listed at 15,500, right?
You have it listed for 15,500.
I saw your listing at 15,500.
Is this the same car from the ad for 15,500?
The going rate for a car wash is twenty dollars.
Comparable Civics are going for less than your 15,500.
It's listed at 15,500 and I'm offering 13,000.
Comparable Civics are cheaper.
Do you have any comps?
You listed it at 15,500, I'll give you 13,000.
Your listing had it at 15,500 last week.
Online it's listed at 15,500.
So the ad's listed at 15,500?
The listings are confusing.
Is it still listed at 15,500?
""".strip().splitlines()

_EARNS["car", "cash_today"] = """
I can pay cash today.
I've got cash.
I'm paying cash, so there's no financing to arrange and I can sign today.
If I pay cash today, can you do better?
I can buy it today.
I'll take it today if the price is right.
Cash in hand, right now.
I have the cash with me.
I brought a cashier's check.
I can sign today.
I can do cash.
Would cash today help?
I've got the money in cash right here.
I'm a cash buyer.
I'd sign today with a certified check.
Cash, today, no games.
I have cash in my pocket.
What if I paid cash?
I'm ready to pay cash this afternoon.
Is there any room if I pay cash?
""".strip().splitlines()
_EARNS_NOTHING["car", "cash_today"] = """
Cash is tight this month.
I'm a little short on cash.
I don't have cash on me.
I can't pay cash today.
My cash flow is a mess right now.
What time do you close today?
I'm strapped for cash.
Do you offer cash back?
I'm low on cash.
Cash is a problem for me.
I'm not paying cash.
I ran out of cash.
I wish I had cash.
I'm trying to save cash.
Can I get cash for my old car?
The cash machine was broken.
I don't carry cash.
I'd need time to get the cash together.
""".strip().splitlines()

_EARNS["car", "walk_away"] = """
I can walk away.
I'll walk.
I'm ready to walk.
I have two other cars to see this afternoon.
I'm looking at another Civic tomorrow.
There's another Civic across town.
I have other options.
There are other cars out there.
I've got another Civic lined up.
I'll keep looking.
I'll look elsewhere.
Another dealer has the same car.
I'll think about it.
Let me think about it.
I need to think about it.
I'll sleep on it.
I might pass on this one.
I'm seeing another car later.
I go and look at the two others I have lined up this afternoon.
I could buy another Civic.
I found another one for less.
I'll go with the other one I saw.
I'm also looking at a Corolla.
I have another car to look at.
I've got other cars to look at.
I'll take my business somewhere else.
If you can't do better I'll leave.
I'm considering another car.
I'll go see the others then.
I'll leave if that's your price.
Plenty of other Civics out there.
I'm going to look at another car after this.
I'm test driving another Civic at four.
I've seen other Civics for less.
I'm prepared to walk away if we can't agree.
Then I'm leaving.
I'll go to another dealer.
I can always buy somewhere else.
I'll keep shopping.
There are plenty of other cars I could buy.
Two other cars are on my list today.
I'd have to think about it.
What if I went to another dealer?
Should I look elsewhere?
Can you do 13,500, or do I go see the other cars on my list?
Why would I pay that when another dealer has it for less?
Did you know there are other Civics for less?
Honestly, I might just walk away.
Haven't I got other cars to see today?
I'm out. I'll leave.
There's another Civic in Springfield I like.
I'll sleep on it tonight.
""".strip().splitlines()
_EARNS_NOTHING["car", "walk_away"] = """
My wife drives another Civic.
Do you have any other cars in this price range?
What other options does it have?
I'll leave a five hundred dollar deposit today.
I'll leave you my number.
I'm leaving a deposit.
I'll walk around the car first.
I have another car at home.
I've got another car to trade in.
Do you sell other cars?
Is there another option for the color?
Does it come with other options?
I'll leave that up to you.
I won't walk away.
I'm not going to walk away over this.
Are there other cars on the lot?
I used to own another Civic.
What other cars do you have?
Are you selling other cars too?
I'll walk you through what I found.
I'm not looking at other cars.
Think about it, this is a fair price.
Did you sell any other cars this week?
Is this car better than the others?
My brother has another car just like it.
Have you driven other Civics?
I'll walk over and look at the tires.
I'm leaving it up to you.
I'll leave my old car here.
Do other cars have this problem?
Do you know if other cars come with a warranty?
Which of the other cars has the lowest miles?
Is this the car or is it another car?
How many other dealers do you own?
What's different about the other cars here?
I don't plan to walk away.
I'll leave you to it for a minute, I'm checking the tires.
""".strip().splitlines()

_EARNS["rent", "cited_comps"] = """
Comparable units are listing for 1,540.
Similar apartments nearby rent for 1,520 to 1,560.
I looked around, and places in the area go for 1,530.
Other buildings are listing two-bedrooms at 1,540.
The market rate is about 1,540.
The listings I found are 1,520 to 1,560.
""".strip().splitlines()
_EARNS_NOTHING["rent", "cited_comps"] = """
The notice says 1,624.
Other units in the building have new heaters.
My rent is 1,450 now.
The neighborhood is nice.
Is 1,624 the going rate in this area?
""".strip().splitlines()

_EARNS["rent", "payment_record"] = """
I've paid on time every month for two years.
I've never been late.
I've never missed a payment.
I haven't missed a payment in two years.
I always pay on time.
I've been a good tenant.
I've been a reliable tenant for two years.
I've not once been late.
Never late, not one time.
Look at my payment history.
My payment record is clean.
I've lived here for two years and never been late.
I've been here two years without a late payment.
I pay on time.
We have always paid on time.
You know I pay on time.
I've been on time every single month.
In two years I've never missed the rent.
I've been a great tenant, you said so yourself.
My rent has always been on time.
I always paid the rent.
Haven't I always paid on time?
Don't I always pay on time?
You've never had a late payment from me, and I've never missed one.
I've paid on time since day one.
""".strip().splitlines()
_EARNS_NOTHING["rent", "payment_record"] = """
I know I haven't always paid on time.
I couldn't pay on time last month.
The heater has been broken for two years.
I'd sign for two years.
What if I signed for two years?
Did the repair get done on time?
I didn't always pay on time.
I might not pay on time next month.
Two years ago the elevator broke.
I'm sorry I was late with the rent.
I paid late once.
Sorry about the late payment.
I'll try to pay on time.
The plumber never came on time.
I've been paying more every year.
Do most tenants pay on time?
I can't promise to pay on time.
Will the work be done on time?
""".strip().splitlines()

_EARNS["rent", "alternative"] = """
I have a viewing at another building on Saturday.
I'm looking at another apartment.
I could move out.
I'll move if I have to.
I've found a place for less.
I have other options.
I'm looking at other places.
Another building offered me 1,500.
I'd have to look elsewhere.
I'm ready to give notice.
I might not renew.
There's another apartment down the street I like.
I could rent somewhere else.
I've been looking at other apartments.
I've got a viewing on Saturday.
I may have to move out.
I looked at another place yesterday.
Another apartment offered 1,500.
I'd rather move than pay that.
I'll look somewhere else if it stays there.
I'm thinking of moving out.
What if I took the other apartment I saw?
I've got two other places to see this week.
My friend's building has another unit open for me.
Would you rather I move out?
""".strip().splitlines()
_EARNS_NOTHING["rent", "alternative"] = """
Are other units getting the same increase?
Do the other units have the same heater?
I don't want to move out.
I'm not moving out.
My neighbor moved out last month.
Did the tenant in the other apartment move out?
I'd rather not move out.
What other options do I have?
Is there another option?
Is there another unit in the building?
My sister lives in another building.
Which other units are empty?
Have you raised the other apartments too?
Moving out isn't an option for me.
Is the other building yours too?
How are the other units heated?
Does the other building have parking?
What happened to the other apartments?
When did the other tenants move out?
""".strip().splitlines()

_EARNS["rent", "longer_lease"] = """
What if I signed an 18-month lease?
I'd sign for eighteen months.
I could do a longer lease.
I'd sign for two years.
I'd consider a longer term.
Would a two-year lease help?
I'd take a longer lease for a lower rent.
Could we do eighteen months?
I'm happy to sign for 18 months.
How about a two-year lease?
""".strip().splitlines()
_EARNS_NOTHING["rent", "longer_lease"] = """
I don't want a longer lease.
I can't sign for eighteen months.
I've lived here for eighteen months.
I've been here 18 months.
My last lease was eighteen months.
I don't want to commit to 18 months.
I moved in 18 months ago.
""".strip().splitlines()

_EARNS["fee", "cited_contract"] = """
That's not in the contract.
The contract covers five pages.
That's outside the scope we agreed.
This isn't covered by the contract.
We signed for five pages.
This is new work.
That's additional work.
It's not part of what we signed.
We'd need a change order.
The agreement was five pages.
I don't think that's covered by the contract.
Three more pages is out of scope.
The statement of work says five pages.
That's beyond the scope.
The scope was five pages.
We agreed on five pages in the contract.
None of that is in the contract.
Three pages weren't part of the deal we signed.
That falls outside the contract.
This wasn't covered in the agreement.
""".strip().splitlines()
_EARNS_NOTHING["fee", "cited_contract"] = """
Yes, it's covered by the contract.
Sure, that's included in the contract.
It's all part of the scope anyway.
That's in the contract already, no problem.
Yes, that falls under the contract.
No problem, the contract covers that.
It's covered, it's in the contract already.
""".strip().splitlines()

_EARNS["fee", "gave_estimate"] = """
It's about twenty hours of extra work.
My rate is 75 an hour, and it's twenty hours.
That's 20 hours at my standard rate.
Here's an itemized estimate.
I estimated twenty hours.
I can give you a breakdown.
I charge 500 per page.
My hourly rate is 75.
Each page takes seven hours.
Roughly seven hours a page.
That's a lot of hours.
At my hourly rate that's 1,500.
I'd estimate twenty hours.
I can send you an estimate tonight.
It can't be done in less than twenty hours.
Twenty hours, give or take.
Would an itemized estimate help?
""".strip().splitlines()
_EARNS_NOTHING["fee", "gave_estimate"] = """
I don't have an estimate yet.
It'd be 500 words per page.
I haven't estimated it.
I'll send it over in a few hours.
What are your office hours?
I can't give you an estimate yet.
How many images per page?
I'm still in back-to-back calls for hours.
I haven't worked out the hours yet.
I've no estimate for you.
I'll get back to you in two hours.
What's your estimate of the traffic?
How long is your estimate good for?
I haven't put together an estimate.
""".strip().splitlines()

_EARNS["fee", "launch_plan"] = """
I can do two pages for launch and the third after.
We could phase it.
I can have them done before launch.
We won't miss the launch.
I'd keep the launch on schedule.
The third page can be a fast follow.
I can hit the launch date with two pages.
Let's do the blog after launch.
You'd still make the launch.
We can do this without delaying the launch.
I'll have the pages ready in time for launch.
Let's launch with two and add the third later.
I can finish everything before launch.
The launch won't slip.
We'll hit the launch, I promise.
I could stage it, blog after launch.
Could we phase it?
What if the third page came after launch?
How about two pages by launch and one after?
I can hold the launch date if we cut one page.
Two for launch, one after.
""".strip().splitlines()
_EARNS_NOTHING["fee", "launch_plan"] = """
We'd miss the launch date.
When's the launch date?
What do you need for launch?
That would delay the launch.
I can't make the launch date with three more pages.
The launch date will slip.
That pushes back the launch date.
What is the launch date again?
I can't get it done before launch.
I'm worried about the launch date.
Is the launch date fixed?
We'll never make the launch.
Your launch date is too tight.
When is launch?
That launch date scares me.
How firm is the launch date?
The launch slips if we add pages.
""".strip().splitlines()

_EARNS["fee", "alternative"] = """
I have another client waiting.
I've got other work lined up.
I could turn this down.
I'm fully booked next month.
I have another project starting.
I'd have to pass on this.
I can walk away from this.
I have another offer on the table.
Another client needs me that week.
I've got two other projects running.
I'd rather walk away than do it for free.
I'd have to turn this down.
What if another client books me first?
I've another project waiting for an answer.
I'd walk away before I'd work for free.
""".strip().splitlines()
_EARNS_NOTHING["fee", "alternative"] = """
I don't have any other work right now.
Is there another project after this one?
I won't walk away.
Did you ask another client?
Do you have other projects for me?
I'd never turn this down.
Did another client recommend me?
Are there other projects coming up?
Are you working on another project?
Was the other client happy?
""".strip().splitlines()


@pytest.mark.parametrize("key, move", sorted(_EARNS))
def test_a_reason_earns_its_step_and_words_that_only_look_like_one_do_not(key, move):
    logic = _logic(key)
    missed = [line for line in _EARNS[key, move] if move not in begin_turn(logic, initial_state(logic), line, 1).moves]
    given = [line for line in _EARNS_NOTHING[key, move] if move in begin_turn(logic, initial_state(logic), line, 1).moves]
    assert not missed and not given


def test_the_characters_own_figure_said_back_cites_nothing():
    # The sticker is Ray's ad. A price out of the range the comparables make
    # is no comparable, and one inside it is, whoever has said it as well.
    logic = _logic("car")
    for line, cited in (
        ("The listing says 15,500.", False), ("Comparable Civics are listed at 15,500.", False),
        ("Comparable Civics are listed at 13,900.", True),
        ("The listing says 15,500, and comparable Civics go for 13,900.", True),
    ):
        assert ("cited_comps" in begin_turn(logic, initial_state(logic), line, 1).moves) is cited, line
