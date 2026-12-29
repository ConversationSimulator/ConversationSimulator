# SPDX-License-Identifier: Apache-2.0
"""What is said once a price has been told: is it taken, paid for, changed, or left?

"Un café con leche y dos cruasanes, ¿cuánto cuesta?" "Son 5,40 €." "Espera, solo
un cruasán." is an order for a coffee and one croissant. "Solo preguntaba." is
none. And one thing that the character recommends can be taken by pointing at it.
"""
from __future__ import annotations

import functools
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import begin_turn, finish_turn, initial_state, parse_logic

_PACK = Path(__file__).parents[3] / "packs" / "official" / "language-cafe" / "scenarios"
_FILES = {"cafe": "spanish_coffee.yaml", "store": "japanese_convenience_store.yaml"}


@functools.lru_cache(maxsize=None)
def _logic(menu):
    return parse_logic(yaml.safe_load((_PACK / _FILES[menu]).read_text(encoding="utf-8"))["logic"])


def _play(menu, before, line, bill=None):
    """The state after ``line``, the last ruling and the last result. ``before``: lines, each with the reply to it."""
    logic = _logic(menu)
    state = initial_state(logic)
    state.tab.update(bill or {})
    for turn, (said, reply) in enumerate(before, 1):
        state = finish_turn(logic, state, begin_turn(logic, state, said, turn), reply, None, turn).state
    turn = len(before) + 1
    ruling = begin_turn(logic, state, line, turn)
    result = finish_turn(logic, state, ruling, ruling.fallback or "…", None, turn)
    return result.state, ruling, result


def _cases(table):
    return [(menu, before, line, bill) for menu, before, rows in table for line, bill in rows]


