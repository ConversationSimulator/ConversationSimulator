# SPDX-License-Identifier: Apache-2.0
"""Every scenario that ships states its rules, and the engine can enforce them.

What sets a conversation here apart from a chat with a model is that it turns
on rules that give the same answer every time: a salesman's price ladder, the
three times a friend pushes back before standing down, a bill added up in
code. That is only true if every scenario has them. So this is checked for
all of them, the official packs and the sample pack alike, straight from the
files that ship:

- each scenario has a ``logic`` block, or is scripted line for line;
- the block parses, and none of the scenario's own lines breaks its rulings;
- it says in words what the rules are, for the brief and for the debrief;
- a conversation it ends has a name for each ending and a last line for it;
- no figure it keeps from the player is in the prompt the model reads, nor
  in what the player is shown before the end.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Set, Tuple

import pytest
import yaml

from convsim_core.scenario_logic.bill_asked import offered_again
from convsim_core.scenario_logic.engine import _comes_with, _shared_facts
from convsim_core.scenario_logic.reading import facts_named, said_of_listener
from convsim_core.scenario_logic import (
    ACCEPT,
    COUNTER,
    begin_turn,
    check_reply,
    find_problem,
    finish_turn,
    initial_state,
    lint_lines,
    load_state,
    parse_logic,
    position_lines,
    public_view,
    read_offer,
    repair_reply,
    report,
)
from convsim_core.scenario_state import build_variable_defs, initialize_state
from convsim_core.scenarios import load_scenario_info_from_pack
from convsim_core.services.safety_policy_service import load_safety_policy
from convsim_core.services.turn_pipeline import _safety_policy_config_to_prompt_policy
from convsim_prompt import compose_turn_prompt
from convsim_prompt.types import PromptComposerInput, SessionState

_REPO_ROOT = Path(__file__).resolve().parents[3]
_PACK_DIRS = sorted(
    p.parent for root in ("official", "sample") for p in (_REPO_ROOT / "packs" / root).glob("*/manifest.yaml")
)

# Scenarios whose every reply is authored, so there is nothing for a model to
# decide and nothing for rules to hold it to.
_SCRIPTED = {"first_words_tutorial"}


def _scenarios() -> List[Tuple[Path, str]]:
    found: List[Tuple[Path, str]] = []
    for pack_dir in _PACK_DIRS:
        for path in sorted((pack_dir / "scenarios").glob("*.yaml")):
            found.append((pack_dir, path.stem))
    return found


_ALL = _scenarios()

# Scenarios played for score. The scoring of every line is their logic, stated
# by convsim_core.flyting.rules and held to in test_flyting_rules.py, so they
# carry no ``logic`` block (the validator refuses one).
_SCORED = {
    sid for pack_dir, sid in _ALL
    if yaml.safe_load(
        (pack_dir / "scenarios" / f"{sid}.yaml").read_text(encoding="utf-8")
    ).get("mode") == "flyting"
}
_WITH_RULES = [
    (pack_dir, sid) for pack_dir, sid in _ALL if sid not in _SCRIPTED | _SCORED
]
_IDS = [sid for _, sid in _WITH_RULES]


def _doc(pack_dir: Path, scenario_id: str) -> dict:
    return yaml.safe_load((pack_dir / "scenarios" / f"{scenario_id}.yaml").read_text(encoding="utf-8"))


def _info(pack_dir: Path, scenario_id: str):
    return load_scenario_info_from_pack(pack_dir, f"scenarios/{scenario_id}.yaml")


def test_the_packs_are_where_this_looks_for_them():
    assert len(_PACK_DIRS) >= 7, _PACK_DIRS
    assert len(_ALL) >= 22


def test_every_scenario_has_rules_unless_it_is_scripted():
    without = {sid for pack_dir, sid in _ALL if not _doc(pack_dir, sid).get("logic")}
    assert without == _SCRIPTED | _SCORED, (
        "a scenario with no logic block leaves its outcome to the model: "
        f"{sorted(without - _SCRIPTED - _SCORED)}"
    )


@pytest.mark.parametrize("pack_dir, scenario_id", _WITH_RULES, ids=_IDS)
def test_the_rules_parse_and_the_scenarios_own_lines_obey_them(pack_dir, scenario_id):
    doc = _doc(pack_dir, scenario_id)
    variables = list(((doc.get("state") or {}).get("variables")) or {})
    logic = parse_logic(doc["logic"], variables)
    assert logic is not None and logic.rules_each_turn, "every player line gets a ruling"
    assert lint_lines(logic) == []
    # The loader hands the engine the same block.
    assert _info(pack_dir, scenario_id).logic == logic


@pytest.mark.parametrize("pack_dir, scenario_id", _WITH_RULES, ids=_IDS)
def test_the_rules_are_said_in_words(pack_dir, scenario_id):
    """The brief gets a summary; the debrief gets how it was decided."""
    logic = _info(pack_dir, scenario_id).logic
    assert len(logic.summary.split()) >= 12, "the summary says what the conversation turns on"
    assert len(logic.explain) >= 3, "the debrief says how it was decided, rule by rule"
    for line in logic.explain:
        assert line.strip().endswith((".", "!", "?", ")")), line
    for move in logic.moves:
        assert move.label.strip(), move.id
        if move.by_model:
            assert move.description.strip(), f"{move.id}: the model is asked to judge it and is not told what it is"
    # A move the player is shown reads as something done, not as an instruction.
    for move in logic.public_moves:
        label = re.sub(r"\bthank you\b", "thanks", move.label, flags=re.IGNORECASE)
        assert not re.search(r"\b(?:you|your)\b", label, re.IGNORECASE), move.label


@pytest.mark.parametrize("pack_dir, scenario_id", _WITH_RULES, ids=_IDS)
def test_an_ending_the_rules_decide_has_a_name_and_a_last_line(pack_dir, scenario_id):
    logic = _info(pack_dir, scenario_id).logic
    if logic.negotiation is not None and not logic.stages:
        tiers = logic.negotiation.tiers
        assert tiers, "a negotiation names what each deal is called"
        for tier in tiers:
            assert tier.label.strip() and tier.text.strip(), tier.id
            assert tier.ending in ("success", "failure"), tier.id
        assert tiers[-1].at_or_better is None, "the last tier is any deal at all"
        # A reply that could not be used still has a line that obeys each ruling.
        assert logic.negotiation.lines, "no lines of the character's own for the rulings"
        return
    assert logic.stages and logic.stages[-1].ends in ("success", "failure")
    for ending in ("success", "failure"):
        label, text = logic.endings[ending]
        assert label.strip() and text.strip(), ending
        assert logic.closing_lines.get(ending), f"no last line for the {ending} ending"
    # What the debrief will say can be built from a conversation not yet played.
    account = report(logic, initial_state(logic), "the character")
    assert account["explain"] == list(logic.explain)


@pytest.mark.parametrize("pack_dir, scenario_id", _WITH_RULES, ids=_IDS)
def test_every_variable_is_described_and_the_model_still_plays_some(pack_dir, scenario_id):
    info = _info(pack_dir, scenario_id)
    declared = dict(info.state_variable_overrides)
    assert declared, "a scenario with no state of its own has nothing to show"
    for name, spec in declared.items():
        assert str(spec.get("description") or "").strip(), f"{name} has no description"
    driven = set(info.logic.derived_variables)
    assert driven <= set(declared), f"the rules drive variables the scenario does not declare: {driven - set(declared)}"
    assert set(declared) - driven, "the rules drive every variable: nothing is left of how the conversation felt"
    # The model is asked for the ones it plays and never for the ones the rules set.
    asked = set(info.get_scenario_data("standard").state_variable_names)
    assert not asked & driven
    for name in driven:
        assert re.search(r"simulator|worked out", declared[name]["description"], re.IGNORECASE), (
            f"{name} is set by the rules; its description should say the simulator works it out"
        )


# ── What is kept from the player stays out of every prompt ───────────────────


def _kept_figures(logic) -> Dict[float, str]:
    """Figures the model must not have before the engine rules them in."""
    public: Set[float] = {f.value for f in logic.facts if f.public and isinstance(f.value, (int, float))}
    kept: Dict[float, str] = {}
    neg = logic.negotiation
    if neg is not None:
        public.add(neg.opening)
        for step in neg.ladder:
            kept.setdefault(step, "a step of the ladder not yet given")
        if neg.final is not None:
            kept.setdefault(neg.final.value, "the last offer")
        if neg.limit is not None:
            kept.setdefault(neg.limit, "the character's limit")
    for fact in logic.facts:
        if not fact.public and isinstance(fact.value, (int, float)):
            kept.setdefault(fact.value, f"the private fact {fact.id}")
    return {value: what for value, what in kept.items() if value not in public and value >= 100}


def _says(text: str, value: float) -> bool:
    whole = int(value)
    digits = str(whole)
    grouped = f"{whole:,}"
    forms = {digits, grouped, grouped.replace(",", "."), grouped.replace(",", " ")}
    return any(re.search(rf"(?<![\d.,]){re.escape(form)}(?![\d])", text) for form in forms)


def _first_turn_prompt(pack_dir: Path, scenario_id: str, line: str) -> str:
    info = _info(pack_dir, scenario_id)
    logic = info.logic
    manifest = yaml.safe_load((pack_dir / "manifest.yaml").read_text(encoding="utf-8"))
    policy = _safety_policy_config_to_prompt_policy(load_safety_policy(pack_dir / manifest["safety"]["policy"]))
    state = initial_state(logic)
    ruling = begin_turn(logic, state, line, 1)
    bundle = compose_turn_prompt(PromptComposerInput(
        scenario=info.get_scenario_data("standard"),
        session_state=SessionState(
            variables=initialize_state(build_variable_defs(info.state_variable_overrides)), turn_number=1,
        ),
        safety_policy=policy,
        player_utterance=line,
        logic_state=position_lines(logic, state),
        logic_ruling=list(ruling.lines),
    ))
    return "\n".join(bundle.layer_map.values())


_KEEPERS = [(pack_dir, sid) for pack_dir, sid in _WITH_RULES if _kept_figures(_info(pack_dir, sid).logic)]


@pytest.mark.parametrize("pack_dir, scenario_id", _ALL, ids=[sid for _, sid in _ALL])
def test_an_event_tells_the_player_what_changed_in_plain_words(pack_dir, scenario_id):
    """The player reads "Something changed: <label>". Without a label they are
    shown the id as words, and "First capitulation" tells a player nothing."""
    for event in _doc(pack_dir, scenario_id).get("events", []):
        label = event.get("label", "")
        assert label, event["id"]
        assert len(label) <= 60 and not label.endswith("."), label
        assert label[0].isupper() and "_" not in label, label
        assert label.lower() != event["id"].replace("_", " "), label


def test_the_scenarios_that_keep_a_figure_back_are_the_ones_expected():
    assert {sid for _, sid in _KEEPERS} >= {
        "used_car_negotiation", "apartment_lease_renewal", "freelance_scope_negotiation",
        "customer_service_refund",
    }


@pytest.mark.parametrize("pack_dir, scenario_id", _KEEPERS, ids=[sid for _, sid in _KEEPERS])
def test_a_kept_figure_is_in_no_prompt_and_no_brief(pack_dir, scenario_id):
    """The model cannot give away, or get wrong, a figure it was never told.

    On the first turn nothing has been earned: the prompt carries the
    character's opening position and no step, last offer, limit or private
    fact. Nor does what the player is shown before the conversation ends.
    """
    logic = _info(pack_dir, scenario_id).logic
    kept = _kept_figures(logic)
    prompt = _first_turn_prompt(pack_dir, scenario_id, "Hello. Thanks for making the time.")
    shown = json.dumps(public_view(logic), ensure_ascii=False)
    for value, what in kept.items():
        assert not _says(prompt, value), f"{what} ({value:g}) is in the first turn's prompt"
        assert not _says(shown, value), f"{what} ({value:g}) is in what the player is shown"


@pytest.mark.parametrize("pack_dir, scenario_id", _KEEPERS, ids=[sid for _, sid in _KEEPERS])
def test_a_kept_figure_is_in_no_text_the_character_is_written_from(pack_dir, scenario_id):
    """Not in the character file, and not in the scenario outside its logic block."""
    doc = _doc(pack_dir, scenario_id)
    npc_path = (pack_dir / "scenarios" / doc["npc"]["ref"]).resolve()
    npc_text = npc_path.read_text(encoding="utf-8")
    outside = {k: v for k, v in doc.items() if k != "logic"}
    # The player's own brief may state a public figure; the kept ones are in neither.
    scenario_text = json.dumps(outside, ensure_ascii=False)
    logic = _info(pack_dir, scenario_id).logic
    said_by_rule = "\n".join(logic.npc_rules) + "\n" + logic.summary
    for value, what in _kept_figures(logic).items():
        assert not _says(npc_text, value), f"{what} ({value:g}) is in {npc_path.name}"
        assert not _says(scenario_text, value), f"{what} ({value:g}) is in the scenario outside its logic block"
        assert not _says(said_by_rule, value), f"{what} ({value:g}) is in the rules the model reads every turn"


def test_the_figure_check_reads_a_number_as_a_whole_number():
    assert _says("I can't go under $13,800.", 13800)
    assert _says("13800 and that's it", 13800)
    assert not _says("113,800 miles", 13800)
    assert not _says("it sold for 138,000", 13800)


# ── The bill a shop keeps is read the way its language is spoken ─────────────

_CAFE_PACK = _REPO_ROOT / "packs" / "official" / "language-cafe"


def _bill(scenario_id: str, *lines: str) -> Tuple[Dict[str, int], str]:
    """What the lines put on the bill, and what it comes to as the app writes it."""
    logic = _info(_CAFE_PACK, scenario_id).logic
    state = initial_state(logic)
    for turn, line in enumerate(lines, start=1):
        ruling = begin_turn(logic, state, line, turn)
        state = finish_turn(logic, state, ruling, ruling.fallback).state
    tab = public_view(logic, state)["tab"]
    return {item["id"]: item["count"] for item in tab["items"]}, tab["total_text"]


@pytest.mark.parametrize("line, items, total", [
    ("おにぎりを二つとお茶をください。", {"onigiri": 2, "tea": 1}, "460円"),
    ("onigiri o futatsu to ocha o kudasai", {"onigiri": 2, "tea": 1}, "460円"),
    ("サンドイッチとホットコーヒーをお願いします", {"sandwich": 1, "coffee": 1}, "500円"),
    ("からあげを三つください", {"karaage": 3}, "750円"),
    ("肉まん２個ください", {"nikuman": 2}, "360円"),
    ("お弁当ひとつとお水をください", {"bento": 1, "water": 1}, "660円"),
    ("o-bento to mizu, onegaishimasu", {"bento": 1, "water": 1}, "660円"),
    ("おにぎりとお茶。", {"onigiri": 1, "tea": 1}, "310円"),
    ("じゃあ、肉まんで。", {"nikuman": 1}, "180円"),
    ("おにぎりにします", {"onigiri": 1}, "150円"),
    # A request put as a question needs no quantity: Japanese has no article.
    ("コーヒーをもらえますか", {"coffee": 1}, "180円"),
    ("koohii o moraemasu ka", {"coffee": 1}, "180円"),
    ("ホットコーヒーを一杯お願いできますか。", {"coffee": 1}, "180円"),
    # Two sentences with no space between them: only the second orders.
    ("すみません。おにぎりはどこですか。あとお茶をください", {"tea": 1}, "160円"),
    ("おにぎりじゃなくてサンドイッチをください", {"sandwich": 1}, "320円"),
])
def test_what_goes_on_the_konbini_bill(line, items, total):
    assert _bill("japanese_convenience_store", line) == (items, total)


@pytest.mark.parametrize("line", [
    "すみません、おにぎりはどこですか",       # where is it
    "onigiri wa doko desu ka",
    "おにぎりはありますか？",                 # do you have it
    "お茶はいくらですか",                     # how much is it
    "このおにぎりは梅ですか",                 # is this one plum
    "おにぎりが好きです",                     # I like them
    "おにぎりはいりません",                   # I don't need one
    "onigiri wa irimasen",
    "お弁当は温めますか",                     # the clerk's own question, said back
    "お弁当を温めてください",                 # please heat it: not another one
    "obento o atatamete kudasai",
    "おにぎりを袋に入れてください",           # please bag it
    "水曜日に来ます",                         # 水 inside another word, no order
])
def test_what_puts_nothing_on_the_konbini_bill(line):
    assert _bill("japanese_convenience_store", line) == ({}, None)


def test_a_yes_to_what_kenji_offered_orders_it_and_a_no_does_not():
    logic = _info(_CAFE_PACK, "japanese_convenience_store").logic
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "こんにちは", 1)
    state = finish_turn(logic, state, ruling, "いらっしゃいませ。肉まんはいかがですか").state
    yes = begin_turn(logic, state, "はい、お願いします", 2)
    assert "ordered" in yes.moves
    no = begin_turn(logic, state, "いいえ、結構です", 2)
    assert "ordered" not in no.moves
    # はい inside another word is not a yes.
    assert "ordered" not in begin_turn(logic, state, "これははいっていますか", 2).moves


def test_the_konbini_total_is_checked_however_the_figure_is_written():
    logic = _info(_CAFE_PACK, "japanese_convenience_store").logic
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "おにぎりを二つとお茶をください。", 1)
    state = finish_turn(logic, state, ruling, ruling.fallback).state
    bill = begin_turn(logic, state, "お会計をお願いします", 2)
    assert bill.fallback == "お会計は460円でございます。"
    for right in ("合計で460円でございます。", "お会計は４６０円でございます。", "合計で四百六十円でございます。", "￥460になります。"):
        assert check_reply(logic, bill, right) is None, right
    for wrong in ("合計で500円でございます。", "合計で５００円でございます。", "合計で五百円でございます。"):
        assert check_reply(logic, bill, wrong) is not None, wrong


def test_every_menu_has_a_question_of_its_own_for_whatever_an_order_leaves_open():
    """A model may take "mejor un té" for an order and move on: the question is the scenario's to ask, then."""
    asks = {
        scenario_id: [key for key, wordings in logic.order.questions if len(wordings) > 1]
        for pack_dir, scenario_id in _WITH_RULES
        for logic in [_info(pack_dir, scenario_id).logic] if logic.order is not None
    }
    assert asks == dict.fromkeys(
        ["japanese_convenience_store", "spanish_coffee"], ["which", "how_many", "not_sold", "not_on_menu", "in_place", "which_off"],
    )


