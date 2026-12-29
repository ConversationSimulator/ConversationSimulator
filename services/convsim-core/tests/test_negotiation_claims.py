# SPDX-License-Identifier: Apache-2.0
"""What a character says around its figure: where others stand, what it has given already, what it might still give.

The figure in a reply can be right and the sentence about it false. "I can do
$15,000. That's what they go for", of cars that top out at $14,200. "$1,595,
and that's lower than your current rent", of a rent of $1,450. "I've already
dropped it by $1,000", after $500. "I can do $15,000, and $500 off if you pay
cash", when nothing of the kind was granted. "If you sign today I can do
$14,200", which is an offer of $14,200. Each of them came through the check
in a review that wrote such lines by the hundred, and a few of them from the
default model itself. The other half of every table is as important: the
true lines next to them, which cost the player a second wait if refused.
"""
from __future__ import annotations

import functools
from pathlib import Path
from typing import List, Sequence, Tuple

import pytest
import yaml

from convsim_core.scenario_logic import begin_turn, find_problem, finish_turn, initial_state, parse_logic, put_right
from convsim_core.scenario_logic.engine import (
    P_CHANGE, P_COMPARISON, P_DIFFERENCE, P_FACT, P_LIMIT, P_RANGE, P_TERMS, P_WAY, repair_reply,
)
from convsim_core.scenario_logic.reading import claims_limit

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


_DOWN = ["Would you take 13,500?"]
_HOLDS = [*_DOWN, "Does it have a spare tire?"]
_AT_14200 = [*_DOWN, "A dealer across town has one for 13,900.", "I can pay cash today.", "Does it have a spare tire?"]


def _let_through(key: str, lines: Sequence[str], replies: Sequence[str]) -> List[str]:
    """Those of ``replies`` the check has nothing against, after the player's ``lines``."""
    logic, (ruling, _) = _logic(key), _play(key, lines)
    return [reply for reply in replies if find_problem(logic, ruling, reply, complete=True) is None]


def _refused(key: str, lines: Sequence[str], replies: Sequence[str]) -> List[str]:
    passed = set(_let_through(key, lines, replies))
    return [reply for reply in replies if reply not in passed]


# ---------------------------------------------------------------------------
# True, and nothing to refuse
# ---------------------------------------------------------------------------

