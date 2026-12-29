# SPDX-License-Identifier: Apache-2.0
"""What the character says something costs: the price of that thing, and the total of that bill.

Any price on the menu may be said, which is why a model that mixes two of them
up has to be caught by what it says them of. A line that says nothing plain is
let through: a price wrongly refused costs the player a good line.
"""
from __future__ import annotations

import functools
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import begin_turn, find_problem, finish_turn, initial_state, parse_logic, repair_reply
from convsim_core.scenario_logic.amounts import _euro_amounts, format_amount
from convsim_core.scenario_logic.bill_prices import mispriced
from convsim_core.scenario_logic.engine import P_BILL

_PACK = Path(__file__).parents[3] / "packs" / "official" / "language-cafe" / "scenarios"
_FILES = {"cafe": "spanish_coffee.yaml", "store": "japanese_convenience_store.yaml"}


#: A menu in English, with a word that two of its items share.
_DELI = {
    "summary": "The simulator keeps the bill.",
    "moves": [
        {"id": "ordered", "label": "Ordered", "detect": {"order": True}},
        {"id": "asked_bill", "label": "Asked for the bill", "detect": {"phrases": ["the check", "how much is it"]}},
    ],
    "order": {
        "unit": "usd",
        "bill_on": "asked_bill",
        "lines": {"bill": ["That's {total}."]},
        "items": [
            {"id": name.replace(" ", "_"), "label": name, "price": price, "phrases": [name, f"{name}s"], "counts_as": "ordered"}
            for name, price in (
                ("bagel", 2.5), ("tea", 2.0), ("orange juice", 3.5), ("black coffee", 2.25), ("latte", 4.0), ("coffee with milk", 3.0),
            )
        ],
    },
    "stages": [
        {
            "id": "counter", "label": "Counter", "instruction": "Serve.", "advance_on": ["asked_bill"], "needs": ["ordered"],
            "unmet": "Nothing has been ordered.", "unmet_line": "You haven't ordered yet.", "line": "Anything else?",
        },
        {
            "id": "pay", "label": "Paying", "instruction": "Give the bill.", "advance_on": ["any_reply"], "after_replies": 1,
            "ends": "success", "line": "Whenever you're ready.",
        },
    ],
    "success_requires": ["ordered"],
    "endings": {"success": {"label": "Done", "line": "Bye now!"}},
}


@functools.lru_cache(maxsize=None)
def _logic(menu: str):
    if menu == "deli":
        return parse_logic(_DELI)
    logic = parse_logic(yaml.safe_load((_PACK / _FILES[menu]).read_text(encoding="utf-8"))["logic"])
    assert logic.order is not None and logic.guard is not None
    return logic


def _wrong(menu, line, bill=(), **more):
    logic = _logic(menu)
    return mispriced(logic.order, line, logic.guard, dict(bill), **more)


