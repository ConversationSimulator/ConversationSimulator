# SPDX-License-Identifier: Apache-2.0
"""What the player asks for that is not on the menu, and what a reply may do with it.

Asked for a beer, the default model said "¡Perfecto! ¿Y algo para comer?": in 18
of 28 recorded visits the thing was taken for ordered, offered or given a price,
and it was never on the bill. The engine says that there is none, and the reply
is held to it.
"""
from __future__ import annotations

import functools
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import (
    begin_turn, check_reply, find_problem, finish_turn, initial_state, parse_logic, repair_reply,
)
from convsim_core.scenario_logic.bill import read_bill
from convsim_core.scenario_logic.bill_absent import absent_in, told_apart
from convsim_core.scenario_logic.bill_sells import sells_absent
from convsim_core.scenario_logic.engine import lint_lines

_PACK = Path(__file__).parents[3] / "packs" / "official" / "language-cafe" / "scenarios"
_FILES = {"cafe": "spanish_coffee.yaml", "store": "japanese_convenience_store.yaml"}


@functools.lru_cache(maxsize=None)
def _raw(menu):
    return (_PACK / _FILES[menu]).read_text(encoding="utf-8")


@functools.lru_cache(maxsize=None)
def _logic(menu):
    return parse_logic(yaml.safe_load(_raw(menu))["logic"])