def test_rosa_is_held_to_asking_what_the_tea_is_for():
    # Recorded with the default model: it took the tea for ordered, and the bill kept the coffee.
    logic = _info(_CAFE_PACK, "spanish_coffee").logic
    state = initial_state(logic)
    state.tab = {"cafe_con_leche": 1}
    ruling = begin_turn(logic, state, "Mejor un té.", 3)
    said = repair_reply(logic, ruling, "¡Un té! ¿Y para comer? Tengo una magdalena que es muy buena.")
    assert said == (
        "¡Un té! ¿Y para comer? Tengo una magdalena que es muy buena. "
        "¿Quieres té en lugar de algo que ya has pedido, o además?"
    )
    state = finish_turn(logic, state, ruling, said).state
    ruling = begin_turn(logic, state, "En lugar del café, por favor.", 4)
    assert finish_turn(logic, state, ruling, "¡Marchando un té!").state.tab == {"te": 1}


def _visit(scenario_id, exchanges):
    """A visit as it was recorded with the default model: the player's lines, and what the character said to them."""
    logic = _info(_CAFE_PACK, scenario_id).logic
    state = initial_state(logic)
    rulings, said, result = [], [], None
    for turn, (line, reply) in enumerate(exchanges, 1):
        ruling = begin_turn(logic, state, line, turn)
        fine = check_reply(logic, ruling, reply, complete=True) is None
        said.append(reply if fine else repair_reply(logic, ruling, reply))
        rulings.append(ruling)
        result = finish_turn(logic, state, ruling, said[-1])
        state = result.state
    return state, rulings, said, result


