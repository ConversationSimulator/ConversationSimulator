# SPDX-License-Identifier: Apache-2.0
"""A line begun more than once, and one that orders for two.

People say "un" while they look for the word, and learners do so all the time.
After "¿te pongo un cruasán?", that "un" was taken for a yes, and the croissant
went on the bill beside the coffee. "Uno para mí y otro para ella" is two.
"""
from __future__ import annotations

import functools
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import begin_turn, finish_turn, initial_state, parse_logic
from convsim_core.scenario_logic.bill import read_bill
from convsim_core.scenario_logic.bill_starts import without_false_starts

_PACK = Path(__file__).parents[3] / "packs" / "official" / "language-cafe" / "scenarios"
_FILES = {"cafe": "spanish_coffee.yaml", "store": "japanese_convenience_store.yaml"}
_OFFERS = {
    "cruasan": "¿Te pongo un cruasán?", "magdalena": "¿Te pongo una magdalena?", "onigiri": "おにぎりはいかがですか。",
    None: "Muy bien.",
}


@functools.lru_cache(maxsize=None)
def _logic(menu):
    return parse_logic(yaml.safe_load((_PACK / _FILES[menu]).read_text(encoding="utf-8"))["logic"])


def _after(menu, reply, line, first="Hola."):
    """What ``line`` orders once the character has said ``reply``."""
    logic = _logic(menu)
    state = finish_turn(logic, initial_state(logic), begin_turn(logic, initial_state(logic), first, 1), reply, None, 1).state
    return dict(begin_turn(logic, state, line, 2).ordered)


