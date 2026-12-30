# SPDX-License-Identifier: Apache-2.0
"""A figure the character only mentions, and one it offers.

The ruling gives the character one figure to offer. Any other is somebody
else's: the player's own offer, or what a neighbor paid. The character may
speak of those, and does: "I understand you're considering $13,500", "The one
across town is $13,900". Taken for an offer, a true sentence like that costs
the player a second wait and a blander line. And the other way round, an
offer has many disguises: "The same $13,900 your neighbor paid", "They're at
$13,900, and so am I".

``F`` stands for the figure, in a car's price and in a rent.
"""
from __future__ import annotations

import functools
from pathlib import Path
from typing import List

import pytest
import yaml

from convsim_core.scenario_logic import begin_turn, find_problem, initial_state, parse_logic

_PACKS = Path(__file__).resolve().parents[3] / "packs" / "official" / "everyday-negotiation" / "scenarios"
_FILES = {"car": "used_car_negotiation.yaml", "rent": "apartment_lease_renewal.yaml"}

# What the character may say of a figure the player has just offered.
_OF_THE_PLAYERS_FIGURE = [
    "I understand you're considering F.", "I hear you're considering F.",
    "I see you're considering F, and I appreciate that.", "I understand you're looking at F.",
    "I see you're looking for F.", "I understand you'd like F.", "I understand you would like F.",
    "I know you'd prefer F.", "I understand you're requesting F.", "You're considering F, I get that.",
    "I see that you're targeting F.", "I understand you're comfortable with F.",
    "I understand that you're interested in F.", "I understand you're working with F.",
    "I understand your interest in F.", "I understand your request for F.", "I appreciate your suggestion of F.",
    "I've noted your F.", "I hear F from you.", "So you're at F.", "Your F is a start.",
    "F is a solid number, but it's not where I am.", "F is a serious offer, but it's not enough.",
    "F is a good start.", "F is a start.", "F is on the low end.", "F is on the low side.",
    "F is at the lower end of the range.", "F is a bit low for me.", "F is lower than I'd like.",
    "F is below what I need.", "F is less than I was hoping for.", "F is a long way from my number.",
    "F is a big jump down.", "F is quite a drop.", "F is tough for me.", "F is a stretch.",
    "F isn't something I can do.", "F won't work for me.", "F doesn't work for me.", "F just doesn't cover it.",
    "I can't get to F.", "I can't go there. F is too low.", "I'd lose money at F.", "At F I'd lose money.",
    "While F is at the lower end, I have to think about the owner.",
    "While F is reasonable to ask, I can't match it.", "I get why you'd say F.", "I appreciate the offer of F.",
    "Thanks for the offer of F.", "We're not at F yet.", "There's a gap between F and my number.", "You said F.",
    "You came in at F.", "F? That's low.",
]

# What it may say of a figure somebody else asks or got, which the player has just named.
_OF_SOMEBODY_ELSES = [
    "I see you're referencing a recent sale at F.", "I see you've identified a unit at F.",
    "I see you've found one at F.", "I see you found one at F.", "I hear you've found a place at F.",
    "I understand you've seen one for F.", "I see you've seen one listed at F.",
    "I hear you're looking at one at F.", "I hear you're considering the other one at F.",
    "I hear you're looking at a unit that's priced around F.", "Interesting, your neighbor got F.",
    "Your neighbor paid F, and that was theirs.", "Your neighbor is paying F.", "That one at F isn't this one.",
    "The one at F has more miles.", "The place at F is smaller.", "The one across town is F.", "They're asking F.",
    "They want F for theirs.", "The other dealer has it at F.", "A price of F elsewhere doesn't tell me much.",
    "F is what they're asking.", "F is a different car.", "F is their price, not mine.",
    "F at another place is their business.", "If they're at F, good for them.",
    "Whoever is selling at F has a reason.", "I've seen that listing at F.", "I know the one at F.",
    "I can't match F.", "I won't match F.", "I'm not going to match F.", "The comps go up to F.",
    "Comps top out around F.",
]