#: What was asked and told, and what the bill is after each of these lines.
_PRICED = [
    ("cafe", [("Un café con leche y dos cruasanes, ¿cuánto cuesta?", "Un café con leche y dos cruasanes son 5,40 €.")], [
        ("Vale.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Perfecto, me lo llevo.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Vale, ponme eso.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Muy bien, eso quiero.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("De acuerdo.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Perfecto.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Espera, solo un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Mejor solo un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Pues un cruasán solo.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Entonces solo el café.", {"cafe_con_leche": 1}),
        ("Solo los cruasanes.", {"cruasan": 2}),
        ("Sin el café, entonces.", {"cruasan": 2}),
        ("Aquí tienes.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("La cuenta, por favor.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Pago con tarjeta.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Eso es todo.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Nada más, gracias.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("¿Me cobras?", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Y un té.", {"cafe_con_leche": 1, "cruasan": 2, "te": 1}),
        ("Y también un té, por favor.", {"cafe_con_leche": 1, "cruasan": 2, "te": 1}),
        ("Uf, qué caro.", {}),
        ("Es mucho, solo el café.", {"cafe_con_leche": 1}),
        ("Ah, vale. Déjame pensar.", {}),
        ("No, gracias.", {}),
        ("¿Y con un té?", {}),
        ("Un té, entonces.", {"te": 1}),
        ("¿Y un zumo cuánto es?", {}),
    ]),
    ("cafe", [("Un café con leche y dos cruasanes, ¿cuánto cuesta?", "Un café con leche y dos cruasanes son 5,40 €. ¿Quieres que te traiga la cuenta?")], [
        ("Sí.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Sí, por favor.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Espera, solo un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Sí, y un té.", {"cafe_con_leche": 1, "cruasan": 2, "te": 1}),
    ]),
    ("cafe", [("Un café con leche y dos cruasanes, ¿cuánto cuesta?", "Son 5,40 €. ¿Te lo pongo?")], [
        ("Sí.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Sí, pero solo un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("No.", {}),
        ("Solo un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Claro.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Sí, y un té.", {"cafe_con_leche": 1, "cruasan": 2, "te": 1}),
    ]),
    ("cafe", [("Un café con leche y dos cruasanes, ¿cuánto cuesta?", "Son 5,40 €. ¿Algo más?")], [
        ("No, eso es todo.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("No, gracias.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Nada más.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Un té.", {"cafe_con_leche": 1, "cruasan": 2, "te": 1}),
        ("Sí, un té.", {"cafe_con_leche": 1, "cruasan": 2, "te": 1}),
        ("La cuenta.", {"cafe_con_leche": 1, "cruasan": 2}),
    ]),
    ("cafe", [("Un cruasán, ¿cuánto cuesta?", "Un cruasán son 1,80 €.")], [
        ("Vale.", {"cruasan": 1}),
        ("Perfecto, gracias.", {"cruasan": 1}),
        ("Vale, ponme uno.", {"cruasan": 1}),
        ("Aquí tienes.", {"cruasan": 1}),
        ("La cuenta, por favor.", {"cruasan": 1}),
        ("Y un té.", {"cruasan": 1, "te": 1}),
        ("Uf, qué caro.", {}),
        ("No, gracias.", {}),
        ("Gracias.", {}),
        ("Dos, por favor.", {"cruasan": 2}),
        ("Pues dos.", {"cruasan": 2}),
        ("Mejor dos cruasanes.", {"cruasan": 2}),
        ("Solo preguntaba.", {}),
        ("Un té, entonces.", {"te": 1}),
        ("¿Y un té?", {}),
    ]),
    ("cafe", [("Un cruasán, ¿cuánto cuesta?", "Un cruasán son 1,80 €. ¿Algo más?")], [
        ("No, gracias.", {"cruasan": 1}),
        ("Un té.", {"cruasan": 1, "te": 1}),
        ("No, solo preguntaba.", {}),
        ("No, nada. Es muy caro.", {}),
    ]),
    ("cafe", [("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €.")], [
        ("Vale.", {}),
        ("Vale, gracias.", {}),
        ("Vale, ponme uno.", {"cruasan": 1}),
        ("Aquí tienes.", {"cruasan": 1}),
        ("La cuenta, por favor.", {"cruasan": 1}),
        ("Y un té, por favor.", {"te": 1}),
        ("Uf, qué caro.", {}),
        ("Eso es todo.", {}),
        ("¿Me cobras?", {"cruasan": 1}),
        ("Sí, por favor.", {"cruasan": 1}),
    ]),
    ("cafe", [("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €. ¿Algo más?")], [
        ("No, gracias.", {}),
        ("Un té.", {"te": 1}),
        ("Sí, un té.", {"te": 1}),
        ("Uno, por favor.", {"cruasan": 1}),
    ]),
    ("cafe", [("Un café con leche y dos cruasanes, ¿cuánto cuesta?", "Son 5,40 €.")], [
        ("Me parece bien.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Está bien.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Muy bien, gracias.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Sí.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Claro.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Vale, y la cuenta, por favor.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Con tarjeta, por favor.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Toma, cinco cuarenta.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Pago en efectivo.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Quédate con el cambio.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Vale. ¿Tienes wifi?", {"cafe_con_leche": 1, "cruasan": 2}),
        ("¿Tienes wifi?", {}),
        ("No me llega.", {}),
        ("Demasiado caro.", {}),
        ("Mejor no.", {}),
        ("No lo quiero.", {}),
        ("Entonces no, gracias.", {}),
        ("Me lo pienso.", {}),
        ("Mmm.", {}),
        ("Ah.", {}),
        ("Ah, gracias.", {}),
        ("Sin los cruasanes.", {"cafe_con_leche": 1}),
        ("Los cruasanes no.", {"cafe_con_leche": 1}),
        ("Quita un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Y otro cruasán.", {"cafe_con_leche": 1, "cruasan": 3}),
        ("Mejor tres cruasanes.", {"cafe_con_leche": 1, "cruasan": 3}),
        ("Solo un café con leche.", {"cafe_con_leche": 1}),
        ("Solo quiero el café.", {"cafe_con_leche": 1}),
        ("El café, por favor.", {"cafe_con_leche": 1}),
        ("Vale, los cruasanes.", {"cruasan": 2}),
        ("Vale, un café con leche y dos cruasanes.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Ponme el café y los cruasanes.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Un café con leche y un cruasán, entonces.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Cámbiame el café por un té.", {"cruasan": 2, "te": 1}),
        ("En vez del café, un té.", {"cruasan": 2, "te": 1}),
        ("Mejor un té en lugar del café.", {"cruasan": 2, "te": 1}),
        ("¿Y una cerveza?", {}),
        ("¿El café cuánto es?", {}),
        ("¿Los cruasanes son de hoy?", {}),
        ("¿Y con un té?", {}),
    ]),
    ("cafe", [("Un café con leche y dos cruasanes, ¿cuánto cuesta?", "Son 5,40 €. ¿Para tomar aquí o para llevar?")], [
        ("Para llevar.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Aquí, por favor.", {"cafe_con_leche": 1, "cruasan": 2}),
    ]),
    ("cafe", [("Un café con leche y dos cruasanes, ¿cuánto cuesta?", "Son 5,40 €. ¿Con tarjeta o en efectivo?")], [
        ("Con tarjeta.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("En efectivo.", {"cafe_con_leche": 1, "cruasan": 2}),
    ]),
    ("cafe", [("Un café con leche y dos cruasanes, ¿cuánto cuesta?", "Son 5,40 €. ¿Los cruasanes los quieres calientes?")], [
        ("Sí, por favor.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("No, así está bien.", {"cafe_con_leche": 1, "cruasan": 2}),
    ]),
    ("cafe", [("Un café con leche y dos cruasanes, ¿cuánto cuesta?", "Son 5,40 €. ¿Quieres un zumo también?")], [
        ("No, gracias.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Sí, por favor.", {"cafe_con_leche": 1, "cruasan": 2, "zumo": 1}),
        ("Vale.", {"cafe_con_leche": 1, "cruasan": 2, "zumo": 1}),
        ("No, un té.", {"cafe_con_leche": 1, "cruasan": 2, "te": 1}),
    ]),
    ("cafe", [("Un café con leche y dos cruasanes, ¿cuánto cuesta?", "Son 5,40 €. ¿Te parece bien?")], [
        ("Sí.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("No.", {}),
        ("Vale.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("No, es caro.", {}),
    ]),
    ("cafe", [("¿Cuánto cuestan un café con leche y dos cruasanes?", "Son 5,40 €.")], [
        ("Vale.", {}),
        ("Vale, ponme eso.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Sí, por favor.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Aquí tienes.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Solo el café.", {"cafe_con_leche": 1}),
        ("Sin el café.", {"cruasan": 2}),
        ("Y un té.", {"te": 1}),
        ("Me lo llevo todo.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Los dos cruasanes, por favor.", {"cruasan": 2}),
        ("Vale, los cruasanes.", {"cruasan": 2}),
    ]),
    ("cafe", [("¿Cuánto cuestan un café con leche y dos cruasanes?", "Son 5,40 €. ¿Algo más?")], [
        ("No, gracias.", {}),
    ]),
    ("cafe", [("El té y el cruasán, ¿cuánto cuestan?", "Son 3,40 €.")], [
        ("Vale.", {}),
        ("Vale, ponme los dos.", {"te": 1, "cruasan": 1}),
        ("Solo el té.", {"te": 1}),
        ("La cuenta.", {"te": 1, "cruasan": 1}),
    ]),
    ("cafe", [("¿Cuánto cuestan los cruasanes?", "Cada cruasán cuesta 1,80 €.")], [
        ("Vale, dos.", {"cruasan": 2}),
        ("La cuenta.", {}),
        ("Vale, ponme eso.", {}),
        ("Ponme los cruasanes.", {}),
    ]),
    ("cafe", [("Quiero un café con leche y dos cruasanes, ¿cuánto cuesta?", "¡Marchando! Son 5,40 €.")], [
        ("Vale.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Vale, gracias.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Perfecto.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Espera, solo un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Mejor solo un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Perdona, solo un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Pues un cruasán solo.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Entonces solo el café.", {"cafe_con_leche": 1}),
        ("Solo el café con leche, entonces.", {"cafe_con_leche": 1}),
        ("Solo los cruasanes.", {"cruasan": 2}),
        ("Sin el café, entonces.", {"cruasan": 2}),
        ("Aquí tienes.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("La cuenta, por favor.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Eso es todo.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Y un té.", {"cafe_con_leche": 1, "cruasan": 2, "te": 1}),
        ("Uf, qué caro.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Es mucho, solo el café.", {"cafe_con_leche": 1}),
        ("Gracias.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Solo preguntaba.", {}),
        ("No, solo preguntaba.", {}),
        ("Solo quería saber el precio.", {}),
        ("Era solo una pregunta.", {}),
        ("No, solo quería saber cuánto cuesta.", {}),
        ("No, no, era por saber.", {}),
        ("Es demasiado caro, no lo quiero.", {}),
        ("Sí.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Sí, por favor.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("No, eso es todo.", {"cafe_con_leche": 1, "cruasan": 2}),
    ]),
    ("cafe", [("Quiero un café con leche y dos cruasanes, ¿cuánto cuesta?", "Un café con leche y dos cruasanes son 5,40 €. ¿Quieres que te traiga la cuenta?")], [
        ("Vale.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Vale, gracias.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Perfecto.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Espera, solo un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Mejor solo un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Perdona, solo un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Pues un cruasán solo.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Entonces solo el café.", {"cafe_con_leche": 1}),
        ("Solo el café con leche, entonces.", {"cafe_con_leche": 1}),
        ("Solo los cruasanes.", {"cruasan": 2}),
        ("Sin el café, entonces.", {"cruasan": 2}),
        ("Aquí tienes.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("La cuenta, por favor.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Eso es todo.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Y un té.", {"cafe_con_leche": 1, "cruasan": 2, "te": 1}),
        ("Uf, qué caro.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Es mucho, solo el café.", {"cafe_con_leche": 1}),
        ("Gracias.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Solo preguntaba.", {}),
        ("No, solo preguntaba.", {}),
        ("Solo quería saber el precio.", {}),
        ("Era solo una pregunta.", {}),
        ("No, solo quería saber cuánto cuesta.", {}),
        ("No, no, era por saber.", {}),
        ("Es demasiado caro, no lo quiero.", {}),
        ("Sí.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Sí, por favor.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("No, eso es todo.", {"cafe_con_leche": 1, "cruasan": 2}),
    ]),
    ("cafe", [("Quiero un café con leche y dos cruasanes, ¿cuánto cuesta?", "Son 5,40 €. ¿Algo más?")], [
        ("Vale.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Vale, gracias.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Perfecto.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Espera, solo un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Mejor solo un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Perdona, solo un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Pues un cruasán solo.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Entonces solo el café.", {"cafe_con_leche": 1}),
        ("Solo el café con leche, entonces.", {"cafe_con_leche": 1}),
        ("Solo los cruasanes.", {"cruasan": 2}),
        ("Sin el café, entonces.", {"cruasan": 2}),
        ("Aquí tienes.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("La cuenta, por favor.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Eso es todo.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Y un té.", {"cafe_con_leche": 1, "cruasan": 2, "te": 1}),
        ("Uf, qué caro.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Es mucho, solo el café.", {"cafe_con_leche": 1}),
        ("Gracias.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Solo preguntaba.", {}),
        ("No, solo preguntaba.", {}),
        ("Solo quería saber el precio.", {}),
        ("Era solo una pregunta.", {}),
        ("No, solo quería saber cuánto cuesta.", {}),
        ("No, no, era por saber.", {}),
        ("Es demasiado caro, no lo quiero.", {}),
        ("Sí.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("Sí, por favor.", {"cafe_con_leche": 1, "cruasan": 2}),
        ("No, eso es todo.", {"cafe_con_leche": 1, "cruasan": 2}),
    ]),
]


@pytest.mark.parametrize("menu, before, line, bill", _cases(_PRICED))
def test_what_was_priced_is_taken_changed_or_left_as_the_line_says(menu, before, line, bill):
    state, _, _ = _play(menu, before, line)
    assert state.tab == bill


_ORDER = ("Quiero un café con leche y dos cruasanes, ¿cuánto cuesta?", "¡Marchando! Son 5,40 €.")


@pytest.mark.parametrize("after, bill", [
    ([], {}),
    ([("Solo preguntaba.", "Claro, sin problema. ¿Qué te pongo?")], {"te": 1}),
])
def test_an_order_that_was_only_a_question_comes_off_the_bill(after, bill):
    line = "Un té, por favor." if after else "Solo preguntaba."
    state, _, _ = _play("cafe", [_ORDER, *after], line)
    assert state.tab == bill


def test_what_is_left_of_it_is_what_is_paid_for():
    state, ruling, _ = _play("cafe", [_ORDER, ("Entonces solo el café.", "Muy bien, un café con leche.")], "La cuenta, por favor.")
    assert state.tab == {"cafe_con_leche": 1} and ruling.bill == 1.80


@pytest.mark.parametrize("asked", ["¿Qué me recomiendas?", "¿Tienes algo rico?", "¿Qué hay de postre?"])
@pytest.mark.parametrize("praise", [
    "La tarta de queso está muy rica.",
    "La tarta de queso, sin duda.",
    "Te recomiendo la tarta de queso.",
    "Nuestra tarta de queso es la mejor del barrio.",
    "Tenemos una tarta de queso buenísima.",
    "Hoy tenemos tarta de queso recién hecha.",
])
@pytest.mark.parametrize("line, count", [("Vale, ponme una.", 1), ("Una, por favor.", 1), ("Ponme esa.", 1), ("Dos, por favor.", 2)])
def test_one_thing_that_is_recommended_can_be_taken_by_pointing_at_it(asked, praise, line, count):
    state, _, _ = _play("cafe", [(asked, praise)], line)
    assert state.tab == {"tarta_de_queso": count}


@pytest.mark.parametrize("praise", [
    "Tenemos tarta de queso y napolitanas.", "La tarta de queso y la napolitana están muy ricas.",
    "La tarta de queso no te la recomiendo, es de ayer.",
])
@pytest.mark.parametrize("line", ["Ponme esa.", "Vale, ponme una.", "Vale."])
def test_where_two_are_named_or_none_is_recommended_nothing_is_taken(praise, line):
    state, _, _ = _play("cafe", [("¿Qué me recomiendas?", praise)], line)
    assert state.tab == {}
