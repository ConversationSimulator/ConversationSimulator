# SPDX-License-Identifier: Apache-2.0
"""The bar the demo's five conversations were tuned to, held for every scenario that ships.

The demo's review (issue #580) and its gate found what makes a conversation
read as authored rather than improvised, and fixed it in the five the demo
plays; tests/test_demo_npc_content.py pins those. A scenario outside the demo
is played by the same engine and the same model, so the same faults show
there: a conversation two bad lines can end, a warning that never gets said
because the ending comes first, a rule keyed on a setting the prompt does not
show, a prompt so full that the character forgets what was said.

This checks the general ones on every scenario in the official packs and the
sample pack, straight from the files that ship:

- success is the rules' to decide, so no meter can end a conversation in
  success after a couple of strong lines;
- no meter can end one in failure in its first turns, and an event that warns
  of a failure is said at least a turn before it;
- every event can still be said: none waits for a state the rules never leave
  the conversation in;
- every state variable says what it means, in full, in the prompt, and none
  repeats the character's hidden agenda;
- no rule depends on a setting the prompt never shows, and a language
  partner has a correction rule for every level the scenario offers;
- every difficulty level has a name and a description of its own, about this
  character, and the model is shown it;
- the prompt keeps the conversation's memory: with the rules, a full
  transcript window and events speaking, at every level, it is not cut down,
  and it fits the engine's context with room for the longest reply.
"""
from __future__ import annotations

import functools
import itertools
import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

import pytest
import yaml

from convsim_core.runtime.launch import DEFAULT_CONTEXT_LENGTH
from convsim_core.scenario_logic import (
    begin_turn,
    decides_success,
    finish_turn,
    initial_state,
    position_lines,
    success_allowed,
)
from convsim_core.scenario_state import (
    build_variable_defs,
    evaluate_event_triggers,
    initialize_state,
)
from convsim_core.services.reply_speed import REPLY_SPEED_PROFILES
from convsim_core.services.safety_policy_service import load_safety_policy
from convsim_core.services.turn_pipeline import _safety_policy_config_to_prompt_policy
from convsim_prompt import (
    EVENTS_BUDGET_ALLOWANCE,
    LOGIC_BUDGET_ALLOWANCE,
    compose_turn_prompt,
)
from convsim_prompt.types import PromptComposerInput, SessionState, TranscriptEntry

from tests.test_demo_npc_content import (
    _lead_ins,
    _margin,
    _runs,
    _turns_to_ending,
    _turns_to_event,
    _words,
)
from tests.test_pack_scenario_logic import _IDS, _WITH_RULES, _doc, _info

_OFFICIAL = "official"
_LOGIC_LAYERS = ("SCENARIO_LOGIC", "LOGIC_STATE", "LOGIC_RULING")
_LEVELS = ("warm", "standard", "hard", "adversarial")
_LEVEL_LABELS = {"warm": "Warm-up", "standard": "Standard", "hard": "Hard", "adversarial": "Adversarial"}

# Events written for the character's first reply: true at the defaults on
# purpose (tests/test_scenario_state_wiring.py pins the two, and why).
_FIRST_REPLY_EVENTS = {
    ("holding_your_ground", "first_test"),
    ("hostile_executive_interview", "credibility_challenge"),
}


def _is_official(pack_dir: Path) -> bool:
    return pack_dir.parent.name == _OFFICIAL


def _levels(pack_dir: Path, scenario_id: str) -> List[str]:
    return list(_doc(pack_dir, scenario_id)["difficulty"]["options"])


@functools.lru_cache(maxsize=None)
def _policy(pack_dir: Path):
    manifest = yaml.safe_load((pack_dir / "manifest.yaml").read_text(encoding="utf-8"))
    return _safety_policy_config_to_prompt_policy(
        load_safety_policy(pack_dir / manifest["safety"]["policy"])
    )


def _first_name(pack_dir: Path, scenario_id: str) -> str:
    return _info(pack_dir, scenario_id).scenario_data.npc.display_name.split()[0]


# ── Playing the rules, with no model ──────────────────────────────────────────


