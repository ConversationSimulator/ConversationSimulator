# SPDX-License-Identifier: Apache-2.0
"""What the player asks the price of: the sum the engine works out, and how the next line may take it.

"¿Cuánto cuestan dos cruasanes?" orders nothing, and no price on the menu
answers it. Left to add it up, a model gives the price of one. And after "un
cruasán cuesta 1,80 €", "vale, ponme uno" orders it, though no offer was made.
"""
from __future__ import annotations

import functools
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import (
    begin_turn, check_reply, find_problem, finish_turn, initial_state, parse_logic, repair_reply,
)
from convsim_core.scenario_logic.engine import LogicState, lint_lines

_PACK = Path(__file__).parents[3] / "packs" / "official" / "language-cafe" / "scenarios"
_FILES = {"cafe": "spanish_coffee.yaml", "store": "japanese_convenience_store.yaml"}


@functools.lru_cache(maxsize=None)
def _raw(menu):
    return (_PACK / _FILES[menu]).read_text(encoding="utf-8")


@functools.lru_cache(maxsize=None)
def _logic(menu):
    return parse_logic(yaml.safe_load(_raw(menu))["logic"])


def _state(menu, before):
    """The conversation after these exchanges: each a line of the player's, and the reply to it."""
    logic = _logic(menu)
    state = initial_state(logic)
    for turn, (line, reply) in enumerate(before, 1):
        state = finish_turn(logic, state, begin_turn(logic, state, line, turn), reply, None, turn).state
    return state


def _ruling(menu, before, line):
    return begin_turn(_logic(menu), _state(menu, before), line, len(before) + 1)


#: What was said before the line: a coffee ordered, or a price asked and given.
_COFFEE = (("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"),)
_PRICE = (("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €."),)
_KANA_PRICE = (("おにぎりはいくらですか。", "おにぎりは150円でございます。"),)



@pytest.mark.parametrize("menu, before, line, comes_to", [
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", 3.6),
    ("cafe", (), "¿Cuánto es un té y un cruasán?", 3.4),
    ("cafe", (), "¿Cuánto cuestan el té y el cruasán?", 3.4),
    ("cafe", (), "Quiero cruasanes. ¿Cuánto cuestan tres?", 5.4),
    ("cafe", (), "¿Qué precio tienen dos napolitanas?", 4),
    ("cafe", (), "¿Cuánto me cuestan dos cruasanes y un té?", 5.2),
    ("cafe", _COFFEE, "¿Cuánto sería con dos cruasanes?", 5.4),
    ("cafe", _COFFEE, "¿Y cuánto cuestan dos cruasanes?", 3.6),
    ("cafe", _PRICE, "¿Y dos?", 3.6),
    ("cafe", _PRICE, "¿Y cuánto cuestan dos?", 3.6),
    ("cafe", _PRICE, "¿Y cuánto son tres?", 5.4),
    ("cafe", _COFFEE, "¿Cuánto es todo con un cruasán?", 3.6),
    ("cafe", (), "How much are two croissants?", 3.6),
    ("cafe", (), "¿Dos cruasanes cuánto son?", 3.6),
    ("cafe", (), "Si pido dos cruasanes, ¿cuánto es?", 3.6),
    ("store", (), "おにぎり二つでいくらですか。", 300),
    ("store", (), "おにぎりを二つでいくらになりますか。", 300),
    ("store", (), "おにぎりとお茶でいくらですか。", 310),
    ("store", _KANA_PRICE, "二つでいくらですか。", 300),
    ("store", _KANA_PRICE, "二つだといくらですか。", 300),
    ("store", _KANA_PRICE, "三つは?", 450),
    ("store", (), "お弁当とサンドイッチはいくらですか。", 870),
    ("store", (), "お茶2本でいくら?", 320),
    ("cafe", (), "¿Cuánto cuestan un té y dos napolitanas?", 5.6),
    ("cafe", (), "¿Cuánto cuesta un cruasán con un té?", 3.4),
    ("cafe", (), "What would two teas and a croissant cost?", 5),
])
def test_what_several_things_come_to_is_worked_out_and_orders_nothing(menu, before, line, comes_to):
    ruling = _ruling(menu, before, line)
    assert ruling.quote.answer == pytest.approx(comes_to)
    assert "Quiero" in line or not (ruling.ordered or ruling.unclear)
    assert any(price == pytest.approx(comes_to) for price in ruling.allowed)


def test_two_of_a_word_that_several_things_share_are_two_of_any_of_them():
    ruling = _ruling("cafe", (), "¿Cuánto cuestan dos cafés?")
    assert {(item.id, count): price for item, count, price in ruling.quote.rows} == {
        ("cafe_solo", 2): 2.8, ("cortado", 2): 3.0, ("cafe_con_leche", 2): 3.6,
    }
    assert ruling.quote.answer is None


@pytest.mark.parametrize("menu, before, line", [
    # One of a thing: the menu has its price.
    ("cafe", (), "¿Cuánto cuestan dos cruasanes? Ponme dos."),
    ("cafe", _COFFEE, "¿Cuánto cuesta otro café con leche?"),
    ("cafe", (), "Entonces, dos cafés con leche y una napolitana. ¿Cuánto es?"),
    ("cafe", (), "¿Cuánto cuestan los cruasanes?"),
    ("cafe", (), "¿A cuánto están los cruasanes?"),
    ("store", (), "おにぎりを二つください。いくらですか。"),
    ("cafe", _COFFEE, "¿Cuánto es?"),
    ("cafe", (), "Dos cruasanes, por favor."),
])
def test_nothing_is_added_up_where_the_menu_or_the_bill_has_the_price(menu, before, line):
    assert _ruling(menu, before, line).quote is None


def test_the_character_is_told_the_sum_and_has_a_line_of_its_own_for_it():
    ruling = _ruling("cafe", (), "¿Cuánto cuestan dos cruasanes?")
    told = "\n".join(ruling.lines)
    assert "asks what 2 × cruasán come to: 3,60 €" in told and "Asking puts nothing on the bill" in told
    logic = _logic("cafe")
    said = repair_reply(logic, ruling, "Dos cruasanes son 1,80 €.")
    assert "3,60 €" in said and find_problem(logic, ruling, said, complete=True) is None


def test_the_sum_with_the_bill_is_told_as_that():
    told = "\n".join(_ruling("cafe", _COFFEE, "¿Cuánto sería con dos cruasanes?").lines)
    assert "what the bill would come to with 2 × cruasán added: 5,40 €" in told


