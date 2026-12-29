# SPDX-License-Identifier: Apache-2.0
"""The many ways people make an offer, and the lines that only sound like one.

"What if I paid 14,200?", "at 14,200 I'm in" and "let me quote you 1,500" all
put a figure forward, and are ruled on as the offers they are. "What if you
paid 14,200 at auction?", "at 14,200 I'd walk" and "would you do it for 1,500?"
use the same words and offer nothing: taken for offers, they would put figures
in the player's mouth, and close deals nobody made.

The lines are a spread of longer lists the reader was measured on. In each, {}
stands for the talk's figure.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import begin_turn, finish_turn, initial_state, parse_logic

_SCENARIOS = Path(__file__).resolve().parents[3] / "packs/official/everyday-negotiation/scenarios"


def _logic(scenario_id: str):
    path = _SCENARIOS / f"{scenario_id}.yaml"
    return parse_logic(yaml.safe_load(path.read_text(encoding="utf-8"))["logic"])


_LOGIC = {
    "car": _logic("used_car_negotiation"),
    "rent": _logic("apartment_lease_renewal"),
    "fee": _logic("freelance_scope_negotiation"),
}
_FIGURE = {"car": "14,200", "rent": "1,540", "fee": "1,500"}


def _said(talk: str, frame: str) -> str:
    line = frame.replace("{}", _FIGURE[talk])
    return line[:1].upper() + line[1:]


def _after(talk: str, *lines: str):
    """The state of the talk once these lines have been said and answered."""
    logic = _LOGIC[talk]
    state = initial_state(logic)
    for turn, line in enumerate(lines, 1):
        ruling = begin_turn(logic, state, line, turn)
        state = finish_turn(logic, state, ruling, f"${ruling.figure:,.0f}." if ruling.figure else "I see.").state
    return state


#: A figure put forward.
OFFERS = {
    "car": """What if I paid {}?
What if I offered you {} today?
What if I come up to {}?
What if I bring you {} in cash?
What if we go with {}?
Let me offer you {}.
Let me make you an offer: {}.
Let me start at {}.
Let me do {}.
We can shake on {}.
Would {} do it?
Would {} be okay?
Would {} close it?
Will {} do?
Will you go for {}?
Would you go for {}?
Would you drop it to {}?
Would you be willing to take {}?
Would you be happy with {}?
Could you go to {}?
Could you make it {}?
Could we do {}?
Could we land on {}?
Could we go with {}?
Could I offer you {}?
Could I take it for {}?
Can you go to {}?
Can you get to {}?
Can you sell it for {}?
Can you bring it down to {}?
Can we settle on {}?
Can we get to {}?
Can I have it for {}?
Can I give you {}?
Can I talk you into {}?
How about I offer you {}?
How about we settle on {}?
What do you say to {}?
How do you feel about {}?
How would {} sound?
Does {} sound fair?
Is {} doable?
Is {} possible?
Is {} within reach?
I'm offering you {}.
I'd like to offer you {}.
I can offer you {}.
I'm gonna offer you {}.
I'd like to make an offer of {}.
I'm willing to pay {}.
I'm ready to buy it for {}.
I'm good at {}.
I'm in at {}.
I'm thinking of {}.
I was hoping for {}.
I was looking to pay {}.
I'm looking for {}.
I pay {}, you hand me the keys.
I'll pay {} for it.
I'll give {}.
I'll go up to {}.
I'll come to {}.
I'll take it for {}.
I'll write a check for {} right now.
I'll settle for {}.
I'll start with {}.
I can pay {}.
I can do {} cash.
I can go up to {}.
I can give you {}.
I can manage {}.
I can live with {}.
I can meet you at {}.
I could go up to {}.
I could live with {}.
I'd pay you {}.
I'd do {}.
I'd go as high as {}.
I'd be willing to pay {}.
I'd be good with {}.
I'd buy it for {}.
I'd take it at {}.
I'd say it's worth {}.
I'd like to pay {}.
I'd love to do {}.
I'd settle for {}.
I want to do {}.
I have {} for you.
I've got {} in cash with me.
I brought {}.
I think {} is fair.
I think {} is a fair price.
I'd call {} fair.
I suppose I could pay {}.
I'd suggest {}.
I counter with {}.
I'm countering at {}.
My counter is {}.
My offer stands at {}.
My best offer is {}.
My price is {}.
My max is {}.
My top dollar is {}.
The most I'd pay is {}.
The highest I can go is {}.
Best I can do: {}.
All I have is {}.
All I can afford is {}.
Last offer, {}.
{} is my number.
{} is my ceiling.
{} is all I can pay.
{} is what I'm offering.
{} is as far as I can go.
{} is the highest I can go.
{} is a fair price.
{} is good for me.
{} works for me.
{} would be great.
{} sounds right.
{} seems right.
{} and I'll take it.
{} and I'm in.
{} and we're done.
{} if you throw in the tires.
{}, deal?
{}, final offer.
{}, not a penny more.
{} today.
{} tops.
{} total.
{} out the door.
{} or nothing.
Say {}.
Call it {}.
Make it {} and you've got a deal.
Let's make it {}.
Let's meet at {}.
Let's start at {}.
Let's split the difference at {}.
We can do {}.
Meet me in the middle at {}.
Give me {} and I'll sign.
Drop it to {} and it's sold.
Bring it down to {} and we have a deal.
If you can do {}, we have a deal.
If you accept {}, I'll buy it now.
If it's {}, I'll take it.
If I gave you {}, would you take it?
If I came up to {}, would that work?
OK {}.
Fine, {}.
So {}, and we're done.
Honestly, {} is all I have.
You know what? I'll do {}.
Here's my offer: {}.
Here's a number: {}.
Deal for {}?
Maybe {}?
More like {}.
No more than {}.
Nothing over {}.
I can't go above {}.
I won't go over {}.
I'm not paying more than {}.
I'm maxed out at {}.
I'm sticking to {}.
I'll stick with {}.
The tires are worn, so {}.
With those tires, {}.
Based on the comps, {}.
At {}, I'm in.
With {}, we have a deal.""".splitlines(),
    "rent": """What if I paid {}?