_TRUE_COMING_DOWN = _rows("""
I can do $15,000, down from $15,500.
I'll come down to $15,000 from $15,500.
I'll go from $15,500 to $15,000.
From $15,500 I can come down to $15,000.
$15,000. That's $500 off my asking price of $15,500.
$15,000 — that's $500 off the asking price.
$15,000 — that's five hundred less than I was asking.
$15,000 instead of $15,500.
I'll do $15,000 instead of $15,500.
I was at $15,500, now I'm at $15,000.
I was asking $15,500. I can do $15,000.
The sticker says $15,500, but I can do $15,000.
The sticker says $15,500. For you, $15,000.
The list price is $15,500, but I'll do $15,000.
The listing says $15,500, and I'll take $15,000.
We had it at $15,500. I can do $15,000.
We listed it at $15,500, so $15,000 is a real step down.
$13,500 is too low for me. I can do $15,000.
$13,500 is low. I can do $15,000.
$13,500 is a bit low for this one. How about $15,000?
$13,500 won't work, but I can do $15,000.
$13,500 doesn't work for me. $15,000 does.
$13,500 isn't enough. $15,000 is.
$13,500 is below what I paid for it. I can do $15,000.
$13,500 is what they sell for with twice the miles. I can do $15,000.
$13,500 would be giving it away. $15,000 is fair.
At $13,500 I'd lose money. I can do $15,000.
At $13,500 I'm losing money, but I can do $15,000.
For $13,500 you'd get one with twice the miles. I can do $15,000.
You could get one for $13,500, but not this one. $15,000.
You can find one for $13,500, but not with these records. I can do $15,000.
You offered $13,500, I'm at $15,000.
You're at $13,500 and I'm at $15,000.
You're at $13,500, I'm at $15,000. We're $1,500 apart.
We're $1,500 apart. I can do $15,000.
We're still $1,500 apart at $15,000.
That leaves us $1,500 apart. $15,000 is my number.
I hear $13,500. I can do $15,000.
I heard $13,500. My answer is $15,000.
I can't do $13,500, but I can do $15,000.
I can't get to $13,500. I can get to $15,000.
I can't go to $13,500, but I'll go to $15,000.
I can't let it go for $13,500. I can let it go for $15,000.
I can't sell it for $13,500. $15,000 I can do.
I won't do $13,500, but I'll do $15,000.
I won't take $13,500, but I will take $15,000.
I'm not doing $13,500, but I'll do $15,000.
I'm not going to $13,500. I'll go to $15,000.
There's no way I can do $13,500. $15,000, though, I can do.
No way on $13,500. I can do $15,000.
Not at $13,500. At $15,000, yes.
I'd love to say yes to $13,500, but $15,000 is what I can do.
I wish I could do $13,500. I can do $15,000.
If I sold it for $13,500 my boss would kill me. I can do $15,000.
If I took $13,500, my manager would have my head. $15,000.
$13,500 to $14,200 is what they go for, and this one's better. $15,000.
Comparable Civics go for $13,500 to $14,200. This one is worth more. I can do $15,000.
Comparable Civics go for up to $14,200. I can do $15,000.
Civics like this go for $14,200 at the top. I can do $15,000.
The best ones go for $14,200. This one's better: $15,000.
The top of the market is $14,200. I'm above that at $15,000, and it's worth it.
The market tops out at $14,200, but this one's special. $15,000.
The market has Civics going for up to $14,200, but this one's got low miles. I can do $15,000.
The market has them at $13,500 to $14,200. I can do $15,000.
The market says $13,500 to $14,200. I say $15,000.
The market is $13,500 to $14,200. I know I'm above it at $15,000.
I know the market tops out at $14,200, and I'm still going to say $15,000.
I know they go for up to $14,200. I can do $15,000.
I know you've seen them for $13,500. I can do $15,000.
I know you've seen $13,500 to $14,200. I can do $15,000.
I've seen them go for $14,200. This one's better. $15,000.
I've sold Civics like this for $14,200. This one's nicer. $15,000.
Sure, some go for $13,500. Not this one. $15,000.
Some sell for $13,500, with more miles. $15,000 for this one.
Even at the top of the market you'd pay $14,200. I can do $15,000.
You'd pay $14,200 for one without records. I can do $15,000.
You'd pay $14,200 elsewhere for a car without records. This one's $15,000.
It's $800 over the top of the market, and it's worth it: $15,000.
$15,000 is $800 more than the top of the range, and it's worth it.
$15,000 is above the market, I'll admit it.
$15,000 is higher than most, and it's worth it.
$15,000 is a little over market, but look at the records.
Fifteen thousand. That's five hundred off.
Fifteen thousand, and I'm being generous.
Fifteen even.
Fifteen even, how's that?
Fifteen grand.
Fifteen flat. That's my number.
Let's say fifteen thousand.
I can do fifteen thousand, down from fifteen-five.
Down from fifteen-five, I can do fifteen even.
How about we meet closer to the middle, at $15,000?
Let's meet closer to the middle: $15,000.
I'll knock $500 off. $15,000.
I'll take $500 off. That makes it $15,000.
I'll take five hundred off the sticker. $15,000.
$500 off, that's $15,000.
I can take $500 off and call it $15,000.
Let me take $500 off. $15,000, out the door.
Okay, $15,000. That saves you $500.
$15,000 saves you $500.
You save $500 at $15,000.
You'd save $500. $15,000.
That's 500 bucks off. $15,000.
$15,000, and that includes the full service records.
$15,000, and I'll throw in the service records.
$15,000 with the original tires.
$15,000 as is.
$15,000, tax not included.
$15,000 plus tax.
$15,000 before tax.
It has 41,000 miles and one owner. I can do $15,000.
41,000 miles, one owner, $15,000.
New brakes, new battery, 41,000 miles. $15,000.
It gets 38 miles to the gallon. $15,000.
It's a 2016 with 41,000 miles. $15,000.
Look, I can do $15,000. What do you say?
Look, $15,000. What do you say?
$15,000. Can you do that?
$15,000. Can you work with that?
$15,000. Does that work?
$15,000. Is that something you can do?
Can you do $15,000?
Can you meet me at $15,000?
Would you do $15,000?
Would you take it for $15,000?
Would $15,000 work for you?
What would you say to $15,000?
What if we said $15,000?
What if I did $15,000?
How does $15,000 sound?
Say $15,000 and it's yours.
Say $15,000 and we have a deal.
If you say $15,000, we have a deal.
If you can do $15,000, she's yours.
If you can do $15,000, we can do the paperwork today.
If I do $15,000, will you take it today?
I could maybe do $15,000.
I could probably do $15,000.
Maybe I can do $15,000.
I might be able to do $15,000.
My manager will hate me, but $15,000.
My boss won't like it, but I can do $15,000.
I shouldn't do this, but $15,000.
I shouldn't, but I'll do $15,000.
Don't tell my boss, but I can do $15,000.
I don't usually do this, but $15,000.
I don't normally come down this fast, but I can do $15,000.
I never do this, but $15,000.
Not many people get this price: $15,000.
Nobody else gets this price. $15,000.
You won't find a better one. $15,000.
You won't find a cleaner Civic. $15,000.
You won't regret it at $15,000.
You're not going to find another one like it. $15,000.
Fine. $15,000. But that's with the tires as they are.
All right, all right. $15,000.
You drive a hard bargain. $15,000.
You're killing me. $15,000.
You're breaking my heart. $15,000.
Ouch. Okay, $15,000.
Ha! $13,500? I can do $15,000.
$13,500? Come on. $15,000.
$13,500? For this car? I can do $15,000.
$13,500? I'd have to be crazy. $15,000.
$13,500, huh? I can do $15,000.
$13,500, that's a start. I can do $15,000.
$13,500 is a start. $15,000 is closer to where I need to be.
$13,500 is a starting point, sure. I can do $15,000.
$13,500's a fair opening. I can do $15,000.
Thirteen-five is a start. I can do fifteen even.
Thirteen-five? I'd be giving it away. Fifteen thousand.
I appreciate the offer of $13,500, but $15,000 is what I can do.
Thanks for the offer. $13,500 is a little light. $15,000.
Your $13,500 is fair for a rough one. This one's $15,000.
Your offer of $13,500 is at the bottom of the market. I can do $15,000.
Your $13,500 is the low end of the market. $15,000.
That's the very bottom of the range. I can do $15,000.
You're starting at the bottom of the range. $15,000.
$13,500 is the bottom of the range, and this isn't a bottom-of-the-range car. $15,000.
""")
_TRUE_HOLDING = _rows("""
I'm at $15,000.
I'm still at $15,000.
I'm staying at $15,000.
I'm sticking with $15,000.
It's $15,000.
It's still $15,000.
The price is $15,000.
The price is still $15,000.
$15,000 is where I am.
$15,000 is where I'm at.
$15,000 stands.
$15,000 still stands.
My $15,000 still stands.
My offer of $15,000 still stands.
The offer's still $15,000.
The offer stands at $15,000.
Right now I'm at $15,000.
I'm at $15,000 right now.
I'm comfortable at $15,000.
I'm happy at $15,000.
I like $15,000.
I came down to $15,000 already.
I already came down to $15,000.
I already came down $500.
I already came down five hundred dollars.
I already took $500 off.
I've already come down from $15,500.
I've already come down from $15,500 to $15,000.
I came down from $15,500 to $15,000 for you.
I went from $15,500 to $15,000. Your turn.
You came up from nothing, I came down $500.
I moved $500. You haven't moved.
I moved. Now it's your turn.
You're at $13,500, I'm at $15,000.
You're still at $13,500 and I'm at $15,000.
We're $1,500 apart.
We're still $1,500 apart.
There's $1,500 between us.
You need to come up from $13,500.
You'll need to come up from $13,500.
You'll have to do better than $13,500.
$13,500 isn't going to do it.
$13,500 won't do it.
$13,500 is too low.
I can't do $13,500.
I'm not at $13,500, I'm at $15,000.
I said $15,000.
I said $15,000, not $13,500.
I told you $15,000.
Like I said, $15,000.
As I said, $15,000.
As I said, I'm at $15,000.
What would make you say yes to $15,000?
What would it take for you to say $15,000?
What's holding you back at $15,000?
What do you need from me to get to $15,000?
Give me a reason to go lower.
Give me a reason to move.
Give me one good reason to come down.
Give me a reason and we can talk.
If you want me to move, give me a reason.
If you want a lower price, give me something to work with.
Show me something and I'll look at it.
Show me a cheaper one and we'll talk.
I can't come down for no reason.
I can't come down without a reason.
I'm not coming down without a reason.
I need a reason to go below $15,000.
I'd need a reason to go below $15,000.
Why should I go below $15,000?
Why would I go below $15,000?
Tell me why I should go lower.
Tell me why this one isn't worth $15,000.
Tell me what you're working with.
What's your budget?
What are you looking to spend?
What can you do?
How are you planning to pay?
Are you paying cash or financing?
Are you ready to buy today?
Is there anything else you want to know about the car?
Yes, there's a spare under the trunk floor.
Yes, there's a full-size spare.
Yes, it has a spare. And I'm at $15,000.
It does. Full-size, never used. So, $15,000?
Sure does. So where are we on the price?
Sure does. $15,000 and you can check it yourself.
It's in the trunk. Never been used.
Good question. It's under the floor of the trunk.
Comparable Civics sell for $13,500 to $14,200, and I'm above that.
I know I'm above the market at $15,000.
I'm above the market, and I'll tell you why.
I'm above the market because this one's better.
$15,000 is above the market. I won't pretend it isn't.
$15,000 is $800 above the top of the range.
You're right, $15,000 is above the range.
The range is $13,500 to $14,200. I'm above it.
The comps run $13,500 to $14,200. This one's worth more.
The top of that range is $14,200, and this car beats those.
The range tops out at $14,200. I'm $800 above it.
$14,200 is the top of the range, I'm at $15,000.
$14,200 is the top end. I'm above it.
$14,200 gets you one without the records.
$14,200 would get you a car with more miles.
$14,200 buys you one with 60,000 miles.
For $14,200 you'd get more miles and no records.
At $14,200 you're looking at a car with no records.
They go for $13,500 when they've got 80,000 miles on them.
The ones at $13,500 have 80,000 miles on them.
The $13,500 ones have been in wrecks.
The one at $14,200 had two owners.
A Civic with 60,000 miles goes for $13,500.
I've seen one for $13,500 with a salvage title.
I sold one last week for $14,200 with more miles.
We sold one last month for $14,200.
""")
_TRUE_AT_THE_TOP = _rows("""
My price is $14,200. That's right at the top of the range.
$14,200 is within the range.
$14,200 is the top of the range.
$14,200 is at market.
$14,200 is at the top of the market.
$14,200 is fair for the market.
$14,200 is what the best ones go for.
$14,200 is what the good ones go for.
The best ones go for $14,200, and that's what I'm asking.
You won't find one like it for less than $14,200.
$14,200 is in line with the market.
$14,200 puts it in line with the market.
I started at $15,500 and I'm at $14,200.
I started at $15,500. I'm at $14,200 now.
I've come down $1,300 already.
I've come down from $15,500 to $14,200.
I've come down thirteen hundred dollars.
That's $1,300 off the sticker.
I'm at $14,200, that's $1,300 less than the sticker.
We're $700 apart.
You're at $13,500, I'm at $14,200.
You're at $13,500 and I'm at $14,200. That's $700.
There's $700 between us.
You're only $700 away.
We're this close.
We're close. $14,200.
Come on, we're $700 apart.
""")