# (the menu, the bill, whether the reply is to give its total, [(the reply, whether what it says is so)])
PRICES = [
    ("cafe", {}, False, [
        ("El cruasán cuesta 1,80 €.", True),
        ("Los cruasanes cuestan 1,80 € cada uno.", True),
        ("Los cruasanes son a 1,80 €.", True),
        ("Un cruasán son 1,80 €.", True),
        ("Dos cruasanes son 3,60 €.", True),
        ("Tres cruasanes, 5,40 €.", True),
        ("Son 1,80 € el cruasán.", True),
        ("Son 1,80 € por el cruasán.", True),
        ("Son 1,80 € cada cruasán.", True),
        ("¿El cruasán? 1,80 €.", True),
        ("¿El cruasán? Son 1,80 €.", True),
        ("¡Sí! Tenemos cruasanes. Cuestan 1,80 €.", True),
        ("Tenemos cruasanes recién hechos, a 1,80 €.", True),
        ("La tarta de queso, que está buenísima, cuesta 3,50 €.", True),
        ("El zumo de naranja natural cuesta 3,00 €.", True),
        ("El zumo cuesta 3 €.", True),
        ("El pincho de tortilla vale 3,00 €.", True),
        ("La tostada con tomate cuesta 2,50 €.", True),
        ("The croissant is €1.80.", True),
        ("A croissant costs 1,80 €.", True),
        ("It's 1,80 € for a croissant.", True),
        ("El café cuesta 1,40 €.", True),
        ("El café cuesta 1,80 €.", True),
        ("Un café solo son 1,40 €, un cortado 1,50 € y un café con leche 1,80 €.", True),
        ("El café va desde 1,40 € hasta 1,80 €.", True),
        ("Tengo una magdalena de 1,20 € y un cruasán de 1,80 €.", True),
        ("La tarta de queso son 3,50 € y la tostada 2,50 €.", True),
        ("¿Prefieres un cruasán (1,80 €) o una magdalena (1,20 €)?", True),
        ("Tenemos cruasanes a 1,80 €, magdalenas a 1,20 € y napolitanas a 2,00 €.", True),
        ("Tenemos cruasanes, magdalenas y napolitanas, desde 1,20 €.", True),
        ("El cruasán y el café con leche cuestan lo mismo: 1,80 €.", True),
        ("El cruasán cuesta 1,80 €, igual que el café con leche.", True),
        ("El té cuesta 1,60 €, menos que el cruasán, que son 1,80 €.", True),
        ("Por 1,80 € tienes un cruasán.", True),
        ("Por 1,80 € te pongo un cruasán, o por 1,20 € una magdalena.", True),
        ("El cruasán cuesta 1,60 €.", False),
        ("Los cruasanes cuestan 1,20 € cada uno.", False),
        ("Un té son 1,80 €.", False),
        ("El zumo cuesta 1,80 €.", False),
        ("¿El cruasán? Son 1,60 €.", False),
        ("¡Sí! Tenemos cruasanes. Cuestan 1,60 €.", False),
        ("La tarta de queso, que está buenísima, cuesta 2,50 €.", False),
        ("Son 1,60 € el cruasán.", False),
        ("Son 1,60 € por cada cruasán.", False),
        ("Tengo una magdalena de 1,80 € y un cruasán de 1,20 €.", False),
        ("Tenemos cruasanes a 1,20 €, magdalenas a 1,80 € y napolitanas a 2,00 €.", False),
        ("La tarta de queso son 2,50 € y la tostada 3,50 €.", False),
        ("El café cuesta 3,00 €.", False),
        ("The croissant is €1.60.", False),
        ("El total es 1,80 €.", False),
        ("Dos cruasanes son 1,80 €.", False),
        ("Dos cruasanes, a 1,80 € cada uno.", True),
        ("Dos cruasanes a 1,80 €.", True),
        ("Dos cruasanes son 1,80 € cada uno.", True),
        ("El precio del té es 1,60 €.", True),
        ("El precio del té es 1,40 €.", False),
        ("El precio de la tarta es de 3,50 €.", True),
        ("El precio de la tarta es de 2,50 €.", False),
        ("El precio de un cruasán es 1,60 €.", False),
        ("El té y el cruasán son 1,60 € y 1,80 €.", True),
        ("El té y el cruasán son 1,80 € y 1,60 €.", False),
        ("Dos cruasanes y un té: 1,80 € y 1,60 €.", True),
        ("Dos cruasanes y un té: 3,60 € y 1,60 €.", True),
        ("Un té, un cruasán y una magdalena: 1,60 €, 1,80 € y 1,20 €.", True),
        ("Un té, un cruasán y una magdalena: 1,60 €, 1,20 € y 1,80 €.", False),
    ]),
    ("cafe", {"cruasan": 1, "te": 1}, False, [
        ("¡Marchando un té! Son 1,60 €.", True),
        ("El té son 1,60 € y el cruasán 1,80 €.", True),
        ("Un té y un cruasán: 3,40 €.", True),
        ("¡Perfecto! Un té y un cruasán son 3,40 €.", True),
        ("De momento van 3,40 €.", True),
        ("Un té son 3,40 €.", False),
        ("¡Marchando un té y un cruasán! Son 3,40 €.", True),
        ("¡Marchando un té y un cruasán! Son 1,60 € y 1,80 €.", True),
        ("¡Marchando un té! Son 3,40 €.", True),
        ("¡Marchando un té! Son 1,80 €.", False),
        ("Con una magdalena, el total sería 1,20 € más.", True),
    ]),
    ("cafe", {"cruasan": 1, "te": 1}, True, [
        ("Son 3,40 €.", True),
        ("¡3,40 €! Gracias por venir.", True),
        ("El total es 3,40 €.", True),
        ("En total son 3,40 €.", True),
        ("Son 3,40 € en total.", True),
        ("Todo junto son 3,40 €.", True),
        ("El té son 1,60 €, el cruasán 1,80 €. Total: 3,40 €.", True),
        ("Son 1,60 € del té y 1,80 € del cruasán: 3,40 €.", True),
        ("Un té, 1,60 €. Un cruasán, 1,80 €. En total, 3,40 €.", True),
        ("La cuenta, por supuesto. Son 3,40 €.", True),
        ("Tu cuenta son 3,40 €, por favor.", True),
        ("El total de tu pedido es de 3,40 €.", True),
        ("That comes to 3,40 €.", True),
        ("Your total is 3,40 €.", True),
        ("El total es 1,60 €.", False),
        ("Son 1,60 €.", False),
        ("La cuenta es 1,80 €.", False),
        ("En total, 1,80 €.", False),
        ("Son 1,80 € en total.", False),
        ("Todo junto son 1,80 €.", False),
        ("Your total is 1,60 €.", False),
        ("¡1,60 €! Gracias por venir.", False),
        ("Muy bien. 1,60 €, por favor.", False),
        ("¿Te gustaría una magdalena? Son 1,20 €.", True),
        ("Son 3,40 €. ¿Te pongo una magdalena? Son 1,20 €.", True),
        ("¡Marchando! ¿Cuántas magdalenas? Son 3,40 €, por favor.", True),
        ("Serían 3,40 €, por favor.", True),
        ("Serían 1,60 €, por favor.", False),
        ("Vale, me debes 3,40 €.", True),
        ("Vale, me debes 1,80 €.", False),
        ("Sí, el total es 3,40 €.", True),
        ("Sí, el total es 1,60 €.", False),
        ("Muy bien, van a ser 3,40 €.", True),
        ("Muy bien, van a ser 1,60 €.", False),
        ("El total sería de 1,80 €.", False),
        ("Un té y un cruasán, eso son 3,40 €.", True),
        ("Un té y un cruasán, eso son 1,60 €.", False),
        ("Si quieres, te pongo una magdalena: son 1,20 €.", True),
        ("OK, that'll be 3,40 €.", True),
        ("OK, that'll be 1,60 €.", False),
    ]),
    ("cafe", {"cafe_con_leche": 2, "napolitana": 1}, True, [
        ("Tienes un total de 5,60 € por dos cafés con leche y una napolitana de chocolate.", True),
        ("Dos cafés con leche, 3,60 €, y una napolitana, 2,00 €: 5,60 €.", True),
        ("Los dos cafés con leche son 3,60 € y la napolitana 2,00 €. En total, 5,60 €.", True),
        ("Los cafés con leche son 1,80 € cada uno y la napolitana 2,00 €. En total, 5,60 €.", True),
        ("Son 5,60 €. ¿Te gustaría una magdalena por 1,20 €?", True),
        ("5,60 €, por favor. La próxima vez prueba el zumo, son 3,00 €.", True),
    ]),
    ("store", {}, False, [
        ("おにぎりは150円です。", True),
        ("おにぎりは一つ150円です。", True),
        ("おにぎり一つで150円でございます。", True),
        ("おにぎり二つで300円でございます。", True),
        ("150円のおにぎりはいかがですか。", True),
        ("おにぎりは一つ150円、お茶は160円でございます。", True),
        ("お弁当は550円、サンドイッチは320円です。", True),
        ("お茶のお値段は160円です。", True),
        ("おにぎりは160円です。", False),
        ("お茶は150円です。", False),
        ("おにぎり二つで150円でございます。", False),
        ("160円のおにぎりはいかがですか。", False),
        ("おにぎりは一つ160円、お茶は150円でございます。", False),
        ("おにぎりはいかがですか。150円です。", True),
        ("おにぎりはいかがですか。160円です。", False),
        ("おにぎり二つ、一つ150円です。", True),
        ("おにぎりは二つで300円です。", True),
        ("おにぎりは二つで150円です。", False),
    ]),
    ("store", {"onigiri": 2, "tea": 1}, False, [
        ("はい、お茶一本で160円でございます。", True),
        ("お茶一本で460円でございます。", False),
        ("はい、お茶ですね。160円でございます。", True),
        ("はい、お茶ですね。150円でございます。", False),
        ("はい、お茶ですね。460円でございます。", True),
        ("はい、お茶ですね。300円でございます。", False),
        ("はい、2つのおにぎりをご用意いたします。300円でございます。", True),
        ("おにぎり二つとお茶一本ですね。460円でございます。", True),
    ]),
    ("store", {"onigiri": 2, "tea": 1}, True, [
        ("合計460円でございます。", True),
        ("お会計は460円です。", True),
        ("おにぎり二つで300円、お茶が160円、合計460円です。", True),
        ("2つのおにぎりと1本のお茶で、460円でございます。", True),
        ("おにぎり二つとお茶一本で460円でございます。", True),
        ("おにぎりを二つ、お茶を一本で460円です。", True),
        ("おにぎりが二点、お茶が一点、合計で460円になります。", True),
        ("460円でございます。", True),
        ("全部で460円になります。", True),
        ("合計300円でございます。", False),
        ("合計は160円です。", False),
        ("お会計は300円です。", False),
        ("全部で300円になります。", False),
        ("300円でございます。", False),
        ("はい、300円です。", False),
        ("はい、460円になります。", True),
    ]),
    ("cafe", {"cruasan": 2}, False, [
        ("¡Marchando dos cruasanes! Son 3,60 €.", True),
        ("¡Marchando dos cruasanes! Son 1,80 € cada uno.", True),
        ("Dos cruasanes, 3,60 €.", True),
    ]),
    ("cafe", {"cruasan": 2, "te": 1}, False, [
        ("Dos cruasanes son 5,20 €.", False),
        ("Dos cruasanes y un té son 5,20 €.", True),
        ("Dos cruasanes y un té son 3,40 €.", False),
        ("Los cruasanes y el té son 5,20 €.", True),
    ]),
    ("cafe", {"cafe_con_leche": 1, "cafe_solo": 1}, False, [
        ("Los dos cafés son 3,20 €.", True),
        ("Los cafés son 3,20 €.", True),
        ("Los dos cafés son 1,80 €.", False),
        ("Los dos cafés son 5,00 €.", False),
    ]),
    ("cafe", {"cafe_con_leche": 2}, False, [
        ("Dos cafés son 3,60 €.", True),
    ]),
    ("cafe", {"cafe_con_leche": 1, "cafe_solo": 1, "cruasan": 1}, False, [
        ("Los dos cafés y el cruasán son 5,00 €.", True),
        ("Los dos cafés y el cruasán son 3,20 €.", False),
    ]),
    ("cafe", {"cafe_con_leche": 9, "cafe_solo": 9}, False, [
        ("Los cafés son 28,80 €.", True),
    ]),
]