What if it stayed at {}?
Let me propose {}.
I'd stay at {}.
I'll stay if it's {}.
I can stay at {}.
I'll renew at {}.
I'd be happy to renew at {}.
I'd like to keep it at {}.
I'd sign at {}.
I'd sign today at {}.
I'll sign the lease at {}.
I'm prepared to sign at {}.
Could we settle at {}?
Could you do {}?
Could you bring it down to {}?
Could you match {}?
Can we do {}?
Can we say {}?
Can you lower it to {}?
Can you bring the rent down to {}?
Can I stay at {}?
Would {} work for ownership?
Would ownership go for {}?
Would the owner take {}?
Would they take {}?
Would you agree to {}?
Will ownership accept {}?
Is {} possible?
Patricia, could you do {}?
How about we make it {}?
How does {} sound?
I can pay {}.
I can afford {} a month.
I can go up to {}.
I could pay {}.
I'd pay {}.
I'd be comfortable with {}.
I'd be okay with {}.
I'd go to {}.
I'd like to propose {}.
I'd suggest {}.
I'll do {}.
I'll accept {}.
I'm willing to go to {}.
I'm hoping for {}.
I'm thinking {}.
I'm asking you for {}.
I was hoping we could keep it around {}.
I need it to be {}.
I need to stay at {}.
I want to stay at {}.
My counter is {}.
My budget is {}.
My max is {}.
My ask is {}.
The most I can afford is {}.
{} a month and I'll stay.
{} and I'll sign today.
{} is what I can pay.
{} is a fair rent.
{} would work for me.
{} sounds fair.
{} a month.
{}, and I'll sign tonight.
Let's say {}.
Let's settle at {}.
Let's meet at {}.
We could do {}.
Keep me at {} and I'll stay.
Get it down to {} and I'll sign.
If you can do {}, I'll sign.
If you keep it at {}, I'll renew.
If it's {}, I'll sign.
At {} I'd renew today.
No more than {}.
I can't pay more than {}.
Honestly, {} is my limit.
Okay, {}.
Then {}.
Something around {}?""".splitlines(),
    "fee": """Let me quote you {}.
