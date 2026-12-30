# SPDX-License-Identifier: Apache-2.0
"""What people ask for at a counter, and this one does not have: "una cerveza", where the menu has coffee.

The menu is all there is, and a model does not keep to it. Asked for a beer it
says "¡Marchando una cerveza!", and the beer is on no bill. So the food and
drink that people order is known here by name. What of it the menu does not
have is read as an item that cannot be had: the player's line is then read for
it as it is for any other item. ``bill_sells.py`` holds the reply to it.
"""
from __future__ import annotations

import functools
import unicodedata
from dataclasses import replace
from typing import TYPE_CHECKING, Callable, Collection, Dict, List, Pattern, Sequence, Tuple

from . import patterns as re
from .bill_families import with_families
from .bill_kana import ITEM_MARK, compact, is_japanese, longer_name
from .bill_names import ABSENT, WHICH, Named, is_absent, items_named, name_pattern
from .bill_spaced import CONTAINER, flat, take_count, what_kind
from .model import Order, OrderItem
from .text import CJK, fold, is_question, split_sentences, straighten

if TYPE_CHECKING:
    from .bill import BillRead

#: What to call it, and the names it goes by. The plural is found as well.
#: Water is not here: a glass of it is had for nothing.
_ORDERED: Dict[str, str] = {
    # Spanish
    "cerveza": "cerveza, cervecita, birra, caña",
    "vino": "vino, vino tinto, vino blanco, vino rosado, vino de la casa, tinto de verano",
    "sangría": "sangría", "vermut": "vermut, vermú", "cava": "cava", "champán": "champán, champaña", "sidra": "sidra",
    "licores": "licor, chupito, whisky, güisqui, ginebra, gin tonic, gintonic, vodka, cubata, orujo",
    "cócteles": "cóctel, cubalibre, mojito, piña colada",
    "refrescos": "refresco, gaseosa, tónica, aquarius, nestea",
    "Coca-Cola": "coca cola, cocacola, coca", "Fanta": "fanta", "Pepsi": "pepsi", "Sprite": "sprite",
    "limonada": "limonada", "horchata": "horchata", "batidos": "batido, licuado", "granizados": "granizado",
    "infusiones": "infusión", "manzanilla": "manzanilla", "poleo": "poleo, poleo menta",
    "capuchino": "capuchino, cappuccino, capuccino", "carajillo": "carajillo", "descafeinado": "descafeinado",
    "frapuchino": "frapuchino, frappuccino, frapuccino, frappé", "chocolate caliente": "chocolate caliente, chocolate a la taza",
    "Cola Cao": "cola cao, colacao, nesquik",
    "bocadillos": "bocadillo, bocata, montadito, pulguita", "sándwiches": "sándwich, sándwich mixto, emparedado",
    "hamburguesas": "hamburguesa", "perritos calientes": "perrito caliente", "pizza": "pizza",
    "ensaladas": "ensalada, ensaladilla, ensaladilla rusa", "sopa": "sopa, caldo", "croquetas": "croqueta",
    "empanadas": "empanada, empanadilla", "patatas": "patatas bravas, patatas fritas, papas fritas",
    "aceitunas": "aceituna", "calamares": "calamares", "gambas": "gamba", "jamón": "jamón, jamón serrano, jamón ibérico",
    "chorizo": "chorizo", "paella": "paella", "gazpacho": "gazpacho, salmorejo", "pasta": "espaguetis, macarrones",
    "pollo": "pollo", "pescado": "pescado", "albóndigas": "albóndiga", "tapas": "tapa", "tacos": "taco, burrito",
    "huevos": "huevo, huevo frito, huevo revuelto",
    "churros": "churro, chocolate con churros", "donuts": "donut, dónut, rosquilla", "galletas": "galleta", "bizcocho": "bizcocho",
    "helados": "helado", "flan": "flan", "yogur": "yogur, yogurt", "torrijas": "torrija", "ensaimadas": "ensaimada",
    "bollos": "bollo", "tortitas": "tortita, panqueque", "gofres": "gofre", "crepes": "crepe", "pasteles": "pastel",
    "cereales": "cereales", "fruta": "fruta, macedonia, plátano", "chicles": "chicle", "caramelos": "caramelo",
    "palmeras": "palmera", "porras": "porra", "buñuelos": "buñuelo", "natillas": "natillas", "arroz con leche": "arroz con leche",
    "crema catalana": "crema catalana", "tiramisú": "tiramisú", "roscón": "roscón", "berlinas": "berlina", "milhojas": "milhojas",
    "boquerones": "boquerones", "anchoas": "anchoa", "pulpo": "pulpo", "morcilla": "morcilla", "salchichas": "salchicha",
    "lentejas": "lentejas", "cocido": "cocido", "pimientos": "pimientos de padrón, pimiento", "queso manchego": "queso manchego, tabla de quesos",
    # English
    "beer": "beer, lager, pint", "wine": "wine, red wine, white wine", "cider": "cider",
    "cocktails": "cocktail, martini, whiskey, gin and tonic", "soda": "soda, soft drink", "Coke": "coke, diet coke",
    "lemonade": "lemonade", "smoothies": "smoothie", "milkshakes": "milkshake", "hot chocolate": "hot chocolate, cocoa",
    "lattes": "latte", "mochas": "mocha, macchiato, flat white", "decaf": "decaf",
    "sandwiches": "sandwich, toastie", "burgers": "burger, hamburger, cheeseburger", "hot dogs": "hot dog",
    "fries": "fries, french fries", "salads": "salad", "soup": "soup", "cookies": "cookie, biscuit",
    "muffins": "muffin, cupcake", "doughnuts": "doughnut", "brownies": "brownie", "bagels": "bagel",
    "pancakes": "pancake", "waffles": "waffle", "ice cream": "ice cream", "yoghurt": "yoghurt",
    "spaghetti": "spaghetti", "noodles": "noodles", "sushi": "sushi", "candy": "candy, chewing gum", "cigarettes": "cigarette",
    # French
    "bière": "bière", "vin": "vin, vin rouge, vin blanc, vin rosé", "cidre": "cidre", "limonade": "limonade",
    "chocolat chaud": "chocolat chaud", "salade": "salade", "soupe": "soupe", "frites": "frites",
    "croque-monsieur": "croque monsieur, croque madame", "crêpes": "crêpe", "gaufres": "gaufre", "glace": "glace",
    "éclairs": "éclair", "macarons": "macaron", "brioche": "brioche", "pain au chocolat": "pain au chocolat",
    "quiche": "quiche", "omelette": "omelette",
    # German
    "Bier": "bier, pils, weizen", "Wein": "wein, rotwein, weißwein", "heiße Schokolade": "heiße schokolade",
    "Salat": "salat", "Suppe": "suppe", "Pommes": "pommes, pommes frites", "Brezeln": "brezel, breze", "Brötchen": "brötchen, semmel",
    "Eis": "eis", "Kekse": "keks", "Pfannkuchen": "pfannkuchen", "Waffeln": "waffel", "Bratwurst": "bratwurst, currywurst",
    "Schnitzel": "schnitzel",
    # Japanese
    "ビール": "ビール, 生ビール, 缶ビール, biiru", "お酒": "お酒, 日本酒, 焼酎, ワイン, チューハイ, ウイスキー, 梅酒, osake, nihonshu",
    "コーラ": "コーラ, コカコーラ, コカ・コーラ, koora", "ジュース": "ジュース, オレンジジュース, りんごジュース, juusu",
    "サイダー": "サイダー, ソーダ", "牛乳": "牛乳, コーヒー牛乳, gyuunyuu", "カフェラテ": "カフェラテ, カフェオレ, ラテ", "ココア": "ココア",
    "カップラーメン": "カップラーメン, カップ麺, カップめん, カップヌードル, ラーメン, インスタントラーメン, raamen, ramen",
    "うどん": "うどん, udon", "そば": "お蕎麦, 蕎麦, ざるそば, 焼きそば, やきそば", "お寿司": "お寿司, 寿司, 巻き寿司, osushi, sushi",
    "おでん": "おでん, oden", "焼き鳥": "焼き鳥, やきとり, yakitori", "コロッケ": "コロッケ, korokke",
    "ハンバーガー": "ハンバーガー, hanbaagaa", "ホットドッグ": "ホットドッグ, アメリカンドッグ", "フライドチキン": "フライドチキン",
    "ピザ": "ピザ, ピザまん, piza", "カレー": "カレー, カレーライス, karee",
    "パン": "パン, メロンパン, あんパン, カレーパン, 食パン, 菓子パン, クリームパン", "ケーキ": "ケーキ, ホットケーキ, チーズケーキ, keeki",
    "アイスクリーム": "アイスクリーム, アイス, ソフトクリーム, aisukuriimu", "チョコレート": "チョコレート, チョコ, 板チョコ, chokoreeto",
    "お菓子": "お菓子, 菓子, okashi", "ポテトチップス": "ポテトチップス, ポテチ, ポテト, フライドポテト", "クッキー": "クッキー", "プリン": "プリン",
    "お団子": "お団子, 団子, だんご, dango", "おせんべい": "おせんべい, せんべい, 煎餅, senbei", "ヨーグルト": "ヨーグルト",
    "サラダ": "サラダ, sarada", "お味噌汁": "お味噌汁, 味噌汁, スープ", "ガム": "ガム", "飴": "飴, キャンディ, キャンディー",
    "バナナ": "バナナ, banana", "たばこ": "たばこ, タバコ, 煙草, tabako", "傘": "傘, ビニール傘", "雑誌": "雑誌", "新聞": "新聞",
    "紅茶": "紅茶, ミルクティー, レモンティー, koucha", "ウーロン茶": "ウーロン茶, 烏龍茶, uuroncha", "ほうじ茶": "ほうじ茶, 麦茶, 抹茶",
    "スポーツドリンク": "スポーツドリンク, ポカリ, アクエリアス", "丼": "牛丼, カツ丼, 親子丼, 天丼", "納豆": "納豆, nattou", "お餅": "お餅, 大福, どら焼き",
    "シュークリーム": "シュークリーム, エクレア", "ソーセージ": "ソーセージ, フランクフルト", "枝豆": "枝豆, edamame",
    "切手": "切手", "電池": "電池, 乾電池", "マスク": "マスク", "歯ブラシ": "歯ブラシ",
}
#: "アイスコーヒー" is a coffee, "パンフレット" no bread, and "コーヒーをアイスで" asks for no ice cream.
_KANA_BOUNDS = {
    "パン": r"(?<![ァ-ヺー]){}(?![ァ-ヺー])",
    "アイス": r"{}(?=を(?!入)|は(?:あり|ござ|どこ|売)|が(?:ほし|欲し|食べ|あり)|(?:くだ|下)さい|[一二三四五六七八九十0-9]+[つ個])",
}
#: What a name after it only says more of: "bocadillo de jamón", "churros con chocolate".
_MADE_OF = re.compile(r"(?:^|[^a-z])(?:de|del|con|al|a la|sin|of|with|without|au|aux|du|mit|ohne)(?: (?:el|la|los|las|the))? $")
_FROM = re.compile(
    rf"(?:^|[^a-z])(?:{CONTAINER}|latas?|bolsas?|paquetes?|docenas?|media docena|par|poco|tipos?|clases?|algo|mas|cans?|bags?|packs?"
    r"|kinds?|sorts?|types?|bit|couple|un[oa]?|otr[oa]|dos|tres|cuatro) (?:de|of|of the) $"
)
#: Asks whether there is any, or where it is.
_HAS = re.compile(
    r"(?<![a-z'])(?:tiene[ns]?|teneis|hay|quedan?|venden?|vendeis|sirven?|servis|ponen|poneis|hacen|haceis|ofrecen?|esta|estan"
    r"|(?:me|nos) (?:recomiendas?|recomendais|recomiendan|aconsejas?)|(?:do|would|can) you recommend"
    r"|do you (?:have|sell|serve|do|make)|have you got|is there|are there|got any|avez vous|vous avez|y a t il|haben sie|gibt es)(?![a-z'])"
)
#: "¿Qué bar me recomiendas para una cerveza?"
_WHERE = re.compile(r"(?<![a-z'])(?:bar|bares|sitios?|lugar(?:es)?|restaurantes?|donde|where|place|pub)(?![a-z'])")
_KANA_HAS = re.compile(
    r"(?:あり|ござい|売って(?:い)?|置いて(?:い)?|扱って(?:い)?)ます(?:か|でしょうか|[?？])|ある(?:か|の|[?？])|ありませんか|どこ|どちらに|探して"
)
_PRICE = re.compile(
    r"(?<![a-z'])(?:cuanto|precio|que (?:cuestan?|valen?)|a como|how much|what (?:does|do|is|are) .* cost|combien|wie ?viel)(?![a-z'])"
)
_KANA_PRICE = re.compile(r"いくら|幾ら|値段|価格|何円")
#: "¿Y cerveza?", "¿una cerveza?": no more than the name.
_ONLY_THAT = re.compile(r"^(?: (?:[¿?¡!,.…]|y|e|o|u|ni|and|or|et|und|oder|entonces|pues|perdon|perdona|perdone|disculpa|por favor|please|hola|algo de))* $")
_KANA_ONLY_THAT = re.compile(rf"^(?:すみません|あの|じゃあ|では|それと|あと|、|。)*{ITEM_MARK}(?:{ITEM_MARK}|と|や|、)*(?:は|って)?[?？。]*$")
#: Not here: "en el bar de al lado".
ELSEWHERE = re.compile(
    r"(?<![a-z'])(?:(?:en|de) (?:el|la|los|las|otr[oa]s?|algun|alguna|un|una) (?:[a-z]+ )?(?:bar|bares|restaurantes?|mercados?|supermercados?|tiendas?|calles?"
    r"|barrios?|ciudad|centro|esquina|plaza|terrazas?|sitios?|lugar(?:es)?|panaderias?|churrerias?|heladerias?|pastelerias?)|al lado|enfrente|aqui cerca"
    r"|por (?:aqui|alli|la zona)|en (?:casa|verano|navidad|espana)|(?:the )?(?:bar|pub|shop|place|restaurant|supermarket)s? (?:next|around|across|down|nearby)"
    r"|next door|around the corner|across the|down the (?:road|street)|nearby|elsewhere|at home)(?![a-z'])"
)
#: "En Madrid". What is "de Rioja" may well be had here.
IN_A_TOWN = re.compile(r"\b(?:[Ee]n|[Ii]n|[Àà]) (?!Café\b)[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+")
#: What joins a thing on the menu to what it has in it: "la tortilla tiene huevo", "does the croissant come with ham".
_HAS_IN_IT = (
    r"(?:no )?(?:tienen?|llevan?|contienen?|traen?|van? con|vienen? con|incluyen?|saben? a|(?:esta|estan) hech[oa]s? (?:de|con)"
    r"|se hacen? con|has|have|contains?|comes? with|includes?|(?:is|are) made (?:of|with))"
)
_HOLDS = re.compile(rf"^(?: (?:tambien|ya|normalmente|siempre|also))* {_HAS_IN_IT}(?: (?:[a-z']+|,)){{0,6}} $")
#: ...with a stop before it, where the first is one that is there: "la tortilla, ¿tiene huevo?".
_HOLDS_AFTER = re.compile(rf"^(?: (?:,|¿))+ {_HAS_IN_IT}(?: (?:[a-z']+|,)){{0,6}} $")
_THE_ONE = re.compile(r"(?<![a-z'])(?:el|la|los|las|the|est[ea]|es[ea]|est[oa]s|es[oa]s|vuestr[oa]s?|su|tu) $")
#: ...or to what it is: "una magdalena es un muffin".
_IS = re.compile(r"^(?: (?:tambien|ya|also))* (?:no )?(?:es|son|seria|(?:se )?parecen?|is|are|means?|significa|quiere decir)(?: [a-z']+){0,5} $")
#: The other way round: "¿tiene huevo la tortilla?", "¿hay jamón en el cruasán?".
_HOLDS_FIRST = re.compile(rf"(?: |^)(?:{_HAS_IN_IT}|hay|ponen|ponei?s|echan|echai?s|is there|are there|there is|there's)(?: (?:[a-z']+|,)){{0,4}} $")
_OF_THAT = re.compile(r"^(?: (?:en|dentro de|in))?(?: (?:el|la|los|las|the|es[ea]|est[ea]|vuestr[oa]|nuestr[oa]|your|our))+ $")
_COMPARES = re.compile(r"(?<![a-z'])(?:diferencias?|difference|lo mismo|the same|igual que)(?![a-z'])")
#: Asks what a thing on the menu is, or has in it: all of that is then said of it.
_WHAT_IT_IS = re.compile(
    r"(?<![a-z'])(?:que (?:es|son|llevan?|tienen?|contienen?|traen?|ingredientes)|(?:de|con|a) que (?:es|son|esta|sabe|va|viene|se hace)|como (?:es|son)"
    r"|ingredientes?|alergenos?|alergi[a-z]+|intoleran[a-z]+|vegan[oa]s?|vegetarian[oa]s?|what(?:'s| is| are| does)|made of|ingredients?|allerg[a-z]+)(?![a-z'])"
)
#: "¿Tiene huevo?", "¿lleva jamón?", of what the talk is of: what is had in things, and seldom by itself.
_ASKED_OF_IT = re.compile(
    r"^(?: (?:[¿,]|y|pero|o|ah|oh|perdona|perdone|perdon|disculpa|oye|and|but|sorry))*"
    r" (?:no )?(?:tiene|lleva|contiene|trae|hay|does it (?:have|contain)|is there|has it got)(?: (?:algo de|algun|any|some))? $"
)
_PARTS = frozenset(ABSENT + fold(label) for label in ("huevos", "jamón", "pollo", "pescado", "gambas", "chorizo", "fruta", "anchoas", "salchichas", "pasta", "licores"))
_NOT_THAT = re.compile(r"(?<![a-z'])(?:no (?:quiero|queria|me|es|soy|bebo|como|tomo)|sin|nada de|not|without|don't (?:want|like))(?![a-z'])")


