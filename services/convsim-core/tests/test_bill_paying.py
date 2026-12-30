# SPDX-License-Identifier: Apache-2.0
"""How a visit to a counter gets to the bill, and from the bill to its end.

"¿Cuánto tengo que pagar?", "いくらですか。" and a no to "ほかにございますか？"
all ask for it. And "gracias, pero quiero algo más" has a thank you in it, on
which a visit would end, and a customer who is not done.
"""
from __future__ import annotations

import functools
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import (
    begin_turn, find_problem, finish_turn, initial_state, parse_logic, repair_reply,
)
from convsim_core.scenario_logic.bill import says_enough
from convsim_core.scenario_logic.bill_quote import asks_how_much
from convsim_core.scenario_logic.bill_unfinished import MOMENT, MORE, OTHER, WRONG, sends_off, unfinished
from convsim_core.scenario_logic.engine import P_CLOSING, LogicState, keep_obedient

_PACK = Path(__file__).parents[3] / "packs" / "official" / "language-cafe" / "scenarios"
_FILES = {"cafe": "spanish_coffee.yaml", "store": "japanese_convenience_store.yaml"}


@functools.lru_cache(maxsize=None)
def _logic(menu):
    return parse_logic(yaml.safe_load((_PACK / _FILES[menu]).read_text(encoding="utf-8"))["logic"])


def _play(menu, *turns):
    """The state after ``turns``, the last ruling, and what the last turn came to. A turn is a line and its reply, or a line."""
    logic = _logic(menu)
    state, ruling, result = initial_state(logic), None, None
    for turn, said in enumerate(turns, 1):
        line, reply = said if isinstance(said, tuple) else (said, "…")
        ruling = begin_turn(logic, state, line, turn)
        result = finish_turn(logic, state, ruling, reply, None, turn)
        state = result.state
    return state, ruling, result


_CAFE = ("Un café con leche y dos cruasanes, por favor.", "¡Marchando! ¿Algo más?")
_STORE = ("すみません、おにぎりを二つとお茶を一本ください。", "はい、おにぎり二つとお茶一本ですね。ほかにございますか？")


@pytest.mark.parametrize("line", [
    "¿Cuánto es?", "¿Cuánto son?", "¿Cuánto cuesta?", "¿Cuánto cuesta todo?", "¿Cuánto cuesta en total?", "¿Cuánto tengo que pagar?",
    "¿Cuánto hay que pagar?", "¿Cuánto te debo?", "¿Qué te debo?", "¿Me cobras?", "La cuenta, por favor.", "Quiero pagar.", "Quería pagar.",
    "Pagar, por favor.", "Con tarjeta, por favor.", "How much is it?", "No, gracias. ¿Cuánto es?",
])
def test_the_cafe_hears_the_ordinary_ways_to_ask_for_the_bill(line):
    _, ruling, _ = _play("cafe", _CAFE, line)
    assert ruling.bill == pytest.approx(5.4) and "5,40 €" in ruling.fallback


@pytest.mark.parametrize("line", [
    "いくらですか。", "おいくらですか。", "全部でいくらですか。", "これだけです。", "これで大丈夫です。", "以上です。", "カードで払います。",
    "お会計お願いします。", "いいえ、大丈夫です。", "いいえ。", "大丈夫です。", "結構です。", "ないです。",
])
def test_and_so_does_the_shop(line):
    _, ruling, _ = _play("store", _STORE, line)
    assert ruling.bill == 460


@pytest.mark.parametrize("line", ["¿Cuánto cuesta el zumo?", "¿Cuánto cuesta un té?", "¿Se puede pagar con tarjeta?", "Todavía no quiero la cuenta.", "¿Qué me recomiendas?"])
def test_a_price_or_a_question_is_no_wish_to_pay(line):
    assert _play("cafe", _CAFE, line)[1].bill is None


@pytest.mark.parametrize("before, line, asks", [
    ("¿Cuánto cuesta un cruasán?", "¿Cuánto cuesta?", False),
    ("Un cruasán, por favor.", "¿Cuánto cuesta?", True),
])
def test_a_bare_how_much_is_of_what_was_spoken_of_last(before, line, asks):
    assert (_play("cafe", (before, "Muy bien."), line)[1].bill is not None) == asks