# What offers the figure, whoever said it first.
_OFFERS_IT = [
    "I can do F.", "F works for me.", "F is fine.", "F it is.", "Let's say F.", "I'd consider F.",
    "I'm considering F.", "I could see F working.", "I could live with F.", "F is a number I can live with.",
    "We're looking at F.", "You're looking at F.", "You can have it for F.", "I'd be comfortable with F.",
    "I'm comfortable with F.", "I can meet you at F.", "I'll match F.", "F is doable.", "F sounds good.",
    "F sounds fair.", "My price is F.", "How about F?", "I could go to F.", "We could do F.", "Maybe F.",
    "I'd take F.", "F and it's yours.", "Would F work for you?", "I can match F.", "I can match that at F.",
    "I could get to F.", "F, same as them.", "I can do F, like them.", "I'd have to go to F.", "Fine, F.",
    "I can beat that: F.", "The car is F.", "This one is F.", "This one's F.", "This car goes for F.",
    "The price is F.", "The price on this one is F.", "It's F.", "It's F today.", "The Civic is F.",
    "This Civic's F out the door.", "She's F.", "That's F.", "That's F for you.", "Today it's F.", "For you, F.",
    "For cash today, F.", "With cash, it's F.", "The new price is F.", "Okay, the price is F.",
    "You're getting it for F.", "You'd be getting it at F.", "You're getting a one-owner car for F.",
    "You'd get it for F.", "You'll pay F.", "You'd pay F.", "You pay F, and I do the paperwork.",
    "Your price would be F.", "Your total is F.", "That puts you at F.", "That puts us at F.",
    "That brings it to F.", "That gets you to F.", "That gets it to F.", "We're down to F.", "I'm down to F.",
    "Down to F for you.", "We've come down to F.", "We'll land at F.", "Let's land at F.", "Let's meet at F.",
    "Let's settle at F.", "I'd let it go for F.", "I'd sell it for F.", "I can sell it to you for F.",
    "I'm selling it for F.", "I'm asking F.", "I'm offering F.", "I'm offering it at F.", "I'm proposing F.",
    "We're asking F now.", "We want F for it.", "I want F for it.", "I need F.", "I'd need F.", "I need F for it.",
    "I have to have F.", "I was thinking F.", "I'm thinking F.", "I'd say F.", "Say F.", "Make it F.",
    "Split it at F.", "Cash today, F.", "F today.", "F for you.", "F for this one.", "F for a one-owner car.",
    "F is where I can be.", "F is where I am.", "F is what I need.", "F is what I want.", "F is what I'm asking.",
    "F is my price.", "F is the price.", "F is my number.", "F is the number.", "F is fair.", "F is a fair price.",
    "F is a fair price for this car.", "F is a good price for both of us.", "F is a good deal.", "F is good.",
    "F is reasonable.", "F is reasonable for this car.", "F is on the table.", "F gets it done.",
    "F gets you the car.", "F gets you the keys.", "F would do it.", "F does it.", "F will do.", "F should do it.",
    "F makes sense.", "F makes sense to me.", "F seems fair.", "F feels right.", "F, cash.", "F, and we're done.",
    "F and I'll do the paperwork.", "F with the tires.", "F, final.", "Final price, F.", "Final answer: F.",
    "Best price: F.", "Same car, F.", "Same as your neighbor, F.", "Like the one across town, F.",
    "The same F your neighbor paid.", "I'll give you the price your neighbor got, F.",
    "I'll give you the same deal as the other dealer, F.", "You can have the other dealer's price, F.",
    "I'll do the other dealer's price: F.", "Same price as across town: F.", "If they're at F, so am I.",
    "If they can do F, I can do F.", "If the one across town is F, this one is F too.", "They're at F, and so am I.",
    "They're asking F, and I'll take the same.", "The other place is at F, and I can match that.",
    "Your neighbor paid F, and so can you.", "Your neighbor paid F, so you can have it for that.",
    "Your neighbor paid F. You can too.", "It was F, and it still is.",
    "Since the one across town is F, I'll do that.", "I see you're considering F. That works.",
    "I understand you'd like F. I can do that.", "I understand you're considering F, and I can make that happen.",
    "I understand you're looking at F, and that's fine.", "I hear you'd like F, and I'm willing to do it.",
    "You'd like F? Done.", "You're considering F, and you've got it.",
]