def _golden_lines(pack_dir: Path, scenario_id: str) -> List[str]:
    """The player's lines of the pack's own fixtures for this scenario."""
    lines: List[str] = []
    for path in sorted((pack_dir / "tests").glob(f"*_{scenario_id}*.yaml")):
        fixture = yaml.safe_load(path.read_text(encoding="utf-8"))
        if fixture.get("scenario_id") != scenario_id:
            continue
        for turn in fixture.get("turns") or []:
            if turn.get("player_input"):
                lines.append(" ".join(str(turn["player_input"]).split()))
    return lines


def _plays(pack_dir: Path, scenario_id: str) -> Dict[str, List[Tuple[str, List[str]]]]:
    """Scripted conversations, as (player line, moves the model reports) per turn.

    The fixtures' lines as written; the same with every move a success can
    need reported each turn, which walks the stages; one play per move the
    model judges, reporting that move alone; one per move code finds by its
    words, saying those words every turn; and a player who says "Okay." until
    the turns run out, which is what a stage's follow-ups are for.
    """
    logic = _info(pack_dir, scenario_id).logic
    lines = _golden_lines(pack_dir, scenario_id)
    assert lines, f"{scenario_id}: no fixture in the pack plays it"
    failing = {r.move for r in logic.fail_on}
    judged = [m.id for m in logic.model_moves]
    helpful = [m for m in judged if m not in failing]
    plays = {
        "as written": [(line, []) for line in lines],
        "as written, twice": [(line, []) for line in lines + lines],
        "every helpful move": [(line, helpful) for line in lines + lines],
        "okay": [("Okay.", [])] * 14,
    }
    for move in judged:
        plays[f"only {move}"] = [(line, [move]) for line in lines + lines]
    for move in logic.moves:
        if move.phrases and not move.both and move.number is None:
            said = " ".join([move.phrases[0], *move.also[:1]]).capitalize() + "."
            plays[f"saying {move.id}"] = [(said, [])] * 8
    return plays


@functools.lru_cache(maxsize=None)
def _played(pack_dir: Path, scenario_id: str):
    """Every turn of every play: (play, turn, state before, ruling, variables after, ended)."""
    info = _info(pack_dir, scenario_id)
    logic = info.logic
    turns = []
    for name, script in _plays(pack_dir, scenario_id).items():
        state = initial_state(logic)
        for number, (line, moves) in enumerate(script[: info.max_turns], 1):
            ruling = begin_turn(logic, state, line, number)
            result = finish_turn(logic, state, ruling, ruling.fallback or "", moves)
            turns.append((name, number, state, ruling, dict(result.variables), result.ending))
            state = result.state
            if result.ending:
                break
    return turns


# ── Success is the rules' ─────────────────────────────────────────────────────


@pytest.mark.parametrize("pack_dir, scenario_id", _WITH_RULES, ids=_IDS)
def test_success_is_decided_by_the_rules_not_by_a_meter(pack_dir, scenario_id):
    """Why nothing here asks how soon a meter could end a conversation in
    success: none can. Two strong lines used to end behavioral_interview; a
    deal, or the last stage with what it requires, is what ends one now."""
    logic = _info(pack_dir, scenario_id).logic
    assert decides_success(logic)
    assert not success_allowed(logic, initial_state(logic))


# ── Failure ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("pack_dir, scenario_id", _WITH_RULES, ids=_IDS)
def test_no_meter_ends_a_conversation_in_failure_in_its_first_turns(pack_dir, scenario_id):
    """The failure meter is the model's to move, by at most its per-turn limit.

    At 15 a turn, two bad lines ended coworker_feedback (defensiveness 65,
    failure over 90) and stretch_role_interview (conviction 35, failure under
    15): the second line of the conversation, before anything could be
    recovered. The demo's five need three.
    """
    info = _info(pack_dir, scenario_id)
    failure = info.ending_conditions["failure"]
    assert failure["type"] in ("variable_above", "variable_below")
    assert failure["variable"] not in info.logic.derived_variables, (
        "a failure on a variable the rules set is the rules' to decide: say so in logic.fail_on"
    )
    turns = _turns_to_ending(info, "failure")
    assert turns is not None, f"failure cannot be reached in {info.max_turns} turns"
    assert turns >= 3, f"failure after {turns} turns"