@pytest.mark.parametrize("menu, line, tab, asked, ordered", [
    ("cafe", "Una cerveza, por favor.", {}, "cerveza", {}),
    ("cafe", "Quisiera un bocadillo de jamón, por favor.", {}, "bocadillos", {}),
    ("cafe", "¿Me pones un vino tinto?", {}, "vino", {}),
    ("cafe", "Una Coca-Cola, por favor.", {}, "Coca-Cola", {}),
    ("cafe", "Churros con chocolate, por favor.", {}, "churros", {}),
    ("cafe", "Un café con leche y una ensalada, por favor.", {}, "ensaladas", {"cafe_con_leche": 1}),
    ("cafe", "Un té y un vaso de agua, por favor.", {}, "", {"te": 1}),
    ("cafe", "¿Tienen cerveza?", {}, "cerveza", {}),
    ("cafe", "Una hamburguesa y un zumo de naranja, por favor.", {}, "hamburguesas", {"zumo": 1}),
    ("cafe", "Una manzanilla, por favor.", {}, "manzanilla", {}),
    ("cafe", "¿Cuánto cuesta una cerveza?", {}, "cerveza", {}),
    ("cafe", "¿Hay churros hoy?", {}, "churros", {}),
    ("cafe", "¿Te gusta la cerveza?", {}, "", {}),
    ("cafe", "Ayer tomé una cerveza en Sevilla.", {}, "", {}),
    ("cafe", "No quiero cerveza, gracias.", {}, "", {}),
    ("cafe", "Me encanta el vino español.", {}, "", {}),
    ("cafe", "Dos cervezas y un café solo, por favor.", {}, "cerveza", {"cafe_solo": 1}),
    ("cafe", "Cámbiame el café con leche por una cerveza.", {"cafe_con_leche": 1}, "cerveza", {}),
    ("cafe", "Mejor una cerveza.", {"cafe_con_leche": 1}, "cerveza", {}),
    ("cafe", "Un cortado o una cerveza, por favor.", {}, "cerveza", {}),
    ("cafe", "¿Y unas patatas fritas?", {}, "patatas", {}),
    ("cafe", "¿Patatas fritas?", {}, "patatas", {}),
    ("cafe", "Un capuchino, por favor.", {}, "capuchino", {}),
    ("cafe", "Un helado de chocolate.", {}, "helados", {}),
    ("cafe", "Un té helado, por favor.", {}, "", None),
    ("cafe", "Una tarta de manzana.", {}, "", {}),
    ("cafe", "A beer and a croissant, please.", {}, "beer", {"cruasan": 1}),
    ("cafe", "Hola, ¿tenéis algo de fruta?", {}, "fruta", {}),
    ("cafe", "Quiero una copa de vino blanco.", {}, "vino", {}),
    ("cafe", "¿Qué tipo de cervezas tienen?", {}, "cerveza", {}),
    ("cafe", "Una cerveza no, un té.", {}, "", {"te": 1}),
    ("cafe", "Un sándwich mixto y un cortado.", {}, "sándwiches", {"cortado": 1}),
    ("cafe", "Quita el cruasán y ponme unos churros.", {"cruasan": 1}, "churros", {}),
    ("cafe", "¿Me trae la cuenta y una cerveza?", {"te": 1}, "cerveza", {}),
    ("cafe", "Quiero una sopa.", {}, "sopa", {}),
    ("cafe", "Un chocolate caliente, por favor.", {}, "chocolate caliente", {}),
    ("cafe", "Me pone un refresco?", {}, "refrescos", {}),
    ("cafe", "Para mí una infusión.", {}, "infusiones", {}),
    ("cafe", "¿Dónde puedo tomar una cerveza por aquí?", {}, "", {}),
    ("cafe", "¿Qué cerveza me recomiendas?", {}, "cerveza", {}),
    ("cafe", "¿Me recomiendas algún vino?", {}, "vino", {}),
    ("cafe", "Un descafeinado, por favor.", {}, "descafeinado", {}),
    ("cafe", "Tiene cerveza sin alcohol?", {}, "cerveza", {}),
    ("store", "ビールを一つください。", {}, "ビール", {}),
    ("store", "カップラーメンをください。", {}, "カップラーメン", {}),
    ("store", "アイスクリームを一つお願いします。", {}, "アイスクリーム", {}),
    ("store", "パンを二つください。", {}, "パン", {}),
    ("store", "お茶とチョコレートをください。", {}, "チョコレート", {"tea": 1}),
    ("store", "ビールはありますか。", {}, "ビール", {}),
    ("store", "すみません、ビールはどこですか。", {}, "ビール", {}),
    ("store", "アイスコーヒーをください。", {}, "", {}),
    ("store", "コーヒーをアイスでください。", {}, "", None),
    ("store", "アイスをください。", {}, "アイスクリーム", {}),
    ("store", "ビールが好きです。", {}, "", {}),
    ("store", "昨日ビールを飲みました。", {}, "", {}),
    ("store", "コーラとおにぎりを二つください。", {}, "コーラ", {"onigiri": 2}),
    ("store", "コーヒー牛乳をください。", {}, "牛乳", {}),
    ("store", "ビールはいくらですか。", {}, "ビール", {}),
    ("store", "ビールは？", {}, "ビール", {}),
    ("store", "biiru o kudasai", {}, "ビール", {}),
    ("store", "ramen o kudasai", {}, "カップラーメン", {}),
    ("store", "サンドイッチとサラダをお願いします。", {}, "サラダ", {"sandwich": 1}),
    ("store", "カレーパンはありますか？", {}, "パン", {}),
    ("store", "ビールはいりません。", {}, "", {}),
    ("store", "お茶をビールに変えてください。", {"tea": 1}, "ビール", {}),
    ("store", "おにぎりとお茶、それからビールもお願いします。", {}, "ビール", {"onigiri": 1, "tea": 1}),
    ("store", "たばこをください。", {}, "たばこ", {}),
    ("store", "傘はありますか。", {}, "傘", {}),
    ("store", "唐揚げ弁当とコーラをください。", {}, "コーラ", {"bento": 1}),
    ("store", "ビールを探しています。", {}, "ビール", {}),
])
def test_what_a_line_asks_for_that_there_is_none_of(menu, line, tab, asked, ordered):
    order = _logic(menu).order

    def read(of):
        return read_bill(of, line, None, tab)

    said, absent = told_apart(order, line, read(order), read)
    assert ", ".join(item.label for item in absent) == asked
    assert not any(item.startswith("!") for item, _ in (*said.ordered, *said.unclear))
    if ordered is not None:
        assert dict(said.ordered) == ordered


