# SPDX-License-Identifier: Apache-2.0
"""What an answer to an offer orders, and what may be offered in the first place.

Offered "un café con leche", people say "sí, el café", "sí, pero sin leche" and,
of a coffee and a croissant, "sí, pero el café solo". The word that several items
share is then the one on offer, and what the answer changes is changed. And a
menu with one cake on it has no apple cake, however good the character says it is.
"""
from __future__ import annotations

import functools
from pathlib import Path

import pytest
import yaml

from convsim_core.scenario_logic import begin_turn, find_problem, finish_turn, initial_state, parse_logic
from convsim_core.scenario_logic.bill_absent import kinds_in

_PACK = Path(__file__).parents[3] / "packs" / "official" / "language-cafe" / "scenarios"
_FILES = {"cafe": "spanish_coffee.yaml", "store": "japanese_convenience_store.yaml"}
_HELLO = {"cafe": "Hola.", "store": "こんにちは。"}


@functools.lru_cache(maxsize=None)
def _logic(menu):
    return parse_logic(yaml.safe_load((_PACK / _FILES[menu]).read_text(encoding="utf-8"))["logic"])


def _after(menu, *turns, bill=None):
    """The ruling on the last of ``turns``: the lines before it come with the character's replies."""
    logic = _logic(menu)
    state = initial_state(logic)
    state.tab = dict(bill or {})
    for number, (line, reply) in enumerate(turns, 1):
        ruling = begin_turn(logic, state, line, number)
        if reply is not None:
            state = finish_turn(logic, state, ruling, reply).state
    return ruling