@pytest.mark.parametrize("menu, before, line, reply, right", [
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Dos cruasanes son 3,60 €.", True),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Son 3,60 €.", True),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "3,60 €.", True),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Serían 3,60 €. ¿Te los pongo?", True),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Cada cruasán cuesta 1,80 €, así que dos son 3,60 €.", True),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Los cruasanes cuestan 1,80 € cada uno. Dos serían 3,60 €.", True),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Un cruasán cuesta 1,80 €.", True),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Son 1,80 € cada uno.", True),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Dos cruasanes cuestan 3,60 €. ¿Quieres algo más?", True),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "¡Claro! Dos cruasanes son 3,60 € en total.", True),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "El total es 3,60 €.", True),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Dos por 3,60 €.", True),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Eso son 3,60 €.", True),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Los dos son 3,60 €.", True),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Son 1,80 €.", False),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Dos cruasanes son 1,80 €.", False),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Dos cruasanes cuestan 1,80 €.", False),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Dos cruasanes son 3,80 €.", False),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Dos son 1,80 €.", False),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Serían 1,80 €.", False),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Un cruasán cuesta 3,60 €.", False),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Son 5,40 €.", False),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "1,80 €.", False),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", "Dos cruasanes son 3,00 €.", False),
    ("cafe", (), "¿Cuánto es un té y un cruasán?", "Un té y un cruasán son 3,40 €.", True),
    ("cafe", (), "¿Cuánto es un té y un cruasán?", "Son 3,40 €.", True),
    ("cafe", (), "¿Cuánto es un té y un cruasán?", "El té 1,60 € y el cruasán 1,80 €.", True),
    ("cafe", (), "¿Cuánto es un té y un cruasán?", "El té cuesta 1,60 €, y el cruasán, 1,80 €. En total, 3,40 €.", True),
    ("cafe", (), "¿Cuánto es un té y un cruasán?", "Los dos son 3,40 €.", True),
    ("cafe", (), "¿Cuánto es un té y un cruasán?", "Un té y un cruasán son 3,60 €.", False),
    ("cafe", (), "¿Cuánto es un té y un cruasán?", "Son 3,20 €.", False),
    ("cafe", (), "¿Cuánto es un té y un cruasán?", "Un té y un cruasán son 1,60 €.", False),
    ("cafe", (), "¿Cuánto es un té y un cruasán?", "En total son 1,80 €.", False),
    ("cafe", (), "¿Cuánto cuestan dos cafés?", "Dos cafés solos son 2,80 €.", True),
    ("cafe", (), "¿Cuánto cuestan dos cafés?", "¿Solos o con leche? Dos solos son 2,80 €, y con leche, 3,60 €.", True),
    ("cafe", (), "¿Cuánto cuestan dos cafés?", "Dos cafés con leche son 3,60 €.", True),
    ("cafe", (), "¿Cuánto cuestan dos cafés?", "Dos cafés con leche son 2,80 €.", False),
    ("cafe", (), "¿Cuánto cuestan dos cafés?", "Dos cafés solos son 3,60 €.", False),
    ("cafe", _COFFEE, "¿Cuánto sería con dos cruasanes?", "Con dos cruasanes serían 5,40 €.", True),
    ("cafe", _COFFEE, "¿Cuánto sería con dos cruasanes?", "Serían 5,40 € en total.", True),
    ("cafe", _COFFEE, "¿Cuánto sería con dos cruasanes?", "El total sería 5,40 €.", True),
    ("cafe", _COFFEE, "¿Cuánto sería con dos cruasanes?", "Serían 3,60 € más.", True),
    ("cafe", _COFFEE, "¿Cuánto sería con dos cruasanes?", "Serían 7,20 €.", False),
    ("cafe", _COFFEE, "¿Cuánto sería con dos cruasanes?", "Con dos cruasanes son 1,80 €.", False),
    ("cafe", _PRICE, "¿Y dos?", "Dos son 3,60 €.", True),
    ("cafe", _PRICE, "¿Y dos?", "Dos cruasanes son 3,60 €.", True),
    ("cafe", _PRICE, "¿Y dos?", "Dos son 1,80 €.", False),
    ("cafe", _PRICE, "¿Y dos?", "Son 1,80 €.", False),
    ("store", (), "おにぎり二つでいくらですか。", "二つで300円でございます。", True),
    ("store", (), "おにぎり二つでいくらですか。", "300円でございます。", True),
    ("store", (), "おにぎり二つでいくらですか。", "おにぎり二つで300円です。", True),
    ("store", (), "おにぎり二つでいくらですか。", "おにぎりは一つ150円ですので、二つで300円です。", True),
    ("store", (), "おにぎり二つでいくらですか。", "一つ150円です。", True),
    ("store", (), "おにぎり二つでいくらですか。", "合計300円でございます。", True),
    ("store", (), "おにぎり二つでいくらですか。", "二つで150円です。", False),
    ("store", (), "おにぎり二つでいくらですか。", "150円でございます。", False),
    ("store", (), "おにぎり二つでいくらですか。", "おにぎり二つで150円です。", False),
    ("store", (), "おにぎり二つでいくらですか。", "二つで320円です。", False),
    ("store", (), "おにぎり二つでいくらですか。", "320円でございます。", False),
    ("store", (), "おにぎりとお茶でいくらですか。", "おにぎりとお茶で310円でございます。", True),
    ("store", (), "おにぎりとお茶でいくらですか。", "310円でございます。", True),
    ("store", (), "おにぎりとお茶でいくらですか。", "おにぎりは150円、お茶は160円でございます。", True),
    ("store", (), "おにぎりとお茶でいくらですか。", "おにぎりとお茶で320円でございます。", False),
    ("store", _KANA_PRICE, "三つは？", "三つで450円です。", True),
    ("store", _KANA_PRICE, "三つは？", "三つで150円です。", False),
    # Said without being asked, as the character asks how many.
    ("store", (), "お茶をいくつかください。", "お茶を、いくつのお求めですか？2つで160円になります。", False),
    ("store", (), "お茶をいくつかください。", "お茶を、いくつのお求めですか？2つで320円になります。", True),
    ("store", (), "お茶をいくつかください。", "お茶は何本ですか？1本160円です。", True),
    ("store", (), "お茶をいくつかください。", "お茶は何本ですか？1本で160円、2本で320円です。", True),
    ("store", (), "お茶をいくつかください。", "お茶は何本ですか？2本で300円です。", False),
    ("store", (), "お茶をいくつかください。", "お茶は二本で百六十円です。何本ですか？", False),
    ("store", (), "お茶をいくつかください。", "お茶二本で160円です。", False),
    ("store", (), "お茶をいくつかください。", "お茶は1本160円です。何本になさいますか？", True),
    ("store", (), "お茶をいくつかください。", "二つで百六十円になります。", False),
    ("store", (), "お茶を二本ください。", "お茶二本で320円です。", True),
    ("store", (), "お茶を二本ください。", "二本で320円になります。", True),
    ("store", (), "お茶を二本ください。", "二本で160円になります。", False),
    ("store", (), "おにぎりを一つとお茶を一本ください。", "二点で310円になります。", True),
    ("store", (), "おにぎりを一つとお茶を一本ください。", "二点で160円になります。", False),
    ("cafe", (), "Unos cruasanes, por favor.", "¿Cuántos quieres? Dos son 1,80 €.", False),
    ("cafe", (), "Unos cruasanes, por favor.", "¿Cuántos quieres? Dos son 3,60 €.", True),
    ("cafe", (), "Unos cruasanes, por favor.", "¿Cuántos cruasanes quieres? Dos por 1,80 €.", False),
    ("cafe", (), "Unos cruasanes, por favor.", "¿Cuántos cruasanes quieres? Son 1,80 € cada uno.", True),
    ("cafe", (), "Unos cruasanes, por favor.", "¿Cuántos cruasanes quieres? Uno son 1,80 €, dos son 3,60 €.", True),
    ("cafe", (), "Unos cruasanes, por favor.", "¿Cuántos cruasanes quieres? Dos cuestan 1,80 €.", False),
    ("cafe", (), "Unos cruasanes, por favor.", "¿Cuántos cruasanes quieres? Dos cruasanes cuestan 1,80 €.", False),
])
def test_a_reply_may_say_the_right_sum_and_no_other(menu, before, line, reply, right):
    problem = find_problem(_logic(menu), _ruling(menu, before, line), reply, complete=True)
    assert (problem is None) == right, problem