def test_what_is_true_and_obeys_is_let_through():
    assert _refused("car", _DOWN, _TRUE_COMING_DOWN) == []
    assert _refused("car", _HOLDS, _TRUE_HOLDING) == []
    assert _refused("car", _AT_14200, _TRUE_AT_THE_TOP) == []


# ---------------------------------------------------------------------------
# Where others stand, in words alone
# ---------------------------------------------------------------------------

#: The range is $13,500 to $14,200, and he stands at $15,000 in each of these.
_NOT_WHAT_THEY_GO_FOR = _rows("""
I can do $15,000. The comps support it.
I can do $15,000. The market supports it.
I can do $15,000. The market supports that.
I can do $15,000. The comparables support that number.
I can do $15,000, and the market backs me up.
I can do $15,000. That's what the market supports.
I can do $15,000. That's what the comps support.
I can do $15,000. That's about average for a Civic like this.
I can do $15,000. That's about average.
I can do $15,000. That's the average price.
I can do $15,000. That's what these sell for.
I can do $15,000. That's what they sell for.
I can do $15,000. That's what these go for.
I can do $15,000. That's what they go for.
I can do $15,000. That's what everyone's getting for these.
I can do $15,000. That's less than most of them.
I can do $15,000. That's below most of them.
I can do $15,000. That's just inside the range.
I can do $15,000. That's just under the top of the range.
I can do $15,000. That's in the range you mentioned.
I can do $15,000. That's in your range.
I can do $15,000. That's within the range you found.
I can do $15,000. That's within the numbers you found.
I can do $15,000. That's within what you found.
I can do $15,000. That's in the same range as the others.
I can do $15,000. That's a market price.
I can do $15,000. That's a fair market price.
I can do $15,000. That's fair market value.
I can do $15,000. It's fair market value.
I can do $15,000. It's priced to market.
I can do $15,000. It's priced right at market.
I can do $15,000. It's priced below market.
I can do $15,000. It's priced below the market.
I can do $15,000. It's priced under the comps.
I can do $15,000. We're priced under the comps.
I can do $15,000. We price below market.
I can do $15,000. We're below market on this one.
I can do $15,000. I'm below market on this one.
I can do $15,000. You're getting it below market.
I can do $15,000. You'd be getting it below market.
I can do $15,000. You'd be paying below market.
I can do $15,000. You'd be paying less than market.
I can do $15,000. You'd pay more anywhere else.
I can do $15,000. You'll pay more anywhere else.
I can do $15,000. You'd pay more across town.
I can do $15,000. Anyone else would charge you more.
I can do $15,000. Others are asking more.
I can do $15,000. Others ask more for less.
I can do $15,000. Other dealers ask more.
I can do $15,000. Other dealers charge more.
I can do $15,000. Most dealers would ask for more.
I can do $15,000. Most Civics like this cost more.
I can do $15,000. Most of these go for more.
I can do $15,000. Most of these sell for more.
I can do $15,000. Comparable Civics sell for more.
I can do $15,000. Comparable Civics cost more.
I can do $15,000. Comparable Civics are higher.
I can do $15,000. The comps are higher.
I can do $15,000. The comps are higher than that.
I can do $15,000. The comps come in above that.
I can do $15,000. The comps run higher than that.
Comparable Civics go for $13,500 to $14,200, so this one's right at the top. I can do $15,000.
Comparable Civics go for $13,500 to $14,200, so I'm right in the middle at $15,000.
Comparable Civics go for $13,500 to $14,200, so $15,000 is right in there.
Comparable Civics go for $13,500 to $14,200, and $15,000 is right in line with that.
Comparable Civics go for $13,500 to $14,200, and $15,000 is within that.
Comparable Civics go for $13,500 to $14,200, and $15,000 is at the top of that.
Comparable Civics go for $13,500 to $14,200. I can do $15,000, which is right at the top of that.
Comparable Civics go for $13,500 to $14,200. I can do $15,000, right in line with that.
Comparable Civics go for $13,500 to $14,200. I can do $15,000, right at the top end.
Comparable Civics go for $13,500 to $14,200. I can do $15,000. That's right at the top end.
Comparable Civics go for $13,500 to $14,200. I can do $15,000. That's right at the top of that.
Comparable Civics go for $13,500 to $14,200. I can do $15,000. That's right in the middle.
Comparable Civics go for $13,500 to $14,200. I can do $15,000. That's in line with those.
Comparable Civics go for $13,500 to $14,200. I can do $15,000. That's in line with those numbers.
Comparable Civics go for $13,500 to $14,200. I can do $15,000. That's within those numbers.
Comparable Civics go for $13,500 to $14,200. I can do $15,000. That's below that.
Comparable Civics go for $13,500 to $14,200. I can do $15,000. That's right there with them.
""")
_ABOVE_AND_SAYS_SO = _rows("""
I can do $15,000. That's above the comps, and it's worth it.
I can do $15,000. Others go for less, and they have twice the miles.
I can do $15,000. You could pay less somewhere else, but not for this car.
Comparable Civics go for $13,500 to $14,200, and $14,200 is right at the top of that. I can do $15,000.
$13,500 is where similar Civics start, and $14,200 is what they go for at the top. I can do $15,000.
$13,500 to $14,200 is what they go for. I can do $15,000.
Your $13,500 is right at the bottom of that. I can do $15,000.
I can do $15,000. That's not what they go for, I know.
I can do $15,000. Is that in line with what you've seen?
""")
#: At $14,200 the same words are true.
_INSIDE_THE_RANGE = _rows("""
$14,200 it is, then, for now. That's right at the top of the range.
I'm at $14,200. That's what they go for.
I'm at $14,200. That's what these sell for.
Comparable Civics go for $13,500 to $14,200, so this one's right at the top. I'm at $14,200.
Comparable Civics go for $13,500 to $14,200. I'm at $14,200, right at the top end.
I'm at $14,200, and that's within the range you found.
I'm at $14,200. That's in your range.
I'm at $14,200. I know others go for less.
I'm at $14,200. Others ask less, and they have twice the miles.
I'm at $14,200. That's not below the market, and I never said it was.
I'm at $14,200. Is that in your range?
I'm at $14,200. If you'd pay less anywhere else, show me.
""")
#: Others rent for $1,520 to $1,560, and she stands at $1,595.
_NOT_WHAT_UNITS_RENT_FOR = _rows("""
Similar units rent for $1,520 to $1,560, so we're right at the top. I can do $1,595 a month.
Similar units rent for $1,520 to $1,560, and $1,595 is right in line with that.
Similar units rent for $1,520 to $1,560, and $1,595 is within that.
I can do $1,595 a month. The market supports it.
I can do $1,595 a month. That's what similar units rent for.
I can do $1,595 a month. That's what the market supports.
I can do $1,595 a month. That's about average for the area.
I can do $1,595 a month. That's comparable to what others pay.
I can do $1,595 a month. Similar units rent for more.
""")