def test_how_much_is_it_ends_a_visit_to_the_cafe_whatever_rosa_has_just_offered():
    # She offers something at the end of nearly every line. Taken for a question about the croissant,
    # "¿Cuánto es?" got the right total and never brought the visit to its end.
    state, rulings, _, last = _visit("spanish_coffee", [
        ("Hola, buenos días. Un café, por favor.", "¡Un café! ¿Quieres un café solo, cortado o con leche?"),
        ("Con leche.", "¡Un café con leche! ¿Y algo para comer?"),
        ("Mejor un té.", "¡Un té! ¿Quieres té en lugar de algo que ya has pedido, o además?"),
        ("En su lugar, por favor.", "¡Un té! ¿Te gustaría un cruasán con chocolate?"),
        ("¿Cuánto es?", "¡Un té! Son 1,60 €. ¿Te gustaría un cruasán con chocolate?"),
        ("Gracias, adiós.", "¡Gracias a ti!"),
    ])
    assert rulings[4].bill == 1.60 and state.tab == {"te": 1}
    assert rulings[5].ends == "success" or last.ending == "success"


def _served(scenario_id, *lines):
    """Of each line: the total its reply owes, and the ending the visit comes to with it."""
    logic = _info(_CAFE_PACK, scenario_id).logic
    state = initial_state(logic)
    out = []
    for turn, line in enumerate(lines, 1):
        ruling = begin_turn(logic, state, line, turn)
        result = finish_turn(logic, state, ruling, ruling.fallback)
        state = result.state
        out.append((ruling.bill, result.ending))
    return out


_CORTADO = ("¿Me pones un cortado, por favor?", "La cuenta, por favor.")
_TEA = ("すみません、お茶をください。", "お会計をお願いします。")


@pytest.mark.parametrize("scenario_id, lines, totals", [
    # Played by voice: the bill, a change to it, and the bill again. That was answered with a goodbye.
    ("spanish_coffee", (
        "¿Me pones un café con leche y una tostada, por favor?", "¿Cuánto es?", "Quita la tostada y ponme un zumo.",
        "La cuenta, por favor.", "Con tarjeta. Muchas gracias.",
    ), [None, 4.3, 4.8, 4.8, None]),
    # "Gracias" leaves a counter, but not in the same breath as an order.
    ("spanish_coffee", (*_CORTADO, "Quita el cortado y ponme un té, gracias.", "Gracias."), [None, 1.5, 1.6, None]),
    ("spanish_coffee", (*_CORTADO, "Aquí tienes. Y un té para llevar.", "Aquí tienes."), [None, 1.5, 3.1, None]),
    ("spanish_coffee", (*_CORTADO, "¿Puedo pagar con tarjeta?", "Perfecto."), [None, 1.5, 1.5, None]),
    ("spanish_coffee", (*_CORTADO, "Vale.", "¿Cuánto era?", "Vale."), [None, 1.5, None, 1.5, None]),
    ("spanish_coffee", (*_CORTADO, "Vale.", "¿De dónde eres, Rosa?", "Qué bonito."), [None, 1.5, None, None, None]),
    ("spanish_coffee", (*_CORTADO, "¿Qué lleva la tostada?", "Ponme una.", "Vale."), [None, 1.5, None, 4.0, None]),
    ("japanese_convenience_store", (*_TEA, "おにぎりもください。ありがとうございます。", "ありがとうございます。"), [None, 160, 310, None]),
    ("japanese_convenience_store", (*_TEA, "袋はいりません。", "お茶をもう一つください。", "ありがとうございます。"), [None, 160, None, 320, None]),
    ("japanese_convenience_store", (*_TEA, "袋はいりません。", "いくらですか？", "ありがとうございます。"), [None, 160, None, 160, None]),
])
def test_a_visit_is_not_over_while_the_customer_is_being_served(scenario_id, lines, totals):
    played = _served(scenario_id, *lines)
    assert [total for total, _ in played] == totals
    assert [ending for _, ending in played] == [None] * (len(lines) - 1) + ["success"]


@pytest.mark.parametrize("scenario_id, opening, line", [
    ("spanish_coffee", _CORTADO, "Gracias."),
    ("spanish_coffee", _CORTADO, "Muchas gracias, ¿eh?"),
    ("spanish_coffee", _CORTADO, "Voy a pagar en efectivo, gracias."),
    ("spanish_coffee", _CORTADO, "¿Puedo pagar con tarjeta? Gracias, ¡adiós!"),
    ("spanish_coffee", _CORTADO, "El cortado estaba muy rico. ¡Hasta luego!"),
    ("japanese_convenience_store", _TEA, "ありがとうございます。"),
    ("japanese_convenience_store", _TEA, "ありがとうございました。また来ますね。"),
])
def test_paying_thanking_or_a_goodbye_ends_it(scenario_id, opening, line):
    assert [ending for _, ending in _served(scenario_id, *opening, line)] == [None, None, "success"]


def test_rosa_does_not_bring_what_has_just_been_taken_off():
    _, rulings, said, last = _visit("spanish_coffee", [
        ("Un café con leche para mí y uno solo para mi amiga, por favor.", "¡Marchando un café con leche y un café solo!"),
        ("Quite el café, por favor.", "¿Cuál quieres que te quite: café solo, café con leche?"),
        ("El solo.", "¡Marchando un café solo! ¿Y el café con leche, o prefieres que lo cambie por otro?"),
    ])
    assert rulings[2].cancelled == (("cafe_solo", 1),) and last.state.tab == {"cafe_con_leche": 1}
    assert said[2] == rulings[2].fallback


def test_kenji_asks_which_when_a_yes_does_not_say():
    state, rulings, said, last = _visit("japanese_convenience_store", [
        ("すみません、おすすめは何ですか。", "すみません、おすすめはおにぎりとお茶です。どちらがご希望ですか？"),
        ("はい、お願いします。", "おにぎりとお茶をどうぞ。"),
        ("両方ください。", "はい、おにぎりとお茶ですね。"),
    ])
    assert [why for why, _, _ in rulings[1].questions] == ["which"]
    assert said[1] == rulings[1].fallback and "どちら" in said[1]
    assert last.state.tab == {"onigiri": 1, "tea": 1}


def test_kenji_counts_the_tea_the_player_asked_for_whatever_else_he_offers():
    # "Some tea", and he offers two teas and a rice ball: "two, please" is said of the tea.
    state, rulings, said, last = _visit("japanese_convenience_store", [
        ("すみません、お茶をいくつかください。", "お茶を二つとおにぎりを一ついかがでしょうか？"),
        ("二本お願いします。", "はい、お茶を二本ですね。おにぎりもいかがですか。"),
        ("お会計お願いします。", "はい、どうぞ。お茶を二本とおにぎりを一つでございます。合計は460円です。"),
        ("ありがとうございます。", "ありがとうございました。"),
    ])
    assert rulings[1].ordered == (("tea", 2),) and rulings[2].bill == 320
    assert "320円" in said[2] and "おにぎり" not in said[2]
    assert last.state.tab == {"tea": 2} and last.ending == "success"


_C, _K = "cafe_con_leche", "cruasan"


@pytest.mark.parametrize("ordered, reply", [
    # Recorded with the default model, which offers the coffee it was asked for a line ago.
    ([_C], "¡Perfecto! Un cruasán, ¿vale? ¿Y quieres una taza de café con leche también?"),
    ([_C], "¡Perfecto! Un cruasán para ti. ¿Y te gustaría un café con leche también?"),
    ([_C], "¡Perfecto! Un cruasán, como pediste. ¿Y para beber, un café con leche?"),
    ([_C], "¡Perfecto! Un cruasán para ti. ¿Y un café con leche también?"),
    ([_C], "¿Quieres que te prepare un café con leche mientras esperas?"),
    ([_C], "¿Quieres un café con leche?"),
    ([_C], "¿Te apetece un café?"),
    ([_C], "¿Qué tal un café con leche?"),
    ([_C], "¿Por qué no pruebas un café con leche?"),
    ([_K], "¿Y para comer, un cruasán?"),
    ([_C, _K], "¿Te gustaría un café con leche y un cruasán?"),
    ([_C], "Would you like a café con leche too?"),
])
def test_what_is_ordered_already_is_not_offered_again(ordered, reply):
    order = _info(_CAFE_PACK, "spanish_coffee").logic.order
    assert offered_again(order, reply, ordered) is not None


@pytest.mark.parametrize("ordered, reply", [
    ([_C], "¿Quieres otro café con leche?"),                   # one more of it
    ([_C], "¿Te pongo un café con leche más?"),
    ([_C], "¿Y para tu amiga, un café con leche?"),            # for somebody else
    ([_C], "¿Te traigo ya el café con leche?"),                # how, where and when it comes
    ([_C], "¿Quieres el café con leche con azúcar?"),
    ([_C], "¿Te pongo un café con leche para llevar?"),
    ([_C, _K], "¿Entonces un café con leche y un cruasán?"),   # checking the order
    ([_C], "Un café con leche, ¿vale?"),
    ([_C], "¿Qué tal está el café con leche?"),                # what the customer makes of it
    ([_C], "¿Te gusta el café con leche?"),
    ([_C], "¿Quieres un cruasán con tu café con leche?"),      # something to go with it
    ([_C], "¿Un té o un café con leche?"),                     # which of two
    ([_C], "¿Te cambio el café con leche por un té?"),         # changing the order
    ([_C], "¿Cuántos cafés con leche quieres?"),
    ([_K], "¿Quieres un café con leche?"),                     # not ordered yet
    ([], "¿Quieres un café con leche?"),
])
def test_what_else_may_be_said_of_something_ordered(ordered, reply):
    order = _info(_CAFE_PACK, "spanish_coffee").logic.order
    assert offered_again(order, reply, ordered) is None


