# SPDX-License-Identifier: Apache-2.0
"""A word that Britain spells another way is the same word: "new tyres" are "new tires".

Played by voice, speech-to-text wrote "13,900 out the door with new tyres and
we have a deal", and the salesman, whose last offer that was, asked whether it
was "$13,900, with nothing else attached".
"""
from __future__ import annotations

import functools
import re
from pathlib import Path
from typing import List, Sequence, Tuple

import pytest
import yaml

from convsim_core.scenario_logic import (
    ACCEPT,
    begin_turn,
    find_problem,
    finish_turn,
    initial_state,
    parse_logic,
)
from convsim_core.scenario_logic import spelling
from convsim_core.scenario_logic.spelling import as_america_spells, in_either_spelling
from convsim_core.scenario_logic.text import first_wording, fold, phrase_pattern

_PACKS = Path(__file__).resolve().parents[3] / "packs"
_SCENARIOS = {path.stem: path for path in sorted(_PACKS.glob("*/*/scenarios/*.yaml"))}


@functools.lru_cache(maxsize=None)
def _block(name: str) -> dict:
    return yaml.safe_load(_SCENARIOS[name].read_text(encoding="utf-8")).get("logic") or {}


@functools.lru_cache(maxsize=None)
def _logic(name: str):
    return parse_logic(_block(name))


def _play(name: str, lines: Sequence[str]) -> Tuple[object, object]:
    logic = _logic(name)
    state = initial_state(logic)
    for number, line in enumerate(lines, 1):
        ruling = begin_turn(logic, state, line, number)
        state = finish_turn(logic, state, ruling, ruling.fallback, []).state
    return ruling, state


#: Ray after all three of his steps, with his last offer still to make.
_WON = [
    "Comparable Civics around here sell for about 13,900.",
    "I'm paying cash, and I can sign the papers today.",
    "I have two other cars to look at this afternoon, so give me your best number.",
]


# ---------------------------------------------------------------------------
# Word by word
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("british, american", [
    ("with four new tyres", "with four new tires"),
    ("I'd need one new tyre.", "I'd need one new tire."),
    ("I can write you a cheque today.", "I can write you a check today."),
    ("My neighbours complained, and the neighbourhood's loud.", "My neighbors complained, and the neighborhood's loud."),
    ("We could do it in two instalments.", "We could do it in two installments."),
    ("I apologise. I realised it late.", "I apologize. I realized it late."),
    ("I prioritised the launch and organised the team.", "I prioritized the launch and organized the team."),
    ("I'm finalising the colours.", "I'm finalizing the colors."),
    ("I analysed the data.", "I analyzed the data."),
    ("He has a sense of humour, and good behaviour.", "He has a sense of humor, and good behavior."),
    ("I ran the call centre's programme.", "I ran the call center's program."),
    ("Whilst I was there I learnt a lot.", "While I was there I learned a lot."),
    ("Cheque or card? CHEQUE.", "Check or card? CHECK."),
])
def test_a_line_is_read_in_one_spelling(british: str, american: str) -> None:
    assert as_america_spells(british) == american
    assert as_america_spells(american) == american


@pytest.mark.parametrize("line", [
    "I'd advise a compromise: raise it, revise it, and promise me that.",
    "Four hours is our tour of the harbor.",
    "It's a surprise exercise, otherwise precise.",
    "They cancelled, and I travelled there.",  # good American too
    "My analyses were precise.",
    "Un cortado, por favor.",
    "Je voudrais deux nuits pour ma soeur, le tour du jour.",
    "Ich hätte gern ein Zimmer.",
    "$13,900, out the door.",
    "",
])
def test_the_rest_of_a_line_stays_as_it_is(line: str) -> None:
    assert as_america_spells(line) == line


def test_no_word_is_spelled_both_ways_at_once() -> None:
    british = set(spelling._WORDS.values())
    assert len(british) == len(spelling._WORDS), "two American words would share a British one"
    assert not british & set(spelling._WORDS)


def test_only_the_words_of_a_pattern_are_spelled_out() -> None:
    either = in_either_spelling(r"new\s+(?:tires|brakes)\b")
    assert all(re.fullmatch(either, said) for said in ("new tires", "new  tyres", "new brakes"))
    assert not re.fullmatch(either, "new tirestyres")
    assert in_either_spelling(r"[^\s.,;:!?…]+\bour\b") == r"[^\s.,;:!?…]+\bour\b"


# ---------------------------------------------------------------------------
# A scenario's phrases
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("phrase, line", [
    ("new tires", "I want new tyres."),
    ("new tyres", "I want new tires."),
    ("(finalize|sign) the papers", "Let's finalise the papers."),
    ("I apologise", "I apologize for that."),
    ("canceled the (plan|trip)", "I cancelled the trip."),
    ("cancelled the (plan|trip)", "I canceled the trip."),
    ("neighbor(s|)", "It's the neighbours."),
])
def test_a_phrase_is_found_in_either_spelling(phrase: str, line: str) -> None:
    assert phrase_pattern(phrase).search(fold(line))


def _in_british(text: str) -> str:
    families = [*spelling._FAMILIES, spelling._TWICE]
    return re.sub(r"[A-Za-z]{3,}", lambda found: spelling._both(found.group().lower(), families)[1], text)


@pytest.mark.parametrize("name", sorted(_SCENARIOS))
def test_every_shipped_phrase_is_found_in_british_too(name: str) -> None:
    for move in _block(name).get("moves") or []:
        for phrase in (move.get("detect") or {}).get("phrases") or []:
            said = first_wording(phrase).replace("<number>", "3").replace("...", "")
            assert phrase_pattern(phrase).search(fold(_in_british(said))), phrase


# ---------------------------------------------------------------------------
# A deal, and what the character may say of it
# ---------------------------------------------------------------------------

_TAKES_IT: List[str] = [
    "Okay, 13,900 out the door with new tires and we have a deal.",
    "13,900 with the tires.",
    "Alright, my final offer is thirteen nine, with four new tires.",
    "I can do $13,900, out the door, with four new tires.",
]


@pytest.mark.parametrize("line", _TAKES_IT)
@pytest.mark.parametrize("spelled", ["tires", "tyres"])
def test_the_last_offer_is_taken_in_either_spelling(line: str, spelled: str) -> None:
    ruling, state = _play("used_car_negotiation", [*_WON, line.replace("tires", spelled)])
    assert ruling.kind == ACCEPT and state.agreed == 13900


@pytest.mark.parametrize("spelled", ["tires", "tyres"])
def test_no_reply_gives_the_tires_away_early(spelled: str) -> None:
    logic = _logic("used_car_negotiation")
    ruling, _ = _play("used_car_negotiation", _WON[:1])
    assert find_problem(logic, ruling, f"I can do $15,000, and I'll throw in four new {spelled}.", complete=True) is not None
    assert find_problem(logic, ruling, "I can do $15,000, out the door.", complete=True) is None


@pytest.mark.parametrize("line", ["I can write you a check for it today.", "I can write you a cheque for it today."])
def test_a_cheque_today_is_cash_today(line: str) -> None:
    ruling, _ = _play("used_car_negotiation", [line])
    assert ruling.figure == 15000
