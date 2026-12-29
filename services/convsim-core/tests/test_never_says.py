# SPDX-License-Identifier: Apache-2.0
"""What is not so while a stage lasts, and the character says all the same.

The blender was bought four months ago, and the store takes things back for 90
days. Told that the receipt is lost, the clerk on the default model gave that
as the reason in one answer of four: "Without a receipt, we can't process a
return." The player would go and look for the receipt, and be told no again.
"""
from __future__ import annotations

import copy
import functools
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import (
    LogicError, begin_turn, find_problem, finish_turn, initial_state, lint_lines, parse_logic, repair_reply,
)
from convsim_core.scenario_logic.engine import P_UNTRUE

_REFUND = Path(__file__).parents[3] / "packs" / "official" / "everyday-negotiation" / "scenarios" / "customer_service_refund.yaml"


def _raw():
    return yaml.safe_load(_REFUND.read_text(encoding="utf-8"))["logic"]


@functools.lru_cache(maxsize=None)
def _logic():
    return parse_logic(_raw())


def _at_the_policy(line="I don't have the receipt, but I paid with my card."):
    logic = _logic()
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "Hi. The blender I bought is broken.", 1)
    state = finish_turn(logic, state, ruling, "I'm sorry to hear that. It was four months ago, and our return window is 90 days.", None, 1).state
    return begin_turn(logic, state, line, 2)


_FALSE_REASONS = """
I understand you're concerned about the blender. Without a receipt and since it's been four months past the return window, we can't process a store return.
Without a receipt, we can't process a return, and since it's been four months past the 90-day window, that policy remains in effect.
The store's return policy has expired since your purchase was four months ago, and without a receipt, we can't process a return.
I understand you're concerned about losing your receipt, but without it, we can't process a return beyond the 90-day window.
We can't take it back without a receipt.
We can't even take it back without a receipt.
Since you don't have the receipt, I'm unable to process this.
Because there's no receipt, I can't look into it.
We need a receipt to process that.
I'd need your receipt to do anything.
I can't do anything without proof of purchase.
There's no receipt, so I can't help.
Unfortunately a missing receipt means no return.
I'm sorry, without the receipt there's nothing I can do.
""".strip().splitlines()

_TRUE_ONES = """
A receipt isn't needed to confirm this policy: it was four months ago, and that's past our window.
That policy applies regardless of whether a receipt is available.
Even with a receipt, we're unable to process returns after 90 days from purchase.
Even without a receipt, the answer would be the same: it was bought four months ago.
Even if you came in without a receipt, the answer would be the same.
With or without a receipt, the 90 days have passed.
You don't need a receipt for this. It was bought too long ago.
You wouldn't need the receipt; the window closed after 90 days.
I see you're without a receipt, and that isn't the problem: the 90 days have passed.
I understand you don't have the receipt, but it's the date that decides it.
Unfortunately it was bought four months ago, and no receipt can extend that policy.
I know it's hard to be without it before your party, but the window has closed.
A lost receipt isn't the problem, the date is.
""".strip().splitlines()


@pytest.mark.parametrize("reply", _FALSE_REASONS)
def test_a_reason_that_is_none_is_not_given(reply):
    problem = find_problem(_logic(), _at_the_policy(), reply, complete=True)
    assert problem is not None and problem.code == P_UNTRUE
    assert "here that is not so" in problem.text


@pytest.mark.parametrize("reply", _TRUE_ONES)
def test_what_is_said_of_it_and_true_passes(reply):
    assert find_problem(_logic(), _at_the_policy(), reply, complete=True) is None


def test_the_stage_after_it_may_ask_for_the_receipt():
    ruling = _at_the_policy("It has a one-year warranty, though.")
    assert ruling.never == ()
    assert find_problem(_logic(), ruling, "You're right. I need a receipt or the order number to go on.", complete=True) is None


def test_what_is_put_in_its_place_gives_the_true_reason():
    said = repair_reply(_logic(), _at_the_policy(), "I understand. Without a receipt, we can't process a return.")
    assert "without a receipt" not in said.lower()
    assert "90" in said


def test_a_stage_that_never_says_something_has_a_line_to_say_instead():
    raw = copy.deepcopy(_raw())
    stage = next(stage for stage in raw["stages"] if stage["id"] == "policy")
    del stage["withhold"], stage["line"]
    with pytest.raises(LogicError, match="is required with never_says"):
        parse_logic(raw)


def test_its_own_line_does_not_say_it_either():
    raw = copy.deepcopy(_raw())
    stage = next(stage for stage in raw["stages"] if stage["id"] == "policy")
    stage["line"] = "I'm sorry, we can't take it back without a receipt."
    with pytest.raises(LogicError, match="which this stage never says"):
        parse_logic(raw)


def test_the_shipped_lines_pass():
    assert lint_lines(_logic()) == []