@pytest.mark.parametrize("menu, offered, line, ordered", [
    ("cafe", "cruasan", "Eh... un... un cortado y una magdalena.", {"cortado": 1, "magdalena": 1}),
    ("cafe", "cruasan", "Un... un café con leche, por favor.", {"cafe_con_leche": 1}),
    ("cafe", "cruasan", "Eh, un... un té, por favor.", {"te": 1}),
    ("cafe", "cruasan", "Una... una tostada, por favor.", {"tostada": 1}),
    ("cafe", "magdalena", "Una... una tostada, por favor.", {"tostada": 1}),
    ("cafe", "cruasan", "Quiero un... un té.", {"te": 1}),
    ("cafe", "cruasan", "Pues un... no sé, un té.", {"te": 1}),
    ("cafe", "cruasan", "Dos... dos cafés con leche.", {"cafe_con_leche": 2}),
    ("cafe", "cruasan", "Dos, dos cafés con leche.", {"cafe_con_leche": 2}),
    ("cafe", "cruasan", "A... a coffee with milk, please.", {"cafe_con_leche": 1}),
    ("cafe", "cruasan", "Un, eh, un té.", {"te": 1}),
    ("cafe", "cruasan", "Un un té, por favor.", {"te": 1}),
    ("cafe", "cruasan", "Me pones un... eh... un té.", {"te": 1}),
    ("cafe", None, "Un... un té, por favor.", {"te": 1}),
    ("cafe", "magdalena", "Una, por favor.", {"magdalena": 1}),
    ("cafe", "magdalena", "Una. Y un té.", {"magdalena": 1, "te": 1}),
    ("cafe", "magdalena", "Una, y una tostada.", {"magdalena": 1, "tostada": 1}),
    ("cafe", "cruasan", "Uno. Un té también.", {"cruasan": 1, "te": 1}),
    ("cafe", "cruasan", "Uno... y un té.", {"cruasan": 1, "te": 1}),
    ("cafe", "cruasan", "Dos. Y dos cafés con leche.", {"cruasan": 2, "cafe_con_leche": 2}),
    ("cafe", "cruasan", "Dos. Dos cafés con leche también.", {"cruasan": 2, "cafe_con_leche": 2}),
    ("cafe", "cruasan", "Un, por favor.", {"cruasan": 1}),
    ("cafe", "cruasan", "Sí... un... uno, por favor.", {"cruasan": 1}),
    ("store", "onigiri", "えっと、お茶を一つください。", {"tea": 1}),
    ("store", "onigiri", "ひとつ…お茶をひとつください。", {"tea": 1}),
    ("store", "onigiri", "一つ、お茶を一つください。", {"tea": 1}),
    ("cafe", "cruasan", "Un... café con leche, por favor.", {"cafe_con_leche": 1}),
    ("cafe", "cruasan", "Un... eh... café con leche, por favor.", {"cafe_con_leche": 1}),
    ("cafe", "cruasan", "Un, café con leche, por favor.", {"cafe_con_leche": 1}),
    ("cafe", "cruasan", "Un. Café con leche, por favor.", {"cafe_con_leche": 1}),
    ("cafe", "cruasan", "Quiero un... té.", {"te": 1}),
    ("cafe", "cruasan", "Me pones un... zumo, por favor.", {"zumo": 1}),
    ("cafe", "cruasan", "Un café... un café con leche, por favor.", {"cafe_con_leche": 1}),
    ("cafe", "cruasan", "Un cor... un cortado, por favor.", {"cortado": 1}),
    ("cafe", "cruasan", "Una... tostada, por favor.", {"tostada": 1}),
    ("cafe", "magdalena", "Una... tostada, por favor.", {"tostada": 1}),
    ("cafe", "cruasan", "Un... una tostada, por favor.", {"tostada": 1}),
    ("cafe", "cruasan", "Un... un... un té.", {"te": 1}),
    ("cafe", "cruasan", "No, gracias. Un... un té.", {"te": 1}),
    ("cafe", "cruasan", "Sí, y un... un té también.", {"cruasan": 1, "te": 1}),
    ("cafe", "cruasan", "Vale, un... un cruasán.", {"cruasan": 1}),
    ("cafe", "cruasan", "Dos... tres cafés con leche.", {"cafe_con_leche": 3}),
    ("cafe", "cruasan", "Eh...", {}),
    ("cafe", "cruasan", "Un...", {}),
    ("cafe", "cruasan", "Eh... un...", {}),
    ("cafe", "cruasan", "Quiero un...", {}),
    ("cafe", "cruasan", "Uno... uno solo.", {"cruasan": 1}),
    ("cafe", "cruasan", "Dos, dos.", {"cruasan": 2}),
    ("cafe", "cruasan", "Dos, dos, por favor.", {"cruasan": 2}),
    ("cafe", "cruasan", "Uno para mí y uno para ella.", {"cruasan": 2}),
    ("cafe", "cruasan", "El... el zumo, por favor.", {"zumo": 1}),
    ("cafe", "cruasan", "La, la tostada, por favor.", {"tostada": 1}),
    ("cafe", "cruasan", "A, a tea, please.", {"te": 1}),
    ("cafe", "cruasan", "I'll have a... a tea, please.", {"te": 1}),
    ("cafe", "cruasan", "Can I have a, uh, a tea?", {"te": 1}),
    ("cafe", "cruasan", "Can I have a, uh, tea?", {"te": 1}),
    ("cafe", "cruasan", "I'd like a... tea, please.", {"te": 1}),
    ("cafe", "cruasan", "Un vaso... un té, mejor.", {"te": 1}),
    ("cafe", "cruasan", "Quería un, un té, por favor.", {"te": 1}),
    ("cafe", "cruasan", "Ponme un un cortado.", {"cortado": 1}),
    ("cafe", "cruasan", "Una una tostada, por favor.", {"tostada": 1}),
    ("cafe", "cruasan", "Dos dos cafés con leche, por favor.", {"cafe_con_leche": 2}),
    ("cafe", "cruasan", "Otro... un té, por favor.", {"te": 1}),
    ("cafe", "cruasan", "Uh, un té.", {"te": 1}),
    ("cafe", "cruasan", "Uno. Uno para llevar.", {"cruasan": 1}),
    ("cafe", "cruasan", "Tres, no, cuatro magdalenas.", {"magdalena": 4}),
    ("cafe", "cruasan", "Un... ¿cómo se dice?... un zumo de naranja.", {"zumo": 1}),
])
def test_a_false_start_takes_nothing_that_was_offered(menu, offered, line, ordered):
    assert _after(menu, _OFFERS[offered], line) == ordered