# The same in English. (the bill, whether the reply is to give its total, [(the reply, whether what it says is so)])
IN_ENGLISH = [
    ({}, False, [
        ("The bagel is $2.50.", True),
        ("Bagels are $2.50 each.", True),
        ("A bagel's $2.50.", True),
        ("It's $2.50 for a bagel.", True),
        ("Our bagels run $2.50, and the tea is $2.00.", True),
        ("A bagel is $2.50 and a tea is $2.", True),
        ("Bagels at $2.50, tea at $2.00.", True),
        ("We have bagels ($2.50), tea ($2.00) and lattes ($4.00).", True),
        ("Bagels? They're $2.50.", True),
        ("Sure, we have bagels. They're $2.50 each.", True),
        ("Two bagels come to $5.00.", True),
        ("Two bagels at $2.50 each.", True),
        ("The black coffee is $2.25 and the coffee with milk is $3.00.", True),
        ("Coffee starts at $2.25.", True),
        ("Coffee is $3.00 with milk.", True),
        ("The tea is cheaper than the bagel, at $2.00.", True),
        ("The latte is $4.00, the most expensive thing we have after the orange juice.", True),
        ("The bagel is $2.50 more than nothing.", True),
        ("For $2.50 you get a bagel.", True),
        ("The bagel is $2.00.", False),
        ("Bagels are $4.00 each.", False),
        ("It's $2.00 for a bagel.", False),
        ("Bagels? They're $2.00.", False),
        ("A bagel is $2.00 and a tea is $2.50.", False),
        ("Two bagels are $2.50.", False),
        ("Bagels at $2.00, tea at $2.50.", False),
        ("The orange juice costs $2.50.", False),
        ("We have bagels ($2.00), tea ($2.50) and lattes ($4.00).", False),
    ]),
    ({"bagel": 2, "tea": 1}, True, [
        ("That's $7.00.", True),
        ("That'll be $7.00, please.", True),
        ("Your total is $7.00.", True),
        ("Two bagels and a tea, that's $7.00.", True),
        ("That comes to $7.00.", True),
        ("Two bagels are $5.00 and the tea is $2.00, so $7.00 in total.", True),
        ("It's $7.00 all together.", True),
        ("$7.00, please.", True),
        ("The bill comes to $7.00.", True),
        ("OK, that's $7. Would you like a latte for $4.00?", True),
        ("That's $5.00.", False),
        ("That'll be $5.00, please.", False),
        ("Your total is $2.50.", False),
        ("That comes to $5.00.", False),
        ("$5.00, please.", False),
        ("The bill comes to $5.00.", False),
        ("It's $5.00 all together.", False),
        ("Two bagels and a tea, that's $5.00.", False),
    ]),
]


