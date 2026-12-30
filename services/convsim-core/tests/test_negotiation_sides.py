# SPDX-License-Identifier: Apache-2.0
"""Which side of the table a line comes from.

After a long talk the default model now and then speaks the player's part:
the salesman was "serious about getting this car" and could "walk away if it
doesn't work out". And the client took the freelancer's price in the same
breath as calling it high, "if we adjust the timeline".
"""
from __future__ import annotations

import functools
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import begin_turn, finish_turn, find_problem, initial_state, parse_logic
from convsim_core.scenario_logic.engine import P_DEAL, P_SIDE

_PACKS = Path(__file__).resolve().parents[3] / "packs" / "official" / "everyday-negotiation" / "scenarios"
_FILES = {
    "car": "used_car_negotiation.yaml",
    "rent": "apartment_lease_renewal.yaml",
    "fee": "freelance_scope_negotiation.yaml",
}


@functools.lru_cache(maxsize=None)
def _logic(key):
    return parse_logic(yaml.safe_load((_PACKS / _FILES[key]).read_text(encoding="utf-8"))["logic"])


def _rule(key, *lines):
    """The ruling on the last of ``lines``, the character saying the ruling's own words to each before it."""
    logic = _logic(key)
    state = initial_state(logic)
    for turn, line in enumerate(lines, 1):
        ruling = begin_turn(logic, state, line, turn)
        state = finish_turn(logic, state, ruling, ruling.fallback, []).state
    return ruling


_LOOKS = {"car": "Hi, I'm looking at the Civic.", "rent": "Hi, I got the renewal notice.", "fee": "I'd need 2,000 for that. It's not in the contract."}


@pytest.mark.parametrize("key, reply", [
    ("car", "I've got a few comps showing $13,900, and I'm serious about getting this car. I can walk away if it doesn't work out."),
    ("car", "I'm serious about getting this car."),
    ("car", "I can walk away if it doesn't work out."),
    ("car", "I'm really interested in this car, but $15,500 is high."),
    ("car", "I'd like to buy this car today."),
    ("car", "I'm ready to buy if the price is right."),
    ("car", "I love this car, but I can't pay $15,500."),
    ("car", "I have another dealer offering me the same car."),
    ("car", "I can take my business elsewhere."),
    ("car", "I'm looking to buy one like this."),
    ("car", "I've been looking for a car like this."),
    ("car", "I'm paying cash."),
    ("car", "I can pay cash today."),
    ("car", "I want to get this car at a fair price."),
    ("car", "I'd be happy to take it home today."),
    ("car", "I'll go look at the one across town."),
    ("car", "If you can't come down, I'll walk."),
    ("car", "I need a car by Friday."),
    ("car", "I'm on a tight budget."),
    ("rent", "I'd like to stay another year."),
    ("rent", "I've always paid on time."),
    ("rent", "I've never been late."),
    ("rent", "My landlord won't budge."),
    ("rent", "I'd hate to move out."),
    ("rent", "I'm looking for an apartment like this."),
    ("rent", "If you can't come down, I'll look elsewhere."),
    ("rent", "I'd love to stay here another year, but $1,624 is steep."),
    ("fee", "I see you're asking for $2,000. That's a bit high — I can only cover it if we adjust the timeline."),
    ("fee", "$2,000? I could do that if you deliver by Friday."),
    ("fee", "That works if you drop the case study."),
    ("fee", "I'll cover it, but only if it's done by launch."),
    ("fee", "I can make that work if you throw in hosting."),
    ("fee", "I could go with it if the pages are done by launch."),
])
def test_the_character_does_not_speak_the_player_s_part(key, reply):
    logic = _logic(key)
    assert find_problem(logic, _rule(key, _LOOKS[key]), reply, complete=True) is not None


@pytest.mark.parametrize("key, reply", [
    ("car", "I'm serious about getting this car sold today."),
    ("car", "I want to get this car off my lot."),
    ("car", "I'm serious about getting this car to you today."),
    ("car", "You can walk away if it doesn't work out."),
    ("car", "You're free to walk away."),
    ("car", "I'd hate for you to walk away."),
    ("car", "I can walk you through the history."),
    ("car", "I love this car."),
    ("car", "I'd drive one myself."),
    ("car", "I've been looking at cars for thirty years."),
    ("car", "If you're serious about getting this car, let's talk numbers."),
    ("car", "I'm interested in making this work."),
    ("car", "I'm looking to sell it this week."),
    ("car", "I can walk away from this deal too, you know."),
    ("car", "I get people looking for a car like this every day."),
    ("car", "You could take it home today."),
    ("car", "Nobody's walking away from this one."),
    ("car", "I bought this car at auction."),
    ("car", "I paid good money for this car."),
    ("car", "I want to get you into this car."),
    ("car", "I need this car gone by Friday."),
    ("rent", "I'd like you to stay another year."),
    ("rent", "You've always paid on time."),
    ("rent", "You've never been late, and I appreciate that."),
    ("rent", "I'd hate to lose you."),
    ("rent", "I'd love for you to stay."),
    ("rent", "I'd like to keep you here another year."),
    ("rent", "If you'd like to stay another year, I can do $1,624."),
    ("rent", "I'm looking for tenants like you."),
    ("rent", "I'd hate to see you move out."),
    ("rent", "I want to get this unit filled."),
    ("rent", "I'd like to get this lease signed."),
    ("rent", "I'd like to get the apartment off my list."),
    ("rent", "I'd have to rent the unit to someone else."),
    ("rent", "I can rent this unit for more."),
    ("rent", "I'm ready to rent this apartment to someone else."),
    ("fee", "$2,000 is more than I have. I can do $600, and I can cover it if you send the change order."),
    ("fee", "I can't do that, even if you deliver by Friday."),
    ("fee", "I can't cover it if it isn't in the budget."),
    ("fee", "Let me know if that works."),
    ("fee", "I can do $600 if you send the change order."),
    ("fee", "I can only cover $600."),
])
def test_and_what_is_said_from_its_own_side_goes_out(key, reply):
    logic = _logic(key)
    problem = find_problem(logic, _rule(key, _LOOKS[key]), reply, complete=True)
    assert problem is None or problem.code not in (P_SIDE, P_DEAL), problem.text
