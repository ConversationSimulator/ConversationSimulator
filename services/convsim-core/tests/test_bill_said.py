# SPDX-License-Identifier: Apache-2.0
"""What the character says of the bill: claims that are so, claims that are not, and lines that claim nothing.

A model that says "¡Marchando un cruasán!" about something that never went on
the bill leaves the player with a total they do not believe. One that only
offers it, recommends it or gives its price has said nothing wrong, and a reply
must not be taken away from it for that.
"""
from __future__ import annotations

import functools
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import begin_turn, find_problem, finish_turn, initial_state, parse_logic
from convsim_core.scenario_logic.bill_said import misstated
from convsim_core.scenario_logic.model import Order, OrderItem

_PACK = Path(__file__).parents[3] / "packs" / "official" / "language-cafe" / "scenarios"
_FILES = {"cafe": "spanish_coffee.yaml", "store": "japanese_convenience_store.yaml"}
_DELI = Order("usd", tuple(OrderItem(name.replace(" ", "_"), name, 2.0, (name,)) for name in ("bagel", "tea", "orange juice")))


@functools.lru_cache(maxsize=None)
def _logic(menu: str):
    return parse_logic(yaml.safe_load((_PACK / _FILES[menu]).read_text(encoding="utf-8"))["logic"])


def _order(menu: str) -> Order:
    if menu == "deli":
        return _DELI
    order = _logic(menu).order
    assert order is not None
    return order