@pytest.mark.parametrize("menu, bill, giving, line, right", [
    *((menu, bill, giving, line, right) for menu, bill, giving, rows in PRICES for line, right in rows),
    *(("deli", bill, giving, line, right) for bill, giving, rows in IN_ENGLISH for line, right in rows),
])
def test_a_price_is_the_price_of_what_it_is_said_of(menu, bill, giving, line, right):
    wrong = _wrong(menu, line, bill, giving=giving)
    assert (wrong is None) == right, wrong


def _ways(menu, item, count, price):
    """Ways to say that ``count`` of ``item`` are ``price``."""
    if menu == "store":
        if count == 1:
            return [f"{item.label}は{price}です。", f"{item.label}は一つ{price}でございます。", f"{price}の{item.label}はいかがですか。"]
        return [f"{item.label}{count}つで{price}でございます。", f"{count}つの{item.label}で、{price}です。"]
    if count == 1:
        return [
            f"El precio del {item.label} es {price}.", f"Tenemos {item.label} a {price}.", f"¿{item.label}? Son {price}.",
            f"Son {price} por {item.label}.",
        ]
    several = "tés" if item.id == "te" else item.label
    return [f"{count} {several} son {price}.", f"{count} {several}: {price}."]


@pytest.mark.parametrize("menu", sorted(_FILES))
def test_every_item_on_the_menu_is_held_to_its_own_price(menu):
    order = _logic(menu).order
    for item in order.items:
        for count in (1, 2, 3):
            right = format_amount(item.price * count, order.unit)
            for line in _ways(menu, item, count, right):
                assert _wrong(menu, line) is None, line
            for other in order.items:
                price = other.price
                if any(abs(price - item.price * many) < 0.005 for many in (1, count)):
                    continue
                for line in _ways(menu, item, count, format_amount(price, order.unit)):
                    assert _wrong(menu, line) is not None, line