#: What a serving is of, right after it.
_SERVING_OF = re.compile(r"\s*(?:de|of)\s+(?:(?:el|la|los|las|the)\s+)?")


def _as_said(text: str) -> str:
    """``text`` folded, with "Coca-Cola" in two words. A position in it is one in the folded text."""
    return re.sub(r"(?<=[a-z])-(?=[a-z])", " ", fold(text))


@functools.lru_cache(maxsize=16)
def missing(order: Order) -> Tuple[Tuple[OrderItem, Tuple[Tuple[str, Pattern[str]], ...]], ...]:
    """What people order that is not on the menu of ``order``, and how to find each of its names."""
    menu = {fold(name) for item in order.items for name in (item.label, *item.phrases)}
    words = {word for name in menu for word in name.split()}
    known = [name_pattern(name) for name in menu]
    out: List[Tuple[OrderItem, Tuple[Tuple[str, Pattern[str]], ...]]] = []
    for label, listed in _ORDERED.items():
        names: List[Tuple[str, Pattern[str]]] = []
        for name in listed.split(", "):
            folded = fold(name)
            if CJK.search(folded):
                if not any(folded in other for other in menu):
                    bounds = _KANA_BOUNDS.get(name, "{}(?![ァ-ヺー])" if re.search(r"[ァ-ヺー]$", folded) else "{}")
                    names.append((name, re.compile(bounds.replace("{}", re.escape(folded)))))
            elif not any(pattern.search(folded) for pattern in known) and (" " in folded or folded not in words):
                names.append((name, name_pattern(name)))
        if names:
            item = OrderItem(id=ABSENT + fold(label), label=label, price=0.0, phrases=tuple(name for name, _ in names))
            out.append((item, tuple(names)))
    return tuple(out)