# (the menu, the bill with the player's line taken in, what the line took some of off, what is still to be asked
# about, [(the reply, "" or what it says that is not so)])
SAID = [
    ("cafe", {"cafe_con_leche": 1}, (), (), [
        ("¡Marchando un café con leche!", ""),
        ("¡Marchando el café!", ""),
        ("¡Un café con leche marchando!", ""),
        ("¡Marchando un cruasán!", "serves cruasan"),
        ("¡Marchando un café con leche y un cruasán!", "serves cruasan"),
        ("¡Un café con leche y un cruasán, marchando!", "serves cruasan"),
        ("¡Marchando un café solo!", "serves cafe_solo"),
        ("¡Marchando un té!", "serves te"),
        ("Aquí tienes tu cruasán.", "serves cruasan"),
        ("Aquí tiene, un cruasán.", "serves cruasan"),
        ("Enseguida te traigo el cruasán.", "serves cruasan"),
        ("Ahora mismo te pongo un zumo.", "serves zumo"),
        ("¡Claro! Ahora te sirvo el zumo de naranja.", "serves zumo"),
        ("Te pongo un cruasán también.", "serves cruasan"),
        ("Perfecto, te apunto un cruasán.", "serves cruasan"),
        ("Un cruasán, apuntado.", "serves cruasan"),
        ("Apuntado, un cruasán.", "serves cruasan"),
        ("He añadido un cruasán a tu pedido.", "serves cruasan"),
        ("Vale, he puesto un cruasán.", "serves cruasan"),
        ("¡Perfecto! Un cruasán, entonces.", "serves cruasan"),
        ("Entonces, un café con leche y un cruasán.", "serves cruasan"),
        ("Entonces un té y un café con leche. ¿Algo más?", "serves te"),
        ("¡Marchando un café con leche! Te traigo también un cruasán.", "serves cruasan"),
        ("¿Te pongo un cruasán también?", ""),
        ("¿Un cruasán, entonces?", ""),
        ("¿Entonces, un cruasán?", ""),
        ("Entonces, ¿un cruasán?", ""),
        ("Si quieres, te pongo un cruasán.", ""),
        ("Te pongo un cruasán si te apetece.", ""),
        ("Cuando quieras te traigo un cruasán.", ""),
        ("No te pongo el cruasán, entonces.", ""),
        ("Todavía no he añadido el cruasán.", ""),
        ("Tengo cruasanes recién hechos.", ""),
        ("Tenemos cruasanes, 1,80 € cada uno.", ""),
        ("Te recomiendo el cruasán, es delicioso.", ""),
        ("El cruasán son 1,80 €.", ""),
        ("¡Un cruasán! Está recién hecho.", ""),
        ("¡Un cruasán, por ejemplo!", ""),
        ("Un té, un zumo, lo que quieras.", ""),
        ("¡Marchando! ¿Un cruasán?", ""),
        ("¡Marchando! Tenemos también cruasanes.", ""),
        ("Gracias por venir a Café Sol. ¡Hasta luego!", ""),
        ("Aquí tienes la carta: cruasán 1,80 €, napolitana 2,00 €.", ""),
        ("Aquí tienes: un cruasán son 1,80 € y una magdalena, 1,20 €.", ""),
        ("Aquí tienes tu café con leche. El cruasán sale en un minuto, si lo quieres.", ""),
        ("Entonces te gusta el cruasán.", ""),
        ("Son 1,80 €, por favor.", ""),
    ]),
    ("cafe", {}, (), (), [
        ("¡Marchando un cruasán!", "serves cruasan"),
        ("¡Marchando un café!", "serves cafe"),
        ("Aquí tienes tu té.", "serves te"),
        ("¡Marchando!", ""),
        ("Buenos días. ¿Qué te pongo?", ""),
        ("Aquí tienes la carta.", ""),
        ("Solo el té, entonces.", "serves te"),
        ("¿Solo el té, entonces?", ""),
    ]),
    ("cafe", {"cafe_con_leche": 1, "cruasan": 2}, ("cruasan",), (), [
        ("¡Marchando un café con leche y dos cruasanes!", ""),
        ("¡Claro! Sin el cruasán, entonces.", ""),
        ("He quitado un cruasán.", ""),
        ("Un cruasán menos. ¿Algo más?", ""),
    ]),
    ("cafe", {"cafe_con_leche": 1, "napolitana": 1}, (), (), [
        ("Entonces solo un café con leche y una napolitana de chocolate, ¿vale?", ""),
        ("Solo el café con leche y la napolitana, entonces.", ""),
        ("Entonces solo tienes el café con leche y la napolitana de chocolate.", ""),
        ("Tienes la napolitana y el café con leche.", ""),
        ("Solo tenemos napolitanas.", ""),
        ("Solo quedan napolitanas.", ""),
        ("Solo la napolitana lleva chocolate.", ""),
        ("Solo tienes que pagar.", ""),
        ("Solo tienes la napolitana para comer. ¿Quieres algo más?", ""),
        ("¿Solo la napolitana?", ""),
        ("¿Solo tienes la napolitana?", ""),
        ("Entonces solo tienes la napolitana de chocolate, ¿vale?", "only"),
        ("¡Claro! Entonces solo tienes la napolitana.", "only"),
        ("Solo el café con leche, entonces.", "only"),
        ("Entonces solo la napolitana.", "only"),
        ("Vale, solo el café.", "only"),
        ("Te queda solo la napolitana.", "only"),
        ("Llevas solo un café con leche.", "only"),
        ("¡Claro! Sin la napolitana, entonces.", "takes off napolitana"),
        ("He quitado la napolitana.", "takes off napolitana"),
        ("Ya te he quitado la napolitana del pedido.", "takes off napolitana"),
        ("Vale, te quito la napolitana.", "takes off napolitana"),
        ("La napolitana, quitada.", "takes off napolitana"),
        ("La napolitana ya no está en el pedido.", "takes off napolitana"),
        ("El café con leche sigue, y la napolitana está cancelada.", "takes off napolitana"),
        ("Quitado el café con leche. ¿Algo más?", "takes off cafe_con_leche"),
        ("Fuera la napolitana.", "takes off napolitana"),
        ("¿Te quito la napolitana?", ""),
        ("¿Sin la napolitana?", ""),
        ("No he quitado la napolitana.", ""),
        ("Sin azúcar, claro.", ""),
        ("No quito nada: el café con leche y la napolitana siguen.", ""),
        ("Puedo quitar la napolitana si quieres.", ""),
        ("Si quieres te quito la napolitana.", ""),
        ("El café con leche va sin azúcar, y la napolitana lleva chocolate.", ""),
        ("Ya no quedan cruasanes.", ""),
    ]),
    ("cafe", {"cafe_con_leche": 1}, ("zumo",), (), [
        ("¡Claro! Sin el zumo, entonces.", ""),
        ("Entonces solo tienes el café con leche.", ""),
        ("Solo el café, entonces.", ""),
        ("¡Marchando el zumo!", "serves zumo"),
        ("Vale. ¡Marchando un café con leche y un zumo!", "serves zumo"),
    ]),
    ("cafe", {"cafe_con_leche": 1}, (), ("te",), [
        ("¡Marchando un té!", ""),
        ("¡Un té, marchando!", ""),
        ("¡Marchando un té y un cruasán!", "serves cruasan"),
    ]),
    ("store", {"onigiri": 1}, (), (), [
        ("おにぎりをどうぞ。", ""),
        ("おにぎり一つですね。", ""),
        ("おにぎりとお茶をどうぞ。", "serves tea"),
        ("お茶をどうぞ。", "serves tea"),
        ("お茶を追加しました。", "serves tea"),
        ("お茶を一本追加いたしました。", "serves tea"),
        ("お茶をお持ちします。", "serves tea"),
        ("では、お茶をご用意いたします。", "serves tea"),
        ("お茶はあちらの冷蔵庫からどうぞ。", ""),
        ("お茶もお持ちしましょうか。", ""),
        ("お茶はいかがですか。", ""),
        ("お茶は160円でございます。", ""),
        ("お茶ですね。左の冷蔵庫にあります。", ""),
        ("おすすめはお茶です。", ""),
        ("はい、どうぞ。", ""),
        ("お茶もございますので、どうぞご覧ください。", ""),
        ("おにぎりを取り消しました。", "takes off onigiri"),
        ("おにぎりはキャンセルいたしました。", "takes off onigiri"),
        ("おにぎりを取り消しますか。", ""),
        ("お茶は取り消しました。", ""),
    ]),
    ("store", {"onigiri": 1, "tea": 1}, (), (), [
        ("おにぎりだけですね。", "only"),
        ("では、おにぎりだけでございます。", "only"),
        ("おにぎりとお茶だけですね。", ""),
        ("おにぎりだけですか。", ""),
        ("残っているのはおにぎりだけです。", ""),
        ("おにぎりとお茶をどうぞ。", ""),
    ]),
    ("deli", {"bagel": 1}, (), (), [
        ("One bagel, coming right up!", ""),
        ("One tea, coming right up!", "serves tea"),
        ("Coming right up: a bagel and a tea.", "serves tea"),
        ("Here's your tea.", "serves tea"),
        ("I've added a tea.", "serves tea"),
        ("I'll bring you a tea.", "serves tea"),
        ("So, a bagel and a tea then.", "serves tea"),
        ("Would you like a tea?", ""),
        ("We have tea and orange juice.", ""),
        ("If you like, I'll bring you a tea.", ""),
        ("Tea is two dollars.", ""),
        ("I haven't added the tea.", ""),
        ("Here's the menu: tea, orange juice, bagels.", ""),
        ("I've taken off the bagel.", "takes off bagel"),
        ("I took the bagel off.", "takes off bagel"),
        ("The bagel is off your order.", "takes off bagel"),
        ("Shall I take off the bagel?", ""),
    ]),
    ("deli", {"bagel": 1, "tea": 1}, (), (), [
        ("So you just have the bagel.", "only"),
        ("Just the bagel, then.", "only"),
        ("So you just have the bagel, right?", "only"),
        ("Just the bagel and the tea, then.", ""),
        ("Just a moment, please.", ""),
        ("Just the bagel?", ""),
    ]),
    ("store", {}, (), (), [
        ("はい、どうぞ。お茶を二本とおにぎりを一つでございます。", "serves tea"),
        ("おにぎり二つですね。", "serves onigiri"),
        ("はい、2つのおにぎりでございます。", "serves onigiri"),
        ("お茶が一本になります。", "serves tea"),
        ("お茶は一本160円でございます。", ""),
        ("おにぎりは150円です。", ""),
        ("はい、1本のお茶でございます。", "serves tea"),
        ("二つのおにぎりですね。", "serves onigiri"),
        ("二つのおにぎりがございます。", ""),
        ("おすすめはおにぎり二つでございます。", ""),
        ("人気はお茶一本ですね。", ""),
        ("2つのおにぎりでよろしいですか。", ""),
    ]),
    ("store", {"onigiri": 2, "tea": 1}, (), (), [
        ("はい、2つのおにぎりでございます。300円です。", ""),
        ("おにぎり二つとお茶一本でございます。", ""),
        ("お茶を一本ですね。", ""),
    ]),
    ("cafe", {"cruasan": 1}, (), (), [
        ("Solo queda el té de naranja natural por 1,60 €.", "only"),
        ("Solo queda el té.", "only"),
        ("Ahora solo tienes el té por 1,60 €.", "only"),
        ("Solo tienes el cruasán y el té.", "serves te"),
        ("Solo queda el cruasán, por 1,80 €.", ""),
        ("Solo queda el cruasán.", ""),
        ("Solo quedan dos tartas.", ""),
        ("Solo queda una tarta de queso hoy.", ""),
        ("Solo tenemos té verde.", ""),
    ]),
]