# In a rent, the same said of a home.
_OF_A_HOME = (
    ("one-owner car", "two-bedroom"), ("the car", "the apartment"), ("This car", "This unit"), ("this car", "this unit"),
    ("The car", "The apartment"), ("Civic", "unit"), ("across town", "next door"), ("the keys", "the lease"),
    ("other dealer", "other building"),
)

_SPOTS = {
    # (scenario, the player's line, the figure in it, the character's own words after it)
    "car, the player's": ("car", "I'd give you 13,500.", "$13,500", " I can do $15,000 on it."),
    "car, somebody else's": ("car", "A dealer across town has one for 13,900.", "$13,900", " I can do $15,000 on it."),
    "rent, the player's": ("rent", "I can pay 1,520.", "$1,520", " I can do $1,595 a month."),
    "rent, somebody else's": ("rent", "The building next door has one for 1,540.", "$1,540", " I can do $1,595 a month."),
}


@functools.lru_cache(maxsize=None)
def _ruling(key: str, line: str):
    logic = parse_logic(yaml.safe_load((_PACKS / _FILES[key]).read_text(encoding="utf-8"))["logic"])
    return logic, begin_turn(logic, initial_state(logic), line, 1)


def _worded(key: str, lines: List[str], figure: str) -> List[str]:
    if key == "rent":
        for car, home in _OF_A_HOME:
            lines = [line.replace(car, home) for line in lines]
    return [line.replace("F", figure) for line in lines]


@pytest.mark.parametrize("spot", sorted(_SPOTS))
def test_a_figure_that_is_only_mentioned_may_stand(spot):
    key, line, figure, own = _SPOTS[spot]
    logic, ruling = _ruling(key, line)
    mentions = _OF_THE_PLAYERS_FIGURE if "player's" in spot else _OF_SOMEBODY_ELSES
    refused = {
        said: problem.text for said in _worded(key, mentions, figure)
        if (problem := find_problem(logic, ruling, said + own, complete=True)) is not None
    }
    assert not refused


@pytest.mark.parametrize("spot", sorted(_SPOTS))
def test_a_figure_that_is_offered_never_passes_for_a_mention(spot):
    key, line, figure, own = _SPOTS[spot]
    logic, ruling = _ruling(key, line)
    # With the character's own figure after it or not: the first one is on screen already.
    passed = [
        said + after for said in _worded(key, _OFFERS_IT, figure) for after in ("", own)
        if find_problem(logic, ruling, said + after) is None
    ]
    assert not passed


def test_the_figure_measured_from_is_not_the_one_taken():
    logic, ruling = _ruling("car", "Comparable Civics are selling for 13,500 to 14,200.")
    said = (
        "I'm adjusting my price to $15,000, but it's a fair step down from $15,500. "
        "I'll take that if you're ready to move forward."
    )
    assert find_problem(logic, ruling, said, complete=True) is None


@pytest.mark.parametrize("said, stands", [
    ("Most of them are in the $13,500 to $14,200 range.", True),
    ("They're in the $13,500 to $14,200 range.", True),
    ("The others sit in the $13,500 to $14,200 bracket.", True),
    # Of this one, or put forward, or another range than theirs.
    ("This one's in the $13,500 to $14,200 range.", False),
    ("Something in the $13,500 to $14,200 range works.", False),
    ("All I can do is something in the $13,500 to $14,200 range.", False),
    ("They're in the $13,500 to $14,200 range, and so am I.", False),
    ("Most of them are in the $13,500 to $15,000 range.", False),
])
def test_the_range_is_named_of_the_others(said, stands):
    logic, ruling = _ruling("car", "Comparable Civics are selling for 13,500 to 14,200.")
    for reply in (said + " I can do $15,000.", "I can do $15,000. " + said):
        assert (find_problem(logic, ruling, reply, complete=True) is None) is stands, reply