def absent_in(order: Order, text: str, asked: Collection[str] = ()) -> Tuple[OrderItem, ...]:
    """What ``text`` names of the things people order and the menu does not have, each with the names it is said by.

    Not what a name on the menu goes on with, nor what another thing is made
    of: "tarta de manzana" and "té helado" are kinds of what there is, and
    "un bocadillo de jamón" is no ham. What is in ``asked`` (ids) is found
    there as well: "un café de manzanilla", to somebody who asked for
    camomile.
    """
    folded = _as_said(text)
    found: List[Tuple[int, int, OrderItem, str]] = []
    for item, names in missing(order):
        for name, pattern in names:
            found.extend((m.start(), m.end(), item, name) for m in pattern.finditer(folded))
    if not found:
        return ()
    # "Una tapa de tortilla" is a tortilla, and "una tapa de jamón" is ham.
    starts = {name.start for name in items_named(order, folded)} | {start for start, *_ in found}
    of = {end: _SERVING_OF.match(folded, end) for _, end, _, name in found if name == "tapa"}
    found = [each for each in found if (serving := of.get(each[1])) is None or serving.end() not in starts]
    taken = bytearray(len(folded) + 1)
    ends = set()
    for name in items_named(order, folded):
        if not any(start <= name.start and name.end <= end and end - start > name.end - name.start for start, end, *_ in found):
            taken[name.start: name.end] = b"\1" * (name.end - name.start)
            ends.add(name.end)
    said: Dict[str, Tuple[int, OrderItem, List[str]]] = {}
    for start, end, item, called in sorted(found, key=lambda each: (each[0] - each[1], each[0])):
        before = folded[:start]
        if any(taken[start:end]):
            continue
        if item.id not in asked and not CJK.search(called):
            if start - 1 in ends and before.endswith(" "):
                continue
            if _MADE_OF.search(before) is not None and _FROM.search(before) is None:
                continue
        taken[start:end] = b"\1" * (end - start)
        first, _, names_said = said.setdefault(item.id, (start, item, []))
        said[item.id] = (min(first, start), item, names_said)
        if called not in names_said:
            names_said.append(called)
    return tuple(replace(item, phrases=tuple(names)) for _, item, names in sorted(said.values(), key=lambda each: each[0]))