@pytest.mark.parametrize("pack_dir, scenario_id", _WITH_RULES, ids=_IDS)
def test_a_warning_is_said_before_the_failure_it_leads_into(pack_dir, scenario_id):
    """An event speaks on the turn after its threshold is crossed; the ending
    is read at the end of the turn that crosses its own. Less than one
    per-turn step apart, one line passes both and the conversation ends on a
    warning nobody heard (graceful_exit's discomfort_high, the language
    scenarios' comprehension_low)."""
    info = _info(pack_dir, scenario_id)
    for event, kind in _lead_ins(info):
        if kind != "failure":
            continue  # success is the rules'
        margin = _margin(info, event, kind)
        assert margin >= 1, f"failure can end the session before {event.id} speaks (margin {margin:.2f})"


# ── Every event can still be said ─────────────────────────────────────────────


def _fires(event, variables: Dict[str, float]) -> bool:
    return bool(evaluate_event_triggers(dict(variables), 2, [event], set()))


@pytest.mark.parametrize("pack_dir, scenario_id", _WITH_RULES, ids=_IDS)
def test_every_event_can_still_be_said(pack_dir, scenario_id):
    """An event waits for a state; the rules decide which states a conversation
    is ever left in. hostile_executive_interview kept an event for the third
    time the candidate backs down, and the rules end the interview on the
    second.

    An event on a variable the model moves must be within reach of its
    per-turn limit before the turns run out. An event on a variable the rules
    set must be true in some state a played conversation is left in while it
    is still going.
    """
    info = _info(pack_dir, scenario_id)
    defs = build_variable_defs(info.state_variable_overrides)
    defaults = initialize_state(defs)
    driven = set(info.logic.derived_variables)
    live_states = [
        {**defaults, **variables}
        for _, _, _, _, variables, ended in _played(pack_dir, scenario_id)
        if not ended
    ]
    assert info.events, "no events: nothing colours the character's tone as things change"
    for event in info.events:
        if event.when.get("type") not in ("variable_above", "variable_below"):
            continue
        variable = event.when["variable"]
        if variable in driven:
            assert any(_fires(event, state) for state in live_states), (
                f"{event.id} waits for {variable} {event.when['type']} {event.when['threshold']}, "
                "and no played conversation is left there while it is still going"
            )
        elif (scenario_id, event.id) not in _FIRST_REPLY_EVENTS:
            assert not _fires(event, defaults), f"{event.id} is true before anything is said"
            assert _turns_to_event(info, event.id) is not None, (
                f"{event.id} cannot be reached in {info.max_turns} turns"
            )


# ── What each state variable means ────────────────────────────────────────────


def _turn_prompt(pack_dir: Path, scenario_id: str, level: str = "standard"):
    info = _info(pack_dir, scenario_id)
    state = initialize_state(build_variable_defs(info.state_variable_overrides))
    return compose_turn_prompt(PromptComposerInput(
        scenario=info.get_scenario_data(level),
        session_state=SessionState(variables=state, turn_number=1),
        safety_policy=_policy(pack_dir),
        player_utterance="Hello.",
    ))


@pytest.mark.parametrize("pack_dir, scenario_id", _WITH_RULES, ids=_IDS)
def test_every_variable_the_model_moves_says_what_it_means_in_full(pack_dir, scenario_id):
    """The model reports every one of them every turn, from its description
    alone. Past 45 words the STATE_VARIABLES layer would clip it."""
    info = _info(pack_dir, scenario_id)
    data = info.get_scenario_data("standard")
    driven = info.logic.derived_variables
    assert data.state_variable_names == [n for n in info.state_variable_overrides if n not in driven]
    layer = _turn_prompt(pack_dir, scenario_id).layer_map["STATE_VARIABLES"]
    for variable in data.state_variables:
        assert variable.description, f"{variable.name} has no description"
        assert len(variable.description.split()) <= 45, f"{variable.name} would be clipped"
        assert variable.cues == []
        assert f"a turn): {variable.description}" in layer, variable.name


@pytest.mark.parametrize("pack_dir, scenario_id", _WITH_RULES, ids=_IDS)
def test_no_description_repeats_the_hidden_agenda(pack_dir, scenario_id):
    """A reply that echoes a variable's meaning must not read as an agenda
    leak: the output check flags a five-word run of the agenda."""
    info = _info(pack_dir, scenario_id)
    agenda: Set[tuple] = set()
    for item in info.scenario_data.npc.private_persona.hidden_agenda:
        agenda |= _runs(_words(item), 5)
    for variable in info.get_scenario_data("standard").state_variables:
        shared = _runs(_words(variable.description), 5) & agenda
        assert not shared, f"{variable.name} repeats {shared}"


