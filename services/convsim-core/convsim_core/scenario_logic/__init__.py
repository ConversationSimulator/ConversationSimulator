# SPDX-License-Identifier: Apache-2.0
"""Scenario logic: the discrete rules of a conversation, enforced in code.

A language model plays the character. It does not keep the score. What a
scenario turns on (the price ladder of a car salesman, the three times a
friend pushes back before standing down, whether the player ever actually
asked) is declared in the scenario's ``logic`` block and applied here, by
rules that give the same answer every time.

``model``    the block, parsed and checked (``parse_logic``, ``ScenarioLogic``)
``amounts``  figures read out of text (``find_amounts``, ``format_amount``)
``heard``    a price as speech-to-text writes it, put back the way it was
             said (``heard_figures``)
``reading``  what a line does: the offer in it, the moves, a deal accepted
``bill``     what a line orders and takes back, and what the character asks
             about it (``read_bill``, ``read_asked``)
``engine``   the turn: ``begin_turn`` rules, ``check_reply`` verifies,
             ``finish_turn`` commits. A negotiation is ruled figure by figure;
             a staged conversation step by step.
``views``    what the model, the player and the debrief are each told
``patterns`` ``re`` for all of these, with patterns compiled when first used
"""
from .amounts import Amount, find_amounts, format_amount
from .bill import (
    BillRead, item_counting, item_dropping, item_offered, items_checked, read_asked, read_bill, read_cancelled,
    read_kept, read_order,
)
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
    closing_note,
    closing_words,
    decides_success,
    derived_variables,
    find_problem,
    finish_turn,
    goes_on_with,
    has_own_answer,
    initial_state,
    keep_closing,
    keep_obedient,
    lint_lines,
    load_state,
    missing_requirements,
    put_reply_right,
    put_right,
    repair_reply,
    states_figure,
    success_allowed,
)
from .heard import heard_figures
from .heard_order import heard_order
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
from .patterns import compile_in_background, loaded
from .reading import (
    Offer, asks_again, find_moves, player_accepts, read_offer,
)
from .views import brief_lines, position_lines, public_facts, public_view, report

__all__ = [
    "ACCEPT", "ANY_REPLY", "COUNTER", "FINAL", "HOLD", "HOLD_FINAL", "LOWBALL", "NONE",
    "Amount", "BillRead", "Fact", "LogicError", "LogicState", "Move", "Negotiation", "Offer", "Order", "Problem",
    "Ruling", "ScenarioLogic", "Stage", "TurnLogic",
    "asks_again", "begin_turn", "brief_lines", "check_reply", "closing_note", "closing_words", "compile_in_background", "decides_success",
    "derived_variables", "find_amounts", "find_moves", "find_problem", "finish_turn", "format_amount", "goes_on_with", "has_own_answer",
    "heard_figures", "heard_order", "initial_state", "item_counting", "item_dropping", "item_offered", "items_checked", "keep_closing", "keep_obedient",
    "lint_lines", "load_state",
    "missing_requirements", "parse_logic", "player_accepts", "position_lines", "public_facts",
    "public_view", "put_reply_right", "put_right", "read_asked", "read_bill", "read_cancelled", "read_kept", "read_offer", "read_order",
    "repair_reply", "report", "states_figure", "success_allowed",
]

# Whatever is still to be compiled waits for its first use, or for the background.
loaded()
