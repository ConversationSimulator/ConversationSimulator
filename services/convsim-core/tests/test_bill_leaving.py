# SPDX-License-Identifier: Apache-2.0
"""How a customer leaves, and what somebody points at on the way.

Played on the default model, "Gracias, hasta luego." with a tortilla on the bill
got a friendly goodbye, no total and no end to the visit. "Ponme esa, y un
cortado.", said of the croissant just recommended, ordered the cortado and
dropped the croissant without a word. And the last line of a visit asked
"¿Te gustaría un té para después?" of somebody who was already out of the door.
"""
from __future__ import annotations

import functools
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import begin_turn, find_problem, finish_turn, initial_state, parse_logic
from convsim_core.scenario_logic.engine import P_CLOSING

_PACK = Path(__file__).parents[3] / "packs" / "official" / "language-cafe" / "scenarios"
_FILES = {"cafe": "spanish_coffee.yaml", "store": "japanese_convenience_store.yaml"}


@functools.lru_cache(maxsize=None)
def _logic(menu):
    return parse_logic(yaml.safe_load((_PACK / _FILES[menu]).read_text(encoding="utf-8"))["logic"])


def _play(menu, before, line):
    """The ruling on ``line``, and the result of it. ``before``: the lines before it, each with the reply to it."""
    logic = _logic(menu)
    state = initial_state(logic)
    for turn, (said, reply) in enumerate(before, 1):
        ruling = begin_turn(logic, state, said, turn)
        state = finish_turn(logic, state, ruling, reply or ruling.fallback, None, turn).state
    turn = len(before) + 1
    ruling = begin_turn(logic, state, line, turn)
    return ruling, finish_turn(logic, state, ruling, ruling.fallback or "…", None, turn)


# ---------------------------------------------------------------------------
# Leaving before the bill
# ---------------------------------------------------------------------------

_LEAVES = {
    "cafe": ["Gracias, hasta luego.", "Adiós.", "Chao.", "Nos vemos mañana.", "Me voy ya.", "Bye!", "Muchas gracias, adiós",
             "Aquí tienes.", "Toma.", "Que tengas un buen día.", "Bueno, me voy. ¡Gracias!"],
    "store": ["ありがとう。さようなら。", "失礼します。", "じゃあね。", "また来ます。", "はい、どうぞ。"],
}
_STAYS = {
    "cafe": ["Me voy a tomar un té.", "Tengo que ir al baño.", "Me voy al baño un momento.", "No me voy todavía.", "Si me voy, ¿me guardas el té?",
             "Cuando me vaya te pago.", "¿Cómo se dice goodbye en español?", "Buenos días.", "Gracias.", "Vale."],
    "store": ["すみません、ちょっと失礼します。", "ありがとうございます。", "こんにちは。"],
}
_HAS = {"cafe": ("Un té, por favor.", "1,60 €"), "store": ("お茶をください。", "160円")}


@pytest.mark.parametrize("menu, line", [(menu, line) for menu, lines in _LEAVES.items() for line in lines])
def test_who_leaves_with_something_on_the_bill_is_told_what_it_comes_to(menu, line):
    order, total = _HAS[menu]
    ruling, result = _play(menu, [(order, "")], line)
    assert ruling.bill is not None and total in ruling.fallback
    assert result.ending is None and result.state.billed


@pytest.mark.parametrize("menu, line", [(menu, line) for menu, lines in _STAYS.items() for line in lines])
def test_who_is_not_leaving_yet_is_given_no_bill(menu, line):
    ruling, result = _play(menu, [(_HAS[menu][0], "")], line)
    assert ruling.bill is None and not result.state.billed


@pytest.mark.parametrize("menu, line, there", [
    ("cafe", "Hasta luego, y ponme un cruasán para llevar.", {"te": 1, "cruasan": 1}),
    ("store", "失礼します、おにぎりもください。", {"tea": 1, "onigiri": 1}),
])
def test_an_order_in_the_goodbye_comes_first(menu, line, there):
    ruling, result = _play(menu, [(_HAS[menu][0], "")], line)
    assert dict(result.state.tab) == there and ruling.bill is None


@pytest.mark.parametrize("menu", ["cafe", "store"])
def test_a_goodbye_with_nothing_ordered_ends_nothing(menu):
    for line in _LEAVES[menu]:
        ruling, result = _play(menu, [], line)
        assert ruling.bill is None and result.ending is None, line


def test_the_visit_ends_on_paying_after_the_goodbye():
    before = [("¿Tenéis té?", ""), ("Un té, por favor.", ""), ("Gracias, hasta luego.", "")]
    ruling, result = _play("cafe", before, "Aquí tienes.")
    assert result.ending == "success"


