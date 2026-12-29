# SPDX-License-Identifier: Apache-2.0
"""A coffee said by its kind alone, "uno con leche", "un solo", and how one of two is to come.

In a Spanish café "un solo" and "uno con leche y un cruasán" are ordinary
orders, and they put nothing on the bill: a coffee is what is left to be had
"solo", and nobody has a croissant with milk. "Dos tés. Uno con leche." is
still two teas; it was read as "make it one".
"""
from __future__ import annotations

import functools
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import begin_turn, finish_turn, initial_state, parse_logic
from convsim_core.scenario_logic.bill import read_bill

_PACK = Path(__file__).parents[3] / "packs" / "official" / "language-cafe" / "scenarios"


@functools.lru_cache(maxsize=None)
def _logic(name):
    return parse_logic(yaml.safe_load((_PACK / f"{name}.yaml").read_text(encoding="utf-8"))["logic"])


@pytest.mark.parametrize("line, asked, bill, ordered", [
    ("Dos con leche, por favor.", {"offered": "cruasan"}, {}, {"cafe_con_leche": 2}),
    ("Dos con leche.", {"offered": "cruasan"}, {}, {"cafe_con_leche": 2}),
    ("Uno con leche, por favor.", {"offered": "cruasan"}, {}, {"cafe_con_leche": 1}),
    ("Tres con leche, por favor.", {"offered": "cruasan"}, {}, {"cafe_con_leche": 3}),
    ("Ponme dos con leche.", {"offered": "cruasan"}, {}, {"cafe_con_leche": 2}),
    ("Quiero dos con leche, por favor.", {"offered": "cruasan"}, {}, {"cafe_con_leche": 2}),
    ("Dos con leche y uno solo.", {"offered": "cruasan"}, {}, {"cafe_con_leche": 2, "cafe_solo": 1}),
    ("Sí, y uno con leche.", {"offered": "cruasan"}, {}, {"cruasan": 1, "cafe_con_leche": 1}),
    ("Vale, y dos con leche.", {"offered": "cruasan"}, {}, {"cruasan": 1, "cafe_con_leche": 2}),
    ("No, gracias. Uno con leche.", {"offered": "cruasan"}, {}, {"cafe_con_leche": 1}),
    ("No, uno con leche, por favor.", {"offered": "cruasan"}, {}, {"cafe_con_leche": 1}),
    ("Una con tomate, por favor.", {"offered": "tostada"}, {}, {"tostada": 1}),
    ("Uno con leche, por favor.", {"offered": "te"}, {}, {"te": 1}),
    ("Sí, con leche.", {"offered": "te"}, {}, {"te": 1}),
    ("Dos con leche.", {"offered": "te"}, {}, {"te": 2}),
    ("Uno con leche.", {"offered": "zumo"}, {}, {"cafe_con_leche": 1}),
    ("Uno solo, por favor.", {"offered": "cruasan"}, {}, {"cruasan": 1}),
    ("Uno solo.", {"offered": "cruasan"}, {}, {"cruasan": 1}),
    ("Uno con mantequilla.", {"offered": "cruasan"}, {}, {"cruasan": 1}),
    ("Sí, uno con mantequilla, por favor.", {"offered": "cruasan"}, {}, {"cruasan": 1}),
    ("Uno con leche también.", {"offered": "cruasan"}, {"cafe_solo": 1}, {"cafe_con_leche": 1}),
    ("Otro con leche, por favor.", {"offered": "cruasan"}, {"cafe_con_leche": 1}, {"cafe_con_leche": 1}),
    ("Con leche.", {"offered": "cruasan"}, {}, {}),
    ("Sí, uno con leche.", {"offered": "cafe_con_leche"}, {}, {"cafe_con_leche": 1}),
    ("Un cruasán y uno con leche.", {"offered": "cruasan"}, {}, {"cruasan": 1, "cafe_con_leche": 1}),
    ("Dos con leche y un cruasán.", {}, {}, {"cafe_con_leche": 2, "cruasan": 1}),
    ("Dos con leche y un cruasán, por favor.", {}, {}, {"cafe_con_leche": 2, "cruasan": 1}),
    ("Uno con leche y un cruasán, por favor.", {}, {}, {"cafe_con_leche": 1, "cruasan": 1}),
    ("Un cruasán y uno con leche.", {}, {}, {"cafe_con_leche": 1, "cruasan": 1}),
    ("Un cruasán y uno con leche, por favor.", {}, {}, {"cafe_con_leche": 1, "cruasan": 1}),
    ("Quiero uno con leche y un cruasán.", {}, {}, {"cafe_con_leche": 1, "cruasan": 1}),
    ("Ponme uno con leche y una tostada.", {}, {}, {"cafe_con_leche": 1, "tostada": 1}),
    ("Ponme dos con leche y dos cruasanes, por favor.", {}, {}, {"cafe_con_leche": 2, "cruasan": 2}),
    ("Me pones uno con leche y una magdalena?", {}, {}, {"cafe_con_leche": 1, "magdalena": 1}),
    ("Hola, uno con leche y un cruasán, por favor.", {}, {}, {"cafe_con_leche": 1, "cruasan": 1}),
    ("Buenos días, dos con leche y una napolitana.", {}, {}, {"cafe_con_leche": 2, "napolitana": 1}),
    ("Un zumo de naranja y uno con leche.", {}, {}, {"zumo": 1, "cafe_con_leche": 1}),
    ("Un cruasán, una magdalena y dos con leche.", {}, {}, {"cruasan": 1, "magdalena": 1, "cafe_con_leche": 2}),
    ("Dos cruasanes, uno con leche y uno solo.", {}, {}, {"cruasan": 2, "cafe_con_leche": 1, "cafe_solo": 1}),
    ("Dos tés, uno con leche.", {}, {}, {"te": 2}),
    ("Dos tés, uno con leche y otro sin leche.", {}, {}, {"te": 2}),
    ("Un té con leche y un cruasán.", {}, {}, {"te": 1, "cruasan": 1}),
    ("Un cruasán y un té con leche.", {}, {}, {"cruasan": 1, "te": 1}),
    ("Dos cruasanes, uno con mantequilla.", {}, {}, {"cruasan": 2}),
    ("Quiero un cruasán, uno solo.", {}, {}, {"cruasan": 1}),
    ("¿Tienes cruasanes con leche?", {}, {}, {}),
    ("¿Cuánto cuesta uno con leche?", {}, {}, {}),
    ("No quiero uno con leche, quiero un cruasán.", {}, {}, {"cruasan": 1}),
    ("Sí, uno con leche, por favor.", {}, {"cruasan": 2}, {"cafe_con_leche": 1}),
    ("Dos con leche, por favor.", {}, {"cruasan": 2}, {"cafe_con_leche": 2}),
    ("Uno con leche y otro sin leche.", {}, {"te": 2}, {}),
    ("Un cruasán, por favor. Y uno con leche.", {}, {}, {"cruasan": 1, "cafe_con_leche": 1}),
    ("Dos tés. Uno con leche.", {}, {}, {"te": 2}),
    ("Dos, y uno con leche.", {"counting": "cruasan"}, {}, {"cruasan": 2, "cafe_con_leche": 1}),
    ("Dos. Y uno con leche.", {"counting": "cruasan"}, {}, {"cruasan": 2, "cafe_con_leche": 1}),
    ("Sí, y uno con leche para mi amiga.", {"offered": "cruasan"}, {"cafe_solo": 1}, {"cruasan": 1, "cafe_con_leche": 1}),
    ("No, uno con leche.", {}, {"cafe_solo": 1}, {"cafe_con_leche": 1}),
    ("Dos solos, por favor.", {}, {}, {"cafe_solo": 2}),
    ("Ponme tres solos.", {}, {}, {"cafe_solo": 3}),
    ("Dos solos y un cruasán, por favor.", {}, {}, {"cafe_solo": 2, "cruasan": 1}),
    ("Un cruasán y dos solos.", {}, {}, {"cruasan": 1, "cafe_solo": 2}),
    ("Dos cruasanes, los dos solos.", {}, {}, {"cruasan": 2}),
    ("Dos cruasanes solos.", {}, {}, {"cruasan": 2}),
    ("Dos tés, los dos solos.", {}, {}, {"te": 2}),
    ("Uno solo.", {}, {}, {}),
    ("Solo dos.", {}, {}, {}),
    ("One with milk and a croissant, please.", {}, {}, {"cafe_con_leche": 1, "cruasan": 1}),
    ("Two with milk, please.", {}, {}, {"cafe_con_leche": 2}),
    ("A croissant and two with milk, please.", {}, {}, {"cruasan": 1, "cafe_con_leche": 2}),
    ("Quiero un cruasán, y para mi amiga uno con leche.", {}, {}, {"cruasan": 1, "cafe_con_leche": 1}),
    ("Dos con leche y dos cruasanes para llevar.", {}, {}, {"cafe_con_leche": 2, "cruasan": 2}),
    ("¿Me pones uno con leche y un cruasán, por favor?", {}, {}, {"cafe_con_leche": 1, "cruasan": 1}),
    ("Uno con leche, un cruasán y un zumo.", {}, {}, {"cafe_con_leche": 1, "cruasan": 1, "zumo": 1}),
    ("Sí, un zumo y uno con leche.", {"offered": "zumo"}, {}, {"zumo": 1, "cafe_con_leche": 1}),
    ("Dos solos.", {}, {}, {"cafe_solo": 2}),
    ("Dos solos.", {}, {"cafe_con_leche": 1}, {"cafe_solo": 2}),
    ("Ponme dos solos, por favor.", {}, {"cafe_con_leche": 1}, {"cafe_solo": 2}),
    ("Los dos solos.", {}, {}, {}),
    ("Los dos solos.", {}, {"cafe_con_leche": 1}, {}),
    ("Estamos los dos solos.", {}, {"cafe_con_leche": 1}, {}),
    ("Somos dos, solos.", {}, {}, {}),
    ("Venimos solos.", {}, {}, {}),
    ("Dos solos.", {"offered": "cruasan"}, {}, {}),
    ("Dos solos, por favor.", {}, {"cruasan": 1}, {"cafe_solo": 2}),
    ("Un solo, por favor.", {}, {}, {"cafe_solo": 1}),
    ("Un solo.", {}, {}, {"cafe_solo": 1}),
    ("Un solo y un cortado.", {}, {}, {"cafe_solo": 1, "cortado": 1}),
    ("Quiero un solo.", {}, {}, {"cafe_solo": 1}),
    ("Un solo y un cruasán.", {}, {}, {"cafe_solo": 1, "cruasan": 1}),
    ("Un cruasán y un solo, por favor.", {}, {}, {"cruasan": 1, "cafe_solo": 1}),
    ("Uno con leche y un cortado.", {}, {}, {"cafe_con_leche": 1, "cortado": 1}),
    ("Dos con leche y un solo.", {}, {}, {"cafe_con_leche": 2, "cafe_solo": 1}),
    ("Uno con leche y dos cafés solos.", {}, {}, {"cafe_con_leche": 1, "cafe_solo": 2}),
    ("Dos solos y uno con leche.", {}, {}, {"cafe_solo": 2, "cafe_con_leche": 1}),
    ("Un solo, uno con leche y un cortado.", {}, {}, {"cafe_solo": 1, "cafe_con_leche": 1, "cortado": 1}),
    ("Un solo largo, por favor.", {}, {}, {"cafe_solo": 1}),
    ("Un solo con hielo.", {}, {}, {"cafe_solo": 1}),
    ("Un solo doble.", {}, {}, {"cafe_solo": 1}),
    ("Un solo, por favor.", {}, {"cortado": 1}, {"cafe_solo": 1}),
    ("Y un solo.", {}, {"cortado": 1}, {"cafe_solo": 1}),
    ("Un solo también.", {}, {"cruasan": 1}, {"cafe_solo": 1}),
    ("Un solo cruasán, por favor.", {}, {}, {"cruasan": 1}),
    ("Un solo café, por favor.", {}, {}, {}),
    ("Un solo té.", {}, {}, {"te": 1}),
    ("Un solo zumo y un cruasán.", {}, {}, {"zumo": 1, "cruasan": 1}),
    ("Un cruasán, uno solo.", {}, {}, {"cruasan": 1}),
    ("Quiero un cruasán, solo uno.", {}, {}, {"cruasan": 1}),
    ("Solo uno.", {"offered": "cruasan"}, {}, {"cruasan": 1}),
    ("Vengo solo.", {}, {}, {}),
    ("Voy solo, un cortado.", {}, {}, {"cortado": 1}),
    ("No quiero un solo, quiero un cortado.", {}, {}, {"cortado": 1}),
    ("Quita el solo.", {}, {"cafe_solo": 1}, {}),
    ("No, un solo.", {"offered": "cafe_con_leche"}, {}, {"cafe_solo": 1}),
    ("Mejor un solo.", {"offered": "cafe_con_leche"}, {}, {"cafe_solo": 1}),
    ("No, un solo.", {}, {"cafe_con_leche": 1}, {"cafe_solo": 1}),
    ("Perdón, un solo.", {}, {"cafe_con_leche": 1}, {"cafe_solo": 1}),
    ("Un café con leche... no, un solo.", {}, {}, {"cafe_solo": 1}),
    ("Un té con leche y un solo.", {}, {}, {"te": 1, "cafe_solo": 1}),
    ("Un solo y un té con leche.", {}, {}, {"cafe_solo": 1, "te": 1}),
    ("Uno con leche.", {}, {"te": 2}, {}),
    ("Un cortado y uno con leche.", {}, {}, {"cortado": 1, "cafe_con_leche": 1}),
    ("Un cortado, uno con leche y una tostada.", {}, {}, {"cortado": 1, "cafe_con_leche": 1, "tostada": 1}),
    ("Un cortado, un solo y un té.", {}, {}, {"cortado": 1, "cafe_solo": 1, "te": 1}),
    ("Un cruasán, un solo y un cortado.", {}, {}, {"cruasan": 1, "cafe_solo": 1, "cortado": 1}),
    ("Un cruasán, uno con leche y un zumo.", {}, {}, {"cruasan": 1, "cafe_con_leche": 1, "zumo": 1}),
    ("Uno con leche, un cortado, un solo y dos cruasanes.", {}, {}, {"cafe_con_leche": 1, "cortado": 1, "cafe_solo": 1, "cruasan": 2}),
    ("Un café solo, uno con leche y un cruasán, por favor.", {}, {}, {"cafe_solo": 1, "cafe_con_leche": 1, "cruasan": 1}),
    ("Un cortado, un solo, por favor.", {}, {}, {"cortado": 1, "cafe_solo": 1}),
    ("Un café con leche, un solo.", {}, {}, {"cafe_con_leche": 1, "cafe_solo": 1}),
    ("Dos cortados, un solo.", {}, {}, {"cortado": 2, "cafe_solo": 1}),
    ("Un cortado, uno solo.", {}, {}, {"cortado": 1}),
    ("Dos cafés solos, uno con azúcar.", {}, {}, {"cafe_solo": 2}),
    ("Un cortado, con leche fría.", {}, {}, {"cortado": 1}),
    ("Un cortado con leche de soja y un cruasán.", {}, {}, {"cortado": 1, "cruasan": 1}),
    ("Un café con leche, uno solo.", {}, {}, {"cafe_con_leche": 1}),
    ("Un cruasán, uno solo, por favor.", {}, {}, {"cruasan": 1}),
    ("Dos tés, uno con leche y uno con limón.", {}, {}, {"te": 2}),
    ("Un té con leche, un solo y una tostada.", {}, {}, {"te": 1, "cafe_solo": 1, "tostada": 1}),
    ("Un solo.", {"counting": "cruasan"}, {}, {"cruasan": 1}),
    ("Un solo, por favor.", {"counting": "cruasan"}, {}, {"cruasan": 1}),
    ("Sí, pero un solo.", {"offered": "cruasan"}, {}, {"cruasan": 1}),
    ("Un solo, por favor.", {"offered": "cruasan"}, {}, {"cruasan": 1}),
    ("Un solo.", {"counting": "cafe_con_leche"}, {}, {"cafe_con_leche": 1}),
    ("Un cruasán. Un solo.", {}, {}, {"cruasan": 1}),
    ("Un cruasán, por favor. Y un solo.", {}, {}, {"cruasan": 1, "cafe_solo": 1}),
    ("Un cortado. Y un solo para mi mujer.", {}, {}, {"cortado": 1, "cafe_solo": 1}),
    ("Un cortado. Uno con leche y un cruasán.", {}, {}, {"cortado": 1, "cafe_con_leche": 1, "cruasan": 1}),
    ("Uno con leche y un cruasán.", {}, {"cortado": 1}, {"cafe_con_leche": 1, "cruasan": 1}),
    ("Uno con leche y un cruasán.", {"offered": "cafe_con_leche"}, {}, {"cafe_con_leche": 1, "cruasan": 1}),
    ("Uno con leche y un cruasán, por favor.", {"offered": "cortado"}, {}, {"cafe_con_leche": 1, "cruasan": 1}),
    ("Uno con leche, sí.", {"checked": ("cafe_con_leche",)}, {"cafe_con_leche": 1}, {}),
    ("¿Cuánto cuesta un solo?", {}, {}, {}),
    ("¿Un solo cuánto cuesta?", {}, {}, {}),
    ("¿Uno con leche o un solo?", {}, {}, {}),
    ("¿Tienes un solo?", {}, {}, {}),
    ("¿Qué es un solo?", {}, {}, {}),
    ("Para mí un solo y para ella uno con leche.", {}, {}, {"cafe_solo": 1, "cafe_con_leche": 1}),
    ("Yo un solo y ella un cortado.", {}, {}, {"cafe_solo": 1, "cortado": 1}),
    ("Un solo para mí y un té para mi madre.", {}, {}, {"cafe_solo": 1, "te": 1}),
    ("Tengo un solo billete de diez.", {}, {}, {}),
    ("Solo tengo un euro.", {}, {}, {}),
])
def test_a_coffee_by_its_kind_alone(line, asked, bill, ordered):
    read = read_bill(_logic("spanish_coffee").order, line, asked.get("offered"), bill, **{
        key: value for key, value in asked.items() if key != "offered"
    })
    assert dict(read.ordered) == ordered