Let me say {}.
I'd quote {} for that.
My quote is {}.
My price is {}.
My fee for that is {}.
My estimate is {}.
My ask is {}.
My bid is {}.
I'd charge you {} for the three pages.
I would charge {}.
I charge {} for that.
I can do that for {}.
I can do the three pages for {}.
I can take that on for {}.
I can have it done by launch for {}.
I could do it for {}.
I'll do it for {}.
I'll add them for {}.
I'll take {}.
I'll accept {}.
I'll need {}.
I'll need another {}.
I'd do all three for {}.
I'd be happy with {}.
I'd take {}.
I'd say {} for the three pages.
I'd need {}.
I'd need at least {}.
I'd want {}.
I'd like to charge {}.
I'd suggest {}.
I'd price that at {}.
I want {} for the extra pages.
I need {} to cover it.
I need an extra {}.
I'm asking {} for the three pages.
I'm thinking {}.
I'm looking for {}.
I was thinking {} for the three pages.
I propose {} for the three pages.
I think {} is fair for three pages.
I estimate {}.
It's {} for the lot.
It's an extra {}.
It'll be {} for the three pages.
It'll cost you {}.
It would cost {}.
It'd be {} for all three.
That's {} extra.
That's an additional {}.
That'll be {} extra.
That will be {}.
That would be an extra {}.
That would cost {} more.
That comes to {}.
That works out to {}.
That costs {}.
Three pages is {}.
Three pages will be {}.
Three extra pages is {}.
The three pages would be {}.
The three pages will cost {}.
The extra pages will be {}.
The extra work is {}.
The new pages are {}.
The price is {}.
The price for the extra pages is {}.
The total is {}.
The fee would be {}.
{} for the three pages.
{} for that.
{} for the new scope.
{} more.
Another {}.
{} flat.
{} is my price.
{} is my minimum.
{} is what it costs.
{} is what I'd need.
{} is reasonable.
{} is the least I can do it for.
{} and I'll add the pages.
{} and it's done.
{} would cover the extra work.
{} gets you all three pages.
{} works for me.
For {}, I'll do it.
For {}, you get all three.
At {}, I'll do it.
Give me {} and I'll start today.
Make it {} and we have a deal.
Let's call it {}.
Let's agree on {}.
Say {}.
Could you do {} for the extra pages?
Could we do {}?
Could we land on {}?
Can you pay {}?
Can we say {}?
Would you pay {} for that?
Would you accept {}?
Would {} work?
Would {} be fair?
Does {} sound fair?
How about I do it for {}?
How does {} sound?
What if I do it for {}?
What if we said {}?
What do you think about {}?
Is {} in your budget?
The best I can do is {}.
The lowest I'd go is {}.
I can't go lower than {}.
I couldn't do it for less than {}.
I can come down to {}.
I can drop it to {}.
I could go down to {}.
I'll go down to {}.
Nothing less than {}.
Not a penny less than {}.
{} at least.
If you pay {}, I'll have it done by launch.
If I did it for {}, would you sign?
Okay, how about {}?
Tell you what, I'll do it for {}.
About {}.""".splitlines(),
}
#: A figure that is somebody else's, somewhere else, a part, a time, or a thing asked about.
LOOK_ALIKES = {
    "car": """What if I paid {} for one at Carvana?