#: What says of what a thing is, right after its name.
_OF_WHAT = re.compile(r"\s+(?:de|con|of|with|al|a)\s+(?:(?:la|el|los|las)\s+)?[a-z']+")


def kinds_in(order: Order, text: str) -> Tuple[OrderItem, ...]:
    """What ``text`` names that is another kind of something on the menu: "tarta de manzana" where that has cheesecake, "アイスコーヒー".

    Only where the menu says of what its own is. "Un cruasán de chocolate" may
    well be one of the croissants.
    """
    written = " ".join(unicodedata.normalize("NFC", straighten(text)).split())
    folded = fold(written)
    if len(folded) != len(written):
        written = folded
    kinds: Dict[str, OrderItem] = {}

    def add(of: OrderItem, what: str, label: str) -> None:
        key = f"{ABSENT}{of.id} {what}"
        if key not in kinds:
            kinds[key] = OrderItem(id=key, label=label, price=0.0, phrases=(label,))
        elif label not in kinds[key].phrases:
            kinds[key] = replace(kinds[key], phrases=(*kinds[key].phrases, label))

    if is_japanese(order, folded):
        for name in compact(order, folded)[1]:
            if name.other:
                label = longer_name(folded, name)
                add(name.item, label, label)
        return tuple(kinds.values())
    named = with_families(order, folded)
    for name, until in zip(named, [*(name.start for name in named[1:]), len(folded)]):
        if order.item(name.item.id) is None:
            continue  # "café", which several share: "el café de Colombia" is talk
        rest = folded[name.end: until]  # "una tostada con café con leche" is two things
        what, said = what_kind(name.item, name.name, flat(rest)), _OF_WHAT.match(rest)
        if what is not None and said is not None:
            add(name.item, what.rstrip("s"), written[name.start: name.end + said.end()].lower())
    return tuple(kinds.values())