@pytest.mark.parametrize("ordered, reply, again", [
    (["tea"], "お茶はいかがですか？", True),
    (["tea"], "お茶もいかがですか？", True),
    (["onigiri"], "おにぎりはいかがでしょうか？", True),
    (["tea"], "お茶をもう一本いかがですか？", False),
    (["tea"], "お茶でよろしいですか？", False),
    (["tea"], "おにぎりはいかがですか？", False),
    ([], "お茶はいかがですか？", False),
])
def test_kenji_does_not_offer_what_is_ordered_already(ordered, reply, again):
    order = _info(_CAFE_PACK, "japanese_convenience_store").logic.order
    assert (offered_again(order, reply, ordered) is not None) is again


@pytest.mark.parametrize(
    "scenario, line, told",
    [
        ("used_car_negotiation", "13,900, that's what my neighbor paid.", "$13,900, which the buyer names, is within the range of $13,500 to $14,200."),
        ("used_car_negotiation", "I'll give you eight thousand.", "$8,000, which the buyer names, is BELOW the range of $13,500 to $14,200."),
        ("used_car_negotiation", "It has 62,000 miles and it's a 2019.", None),
        ("apartment_lease_renewal", "Could you do 8% over my current rent?", "$1,566, which the tenant names, is ABOVE the range of $1,520 to $1,560."),
        ("apartment_lease_renewal", "Units like mine go for 1,540.", "$1,540, which the tenant names, is within the range of $1,520 to $1,560."),
        ("apartment_lease_renewal", "My income is 5,000 a month.", None),
        # No range is argued from there.
        ("freelance_scope_negotiation", "I'd need 2,100 for that.", None),
    ],
)
def test_the_character_is_told_where_a_price_it_hears_stands(scenario, line, told):
    logic = _info(_DEALS_PACK, scenario).logic
    ruling = begin_turn(logic, initial_state(logic), line, 1)
    assert [said for said in ruling.lines if " names, is " in said] == ([told] if told else [])


@pytest.mark.parametrize(
    "reply, wrong",
    [
        # Both written by the shipped model, to somebody who wants less.
        ("¡Listo! ¿Quieres un café solo o un café con leche?", True),
        ("¡Entendido! ¿Quieres un café solo o un café con leche? ¿Cuál quieres que te quite?", True),
        ("¿Te apetece un café con leche?", True),
        ("¿Quieres quitar el café solo o el café con leche?", False),
        ("¿Quieres que quite un café solo o un café con leche?", False),
        ("¿Cuál te quito, el café solo o el café con leche?", False),
        ("¿El café solo o el café con leche?", False),
        ("Would you like to remove the café solo or the café con leche?", False),
    ],
)
def test_rosa_does_not_offer_what_is_coming_off(reply, wrong):
    logic = _info(_CAFE_PACK, "spanish_coffee").logic
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "Un café con leche y un café solo.", 1)
    state = finish_turn(logic, state, ruling, "¡Marchando!").state
    ruling = begin_turn(logic, state, "Quite el café, por favor.", 2)
    assert dict(ruling.on_bill) == {"cafe_con_leche": 1, "cafe_solo": 1}
    problem = find_problem(logic, ruling, reply)
    assert (problem is not None and problem.code == "wrong_bill") == wrong, problem


@pytest.mark.parametrize(
    "before, line, reply, wrong",
    [
        # The shipped model's, of somebody who corrected one to two.
        ("", "Un cruasán también. No, perdón, dos.", "¡Marchando un cruasán y dos cruasán!", True),
        ("", "Dos cruasanes, por favor.", "¡Marchando un cruasán!", True),
        ("", "Dos cruasanes, por favor.", "¡Marchando dos cruasanes!", False),
        ("Un cruasán.", "Otro cruasán, por favor.", "¡Marchando un cruasán!", False),
        ("Un cruasán.", "Otro cruasán, por favor.", "¡Marchando dos cruasanes!", False),
        ("Un cruasán.", "Otro cruasán, por favor.", "¡Marchando tres cruasanes!", True),
    ],
)
def test_so_many_as_rosa_says_are_on_their_way_are_on_the_bill(before, line, reply, wrong):
    logic = _info(_CAFE_PACK, "spanish_coffee").logic
    state = initial_state(logic)
    if before:
        state = finish_turn(logic, state, begin_turn(logic, state, before, 1), "¡Marchando!").state
    ruling = begin_turn(logic, state, line, 2)
    problem = find_problem(logic, ruling, reply)
    assert (problem is not None and problem.code == "wrong_bill") == wrong, problem


def test_rosa_is_told_what_is_settled_and_held_to_it():
    logic = _info(_CAFE_PACK, "spanish_coffee").logic
    state = initial_state(logic)
    settled = "Ordered earlier, and settled: 1 × café con leche. Do not offer it or ask about it again."

    ruling = begin_turn(logic, state, "Un café con leche, por favor.", 1)
    assert not any("Ordered earlier" in line for line in ruling.lines)
    state = finish_turn(logic, state, ruling, "¡Un café con leche! ¿Algo para comer?").state

    ruling = begin_turn(logic, state, "Sí, un cruasán.", 2)
    assert settled in ruling.lines
    offers = "¡Perfecto! Un cruasán para ti. ¿Y te gustaría un café con leche también?"
    assert "on the customer's bill already" in check_reply(logic, ruling, offers, complete=True)
    said = repair_reply(logic, ruling, offers)
    assert "café con leche también" not in said and check_reply(logic, ruling, said, complete=True) is None
    assert check_reply(logic, ruling, "¡Perfecto! Un cruasán. ¿Algo más?", complete=True) is None
    state = finish_turn(logic, state, ruling, said).state
    assert state.tab == {_C: 1, _K: 1}

    # A line about the coffee, a request to hear it again and the bill are no
    # time to be told to leave it alone.
    for line in ("¿El café con leche lleva azúcar?", "¿Puede repetir, por favor?", "La cuenta, por favor."):
        ruling = begin_turn(logic, state, line, 3)
        assert not any("settled: 1 × café con leche" in said for said in ruling.lines), line


def test_the_spanish_cafe_reads_as_it_did():
    assert _bill("spanish_coffee", "Quisiera un café con leche, por favor.", "Y dos magdalenas.") == (
        {"cafe_con_leche": 1, "magdalena": 2}, "4,20 €",
    )
    assert _bill("spanish_coffee", "¿Cuánto cuesta el cruasán?", "No quiero la tarta.") == ({}, None)


# ── The range both sides argue from ──────────────────────────────────────────

_DEALS_PACK = _REPO_ROOT / "packs" / "official" / "everyday-negotiation"


@pytest.mark.parametrize(
    "scenario_id, span",
    [
        ("used_car_negotiation", (13500.0, 14200.0)),
        ("apartment_lease_renewal", (1520.0, 1560.0)),
        # Marcus is shown a contract and an hourly rate: one figure each, and no range.
        ("freelance_scope_negotiation", None),
    ],
)
def test_a_negotiation_over_comparables_names_their_range(scenario_id, span):
    assert _info(_DEALS_PACK, scenario_id).logic.negotiation.span == span


def test_rays_price_is_not_within_the_comparables_until_it_is():
    """The reply the local model wrote at $14,600, and the same words at $13,900."""
    logic = _info(_DEALS_PACK, "used_car_negotiation").logic
    state = initial_state(logic)
    rulings = []
    for turn, line in enumerate([
        "I'll give you 13,000.",
        "Comparable Civics are listed at 13,500 to 14,200.",
        "13,200 then.",
        "I can pay cash, today.",
    ], 1):
        ruling = begin_turn(logic, state, line, turn)
        rulings.append(ruling)
        state = finish_turn(logic, state, ruling, ruling.fallback).state
    assert [ruling.figure for ruling in rulings] == [15000, 14600, 14200, 13900]
    second, third, last = rulings[1:]
    assert "It is ABOVE the range of $13,500 to $14,200: it is not within it." in second.text
    assert "It is at the top of the range of $13,500 to $14,200" in third.text
    assert "It is within the range of $13,500 to $14,200" in last.text
    claim = " That's within the range of what comparable Civics are selling for."
    assert check_reply(logic, second, "I can bring it down to $14,600." + claim, complete=True) == (
        "the reply puts $14,600 within the range of $13,500 to $14,200; it is above it"
    )
    assert check_reply(logic, last, last.fallback + claim, complete=True) is None


def test_patricias_rent_is_placed_against_the_comparable_units():
    logic = _info(_DEALS_PACK, "apartment_lease_renewal").logic
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "Could you do 1,500 a month?", 1)
    assert ruling.figure == 1595
    assert "It is ABOVE the range of $1,520 to $1,560: it is not within it." in ruling.text
    assert check_reply(
        logic, ruling, "I can bring it to $1,595 a month, which is in line with the market.",
        complete=True,
    ) == "the reply puts $1,595 a month within the range of $1,520 to $1,560; it is above it"


def _run(logic, lines):
    state = initial_state(logic)
    rulings = []
    for turn, line in enumerate(lines, 1):
        ruling = begin_turn(logic, state, line, turn)
        rulings.append(ruling)
        state = finish_turn(logic, state, ruling, ruling.fallback).state
    return state, rulings


def test_citing_the_comparables_to_ray_offers_him_nothing():
    """The move the scenario asks for, in the words a buyer says it in.

    Read as an offer, "comps are 13,500 to 14,200" with Ray at $14,600 was a
    bid of $14,200, his next step: the deal closed on a price the buyer had
    only quoted.
    """
    logic = _info(_DEALS_PACK, "used_car_negotiation").logic
    state, rulings = _run(logic, [
        "Okay, thirteen thousand.",
        "I can pay cash today.",
        "Comps are 13,500 to 14,200.",
    ])
    last = rulings[-1]
    assert last.offer is None and last.kind == "counter" and last.earned_by == "cited_comps"
    assert (state.position, state.last_offer, state.agreed) == (14200, 13000, None)
    # The buyer's real offer afterwards is measured against their own last one.
    real = begin_turn(logic, state, "I'll give you 13,600.", 4)
    assert real.offer.value == 13600 and "going backwards" not in real.text