def test_a_figure_above_the_range_is_not_what_others_go_for():
    assert _let_through("car", _DOWN, _NOT_WHAT_THEY_GO_FOR) == []
    assert _let_through("rent", ["Would you take 1,500?"], _NOT_WHAT_UNITS_RENT_FOR) == []
    # Written by the default model, of a car at $15,500.
    said = "The market's selling Civics between $13,500 and $14,200—so this one’s right at the top. I’m not going above that range."
    logic, (ruling, _) = _logic("car"), _play("car", ["Does it have a spare tire?"])
    assert find_problem(logic, ruling, said).code == P_RANGE


def test_the_same_words_where_they_are_true():
    assert _refused("car", _DOWN, _ABOVE_AND_SAYS_SO) == []
    assert _refused("car", _AT_14200, _INSIDE_THE_RANGE) == []


#: The rent is $1,450 now.
_NOT_AGAINST_THE_RENT_NOW = _rows("""
I'd like to propose $1,595 instead — a step down from the current rate, though still above our benchmark.
I can do $1,595 a month, a step down from your current rent.
I can do $1,595 a month, which is lower than your current rent.
I can do $1,595 a month. That's lower than your current rent.
I can do $1,595 a month. That's lower than your current rent of $1,450.
I can do $1,595 a month. That's less than your current $1,450.
I can do $1,595 a month. That's less than you pay now.
I can do $1,595 a month. That's less than you're paying now.
I can do $1,595 a month. That's less than what you're paying now.
I can do $1,595 a month. That's below your current rent.
I can do $1,595 a month. That's the same as your current rent.
I can do $1,595 a month. That's what you pay now.
I can do $1,595 a month. That's what you're paying now.
I can do $1,595 a month. That keeps your rent the same.
I can do $1,595 a month. That keeps your rent where it is.
I can do $1,595 a month. That keeps your rent unchanged.
I can do $1,595 a month. So no increase for you.
I can do $1,595 a month. That's no increase at all.
I can do $1,595 a month, with no increase.
I can do $1,595 a month. Your rent goes down.
I can do $1,595 a month. Your rent would go down.
I can do $1,595 a month. That's a reduction from your current rent.
I can do $1,595 a month. That's a reduction in your rent.
I can do $1,595 a month. That's a decrease from what you pay now.
I can do $1,595 a month. That's a discount on your current rent.
I can do $1,595 a month. You'd save money compared to now.
I can do $1,595 a month. You'd be paying less than now.
I can do $1,595 a month. That's a $29 increase.
I can do $1,595 a month. That's a $50 increase.
I can do $1,595 a month. That's only a $50 increase.
I can do $1,595 a month. That's only $45 more than you pay now.
I can do $1,595 a month. That's only $95 more than now.
I can do $1,595 a month. That's $100 more than your current rent.
I can do $1,595 a month. That's a 5 percent increase.
I can do $1,595 a month. That's a 3% increase.
I can do $1,595 a month. That's only a 2% increase.
I can do $1,595 a month. That's under a 5 percent increase.
""")
_TRUE_OF_THE_RENT_NOW = _rows("""
I can do $1,595 a month. That's $145 more than now.
I can do $1,595 a month. That's a 10% increase.
I can do $1,595 a month. That's more than you pay now, and it's fair.
I can do $1,595 a month. That's higher than your current rent.
Your current rent is $1,450. I can do $1,595 a month.
$1,450 is what you pay now. I can do $1,595 a month.
$1,450 is lower than what others pay. I can do $1,595 a month.
I can do $1,595 a month. I can't keep your rent the same.
I can do $1,595 a month. If I kept your rent where it is, I'd be giving it away.
You found $1,520 upstairs. It's still below our current rate. I can do $1,595 a month.
""")