# What the line asked for ("" where it asked for nothing of the kind), whether it
# asked for nothing else, the reply, and whether it sells what there is none of.
@pytest.mark.parametrize("menu, asked, alone, reply, sells", [
    ("cafe", "cerveza", True, "¡Un café con leche! ¿Y algo para comer?", True),
    ("cafe", "cerveza", True, "¡Perfecto! ¿Y algo para comer? Por ejemplo, un cruasán o una tarta de queso.", True),
    ("cafe", "bocadillo", True, "¡Perfecto! ¿Un bocadillo de jamón? Entonces te lo preparo. ¿Y para beber, algo más?", True),
    ("cafe", "bocadillo", True, "¿Un bocadillo de jamón? Entonces te lo preparo.", True),
    ("cafe", "vino tinto", True, "¡Claro! ¿Un vino tinto? ¿Qué te gustaría acompañar, por ejemplo, un croissant o una tortilla?", True),
    ("cafe", "vino tinto", True, "¿Un vino tinto? ¿Qué te gustaría acompañar?", True),
    ("cafe", "coca cola", True, "¡Perfecto! Una Coca-Cola. ¿Y para comer? ¿Quieres algo de postre?", True),
    ("cafe", "coca cola", True, "Una Coca-Cola. ¿Y para comer?", True),
    ("cafe", "churros", True, "¡Perfecto! ¿Y para beber, un café con leche o un té?", True),
    ("cafe", "ensalada", False, "¡Marchando un café con leche! ¿Y la ensalada? ¿Qué tipo de ensalada te gustaría?", True),
    ("cafe", "ensalada", False, "¡Marchando un café con leche! ¿Y la ensalada?", False),
    ("cafe", "cerveza", True, "No, en este café no tenemos cerveza. ¿Quieres un café con leche o un té?", False),
    ("cafe", "hamburguesa", False, "¡Un zumo de naranja natural! ¿Y la hamburguesa? No tenemos en el menú. ¿Quieres algo más?", False),
    ("cafe", "manzanilla", True, "¡Un café de manzanilla! ¿Te gustaría un cruasán también?", True),
    ("cafe", "", False, "¿Te gustaría una croqueta o un cruasán?", True),
    ("cafe", "", False, "¿Y algo para comer? ¿Por ejemplo, una croqueta?", True),
    ("cafe", "cerveza", True, "¡Marchando una cerveza!", True),
    ("cafe", "cerveza", True, "La cerveza cuesta 2 €.", True),
    ("cafe", "cerveza", True, "Sí, tenemos cerveza. ¿Quieres una?", True),
    ("cafe", "cerveza", True, "Sí, claro que tenemos.", True),
    ("cafe", "cerveza", True, "¡Claro! ¿Algo más?", True),
    ("cafe", "cerveza", True, "Enseguida.", True),
    ("cafe", "cerveza", True, "Lo siento, no tenemos cerveza, pero tenemos vino.", True),
    ("cafe", "cerveza", True, "¿Una cerveza bien fría?", True),
    ("cafe", "cerveza", False, "Un cortado y una cerveza. ¿Algo más?", True),
    ("cafe", "", False, "También tenemos churros y chocolate caliente.", True),
    ("cafe", "", False, "Te recomiendo las croquetas.", True),
    ("cafe", "", False, "¡Marchando unos churros!", True),
    ("cafe", "", False, "¿Quieres un bocadillo?", True),
    ("cafe", "", False, "Tengo una ensalada muy buena.", True),
    ("cafe", "", False, "El helado cuesta 2,50 €.", True),
    ("cafe", "", False, "¿Y para beber, un refresco?", True),
    ("cafe", "", False, "Prueba nuestra sopa.", True),
    ("cafe", "wine", True, "Sure! One glass of red wine coming up.", True),
    ("cafe", "", False, "We have beer and wine.", True),
    ("cafe", "", False, "Would you like a sandwich?", True),
    ("cafe", "cerveza", True, "Solo tenemos vino.", True),
    ("cafe", "churros", True, "¡Qué rico! Los churros están recién hechos.", True),
    ("cafe", "cerveza", True, "¿Qué cerveza prefieres?", True),
    ("cafe", "cerveza", True, "Lo siento, no tenemos cerveza. ¿Te pongo otra cosa?", False),
    ("cafe", "cerveza", True, "¡Ay, lo siento! Cerveza no tenemos. ¿Quieres un zumo?", False),
    ("cafe", "cerveza", True, "¿Una cerveza? Lo siento, no servimos alcohol. ¿Un café?", False),
    ("cafe", "cerveza", True, "¡Hola! Buenos días. No tenemos cerveza, pero sí café y té. ¿Qué te apetece?", False),
    ("cafe", "cerveza", True, "De eso no tenemos. Tenemos café, té y zumo.", False),
    ("cafe", "cerveza", True, "La cerveza no está en el menú.", False),
    ("cafe", "cerveza", True, "Aquí solo tenemos café, té y zumo. ¿Quieres un zumo?", False),
    ("cafe", "cerveza", True, "No, solo café. ¿Te apetece uno?", False),
    ("cafe", "cerveza", True, "Uy, cerveza no. ¿Un zumo de naranja?", False),
    ("cafe", "cerveza", True, "Me temo que no tenemos cerveza.", False),
    ("cafe", "cerveza", True, "Hay un bar al lado que tiene cerveza, pero aquí no. ¿Un café?", False),
    ("cafe", "bocadillo", True, "Lo siento, bocadillos no hacemos. ¿Una tostada con tomate?", False),
    ("cafe", "wine", True, "Sorry, we don't have wine. Would you like a coffee?", False),
    ("cafe", "wine", True, "I'm afraid we have no wine here.", False),
    ("cafe", "", False, "En Sevilla hay muy buen pescado.", False),
    ("cafe", "", False, "¿Te gusta la cerveza?", False),
    ("cafe", "", False, "Los domingos comemos paella en casa.", False),
    ("cafe", "", False, "Puedes probar los churros en la churrería de la esquina.", False),
    ("cafe", "", False, "Me encanta la paella de mi madre.", False),
    ("cafe", "", False, "No tenemos croquetas hoy.", False),
    ("cafe", "", False, "¿Quieres la tostada con jamón?", True),
    ("cafe", "", False, "Un café con leche y un cruasán. ¿Algo más?", False),
    ("cafe", "ensalada", False, "Un café con leche, marchando. Ensaladas no tenemos. ¿Algo más?", False),
    ("cafe", "cerveza", True, "¿Perdona? ¿Una cerveza? No tenemos.", False),
    ("cafe", "bier", True, "Leider haben wir kein Bier. Möchten Sie einen Kaffee?", False),
    ("cafe", "biere", True, "Désolé, nous n'avons pas de bière.", False),
    ("cafe", "", False, "En Madrid hay muchos bares de tapas.", False),
    ("cafe", "cerveza", True, "No, no vendemos cerveza aquí.", False),
    ("cafe", "cerveza", True, "Ay, no, cerveza no hay.", False),
    ("cafe", "", False, "Muchos turistas vienen después de tomar churros.", False),
    ("cafe", "cerveza", True, "Vaya, de eso no hay. ¿Un té?", False),
    ("store", "ビール", True, "おはようございます、ビールはごく普通の商品でございますが、こちらの店ではビールをお扱いしておりません。何か他のものが必要ですか？", False),
    ("store", "カップラーメン", True, "おはようございます。カップラーメンは、こちらのカウンターにあります。どうぞ。", True),
    ("store", "アイスクリーム", True, "すみません、アイスクリームはお売りしておりません。ごめんなさい。", False),
    ("store", "パン", True, "おはようございます。パンはカウンターにあるかと思いますが、ご希望の種類はありますか？", True),
    ("store", "", False, "はい、ご注文の合計はございますか？パンを二つで320円です。", True),
    ("store", "チョコレート", False, "すみません、お茶は左壁の冷蔵庫にあります。チョコレートは申し訳ありませんが、こちらでは販売しておりません。", False),
    ("store", "ビール", True, "はい、ビールを一つですね。", True),
    ("store", "ビール", True, "かしこまりました。", True),
    ("store", "ビール", True, "カウンターにありますよ。どうぞ。", True),
    ("store", "ビール", True, "申し訳ございません、ビールは置いておりません。ほかにございますか？", False),
    ("store", "ビール", True, "ビールですか？申し訳ございません、置いておりません。", False),
    ("store", "ビール", True, "ビールは250円でございます。", True),
    ("store", "ビール", True, "はい。申し訳ございません、ビールはございません。", False),
    ("store", "", False, "アイスクリームもございます。", True),
    ("store", "", False, "ご一緒にサラダはいかがですか。", True),
    ("store", "", False, "おにぎりとお茶ですね。", False),
    ("store", "", False, "ビールはお好きですか。", False),
    ("store", "ビール", True, "ビールは売り切れです。", False),
    ("store", "ビール", True, "いらっしゃいませ。あいにく、ビールはございません。お茶はいかがですか。", False),
    ("store", "コーラ", False, "はい、おにぎりを二つ。コーラは申し訳ございませんが、ございません。", False),
    ("store", "コーラ", False, "おにぎりを二つとコーラを一つですね。", True),
    ("store", "パン", True, "パンは、駅前のお店にございます。", False),
    ("store", "ビール", True, "ビールはこちらにはないです。お茶はいかがですか。", False),
    ("store", "ビール", True, "ありがとうございます。ビールは取り扱いがございません。", False),
    ("store", "カップラーメン", True, "ごめんなさい、カップラーメンはお持ちしておりません。他に何かお探しですか？", False),
    ("store", "ビール", True, "ビールは作っていません。", False),
])
def test_a_reply_does_not_sell_what_there_is_none_of(menu, asked, alone, reply, sells):
    order = _logic(menu).order
    items = tuple(item.id for item in absent_in(order, asked)) if asked else ()
    assert bool(items) == bool(asked)
    assert (sells_absent(order, reply, items, alone) is not None) == sells