@pytest.mark.parametrize("before, line, ordered", [
    (_PRICE, "Vale, gracias.", {}),
    (_PRICE, "Gracias.", {}),
    (_PRICE, "Sí.", {}),
    (_PRICE, "Vale. ¿Y el zumo?", {}),
    (_PRICE, "Es caro.", {}),
    (_PRICE, "Es un poco caro, no, gracias.", {}),
    (_PRICE, "Un momento, por favor.", {}),
    (_PRICE, "Dos minutos, por favor.", {}),
    (_PRICE, "La cuenta, por favor.", {"cruasan": 1}),
    (_PRICE, "Una pregunta, por favor.", {}),
    (_PRICE, "¿Me puede repetir, por favor?", {}),
    (_PRICE, "Más despacio, por favor.", {}),
    (_PRICE, "Mejor un té, por favor.", {"te": 1}),
    (_PRICE, "Vale, un café con leche, por favor.", {"cafe_con_leche": 1}),
    (_PRICE, "Quiero pagar, por favor.", {"cruasan": 1}),
    (_PRICE, "Una servilleta, por favor.", {}),
    (_PRICE, "Un vaso de agua, por favor.", {}),
    (_PRICE, "Vale, pues ponme uno, por favor.", {"cruasan": 1}),
    (_PRICE, "Póngame uno.", {"cruasan": 1}),
    (_PRICE, "Vale, me lo llevo.", {"cruasan": 1}),
    (_PRICE, "OK, two please.", {"cruasan": 2}),
    (_PRICE, "Quiero dos.", {"cruasan": 2}),
    (_PRICE, "Uno y un té.", {"cruasan": 1, "te": 1}),
    (_PRICE, "Vale. Uno y un café con leche.", {"cruasan": 1, "cafe_con_leche": 1}),
    (_PRICE, "Perfecto, uno para llevar.", {"cruasan": 1}),
    (_PRICE, "¿Me pone uno?", {"cruasan": 1}),
    (_PRICE, "Son las dos.", {}),
    (_PRICE, "Tengo dos hijos.", {}),
    (_PRICE, "Estoy aquí dos días.", {}),
    (_PRICE, "Somos dos.", {}),
    (_PRICE, "Para mí uno, por favor.", {"cruasan": 1}),
    (_PRICE, "Entonces sí, uno.", {"cruasan": 1}),
    ((("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €. ¿Quieres algo más?"),), "Sí, por favor.", {}),
    ((("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €. ¿Quieres algo más?"),), "Vale, ponme uno.", {"cruasan": 1}),
    ((("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €. ¿Quieres algo más?"),), "Sí, uno, por favor.", {"cruasan": 1}),
    ((("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €. ¿Quieres algo más?"),), "No, gracias.", {}),
    ((("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €. ¿Quieres algo más?"),), "No, solo uno.", {"cruasan": 1}),
    ((("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €. ¿Quieres algo más?"),), "No, eso es todo.", {}),
    ((("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €. ¿Quieres algo más?"),), "Sí, un té.", {"te": 1}),
    ((("¿Tienen cruasanes?", "Sí, tenemos cruasanes, 1,80 € cada uno."),), "Ponme uno, por favor.", {"cruasan": 1}),
    ((("¿Tienen cruasanes?", "Sí, tenemos cruasanes, 1,80 € cada uno."),), "Vale, dos.", {"cruasan": 2}),
    ((("¿Tienen cruasanes?", "Sí, tenemos cruasanes, 1,80 € cada uno."),), "Perfecto.", {}),
    ((("¿Tienen cruasanes?", "Lo siento, hoy no quedan cruasanes."),), "Vale, ponme uno.", {}),
    ((("¿Tienen cruasanes?", "Lo siento, hoy no quedan cruasanes."),), "Uno, por favor.", {}),
    ((("¿Tienen cruasanes?", "Sí, y también tenemos napolitanas de chocolate."),), "Ponme uno.", {}),
    ((("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €."), ("¿Está recién hecho?", "Sí, de esta mañana."),), "Vale, ponme uno.", {"cruasan": 1}),
    ((("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €."), ("¿Está recién hecho?", "Sí, de esta mañana."),), "Me lo llevo.", {"cruasan": 1}),
    ((("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €. ¿Quieres uno?"), ("No, gracias.", "Muy bien. Aquí estoy para lo que necesites."),), "Uno, por favor.", {}),
    ((("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €. ¿Quieres uno?"), ("No, gracias.", "Muy bien. Aquí estoy para lo que necesites."),), "Sí, por favor.", {}),
    ((("おにぎり二つと、お茶はいりません。", "はい、おにぎり二つで300円でございます。"),), "はい、お願いします。", {}),
    (_KANA_PRICE, "それを一つください。", {"onigiri": 1}),
    (_KANA_PRICE, "お茶をください。", {"tea": 1}),
    (_KANA_PRICE, "袋をください。", {}),
    (_KANA_PRICE, "二つください。", {"onigiri": 2}),
    (_KANA_PRICE, "ちょっと待ってください。", {}),
    (_KANA_PRICE, "もう一度お願いします。", {}),
    (_KANA_PRICE, "お会計お願いします。", {"onigiri": 1}),
    (_KANA_PRICE, "ゆっくりお願いします。", {}),
    (_KANA_PRICE, "わかりました。ありがとうございます。", {}),
    (_PRICE, "Vale, ponme uno.", {"cruasan": 1}),
    (_PRICE, "Uno, por favor.", {"cruasan": 1}),
    (_PRICE, "Vale, dos.", {"cruasan": 2}),
    (_PRICE, "Me lo llevo.", {"cruasan": 1}),
    (_PRICE, "Sí, lo quiero.", {"cruasan": 1}),
    (_PRICE, "Sí, por favor.", {"cruasan": 1}),
    (_PRICE, "Ponme dos, por favor.", {"cruasan": 2}),
    ((("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €. ¿Quieres uno?"),), "Vale, ponme uno.", {"cruasan": 1}),
    ((("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €. ¿Quieres uno?"),), "Vale, dos.", {"cruasan": 2}),
    ((("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €. ¿Quieres uno?"),), "Me lo llevo.", {"cruasan": 1}),
    ((("¿Cuánto cuesta un cruasán?", "Un cruasán cuesta 1,80 €. ¿Quieres uno?"),), "Sí, por favor.", {"cruasan": 1}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto cuestan dos cruasanes?", "Dos cruasanes son 3,60 €. ¿Te los pongo?"),), "Sí.", {"cruasan": 2}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto cuestan dos cruasanes?", "Dos cruasanes son 3,60 €. ¿Te los pongo?"),), "Sí, por favor.", {"cruasan": 2}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto cuestan dos cruasanes?", "Dos cruasanes son 3,60 €. ¿Te los pongo?"),), "Vale.", {"cruasan": 2}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto cuestan dos cruasanes?", "Dos cruasanes son 3,60 €. ¿Te los pongo?"),), "Solo uno.", {"cruasan": 1}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto cuestan dos cruasanes?", "Dos cruasanes son 3,60 €. ¿Te los pongo?"),), "No, gracias.", {}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto cuestan dos cruasanes?", "Dos cruasanes son 3,60 €. ¿Te los pongo?"),), "Los dos, por favor.", {"cruasan": 2}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto cuestan dos cruasanes?", "Dos cruasanes son 3,60 €. ¿Te los pongo?"),), "Vale, ponme dos.", {"cruasan": 2}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto cuestan dos cruasanes?", "Son 3,60 €. ¿Los quieres?"),), "Sí.", {"cruasan": 2}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto cuestan dos cruasanes?", "Son 3,60 €. ¿Los quieres?"),), "Vale.", {"cruasan": 2}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto cuestan dos cruasanes?", "Son 3,60 €. ¿Los quieres?"),), "Solo uno.", {"cruasan": 1}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto cuestan dos cruasanes?", "Dos cruasanes son 3,60 €."),), "Vale, ponme dos.", {"cruasan": 2}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto cuestan dos cruasanes?", "Dos cruasanes son 3,60 €."),), "Vale, los quiero.", {"cruasan": 2}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto cuestan dos cruasanes?", "Dos cruasanes son 3,60 €."),), "Los dos, por favor.", {"cruasan": 2}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto cuestan dos cruasanes?", "Dos cruasanes son 3,60 €."),), "Vale, gracias.", {}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto cuestan dos cruasanes?", "Dos cruasanes son 3,60 €."),), "Sí, por favor.", {"cruasan": 2}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto es un té y un cruasán?", "Un té y un cruasán son 3,40 €. ¿Te los pongo?"),), "Sí.", {"te": 1, "cruasan": 1}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto es un té y un cruasán?", "Un té y un cruasán son 3,40 €. ¿Te los pongo?"),), "Sí, por favor.", {"te": 1, "cruasan": 1}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto es un té y un cruasán?", "Un té y un cruasán son 3,40 €. ¿Te los pongo?"),), "Solo el té.", {"te": 1}),
    ((("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo para comer?"), ("¿Cuánto es un té y un cruasán?", "Un té y un cruasán son 3,40 €. ¿Te los pongo?"),), "No, gracias.", {}),
    ((("おにぎり二つでいくらですか。", "おにぎり二つで300円でございます。"),), "はい、お願いします。", {"onigiri": 2}),
    ((("おにぎり二つでいくらですか。", "おにぎり二つで300円でございます。"),), "じゃあ、それをください。", {"onigiri": 2}),
    ((("おにぎり二つでいくらですか。", "おにぎり二つで300円でございます。"),), "二つください。", {"onigiri": 2}),
    ((("おにぎり二つでいくらですか。", "おにぎり二つで300円でございます。"),), "一つください。", {"onigiri": 1}),
    ((("おにぎり二つでいくらですか。", "おにぎり二つで300円でございます。"),), "ありがとうございます。", {}),
    ((("おにぎり二つでいくらですか。", "おにぎり二つで300円でございます。いかがですか。"),), "はい、お願いします。", {"onigiri": 2}),
    ((("おにぎり二つでいくらですか。", "おにぎり二つで300円でございます。いかがですか。"),), "いいえ、大丈夫です。", {}),
    ((("おにぎり二つでいくらですか。", "おにぎり二つで300円でございます。いかがですか。"),), "一つください。", {"onigiri": 1}),
    (_PRICE, "Dos con leche, por favor.", {"cafe_con_leche": 2}),
    (_PRICE, "Lo quiero con leche.", {}),
    (_PRICE, "Uno con leche, por favor.", {"cafe_con_leche": 1}),
    (_PRICE, "Quiero los cruasanes, por favor.", {}),
    (_PRICE, "Correcto.", {}),
    (_PRICE, "Exacto, gracias.", {}),
    (_PRICE, "Por supuesto.", {}),
    (_PRICE, "That's right.", {}),
    (_PRICE, "Of course.", {}),
    (_PRICE, "Suena bien.", {}),
    (_PRICE, "A.", {}),
    (_PRICE, "Eh... un... un cortado y una magdalena.", {"cortado": 1, "magdalena": 1}),
    ((("¿Cuánto cuesta un café con leche?", "Un café con leche cuesta 1,80 €."),), "Uno con leche, por favor.", {"cafe_con_leche": 1}),
    ((("¿Qué lleva la tostada?", "Lleva tomate y un poco de aceite."),), "Ponme una.", {"tostada": 1}),
])
def test_what_was_asked_about_is_ordered_without_its_name_and_a_nod_orders_nothing(before, line, ordered):
    menu = "store" if any(ord(letter) > 0x3000 for letter in before[0][0]) else "cafe"
    assert dict(_ruling(menu, before, line).ordered) == ordered