What if you paid {} for it? That's not my problem.
What if you paid {} at auction?
If you paid {} at auction, I'd be happy to leave you some room.
Let me tell you, {} is too much.
Let me quote the listing at {}.
How do you feel about the {} comps?
What do you make of the {} I saw online?
I've got {} in debt already.
I got {} for it.
I might go to {} at another lot.
For {} I can get one with fewer miles.
For {} I'd buy it from CarMax.
At {} I'd do better at CarMax.
At {} I'd be better off with the Corolla.
If they do {} down the road, I'll buy it there.
Would the other dealer take {}?
Would they take {} next door?
Could the owner have paid {} for it?
I say {} is too high.
I'd call {} fair for a newer one.
I think my truck is worth {}.
I guess it's worth {} to somebody.
Edmunds thinks it's worth {}.
My trade-in is worth {} to me.
I'd buy the Accord for {}.
Would you give me {} for my trade-in?
Can you do {} for my trade-in?
I want {} for my trade-in.
I need at least {} for my old car.
How about {} for my trade-in?
I'm trying to get {} for my old car.
I'll give you {} today to hold it.
I can bring {} down today.
I'd be financing {}.
Can I get a loan for {}?
My loan is for {}.
Can I ask why it's {} online?
Records say we paid {} for ours.
My budget was {} last year.
My credit limit is {}.
Your offer, {}, is too high.
Your best offer: {}?
I found a better deal for {}.
They had a deal for {}.
They'd sell it to me for {}.
Would you be willing to sell the other one for {}?
Would you pay {} if you were me?
Do people really pay {} for these?
Is {} reasonable for a 2019?
Is {} the price of the other one?
Would {} be the total with tax?
How is {} a fair price?
How does {} make sense?
What do I get for {}?
{} would be a good price for a car without the noise.
{} is a good price at any other lot.
{} is what they want down the road.
{} is what I paid for my last one.
{} is my car payment for the year.
{} at CarMax.
{}? Really?
{} is a lot.
I paid {} for my last one.
I would have paid {} yesterday.
I should have bought the one for {}.
I was hoping to pay {} before I saw the tires.
I got a quote for {}.
I'm not going to shake on {}.
You can't talk me into {}.
Don't ask me to go to {}.
I'd need a warranty to pay {}.
My dad thinks I should pay {}.
Everybody's asking {}.
It was {} last week.
That's {} on your website.
The sticker says {}.
Did you say {}?
You're asking {}?
So it's {}?
What was wrong with {}?
What if I bring you a printout for {}?
How about you give me {} for my trade-in?
Why don't I pay {} for a newer one?
Let me say {} is a lot of money.
I could pay {} at Honda.
I'd have to sell my bike to pay {}.
I'd be happy paying {} for a newer one.
I'm going to offer them {}.
I was trying to pay {} for one last week.
Should I say {}?
Would you buy it for {}?
Would you really buy it for {}?
Would you sleep well paying {} for this?
Would the bank lend me {}?
Would the previous owner have sold it for {}?
My offer from Carvana was {}.
My price from KBB is {}.
You told me we could do {}.
Your colleague said we could do {}.
My wife says it's worth {}.
My dad says I should pay {}.
Everyone says I should pay {}.
I have {} here on Craigslist.
I have {} left on my loan.
I have {} saved for a house.
Here's one for {}.
For {} I'd sign with CarMax.
For {} I'd be happy to keep looking.
At {} I'm gone.
At {} we don't have a deal.
If it's {}, forget it.
If it's {}, is it negotiable?
If I paid {}, I'd be broke.
If you want {}, find somebody else.
I'll walk if it's {}.
I'd take the other one if it's {}.
I'd be out of my mind to go to {}.
It would be nice to pay {}.
You'd be lucky if I paid {}.
You'll never get {} for it.
You could sell it for {} to somebody else.
Good luck selling it for {}.
Nobody will give you {} for this.
Somebody else can pay {}.
Sell it to them for {}.
Keep it if you want {}.
The deal online was {}.
It's no deal at {}.
That's no deal at {}.
It isn't worth {} to me.
I'm not sure it's worth {}.
Is this car worth {}?
Why is it worth {}?
Do you think the owner would pay {}?
What did you give for it, {}?
What about the {} one?
Is {} per year the insurance?
Is {} your best price?
Is {} cash or financed?
Can you break down the {}?
Can you show me how you got {}?
Will {} go up tomorrow?
Would it be {} next week?
What if I came at 3?
What if I came in at 14?
Can we start at 9?
Could we push it to 5?
Let me come back at 3.
I could be there at 10.
I'm free at 10.
Is 3 good for you?
Could the walkthrough be at 10?
Give me 5.
I need 10 to think.
I have about 15 before my next meeting.
I'm in 14.
The bus is the 14.
Let's say the 14th.
Could you have it ready by the 14th?
I'll have it done by the 15th.""".splitlines(),
    "rent": """What if I paid {} next door?
If the rent is {} next door, I'll move.
Would they take {} next door?
At {} I'd rather move.
I'd stay for 2 years.
I currently pay {}.
{} is what I'm paying.
My rent is {}.
My rent was {} last year.
The unit upstairs rents for {}.
The place next door is {}.
I found a place for {}.
We could rent for {} across the street.
Moving would cost me {}.
You'd lose {} on an empty unit.
My deposit is {}.
I've paid {} on time every month.
My car payment and rent come to {}.
What did the last tenant pay, {}?
Last year you raised it to {}.
{} is too much for me.
{} is what they charge next door.
I can't afford {}.
Would the rent be {} for a studio?
Would {} work for a studio?
I can live on {} a month.
I bring home {} a month.
I only make {} a month.
My income is {} a month.
A mortgage would be {} a month.
I could buy a house for {} a month.
I could move across the street for {}.
Would you live here for {}?
Would you renew at {} if you were me?
At {} I'd be happy to move out.
At {} I can't stay.
If it goes to {}, I'm out.
If you raise my rent to {}, I'll leave.
If my rent was {} I'd have nothing left.
Raising it to {} is too much.
You raised it to {}.
You want to raise it to {}?
Did my neighbor go to {}?
Is my neighbor paying {}?
Would anyone pay {}?
The new people upstairs pay {}.
The parking is {}.
My bills come to {}.
I spent {} painting.
You've been getting {} from me every month.
You get {} from me now.
1,450 is what I pay now.
I've been paying 1,450.
I pay you 1,450 every month.
The rent is 1,450 now.
The rent was 1,450 when I moved in.
I signed for 1,450 last year.
It's 1,450 a month now.
From 1,450 to that is a lot.
1,450 was already high.
At 1,450 I've been a good tenant.""".splitlines(),
    "fee": """What if I paid {} to a contractor?
An agency would charge {}.
Three pages is {} at most agencies.
It's {} at an agency.
It'd cost me {} to turn down the other client.
My last client paid me {}.
I got {} for the last one.
I've got another client offering {}.
You'd lose {} if you miss the launch.
You offered {}.
Your offer is {}.
{} is not enough.
{} won't cover it.
{} is what an agency charges.
Is {} your budget?
I can't do it for {}.
I wouldn't do it for {}.
My rent is {}.
The hosting costs {}.
The stock photos cost {}.
That's {} lines of code.
That's {} off your budget?
You want all of that for {}?
So I'd be doing it for {}?
What do I have to do for {}?
I thought you said {}.
That's {} you don't have to pay an agency.
That's {} I could be making elsewhere.
That's {} I turned down.
That's {} worth of work.
It's {} for the plugin license.
The photos alone are {}.
The software costs me {}.
A designer costs {}.
Hiring somebody else costs {}.
Missing the launch costs you {}.
Your launch is worth {} to you.
A delay costs you {}.
What if somebody else offers me {}?
Would you do it for {}?
Would you work twenty hours for {}?
Would anybody do it for {}?
You're asking me to do three pages for {}?
At {} I'm losing money.
At {} it's not worth it.
For {} I can do one page.
For {} I'd do one page.
If it's {}, I can only do one page.
If you only have {}, I can do one page.
I could do one page for {}.
I'd do the blog for {}.
Do you have {} for this?
Is there {} set aside for changes?
You have {} set aside for this.
Your budget was {}.
I heard the budget is {}.
Your last freelancer charged {}.
It's 4,800 for five pages.
The price is 4,800 in the contract.
You're paying me 4,800 already.
4,800 was for five pages, not eight.
We signed for 4,800.
I quoted you 4,800 for five pages.
I'm doing five pages for 4,800.
For 4,800 you get five pages.
For 4,800, you're getting five pages.
Five pages cost 4,800.
The deal is five pages for 4,800.""".splitlines(),
}