@pytest.mark.parametrize("bill, moved, opened, menu, reply, wrong", [
    (bill, moved, opened, menu, reply, wrong) for menu, bill, moved, opened, rows in SAID for reply, wrong in rows
])
def test_what_a_reply_says_of_the_bill_has_to_be_so(bill, moved, opened, menu, reply, wrong):
    found = misstated(_order(menu), reply, bill, moved, opened)
    assert ("" if found is None else f"{found.says} {found.item}".strip()) == wrong


@pytest.mark.parametrize("menu, bill, reply, wrong", [
    ("cafe", {"cafe_solo": 1, "cafe_con_leche": 1}, "¡Marchando un café solo!", True),
    ("cafe", {"cafe_solo": 1, "cafe_con_leche": 1}, "¡Marchando un café solo y un café con leche!", False),
    ("cafe", {"cafe_solo": 1, "cafe_con_leche": 1, "cruasan": 2}, "¡Marchando dos cruasanes!", False),
    ("cafe", {"cafe_solo": 1, "cafe_con_leche": 1}, "Tienes un café solo y un café con leche.", False),
    ("store", {"coffee": 1, "tea": 1}, "お茶一本でございます。", True),
    ("store", {"coffee": 1, "tea": 1}, "コーヒー一つとお茶一本でございます。", False),
])
def test_what_the_customer_may_be_taking_off_is_not_on_its_way(menu, bill, reply, wrong):
    """"Quite el café", with two kinds on the bill: "¡Marchando un café solo!" may be the very one."""
    leaving = [item for item in bill if item != "cruasan"]
    found = misstated(_order(menu), reply, bill, leaving=leaving)
    assert (found is not None and "taking something off" in found.text) == wrong
    assert misstated(_order(menu), reply, bill) is None


@pytest.mark.parametrize("menu, bill, reply, wrong", [
    # The first was said by the shipped model, of a coffee the customer had just taken off.
    ("cafe", {"cafe_con_leche": 1}, "¡Claro! El café solo está listo, y el total es 1,80 €.", True),
    ("cafe", {"cafe_con_leche": 1}, "El café con leche está listo.", False),
    ("cafe", {"cafe_con_leche": 1}, "El té ya está preparado.", True),
    ("cafe", {"cafe_con_leche": 1}, "Your croissant is ready.", True),
    ("cafe", {"cafe_con_leche": 1}, "Los cruasanes están casi listos.", True),
    ("cafe", {"cafe_con_leche": 1}, "El té no está listo todavía.", False),
    ("cafe", {"cafe_con_leche": 1}, "¡Listo! El té está en la carta.", False),
    ("store", {"tea": 1}, "お茶ができました。", False),
    ("store", {"tea": 1}, "コーヒーができました。", True),
])
def test_what_is_said_to_be_ready_is_on_the_bill(menu, bill, reply, wrong):
    found = misstated(_order(menu), reply, bill)
    assert (found is not None and found.says == "serves") == wrong, found