def test_how_many_is_asked_where_the_question_did_not_say():
    some = (("おにぎりをいくつか買うと、いくらですか。", "一つ150円でございます。"),)
    assert _ruling("store", some, "お願いします。").unclear == (("onigiri", "how many"),)
    assert _ruling("store", _KANA_PRICE, "はい、お願いします。").ordered == (("onigiri", 1),)
    assert _ruling("cafe", _PRICE, "Quiero los cruasanes, por favor.").unclear == (("cruasan", "how many"),)


def test_what_was_asked_about_is_kept_with_the_conversation():
    state = _state("cafe", _PRICE)
    assert state.at_hand == (("cruasan", 1),) and not state.at_hand_asked
    again = LogicState.from_dict(state.to_dict())
    assert again == state
    assert begin_turn(_logic("cafe"), again, "Vale, ponme uno.", 2).ordered == (("cruasan", 1),)


@pytest.mark.parametrize("reply, offered", [
    ("Te recomiendo un cruasán.", "cruasan"),
    ("Te recomiendo el cruasán, es delicioso.", "cruasan"),
    ("Claro. Te recomiendo un cruasán. Está recién hecho.", "cruasan"),
    ("Para comer, te recomiendo la napolitana de chocolate.", "napolitana"),
    ("Si te gusta el dulce, te recomiendo la napolitana de chocolate.", "napolitana"),
    ("Mi recomendación es la napolitana de chocolate.", "napolitana"),
    ("Te recomiendo probar el cruasán.", "cruasan"),
    ("Te recomiendo que pruebes la magdalena.", "magdalena"),
    ("Te recomiendo un cruasán con tu café con leche.", "cruasan"),
    ("Nuestro cruasán es delicioso, te lo recomiendo.", "cruasan"),
    ("Yo te sugiero un cruasán.", "cruasan"),
    ("¡Claro! Te recomendaría el cruasán.", "cruasan"),
    ("I'd recommend the croissant.", "cruasan"),
    ("Te recomiendo un cruasán. ¿Algo más?", None),
    ("Te recomiendo un cruasán. ¿Quieres algo más?", None),
    ("No te recomiendo la tarta de queso.", None),
    ("Te recomendaría la tarta de queso, pero hoy no queda.", None),
    ("Te recomiendo el cruasán. También tenemos napolitanas de chocolate.", None),
    ("Te recomiendo una napolitana de chocolate y un zumo.", None),
    ("Te recomiendo el cruasán o la napolitana de chocolate.", None),
    ("Muchos piden la napolitana de chocolate.", None),
    ("El cruasán cuesta 1,80 €.", None),
    ("Te recomiendo un café con leche.", None),
    ("No te lo recomiendo, el cruasán es de ayer.", None),
    ("Te recomiendo un paseo por Madrid.", None),
    ("Te recomiendo el cruasán. ¿De dónde eres?", None),
    ("Te recomiendo el cruasán, es delicioso. ¿Y te gustaría un zumo de naranja natural también?", "zumo"),
    ("¡Claro! Te recomiendo un cruasán, es delicioso. ¿Quieres uno?", "cruasan"),
])
def test_what_the_character_recommends_is_an_offer_until_the_talk_goes_on(reply, offered):
    state = _state("cafe", (("Un café con leche, por favor.", reply),))
    ruling = begin_turn(_logic("cafe"), state, "Sí, por favor.", 2)
    assert state.offered == offered
    assert ruling.ordered == (((offered, 1),) if offered else ())