@pytest.mark.parametrize("menu, ways", [
    ("cafe", ["El total es {}.", "En total son {}.", "Son {} en total.", "La cuenta son {}.", "Son {}, por favor.", "¡{}! Gracias."]),
    ("store", ["合計{}でございます。", "合計で{}になります。", "お会計は{}です。", "全部で{}です。", "はい、{}でございます。"]),
])
def test_a_total_is_the_total_of_the_bill(menu, ways):
    order = _logic(menu).order
    items = list(order.items)
    for index, first in enumerate(items):
        second = items[(index + 3) % len(items)]
        bill = {first.id: 2, second.id: 1}
        total = order.total(bill)
        for way in ways:
            right = way.format(format_amount(total, order.unit))
            assert _wrong(menu, right, bill, giving=True) is None, right
            for item in items:
                if abs(item.price - total) < 0.005:
                    continue
                line = way.format(format_amount(item.price, order.unit))
                assert _wrong(menu, line, bill, giving=True) is not None, line


def test_what_is_wrong_with_a_price_is_said_with_the_names_on_the_menu():
    bill = {"cruasan": 1, "te": 1}
    said = {line: _wrong("cafe", line, bill, giving=giving).text for line, giving in (
        ("El cruasán cuesta 1,60 €.", False), ("Dos cruasanes son 1,80 €.", False), ("El total es 1,60 €.", True),
        ("Un té son 3,40 €.", False),
    )}
    assert list(said.values()) == [
        "the reply says that cruasán is 1,60 €, and it is 1,80 €",
        "the reply says that cruasán is 1,80 €, and it is 1,80 € each",
        "the reply gives 1,60 € as the total, and the bill comes to 3,40 €",
        "the reply says that té is 3,40 €, and that is the whole bill, with cruasán",
    ]
    assert _wrong("cafe", "El total es 1,60 €.").text == (
        "the reply gives 1,60 € as the total, and nothing is on the bill yet"
    )


def test_a_price_the_scenario_states_beside_its_menu_is_no_mistake():
    assert _wrong("cafe", "Dos cruasanes son 3,00 €.") is not None
    assert _wrong("cafe", "Dos cruasanes son 3,00 €.", facts=[3.0]) is None


def _after(menu, *turns):
    """The state after ``turns`` ("player", "character"), each reply made to obey its ruling."""
    logic = _logic(menu)
    state = initial_state(logic)
    for number, (line, reply) in enumerate(turns, 1):
        ruling = begin_turn(logic, state, line, number)
        state = finish_turn(logic, state, ruling, repair_reply(logic, ruling, reply), []).state
    return logic, state, len(turns) + 1


#: Ways to give a price to somebody who has asked for it. ``w`` and ``c`` are the price as it is spoken.
_ANSWERS = {
    "cafe": [
        "Son {p}.",
        "Cuesta {p}.",
        "Cuestan {p}.",
        "Vale {p}.",
        "Es {p}.",
        "A {p}.",
        "{p}.",
        "Pues {p}.",
        "El precio es {p}.",
        "El precio es de {p}.",
        "Su precio es {p}.",
        "Su precio es de {p}.",
        "Precio: {p}.",
        "Hoy cuesta {p}.",
        "Aquí cuesta {p}.",
        "Lo tengo a {p}.",
        "Los tengo a {p}.",
        "La tenemos a {p}.",
        "Lo tenemos a {p}. ¿Te pongo uno?",
        "Tiene un precio de {p}.",
        "Está a {p}.",
        "Está a {p} hoy.",
        "Uno cuesta {p}.",
        "Cada uno cuesta {p}.",
        "Cada uno son {p}.",
        "Son {p} cada uno.",
        "Son {p} la unidad.",
        "Son solo {p}.",
        "Solo {p}.",
        "Te sale a {p}.",
        "Te sale por {p}.",
        "Claro, son {p}. ¿Te pongo uno?",
        "Sí, claro. Cuesta {p}. ¿Te apetece?",
        "¡Claro! {p}.",
        "¡Hola! Cuesta {p}.",
        "Buenos días. Son {p}.",
        "Cuesta {w}.",
        "Son {w}.",
        "{W}.",
        "{W}. ¿Te apetece?",
        "A {w}.",
        "Vale {w}.",
        "Vale {c}.",
        "El precio es {w}.",
        "Son {w} cada uno.",
        "It's {p}.",
        "That's {p}.",
        "They're {p} each.",
        "{L}: {p}.",
        "{D} cuesta {p}.",
        "{D} cuesta {w}.",
        "{D} cuesta {c}.",
        "{D}, {w}.",
        "{D} está a {p}.",
        "{D} son {w}.",
        "{D} vale {p}. ¿Te pongo uno?",
        "Te lo dejo en {p}.",
        "Pues mira, son {p}.",
        "Ahora mismo está a {p}.",
        "Eso son {p}.",
        "Eso es {p}.",
        "Este cuesta {p}.",
        "Son {p}, muy ricos.",
        "Mira, cuesta {p}.",
        "Buena elección. Cuesta {p}.",
        "Cuesta {p}, y está recién hecho.",
        "Está recién hecho y cuesta {p}.",
        "Recién hecho, {p}.",
    ],
    "store": [
        "{p}です。",
        "{p}でございます。",
        "{p}になります。",
        "一つ{p}です。",
        "お一つ{p}でございます。",
        "お値段は{p}です。",
        "税込{p}です。",
        "税込みで{p}です。",
        "こちらは{p}です。",
        "それは{p}です。",
        "{L}なら{p}です。",
        "{L}でしたら{p}です。",
        "{L}は{p}です。",
        "{L}は一つ{p}です。",
        "はい、{p}です。",
        "はい、一つ{p}になります。",
        "{L}は税込{p}でございます。",
        "そちらは{p}になります。",
        "一個{p}です。",
        "お値段は税込みで{p}です。",
        "こちらは一つ{p}になります。",
        "本日は{p}です。",
        "はい、{L}は{p}でございます。いかがですか？",
        "ただいま{p}です。",
        "お一つ{p}です。いかがですか？",
        "{p}ですよ。",
        "{p}ですね。",
        "一つ{p}となっております。",
        "{p}となります。",
        "{L}のお値段は{p}です。",
        "{L}、{p}です。",
    ],
}
_ASKS = {"cafe": "¿Cuánto cuesta el {}?", "store": "すみません、{}はおいくらですか？"}
_WORDS = {1: "uno", 2: "dos", 3: "tres"}
_TENS = {20: "veinte", 40: "cuarenta", 50: "cincuenta", 60: "sesenta", 80: "ochenta"}