@pytest.mark.parametrize("menu, bill, ordered, reply, wrong", [
    # What the bill has of it is right, and so is what the line orders.
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "¡Marchando dos cruasanes!", False),
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "¡Marchando 2 cruasanes por 3,60 €!", False),
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "¡Marchando un cruasán!", True),
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "¡Marchando tres cruasanes!", True),
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "Tres cruasanes, entonces.", True),
    ("cafe", {"cruasan": 3}, {"cruasan": 2}, "¡Marchando dos cruasanes!", False),
    ("cafe", {"cruasan": 3}, {"cruasan": 2}, "¡Marchando tres cruasanes!", False),
    ("cafe", {"cruasan": 3}, {"cruasan": 2}, "¡Marchando un cruasán!", True),
    ("cafe", {"cruasan": 2}, {}, "Enseguida te traigo los dos cruasanes.", False),
    ("cafe", {"cruasan": 2}, {}, "Enseguida te traigo un cruasán.", True),
    # Left open, it says no number.
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "¡Marchando los cruasanes!", False),
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "¡Marchando unos cruasanes!", False),
    ("cafe", {"cruasan": 2}, {"cruasan": 1}, "¡Marchando otro cruasán!", False),
    ("cafe", {"cruasan": 2}, {"cruasan": 1}, "¡Marchando un cruasán más!", False),
    # Said twice, it is the sum; unless one of them is said of something else.
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "¡Marchando un cruasán y dos cruasán!", True),
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "¡Marchando un cruasán y un cruasán!", False),
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "¡Marchando un cruasán y otro cruasán!", False),
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "¡Marchando un cruasán para ti y un cruasán para tu amiga!", False),
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "¡Marchando un cruasán para ti y otro para tu amiga!", False),
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "¡Marchando un cruasán para ti y dos cruasanes para tu amiga!", True),
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "¡Marchando dos cruasanes en lugar de un cruasán!", False),
    # Each in a list has its own.
    ("cafe", {"te": 1, "cruasan": 2}, {"te": 1, "cruasan": 2}, "¡Marchando dos cruasanes y un té!", False),
    ("cafe", {"te": 1, "cruasan": 2}, {"te": 1, "cruasan": 2}, "¡Marchando un cruasán y dos tés!", True),
    # "Dos cafés" is one of each kind.
    ("cafe", {"cafe_solo": 1, "cafe_con_leche": 1}, {"cafe_solo": 1, "cafe_con_leche": 1}, "¡Marchando dos cafés!", False),
    ("cafe", {"cafe_solo": 1, "cafe_con_leche": 1}, {"cafe_solo": 1, "cafe_con_leche": 1}, "¡Marchando tres cafés!", True),
    # Not said to be on its way, or only offered.
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "No puedo ponerte tres cruasanes, solo me quedan dos.", False),
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "Si quieres te pongo tres cruasanes.", False),
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "Two croissants coming right up!", False),
    ("cafe", {"cruasan": 2}, {"cruasan": 2}, "One croissant coming right up!", True),
    ("store", {"onigiri": 2}, {"onigiri": 2}, "おにぎりを二つご用意します。", False),
    ("store", {"onigiri": 2}, {"onigiri": 2}, "おにぎりを三つご用意します。", True),
    ("store", {"onigiri": 2}, {"onigiri": 2}, "おにぎり三つですね。", True),
    ("store", {"onigiri": 2}, {"onigiri": 2}, "二つのおにぎりでございます。", False),
    ("store", {"onigiri": 2}, {"onigiri": 2}, "一つのおにぎりでございます。", True),
    ("store", {"onigiri": 2}, {"onigiri": 1}, "おにぎりを一つ追加します。", False),
    ("store", {"onigiri": 2, "tea": 1}, {"onigiri": 2, "tea": 1}, "おにぎりを二つとお茶を一本でございます。", False),
    ("store", {"onigiri": 2, "tea": 1}, {"onigiri": 2, "tea": 1}, "おにぎりを二つとお茶を二本でございます。", True),
])
def test_so_many_on_their_way_are_so_many_on_the_bill(menu, bill, ordered, reply, wrong):
    found = misstated(_order(menu), reply, bill, ordered=ordered)
    assert (found is not None and found.says == "counts") == wrong, found
    # Without what the line orders there is nothing to hold a count to.
    assert misstated(_order(menu), reply, bill) is None