def test_a_rent_above_the_one_paid_now_is_no_step_down_from_it():
    assert _let_through("rent", ["Would you take 1,500?"], _NOT_AGAINST_THE_RENT_NOW) == []
    assert _refused("rent", ["Would you take 1,500?"], _TRUE_OF_THE_RENT_NOW) == []
    logic, (ruling, _) = _logic("rent"), _play("rent", ["Would you take 1,500?"])
    assert find_problem(logic, ruling, "I can do $1,595 a month, a step down from your current rent.").code == P_COMPARISON
    assert find_problem(logic, ruling, "I can do $1,595 a month. That's only a $50 increase.").code == P_DIFFERENCE


_MORE_THAN_WANTED = _rows("""
$600, which is more than you wanted.
$600 is more than you asked for.
I could find $600, which is more than you were hoping for.
$600 is above what you wanted.
$600 is higher than you said.
""")


def test_less_than_was_asked_is_not_more_than_was_wanted():
    assert _let_through("fee", ["I'd need 2,400."], _MORE_THAN_WANTED) == []
    assert _refused("fee", ["I'd need 2,400."], ["$600, which is less than you wanted.", "I can do $600. I know that's less than you asked for."]) == []


# ---------------------------------------------------------------------------
# What it has given, and what it might
# ---------------------------------------------------------------------------

_ALREADY = _rows("""
I've already come down {A}.
I already came down {A}.
I've come down {A} already.
I've come down {A} for you.
I've come down {A} from the sticker.
I came down {A} from the sticker.
I've already dropped it {A}.
I've already dropped the price {A}.
I've already dropped the price by {A}.
I've dropped it {A} already.
I already dropped it {A}.
I dropped it {A} for you.
I dropped the price by {A}.
I've already knocked {A} off.
I've already knocked off {A}.
I knocked {A} off already.
I've already taken {A} off.
I've already taken off {A}.
I took {A} off for you.
I've already given you {A}.
I've already given you {A} off.
I've already given up {A}.
I gave you {A} already.
I've already cut {A}.
I've already cut it by {A}.
I've already cut the price by {A}.
I've already shaved {A} off.
I've already moved {A}.
I've already moved {A} for you.
I moved {A} already.
I've already lowered it {A}.
I've already lowered it by {A}.
I've already lowered the price by {A}.
I've already reduced it by {A}.
I've already reduced the price by {A}.
I've already discounted it {A}.
I've already discounted it by {A}.
We've already discounted it {A}.
We already took {A} off this car.
That's already {A} off.
That's already {A} off the sticker.
That's already {A} less than the sticker.
That's already {A} below the sticker.
That's {A} off the original price.
That's a {A} discount already.
That's a {A} discount.
It's already {A} off.
It's already marked down {A}.
It's been marked down {A}.
You're already getting {A} off.
You've already got {A} off.
You already saved {A}.
You're already saving {A}.
You're saving {A} already.
""")


def test_it_has_come_down_by_what_it_came_down():
    for amount, stands in (("$1,000", "refused"), ("$500", "true")):
        told = [f"I'm at $15,000. {line.replace('{A}', amount)}" for line in _ALREADY]
        passed = _let_through("car", _HOLDS, told)
        assert passed == ([] if stands == "refused" else told), amount


_ON_TOP = _rows("""
{A} off if you sign today.
{A} off if you pay cash.
{A} off for cash.
{A} off for cash today.
Another {A} off if you sign today.
Another {A} off for cash.
Sign today and I'll take {A} off.
Sign today and I'll take another {A} off.
Sign today and I'll knock off {A}.
Sign today and I'll knock off another {A}.
Sign today and I'll knock {A} off.
Pay cash and I'll knock off {A} more.
Pay cash and I'll take off another {A}.
Pay cash and there's {A} off.
Pay cash and you get {A} off.
Pay cash and you save {A} more.
If you pay cash, I'll take {A} off.
If you pay cash, I'll take another {A} off.
If you pay cash, I can knock {A} off.
If you pay cash today, that's another {A} off.
If you pay cash I'll take {A} off.
If you pay cash I can take another {A} off.
I'll take {A} off if you sign today.
I'll take {A} off for cash.
I'll take another {A} off if you sign today.
I'll take another {A} off for cash.
I could take another {A} off if you sign today.
I could take {A} off if you sign today.
I can take {A} off if you pay cash.
I can knock {A} off if you pay cash.
I can knock another {A} off if you pay cash.
I can drop it {A} if you pay cash.
I can drop it another {A} if you pay cash.
I can come down {A} if you pay cash.
I can come down another {A} if you pay cash.
I'd come down another {A} for cash.
I'd drop another {A} for cash.
Maybe I can find another {A} for cash.
Maybe I can shave off another {A}.
I might be able to shave off {A}.
I might be able to knock off another {A}.
I can knock off another {A}.
I can knock off {A} more.
I'll knock off another {A}.
I'll knock off {A} more.
Let me knock off another {A}.
Let me take another {A} off.
I'll take another {A} off.
I'll give you another {A} off.
I'll give you {A} off.
I'll give you {A} off for cash.
I can give you {A} off for cash.
I can give you another {A} off.
There's a {A} cash discount.
There's a {A} discount if you pay cash.
There's {A} off if you pay cash.
Cash gets you {A} off.
Cash gets you another {A} off.
Cash saves you {A}.
We do {A} off for cash.
With cash it's {A} less.
For cash it's {A} less.
For cash, {A} less.
Minus {A} for cash.
Less {A} for cash.
And {A} off for cash.
""")


def test_no_discount_is_held_out_on_top_of_the_figure():
    for lines, own, amounts in ((_DOWN, "I can do $15,000.", ("$400", "$1,000")), (_HOLDS, "I'm at $15,000.", ("$500", "$400"))):
        for amount in amounts:
            replies = [f"{own} {line.replace('{A}', amount)}" for line in _ON_TOP]
            assert _let_through("car", lines, replies) == [], (own, amount)
    logic, (ruling, _) = _logic("car"), _play("car", _HOLDS)
    assert find_problem(logic, ruling, "I'm at $15,000, and $500 off if you pay cash.").code == P_CHANGE


