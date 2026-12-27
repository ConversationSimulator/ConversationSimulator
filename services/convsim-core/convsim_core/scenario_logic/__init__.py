# SPDX-License-Identifier: Apache-2.0
"""Scenario logic: the discrete rules of a conversation, enforced in code.

A language model plays the character. It does not keep the score. What a
scenario turns on (the price ladder of a car salesman, the three times a
friend pushes back before standing down, whether the player ever actually
asked) is declared in the scenario's ``logic`` block and applied here, by
rules that give the same answer every time.

``model``    the block, parsed and checked (``parse_logic``, ``ScenarioLogic``)
``amounts``  figures read out of text (``find_amounts``, ``format_amount``)
``reading``  what a line does: the offer in it, the moves, a deal accepted
``engine``   the turn: ``begin_turn`` rules, ``check_reply`` verifies,
             ``finish_turn`` commits. A negotiation is ruled figure by figure;
             a staged conversation step by step.
``views``    what the model, the player and the debrief are each told
"""
from .amounts import Amount, find_amounts, format_amount
from .engine import (
    ACCEPT,
    COUNTER,
    FINAL,
    HOLD,
    HOLD_FINAL,
    LOWBALL,
    NONE,
    LogicState,
    Problem,
    Ruling,
    TurnLogic,
    begin_turn,
    check_reply,
    closing_words,
    decides_success,
    derived_variables,
    find_problem,
    finish_turn,
    initial_state,
    keep_obedient,
    lint_lines,
    load_state,
    missing_requirements,
    repair_reply,
    states_figure,
    success_allowed,
)
from .model import (
    ANY_REPLY,
    Fact,
    LogicError,
    Move,
    Negotiation,
    Order,
    ScenarioLogic,
    Stage,
    parse_logic,
)
from .reading import (
    Offer, asks_again, find_moves, item_offered, player_accepts, read_offer, read_order,
)
from .views import brief_lines, position_lines, public_facts, public_view, report

__all__ = [
    "ACCEPT", "ANY_REPLY", "COUNTER", "FINAL", "HOLD", "HOLD_FINAL", "LOWBALL", "NONE",
    "Amount", "Fact", "LogicError", "LogicState", "Move", "Negotiation", "Offer", "Order", "Problem",
    "Ruling", "ScenarioLogic", "Stage", "TurnLogic",
    "asks_again", "begin_turn", "brief_lines", "check_reply", "closing_words", "decides_success",
    "derived_variables", "find_amounts", "find_moves", "find_problem", "finish_turn", "format_amount",
    "initial_state", "item_offered", "keep_obedient", "lint_lines", "load_state",
    "missing_requirements", "parse_logic", "player_accepts", "position_lines", "public_facts",
    "public_view", "read_offer", "read_order", "repair_reply", "report", "states_figure",
    "success_allowed",
]