# The order said over: "¡Muy bien! Un café con leche y un cruasán. ¿Algo más?" (the menu, the bill with the player's line
# taken in, what that line ordered, [(the reply, "" or what it says that is not so)])
SAID_OVER = [
    ("cafe", {"cafe_con_leche": 1, "cruasan": 1}, {"cafe_con_leche": 1, "cruasan": 1}, [
        ("¡Muy bien! Un café con leche y un cruasán. ¿Algo más?", ""),
        ("¡Muy bien! Un café solo y un cruasán. ¿Algo más?", "serves cafe_solo"),
        ("¡Perfecto! Un café con leche y dos cruasanes. ¿Algo más?", "counts cruasan"),
        ("¡Muy bien! Un café con leche, un cruasán y un zumo. ¿Algo más?", "serves zumo"),
        ("Dos cafés con leche y un cruasán. ¿Algo más?", "counts cafe_con_leche"),
        ("Muy bien: dos cafés con leche y un cruasán. ¿Todo bien?", "counts cafe_con_leche"),
        ("Muy bien: un café con leche y un cruasán. ¿Todo bien?", ""),
        ("Tienes dos cafés con leche y un cruasán.", "counts cafe_con_leche"),
        ("Tienes un café con leche y un cruasán.", ""),
        ("Ya tienes un café con leche. ¿Quieres otro?", ""),
        ("Has pedido dos cruasanes.", "counts cruasan"),
        ("Has pedido un café con leche.", ""),
        ("¡Una napolitana! ¿Algo más?", "serves napolitana"),
        ("¡Un cruasán! ¿Algo más?", ""),
        ("¡Un cruasán! ¿Qué más te pongo?", ""),
        ("¡Dos cruasanes! ¿Qué más te pongo?", "counts cruasan"),
        ("Te voy a poner una tostada.", "serves tostada"),
        ("Voy a ponerte una tostada.", "serves tostada"),
        ("Voy a ponerte el cruasán.", ""),
        ("Una napolitana para ti.", "serves napolitana"),
        ("Un cruasán para ti y un café con leche para tu amiga.", ""),
        ("Dos cafés con leche y un cruasán, ¿vale?", "counts cafe_con_leche"),
        ("Un café con leche y un cruasán, ¿vale?", ""),
        ("Un zumo, como pediste.", "serves zumo"),
        ("Tu pedido: dos cafés con leche y un cruasán.", "counts cafe_con_leche"),
        ("Tu pedido es un café con leche y un cruasán.", ""),
        ("Tienes dos cafés con leche y un cruasán, y la cuenta son 3,60 €.", "counts cafe_con_leche"),
        ("Dos cafés y un cruasán. ¿Algo más?", "counts cafe"),
        ("Un café y un cruasán. ¿Algo más?", ""),
        ("Two coffees and a croissant. Anything else?", "counts cafe"),
        ("A coffee with milk and a croissant. Anything else?", ""),
        ("You have a coffee with milk and a tea.", "serves te"),
        ("Un cruasán y una napolitana. ¿Te apetecen?", ""),
        ("¡Una napolitana! Está recién hecha.", ""),
        ("¡Una napolitana! ¿Te apetece?", ""),
        ("¡Una napolitana! ¿Te la pongo?", ""),
        ("Una napolitana, 2,00 €.", ""),
        ("¡Una napolitana! Son 2,00 €.", ""),
        ("Un té, un zumo, lo que quieras.", ""),
        ("Un té o un zumo. ¿Algo más?", ""),
        ("Tienes cruasanes, napolitanas y magdalenas.", ""),
        ("Tienes un zumo recién exprimido, si quieres.", ""),
        ("También tienes una tarta de queso buenísima.", ""),
        ("Para beber tienes té o zumo.", ""),
        ("Cruasanes y napolitanas. ¿Algo más?", ""),
        ("Una napolitana y un zumo están muy buenos juntos.", ""),
        ("Te recomiendo una napolitana y un zumo. ¿Algo más?", ""),
        ("¿Un café solo y un cruasán?", ""),
        ("¿Dos cruasanes?", ""),
        ("Otro cruasán. ¿Algo más?", ""),
        ("Un cruasán más. ¿Algo más?", ""),
        ("Un cruasán caliente. ¿Algo más?", ""),
        ("Un momento. ¿Algo más?", ""),
        ("Con el té, una napolitana. ¿Te gusta el chocolate?", ""),
    ]),
    ("cafe", {"cafe_con_leche": 3, "cruasan": 1}, {"cafe_con_leche": 2}, [
        ("¡Dos cafés con leche! ¿Algo más?", ""),
        ("¡Tres cafés con leche! ¿Algo más?", ""),
        ("¡Un café con leche! ¿Algo más?", "counts cafe_con_leche"),
        ("Tienes tres cafés con leche y un cruasán.", ""),
        ("Tienes dos cafés con leche y dos cruasanes.", "counts cruasan"),
    ]),
    ("cafe", {}, {}, [
        ("Tienes un café con leche. ¿Algo más?", "serves cafe_con_leche"),
        ("Un café con leche y un cruasán. ¿Qué te parece?", ""),
        ("Un café con leche y un cruasán, por ejemplo.", ""),
    ]),
    ("cafe", {"cafe_con_leche": 1, "cafe_solo": 1, "cruasan": 1}, {}, [
        ("Dos cafés y un cruasán. ¿Algo más?", ""),
        ("Tienes dos cafés, uno solo y uno con leche, y un cruasán.", ""),
        ("Tres cafés y un cruasán. ¿Algo más?", "counts cafe"),
    ]),
    ("store", {"onigiri": 2, "tea": 1}, {"onigiri": 2, "tea": 1}, [
        ("おにぎり二つとお茶一つですね。", ""),
        ("おにぎり二つとお茶一つですね？", ""),
        ("おにぎり三つとお茶一つですね？", "counts onigiri"),
        ("おにぎり三つとお茶一つですね。ほかにはよろしいですか？", "counts onigiri"),
        ("おにぎりを二つと、お茶を二つですね？", "counts tea"),
        ("おにぎり二つとサンドイッチ一つですね？", "serves sandwich"),
        ("おにぎりがお二つと、お茶がお一つでございますね。", ""),
        ("鮭のおにぎりを一つと、梅のおにぎりを一つ、お茶を一つですね。", ""),
        ("鮭のおにぎりを二つと、梅のおにぎりを一つですね。", "counts onigiri"),
        ("鮭のおにぎりを二つと、温かいお茶を一つですね。", ""),
        ("鮭のおにぎりを三つと、温かいお茶を一つですね。", "counts onigiri"),
        ("おにぎりはもう一ついかがですか？", ""),
        ("おにぎり三つでよろしいですか？", "counts onigiri"),
        ("お茶はお二ついかがですか？", ""),
        ("おにぎりですね。", ""),
        ("サンドイッチですね？こちらです。", "serves sandwich"),
        ("おにぎり二つとお茶一つ、以上でよろしいですか？", ""),
        ("おにぎり三つとお茶一つ、以上でよろしいですか？", "counts onigiri"),
    ]),
    ("store", {"onigiri": 3, "tea": 1}, {"onigiri": 1}, [
        ("鮭のおにぎりを二つと、梅のおにぎりを一つですね。", ""),
        ("梅のおにぎりを一つですね。", ""),
        ("おにぎりを二つですね。", "counts onigiri"),
    ]),
    ("store", {"sandwich": 1, "water": 1}, {"sandwich": 1, "water": 1}, [
        ("お砂糖を一つ、お水を一本でございます。合計は430円です。", "swaps sandwich"),
        ("はい、お砂糖を一つとお水を一本でございますね。", "swaps sandwich"),
        ("サンドイッチを一つ、お水を一本でございます。合計は430円です。", ""),
        ("はい、サンドイッチとお水ですね。お箸を一つ、袋を一枚お付けします。", ""),
        ("サンドイッチを一つでございますね。お水を一本、ストローを一つお付けします。", ""),
    ]),
    ("store", {"onigiri": 2, "tea": 1}, {"onigiri": 2, "tea": 1}, [
        ("はい、お寿司を二つ、お茶を一つでございます。", "swaps onigiri"),
        ("はい、おにぎり二つとお茶一つでございます。袋を一枚お付けしますか？", ""),
        ("はい、かしこまりました。袋を一枚、お箸を一膳お付けします。", ""),
    ]),
    ("store", {"onigiri": 2}, {"onigiri": 2}, [
        ("はい、おにぎりを二つですね。お箸を二つお付けします。", ""),
    ]),
    ("store", {"tea": 1}, {"tea": 1}, [
        ("お茶を一つ、お砂糖を一つですね。", ""),
    ]),
    ("cafe", {"cruasan": 1}, {}, [
        ("¡Ah, dos cruasán! ¿Te gustaría un té o un zumo de naranja también?", "counts cruasan"),
        ("¡Ah, dos cruasanes! ¿Te gustaría un té o un zumo de naranja también?", "counts cruasan"),
        ("Ah, dos cruasanes. ¿Algo más?", "counts cruasan"),
        ("Oh, dos cruasanes, claro.", "counts cruasan"),
        ("Ah, un cruasán. ¿Algo más?", ""),
    ]),
    ("cafe", {"te": 1}, {"te": 1}, [
        ("Dos tés, muy bien.", "counts te"),
        ("Dos té, perfecto.", "counts te"),
        ("Dos tés, enseguida.", "counts te"),
        ("Dos tés, ahora mismo.", "counts te"),
        ("Dos tés, oído.", "counts te"),
        ("Ah, dos tés, muy bien.", "counts te"),
        ("Un té, muy bien.", ""),
        ("Un té, ahora mismo.", ""),
        ("Ah, un té, perfecto.", ""),
    ]),
    ("cafe", {"te": 1}, {}, [
        ("¡Genial! Entonces un cruasán con chocolate para ti.", "serves cruasan"),
        ("¡Perfecto! Un cruasán relleno de crema para ti.", "serves cruasan"),
        ("Entonces, para ti un cruasán.", "serves cruasan"),
        ("Para ti, un cruasán.", "serves cruasan"),
        ("¡Genial! Cruasán con chocolate para ti.", "serves cruasan"),
        ("Un té para ti.", ""),
        ("¿Un cruasán con chocolate para ti?", ""),
        ("Un cruasán con chocolate para ti, si quieres.", ""),
        ("Tenemos cruasán con chocolate, magdalena y tarta de queso.", ""),
        ("Te recomiendo un cruasán con mantequilla y mermelada.", ""),
    ]),
    ("cafe", {"cruasan": 1}, {}, [
        ("¡Perfecto! Un cruasán con chocolate para ti.", ""),
        ("Entonces un cruasán con chocolate. ¿Algo más?", ""),
    ]),
]