@pytest.mark.parametrize("menu, line, asks", [
    ("cafe", "¿Cuánto es?", True), ("cafe", "¿Cuánto cuesta?", True), ("cafe", "¿Cuánto cuesta el cruasán?", False),
    ("cafe", "¿Cómo pido la cuenta?", False), ("store", "いくらですか。", True), ("store", "お茶はいくらですか。", False),
])
def test_how_much_without_a_name(menu, line, asks):
    assert asks_how_much(_logic(menu).order, line) == asks


#: The question, the answer to it, and whether that is everything.
@pytest.mark.parametrize("question, answer, bill", [
    ("ほかにございますか？", "いいえ。", True),
    ("ほかにございますか？", "いいえ、大丈夫です。", True),
    ("ほかにございますか？", "はい。", False),
    ("ほかにはよろしいですか？", "はい。", True),
    ("ほかにはよろしいですか？", "いいえ。", False),
    ("ほかにはよろしいですか？", "大丈夫です。", True),
    ("以上でよろしいですか？", "はい、以上です。", True),
    ("ほかにございますか？", "いいえ、お茶もください。", False),
    ("ほかにございますか？", "大丈夫ですか？", False),
])
def test_a_no_and_a_yes_answer_the_question_they_were_asked(question, answer, bill):
    _, ruling, _ = _play("store", ("すみません、おにぎりをください。", f"はい、おにぎりですね。{question}"), answer)
    assert (ruling.bill is not None) == bill


def test_a_no_in_the_cafe_leaves_the_bill_to_be_asked_for():
    """The scenario's own goal is to ask Rosa for it."""
    _, ruling, _ = _play("cafe", _CAFE, "No, gracias.")
    assert ruling.bill is None


@pytest.mark.parametrize("line, enough", [
    ("いいえ、大丈夫です。", True), ("結構です。", True), ("いいえ。", False), ("はい。", False), ("お茶もください。", False),
])
def test_what_says_that_there_is_enough(line, enough):
    assert says_enough(line) == enough


def test_the_moves_a_no_makes_are_kept_with_the_conversation():
    state, _, _ = _play("store", _STORE)
    assert state.no_makes == ("asked_bill",)
    assert LogicState.from_dict(state.to_dict()).no_makes == ("asked_bill",)
    for broken in ("asked_bill", [1, None], {"asked_bill": 1}):
        assert LogicState.from_dict({**state.to_dict(), "no_makes": broken}).no_makes == ()


@pytest.mark.parametrize("told, out", [
    ("Son 5,40 €, por favor.", True),
    ("Muy bien, son 5,40 €. ¿Con tarjeta o en efectivo?", True),
    ("En total, 5,40 €.", True),
    ("¿Te traigo la cuenta?", False),
    ("Llevas 5,40 €. ¿Algo más?", False),
])
def test_a_bill_that_is_told_unasked_can_be_paid(told, out):
    state, _, _ = _play("cafe", _CAFE, ("No, eso es todo.", told))
    assert state.stage == (1 if out else 0)
    assert (_play("cafe", _CAFE, ("No, eso es todo.", told), "Aquí tienes. Gracias.")[2].ending is not None) == out


