# SPDX-License-Identifier: Apache-2.0
"""A line that says one word over and over is ruled on as soon as any other.

Speech-to-text gets stuck now and then and writes "today today today" to the
end of the line, and so does a small model. A pattern that can read such a run
in two ways for every word of it takes twice as long with each, and thirty of
them would hold the turn for minutes.
"""
from __future__ import annotations

import functools
import time
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import begin_turn, find_problem, finish_turn, initial_state, parse_logic, repair_reply
from convsim_core.scenario_logic.text import unstuck

_PACKS = Path(__file__).parents[3] / "packs" / "official"
_FILES = {
    "car": "everyday-negotiation/scenarios/used_car_negotiation.yaml",
    "rent": "everyday-negotiation/scenarios/apartment_lease_renewal.yaml",
    "fee": "everyday-negotiation/scenarios/freelance_scope_negotiation.yaml",
    "cafe": "language-cafe/scenarios/spanish_coffee.yaml",
    "store": "language-cafe/scenarios/japanese_convenience_store.yaml",
}
#: Enough for a pattern that doubles its work with every word to be far too slow, and still to come to an end.
_TIMES = 26
_SECONDS = 5.0


@functools.lru_cache(maxsize=None)
def _logic(key: str):
    logic = parse_logic(yaml.safe_load((_PACKS / _FILES[key]).read_text(encoding="utf-8"))["logic"])
    # The first line of a scenario is slower: its patterns are made on it.
    find_problem(logic, begin_turn(logic, initial_state(logic), "Hello, um, 600.", 1), "Hello. 600?", complete=True)
    return logic


def _took(key: str, line: str, reply: str) -> float:
    logic = _logic(key)
    start = time.perf_counter()
    state = initial_state(logic)
    ruling = begin_turn(logic, state, line, 1)
    find_problem(logic, ruling, reply, complete=True)
    finish_turn(logic, state, ruling, repair_reply(logic, ruling, reply))
    return time.perf_counter() - start


@pytest.mark.parametrize("key, before, word, after", [
    # Every one of the first eight once held the turn for more than half a minute.
    ("car", "I'd pay 14,200", " cash", " today, um"),
    ("car", "How does 14,200", " cash", " hmm"),
    ("car", "I'll take it at 15,500", " ok", " so"),
    ("car", "For 14,200", " today", " I guess"),
    ("car", "For 14,200", " today", " would we"),
    ("cafe", "¿", "Perdón ", "cuánto me dijiste?"),
    ("cafe", "", "Perdón ", ""),
    ("store", "", "それでは", "おにぎり"),
    ("car", "I'd pay 14,200", " tops", ""),
    ("car", "", "Now, ", "how many miles are on it?"),
    ("car", "", "Yes, ", "is that so?"),
    ("car", "", "Erm, ", "yes"),
    ("rent", "", "Erm ", "forget the longer lease"),
    ("rent", "I'd sign for 1,560", " a month", " or so"),
    ("fee", "600", " a page", " and then some"),
    ("cafe", "Quiero ", "un ", "café"),
    ("cafe", "", "No, ", "un té"),
    ("store", "おにぎりを二つ、", "じゃあ、", "三つ"),
    ("store", "", "サケ、", "サケのおにぎりをください"),
    # What a character says, rather than a player.
    ("cafe", "", "vale ", ""),
    ("cafe", "", "Vale,", ""),
    ("cafe", "", "oh ", "no tenemos cerveza"),
    ("cafe", "", "oh,", "tenemos cerveza"),
    # Read in two ways, every one of them: "para él, y" and "para el y...".
    ("cafe", "¿", "para él y ", "uno más?"),
    ("cafe", "¿", "you want ", "one more?"),
    ("cafe", "¿", "quieres,", "una más?"),
    ("cafe", "Dos cruasanes, ", "digo,", " tres, y un té"),
    ("store", "", "他はいいえ", "です"),
    ("store", "おにぎり", "5つ", "300円"),
    ("store", "おにぎり", "お値段", "300円"),
    ("car", "kbb", " on a today", " 14,200"),
    ("car", "I'd pay", " a total of", " 14,200"),
    ("car", "I'd pay", " nearer to", " 14,200"),
    ("car", "ya", " done deal", " it is"),
])
def test_a_word_said_over_and_over_holds_nothing_up(key, before, word, after):
    line = before + word * _TIMES + after
    assert _took(key, line, line) < _SECONDS


@pytest.mark.parametrize("key, before, after", [
    ("car", "I'd pay 14,200", "cash"), ("rent", "I'd sign at 1,560", "today"), ("cafe", "un café", "con leche"), ("store", "おにぎり", "を二つ"),
])
@pytest.mark.parametrize("blank", [" ", "\t", "\u3000", "\n", ".", ",", "-"])
def test_a_long_run_of_blanks_or_marks_holds_nothing_up(key, before, after, blank):
    line = before + blank * 900 + after
    assert _took(key, line, line[:600]) < _SECONDS


@pytest.mark.parametrize("line, read", [
    ("vale vale vale vale vale vale", "vale vale vale"),
    ("Vale, vale, vale, vale, vale, vale, un té.", "Vale, vale, vale, un té."),
    ("no no no no no", "no no no"),
    ("I'll take it I'll take it I'll take it I'll take it I'll take it", "I'll take it I'll take it I'll take it"),
    ("you know you know you know you know you know I mean it", "you know you know you know I mean it"),
    ("はいはいはいはいはいはい", "はいはいはい"),
    ("お茶お茶お茶お茶お茶お茶ください。", "お茶お茶お茶ください。"),
    ("えーーーーーーっと、お茶をください。", "えーーーっと、お茶をください。"),
])
def test_what_is_said_over_and_over_is_read_as_said_three_times(line, read):
    assert unstuck(line) == read


@pytest.mark.parametrize("line", [
    "no no no no", "Hola, un té, por favor.", "", " vale ",
    # So many teas, and numbers: with some of it left out, each would be another.
    "Un té y un té y un té y un té y un té y un té.", "another tea and another tea and another tea and another tea and another tea",
    "お茶一つ、お茶一つ、お茶一つ、お茶一つ、お茶一つ、お茶一つください。", "一つ一つ一つ一つ一つ一つください",
    "1 000 000 000 000 000 000", "14 14 14 14 14 14", "fourteen fourteen fourteen fourteen fourteen fourteen", "九" * 30,
    "I can do 14,000 " * 6,
])
def test_nothing_that_counts_is_shortened(line):
    assert unstuck(line) == line


def test_so_many_teas_are_so_many():
    logic = _logic("cafe")
    for times in (2, 5, 6, 8):
        ruling = begin_turn(logic, initial_state(logic), " y ".join(["un té"] * times) + ", por favor.", 1)
        assert dict(ruling.on_bill) == {"te": times}


def test_a_run_of_blanks_changes_nothing():
    logic = _logic("car")
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "I'd   pay\t\t14,200    cash     today.", 1)
    assert ruling == begin_turn(logic, state, "I'd pay 14,200 cash today.", 1)
    assert ruling.offer is not None and ruling.offer.value == 14200