def _spoken(price, joint):
    whole, cents = divmod(round(price * 100), 100)
    return _WORDS[whole] + (joint + _TENS[cents] if cents else " euros")


@pytest.mark.parametrize("menu, way", [(menu, way) for menu, ways in _ANSWERS.items() for way in ways])
def test_the_price_that_was_asked_for_is_the_one_that_is_given(menu, way):
    """"¿Cuánto cuesta el té?" "Son 1,80 €.": a price from the menu, and not that of the tea."""
    logic = _logic(menu)
    order = logic.order
    prices = sorted({item.price for item in order.items})
    for item in order.items[::4]:
        ruling = begin_turn(logic, initial_state(logic), _ASKS[menu].format(item.label), 1)
        assert not ruling.ordered
        for price in (item.price, *[other for other in prices if other != item.price][::3]):
            words = {"w": _spoken(price, " "), "c": _spoken(price, " con ")} if menu == "cafe" else {}
            reply = way.format(
                p=format_amount(price, order.unit), L=item.label.capitalize(), D=f"El {item.label}",
                W=words.get("w", "").capitalize(), **words,
            )
            problem = find_problem(logic, ruling, reply, complete=True)
            assert (problem is None) == (price == item.price), (reply, problem and problem.text)


@pytest.mark.parametrize("line, values", [
    ("El cruasán cuesta uno cincuenta.", [1.5]),
    ("El cruasán cuesta uno con setenta. ¿Te pongo uno?", [1.7]),
    ("Dos treinta. ¿Te apetece?", [2.3]),
    ("Son tres con sesenta, por favor.", [3.6]),
    ("Son 3 con 60.", [3.6]),
    ("A uno ochenta.", [1.8]),
    ("Vale uno cuarenta y cinco.", [1.45]),
    ("Son las dos treinta.", []),
    ("A la una treinta.", []),
    ("Te pongo dos, treinta segundos.", []),
    ("Son dos cafés.", []),
    ("Son veinte.", []),
    ("Son dos veinte.", [2.2]),
    ("Cuesta un euro ochenta.", [1.8]),
    ("Son dos cruasanes, uno ochenta cada uno.", [1.8]),
    ("Es uno de diez.", []),
    ("Tengo diez veinte.", [10.2]),
    ("¿Uno ochenta?", [1.8]),
    ("Pues uno ochenta.", [1.8]),
    ("El cruasán, uno ochenta.", [1.8]),
    ("Son cinco cuarenta, por favor.", [5.4]),
    ("Son 5 40.", []),
    ("El cruasán uno ochenta y el té uno sesenta.", [1.8, 1.6]),
    ("Uno ochenta el cruasán.", [1.8]),
    ("Uno ochenta por cada uno.", [1.8]),
    ("Uno cincuenta y cinco minutos.", []),
    ("Dos, treinta y tres.", []),
    ("Tres euros con sesenta.", [3.6]),
    ("Un café con leche y dos con diez.", [2.1]),
    ("Cerramos a las ocho treinta.", []),
    ("Tengo veinte, diez y cinco.", []),
    ("Son doce noventa en total.", [12.9]),
    ("Son veintiuno cuarenta.", [21.4]),
    ("Uno.", []),
    ("Dos cuarenta... ¡gracias!", [2.4]),
    ("Treinta y dos cincuenta.", [32.5]),
    ("Son treinta y dos cincuenta.", [32.5]),
])
def test_a_price_may_be_said_without_the_euros(line, values):
    assert [amount.value for amount in _euro_amounts(line)] == values


