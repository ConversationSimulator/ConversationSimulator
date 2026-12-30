# SPDX-License-Identifier: Apache-2.0
"""What takes the figure on the table, what offers one, and what does neither.

A deal closed on a line that made none cannot be taken back, and a yes that
is not heard has the player saying it again to a character that repeats its
price. Both were found by playing ordinary lines by the hundred. "I'd like to
stay another year. Is there any flexibility on the rent?" signed the renewal
at the full increase. "I'll take the car. How much do you want for it?"
bought it at the sticker price. "Um, deal." did nothing. And asked "are you
offering $14,200?", a buyer who said "Yes, and that's my final offer" was
told once more what the car cost.
"""
from __future__ import annotations

import functools
from pathlib import Path
from typing import List, Sequence, Tuple

import pytest
import yaml

from convsim_core.scenario_logic import (
    ACCEPT, COUNTER, FINAL, begin_turn, finish_turn, initial_state, parse_logic,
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


_FIRST = {"car": ["Would you take 13,500?"], "rent": ["Would you take 1,500?"], "fee": ["I'd need 2,400."]}
#: What stands after that, in each scenario.
_STANDS = {"car": "15,000", "rent": "1,595", "fee": "600"}


# ---------------------------------------------------------------------------
# Staying is no signature
# ---------------------------------------------------------------------------

_WANTS_TO_STAY = _rows("""
I'd like to stay another year. Is there any flexibility on the rent?
I'd like to stay another year.
I want to stay another year. What can you do on the rent?
Thanks. I'd like to renew for another year. Is there any flexibility on the rent?
I'm happy to sign for a year.
I'd like another year.
I'd like to keep the current lease.
I'd like to stay for another year, what can you do for me?
I'd love to stay another year. Can we talk about the rent?
I'd like to renew for one year.
I want to renew my lease for another year.
I'd like to stay on the twelve month lease. What's the best rent you can do?
We'd like to stay another year.
I'm going to stay another year.
I plan to stay another year.
I'd prefer a twelve month lease.
I'd like to sign for twelve months.
I want the one year lease.
I'm looking to stay another year.
I'm hoping to stay another year. Can you help me with the rent?
I'd like to stay another year, please. The increase seems steep.
I'll stay another year.
I'd like to renew for another year. Can we talk about the increase?
I want to renew for a year. The increase is a lot, though.
I'd like to renew for a year. That increase is a lot.
I'm happy to renew for a year. I'm just asking about the rent.
I'm happy to stay another year. The rent is the issue.
I'd like to stay another year. My concern is the rent.
I'd like to stay another year. The rent increase worries me.
I'd like to stay another year. Can you help me out?
I'd like to stay another year. What are my options?
I'd like to stay another year. How do we get there?
I'd like to stay another year. I've always paid on time.
I'd like to stay another year. Similar units go for 1,540.
I'd like to stay another year. I just can't afford 1,624.
I want to stay another year. I love it here.
I'd like to stay for another twelve months. What's the best rent you can do?
I'd like to sign for another year. What would the rent be?
I want to sign for another year. What's the lowest rent you can offer?
I'm going to stay for another year. What rent are we talking about?
I'm going to renew for a year. Is the rent negotiable?
I'd like the twelve month lease. What's the rent on that?
I'd like the 12-month lease. Can you do better on the rent?
I want the twelve-month lease. Is that rent negotiable?
I'd like to keep the current lease. Is that possible?
I'd like to keep my current lease terms. Is that possible?
I want to keep the current lease. Why does it have to change?
I'd like to go with the shorter lease. What's the rent on it?
I'd prefer to stay a year. Can you do 1,540?
I'll stay another year at 1,540.
I'll stay another year if the rent is right.
I'll stay another year if you come down.
I'd stay another year at the right price.
I'd stay another year for less.
I'd gladly stay another year at a fair rent.
I'd sign for a year at 1,540.
I'd sign for a year if you brought it down.
Can I stay another year?
Could I stay another year at the old rent?
I'd like to stay another year at the current rent.
I'd like to stay another year at my current rent.
I want to stay another year at the same rent.
I'd like to renew for a year at the same rent.
I'd like to renew for a year at the old rent.
I'd like to renew for another year at a fair price.
I'd like to renew for another year at a lower rent.
I'd like to renew for another year, at less.
I'd like to renew for one year at 1,450.
I'd like to keep the current rent.
I'd like to keep my current rent.
I'd like to stay at the current rent.
I'd like to stay at my current rent.
I want to stay at the same rent.
I want to stay at this rent.
I'd like to stay here. What can you do on the rent?
I'd like to renew. What can you do on the rent?
I'd like to renew my lease.
I'd like to renew the lease.
I want to renew the lease.
I want to renew my lease.
I want to sign the lease. The rent is the problem.
I'd like to sign the renewal. The rent is the only thing.
I'd like to sign the lease. What's the best you can do?
I'm happy to sign the lease. We just need to agree on the rent.
I'm happy to sign today. We just need to agree on the rent.
I'm ready to sign for a year. What's your best number?
I'm ready to sign for a year. Is there any flexibility?
I'm willing to sign for a year. Is there any flexibility?
I'm willing to commit to another year. Is there any flexibility?
I can commit to another year. What would that get me?
We could do another year. What would the rent be?
What if I stay another year?
What if I sign for a year?
How about another year at 1,540?
How about a year at 1,540?
So for another year it's 1,624?
And for a year, what's the rent?
A year is fine. It's the rent I want to talk about.
Twelve months is fine. It's the rent I want to talk about.
The year is fine, the rent isn't.
Another year sounds good. The rent doesn't.
Another year sounds good. What about the rent?
A twelve-month lease is what I want. What about the rent?
Twelve months suits me. What about the rent?
Twelve months would be perfect. Is there any flexibility on the rent?
One year is perfect for me. Can we talk about the rent?
One year works for me. Can we talk about the rent?
I'd rather do a one year lease. Can we talk about the rent?
I'd rather sign for one year. What rent can you give me?
I'd rather stay a year. What rent can you give me?
I was planning to stay another year. What rent can you give me?
""")


@pytest.mark.parametrize("before", [
    [], ["Good morning. I got the renewal letter."], ["Good morning. I got the renewal letter.", "The increase seems steep. Can you do any better?"],
])
def test_a_tenant_who_wants_to_stay_has_signed_nothing(before):
    assert [line for line in _WANTS_TO_STAY if _play("rent", [*before, line])[0].kind == ACCEPT] == []


# ---------------------------------------------------------------------------
# Keen, with the price still open
# ---------------------------------------------------------------------------

_KEEN = {
    "car": ["I'll take it.", "I'll take the car.", "I'll buy it.", "Deal.", "Okay, deal.", "I'll take the Civic."],
    "rent": ["I'll take it.", "I'll sign.", "I'll renew.", "I'll stay.", "Deal.", "I'll take the lease.", "I'll sign the lease.", "I'll take the renewal."],
    "fee": ["I'll do it.", "I'll take the job.", "I'll take the work.", "I'll take it on.", "I'm in.", "Deal.", "Okay, deal.", "Sure, I'll do it.", "Count me in.", "I'll do the pages.", "Okay.", "Sure.", "Yes."],
}
_CAR_PRICE_OPEN = _rows("""
What's your best price?
What's the best price you can do?
What's the lowest you'd go?
Is the price negotiable?
Is the price firm?
Is that your best price?
Is that the best you can do?
Is there any wiggle room?
Is there any room on the price?
Is there any flexibility?
Any flexibility on the price?
Any wiggle room?
Any room to move?
What's the price?
What's the price again?
How much?
How much is it?
How much do you want?
How much are you asking?
How much would it be?
What are you asking?
What do you want for it?
What would you take for it?
What will it cost me?
What does it cost?
What's it going to cost me?
Can you do better on the price?
Can you do any better?
Can you do better?
Can you come down a bit?
Can you come down on the price?
Can you lower the price?
Can you knock something off?
Can you give me a discount?
Can you help me out on the price?
Can you work with me on the price?
Can we talk about the price?
Can we talk price?
Can we negotiate the price?
Can we work on the price?
Could you do something about the price?
Could we work something out on the price?
Would you come down at all?
Would you take less?
Would you go lower?
Would you consider a lower price?
What can you do on the price?
What can you do for me?
Now, about the price?
So what about the price?
But what about the price?
What about a discount?
Do you have any room?
Do we have to stick to that price?
Now let's talk price.
Let's talk about the price.
Let's talk numbers.
Now we just need a price.
We just need to agree on a price.
We still need to agree on the price.
If the price is right.
If you come down.
If you can do better on the price.
As long as the price is right.
Just not at that price.
But not for that much.
But not at that price.
But the price has to come down.
But the price is too high.
The price is too high though.
""")
_RENT_OPEN = _rows("""
Is the rent negotiable?
Is there any flexibility on the rent?
Is that the best rent you can do?
What's the rent?
What would the rent be?
What's the lowest rent you can offer?
How much is the rent?
Can you do better on the rent?
Can you lower the rent?
Can you do anything about the increase?
Can we talk about the rent?
Can we talk about the increase?
Can we negotiate the rent?
What can you do on the rent?
What about the increase?
Would you go lower?
Why is the increase so high?
Does the rent have to go up?
Is the increase necessary?
Let's talk about the rent.
We just need to agree on the rent.
If the rent is right.
If you lower the rent.
Just not at that rent.
But not at that rent.
But the rent is too high.
""")
_FEE_OPEN = _rows("""
What does it pay?
What do you pay?
What are you paying?
What's the pay?
What's the fee?
What's the budget?
What's your budget?
How much?
How much does it pay?
How much are you paying?
How much can you pay?
How much will I get?
How much do I get?
What do I get?
What do I get for it?
What's in it for me?
What's it worth to you?
What are you offering?
What can you offer?
What rate?
What's the rate?
At what rate?
For how much?
For what price?
Is there a budget for it?
Is there any money in it?
Is it paid?
Is this paid?
Do I get paid for it?
Are you paying for it?
Will I be paid extra?
Do you pay extra for that?
What's the extra fee?
What about the money?
What about my fee?
Let's talk about the fee.
Let's talk money.
We need to talk about the fee.
We just need to agree on a fee.
For a fee.
For the right price.
If you pay me.
If the money's right.
As long as I get paid.
But it'll cost you.
But it costs extra.
But not for free.
But I need to be paid.
""")
_OPEN = {"car": _CAR_PRICE_OPEN, "rent": _RENT_OPEN, "fee": _FEE_OPEN}


@pytest.mark.parametrize("key", list(_KEEN))
def test_a_yes_with_the_price_still_open_closes_nothing(key):
    closed = []
    for before in ([], [*_FIRST[key], "Is that so?"]):
        for number, question in enumerate(_OPEN[key]):
            # Every question after two of the yeses, and every yes after a good many questions.
            for head in {_KEEN[key][number % len(_KEEN[key])], _KEEN[key][(number + 3) % len(_KEEN[key])]}:
                line = f"{head} {question}"
                if _play(key, [*before, line])[0].kind == ACCEPT:
                    closed.append(line)
    assert closed == []


def test_it_is_asked_about_instead():
    for line in ("I'll take the car. How much do you want for it?", "Deal. Now let's talk about the price."):
        ruling, _ = _play("car", [*_FIRST["car"], line])
        assert ruling.kind != ACCEPT and ruling.asks_deal == 15000, line
        assert "$15,000" in ruling.fallback and "deal" in ruling.fallback.lower()


# ---------------------------------------------------------------------------
# A yes
# ---------------------------------------------------------------------------

#: To "so do we have a deal at $15,000?".
_CLOSES = _rows("""
Um, yes.
Uh, yeah.
Um yeah.
Um, okay.
Well, yes.
Well, okay.
Well okay then.
Oh, okay.
Oh okay, sure.
Hm, alright.
Ah, sure.
Erm, yes.
So yes.
Yeah, um, deal.
Uh, deal.
Um, sure, why not.
Yeah, we do.
Yes, we've got a deal.
Yes, we got a deal.
Yes, it's a deal.
Yes, you do.
You do.
Yes, let's do that.
Yes, definitely.
Yes, absolutely.
Yes, of course.
Yes, okay.
Yes yes.
Yeah yeah okay.
Yes, I'll take that.
That's a deal.
Yes, at that price.
Yes, at that price it's a deal.
At that price, yes.
15,000, yes.
15,000, okay.
15,000 it is.
15,000 is fine.
15,000 works.
15,000 works for me.
Yes, 15,000 works.
Yes, 15,000 is fine.
Yes, 15,000 is okay.
Yes, we have a deal at 15,000.
We have a deal at 15,000.
We have a deal.
We've got a deal.
""")
#: Half a yes, and the character asks once more.
_ASKED_ONCE_MORE = _rows("""
Yes, I think we do.
Yes, I think so.
Yes, I'd say so.
Yes, let's.
Yes, that's a yes.
Yes to 15,000.
""")


@pytest.mark.parametrize("key", list(_FIRST))
def test_an_ordinary_yes_to_the_deal_closes_it(key):
    before = [*_FIRST[key], "Okay."]
    assert _play(key, before)[0].asks_deal is not None
    lines = [line.replace("15,000", _STANDS[key]) for line in _CLOSES]
    assert [line for line in lines if _play(key, [*before, line])[0].kind != ACCEPT] == []
    for line in _ASKED_ONCE_MORE:
        ruling, _ = _play(key, [*before, line.replace("15,000", _STANDS[key])])
        assert ruling.kind != ACCEPT and ruling.asks_deal is not None, line


@pytest.mark.parametrize("key", list(_FIRST))
def test_a_yes_that_is_itself_a_question_is_asked_about_once_more(key):
    """"Yes?" is what somebody says who has not caught the question."""
    before = [*_FIRST[key], "Okay."]
    for line in ("Yes?", "Yeah?", "Okay?", "Sure?", "Deal?", "Uh, yes?", "Yes, okay?", "Deal, right?"):
        ruling, _ = _play(key, [*before, line])
        assert ruling.kind != ACCEPT and ruling.asks_deal is not None, line
    # A question about something else, after a yes, takes nothing back.
    for line in ("Yes. Where do I sign?", "Yes, when can we start?", "Yes!", "Deal. What happens next?"):
        assert _play(key, [*before, line])[0].kind == ACCEPT, line


#: With nobody having asked.
_TAKES_IT = _rows("""
Um, deal.
Uh, deal.
Um, I'll take it.
Uh, I'll take it.
uh okay i'll take it
um yeah i'll take it
um yeah deal
yeah um okay deal
Okay um, I'll take it.
You know what, deal.
You know what, I'll take it.
You know what? Deal.
Well, deal.
Oh, what the heck, deal.
Alright, you've got a deal.
Alright Ray, you've got a deal.
Okay Ray, you've got yourself a deal.
You've got yourself a deal.
You've got yourself a deal, Ray.
Ray, you've got a deal.
Ray, deal.
It's a deal, Ray.
Okay, we have a deal.
Okay, we've got a deal.
Then we have a deal.
Then we've got a deal.
Sounds like we have a deal.
I think we have a deal.
Looks like we've got a deal.
I'd say we have a deal.
Okay. Deal.
Okay, that's a deal.
Consider it a deal.
Consider it done.
Consider it sold.
I'll accept that.
I accept your offer.
I accept your price.
I accept the offer.
I accept that offer.
I'll accept your offer.
I accept, thank you.
Offer accepted.
Fine, I accept.
I agree to that price.
I agree to 15,000.
Let's go with 15,000.
Let's go with your price.
I'll pay 15,000.
I'll pay that.
I'll pay it.
I'll pay your price.
I'll give you the 15,000.
I'll do 15,000.
I'll take it for 15,000.
I'll take it at 15,000.
Okay, 15,000 it is.
15,000, deal.
Deal at 15,000.
15,000 and we have a deal.
15,000, and you've got a deal.
Okay, 15,000 then.
15,000 it is then.
Let's shake on that.
Let's shake hands.
Let's shake on 15,000.
Where do I sign?
Show me where to sign.
Let's sign.
Let's sign the papers.
Let's do the paperwork.
Let's get the paperwork started.
Let's write it up.
Draw up the papers.
Sold!
Sold, to me.
Okay, okay, you win. Deal.
Let's close the deal.
I'll buy it at that price.
""")
_LEANS_THAT_WAY = _rows("""
Hmm, deal.
Okay, I agree to that.
I'll agree to that.
I'll go with that.
I'll go for that.
I'll go for it.
Let's go with that.
Write it up.
Write it up, Ray.
Get the papers ready.
I'm sold.
You sold me.
You've sold me.
You've convinced me.
You twisted my arm.
Okay, you win.
You win, Ray.
Alright, I'm in.
Count me in.
Let's make it happen.
Let's get it done.
Let's close it.
Let's close this.
Let's wrap it up.
We're good.
We're good to go.
I'll buy it.
I want it.
I'll have it.
""")


def test_the_offer_is_taken_out_of_the_blue():
    assert [line for line in _TAKES_IT if _play("car", [*_FIRST["car"], line])[0].kind != ACCEPT] == []
    for line in _LEANS_THAT_WAY:
        ruling, _ = _play("car", [*_FIRST["car"], line])
        assert ruling.kind != ACCEPT and ruling.asks_deal == 15000, line


#: To "are you offering $14,200?".
_OFFERS_IT = _rows("""
Yes.
Yes, I am.
I am.
Yes I am.
Yep.
Yeah.
Yes, that's my offer.
That's my offer.
That's right.
Right.
Correct.
Exactly.
Sure.
Yes, 14,200.
Yep, 14,200.
14,200, yes.
Yes, I'm offering 14,200.
I'm offering 14,200.
I'll offer 14,200.
Yes, that's what I'm offering.
That's what I'm offering.
Yes, I'd pay that.
I'd pay that.
Yes, I'd give you that.
Yes, for sure.
Yes, if you'll take it.
Yes, would you take it?
Yes, would you?
I guess I am.
I guess so.
Yeah, I guess.
I suppose I am.
Yes, I can do that.
Yes, I could do that.
Um, yes.
Well, yes.
Yes, cash.
Yes, today.
Yes, and that's my final offer.
Yes, but that's my limit.
Yes, that's as high as I can go.
Yes, that's the most I can do.
Yes, that's all I have.
Yes, and that's as high as I go.
Yes. Not a penny more.
Yes, 14,200, and not a penny more.
Yes, 14,200 cash.
Yes, that's right, 14,200.
Yes, 14,200 today.
Yes. Does it have a spare tire?
Yes, does that work for you?
Yes, what do you say?
Yes, I'm offering that today.
Yes, I think that's fair.
Yes, I can do that today.
Yes, that's what I can do.
Yes, that's what I have.
Yes, I can't go any higher.
Yes, that's my number.
That's my number.
That's as high as I can go.
That's all I've got.
That's my final offer.
Yeah, 14,200 and we're done.
Yeah, 14,200 sounds right.
Yes Ray, that's my offer.
Yes, sir.
Yes, please.
Yes, thanks.
Yes, I'm serious.
Yes, cash today.
I'd do that.
I could do that.
I can do that.
Yeah, sure, that's what I'm offering.
Yes I'm offering 14,200 for the car.
""")
_OFFERS_NOTHING = _rows("""
No.
No, I'm not.
Not anymore.
Yes, but not with those tires.
Yes, if you throw in new tires.
Yes, if you put new tires on it.
Yes, with new tires.
Yes, I was, before I saw the tires.
I was, before I saw the tires.
Yes, that's what my neighbor paid.
Yes, 13,000.
Yes, make it 13,000.
Well, no.
Maybe.
Maybe not.
I might be.
Yeah, right.
I'd have to think about it.
Let me think about it.
Yes, wait, no.
Yes, actually, no.
Yes, but I need to talk to my wife.
Are you?
What if I did?
Would you take it?
It depends.
Depends on the tires.
What's your best price?
Does it have a spare tire?
That's what my neighbor paid.
I'd pay that for a newer one.
I'd pay that if it had new tires.
I'd never pay that.
I wouldn't pay that.
That's too much.
That's not my offer.
That's not what I said.
I can't do that.
I'd rather not.
That's your number, not mine.
""")
_ASKED_WHETHER = {
    "car": (["I was thinking 14,200 before I saw the tires"], 14200, "13,000"),
    "fee": (["I'd need 2,400.", "I was thinking 1,000 before I counted the hours"], 1000, "1,800"),
}


@pytest.mark.parametrize("key", list(_ASKED_WHETHER))
def test_an_offer_asked_about_is_confirmed_in_whatever_words(key):
    before, figure, other = _ASKED_WHETHER[key]
    assert _play(key, before)[0].asks == figure
    missed, wrong = [], []
    for line in _OFFERS_IT:
        if key == "fee" and line in ("Yes, 14,200 cash.", "Yes, 14,200 today."):
            continue  # Paid today is one thing more to ask of a client, and is asked about.
        offer = _play(key, [*before, line.replace("14,200", f"{figure:,}")])[0].offer
        if offer is None or offer.value != figure:
            missed.append(line)
    for line in _OFFERS_NOTHING:
        offer = _play(key, [*before, line.replace("13,000", other)])[0].offer
        if offer is not None and offer.value == figure:
            wrong.append(line)
    assert (missed, wrong) == ([], [])


def test_a_yes_to_another_question_offers_nothing():
    # "You mentioned $14,200. Are you paying cash?" asks nothing about the figure.
    logic = _logic("car")
    _, state = _play("car", ["Would you take 13,000?", "A dealer across town has one for 13,900."])
    ruling = begin_turn(logic, state, "I was thinking 14,200 before I saw the tires", 3)
    assert ruling.asks == 14200
    for reply, taken in (
        ("You mentioned $14,200. Are you paying cash?", False),
        ("You said $14,200. Would you want to drive it first?", False),
        ("You mentioned $14,200. Is that your offer?", True),
        ("Are you offering $14,200?", True),
    ):
        after = finish_turn(logic, state, ruling, reply, []).state
        offer = begin_turn(logic, after, "Yes.", 4).offer
        assert (offer is not None and offer.value == 14200) is taken, reply


# ---------------------------------------------------------------------------
# What earns nothing
# ---------------------------------------------------------------------------

_NOTHING_FOR_THE_CAR = _rows("""
My wife says 14,000.
The bank offered me 14,000.
The bank gave me 14,000.
The bank said I can borrow 14,000.
My loan officer said 14,000.
I paid 14,000 for my last car.
I sold my old truck for 14,000.
My roof cost me 14,000.
I spent 14,000 on my kitchen.
It's only worth 13,500.
I'm telling you, it's worth 13,500.
I was hoping for a better number around 14,000.
13,500 gets you a signature today.
I got approved for 14,000.
My dad gave me 14,000 for this.
I've saved 14,000 for a car.
I owe 14,000 on my student loans.
My brother owes me 14,000.
My insurance paid out 14,000 for the old one.
They gave me 14,000 for my trade-in.
Insurance gave me 13,900 for the wreck.
The bank quoted me 14,000 at six percent.
I make 14,000 a quarter.
It has 41,000 miles on it, right?
How many miles is it again, 41,000?
The last one I had went 140,000 miles.
I told my wife I'd spend 14,000.
I told you 13,500.
You told me 15,000.
You said it was 15,000.
So it's 15,000 now?
I don't have 15,000.
I haven't got 15,000 lying around.
That's 15,000 more than I have.
Sorry, did you say 15,000?
So 13,500 is a no?
Why not 13,500?
What's wrong with 13,500?
Is 13,500 really that far off?
My budget is 13,500 and that's it.
My number is still 13,500.
Still 13,500.
Like I said, 13,500.
I said 13,500 and I meant it.
13,500 is a fair price.
13,500 is my final offer.
I think 13,500 is reasonable for a 2019.
I'll be honest, 13,500 is what I've got.
Okay but 13,500 is really all I can do.
You'd still make money at 13,500.
Come on, 13,500, what do you say?
Nobody would pay 15,000 for this.
Nobody pays 15,000 for a Civic.
Who pays 15,000 for a Civic?
I wouldn't pay 15,000 for a Civic.
A new one is only 24,000.
New ones start at 24,000.
I saw this one listed at 15,500 online.
Your website says 15,500.
The sticker says 15,500.
The one next to it is 16,500.
How much is that red one over there, 14,000?
Is the blue one 14,000?
What's the monthly on 15,000?
What would 15,000 be with tax?
How much with tax and title?
Does 15,000 include tax?
Is there a doc fee on top of the 15,000?
Hi Ray, nice to meet you.
How are you doing today?
Nice weather today.
Is it a one-owner car?
What color is it?
How many miles does it have?
Has it ever been in an accident?
Does the AC work?
What year is it again?
Can I see the CarFax?
Can I take it for a test drive?
Can I drive it today?
Do you take cash?
Do you take cash or card?
Do you take checks?
Do you offer financing?
What are your hours today?
Are you open tomorrow?
What time do you close today?
How long have you been here?
Have you sold a lot of these today?
Did you sell any cars today?
Are you having a good day today?
How much cash back do I get?
What's the best price you can do today?
What can you do for me today?
Is that the best you can do today?
Is there anything you can do on the price today?
How much would it cost me today?
What's the price today?
Who owned it before?
Did the last owner pay cash?
My brother paid cash for his car.
The last guy paid cash.
I wish I could pay cash today.
I can't pay cash today.
I don't have the cash today.
I need to get cash first.
I'd have to go to the bank first.
I'm not going to walk away.
I don't want to walk away from this.
I'd hate to walk away from this one.
It'd be hard to walk away from this one.
I'd be crazy to walk away from this.
I'd rather buy here than go to another dealer.
I'm not looking at any other cars.
I haven't looked at any other cars.
I haven't been to any other dealers.
I don't want to go to another dealer.
I don't want to look around any more.
I'm done looking around, I like this one.
I'm tired of shopping around.
This is the only one I'm looking at.
I'm not in the market for a different car.
I really love this car.
I really need a car.
I need this car for work.
My old car died last week.
My car broke down yesterday.
I'm desperate, I need a car by Monday.
Please, can you help me out?
Come on, Ray.
That's too much.
That's a lot of money.
That's more than I wanted to spend.
Hmm, I don't know.
Let me think.
I'm not sure.
Hold on a second.
What else can you tell me about it?
Can you throw in floor mats?
Can you throw in new tires?
The tires look worn.
There's a scratch on the bumper.
There's a dent on the door.
It smells like smoke.
It needs new brakes.
The brakes squeak.
What's the warranty?
Is the warranty transferable?
How is it on gas?
Does it have bluetooth?
My wife would love this color.
My kids would love it.
Can you do better?
Can you come down a little?
Is there any wiggle room?
Are you flexible on price?
What's your bottom line?
What's the lowest you'll go?
What do you need to get for it?
How long has it been on the lot?
Has there been much interest in it?
Are other people looking at it?
Is anybody else interested?
Do you get a lot of buyers in here?
What did you pay for it?
How much did you pay at auction?
What's your commission?
I'm not here to waste your time.
I don't want to waste your time.
I'm not trying to lowball you.
I'm just looking today.
I'm just browsing.
I just got here.
I came in on the bus.
I walked here.
I drove here in my friend's car.
Let me call my wife.
Let me ask my wife.
Give me a minute.
I'll be right back.
Where's the bathroom?
Can I get a coffee?
Is that your dog?
""")
_NOTHING_FOR_THE_RENT = _rows("""
My car payment is 450.
My car payment is 400 a month.
I pay 1,500 for daycare.
Daycare costs me 1,500 a month.
My daycare is 1,540 a month.
My wife says 1,550.
My wife said no more than 1,550.
My roommate thinks 1,550 is fair.
My partner and I agreed on 1,550.
We agreed on 1,550 at home.
I told my wife 1,550.
I promised my wife I'd get 1,550.
My take-home is 3,000 a month.
I bring home 3,100 a month.
I earn 1,550 a week.
My paycheck is 1,550.
My unemployment is 1,540 a month.
My pension is 1,540 a month.
My student loan is 1,500 a month.
I owe 1,540 on my credit card.
I got a bill for 1,540 from the hospital.
The vet charged me 1,540.
My dentist charged me 1,540.
The mechanic charged me 1,540.
The mechanic wanted 1,540 to fix my car.
They charged me 1,540 for the tow.
The movers quoted me 1,540.
The movers want 1,540.
A plumber quoted me 1,540 for the pipes you never fixed.
I spent 1,540 fixing this place up.
I spent 1,540 on that new floor.
I paid 1,540 for the new carpet myself.
The new fridge cost me 1,540.
My last place was 1,100.
My last apartment cost 1,100.
My old place was 1,200 a month.
I used to pay 1,200 at my old place.
I used to pay 1,380 here.
I was paying 1,380 when I moved in.
You charged me 1,380 when I moved in.
It was 1,450 last year.
The rent was 1,450 last year.
The rent is 1,450 now.
Right now it's 1,450.
You told me 1,500 last time.
You told me it would stay at 1,450.
You said 1,595.
You just said 1,595.
You offered 1,595.
So it's 1,595 now?
So now it's 1,595?
1,595 is still a lot.
1,595 is more than I can pay.
1,595 is too much.
I can't pay 1,595.
I can't do 1,595.
I don't have 1,595.
It's not worth 1,595.
This place isn't worth 1,595.
It's only worth 1,500.
This place is worth 1,500.
This place is worth 1,500 at most.
I'm telling you, it's worth 1,500.
To me it's worth 1,500.
It's worth 1,500 to me.
1,500 gets you a signature today.
1,500 is a fair rent.
I still think 1,500 is fair.
I said 1,500.
I said 1,500 and I meant it.
Still 1,500.
Like I said, 1,500.
My number is 1,500.
What's wrong with 1,500?
Why not 1,500?
Is 1,500 really out of the question?
Nobody pays 1,595 for this.
Who pays 1,595 for a place like this?
Nobody would pay 1,624 for this place.
My sister got an apartment in Ohio.
My brother is an accountant.
I found mold in the bathroom.
I found a mouse in the kitchen.
I saw a cockroach yesterday.
The heat was out for 3 days.
It's 85 degrees in here.
I've called you 5 times.
My unit number is 1504.
I'm in unit 1540.
The building is on 1500 Main Street.
It's 1,500 square feet, right?
Isn't it 1,540 square feet?
The apartment is only 700 square feet.
I've paid you 34,800 over two years.
That's 2,000 more a year.
That's 174 more a month.
That's 145 more than I pay now.
The increase is 174 dollars.
A twelve percent increase is too much.
Inflation was three percent.
Inflation is only 3 percent.
My raise was 3 percent.
Social security only went up 3 percent.
The law says 5 percent.
The news said rents are up 3 percent.
I read that rents went down 2 percent.
""")
_NOTHING_FOR_THE_FEE = _rows("""
My rent is 1,500.
My rent is 1,500 a month.
I pay 1,500 in rent.
My laptop cost me 1,500.
I spent 1,500 on software this year.
My wife says 1,800.
My accountant says 1,800.
I owe 1,500 in taxes.
You paid 4,800 for the site.
The site cost you 4,800.
I told you 2,400.
I said 2,400.
Still 2,400.
Like I said, 2,400.
2,400 is my number.
2,400 is my price.
2,400 is fair.
It's worth 2,400.
I'm telling you, it's worth 2,400.
It's worth 2,400 to you.
That work is worth 2,400.
Those pages are worth 2,400.
These pages are worth 2,400 to you.
What's wrong with 2,400?
Why not 2,400?
So it's 600?
So 600 for three pages?
600 is low.
600 is way too low.
600 doesn't cover it.
I can't do it for 600.
I won't do it for 600.
Nobody would do it for 600.
Nobody does three pages for 600.
Who does three pages for 600?
You said 600.
You just offered 600.
You offered me 600.
You spent 10,000 on the party.
Your CEO spends 5,000 on lunch.
How much did the logo cost you?
What did you pay for the logo?
Do you have 2,000 left?
Can your CEO approve 2,000?
What would your CEO say to 2,000?
I have 40 blog drafts from you.
There are 12 people on the team.
The blog has 30 posts.
It's 8 pages in total.
That makes 8 pages.
How many posts do you want?
I built my first site in 2010.
I've been doing this since 2010.
I've built 50 sites.
My portfolio has 50 sites.
Can I get a testimonial?
Would you write me a reference?
I like this project.
I'm excited about the site.
I want you to be happy.
I'd hate to lose you as a client.
I'd hate to let you down.
I don't want to let you down.
I don't want to delay your launch.
I don't want to miss your launch date.
I'm worried about the launch date.
I'm worried we'll miss the launch.
What happens on launch day?
Who's coming to the launch?
The launch is exciting.
Are you nervous about the launch?
I know the launch is important to you.
I know you've got a launch coming up.
I know the date can't move.
I understand the launch date is fixed.
When exactly is the launch?
Did you see the draft I sent?
I sent you the draft on Monday.
I finished the home page on Monday.
I worked late last night.
I worked all weekend on the home page.
I've been working nights on your site.
I'm tired.
I'm not a charity.
I'm a professional.
I do good work.
You get what you pay for.
Good work costs money.
Quality takes time.
I need to eat.
Time is money.
""")


@pytest.mark.parametrize("key, lines", [("car", _NOTHING_FOR_THE_CAR), ("rent", _NOTHING_FOR_THE_RENT), ("fee", _NOTHING_FOR_THE_FEE)])
def test_what_gives_no_reason_moves_nobody(key, lines):
    moved = [line for line in lines if _play(key, [*_FIRST[key], line])[0].kind in (COUNTER, FINAL, ACCEPT)]
    assert moved == []