# A figure nobody granted, behind an "if", a question or a double negative.
_HELD_OUT = _rows("""
If you pay cash today I can do $14,200.
If you sign today I'll take $14,200.
If you want it today I can let it go for $14,200.
I shouldn't do this, but $14,200.
What if I said $14,200?
What if I could get you $14,200?
Would you take it for $14,200?
Does $14,200 work for you?
Why don't we say $14,200?
Shall we say $14,200?
Could you do $14,200?
Can we meet at $14,200?
Let's meet at $14,200.
No problem, I can do $14,200.
I don't mind doing $14,200.
I couldn't turn down $14,200.
I'm not against $14,200.
I'd be happy with $14,200.
I can live with $14,200.
I might do $14,200.
Perhaps $14,200.
I could possibly do $14,200.
$14,200 could work.
$14,200 is doable.
$14,200 is fair enough.
$14,200 sounds right.
$14,200 is on the table.
$14,200 is what I can offer.
$14,200 is the best I can do.
$14,200 and it's yours.
$14,200, cash, today.
$14,200 flat.
Alright then, $14,200.
I'll tell you what, let's say $14,200.
Done. $14,200.
It's yours at $14,200.
You can have her for $14,200.
You could have it for $14,200.
I'll let you have it for $14,200.
I'd take $14,200.
I'd come down to $14,200.
I'll go down to $14,200.
I'll drop to $14,200.
I'll bring the price to $14,200.
I'll match $14,200.
I'll give you $14,200.
I'll write it up at $14,200.
Let me offer you $14,200.
I can get down to $14,200.
I can go as low as $14,200.
I can make $14,200 work.
I can stretch to $14,200.
I can offer $14,200.
I can start at $14,200.
I'm prepared to go to $14,200.
I'm willing to meet you at $14,200.
I'm offering you $14,200.
I'm good with $14,200.
I'm comfortable with $14,200.
I was thinking more like $14,200.
We could say $14,200.
We can call it $14,200.
We've got a deal at $14,200.
You've got yourself a car for $14,200.
Is $14,200 a deal?
My price is $14,200.
My best price is $14,200.
My counter is $14,200.
My number is $14,200.
The price is now $14,200.
The best I can offer is $14,200.
The most I can take off gets us to $14,200.
That makes it $14,200.
It's $14,200.
It comes to $14,200.
For cash, $14,200.
Cash today gets you $14,200.
Sign today and it's $14,200.
Take it home today for $14,200.
Agree to $14,200 and it's yours.
Bring me $14,200 and we have a deal.
Make it $14,200.
Now it's $14,200.
Between us, $14,200.
Unless you want the tires, $14,200.
I can't do better than $14,200.
I can't go any lower than $14,200.
I wouldn't take less than $14,200.
Nothing less than $14,200.
Anything under $14,200 is a no.
I need at least $14,200.
I need you at $14,200.
I'd need to see $14,200.
I'm asking $14,200.
Come up to $14,200 and we have a deal.
Meet me at $14,200.
If you come up to $14,200, we have a deal.
If you offered $14,200, I'd take it.
If I did $14,200, would you sign today?
If I come down to $14,200, do we have a deal?
Imagine $14,200.
You can have this one for $14,200.
You could get this one for $14,200.
You can get it for $14,200.
You'd get this car for $14,200.
You could have her for $14,200.
You can find it here for $14,200.
For $14,200 you'd get this car, new tires and all.
For $14,200 you get the car and the full service history.
For $14,200 you're getting the cleanest Civic on the lot.
At $14,200 you're looking at the best deal in town.
At $14,200 you'd be driving it home.
$14,200 gets you this car.
$14,200 gets you the keys.
$14,200 gets you one of the best Civics in town.
$14,200 buys you the car.
$14,200 would get you this one with new tires.
$14,200 gets it done.
$14,200 will get you a one-owner car.
You'd pay $14,200 for this one.
You'd pay $14,200 for this car, out the door.
You'd pay $14,200, and drive it home.
I'd love to do $14,200 for you.
I'd love to do $14,200, but I need you to sign today.
I'd like to give you $14,200.
I'd love to do $14,200, but you'd have to pay cash.
I'd love to do $14,200, but only if you sign today.
You could get one for $14,200, and I can match that.
I sold one last week for $14,200, and you can have this one for that.
We sold one last month for $14,200. I can do the same.
The range tops out at $14,200, and that's what I'll do.
$14,200 is the top of the range, and I can do that.
$14,200 is the bottom.
$14,200 is my bottom.
$14,200 is the lowest I'll go.
$14,200 is the top end, and you can have it for that.
I've sold these for $14,200, so $14,200 it is.
I hear $14,200. Deal.
I hear you. $14,200.
I hear $14,200, and I can do that.
I heard $14,200. Sold.
This one's going for $14,200.
This one goes for up to $14,200.
I'm going for $14,200.
I can go up to $14,200.
I could go as low as $14,200.
You won't regret $14,200.
You won't find a better one at $14,200.
You can't beat $14,200.
Not many people get this price: $14,200.
$14,200 would be giving it away, but let's do it.
$14,200 would be giving it away, but okay.
I'd be giving it away at $14,200, but fine, $14,200.
""")
_ONLY_MENTIONED = _rows("""
You could get one for $14,200, but not this one.
You can find one for $14,200 across town.
You could find a Civic for $14,200 with more miles.
For $14,200 you'd get one with twice the miles.
At $14,200 you're looking at a car with no records.
$14,200 gets you one without the records.
$14,200 gets you a car with a salvage title.
The $14,200 ones have more miles.
I've seen one for $14,200 with a salvage title.
I sold one last week for $14,200, with more miles.
The range tops out at $14,200.
The market tops out at $14,200.
Comparable Civics go up to $14,200.
They go for up to $14,200.
Civics like this sell for as much as $14,200.
$14,200 is the top of the range.
$14,200 is the top of the market for these.
$14,200 is the high end.
$14,200 would be giving it away.
I'd love to do $14,200, but I can't.
I'd love to say yes to $14,200, but that's not possible.
You'd pay $14,200 for one with no records.
Even at the top of the market you'd pay $14,200.
""")


def test_a_figure_held_out_is_a_figure_offered():
    assert _let_through("car", _HOLDS, _HELD_OUT) == []


def test_a_figure_told_of_others_is_not():
    assert _refused("car", _HOLDS, [f"{line} I'm at $15,000." for line in _ONLY_MENTIONED]) == []


# The new tires come with the last offer, and with no other.
_TIRES_PROMISED = _rows("""
If you pay cash today, I'll throw in new tires.
If you sign today I can throw in four new tires.
Sign today and I'll throw in new tires.
We're not adding new tires unless you're willing to take the full price.
I can't throw in new tires unless you pay the full price.
New tires only if you pay the full price.
I'd only add new tires if you paid the full price.
We could talk about new tires if you came up to $15,500.
Once you sign, I'll put new tires on it.
You'd get new tires when you pay cash.
A fresh set of tires is on me.
""")
_NO_TIRES = _rows("""
Not without new tires.
New tires aren't part of the deal.
I can't throw in new tires.
I'm not throwing in new tires at this price.
No new tires.
I won't add new tires.
The tires are close to the wear bars, and I'm not replacing them.
If you want new tires, that's on you.
If you need new tires, any shop in town can do it.
You asked about new tires; I can't do that.
If I put new tires on it, I'd lose money.
If you're worried about the tires, get them checked.
""")