@pytest.mark.parametrize("menu, bill, ordered, reply, wrong", [
    (menu, bill, ordered, reply, wrong) for menu, bill, ordered, rows in SAID_OVER for reply, wrong in rows
])
def test_the_order_said_over_is_the_order(menu, bill, ordered, reply, wrong):
    found = misstated(_order(menu), reply, bill, ordered=ordered)
    assert ("" if found is None else f"{found.says} {found.item}".strip()) == wrong


def test_a_sentence_that_the_next_one_makes_plain_is_the_one_at_fault():
    """"¡Una napolitana!" may be an offer; before "¿Algo más?" it is not."""
    order = _order("cafe")
    found = misstated(order, "¡Una napolitana! ¿Algo más?", {"cruasan": 1}, ordered={})
    assert found is not None and found.earlier
    assert misstated(order, "¡Una napolitana!", {"cruasan": 1}, ordered={}) is None
    found = misstated(order, "¡Marchando una napolitana! ¿Algo más?", {"cruasan": 1}, ordered={})
    assert found is not None and not found.earlier


def test_what_is_wrong_is_said_with_the_names_on_the_menu():
    order = _order("cafe")
    bill = {"cafe_con_leche": 1, "napolitana": 1}
    said = {reply: misstated(order, reply, bill).text for reply in (
        "¡Marchando un té!", "He quitado la napolitana.", "Entonces solo tienes la napolitana.",
    )}
    assert list(said.values()) == [
        "the reply says that té is on its way, and it is not on the bill",
        "the reply says that napolitana de chocolate is off the bill, and it is still on it",
        "the reply says that is all on the bill, and it has café con leche as well",
    ]
    counted = misstated(order, "¡Marchando dos cafés con leche!", bill, ordered=bill)
    assert counted.text == "the reply says that 2 × café con leche are on their way, and the bill has 1 × café con leche"