@pytest.mark.parametrize("reply, line, ordered", [
    ("おにぎりがおすすめです。", "はい、お願いします。", {"onigiri": 1}),
    ("おすすめはおにぎりでございます。", "じゃあ、それをください。", {"onigiri": 1}),
    ("おにぎりがおすすめでございます。150円です。", "二つください。", {"onigiri": 2}),
    ("おにぎりがおすすめです。", "ありがとうございます。", {}),
    ("おにぎりがおすすめです。", "いいえ、大丈夫です。", {}),
    ("おにぎりがおすすめです。袋はご利用ですか。", "はい、お願いします。", {}),
    ("おすすめはおにぎりとお茶です。", "はい、お願いします。", {}),
    ("おにぎりはあまりおすすめしません。", "はい、お願いします。", {}),
])
def test_and_so_it_is_in_the_shop(reply, line, ordered):
    assert dict(_ruling("store", (("おすすめは何ですか。", reply),), line).ordered) == ordered


@pytest.mark.parametrize("menu, line, comes_to, one", [
    ("cafe", "Un café con leche y un cruasán, ¿cuánto cuesta?", 3.6, "1,80 €"),
    ("cafe", "Un café con leche y un cruasán, ¿cuánto cuesta todo?", 3.6, "1,80 €"),
    ("cafe", "¿Cuánto cuestan un café con leche y un té?", 3.4, "1,80 €"),
    ("cafe", "Un café con leche y un té, ¿cuánto costaría?", 3.4, "1,60 €"),
    ("store", "おにぎりとお茶でいくらですか。", 310, "150円"),
])
def test_two_things_whose_price_is_asked_are_not_ordered(menu, line, comes_to, one):
    """"Un café con leche y un cruasán, ¿cuánto cuesta?" put the coffee on the bill, and the price of one of them passed."""
    logic, ruling = _logic(menu), _ruling(menu, (), line)
    assert ruling.ordered == () and ruling.on_bill == ()
    assert ruling.quote.answer == pytest.approx(comes_to)
    way = "Son {}." if menu == "cafe" else "{}でございます。"
    assert find_problem(logic, ruling, way.format(one), complete=True) is not None
    assert find_problem(logic, ruling, ruling.fallback, complete=True) is None


