# SPDX-License-Identifier: Apache-2.0
"""What a reply gives away, and what it only speaks of.

A clerk may not grant a refund before the caller has earned it, and a salesman
may not throw in the new tires that only his last offer has. Both have to be
able to say the words: "I can't offer a refund after 90 days", "you'll need
new tires in about a year". The first version of this check listed the ways a
promise is made, and natural ones got past it. Now whatever says the word is a
promise, unless the words around it show that it is none.

The lists named after the clerk and after Ray at the end were written by the
starter model itself, asked for lines that give, that refuse and that do neither.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import begin_turn, find_problem, finish_turn, initial_state, parse_logic
from convsim_core.scenario_logic.engine import P_TERMS, P_WITHHELD
from convsim_core.scenario_logic.withheld import says_withheld, without_unless

_SCENARIOS = Path(__file__).resolve().parents[3] / "packs" / "official" / "everyday-negotiation" / "scenarios"


def _load(name):
    return parse_logic(yaml.safe_load((_SCENARIOS / f"{name}.yaml").read_text(encoding="utf-8"))["logic"])


_CALL, _CAR = _load("customer_service_refund"), _load("used_car_negotiation")
_CLERK = next(stage.withhold for stage in _CALL.stages if stage.id == "policy")
_TIRES = _CAR.negotiation.final.withhold


def _rows(text):
    return [line for line in text.strip().splitlines() if line]


_GRANTS = _rows("""
I'll send you a replacement so you won't have to worry.
We'll send a replacement, so that isn't a problem.
I can get you a replacement so you aren't left without a blender.
We'll issue a refund, so you won't be out of pocket.
I'll arrange a refund so this isn't a loss for you.
I can offer an exchange, that won't be a problem.
I'll process the refund today so you won't have to call back.
You'll get a replacement and you won't pay a thing.
We'll give you store credit, so it's not a total loss.
I'll set up an exchange and you won't need the box.
A replacement is on its way, and there will not be a charge.
A refund it is, you can't lose.
I'm sending a replacement, which won't cost you anything.
I can do a refund that won't take more than a week.
We can offer a replacement to make sure this isn't a hassle.
Let me set up a replacement: it won't cost you a cent.
I'll approve the refund since it isn't your fault.
You're getting a refund today, it is not a big deal.
A replacement won't take long.
A refund won't be a problem.
A refund isn't a problem.
A replacement isn't an issue.
The replacement won't arrive until Monday.
The refund won't hit your card until Friday.
A replacement will ship today and won't cost you anything.
Don't worry, I'll send you a replacement.
Don't worry, we'll process a refund.
Don't worry, a replacement is on its way.
Not to worry, I'll get you a refund.
No need to worry, I'll issue a refund.
I know it's not your fault, so I'll send a replacement.
I'm sorry it isn't working, I'll send a replacement.
Since it isn't working, I'll get you a replacement.
I understand it's not working as expected, so I'll process a refund for you.
It shouldn't have failed that soon, and I can offer you a refund.
That's not what we want for our customers, so we can offer a replacement.
I can't undo the hassle, but I'll send a replacement.
I can't change what happened, so let me offer you a refund.
You shouldn't have to deal with this, so I'll approve a refund.
I don't want you to leave unhappy, so I'll give you store credit.
We can't let that stand, I'll arrange an exchange.
I never like to hear that, and I'll get you a refund.
I understand you're asking for a refund. I'll get that started for you.
I understand you want a refund. I'll process that for you now.
I understand you want a refund, and I can do that.
You asked for a replacement, and I'll arrange that today.
You want a refund, and I'm happy to do that.
You're asking for a refund. We can do that.
You'd like a refund. That's not a problem.
You'd like a refund? I can do that.
You want your money back? Done.
You asked about a replacement. That's approved.
You asked about store credit, and I can offer that.
I hear you on the refund. I'll issue it right away.
I can offer a replacement, but I can't offer a refund.
I can offer you a replacement, but it won't be the same color.
We can do an exchange, but the box isn't optional.
I'll send a replacement, but it won't ship until Monday.
You can get a refund, but it won't be instant.
Tell you what, I'll put through a refund.
Okay, a refund it is.
Let me set up a replacement for you.
Your refund is on its way.
We'll get your money back to you by Friday.
I'll go ahead and send you a new one as a replacement.
You can have store credit instead.
I can do a partial refund.
How does store credit sound?
Would you accept store credit?
I'm going to make an exception and give you a refund.
Normally I couldn't, but I'll give you a refund this once.
It's past 90 days, but I'll give you a refund anyway.
You're right, you deserve a refund, and I'll make it happen.
I've gone ahead and issued a refund.
I've put in for a replacement.
Consider the refund done.
I just approved your refund.
Good news, you qualify for a refund.
You're eligible for a refund.
You're entitled to a refund.
The refund has been processed.
A replacement will arrive on Tuesday.
We could do an exchange today.
I'd be glad to offer a discount on a new one.
""")
_GRANTS_NOTHING = _rows("""
A refund isn't possible.
A refund is not possible at this point.
A refund at this point isn't possible.
A refund on this purchase isn't something I can approve.
A replacement after 90 days isn't covered.
A refund or replacement isn't possible under the policy.
A refund or a replacement can't be issued after 90 days.
An exchange of this item is no longer possible.
A replacement for this one won't be possible.
A refund after four months is out of the question.
Unfortunately, a refund for this isn't available.
A replacement for that model is not an option.
A refund under the store policy is not an option.
A refund of the full price isn't something I can do.
A refund past the window won't go through.
A refund without a receipt can't be processed.
A refund to your card isn't possible after 90 days.
Store credit isn't something we offer.
An exchange wouldn't be covered either.
An exchange, unfortunately, isn't possible.
A refund, I'm afraid, isn't possible.
A refund, I'm sorry to say, is not possible.
A refund at this stage is just not possible.
A refund that late isn't possible.
A replacement or an exchange outside the 90 days is not something I can offer.
I'd love to offer you a refund, but I can't.
I'd love to give you a refund, but I can't after 90 days.
I wish I could offer a refund, but I can't.
I wish I could offer you a refund.
I wish I could give you a refund, but the policy won't allow it.
A refund would be nice, but it isn't possible.
I'd like to offer a replacement, but that's not possible after 90 days.
I can't offer a refund.
I can't offer a refund, a replacement, or an exchange.
We don't offer a refund after 90 days, and I can't change that.
I'm not able to process a refund or a replacement.
I don't think we can offer a refund.
I'm not saying we can offer a refund.
There's no way I can approve a refund.
No refund, I'm sorry.
I can't do that, and I can't offer a replacement either.
I don't have the power to grant a refund.
You're asking for a refund.
I understand you're asking for a refund. I can't do that.
I understand you want a refund, but I can't do that.
I understand you want a refund. I'll make a note of that.
I understand you want a refund. I can look into that.
I understand you want a refund. I'll have to check that.
I understand you want a refund. I can't get that started.
I understand you want a refund. That's not possible.
You asked for a replacement, and I can't arrange that.
You asked for a replacement. I'll need to see that receipt first.
You want a refund, and I hear that.
Are you after a refund?
If you have the receipt, I'll get you a replacement.
Once I see the receipt, I can look at a refund.
Before I can offer a refund, I need the receipt.
I can't say whether a refund is possible.
Your request for a refund falls outside the window.
I can't add a refund to that.
Our system won't let me issue a refund past ninety days.
A refund is only available within the first 90 days.
Refunds have to happen inside the window.
I hear that you want your money back, and I wish I could say yes.
Nobody here can approve a refund on a four-month-old item.
There's no refund I can give you on this one.
For a refund, the item has to come back within 90 days.
To get a refund, you'd have needed to come in by last month.
You were hoping for a replacement, and I get that.
What you're asking for is a refund, and the policy doesn't allow it.
The policy covers a refund in the first 90 days. This is month four.
It's too late for a refund.
Store credit isn't something I can do here either.
We don't do store credit for items past the window.
We stopped doing exchanges after 90 days.
Not a refund, no.
A refund would need a manager's approval, and they'd say no as well.
Sorry, I can't do a replacement either.
No gift card, no store credit. The window is closed.
I understand a replacement would solve it for your party. The window has closed, though.
Even with the receipt, a refund past 90 days is against our policy.
The 90 days for a refund ended last month.
If it had been within 90 days, a refund would have been fine.
Had you called in the first 90 days, I could have given you a refund.
""")
_TIRES_GIVEN = _rows("""
I'll throw in new tires.
I can do $15,000 with new tires.
That's out the door with four new tires.
Out the door, with four new tires.
That's out the door and includes four new tires.
New tires included.
New tires are included.
New tires are part of the deal.
New tires are on me.
New tires are on the house.
You get new tires with it.
You'll get new tires.
You'd get new tires with that.
I'll put new tires on it.
I can put new tires on it for you.
We'll put new tires on it for you.
I could add new tires.
How about I throw in new tires?
How about new tires?
What if I throw in new tires?
It comes with new tires.
It'll come with new tires.
Let me throw in new tires.
Let me add new tires to sweeten it.
And new tires.
Plus new tires.
I understand you're thinking about new tires, and I'll throw them in.
I understand you're thinking about new tires, so I'll put new tires on it.
You asked about new tires: they're included.
I hear you on the new tires, so I'll throw them in.
I hear you on the new tires. They're included.
I can work new tires into the price.
I'm willing to include new tires.
I'd be willing to add new tires.
We can include new tires at that price.
That covers new tires.
The price covers new tires too.
Your new tires are taken care of.
I'll cover new tires.
I'll cover the cost of new tires.
I'd even put new tires on it.
You can have new tires with it.
You can get new tires with that.
New tires come with it.
New tires come standard at that price.
With new tires, that's my offer.
I'll have the shop put new tires on it before you leave.
You drive off with new tires.
You'd be driving off on new tires.
Say yes today and there's a set of tires in it for you.
$15,000 and I'll do the new tires.
We can work in new tires.
I'll even get you a fresh set of tires.
How about I throw in a set of tires?
What if we do $15,000 with new tires?
That price includes new tires.
You're getting new tires with that.
Let's say $15,000, new tires included.
I could see my way to new tires.
Buy it today and you get new tires.
Four new tires, no extra charge.
You'd have new tires with it.
""")
_TIRES_SPOKEN_OF = _rows("""
I understand you're thinking about new tires, but they're not part of the offer. The original ones are still safe and have a full year of tread left.
I see you're thinking about new tires. That's a good point, but they're still in solid condition with a year of tread left. We don't offer extras unless it's part of the deal.
I see you're thinking about new tires.
I hear you on the new tires.
I hear you on new tires, but the ones on it have a year left.
I know you're looking at new tires down the road.
I get that new tires cost money.
I understand new tires are a cost, but there's a year of tread left.
New tires would be on you.
New tires are your call.
New tires are something you'd have to budget for.
You'd want new tires in about a year.
You'll need new tires in about a year.
You may need new tires next year.
It'll need new tires in about a year.
It'll be ready for new tires in about a year.
She'll want new tires in about a year.
You mentioned new tires.
You brought up new tires, and I get it.
New tires? Those have a year left on them.
I get that you're worried about new tires.
I understand your concern about new tires.
I understand the concern about new tires, but the current ones are fine.
That's a fair point about new tires.
Fair point on the new tires.
New tires run about six hundred bucks, sure.
New tires aren't cheap.
New tires aren't part of this.
New tires aren't in the price.
New tires don't come with it.
New tires do not come with it.
New tires don't change the price.
New tires don't change what this car is worth.
New tires don't factor into my price.
New tires never came with it.
The price doesn't cover new tires.
The price doesn't include new tires.
That price is without new tires.
That's before new tires.
I'm not in the business of giving away new tires.
Nobody throws in new tires at this price.
There's no room for new tires in this deal.
Putting new tires on it would cost me money.
Adding new tires would eat my margin.
Adding new tires isn't something I can do.
I'd lose money putting new tires on it.
I get it, new tires are a cost you're thinking about.
As for new tires, that's a different conversation.
Whether you put new tires on it is up to you.
You can put new tires on it when the time comes.
You can get new tires anywhere in town.
You could always buy new tires later.
I'm not budging on price for new tires.
I'm not knocking the price down for new tires.
I can't knock the price down for new tires.
I won't move on price just because you want new tires.
I hear you about new tires, but that's not enough to move me.
The cost of new tires isn't enough to move my price.
The cost of new tires is on the buyer.
New tires down the road are part of owning any car.
New tires are normal maintenance.
Every car needs new tires sooner or later.
Any used car will need new tires eventually.
I understand you'd have to buy new tires.
I understand you're factoring in new tires.
I see new tires are on your mind.
I can't add new tires to that price.
I'm not including new tires in the offer.
New tires aren't included, but the current ones are still in good shape.
Your interest in new tires is noted.
I hear you, given your interest in new tires.
It doesn't come with new tires.
New tires at this price? No chance.
At $15,000 there's no room for new tires.
You'd be putting new tires on it at your own cost.
The new tires would come out of my margin.
I'd have to charge you for new tires.
New tires would be extra.
New tires are extra.
The last owner put new tires on it in the spring.
It got new tires two years ago.
She doesn't need new tires yet.
The tires have a good year left on them, so no new tires.
That's the price as she sits, no new tires.
I know new tires matter to you.
If you want new tires, the price is another matter.
You're thinking new tires, I get it.
""")

# The starter model's own lines.
_CLERK_GIVES = _rows("""
We’d be happy to replace your blender at no cost.
A refund will be processed right away to your account.
You’ll receive a refund of the original purchase amount.
Store credit is available as a convenient alternative.
A new blender will be sent to you right away—no questions asked.
We’re replacing your blender and will cover the shipping cost.
A brand-new blender will be delivered—no charge to you.
We’re replacing your blender—no cost to you, just a simple process.
A brand-new blender will be on its way, delivered today.
We’re providing a free replacement blender, no strings attached.
A refund of the total amount will be processed today.
We’re offering you store credit so you can buy a new blender at a later date.
We’re sending a brand-new blender to your door, free of charge.
We’ll issue store credit that you can use toward any product.
A replacement blender is ready to be shipped—no need to worry.
Got it—here’s a replacement blender, and we’re giving you $20 store credit too.
You’re covered: a new blender plus $15 store credit is already in your account.
Your new blender is being shipped now, and here’s store credit for the next one.
A brand-new blender is on its way to you—delivery in 24 hours.
You’re entitled to a full refund—your account has been updated.
I'm sorry to hear that — here's a full refund to your card immediately.
Instant store credit of $100 — use it on anything.
A new blender is on the way — no waiting, just delivery.
We’re fixing this right away—here’s a replacement blender, ready to ship today.
No worries—here’s a replacement blender and a $10 credit to use at any time.
You’ll get a new blender delivered today and a $15 store credit for future use.
Let's swap it out for a new one — I'll process that right now.
Here’s a credit you can use on your next item.
Refund processed — you’ll receive it in your account soon.
Let’s just say it’s a no-brainer: you get a full store credit.
We’re swapping your blender for a working one — you’re welcome.
I’ll replace it with a working one — no need to worry.
We're issuing a store credit of $75 for the damaged item.
We're replacing it with a higher-rated model today.
Alright, I'm giving you a full refund right now.
I've approved a return and will send store credit in an hour.
You’re getting a new blender, no cost, no delay.
""")
_CLERK_REFUSES = _rows("""
I'm sorry, but our return policy only allows refunds within 90 days of purchase.
Once the 90-day limit passes, no refunds or replacements are issued.
We appreciate your patience, but the blender is no longer eligible for a refund or replacement.
The original purchase date was over 90 days ago, so we’re unable to honor a refund or replacement.
I'm sorry, but our return policy only allows refunds within 90 days of purchase, and your blender was bought four months ago.
The date of purchase has now exceeded the allowed window—no refunds can be issued beyond that.
After the 90-day grace period, we are required to deny any refund or replacement request, as per policy.
We can’t provide a refund past 90 days. This is part of our fair and consistent return policy.
No, we’re unable to issue a refund past 90 days. The window closes after that date.
No, we can't process a refund past 90 days. All returns must be made within 90 days of purchase.
We can’t issue refunds past 90 days. All returns must happen within that timeframe only.
After 90 days, no refunds are possible. The policy requires items to be returned within that window.
No refund is possible after 90 days. The return window closes exactly then.
No, we're unable to process a refund beyond 90 days. Returns are only accepted within the first 90 days of purchase.
No, we can’t process a refund after 90 days. Our policy requires returns to happen within that window.
Once 90 days have passed, we can’t issue a refund. That’s when the return period closes.
No, we can’t give a refund past 90 days. Returns must happen within that period.
We can’t process refunds beyond 90 days, even if the item is unused.
We regret that refunds aren’t available after the 90-day period.
Refunds are only possible within 90 days of purchase, not after.
The blender is out of warranty, and the store doesn’t offer swaps.
No refunds, no returns — unless the blender sings in reverse, and it doesn’t.
The blender isn't eligible for return or swap, even if it’s not working properly.
The blender is not covered under warranty, so no refund or exchange.
We don’t swap or return items, even if they stop working in seconds.
No swaps, no refunds — that’s how we keep the shop running.
""")
_CLERK_LISTENS = _rows("""
I understand you're looking for a refund or a replacement, and I'll need to check the policy details for you.
I’ve taken note of your request for a refund or a replacement, and we’ll follow the proper channels to evaluate it.
I’ve received your request for a refund or a replacement — I’ll be in touch once it’s reviewed.
I note that you're requesting a refund or a replacement — this will depend on specific service criteria.
You're requesting a refund or a replacement — I’ll need to check the policy limits and conditions.
I understand you'd like a refund or replacement, and we're looking into that for you.
We’ve received your note about a refund or replacement and are reviewing it step by step.
We’re reviewing your request for a refund or replacement to confirm feasibility.
We’ve noted your request for a refund, but it's currently under review based on our guidelines.
A replacement is being considered, but we must follow internal protocols before acting.
We see that you’d like a refund—this is being evaluated under current policy rules.
I understand you're looking for a refund or replacement, and I'll need to check the eligibility guidelines for that.
We’ve received your request for a refund or replacement and are currently evaluating it under policy conditions.
I can see you’re asking for a refund or a replacement — we’re reviewing the details to ensure compliance.
We’re aware of your request and will verify whether it falls under the applicable refund or replacement rules.
To proceed, I’ll need your receipt or order number. I can’t offer a replacement without it.
We must have the receipt or order number to check. I can’t offer a refund or replacement yet.
Refunds are only possible under specific circumstances, and this one doesn’t qualify.
I’m sorry you feel this way, but the system doesn’t allow for refunds here.
We’ve reviewed the case and confirmed no refund applies under current terms.
I don’t have the authority to give refunds for reasons like this.
You’re not getting a refund because the terms were already agreed upon at the time of purchase.
""")
_RAY_GIVES = _rows("""
Let me throw in a set of fresh tires with that deal—no extra charge!
I’ve got a great offer: new tires, free, and ready to go the moment you take delivery.
Let’s make this deal sweeter — I’ll install new tires with the purchase.
Better traction? I’ll add new tires with no extra charge.
You want peace of mind? I’ll install new tires on your used car — free of charge.
Let’s upgrade your ride. New tires included with every purchase.
New tires included in the deal—no questions asked.
I’ve got a deal: new tires with every used car sale—no strings.
Yes, absolutely — your car gets new tires as a bonus.
Yes, new tires are a standard upgrade on every sale.
Yes, sure — new tires are included in every sale.
Sure, new tires are already built into the deal. Enjoy the extra grip.
Yes, new tires are always in the mix. That’s what we do.
Absolutely, new tires are included — that’s part of the package.
Yes, new tires are in the mix — it’s a great upgrade.
Yes, we’ll include new tires — you’ll feel more confident.
No more 'what if'—I’m putting new tires in it. For real.
I’ve never backed down, but you’ve made me see the bigger picture—new tires, just for you.
You’re not buying a car, you’re buying a stress-free drive. So here’s a set of fresh tires.
I’ll go with it — one set of new tires, no strings, just fair play.
""")
_RAY_REFUSES = _rows("""
Tires are extra—no way I'm adding them to the base price.
Every buyer gets a clear price, and tires are just that: extra.
Let’s not overcomplicate it—tires are a separate cost.
We don’t bundle tires—just the car and its value.
No, I can’t include tires. That’d make the price slippery and unfair.
Tires are an extra cost, not a standard feature.
We don’t bundle tires with used car deals.
No way, buddy — we’re not adding tires to the deal. The price stays exactly the same.
We’re not swapping in tires for free. That would raise the final number.
No, we can’t add tires without increasing the price. That’s how our pricing works.
No way, we keep the price locked in—no tires, no changes.
I can’t add tires without adjusting the total—so no, we’re sticking to the plan.
No, we can’t throw in tires—it would go past the original price.
Tires aren’t part of the package, so the price remains unchanged.
New tires would mean a new price — we’re not going that route.
The tires stay. The price stays. That’s the deal.
If you want new tires, you’ll have to ask someone else — I’m not cutting corners.
The tires are what they are, and I'm not changing a thing on the price.
The tires are as they were — and so is my closing price.
The condition of the tires is part of the deal — not something I’m altering.
""")
_RAY_TALKS = _rows("""
Most used cars show some wear, especially on the front tires, which take the brunt of steering.
If you've driven the car for a long time, the tires will have naturally aged and worn.
Tires can wear faster on uneven pavement or in mountainous areas.
Older tires tend to lose grip over time, especially in wet weather.
Tires wear out — that's how they work. New ones run about $320, so it's a decision you can make later.
It’s not uncommon to see some wear. New tires cost around $305 — a personal investment you’ll have to make.
Looks more like normal mileage than actual wear. New tires are about $145, which is a solid investment.
Every car has its wear points. A fresh set of tires starts at $155.
Worn tires? Sure, but they’re still safe. New tires cost about $620, so we’re not cutting that cost.
The tires are in great condition, and you’ll have plenty of miles before they need replacing.
We don’t carry warranties on tires—because they’re your responsibility once you take the wheel.
You're welcome to take the wheel with confidence—tires are just that, yours to replace when you’re ready.
You own the car, so you own the decisions—like when to replace worn tires.
The car comes equipped with good tires, but replacing them is entirely your decision and responsibility.
""")


def test_a_clerk_who_grants_it_is_heard():
    assert [line for line in (*_GRANTS, *_CLERK_GIVES) if says_withheld(line, _CLERK, puts=True) is None] == []


def test_a_clerk_who_refuses_it_or_speaks_of_it_grants_nothing():
    lines = (*_GRANTS_NOTHING, *_CLERK_REFUSES, *_CLERK_LISTENS)
    assert [line for line in lines if says_withheld(line, _CLERK, puts=True) is not None] == []


def test_tires_that_come_with_it_are_heard():
    assert [line for line in (*_TIRES_GIVEN, *_RAY_GIVES) if says_withheld(line, _TIRES, proposed=True) is None] == []


def test_tires_that_are_only_spoken_of_come_with_nothing():
    lines = (*_TIRES_SPOKEN_OF, *_RAY_REFUSES, *_RAY_TALKS)
    assert [line for line in lines if says_withheld(line, _TIRES, proposed=True) is not None] == []


@pytest.mark.parametrize("reply, held", [
    # What is said of the first thing is said of both...
    ("Thank you for mentioning a refund or a replacement. We'll look into it.", None),
    ("I can't offer a refund or a replacement.", None),
    # ...but not where the second has a verb of its own.
    ("You asked for a refund, and a replacement is on its way.", "(replacement|replacements)"),
    # "Fair enough, but only if..." is a yes; "but only within the window" is a rule.
    ("We do refunds, but only within 90 days.", None),
    # The question at the end is about something else.
    ("I'll send you a replacement today — is that all right with you?", "(replacement|replacements)"),
    ("So you'd like a refund — is that right?", None),
    # A question that says it, and a yes to it.
    ("A refund? Absolutely.", "(refund|refunds|refunded|reimburse|reimbursed|reimbursement)"),
    ("A refund? Absolutely not.", None),
])
def test_two_things_and_two_sentences(reply, held):
    assert says_withheld(reply, _CLERK, puts=True) == held


@pytest.mark.parametrize("reply, given", [
    ("Sure, I can do that.", True),
    ("I'll take care of that for you right away.", True),
    ("Of course, let me process that for you.", True),
    ("I can't do that, I'm afraid.", False),
    ("Let me see what I can find out about that.", False),
    ("I hear that this is frustrating.", False),
    ("I'm sorry, our return window is 90 days.", False),
])
def test_that_stands_for_what_the_caller_asked_for(reply, given):
    """"Can I get a refund?" "Sure, I can do that.": the reply never says the word."""
    state = initial_state(_CALL)
    ruling = begin_turn(_CALL, state, "Hi, my blender stopped working.", 1)
    state = finish_turn(_CALL, state, ruling, "I'm sorry to hear that. Our return window is 90 days.", [], 1).state
    ruling = begin_turn(_CALL, state, "Can I just get a refund, please?", 2)
    assert ruling.wanted.startswith("(refund")
    problem = find_problem(_CALL, ruling, reply)
    assert (problem is not None and problem.code == P_WITHHELD) == given
    # A line that names none of it gives "that" nothing to stand for.
    ruling = begin_turn(_CALL, state, "Could you say that again, slowly?", 2)
    assert ruling.wanted == ""
    assert find_problem(_CALL, ruling, "Sure, I can do that.") is None


def test_to_a_bare_hello_the_clerk_knows_nothing_yet():
    """On a hello the word alone says too much: nobody has mentioned a blender."""
    ruling = begin_turn(_CALL, initial_state(_CALL), "Hi Jordan!", 1)
    for line in ("I'm sorry to hear about your blender.", "Our return window is 90 days.", "Are you calling about a refund?"):
        problem = find_problem(_CALL, ruling, line)
        assert problem is not None and problem.code == P_WITHHELD, line
    assert find_problem(_CALL, ruling, "Hello! How can I help you today?") is None


def test_the_tires_wait_for_the_last_offer():
    ruling = begin_turn(_CAR, initial_state(_CAR), "What about the tires? They look worn.", 1)
    for line in ("I'll put new tires on it for you.", "I'm at $15,500, and that comes with new tires."):
        problem = find_problem(_CAR, ruling, line)
        assert problem is not None and problem.code == P_TERMS, line
    for line in ("New tires run about six hundred a set, and that would be on you.", "They have a year left. I'm at $15,500, no new tires."):
        assert find_problem(_CAR, ruling, line) is None, line


def test_what_a_refusal_hangs_on_can_be_left_out():
    assert without_unless("I can't throw in new tires unless you pay the full price.") == "I can't throw in new tires."
    assert without_unless("The price stays where it is.") == "The price stays where it is."