@pytest.mark.parametrize("said, meant", [
    ("Quiero un... eh... un té.", "Quiero un té."),
    ("Un... café con leche, por favor.", "Un café con leche, por favor."),
    ("Dos... dos cafés con leche.", "dos cafés con leche."),
    ("Un un té, por favor.", "un té, por favor."),
    ("Quiero un...", "Quiero "),
    # Whole as they are.
    ("Uno. Un té también.", "Uno. Un té también."),
    ("Una, y una tostada.", "Una, y una tostada."),
    ("Dos, no tres.", "Dos, no tres."),
    ("Son 1,80 €, ¿no?", "Son 1,80 €, ¿no?"),
    ("A un euro, por favor.", "A un euro, por favor."),
    ("Uno, dos, tres.", "Uno, dos, tres."),
])
def test_only_what_was_broken_off_is_left_out(said, meant):
    assert without_false_starts(_logic("cafe").order, said) == meant


@pytest.mark.parametrize("reply, line, ordered", [
    ("¿Te pongo un cruasán?", "Uno para mí y uno para ella.", {"cruasan": 2}),
    ("¿Te pongo un cruasán?", "Uno para mí y otro para ella.", {"cruasan": 2}),
    ("¿Te pongo un cruasán?", "Uno para mí y otro para mi amiga, por favor.", {"cruasan": 2}),
    ("¿Te pongo un cruasán?", "Sí, uno para mí y uno para mi amiga.", {"cruasan": 2}),
    ("¿Te pongo un cruasán?", "Sí, dos, uno para mí y otro para ella.", {"cruasan": 2}),
    ("¿Te pongo un cruasán?", "Uno para ella.", {"cruasan": 1}),
    ("¿Te pongo un cruasán?", "Uno para mí.", {"cruasan": 1}),
    ("¿Te pongo un cruasán?", "Para mí uno y para ella otro.", {"cruasan": 2}),
    ("¿Te pongo un cruasán?", "One for me and one for her.", {"cruasan": 2}),
    ("¿Te pongo un cruasán?", "Uno para mí, otro para mi amiga y un té.", {"cruasan": 2, "te": 1}),
    ("¿Te pongo un cruasán?", "Uno para mí y un té para ella.", {"cruasan": 1, "te": 1}),
    ("¿Te pongo un cruasán?", "Uno para mí. Uno para ella.", {"cruasan": 2}),
    ("¿Cuántos cruasanes quieres?", "Uno para mí y uno para ella.", {"cruasan": 2}),
    ("¿Cuántos cruasanes quieres?", "Uno para mí y otro para mi amiga.", {"cruasan": 2}),
    ("¿Te pongo un cruasán?", "Uno para comer aquí y otro para llevar.", {"cruasan": 2}),
    ("¿Te pongo un cruasán?", "Uno y otro para llevar.", {"cruasan": 2}),
])
def test_uno_para_mi_y_otro_para_ella_are_two(reply, line, ordered):
    first = "Unos cruasanes, por favor." if "Cuántos" in reply else "Hola."
    assert _after("cafe", reply, line, first) == ordered


