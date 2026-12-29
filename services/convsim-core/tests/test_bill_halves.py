# SPDX-License-Identifier: Apache-2.0
"""An item asked for by the second half of its name: "la de queso", "una de tortilla", 「ホットで」.

"¿Tienes tarta de manzana?" "Solo tenemos tarta de queso." "Vale, la de queso.":
said like that it is the cheesecake. Of something the menu does not have
("un bocadillo de jamón y uno de queso") it is no item at all.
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


#: What was said before, and what the bill is after each of these lines.
_HALVES = [
    ("cafe", [("¿Tienes tarta de manzana?", "Lo siento, no tenemos tarta de manzana. ¿Qué otra cosa te gustaría probar?")], [
        ("Pues la de queso, por favor.", {"tarta_de_queso": 1}),
        ("La de queso, entonces.", {"tarta_de_queso": 1}),
        ("Pues una de queso.", {"tarta_de_queso": 1}),
        ("Entonces de queso.", {"tarta_de_queso": 1}),
        ("Vale, la de queso.", {"tarta_de_queso": 1}),
        ("Bueno, pues de queso, por favor.", {"tarta_de_queso": 1}),
        ("¿Y de queso?", {}),
        ("¿Y la de queso cuánto cuesta?", {}),
        ("La de queso no me gusta.", {}),
        ("Ponme la de queso.", {"tarta_de_queso": 1}),
        ("¿Me pones la de queso?", {"tarta_de_queso": 1}),
        ("Quiero la de queso y un té.", {"tarta_de_queso": 1, "te": 1}),
        ("Dos de queso, entonces.", {"tarta_de_queso": 2}),
    ]),
    ("cafe", [("¿Tienes tarta de manzana?", "No, solo tenemos tarta de queso. ¿Te apetece?")], [
        ("Sí, la de queso.", {"tarta_de_queso": 1}),
        ("Vale, una de queso.", {"tarta_de_queso": 1}),
        ("Pues sí.", {"tarta_de_queso": 1}),
    ]),
    ("cafe", [("¿Tienes zumo de piña?", "Lo siento, no tenemos zumo de piña.")], [
        ("Pues el de naranja.", {"zumo": 1}),
        ("Entonces uno de naranja, por favor.", {"zumo": 1}),
        ("¿Y de naranja?", {}),
        ("De naranja, entonces.", {"zumo": 1}),
        ("Pues de naranja.", {"zumo": 1}),
    ]),
    ("cafe", [("Hola.", "¡Hola! ¿Qué te pongo?")], [
        ("Una de tortilla, por favor.", {"pincho_de_tortilla": 1}),
        ("Un café solo y una de tortilla.", {"cafe_solo": 1, "pincho_de_tortilla": 1}),
        ("La de chocolate, por favor.", {"napolitana": 1}),
        ("Una de chocolate.", {"napolitana": 1}),
        ("Uno de naranja.", {"zumo": 1}),
        ("Una de queso, por favor.", {"tarta_de_queso": 1}),
        ("Una con tomate, por favor.", {"tostada": 1}),
        ("Ponme uno de naranja y una de queso.", {"zumo": 1, "tarta_de_queso": 1}),
        ("Una de jamón, por favor.", {}),
        ("Una de calamares.", {}),
        ("Un trozo de tarta de queso.", {"tarta_de_queso": 1}),
        ("Un bocadillo de tortilla.", {}),
        ("Un bocadillo de queso.", {}),
        ("Un helado de chocolate.", {}),
        ("Un poco de queso.", {}),
        ("Es de queso, ¿no?", {}),
        ("¿La tarta es de queso?", {}),
        ("Un zumo de tomate.", {}),
        ("Una sopa de tomate.", {}),
        ("Un bocadillo de jamón y uno de queso.", {}),
        ("Un bocadillo de tortilla y otro de queso, por favor.", {}),
        ("Un cruasán de jamón y otro de queso.", {"cruasan": 1}),
        ("Un helado de vainilla y uno de chocolate.", {}),
        ("Una sopa de verduras y una de tomate.", {}),
        ("Una ensalada con atún y una con tomate.", {}),
        ("Dos bocadillos, uno de queso y uno de tortilla.", {}),
        ("Un batido de fresa y otro de chocolate.", {}),
        ("¿Tienes bocadillos? Uno de queso, por favor.", {}),
        ("Quiero un helado, uno de chocolate.", {}),
        ("Una pizza, la de queso.", {}),
        ("Un yogur. El de chocolate, por favor.", {}),
        ("Un café con leche y una de queso.", {"cafe_con_leche": 1, "tarta_de_queso": 1}),
        ("Un zumo y una de tortilla.", {"zumo": 1, "pincho_de_tortilla": 1}),
        ("Un té y una de chocolate, por favor.", {"te": 1, "napolitana": 1}),
        ("Una tostada y una de queso.", {"tostada": 1, "tarta_de_queso": 1}),
        ("Un cortado, una de chocolate y una de queso.", {"cortado": 1, "napolitana": 1, "tarta_de_queso": 1}),
        ("Una napolitana de chocolate y una de queso.", {"napolitana": 1, "tarta_de_queso": 1}),
        ("Un cruasán y una de chocolate.", {"cruasan": 1, "napolitana": 1}),
        ("Una de tortilla y una de queso.", {"pincho_de_tortilla": 1, "tarta_de_queso": 1}),
        ("Una tostada con tomate y una de tortilla.", {"tostada": 1, "pincho_de_tortilla": 1}),
        ("Una tarta de manzana y una de queso.", {"tarta_de_queso": 1}),
        ("Un zumo de piña y uno de naranja.", {"zumo": 1}),
        ("Una napolitana de crema y una de chocolate.", {"napolitana": 1}),
        ("Una tostada con jamón y una con tomate.", {"tostada": 1}),
        ("Dos zumos, uno de naranja y uno de piña.", {"zumo": 1}),
        ("Dos tartas, una de queso y una de manzana.", {"tarta_de_queso": 1}),
        ("Dos napolitanas, las dos de chocolate.", {"napolitana": 2}),
        ("Una tarta, la de queso.", {"tarta_de_queso": 1}),
        ("Un zumo, de naranja.", {"zumo": 1}),
        ("Quiero una tostada, una con tomate.", {"tostada": 1}),
        ("Dos zumos, los dos de naranja.", {"zumo": 2}),
        ("Una tarta. La de queso, por favor.", {"tarta_de_queso": 1}),
        ("Una napolitana. Una de chocolate.", {"napolitana": 1}),
        ("Quiero tarta. Una de queso.", {"tarta_de_queso": 1}),
        ("Dos: una de chocolate y una de queso.", {"napolitana": 1, "tarta_de_queso": 1}),
        ("Un pincho, el de tortilla.", {"pincho_de_tortilla": 1}),
        ("La de queso está muy rica, ¿no?", {}),
        ("¿Cuál es mejor, la de queso o la de chocolate?", {}),
        ("Me encanta la de queso.", {}),
        ("No me gusta la de queso.", {}),
        ("Ayer tomé una de queso buenísima.", {}),
        ("¿Queda alguna de queso?", {}),
        ("¿La de chocolate lleva leche?", {}),
        ("¿Cuánto cuesta la de queso?", {}),
        ("¿Tienes una de queso?", {}),
        ("Soy alérgico a la de queso.", {}),
        ("¿Cómo se dice una de queso en inglés?", {}),
        ("Una de las dos.", {}),
        ("Uno de esos.", {}),
        ("Una cucharada de azúcar.", {}),
        ("Una de azúcar.", {}),
    ]),
    ("cafe", [("¿Qué bollería tienes?", "Tenemos cruasanes, napolitanas y magdalenas.")], [
        ("Pues una de chocolate.", {"napolitana": 1}),
    ]),
    ("cafe", [("¿Tienes napolitanas de crema?", "No, solo de chocolate.")], [
        ("Pues de chocolate.", {"napolitana": 1}),
        ("Vale, de chocolate entonces.", {"napolitana": 1}),
    ]),
    ("cafe", [("¿Tienes tostadas con jamón?", "No, lo siento. Las tenemos con tomate.")], [
        ("Pues con tomate.", {"tostada": 1}),
        ("Vale, con tomate.", {"tostada": 1}),
    ]),
    ("cafe", [("¿Tienes tostadas con jamón?", "No, lo siento.")], [
        ("Entonces con tomate, por favor.", {"tostada": 1}),
    ]),
    ("cafe", [("Una tostada, por favor.", "¡Una tostada con tomate! ¿Algo más?")], [
        ("Un vaso de agua.", {"tostada": 1}),
    ]),
    ("cafe", [("Una tarta de queso.", "¡Una tarta de queso! ¿Algo más?")], [
        ("La de queso es para mí.", {"tarta_de_queso": 1}),
        ("Otra de queso.", {"tarta_de_queso": 2}),
        ("No, solo la de queso.", {"tarta_de_queso": 1}),
        ("Quita la de queso.", {}),
        ("Y una de chocolate.", {"tarta_de_queso": 1, "napolitana": 1}),
        ("Sin la de queso, por favor.", {}),
        ("¿De qué es?", {"tarta_de_queso": 1}),
    ]),
    ("cafe", [("Una napolitana y una tarta.", "¡Una napolitana de chocolate y una tarta de queso! ¿Algo más?")], [
        ("La de chocolate no, gracias.", {"tarta_de_queso": 1}),
        ("Mejor dos de queso.", {"napolitana": 1, "tarta_de_queso": 2}),
        ("La de queso para llevar.", {"napolitana": 1, "tarta_de_queso": 1}),
    ]),
    ("cafe", [("¿Qué tienes de comer?", "Tenemos tarta de queso y napolitanas de chocolate.")], [
        ("La de queso.", {"tarta_de_queso": 1}),
    ]),
    ("cafe", [("¿Qué tienes de comer?", "¿Prefieres tarta de queso o napolitana de chocolate?")], [
        ("La de chocolate.", {"napolitana": 1}),
        ("De queso.", {"tarta_de_queso": 1}),
    ]),
    ("cafe", [("Una tostada.", "¿Con tomate o con mantequilla?")], [
        ("Con tomate.", {"tostada": 1}),
    ]),
    ("cafe", [("Una tostada.", "¿La quieres con tomate?")], [
        ("Sí, con tomate.", {"tostada": 1}),
    ]),
    ("cafe", [("Una tostada.", "¿Con tomate?")], [
        ("Una con tomate, sí.", {"tostada": 1}),
    ]),
    ("cafe", [("¿Qué zumos tienes?", "Solo de naranja.")], [
        ("Vale, uno de naranja.", {"zumo": 1}),
    ]),
    ("cafe", [("¿Qué zumos tienes?", "Solo de naranja. ¿Te pongo uno?")], [
        ("Sí, de naranja.", {"zumo": 1}),
        ("Sí, por favor.", {"zumo": 1}),
    ]),
    ("cafe", [("¿Tienes bocadillos?", "Lo siento, no tenemos bocadillos. ¿Quieres otra cosa?")], [
        ("Uno de queso, por favor.", {}),
        ("Pues una de queso.", {"tarta_de_queso": 1}),
        ("Entonces una de tortilla.", {"pincho_de_tortilla": 1}),
        ("Pues un pincho de tortilla.", {"pincho_de_tortilla": 1}),
    ]),
    ("cafe", [("¿Tienes bocadillos?", "No, pero tenemos pincho de tortilla.")], [
        ("Vale, uno de tortilla.", {"pincho_de_tortilla": 1}),
    ]),
    ("cafe", [("¿Tienes helado?", "No, no tenemos helados.")], [
        ("Pues una de chocolate.", {"napolitana": 1}),
    ]),
    ("cafe", [("¿Tienes helado?", "No, lo siento.")], [
        ("¿Uno de chocolate no tienes?", {}),
    ]),
    ("cafe", [("¿Qué tienes de bollería?", "¿Te pongo un cruasán?")], [
        ("No, una de chocolate.", {"napolitana": 1}),
        ("Mejor una de queso.", {"tarta_de_queso": 1}),
    ]),
    ("cafe", [("Un té, por favor.", "¡Un té! ¿Algo de comer?")], [
        ("Una de tortilla.", {"te": 1, "pincho_de_tortilla": 1}),
        ("Sí, una de queso.", {"te": 1, "tarta_de_queso": 1}),
        ("Algo de chocolate.", {"te": 1}),
    ]),
    ("cafe", [("Un té, por favor.", "¡Un té! ¿Algo de comer? ¿Una tostada?")], [
        ("Sí, con tomate.", {"te": 1, "tostada": 1}),
        ("Con tomate, por favor.", {"te": 1, "tostada": 1}),
        ("Sí, una con tomate.", {"te": 1, "tostada": 1}),
    ]),
    ("cafe", [("¿Qué me recomiendas?", "La de queso está buenísima.")], [
        ("Vale, ponme una.", {"tarta_de_queso": 1}),
    ]),
    ("cafe", [("¿Qué me recomiendas?", "La de queso está buenísima. ¿Te pongo una?")], [
        ("Sí.", {"tarta_de_queso": 1}),
    ]),
    ("cafe", [("¿Qué me recomiendas?", "¿Te pongo una de tortilla?")], [
        ("Sí, por favor.", {"pincho_de_tortilla": 1}),
    ]),
    ("cafe", [("¿Tienes tarta de manzana?", "No, solo de queso. ¿Te pongo una?")], [
        ("Sí, por favor.", {"tarta_de_queso": 1}),
    ]),
    ("cafe", [("¿Tienes tarta de manzana?", "Solo tenemos la de queso. ¿Te la pongo?")], [
        ("Sí, por favor.", {"tarta_de_queso": 1}),
    ]),
    ("cafe", [("¿Tienes zumo de piña?", "Solo de naranja, lo siento. ¿Quieres uno?")], [
        ("Vale.", {"zumo": 1}),
    ]),
    ("cafe", [("Una tarta de queso.", "¿La de queso?")], [
        ("Sí.", {"tarta_de_queso": 1}),
    ]),
    ("cafe", [("Una tarta de queso.", "¿Una de queso?")], [
        ("Sí, de queso.", {"tarta_de_queso": 1}),
    ]),
    ("cafe", [("Una tarta de queso.", "¡Marchando la de queso! ¿Algo más?")], [
        ("No, gracias.", {"tarta_de_queso": 1}),
    ]),
    ("cafe", [("Una tarta de queso y un té.", "¿La de queso para ti?")], [
        ("Sí.", {"tarta_de_queso": 1, "te": 1}),
    ]),
    ("cafe", [("Una napolitana.", "¡Una de chocolate! ¿Algo más?")], [
        ("Otra, por favor.", {"napolitana": 2}),
        ("De chocolate, sí.", {"napolitana": 1}),
    ]),
    ("store", [("アイスコーヒーはありますか。", "申し訳ありませんが、アイスコーヒーはご用意しておりません。他に何が必要ですか？")], [
        ("じゃあ、ホットで。", {"coffee": 1}),
        ("ホットでいいです。", {"coffee": 1}),
        ("じゃあ、ホットを一つください。", {"coffee": 1}),
        ("ホットはありますか。", {}),
        ("ホットにします。", {"coffee": 1}),
    ]),
    ("store", [("こんにちは。", "いらっしゃいませ。")], [
        ("ホット一つください。", {"coffee": 1}),
        ("ホットを二つお願いします。", {"coffee": 2}),
        ("お茶をホットでください。", {"tea": 1}),
        ("ホットのお茶をください。", {"tea": 1}),
        ("ホットサンドをください。", {"sandwich": 1}),
    ]),
    ("store", [("コーヒーをください。", "ホットコーヒーですね。")], [
        ("はい、ホットで。", {"coffee": 1}),
    ]),
    ("store", [("コーヒーをください。", "かしこまりました。")], [
        ("ホットでお願いします。", {"coffee": 1}),
    ]),
    ("store", [("お茶をください。", "かしこまりました。")], [
        ("ホットでお願いします。", {"tea": 1}),
    ]),
    ("store", [("お弁当をください。", "温めますか。")], [
        ("はい、ホットで。", {"bento": 1}),
    ]),
    ("store", [("ホットコーヒーはいくらですか。", "180円でございます。")], [
        ("じゃあ、ホットをください。", {"coffee": 1}),
    ]),
]


@pytest.mark.parametrize("menu, before, line, bill", _cases(_HALVES))
def test_an_item_is_heard_by_the_second_half_of_its_name(menu, before, line, bill):
    state, _, _ = _play(menu, before, line)
    assert state.tab == bill