# What the character offers, the answer, what that orders, and what is left to ask.
@pytest.mark.parametrize("menu, offer, answer, ordered, asks", [
    ("cafe", "¿Te pongo un café con leche?", "El café.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, el café.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, un café.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "El café, por favor.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Prefiero el café.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Me quedo con el café.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Solo el café.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, otro café.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, el café para mi amiga.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, el café, y el té para mi amiga.", {"cafe_con_leche": 1, "te": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, el café y una tostada.", {"cafe_con_leche": 1, "tostada": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Un café.", {}, "which"),
    ("cafe", "¿Te pongo un café con leche?", "Dos cafés.", {}, "which"),
    ("cafe", "¿Te pongo un café con leche?", "Sí, dos cafés.", {}, "which"),
    ("cafe", "¿Te pongo un café con leche?", "Un café, sí, pero cortado.", {}, "which"),
    ("cafe", "¿Te pongo un café con leche?", "Sí, dos cafés, uno solo y otro con leche.", {"cafe_solo": 1, "cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, dos cafés. Uno solo y otro con leche.", {"cafe_solo": 1, "cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, un café. Solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, y un café para mi amiga.", {"cafe_con_leche": 1}, "which"),
    ("cafe", "¿Te pongo un café con leche?", "Sí, y otro café para mi amiga.", {"cafe_con_leche": 1}, "which"),
    ("cafe", "¿Te pongo un café con leche?", "Sí, y otro.", {"cafe_con_leche": 2}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Vale, pero el café sin leche.", {"magdalena": 1, "cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Sí, pero el café solo.", {"magdalena": 1, "cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Sí, pero con un café solo.", {"magdalena": 1, "cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Vale, pero con un café.", {"magdalena": 1}, "which"),
    ("cafe", "¿Te pongo una magdalena?", "Sí, pero también un té.", {"magdalena": 1, "te": 1}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Sí, pero quiero un café solo también.", {"magdalena": 1, "cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Sí, pero sin café.", {"magdalena": 1}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Vale, pero primero un café solo.", {"magdalena": 1, "cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Sí, pero no quiero café.", {"magdalena": 1}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Vale, pero el café con leche no.", {"magdalena": 1}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Sí, pero el té para mi amiga.", {"magdalena": 1, "te": 1}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Vale, pero con un té y un zumo.", {"magdalena": 1, "te": 1, "zumo": 1}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Yes, but with a tea.", {"magdalena": 1, "te": 1}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Yes, but also a tea.", {"magdalena": 1, "te": 1}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Vale, pero el té me sienta mal.", {}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Sí, pero la tarta es muy cara.", {}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Sí, pero la tarta no me gusta.", {}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Vale, pero ¿la tarta lleva nueces?", {}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Sí, pero la magdalena no.", {}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Sí, pero estoy a dieta.", {}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Vale, pero solo una.", {"magdalena": 1}, ""),
    ("cafe", "¿Te pongo una magdalena?", "Vale, pero dos.", {"magdalena": 2}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero también un zumo.", {"cafe_con_leche": 1, "cruasan": 1, "zumo": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero sin zumo.", {"cafe_con_leche": 1, "cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Vale, pero con un zumo.", {"cafe_con_leche": 1, "cruasan": 1, "zumo": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero el zumo sin hielo.", {"cafe_con_leche": 1, "cruasan": 1, "zumo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "El café, sí, pero solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, pero solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, pero sin leche.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, pero sin leche, por favor.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Vale, pero solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, pero lo quiero solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, pero mejor sin leche.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, el café, pero sin leche.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, un café, pero solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, el café cortado.", {"cortado": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, pero cortado.", {"cortado": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, pero un cortado.", {"cortado": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, pero el café solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, pero solo uno.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, pero con poca leche.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, pero sin azúcar.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, pero caliente.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "Sí, pero con leche.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo dos cafés con leche?", "Sí, pero solos.", {"cafe_solo": 2}, ""),
    ("cafe", "¿Te pongo un té?", "Sí, pero con leche.", {"te": 1}, ""),
    ("cafe", "¿Te pongo un té?", "Sí, caliente.", {"te": 1}, ""),
    ("cafe", "¿Te pongo un té?", "Sí, pero templado.", {"te": 1}, ""),
    ("cafe", "¿Te pongo un té?", "Sí, pero grande.", {"te": 1}, ""),
    ("cafe", "¿Te pongo un té?", "Sí, pero en vaso.", {"te": 1}, ""),
    ("cafe", "¿Te pongo un té?", "Sí, pero rápido, por favor.", {"te": 1}, ""),
    ("cafe", "¿Te pongo un té?", "Sí, pero que no esté muy caliente.", {"te": 1}, ""),
    ("cafe", "¿Te pongo un té?", "Sí, pero solo si es barato.", {}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero el café solo.", {"cafe_solo": 1, "cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero el café sin leche.", {"cafe_solo": 1, "cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero el café cortado.", {"cortado": 1, "cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero un café solo.", {"cafe_solo": 1, "cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Vale, pero el café solo.", {"cafe_solo": 1, "cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero el cruasán caliente.", {"cafe_con_leche": 1, "cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero dos cruasanes.", {"cafe_con_leche": 1, "cruasan": 2}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero el cruasán no.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero sin el cruasán.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero el café no.", {"cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero solo el café.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero solo el cruasán.", {"cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero solo un cruasán.", {"cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero caliente.", {"cafe_con_leche": 1, "cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero el café para mi amiga.", {"cafe_con_leche": 1, "cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, pero primero el café.", {"cafe_con_leche": 1, "cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Solo el café, sin el cruasán.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "El café sí, el cruasán no.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "El cruasán sí, el café no.", {"cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, el café y el cruasán.", {"cafe_con_leche": 1, "cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "El café solo y el cruasán.", {"cafe_solo": 1, "cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, los dos.", {"cafe_con_leche": 1, "cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "El café y dos cruasanes.", {"cafe_con_leche": 1, "cruasan": 2}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Sí, un café y un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}, ""),
    ("cafe", "¿Un café con leche y un cruasán?", "Un café y un cruasán.", {"cruasan": 1}, "which"),
    ("cafe", "¿Un café con leche y un cruasán?", "Un café y un té.", {"te": 1}, "which"),
    ("cafe", "¿Un café con leche o un té?", "El café.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Un café con leche o un té?", "Un café.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Un café con leche o un té?", "Café.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Un café con leche o un té?", "El café, pero solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Un café con leche o un té?", "El café, sí, pero solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Un café con leche o un té?", "Un café solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Un café con leche o un té?", "Mejor el café.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Un café con leche o un té?", "El café no, el té.", {"te": 1}, ""),
    ("cafe", "¿Un café con leche o un té?", "Ni café ni té.", {}, ""),
    ("cafe", "¿Un café con leche o un té?", "Los dos: el café y el té.", {"cafe_con_leche": 1, "te": 1}, ""),
    ("cafe", "¿Un café con leche o un té?", "Un café, pero sin leche.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Un café con leche o un té?", "Dos cafés.", {}, "which"),
    ("cafe", "¿Quieres un café o un té?", "El café.", {}, "which"),
    ("cafe", "¿Un café solo o un café con leche?", "El café.", {}, "which"),
    ("store", "おにぎりとお茶はいかがですか。", "はい、お茶だけください。", {"tea": 1}, ""),
    ("store", "おにぎりとお茶はいかがですか。", "お茶だけお願いします。", {"tea": 1}, ""),
    ("store", "おにぎりとお茶はいかがですか。", "はい、でもお茶はいりません。", {"onigiri": 1}, ""),
    ("store", "おにぎりとお茶はいかがですか。", "はい、でもおにぎりはいりません。", {"tea": 1}, ""),
    ("store", "おにぎりとお茶はいかがですか。", "はい、お願いします。", {"onigiri": 1, "tea": 1}, ""),
    ("store", "おにぎりとお茶はいかがですか。", "おにぎりだけで大丈夫です。", {"onigiri": 1}, ""),
    ("store", "肉まんはいかがですか。", "はい、温かいのをお願いします。", {"nikuman": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "No, uno solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Solo, por favor.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "No con leche, solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "No, solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Mejor solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Mejor uno solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "No, sin leche.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sin leche, por favor.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Prefiero solo, gracias.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Lo prefiero solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Con leche no, solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "No, un solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Un solo, por favor.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Uno solo, por favor.", {}, "which"),
    ("cafe", "¿Te pongo un café con leche?", "Uno solo.", {}, "which"),
    ("cafe", "¿Te pongo un café con leche?", "Ponme uno solo.", {}, "which"),
    ("cafe", "¿Te pongo un café con leche?", "Solo uno, por favor.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, solo uno.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, uno.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Uno, por favor.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Con leche, por favor.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, con leche.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "No, gracias.", {}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Solo quiero un vaso de agua.", {}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Solo un té, por favor.", {"te": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, solo eso.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "No, cortado.", {"cortado": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Cortado, por favor.", {"cortado": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Mejor cortado.", {"cortado": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Un cortado, por favor.", {"cortado": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Solo, y un cruasán.", {"cafe_solo": 1, "cruasan": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Solo, por favor. Y un cruasán.", {"cafe_solo": 1, "cruasan": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "No, solo un cruasán.", {"cruasan": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "Con leche, por favor.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "Con leche.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "No, con leche.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "No solo, con leche.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "Solo no, con leche.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "Mejor con leche.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "Uno con leche, por favor.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "No, uno con leche.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "Lo quiero con leche.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "Solo, por favor.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "Uno solo, por favor.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "Sí, solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "Sí, uno solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "Con leche y azúcar, por favor.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un cortado?", "No, solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un cortado?", "Con leche, por favor.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un cortado?", "Solo, por favor.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un cortado?", "Uno solo, por favor.", {}, "which"),
    ("cafe", "¿Te pongo un cortado?", "Mejor con leche.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo dos cafés con leche?", "No, uno solo.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo dos cafés con leche?", "Solo uno.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un cruasán?", "Uno solo, por favor.", {"cruasan": 1}, ""),
    ("cafe", "¿Quieres café solo o con leche?", "Con leche, por favor.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Un café? ¿Solo o con leche?", "Solo, por favor.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Sí, solo.", {}, "which"),
    ("cafe", "¿Te pongo un café con leche?", "Sí, uno solo.", {}, "which"),
    ("cafe", "¿Te pongo un café solo?", "Sí, con leche.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "Sí, uno con leche.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un cortado?", "Sí, solo.", {}, "which"),
    ("cafe", "¿Te pongo un café solo?", "Solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "Vale, solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Solo y un cruasán, por favor.", {"cafe_solo": 1, "cruasan": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Con leche, y un cruasán.", {"cafe_con_leche": 1, "cruasan": 1}, ""),
    ("cafe", "¿Te pongo un café solo?", "Con leche y un cruasán, por favor.", {"cafe_con_leche": 1, "cruasan": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Solo, sin azúcar.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "No, solo quiero mirar.", {}, ""),
    ("cafe", "¿Te pongo un café con leche?", "No, solo la cuenta, por favor.", {}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Solo la cuenta.", {}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Vale, uno.", {"cafe_con_leche": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Lo quiero solo.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te pongo un café con leche?", "Me lo pones solo, por favor.", {"cafe_solo": 1}, ""),
    ("cafe", "¿Te gustaría una magdalena, que es solo 1,20 €? ¿O un cruasán?", "Sí, por favor.", {}, "which"),
    ("cafe", "¿Una magdalena, que está recién hecha, o un cruasán?", "Sí, gracias.", {}, "which"),
    ("cafe", "¿Te gustaría una magdalena, que es solo 1,20 €? ¿O un cruasán?", "El cruasán, por favor.", {"cruasan": 1}, ""),
    ("cafe", "¿Te gustaría una magdalena, que es solo 1,20 €?", "Sí, por favor.", {"magdalena": 1}, ""),
])
def test_an_answer_to_an_offer(menu, offer, answer, ordered, asks):
    ruling = _after(menu, (_HELLO[menu], offer), (answer, None))
    assert dict(ruling.ordered) == ordered
    assert {why for _, why in ruling.unclear} == ({asks} if asks else set())


@pytest.mark.parametrize("bill, offer, answer, ordered", [
    # With a coffee there already, the one that is offered is still the one that is meant.
    ({"cafe_solo": 1}, "¿Te pongo un café con leche?", "Sí, el café.", {"cafe_con_leche": 1}),
    ({"cafe_solo": 1}, "¿Te pongo un café con leche?", "Sí, otro café.", {"cafe_con_leche": 1}),
    ({"cafe_con_leche": 1}, "¿Quieres otro café con leche?", "Sí, otro café.", {"cafe_con_leche": 1}),
    ({"cafe_solo": 1}, "¿Un café con leche y un cruasán?", "Sí, pero el café no.", {"cruasan": 1}),
])
def test_an_answer_with_a_coffee_there_already(bill, offer, answer, ordered):
    ruling = _after("cafe", ("Hola.", offer), (answer, None), bill=bill)
    assert dict(ruling.ordered) == ordered and ruling.cancelled == ()


@pytest.mark.parametrize("answer, ordered", [
    ("Vale, el café, por favor.", {"cafe_con_leche": 1}),
    ("Pues el café.", {"cafe_con_leche": 1}),
    ("Vale, me quedo con el café.", {"cafe_con_leche": 1}),
    ("Vale, ponme uno.", {"cafe_con_leche": 1}),
    ("Vale, gracias.", {}),
    ("El café es caro.", {}),
    ("Prefiero el té.", {"te": 1}),
])
def test_the_coffee_whose_price_was_asked_is_the_coffee(answer, ordered):
    ruling = _after("cafe", ("¿Cuánto cuesta el café con leche?", "El café con leche son 1,80 €."), (answer, None))
    assert dict(ruling.ordered) == ordered


# The player's line, and replies that may or may not be said to it.
_KINDS = [
    ("cafe", "¿Tienes tarta de manzana?", [
        ("No, de manzana no, pero la de queso está muy rica.", True),
        ("Lo siento, no tenemos tarta de manzana. Tenemos tarta de queso. ¿Te apetece?", True),
        ("Sí, tenemos tarta de manzana.", False),
        ("¡Claro! ¿Quieres un trozo?", False),
        ("¿Tarta de manzana? Lo siento, solo tenemos tarta de queso.", True),
        ("La tarta de manzana se ha acabado. ¿Te pongo tarta de queso?", True),
        ("Tarta de manzana no tenemos, pero sí de queso.", True),
    ]),
    ("cafe", "¿Tienes zumo de piña?", [
        ("No, solo de naranja.", True),
        ("Solo tenemos zumo de naranja natural. ¿Te apetece?", True),
        ("Sí, claro. ¿Te pongo uno?", False),
        ("No, lo siento. El zumo es de naranja.", True),
    ]),
    ("cafe", "Una tarta de manzana, por favor.", [
        ("¿Una tarta de manzana? De eso no tenemos. Tenemos tarta de queso. ¿Te apetece?", True),
        ("Lo siento, de eso no hay. Hay tarta de queso. ¿Te apetece?", True),
        ("¡Marchando una tarta de manzana!", False),
    ]),
    ("cafe", "¿Tienes napolitana de crema?", [
        ("No, solo tenemos napolitana de chocolate. ¿Te pongo una?", True),
        ("Sí, la napolitana de crema está muy rica.", False),
    ]),
    ("cafe", "¿La tarta es casera?", [
        ("Sí, la tarta de la casa está buenísima.", True),
        ("Sí, la hacemos aquí. ¿Te pongo un trozo?", True),
        ("Sí, es tarta de queso casera.", True),
        ("Sí, y la tarta de chocolate también.", False),
    ]),
    ("cafe", "Una tostada, por favor.", [
        ("¡Marchando una tostada con tomate! ¿Algo más?", True),
        ("¡Marchando una tostada con aceite!", False),
        ("¡Marchando! La tostada con tomate lleva aceite de oliva.", True),
    ]),
    ("cafe", "Una tostada de desayuno, por favor.", [
        ("¡Marchando una tostada!", True),
    ]),
    ("cafe", "La tarta de la casa, por favor.", [
        ("¡Marchando una tarta de queso!", True),
    ]),
    ("cafe", "Un té con miel, por favor.", [
        ("¡Marchando un té! ¿Algo más?", True),
        ("¡Marchando un té con miel!", True),
    ]),
    ("cafe", "Un pincho de tortilla con pan, por favor.", [
        ("¡Marchando un pincho de tortilla! ¿Algo más?", True),
        ("Aquí tienes, un pincho de tortilla con pan.", True),
    ]),
    ("cafe", "Un café con leche de avena, por favor.", [
        ("¡Marchando un café con leche! ¿Algo más?", True),
    ]),
    ("cafe", "¿Qué lleva la tostada con tomate?", [
        ("Lleva pan, tomate, aceite y un poco de sal.", True),
        ("Es una tostada con tomate y aceite de oliva.", True),
    ]),
    ("cafe", "¿Qué me recomiendas?", [
        ("El zumo es de naranja natural, recién exprimido. ¿Te pongo uno?", True),
        ("La tarta de queso, sin duda.", True),
        ("El zumo de hoy está buenísimo.", True),
        ("Un café con leche y una tostada con tomate.", True),
        ("¿Prefieres el zumo de naranja o el café con leche?", True),
        ("El café de Colombia es muy bueno. ¿Te pongo uno?", True),
    ]),
    ("store", "アイスコーヒーをください。", [
        ("申し訳ございません、アイスコーヒーはございません。ホットコーヒーはいかがですか。", True),
        ("アイスコーヒーですか？申し訳ございません、ホットコーヒーのみでございます。", True),
        ("アイスコーヒーを一つですね。", False),
    ]),
    ("store", "おにぎりをください。", [
        ("はい、おにぎりですね。ほかにございますか？", True),
        ("はい、鮭おにぎりとツナマヨおにぎりがございます。どちらになさいますか？", True),
        ("人気おにぎりはこちらです。", True),
        ("本日おにぎりは150円です。", True),
        ("はい、おにぎり一つ、合計150円でございます。", True),
    ]),
    ("store", "お茶はどこですか。", [
        ("お茶は奥の冷蔵庫にございます。", True),
        ("温かいお茶と冷たいお茶がございます。", True),
        ("お茶はレジ横にございます。", True),
        ("麦茶もございます。", False),
    ]),
    ("cafe", "¿Qué me recomiendas?", [
        ("¿Quieres una tarta de chocolate?", False),
        ("Tenemos tarta de manzana.", False),
        ("La tarta de manzana está muy rica. ¿Te pongo un trozo?", False),
        ("Te recomiendo la tarta de zanahoria.", False),
        ("La tarta de manzana cuesta 3,50 €.", False),
        ("Tenemos zumo de piña.", False),
        ("No tenemos tarta de manzana, pero sí tarta de queso.", True),
        ("La tarta de queso está muy rica. ¿Te pongo un trozo?", True),
        ("Tenemos tarta de queso con mermelada.", True),
        ("Un café con leche con un toque de canela. ¿Te apetece?", True),
        ("La tarta de queso casera es lo mejor. ¿Te pongo una?", True),
    ]),
    ("store", "おすすめは何ですか。", [
        ("アイスコーヒーは180円でございます。", False),
        ("アイスコーヒーもございます。", False),
        ("カツサンドがございます。", False),
        ("肉まんがおすすめです。", True),
        ("申し訳ございません、アイスコーヒーはございません。", True),
    ]),
]


@pytest.mark.parametrize("menu, line, reply, fine", [(menu, line, *row) for menu, line, rows in _KINDS for row in rows])
def test_another_kind_of_what_is_on_the_menu_is_not_on_the_menu(menu, line, reply, fine):
    logic = _logic(menu)
    ruling = begin_turn(logic, initial_state(logic), line, 1)
    problem = find_problem(logic, ruling, reply, complete=True)
    assert (problem is None) == fine, problem and problem.text


@pytest.mark.parametrize("menu, text, kinds", [
    ("cafe", "¿Tienes tarta de manzana?", ["tarta de manzana"]),
    ("cafe", "Tenemos tarta de manzana y zumo de piña.", ["tarta de manzana", "zumo de piña"]),
    # How it is made or where, what it comes with, and what goes on about something else.
    ("cafe", "Tenemos tarta de la casa y zumo de hoy.", []),
    ("cafe", "Una tostada con el té, por favor.", []),
    ("cafe", "Una tostada con café con leche.", []),
    ("cafe", "El café de Colombia es muy bueno.", []),
    ("store", "アイスコーヒーはありますか。", ["アイスコーヒー"]),
    ("store", "ホットコーヒーを一つください。", []),
])
def test_which_other_kinds_a_line_names(menu, text, kinds):
    assert [item.label for item in kinds_in(_logic(menu).order, text)] == kinds
