# SPDX-License-Identifier: Apache-2.0
"""An order given in doubt, taken back with a reason, or cut down right after.

"Un cruasán, pero mejor no, que estoy a dieta." orders nothing. "Una tarta... no
sé, déjame pensar." does not either: a line costs the customer nothing to say
again, and something on the bill that nobody ordered costs the scenario its point.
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


#: The menu, what is on the bill, an offer before the line if there was one, the line, and the bill after it.
_TAKEN_BACK = [
    ("cafe", {}, "", "Y un cruasán, pero mejor no, que estoy a dieta.", {}),
    ("cafe", {"cafe_solo": 1}, "", "Y un cruasán, pero mejor no, que estoy a dieta.", {"cafe_solo": 1}),
    ("cafe", {}, "", "Quería un cruasán, pero mejor no porque estoy a dieta.", {}),
    ("cafe", {}, "", "Un zumo, pero no, que ya he bebido mucho.", {}),
    ("cafe", {}, "", "Un zumo, pero mejor no, un té.", {"te": 1}),
    ("cafe", {}, "", "Un zumo, pero mejor no, que sea un té.", {"te": 1}),
    ("cafe", {}, "", "Un cruasán, pero mejor no, quiero una magdalena.", {"magdalena": 1}),
    ("cafe", {}, "", "Un cruasán, mejor no, que engorda.", {}),
    ("cafe", {}, "", "Un cruasán, no, que estoy a dieta.", {}),
    ("cafe", {}, "", "Un cruasán. No, que estoy a dieta.", {}),
    ("cafe", {}, "", "Un cruasán... no, que estoy a dieta.", {}),
    ("cafe", {}, "", "Un cruasán, pero mejor no, gracias, estoy a dieta.", {}),
    ("cafe", {}, "", "A croissant, but better not, I'm on a diet.", {}),
    ("cafe", {}, "", "I'd love a croissant, but no, I'm on a diet.", {}),
    ("cafe", {}, "", "I'd love a croissant, but I'm on a diet.", {}),
    ("cafe", {}, "", "Me encantaría un cruasán, pero estoy a dieta.", {}),
    ("cafe", {}, "", "Quería un cruasán, pero estoy a dieta.", {}),
    ("cafe", {}, "", "Me encantan los cruasanes, pero estoy a dieta.", {}),
    ("cafe", {}, "", "Un cruasán, pero mejor no, ya he desayunado.", {}),
    ("cafe", {}, "", "Un cruasán, pero mejor no, es que no tengo hambre.", {}),
    ("cafe", {}, "", "Un zumo, pero no muy frío, que me duele la garganta.", {"zumo": 1}),
    ("cafe", {}, "", "Un té, pero no lo quiero muy caliente, que me quemo.", {"te": 1}),
    ("cafe", {}, "", "Un café con leche, pero mejor no muy caliente.", {"cafe_con_leche": 1}),
    ("cafe", {}, "", "Un zumo, pero mejor no, espera, sí, un zumo.", {"zumo": 1}),
    ("cafe", {}, "", "Un té, pero mejor no le pongas azúcar.", {"te": 1}),
    ("cafe", {}, "", "Dos cruasanes, pero mejor no, solo uno.", {"cruasan": 1}),
    ("cafe", {}, "", "Dos cruasanes, pero no, mejor uno.", {"cruasan": 1}),
    ("cafe", {}, "", "Un cruasán, pero no, mejor dos.", {"cruasan": 2}),
    ("cafe", {}, "", "Un café con leche, pero mejor no, un cortado.", {"cortado": 1}),
    ("cafe", {}, "", "Un té, no, espera, un zumo.", {"zumo": 1}),
    ("cafe", {}, "", "Un zumo, pero mejor no, que ya tengo un té.", {}),
    ("cafe", {"te": 1}, "", "Un zumo, pero mejor no, que ya tengo el té.", {"te": 1}),
    ("cafe", {}, "", "Un cruasán, pero mejor no, que es tarde. La cuenta, por favor.", {}),
    ("cafe", {"te": 1}, "", "Un cruasán también, pero mejor no, que es tarde. La cuenta, por favor.", {"te": 1}),
    ("cafe", {}, "¿Te pongo un cruasán?", "Sí, pero mejor no, que estoy a dieta.", {}),
    ("cafe", {}, "¿Te pongo un cruasán?", "Me encantaría, pero mejor no, que estoy a dieta.", {}),
    ("cafe", {}, "¿Te pongo un cruasán?", "Mejor no, que estoy a dieta.", {}),
    ("cafe", {}, "¿Te pongo un cruasán?", "No, que estoy a dieta.", {}),
    ("cafe", {}, "¿Te pongo un cruasán?", "Me encantaría, pero estoy a dieta.", {}),
    ("cafe", {}, "", "Un cruasán, pero no, no debería.", {}),
    ("cafe", {}, "", "Una tarta de queso, pero mejor no, tengo que cuidarme.", {}),
    ("cafe", {}, "", "Un té, pero no, que no tengo tiempo.", {}),
    ("cafe", {}, "", "Un zumo, pero al final no, que tengo prisa.", {}),
    ("cafe", {}, "", "Un cruasán, que no he desayunado.", {"cruasan": 1}),
    ("cafe", {}, "", "Un zumo, que tengo sed.", {"zumo": 1}),
    ("cafe", {}, "", "Un café con leche, que no he dormido nada.", {"cafe_con_leche": 1}),
    ("cafe", {}, "", "Un té, pero no tengo prisa, tranquila.", {"te": 1}),
    ("cafe", {}, "", "Un cruasán, porque no he comido.", {"cruasan": 1}),
    ("store", {}, "", "おにぎりも、やっぱりやめます、ダイエット中なので。", {}),
    ("store", {}, "", "おにぎりを一つ、いや、やっぱりやめます。ダイエット中なんです。", {}),
    ("store", {}, "", "おにぎりを一つ、やっぱりいいです、お腹がいっぱいなので。", {}),
    ("store", {"tea": 1}, "", "おにぎりもください。やっぱりいいです、時間がないので。", {"tea": 1}),
    ("store", {}, "", "おにぎりを二つ、いや、やっぱり一つで。", {"onigiri": 1}),
    ("store", {}, "", "おにぎりを一つください、お腹が空いているので。", {"onigiri": 1}),
    ("store", {}, "", "おにぎりはやめて、お茶をください。", {"tea": 1}),
]


@pytest.mark.parametrize("menu, had, offer, line, bill", _TAKEN_BACK)
def test_a_thing_taken_back_with_a_reason_is_not_ordered(menu, had, offer, line, bill):
    before = [("Hola." if menu == "cafe" else "こんにちは。", offer or ("¡Hola! ¿Qué te pongo?" if menu == "cafe" else "いらっしゃいませ。"))]
    state, ruling, _ = _play(menu, before, line, had)
    assert state.tab == bill and not ruling.unclear


@pytest.mark.parametrize("line, bill", [
    ("Una tarta... no sé, déjame pensar.", {}),
    ("Una tarta... no sé.", {}),
    ("Un zumo... mmm, no sé.", {}),
    ("Un cruasán, no, no sé, déjame pensar.", {}),
    ("Quiero un zumo o... no sé, déjame pensar.", {}),
    ("Un zumo, creo.", {"zumo": 1}),
    ("Un zumo, supongo.", {"zumo": 1}),
    ("Un cruasán... espera, déjame ver.", {}),
    ("Un cruasán, espera, que miro la carta.", {}),
    ("Un zumo y... no sé qué más.", {"zumo": 1}),
    ("Un zumo y no sé qué más.", {"zumo": 1}),
    ("Un zumo. No sé qué comer.", {"zumo": 1}),
    ("Un zumo. ¿Y de comer? No sé, déjame pensar.", {"zumo": 1}),
    ("Un zumo. De comer no sé, déjame pensar.", {"zumo": 1}),
    ("Un cruasán. Y para beber, no sé... ¿qué me recomiendas?", {"cruasan": 1}),
    ("Un zumo, y déjame pensar qué más.", {"zumo": 1}),
    ("Un zumo, y para comer déjame pensar.", {"zumo": 1}),
    ("Un zumo... y no sé, ¿qué hay de comer?", {"zumo": 1}),
    ("Tal vez un té, no sé.", {}),
    ("Igual un cruasán... no sé.", {}),
    ("No sé, un zumo.", {"zumo": 1}),
    ("No sé... un zumo, por favor.", {"zumo": 1}),
    ("No sé si un zumo o un té.", {}),
    ("Pues no sé, ponme un té.", {"te": 1}),
    ("Un zumo... no sé, ¿qué más tienes?", {"zumo": 1}),
    ("Un zumo... no sé, algo más.", {"zumo": 1}),
    ("Un zumo... espera, y un cruasán.", {"zumo": 1, "cruasan": 1}),
    ("Un zumo... espera, dos.", {"zumo": 2}),
    ("Un zumo... espera, no, un té.", {"te": 1}),
    ("Un zumo... espera, sí, un zumo.", {"zumo": 1}),
    ("Un café con leche... no sé, y un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
    ("Un zumo, no sé.", {}),
    ("Una tarta, no sé, déjame pensar.", {}),
    ("Un té y una tarta... no sé.", {"te": 1}),
    ("Un zumo, espera, un momento.", {}),
    ("Un zumo, espera, y un té.", {"zumo": 1, "te": 1}),
    ("Dos cafés con leche, no, espera, tres.", {"cafe_con_leche": 3}),
    ("Un zumo... espera, mejor un té.", {"te": 1}),
    ("A croissant, wait, let me look at the menu.", {}),
    ("Dos cruasanes, no, perdón, tres.", {"cruasan": 3}),
    ("Dos cruasanes, no, digo, tres.", {"cruasan": 3}),
    ("Dos cruasanes, no, no, tres.", {"cruasan": 3}),
    ("Dos cruasanes, no, un momento, tres.", {"cruasan": 3}),
    ("Dos cruasanes, no, espera, tres, por favor.", {"cruasan": 3}),
    ("Un cruasán, no, perdona, dos.", {"cruasan": 2}),
    ("Two croissants, no, wait, three.", {"cruasan": 3}),
    ("Un cruasán, no, perdón, un té.", {"te": 1}),
    ("Un té y un cruasán. No, perdón, dos cruasanes.", {"te": 1, "cruasan": 2}),
    ("Un cruasán, no, no quiero nada.", {}),
    ("Un zumo, no, perdón, sí, un zumo.", {"zumo": 1}),
    ("A croissant... hmm, I'm not sure. Let me think.", {}),
    ("A croissant, I think.", {"cruasan": 1}),
    ("I don't know, a croissant I guess.", {"cruasan": 1}),
    ("Maybe a croissant? I'm not sure.", {}),
])
def test_a_thing_named_in_doubt_waits_until_it_is_sure(line, bill):
    state, _, _ = _play("cafe", [("Hola.", "¡Hola! ¿Qué te pongo?")], line)
    assert state.tab == bill


@pytest.mark.parametrize("line, bill", [
    ("Dos cafés con leche y dos cruasanes... no, un cruasán solo.", {"cafe_con_leche": 2, "cruasan": 1}),
    ("Un café con leche y dos cruasanes, perdón, un cruasán solo.", {"cafe_con_leche": 1, "cruasan": 1}),
    ("Un té y dos cruasanes... no, un cruasán.", {"te": 1, "cruasan": 1}),
    ("Un té y un cruasán... no, solo el té.", {"te": 1}),
    ("Un té y un cruasán. No, un cruasán solo.", {"cruasan": 1}),
    ("Un té y un zumo. No, solo el té.", {"te": 1}),
    ("Dos tés y dos cruasanes. No, solo dos tés.", {"te": 2}),
    ("Dos tés y un cruasán, no, un té solo y un cruasán.", {"te": 1, "cruasan": 1}),
])
def test_one_of_it_is_not_that_and_nothing_else(line, bill):
    """"...no, un cruasán solo" is one croissant; "no, solo el té" is only the tea."""
    state, _, _ = _play("cafe", [], line)
    assert state.tab == bill


@pytest.mark.parametrize("reply", ["¡Dos cruasanes! ¿Algo más?", "¡Marchando dos cruasanes!", "Muy bien, dos cruasanes. Son 5,40 €."])
@pytest.mark.parametrize("line, count", [
    ("Mejor uno.", 1),
    ("Mejor solo uno.", 1),
    ("Que sea uno.", 1),
    ("Que sea solo uno.", 1),
    ("No, mejor uno.", 1),
    ("Perdón, solo uno.", 1),
    ("Mejor uno solo.", 1),
    ("Espera, solo uno.", 1),
    ("Mejor tres.", 3),
    ("Que sean tres.", 3),
    ("Mejor un cruasán.", 1),
    ("Solo un cruasán.", 1),
    ("Con uno me vale.", 1),
    ("Uno menos.", 1),
    ("Quita uno.", 1),
])
def test_how_many_there_are_to_be_is_said_of_what_was_just_ordered(reply, line, count):
    before = [("Un café con leche, por favor.", "¡Un café con leche! ¿Algo más?"), ("Dos cruasanes, por favor.", reply)]
    state, _, _ = _play("cafe", before, line)
    assert state.tab == {"cafe_con_leche": 1, "cruasan": count}


@pytest.mark.parametrize("reply", ["はい、おにぎり二つで300円でございます。", "はい、おにぎりを二つですね。ほかにございますか？", "かしこまりました。おにぎり二つですね。"])
@pytest.mark.parametrize("line, count", [
    ("やっぱり一つにします。", 1),
    ("やっぱり一つで。", 1),
    ("すみません、一つでいいです。", 1),
    ("あ、一つにしてください。", 1),
    ("やっぱり三つにします。", 3),
    ("一つだけにします。", 1),
    ("いえ、一つで。", 1),
])
def test_and_so_it_is_in_japanese(reply, line, count):
    before = [("ホットコーヒーを一つください。", "はい、ホットコーヒーですね。"), ("おにぎりを二つください。", reply)]
    state, _, _ = _play("store", before, line)
    assert state.tab == {"coffee": 1, "onigiri": count}