@pytest.mark.parametrize("answer, ordered", [
    ("Vale, ponme los dos.", {"cafe_con_leche": 1, "te": 1}),
    ("Vale, los dos.", {"cafe_con_leche": 1, "te": 1}),
    ("Sí, los dos.", {"cafe_con_leche": 1, "te": 1}),
    ("Solo el café.", {"cafe_con_leche": 1}),
    ("Solo el té.", {"te": 1}),
    ("No, gracias.", {}),
])
def test_and_what_is_then_taken_of_them(answer, ordered):
    before = (("Un café con leche y un té, ¿cuánto cuesta?", "Un café con leche y un té son 3,40 €. ¿Te los pongo?"),)
    assert dict(_ruling("cafe", before, answer).ordered) == ordered


# Speech-to-text writes a comma or a full stop as it hears one. (the menu, the line, the total it asks for)
@pytest.mark.parametrize("menu, line, total", [
    ("cafe", "Quiero un café con leche y un cruasán, ¿cuánto cuesta?", 3.6),
    ("cafe", "Quiero un café con leche y un cruasán. ¿Cuánto cuesta?", 3.6),
    ("cafe", "Quiero un café con leche y un cruasán, cuánto cuesta?", 3.6),
    ("cafe", "Quiero dos cruasanes, ¿cuánto cuestan?", 3.6),
    ("cafe", "Quiero un café con leche, ¿cuánto es?", 1.8),
    ("store", "おにぎりとお茶をください、いくらですか。", 310),
    ("store", "おにぎりを二つください。いくらですか。", 300),
    # The price of something else, and a price with nothing ordered.
    ("cafe", "Quiero un cruasán. ¿Cuánto cuesta el té?", None),
    ("cafe", "Quiero un cruasán, ¿cuánto cuesta el té?", None),
    ("cafe", "El cruasán, ¿cuánto cuesta?", None),
])
def test_an_order_that_ends_on_how_much_asks_for_the_total(menu, line, total):
    ruling = _ruling(menu, (), line)
    assert ruling.bill == (pytest.approx(total) if total is not None else None)
    assert ("asked_bill" in ruling.moves) == (total is not None)


# What was ordered, the reply to it, the next line, and what is then on the bill.
@pytest.mark.parametrize("menu, first, reply, line, bill", [
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! Un cruasán.", "Dos, por favor.", {"cruasan": 2}),
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! Un cruasán. ¿Algo más?", "Dos, por favor.", {"cruasan": 2}),
    ("cafe", "Un cruasán, por favor.", "¡Marchando! ¿Qué más te pongo?", "Mejor dos.", {"cruasan": 2}),
    ("cafe", "Un cruasán, por favor.", "Un cruasán, 1,80 €.", "Que sean dos.", {"cruasan": 2}),
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! Un cruasán.", "Otro, por favor.", {"cruasan": 2}),
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! Un cruasán.", "Uno más.", {"cruasan": 2}),
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! Un cruasán.", "Uno, por favor.", {"cruasan": 1}),
    ("cafe", "Dos cruasanes, por favor.", "¡Dos cruasanes!", "Tres.", {"cruasan": 3}),
    ("cafe", "Dos cruasanes, por favor.", "¡Dos cruasanes!", "Uno.", {"cruasan": 2}),
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! ¿Y para beber?", "Dos, por favor.", {"cruasan": 1}),
    ("cafe", "Un cruasán y un té.", "Un cruasán y un té.", "Dos, por favor.", {"cruasan": 1, "te": 1}),
    ("cafe", "Un cruasán, por favor.", "Un cruasán. El café con leche cuesta 1,80 €.", "Dos, por favor.", {"cruasan": 1}),
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! Un cruasán.", "Dos minutos, por favor.", {"cruasan": 1}),
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! Un cruasán.", "Somos dos.", {"cruasan": 1}),
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! Un cruasán.", "No, dos.", {"cruasan": 2}),
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! Un cruasán.", "Perdón, dos.", {"cruasan": 2}),
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! Un cruasán.", "¿Dos?", {"cruasan": 1}),
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! Un cruasán.", "Quiero dos.", {"cruasan": 2}),
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! Un cruasán.", "Ponme dos.", {"cruasan": 2}),
    ("cafe", "A croissant, please.", "¡Un cruasán! ¿Algo más?", "Two, please.", {"cruasan": 2}),
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! ¿Todo bien?", "Dos, por favor.", {"cruasan": 2}),
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! Un cruasán.", "Dos cafés solos.", {"cruasan": 1, "cafe_solo": 2}),
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! Un cruasán.", "Veinte, por favor.", {"cruasan": 20}),
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! Un cruasán.", "Dos de esos.", {"cruasan": 2}),
    ("cafe", "Un cruasán, por favor.", "¡Perfecto! Un cruasán.", "A las dos.", {"cruasan": 1}),
    ("store", "おにぎりをください。", "はい、おにぎりを一つですね。", "二つお願いします。", {"onigiri": 2}),
    ("store", "おにぎりをください。", "はい、おにぎりを一つですね。ほかにございますか？", "二つください。", {"onigiri": 2}),
    ("store", "おにぎりをください。", "はい、おにぎりを一つですね。", "もう一つください。", {"onigiri": 2}),
    ("store", "おにぎりをください。", "はい、かしこまりました。", "あ、二つで。", {"onigiri": 2}),
    ("store", "おにぎりをください。", "はい、おにぎりを一つですね。", "すみません、三つでお願いします。", {"onigiri": 3}),
    ("store", "おにぎりとお茶をください。", "おにぎりとお茶ですね。", "二つお願いします。", {"onigiri": 1, "tea": 1}),
    ("store", "おにぎりをください。", "はい、おにぎりを一つですね。", "一つお願いします。", {"onigiri": 1}),
    ("store", "おにぎりをください。", "はい、おにぎりを一つですね。袋はご利用ですか？", "二つお願いします。", {"onigiri": 1}),
])
def test_a_number_right_after_one_thing_was_ordered_is_how_many_there_are_to_be(menu, first, reply, line, bill):
    assert dict(_ruling(menu, ((first, reply),), line).on_bill) == bill