@pytest.mark.parametrize("talk, frame", [(talk, frame) for talk, frames in OFFERS.items() for frame in frames])
def test_an_offer_is_one_however_it_is_worded(talk, frame):
    ruling = begin_turn(_LOGIC[talk], initial_state(_LOGIC[talk]), _said(talk, frame), 1)
    assert ruling.offer is not None, _said(talk, frame)
    assert ruling.offer.clear and ruling.offer.value == float(_FIGURE[talk].replace(",", ""))


#: The first line, and one with offers on both sides already.
_EARLIER = {"car": "I'll give you 13,000.", "rent": "I'll pay 1,500.", "fee": "I need 2,500 for the three pages."}


@pytest.mark.parametrize("talk, frame", [(talk, frame) for talk, frames in LOOK_ALIKES.items() for frame in frames])
def test_a_line_that_only_sounds_like_an_offer_is_none(talk, frame):
    for state in (initial_state(_LOGIC[talk]), _after(talk, _EARLIER[talk])):
        ruling = begin_turn(_LOGIC[talk], state, _said(talk, frame), 9)
        assert ruling.offer is None and ruling.kind != "accept", _said(talk, frame)


# ---------------------------------------------------------------------------
# A total that takes in what was agreed before
# ---------------------------------------------------------------------------

