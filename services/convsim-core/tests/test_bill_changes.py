# SPDX-License-Identifier: Apache-2.0
"""What a customer's second thoughts do to the bill, and what is said of the menu without ordering.

"Perdona, me he equivocado. Un cortado." takes the place of the coffee; "no, un
té" may be meant either way and has to be asked about; and "¿cómo pido un té?"
wants the words, and no tea.
"""
from __future__ import annotations

import functools
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import (
    begin_turn, find_problem, finish_turn, initial_state, parse_logic, repair_reply,
)
from convsim_core.scenario_logic.bill_corrected import ELSE, KIND, MORE, NOTHING, asks_for
from convsim_core.scenario_logic.bill_names import HOW_MANY
from convsim_core.scenario_logic.engine import P_BILL, LogicState

_PACK = Path(__file__).parents[3] / "packs" / "official" / "language-cafe" / "scenarios"
_FILES = {"cafe": "spanish_coffee.yaml", "store": "japanese_convenience_store.yaml"}


@functools.lru_cache(maxsize=None)
def _logic(menu):
    return parse_logic(yaml.safe_load((_PACK / _FILES[menu]).read_text(encoding="utf-8"))["logic"])


def _play(menu, *turns):
    """The state after ``turns``, the state before the last of them, and the last ruling.

    A turn is a line and the reply to it, or a line alone.
    """
    logic = _logic(menu)
    state = before = initial_state(logic)
    ruling = None
    for turn, said in enumerate(turns, 1):
        line, reply = said if isinstance(said, tuple) else (said, "…")
        before, ruling = state, begin_turn(logic, state, line, turn)
        state = finish_turn(logic, state, ruling, reply, None, turn).state
    return state, before, ruling