@functools.lru_cache(maxsize=64)
def with_absent(order: Order, items: Tuple[OrderItem, ...]) -> Order:
    """``order`` with ``items``, which cannot be had, on it as well."""
    return replace(order, items=(*order.items, *items)) if items else order


def in_what_there_is(line: str, names: Sequence[Named], index: int) -> bool:
    """Whether the ``index``-th of ``names`` in ``line`` (``flat``), which is not to be had, is only said of a thing on the menu.

    "¿La tortilla tiene huevo?" and "¿lleva jamón el cruasán?" ask what is in
    them, and "una magdalena es un muffin" says what one is: nobody orders
    eggs, ham or a muffin there.
    """
    name = names[index]
    there = [other for other in names if not is_absent(other.item.id)]
    if not there:
        return False
    if _COMPARES.search(line) is not None:
        return True
    before = next((other for other in reversed(there) if other.end <= name.start), None)
    if before is not None:
        gap = line[before.end: name.start]
        if _HOLDS.match(gap) or _IS.match(gap) or _HOLDS_AFTER.match(gap) and _THE_ONE.search(line[: before.start]):
            return True
    after = next((other for other in there if other.start >= name.end), None)
    if after is None:
        return False
    gap = line[name.end: after.start]
    return _IS.match(gap) is not None or _OF_THAT.match(gap) is not None and _HOLDS_FIRST.search(line[: name.start]) is not None