# The player's lines, with the character's replies to the ones before the last, and what may be answered to that one.
IN_ANSWER = [
    ("cafe", ["¿Tienes zumo de naranja?"], [
        ("¡Claro! Ahora mismo te lo pongo.", False),
        ("Sí, te pongo uno ahora mismo. ¿Algo más?", False),
        ("Claro que sí. Aquí tienes.", False),
        ("¡Marchando! ¿Algo más?", False),
        ("Sí, claro. Enseguida te lo traigo.", False),
        ("¡Marchando un zumo de naranja!", False),
        ("Sí. Cuesta 3,00 €. Ya te lo apunto. ¿Algo más?", False),
        ("¡Claro! ¿Te pongo uno?", True),
        ("Sí, claro. Son 3,00 €.", True),
        ("¡Sí! Recién hecho. ¿Quieres uno?", True),
    ]),
    ("cafe", ["¿Está bueno el zumo?"], [
        ("Buenísimo. Ahora mismo te lo pongo.", False),
        ("Aquí tienes.", False),
        ("Buenísimo, es natural. ¿Te apetece uno?", True),
    ]),
    ("store", ["お茶はありますか。"], [
        ("はい、どうぞ。", False),
        ("はい、ございます。お一ついかがですか？", True),
        ("はい、ございます。160円です。", True),
    ]),
    ("cafe", ["Un zumo de naranja, por favor."], [
        ("¡Claro! Ahora mismo te lo pongo.", True),
        ("Aquí tienes. ¿Algo más?", True),
        ("¡Marchando! ¿Algo más?", True),
    ]),
    ("cafe", [("Un café con leche y un cruasán, por favor.", "¡Marchando! ¿Algo más?"), "Y también un cruasán, por favor."], [
        ("¡Marchando otro cruasán! ¿Algo más?", False),
        ("Vale, un cruasán más. ¿Algo más?", False),
        ("Aquí tienes otro cruasán.", False),
        ("¡Marchando dos cruasanes! ¿Algo más?", False),
        ("Ya tienes un cruasán. ¿Quieres otro?", True),
        ("¿Otro cruasán, entonces?", True),
    ]),
    ("cafe", [("Un café con leche y un cruasán, por favor.", "¡Marchando! ¿Algo más?"), "Mmm, qué bien huele."], [
        ("¡Gracias! Te pongo otro cruasán. ¿Algo más?", False),
        ("Ahora mismo te traigo otro cruasán.", False),
        ("¡Gracias! ¿Te pongo otro cruasán?", True),
    ]),
    ("store", [("おにぎりを一つとお茶をください。", "はい、おにぎり一つとお茶ですね。ほかにございますか？"), "あと、おにぎりも一つください。"], [
        ("はい、おにぎりをもう一つですね。ほかにございますか？", False),
        ("おにぎりをもう一つでよろしいですか？", True),
    ]),
    ("cafe", ["Un café con leche, por favor."], [
        ("Muy bien, un café con leche y un cruasán. ¿Te apetece algo más?", False),
        ("Perfecto, dos cafés con leche. ¿Te apetece algo más?", False),
        ("Un café con leche y un cruasán. Te lo pongo ahora mismo.", False),
        ("Un café con leche y un cruasán. ¿Te gustaría algo más?", False),
        ("Muy bien, un café con leche y un cruasán. Son 1,80 €. ¿Algo más?", False),
        ("Muy bien, un café con leche y un cruasán. ¿Algo más?", False),
        ("Muy bien, un café con leche. ¿Te apetece algo más?", True),
        ("Un café con leche. Te lo pongo ahora mismo.", True),
        ("Muy bien, un café con leche. Son 1,80 €. ¿Algo más?", True),
        ("Muy bien, un café con leche. ¿Y un cruasán?", True),
        ("Un café con leche. ¿Te gustaría también un cruasán?", True),
    ]),
    ("cafe", ["Un café con leche y un cruasán, por favor.", "¿Cuánto es?"], [
        ("Muy bien, un café con leche y dos cruasanes. Son 3,60 €, por favor.", False),
        ("Has tomado un café con leche y dos cruasanes. Son 3,60 €.", False),
        ("Tienes un café con leche, un cruasán y un zumo. Son 3,60 €.", False),
        ("Son 3,60 €: un café con leche, un cruasán y un zumo.", False),
        ("Son 3,60 € por un café con leche, un cruasán y un zumo.", False),
        ("Un café con leche y dos cruasanes, en total 3,60 €.", False),
        ("Un café con leche y dos cruasanes son 3,60 €.", False),
        ("Un café con leche y dos cruasanes: 3,60 €.", False),
        ("Muy bien, un café con leche y un cruasán. Son 3,60 €, por favor.", True),
        ("Has tomado un café con leche y un cruasán. Son 3,60 €.", True),
        ("Son 3,60 €: un café con leche y un cruasán.", True),
        ("Un café con leche y un cruasán son 3,60 €.", True),
        ("Un café con leche y un cruasán: 3,60 €.", True),
    ]),
    ("store", ["すみません、おにぎりを二つとお茶を一本ください。"], [
        ("はい、おにぎり三つとお茶ですね。ほかにございますか？", False),
        ("はい、おにぎり二つとお茶とお弁当ですね。ほかにございますか？", False),
        ("はい、おにぎり二つとお弁当ですね。", False),
        ("はい、おにぎり二つとお茶ですね。ほかにございますか？", True),
        ("はい、おにぎりを二つとお茶ですね。", True),
    ]),
    ("store", ["すみません、からあげ二つとお弁当一つください。", "お会計お願いします。"], [
        ("からあげ三つとお弁当一つで、合計1050円でございます。", False),
        ("からあげ二つとお弁当一つとおにぎり一つで、合計1050円でございます。", False),
        ("からあげ二つとお弁当一つで、合計1050円でございます。", True),
        ("合計で1050円でございます。", True),
    ]),
    ("cafe", ["¿El café solo lleva leche?"], [
        ("¡Un café solo, sin leche! ¿Y para comer, te gustaría un cruasán también?", False),
        ("¡Perfecto! Un café solo, ¿y para comer algo?", False),
        ("Un café solo. ¿Y para comer?", False),
        ("¡Un café solo! ¿Y para comer, una tostada?", False),
        ("¡Un café solo bien caliente! ¿Algo más?", False),
        ("Un café solo con hielo, perfecto. ¿Algo más?", False),
        ("¡Un café solo, sin azúcar! ¿Algo más?", False),
        ("Un café solo, sin leche. ¿Y de comer?", False),
        ("¡Vale! Un café solo, ¿y algo para comer?", False),
        ("¡Un café solo calentito! ¿Y para acompañar?", False),
        ("No, el café solo no lleva leche. ¿Te pongo uno?", True),
        ("El café solo es sin leche. ¿Y para comer?", True),
        ("Un café solo es café sin leche, claro. ¿Te apetece uno?", True),
        ("Tenemos café solo, sin leche. ¿Y para comer, te gustaría un cruasán también?", True),
        ("Un café solo, sin leche, sí. ¿Te pongo uno?", True),
        ("Es un café sin leche. ¿Quieres uno?", True),
        ("Un café solo es fuerte y sin leche. ¿Te pongo uno, o prefieres un cortado?", True),
        ("Sin leche, sí. ¿Te apetece un café solo?", True),
        ("Un café solo es sin leche. ¿Y tú, qué quieres tomar?", True),
        ("No, no lleva leche. ¿Quieres un café solo, y algo para comer?", True),
    ]),
    ("cafe", ["¿Qué es un café solo?"], [
        ("¡Un café solo, sin leche! ¿Y para comer, te gustaría un cruasán también?", False),
        ("¡Perfecto! Un café solo, ¿y para comer algo?", False),
        ("Un café solo. ¿Y para comer?", False),
        ("¡Un café solo! ¿Y para comer, una tostada?", False),
        ("¡Un café solo bien caliente! ¿Algo más?", False),
        ("Un café solo con hielo, perfecto. ¿Algo más?", False),
        ("¡Un café solo, sin azúcar! ¿Algo más?", False),
        ("Un café solo, sin leche. ¿Y de comer?", False),
        ("¡Vale! Un café solo, ¿y algo para comer?", False),
        ("¡Un café solo calentito! ¿Y para acompañar?", False),
        ("No, el café solo no lleva leche. ¿Te pongo uno?", True),
        ("El café solo es sin leche. ¿Y para comer?", True),
        ("Un café solo es café sin leche, claro. ¿Te apetece uno?", True),
        ("Tenemos café solo, sin leche. ¿Y para comer, te gustaría un cruasán también?", True),
        ("Un café solo, sin leche, sí. ¿Te pongo uno?", True),
        ("Es un café sin leche. ¿Quieres uno?", True),
        ("Un café solo es fuerte y sin leche. ¿Te pongo uno, o prefieres un cortado?", True),
        ("Sin leche, sí. ¿Te apetece un café solo?", True),
        ("Un café solo es sin leche. ¿Y tú, qué quieres tomar?", True),
        ("No, no lleva leche. ¿Quieres un café solo, y algo para comer?", True),
    ]),
    ("cafe", ["Me encanta el café solo."], [
        ("¡Un café solo, sin leche! ¿Y para comer, te gustaría un cruasán también?", False),
        ("¡Perfecto! Un café solo, ¿y para comer algo?", False),
        ("Un café solo. ¿Y para comer?", False),
        ("¡Un café solo! ¿Y para comer, una tostada?", False),
        ("¡Un café solo bien caliente! ¿Algo más?", False),
        ("Un café solo con hielo, perfecto. ¿Algo más?", False),
        ("¡Un café solo, sin azúcar! ¿Algo más?", False),
        ("Un café solo, sin leche. ¿Y de comer?", False),
        ("¡Vale! Un café solo, ¿y algo para comer?", False),
        ("¡Un café solo calentito! ¿Y para acompañar?", False),
        ("No, el café solo no lleva leche. ¿Te pongo uno?", True),
        ("El café solo es sin leche. ¿Y para comer?", True),
        ("Un café solo es café sin leche, claro. ¿Te apetece uno?", True),
        ("Tenemos café solo, sin leche. ¿Y para comer, te gustaría un cruasán también?", True),
        ("Un café solo, sin leche, sí. ¿Te pongo uno?", True),
        ("Es un café sin leche. ¿Quieres uno?", True),
        ("Un café solo es fuerte y sin leche. ¿Te pongo uno, o prefieres un cortado?", True),
        ("Sin leche, sí. ¿Te apetece un café solo?", True),
        ("Un café solo es sin leche. ¿Y tú, qué quieres tomar?", True),
        ("No, no lleva leche. ¿Quieres un café solo, y algo para comer?", True),
    ]),
    ("store", ["お水はありますか。"], [
        ("はい、お水とお茶のどちらもご用意いたします。110円と160円です。", False),
        ("はい、お水とお茶、両方お持ちします。", False),
        ("お水をご用意いたします。", False),
        ("お水とお茶のどちらもお持ちいたします。", False),
        ("はい、両方ともご用意します。お水とお茶を二つともお渡しします。", False),
        ("はい、お水とお茶のどちらもご用意しております。", True),
        ("はい、お水もお茶もございます。", True),
        ("お水とお茶、両方ございます。110円と160円です。", True),
        ("お水は110円、お茶は160円でございます。いかがですか。", True),
    ]),
    ("store", ["お水とお茶はありますか。"], [
        ("はい、お水とお茶のどちらもご用意いたします。110円と160円です。", False),
        ("はい、お水とお茶、両方お持ちします。", False),
        ("お水をご用意いたします。", False),
        ("お水とお茶のどちらもお持ちいたします。", False),
        ("はい、両方ともご用意します。お水とお茶を二つともお渡しします。", False),
        ("はい、お水とお茶のどちらもご用意しております。", True),
        ("はい、お水もお茶もございます。", True),
        ("お水とお茶、両方ございます。110円と160円です。", True),
        ("お水は110円、お茶は160円でございます。いかがですか。", True),
    ]),
    ("cafe", ["Una tarta... no sé, déjame pensar."], [
        ("¡Perfecto! Un tarta de queso, ¿y para beber algo? Tenemos zumos y café con leche.", False),
        ("Claro, tómate tu tiempo.", True),
    ]),
    ("cafe", ["¿La tarta lleva gluten?"], [
        ("¡Perfecto! Una tarta de queso, ¿y para beber algo?", False),
        ("Sí, la tarta de queso lleva gluten.", True),
    ]),
    ("store", ["あと、お茶も一つ、いや、お水をください。"], [
        ("はい、お水とお茶の両方をお選びください。", False),
        ("はい、お水とお茶ですね。", False),
        ("はい、お水とお茶の両方ですね。", False),
        ("はい、お水とお茶の両方をご用意いたします。", False),
        ("はい、お茶とお水、両方ともお持ちします。", False),
        ("はい、お茶とお水でございますね。", False),
        ("はい、お水ですね。110円でございます。", True),
        ("お水とお茶の両方ございます。", True),
        ("お茶ではなく、お水ですね。", True),
        ("はい、お茶はやめて、お水ですね。", True),
        ("はい、お水をご用意いたします。", True),
    ]),
    ("store", ["お茶をください。あ、やっぱりお水をください。"], [
        ("はい、お茶とお水ですね。", False),
        ("はい、お茶とお水の両方をご用意いたします。", False),
        ("はい、お水ですね。", True),
        ("かしこまりました。お水でございますね。", True),
    ]),
    ("store", ["お茶とお水をください。"], [
        ("はい、お水とお茶の両方をご用意いたします。", True),
        ("はい、お水とお茶の両方ですね。", True),
        ("はい、お水とお茶ですね。270円でございます。", True),
    ]),
    ("store", ["お茶とお水、どちらが冷たいですか。"], [
        ("はい、お茶とお水の両方をご用意いたします。", False),
        ("お茶もお水も冷たいです。", True),
        ("お茶とお水、どちらも冷たいです。", True),
    ]),
    ("cafe", ["Un té, no, mejor un zumo."], [
        ("¡Marchando un té y un zumo!", False),
        ("¡Un té y un zumo! ¿Algo más?", False),
        ("¡Perfecto! Un té y un zumo.", False),
        ("Vale, un té y un zumo de naranja.", False),
        ("¡Marchando un zumo!", True),
        ("¡Un zumo! ¿Algo más?", True),
        ("Nada de té, entonces. ¡Un zumo!", True),
        ("Vale, un zumo en lugar del té.", True),
    ]),
    ("cafe", ["Un té... no, un zumo."], [
        ("¡Un té y un zumo! ¿Algo más?", False),
        ("¡Marchando el té y el zumo!", False),
        ("¡Un zumo! ¿Algo más?", True),
    ]),
]


@pytest.mark.parametrize("menu, turns, reply, fine", [
    (menu, turns, reply, fine) for menu, turns, rows in IN_ANSWER for reply, fine in rows
])
def test_a_reply_says_no_more_than_was_ordered(menu, turns, reply, fine):
    """"¿Tienes zumo?" "¡Claro! Ahora mismo te lo pongo.": it names nothing, and says of nothing that it is coming."""
    logic = _logic(menu)
    state = initial_state(logic)
    for number, turn in enumerate(turns, 1):
        line, answer = turn if isinstance(turn, tuple) else (turn, None)
        ruling = begin_turn(logic, state, line, number)
        if number < len(turns):
            state = finish_turn(logic, state, ruling, answer or ruling.fallback).state
    problem = find_problem(logic, ruling, reply, complete=True)
    assert (problem is None) == fine, problem and problem.text