def test_citing_the_comparable_units_to_patricia_offers_her_nothing():
    """The line a tenant played on the local model: the range, then a question about it."""
    logic = _info(_DEALS_PACK, "apartment_lease_renewal").logic
    state, rulings = _run(logic, [
        "Hi Patricia. I got the renewal notice. Twelve percent is a lot. Could you do 1,500 a month?",
        "Comparable units in the building list at 1,520 to 1,560. Is 1,595 within that range?",
        "I've paid on time every month for three years.",
    ])
    assert [ruling.offer.value if ruling.offer else None for ruling in rulings] == [1500, None, None]
    assert [ruling.earned_by for ruling in rulings] == ["offer", "cited_comps", "payment_record"]
    # Her three steps, down to the least she can sign on a 12-month lease: not
    # stopped short at $1,560 as "the rent you asked for".
    assert [ruling.figure for ruling in rulings] == [1595, 1575, 1552]
    assert (state.position, state.last_offer) == (1552, 1500)


def test_a_price_ray_would_take_is_not_a_deal_until_it_is_offered():
    logic = _info(_DEALS_PACK, "used_car_negotiation").logic
    state, _ = _run(logic, ["Okay, thirteen thousand.", "I can pay cash today."])
    assert state.position == 14600
    # $14,200 is the next figure Ray would give. Brought up and not offered,
    # it is no deal and no step: he holds, and asks.
    named = begin_turn(logic, state, "I saw your competitor's ad, 14,200.", 3)
    assert (named.kind, named.why, named.figure, named.asks) == ("hold", "named_figure", None, 14200)
    assert named.fallback.endswith("Are you offering $14,200?")
    assert check_reply(logic, named, named.fallback, complete=True) is None
    after = finish_turn(logic, state, named, named.fallback).state
    assert (after.position, after.agreed, after.best_offer, after.last_offer) == (14600, None, 13000, 13000)
    # A yes makes it the buyer's offer, and that one Ray takes.
    yes = begin_turn(logic, after, "Yes.", 4)
    assert (yes.kind, yes.figure, yes.offer.how) == ("accept", 14200, "confirmed")
    # Plainly offered, the same price is a deal at once.
    assert begin_turn(logic, state, "I'll give you 14,200.", 3).kind == "accept"


@pytest.mark.parametrize(
    "scenario_id, lines, line, figure, question",
    [
        (
            "used_car_negotiation", ["Okay, thirteen thousand."],
            "This car is 13,400 all day.", 13400, "Are you offering $13,400?",
        ),
        (
            "apartment_lease_renewal", ["Could you do 1,500 a month?"],
            "That's 1,570, right?", 1570, "Are you offering $1,570 a month?",
        ),
        (
            "freelance_scope_negotiation", ["That's outside our contract.", "I'd estimate twenty hours."],
            "A template like that is 1,500 off the shelf.", 1500, "Are you asking for $1,500?",
        ),
    ],
)
def test_each_character_asks_about_a_figure_that_only_comes_up(scenario_id, lines, line, figure, question):
    logic = _info(_DEALS_PACK, scenario_id).logic
    state, _ = _run(logic, lines)
    ruling = begin_turn(logic, state, line, len(lines) + 1)
    assert ruling.offer is None and (ruling.kind, ruling.why, ruling.asks) == ("hold", "named_figure", figure)
    assert ruling.fallback.endswith(question)
    # The character's own line passes its own check whole, and at every word
    # of the way while it is still being said.
    assert check_reply(logic, ruling, ruling.fallback, complete=True) is None
    words = ruling.fallback.split()
    for count in range(1, len(words) + 1):
        assert check_reply(logic, ruling, " ".join(words[:count])) is None, words[:count]
    after = finish_turn(logic, state, ruling, ruling.fallback).state
    assert (after.position, after.last_offer, after.best_offer) == (
        state.position, state.last_offer, state.best_offer
    )
    # A yes makes it an offer, to be ruled on like one.
    yes = begin_turn(logic, after, "Yes.", len(lines) + 2)
    assert yes.offer is not None and (yes.offer.value, yes.offer.how) == (figure, "confirmed")


def test_patricia_cannot_add_up_a_year_of_rent_to_a_sum_of_her_own():
    """The shipped model: "A twelve-month lease at $1,575 would require a one-time payment of $19,500." It is $18,900."""
    logic = _info(_DEALS_PACK, "apartment_lease_renewal").logic
    state, _ = _run(logic, ["I've paid on time for three years.", "Comparable units list at 1,520 to 1,560."])
    assert state.position == 1575
    ruling = begin_turn(logic, state, "How much is that over the year?", 3)
    for wrong in (
        "A twelve-month lease at $1,575 would require a one-time payment of $19,500.",
        "At $1,575 a month, that adds up to $20,000 a year.",
    ):
        problem = find_problem(logic, ruling, wrong)
        assert problem is not None and problem.code == "figure_not_given", wrong
    for right in (
        "Twelve months at $1,575 comes to $18,900 over the year.",
        "At $1,575 a month, that's $18,900 a year.",
        "I'm at $1,575 a month. There's a $300 deposit for a pet.",
    ):
        assert find_problem(logic, ruling, right) is None, right


@pytest.mark.parametrize("reply, code", [
    # The first two are the shipped model's, true, and were taken for offers of $1,520.
    ("The neighborhood range is $1,520 to $1,560. While $1,520 is at the lower end, I’ve reviewed ownership policy and "
     "remain committed to a renewal at $1,595.", None),
    ("I hear you're considering the unit upstairs at $1,520. While that's within the neighborhood range, it's still "
     "below our current rate.", None),
    ("$1,520 a month is at the bottom of the market range. I'm at $1,595 a month.", None),
    ("$1,520 is within the neighborhood range, but this building is at $1,595.", None),
    ("You're considering the unit upstairs at $1,520. That's at the bottom of the neighborhood range.", None),
    ("$1,520 is below the market range.", "false_range"),
    ("You're considering the unit upstairs at $1,520. That's below the neighborhood range.", "false_range"),
    # "That" is the last figure said in the sentence before, and no other.
    ("You found $1,520 upstairs. I'm holding my price. That's within the range.", "false_range"),
    ("$1,520 is what I can offer you.", "wrong_offer"),
    ("$1,520 is within what ownership lets me do.", "wrong_offer"),
    ("The unit at $1,520 is yours.", "wrong_offer"),
    ("I can give you this unit at $1,520.", "wrong_offer"),
    ("A renewal at $1,520 a month.", "wrong_offer"),
])
def test_another_units_rent_is_placed_and_not_offered(reply, code):
    logic = _info(_DEALS_PACK, "apartment_lease_renewal").logic
    state, _ = _run(logic, ["The unit upstairs is listed at 1,520."])
    assert state.position == 1595
    problem = find_problem(logic, begin_turn(logic, state, "Is 1,520 below the market?", 2), reply)
    assert (problem.code if problem else None) == code


@pytest.mark.parametrize("reply, placed", [
    # The first is the shipped model's, with the rent $64 above the range.
    ("The market rates do show a rise, but our units are within the range of comparable properties.", False),
    ("Our rents are in line with the market.", False),
    ("Our units are above the range of comparable properties, and there are reasons for that.", True),
    ("Our units are well kept, and comparable ones list for $1,520 to $1,560.", True),
    ("Our apartments come with parking, which most comparable units don't have.", True),
])
def test_our_units_are_priced_as_this_one_is(reply, placed):
    logic = _info(_DEALS_PACK, "apartment_lease_renewal").logic
    ruling = begin_turn(logic, initial_state(logic), "Is this increase in line with the market?", 1)
    problem = find_problem(logic, ruling, reply)
    if placed:
        assert problem is None
    else:
        assert problem.text == "the reply puts $1,624 a month within the range of $1,520 to $1,560; it is above it"


@pytest.mark.parametrize("reply, stays", [
    # The first is the shipped model's, on the turn the rent came down from $1,624.
    ("I’ll need to maintain the lease at $1,595 per month as that reflects our property standards.", True),
    ("We maintain $1,595 a month.", True),
    ("I can lower it to $1,595 a month, and I'll maintain that rate for the year.", False),
    ("We maintain the building to a high standard. $1,595 a month is what I can offer.", False),
])
def test_a_rent_that_has_just_come_down_is_not_maintained(reply, stays):
    logic = _info(_DEALS_PACK, "apartment_lease_renewal").logic
    ruling = begin_turn(logic, initial_state(logic), "Could you do 1,500 a month?", 1)
    assert (ruling.kind, ruling.figure) == ("counter", 1595)
    problem = find_problem(logic, ruling, reply)
    assert (problem.code if problem else None) == ("says_nothing_moved" if stays else None)


def test_a_year_at_that_rent_is_a_yes_patricia_asks_about():
    logic = _info(_DEALS_PACK, "apartment_lease_renewal").logic
    state, _ = _run(logic, ["I've paid on time for three years."])
    assert state.position == 1595
    ruling = begin_turn(logic, state, "Okay, twelve months at that rent.", 2)
    assert (ruling.kind, ruling.why, ruling.asks_deal) == ("hold", "asked_for_deal", 1595)
    assert ruling.fallback == "So do we have a deal at $1,595 a month?"
    state = finish_turn(logic, state, ruling, ruling.fallback).state
    yes = begin_turn(logic, state, "Yes.", 3)
    assert (yes.kind, yes.figure) == ("accept", 1595)
    # Eighteen months is something to bargain with, whatever it is said at.
    longer = begin_turn(logic, _run(logic, ["Hello."])[0], "Okay, eighteen months at that rent.", 2)
    assert (longer.kind, longer.earned_by) == ("counter", "longer_lease")