@pytest.mark.parametrize("before, line, ordered", [
    ((), "Un solo, por favor.", {"cafe_solo": 1}),
    ((), "Un solo y un cortado.", {"cafe_solo": 1, "cortado": 1}),
    ((), "Un cortado y un solo, por favor.", {"cortado": 1, "cafe_solo": 1}),
    ((), "Ponme un solo.", {"cafe_solo": 1}),
    ((), "Dos cortados y uno con leche.", {"cortado": 2, "cafe_con_leche": 1}),
    ((), "Un café con leche y otro solo.", {"cafe_con_leche": 1, "cafe_solo": 1}),
    ((), "Un café con leche, un cortado y un zumo de naranja.", {"cafe_con_leche": 1, "cortado": 1, "zumo": 1}),
    ((), "Hola, buenas. Un cortado y una tostada, por favor.", {"cortado": 1, "tostada": 1}),
    ((), "Buenas, ¿me pones un café con leche y una tostada con tomate?", {"cafe_con_leche": 1, "tostada": 1}),
    ((), "¿Me pone dos cafés con leche y dos cruasanes, por favor?", {"cafe_con_leche": 2, "cruasan": 2}),
    ((), "Para mí un cortado y para ella un té.", {"cortado": 1, "te": 1}),
    ((), "Yo quiero un cortado y ella un té con limón.", {"cortado": 1, "te": 1}),
    ((), "Yo un cortado, y ella un café con leche.", {"cortado": 1, "cafe_con_leche": 1}),
    ((), "Un té verde y un trozo de tarta de queso.", {"te": 1, "tarta_de_queso": 1}),
    ((), "Una napolitana de chocolate y un café con leche.", {"napolitana": 1, "cafe_con_leche": 1}),
    ((), "Pues mira, un café con leche y... una magdalena.", {"cafe_con_leche": 1, "magdalena": 1}),
    ((), "A ver, dame un zumo y un cruasán.", {"zumo": 1, "cruasan": 1}),
    ((), "Un café con leche con la leche fría.", {"cafe_con_leche": 1}),
    ((), "Un café con leche bien caliente, por favor.", {"cafe_con_leche": 1}),
    ((), "Un café con leche sin azúcar y una tostada.", {"cafe_con_leche": 1, "tostada": 1}),
    ((), "Dos cafés, uno solo y otro con leche.", {"cafe_solo": 1, "cafe_con_leche": 1}),
    ((), "Tres cafés: dos cortados y uno solo.", {"cortado": 2, "cafe_solo": 1}),
    ((), "Un café con leche para mí y un zumo para el niño.", {"cafe_con_leche": 1, "zumo": 1}),
    ((), "Quería un cortado y algo dulce.", {"cortado": 1}),
    ((), "Me gustaría desayunar: un café con leche, un zumo y una tostada.", {"cafe_con_leche": 1, "zumo": 1, "tostada": 1}),
    ((), "¿Puede ser un cortado descafeinado?", {"cortado": 1}),
    ((), "Un cruasán a la plancha y un café solo.", {"cruasan": 1, "cafe_solo": 1}),
    ((), "Un cruasán con mantequilla y uno con leche.", {"cruasan": 1, "cafe_con_leche": 1}),
    ((), "Lo mismo de siempre: un cortado.", {"cortado": 1}),
    ((), "Un cortado cuando puedas.", {"cortado": 1}),
    ((), "Cuando puedas, un cortado y la cuenta.", {"cortado": 1}),
    ((), "Voy a tomar un té con leche.", {"te": 1}),
    ((), "Tomaré un café con leche y una tostada.", {"cafe_con_leche": 1, "tostada": 1}),
    ((), "Nos pones dos cortados y dos zumos?", {"cortado": 2, "zumo": 2}),
    ((), "Dos cafés con leche, uno para llevar.", {"cafe_con_leche": 2}),
    ((), "Un par de cafés con leche y un cruasán.", {"cafe_con_leche": 2, "cruasan": 1}),
    ((), "Un café con leche y un cruasán, y para mi hija un zumo.", {"cafe_con_leche": 1, "cruasan": 1, "zumo": 1}),
    ((), "Café con leche y tostada, por favor.", {"cafe_con_leche": 1, "tostada": 1}),
    ((), "Café con leche y cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
    ((), "Un cortado, una tostada y ya está.", {"cortado": 1, "tostada": 1}),
    ((), "Solo un cortado, gracias.", {"cortado": 1}),
    ((), "Nada más que un cortado.", {"cortado": 1}),
    ((), "Un cortado nada más.", {"cortado": 1}),
    ((), "Estoy buscando algo sin gluten.", {}),
    ((), "¿Tienen zumo de naranja natural? Pues uno.", {"zumo": 1}),
    ((), "¿El zumo es natural? Vale, uno.", {"zumo": 1}),
    ((), "¿Hay tarta de queso? Ponme un trozo.", {"tarta_de_queso": 1}),
    ((("Un cortado, por favor.", "¡Marchando un cortado! ¿Algo más?"),), "Sí, una tostada.", {"tostada": 1}),
    ((("Un cortado, por favor.", "¡Marchando un cortado! ¿Algo más?"),), "Y un zumo.", {"zumo": 1}),
    ((("Un cortado, por favor.", "¡Marchando un cortado! ¿Algo más?"),), "Otro cortado para mi amigo.", {"cortado": 1}),
    ((("Un cortado, por favor.", "¡Marchando un cortado! ¿Algo más?"),), "Sí, uno con leche también.", {"cafe_con_leche": 1}),
    ((("Un cortado, por favor.", "¡Marchando un cortado! ¿Algo más?"),), "Sí, para mi mujer uno con leche.", {"cafe_con_leche": 1}),
    ((("Un cortado, por favor.", "¡Marchando un cortado! ¿Algo más?"),), "Pues sí, dos magdalenas.", {"magdalena": 2}),
    ((("Un cortado, por favor.", "¡Marchando un cortado! ¿Algo más?"),), "No, eso es todo, gracias.", {}),
    ((("Un cortado, por favor.", "¡Marchando un cortado! ¿Algo más?"),), "¿Qué tienes para comer?", {}),
    ((("Un café.", "¿Solo, cortado o con leche?"),), "Con leche.", {"cafe_con_leche": 1}),
    ((("Un café.", "¿Solo, cortado o con leche?"),), "Solo.", {"cafe_solo": 1}),
    ((("Un café.", "¿Solo, cortado o con leche?"),), "Con leche, y un cruasán también.", {"cafe_con_leche": 1, "cruasan": 1}),
    ((("Un café.", "¿Solo, cortado o con leche?"),), "Cortado, por favor.", {"cortado": 1}),
    ((("Dos cafés.", "¿Solos, cortados o con leche?"),), "Uno solo y uno con leche.", {"cafe_solo": 1, "cafe_con_leche": 1}),
    ((("Dos cafés.", "¿Solos, cortados o con leche?"),), "Los dos con leche.", {"cafe_con_leche": 2}),
    ((("Dos cafés.", "¿Solos, cortados o con leche?"),), "Con leche los dos.", {"cafe_con_leche": 2}),
    ((("Dos cafés.", "¿Solos, cortados o con leche?"),), "Uno y uno.", {}),
    ((("Dos cafés.", "¿Solos, cortados o con leche?"),), "Un cortado y uno con leche.", {"cortado": 1, "cafe_con_leche": 1}),
    ((("Dos cafés.", "¿Solos, cortados o con leche?"),), "Uno con leche y el otro cortado.", {"cafe_con_leche": 1, "cortado": 1}),
])
def test_everyday_orders_go_on_the_bill_whole(before, line, ordered):
    logic = _logic("spanish_coffee")
    state = initial_state(logic)
    said = (("Hola.", "¡Buenos días! ¿Qué te pongo?"), *before)
    for turn, (player, reply) in enumerate(said, 1):
        state = finish_turn(logic, state, begin_turn(logic, state, player, turn), reply, None, turn).state
    assert dict(begin_turn(logic, state, line, len(said) + 1).ordered) == ordered


@pytest.mark.parametrize("menu, line, ordered", [
    ("spanish_coffee", "Dos tés. Uno con leche.", {"te": 2}),
    ("spanish_coffee", "Dos tés, por favor. Uno con leche.", {"te": 2}),
    ("spanish_coffee", "Dos tés. Uno con leche y otro sin leche.", {"te": 2}),
    ("spanish_coffee", "Dos tés. Uno con leche, por favor.", {"te": 2}),
    ("spanish_coffee", "Quiero dos tés. Uno con limón.", {"te": 2}),
    ("spanish_coffee", "Dos tostadas. Una con tomate.", {"tostada": 2}),
    ("spanish_coffee", "Dos tostadas. Una con tomate y otra con mantequilla.", {"tostada": 2}),
    ("spanish_coffee", "Dos tostadas, por favor. Una sin tomate.", {"tostada": 2}),
    ("spanish_coffee", "Dos cruasanes. Uno para llevar.", {"cruasan": 2}),
    ("spanish_coffee", "Dos cruasanes. Uno para mi amiga.", {"cruasan": 2}),
    ("spanish_coffee", "Tres tés. Dos con leche.", {"te": 3}),
    ("spanish_coffee", "Tres tostadas. Una con aceite.", {"tostada": 3}),
    ("spanish_coffee", "Two teas. One with milk.", {"te": 2}),
    ("spanish_coffee", "Two teas, please. One with lemon.", {"te": 2}),
    ("spanish_coffee", "Dos tés. Uno sin azúcar.", {"te": 2}),
    ("spanish_coffee", "Dos tés. Uno de menta.", {"te": 2}),
    ("spanish_coffee", "Dos tés. Uno frío.", {"te": 2}),
    ("spanish_coffee", "Dos tés. No, uno.", {"te": 1}),
    ("spanish_coffee", "Dos tés. Uno, mejor.", {"te": 1}),
    ("spanish_coffee", "Dos tés. Mejor uno.", {"te": 1}),
    ("japanese_convenience_store", "おにぎりを二つください。一つは温めてください。", {"onigiri": 2}),
    ("japanese_convenience_store", "お茶を二つください。一つは冷たいのを。", {"tea": 2}),
    ("japanese_convenience_store", "お茶を二つください。一つは温かいのをお願いします。", {"tea": 2}),
    ("japanese_convenience_store", "おにぎりを二つ。一つは鮭で。", {"onigiri": 2}),
    ("japanese_convenience_store", "おにぎり二つください。一つはツナ、一つは鮭で。", {"onigiri": 2}),
    ("japanese_convenience_store", "おにぎりを三つください。二つは温めてください。", {"onigiri": 3}),
    ("japanese_convenience_store", "おにぎりを二つください。やっぱり一つで。", {"onigiri": 1}),
    ("japanese_convenience_store", "おにぎりを二つください。いえ、一つでいいです。", {"onigiri": 1}),
    ("japanese_convenience_store", "お弁当を二つください。一つだけ温めてください。", {"bento": 2}),
    ("japanese_convenience_store", "お弁当を二つ。片方は温めてください。", {"bento": 2}),
])
def test_how_one_of_them_is_to_come_does_not_change_how_many_there_are(menu, line, ordered):
    assert dict(read_bill(_logic(menu).order, line, None, {}).ordered) == ordered


@pytest.mark.parametrize("menu, offered, line, item", [
    ("spanish_coffee", None, "Quiero veinticuatro cruasanes.", "cruasan"),
    ("spanish_coffee", None, "Quiero cien cruasanes.", "cruasan"),
    ("spanish_coffee", None, "Quiero 1000 cruasanes.", "cruasan"),
    ("spanish_coffee", None, "Quiero dos mil cruasanes.", "cruasan"),
    ("spanish_coffee", None, "Twenty-four croissants, please.", "cruasan"),
    ("spanish_coffee", None, "A hundred croissants, please.", "cruasan"),
    ("spanish_coffee", "cruasan", "Veinticuatro.", "cruasan"),
    ("spanish_coffee", "cruasan", "Twenty-four, please.", "cruasan"),   # and not four
    ("spanish_coffee", "cruasan", "Quiero cien.", "cruasan"),
    ("japanese_convenience_store", None, "おにぎりを百個ください。", "onigiri"),
    ("japanese_convenience_store", None, "おにぎりを二百個ください。", "onigiri"),   # and not two
    ("japanese_convenience_store", None, "おにぎりを三十個ください。", "onigiri"),
])
def test_more_than_goes_on_a_bill_is_asked_about(menu, offered, line, item):
    read = read_bill(_logic(menu).order, line, offered, {})
    assert (dict(read.ordered), dict(read.unclear)) == ({}, {item: "how many"})


@pytest.mark.parametrize("menu, line, ordered", [
    ("spanish_coffee", "Una docena de cruasanes.", {"cruasan": 12}),
    ("spanish_coffee", "Un café con leche y mil gracias.", {"cafe_con_leche": 1}),
    ("spanish_coffee", "Mil gracias.", {}),
    ("spanish_coffee", "Tengo veinticinco años.", {}),
    ("japanese_convenience_store", "おにぎりを十二個ください。", {"onigiri": 12}),
    ("japanese_convenience_store", "千円でお願いします。お茶を一本ください。", {"tea": 1}),
])
def test_a_big_number_that_counts_nothing_is_no_order(menu, line, ordered):
    read = read_bill(_logic(menu).order, line, None, {})
    assert (dict(read.ordered), dict(read.unclear)) == (ordered, {})



@pytest.mark.parametrize("line, asked, ordered", [
    ("Una docena.", {"counting": "cruasan"}, {"cruasan": 12}),
    ("Media docena, por favor.", {"counting": "cruasan"}, {"cruasan": 6}),
    ("Un par.", {"counting": "cruasan"}, {"cruasan": 2}),
    ("Un par, por favor.", {"counting": "cruasan"}, {"cruasan": 2}),
    ("Ponme un par.", {"counting": "cruasan"}, {"cruasan": 2}),
    ("A couple, please.", {"counting": "cruasan"}, {"cruasan": 2}),
    ("A dozen.", {"counting": "cruasan"}, {"cruasan": 12}),
    ("Half a dozen, please.", {"counting": "cruasan"}, {"cruasan": 6}),
    ("Una docena.", {"offered": "cruasan"}, {"cruasan": 12}),
    ("Sí, un par.", {"offered": "cruasan"}, {"cruasan": 2}),
    ("Sí, ponme media docena.", {"offered": "cruasan"}, {"cruasan": 6}),
    ("Quiero un par de ellos.", {"offered": "cruasan"}, {"cruasan": 2}),
    ("Un par.", {"offered": "cruasan"}, {"cruasan": 2}),
    ("Un par.", {}, {}),
    ("Tengo un par de preguntas.", {}, {}),
    ("Un par de cafés con leche.", {"offered": "cruasan"}, {"cafe_con_leche": 2}),
    ("Tengo un par de preguntas.", {"offered": "cruasan"}, {}),
    ("Dame un par de minutos.", {"offered": "cruasan"}, {}),
    ("Un par de minutos.", {"offered": "cruasan"}, {}),
])
def test_a_couple_and_a_dozen_answer_how_many(line, asked, ordered):
    assert dict(read_bill(_logic("spanish_coffee").order, line, asked.get("offered"), {}, counting=asked.get("counting")).ordered) == ordered



#: What was said and answered before, the line, the bill after it, and what the character asks about it.
_SAID_AFTER = [
    ([("Hola, buenas tardes.", "¡Buenas tardes! ¿Un café con leche o un té?"), ("Quería un café.", "¡Marchando un café con leche! ¿Y algo para comer?")], "Solo, por favor.", {"cafe_con_leche": 1}, {"cafe_solo": "in place"}),
    ([("Hola, buenas tardes.", "¡Buenas tardes! ¿Un café con leche o un té?"), ("Quería un café.", "¿Un café con leche?")], "Solo, por favor.", {"cafe_solo": 1}, {}),
    ([("Hola, buenas tardes.", "¡Buenas tardes! ¿Un café con leche o un té?"), ("Quería un café.", "¿Un café con leche?")], "Con leche, por favor.", {"cafe_con_leche": 1}, {}),
    ([("Hola, buenas tardes.", "¡Buenas tardes! ¿Un café con leche o un té?"), ("Quería un café.", "¿Un café con leche?")], "Sí.", {"cafe_con_leche": 1}, {}),
    ([("Hola, buenas tardes.", "¡Buenas tardes! ¿Un café con leche o un té?"), ("Un café.", "¡Claro! ¿Y algo para comer?")], "Solo, por favor.", {"cafe_con_leche": 1}, {"cafe_solo": "in place"}),
    ([("Un café con leche.", "¡Marchando un café con leche! ¿Y algo para comer?")], "Solo, por favor.", {"cafe_con_leche": 1}, {"cafe_solo": "in place"}),
    ([("Un café con leche.", "¡Marchando un café con leche!")], "Solo, por favor.", {"cafe_con_leche": 1}, {"cafe_solo": "in place"}),
    ([("Un café con leche.", "¡Marchando un café con leche!")], "Solo.", {"cafe_con_leche": 1}, {"cafe_solo": "in place"}),
    ([("Un café con leche.", "¡Marchando un café con leche! ¿Y algo para comer?")], "No, solo.", {"cafe_solo": 1}, {}),
    ([("Un café con leche.", "¡Marchando un café con leche! ¿Y algo para comer?")], "Perdona, solo.", {"cafe_solo": 1}, {}),
    ([("Un café con leche.", "¡Marchando un café con leche! ¿Y algo para comer?")], "Solo eso.", {"cafe_con_leche": 1}, {}),
    ([("Un café con leche.", "¡Marchando un café con leche! ¿Y algo para comer?")], "Solo eso, por favor.", {"cafe_con_leche": 1}, {}),
    ([("Un café con leche.", "¡Marchando un café con leche! ¿Y algo para comer?")], "Nada más.", {"cafe_con_leche": 1}, {}),
    ([("Un café con leche.", "¡Marchando un café con leche! ¿Y algo para comer?")], "Con leche, por favor.", {"cafe_con_leche": 1}, {}),
    ([("Un café con leche.", "¡Marchando un café con leche! ¿Y algo para comer?")], "Con leche.", {"cafe_con_leche": 1}, {}),
    ([("Un café solo.", "¡Marchando un café solo! ¿Y algo para comer?")], "Con leche, por favor.", {"cafe_solo": 1}, {"cafe_con_leche": "in place"}),
    ([("Un café solo.", "¡Marchando un café solo! ¿Y algo para comer?")], "Con leche.", {"cafe_solo": 1}, {"cafe_con_leche": "in place"}),
    ([("Un café solo.", "¡Marchando un café solo! ¿Y algo para comer?")], "Perdona, con leche.", {"cafe_con_leche": 1}, {}),
    ([("Un café solo.", "¡Marchando un café solo! ¿Y algo para comer?")], "Solo, por favor.", {"cafe_solo": 1}, {}),
    ([("Un café con leche y un cruasán.", "¡Marchando! ¿Algo más?")], "Solo, por favor.", {"cafe_con_leche": 1, "cruasan": 1}, {"cafe_solo": "in place"}),
    ([("Un café con leche y un cruasán.", "¡Marchando! ¿Algo más?")], "Solo eso, por favor.", {"cafe_con_leche": 1, "cruasan": 1}, {}),
    ([("Un café con leche y un cruasán.", "¡Marchando! ¿Algo más?")], "Con leche, por favor.", {"cafe_con_leche": 1, "cruasan": 1}, {}),
    ([("Un café con leche y un cruasán.", "¡Marchando! ¿El cruasán lo quieres solo o con mantequilla?")], "Solo, por favor.", {"cafe_con_leche": 1, "cruasan": 1}, {}),
    ([("Un café con leche y un cruasán.", "¿El cruasán, solo o con mantequilla?")], "Solo, por favor.", {"cafe_con_leche": 1, "cruasan": 1}, {}),
    ([("Un té.", "¡Marchando un té! ¿Y algo para comer?")], "Con leche, por favor.", {"te": 1}, {}),
    ([("Un café con leche.", "Son 1,80 €. ¿Algo más?")], "Solo, por favor.", {"cafe_con_leche": 1}, {"cafe_solo": "in place"}),
    ([("Un café con leche.", "¡Marchando un café con leche! ¿Y algo para comer?"), ("Un cruasán, por favor.", "¡Marchando un cruasán! ¿Algo más?")], "Solo, por favor.", {"cafe_con_leche": 1, "cruasan": 1}, {"cafe_solo": "in place"}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Quieres también una tostada con tomate?")], "No, el café solo.", {"cafe_con_leche": 1, "cruasan": 1}, {"cafe_solo": "in place"}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Te caliento el cruasán?")], "No, el café solo.", {"cafe_con_leche": 1, "cruasan": 1}, {"cafe_solo": "in place"}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Quieres azúcar?")], "No, el café solo.", {"cafe_con_leche": 1, "cruasan": 1}, {"cafe_solo": "in place"}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Quieres un zumo?")], "No, el café solo.", {"cafe_con_leche": 1, "cruasan": 1}, {"cafe_solo": "in place"}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Quieres un zumo?")], "No, un café solo.", {"cafe_con_leche": 1, "cruasan": 1}, {"cafe_solo": "in place"}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Algo más para comer?")], "No, el café solo.", {"cafe_con_leche": 1, "cruasan": 1}, {"cafe_solo": "in place"}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Algo más para comer?")], "No, un café solo.", {"cafe_con_leche": 1, "cruasan": 1}, {"cafe_solo": "in place"}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Y para comer?")], "No, el café sin leche.", {"cafe_con_leche": 1, "cruasan": 1}, {"cafe_solo": "in place"}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Algo más para comer?")], "No, un té.", {"cafe_con_leche": 1, "cruasan": 1, "te": 1}, {}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Algo más para comer?")], "No, otro café con leche.", {"cafe_con_leche": 2, "cruasan": 1}, {}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Algo más?")], "No, el café solo.", {"cafe_solo": 1, "cruasan": 1}, {}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Algo más?")], "No, me refería a un café solo.", {"cafe_solo": 1, "cruasan": 1}, {}),
    ([("Un café con leche.", "¡Marchando un café con leche!")], "No, me refería al café solo.", {"cafe_solo": 1}, {}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Quieres un zumo?")], "No, café solo.", {"cafe_con_leche": 1, "cruasan": 1}, {"cafe_solo": "in place"}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Quieres un zumo?")], "El café solo.", {"cafe_con_leche": 1, "cruasan": 1}, {"cafe_solo": "in place"}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Quieres un zumo?")], "No, otro café solo.", {"cafe_con_leche": 1, "cruasan": 1, "cafe_solo": 1}, {}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Quieres un zumo?")], "No, y un café solo para mi amigo.", {"cafe_con_leche": 1, "cruasan": 1, "cafe_solo": 1}, {}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Quieres también un café solo?")], "Sí, un café solo.", {"cafe_con_leche": 1, "cruasan": 1, "cafe_solo": 1}, {}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Quieres un zumo?")], "No, un té.", {"cafe_con_leche": 1, "cruasan": 1, "te": 1}, {}),
    ([("Un cruasán y un café con leche.", "¿Un café con leche y un cruasán?")], "No, el café solo.", {"cafe_solo": 1, "cruasan": 1}, {}),
    ([("Un café solo y una tostada.", "¡Marchando! ¿Quieres un zumo?")], "No, el café con leche.", {"cafe_solo": 1, "tostada": 1}, {"cafe_con_leche": "in place"}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Quieres un zumo?"), ("No, el café solo.", "¿Quieres café solo en lugar de algo que ya has pedido, o además?")], "En lugar de algo.", {"cafe_solo": 1, "cruasan": 1}, {}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Quieres un zumo?"), ("No, el café solo.", "¿Quieres café solo en lugar de algo que ya has pedido, o además?")], "En su lugar.", {"cafe_solo": 1, "cruasan": 1}, {}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Quieres un zumo?"), ("No, el café solo.", "¿Quieres café solo en lugar de algo que ya has pedido, o además?")], "En lugar del otro.", {"cafe_solo": 1, "cruasan": 1}, {}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Quieres un zumo?"), ("No, el café solo.", "¿Quieres café solo en lugar de algo que ya has pedido, o además?")], "En lugar del café con leche.", {"cafe_solo": 1, "cruasan": 1}, {}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Quieres un zumo?"), ("No, el café solo.", "¿Quieres café solo en lugar de algo que ya has pedido, o además?")], "Además.", {"cafe_con_leche": 1, "cruasan": 1, "cafe_solo": 1}, {}),
    ([("Un cruasán y un café con leche.", "¡Marchando! ¿Quieres un zumo?"), ("No, el café solo.", "¿Quieres café solo en lugar de algo que ya has pedido, o además?")], "Sí, además.", {"cafe_con_leche": 1, "cruasan": 1, "cafe_solo": 1}, {}),
    ([("Un café con leche.", "¡Marchando un café con leche! ¿Y algo para comer?")], "Solo, gracias.", {"cafe_con_leche": 1}, {"cafe_solo": "in place"}),
]


@pytest.mark.parametrize("before, line, bill, asks", _SAID_AFTER)
def test_a_kind_said_by_itself_once_a_coffee_is_on_its_way(before, line, bill, asks):
    # "¡Marchando un café con leche!" "Solo, por favor." was answered "¡Perfecto!", and the milk stayed on the bill.
    logic = _logic("spanish_coffee")
    state = initial_state(logic)
    for turn, (said, reply) in enumerate((("Hola.", "¡Hola! ¿Qué te pongo?"), *before), 1):
        state = finish_turn(logic, state, begin_turn(logic, state, said, turn), reply, None, turn).state
    turn = len(before) + 2
    ruling = begin_turn(logic, state, line, turn)
    state = finish_turn(logic, state, ruling, ruling.fallback or "…", None, turn).state
    assert (dict(state.tab), dict(ruling.unclear)) == (bill, asks)