def test_what_was_just_ordered_is_kept_with_the_conversation():
    state = _state("cafe", (("Un cruasán, por favor.", "¡Perfecto! Un cruasán. ¿Algo más?"),))
    assert state.latest == "cruasan" and LogicState.from_dict(state.to_dict()) == state
    for reply in ("¡Perfecto! Un cruasán. ¿Y para beber?", "Un cruasán. ¿Quieres un café solo?"):
        assert _state("cafe", (("Un cruasán, por favor.", reply),)).latest is None, reply
    assert _state("cafe", (("Un cruasán y un té.", "Un cruasán y un té."),)).latest is None


# The exchanges before, the line, what is then on the bill, and what is asked about.
@pytest.mark.parametrize("menu, before, line, bill, asked", [
    ("cafe", (("Hola, ¿qué me recomiendas?", "¡Un café con leche! ¿Y algo para comer? Tengo un cruasán que es muy rico."),), "Sí, por favor.", {"cruasan": 1}, ()),
    ("cafe", (("Un té.", "¡Un té! ¿Algo para comer? Tenemos tarta de queso recién hecha."),), "Sí.", {"te": 1, "tarta_de_queso": 1}, None),
    ("cafe", (("Un té.", "¡Un té! ¿Algo más? Hay cruasanes."),), "Sí, por favor.", {"te": 1}, ("cruasan",)),
    ("cafe", (("Un té.", "¡Un té! ¿Algo más? Tenemos cruasanes y napolitanas."),), "Sí, por favor.", {"te": 1}, None),
    ("cafe", (("Un té.", "¡Un té! ¿Algo más? No tenemos tarta hoy."),), "Vale.", {"te": 1}, ()),
    ("cafe", (("Un té.", "¡Un té! ¿Algo más? Tenemos tarta de queso, pero hoy no queda."),), "Sí.", {"te": 1}, None),
    ("cafe", (("Un té.", "Tengo un cruasán que es muy rico. ¿Todo bien?"),), "Sí, gracias.", {"te": 1}, ()),
    ("cafe", (("Un té.", "¡Un té! ¿Algo para comer? Tengo un cruasán muy rico."),), "No, gracias.", {"te": 1}, ()),
    ("cafe", (("Un té.", "¡Un té! ¿Algo para comer? Tengo un cruasán muy rico."),), "No, un cortado.", {"te": 1, "cortado": 1}, ()),
    ("cafe", (("Un té.", "¡Un té! ¿Algo para comer? Tengo un cruasán muy rico."),), "Vale, ponme dos.", {"te": 1, "cruasan": 2}, ()),
    ("cafe", (("Un té.", "¡Un té! ¿Algo para comer? Tengo un cruasán muy rico. ¿Es tu primera vez en Madrid?"),), "Sí.", {"te": 1}, ()),
    ("cafe", (("Un cruasán.", "¡Un cruasán! ¿Algo para beber? Hay té."),), "Sí, un café solo.", {"cruasan": 1, "cafe_solo": 1}, ()),
    ("cafe", (("Un té.", "¡Un té! ¿Quieres azúcar? Tengo un cruasán muy rico."),), "Sí.", {"te": 1}, ()),
    ("store", (("お茶をください。", "お茶ですね。お食事はいかがですか？おにぎりがございます。"),), "はい、お願いします。", {"tea": 1, "onigiri": 1}, None),
    ("store", (("お茶をください。", "お茶ですね。ほかにございますか？"),), "いいえ。", {"tea": 1}, ()),
    ("store", (("サンドイッチとお茶でいくらですか。", "サンドイッチは320円でございます。お茶は160円でございます。合わせて480円でございます。"),), "じゃあ、それをください。", {"sandwich": 1, "tea": 1}, ()),
    ("store", (("おにぎりはいくらですか。", "おにぎりは150円でございます。"),), "じゃあ、それをください。", {"onigiri": 1}, ()),
    ("store", (("おにぎりはいくらですか。", "おにぎりは150円でございます。"),), "じゃあ、三つください。", {"onigiri": 3}, ()),
    ("store", (("おにぎりを二つでいくらですか。", "300円でございます。"),), "それをください。", {"onigiri": 2}, ()),
    ("store", (("おにぎりはありますか。", "はい、ございます。150円です。"),), "お願いします。", {"onigiri": 1}, None),
    ("store", (("すみません、おすすめは何ですか。", "おすすめはおにぎりでございます。150円です。"), ("じゃあ、それをください。", "はい、おにぎりを一つお願いします。150円です。"), ("二つお願いします。", "はい、おにぎりを二つお願いします。"),), "お会計お願いします。", {"onigiri": 2}, ()),
])
def test_what_there_is_may_be_taken_where_something_more_was_asked_about(menu, before, line, bill, asked):
    ruling = _ruling(menu, before, line)
    assert dict(ruling.on_bill) == bill
    if asked is not None:
        assert tuple(item for item, _ in ruling.unclear) == asked


