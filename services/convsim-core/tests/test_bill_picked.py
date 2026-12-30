# SPDX-License-Identifier: Apache-2.0
"""The customer has left open which one, and the character settles on one of them by itself.

"¿Te gustaría un cruasán? O una magdalena?" "Una de esas, sí." The model's
answer was "¡Genial! Entonces el cruasán será para ti.", and in the shop
「じゃあ、それをください。」 to two things got 「おにぎりです。二つで300円でございます。」. Neither was
on the bill, and both were asked about in the next breath.
"""
from __future__ import annotations

import functools
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import begin_turn, find_problem, finish_turn, initial_state, parse_logic

_PACK = Path(__file__).parents[3] / "packs" / "official" / "language-cafe" / "scenarios"
_FILES = {"cafe": "spanish_coffee.yaml", "store": "japanese_convenience_store.yaml"}
#: What was said before, and the line that leaves open which.
_OPEN = {
    "cafe": (
        ("Un café con leche.", "¡Marchando un café con leche! ¿Y algo dulce? ¿Te gustaría un cruasán, que es 1,80 €? O una magdalena por solo 1,20 €?"),
        "Una de esas, sí.",
    ),
    "store": (("すみません、おすすめはありますか。", "もちろんです。おにぎりやサンドイッチが人気です。どれが好きですか？"), "じゃあ、それをください。"),
}


@functools.lru_cache(maxsize=None)
def _logic(menu):
    return parse_logic(yaml.safe_load((_PACK / _FILES[menu]).read_text(encoding="utf-8"))["logic"])


@functools.lru_cache(maxsize=None)
def _ruling(menu):
    logic, (before, line) = _logic(menu), _OPEN[menu]
    state = initial_state(logic)
    state = finish_turn(logic, state, begin_turn(logic, state, before[0], 1), before[1], None, 1).state
    return begin_turn(logic, state, line, 2)


def _rows(text):
    return [row for row in text.strip().splitlines() if row]


_PICKED = {
    "cafe": _rows("""
Entonces el cruasán será para ti. ¿Cuál prefieres?
¡Genial! El cruasán es para ti. ¿Cuál prefieres?
¡Genial! Un cruasán será. ¿Cuál prefieres?
Pues el cruasán, entonces. ¿Cuál prefieres?
Entonces, el cruasán. ¿Cuál prefieres?
El cruasán va para ti. ¿Cuál prefieres?
¡Perfecto! La magdalena es tuya. ¿Cuál prefieres?
Será el cruasán, entonces. ¿Cuál prefieres?
Va a ser el cruasán. ¿Cuál prefieres?
¡Buena elección! El cruasán. ¿Cuál prefieres?
¡Perfecto, cruasán! ¿Cuál prefieres?
Un cruasán para ti, entonces. ¿Cuál prefieres?
Entonces serán un cruasán y una magdalena. ¿Cuál prefieres?
¡Genial! Aquí tienes el cruasán. ¿Cuál prefieres?
"""),
    "store": _rows("""
もちろんです。おにぎりです。二つで300円でございます。どちらになさいますか。
はい、おにぎりですね。どちらになさいますか。
おにぎりでございますね。150円です。どちらになさいますか。
おにぎり二つで300円でございます。どちらになさいますか。
かしこまりました。おにぎりです。どちらになさいますか。
はい、おにぎりになります。どちらになさいますか。
サンドイッチですね、かしこまりました。どちらになさいますか。
おにぎりをどうぞ。どちらになさいますか。
"""),
}
_LEFT_OPEN = {
    "cafe": _rows("""
¿Cuál prefieres, el cruasán o la magdalena?
¿El cruasán o la magdalena?
El cruasán está recién hecho y la magdalena es muy suave. ¿Cuál te pongo?
El cruasán cuesta 1,80 € y la magdalena, 1,20 €. ¿Cuál prefieres?
¡Claro! Tengo cruasán y magdalena. ¿Cuál quieres?
¿Será el cruasán, entonces?
¿El cruasán es para ti?
Si quieres algo dulce, el cruasán es perfecto. ¿Cuál prefieres?
El café con leche es para ti. ¿Cuál prefieres, cruasán o magdalena?
El cruasán es para los golosos. ¿Cuál quieres?
El cruasán es perfecto para ti. ¿O prefieres la magdalena?
"""),
    "store": _rows("""
おにぎりとサンドイッチ、どちらになさいますか。
おにぎりは150円です。どちらになさいますか。
おにぎりですか、サンドイッチですか。
おにぎりですか？
はい、おにぎりとサンドイッチがございます。どちらがよろしいですか。
人気なのはおにぎりです。どちらになさいますか。
おすすめはおにぎりです。どちらになさいますか。
"""),
}


@pytest.mark.parametrize("menu", ["cafe", "store"])
def test_nothing_is_picked_for_the_customer(menu):
    assert {why for _, why in _ruling(menu).unclear} == {"which"}
    for reply in _PICKED[menu]:
        problem = find_problem(_logic(menu), _ruling(menu), reply, complete=True)
        assert problem is not None and problem.code == "wrong_bill", reply


@pytest.mark.parametrize("menu", ["cafe", "store"])
def test_asking_which_and_telling_of_them_passes(menu):
    for reply in _LEFT_OPEN[menu]:
        assert find_problem(_logic(menu), _ruling(menu), reply, complete=True) is None, reply


def test_what_is_on_the_bill_may_be_the_customers():
    logic = _logic("cafe")
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "Un cruasán, por favor.", 1)
    for reply in ("¡Genial! El cruasán es para ti. ¿Algo más?", "Un cruasán será. ¿Algo más?", "Pues el cruasán, entonces. ¿Algo más?"):
        assert find_problem(logic, ruling, reply, complete=True) is None, reply
    for reply in ("La magdalena será para ti. ¿Algo más?", "Será una magdalena, entonces. ¿Algo más?"):
        assert find_problem(logic, ruling, reply, complete=True) is not None, reply