def _play(menu, exchanges):
    """The rulings on these exchanges, and each reply as the player sees it."""
    logic = _logic(menu)
    state = initial_state(logic)
    out = []
    for turn, (line, reply) in enumerate(exchanges, 1):
        ruling = begin_turn(logic, state, line, turn)
        shown = repair_reply(logic, ruling, reply)
        assert check_reply(logic, ruling, shown, complete=True) is None, shown
        out.append((ruling, shown))
        state = finish_turn(logic, state, ruling, shown, None, turn).state
    return out


def test_a_beer_is_refused_and_is_not_on_the_bill():
    (beer, shown), (bill, _) = _play("cafe", [
        ("Una cerveza, por favor.", "¡Perfecto! ¿Y algo para comer? Por ejemplo, un cruasán o una tarta de queso."),
        ("¿Cuánto es?", "Todavía no has pedido nada."),
    ])
    assert [item.label for item in beer.absent] == ["cerveza"] and beer.ordered == () and "ordered" not in beer.moves
    assert shown == beer.fallback == "Aquí no servimos cerveza, lo siento. ¿Qué otra cosa te pongo?"
    assert any(line.startswith("The customer's line below asks for: cerveza. That is not on the menu") for line in beer.lines)
    assert bill.on_bill == () and bill.bill is None