#: What a line said once the bill is out goes on with.
_AFTER_THE_BILL = [
    ("cafe", MORE, [
        "Gracias, pero quiero algo más.",
        "Gracias. Otra cosa, por favor.",
        "Gracias. Espera, quiero otra cosa.",
        "Gracias, y algo dulce también.",
        "Con tarjeta, pero espera, quiero otra cosa.",
        "Aquí tienes. Y ponme otra cosa.",
        "Espera, me falta algo.",
        "Y algo dulce.",
        "Una cosa más.",
        "Quiero algo más.",
        "Vale, y algo de beber.",
        "Ay, se me olvidaba una cosa.",
        "Gracias. Ah, me he olvidado de algo.",
        "Wait, one more thing.",
        "Thanks. I'd like something else.",
        "Gracias, quiero pedir algo más.",
        "Todavía quiero algo.",
        "Gracias, y algo para llevar.",
        "Aún no he terminado.",
        "Oh, I forgot something.",
    ]),
    ("cafe", MOMENT, [
        "Gracias, espera un momento.",
        "Un momento, por favor.",
        "Espera.",
        "Un segundo.",
        "Hold on, please.",
        "Todavía no.",
        "Gracias. Espere un momento, por favor.",
    ]),
    ("cafe", WRONG, [
        "Gracias, pero hay un error.",
        "Creo que hay un error.",
        "Hay un error.",
        "La cuenta está mal.",
        "Eso no es correcto.",
        "Perdona, te has equivocado.",
        "No me cuadra.",
        "Eso no está bien.",
        "I think there's a mistake.",
        "Hay un problema con la cuenta.",
    ]),
    ("cafe", OTHER, [
        "Gracias, pero no tengo dinero.",
        "Es demasiado caro.",
        "Gracias. Dame una bolsa, por favor.",
        "Uy, qué caro.",
        "No tengo suficiente.",
        "Me he olvidado la cartera.",
        "Gracias, pero solo quiero el café.",
        "Vale, pero no me ha gustado.",
        "That's too expensive.",
        "Gracias, pero está frío.",
    ]),
    ("cafe", "", [
        "Aquí tienes. Gracias.",
        "Gracias.",
        "Muchas gracias, Rosa.",
        "Con tarjeta, por favor.",
        "En efectivo.",
        "Un momento... aquí tienes.",
        "Espera, aquí tienes.",
        "Quédate con el cambio.",
        "Toma, gracias.",
        "Vale, perfecto.",
        "Gracias, pero me tengo que ir.",
        "Gracias, estaba todo muy bueno.",
        "Quiero pagar con tarjeta, gracias.",
        "Es un poco caro, pero bueno. Aquí tienes.",
        "No quiero nada más, gracias.",
        "No, no quiero otra cosa, gracias.",
        "Nada más, gracias.",
        "No hay problema, gracias.",
        "Aquí tienes, no necesito cambio.",
        "Gracias, que tengas un buen día.",
        "Me gustaría volver mañana.",
        "Voy a pagar en efectivo, gracias.",
        "Otra cosa... no, nada, gracias.",
        "Gracias, no me falta nada.",
        "Aquí tienes. El café estaba buenísimo.",
        "Gracias por todo.",
        "¡Genial! Gracias, Rosa.",
        "Ya está, gracias.",
        "Muy amable, gracias.",
        "Está bien, gracias.",
        "No está mal, gracias.",
        "Gracias, pero nada más.",
        "Perfecto, aquí tienes.",
        "Quisiera pagar la cuenta.",
        "Me falta pagar.",
        "Here you go, thanks.",
        "Thanks, that's all.",
        "Gracias, ha sido un placer.",
        "Cóbrame, por favor.",
    ]),
    ("store", MORE, [
        "ありがとうございます。もう一つ買いたいです。",
        "ありがとうございます。まだ買いたいものがあります。",
        "ありがとうございます。あ、忘れました。もう一つお願いします。",
        "あ、買い忘れました。",
        "まだです。",
        "ほかにも買いたいです。",
    ]),
    ("store", MOMENT, [
        "ありがとうございます。ちょっと待ってください。",
        "少々お待ちください。",
        "ちょっと待って。",
        "待ってください。",
    ]),
    ("store", WRONG, [
        "ありがとうございます。でも、間違っています。",
        "ありがとうございます。でも、おにぎりは買っていません。",
        "違います。",
        "計算がおかしいです。",
        "お茶は頼んでいません。",
    ]),
    ("store", OTHER, [
        "ありがとうございます。袋もください。",
        "お金が足りません。",
        "高いですね。",
        "レシートをください。",
        "お箸をお願いします。",
        "すみません、お金がありません。",
    ]),
    ("store", "", [
        "ありがとうございます。",
        "カードでお願いします。",
        "はい、どうぞ。",
        "現金でお願いします。ありがとうございます。",
        "袋はいりません。",
        "これでお願いします。",
        "どうもありがとうございました。",
        "はい。",
        "大丈夫です。",
        "お会計お願いします。",
        "結構です。ありがとうございます。",
        "ちょっと待ってください。はい、どうぞ。",
        "高いですね。ありがとうございます。",
        "また来ます。",
        "いいえ、袋は結構です。",
    ]),
]