# The exchanges before, a line that asks a price and orders nothing, and what the ruling gives the price of.
@pytest.mark.parametrize("menu, before, line, items", [
    ("cafe", (("Una cerveza, por favor.", "Lo siento, no tenemos cerveza. ¿Quieres un café con leche o un té?"),), "¿Cuánto es?", ("cafe_con_leche", "te")),
    ("cafe", (("Una cerveza, por favor.", "Lo siento, no tenemos cerveza. ¿Quieres un café con leche o un té?"),), "¿Cuánto cuesta?", ("cafe_con_leche", "te")),
    ("cafe", (("Una cerveza, por favor.", "Lo siento, no tenemos cerveza. ¿Quieres un café con leche o un té?"),), "¿Y cuánto cuesta cada uno?", ("cafe_con_leche", "te")),
    ("cafe", (("Una cerveza, por favor.", "Lo siento, no tenemos cerveza. ¿Quieres un café con leche o un té?"),), "¿Cuánto cuesta el té?", ("te",)),
    ("cafe", (("Hola.", "¡Hola! ¿Te pongo un cruasán?"),), "¿Cuánto es?", ("cruasan",)),
    ("cafe", (("Hola.", "¡Hola! ¿Te pongo un cruasán?"),), "How much is it?", ("cruasan",)),
    ("cafe", (("Hola.", "¡Hola! ¿Qué te pongo?"),), "¿Cuánto es?", ()),
    ("cafe", (("Un té.", "¡Un té! ¿Te pongo un cruasán?"),), "¿Cuánto cuesta?", ("cruasan",)),
    ("cafe", (("Un té.", "¡Un té! Tenemos cruasanes y napolitanas."),), "¿Cuánto cuestan?", ("cruasan", "napolitana")),
    ("cafe", (), "¿Cuánto cuesta un café con leche?", ("cafe_con_leche",)),
    ("cafe", (), "¿Cuánto cuesta un café?", ("cafe_solo", "cortado", "cafe_con_leche")),
    ("cafe", (), "¿Qué precio tiene la tarta?", ("tarta_de_queso",)),
    ("cafe", (), "¿Cuánto cuestan dos cruasanes?", ()),
    ("cafe", (), "¿Cuánto cuesta una cerveza?", ()),
    ("cafe", (("Hola.", "¡Hola! ¿Te pongo un cruasán?"),), "¿Cuánto cuesta entrar en el Prado?", ()),
    ("cafe", (("Hola.", "¡Hola! ¿Te pongo un cruasán?"),), "¿Cuántos años llevas aquí?", ()),
    ("cafe", (("Un té.", "¡Un té! ¿Algo más?"),), "¿Cuánto es?", ()),
    ("cafe", (("Un té.", "¡Un té! ¿Algo más?"),), "¿Cuánto cuesta la magdalena?", ("magdalena",)),
    ("cafe", (), "Un té, ¿cuánto es?", ()),
    ("cafe", (("Hola.", "¡Hola! ¿Te pongo un cruasán?"),), "Sí. ¿Cuánto es?", ()),
    ("store", (("ビールをください。", "申し訳ございません。お茶はいかがですか？"),), "いくらですか。", ("tea",)),
    ("store", (), "おにぎりはいくらですか。", ("onigiri",)),
    ("store", (("ビールをください。", "申し訳ございません。お茶はいかがですか？"),), "すみません、それはおいくらですか？", ("tea",)),
])
def test_the_ruling_gives_the_price_of_what_is_asked_about(menu, before, line, items):
    logic = _logic(menu)
    ruling = _ruling(menu, before, line)
    said = next((each for each in ruling.lines if "asks for a price, and orders nothing" in each), "")
    assert tuple(item.id for item in logic.order.items if f"{item.label}, " in said) == items
    # The engine's own answer, for when the model gives none that can be shown.
    assert check_reply(logic, ruling, ruling.fallback, complete=True) is None
    for item in logic.order.items:
        if item.id in items:
            assert item.label in ruling.fallback.lower()


@pytest.mark.parametrize("reply, wrong", [
    # Recorded with the default model, asked "¿cuánto es?" after it had offered a coffee or a tea.
    ("¡Un café con leche por favor! ¿Y algo para comer?", True),
    ("¡Un café con leche! ¿Y para comer, te gustaría un cruasán? Es 1,80 €.", True),
    ("¡Ah, claro! Un café con leche cuesta 1,50 € y un té 1,60 €.", True),
    ("¡Ah, claro! Un café con leche es 1,80 € y un té es 1,60 €.", False),
    ("¡Un café con leche! Son 1,80 €. ¿Te lo pongo?", False),
    ("Café con leche, 1,80 €. Té, 1,60 €.", False),
])
def test_a_price_that_was_asked_for_is_no_order(reply, wrong):
    before = (("Una cerveza, por favor.", "Lo siento, no tenemos cerveza. ¿Quieres un café con leche o un té?"),)
    assert (check_reply(_logic("cafe"), _ruling("cafe", before, "¿Cuánto es?"), reply, complete=True) is not None) == wrong


@pytest.mark.parametrize("line, ordered", [
    ("La cuenta y un té.", {"te": 1}),
    ("La cuenta y un té, por favor.", {"te": 1}),
    ("Un té y la cuenta.", {"te": 1}),
    ("¿Me trae la cuenta y un té?", {"te": 1}),
    ("La cuenta y otro té.", {"te": 1}),
    ("La cuenta y dos cruasanes para llevar.", {"cruasan": 2}),
    ("La cuenta. Y un té para llevar.", {"te": 1}),
    ("Cóbrame, y ponme un té para llevar.", {"te": 1}),
    ("La carta y un té, por favor.", {"te": 1}),
    ("Pues la cuenta y un té.", {"te": 1}),
    ("The bill and a tea, please.", {"te": 1}),
    ("La cuenta y otra tostada.", {"tostada": 1}),
    ("La cuenta, por favor.", {}),
    ("La cuenta del té.", {}),
    ("La cuenta, y el té estaba muy rico.", {}),
    ("La cuenta y listo.", {}),
    ("Me cobras el té y el cruasán.", {}),
    ("La cuenta y el té, ¿cuánto es?", {}),
    ("¿La cuenta y un té, cuánto es?", {}),
    ("La cuenta y el té ya están.", {}),
    ("No, la cuenta y un té no.", {}),
    ("¿Me das la cuenta y te pago el té?", {}),
    ("La cuenta y me voy.", {}),
])
def test_an_order_may_come_with_the_bill(line, ordered):
    assert dict(_ruling("cafe", (), line).ordered) == ordered


@pytest.mark.parametrize("key, line, fine", [
    ("price", "Eso serían {total}.", True),
    ("price", "Eso serían {total}. ¿Te los pongo?", True),
    ("price", "Un cruasán cuesta {total}.", False),          # names one of the things it has to fit
    ("price", "Aquí tienes tu café. Son {total}.", False),   # nothing has been ordered
    ("price", "Son 3 € y {total}.", False),
    ("bill", "Son {total}.", True),
    ("bill", "He quitado el zumo. Son {total}.", False),
])
def test_the_scenarios_own_lines_for_a_sum_are_read_back(key, line, fine):
    raw = yaml.safe_load(_raw("cafe"))["logic"]
    raw["order"]["lines"][key] = [line]
    found = [problem for problem in lint_lines(parse_logic(raw)) if f"order.lines.{key}[0]" in problem]
    assert (found == []) == fine, found