# ---------------------------------------------------------------------------
# The last line asks nothing
# ---------------------------------------------------------------------------

_LAST = [
    ("cafe", [("¿Tenéis té?", ""), ("Un té, por favor.", ""), ("La cuenta, por favor.", "")], "Aquí tienes. ¡Hasta luego!",
     ["¡Gracias por tu compra! ¿Te gustaría un té para después?", "¡Claro! ¿Algo más?"],
     ["¡Gracias por venir! ¡Hasta luego!", "¡Muchas gracias! Que tengas un buen día, ¿vale?", "¡Gracias!"]),
    ("store", [("すみません、お茶をください。", ""), ("以上です。", "")], "ありがとうございました。",
     ["ありがとうございました。袋は必要ですか？", "はい、袋はご利用になりますか。"], ["ありがとうございました！またお越しくださいませ。"]),
]


@pytest.mark.parametrize("menu, before, line, asks, fine", _LAST)
def test_the_last_line_of_a_visit_asks_nothing(menu, before, line, asks, fine):
    ruling, result = _play(menu, before, line)
    assert result.ending == "success"
    for reply in asks:
        problem = find_problem(_logic(menu), ruling, reply, complete=True)
        assert problem is not None and problem.code == P_CLOSING, reply
    for reply in fine:
        assert find_problem(_logic(menu), ruling, reply, complete=True) is None, reply


# ---------------------------------------------------------------------------
# Pointed at, with something else besides
# ---------------------------------------------------------------------------

_OFFERED = [("¿Me recomiendas algo dulce?", "¡Claro! El cruasán es delicioso, vale 1,80 €. ¿Te gustaría probarlo?")]
_PRICED = [("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €.")]
_EITHER = [("¿Qué tienes para comer?", "¿Te apetece un cruasán o una magdalena?")]
_BOTH = [
    "Ponme esa, y un cortado.", "Ponme ese, y un cortado.", "Ponme ese y un cortado.", "Quiero ese y un cortado, por favor.", "Me pones esa y un cortado, por favor.",
    "Un cortado y esa.", "Un cortado y ese también.", "Eso y un cortado.", "Esa y un cortado.", "Vale, ponme ese y un cortado.", "Sí, ese y un cortado.",
    "Un cortado, y esa también, por favor.", "Dame eso y un cortado.", "I'll have that one and a cortado.", "Ponme esa, un cortado.", "Esa. Y un cortado.",
    "Quiero un cortado y eso también.", "Me quedo con ese y un cortado.", "Hola, ese y un cortado.", "Un cortado, y ponme esa.", "Este y un cortado, gracias.",
]
_NOT_THAT = [
    "Ese no, y un cortado.", "No quiero ese, y un cortado.", "No quiero esa. Un cortado.", "Un cortado, y eso es todo.", "Un cortado y eso.", "Eso no. Un cortado.",
    "Un cortado, eso es todo.", "Un cortado, y nada de eso.", "No, un cortado y ya está.",
]


@pytest.mark.parametrize("before", [_OFFERED, _PRICED], ids=["offered", "priced"])
@pytest.mark.parametrize("line", _BOTH)
def test_what_is_pointed_at_is_ordered_with_the_rest(before, line):
    assert dict(_play("cafe", before, line)[1].state.tab) == {"cruasan": 1, "cortado": 1}


@pytest.mark.parametrize("before", [_OFFERED, _PRICED], ids=["offered", "priced"])
@pytest.mark.parametrize("line", _NOT_THAT)
def test_what_is_turned_down_or_said_of_the_order_is_not(before, line):
    assert dict(_play("cafe", before, line)[1].state.tab) == {"cortado": 1}


def test_of_two_things_it_is_asked_which_is_meant():
    ruling, result = _play("cafe", _EITHER, "Ponme ese, y un cortado.")
    assert dict(result.state.tab) == {"cortado": 1}
    assert {item for item, _ in ruling.unclear} == {"cruasan", "magdalena"}


def test_two_that_were_priced_are_two():
    before = [("¿Cuánto cuestan dos cruasanes?", "Dos cruasanes son 3,60 €. ¿Te los pongo?")]
    assert dict(_play("cafe", before, "Ponme esos, y un cortado.")[1].state.tab) == {"cruasan": 2, "cortado": 1}


def test_a_question_orders_nothing():
    assert dict(_play("cafe", _OFFERED, "¿Ese y un cortado cuánto es?")[1].state.tab) == {}