@pytest.mark.parametrize("menu, what, line", [(menu, what, line) for menu, what, lines in _AFTER_THE_BILL for line in lines])
def test_what_a_customer_with_the_bill_still_wants(menu, what, line):
    assert unfinished(_logic(menu).order, line) == what


_PAID_CAFE = (("Un café con leche y un cruasán, por favor.", "¡Marchando! ¿Algo más?"), ("¿Cuánto es?", "Son 3,60 €, por favor."))
_PAID_STORE = (("すみません、おにぎりを二つとお茶をください。", "はい。ほかにございますか？"), ("お会計お願いします。", "合計で460円でございます。"))


@pytest.mark.parametrize("menu, line, ends", [
    ("cafe", "Gracias, pero quiero algo más.", False),
    ("cafe", "Gracias. Otra cosa, por favor.", False),
    ("cafe", "Gracias. ¿Me pones algo dulce?", False),
    ("cafe", "Gracias, espera un momento.", False),
    ("cafe", "Con tarjeta, pero espera, quiero otra cosa.", False),
    ("cafe", "Con tarjeta. Ah, y un cruasán.", False),
    ("cafe", "Gracias, pero hay un error.", False),
    ("cafe", "Gracias, pero yo no he pedido un cruasán.", False),
    ("cafe", "Gracias, pero solo quiero el café.", False),
    ("cafe", "Gracias, pero no tengo dinero.", False),
    ("cafe", "Es demasiado caro.", False),
    ("cafe", "Aquí tienes. Gracias.", True),
    ("cafe", "Con tarjeta, por favor.", True),
    ("cafe", "No es caro, gracias.", True),
    ("cafe", "Gracias, pero me tengo que ir. ¡Adiós!", True),
    ("cafe", "Un momento... aquí tienes.", True),
    ("store", "ありがとうございます。もう一つ買いたいです。", False),
    ("store", "ありがとうございます。ちょっと待ってください。", False),
    ("store", "ありがとうございます。袋もください。", False),
    ("store", "ありがとうございます。でも、間違っています。", False),
    ("store", "ありがとうございます。", True),
])
def test_a_visit_ends_on_a_customer_who_is_done(menu, line, ends):
    _, _, result = _play(menu, *(_PAID_CAFE if menu == "cafe" else _PAID_STORE), line)
    assert (result.ending is not None) == ends


def test_what_is_wanted_after_the_bill_is_asked_for_and_not_the_money_again():
    _, ruling, _ = _play("cafe", *_PAID_CAFE, "Con tarjeta, pero espera, quiero otra cosa.")
    assert ruling.stays == MORE and ruling.bill is None
    assert repair_reply(_logic("cafe"), ruling, "") == "Perfecto. ¿Qué más te pongo?"


def test_nobody_is_seen_off_who_is_not_done():
    logic = _logic("cafe")
    _, ruling, _ = _play("cafe", *_PAID_CAFE, "Gracias, pero quiero algo más.")
    problem = find_problem(logic, ruling, "¡Gracias a ti! ¡Hasta luego!", complete=True)
    assert problem is not None and problem.code == P_CLOSING
    assert find_problem(logic, ruling, "Claro, dime. ¿Qué más te pongo?", complete=True) is None
    assert keep_obedient(logic, ruling, "Claro. ¿Qué más te pongo? ¡Que tengas un buen día!") == "Claro. ¿Qué más te pongo?"
    _, ruling, _ = _play("cafe", *_PAID_CAFE, "Aquí tienes. Gracias.")
    assert not ruling.stays


@pytest.mark.parametrize("reply, off", [
    ("¡Hasta luego!", True), ("¡Que tengas un buen día!", True), ("Vuelve cuando quieras.", True), ("Have a nice day!", True),
    ("またお越しくださいませ。", True), ("お気をつけて。", True), ("Claro. ¿Qué más te pongo?", False), ("Buenos días. ¿Qué te pongo?", False),
    ("Espera, ahora mismo lo miro.", False), ("はい、かしこまりました。", False),
])
def test_what_sends_a_customer_off(reply, off):
    assert sends_off(reply) == off