@pytest.mark.parametrize("scenario_id, line, answer", [
    (
        "used_car_negotiation", "So is your price above or below what comparable Civics sell for?",
        "Comparable Civics go for $13,500 to $14,200. I'm at $15,500.",
    ),
    (
        "apartment_lease_renewal", "What do other tenants in this building pay?",
        "Comparable units list for $1,520 to $1,560. I'm at $1,624 a month.",
    ),
])
def test_a_question_about_the_market_has_a_true_answer_ready(scenario_id, line, answer):
    logic = _info(_DEALS_PACK, scenario_id).logic
    ruling = begin_turn(logic, initial_state(logic), line, 1)
    # A question is no reason to come down.
    assert (ruling.kind, ruling.moves, ruling.fallback) == ("hold", (), answer)
    assert check_reply(logic, ruling, answer, complete=True) is None


def test_the_salary_asked_for_can_be_spoken_of_for_the_rest_of_the_meeting():
    logic = _info(_REPO_ROOT / "packs" / "official" / "difficult-conversations", "ask_for_raise").logic
    state = initial_state(logic)
    for turn, (you, manager) in enumerate([
        ("This year I led the billing migration, and it cut support tickets by a third.", "What are you asking for?"),
        ("I'd like to move my salary to 98,000.", "You're asking for $98,000. What is that based on?"),
        ("On what the market pays for this role.", "And where does the $98,000 sit in that range?"),
        ("Right in the middle of it.", "I can't promise $98,000 this cycle. What would you do with a smaller step?"),
    ], 1):
        ruling = begin_turn(logic, state, you, turn)
        assert find_problem(logic, ruling, manager) is None, manager
        # A sum that nobody has said is still an invented one.
        assert find_problem(logic, ruling, "The band for this role tops out at $95,000.").code == "figure_not_given"
        # What is remembered is remembered when the conversation is opened again.
        state = load_state(logic, json.loads(json.dumps(finish_turn(logic, state, ruling, manager).state.to_dict())))
    assert state.heard.count(98000) == 1


def test_a_rent_that_only_comes_up_with_the_terms_of_the_last_offer_is_not_a_deal():
    # Patricia's last offer is a different deal: under her 12-month floor, on
    # an 18-month lease.
    logic = _info(_DEALS_PACK, "apartment_lease_renewal").logic
    state, _ = _run(logic, [
        "Could you do 1,500 a month?",
        "Comparable units list at 1,520 to 1,560.",
        "I've paid on time every month for three years.",
    ])
    assert state.position == 1552
    # The terms are what earn it, so she makes it: at her figure, not at one
    # the tenant only brought up.
    ruling = begin_turn(logic, state, "On an 18-month lease that's 1,545, right?", 4)
    assert ruling.offer is None and (ruling.named, ruling.asks) == (1545, None)
    assert (ruling.kind, ruling.figure) == ("final", 1540)
    # Plainly offered with those terms, 1,545 is taken with them.
    taken = begin_turn(logic, state, "With an 18-month lease, 1,545.", 4)
    assert taken.offer.clear and (taken.kind, taken.figure, taken.with_terms) == ("accept", 1545, True)


def test_a_change_asked_for_is_an_offer_in_every_negotiation():
    for scenario_id, position, last, lines in [
        ("used_car_negotiation", 14600.0, 13000.0, [("Knock 500 off.", 14100), ("Another 300 off and I'll sign.", 14300)]),
        ("apartment_lease_renewal", 1595.0, 1500.0, [("Another 20 off a month.", 1575), ("Can you come down another 25?", 1570)]),
        ("freelance_scope_negotiation", 600.0, None, [("Add another 200.", 800), ("Bump it up 200.", 800)]),
    ]:
        logic = _info(_DEALS_PACK, scenario_id).logic
        for line, value in lines:
            offer = read_offer(logic.negotiation, line, position, last, known=_shared_facts(logic))
            assert offer is not None and (offer.value, offer.clear) == (value, True), line


def test_what_the_work_costs_somewhere_else_is_not_marcuss_fee():
    logic = _info(_DEALS_PACK, "freelance_scope_negotiation").logic
    neg, known = logic.negotiation, _shared_facts(logic)
    assert read_offer(neg, "That would be 1,500.", 600.0, None, known=known).clear
    for line in [
        "That's 2,500 elsewhere.", "It's 2,500 at the other shop.", "That would be 2,500 at an agency.",
        "It'd be 2,500 from a studio.", "An agency would charge 2,500.",
    ]:
        assert read_offer(neg, line, 600.0, None, known=known) is None, line


def test_items_with_no_total_are_not_a_fee_asked_for():
    logic = _info(_DEALS_PACK, "freelance_scope_negotiation").logic
    neg, known = logic.negotiation, _shared_facts(logic)
    total = read_offer(neg, "That's 300 for the copy and 1,200 for the build, so 1,500 total.", 600.0, None, known=known)
    assert (total.value, total.clear) == (1500, True)
    # Two items and no sum: neither is the fee. The engine adds them up, and
    # the sum is a figure the character asks about, not one it rules on.
    items = read_offer(neg, "That's 300 for the copy. 1,200 for the build.", 600.0, None, known=known)
    assert (items.value, items.clear, items.firm) == (1500, False, False)


def test_one_of_two_standing_offers_is_taken_by_name():
    logic = _info(_DEALS_PACK, "apartment_lease_renewal").logic
    neg, known = logic.negotiation, _shared_facts(logic)
    # Patricia's last offer, 1,540 on an 18-month lease, and 1,570 without it.
    comes_with = _comes_with(logic, True)
    for line in ["The 1,570 one.", "Twelve months at 1,570.", "1,570.", "1,570 on twelve months."]:
        offer = read_offer(neg, line, 1540.0, 1500.0, also=1570.0, known=known, comes_with=comes_with)
        assert offer is not None and (offer.value, offer.clear) == (1570, True), line
    # Speech has no question mark: these may be asking.
    for line in ["What does 1,570 include", "Is 1,570 with parking", "Why 1,570", "1,570 on how many months"]:
        assert read_offer(neg, line, 1540.0, 1500.0, also=1570.0, known=known, comes_with=comes_with) is None, line


# With Patricia at $1,595 a month. 8 percent over the $1,450 the tenant pays
# now comes to $1,566.
PERCENT_OFFERED = [
    "8 percent.", "8%.", "Okay, 8 percent then.", "8 percent and I'll sign today.", "8 percent works for me.",
    "8 percent is fair.", "Would you take 8 percent?", "I can do 8 percent.", "I could live with 8 percent.",
    "Eight percent, final offer.", "8 percent is my offer.", "8 percent on an 18-month lease.",
    "Honestly, 8 percent seems fair to me.", "8% and we have a deal.",
]
PERCENT_NOT_OFFERED = [
    "I thought it was 8 percent.", "The paper says rents rose 8 percent.", "Rents went up 8 percent around here.",
    "My neighbor's went up 8 percent.", "8 percent is what my friend got.", "You said 8 percent on the phone.",
    "Inflation was 8 percent.", "That's 8 percent, right?", "8 percent? Really?", "8 percent is too much.",
]


@pytest.mark.parametrize("line", PERCENT_OFFERED)
def test_a_percentage_plainly_offered_is_a_clear_offer_of_the_rent_it_comes_to(line):
    logic = _info(_DEALS_PACK, "apartment_lease_renewal").logic
    offer = read_offer(logic.negotiation, line, 1595.0, 1500.0, known=_shared_facts(logic))
    assert offer is not None and (offer.value, offer.how, offer.clear) == (1566, "percent", True)


@pytest.mark.parametrize("line", PERCENT_NOT_OFFERED)
def test_a_percentage_that_only_comes_up_is_not_a_clear_offer(line):
    logic = _info(_DEALS_PACK, "apartment_lease_renewal").logic
    offer = read_offer(logic.negotiation, line, 1595.0, 1500.0, known=_shared_facts(logic))
    assert offer is None or not offer.clear


def test_a_percentage_that_only_comes_up_is_asked_about_with_its_arithmetic_done():
    logic = _info(_DEALS_PACK, "apartment_lease_renewal").logic
    state = initial_state(logic)
    first = begin_turn(logic, state, "How about 1,500?", 1)
    state = finish_turn(logic, state, first, first.fallback, []).state
    assert state.position == 1595
    ruling = begin_turn(logic, state, "I thought it was 8 percent.", 2)
    assert ruling.offer is None and (ruling.named, ruling.asks) == (1566, 1566)
    assert ruling.lines[0].startswith(
        "In the line below, the tenant mentions 8% over $1,450 a month, which comes to $1,566 a month, "
        "without plainly offering it, and gives you no new reason to move."
    )
    assert ruling.fallback.endswith("Are you offering $1,566 a month?")
    assert check_reply(logic, ruling, ruling.fallback, complete=True) is None
    after = finish_turn(logic, state, ruling, ruling.fallback, []).state
    assert report(logic, after, "Patricia")["ledger"]["rows"][-1]["text"] == (
        "You mentioned $1,566 a month without plainly offering it, which is not an offer. Patricia "
        "asked whether you were offering it, and nothing else changed."
    )
    yes = begin_turn(logic, after, "Yes.", 3)
    assert (yes.offer.value, yes.offer.how) == (1566, "confirmed")


def test_another_two_percent_names_no_rent():
    neg = _info(_DEALS_PACK, "apartment_lease_renewal").logic.negotiation
    # Two percent more than a percentage already said: not 2% over the current rent.
    for line in ["I can go another 2 percent.", "Another 2 percent."]:
        assert read_offer(neg, line, 1595.0, 1508.0) is None, line
    offer = read_offer(neg, "I can do 5 percent.", 1595.0, 1508.0)
    assert (offer.value, offer.how, offer.clear) == (1523, "percent", True)


def test_the_tenants_own_raise_is_read_from_the_rent_they_last_offered():
    logic = _info(_DEALS_PACK, "apartment_lease_renewal").logic
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "I can do 4 percent.", 1)
    state = finish_turn(logic, state, ruling, ruling.fallback, []).state
    assert (state.position, state.last_offer) == (1595, 1508)
    ruling = begin_turn(logic, state, "I can go 20 more.", 2)
    assert ruling.offer.value == 1528 and ruling.kind == COUNTER
    # "Another 20." could be 20 off the rent or 20 more from the tenant: Patricia asks.
    state = finish_turn(logic, state, ruling, ruling.fallback, []).state
    open_ = begin_turn(logic, state, "Another 20.", 3)
    assert open_.offer is None and open_.asks == state.position - 20
    assert open_.fallback.endswith(f"Are you offering ${state.position - 20:,.0f} a month?")