def only_said_of(order: Order, text: str, about: Collection[str] = ()) -> Tuple[str, ...]:
    """What of the things that the menu does not have (ids) the player's ``text`` speaks of only as what is in a thing on it, or as what one is.

    ``about``: the items that the talk is of. "¿Tiene huevo?" is asked of the
    tortilla then. All there is, where the line asks what a thing is or has in
    it: "¿qué lleva la tortilla?".
    """
    there = absent_in(order, text)
    wide = with_absent(order, there)
    said, wanted = set(), set()
    for sentence in split_sentences(straighten(text)):
        if is_japanese(order, fold(sentence)):
            continue
        line = flat(fold(sentence))
        names = items_named(wide, line)
        ours = [name for name in names if not is_absent(name.item.id)]
        if _WHAT_IT_IS.search(line) is not None and (ours or about and not names):
            said.update(item.id for item, _ in missing(order))
        for index, name in enumerate(names):
            if is_absent(name.item.id):
                of_it = not ours and about and name.item.id in _PARTS and _ASKED_OF_IT.match(line[: name.start]) is not None
                (said if of_it or in_what_there_is(line, names, index) else wanted).add(name.item.id)
    return tuple(sorted(said - wanted))


def _inquired(order: Order, text: str) -> List[str]:
    """What of it a question of the player's asks for without ordering it: "¿tienen cerveza?", "¿cuánto cuesta una cerveza?"."""
    out: List[str] = []
    for sentence in split_sentences(straighten(text)):
        folded = fold(sentence)
        if is_japanese(order, folded):
            line, names = compact(order, folded)
            asks = _KANA_PRICE.search(line) or _KANA_HAS.search(line) or (
                is_question(sentence) and _KANA_ONLY_THAT.match(line)
            )
        else:
            line = flat(folded)
            names = items_named(order, line)
            asks = None
            away = _WHERE.search(line) or ELSEWHERE.search(line) or IN_A_TOWN.search(sentence)  # "¿Hay buenos churros en Madrid?"
            if names and _NOT_THAT.search(line[: names[0].start]) is None and away is None:
                between, at = [], 0
                for name in names:
                    between.append(take_count(line[at: name.start])[2])
                    at = name.end
                alone = all(_ONLY_THAT.match(gap) for gap in (*between, line[at:]))
                asks = _PRICE.search(line) or is_question(sentence) and (_HAS.search(line) or alone) or _HAS_FIRST.match(line)
        if asks:
            out.extend(name.item.id for name in names if is_absent(name.item.id))
    return out