@pytest.mark.parametrize("line, tab, offered, ordered", [
    ("Dos cruasanes, uno para mí y otro para ella.", {}, None, {"cruasan": 2}),
    ("Dos cafés con leche: uno para mí y otro para mi amiga.", {}, None, {"cafe_con_leche": 2}),
    ("Tres tés, dos para nosotros y uno para llevar.", {}, None, {"te": 3}),
    ("Un café con leche para mí y otro para ella.", {}, None, {"cafe_con_leche": 2}),
    ("Un té para mí, uno para ella y otro para mi hijo.", {}, None, {"te": 3}),
    ("Un té para mí y un zumo para ella.", {}, None, {"te": 1, "zumo": 1}),
    ("Dos cruasanes, solo uno para llevar.", {}, None, {"cruasan": 2}),
    ("Dos cruasanes, uno para llevar.", {}, None, {"cruasan": 2}),
    ("Un cruasán. Otro para ella.", {}, None, {"cruasan": 2}),
    ("Otro para mi amiga.", {"te": 1}, None, {"te": 1}),
    ("Dos, uno para mí y otro para ella.", {}, "cruasan", {"cruasan": 2}),
    ("Tres: uno para mí y dos para ellos.", {}, "cruasan", {"cruasan": 3}),
    ("Uno para mí, uno para mi mujer y uno para mi hijo.", {}, "cruasan", {"cruasan": 3}),
    ("No, solo uno para mí.", {}, "cruasan", {"cruasan": 1}),
    ("Uno para mí y para ella un té.", {}, "cruasan", {"cruasan": 1, "te": 1}),
    ("Para mí uno, para ella un zumo.", {}, "cruasan", {"cruasan": 1, "zumo": 1}),
    ("Un cruasán para mí y otro para mi amiga, y dos tés.", {}, None, {"cruasan": 2, "te": 2}),
    ("Dos tés, uno para mí, y un cruasán para ella.", {}, None, {"te": 2, "cruasan": 1}),
    ("Dos cafés, uno con leche para mí y otro solo para ella.", {}, None, {"cafe_con_leche": 1, "cafe_solo": 1}),
    ("Dos cafés, uno para mí y otro para ella.", {}, None, {}),
    ("Uno para mí. Otro para mi amiga.", {}, "cruasan", {"cruasan": 2}),
    ("Uno para mí. Y uno para ella.", {}, "cruasan", {"cruasan": 2}),
    ("Dos tés, uno para llevar, y un cruasán.", {}, None, {"te": 2, "cruasan": 1}),
    ("Tres tés, dos para nosotros.", {}, None, {"te": 3}),
    ("Un té, uno para llevar.", {}, None, {"te": 1}),
    ("Un té y un cruasán, uno para mí y otro para ella.", {}, None, {"te": 1, "cruasan": 1}),
    ("Un té para mí y uno para ella.", {"te": 1}, None, {"te": 1}),
    ("Un té para mí, uno para ella y otro para mi hijo.", {"te": 1}, None, {"te": 2}),
    ("Two coffees with milk, one for me and one for my friend.", {}, None, {"cafe_con_leche": 2}),
    ("A tea for me and one for my friend, please.", {}, None, {"te": 2}),
    ("One for me and another for my wife, please.", {}, "cruasan", {"cruasan": 2}),
    ("Un par de cruasanes, uno para mí y otro para ella.", {}, None, {"cruasan": 2}),
    ("Un zumo para mi hijo, uno para mi hija y dos tés para nosotros.", {}, None, {"zumo": 2, "te": 2}),
    ("Dos cruasanes para llevar, uno para mí y otro para ella.", {}, None, {"cruasan": 2}),
    ("Dos cruasanes para llevar.", {}, None, {"cruasan": 2}),
    ("Una mesa para dos.", {}, "cruasan", {}),
    ("Dos cruasanes para nosotros, uno para mí y otro para ella.", {}, None, {"cruasan": 2}),
    ("Dos tés para llevar.", {}, None, {"te": 2}),
    ("Un té para ella, uno para mí.", {}, None, {"te": 2}),
    ("Dos cruasanes para comer aquí, uno para mí y otro para mi hijo.", {}, None, {"cruasan": 2}),
    ("Dos tés para mí, uno para ella.", {}, None, {"te": 3}),
    ("Un té para mí, por favor, y uno para ella.", {}, None, {"te": 2}),
    ("Un té para mí y un té para ella.", {}, None, {"te": 2}),
    ("Un té para mí y otro para ella, y un cruasán para mi hijo.", {}, None, {"te": 2, "cruasan": 1}),
    ("Un café solo para mí y uno con leche para ella.", {}, None, {"cafe_solo": 1, "cafe_con_leche": 1}),
    ("Para mí un té, y para ella uno también.", {}, None, {"te": 2}),
    ("Dos tés, uno para llevar y otro para tomar aquí.", {}, None, {"te": 2}),
    ("Dos para mí y uno para ella.", {}, "cruasan", {"cruasan": 3}),
    ("Uno para mi hijo y dos zumos.", {}, "cruasan", {"cruasan": 1, "zumo": 2}),
])
def test_shares_are_counted_once(line, tab, offered, ordered):
    assert dict(read_bill(_logic("cafe").order, line, offered, tab).ordered) == ordered


def test_the_first_of_two_things_answers_the_offer():
    assert _after("cafe", "¿Te pongo un cruasán?", "Sí, uno y un té, por favor.") == {"cruasan": 1, "te": 1}
    assert _after("cafe", "¿Te pongo un cruasán?", "Uno de esos y un té.") == {"cruasan": 1, "te": 1}