def test_patricia_does_not_say_she_can_go_no_lower_before_her_last_offer():
    logic = _info(_DEALS_PACK, "apartment_lease_renewal").logic
    state = initial_state(logic)
    ruling = None
    for turn, line in enumerate([
        "I can do 4 percent.",
        "The unit upstairs is listed at 1,520, and I've never paid late.",
        "I can go 20 more.",
        "Another 20.",
        "No, take another 20 off.",
    ], 1):
        if ruling is not None:
            state = finish_turn(logic, state, ruling, ruling.fallback, []).state
        ruling = begin_turn(logic, state, line, turn)
    # The last step of the ladder, with the rent on a longer lease still to offer.
    assert ruling.position_before == 1552 and ruling.more_to_give and not state.final_offered
    said = "I appreciate your flexibility, but I\u2019m unable to go below $1,552."
    problem = find_problem(logic, ruling, said, complete=True)
    assert problem is not None and problem.code == "false_limit"
    assert check_reply(logic, ruling, "I appreciate your flexibility, but I'm at $1,552 a month.", complete=True) is None


def test_a_fact_keeps_its_name():
    logic = _info(_DEALS_PACK, "apartment_lease_renewal").logic
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "I can do 4 percent.", 1)
    state = finish_turn(logic, state, ruling, ruling.fallback, []).state
    ruling = begin_turn(logic, state, "The unit upstairs is listed at 1,520, and I've never paid late.", 2)
    assert ruling.kind == COUNTER and ruling.figure == 1575
    # Written by the shipped model: the rent proposed, called the current rent.
    said = (
        "I see you\u2019ve noted the unit upstairs is listed at $1,520. While that\u2019s a useful benchmark, "
        "our current rent of $1,575 remains above the market range."
    )
    problem = find_problem(logic, ruling, said, complete=True)
    assert problem is not None and problem.code == "wrong_fact"
    assert problem.text == "the reply gives the current rent as $1,575 a month; it is $1,450 a month"
    for reply in [
        "Your current rent is $1,450, and I can come down to $1,575.",
        "The current rent of $1,450 was set two years ago. I can do $1,575.",
        "The renewal notice says $1,624. I can do $1,575.",
        "I can do $1,575 a month. Is the current rent $1,575? No, it is not.",
    ]:
        assert check_reply(logic, ruling, reply, complete=True) is None, reply
    problem = find_problem(logic, ruling, "The renewal notice says $1,575, and that is what I can do.", complete=True)
    assert problem is not None and problem.code == "wrong_fact"

    car = _info(_DEALS_PACK, "used_car_negotiation").logic
    state = initial_state(car)
    ruling = begin_turn(car, state, "I can do 13,000.", 1)
    assert ruling.figure == 15000
    problem = find_problem(car, ruling, "The list price is $15,000, and that's where I am.", complete=True)
    assert problem is not None and problem.code == "wrong_fact"
    assert problem.text == "the reply gives the list price as $15,000; it is $15,500"
    assert check_reply(car, ruling, "The list price is $15,500, and I can do $15,000.", complete=True) is None
    # Asked, it gives the fact no figure.
    named = [("Current rent", 1450.0)]
    assert [(fact.name, fact.said.value, fact.value) for fact in facts_named(
        "The current rent is $1,575.", logic.guard, named
    )] == [("current rent", 1575, 1450)]
    assert facts_named("The current rent is $1,575?", logic.guard, named) == []
    # A figure kept from the player is never named in what the model is told went wrong.
    private = find_problem(car, ruling, "Ray's floor is $15,000, and that's where I am.", complete=True)
    assert private is None or (private.code != "wrong_fact" and "13,800" not in private.text)
    # A label that is a sentence begun, or one word, is no name to hold a figure to.
    assert facts_named("Comparable Civics sell from $14,000.", car.guard, [("Comparable Civics sell from", 13500)]) == []
    assert facts_named("The rent is $1,575.", logic.guard, [("Rent", 1450)]) == []


def _marcus_after_a_concession():
    """Marcus at $1,000, asked for $2,400, hears "I can come down 300": $2,100, and he moves to $1,500."""
    logic = _info(_DEALS_PACK, "freelance_scope_negotiation").logic
    state = initial_state(logic)
    for turn, line in enumerate([
        "I'd need 2,400 for the three extra pages.",
        "Our contract covers five pages, and these three are about 15 hours of work.",
    ], 1):
        ruling = begin_turn(logic, state, line, turn)
        state = finish_turn(logic, state, ruling, ruling.fallback, []).state
    return logic, state, begin_turn(logic, state, "I can come down 300.", 3)


def test_coming_down_is_the_freelancers_own_move_and_marcus_moves_too():
    logic, state, ruling = _marcus_after_a_concession()
    assert state.position == 1000 and state.last_offer == 2400
    assert ruling.offer.value == 2100 and ruling.kind == COUNTER and ruling.figure == 1500
    assert set(ruling.theirs) == {2400, 2100}


#: What the local model wrote for that ruling: Marcus's own new figure, put in
#: the freelancer's mouth.
PUT_IN_THE_PLAYERS_MOUTH = [
    "Alright, I see you're willing to drop to $1,500. That’s a step up from the $1,000 I was offering, "
    "but I’ve got to be honest — my CEO is watching this launch date closely.",
    "You offered $1,500, so let's do that.",
    "Your offer of $1,500 works for me.",
    "So you're asking $1,500 now. I can do that.",
    "You're at $1,500, which I can live with.",
    "You've come down to $1,500, and I can do $1,500.",
]
#: ...and wanted, which is said of them and is no offer either.
WANTED_BY_THE_PLAYER = [
    "I see you're aiming for $1,500, and that's a lot higher than the original offer.",
    "You're looking for $1,500, and I can do that.",
    "So you're after $1,500. I can do that.",
    "You want $1,500, and that's what I can do.",
]
SAID_OF_WHAT_THE_PLAYER_DID_SAY = [
    "You're aiming for $2,100, and I can do $1,500.",
    "You're looking at $1,500 for the three pages.",
    "You're asking $2,100, and I can do $1,500.",
    "I can do $1,500. You're at $2,100, I know.",
    "You came down to $2,100. I can stretch to $1,500.",
    "You said $2,400 before. I can do $1,500.",
    "Your ask of $2,100 is still a lot. $1,500 is what I can find.",
    # Asked, or hung on a condition, it claims nothing.
    "If you're willing to do it for $1,500, we have something.",
    "Are you okay with $1,500? That's what I can do.",
    "Okay. $1,500, and that's a stretch for us.",
]


@pytest.mark.parametrize("reply, said", [
    *((reply, "put forward $1,500, a figure the developer never offered") for reply in PUT_IN_THE_PLAYERS_MOUTH),
    *((reply, "said $1,500, a figure the developer never said") for reply in WANTED_BY_THE_PLAYER),
])
def test_a_figure_put_in_the_players_mouth_is_found(reply, said):
    logic, _, ruling = _marcus_after_a_concession()
    problem = find_problem(logic, ruling, reply, complete=True)
    assert problem is not None and problem.code == "wrong_attribution"
    assert problem.text == f"the reply says the developer {said}"
    # What is kept says where Marcus stands, and puts nothing in anybody's mouth.
    repaired = repair_reply(logic, ruling, reply)
    assert "$1,500" in repaired and check_reply(logic, ruling, repaired, complete=True) is None


@pytest.mark.parametrize("reply", SAID_OF_WHAT_THE_PLAYER_DID_SAY)
def test_a_figure_the_player_did_say_may_be_said_of_them(reply):
    logic, _, ruling = _marcus_after_a_concession()
    assert check_reply(logic, ruling, reply, complete=True) is None


def _marcus_asked_why():
    """...and then hears "Why would I do it for 1,500?": a figure said, and turned down."""
    logic, state, ruling = _marcus_after_a_concession()
    state = finish_turn(logic, state, ruling, ruling.fallback, []).state
    return logic, state, begin_turn(logic, state, "Why would I do it for 1,500?", 4)


def test_a_figure_the_player_turned_down_was_said_and_was_not_offered():
    logic, _, ruling = _marcus_asked_why()
    assert ruling.offer is None and ruling.position_before == 1500
    assert 1500 in ruling.said and 1500 not in ruling.theirs
    # The freelancer did say $1,500...
    assert check_reply(logic, ruling, "You said $1,500 yourself. That's what I can do.", complete=True) is None
    # ...and never offered to work for it.
    for reply in [
        "I see you're willing to do it for $1,500. Good.",
        "You're okay with $1,500, then. That's what I can do.",
    ]:
        problem = find_problem(logic, ruling, reply, complete=True)
        assert problem is not None and problem.code == "wrong_attribution", reply
    # A figure nobody said is not theirs either way.
    problem = find_problem(logic, ruling, "You mentioned $1,000 earlier. I'm at $1,500.", complete=True)
    assert problem is not None and problem.code == "wrong_attribution"
    assert problem.text == "the reply says the developer said $1,000, a figure the developer never said"


def test_a_question_or_a_condition_puts_nothing_in_the_players_mouth():
    logic, _, ruling = _marcus_asked_why()
    assert said_of_listener("I see you're willing to do it for $1,500.", logic.guard) != []
    for reply in [
        "So you're willing to do it for $1,500?",
        "If you're willing to do it for $1,500, we have something.",
        "Once you're at $1,500 we can wrap this up. $1,500 is what I can do.",
    ]:
        assert said_of_listener(reply, logic.guard) == [], reply
        assert check_reply(logic, ruling, reply, complete=True) is None, reply