# A price with nothing said of what for: the bill's total, or the price of what was asked about. (the menu, the bill, the
# character's last line, the player's line, [(the reply, whether what it says is so)])
BARE = [
    ("cafe", {"cafe_con_leche": 1, "cruasan": 1}, "¡Marchando un café con leche y un cruasán! ¿Algo más?", "No, nada más, gracias.", [
        ("Muy bien. Son 3,60 €.", True),
        ("Muy bien. Son 3,00 €.", False),
        ("Muy bien. Son 1,80 €.", False),
        ("Muy bien. Son 1,60 €.", False),
        ("Perfecto, 3,00 €.", False),
        ("Perfecto, 3,60 €.", True),
        ("Me debes 1,80 €.", False),
        ("Muy bien. Serían 3,60 €.", True),
        ("Muy bien. Son tres euros con sesenta.", True),
        ("Muy bien. Son tres euros.", False),
    ]),
    ("cafe", {"cafe_con_leche": 1, "cruasan": 1}, "¡Marchando un café con leche y un cruasán! ¿Algo más?", "¿Tienen napolitanas?", [
        ("¡Claro! Son 2,00 €.", True),
        ("¡Claro! Son 1,80 €.", False),
        ("¡Claro! Cuestan 2,00 € cada una.", True),
        ("Sí, a 2,00 €. ¿Te pongo una?", True),
    ]),
    ("cafe", {"cafe_con_leche": 1, "cruasan": 1}, "¿Te apetece una napolitana?", "¿Cuánto cuesta?", [
        ("Son 2,00 €.", True),
        ("2,00 €. ¿Te la pongo?", True),
        ("Son 1,60 €.", False),
    ]),
    ("cafe", {"cafe_con_leche": 1, "cruasan": 1}, "¿Te apetece una napolitana?", "Sí, por favor.", [
        ("¡Marchando una napolitana! Son 2,00 €.", True),
        ("¡Marchando! Son 5,60 €.", True),
        ("¡Marchando! Son 3,60 €.", False),
    ]),
    ("cafe", {}, "¡Hola! ¿Qué te pongo?", "Hola. ¿Cuánto es?", [
        ("Son 1,80 €.", False),
        ("Todavía no has pedido nada. ¿Qué te pongo?", True),
        ("¿El qué? El café son 1,40 €.", True),
    ]),
    ("cafe", {}, "¡Hola! ¿Qué te pongo?", "¿Cuánto cuesta un cruasán?", [
        ("Son 1,80 €. ¿Te pongo uno?", True),
        ("1,80 €.", True),
        ("Son 1,60 €.", False),
    ]),
    ("cafe", {"cruasan": 2}, "¡Marchando! ¿Algo más?", "Aquí tiene diez euros.", [
        ("¡Diez euros! Muchas gracias.", True),
        ("Diez euros, perfecto.", True),
        ("Son diez euros.", False),
    ]),
    ("cafe", {"cruasan": 2}, "Son 3,60 €.", "¿Son cinco euros?", [
        ("No, son 3,60 €.", True),
        ("Sí, son cinco euros.", False),
    ]),
    ("cafe", {"cruasan": 1, "cafe_con_leche": 1}, "¡Marchando! ¿Algo más?", "La cuenta, por favor.", [
        ("Son 3,60 €.", True),
        ("Son 1,80 €.", False),
        ("El cruasán son 1,80 € y el café con leche 1,80 €. Son 3,60 € en total.", True),
    ]),
    ("cafe", {"cruasan": 1, "cafe_con_leche": 1}, "Son 3,60 €. ¿Algo más?", "¡Qué barato!", [
        ("¡Gracias! Son 3,60 €.", True),
        ("¡Gracias! Son 1,80 €.", False),
    ]),
    ("store", {"onigiri": 2, "tea": 1}, "ほかにはよろしいですか？", "はい、お願いします。", [
        ("460円でございます。", True),
        ("310円でございます。", False),
        ("ありがとうございます。310円になります。", False),
    ]),
    ("store", {"onigiri": 2, "tea": 1}, "460円でございます。", "はい、千円です。", [
        ("千円いただきます。", True),
        ("千円お預かりいたします。", True),
        ("千円ですね。お預かりします。", True),
        ("千円でございます。", False),
    ]),
    ("store", {"onigiri": 2, "tea": 1}, "ほかにはよろしいですか？", "サンドイッチはいくらですか。", [
        ("320円でございます。", True),
        ("150円でございます。", False),
    ]),
    ("store", {}, "いらっしゃいませ！", "いくらですか。", [
        ("150円でございます。", False),
    ]),
    ("store", {}, "おにぎりはこちらです。", "いくらですか。", [
        ("150円でございます。", True),
        ("310円でございます。", False),
    ]),
]