#: What was ordered, the reply to it, and what may be said next: what the bill is then, or None where it has to be asked.
_CHANGES = [
    ("cafe", "Un café con leche, por favor.", "¡Marchando! ¿Algo más?", [
        ("Perdona, me he equivocado. Un cortado.", {"cortado": 1}),
        ("Perdona, me he equivocado, quiero un té.", {"te": 1}),
        ("Me equivoqué. Un té, por favor.", {"te": 1}),
        ("Quería decir un té.", {"te": 1}),
        ("Perdón, quise decir un té.", {"te": 1}),
        ("No es eso. Un té.", {"te": 1}),
        ("I made a mistake. A tea, please.", {"te": 1}),
        ("I meant a tea.", {"te": 1}),
        ("Sorry, I mean a tea.", {"te": 1}),
        ("Digo, un té.", {"te": 1}),
        ("Mejor dicho, un té.", {"te": 1}),
        ("No, un té.", None),
        ("No, no. Un té.", None),
        ("No. Un té.", None),
        ("Perdón, un té.", None),
        ("Lo siento, un té.", None),
        ("Lo siento, quiero un té.", None),
        ("Sorry, a tea.", None),
        ("He cambiado de opinión. Quiero un té.", None),
        ("Quiero cambiar mi pedido. Un té, por favor.", None),
        ("I changed my mind. A tea, please.", None),
        ("Can I change my order? A tea, please.", None),
        ("Que sea un té.", None),
        ("Mejor un té.", None),
        ("Perdona, un cruasán, por favor.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Perdón, ¿me pones un cruasán?", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Perdón, quiero un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Perdón, un cruasán, por favor.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Disculpa, un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("No, gracias. Ah, y un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("No, no. Bueno, sí, un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Sí, un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Pues un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Quiero un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("No, otro café con leche.", {"cafe_con_leche": 2}),
        ("Quería un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Quería pedir un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("También un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("No, nada más.", {"cafe_con_leche": 1}),
        ("No, gracias.", {"cafe_con_leche": 1}),
        ("No.", {"cafe_con_leche": 1}),
        ("Me he equivocado.", {"cafe_con_leche": 1}),
        ("Perdón.", {"cafe_con_leche": 1}),
        ("¿Quieres decir un cruasán?", {"cafe_con_leche": 1}),
        ("No, un café con leche.", {"cafe_con_leche": 1}),
        ("Perdona, me he equivocado. Un café con leche.", {"cafe_con_leche": 1}),
        ("No sé. Un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("¿Cómo se dice croissant? Un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Lo siento, no hablo bien español. Un cruasán, por favor.", {"cafe_con_leche": 1, "cruasan": 1}),
        ("Quiero decir gracias. Un cruasán, por favor.", {"cafe_con_leche": 1, "cruasan": 1}),
    ]),
    ("cafe", "Un café con leche y un cruasán, por favor.", "¡Marchando! ¿Algo más?", [
        ("Perdona, me he equivocado. Un té.", None),
        ("Quería decir un té.", None),
        ("Perdona, me he equivocado. Un cortado.", {"cortado": 1, "cruasan": 1}),
        ("No, el café solo.", {"cafe_solo": 1, "cruasan": 1}),
        ("No, un café solo.", {"cafe_solo": 1, "cruasan": 1}),
        ("No, un té.", None),
    ]),
    ("cafe", "Un café con leche, por favor.", "¡Marchando un café con leche!", [
        ("No, un té.", None),
    ]),
    ("cafe", "Un café con leche, por favor.", "Perfecto. ¿Qué más te pongo?", [
        ("No, un té.", None),
    ]),
    ("cafe", "Dos cruasanes, por favor.", "¡Marchando! ¿Algo más?", [
        ("Perdona, me he equivocado. Un cruasán.", {"cruasan": 1}),
        ("Quería decir uno.", {"cruasan": 1}),
        ("Quería decir tres.", {"cruasan": 3}),
        ("Perdona, me he equivocado. Tres cruasanes.", {"cruasan": 3}),
        ("Que sean tres.", {"cruasan": 3}),
        ("Que sean tres cruasanes.", {"cruasan": 3}),
        ("Que sea uno.", {"cruasan": 1}),
        ("Me he equivocado. Uno.", {"cruasan": 1}),
        ("No, dos cruasanes.", {"cruasan": 2}),
        ("Perdona, un cruasán.", {"cruasan": 2}),
        ("Un té. No, un zumo.", {"cruasan": 2, "zumo": 1}),
    ]),
    ("cafe", "Dos cruasanes, por favor.", "¡Marchando! ¿Quieres algo para beber?", [
        ("Mejor uno.", {"cruasan": 1}),
        ("No, uno.", {"cruasan": 1}),
        ("No, un cruasán.", {"cruasan": 1}),
        ("Solo uno.", {"cruasan": 1}),
    ]),
    ("cafe", "Dos cruasanes, por favor.", "¡Marchando! ¿Eso es todo?", [
        ("No, un cruasán.", None),
    ]),
    ("cafe", "Un zumo de naranja y un cruasán, por favor.", "¡Marchando! ¿Algo más?", [
        ("Prefiero no tomar el zumo.", {"cruasan": 1}),
        ("Mejor no tomar el zumo.", {"cruasan": 1}),
    ]),
    ("cafe", "Un café con leche, por favor.", "¡Marchando! ¿Eso es todo?", [
        ("No, un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
    ]),
    ("cafe", "Un café con leche, por favor.", "¡Marchando! ¿Te traigo la cuenta?", [
        ("No, un cruasán, por favor.", {"cafe_con_leche": 1, "cruasan": 1}),
    ]),
    ("cafe", "Un café con leche, por favor.", "¡Marchando! ¿Nada más?", [
        ("No, un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
    ]),
    ("cafe", "Un café con leche, por favor.", "¡Marchando! ¿Te pongo un cruasán?", [
        ("No, un té.", {"cafe_con_leche": 1, "te": 1}),
    ]),
    ("cafe", "Un café con leche, por favor.", "¡Marchando! ¿Algo para comer?", [
        ("No, un zumo.", {"cafe_con_leche": 1, "zumo": 1}),
    ]),
    ("cafe", "Un café con leche, por favor.", "¡Marchando! ¿Algo dulce?", [
        ("No, un zumo.", {"cafe_con_leche": 1, "zumo": 1}),
    ]),
    ("cafe", "Un café con leche, por favor.", "¡Marchando! ¿Con azúcar?", [
        ("No, y un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}),
    ]),
    ("cafe", "Hola, buenos días.", "¡Hola! ¿Qué te pongo?", [
        ("Perdón, un cortado.", {"cortado": 1}),
        ("Que sea un cortado.", {"cortado": 1}),
        ("Un café, que sea con leche.", {"cafe_con_leche": 1}),
        ("Lo siento, no hablo bien español. Un cortado, por favor.", {"cortado": 1}),
        ("Un té, digo, un zumo de naranja.", {"zumo": 1}),
    ]),
    ("store", "すみません、おにぎりを一つください。", "はい、かしこまりました。ほかにございますか？", [
        ("すみません、間違えました。サンドイッチをください。", {"sandwich": 1}),
        ("あ、違います。サンドイッチをください。", {"sandwich": 1}),
        ("いいえ、サンドイッチです。", None),
        ("すみません、サンドイッチです。", None),
        ("すみません、サンドイッチをください。", {"onigiri": 1, "sandwich": 1}),
        ("サンドイッチをください。", {"onigiri": 1, "sandwich": 1}),
        ("注文を変えたいです。サンドイッチをください。", None),
        ("はい、サンドイッチもお願いします。", {"onigiri": 1, "sandwich": 1}),
    ]),
    ("store", "すみません、おにぎりを一つください。", "かしこまりました。ほかにはよろしいですか？", [
        ("間違えました。サンドイッチをください。", {"sandwich": 1}),
        ("いいえ、サンドイッチもください。", {"onigiri": 1, "sandwich": 1}),
        ("いいえ、サンドイッチをお願いします。", {"onigiri": 1, "sandwich": 1}),
        ("いいえ。サンドイッチをください。", {"onigiri": 1, "sandwich": 1}),
    ]),
    ("store", "おにぎりを一つとお茶を一つください。", "はい、かしこまりました。ほかにございますか？", [
        ("すみません、間違えました。サンドイッチをください。", None),
    ]),
    ("store", "すみません、おにぎりを一つください。", "はい。お茶もいかがですか？", [
        ("いいえ、お水をください。", {"onigiri": 1, "water": 1}),
    ]),
    ("store", "おにぎりを二つください。", "はい、かしこまりました。ほかにございますか？", [
        ("すみません、間違えました。おにぎりを一つください。", {"onigiri": 1}),
        ("やっぱり一つです。", {"onigiri": 1}),
        ("いいえ、一つです。", {"onigiri": 1}),
        ("すみません、一つです。", {"onigiri": 1}),
    ]),
    ("store", "こんにちは。", "いらっしゃいませ。", [
        ("すみません、おにぎりです。", {"onigiri": 1}),
        ("すみません、おにぎりをください。", {"onigiri": 1}),
    ]),
]


@pytest.mark.parametrize("menu, first, reply, line, bill", [
    (menu, first, reply, line, bill) for menu, first, reply, lines in _CHANGES for line, bill in lines
])
def test_what_is_put_right_takes_the_place_of_what_was_wrong(menu, first, reply, line, bill):
    state, before, ruling = _play(menu, (first, reply), line)
    if bill is None:
        assert ruling.unclear and state.tab == before.tab
    else:
        assert not ruling.unclear and state.tab == bill


@pytest.mark.parametrize("answer, bill", [
    ("En su lugar.", {"te": 1}),
    ("En vez del café.", {"te": 1}),
    ("En lugar del café, por favor.", {"te": 1}),
    ("Además.", {"cafe_con_leche": 1, "te": 1}),
    ("Los dos, por favor.", {"cafe_con_leche": 1, "te": 1}),
    ("También.", {"cafe_con_leche": 1, "te": 1}),
])
def test_in_place_of_it_or_as_well_is_for_the_customer_to_say(answer, bill):
    ordered, thought = ("Un café con leche, por favor.", "¡Marchando! ¿Algo más?"), "No, un té."
    _, _, ruling = _play("cafe", ordered, thought)
    asked = repair_reply(_logic("cafe"), ruling, "¡Marchando un té!")
    assert "?" in asked and find_problem(_logic("cafe"), ruling, asked, complete=True) is None
    state, _, _ = _play("cafe", ordered, (thought, "¿En lugar del café, o además?"), answer)
    assert state.tab == bill


#: Lines that speak of the menu and order nothing.
_NOTHING = [
    ("cafe", "¿Cómo puedo pedir un cruasán?"),
    ("cafe", "¿Cómo pido un té?"),
    ("cafe", "¿Cómo se pide un zumo de naranja?"),
    ("cafe", "¿Cómo te pido un cortado?"),
    ("cafe", "¿Cómo digo \"I'd like a coffee with milk\"?"),
    ("cafe", "How do I say \"a tea, please\"?"),
    ("cafe", "How do you say \"two croissants\" in Spanish?"),
    ("cafe", "¿Está bien decir \"me pones un café con leche\"?"),
    ("cafe", "¿Puedo decir \"quiero un té\"?"),
    ("cafe", "¿Es mejor decir \"ponme un cortado\" o \"quiero un cortado\"?"),
    ("cafe", "What does napolitana mean?"),
    ("cafe", "¿Qué significa pincho de tortilla?"),
    ("cafe", "Is it okay to say \"quiero un café solo\"?"),
    ("cafe", "como se dice i want a tea"),
    ("cafe", "¿Cómo se pronuncia cruasán?"),
    ("cafe", "Un cortado en Italia cuesta un euro."),
    ("cafe", "Una napolitana en Madrid es diferente."),
    ("cafe", "Un té en Inglaterra es mejor."),
    ("cafe", "Tres cafés con leche al día es demasiado."),
    ("cafe", "Un zumo de naranja por la mañana es muy sano."),
    ("cafe", "A croissant in Paris costs two euros."),
    ("cafe", "Un café con leche en Nueva York cuesta seis dólares."),
    ("cafe", "Un cruasán al día no es bueno."),
    ("cafe", "Quiero un cruasán, pero estoy llena."),
    ("cafe", "Quería una tarta de queso, pero soy alérgico al queso."),
    ("cafe", "Quiero una magdalena, pero no debo."),
    ("cafe", "I want a croissant, but I'm on a diet."),
    ("cafe", "I'd like a croissant, but I'm allergic to gluten."),
    ("cafe", "Quiero un zumo, pero es demasiado caro."),
    ("cafe", "Quería dos napolitanas, pero ya no quedan."),
    ("cafe", "I want a tea, but it's too expensive."),
    ("cafe", "Un cruasán, pero no tengo hambre."),
    ("cafe", "Una napolitana, ¿esto qué es?"),
    ("cafe", "Un pincho de tortilla, ¿eso qué lleva?"),
    ("cafe", "Un pincho de tortilla, ¿qué es?"),
    ("store", "お茶は英語で何と言いますか。"),
    ("store", "「おにぎりをください」と言えばいいですか？"),
    ("store", "「お茶をください」は正しいですか？"),
    ("store", "おにぎりってどういう意味ですか？"),
    ("store", "おにぎりが食べたいですが、ダイエット中です。"),
    ("store", "お弁当が欲しいですが、高いです。"),
    ("store", "東京のおにぎりは高いです。"),
    ("store", "おにぎり、これは何ですか？"),
]
#: Lines close to those that do order.
_ORDERS = [
    ("cafe", "¿Puedo pedir un café con leche?", {"cafe_con_leche": 1}),
    ("cafe", "¿Puedo tomar un té?", {"te": 1}),
    ("cafe", "¿Cómo se dice? Un cruasán, por favor.", {"cruasan": 1}),
    ("cafe", "Un... ¿cómo se dice?... un cruasán.", {"cruasan": 1}),
    ("cafe", "¿Se dice cruasán? Pues un cruasán, por favor.", {"cruasan": 1}),
    ("cafe", "¿Cómo está? Un café con leche, por favor.", {"cafe_con_leche": 1}),
    ("cafe", "Hola, ¿cómo estás? Quería un cortado.", {"cortado": 1}),
    ("cafe", "No sé cómo se dice, pero quiero un té.", {"te": 1}),
    ("cafe", "Quiero decir, un té, por favor.", {"te": 1}),
    ("cafe", "¿Cómo pido? Un té, por favor.", {"te": 1}),
    ("cafe", "Un café con leche en vaso, por favor.", {"cafe_con_leche": 1}),
    ("cafe", "Un té en taza grande, por favor.", {"te": 1}),
    ("cafe", "Un café con leche en la terraza, por favor.", {"cafe_con_leche": 1}),
    ("cafe", "Un cortado en la barra.", {"cortado": 1}),
    ("cafe", "Dos cafés con leche en vaso y un cruasán.", {"cafe_con_leche": 2, "cruasan": 1}),
    ("cafe", "Quiero un café con leche y una tarta, pero estoy a dieta.", {"cafe_con_leche": 1}),
    ("cafe", "Quiero un cruasán, pero no tengo efectivo.", {"cruasan": 1}),
    ("cafe", "Quiero un té, pero no tengo mucho tiempo.", {"te": 1}),
    ("cafe", "Un café con leche, pero sin azúcar.", {"cafe_con_leche": 1}),
    ("cafe", "Quiero una tarta de queso, pero pequeña.", {"tarta_de_queso": 1}),
    ("cafe", "Quiero un té, pero no muy caliente.", {"te": 1}),
    ("cafe", "Un café con leche, pero con poca leche.", {"cafe_con_leche": 1}),
    ("cafe", "Un té, pero no puedo pagar con tarjeta, ¿no?", {"te": 1}),
    ("cafe", "Quiero un cruasán, pero no puedo esperar mucho.", {"cruasan": 1}),
    ("cafe", "Quiero un café con leche, pero estoy esperando a una amiga.", {"cafe_con_leche": 1}),
    ("cafe", "Quiero un té, pero también un cruasán.", {"te": 1, "cruasan": 1}),
    ("cafe", "Un cortado, pero para llevar.", {"cortado": 1}),
    ("cafe", "Quiero una tarta, pero es muy cara. Bueno, ponme una.", {"tarta_de_queso": 1}),
    ("cafe", "No tengo mucha hambre, pero quiero un cruasán.", {"cruasan": 1}),
    ("cafe", "Estoy a dieta, pero quiero una tarta de queso.", {"tarta_de_queso": 1}),
    ("cafe", "Es muy caro, pero ponme un zumo.", {"zumo": 1}),
    ("cafe", "I'm on a diet, but I'll have a croissant.", {"cruasan": 1}),
    ("cafe", "Una napolitana. Eso es todo.", {"napolitana": 1}),
    ("cafe", "Una napolitana, eso es todo.", {"napolitana": 1}),
    ("cafe", "Una napolitana, eso.", {"napolitana": 1}),
    ("cafe", "Dos tés y una... y una tostada.", {"te": 2, "tostada": 1}),
    ("cafe", "Tres cruasanes y un, eh, y un zumo.", {"cruasan": 3, "zumo": 1}),
    ("cafe", "Un té y un... un cruasán.", {"te": 1, "cruasan": 1}),
    ("cafe", "Un té y un cruasán... y un zumo.", {"te": 1, "cruasan": 1, "zumo": 1}),
    ("cafe", "Dos cruasanes y un té.", {"cruasan": 2, "te": 1}),
    ("cafe", "Voy a... eh, dos tés, por favor.", {"te": 2}),
    ("cafe", "Vamos a... un té y un zumo.", {"te": 1, "zumo": 1}),
    ("cafe", "Voy a, pues, un cortado.", {"cortado": 1}),
    ("cafe", "Voy a tomar un cortado.", {"cortado": 1}),
    ("cafe", "Voy a querer un té.", {"te": 1}),
    ("cafe", "Voy a París mañana. Un té, por favor.", {"te": 1}),
    ("cafe", "Vengo a... a tomar un té.", {"te": 1}),
    ("cafe", "I'll have two croissants and a... and a tea.", {"cruasan": 2, "te": 1}),
    ("cafe", "Two croissants and a tea.", {"cruasan": 2, "te": 1}),
    ("cafe", "Un cortado y un...", {"cortado": 1}),
    ("cafe", "Dos cortados y un...", {"cortado": 2}),
    ("cafe", "Dos cruasanes y... un té.", {"cruasan": 2, "te": 1}),
    ("store", "お茶をください。", {"tea": 1}),
    ("store", "えっと、お…お茶をください。", {"tea": 1}),
    ("store", "おにぎりを二つと、えっと、お茶をください。", {"onigiri": 2, "tea": 1}),
]


@pytest.mark.parametrize("menu, line", _NOTHING)
def test_a_line_about_the_menu_is_no_order(menu, line):
    state, _, ruling = _play(menu, line)
    assert state.tab == {} and not ruling.ordered


@pytest.mark.parametrize("menu, line, bill", _ORDERS)
def test_and_one_that_only_looks_like_it_is(menu, line, bill):
    assert _play(menu, line)[0].tab == bill


#: What is on the bill, what the character has just offered, the line, and the bill after it.
_SECOND_THOUGHTS = [
    ("cafe", {}, "", "Quería un zumo, pero mejor no.", {}),
    ("cafe", {}, "", "Quería un zumo, pero no.", {}),
    ("cafe", {}, "", "Quería un zumo, pero ya no.", {}),
    ("cafe", {}, "", "Quería un zumo, pero no, gracias.", {}),
    ("cafe", {}, "", "Iba a pedir un zumo, pero mejor no.", {}),
    ("cafe", {}, "", "Quería pedir un zumo, pero mejor no.", {}),
    ("cafe", {}, "", "Quiero un zumo, pero mejor no.", {}),
    ("cafe", {}, "", "Quisiera un zumo, pero mejor no, gracias.", {}),
    ("cafe", {}, "", "Un zumo... no, mejor no.", {}),
    ("cafe", {}, "", "Un zumo, mejor no.", {}),
    ("cafe", {}, "", "Un zumo. Mejor no.", {}),
    ("cafe", {}, "", "Un zumo, bueno, mejor no.", {}),
    ("cafe", {}, "", "Un zumo, pero mejor no.", {}),
    ("cafe", {}, "", "Un zumo, por favor. No, mejor no.", {}),
    ("cafe", {}, "", "Un zumo, o mejor no.", {}),
    ("cafe", {}, "", "Me pones un zumo... bueno, déjalo.", {}),
    ("cafe", {}, "", "Un zumo, no, déjalo.", {}),
    ("cafe", {}, "", "Quería un zumo, pero mejor un té.", {"te": 1}),
    ("cafe", {}, "", "Quiero un zumo, pero mejor no muy frío.", {"zumo": 1}),
    ("cafe", {}, "", "Quería un zumo, pero no muy frío.", {"zumo": 1}),
    ("cafe", {}, "", "Un té y un zumo, pero mejor no, solo el té.", {"te": 1}),
    ("cafe", {}, "", "Un té y un zumo. No, mejor solo el té.", {"te": 1}),
    ("cafe", {}, "", "Quería un té, pero no con leche.", {"te": 1}),
    ("cafe", {}, "", "I wanted a juice, but no.", {}),
    ("cafe", {}, "", "I'd like a croissant, but better not.", {}),
    ("cafe", {}, "", "Quería un cruasán, pero mejor no. Un té, por favor.", {"te": 1}),
    ("cafe", {}, "", "Un té. Quería un cruasán, pero mejor no.", {"te": 1}),
    ("store", {}, "", "おにぎりをください。いや、やっぱりいいです。", {}),
    ("store", {}, "", "おにぎりがほしかったけど、やめておきます。", {}),
    ("store", {}, "", "おにぎりを一つ、いや、やっぱりやめます。", {}),
    ("store", {}, "", "お茶が欲しいですが、やっぱりいいです。", {}),
    ("cafe", {}, "¿Te pongo un cruasán?", "Quería uno, pero mejor no.", {}),
    ("cafe", {}, "¿Te pongo un cruasán?", "Sí... bueno, mejor no.", {}),
    ("cafe", {}, "¿Te pongo un cruasán?", "No, mejor no.", {}),
    ("cafe", {}, "¿Te pongo un cruasán?", "Sí, gracias. No, mejor no.", {}),
    ("cafe", {}, "¿Te pongo un cruasán?", "Mejor no, gracias.", {}),
    ("cafe", {}, "¿Te pongo un cruasán?", "Sí, por favor.", {"cruasan": 1}),
    ("cafe", {"zumo": 1}, "", "Quería otro zumo, pero mejor no.", {"zumo": 1}),
    ("cafe", {"zumo": 1}, "", "Quería un zumo, pero mejor no.", {"zumo": 1}),
    ("cafe", {"zumo": 1}, "", "Un té, pero mejor no.", {"zumo": 1}),
    ("cafe", {"zumo": 1}, "", "Quería un té, pero mejor no. La cuenta, por favor.", {"zumo": 1}),
    ("cafe", {}, "", "Quería un café, pero mejor no.", {}),
    ("cafe", {}, "", "Un café, pero mejor no. Un té.", {"te": 1}),
    ("cafe", {}, "", "Un té y un zumo, pero mejor no.", {}),
    ("cafe", {}, "", "Unos cruasanes, pero mejor no.", {}),
    ("cafe", {}, "", "¿Cuánto cuesta el zumo? ¿Tres euros? Mejor no.", {}),
    ("cafe", {}, "", "Un cruasán, pero no de chocolate.", {"cruasan": 1}),
    ("cafe", {}, "", "Quiero un zumo, no un té.", {"zumo": 1}),
    ("cafe", {}, "", "Un zumo, pero un té no.", {"zumo": 1}),
    ("cafe", {}, "", "Un zumo y nada más, gracias.", {"zumo": 1}),
    ("cafe", {}, "", "Un zumo, por ahora nada más.", {"zumo": 1}),
    ("cafe", {}, "", "Un zumo. Nada más, gracias.", {"zumo": 1}),
    ("cafe", {}, "", "Un té, no, un zumo.", {"zumo": 1}),
    ("cafe", {}, "", "Un zumo, ¿por qué no?", {"zumo": 1}),
    ("cafe", {}, "", "Sí, un zumo. ¿Por qué no?", {"zumo": 1}),
    ("cafe", {}, "", "I'll have a croissant, why not.", {"cruasan": 1}),
    ("cafe", {}, "", "An orange juice, but not too cold.", {"zumo": 1}),
    ("cafe", {}, "", "A croissant, please. Actually, never mind.", {}),
    ("cafe", {}, "", "Never mind, a croissant is fine.", {"cruasan": 1}),
    ("cafe", {}, "", "¿Tienes zumo? Quiero uno. Ah, no, mejor no.", {}),
    ("cafe", {}, "", "Un zumo, pero no muy grande, por favor.", {"zumo": 1}),
    ("cafe", {}, "", "Un té, pero sin azúcar, no quiero azúcar.", {"te": 1}),
    ("cafe", {}, "", "Un té y un zumo. Solo el té.", {"te": 1}),
    ("cafe", {}, "", "Un té y un zumo. No, solo el zumo.", {"zumo": 1}),
    ("cafe", {}, "", "Un té, un zumo y un cruasán. No, mejor solo el té.", {"te": 1}),
    ("cafe", {}, "", "Un té, un zumo y un cruasán. No, solo el té y el zumo.", {"te": 1, "zumo": 1}),
    ("cafe", {}, "", "Un té y un zumo. Solo el té con limón.", {"te": 1}),
    ("cafe", {}, "", "Un té y un zumo. El té solo, sin leche.", {"te": 1, "zumo": 1}),
    ("cafe", {}, "", "Un café con leche y un cruasán. Solo el cruasán para llevar.", {"cafe_con_leche": 1, "cruasan": 1}),
    ("cafe", {}, "", "Un zumo, pero hoy no, mañana.", {}),
    ("cafe", {}, "", "Quería un zumo pero no me da tiempo.", {}),
    ("cafe", {}, "", "Un zumo, no, perdón, sí, un zumo.", {"zumo": 1}),
    ("cafe", {}, "", "Un zumo. Pero mejor no.", {}),
    ("cafe", {}, "", "Un zumo. Pero no muy frío.", {"zumo": 1}),
    ("cafe", {}, "", "Un zumo, pero no tengo prisa.", {"zumo": 1}),
    ("cafe", {}, "", "Quiero un zumo, pero el cruasán no.", {"zumo": 1}),
    ("cafe", {"cruasan": 1}, "", "Quiero un zumo, pero el cruasán no.", {"zumo": 1}),
    ("store", {}, "", "おにぎりとお茶をください。やっぱりお茶はいいです。", {"onigiri": 1}),
    ("store", {}, "", "おにぎりをください。やっぱり二つで。", {"onigiri": 2}),
    ("store", {}, "", "やっぱりおにぎりにします。", {"onigiri": 1}),
    ("store", {}, "", "お茶をください。あ、やっぱり大丈夫です。", {}),
    ("store", {"tea": 1}, "", "おにぎりもください。いや、やっぱりいいです。", {"tea": 1}),
    ("store", {}, "お茶はいかがですか？", "やっぱりいいです。", {}),
    ("store", {}, "お茶はいかがですか？", "はい、お願いします。", {"tea": 1}),
    ("store", {}, "", "おにぎりを二つください。やっぱり一つでいいです。", {"onigiri": 1}),
    ("store", {}, "", "おにぎりはやっぱりいいですね。一つください。", {"onigiri": 1}),
    ("store", {}, "", "おにぎりとお茶を、いや、やっぱりやめます。", {}),
    ("cafe", {}, "", "Un té y un zumo. No, solo un té.", {"te": 1}),
    ("cafe", {}, "", "Un té y un zumo. No, mejor solo un té.", {"te": 1}),
    ("cafe", {}, "", "Dos tés y un zumo. No, solo un té.", {"te": 1}),
    ("cafe", {}, "", "Un café con leche y un cruasán. No, solo el café.", {"cafe_con_leche": 1}),
    ("cafe", {}, "", "Un té y un zumo, no, solo el té.", {"te": 1}),
    ("cafe", {}, "", "Un té, un zumo y un cruasán, no, solo el té.", {"te": 1}),
    ("cafe", {}, "", "Un té, un zumo y un cruasán, no, solo el té y el zumo.", {"te": 1, "zumo": 1}),
    ("cafe", {}, "", "Un té y unos cruasanes. No, solo el té.", {"te": 1}),
    ("cafe", {}, "", "Un té y un zumo. Para mí solo el té.", {"te": 1, "zumo": 1}),
    ("cafe", {}, "", "Un té y un zumo. Mi amiga solo el té.", {"te": 1, "zumo": 1}),
    ("cafe", {}, "", "Un té y un zumo. Yo solo el té.", {"te": 1, "zumo": 1}),
    ("cafe", {}, "", "Un té y una tostada. Solo la tostada con tomate.", {"tostada": 1}),
    ("cafe", {}, "", "Un cruasán y un té, solo el té para llevar.", {"cruasan": 1, "te": 1}),
    ("cafe", {}, "", "Un té y un zumo. Solo el zumo muy frío, por favor.", {"te": 1, "zumo": 1}),
    ("cafe", {}, "", "Un té y un zumo. Solo quiero el té.", {"te": 1}),
    ("cafe", {}, "", "Un té y un zumo. Solo el té, por favor.", {"te": 1}),
    ("cafe", {"te": 1}, "", "Un zumo y un cruasán. No, solo el zumo.", {"te": 1, "zumo": 1}),
    ("cafe", {}, "", "Quiero un té, un zumo, un cruasán y una magdalena... no, solo el té y la magdalena.", {"te": 1, "magdalena": 1}),
    ("cafe", {}, "", "A tea and a croissant. No, just the tea.", {"te": 1}),
    ("cafe", {}, "", "A tea and a croissant. Actually, just the tea, please.", {"te": 1}),
    ("cafe", {}, "", "A tea and a croissant. Just the croissant to go.", {"te": 1, "cruasan": 1}),
    ("store", {}, "", "おにぎりとお茶をください。いや、おにぎりだけで。", {"onigiri": 1}),
    ("store", {}, "", "おにぎりとお茶をください。やっぱりおにぎりだけでいいです。", {"onigiri": 1}),
    ("store", {}, "", "おにぎりとお茶をください。いえ、お茶だけお願いします。", {"tea": 1}),
    ("store", {}, "", "おにぎりとお茶をください。お茶だけ温めてください。", {"onigiri": 1, "tea": 1}),
    ("store", {}, "", "おにぎりとお茶とお水をください。いや、おにぎりとお茶だけで。", {"onigiri": 1, "tea": 1}),
    ("store", {}, "", "おにぎりとお茶をください。私はお茶だけで。", {"onigiri": 1, "tea": 1}),
    ("store", {}, "", "おにぎりを二つとお茶をください。いや、おにぎり一つだけで。", {"onigiri": 1}),
    ("store", {}, "", "おにぎりとお茶、いや、お茶だけで。", {"tea": 1}),
]


@pytest.mark.parametrize("menu, bill, offer, line, after", _SECOND_THOUGHTS)
def test_what_is_taken_back_in_the_same_breath_is_not_ordered(menu, bill, offer, line, after):
    logic = _logic(menu)
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "Hola." if menu == "cafe" else "こんにちは。", 1)
    state = finish_turn(logic, state, ruling, offer or "…", None, 1).state
    state.tab = dict(bill)
    ruling = begin_turn(logic, state, line, 2)
    assert not ruling.unclear
    assert finish_turn(logic, state, ruling, "…", None, 2).state.tab == after


@pytest.mark.parametrize("question", ["¿Qué te apetece?", "¿Qué te gustaría?", "¿Qué quieres?", "¿Qué te pongo?"])
@pytest.mark.parametrize("nod", ["Vale, gracias.", "Estupendo."])
def test_a_nod_to_an_open_question_orders_nothing(question, nod):
    said = f"Cuesta 1,20 €. Tengo cruasanes, napolitanas y magdalenas. {question}"
    assert _play("cafe", ("¿Cuánto cuesta la magdalena?", said), nod)[0].tab == {}


_BOTH = ("Un café con leche y un cruasán, por favor.", "¡Marchando! ¿Algo más?")
_KANA_BOTH = ("おにぎりを一つとお茶をください。", "はい。ほかにございますか？")


@pytest.mark.parametrize("menu, before, line, item", [
    ("cafe", _BOTH, "Y también un cruasán, por favor.", "cruasan"),
    ("cafe", _BOTH, "Un cruasán también, por favor.", "cruasan"),
    ("cafe", _BOTH, "También un cruasán.", "cruasan"),
    ("store", _KANA_BOTH, "あと、おにぎりも一つください。", "onigiri"),
    ("store", _KANA_BOTH, "おにぎりも一つください。", "onigiri"),
    ("store", _KANA_BOTH, "お茶もください。", "tea"),
])
def test_one_that_is_there_and_asked_for_as_well_is_asked_about(menu, before, line, item):
    state, had, ruling = _play(menu, before, line)
    assert dict(ruling.unclear) == {item: HOW_MANY} and state.tab == had.tab
    assert find_problem(_logic(menu), ruling, repair_reply(_logic(menu), ruling, ""), complete=True) is None


@pytest.mark.parametrize("menu, before, line, reply, fine", [
    ("cafe", _BOTH, "Y también un cruasán, por favor.", reply, fine) for reply, fine in (
        ("¡Marchando otro cruasán! ¿Algo más?", False),
        ("Vale, un cruasán más. ¿Algo más?", False),
        ("¡Marchando dos cruasanes!", False),
        ("Aquí tienes otro cruasán.", False),
        ("¿Quieres otro cruasán?", True),
        ("¿Otro cruasán?", True),
        ("¿Un cruasán más?", True),
        ("Ya tienes un cruasán. ¿Quieres otro?", True),
        ("Ya está el cruasán apuntado. ¿Te pongo otro más?", True),
        ("¿Quieres dos cruasanes en total?", True),
    )
] + [
    ("store", _KANA_BOTH, "あと、おにぎりも一つください。", reply, fine) for reply, fine in (
        ("はい、おにぎりをもう一つですね。ほかにございますか？", False),
        ("おにぎりをもう一つ追加しました。", False),
        ("おにぎりをもう一つでよろしいですか？", True),
    )
])
def test_nothing_is_on_its_way_while_that_is_open(menu, before, line, reply, fine):
    _, _, ruling = _play(menu, before, line)
    problem = find_problem(_logic(menu), ruling, reply, complete=True)
    assert (problem is None) == fine
    if problem is not None:
        assert problem.code == P_BILL


@pytest.mark.parametrize("asked, answer, count", [
    ("¿Quieres otro cruasán?", "Sí, por favor.", 2),
    ("¿Quieres otro cruasán?", "Sí, otro.", 2),
    ("¿Quieres otro cruasán?", "No, solo uno.", 1),
    ("¿Quieres otro cruasán?", "No, gracias.", 1),
    ("Ya tienes un cruasán. ¿Quieres otro?", "Sí, por favor.", 2),
    ("¿Cuántos cruasanes quieres?", "Dos, por favor.", 2),
    ("¿Cuántos cruasanes quieres?", "Uno más.", 2),
])
def test_the_answer_says_how_many_there_are_to_be(asked, answer, count):
    state, _, _ = _play("cafe", _BOTH, ("Y también un cruasán, por favor.", asked), answer)
    assert state.tab == {"cafe_con_leche": 1, "cruasan": count}


@pytest.mark.parametrize("reply, asks", [
    ("¡Marchando! ¿Algo más?", MORE),
    ("Perfecto. ¿Qué más te pongo?", MORE),
    ("¡Marchando un café con leche!", NOTHING),
    ("¡Marchando! ¿Algo para comer?", KIND),
    ("¡Marchando! ¿Con azúcar?", ELSE),
    ("¡Marchando! ¿Te caliento el cruasán?", ELSE),
])
def test_what_the_character_asks_for_is_kept_with_the_conversation(reply, asks):
    state, _, _ = _play("cafe", ("Un café con leche, por favor.", reply))
    assert state.asks_for == asks == asks_for(reply)
    assert LogicState.from_dict(state.to_dict()).asks_for == asks
    assert LogicState.from_dict({**state.to_dict(), "asks_for": 3}).asks_for == ""


@pytest.mark.parametrize("menu, before, line, wants_none", [
    ("cafe", _BOTH, line, wants_none) for line, wants_none in (
        ("Cancela el zumo.", True), ("No quiero el zumo.", True), ("Sin zumo, gracias.", True), ("No me gusta el zumo.", True),
        ("Quiero un zumo, pero es muy caro.", True), ("¿Tienes zumo?", False), ("El zumo está muy bueno.", False),
        ("Un zumo de naranja en Londres cuesta cinco libras.", False),
    )
] + [
    ("store", _KANA_BOTH, line, wants_none) for line, wants_none in (
        ("お水はいりません。", True), ("お水をキャンセルしてください。", True), ("お水は好きじゃないです。", True), ("お水はありますか？", False),
    )
])
def test_what_the_customer_wants_none_of_is_not_offered(menu, before, line, wants_none):
    """Only what the line leaves open is worth a question: "¿quieres uno?"."""
    state, had, ruling = _play(menu, before, line)
    assert state.tab == had.tab and ruling.idle
    told = "\n".join(ruling.lines)
    assert ("do not offer it" in told) == wants_none and ("ask whether they want one" in told) != wants_none


@pytest.mark.parametrize("menu, line, none_of, bill", [
    ("cafe", "No quiero café.", "café", {}),
    ("cafe", "No me gusta el café.", "café", {}),
    ("cafe", "No bebo café.", "café", {}),
    ("cafe", "No tomo café, ¿qué más tienes?", "café", {}),
    ("cafe", "I don't drink coffee.", "café", {}),
    ("cafe", "No quiero ningún cruasán.", "cruasán", {}),
    ("cafe", "No quiero ni café ni té.", "café, té", {}),
    ("cafe", "Quería un zumo, pero mejor no.", "zumo de naranja natural", {}),
    ("store", "おにぎりは苦手です。", "おにぎり", {}),
    ("cafe", "No quiero café, quiero un té.", "café", {"te": 1}),
    ("cafe", "No quiero café con leche, quiero un café solo.", "café con leche", {"cafe_solo": 1}),
    ("cafe", "¿Por qué no tomo un café?", "", {}),
    ("cafe", "¿Tienes café?", "", {}),
    ("cafe", "Normalmente no tomo café, pero hoy sí: un cortado.", "", {"cortado": 1}),
])
def test_a_word_that_several_items_share_can_be_what_they_want_none_of(menu, line, none_of, bill):
    state, _, ruling = _play(menu, line)
    told = "\n".join(ruling.lines)
    assert state.tab == bill
    assert (f"{none_of}. " in told and "do not offer it" in told.lower()) if none_of else "do not offer it" not in told.lower()
    assert not (bill and "changes nothing on the bill" in told)


def test_what_gives_way_is_what_the_line_says():
    before = ("Un cortado y una magdalena, por favor.", "¡Marchando! ¿Algo más?")
    for line in ("Mejor un café con leche en lugar de la magdalena.", "En vez de la magdalena, mejor un café con leche."):
        assert _play("cafe", before, line)[0].tab == {"cortado": 1, "cafe_con_leche": 1}


@pytest.mark.parametrize("line, reply, fine", [
    ("¿Qué me recomiendas?", "Un pastel de manzana está muy rico. ¿Lo quieres probar?", False),
    ("¿Qué me recomiendas?", "La hamburguesa va muy bien con un zumo. ¿Te pongo una?", False),
    ("¿Qué me recomiendas?", "La napolitana está muy rica. ¿La quieres probar?", True),
    ("¿Qué me recomiendas?", "El cruasán va muy bien con un zumo. ¿Te pongo uno?", True),
    ("¿Qué es un pincho de tortilla?", "Es un trozo de tortilla: huevo, patata y cebolla. ¿Te pongo uno?", True),
    ("¿Qué es un cortado?", "Es un café con un poco de leche. ¿Te apetece?", True),
])
def test_what_is_praised_and_offered_has_to_be_on_the_menu(line, reply, fine):
    _, _, ruling = _play("cafe", line)
    assert (find_problem(_logic("cafe"), ruling, reply, complete=True) is None) == fine


_ONIGIRI = "すみません、おにぎりを一つください。"


@pytest.mark.parametrize("question", [
    "袋は一枚でよろしいですか？", "お箸は一膳でよろしいですか？", "お箸もお付けしてよろしいですか？", "ほかに袋はご利用ですか？",
    "スプーンは一本でよろしいでしょうか？", "袋は追加なさいますか？",
])
@pytest.mark.parametrize("answer", ["二枚ください。", "二つください。", "二つお願いします。"])
def test_how_many_bags_is_not_how_many_onigiri(question, answer):
    state, _, _ = _play("store", (_ONIGIRI, f"はい、おにぎり一つですね。{question}"), answer)
    assert state.tab == {"onigiri": 1}
