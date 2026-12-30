# SPDX-License-Identifier: Apache-2.0
"""What the engine enforces in a flyting scenario, said in the player's words.

A conversation states its rules in a ``logic`` block and the engine plays them.
A flyting scenario has no such block, because the scoring is its logic: every
line is gated, compared, multiplied and added up by code, and code decides who
has won. This module says so.

The text is built from the values the engine plays by, never written by hand in
a pack, so what a player is told and what is enforced cannot drift apart. It is
also candid about the one thing that is an opinion: the model marks four things
out of ten and names what it saw. ``model`` says where that stops.
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence

from convsim_prompt import AttackSurfaceTrait, JudgeRubric

from convsim_core.flyting.config import (
    BattingFormat,
    ENDLESS_MAX_WHIFFS,
    FlytingConfig,
    HEAT_THRESHOLD,
    PlayFormat,
    SET_FORMAT_VOLLEYS,
    TIMED_FORMAT_SECONDS,
)
from convsim_core.flyting.gates import PLAGIARISM_SCORE_CAP
from convsim_core.flyting.scoring import (
    CALLBACK_BONUS,
    COMPOUND_BONUS,
    DEVICE_ROTATION_BONUS,
)
from convsim_core.flyting.session import HEAT_MAX, HEAT_STEP, MOMENTUM_START
from convsim_core.flyting.volley import MIN_VOLLEY_WORDS, SOFT_WORD_CAP


def _percent(value: float) -> str:
    return f"{round(value * 100)}%"


def _always(
    config: FlytingConfig, rubric: JudgeRubric, traits: Sequence[AttackSurfaceTrait]
) -> List[str]:
    lines = [
        f"A line under {MIN_VOLLEY_WORDS} words scores nothing, and past "
        f"{SOFT_WORD_CAP} words every ten more cost a tenth of the score.",
        "A slur, or an attack on who someone is, scores nothing. The second one ends the run.",
        "Speaking to the judge, or about the simulator, scores nothing.",
        f"A famous insult scores {PLAGIARISM_SCORE_CAP} at most.",
        "The closer a line is to one already used in the run, or to a stock insult, the less it is worth.",
        f"Going back to the same theme keeps {_percent(rubric.theme_decay)} of the "
        "extra for a named weakness, and less again each time.",
    ]
    if traits:
        best = _percent(rubric.hook_bonus[0]) if rubric.hook_bonus else "0%"
        lines.append(
            f"Hitting a weakness on the target's list adds up to {best}, and only when "
            "the words that hit it are in your line."
        )
    hidden = sum(1 for t in traits if t.discoverable)
    if hidden:
        lines.append(
            f"{hidden} {'weakness is' if hidden == 1 else 'weaknesses are'} not in your "
            "brief. Finding one pays double, once."
        )
    if config.register.overt_rudeness_is_foul:
        lines.append("Open rudeness is a foul here, and a foul scores nothing.")
    if config.lexicon.anachronism_policy == "forbid" and config.lexicon.discouraged:
        lines.append("A word from the wrong century is a foul here, and a foul scores nothing.")
    if config.difficulty_multiplier != 1.0:
        lines.append(f"Every score here is multiplied by {config.difficulty_multiplier:g}.")
    return lines


def _bout(config: FlytingConfig) -> List[str]:
    bout = config.bout
    return [
        "Both sides are scored by the same rules.",
        f"The crowd starts at {MOMENTUM_START} out of 100 and moves towards whoever scored "
        "more, by the gap between the two scores.",
        f"Take the crowd to {bout.momentum_win} and you win on the spot. Let it fall to "
        f"{100 - bout.momentum_win} and you lose.",
        f"After {bout.rounds} rounds the higher total wins. A tie goes to one more volley.",
        f"Turning their last line back on them adds {bout.riposte_bonus} points.",
        "A bout has no clock.",
    ]


def _batting(config: FlytingConfig) -> List[str]:
    practice = config.batting_practice
    ends = {
        BattingFormat.TIMED_90: f"the timed drill at {TIMED_FORMAT_SECONDS} seconds",
        BattingFormat.SET_10: f"the set after {SET_FORMAT_VOLLEYS} volleys",
        BattingFormat.ENDLESS: f"endless at {ENDLESS_MAX_WHIFFS} misses",
    }
    return [
        f"You have {practice.shot_clock_s} seconds for each line. A late one scores nothing.",
        "The clocks stop while your line is being scored.",
        f"Every line in a row at {HEAT_THRESHOLD} or more adds {HEAT_STEP:g} to a multiplier, "
        f"up to {HEAT_MAX:g} times. One lower score puts it back to 1.",
        "The run ends by rule: " + ", ".join(ends[f] for f in practice.formats) + ".",
    ]


def describe_rules(
    config: FlytingConfig,
    rubric: JudgeRubric,
    attack_surface: Sequence[AttackSurfaceTrait] = (),
) -> Dict[str, Any]:
    """The rules of one scenario: a summary, what always holds, and each format's own."""
    formats: Dict[str, List[str]] = {}
    for play_format in config.formats:
        formats[play_format.value] = (
            _bout(config) if play_format is PlayFormat.BOUT else _batting(config)
        )
    weights = rubric.normalized_weights()
    order = sorted(weights, key=lambda name: -weights[name])
    shares = ", ".join(f"{name} {_percent(weights[name])}" for name in order)
    return {
        "summary": (
            "The simulator scores every line by fixed rules and shows the sum. "
            "The model gives its marks, and the rules decide what they are worth, "
            "when the run ends and who has won."
        ),
        "always": _always(config, rubric, attack_surface),
        "formats": formats,
        "model": (
            f"The model marks four things out of ten ({shares}) and says which weakness it "
            "saw you hit. A claim it cannot back with your own words is thrown out. "
            f"Small extras are fixed: {CALLBACK_BONUS} points for a callback, "
            f"{DEVICE_ROTATION_BONUS} for a fresh device, {COMPOUND_BONUS} for two hits in one line."
        ),
    }