@pytest.mark.parametrize("reply, line, ordered", [
    ("Un cruasán cuesta 1,80 €. ¿Te apetece?", "Sí, por favor.", True),
    ("Son 1,80 €. ¿Te apetece uno?", "Sí.", True),
    ("Cuesta 1,80 €. ¿Te lo pongo?", "Vale.", True),
    ("Cuesta 1,80 €. ¿Te lo pongo?", "No, gracias.", False),
    ("Cuesta 1,80 €.", "Vale, gracias.", False),
])
def test_a_yes_to_a_price_and_an_offer_takes_it(reply, line, ordered):
    state, _, _ = _play("cafe", ("¿Cuánto cuesta un cruasán?", reply), line)
    assert state.tab == ({"cruasan": 1} if ordered else {})


# A total that the character gives unasked is the bill where nothing else is open.
@pytest.mark.parametrize("reply, given", [
    ("Son 3,00 €, por favor.", True),
    ("El total es 3,00 €. ¿Quieres que te lo lleve?", True),
    ("Muy bien. El total es 3,00 €. ¿Quieres que te lo lleve a la mesa?", True),
    ("Son 3,00 €. ¿Con tarjeta o en efectivo?", True),
    ("Son 3,00 €. ¿Para llevar?", True),
    ("Son 3,00 €. ¿Te cobro?", True),
    ("Son 3,00 €. ¿Te parece bien?", True),
    ("Son 3,00 €. ¿Todo bien?", True),
    ("Son 3,00 €. ¿Algo más?", False),
    ("Son 3,00 €. ¿Quieres un cruasán?", False),
    ("Son 3,00 €. ¿Y para comer?", False),
    ("Son 3,00 €. ¿Quieres algo de comer?", False),
    ("Son 3,00 €. ¿Te traigo la cuenta?", False),
    ("Son 3,00 €. ¿Te pongo algo más, o te cobro?", False),
    ("Son 3,00 €. ¿Quieres que te traiga algo más?", False),
    ("Son 3,00 €. ¿Quieres que te lo ponga?", False),
    ("Son 3,00 €. ¿Está todo bien? ¿Quieres algo más?", False),
])
def test_when_a_total_counts_as_the_bill(reply, given):
    order = ("Un té y un café solo, por favor. ¿Tienes wifi?", "¡Marchando un té y un café solo! Sí, hay wifi.")
    before = [("Hola.", "¡Hola! ¿Qué te pongo?"), order, ("Nada más, gracias.", reply)]
    state, _, result = _play("cafe", *before, "Gracias, hasta luego.")
    assert (result.ending is not None) == given


@pytest.mark.parametrize("line", [
    "カードで。", "はい、カードで。", "カードでお願いします。", "現金で。", "はい、どうぞ。", "はい、以上です。", "これでお願いします。", "はい。", "Kaado de onegaishimasu.",
])
def test_a_total_that_was_told_is_not_told_again_to_somebody_who_pays_it(line):
    order = ("すみません、おにぎりを二つとお茶を一つください。", "はい、おにぎり二つとお茶でございますね。")
    _, ruling, _ = _play("store", order, ("以上です。", "合計460円でございます。以上でよろしいですか？"), line)
    assert ruling.bill is None
    assert "460円" not in repair_reply(_logic("store"), ruling, "")


@pytest.mark.parametrize("line, total", [
    ("すみません、お会計はいくらですか。", 460), ("お会計お願いします。", 460), ("合計をもう一度お願いします。", 460),
    # What it comes to has changed.
    ("カードで。あ、お水もください。", 570), ("いいえ、お水もください。", 570),
])
def test_and_it_is_where_it_is_asked_for_or_has_changed(line, total):
    order = ("すみません、おにぎりを二つとお茶を一つください。", "はい、おにぎり二つとお茶でございますね。")
    _, ruling, _ = _play("store", order, ("以上です。", "合計460円でございます。以上でよろしいですか？"), line)
    assert ruling.bill == total