#: ...with the marks of a question left out, as speech-to-text does.
_HAS_FIRST = re.compile(
    r"^(?: (?:[¡,]|hola|buenas|perdona|perdone|perdon|disculpa|disculpe|oye|y|hello|hi|excuse me|sorry|and))*"
    r" (?:tiene[ns]?|teneis|hay|venden|do you (?:have|sell)|have you got|is there|are there|got any)(?![a-z'])"
)


def told_apart(
    order: Order, text: str, plain: "BillRead", read: Callable[[Order], "BillRead"], about: Collection[str] = (),
) -> Tuple["BillRead", Tuple[OrderItem, ...]]:
    """What the player's ``text`` does to the bill, and what it asks for that the menu does not have.

    ``plain`` is the line read by the menu alone, and ``read`` reads it by
    another. What makes way for a thing that cannot be had stays: "cámbiame el
    café por una cerveza". ``about``: the items that the talk is of.
    """
    there = absent_in(order, text)
    kinds = kinds_in(order, text)
    if kinds:
        # "¿Tienes tarta de manzana?" ("Una tarta de manzana" is ``NOT_SOLD``: there is another to offer.)
        after = _inquired(with_absent(order, (*there, *kinds)), text)
        there = (*there, *(item for item in kinds if item.id in after))
    if not there:
        return plain, ()
    wide = with_absent(order, there)
    line = read(wide)
    asked = {item for item, _ in (*line.ordered, *line.unclear, *line.placing) if is_absent(item)}
    asked.update(_inquired(wide, text))
    asked.difference_update(only_said_of(order, text, about))
    unclear = [(item, why) for item, why in line.unclear if not is_absent(item)]
    choice = [item for item, why in unclear if why == WHICH]
    if len(choice) == 1 and len(unclear) < len(line.unclear):
        unclear = [(item, why) for item, why in unclear if why != WHICH]  # "un cortado o una cerveza": there is one of them
    off = {item for item, _ in plain.cancelled}
    ours: Sequence[str] = [item for item in line.named if not is_absent(item)]
    return replace(
        line,
        ordered=tuple(pair for pair in line.ordered if not is_absent(pair[0])),
        cancelled=tuple(pair for pair in line.cancelled if pair[0] in off),
        kept=tuple(item for item in line.kept if not is_absent(item)),
        named=tuple(ours),
        unclear=tuple(unclear),
        placing=tuple(pair for pair in line.placing if not is_absent(pair[0])),
        sorts=tuple(pair for pair in line.sorts if not is_absent(pair[0])),
    ), tuple(item for item in there if item.id in asked)