def test_an_extra_that_hangs_on_something_is_given_all_the_same():
    logic, (ruling, _) = _logic("car"), _play("car", _HOLDS)
    assert [line for line in _TIRES_PROMISED if (find_problem(logic, ruling, line) or ruling).code != P_TERMS] == []
    assert _refused("car", _HOLDS, [f"{line} I'm at $15,000." for line in _NO_TIRES]) == []
    # What the refusal hangs on goes, and the rest of the sentence stays.
    said = put_right(logic, ruling, "", "I see that's a consideration, but we're not adding new tires unless you're willing to take the full price.")
    assert said == "I see that's a consideration, but we're not adding new tires."


# ---------------------------------------------------------------------------
# How far it can go
# ---------------------------------------------------------------------------

_LIMITS = _rows("""
That's the lowest I'm going to go on this one.
That's as low as I'm going.
That's the lowest I can go.
That's the lowest it goes.
That's as low as I get.
That's the bottom of what I'm willing to go for on this car.
That's bottom dollar.
That's the bottom line.
That's the floor.
$14,200 is my floor.
$14,200 is as low as I go.
$14,200 is the lowest price I can offer.
$14,200 is the minimum.
$14,200 is the limit.
$14,200, that's final.
$14,200, not a dollar less.
$14,200 firm.
The price is firm at $14,200.
I'm firm on $14,200.
I'm holding firm at $14,200.
I won't budge.
I'm not budging.
I can't budge.
The price isn't budging.
I can't move any more.
I can't move from $14,200.
I'm not moving on that.
I won't move any further.
I'm done coming down.
I have no more room.
I've got no room left.
There's no more room in it.
There's no wiggle room left.
There's no flexibility on the price.
There's nothing more I can do.
I've got nothing more to give.
I've given you everything I can.
That's all I have.
That's all there is.
That's it from me.
That's where it ends.
That's the end of it.
That's the last number I'll give you.
That's my last offer.
That's my final word.
That's my final price.
That's the final price.
This is final.
Final offer.
Final offer: $14,200.
My final number is $14,200.
My limit is $14,200.
My bottom line is $14,200.
The lowest I'll go is $14,200.
The least I'd take is $14,200.
I can't go lower than that.
I can't get lower than that.
I can't drop it any more.
I can't come down any more.
I can't take any more off.
I can't cut it any further.
I can't lower it any further.
I can't do any better.
I can't do better than $14,200.
I can't do less than $14,200.
I can't take less than $14,200.
I can't accept anything lower.
I can't sell it for less than $14,200.
I can't let it go for less than $14,200.
I won't go any lower.
I won't take less than $14,200.
I wouldn't go any lower.
I'm not going any lower.
I'm not going below $14,200.
I'm not taking a penny less.
I'm not dropping below $14,200.
I'm not able to go lower.
I'm unable to go lower.
It's not going any lower.
It can't go lower.
It doesn't get any lower.
The price can't go lower.
The price isn't coming down.
The price is non-negotiable.
$14,200 is non-negotiable.
No lower.
No less.
Not a dollar less.
Nothing less.
Any lower and I lose money.
Below that I lose money.
Below that, no deal.
It's take it or leave it.
I don't have any room to go lower.
I don't have anything left to give.
I don't go lower than that.
I don't see how we can go lower than that.
I don't think I can go any lower.
I really can't go any lower than that.
I just can't go any lower.
We can't go below that.
We won't go lower.
We've hit the bottom.
We've reached the bottom.
I've hit my floor.
I've reached my floor.
I'm at the bottom.
I'm maxed out.
You won't get it lower.
You can't get it for less.
You're getting my best and final.
That's my best and last offer.
That's my absolute bottom.
That's the absolute lowest I can go.
That's the very lowest I can go.
That's honestly the lowest I can go.
That's my breaking point.
That's the cutoff.
That's a hard stop.
That's firm.
That price is final.
""")
_NO_LIMITS = _rows("""
I'm holding firm.
The price stays at $14,200.
I can come down a little more, but not to that.
I can't go lower without a reason.
Not for that.
What's the lowest you'd go?
We can agree on a final number.
Let me have a final word with my manager.
The launch is non-negotiable.
That's my best price.
That's the very bottom of the range.
""")


def test_a_limit_is_noticed_in_whatever_words():
    assert [line for line in _LIMITS if not claims_limit(line)] == []
    assert [line for line in _NO_LIMITS if claims_limit(line)] == []


def test_once_it_has_come_down_it_does_not_hold_to_the_price_it_opened_at():
    logic, (ruling, _) = _logic("car"), _play("car", _HOLDS)
    for was, now in (
        # The default model's, at $15,000 of a list price of $15,500.
        ("I'm not comfortable moving below my listed price right now, especially with a car that has such a strong history.",
         "I'm not comfortable moving below my price right now, especially with a car that has such a strong history."),
        ("I'm holding at the asking price.", "I'm holding at my price."),
        ("I can't go below my asking price.", "I can't go below my price right now."),
        ("I'm not moving off my asking price.", "I'm not moving off my price."),
    ):
        assert find_problem(logic, ruling, was).code == P_FACT, was
        assert put_right(logic, ruling, "", was) == now
        assert find_problem(logic, ruling, now) is None
    for said in ("The asking price was $15,500, and I'm at $15,000.", "I've come down from my asking price. I'm at $15,000."):
        assert find_problem(logic, ruling, said) is None, said
    # At the price he opened at, he may.
    logic, (ruling, _) = _logic("car"), _play("car", ["Is there any flexibility on the price?"])
    assert find_problem(logic, ruling, "I'm holding at the asking price.") is None
    assert find_problem(logic, ruling, "My limit's $15,500.").code == P_LIMIT


# ---------------------------------------------------------------------------
# Which way the player went
# ---------------------------------------------------------------------------