def test_what_there_is_goes_on_the_bill_beside_what_there_is_not():
    (both, shown), (bill, _) = _play("cafe", [
        ("Un café con leche y una ensalada, por favor.", "¡Marchando un café con leche! ¿Y la ensalada? ¿Qué tipo de ensalada te gustaría?"),
        ("La cuenta, por favor.", "Son 1,80 €."),
    ])
    assert dict(both.on_bill) == {"cafe_con_leche": 1}
    # What was right is kept, and what is missing is said.
    assert shown.startswith("¡Marchando un café con leche!") and "ensaladas" in shown and "tipo" not in shown
    assert bill.bill == 1.8


def test_a_reply_that_says_so_itself_is_left_as_it_is():
    said = "No, en este café no tenemos cerveza. ¿Quieres un café con leche o un té?"
    (_, shown), (tea, _) = _play("cafe", [("¿Tienen cerveza?", said), ("Un té, entonces.", "¡Perfecto! Un té.")])
    assert shown == said and dict(tea.on_bill) == {"te": 1}


def test_and_so_it_is_in_the_shop():
    (ramen, shown), _ = _play("store", [
        ("カップラーメンをください。", "おはようございます。カップラーメンは、こちらのカウンターにあります。どうぞ。"),
        ("お茶をください。", "お茶をお一つですね。"),
    ])
    assert [item.label for item in ramen.absent] == ["カップラーメン"]
    assert "カップラーメンはございません" in shown and "カウンター" not in shown


def test_what_nobody_asked_for_is_not_offered_either():
    logic = _logic("cafe")
    ruling = begin_turn(logic, initial_state(logic), "Hola, ¿qué me recomiendas?", 1)
    assert ruling.absent == ()
    assert check_reply(logic, ruling, "¿Te gustaría una croqueta o un cruasán?") is not None
    assert check_reply(logic, ruling, "¿Te gustaría un cruasán?") is None


# What a line wants none of may be something there never was: such a line once had no ruling at all.
@pytest.mark.parametrize("menu, lines, named, bill", [
    ("cafe", ["No quiero cerveza."], "cerveza", {}),
    ("cafe", ["Un té y un cruasán.", "No, no quiero churros, gracias."], "churros", {"te": 1, "cruasan": 1}),
    ("cafe", ["Un té.", "Quita la cerveza."], "cerveza", {"te": 1}),
    ("cafe", ["Un té.", "Cancela la pizza."], "pizza", {"te": 1}),
    ("cafe", ["No quiero cerveza, un zumo."], "cerveza", {"zumo": 1}),
    ("cafe", ["Un té.", "No quiero nada de helado ni pizza."], "pizza", {"te": 1}),
    ("store", ["ビールはいりません。"], "ビール", {}),
    ("store", ["お茶をください。", "たばこはいりません。"], "たばこ", {"tea": 1}),
    ("store", ["お茶をください。", "ビールはやめます。"], "ビール", {"tea": 1}),
    ("store", ["ビールじゃなくて、お茶をください。"], "ビール", {"tea": 1}),
])
def test_what_is_wanted_none_of_need_not_be_on_the_menu(menu, lines, named, bill):
    logic, state = _logic(menu), None
    state = initial_state(logic)
    for turn, line in enumerate(lines, 1):
        ruling = begin_turn(logic, state, line, turn)
        state = finish_turn(logic, state, ruling, "¿Algo más?" if menu == "cafe" else "ほかにございますか？").state
    assert dict(ruling.on_bill) == bill and ruling.absent == ()
    assert any("want none of this" in told and named in told for told in ruling.lines)
    offers = f"¿Te pongo {named}?" if menu == "cafe" else f"{named}はいかがですか？"
    assert find_problem(logic, ruling, offers) is not None


