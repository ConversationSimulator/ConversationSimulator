# SPDX-License-Identifier: Apache-2.0
"""A sum of money with nothing that says so: "I was thinking ninety-eight thousand."

Asked what she had in mind, a player said "a hundred and five thousand" and
was asked back about "$150,000". The default model hears that one wrong as
often as not. So a sum said in words is given to it in figures, and a number
of the size of a salary may only be one that the player gave.
"""
from __future__ import annotations

import functools
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import begin_turn, find_amounts, find_problem, finish_turn, initial_state, parse_logic

_PATH = Path(__file__).resolve().parents[3] / "packs/official/difficult-conversations/scenarios/ask_for_raise.yaml"


@functools.lru_cache(maxsize=None)
def _logic():
    return parse_logic(yaml.safe_load(_PATH.read_text(encoding="utf-8"))["logic"])


def _rule(*lines):
    logic = _logic()
    state = initial_state(logic)
    for turn, line in enumerate(lines, 1):
        ruling = begin_turn(logic, state, line, turn)
        state = finish_turn(logic, state, ruling, "What is that based on?", []).state
    return ruling


@pytest.mark.parametrize("line, values", [
    ("I'm looking for a hundred and five thousand.", [105000]),
    ("Somewhere between a hundred and ten and a hundred and twenty thousand.", [110, 120000]),
    ("Between ninety-five and a hundred and five thousand.", [95, 105000]),
    ("A hundred and five, maybe a hundred and ten.", [105, 110]),
    ("a hundred and ten thousand dollars", [110000]),
    ("fourteen thousand five hundred", [14500]),
    ("one hundred and twenty thousand", [120000]),
    ("a hundred to a hundred and ten thousand", [100, 110000]),
    ("a hundred thousand or a hundred and ten thousand", [100000, 110000]),
    ("five hundred and a grand", [500, 1000]),
])
def test_two_sums_joined_by_and_are_two(line, values):
    """"A hundred and ten and a hundred and twenty thousand" was read as 11,020,000."""
    assert [amount.value for amount in find_amounts(line, "none")] == values


@pytest.mark.parametrize("line, said", [
    ("I'm looking for a hundred and five thousand.", "In figures, 105,000 is what they say below."),
    ("Somewhere between a hundred and ten and a hundred and twenty thousand.", "In figures, 110,000 and 120,000 is what they say below."),
    ("Between ninety-five and a hundred and five thousand.", "In figures, 95,000 and 105,000 is what they say below."),
    ("I was thinking ninety-eight thousand dollars.", "In figures, $98,000 is what they say below."),
    # In figures already, or nothing that is sure to be a sum.
    ("$105,000.", None), ("105k would be fair.", None), ("I've been here two years.", None), ("One fifteen.", None),
])
def test_a_sum_in_words_is_given_to_the_model_in_figures(line, said):
    assert [text for text in _rule(line).lines if text.startswith("In figures")] == ([said] if said else [])


_CASE = ("I've taken over the whole onboarding project since March.", "It cut our churn by eight percent.")


@pytest.mark.parametrize("line, right, wrong", [
    (
        "I'm looking for a hundred and five thousand.",
        ["A hundred and five thousand?", "$105,000 is a real number.", "105,000. Where does that come from?", "105K. Based on what?",
         "Eight percent less churn is a result. What is it based on?", "What happened in March?", "You've had 2 hires so far."],
        ["A hundred and fifty thousand?", "$150,000? That's a jump.", "150,000? That's a jump.", "One hundred fifty thousand, then.",
         "So, a hundred and ten thousand. What supports it?", "Ninety-five thousand is what you make now.", "150K is a lot."],
    ),
    (
        "Somewhere between a hundred and ten and a hundred and twenty thousand.",
        ["$110,000 to $120,000. What is that based on?", "A hundred and ten to a hundred and twenty thousand. Why?"],
        ["$100,000 to $120,000. What is that based on?", "$115,000, then."],
    ),
    # The short forms that people say pay in.
    ("I was thinking one fifteen.", ["$115,000? What is that based on?"], ["$150,000? What is that based on?"]),
    ("One oh five.", ["$105,000? What is that based on?"], ["$150,000? What is that based on?"]),
    ("One twenty-five would feel right.", ["$125,000? What is that based on?"], ["$120,000? What is that based on?"]),
    ("I was thinking ninety-eight.", ["$98,000? What is that based on?"], ["$89,000? What is that based on?"]),
])
def test_only_the_player_s_own_number_is_said_back(line, right, wrong):
    ruling = _rule(*_CASE, line)
    for reply in right:
        problem = find_problem(_logic(), ruling, reply, complete=True)
        assert problem is None, (reply, problem.text)
    for reply in wrong:
        assert find_problem(_logic(), ruling, reply, complete=True) is not None, reply


@pytest.mark.parametrize("line, reply, fine", [
    ("We went from forty thousand to sixty thousand users.", "Sixty thousand users is real growth. What was your part?", True),
    ("We went from forty thousand to sixty thousand users.", "60,000 is real growth. What was your part?", True),
    ("We went from forty thousand to sixty thousand users.", "From 40,000 to 60,000: what was your part?", True),
    ("We have 60,000 customers now.", "60,000 active customers. What was your part in that?", True),
    ("We have 60,000 customers now.", "80,000 active customers. What was your part in that?", False),
])
def test_a_large_count_may_be_said_back_as_well(line, reply, fine):
    assert (find_problem(_logic(), _rule(line), reply, complete=True) is None) == fine