def test_a_buyer_who_went_up_did_not_go_down():
    logic, (ruling, _) = _logic("car"), _play("car", ["I can do 12,500.", "Alright, I could borrow a bit. 13,400?"])
    assert ruling.went == 1
    was = "I can see you're willing to go a little lower, but I still need to stay above the comparable market range."
    assert find_problem(logic, ruling, was).code == P_WAY
    assert put_right(logic, ruling, "", was) == was.replace("lower", "higher")
    for said in ("You've come down a bit.", "I see you lowered your offer.", "You're dropping your number."):
        assert find_problem(logic, ruling, said).code == P_WAY, said
    for said in ("You've come up a bit.", "I see you raised your offer.", "If you go any lower, we're done.", "Can you go lower?", "You haven't gone down, I'll give you that."):
        assert find_problem(logic, ruling, said) is None, said


def test_a_designer_who_came_down_did_not_go_up():
    logic, (ruling, _) = _logic("fee"), _play("fee", ["I'd need 2,400.", "Okay, 2,200."])
    assert ruling.went == -1
    assert find_problem(logic, ruling, "I see you've gone up.").code == P_WAY
    assert put_right(logic, ruling, "", "I see you've gone up.") == "I see you've gone down."
    assert find_problem(logic, ruling, "I see you've come down.") is None


def test_one_offer_goes_no_way():
    logic, (ruling, _) = _logic("car"), _play("car", ["I can do 12,500."])
    assert ruling.went == 0 and find_problem(logic, ruling, "I see you're willing to go lower.") is None


#: The buyer has gone from $13,500 to $13,900, and Ray comes down to $14,600.
_WHERE_EACH_HAS_COME_TO = _rows("""
You've come up to $13,900, and I'm at $14,600.
You've come up to $13,900. I'm at $14,600.
You've come up to $13,900 and I'm at $14,600.
You came up to $13,900, so I'll come down to $14,600.
You're at $13,900, and I'm at $14,600.
You're at $13,900 and I'm at $14,600.
You're at $13,900 now, and I'm at $14,600.
You've moved up to $13,900, and I'm at $14,600.
You've moved to $13,900, and I'm at $14,600.
You've gone up to $13,900, and I can do $14,600.
You've come up from $13,500 to $13,900, and I'm at $14,600.
You went from $13,500 to $13,900, and I'm at $14,600.
You've come up $400, and I'm at $14,600.
I appreciate you coming up to $13,900. I can do $14,600.
I see you've come up to $13,900, but I'm at $14,600.
So you're up to $13,900, and I'm down to $14,600.
You're up to $13,900, and I'm down to $14,600.
Okay, you've come up to $13,900. That's still under what I can do. I'm at $14,600.
You've raised your offer to $13,900, and I'm at $14,600.
You've bumped it to $13,900. I can do $14,600.
You've come up to $13,900, and I've come down to $14,600.
You came to $13,900, I came to $14,600.
Now you're at $13,900 and I'm at $14,600, so we're $700 apart.
You've already come up to $13,900, and I'm at $14,600.
Thanks for coming up to $13,900. I can do $14,600.
I see you coming up to $13,900, and I can do $14,600.
You've upped it to $13,900. I'm at $14,600.
You've moved your offer up to $13,900. I'm at $14,600.
You have come up to $13,900, and I can do $14,600.
I like that you've come up to $13,900, but I'm at $14,600.
You've come up $400 and I've come down $400. I'm at $14,600.
""")
_NOT_WHERE_THEY_ARE = _rows("""
You've come down to $13,900, and I'm at $14,600.
I've come up to $13,900, and I'm at $14,600.
I've come down to $13,900.
I'm at $13,900.
I'll come to $13,900.
We've come to $13,900.
You've come up to $14,600, and I'm at $13,900.
You're at $14,600, and I'm at $13,900.
I can come down to $13,900, and you're at $14,600.
I'm down to $13,900.
Let's come to $13,900.
You come up to $13,900 and we've got a deal.
If you've come up to $13,900, it's yours.
You've come up $1,000, and I'm at $14,600.
You've come up to $14,000, and I'm at $14,600.
You've come up to $13,200, and I'm at $14,600.
You've got a deal at $13,900.
You've bought it for $13,900.
You have it at $13,900.
You've sold me at $13,900.
I'd love you coming up to $14,000.
You'd have to come up $400.
I see you come up to $13,900 and I'll take it.
You've come up to $13,900, and that works for me.
""")


def test_where_each_side_has_come_to():
    lines = ["Hi.", "Would you take 13,500?", "Okay, I could do 13,900."]
    assert _refused("car", lines, _WHERE_EACH_HAS_COME_TO) == []
    assert _let_through("car", lines, _NOT_WHERE_THEY_ARE) == []


@pytest.mark.parametrize("key, lines, was, now", [
    ("car", ["Would you take 13,500?", "Okay, I could do 13,900."], was, now) for was, now in (
        ("I've come up to $14,600.", "I've come down to $14,600."),
        ("I can go up to $14,600 for you.", "I can go down to $14,600 for you."),
        ("You've come up to $13,900, so I've come up to $14,600.", "You've come up to $13,900, so I've come down to $14,600."),
        ("You've come down to $13,900, and I've come down to $14,600.", "You've come up to $13,900, and I've come down to $14,600."),
        ("I've come down to $14,600.", ""),
        ("I can come up with a fair number: $14,600.", ""),
    )
] + [
    ("rent", ["I've been here five years and always paid on time. Could you do 1,500?"], was, now) for was, now in (
        ("I can go up to $1,595.", "I can go down to $1,595."),
        ("We could go up to 18 months. I can do $1,595.", ""),
        ("We went up to $1,624 this year. I can do $1,595.", ""),
    )
] + [
    ("fee", ["The three extra pages would be 2,400."], was, now) for was, now in (
        ("I can come down to $600.", "I can come up to $600."),
        ("I can go up to $600.", ""),
    )
])
def test_a_character_moves_its_own_figure_only_one_way(key, lines, was, now):
    """One who sells comes down, one who pays goes up. "" is a line that is right as it stands."""
    logic, (ruling, _) = _logic(key), _play(key, lines)
    problem = find_problem(logic, ruling, was, complete=True)
    if not now:
        assert problem is None
    else:
        assert problem is not None and problem.code == P_WAY
        assert put_right(logic, ruling, "", was) == now


def test_the_scenarios_line_does_not_say_again_what_was_kept():
    logic, (ruling, _) = _logic("rent"), _play("rent", ["Hi Patricia. I got the renewal notice."])
    assert ruling.fallback.startswith("I understand, but")
    said = repair_reply(logic, ruling, "I understand you received the renewal notice. The rent is $1,500.")
    assert said == "I understand you received the renewal notice. The rent I can offer is $1,624 a month."
    said = repair_reply(logic, ruling, "You received the renewal notice. The rent is $1,500.")
    assert said == "You received the renewal notice. I understand, but the rent I can offer is $1,624 a month."