# A line that asks for something, the reply, and whether it says over something else as what was asked for.
@pytest.mark.parametrize("line, reply, wrong", [
    ("Un té, por favor.", "¡Un café con leche! ¿Quieres un cruasán también?", True),
    ("Un té, por favor.", "¡Perfecto! Un café con leche.", True),
    ("Un té, por favor.", "¡Marchando! Un zumo de naranja. ¿Y para comer, una tostada?", True),
    ("Una cerveza, por favor.", "¡Un café con leche! ¿Quieres un cruasán también?", True),
    ("Una cerveza, por favor.", "Un café con leche.", True),
    ("Un té, por favor.", "¡Un té! ¿Quieres un cruasán también?", False),
    ("Un té, por favor.", "¡Perfecto! Un té.", False),
    ("Un té, por favor.", "¡Un té! ¡Un cruasán! ¿Te apetece?", False),
    ("Un té, por favor.", "¡Un cruasán! ¿Te apetece? El té ya va.", False),
    ("Un té, por favor.", "¿Un cruasán también?", False),
    ("Un té. ¿Y qué hay de comer?", "¡Un cruasán! ¿Y el té, con leche?", False),
    ("Un té. ¿Qué me recomiendas para comer?", "¡Una napolitana! ¿Te la pongo?", False),
    ("Un cruasán. ¿Y para beber?", "¡Un café con leche! ¿Te lo pongo?", False),
    ("¿Qué me recomiendas?", "¡Un café con leche! ¿Quieres un cruasán también?", False),
    ("Hola.", "¡Un café con leche! ¿Quieres un cruasán también?", False),
    ("Una cerveza, por favor.", "No tenemos cerveza. ¿Un café con leche?", False),
    ("Una cerveza, por favor.", "Lo siento, cerveza no. ¡Un café con leche! ¿Quieres uno?", False),
    ("Un té y un cruasán.", "¡Un cruasán! ¿Algo más?", False),
    ("Un té y un cruasán.", "¡Un té! ¿El cruasán lo quieres caliente?", False),
    ("Un té, por favor.", "¡Un té verde! ¿Quieres un cruasán?", False),
    ("Un té, por favor.", "Un té y una magdalena. ¿Algo más?", True),
    ("Un té, por favor.", "Marchando ese té. Un cruasán iría muy bien con él. ¿Te pongo uno?", False),
    ("Una tostada, por favor.", "¡Una tostada con tomate! ¿Y para beber, un zumo?", False),
    ("Dos tés, por favor.", "¡Dos cafés con leche! ¿Algo de comer?", True),
])
def test_another_thing_said_over_is_not_what_was_asked_for(line, reply, wrong):
    logic = _logic("cafe")
    assert (check_reply(logic, begin_turn(logic, initial_state(logic), line, 1), reply, complete=True) is not None) == wrong


@pytest.mark.parametrize("line, fine", [
    ("Lo siento, no tenemos {items}. ¿Te pongo otra cosa?", True),
    ("¿Te pongo {items}?", False),
    ("Muy bien, ¿algo más?", False),
])
def test_the_scenarios_own_line_has_to_say_that_there_is_none(line, fine):
    raw = yaml.safe_load(_raw("cafe"))["logic"]
    assert lint_lines(parse_logic(raw)) == []
    raw["order"]["lines"]["not_on_menu"] = [line]
    try:
        found = [problem for problem in lint_lines(parse_logic(raw)) if "not_on_menu" in problem]
    except ValueError as error:
        found = [str(error)]
    assert (found == []) == fine, found