# ── Difficulty ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("pack_dir, scenario_id", _WITH_RULES, ids=_IDS)
def test_every_level_has_a_name_and_a_description_of_this_character(pack_dir, scenario_id):
    """Without one the brief falls back to a sentence about "the NPC", and at
    the standard level, where no trait is extreme enough to speak, the model
    is told nothing at all about how to play the level."""
    options = _doc(pack_dir, scenario_id)["difficulty"]["options"]
    expected = _LEVELS if _is_official(pack_dir) else _LEVELS[:3]
    assert tuple(options) == expected
    name = _first_name(pack_dir, scenario_id)
    seen = set()
    for level, option in options.items():
        assert option.get("label") == _LEVEL_LABELS[level], level
        description = str(option.get("description") or "")
        assert name in description, f"{level}: the description does not say who it is about"
        assert len(description.split()) >= 6, f"{level}: says too little to choose by"
        assert len(description) <= 120, f"{level}: {len(description)} characters, and the schema allows 120"
        assert description not in seen, f"{level} repeats another level's description"
        seen.add(description)
        # The model is shown the same sentence the player chose the level by.
        brief = _turn_prompt(pack_dir, scenario_id, level).layer_map["SCENARIO_BRIEF"]
        assert f"Difficulty preset: {level}" in brief
        assert f'Difficulty as described to the player: "{description}"' in brief


@pytest.mark.parametrize("pack_dir, scenario_id", _WITH_RULES, ids=_IDS)
def test_no_rule_depends_on_a_setting_the_prompt_never_shows(pack_dir, scenario_id):
    """Three language partners corrected "on correction_style=strict", a
    setting no layer renders, so they corrected however the model guessed.
    Behaviour that depends on the level names the level the brief prints."""
    for level in _levels(pack_dir, scenario_id):
        prompt = "\n".join(_turn_prompt(pack_dir, scenario_id, level).layer_map.values())
        assert "correction_style" not in prompt
        assert not re.search(r"\b[Oo]n [a-z_]+=[a-z_]+\b", prompt)


_LANGUAGE_PARTNERS = [
    (pack_dir, sid) for pack_dir, sid in _WITH_RULES
    if yaml.safe_load(
        (pack_dir / "scenarios" / _doc(pack_dir, sid)["npc"]["ref"]).resolve().read_text(encoding="utf-8")
    ).get("archetype") == "language_practice_partner"
]


def test_the_language_partners_are_the_ones_expected():
    assert {sid for _, sid in _LANGUAGE_PARTNERS} == {
        "spanish_coffee", "english_small_talk", "french_travel_checkin", "japanese_convenience_store",
    }


@pytest.mark.parametrize("pack_dir, scenario_id", _LANGUAGE_PARTNERS, ids=[sid for _, sid in _LANGUAGE_PARTNERS])
def test_a_language_partner_has_a_correction_rule_for_every_level(pack_dir, scenario_id):
    """One rule per level the scenario offers, by the level's name, and the
    four mean what the pack's README says they mean."""
    public = _turn_prompt(pack_dir, scenario_id).layer_map["NPC_PUBLIC_PERSONA"]
    style = public.split("Speaking style: ", 1)[1].split("\nDemeanor: ", 1)[0]
    rules = dict(re.findall(r"\b(Warm|Standard|Hard|Adversarial): ([^.]+)\.", style))
    assert set(rules) == {level.capitalize() for level in _levels(pack_dir, scenario_id)}
    assert "never corrects" in rules["Warm"]
    assert "recasts" in rules["Standard"] and "without pointing out the error" in rules["Standard"]
    assert "names one error" in rules["Hard"] and "again" in rules["Hard"]
    assert "one correction is all" in rules["Hard"]
    assert "leaves mistakes alone" in rules["Adversarial"] and "no hints" in rules["Adversarial"]
    assert "again" not in rules["Adversarial"]


# ── The prompt keeps the conversation's memory ────────────────────────────────