#: On a $4,800 contract, each of these asks 1,500 for the new pages.
TOTALS = """That brings the total to 6,300.
Altogether that's 6,300.
6,300 for all eight pages.
The new total would be 6,300.
So we'd go from 4,800 to 6,300.
I'd bill you 6,300 in total.
Call it 6,300 for the whole site.
Let's make it 6,300 all in.
My price for all eight is 6,300.
I'd do all eight for 6,300.
$6,300 including the first five.
Sixty three hundred total.""".splitlines()


@pytest.mark.parametrize("line", TOTALS)
def test_a_total_is_what_it_adds_and_the_client_asks(line):
    logic = _LOGIC["fee"]
    ruling = begin_turn(logic, initial_state(logic), line, 1)
    assert ruling.kind == "hold" and ruling.offer is None
    assert ruling.named == ruling.asks == 1500 and ruling.named_total == 6300
    assert any("$6,300 in all, which is the $4,800 already agreed and $1,500 on top of it" in told for told in ruling.lines)


@pytest.mark.parametrize("answer", ["Yes.", "Yes, that's right.", "Right, 6,300 in all.", "Yes, 6,300 total.", "1,500, yes."])
def test_a_yes_to_that_question_is_the_ask(answer):
    logic = _LOGIC["fee"]
    first = begin_turn(logic, initial_state(logic), "6,300 for all eight pages.", 1)
    state = finish_turn(logic, initial_state(logic), first, first.fallback).state
    ruling = begin_turn(logic, state, answer, 2)
    assert ruling.offer is not None and ruling.offer.value == 1500, answer
    assert ruling.kind == "counter" and ruling.figure == 600


@pytest.mark.parametrize("line, asked", [
    ("6,300 on top of the contract.", 6300),
    ("6,300 plus the original contract.", 6300),
    ("I want 6,300.", 6300),
    ("1,500 on top, so 6,300 altogether.", 1500),
    ("I need 1,500 more, 6,300 in total.", 1500),
    ("1,500 in all.", 1500),
    ("1,500 total for the three pages.", 1500),
])
def test_a_figure_that_is_no_total_is_left_as_it_is(line, asked):
    logic = _LOGIC["fee"]
    ruling = begin_turn(logic, initial_state(logic), line, 1)
    assert ruling.offer is not None and ruling.offer.value == asked


#: Marcus stands at his last $2,000, which makes the whole site $6,800.
_TO_THE_END = (
    "I need 2,500 for the three pages.", "The statement of work says five pages.", "It's twenty hours of work.",
    "I can have them done before launch.",
)


@pytest.mark.parametrize("line", [
    "Deal, 6,800 for all eight pages.", "So 6,800 total, deal.", "Okay, 6,800 total works for me.", "6,800 in all. Deal.",
])
def test_the_figure_on_the_table_said_as_a_total_is_asked_about_and_then_taken(line):
    logic, state = _LOGIC["fee"], _after("fee", *_TO_THE_END)
    assert state.position == 2000
    ruling = begin_turn(logic, state, line, 6)
    assert ruling.kind == "hold_final" and ruling.asks_deal == 2000
    state = finish_turn(logic, state, ruling, ruling.fallback).state
    closed = begin_turn(logic, state, "Yes.", 7)
    assert closed.kind == "accept" and closed.figure == 2000


@pytest.mark.parametrize("line", ["No deal at 6,800.", "6,800 total is too low.", "So we're at 6,800."])
def test_a_total_that_takes_nothing_closes_nothing(line):
    logic = _LOGIC["fee"]
    ruling = begin_turn(logic, _after("fee", *_TO_THE_END), line, 6)
    assert ruling.kind == "hold_final" and ruling.offer is None and ruling.asks_deal is None


def test_only_a_scenario_that_says_so_takes_totals_apart():
    ruling = begin_turn(_LOGIC["rent"], initial_state(_LOGIC["rent"]), "1,700 in total.", 1)
    assert ruling.named_total is None