@pytest.mark.parametrize("menu, bill, before, line, reply, right", [
    (menu, bill, before, line, reply, right) for menu, bill, before, line, rows in BARE for reply, right in rows
])
def test_a_bare_price_is_the_total_or_the_price_of_what_the_talk_is_of(menu, bill, before, line, reply, right):
    logic = _logic(menu)
    state = initial_state(logic)
    state.tab = dict(bill)
    state = finish_turn(logic, state, begin_turn(logic, state, "...", 1), before).state
    assert (find_problem(logic, begin_turn(logic, state, line, 2), reply) is None) == right


def test_a_count_and_a_total_have_to_go_together():
    """"Tres cafés, 5,40 €." with two of them on the bill, and the right total: the count is what is wrong."""
    bill = {"cafe_con_leche": 2, "cruasan": 1}
    wrong = _wrong("cafe", "Tres cafés con leche y un cruasán, 5,40 €.", bill)
    assert wrong is not None and "3 × café con leche" in wrong.text
    assert _wrong("cafe", "Dos cafés con leche y un cruasán, 5,40 €.", bill) is None
    assert _wrong("store", "おにぎり三つとお茶一つで、460円でございます。", {"onigiri": 2, "tea": 1}) is not None
    assert _wrong("store", "おにぎり二つとお茶一つで、460円でございます。", {"onigiri": 2, "tea": 1}) is None


# "320円＋160円" is one price for each of the things before it, in their order.
@pytest.mark.parametrize("menu, line, bill, right", [
    ("store", "サンドイッチ一つとお茶一つは、320円 plus 160円でございます。合計480円です。", {"sandwich": 1, "tea": 1}, True),
    ("store", "サンドイッチ一つとお茶一つは、160円 plus 320円でございます。", {"sandwich": 1, "tea": 1}, False),
    ("store", "サンドイッチとお茶は320円＋160円でございます。合計480円です。", {"sandwich": 1, "tea": 1}, True),
    ("store", "サンドイッチとお茶は320円+160円で、合計480円でございます。", {"sandwich": 1, "tea": 1}, True),
    ("store", "サンドイッチとお茶は160円＋320円でございます。", {"sandwich": 1, "tea": 1}, False),
    ("store", "サンドイッチとお茶は320円と160円でございます。", {}, True),
    ("store", "サンドイッチとお茶は320円でございます。", {}, False),
    ("store", "サンドイッチとお茶で480円でございます。", {"sandwich": 1, "tea": 1}, True),
    ("store", "おにぎり、お茶、コーヒーは150円、160円、180円です。", {}, True),
    ("store", "おにぎり、お茶、コーヒーは150円、160円、190円です。", {}, False),
    ("store", "おにぎりは150円、お茶は160円です。", {}, True),
    ("store", "おにぎりは150円＋お茶は170円です。", {}, False),
    ("cafe", "El té y el cruasán son 1,60 € y 1,80 €.", {}, True),
    ("cafe", "El té y el cruasán son 1,60 € + 1,80 €, 3,40 € en total.", {"te": 1, "cruasan": 1}, True),
    ("cafe", "El té y el cruasán son 1,80 € + 1,60 €.", {"te": 1, "cruasan": 1}, False),
    ("cafe", "Un té (1,60 €) + un cruasán (1,80 €) = 3,40 €.", {"te": 1, "cruasan": 1}, True),
])
def test_prices_added_up_are_one_for_each_thing(menu, line, bill, right):
    assert (_wrong(menu, line, bill) is None) == right


def test_letters_that_stand_for_a_price_while_a_line_is_read_are_no_price():
    assert _wrong("cafe", "Son qzpa euros. qzpz el cruasán qzpb.") is None


def test_a_reply_with_the_price_of_something_else_is_refused_and_put_right():
    logic, state, turn = _after("cafe")
    ruling = begin_turn(logic, state, "¿Tenéis cruasanes?", turn)
    problem = find_problem(logic, ruling, "¡Sí! El cruasán cuesta 1,60 €.")
    assert problem is not None and problem.code == P_BILL
    assert find_problem(logic, ruling, "¡Sí! El cruasán cuesta 1,80 €.") is None
    assert "1,60" not in repair_reply(logic, ruling, "¡Sí! El cruasán cuesta 1,60 €. ¿Te pongo uno?")


def test_the_total_that_reaches_the_player_is_the_only_one_in_the_reply():
    logic, state, turn = _after(
        "cafe", ("Un cruasán, por favor.", "¡Marchando un cruasán!"), ("Y un té.", "¡Marchando un té!"),
    )
    ruling = begin_turn(logic, state, "¿Cuánto es?", turn)
    said = repair_reply(logic, ruling, "¡Perfecto! El total es 1,60 €. ¡Gracias por tu compra!")
    assert "3,40 €" in said and "1,60" not in said