_LINE = " ".join(["word"] * 90)  # the character's default per-reply word cap
_WINDOW = [
    TranscriptEntry(speaker="player" if i % 2 == 0 else "npc", text=_LINE, turn_number=i // 2 + 1)
    for i in range(6)
]
_LONGEST_REPLY = max(profile.max_tokens for profile in REPLY_SPEED_PROFILES.values())


def _full_window_prompt(pack_dir: Path, scenario_id: str, level: str, state, ruling,
                        instructions: Sequence[str] = ()):
    """A turn's prompt with three full exchanges behind it, at the reply cap."""
    info = _info(pack_dir, scenario_id)
    variables = initialize_state(build_variable_defs(info.state_variable_overrides))
    return compose_turn_prompt(PromptComposerInput(
        scenario=info.get_scenario_data(level),
        session_state=SessionState(variables=variables, turn_number=4),
        safety_policy=_policy(pack_dir),
        player_utterance=_LINE,
        recent_transcript=_WINDOW,
        scenario_event_instructions=list(instructions),
        logic_state=position_lines(info.logic, state),
        logic_ruling=list(ruling.lines),
    ))


def _logic_tokens(bundle) -> int:
    return len("".join(bundle.layer_map.get(name) or "" for name in _LOGIC_LAYERS)) // 4


@pytest.mark.parametrize("pack_dir, scenario_id", _WITH_RULES, ids=_IDS)
def test_the_rules_fit_their_allowance_on_every_played_turn(pack_dir, scenario_id):
    """The rules, where things stand and the ruling ride outside the budget up
    to LOGIC_BUDGET_ALLOWANCE. Past it they count, and the transcript pays:
    at 640, ask_for_raise's six move definitions cost every turn half its
    window."""
    heaviest, where = 0, ""
    for play, number, state, ruling, _, _ in _played(pack_dir, scenario_id):
        tokens = _logic_tokens(_full_window_prompt(pack_dir, scenario_id, "standard", state, ruling))
        if tokens > heaviest:
            heaviest, where = tokens, f"{play!r}, turn {number}"
    assert 0 < heaviest <= LOGIC_BUDGET_ALLOWANCE, f"{heaviest} estimated tokens ({where})"


@pytest.mark.parametrize("pack_dir, scenario_id", _WITH_RULES, ids=_IDS)
def test_a_full_transcript_window_is_kept_at_every_level(pack_dir, scenario_id):
    """Over budget, the composer halves the transcript window (6 entries to 3)
    and the character forgets the exchange before last.

    Checked with a ruling in the prompt, at every level the scenario offers (a
    level's own lines took ask_for_raise and behavioral_interview over at
    warm-up and adversarial), with no event speaking, each one, and each two
    at once. The heaviest of them still leaves the longest reply its room in
    the engine's context.
    """
    info = _info(pack_dir, scenario_id)
    logic = info.logic
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "Hello there.", 1)
    events = info.events or []
    speaking = [[]] + [[e] for e in events] + [list(pair) for pair in itertools.combinations(events, 2)]
    heaviest = 0
    for level in _levels(pack_dir, scenario_id):
        for fired in speaking:
            bundle = _full_window_prompt(
                pack_dir, scenario_id, level, state, ruling, [e.npc_instruction for e in fired],
            )
            ids = [e.id for e in fired]
            assert not bundle.was_truncated, (
                f"{level} {ids}: {bundle.estimated_token_count} estimated tokens halves the transcript"
            )
            events_tokens = len(bundle.layer_map["SCENARIO_EVENTS"]) // 4
            assert events_tokens <= EVENTS_BUDGET_ALLOWANCE * 2 // 3, f"{level} {ids}"
            heaviest = max(heaviest, bundle.estimated_token_count)
    # The estimate (characters / 4) runs high for these prompts; held to the
    # context as if it were exact, with the rules at their full allowance.
    room = DEFAULT_CONTEXT_LENGTH - _LONGEST_REPLY
    assert heaviest + LOGIC_BUDGET_ALLOWANCE <= room, f"{heaviest} estimated tokens"


def test_the_budget_and_its_allowances_fit_the_engines_context():
    """What the composer may send at most, as it counts it: the budget, plus
    what an events layer and the rules may add outside it."""
    most = PromptComposerInput.__dataclass_fields__["token_budget"].default
    most += EVENTS_BUDGET_ALLOWANCE + LOGIC_BUDGET_ALLOWANCE
    assert most + _LONGEST_REPLY <= DEFAULT_CONTEXT_LENGTH