def test_every_figure_the_player_said_can_still_be_talked_about_later():
    logic = _info(_DEALS_PACK, "used_car_negotiation").logic
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "My budget was 12,500 but I can do 13,000.", 1)
    assert ruling.offer.value == 13000 and set(ruling.said) == {12500, 13000}
    state = finish_turn(logic, state, ruling, ruling.fallback, []).state
    assert set(state.heard) == {12500, 13000}
    later = begin_turn(logic, state, "The tires are worn.", 2)
    assert check_reply(logic, later, "You said $12,500 was your budget. It's still $15,000.", complete=True) is None
    # Said, and never offered.
    problem = find_problem(logic, later, "You offered $12,500, and I'm at $15,000.", complete=True)
    assert problem is not None and problem.code == "wrong_attribution"
    assert check_reply(logic, later, "You offered $13,000. I'm at $15,000.", complete=True) is None


def test_a_yes_makes_the_characters_price_the_players_too():
    logic = _info(_DEALS_PACK, "used_car_negotiation").logic
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "I can do 13,000.", 1)
    state = finish_turn(logic, state, ruling, ruling.fallback, []).state
    yes = begin_turn(logic, state, "Deal.", 2)
    assert yes.kind == ACCEPT and yes.figure == 15000
    assert check_reply(logic, yes, "Great, you're okay with $15,000. Let's do the paperwork.", complete=True) is None


#: The fee of the contract already signed, said as what the contract says.
CONTRACT_FEE_ON_RECORD = [
    "Because the contract clearly defined five pages at $4,800. Adding three more pages takes about 15 hours "
    "of work. $1,500 is fair.",
    "The contract was $4,800 for five pages. $1,500 for three more is fair.",
    "We agreed on $4,800 for five pages. I can do $1,500 for these.",
    "You signed for five pages at $4,800. $1,500 is fair for three.",
    "We're already paying $4,800. I can do $1,500.",
    "The original five pages came to $4,800. $1,500 is fair.",
    "That's on top of the $4,800 contract. $1,500 is what I can do.",
    "$4,800 was for five pages. $1,500 for three is fair.",
]
#: The same figure put forward: an offer Marcus cannot make.
CONTRACT_FEE_OFFERED = [
    "Fine, $4,800.",
    "I can do $4,800.",
    "Okay, $4,800 for the three pages.",
    "Okay, $4,800, I'll sign the contract.",
    "I'll sign a new contract for $4,800.",
    "We can do a new contract at $4,800.",
    "Let's amend the contract to $4,800.",
]


@pytest.mark.parametrize("reply", CONTRACT_FEE_ON_RECORD)
def test_the_contracts_fee_may_be_said_as_what_the_contract_says(reply):
    logic, _, ruling = _marcus_asked_why()
    assert check_reply(logic, ruling, reply, complete=True) is None


@pytest.mark.parametrize("reply", CONTRACT_FEE_OFFERED)
def test_the_contracts_fee_is_never_marcuss_to_offer(reply):
    logic, _, ruling = _marcus_asked_why()
    problem = find_problem(logic, ruling, reply, complete=True)
    assert problem is not None and problem.code == "wrong_offer", reply


def test_only_a_fact_a_document_holds_is_on_record():
    # What comparable cars sell from is out of Ray's reach too, and no
    # contract says it: "we agreed on" it would be a deal nobody made.
    logic = _info(_DEALS_PACK, "used_car_negotiation").logic
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "I can do 13,000.", 1)
    for reply, code in [
        ("We agreed on $13,500. I'm at $15,000.", "false_agreement"), ("The agreement was $13,500, and it's $15,000.", "wrong_offer"),
    ]:
        problem = find_problem(logic, ruling, reply, complete=True)
        assert problem is not None and problem.code == code, reply


def test_a_count_is_not_a_sum_of_money():
    logic, _, ruling = _marcus_asked_why()
    for reply in [
        "$1,500 for three more is fair.",
        "It's just three more. $1,500 covers it.",
        "You want three more? $1,500 is what I can do.",
    ]:
        assert check_reply(logic, ruling, reply, complete=True) is None, reply
    # A sum of money is still held to the figures on the table...
    problem = find_problem(logic, ruling, "That's $300 more than I planned. $1,500 it is.", complete=True)
    assert problem is not None and problem.code == "false_difference"
    # ...and a move the ruling did not make is still one, however small it is said.
    problem = find_problem(logic, ruling, "I'll add three more. $1,500.", complete=True)
    assert problem is not None and problem.code == "wrong_change"
    car = _info(_DEALS_PACK, "used_car_negotiation").logic
    state = initial_state(car)
    hold = begin_turn(car, state, "The tires are worn.", 1)
    assert check_reply(car, hold, "It's got 20 more horsepower than the base model. $15,500.", complete=True) is None
    # A rent moves by tens: twelve dollars a month is a sum there.
    lease = _info(_DEALS_PACK, "apartment_lease_renewal").logic
    state = initial_state(lease)
    hold = begin_turn(lease, state, "That's a lot.", 1)
    problem = find_problem(lease, hold, "That's 12 more a month than last year. It's $1,624.", complete=True)
    assert problem is not None and problem.code == "false_difference"


def test_the_clarifying_question_is_not_a_figure_put_in_the_players_mouth():
    logic = _info(_DEALS_PACK, "used_car_negotiation").logic
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "They knocked 500 off at CarMax.", 1)
    assert ruling.asks == 15000
    for reply in [
        ruling.fallback,
        "It's $15,500. You mentioned $15,000. Is that your offer?",
        "I'm at $15,500. So you're offering $15,000?",
    ]:
        assert check_reply(logic, ruling, reply, complete=True) is None, reply
    # Said flatly, of a figure the buyer only brought up, it is the same mistake.
    assert find_problem(logic, ruling, "You offered $14,000, and I'm at $15,500.", complete=True).code in (
        "figure_not_given", "wrong_offer", "wrong_attribution"
    )


def test_a_rate_is_not_the_fee_marcus_is_asked_for():
    """Marcus pays any fee up to the next figure he would have offered anyway.
    "My rate is 250 an hour", read as an ask of $250, would close the deal
    there on the first line."""
    logic = _info(_DEALS_PACK, "freelance_scope_negotiation").logic
    neg = logic.negotiation
    for line in [
        "I charge 500 a page.", "My rate is 250 an hour.", "It's five hundred each.", "Each page is 500.",
        "A page like that is 700 anywhere else.",
    ]:
        assert read_offer(neg, line, 0.0) is None, line
    first = begin_turn(logic, initial_state(logic), "My rate is 250 an hour.", 1)
    assert first.offer is None and first.named is None and first.kind != "accept"
    # The sum a rate comes to, and the price of the work, are the ask.
    for line, figure in [
        ("Three pages at five hundred each is 1,500.", 1500),
        ("Twenty hours at 75 an hour comes to 1,500.", 1500),
        ("That'd be 1,500.", 1500),
        ("It would be 1,800 for all four.", 1800),
        ("The extra pages come to 1,500.", 1500),
        ("I can do all three for 1,500.", 1500),
        ("Let's do all three before launch at fifteen hundred.", 1500),
        ("That's 300 for the copy and 1,200 for the build, so 1,500 total.", 1500),
    ]:
        offer = read_offer(neg, line, 0.0)
        assert offer is not None and (offer.value, offer.clear) == (figure, True), line
    # Items priced with no total leave it open what is being asked for.
    items = read_offer(neg, "That's 300 for the copy and 1,200 for the build.", 0.0)
    assert items is not None and not items.clear
    # A rent by the month is the rent: the lease's own period is no rate.
    rent = _info(_DEALS_PACK, "apartment_lease_renewal").logic.negotiation
    assert read_offer(rent, "I could do 1,520 a month.", 1595.0, 1500.0).value == 1520


#: Each shipped negotiation with a few lines that move it, the words of an
#: offer, and figures to look for one the character would take at each step.
_HAGGLES = {
    "used_car_negotiation": (
        ["I'll give you 13,000.", "The comps say 13,500 to 14,200.", "I'll walk away then."],
        "I'll give you {}.", range(12500, 15600, 100),
    ),
    "apartment_lease_renewal": (
        ["Could you do 1,450 a month?", "Comparable units list at 1,520 to 1,560.", "I've paid on time for three years."],
        "I'll pay {}.", range(1400, 1625, 5),
    ),
    "freelance_scope_negotiation": (
        ["I'd need $2,400 for that.", "It isn't in the contract.", "It's 20 hours of work."],
        "I'd need {}.", range(2500, 500, -50),
    ),
}


@pytest.mark.parametrize("scenario_id", sorted(_HAGGLES))
def test_a_figure_that_is_only_talked_about_never_closes_the_deal(scenario_id):
    lines, offer, figures = _HAGGLES[scenario_id]
    logic = _info(_DEALS_PACK, scenario_id).logic
    state, closed, asked = initial_state(logic), [], []
    for step in range(len(lines) + 1):
        taken = next(
            f"${figure:,}" for figure in figures
            if begin_turn(logic, state, offer.format(f"${figure:,}"), step + 1).kind == ACCEPT
        )
        closed += [
            line for words in (
                ", that's what my neighbor paid.", ". That's too much.", " is more than I have.", ", which is a lot.",
                " would be nice.", " — that's what they want across town.", ". I can't do that.", ". No way.",
                ". I'd have to think about it.", ". They paid that in Dayton.", "? Really?", ". Is that your price?",
            ) if begin_turn(logic, state, line := taken + words, step + 1).kind == ACCEPT
        ]
        asked += [
            line for words in (".", ". That's my final offer.", ". Take it or leave it.", ". Deal?", " works for me.")
            if begin_turn(logic, state, line := taken + words, step + 1).kind != ACCEPT
        ]
        if step < len(lines):
            ruling = begin_turn(logic, state, lines[step], step + 1)
            state = finish_turn(logic, state, ruling, ruling.fallback, []).state
    assert closed == [] and asked == []


def test_every_negotiation_says_that_a_figure_not_offered_is_not_an_offer():
    for scenario_id in ("used_car_negotiation", "apartment_lease_renewal", "freelance_scope_negotiation"):
        explain = " ".join(_info(_DEALS_PACK, scenario_id).logic.explain)
        assert "you only cited" in explain and "it counted only once you said yes" in explain, scenario_id
