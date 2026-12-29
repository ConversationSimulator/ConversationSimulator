# SPDX-License-Identifier: Apache-2.0
"""The rules of a scenario, applied turn by turn, in code.

A turn of a scenario that declares ``logic`` goes like this:

  1. ``begin_turn`` reads the player's line: the moves code can find, the
     figure offered if there is one. For a negotiation it then *rules*: by
     comparing numbers it decides whether the character accepts, holds, calls
     the offer a lowball, concedes its next step or makes its last offer. The
     ruling carries the words that go into the prompt, the figures the
     character may say, and a line of its own that obeys the ruling.
  2. The model writes the character's reply with the ruling in front of it.
  3. ``check_reply`` reads the reply. A figure the ruling did not list, a
     figure put forward that is not the character's own, a comparison the
     numbers contradict, a deal agreed that the ruling did not grant, or
     something granted that the stage withholds fails it. The pipeline keeps
     what obeyed, asks once more when nothing did, and otherwise uses the
     ruling's own line.
  4. ``finish_turn`` commits what happened: the ledger follows what the
     character actually said, moves are recorded against the turn, stages
     advance, the meters the logic drives are set, and the ending is decided.

The model never does arithmetic and never holds a private figure: the limit,
the steps still to come and the last offer exist only here. It cannot leak or
skip to a number it was never shown.

How a negotiation moves, which every scenario's ``explain`` text puts in its
own words for the player:

  - The character gives one step per player turn at most, in the authored
    order, and nothing past its last offer.
  - A step is earned by something new: a first serious offer, an offer that
    improves on the player's best by ``min_raise`` or more, or a reason from
    ``concede_on`` that has not earned a step already. Repeating an offer, or
    going back on one, earns nothing.
  - A lowball (past ``lowball``) earns nothing that turn. A reason given
    alongside it is not used up.
  - The character takes any offer at least as good for it as the next figure
    it would have put on the table, at the player's figure.

How a staged conversation moves:

  - One stage is played at a time, in the authored order. The ruling names it
    and what the character does in it.
  - A stage is completed by one of its ``advance_on`` moves. When code finds
    the move in the player's line, the reply to that line is already written
    from the next stage; when only the model can judge it, the next turn is.
  - Completing the last stage ends the conversation the way the stage says.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Collection, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .amounts import Amount, counted_in, find_amounts, format_amount, same
from .bill import BillRead, is_no, read_asked, read_bill
from .bill_families import families
from .bill_asked import asks_about, items_in, names_side_thing, offered_again, says_none_left, wrong_choice
from .bill_absent import absent_in, kinds_in, missing, only_said_of, told_apart
from .bill_corrected import asks_for
from .bill_halves import in_full, says_of_another_gender
from .bill_priced import (
    as_if_ordered, every_and, goes_on, knows_total, leaves_it, like_an_order, not_every, one_and, pays_up, points_and, takes_leave, thinks_again,
    yes_and,
)
from .bill_names import ABSENT, HOW_MANY, IN_PLACE, NOT_ON_MENU, NOT_SOLD, WHICH, WHICH_OFF
from .bill_prices import Quote, asks_a_price, gives_total, mispriced, rightly_added
from .bill_quote import asked_about, asks_how_much, beyond_a_nod, priced, put_forward, read_quote, says_so_many, speaks_of_another, stays_with
from .bill_starts import without_false_starts
from .bill_said import misstated, picks_one
from .bill_sells import says_absent, sells_absent
from .bill_unfinished import MOMENT, MORE as MORE_WANTED, OTHER, WRONG, sends_off, unfinished
from .casual import spelled_out
from .compared import false_rise, false_standing, own_way_wrong, the_right_way, wrong_way
from .model import (
    ANY_REPLY,
    METER_COUNT,
    METER_MOVE,
    METER_REQUIRED,
    METER_SOME_STAGES,
    METER_STAGES,
    OFFER,
    Negotiation,
    NumberGuard,
    Order,
    OrderItem,
    ScenarioLogic,
    Stage,
    Tier,
)
from .no_answer import ASKS_BACK, BREAKS_OFF, GREETS, THINKS, asks_them, asks_what_is_meant, no_answer_yet, question_said
from .reading import (
    MOVED,
    MOVES,
    REFUSES,
    FactNamed,
    Offer,
    HESITATES,
    accepts_talking_price,
    asked_from,
    by_its_own_price,
    keeps_to_first,
    asks_of_that,
    holds_out,
    accepts_with_more,
    answers_yes,
    agreements,
    asks_again,
    asks_for_better,
    asks_for_deal,
    asks_back,
    asks_of_market,
    asks_the_start,
    asks_question,
    by_number,
    call_it,
    called_agreed,
    carries_out_deal,
    average_said,
    between_us,
    cited_prices,
    claims_limit,
    confirms,
    count_said,
    echoes,
    facts_named,
    false_comparison,
    false_range_claim,
    ends_on,
    figure_offered,
    figure_put_forward,
    figure_said,
    find_moves,
    moves_asked,
    joins_range,
    limit_backwards,
    limit_for_now,
    market_past,
    market_said,
    measured_from,
    names_a_record,
    names_an_agreement,
    names_what_is_paid,
    restates,
    accepting_sentences,
    npc_accepts,
    npc_asked_before,
    npc_change,
    npc_floats,
    npc_tells_of,
    npc_commits,
    npc_goes_past,
    npc_figures,
    npc_mentions,
    npc_on_earlier,
    npc_says_first,
    npc_tells_the_steps,
    only_names,
    on_record,
    npc_splits,
    nothing_else,
    offers_that,
    only_a_yes,
    names_your_price,
    opens_with_yes,
    percent_changes,
    place_in_range,
    presses_offer,
    player_accepts,
    phrase_hit,
    phrase_refused,
    phrase_with_figure,
    no_better_on_terms,
    puts_on_terms,
    plain_sums,
    sums_in_words,
    price_figures,
    range_offered,
    range_said,
    read_offer,
    relative_figures,
    said_like,
    said_of_listener,
    settles,
    sooner_than,
    says_goodbye,
    says_agreed,
    moved_to,
    not_again,
    says_unchanged,
    says_no,
    says_no_deal,
    rules_out,
    says_yes,
    stands_in_range,
    split_sentences,
    stands_firm,
    sums_past,
    stays_at,
    still_offers,
    straighten,
    takes_deal_as_made,
    takes_standing,
    whatever_the_terms,
    waits_for_answer,
    without_agreement,
    takes_it_if,
    wrong_side,
    yes_without_figure,
)
from .spelling import as_america_spells
from .text import CJK, first_wording, is_question, only_opens, single_spaced, unstuck
from .withheld import says_outright, says_withheld, without_unless

# Ruling kinds.
NONE = "none"              # the scenario has no negotiation
HOLD = "hold"              # nothing earned a step; the figure stays
LOWBALL = "lowball"        # an offer too far out to answer with a concession
COUNTER = "counter"        # concede the next step
FINAL = "final"            # make the last offer
HOLD_FINAL = "hold_final"  # the last offer is on the table and stays
ACCEPT = "accept"          # the deal is made

_SPEAKS_FIGURE = (COUNTER, FINAL, ACCEPT)

# Why a ruling came out as it did: one word, kept with the turn for the debrief.
WHY_FIRST_OFFER = "first_offer"
WHY_BETTER_OFFER = "better_offer"
WHY_NEW_REASON = "new_reason"
WHY_REPEAT = "repeat_offer"
WHY_BACKWARD = "backward_offer"
WHY_NOTHING = "nothing_new"
WHY_LOWBALL = "lowball"
WHY_NO_ROOM = "no_room"
WHY_ACCEPTED_OFFER = "accepted_offer"
WHY_ACCEPTED_WORDS = "accepted_in_words"
WHY_ACCEPTED_PLAIN = "accepted_without_terms"   # the figure that stood without the last offer's terms
WHY_TERMS = "terms_offered"                     # the last offer's terms had been put forward
WHY_WHICH = "which_offer"                       # a yes, with two offers standing and no figure
WHY_BETWEEN = "between_offers"                  # a figure between two standing offers
WHY_OVERBID = "overbid"
WHY_MET = "already_met"                         # the character is at the figure the player asked for
WHY_NAMED = "named_figure"                      # a figure the line names without offering it: the character asks
WHY_ASK_DEAL = "asked_for_deal"                 # a yes that does not plainly take the figure: the character asks
WHY_NO_TERMS = "terms_refused"                  # the last offer's figure, asked for without its terms


@dataclass
class LogicState:
    """Where a session's logic stands. Stored with the session, as JSON."""

    #: move id -> the turns it was made on.
    moves: Dict[str, List[int]] = field(default_factory=dict)
    stage: int = 0
    #: Replies the character has given in the current stage.
    stage_replies: int = 0
    #: Set once the last stage has been completed.
    stages_done: bool = False
    # Negotiation.
    position: Optional[float] = None
    steps: int = 0
    final_offered: bool = False
    last_offer: Optional[float] = None
    #: The player's most generous serious offer so far, and the distance
    #: between the two sides when the first one was made: what the
    #: "gap closed" meter measures. A lowball moves neither.
    best_offer: Optional[float] = None
    first_gap: Optional[float] = None
    #: The offer that last counted as a new one. The next must improve on
    #: this by ``min_raise``; measured from the best offer instead, a player
    #: creeping up a dollar at a time would never get there.
    anchor_offer: Optional[float] = None
    #: The reasons that have each earned their one step.
    spent: List[str] = field(default_factory=list)
    #: The figure that was on the table when a last offer with terms was
    #: made ("$1,540 on an 18-month lease"). It stays available without the
    #: terms: the player may still take it.
    plain_position: Optional[float] = None
    agreed: Optional[float] = None
    spoken: List[float] = field(default_factory=list)
    heard: List[float] = field(default_factory=list)
    #: A bill the engine keeps (``logic.order``): item id -> how many, and
    #: whether its total has been given.
    tab: Dict[str, int] = field(default_factory=dict)
    #: How many of each sort, where the player asked for an item by sort:
    #: {"onigiri": {"鮭": 2, "梅": 1}}. Known of all there are, or not here.
    sorts: Dict[str, Dict[str, int]] = field(default_factory=dict)
    billed: bool = False
    #: The one item the character's last line offered in a question: a plain
    #: yes orders it.
    offered: Optional[str] = None
    #: The items on the bill that the character's last line asked about
    #: without offering one more ("¿Un café con leche?"): the answer says
    #: what the order is, and orders nothing again.
    checked: Tuple[str, ...] = ()
    #: The one item on the bill that the character's last line asked whether
    #: to take off ("¿Te quito el zumo?"): a plain yes takes it off.
    dropping: Optional[str] = None
    #: The one item that the character's last line asked how many are wanted
    #: of ("¿Cuántos cruasanes?"): a number in the answer says so.
    counting: Optional[str] = None
    #: A word that several items share, and which is meant is still to be
    #: said: "dos cafés" are ("*cafe", 2). ``0`` where the character only
    #: asked ("¿solo o con leche?"), and ``-1`` where it asked which one to
    #: take off. ("*", -1) is one of anything on the bill ("¿qué te quito?").
    #: The answer "con leche" settles it.
    choosing: Optional[Tuple[str, int]] = None
    #: What the character's last line asked whether the player wants in place
    #: of something on the bill, or as well, and how many: ("te", 1).
    placing: Tuple[Tuple[str, int], ...] = ()
    #: What one question of the character's last line offered at once ("¿Un
    #: té y un cruasán?"): a plain yes orders all of it, or takes it all off
    #: where ``choosing`` says that this is what was asked.
    together: Tuple[str, ...] = ()
    #: What that line gave to choose from ("¿Un té o un zumo?"): a plain yes
    #: does not say which.
    between: Tuple[str, ...] = ()
    #: How many of an item that line's question says ("¿Dos cruasanes?"), and
    #: ``0`` where a yes would not say how many ("¿Quieres cruasanes?").
    amounts: Tuple[Tuple[str, int], ...] = ()
    #: How what it offered could come, in that line's own words ("¿con
    #: chocolate o de vainilla?"): an answer that says one of them takes it.
    how: Tuple[str, ...] = ()
    #: Whether the last thing that line asked is about something else ("¿Los
    #: quieres calientes?"): a number in the answer is not said of the order.
    aside: bool = False
    #: What a no in the next line would answer: "¿algo más?", or nothing (``bill_corrected.asks_for``).
    asks_for: str = ""
    #: The items the talk was last of, in either side's line.
    about: Tuple[str, ...] = ()
    #: What the player's last line asked for that the menu does not have
    #: ("¿tienes tarta de manzana?"): "pues de queso" is then said of ours.
    not_there: Tuple[str, ...] = ()
    #: What the player has asked about and not ordered, and how many of each
    #: ("¿cuánto cuestan dos cruasanes?"; ``0`` where that is not said): "vale,
    #: ponme uno" is said of it, though the reply only gave the price.
    at_hand: Tuple[Tuple[str, int], ...] = ()
    #: Whether that reply ended on a question. "Sí, por favor" answers it then.
    at_hand_asked: bool = False
    #: Whether they asked it the way one orders ("un café y dos cruasanes,
    #: ¿cuánto cuesta?"), and whether the reply went on as if they had
    #: ("¿algo más?"): "vale", or a no to that, then takes it (``bill_priced.py``).
    at_hand_ordered: bool = False
    at_hand_goes_on: bool = False
    #: The one thing that the character's last line named of its own accord, and
    #: how many: "La tarta de queso está muy rica." "Vale, ponme una."
    put_forward: Tuple[Tuple[str, int], ...] = ()
    #: What the player's last line ordered and asked the price of in one
    #: breath: "solo preguntaba" takes it off again.
    tried: Tuple[Tuple[str, int], ...] = ()
    #: The one thing that the player's last line put on the bill, where the reply
    #: left the talk with it: "dos, por favor" is then how many there are to be.
    latest: Optional[str] = None
    #: The moves that a yes to that line makes (``Move.yes_to``).
    yes_makes: Tuple[str, ...] = ()
    #: ...and those that a no does (``Move.no_to``).
    no_makes: Tuple[str, ...] = ()
    # How it ended, once decided here.
    outcome: Optional[Dict[str, Any]] = None
    #: One row per turn: what was offered, what was ruled, what was said.
    rows: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "moves": {k: list(v) for k, v in self.moves.items()},
            "stage": self.stage,
            "stage_replies": self.stage_replies,
            "stages_done": self.stages_done,
            "position": self.position,
            "steps": self.steps,
            "final_offered": self.final_offered,
            "last_offer": self.last_offer,
            "best_offer": self.best_offer,
            "first_gap": self.first_gap,
            "anchor_offer": self.anchor_offer,
            "spent": list(self.spent),
            "plain_position": self.plain_position,
            "agreed": self.agreed,
            "spoken": list(self.spoken),
            "heard": list(self.heard),
            "tab": dict(self.tab),
            "sorts": {item: dict(by) for item, by in self.sorts.items()},
            "billed": self.billed,
            "offered": self.offered,
            "checked": list(self.checked),
            "dropping": self.dropping,
            "counting": self.counting,
            "choosing": list(self.choosing) if self.choosing else None,
            "placing": [list(pair) for pair in self.placing],
            "together": list(self.together),
            "between": list(self.between),
            "amounts": [list(pair) for pair in self.amounts],
            "how": list(self.how),
            "aside": self.aside,
            "asks_for": self.asks_for,
            "about": list(self.about),
            "not_there": list(self.not_there),
            "at_hand": [list(pair) for pair in self.at_hand],
            "at_hand_asked": self.at_hand_asked,
            "at_hand_ordered": self.at_hand_ordered,
            "at_hand_goes_on": self.at_hand_goes_on,
            "put_forward": [[item, count] for item, count in self.put_forward],
            "tried": [[item, count] for item, count in self.tried],
            "latest": self.latest,
            "yes_makes": list(self.yes_makes),
            "no_makes": list(self.no_makes),
            "outcome": copy.deepcopy(self.outcome),
            "rows": copy.deepcopy(self.rows),
        }

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "LogicState":
        data = data if isinstance(data, dict) else {}

        def number(key: str) -> Optional[float]:
            value = data.get(key)
            return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None

        def whole(key: str) -> int:
            value = data.get(key)
            return int(value) if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0

        def numbers(key: str) -> List[float]:
            values = data.get(key)
            if not isinstance(values, list):
                return []
            return [float(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]

        def word_and_number(value: Any, least: int) -> Optional[Tuple[str, int]]:
            if not isinstance(value, (list, tuple)) or len(value) != 2:
                return None
            word, count = value
            sound = isinstance(word, str) and isinstance(count, int) and not isinstance(count, bool) and count >= least
            return (word, count) if sound else None

        def words_and_numbers(key: str, least: int) -> Tuple[Tuple[str, int], ...]:
            values = data.get(key)
            pairs = [word_and_number(pair, least) for pair in (values if isinstance(values, (list, tuple)) else ())]
            return tuple(pair for pair in pairs if pair is not None)

        def words(key: str) -> Tuple[str, ...]:
            values = data.get(key)
            return tuple(v for v in values if isinstance(v, str)) if isinstance(values, (list, tuple)) else ()

        moves: Dict[str, List[int]] = {}
        raw_moves = data.get("moves")
        for key, turns in (raw_moves.items() if isinstance(raw_moves, dict) else ()):
            if isinstance(key, str) and isinstance(turns, list):
                moves[key] = [t for t in turns if isinstance(t, int) and not isinstance(t, bool)]
        spent = data.get("spent")
        rows = data.get("rows")

        def counts(values: Any) -> Dict[str, int]:
            return {
                key: count for key, count in (values.items() if isinstance(values, dict) else ())
                if isinstance(key, str) and isinstance(count, int) and not isinstance(count, bool) and count > 0
            }

        raw_sorts = data.get("sorts")
        sorts = {key: counts(by) for key, by in (raw_sorts.items() if isinstance(raw_sorts, dict) else ())}
        return cls(
            moves=moves,
            stage=whole("stage"),
            stage_replies=whole("stage_replies"),
            stages_done=bool(data.get("stages_done")),
            position=number("position"),
            steps=whole("steps"),
            final_offered=bool(data.get("final_offered")),
            last_offer=number("last_offer"),
            best_offer=number("best_offer"),
            first_gap=number("first_gap"),
            anchor_offer=number("anchor_offer"),
            spent=[s for s in spent if isinstance(s, str)] if isinstance(spent, list) else [],
            plain_position=number("plain_position"),
            agreed=number("agreed"),
            spoken=numbers("spoken"),
            heard=numbers("heard"),
            tab=counts(data.get("tab")),
            sorts={key: by for key, by in sorts.items() if isinstance(key, str) and by},
            billed=bool(data.get("billed")),
            offered=data.get("offered") if isinstance(data.get("offered"), str) else None,
            checked=words("checked"),
            dropping=data.get("dropping") if isinstance(data.get("dropping"), str) else None,
            counting=data.get("counting") if isinstance(data.get("counting"), str) else None,
            choosing=word_and_number(data.get("choosing"), -1),
            placing=words_and_numbers("placing", 1),
            together=words("together"),
            between=words("between"),
            amounts=words_and_numbers("amounts", 0),
            how=words("how"),
            aside=bool(data.get("aside")),
            asks_for=data["asks_for"] if isinstance(data.get("asks_for"), str) else "",
            about=words("about"),
            not_there=words("not_there"),
            at_hand=words_and_numbers("at_hand", 0),
            at_hand_asked=bool(data.get("at_hand_asked")),
            at_hand_ordered=bool(data.get("at_hand_ordered")),
            at_hand_goes_on=bool(data.get("at_hand_goes_on")),
            put_forward=tuple((str(item), int(count)) for item, count in data.get("put_forward") or ()),
            tried=tuple((str(item), int(count)) for item, count in data.get("tried") or ()),
            latest=data.get("latest") if isinstance(data.get("latest"), str) else None,
            yes_makes=words("yes_makes"),
            no_makes=words("no_makes"),
            outcome=copy.deepcopy(data.get("outcome")) if isinstance(data.get("outcome"), dict) else None,
            rows=[r for r in copy.deepcopy(rows) if isinstance(r, dict)] if isinstance(rows, list) else [],
        )

    def count(self, move_id: str) -> int:
        return len(self.moves.get(move_id, ()))


def initial_state(logic: ScenarioLogic) -> LogicState:
    state = LogicState()
    if logic.negotiation is not None:
        state.position = logic.negotiation.opening
        state.spoken = [logic.negotiation.opening]
    if logic.stages:
        # The scenario's opening line is the character playing the first stage.
        state.stage_replies = 1
    return state


def load_state(logic: ScenarioLogic, data: Optional[Dict[str, Any]]) -> LogicState:
    """The stored state, or a fresh one for a session that has none yet.

    Stored state is never trusted further than the scenario allows: a step
    count past the ladder or a stage past the last is brought back in range,
    so a scenario edited between two turns of a session cannot index outside
    its own rules.
    """
    if not data:
        return initial_state(logic)
    state = LogicState.from_dict(data)
    neg = logic.negotiation
    if neg is not None:
        if state.position is None:
            state.position = neg.opening
        state.steps = min(state.steps, len(neg.ladder))
        if not state.spoken:
            state.spoken = [neg.opening]
    state.stage = max(0, min(state.stage, max(0, len(logic.stages) - 1)))
    return state


@dataclass(frozen=True)
class Ruling:
    """What the engine decided about one player line, before the reply is written."""

    turn: int
    kind: str = NONE
    offer: Optional[Offer] = None
    accepted_in_words: bool = False
    #: The figure the character is to say (counter, final, accept).
    figure: Optional[float] = None
    position_before: Optional[float] = None
    #: Every guarded figure the character may say in this reply.
    allowed: Tuple[float, ...] = ()
    #: A second figure that is the character's own to offer: the one that
    #: stands without the terms of its last offer.
    also_own: Tuple[float, ...] = ()
    #: Every figure the player has put forward, this line included: offered,
    #: or brought up and never taken back. The only ones the reply may say
    #: the player offered. None where the engine has not kept track (a line
    #: checked outside a played turn).
    theirs: Optional[Tuple[float, ...]] = None
    #: Every figure the player has said at all, turned down or not: the only
    #: ones the reply may say the player said.
    said: Tuple[float, ...] = ()
    #: The deal being closed carries the terms of the last offer.
    with_terms: bool = False
    #: The last offer is on the table, made before or by this reply, whatever
    #: figure it stopped at: what it adds may be spoken of.
    last_offered: bool = False
    #: The step stops at the figure the player last asked for, short of the
    #: character's next authored one: nobody is offered more than they asked.
    meets: bool = False
    #: A figure the player's line names without plainly offering it. Nothing
    #: is ruled on it: it is not ``offer``. And the figure as the line gave
    #: it, where that was a percentage.
    named: Optional[float] = None
    named_text: str = ""
    #: The total it was said as, where the line gave one that takes in what
    #: was agreed before ("6,300 in all").
    named_total: Optional[float] = None
    #: The line hangs something on the figure the reply asks about, which the
    #: deal would not have in it: a condition, an extra, a part of the whole.
    attached: bool = False
    #: That figure, when the reply is to ask whether it is the player's
    #: offer, and the question in the scenario's own words.
    asks: Optional[float] = None
    question: str = ""
    #: The character's own figure, when the reply is to ask whether the
    #: player takes it: the line said yes without saying to what, or named
    #: the figure without plainly taking it. ``question`` has the words.
    asks_deal: Optional[float] = None
    #: What that question follows: "yes" (a yes that names nothing),
    #: "named" (the figure, not plainly taken), "terms" (the figure,
    #: with something said of it that its terms may not be), "picked"
    #: (one of two standing offers, called by its terms and no more) or
    #: "met" (the character has come to the figure the player asked for).
    asks_deal_after: str = ""
    #: The yes in the line answers that question, asked in the last reply.
    answers_deal: bool = False
    #: Moves code found in the player's line.
    moves: Tuple[str, ...] = ()
    #: The offer counts as a new one: a first offer, or a real improvement.
    offer_is_new: bool = False
    #: What earned the step, when one was earned: ``offer`` or a move id.
    earned_by: Optional[str] = None
    #: One of the WHY_ words: the reason for the ruling, for the debrief.
    why: str = ""
    #: The ruling in the words the prompt carries, one instruction per line.
    lines: Tuple[str, ...] = ()
    #: A line that obeys the ruling, used when the model's cannot be.
    fallback: str = ""
    #: Where that line answers a question about the market first, the line that
    #: only says where the character stands: what finishes a reply that has
    #: answered the question itself.
    stands: str = ""
    #: The reply must not close a deal.
    forbid_accept: bool = False
    #: The line puts a figure of the player's own to the character, which this
    #: reply does not take: "that works for me" would take it. And whether it
    #: does so in a question ("Would you take 13,000?"), which a yes answers.
    put_to_it: bool = False
    put_as_question: bool = False
    #: The player's figure as it stands after this line, and every figure the
    #: character has made its own so far, the first one included: what a
    #: reply may measure ("we're $1,500 apart", "I've come down $900").
    their_figure: Optional[float] = None
    own_figures: Tuple[float, ...] = ()
    #: Which way the player's figure last went: 1 up, -1 down, 0 where they
    #: have put forward no two.
    went: int = 0
    #: The stage the reply is played in (an index into ``logic.stages``), and
    #: what in the player's line completed the stage before it, if anything
    #: did: a move id, or ``ANY_REPLY``.
    stage: Optional[int] = None
    stage_done_by: Optional[str] = None
    #: The player's line completed the last stage: this reply closes.
    closes: bool = False
    #: "success" / "failure" when the player's line already ended the
    #: conversation, so that the reply being written is its last line.
    ends: Optional[str] = None
    #: An ``advance_on`` move made without what the stage ``needs``, and the
    #: moves still missing.
    asked: Optional[str] = None
    missing: Tuple[str, ...] = ()
    #: Phrases the reply must not grant (the stage's ``withhold``).
    withheld: Tuple[str, ...] = ()
    #: Phrases that are not so while the stage lasts (its ``never_says``).
    never: Tuple[str, ...] = ()
    #: The one of them the player's line names, or of what only the last
    #: offer adds: "I can do that" in the reply would be said of it.
    wanted: str = ""
    #: The verdict went against the player: the moves the scenario requires
    #: for a success (``success_requires``) that were still missing when the
    #: last stage was completed.
    unearned: Tuple[str, ...] = ()
    #: The last stage is complete, and how the conversation ends is decided
    #: once the reply is written: a move only the model can judge may be made
    #: in this very line. The reply closes nothing; the scenario's own last
    #: line follows it (``TurnLogic.closing``).
    pending: bool = False
    #: What the player's line puts on the bill: (item id, how many).
    ordered: Tuple[Tuple[str, int], ...] = ()
    #: What it takes off the bill: (item id, how many), never more than
    #: the bill had.
    cancelled: Tuple[Tuple[str, int], ...] = ()
    #: The items on the bill that it names again without ordering one more.
    kept: Tuple[str, ...] = ()
    #: Every item on the menu that it names, whatever it does with them.
    mentioned: Tuple[str, ...] = ()
    #: ...and those that it asked for and then thought better of: the tea of "un té... no, un zumo".
    taken_back: Tuple[str, ...] = ()
    #: Items it asks for that did not go on the bill, and why (``BillRead.unclear``).
    unclear: Tuple[Tuple[str, str], ...] = ()
    #: What it asks for that is on no menu of this counter (``bill_absent.py``).
    absent: Tuple[OrderItem, ...] = ()
    #: What it names that is another kind of something on the menu (ids): "una tarta de manzana".
    kinds: Tuple[str, ...] = ()
    #: ...and what it names of that only as part of something the menu has:
    #: the eggs of "¿la tortilla tiene huevo?" (ids).
    within: Tuple[str, ...] = ()
    #: It puts nothing on the bill and leaves nothing open: the names of what
    #: it only speaks of, where none of that is there. Empty where it speaks of
    #: nothing and nothing is there. None where something may be on its way.
    idle: Optional[Tuple[str, ...]] = None
    #: It asks for a thing, or its price, and leaves nothing else open: what a
    #: reply names first is then what the character has heard.
    pointed: bool = False
    #: It asks what there is to have, and orders nothing: "¿qué me recomiendas?"
    wonders: bool = False
    #: It is a number and nothing more ("Dos, por favor."): what a reply then
    #: counts out is the order.
    so_many: bool = False
    #: What a customer who has been given the bill still wants (``bill_unfinished.py``).
    #: The visit goes on, and the reply says no goodbye.
    stays: str = ""
    #: "Dos cafés", and which is still to be said (``BillRead.choosing``).
    choosing: Optional[Tuple[str, int]] = None
    #: "Mejor un té", and in place of what is still to be said (``BillRead.placing``).
    placing: Tuple[Tuple[str, int], ...] = ()
    #: The items that the line is about: those it names, and where it only
    #: asks for a price those the talk was of. "Son 1,80 €" is the total of
    #: the bill, unless it is the price of one of these.
    talk: Tuple[str, ...] = ()
    #: What the line asks about without ordering it, and how many of each.
    inquires: Tuple[Tuple[str, int], ...] = ()
    #: It asks that the way one orders: "un café y dos cruasanes, ¿cuánto cuesta?"
    like_an_order: bool = False
    #: It orders something and asks what it costs: "quiero un café y dos cruasanes, ¿cuánto cuesta?"
    tries: bool = False
    #: What was asked about before it stays within reach: it names nothing, and is no plain no.
    still_at_hand: bool = False
    #: What several of those, or several things, come to: "¿cuánto cuestan dos cruasanes?"
    quote: Optional[Quote] = None
    #: What it asks the price of one of, and nothing besides: "¿cuánto cuesta el cruasán?"
    priced: Tuple[str, ...] = ()
    #: How many of each sort of an item the bill then has (``BillRead.sorts``).
    sorts: Tuple[Tuple[str, Tuple[Tuple[str, int], ...]], ...] = ()
    #: What the reply has to ask about ``unclear``: the reason, the items, and
    #: the question in the scenario's own words. A reply that does not ask it
    #: is finished with that.
    questions: Tuple[Tuple[str, Tuple[str, ...], str], ...] = ()
    #: The bill with this line taken in: (item id, how many). None where the
    #: scenario keeps none.
    on_bill: Optional[Tuple[Tuple[str, int], ...]] = None
    #: The bill's total, when the reply has to state it, and the scenario's
    #: own line that does.
    bill: Optional[float] = None
    bill_line: str = ""
    #: The player's line only asks to hear the last line again
    #: (``asks_again``): it is not their reply. The stage does not count it,
    #: no move the model judges is taken from it, and the character says its
    #: last line again.
    again: bool = False
    #: It answers nothing yet, and why (``no_answer.py``): a greeting, a
    #: moment to think, a sentence broken off. The stage does not count it.
    waits: str = ""
    #: The character has more to give after this reply: a step of its ladder,
    #: or a last offer it has not made. The reply may not say it can go no
    #: further (``claims_limit``): that is said of the last offer and of
    #: nothing before it.
    more_to_give: bool = False

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    @property
    def speaks_figure(self) -> bool:
        # A deal at nothing (the work folded in for free) has no figure to say.
        return self.kind in _SPEAKS_FIGURE and self.figure is not None and abs(self.figure) > 0.004

    def to_event(self) -> Dict[str, Any]:
        """The ruling as a session event records it."""
        return {
            "kind": self.kind,
            "why": self.why,
            "offer": self.offer.value if self.offer else None,
            "offer_text": self.offer.text if self.offer else None,
            "offer_how": self.offer.how if self.offer else None,
            "accepted_in_words": self.accepted_in_words,
            "figure": self.figure,
            "position_before": self.position_before,
            "allowed": list(self.allowed),
            "moves": list(self.moves),
            "offer_is_new": self.offer_is_new,
            "earned_by": self.earned_by,
            "stage": self.stage,
            "stage_done_by": self.stage_done_by,
            "closes": self.closes,
            "ends": self.ends,
            "asked": self.asked,
            "missing": list(self.missing),
            "unearned": list(self.unearned),
            "with_terms": self.with_terms,
            "meets": self.meets,
            "named": self.named,
            "asks": self.asks,
            "asks_deal": self.asks_deal,
            "attached": self.attached,
            "ordered": [[item, count] for item, count in self.ordered],
            "cancelled": [[item, count] for item, count in self.cancelled],
            "kept": list(self.kept),
            "unclear": [[item, why] for item, why in self.unclear],
            "absent": [item.label for item in self.absent],
            "bill": self.bill,
            "pending": self.pending,
            "again": self.again,
            "waits": self.waits,
        }


@dataclass
class TurnLogic:
    """What a turn left behind."""

    state: LogicState
    #: Moves made this turn, by code and by the model.
    moves: List[str] = field(default_factory=list)
    #: "success" / "failure" when the logic ends the conversation here.
    ending: Optional[str] = None
    #: Values for the state variables the logic drives.
    variables: Dict[str, int] = field(default_factory=dict)
    row: Dict[str, Any] = field(default_factory=dict)
    #: The scenario's own last line, to be said after the reply: set when the
    #: ending was decided once the reply had been written, so the reply
    #: itself could not say it.
    closing: str = ""


# ---------------------------------------------------------------------------
# Wording
# ---------------------------------------------------------------------------


def _fmt(neg: Negotiation, value: float) -> str:
    return format_amount(value, neg.unit)


def _plain(neg: Negotiation, value: float) -> str:
    """A figure without its per-month tail, for a comparison's difference."""
    return format_amount(value, "usd" if neg.unit.startswith("usd") else neg.unit)


@dataclass(frozen=True)
class _Terms:
    """What a ruling calls the two figures and what is done with them, by who pays."""

    mine: str      # the character's own figure
    offers: str    # what the player does by naming one
    offering: str
    offered: str
    offer: str     # ...and what that figure is
    take: str      # what the character does with a figure it agrees to


_PAID_TERMS = _Terms("", "offers", "offering", "offered", "an offer", "take")
#: To a small model "your fee" is the fee it earns, and a client told of it
#: starts to speak as the developer. What a payer puts down is its offer, and
#: what it is asked for is an ask.
_PAYER_TERMS = _Terms("offer", "asks for", "asking for", "asked for", "an ask", "pay")


def _terms_of(neg: Negotiation) -> _Terms:
    return _PAYER_TERMS if neg.pays else replace(_PAID_TERMS, mine=neg.label)


def _compare(neg: Negotiation, offer: float, position: float) -> str:
    """The comparison spelled out, so no reader has to do it: "X is $N LOWER than ..."."""
    if neg.nothing_yet(position):
        return f"You have put no {neg.label} on the table, and {_fmt(neg, offer)} is that much more than nothing"
    if same(offer, position):
        return f"{_fmt(neg, offer)} is the same as your {_terms_of(neg).mine}"
    word = "LOWER" if offer < position else "HIGHER"
    gap = abs(offer - position)
    return f"{_fmt(neg, offer)} is {_plain(neg, gap)} {word} than your {_terms_of(neg).mine} of {_fmt(neg, position)}"


def _standing(
    neg: Negotiation, own: float, others: Sequence[float], same_as: Sequence[str] = ()
) -> str:
    """Where the character's figure stands against every other figure on the table.

    Said outright, so the model is never the one comparing two figures. A
    seller at $14,600 who has been shown comparable sales of $13,500 to
    $14,200 will otherwise call the price "within the range": no figure in
    the sentence is wrong, and the claim is. A scenario that names that
    range (``negotiation.range``) has it said as a range: above it, below
    it, within it, at its top. ``same_as`` names the other facts the figure
    is equal to. "" when there is nothing to stand against.
    """
    if neg.nothing_yet(own):
        return ""
    span = neg.span
    if span is not None:
        # Said as a range, below: its two ends are not listed here as well.
        others = [value for value in others if not any(same(value, end) for end in span)]
    under = sorted(value for value in others if own - value > 0.005)
    over = sorted(value for value in others if value - own > 0.005)
    parts: List[str] = []
    for word, values in (("HIGHER", under), ("LOWER", over)):
        if values:
            shown = [_plain(neg, value) for value in values]
            listed = shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " and " + shown[-1]
            parts.append(f"{word} than {listed}")
    said: List[str] = []
    if parts:
        said.append(f"{_fmt(neg, own)} is {', and '.join(parts)}.")
    if span is not None:
        low, high = span
        named = f"the range of {_plain(neg, low)} to {_plain(neg, high)}"
        subject = _fmt(neg, own) if not said else "It"
        place = place_in_range(own, span)
        if place != "within":
            said.append(f"{subject} is {place.upper()} {named}: it is not within it.")
        else:
            at = "at the top of" if same(own, high) else "at the bottom of" if same(own, low) else "within"
            said.append(f"{subject} is {at} {named}: it is not above it and not below it.")
    if same_as:
        names = " and ".join(f'"{name}"' for name in same_as)
        said.append(
            f"{_fmt(neg, own) if not said else 'It'} is the same figure as {names}: "
            "not above it and not below it."
        )
    if not said:
        return ""
    return (
        " ".join(said) + " Say nothing that puts it anywhere else: "
        "not inside a range it is outside, not under a figure it is over."
    )


def _named_stand(neg: Negotiation, party: str, own: float, heard: Sequence[float]) -> str:
    """Where the figures in the player's line stand against the range, said as the character's own is.

    "13,900, that's what my neighbor paid" puts no offer on the table, and
    the character may still answer it. Left to compare, a small model called
    $13,900 "just a bit outside the comps" of $13,500 to $14,200. The ends of
    the range said together are left out, and so is a sum too far from it to be a price (a
    $500 deposit). One end by itself is placed: "Is 1,520 below the market?"
    is asking just that. "" when there is nothing to place.
    """
    if neg.span is None:
        return ""
    low, high = neg.span
    named = f"the range of {_plain(neg, low)} to {_plain(neg, high)}"
    said: List[str] = []
    at_ends = [value for value in heard if same(value, low) or same(value, high)]
    for value in heard:
        if len(at_ends) == 1 and same(value, at_ends[0]) and not same(value, own):
            end, past = ("BOTTOM", "below") if same(value, low) else ("TOP", "above")
            said.append(f"{_plain(neg, value)}, which {party} names, is at the {end} of {named}: it is not {past} it.")
            continue
        if same(value, own) or same(value, low) or same(value, high) or not low / 2 <= value <= high * 2:
            continue
        place = place_in_range(value, neg.span)
        said.append(
            f"{_plain(neg, value)}, which {party} names, is {place if place == 'within' else place.upper()} {named}."
        )
    return " ".join(said[:2])


def _short_of(neg: Negotiation) -> str:
    """Why an offer is not enough, from the character's side of the table."""
    return "less than you will take" if neg.player_wants == "lower" else "more than you will agree to"


def _no_limit_talk(neg: Negotiation) -> str:
    """Told to a character with more to give: its limit is not its to announce."""
    way = "lower" if neg.player_wants == "lower" else "higher"
    return f" Say nothing about how much {way} you can or cannot go."


def _step_verb(neg: Negotiation) -> str:
    return "come down" if neg.player_wants == "lower" else "come up"


# The engine's own lines, for a ruling the model's reply could not be made to
# obey. Several wordings each, used in turn: a character that holds three
# times running does not say the same sentence three times. A scenario's
# ``negotiation.lines`` replaces them with lines in its character's voice.
_DEFAULT_LINES: Dict[str, Tuple[str, ...]] = {
    HOLD: (
        "My {label} is {price}. That is where I am.",
        "I'm staying at {price}.",
        "{price}. That hasn't changed.",
    ),
    LOWBALL: (
        "{offer} is a long way from a serious figure. My {label} is {price}.",
        "I can't take {offer} seriously. I'm at {price}.",
    ),
    COUNTER: (
        "I can move to {price}.",
        "All right. I can do {price}.",
        "Let's say {price}.",
    ),
    FINAL: ("{price}{note}. That is my final offer.",),
    HOLD_FINAL: (
        "{price} is as far as I can go.",
        "I meant it: {price} is my final offer.",
    ),
    ACCEPT: ("{price}{note}. You have a deal.",),
}

#: ...and those that name whose figure it is, for a character who pays it.
_PAYER_LINES: Dict[str, Tuple[str, ...]] = {
    HOLD: ("I can pay {price}. That is where I am.", *_DEFAULT_LINES[HOLD][1:]),
    LOWBALL: ("{offer} is a long way from a serious figure. I can pay {price}.", *_DEFAULT_LINES[LOWBALL][1:]),
}


def _default_lines(neg: Negotiation, kind: str) -> Tuple[str, ...]:
    return _PAYER_LINES.get(kind, _DEFAULT_LINES[kind]) if neg.pays else _DEFAULT_LINES[kind]

# What a character says while it has offered nothing (``opening: 0``):
# ``negotiation.lines.nothing`` replaces it.
_DEFAULT_NOTHING = (
    "I don't have anything extra for this.",
    "There is nothing more in the budget for it.",
)
_NOTHING_ACCEPT = "Then that's settled. Thank you."


def nothing_variants(neg: Negotiation) -> Tuple[str, ...]:
    return tuple(neg.lines.get("nothing") or _DEFAULT_NOTHING)


# The line that states both standing offers, once a last offer with terms has
# been made: ``negotiation.lines.choice`` replaces it.
_DEFAULT_CHOICE = (
    "My final offer is {price}{note}. Without those terms, it is {plain}.",
    "It is {price}{note}, or {plain} without those terms. I have nothing better.",
)
_WHICH = "Which of the two will you take?"


#: What the character asks for when the player has hung something on a figure.
_ALONE = "with nothing else attached"


def _question(neg: Negotiation, value: float, *, attached: bool = False) -> str:
    """What the character asks about a figure the player named without offering it, or not alone."""
    paying = neg.player_wants == "lower"
    if attached:
        return f"Is that {_fmt(neg, value)}{'' if paying else ' for all of it'}, {_ALONE}?"
    return f"Are you {'offering' if paying else 'asking for'} {_fmt(neg, value)}?"


#: What the character asks of a player who has agreed to do it for nothing,
#: without having said so in as many words.
_NOTHING_QUESTION = "So that's a yes, at no extra cost?"


def _spellings(words: Iterable[str]) -> Tuple[str, ...]:
    """``words`` as a line may write them: "18 month" is also "18-month" and "18 months"."""
    out: List[str] = []
    for word in words:
        word = " ".join(word.split())
        forms = [word]
        if word[-1:].isalpha() and not word.lower().endswith("s"):
            forms.append(word + "s")
        for form in forms:
            for spelling in (form, form.replace("-", " "), "-".join(form.split())):
                if spelling and spelling not in out:
                    out.append(spelling)
    return tuple(out)


def _plain_words(neg: Negotiation) -> Tuple[str, ...]:
    """The words that name the deal that stands without a last offer's terms."""
    return _spellings(neg.final.without_terms) if neg.final is not None else ()


def _plain_ways(neg: Negotiation) -> Tuple[str, ...]:
    """The same, as the player may say them: "one year" is also "a year" and "another year".

    Not held against a reply, where "a year" may count something else ("you
    save $864 a year").
    """
    words = _plain_words(neg)
    if any(word in ("one year", "1 year") for word in words):
        words = (*words, "a year", "the year", "another year", "one more year", "a full year")
    return (*words, *by_number(words))


def _terms_words(logic: ScenarioLogic) -> Tuple[str, ...]:
    """The words by which the player's line names what a last offer comes with.

    The offer's own list (``final.terms``), or the phrases of the moves by
    which the player puts the terms forward. None when the offer comes
    with nothing.
    """
    neg = logic.negotiation
    if neg is None or neg.final is None or not neg.final.conditional:
        return ()
    words: List[str] = list(neg.final.terms)
    if not words:
        for move_id in neg.final.on:
            move = logic.move(move_id) if move_id != OFFER else None
            if move is not None:
                words.extend(move.phrases)
    return _spellings(words)


def _held_terms(logic: ScenarioLogic) -> Tuple[str, ...]:
    """The words a reply is held to when it says a last offer that comes with terms.

    Only the scenario's own list (``final.terms``): a move's phrases are
    how a player proposes the terms ("a longer lease", "two years"), and
    not how the offer states them. A scenario that lists none has its
    replies held to none: its own lines were written with no such check.
    """
    neg = logic.negotiation
    if neg is None or neg.final is None or not neg.final.conditional:
        return ()
    return _spellings(neg.final.terms)


def _deal_question(neg: Negotiation, value: float, *, with_terms: bool = False, attached: bool = False) -> str:
    """What the character asks before it takes a yes for a deal at its own figure."""
    if neg.nothing_yet(value):
        return _NOTHING_QUESTION
    note = f", {neg.final.note}" if with_terms and neg.final is not None and neg.final.note else ""
    return f"So do we have a deal at {_fmt(neg, value)}{note}{f', {_ALONE}' if attached else ''}?"


def _comes_with(logic: ScenarioLogic, final_offered: bool) -> Tuple[str, ...]:
    """What the character's own offers come with, as the player may name it: no more than they offer already.

    What a last offer adds to the figure ("with four new tires") is more
    until that offer is made. The terms it hangs on ("18 months") are the
    player's to give.
    """
    neg = logic.negotiation
    if neg is None or neg.final is None:
        return ()
    note = tuple(part.strip() for part in neg.final.note.split(",") if part.strip())
    return (*(note if final_offered or neg.final.conditional else ()), *_terms_words(logic), *_plain_words(neg))


def _stands_with(logic: ScenarioLogic, as_final: bool) -> Tuple[str, ...]:
    """What one figure on the table comes with, and nothing it does not.

    The last offer's own ("18 months", "with four new tires"), or what the
    figure without it is for ("12 months").
    """
    neg = logic.negotiation
    if neg is None or neg.final is None:
        return ()
    if not as_final:
        return tuple(_plain_words(neg))
    return (*(part.strip() for part in neg.final.note.split(",") if part.strip()), *_terms_words(logic))


# The line that answers a question about the market, for a scenario with a
# ``range``: ``negotiation.lines.market`` replaces it.
_DEFAULT_MARKET = (
    "What's comparable goes for {low} to {high}. My {label} is {price}.",
    "{low} to {high} is what comparable ones go for, and I'm at {price}.",
)
_PAYER_MARKET = ("What's comparable goes for {low} to {high}. I can pay {price}.", _DEFAULT_MARKET[1])


def market_variants(neg: Negotiation) -> Tuple[str, ...]:
    return tuple(neg.lines.get("market") or (_PAYER_MARKET if neg.pays else _DEFAULT_MARKET))


def _market_line(neg: Negotiation, span: Tuple[float, float], *, price: float, variant: int = 0) -> str:
    """What others go for, and where the character stands: true of any figure, whichever side of the range it is on."""
    variants = market_variants(neg)
    return variants[variant % len(variants)].format(
        low=_plain(neg, span[0]), high=_plain(neg, span[1]), price=_fmt(neg, price), label=neg.label,
    )


#: The line that answers "What did you start at?", once the character has moved.
_START = (
    "I started at {began}, and I'm at {price} now.",
    "It was {began} at first, and it's {price} now.",
)


def _start_line(neg: Negotiation, *, began: float, price: float, variant: int = 0) -> str:
    return _START[variant % len(_START)].format(began=_plain(neg, began), price=_fmt(neg, price))


def choice_variants(neg: Negotiation) -> Tuple[str, ...]:
    return tuple(neg.lines.get("choice") or _DEFAULT_CHOICE)


def _choice_line(neg: Negotiation, *, price: float, plain: float, variant: int = 0, ask: bool = False) -> str:
    variants = choice_variants(neg)
    note = f", {neg.final.note}" if neg.final is not None and neg.final.note else ""
    text = variants[variant % len(variants)].format(
        price=_fmt(neg, price), plain=_fmt(neg, plain), label=neg.label, note=note,
    )
    return f"{text} {_WHICH}" if ask else text

# For a scenario with fixed amounts and no negotiation, when a reply had to be
# thrown away whole.
_DEFAULT_NUMBERS_FALLBACK = (
    "Let me stick to what I know for certain here.",
    "I want to get the numbers right, so I won't guess at one.",
)


def line_variants(neg: Negotiation, kind: str) -> Tuple[str, ...]:
    """The wordings of the line for ``kind``: the scenario's, else the engine's."""
    return tuple(neg.lines.get(kind) or _default_lines(neg, kind))


def _line(
    neg: Negotiation, kind: str, *, price: float, offer: Optional[float], variant: int = 0,
    with_terms: bool = False,
) -> str:
    if neg.nothing_yet(price) and kind in (HOLD, LOWBALL, ACCEPT):
        # Nothing has been offered: there is no figure for the line to state.
        if kind == ACCEPT:
            return _NOTHING_ACCEPT
        nothing = nothing_variants(neg)
        said = nothing[variant % len(nothing)]
        if kind == LOWBALL and offer is not None:
            return f"{_fmt(neg, offer)} is not a serious figure for this. {said}"
        return said
    variants = line_variants(neg, kind)
    template = variants[variant % len(variants)]
    if "{offer}" in template and offer is None:
        holds = line_variants(neg, HOLD)
        template = holds[variant % len(holds)]
        if "{offer}" in template:
            template = _default_lines(neg, HOLD)[0]
    note = ""
    # The last offer's terms: with the offer itself, and with a deal that carries them.
    if (kind in (FINAL, HOLD_FINAL) or with_terms) and neg.final is not None and neg.final.note:
        note = f", {neg.final.note}"
    return template.format(
        price=_fmt(neg, price),
        offer=_fmt(neg, offer) if offer is not None else "",
        label=neg.label,
        note=note,
    )


def _offered(neg: Negotiation, offer: Offer) -> str:
    """The player's offer as the ruling states it: a percentage comes with its arithmetic done."""
    if offer.how == "percent" and neg.percent_of is not None:
        return (
            f"{offer.text} over {_fmt(neg, neg.percent_of)}, which comes to {_fmt(neg, offer.value)}"
        )
    if offer.how == "total" and neg.on_top_of is not None:
        return (
            f"{_fmt(neg, offer.value + neg.on_top_of)} in all, which is the {_fmt(neg, neg.on_top_of)} "
            f"already agreed and {_fmt(neg, offer.value)} on top of it"
        )
    if offer.how == "confirmed":
        return f"{_fmt(neg, offer.value)}, in answer to your question"
    return _fmt(neg, offer.value)


def _sayable_facts(logic: ScenarioLogic) -> List[float]:
    return [float(f.value) for f in logic.facts if f.is_number and f.sayable]


def _shared_facts(logic: ScenarioLogic) -> Dict[float, str]:
    """The figures both sides know, on the brief and in the character's prompt, each with its name there."""
    return {float(f.value): f.label for f in logic.facts if f.is_number and f.public and f.sayable}


def _dedupe(values: Iterable[Optional[float]]) -> Tuple[float, ...]:
    out: List[float] = []
    for value in values:
        if value is None:
            continue
        if not any(same(value, kept) for kept in out):
            out.append(float(value))
    return tuple(out)


def _ruling_lines(
    neg: Negotiation,
    kind: str,
    why: str,
    *,
    offer: Optional[Offer],
    position: float,
    figure: Optional[float],
    allowed: Sequence[float],
    best_offer: Optional[float],
    plain: Optional[float] = None,
    final_offered: bool = False,
    with_terms: bool = False,
    meets: Optional[float] = None,
    more: bool = False,
    facts: Sequence[Tuple[str, float]] = (),
    named: Optional[float] = None,
    named_text: str = "",
    asks: Optional[float] = None,
    asks_deal: Optional[float] = None,
    question: str = "",
    asks_deal_after: str = "",
    attached: bool = False,
    greets: bool = False,
    heard: Sequence[float] = (),
    offered_before: bool = False,
    terms_early: bool = False,
    no_argument: Optional[float] = None,
) -> Tuple[str, ...]:
    party = neg.player_party
    named_text = named_text or (_fmt(neg, named) if named is not None else "")
    if ", " in named_text:
        # "8% over $1,450 a month, which comes to $1,566 a month, without...".
        named_text += ","
    Party = party[:1].upper() + party[1:]
    label, words = neg.label, _terms_of(neg)
    mine = words.mine
    lines: List[str] = []
    # What is hung on a figure is not the character's to grant: it says so, and asks for the figure alone.
    hung = "with something more attached to it: a condition, an extra, a part of the whole, or other terms"
    alone = (
        f"The {label} is all you deal over: do not agree to what is attached, and do not promise any of it."
    )
    # What the final offer comes with, once it has been made.
    terms = f" ({neg.final.note})" if final_offered and neg.final is not None and neg.final.note else ""
    if plain is not None and kind in (HOLD, HOLD_FINAL, LOWBALL):
        # Two offers stand: the last one, with its terms, and the figure
        # before it, without them.
        if why == WHY_WHICH:
            lines.append(
                f"In the line below, {party} says yes, but does not say to which of your two offers."
            )
        elif why == WHY_NO_TERMS and offer is not None:
            lines.append(
                f"In the line below, {party} asks for {_fmt(neg, offer.value)} without what it comes "
                f"with{terms}. You have offered {_fmt(neg, offer.value)} only with those terms, so you "
                "do NOT accept it without them."
            )
        elif why == WHY_ASK_DEAL and asks_deal is not None and asks_deal_after == "picked":
            which = f"{_fmt(neg, asks_deal)}{terms}" if same(asks_deal, position) else (
                f"{_fmt(neg, asks_deal)}, the one without those terms"
            )
            lines.append(
                f"In the line below, {party} names one of your two offers, {which}, without saying "
                "plainly that they take it. No deal is made yet: you ask."
            )
        elif why == WHY_ASK_DEAL and asks_deal is not None:
            lines.append(
                f"In the line below, {party} names {_fmt(neg, asks_deal)}, one of your two offers, "
                f"{hung}. {alone} No deal is made yet: you ask."
                if attached else
                f"In the line below, {party} names {_fmt(neg, asks_deal)}, one of your two offers, but "
                + (
                    f"says something else of it than what it comes with{terms}. "
                    if asks_deal_after == "terms" else "not in words that plainly take it. "
                )
                + "No deal is made yet: you ask."
            )
        elif offer is not None:
            lines.append(f"In the line below, {party} {words.offers} {_offered(neg, offer)}.")
        elif named is not None:
            lines.append(
                f"In the line below, {party} names {named_text} {hung}. {alone}"
                if attached else
                f"In the line below, {party} mentions {named_text} without plainly {words.offering} it. "
                f"A figure that only comes up is not {words.offer}: do not agree to it, and do not say "
                f"{party} {words.offered} it."
            )
        else:
            lines.append(f"In the line below, {party} names no new {label}.")
        lines.append(
            f"You have two offers on the table and nothing better to give: {_fmt(neg, position)}{terms}, "
            f"which is your final offer, or {_fmt(neg, plain)} without those terms."
            + (
                f" {_fmt(neg, offer.value)} is neither, so you do NOT accept it."
                if offer is not None and why != WHY_NO_TERMS else ""
            )
        )
        if why == WHY_WHICH:
            lines.append(
                f"State both offers and ask which of the two {party} is taking. No deal is made yet."
            )
        elif asks_deal is not None:
            lines.append(f"State both offers, then end your reply by asking {party} plainly: \"{question}\"")
        elif kind == LOWBALL:
            lines.append(
                "It is too far out to be a serious figure: say so plainly. Then say where you "
                f"stand, and let {party} choose."
            )
        else:
            lines.append(f"Say where you stand, firmly and without heat, and let {party} choose.")
        others = [v for v in allowed if not same(v, position) and not same(v, plain)]
        last = (
            f"The only {label} figures you may offer or agree to in this reply: "
            f"{_fmt(neg, position)}{terms} and {_fmt(neg, plain)}."
        )
        if others:
            last += (
                " Figures already on the table, which you may mention but not offer: "
                + ", ".join(_fmt(neg, value) for value in others) + "."
            )
        last += f" Say no other {label} figure, and do no arithmetic of your own."
        lines.append(last)
        return tuple(lines)
    nothing = neg.nothing_yet(position)
    if kind == ACCEPT and why == WHY_ACCEPTED_WORDS and nothing:
        lines.append(
            f"In the line below, {party} agrees with no {label} at all. ACCEPT: the deal is made "
            "for nothing more. Confirm it plainly and close."
        )
        lines.append(f"Name no {label} figure in this reply.")
        return tuple(lines)
    if kind == ACCEPT and why == WHY_ACCEPTED_PLAIN and plain is not None:
        lines.append(
            f"In the line below, {party} takes your {mine} of {_fmt(neg, plain)}, without the terms "
            f"of your final offer. ACCEPT: the deal is made at {_fmt(neg, plain)}. Confirm it plainly "
            f"and close. Say the figure {_fmt(neg, plain)}."
        )
    elif kind == ACCEPT and why == WHY_ACCEPTED_WORDS:
        lines.append(
            f"In the line below, {party} accepts your {mine} of {_fmt(neg, position)}{terms}. ACCEPT: the "
            f"deal is made at {_fmt(neg, position)}. Confirm it plainly and close. Say the figure "
            f"{_fmt(neg, position)}."
        )
    elif why == WHY_OVERBID and offer is not None:
        past = "MORE" if neg.player_wants == "lower" else "LESS"
        lines.append(
            f"In the line below, {party} names {_fmt(neg, offer.value)}, which is {past} than your "
            f"own {mine} of {_fmt(neg, position)}. You deal straight: you do not take them up on a "
            f"slip. Tell them your {mine} is {_fmt(neg, position)} and ask if they will take it. "
            "No deal is made yet."
        )
    elif kind == ACCEPT and offer is not None:
        lines.append(
            f"In the line below, {party} {words.offers} {_offered(neg, offer)}. "
            + ("You had offered nothing yet. " if nothing else f"Your {mine} was {_fmt(neg, position)}. ")
            + f"{_fmt(neg, offer.value)} is a figure you will {words.take}. ACCEPT: "
            f"agree to {_fmt(neg, offer.value)} in plain words and close. Say the figure "
            f"{_fmt(neg, offer.value)}. Do not ask for more."
        )
    else:
        if named is not None and offer is None and attached:
            lines.append(
                f"In the line below, {party} names {named_text} {hung}. {alone} Do not agree to "
                f"{_fmt(neg, named)} in this reply either: you ask first."
            )
        elif named is not None and offer is None and offered_before and why == WHY_NOTHING:
            lines.append(
                f"In the line below, {party} says {named_text} again, the figure they have already {words.offered}, "
                f"and gives you no new reason to move. {_compare(neg, named, position)}: it is {_short_of(neg)}, "
                "so you do NOT accept it."
            )
        elif named is not None and offer is None and why in (WHY_NAMED, WHY_NOTHING):
            lines.append(
                f"In the line below, {party} mentions {named_text} without plainly {words.offering} it, "
                f"and gives you no new reason to move. A figure that only comes up is not {words.offer}: "
                f"do not agree to it, do not move toward it, and do not say {party} {words.offered} it."
            )
        elif named is not None and offer is None:
            lines.append(
                f"In the line below, {party} mentions {named_text} without plainly {words.offering} it. "
                f"A figure that only comes up is not {words.offer}: do not agree to it, and do not say "
                f"{party} {words.offered} it."
            )
        elif offer is not None:
            first = (
                f"In the line below, {party} {words.offers} {_offered(neg, offer)}. "
                f"{_compare(neg, offer.value, position)}: it is {_short_of(neg)}, so you do NOT accept it."
            )
            if why == WHY_REPEAT and best_offer is not None:
                moved = "has not moved from" if same(offer.value, best_offer) else "has barely moved from"
                first += f" {Party} {moved} {_fmt(neg, best_offer)}, so neither do you."
            elif why == WHY_BACKWARD and best_offer is not None:
                first += (
                    f" It is also worse than {party}'s earlier {_fmt(neg, best_offer)}: "
                    "they are going backwards."
                )
            lines.append(first)
        elif why == WHY_ASK_DEAL and attached and not nothing:
            lines.append(
                f"In the line below, {party} takes your {mine} of {_fmt(neg, position)} {hung}. {alone} "
                "No deal is made yet: you ask."
            )
        elif why == WHY_ASK_DEAL and asks_deal_after == "named":
            lines.append(
                f"In the line below, {party} names your {mine} of {_fmt(neg, position)}, but not in "
                "words that plainly take it. No deal is made yet: you ask."
            )
        elif why == WHY_ASK_DEAL:
            lines.append(
                f"In the line below, {party} seems to say yes, but not in words that plainly take "
                + ("the work on for nothing. " if nothing else f"your {mine} of {_fmt(neg, position)}. ")
                + "A yes like that closes nothing: no deal is made yet, and you ask."
            )
        elif why == WHY_NOTHING and no_argument is not None and not nothing:
            # "Comparable Civics go for 16,500", to a seller at 15,500.
            lines.append(
                f"In the line below, {party} says that others go for {_fmt(neg, no_argument)}. "
                f"{_compare(neg, no_argument, position)}: that speaks for your {mine}, and is no reason to move. "
                "You may point that out."
            )
        elif why == WHY_NOTHING and greets:
            lines.append(_WAITS_INSTRUCTION[GREETS].format(topic=""))
        elif why == WHY_NOTHING:
            lines.append(
                f"In the line below, {party} names no new {label} and gives you no new reason to move."
            )
        elif why == WHY_MET:
            lines.append(f"In the line below, {party} names no new {label}.")
        else:
            lines.append(f"In the line below, {party} names no {label}.")
        if kind == LOWBALL:
            lines.append(
                "It is too far out to answer with a concession. Say plainly that it is not a "
                "serious figure. "
                + ("You still offer nothing." if nothing else f"Your {mine} stays {_fmt(neg, position)}.")
                + (_no_limit_talk(neg) if more else "")
            )
        elif kind == COUNTER and figure is not None:
            # From where to where, in figures: told only to "come down one
            # step", a small model says "one step down from my original
            # price" of a second concession.
            start = "" if nothing else f" from {_fmt(neg, position)}"
            move = f"{_step_verb(neg)}{start} to {_fmt(neg, figure)}"
            if neg.pays:
                move = f"offer to pay {_fmt(neg, figure)}" + ("" if nothing else f", up{start}")
            lines.append(
                f"Your move: {move}. Say the figure "
                f"{_fmt(neg, figure)} in your reply, as a concession you would rather not make."
                + (_no_limit_talk(neg) if more else "")
            )
        elif kind == FINAL and figure is not None:
            note = f" ({neg.final.note})" if neg.final and neg.final.note else ""
            lines.append(
                f"Your move: make your final offer, {'to pay ' if neg.pays else ''}{_fmt(neg, figure)}{note}. Say the figure "
                f"{_fmt(neg, figure)} and that it is your last offer."
            )
            if neg.final is not None and neg.final.conditional:
                lines.append(
                    f"It comes only with those terms: say them. Without them your {mine} stays "
                    f"{_fmt(neg, position)}."
                )
        elif kind == HOLD_FINAL:
            lines.append(
                f"Your final offer of {_fmt(neg, position)} is on the table and you have nothing "
                f"better to give. Hold at {_fmt(neg, position)}, firmly and without heat."
            )
        elif why == WHY_MET:
            lines.append(
                f"You are already at the {label} {party} asked for: {_fmt(neg, position)}. Say that it "
                "is their own figure, and ask whether you have a deal. Do not change it, and do not "
                "agree to any other figure."
                + (_no_limit_talk(neg) if more else "")
            )
        elif nothing:
            lines.append(
                f"You still offer nothing. Put no {label} on the table, and do not agree to any figure."
            )
        else:
            lines.append(
                f"Your {mine} stays {_fmt(neg, position)}. Do not change it, and do not agree "
                "to any other figure."
                + (_no_limit_talk(neg) if more else "")
            )
        if asks is not None:
            lines.append(f"End your reply by asking {party} plainly: \"{question or _question(neg, asks)}\"")
        elif asks_deal is not None:
            lines.append(f"End your reply by asking {party} plainly: \"{question}\"")
        elif meets is not None and kind in (COUNTER, FINAL):
            lines.append(
                f"That is the {label} {party} asked for, and you go no further than it. Say that it "
                f"is their own figure, and ask {party} to confirm the deal."
            )
    if kind == ACCEPT and neg.final is not None and neg.final.note and not neg.final.conditional:
        # What the character would have thrown in to close at its lowest
        # figure, it will throw in to close at this one.
        lines.append(
            f"If {party} asks for it, the deal may include: {neg.final.note}. Nothing else comes with it."
        )
    elif kind == ACCEPT and with_terms and neg.final is not None and neg.final.note:
        lines.append(
            f"The deal carries these terms: {neg.final.note}. Say them when you confirm it."
        )
    # Which figure is the character's to offer, and which it may only mention.
    own = figure if figure is not None else position
    if terms_early and neg.final is not None:
        # "What if I signed for eighteen months?", before there is an offer on them.
        # Said as what to do: told only what not to say, the model says that
        # it has nothing to offer on them, and the offer still to come denies it.
        lines.append(
            f"There is no offer {neg.final.note} yet. If {party} brings one up, say you are open to it and that it "
            f"counts in their favor, and that {_fmt(neg, own)} is your {label} as things stand, without it. Put no "
            f"{label} on it, and do not rule it out."
        )
    others = [value for value in allowed if not same(value, own) and not neg.nothing_yet(value)]
    if neg.nothing_yet(own):
        last = f"You may not offer or agree to any {label} in this reply."
    else:
        agree = "agree to pay" if neg.pays else "agree to"
        last = f"The only {label} you may offer or {agree} in this reply: {_fmt(neg, own)}."
    if others:
        last += (
            " Figures already on the table, which you may mention but not offer: "
            + ", ".join(_fmt(neg, value) for value in others) + "."
        )
    last += f" Say no other {label} figure, and do no arithmetic of your own."
    lines.append(last)
    standing = _standing(
        neg, own, others,
        [
            name for name, value in facts
            if same(value, own) and not any(same(value, end) for end in neg.span or ())
        ],
    )
    theirs = _named_stand(neg, party, own, heard)
    if theirs:
        lines.append(theirs)
    if standing:
        lines.append(standing)
    return tuple(lines)


# ---------------------------------------------------------------------------
# The turn
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Flow:
    """Where the stages stand once the player's line has been read."""

    #: The stage the reply is played in.
    index: Optional[int] = None
    #: What completed the stage before it: a move id or ``ANY_REPLY``.
    done_by: Optional[str] = None
    #: The last stage is complete.
    closes: bool = False
    ends: Optional[str] = None
    #: An ``advance_on`` move made without what the stage needs.
    asked: Optional[str] = None
    missing: Tuple[str, ...] = ()


def _count(state: LogicState, move_id: str, made: Sequence[str]) -> int:
    """How often ``move_id`` has been made, the turn being read included."""
    return state.count(move_id) + (1 if move_id in made else 0)


def _needs_missing(stage: Stage, state: LogicState, made: Sequence[str]) -> List[str]:
    return [r.move for r in stage.needs if _count(state, r.move, made) < r.at_least]


def _made_earlier(stage: Stage, state: LogicState, made: Sequence[str]) -> Optional[str]:
    """For a checklist stage: one of its moves, made on any turn so far."""
    if not stage.counts_earlier:
        return None
    return next(
        (m for m in stage.advance_on if m != ANY_REPLY and _count(state, m, made) > 0), None
    )


def _past_done(logic: ScenarioLogic, state: LogicState, index: int, made: Sequence[str]) -> int:
    """``index`` moved past the checklist stages that are already satisfied."""
    while index < len(logic.stages):
        stage = logic.stages[index]
        if _made_earlier(stage, state, made) is None or _needs_missing(stage, state, made):
            break
        index += 1
    return index


def _advance(logic: ScenarioLogic, state: LogicState, trigger: str, made: Sequence[str]) -> _Flow:
    """The flow after the current stage is completed by ``trigger``."""
    index = _past_done(logic, state, state.stage + 1, made)
    if index >= len(logic.stages):
        return _Flow(
            index=len(logic.stages) - 1, done_by=trigger, closes=True, ends=logic.stages[-1].ends,
        )
    return _Flow(index=index, done_by=trigger)


def _stage_flow(
    logic: ScenarioLogic, state: LogicState, found: Sequence[str], *, again: bool = False
) -> _Flow:
    """Which stage the reply to the player's line is played in.

    A stage is completed by a line said after the character has played it:
    one of its ``advance_on`` moves that code can find, or any line at all
    for ``ANY_REPLY``. A checklist stage (``counts_earlier``) is also
    completed by a move made before it was reached. At most one stage is
    completed by a line, not counting checklist stages already satisfied.

    ``again``: the line only asks to hear the last line again. It is not a
    reply, so ``ANY_REPLY`` is not completed by it. A move code found in it
    still counts: "¿Puede repetir cuánto es?" asks for the bill.
    """
    if not logic.stages or state.stages_done:
        return _Flow()
    stage = logic.stages[state.stage]
    trigger = _made_earlier(stage, state, found)
    if trigger is None and state.stage_replies >= 1:
        trigger = next((m for m in found if m in stage.advance_on), None)
        if (
            trigger is None and not again and ANY_REPLY in stage.advance_on
            and state.stage_replies >= stage.after_replies
        ):
            trigger = ANY_REPLY
    if trigger is None:
        return _Flow(index=state.stage)
    missing = _needs_missing(stage, state, found)
    if missing:
        return _Flow(index=state.stage, asked=trigger, missing=tuple(missing))
    return _advance(logic, state, trigger, found)


def _still_served(
    order: Order, state: LogicState, read: BillRead, by: Optional[str], found: Sequence[str], text: str,
    absent: Sequence[OrderItem] = (), stays: str = "",
) -> bool:
    """Whether a line that would end a visit to the counter has to be answered first.

    What it puts on the bill, takes off, leaves open or asks for in vain
    (``absent``) is owed a new total or an answer. And a customer who asks something, or
    is not done for another reason (``stays``: "gracias, pero hay un error"), is waiting for the answer,
    unless they say goodbye with it. Where any line at all would do
    (``ANY_REPLY``), one that still speaks of the menu, orders without saying
    what ("ponme una") or asks for the bill once more is no last word either.
    """
    if read.ordered or read.unclear or absent or any(state.tab.get(item) for item, _ in read.cancelled):
        return True
    if says_goodbye(text):
        return False
    if waits_for_answer(text) or stays or read.besides:
        return True
    return by == ANY_REPLY and (order.bill_on in found or bool(read.named) or phrase_hit(text, order.frames))


def _granted(state: LogicState) -> frozenset:
    """The moves that have already moved the conversation on.

    An ask that was granted is not held against the player afterwards: once
    Jordan has said yes, "so, Thursday after seminar?" is making a plan, not
    asking a third time.
    """
    return frozenset(
        row["stage_done_by"] for row in state.rows if isinstance(row.get("stage_done_by"), str)
    )


def _failing(logic: ScenarioLogic, state: LogicState, made: Sequence[str]) -> Optional[str]:
    """The ``fail_on`` move that ``made`` brings to its count, if one does."""
    granted = _granted(state)
    return next(
        (
            r.move for r in logic.fail_on
            if r.move in made and r.move not in granted
            and _count(state, r.move, made) >= r.at_least
        ),
        None,
    )


def _closing_instruction(ends: Optional[str]) -> str:
    if ends == "success":
        return (
            "This is the last line of the conversation, and it has gone the player's way. Close it "
            "in one or two sentences, in character. Ask no question and raise nothing new."
        )
    if ends == "failure":
        return (
            "This is the last line of the conversation: it ends here, and not the player's way. "
            "Say so in one or two sentences, in character. Ask no question."
        )
    return "Carry on the conversation naturally from here."


def _closing(logic: ScenarioLogic, ends: Optional[str]) -> str:
    """The closing instruction, with what the scenario's own last line says when it has one."""
    text = _closing_instruction(ends)
    own = logic.closing_lines.get(ends or "")
    if own:
        # The model keeps its own voice; the scenario says what the line amounts to.
        text += f' What you say should amount to this: "{own[0]}"'
    return text


def _did(logic: ScenarioLogic, move_id: str) -> str:
    """A move as the end of "the player ...". Labels say what was done: "Cited the warranty"."""
    move = logic.move(move_id)
    label = move.label if move is not None else move_id
    first = label.split(" ", 1)[0]
    if len(first) > 1 and first.isupper():
        return label
    return label[:1].lower() + label[1:]


def _unearned_text(logic: ScenarioLogic, state: LogicState, made: Sequence[str], unearned: Sequence[str]) -> str:
    """The required moves still missing at the verdict, as the end of a sentence."""
    parts: List[str] = []
    for move_id in unearned:
        need = next((r.at_least for r in logic.success_requires if r.move == move_id), 1)
        label = _did(logic, move_id)
        parts.append(label if need == 1 else f"{label} ({_count(state, move_id, made)} of {need} times)")
    return "; ".join(parts)


def tab_text(order: Order, tab: Mapping[str, int]) -> str:
    """The bill as a list: "1 × café con leche (1,80 €), 2 × cruasán (3,60 €)"."""
    return ", ".join(
        f"{tab[item.id]} × {item.label} ({format_amount(item.price * tab[item.id], order.unit)})"
        for item in order.items if tab.get(item.id)
    )


#: What the character is told of an item that was asked for and not added.
_NOT_ADDED = {
    WHICH: (
        "The customer's line below leaves open whether they want: {labels}. Nothing is added for it. "
        "Ask which of them they want, by name."
    ),
    HOW_MANY: "The customer's line below does not say how many they want of: {labels}. None is added. Ask how many.",
    NOT_SOLD: (
        "The customer's line below asks for a kind of {labels} that is not on the menu. Nothing is added "
        "for it. Say what the menu has, and ask whether they want that."
    ),
    IN_PLACE: (
        "The customer's line below may want {labels} in place of something on the bill, or as well as it. The bill "
        "stays as it is. Ask them which: in place of what, or as well."
    ),
    WHICH_OFF: (
        "The customer's line below takes something off the bill and leaves open which: {labels}. Nothing is taken "
        "off. Ask which of them."
    ),
}


def _said_as_well(unclear: Iterable[Tuple[str, str]], tab: Mapping[str, int]) -> List[str]:
    """"Y también un cruasán.", with one on the bill (``tab``): what the reply has to ask of whether one more is wanted."""
    return [item for item, why in unclear if why == HOW_MANY and tab.get(item)]


#: Of a customer who has been given the bill (``Ruling.stays``).
_NOT_DONE = {
    MORE_WANTED: (
        "The customer is not done: they want something else, and have not said what. Say no goodbye. Ask what "
        "else they would like."
    ),
    MOMENT: "The customer asks for a moment. They are not done. Say no goodbye: tell them, in a few words, that there is no hurry.",
    WRONG: "The customer says that something is wrong. Say no goodbye, and change nothing on the bill. Ask what is wrong.",
    OTHER: "The customer is not done yet. Say no goodbye. Answer what they say.",
}


def _serving_line(logic: ScenarioLogic, order: Order) -> str:
    """The character's own way of asking what else there is to be: the last line of the stage that the bill ends."""
    serving = next((stage for stage in logic.stages if order.bill_on in stage.advance_on and stage.lines), None)
    return serving.lines[-1] if serving is not None else ""


def _asks_first(stage: Stage, turn: int) -> str:
    """What to ask a customer who has ordered nothing: the question at the end of the stage's answer to "la cuenta" without an order."""
    last = [split_sentences(line)[-1].strip() for line in stage.unmet_lines if line.strip()]
    asks = [sentence for sentence in last if is_question(sentence)]
    return asks[turn % len(asks)] if asks else ""


def _called(order: Order, item_ids: Sequence[str], by_word: bool = True) -> List[str]:
    """The names of the items on the menu. ``by_word``: "café", where they are all that share the word."""
    shared = [family for family in families(order) if by_word and set(family.members) <= set(item_ids)]
    covered = {item_id for family in shared for item_id in family.members}
    apart = [order.item(item_id) for item_id in item_ids if item_id not in covered]
    return [*(family.item.label for family in shared), *(item.label for item in apart if item is not None)]


def _none_of_these(order: Order, item_ids: Sequence[str], text: str) -> List[str]:
    """The names of what the line ``text`` wants none of, with what the menu does not have: "No quiero cerveza."."""
    not_there = [item.label for item in (*absent_in(order, text), *kinds_in(order, text)) if item.id in item_ids]
    return [*_called(order, _all_of(order, item_ids)), *not_there]


def _apart(order: Order, why: str, item_ids: Sequence[str]) -> List[Tuple[str, ...]]:
    """``item_ids``, open for the reason ``why``, as they are asked about: together only where one of them is to be named."""
    groups = [family.members for family in families(order) if set(family.members) <= set(item_ids)]
    covered = {item_id for members in groups for item_id in members}
    rest = tuple(item_id for item_id in item_ids if item_id not in covered)
    if why in (WHICH, WHICH_OFF):
        return [*groups, *([rest] if rest else [])]
    return [*groups, *((item_id,) for item_id in rest)]


def _order_questions(
    order: Order, unclear: Sequence[Tuple[str, str]], turn: int, absent: Sequence[OrderItem] = (),
) -> Tuple[Tuple[str, Tuple[str, ...], str], ...]:
    """What the player's line leaves open: why, the items, and the scenario's own question about them.

    ``absent`` is what it asks for that the menu does not have: the reply says so.
    """
    out: List[Tuple[str, Tuple[str, ...], str]] = []
    line = order.question(NOT_ON_MENU, [item.label for item in absent], turn) if absent else ""
    if line:
        out.append((NOT_ON_MENU, tuple(item.id for item in absent), line))
    for why in _NOT_ADDED:
        for items in _apart(order, why, [item_id for item_id, reason in unclear if reason == why]):
            line = order.question(why, _called(order, items, why in (HOW_MANY, IN_PLACE)), turn + len(out))
            if line:
                out.append((why, items, line))
    return tuple(out)


def _owed_questions(logic: ScenarioLogic, ruling: Ruling, text: str) -> List[str]:
    """The questions the ruling calls for that the character's ``text`` does not ask in any words."""
    order = logic.order
    if order is None:
        return []
    return [
        line for why, items, line in ruling.questions
        if not (says_absent(order, text) if why == NOT_ON_MENU else asks_about(order, text, why, items))
    ]


def _order_lines(
    order: Order, tab: Mapping[str, int], ordered: Sequence[Tuple[str, int]], *, asked: bool, due: bool,
    again: bool = False, cancelled: Sequence[Tuple[str, int]] = (), kept: Sequence[str] = (),
    had: Optional[Mapping[str, int]] = None, checked: Sequence[str] = (),
    unclear: Sequence[Tuple[str, str]] = (), choosing: Optional[Tuple[str, int]] = None,
    named: Sequence[str] = (), quote: Optional[Quote] = None, absent: Sequence[OrderItem] = (), costs: Sequence[OrderItem] = (),
    idle: Sequence[str] = (), stays: str = "", besides: Sequence[str] = (), refused: Sequence[str] = (), greets: bool = False,
) -> List[str]:
    """What the ruling says about the bill: what is on it, and what it comes to.

    ``again``: the line only asks to hear the last line again, so there is no
    order in it to be mistaken about. ``kept``: items on the bill that the
    line names again, or says yes to, without ordering one more. ``had``:
    the bill before the line, and ``checked`` what on it the character's
    last line asked about. ``unclear``: what the line asks for that is not on
    the bill for it, and why. ``choosing``: a word that several items share,
    and which of them the customer wants is still to be said. ``named``: every
    item the line names, whatever it says of it. ``quote``: what the line asks
    the price of, which the menu has no figure for, and ``costs`` what it asks
    the price of that the menu has. ``absent``: what it asks for that is not on
    the menu. ``idle``: the names of what it speaks of and does not order.
    ``stays``: what a customer who has been given the bill still wants.
    ``refused``: the names of what the line wants none of, where the bill has none.
    ``besides``: what else is on the bill, where the line wants only some of it.
    ``greets``: the line only says hello, and nothing has been ordered yet.
    """
    before = had or {}
    taken_off = {item_id for item_id, _ in cancelled}
    lines: List[str] = []
    if cancelled:
        gone = ", ".join(
            f"{count} × {order.item(item_id).label}"  # type: ignore[union-attr]
            for item_id, count in cancelled
        )
        lines.append(
            f"The customer's line below takes off the bill: {gone}. They no longer want it. Say that it is off, by "
            "name, in a few words."
        )
    if ordered:
        said = ", ".join(
            f"{count} × {order.item(item_id).label}"  # type: ignore[union-attr]
            + (
                f" (on top of the {before[item_id]} already on the bill)"
                if before.get(item_id) and item_id not in taken_off else ""
            )
            for item_id, count in ordered
        )
        lines.append(f"The customer's line below orders: {said}. Confirm it by name, in a few words.")
    if kept:
        same = ", ".join(
            f"{tab.get(item_id, 0)} × {order.item(item_id).label}"  # type: ignore[union-attr]
            for item_id in kept if tab.get(item_id)
        )
        # Said over with nothing else in the line, and not as the answer
        # to a question about it: the customer may have meant one more.
        over = (
            not ordered and not cancelled and not unclear and not absent and not asked and not due
            and not any(item_id in checked for item_id in kept)
        )
        if same and over:
            lines.append(
                f"The customer's line below names what is already on the bill ({same}) and does "
                "not ask for one more: nothing is added. Say it is already on the order, and ask "
                "whether they want one more of it."
            )
        elif same:
            lines.append(
                f"The customer's line below is about what is already on the bill ({same}) and "
                "asks for no more of it: nothing is added."
            )
    doubled = _said_as_well(unclear, before)
    if doubled:
        lines.append(
            f"The customer's line below names {', '.join(_called(order, doubled))}, which is on the bill already. Nothing is added. Ask "
            "whether they want one more of it."
        )
    for reason, said in _NOT_ADDED.items():
        these = [item_id for item_id, why in unclear if why == reason and item_id not in doubled]
        labels = ", ".join(_called(order, these, by_word=reason not in (WHICH, WHICH_OFF)))
        if labels:
            lines.append(said.format(labels=labels))
    if stays and not (ordered or cancelled or unclear or absent or due):
        lines.append(_NOT_DONE[stays])
    if besides:
        lines.append(
            f"The customer's line below wants only that. Ask whether to take the rest off: {tab_text(order, {item: tab[item] for item in besides if tab.get(item)})}."
        )
    if absent:
        labels = ", ".join(item.label for item in absent)
        lines.append(
            f"The customer's line below asks for: {labels}. That is not on the menu, and there is none to be had. Say so first, in a "
            "few words. Take no order for it, and give no price. Then ask what else they would like."
        )
    waiting = next((family for family in families(order) if choosing and family.id == choosing[0]), None)
    if waiting is not None and not any(why == WHICH and item_id in waiting.members for item_id, why in unclear):
        labels = ", ".join(order.item(item_id).label for item_id in waiting.members)  # type: ignore[union-attr]
        lines.append(
            f"Before this line the customer asked for {waiting.item.label}, and has not said which: {labels}. "
            "Nothing is added for it. Answer the line, then ask again which of them they want."
        )
    total = format_amount(order.total(tab), order.unit)
    if tab:
        lines.append(f"On the customer's bill now: {tab_text(order, tab)}. It comes to {total}.")
        # Told only what is new, a model offers the coffee it was asked for
        # two lines ago: "Un cruasán. ¿Y para beber, un café con leche?"
        touched = {*(item_id for item_id, _ in (*ordered, *cancelled, *unclear)), *kept, *named}
        earlier = ", ".join(
            f"{tab[item_id]} × {order.item(item_id).label}"  # type: ignore[union-attr]
            for item_id in before if tab.get(item_id) and item_id not in touched
        )
        if earlier and not (again or asked or due or choosing):
            lines.append(f"Ordered earlier, and settled: {earlier}. Do not offer it or ask about it again.")
    elif cancelled:
        lines.append("Nothing is left on the customer's bill.")
    else:
        lines.append("Nothing is on the customer's bill yet.")
    if due:
        lead = "The customer asked for the bill." if asked else "The bill has changed."
        lines.append(
            f'{lead} Say what it comes to, written exactly "{total}". Never add it up yourself.'
        )
    elif asked:
        lines.append(
            "The customer asked for the bill, and nothing has been ordered: there is no total to give."
        )
    elif quote is not None or costs:
        pass
    elif refused and (ordered or cancelled):
        lines.append(f"They want none of this, and there is none on the bill: {', '.join(refused)}. Do not offer it.")
    elif refused and not again:
        lines.append(
            f"The line below changes nothing on the bill. It says that they want none of this, and there is none there: {', '.join(refused)}. "
            "Accept that in a few words, and do not offer it."
        )
    elif idle and not again:
        # Told only that nothing changes, a model pours the juice that was asked about.
        lines.append(
            f"The customer's line below speaks of: {', '.join(idle)}. It orders none: nothing is on its way. Answer the "
            "line, and ask whether they want one."
        )
    elif greets:
        # Told only that nothing is on the bill, a model asks "¿Qué más te pongo?".
        lines.append(
            "The line below only says hello, and orders nothing. Say hello back in a few words, and ask what they would like. It is "
            "their first order, so do not ask what else they want."
        )
    elif not ordered and not cancelled and not again and not kept and not unclear and not absent:
        lines.append(
            "The line below changes nothing on the bill. If it tries to order something or to "
            "take something off, that has not been taken: ask which item on the menu they mean, "
            "by name. If it does neither, just answer it."
        )
    if quote is not None:
        lines.append(_quoted(order, quote, bool(ordered)))
    elif costs:
        listed = "; ".join(f"{item.label}, {format_amount(item.price, order.unit)}" for item in costs)
        lines.append(
            f"The customer's line below asks for a price, and orders nothing: {listed}. Say it with these figures, and do "
            "not speak as if it were ordered."
        )
    also = [*(["that total"] if tab else []), *(["what they asked about comes to"] if quote is not None else [])]
    lines.append("The only prices you may say are the menu's" + (f", and {' and '.join(also)}." if also else "."))
    return lines


def _price_list(order: Order, items: Sequence[OrderItem]) -> str:
    """What each of ``items`` costs, in words of the menu's and no others: "Té: 1,60 €. Cruasán: 1,80 €."."""
    colon, stop = ("は", "です。") if any(CJK.search(item.label) for item in items) else (": ", ". ")
    said = "".join(f"{item.label[:1].upper()}{item.label[1:]}{colon}{format_amount(item.price, order.unit)}{stop}" for item in items)
    return said.strip()


def _quoted(order: Order, quote: Quote, orders: bool) -> str:
    """What the ruling says of the sum that the customer's line asks for."""
    rows = [f"{count} × {item.label}, {format_amount(price, order.unit)}" for item, count, price in quote.rows]
    if quote.added is not None:
        what = " and ".join(f"{count} × {item.label}" for item, count, _ in quote.rows)
        said = f"asks what the bill would come to with {what} added: {format_amount(quote.added, order.unit)}"
    elif quote.total is None:
        said = f"asks a price, and does not say of which: {'; '.join(rows)}"
    elif len(rows) == 1:
        item, count, price = quote.rows[0]
        said = f"asks what {count} × {item.label} come to: {format_amount(price, order.unit)}"
    else:
        said = f"asks what these come to: {'; '.join(rows)}; together {format_amount(quote.total, order.unit)}"
    return (
        f"The customer's line below {said}. Say it with these figures, and never work one out yourself. "
        + ("Asking" if not orders else "What they only ask about") + " puts nothing on the bill."
    )


def _need_said(logic: ScenarioLogic, stage: Stage, move_id: str) -> str:
    """A missing need as the end of a sentence, with how often it is asked for."""
    need = next((r for r in stage.needs if r.move == move_id), None)
    text = _did(logic, move_id)
    return text if need is None or need.at_least == 1 else f"{text}, on {need.at_least} turns"


_PENDING_INSTRUCTION = (
    "This is the last exchange of the conversation. Your closing words are already written and "
    "follow this reply: they say how it ends and what happens next. Here, answer the player's "
    "line in one or two sentences, in character, and stop there. Ask no question and raise "
    "nothing new. Do not say what you have decided or what happens next, even if the player "
    "asks: your closing words do."
)
#: What the character does with a line that only asks to hear it again.
_AGAIN_INSTRUCTION = (
    "The line below only asks you to say your last line again, or to slow down. It is not an "
    "answer to it. Say the same thing again in fewer and plainer words: the same point and the "
    "same question as before. Add nothing new and do not move on."
)
#: What the character does with a line that answers nothing yet.
_WAITS_INSTRUCTION = {
    # Not told that nothing has been said yet, a character says the player's part: "So you can't take on the weekend?"
    GREETS: (
        "The line below only says hello. They have said nothing else yet: they have answered nothing, asked for nothing "
        "and decided nothing. Your reply is two short sentences. The first says hello back in your own way, and answers "
        "\"how are you?\" if they ask it. The second is what you said last, once more, in fewer words{topic}: your "
        "question, or what you told them. Do not move on."
    ),
    THINKS: (
        "In the line below the player only takes a moment to think. It is no answer yet. Leave them the time in a "
        "few words, in character. Ask nothing new and do not move on."
    ),
    BREAKS_OFF: (
        "The line below breaks off in the middle of a sentence: the player has more to say. In a few words, in "
        "character, let them go on from there. Do not judge the answer yet, ask nothing new and do not move on."
    ),
    # Told to ask it again "in fewer words", a small model asked it in the same ones.
    ASKS_BACK: (
        "{asks} That does not answer your question yet. Your reply has two parts. First, answer what they ask, in "
        "one sentence, from what you know and within the rules you hold to.{figures} Then, in at most ten words, say "
        "that your own question{topic} is still open, without saying it over again."
    ),
}
#: What the character does with a question at the end of an answer. The question is repeated in both: a small model
#: that is only told of one goes past it.
_ASKED_TOO = (
    "Your reply has two parts. First, {asks} Answer that in one sentence, from what you know and within the rules "
    "you hold to.{figures} Second: "
)
#: Asked "What's the budget range?", a character with no figure to give makes one up.
_NO_FIGURES = " You have no figure to give them: if they ask for one, say that you do not."


def _late_verdict(logic: ScenarioLogic, state: LogicState, found: Sequence[str], unearned: Sequence[str]) -> bool:
    """Whether the player's last line could still change how the conversation ends.

    A move only the model can judge is known once the reply is written. Where
    one such move is still missing for a success, or is one short of ending
    the conversation in failure, the verdict waits for it: the reply closes
    nothing, and the scenario's own last line says how it ended. Only where
    the scenario has such a line for both endings.
    """
    if not (logic.closing_lines.get("success") and logic.closing_lines.get("failure")):
        return False

    def judged(move_id: str) -> bool:
        move = logic.move(move_id)
        return move is not None and move.by_model

    if any(judged(move_id) for move_id in unearned):
        return True
    granted = _granted(state)
    return any(
        judged(r.move) and r.move not in found and r.move not in granted
        and _count(state, r.move, found) == r.at_least - 1
        for r in logic.fail_on
    )


def _stage_lines(
    logic: ScenarioLogic, flow: _Flow, ends: Optional[str], *, replies: int = 0, unearned: str = "",
    failed: Optional[str] = None, pending: bool = False, heard_again: bool = False, waits: str = "",
    asked_too: bool = False, question: str = "",
) -> Tuple[str, ...]:
    """The ruling for a staged conversation, in the words the prompt carries.

    ``replies`` is how often the character has already replied in the stage
    it is in: from the second reply on, the stage's ``follow_up`` is what it
    does. ``unearned`` is what a verdict that went against the player was
    missing. ``failed`` is the move that ends the conversation here.
    ``heard_again``: the line only asks to hear the last line again, and
    saying it again is all the character does. ``waits``: it answers nothing
    yet, and why (``no_answer.py``). ``asked_too``: it ends on a question to
    the character, which is ``question`` where it can be repeated.
    """
    if failed is not None:
        # Nothing else is played: the line ended the conversation.
        times = next((r.at_least for r in logic.fail_on if r.move == failed), 1)
        again = "" if times == 1 else ", and not for the first time"
        return (
            f"In the line below, the player {_did(logic, failed)}{again}. That ends the conversation.",
            _closing(logic, ends),
        )
    if flow.index is None:
        return (_closing(logic, ends),) if ends else ()
    stage = logic.stages[flow.index]
    total = len(logic.stages)
    lines: List[str] = []
    # A stage that holds something back has its own way with what is asked for there.
    asked_too = asked_too and ANY_REPLY in stage.advance_on and not stage.withhold
    figures = _NO_FIGURES if logic.numbers is not None and not _sayable_facts(logic) else ""
    asked = _ASKED_TOO.format(
        figures=figures,
        asks=f'the player asks you: "{question}"' if question else "the line below ends on a question to you.",
    )
    by_move = flow.done_by is not None and flow.done_by != ANY_REPLY
    lead = f"In the line below, the player {_did(logic, flow.done_by or '')}. " if by_move else ""
    if flow.closes and pending:
        return (f"{lead}The last stage, {stage.label}, is complete.", _PENDING_INSTRUCTION)
    if flow.closes:
        lines.append(f"{lead}The last stage, {stage.label}, is complete.")
        lines.append(_closing(logic, ends))
        if unearned:
            lines.append(
                f"What was still missing at the end: {unearned}. Let that be your reason, "
                "in your own words."
            )
        return tuple(lines)
    again = stage.follow_up if replies >= 1 and stage.follow_up else stage.instruction
    if flow.done_by is not None:
        lines.append(
            f"{lead}The conversation moves on to stage {flow.index + 1} of {total}, {stage.label}."
        )
        lines.append((asked if asked_too and not by_move else "") + stage.instruction)
    else:
        lines.append(f"You are in stage {flow.index + 1} of {total}, {stage.label}.")
        if heard_again:
            lines.append(_AGAIN_INSTRUCTION)
        elif waits:
            lines.append(_WAITS_INSTRUCTION[waits].format(
                asks=f'The player only asks you: "{question}"' if question else "The line below only asks you something.",
                topic="" if not stage.wants_answer else (
                    f', about "{stage.label}"' if replies <= 1 or not stage.follow_up
                    else ", the one you asked in your last line"  # and not the stage's first one: that has its answer
                ) + ("," if waits == ASKS_BACK else ""),
                figures=figures,
            ))
        elif flow.asked is not None and flow.missing:
            if flow.asked != ANY_REPLY:
                still = "; ".join(_need_said(logic, stage, m) for m in flow.missing)
                lines.append(
                    f"In the line below, the player {_did(logic, flow.asked)}. It does not "
                    f"count yet. What had to come first, and has not: {still}."
                )
            lines.append(stage.unmet or again)
        else:
            lines.append((asked if asked_too else "") + again)
    if stage.withhold and not ends:
        words = ", ".join(f'"{first_wording(phrase)}"' for phrase in stage.withhold)
        lines.append(
            f"Not in this reply: {words}. They have only said hello, and you do not know yet what they want."
            if waits == GREETS else
            f"Not in this reply, whatever the player says: do not grant, offer or promise {words}. You may refuse it or ask about it."
        )
    if ends:
        lines.append(_closing(logic, ends))
    return tuple(lines)


def _all_of(order: Order, named: Sequence[str]) -> Tuple[str, ...]:
    """The items ``named``, with every one that a word like "café" may stand for in its place."""
    members = {family.id: family.members for family in families(order)}
    return tuple(dict.fromkeys(item for each in named for item in members.get(each, (each,))))


def _goes(neg: Negotiation) -> int:
    """Which way the character's own figure can go: -1 for somebody who sells, 1 for somebody who pays."""
    return -1 if neg.player_wants == "lower" else 1


def _beside_before(neg: Negotiation, state: LogicState, value: float) -> str:
    """What an offer of ``value`` is beside those before it: the first, a better one, the same again, or a step back."""
    best = state.best_offer
    anchor = state.anchor_offer if state.anchor_offer is not None else best
    if best is None or anchor is None:
        return WHY_FIRST_OFFER
    if neg.better_for_player(value, best):
        return WHY_BACKWARD
    if neg.better_for_player(anchor, value) and abs(value - anchor) >= neg.min_raise - 0.005:
        return WHY_BETTER_OFFER
    return WHY_REPEAT


def _idle(
    order: Order, read: BillRead, tab: Mapping[str, int], inquires: Sequence[Tuple[str, int]], absent: Sequence[OrderItem], text: str,
) -> Optional[Tuple[str, ...]]:
    """The names of what the player's line speaks of and does not order, where nothing can be on its way. See ``Ruling.idle``."""
    if read.ordered or read.cancelled or read.unclear or read.choosing or absent:
        return None
    spoken = _all_of(order, [*read.named, *(item for item, _ in inquires)])
    if spoken:
        return None if any(tab.get(item) for item in spoken) else tuple(_called(order, spoken))
    return None if tab or names_side_thing(text) else ()


def _left_at_hand(
    order: Order, tab: Mapping[str, int], ruling: Ruling, npc_text: str, before: Tuple[Tuple[str, int], ...], offers: Collection[str],
) -> Tuple[Tuple[str, int], ...]:
    """What the player asked about and may take by "ponme uno", now that the character has answered.

    Not once the answer names something else that is not on the bill, or says
    that there is none: "one" could then be anything. It may offer something
    besides, where the player has as good as ordered: "Son 5,40 €. ¿Quieres un
    zumo también?". ``before`` is what was within reach before the line, and
    ``offers`` what the answer offers.
    """
    known = ruling.inquires or (before if ruling.still_at_hand else ())
    left = tuple((item, count) for item, count in known if not tab.get(item))
    others = set(items_in(order, npc_text)).difference((item for item, _ in left), tab, offers if ruling.like_an_order else ()) if left else ()
    return () if others or says_none_left(npc_text) else left


def _taking_more(order: Order, state: LogicState, text: str) -> Tuple[LogicState, str, bool]:
    """``state`` and the player's line ``text``, for one that takes what the character put forward and asks for more with it.

    "El cruasán está muy rico." "Ponme ese, y un cortado." is read as "¿Te
    pongo un cruasán?" "Sí, y un cortado.". Of two things "los dos, y un
    cortado" takes both, and "ponme uno, y un cortado" leaves open which. The
    last value tells whether something that was put forward is taken at all.
    """
    asked = (state.offered, state.dropping, state.counting, state.choosing, *state.checked, *state.placing, *state.together, *state.between)
    ahead = () if any(asked) or state.at_hand else tuple(pair for pair in state.put_forward if not state.tab.get(pair[0]))
    several = state.between or state.together or tuple(item for item, _ in (state.at_hand or ahead))
    left = not_every(text) if len(several) > 1 else None
    if left is not None:
        return state, left, False  # "No quiero los dos, solo el cruasán."
    every = every_and(text)
    if every is not None and len(several) < 2:
        return state, every, False  # both of what?
    if every is not None and len(several) == 2 and not state.at_hand:
        return replace(state, together=several, between=(), put_forward=(), amounts=ahead or state.amounts), yes_and(order, every), False
    besides = every if every is not None else points_and(text)
    if besides is None and len(several) > 1 and not state.together:
        besides = one_and(text)
    if besides is None:
        return state, text, False
    if ahead:
        one = ahead[0][0] if len(ahead) == 1 else None
        state = replace(state, offered=one, between=several if one is None else (), put_forward=(), amounts=ahead)
    return state, yes_and(order, besides), True


def _at_hand(order: Order, state: LogicState, text: str, named: Collection[str]) -> Optional[BillRead]:
    """The player's line, read as said of what they had asked about, or None where it takes none of that.

    "¿Cuánto cuesta un cruasán?" "1,80 €." "Vale, ponme uno.": the reply
    offered nothing, and there is no doubt what one of them is. ``named`` is
    what the line names: "los cruasanes, por favor" is read as it stands.
    """
    items = [(item, count) for item, count in state.at_hand or state.put_forward if not state.tab.get(item)]
    asked = (
        state.offered, state.dropping, state.counting, state.choosing, *state.checked, *state.placing, *state.together,
        *state.between,
    )
    of_word = [item for item, _ in items for family in families(order) if item in family.members and set(named) == {family.id}]
    if len(of_word) == 1 and not any(asked):
        # "El café con leche son 1,80 €." "Vale, el café, por favor."
        read = read_bill(order, text, of_word[0], state.tab, amounts=items, sorts=state.sorts)
        return read if [item for item, _ in read.ordered] == of_word else None
    if any(item in named for item, _ in items) or speaks_of_another(order, text, [item for item, _ in items]):
        return None
    of_its_own = not state.at_hand  # named by the character, and not asked about: "sí, por favor" takes none of that
    if of_its_own and items and all(says_of_another_gender(order, text, item) for item, _ in items):
        return None
    left = beyond_a_nod(order, text, state.at_hand_asked or of_its_own) if items and not any(asked) else ""
    if not left:
        return None
    one = items[0][0] if len(items) == 1 else None
    several = tuple(item for item, _ in items) if one is None else ()
    read = read_bill(
        # "El cruasán y la magdalena están muy ricos." "Ponme eso.": which? "Los dos.": both.
        order, left, one, state.tab, together=() if of_its_own else several, between=several if of_its_own else (),
        amounts=items, sorts=state.sorts,
    )
    if of_its_own and any(state.tab.get(item) for item in state.about) and any(count > 1 for _, count in read.ordered):
        return None  # "Un cruasán. El café cuesta 1,40 €." "Dos, por favor.": two of which?
    taken = {item for item, _ in (*read.ordered, *read.unclear)}
    return read if taken.intersection(item for item, _ in items) else None


def _so_many_now(order: Order, state: LogicState, text: str) -> Optional[BillRead]:
    """The player's line, read as how many there are to be of what they have just ordered, or None.

    "Un cruasán, por favor." "¡Un cruasán! ¿Algo más?" "Dos, por favor.": two
    in all. A number that would take some off again says too little for that.
    "Mejor uno" and "quita uno" say enough, whatever else is on the bill.
    """
    now = state.tab.get(state.latest) if state.latest is not None else None
    if state.latest is None or not now:
        return None
    if says_so_many(order, text):
        read = read_bill(order, text, None, state.tab, counting=state.latest, sorts=state.sorts)
        if [item for item, _ in read.ordered] == [state.latest] and not (read.cancelled or read.unclear):
            return read
    read = read_bill(order, text, None, {state.latest: now}, sorts=state.sorts)
    fewer = [item for item, count in read.cancelled if count is not None and count < now]
    return read if fewer == [state.latest] and len(read.cancelled) == 1 and not (read.ordered or read.unclear or read.named) else None


def _wonders(order: Order, text: str) -> bool:
    """Whether the player's ``text`` asks something that names nothing to order: "¿y para comer?"."""
    return any(
        is_question(sentence) and not asks_a_price(sentence) and not items_in(order, sentence) and not absent_in(order, sentence)
        for sentence in split_sentences(straighten(text))
    )


def _answer_makes(
    logic: ScenarioLogic, state: LogicState, moves: Sequence[str], tab: Mapping[str, int], no: bool = False,
) -> Tuple[str, ...]:
    """Those of ``moves`` that a yes to the character's last line makes, or a ``no``. ``tab``: the bill.

    The bill, once given, is not asked for by one. Nor is it by a no where
    nothing has been ordered: "¿Algo más?" "No, gracias."
    """
    order = logic.order
    spent = order is not None and (state.billed or no and not tab)
    return tuple(move for move in moves if not (spent and order is not None and move == order.bill_on))


def _named_items(order: Order, read: BillRead) -> List[str]:
    """What the line names of the menu, but for words that several items share."""
    return [item for item in read.named if order.item(item) is not None]


def _asks_the_total(order: Order, state: LogicState, read: BillRead, absent: Sequence[OrderItem], text: str) -> bool:
    """Whether a "how much?" that names nothing asks what the bill comes to: "¿Cuánto cuesta?", "いくらですか。".

    It asks the price of what the talk is of where that is not on the bill:
    "¿Te pongo un zumo?" "¿Cuánto cuesta?"
    """
    if order.bill_on is None or absent or read.unclear:
        return False
    orders_all = bool(read.ordered) and {item for item, _ in read.ordered}.issuperset(_named_items(order, read))
    if not asks_how_much(order, text, last=orders_all):
        return False
    there = {item for item in state.tab if state.tab[item]} | {item for item, _ in read.ordered}
    there -= {item for item, count in read.cancelled if count is None}
    of = read.named or tuple(item for item, _ in state.at_hand) or state.about
    return bool(there) and there.issuperset(item for item in of if order.item(item) is not None)


def _wanted(held: Sequence[str], player_text: str) -> str:
    """Which of the things still ``held`` back the player's line names."""
    return next((phrase for phrase in held if phrase_hit(player_text, (phrase,))), "")


def begin_turn(logic: ScenarioLogic, state: LogicState, player_text: str, turn: int) -> Ruling:
    """Read the player's line and rule on it. Changes nothing."""
    player_text = unstuck(single_spaced(straighten(player_text)))
    pointed = False
    if logic.order is not None:
        near = [item for item in state.about if not state.tab.get(item)]
        player_text = in_full(
            logic.order, without_false_starts(logic.order, player_text), near, state.offered or "",
            [item for item in state.not_there if not state.tab.get(item.lstrip(ABSENT).split(" ")[0])],
        )
        state, player_text, pointed = _taking_more(logic.order, state, player_text)  # "Ponme esa, y un cortado."
    else:
        player_text = as_america_spells(spelled_out(player_text))  # "ill give u 14", "with new tyres"
    if logic.negotiation is not None:
        player_text = sooner_than(player_text)
    # The line is read with the bill in hand, and with what the character's
    # last line offered and asked about it. ``there``: what is read as if it
    # stood on the bill, so that "¿te lo pongo?" offers no more of it.
    def read_with(tab: Mapping[str, int], there: Collection[str] = ()) -> Tuple[BillRead, Tuple[OrderItem, ...]]:
        def by(menu: Order) -> BillRead:
            return read_bill(
                menu, player_text, state.offered if state.offered not in there else None, tab,
                (*state.checked, *(item for item in (state.offered, *state.together) if item is not None and item in there)),
                state.dropping, state.counting, state.choosing, state.placing, [item for item in state.together if item not in there],
                [item for item in state.between if item not in there], state.amounts, state.how, state.aside, state.sorts, state.asks_for,
            )
        assert logic.order is not None
        return told_apart(logic.order, player_text, by(logic.order), by, state.about)

    read: Optional[BillRead] = None
    absent: Tuple[OrderItem, ...] = ()
    if logic.order is not None:
        read, absent = read_with(state.tab)
        if state.tried and not absent:
            read = thinks_again(player_text, read, state.tried, state.tab, state.at_hand_asked)
        if state.between and not read.unclear and not {*state.between}.intersection(read.named) and pointed:
            # "¿Un cruasán o una magdalena?", "ponme ese, y un cortado": the cortado, and which of the two?
            read = replace(read, unclear=tuple((item, "which") for item in state.between))
    own = (logic.negotiation.opening, *state.spoken) if logic.negotiation is not None else ()
    cited = cited_prices(
        logic.negotiation, player_text, state.position, own, _shared_facts(logic),
    ) if logic.negotiation is not None and state.position is not None else []

    def moves_in(offers: Sequence[Optional[str]], tab: Mapping[str, int]) -> Tuple[str, ...]:
        return tuple(find_moves(
            logic, player_text, read, next((item for item in offers if item), None), state.tab,
            own=own, yes_makes=_answer_makes(logic, state, state.yes_makes, tab),
            no_makes=_answer_makes(logic, state, state.no_makes, tab, no=True), cited=cited,
        ))

    offers: Tuple[Optional[str], ...] = (state.offered, *state.together, *state.between)
    pays = False
    taken_up: Optional[BillRead] = None
    if logic.order is not None and read is not None and state.at_hand:
        pays = not asks_a_price(player_text) and (pays_up(player_text) or logic.order.bill_on in moves_in(offers, state.tab))
        taken_up = as_if_ordered(
            logic.order, player_text, [(item, count) for item, count in state.at_hand if not state.tab.get(item)], state.tab,
            lambda tab: read_with(tab, dict(state.at_hand))[0], read, ordered=state.at_hand_ordered,
            goes_on=state.at_hand_goes_on or any(item not in dict(state.at_hand) for item in offers if item), pays=pays,
            pointed=pointed,
        )
        pays = pays and taken_up is not None
    if logic.order is not None and read is not None and (state.at_hand or state.put_forward):
        taken_up = taken_up or _at_hand(logic.order, state, player_text, read.named)
        if taken_up is not None:
            read, offers = taken_up, tuple(item for item, _ in state.at_hand or state.put_forward)
    if logic.order is not None and read is not None and not (read.ordered or read.cancelled or read.unclear or read.named or absent):
        read = _so_many_now(logic.order, state, player_text) or read
    found = moves_in(offers, dict(read.ordered) if read is not None and read.ordered else state.tab)
    if pays and logic.order is not None and logic.order.bill_on not in found:
        found = tuple(move.id for move in logic.moves if move.id in found or move.id == logic.order.bill_on)  # "Aquí tienes."
    if logic.order is not None and read is not None and logic.order.bill_on not in found and (
        _asks_the_total(logic.order, state, read, absent, player_text)
    ):
        found = tuple(move.id for move in logic.moves if move.id in found or move.id == logic.order.bill_on)
    if logic.order is not None and read is not None and any(state.tab.values()) and not state.billed and not (
        read.ordered or read.cancelled or read.unclear or absent
    ) and takes_leave(player_text):
        # "Gracias, hasta luego.": nobody leaves the counter without being told what it comes to.
        found = tuple(move.id for move in logic.moves if move.id in found or move.id == logic.order.bill_on)
    guard = logic.guard
    heard_now: List[float] = []
    if guard is not None:
        heard_now = [a.value for a in price_figures(player_text, guard, scale_small=True)]
        if logic.numbers is not None and guard.strict_money:
            heard_now.extend(plain_sums(player_text, guard))
    facts = _sayable_facts(logic)
    failed = _failing(logic, state, found)

    neg = logic.negotiation
    if neg is None or state.position is None:
        # A line that only asks to hear the last line again is not a reply.
        heard_again = (
            failed is None and bool(logic.stages) and not state.stages_done
            and asks_again(player_text)
        )
        # Nor is one that answers nothing yet: "Hello!", "um, let me think", "we had two teams, and". Not where the
        # character has yet to play the stage: "Hm." is as good a cue for that as any.
        waits = (
            no_answer_yet(
                player_text, opening=state.stage == 0 and state.stage_replies <= 1,
                wants_answer=logic.stages[state.stage].wants_answer,
            )
            if failed is None and logic.order is None and logic.stages and not state.stages_done and not heard_again
            and state.stage_replies >= 1 else ""
        )
        if waits == ASKS_BACK and state.rows and state.rows[-1].get("waits") == ASKS_BACK and not asks_what_is_meant(player_text):
            # Answered once, and told that the question is still open. Who then asks something else has moved on.
            waits = ""
        flow = _stage_flow(logic, state, found, again=heard_again or bool(waits))
        # What a customer who has been given the bill goes on with: "gracias, pero quiero algo más".
        stays = unfinished(logic.order, player_text) if logic.order is not None and state.billed and not says_goodbye(player_text) else ""
        if (
            flow.closes and logic.order is not None and read is not None
            and _still_served(logic.order, state, read, flow.done_by, found, player_text, absent, stays)
        ):
            flow = _Flow(index=state.stage)
        # Unless it did something after all: a move in it moved the stage on,
        # or asked for what the stage holds back until it is earned.
        heard_again = heard_again and flow.done_by is None and flow.asked is None
        waits = waits if flow.done_by is None and flow.asked is None else ""
        if failed is not None and flow.index is not None:
            # A line that ends the conversation moves it nowhere.
            flow = _Flow(index=state.stage)
        ends = "failure" if failed is not None else (flow.ends if flow.closes else None)
        unearned: Tuple[str, ...] = ()
        if failed is None and flow.closes and ends == "success":
            # The verdict. The last stage ends the conversation; it is a
            # success only if what the scenario requires was done on the way.
            unearned = tuple(
                r.move for r in logic.success_requires if _count(state, r.move, found) < r.at_least
            )
            if unearned:
                ends = "failure"
        pending = (
            failed is None and flow.closes and flow.ends == "success"
            and _late_verdict(logic, state, found, unearned)
        )
        if pending:
            # Decided once the reply is written (``finish_turn``).
            ends, unearned = None, ()
        stage = logic.stages[flow.index] if flow.index is not None else None
        playing = stage is not None and not flow.closes and ends is None
        # The bill: what the line orders, and the total where the reply owes it.
        order = logic.order
        ordered: Tuple[Tuple[str, int], ...] = ()
        cancelled: Tuple[Tuple[str, int], ...] = ()
        kept: Tuple[str, ...] = ()
        bill: Optional[float] = None
        order_lines: List[str] = []
        prices: List[float] = []
        on_bill: Optional[Tuple[Tuple[str, int], ...]] = None
        quote: Optional[Quote] = None
        costs: Tuple[OrderItem, ...] = ()
        inquires: Tuple[Tuple[str, int], ...] = ()
        idle: Optional[Tuple[str, ...]] = None
        still = False
        if order is not None and read is not None:
            ordered, kept = read.ordered, read.kept
            tab = dict(state.tab)
            # What comes off first, and never more than the bill has: an item
            # that was not ordered has nothing to cancel.
            gone: List[Tuple[str, int]] = []
            for item_id, count in read.cancelled:
                have = tab.get(item_id, 0)
                taken = have if count is None else min(count, have)
                if taken > 0:
                    gone.append((item_id, taken))
                    if have > taken:
                        tab[item_id] = have - taken
                    else:
                        del tab[item_id]
            cancelled = tuple(gone)
            for item_id, count in ordered:
                tab[item_id] = tab.get(item_id, 0) + count
            asked_bill = order.bill_on is not None and order.bill_on in found
            if state.billed and (stays and not waits_for_answer(player_text) or knows_total(player_text)):
                asked_bill = False  # "Con tarjeta... espera, quiero otra cosa.", "カードで。": it has been told already
            due = (
                bool(tab) and ends is None and not pending
                and (asked_bill or (state.billed and bool(ordered or cancelled)))
            )
            total = order.total(tab)
            bill = total if due else None
            prices = [item.price for item in order.items]
            prices += [item.price * tab[item.id] for item in order.items if tab.get(item.id)]
            if tab:
                prices.append(total)
            on_bill = tuple(tab.items())
            # "¿Cuánto cuestan dos?" is said of what was asked about, if anything was.
            before = tuple(item for item, _ in state.at_hand) or state.about
            inquires = asked_about(order, player_text, before, bool(state.at_hand))
            if not inquires and not (read.named or ordered or cancelled or is_no(player_text)):
                still = bool(state.at_hand)
                if heard_again or any(is_question(sentence) for sentence in split_sentences(player_text)) or not (
                    asked_bill or leaves_it(player_text) or beyond_a_nod(order, player_text, False)
                ):
                    inquires = state.at_hand  # "¿Está relleno?", "Vale, gracias.": the talk is still of it
            quote = read_quote(order, player_text, before, tab, bool(state.at_hand), [item for item, _ in ordered])
            if quote is not None and all((item.id, count) in ordered for item, count, _ in quote.rows):
                quote = None  # "Dos cruasanes, ¿cuánto es?": ordered, and on the bill
            if quote is not None:
                prices += quote.figures
            elif not (asked_bill or ordered or absent):
                costs = priced(order, player_text, before, tab)
            idle = _idle(order, read, tab, inquires, absent, player_text)
            if ends is None:
                order_lines = _order_lines(
                    order, tab, ordered, asked=asked_bill, due=due, again=heard_again,
                    cancelled=cancelled, kept=kept, had=state.tab, checked=state.checked,
                    unclear=read.unclear, choosing=read.choosing, named=read.named, quote=quote, absent=absent, costs=costs,
                    idle=idle or (), stays=stays, besides=read.besides,
                    refused=_none_of_these(order, read.refused, player_text),
                    greets=state.stage == 0 and state.stage_replies <= 1 and no_answer_yet(player_text, opening=True) == GREETS,
                )
            if ordered or cancelled or read.unclear or absent or due:
                stays = ""  # what else it wants has been said
        questions: Tuple[Tuple[str, Tuple[str, ...], str], ...] = ()
        if order is not None and read is not None and ends is None and not pending and not flow.closes:
            questions = _order_questions(order, read.unclear, turn, absent)
        own = bill_line = ""
        if bill is not None and order is not None and order.bill_lines:
            # The scenario's own way of giving the bill.
            own = bill_line = order.bill_lines[turn % len(order.bill_lines)].replace(
                "{total}", format_amount(bill, order.unit)
            )
        elif questions:
            pass  # the question is the whole of the line
        elif quote is not None and quote.answer is not None and order is not None and order.price_lines and stage is not None and playing:
            own = order.price_lines[turn % len(order.price_lines)].replace("{total}", format_amount(quote.answer, order.unit))
        elif (costs or idle and inquires and not flow.done_by) and order is not None and stage is not None and playing:
            # "¿Tienes zumo?": there is some, and what it costs says so.
            own = _price_list(order, costs or [item for item in order.items if item.id in dict(inquires)])
        elif playing and stage is not None and flow.missing and stage.unmet_lines:
            # The scenario's own answer to an ask that has not been earned.
            asked_before = (
                state.count(flow.asked) if flow.asked not in (None, ANY_REPLY) else state.stage_replies
            )
            own = stage.unmet_lines[asked_before % len(stage.unmet_lines)]
        elif playing and stays in (MORE_WANTED, MOMENT) and order is not None and _serving_line(logic, order):
            own = _serving_line(logic, order)  # "Perfecto. ¿Qué más te pongo?"
        elif playing and stays == WRONG and order is not None and order.bill_lines and state.tab:
            own = order.bill_lines[turn % len(order.bill_lines)].replace("{total}", format_amount(order.total(state.tab), order.unit))
        elif playing and order is not None and stage is not None and not tab and _asks_first(stage, turn):
            own = _asks_first(stage, turn)  # "¿Qué te pongo?": with nothing ordered, there is no "¿Algo más?"
        elif playing and stage is not None and stage.lines:
            # A different wording each time the stage's own line is needed.
            said = 0 if flow.done_by is not None else state.stage_replies
            own = stage.lines[said % len(stage.lines)]
        elif ends and logic.closing_lines.get(ends):
            # The scenario's own last line for this ending.
            closing = logic.closing_lines[ends]
            own = closing[turn % len(closing)]
        elif pending:
            # The scenario's last line follows whatever this reply says, and
            # which one is not known yet: it has no stand-in.
            own = ""
        elif guard is not None:
            variants = (logic.numbers.fallback if logic.numbers else ()) or _DEFAULT_NUMBERS_FALLBACK
            own = variants[turn % len(variants)]
        if questions:
            own = " ".join(line for line in (own, *(line for *_, line in questions)) if line)
        talk: Tuple[str, ...] = ()
        if order is not None and read is not None:
            asks_price = quote is not None or asks_a_price(player_text)
            talk = _all_of(order, read.named) + (state.about if asks_price else ())
        return Ruling(
            turn=turn, kind=NONE, moves=found,
            allowed=_dedupe([*facts, *state.heard, *heard_now, *prices]),
            said=_dedupe([*state.heard, *heard_now]),
            talk=talk,
            inquires=inquires,
            still_at_hand=still,
            like_an_order=order is not None and not absent and (
                like_an_order(order, player_text) or still and state.at_hand_ordered and not leaves_it(player_text)
            ),
            tries=bool(ordered) and asks_a_price(player_text),
            quote=quote,
            priced=tuple(item.id for item in costs),
            fallback=own,
            ordered=ordered,
            cancelled=cancelled,
            kept=kept,
            mentioned=read.named if read is not None else (),
            taken_back=read.taken_back if read is not None else (),
            unclear=read.unclear if read is not None else (),
            absent=absent, kinds=tuple(item.id for item in kinds_in(order, player_text)) if order is not None else (),
            within=only_said_of(order, player_text, state.about) if order is not None else (),
            idle=idle,
            pointed=order is not None and bool(ordered or absent or costs) and not _wonders(order, player_text),
            wonders=order is not None and not (ordered or cancelled) and _wonders(order, player_text),
            so_many=order is not None and says_so_many(order, player_text),
            stays=stays if playing else "",
            choosing=read.choosing if read is not None else None,
            placing=read.placing if read is not None else (),
            sorts=read.sorts if read is not None else (),
            questions=questions,
            on_bill=on_bill,
            bill=bill,
            bill_line=bill_line,
            pending=pending,
            lines=(
                *_stage_lines(
                    logic, flow, ends,
                    replies=0 if flow.done_by is not None else state.stage_replies,
                    unearned=_unearned_text(logic, state, found, unearned),
                    failed=failed, pending=pending, heard_again=heard_again, waits=waits,
                    asked_too=order is None and asks_them(player_text), question=question_said(player_text),
                ),
                *(order_lines if not pending else ()),
                *(
                    f"In figures, {said} is what they say below."
                    for said in (" and ".join(sums_in_words(player_text, guard)) if guard is not None and order is None else "",) if said
                ),
            ),
            stage=flow.index,
            stage_done_by=flow.done_by,
            closes=flow.closes,
            ends=ends,
            asked=flow.asked if flow.missing else None,
            missing=flow.missing,
            withheld=stage.withhold if playing and stage is not None else (),
            never=stage.never_says if playing and stage is not None else (),
            wanted=_wanted(stage.withhold, player_text) if playing and stage is not None else "",
            unearned=unearned,
            again=heard_again,
            waits=waits,
        )
    position = state.position
    if state.agreed is not None:
        # The deal is done; nothing said after it reopens it.
        return Ruling(
            turn=turn, kind=NONE, moves=found, position_before=position,
            allowed=_dedupe([state.agreed, position, *state.spoken, *facts, *state.heard, *heard_now]),
        )

    conditional = neg.final is not None and neg.final.conditional
    # The figure that stands without the terms of a last offer already made.
    plain: Optional[float] = None
    if state.final_offered and conditional:
        plain = state.plain_position

    # The character has come to the player's own figure: all that is left is
    # the handshake.
    met = plain is None and state.last_offer is not None and same(state.last_offer, position)
    # The last offer's own figure, once that offer is the next one, is said
    # with what it adds: "13,900 with the tires" asks for nothing more.
    final_next = neg.final is not None and state.steps >= len(neg.ladder) and any(
        same(value, neg.final.value) for value in heard_now
    )
    comes_with = _comes_with(logic, state.final_offered or final_next)
    offer = read_offer(
        neg, player_text, position, state.last_offer,
        also=position if met else plain, known=_shared_facts(logic), comes_with=comes_with,
    )
    # A figure the line only names is no offer. Nothing is ruled on it, and no
    # yes is read into a line that leaves that open: the character asks.
    named: Optional[float] = None
    named_text = ""
    named_total: Optional[float] = None
    # Whether the line hangs something on the figure it names, or on its yes.
    attached = False
    last_row: Dict[str, Any] = state.rows[-1] if state.rows else {}
    if offer is not None and offer.how == "total" and isinstance(last_row.get("asked_offer"), (int, float)) and same(
        offer.value, float(last_row["asked_offer"])
    ):
        # "Right, 6,300 in all", to "so that's 1,500 for the new pages?".
        offer = replace(offer, clear=True)
    # The character's own figure, said as what it comes to with what was agreed
    # before: "so 6,800 in all, deal", with 2,000 on the table.
    in_all = neg.on_top_of is not None and any(same(value - neg.on_top_of, position) for value in heard_now)
    restated = in_all and offer is not None and offer.how == "total" and same(offer.value, position)
    if restated:
        offer = None
    if offer is not None and not offer.clear:
        if offer.how == "total" and neg.on_top_of is not None:
            named_total = offer.value + neg.on_top_of
        named, named_text, offer = offer.value, _offered(neg, offer), None
    # "I'll take the car at that price" is "I'll take it at that price", and
    # "Deal, 15,000." is "Deal.", with 15,000 on the table and no other.
    line = call_it(player_text, neg.subject)
    if guard is not None and plain is None:
        whole_line = line
        line = yes_without_figure(line, guard, position, _stands_with(logic, state.final_offered))
        if line != whole_line and player_accepts(line, comes_with):
            if offer is not None and same(offer.value, position):
                offer = None
            if named is not None and same(named, position):
                named, named_text = None, ""
    # Words that name the deal ("Deal.", "I'll take it"), and a yes that is
    # nothing but a yes ("Sure.", "That works for me").
    nothing_yet = neg.nothing_yet(position)
    explicit = player_accepts(line, comes_with, nothing=nothing_yet)
    # "Nothing else." is a yes to "with nothing else attached?", and to no other question.
    yes = says_yes(line) or (bool(last_row.get("attached")) and nothing_else(player_text))
    # The figure the character asked about in its last reply: a yes to that
    # question makes it the offer. Never a yes to the figure on the table.
    asked = last_row.get("asked_offer")
    if (
        offer is None and named is None and isinstance(asked, (int, float))
        and (confirms(line) or explicit or yes) and not names_your_price(line)
    ):
        offer = Offer(value=float(asked), text=_fmt(neg, float(asked)), how="confirmed")
    elif (
        # "Yes, and that's my final offer.", "Yep, 14,200.": more than a yes, and an offer that closes nothing.
        offer is None and guard is not None and isinstance(asked, (int, float)) and neg.better_for_player(float(asked), position)
        and (named is None or same(named, float(asked))) and not names_your_price(line) and offers_that(line, guard, float(asked), comes_with)
    ):
        offer = Offer(value=float(asked), text=_fmt(neg, float(asked)), how="confirmed")
        named, named_text, named_total, attached = None, "", None, False
    elif (
        offer is not None and isinstance(asked, (int, float)) and same(offer.value, float(asked))
        and not offer.firm and not offer.qualified and not offer.attached
    ):
        # The figure the character asked about, said again in answer to the
        # question: that is the offer, whatever words it comes back in.
        offer = replace(offer, firm=True)
    # The figure of its own the character last asked the player to take,
    # while it still stands: a yes to that question is the deal.
    asked_deal: Optional[float] = None
    pending_deal = last_row.get("asked_deal")
    if isinstance(pending_deal, (int, float)) and not isinstance(pending_deal, bool) and (
        same(pending_deal, position) or (plain is not None and same(pending_deal, plain))
    ):
        asked_deal = float(pending_deal)
    # No yes is read from a line that names a figure better for the player
    # than the one it would take: "You said 14,600. Deal." is a deal at what?
    other_figure = any(
        neg.better_for_player(value, position) and not (plain is not None and same(value, plain))
        and not (in_all and neg.on_top_of is not None and same(value - neg.on_top_of, position))
        for value in heard_now
    )
    wordless = offer is None and named is None and not other_figure
    # "Yes. When can I pick it up?", "Yes, at 15,000.": to the character's own question about the deal, a yes.
    answered: Optional[str] = None
    if (
        asked_deal is not None and guard is not None and not other_figure and not (yes or explicit)
        and (offer is None or same(offer.value, asked_deal)) and (named is None or same(named, asked_deal))
    ):
        answered = answers_yes(line, guard, asked_deal, comes_with)
        if answered == "taken":
            yes, wordless, offer, named, named_text = True, True, None, None, ""
    if wordless and not (yes or explicit) and HESITATES.search(line) and player_accepts(HESITATES.sub("", line), comes_with, nothing=nothing_yet):
        # "Hmm, deal.": the character asks.
        answered = "open"
    # "13,900.", to a character that stands at it: a yes, or only the figure
    # said over. It is one once the character has asked.
    says_it_back = (
        wordless and plain is None and guard is not None
        and only_names(player_text, guard, position, _stands_with(logic, state.final_offered))
    )
    # Words that name the deal take it wherever they are said. A plain yes
    # takes it only in answer to the character's own question, or once the
    # character stands at the figure the player asked for. A missed yes
    # costs the player one more line; a yes heard where none was said ends
    # the conversation.
    in_words = wordless and not in_all and (explicit or ((yes or says_it_back) and (met or asked_deal is not None)))
    # Any other yes is a yes to something, and not plainly to the figure:
    # the character asks. (On the first line a yes answers the greeting,
    # unless the greeting asked for the thing at no charge.)
    unsure_yes = (
        wordless and (yes or says_it_back or restated or (in_all and explicit)) and not in_words
        and (bool(state.rows) or neg.nothing_yet(position))
    )
    if wordless and not in_words and not unsure_yes and (answered == "more" or accepts_with_more(line, comes_with)):
        # "Deal, if you throw in the mats": a yes to the figure, and to more
        # than the figure. The character asks whether it stands alone.
        unsure_yes = attached = True
    elif wordless and not in_words and not unsure_yes and (
        answered == "open" or accepts_talking_price(line, comes_with, nothing=nothing_yet)
    ):
        # "I'll take the car. How much do you want for it?": keen, and to no
        # figure. Or a yes to the deal that went on to something else.
        unsure_yes = True
    elif wordless and not in_words and not unsure_yes and "?" in line and any(
        same(value, position) for value in heard_now
    ) and player_accepts(line.replace("?", "."), comes_with):
        # "Deal, 15,000?": the player asks, and so does the character.
        unsure_yes = True
    if (
        conditional and plain is None and guard is not None and state.rows and not in_words and not other_figure
        and named is None and (offer is None or same(offer.value, position))
    ):
        # One offer stands, and what a last one comes with has no figure yet.
        # The line may take it by what it is called: "I'll take the twelve
        # months at that". Taken on those terms ("Deal, for eighteen months"),
        # it is not the offer that was made, and the character asks.
        ours, held = _plain_ways(neg), _terms_words(logic)
        how = (
            takes_standing(line, guard, figure=position, phrases=ours, other_phrases=held, only_offer=True)
            if phrase_hit(line, ours) else None
        )
        if how == "taken" or (how == "named" and asked_deal is not None):
            in_words, unsure_yes, attached, offer = True, False, False, None
        elif how == "named" or (
            phrase_hit(line, held) and takes_standing(line, guard, figure=position, phrases=held, other_phrases=ours) is not None
        ):
            unsure_yes, attached, offer = True, False, None

    next_step: Optional[float] = neg.ladder[state.steps] if state.steps < len(neg.ladder) else None
    final_ready = next_step is None and neg.final is not None and not state.final_offered
    # The terms a last offer comes with, put forward by the player: in this
    # line, or at any time before it. Once offered they stay offered.
    term_moves: Tuple[str, ...] = (
        tuple(m for m in neg.final.on if m != OFFER) if neg.final is not None and conditional else ()
    )
    terms_now = any(m in found for m in term_moves)
    terms_ever = terms_now or any(state.count(m) > 0 for m in term_moves)
    # What the character takes: any figure at least as good for it as the
    # next thing it would have put on the table anyway.
    if next_step is not None:
        threshold = next_step
    elif final_ready and neg.final is not None and (not conditional or terms_now):
        # A last offer that comes with terms is a figure the character takes
        # only from a line that puts the terms forward with it.
        threshold = neg.final.value
    else:
        threshold = position

    # The last offer's terms, turned down in this line: the words for them
    # are there, and the move is not ("I don't want 18 months").
    terms_refused = not terms_now and (
        any(
            (term := logic.move(m)) is not None and bool(term.phrases)
            and phrase_refused(player_text, term.phrases)
            for m in term_moves
        )
        or phrase_refused(player_text, _terms_words(logic))
    )

    # "I'll stay on the twelve-month lease, then": the last offer hangs on terms the line turns down or
    # passes over. It is not made now, and what stands is all there is left to say yes to.
    without_terms = (
        final_ready and conditional and plain is None and not terms_now and offer is None and named is None
        and (terms_refused or (phrase_hit(player_text, _plain_ways(neg)) and not phrase_refused(player_text, _plain_ways(neg))))
    )
    if without_terms and terms_ever and wordless and not in_words and "?" not in line and not any(move not in state.spent for move in found):
        unsure_yes = True

    # Two offers stand, and the line may take one by what it is called: its
    # figure, the words for its terms, or both ("1,540 on 18 months works
    # for me", "the twelve-month one"). Never both offers at once.
    picked: Optional[float] = None
    picked_how = ""
    if plain is not None and neg.final is not None and guard is not None:
        terms_words = _terms_words(logic)
        picks_final = takes_standing(
            player_text, guard, figure=position, phrases=terms_words,
            other_figure=plain, other_phrases=_plain_ways(neg),
        )
        picks_plain = takes_standing(
            player_text, guard, figure=plain, phrases=_plain_ways(neg),
            other_figure=position, other_phrases=terms_words,
        )
        if picks_final is not None and picks_plain is None:
            picked, picked_how = position, picks_final
        elif picks_plain is not None and picks_final is None:
            picked, picked_how = plain, picks_plain
        elif picks_final is None and not terms_refused:
            # "Okay, deal, 1,540, I'll sign today": a yes, and the figure it is to.
            for value, words in ((position, _stands_with(logic, True)), (plain, _stands_with(logic, False))):
                said = yes_without_figure(line, guard, value, words)
                if said != line and player_accepts(said, words):
                    picked, picked_how = value, "taken"

    kind = HOLD
    why = WHY_NOTHING
    figure: Optional[float] = None
    earned_by: Optional[str] = None
    offer_is_new = False
    with_terms = False
    # The figure of its own the character is to ask the player to take.
    asks_deal: Optional[float] = None
    asks_deal_after = ""
    answers_deal = False

    # What a figure plainly offered would do: close the deal at the figure
    # that stood before the last offer, or at the player's own.
    takes_plain = offer is not None and plain is not None and same(offer.value, plain)
    takes = (
        offer is not None
        and not neg.better_for_player(position, offer.value)
        and not neg.better_for_player(offer.value, threshold)
    )
    if (
        offer is not None and (takes_plain or takes) and not offer.firm
        and not takes_plain and not same(offer.value, position)
    ):
        # A figure of the player's own that would close the deal, said in
        # words that do not commit to it ("my budget is", "I was thinking")
        # or with strings attached. No deal is closed on that: it is a
        # figure that came up, and the character asks whether it is the offer.
        named, named_text, attached, offer = offer.value, _offered(neg, offer), offer.attached, None
        takes = False

    if (in_words or unsure_yes) and plain is not None:
        # Two offers stand. A yes with no figure the reading took as an offer
        # goes to the one the line points at, and asks when it points at neither.
        says_plain = any(same(value, plain) for value in heard_now)
        says_final = any(same(value, position) for value in heard_now)
        just_offered = last_row.get("ruling") == FINAL
        elsewhere = (
            asked_deal is not None
            and ((says_plain and not same(asked_deal, plain)) or (says_final and same(asked_deal, plain)))
        )
        if asked_deal is not None and not elsewhere:
            # The character asked for one of the two, and the yes answers it.
            answers_deal = not explicit
            if same(asked_deal, plain):
                kind, why, figure = ACCEPT, WHY_ACCEPTED_PLAIN, plain
            else:
                kind, why, figure, with_terms = ACCEPT, WHY_ACCEPTED_WORDS, position, True
        elif explicit and says_plain and not says_final:
            kind, why, figure = ACCEPT, WHY_ACCEPTED_PLAIN, plain
        elif explicit and not terms_refused and (
            (says_final and not says_plain) or terms_now or just_offered
        ):
            kind, why, figure, with_terms = ACCEPT, WHY_ACCEPTED_WORDS, position, True
        else:
            kind, why = HOLD_FINAL, WHY_WHICH
    elif in_words:
        kind, why, figure = ACCEPT, WHY_ACCEPTED_WORDS, position
        with_terms = state.final_offered and conditional
        answers_deal = asked_deal is not None and not explicit
    elif (
        offer is not None and plain is not None and terms_refused and same(offer.value, position)
    ):
        # The last offer's figure, wanted without what it comes with: that
        # is not an offer the character has made.
        kind, why = HOLD_FINAL, WHY_NO_TERMS
    elif takes_plain and phrase_hit(player_text, _terms_words(logic)) and not terms_refused:
        # "Deal, 1,552 for eighteen months": the one offer's figure on the
        # other one's terms. Neither was made, and the character asks which.
        kind, why, offer = HOLD_FINAL, WHY_WHICH, None
    elif offer is not None and (takes_plain or takes) and (
        not offer.firm
        or (
            plain is not None and same(offer.value, position) and not terms_now
            and (offer.qualified or (phrase_hit(player_text, _plain_ways(neg)) and not phrase_refused(player_text, _plain_ways(neg))))
        )
    ):
        # The character's own figure, named in words that do not plainly
        # take it, or with something said of it that its terms may not
        # be ("I'll take 1,540 for twelve months", of a figure that
        # comes with eighteen). No deal is closed on that either: the
        # character asks, and the question says the terms.
        asks_deal = offer.value
        with_terms = conditional and state.final_offered and same(offer.value, position)
        asks_deal_after = "named" if not offer.firm or not with_terms else "terms"
        attached = offer.attached
        kind, why, offer = (HOLD_FINAL if state.final_offered else HOLD), WHY_ASK_DEAL, None
    elif offer is not None and plain is not None and same(offer.value, plain):
        # The deal as it stood before the terms were offered is still there.
        kind, why, figure = ACCEPT, WHY_ACCEPTED_PLAIN, plain
    elif offer is not None and plain is not None and neg.better_for_player(position, offer.value):
        # Between the two offers, or past both: neither one, and no slip to
        # correct. The character says where it stands.
        kind = HOLD_FINAL
        why = WHY_OVERBID if neg.better_for_player(plain, offer.value) else WHY_BETWEEN
    elif offer is not None and not neg.better_for_player(position, offer.value) and not neg.better_for_player(offer.value, threshold):
        # Taken at the player's own figure: offering more than the character
        # would have settled for is the player's mistake to make.
        kind, why, figure = ACCEPT, WHY_ACCEPTED_OFFER, offer.value
        if conditional:
            # The last offer's own figure, or one that only its terms buy.
            with_terms = same(offer.value, position) if state.final_offered else terms_now
    elif offer is not None and neg.better_for_player(position, offer.value):
        # A figure past the one already on the table: a slip of the tongue, a
        # misheard price, a number meant as something else. Nobody is held to
        # more than the asking price, and no deal is closed on a misreading:
        # the character says its figure again and lets the player take it.
        kind, why = HOLD, WHY_OVERBID
    else:
        pushes: List[str] = []
        lowball = (
            offer is not None and neg.lowball is not None
            and neg.better_for_player(offer.value, neg.lowball)
        )
        if offer is not None and not lowball:
            why = _beside_before(neg, state, offer.value)
            offer_is_new = why in (WHY_FIRST_OFFER, WHY_BETTER_OFFER)
            if offer_is_new:
                pushes.append(OFFER)
        # A reason earns one step, once. One said with a lowball is not used up.
        pushes.extend(m for m in found if m not in state.spent)
        if lowball:
            kind, why = LOWBALL, WHY_LOWBALL
        elif next_step is not None:
            earned_by = next((p for p in pushes if p in neg.concede_on), None)
            if earned_by is not None:
                kind, figure = COUNTER, next_step
        elif final_ready and neg.final is not None:
            by_terms = False
            earned_by = next((p for p in pushes if p in neg.final.on), None)
            if earned_by is None and terms_ever and not without_terms:
                # Terms put forward at any time stay on the table: they are
                # what buys the last offer, and they are not used up.
                earned_by = next(m for m in term_moves if m in found or state.count(m) > 0)
                by_terms = True
            if earned_by is not None:
                kind, figure = FINAL, neg.final.value
                if by_terms:
                    why = WHY_TERMS
        elif state.final_offered:
            kind = HOLD_FINAL
        if (
            met and offer is None and kind in (HOLD, COUNTER, FINAL)
            and not (kind == FINAL and conditional)
        ):
            # Already at the figure the player asked for. A reason alone takes
            # the character no further, and is not used up: the player has to
            # ask for more, or say yes.
            kind, figure, earned_by, why = HOLD, None, None, WHY_MET
        if why == WHY_TERMS:
            pass
        elif earned_by is not None and earned_by != OFFER:
            why = WHY_NEW_REASON
        elif earned_by is None and why in (WHY_FIRST_OFFER, WHY_BETTER_OFFER):
            # A real offer, and nothing left that an offer alone can earn.
            why = WHY_NO_ROOM

    if picked is not None and kind != ACCEPT and why != WHY_NO_TERMS:
        # One of the two standing offers, taken by name. Said in so many
        # words, or in answer to the character's own question (which of
        # the two, or whether that one is a deal), it is the deal. Only
        # named, it is something to ask about: "The 18-month one." So is
        # the other offer named in answer to a question about this one.
        to_final = same(picked, position)
        asked_this = asked_deal is not None and same(asked_deal, picked)
        answering = asked_this or last_row.get("why") == WHY_WHICH
        offer, earned_by, offer_is_new = None, None, False
        if picked_how == "taken" or answering:
            kind, figure, with_terms = ACCEPT, picked, to_final
            why = WHY_ACCEPTED_WORDS if to_final else WHY_ACCEPTED_PLAIN
            asks_deal, asks_deal_after = None, ""
            in_words = True
            answers_deal = picked_how != "taken" and asked_this
        else:
            kind, why = HOLD_FINAL, WHY_ASK_DEAL
            asks_deal, with_terms, asks_deal_after = picked, to_final, "picked"

    meets: Optional[float] = None
    if (
        (kind == COUNTER or (kind == FINAL and not conditional))
        and figure is not None and offer is None and state.last_offer is not None
        and neg.at_least_as_good_for_player(figure, state.last_offer)
        and neg.better_for_player(state.last_offer, position)
    ):
        # The step reaches what the player asked for, and never goes past it:
        # nobody is offered more than their own figure.
        figure = meets = state.last_offer
    # Nothing else moves the character this turn, and the figure named is one
    # worth asking about: it would ask something of the character, and is not
    # too far out to be anybody's serious offer. (Once a last offer stands,
    # the character has nothing to give for any answer, and does not ask.)
    # Nor is there anything to ask where a yes would change nothing, of the
    # figure the player has offered already, or where the figure is itself what
    # the player asks about: "Is 13,500 below the market?"
    asks: Optional[float] = None
    if (
        named is not None and kind == HOLD and why == WHY_NOTHING
        and neg.better_for_player(named, position)
        and not (neg.lowball is not None and neg.better_for_player(named, neg.lowball))
        and (
            attached or not neg.better_for_player(named, threshold)
            or _beside_before(neg, state, named) in (WHY_FIRST_OFFER, WHY_BETTER_OFFER)
        )
        and not (neg.span is not None and asks_of_market(player_text, guard, named))
    ):
        why, asks = WHY_NAMED, named
    if unsure_yes and plain is None and kind in (HOLD, HOLD_FINAL) and why == WHY_NOTHING:
        why, asks_deal, asks_deal_after = WHY_ASK_DEAL, position, "yes"
        with_terms = state.final_offered and conditional
    elif why == WHY_MET and kind == HOLD and asks is None and asks_deal is None:
        # The character stands at the player's own figure. All that is left
        # is the yes, so the reply asks for it in so many words.
        asks_deal, asks_deal_after = position, "met"
    deal_terms = with_terms
    if kind != ACCEPT:
        # Terms are part of a deal, and no deal is made in this reply.
        with_terms = False
    # What the player says that is too much to be a price here ("I make $60,000
    # a year") may be said back, and stands against no price.
    ceiling = neg.check_range[1]
    sums = [value for value in state.heard if value > ceiling]
    if guard is not None:
        sums += [amount.value for amount in sums_past(player_text, guard)]
    allowed = _dedupe([
        figure, position, plain, *state.spoken, *facts, *(v for v in state.heard if v <= ceiling), *heard_now,
        offer.value if offer is not None else None, named,
    ])
    fallback = _line(
        neg, kind, price=figure if figure is not None else position,
        offer=offer.value if offer is not None else None,
        # A different wording each time the same ruling comes round.
        variant=sum(1 for row in state.rows if row.get("ruling") == kind),
        with_terms=with_terms,
    )
    # A figure of the player's own that this reply does not take. Words that
    # only agree ("That works for me") would take it, and the reply may not
    # use them. (Nor to "can you come down?", when it does not come down.)
    stands_at = figure if figure is not None else position
    theirs_now = [*heard_now, *([offer.value] if offer is not None else []), *([named] if named is not None else [])]
    puts = kind != ACCEPT and meets is None and (
        any(
            neg.better_for_player(value, stands_at) and not (plain is not None and same(value, plain))
            for value in theirs_now
        )
        or (kind in (HOLD, HOLD_FINAL, LOWBALL) and (
            asks_for_better(player_text)
            or (
                state.last_offer is not None and neg.better_for_player(state.last_offer, stands_at)
                and presses_offer(player_text)
            )
        ))
    )
    attached = attached and (asks is not None or asks_deal is not None)
    question = _question(neg, asks, attached=attached) if asks is not None else ""
    if asks_deal is not None:
        # Where the character stands is in the question itself.
        fallback = question = _deal_question(neg, asks_deal, with_terms=deal_terms, attached=attached)
        if asks_deal_after == "met":
            fallback = f"{_fmt(neg, asks_deal)} is the figure you asked for. {question}"
    elif question:
        fallback = f"{fallback} {question}"
    # A lowball changes nothing about them: both are said again, each with
    # what it comes with, and never the last offer's figure alone.
    two_offers = plain is not None and kind in (HOLD, HOLD_FINAL, LOWBALL)
    if two_offers and plain is not None:
        fallback = _choice_line(
            neg, price=position, plain=plain, ask=why == WHY_WHICH,
            variant=sum(1 for row in state.rows if row.get("ruling") == kind),
        )
        if asks_deal is not None:
            fallback = f"{fallback} {question}"
    stands = ""
    if (
        neg.span is not None and kind in (HOLD, HOLD_FINAL) and offer is None and not question and not two_offers
        and not neg.nothing_yet(position) and asks_of_market(player_text)
    ):
        # "Is that above the market?": the character's own line says what the
        # market is, and where the character is.
        stands = fallback
        fallback = _market_line(
            neg, neg.span, price=position, variant=sum(1 for row in state.rows if row.get("ruling") == kind),
        )
    # Whether anything is left to give once this reply is said: a step of the
    # ladder, or the last offer. Not asked of a step that stops at the
    # player's own figure, where the ruling itself says "no further", or of
    # a character still offering nothing: that there is nothing is its
    # position.
    more = (
        kind in (HOLD, LOWBALL, COUNTER)
        and meets is None
        and not (kind != COUNTER and neg.nothing_yet(position))
        and (
            state.steps + (1 if kind == COUNTER else 0) < len(neg.ladder)
            or (neg.final is not None and not state.final_offered)
        )
    )
    lines = _ruling_lines(
        neg, kind, why, offer=offer, position=position, figure=figure,
        allowed=allowed, best_offer=state.best_offer,
        plain=plain, final_offered=state.final_offered, with_terms=with_terms, meets=meets,
        more=more, named=named, named_text=named_text, asks=asks,
        asks_deal=asks_deal, question=question, asks_deal_after=asks_deal_after, attached=attached,
        greets=not state.rows and no_answer_yet(player_text, opening=True) == GREETS,
        # "8% over my rent" names a figure as well.
        heard=_dedupe([*heard_now, offer.value if offer is not None else None, named]),
        offered_before=named is not None and state.last_offer is not None and same(named, state.last_offer),
        no_argument=next((price.value for price in cited if price.theirs and not price.argues), None)
        if not any(price.theirs and price.argues for price in cited) else None,
        terms_early=kind in _BEFORE_THE_LAST and not state.final_offered and bool(_held_terms(logic)) and (
            terms_now or phrase_hit(player_text, _held_terms(logic))
        ),
        # The facts the character may say, by name, apart from its own
        # opening figure: what its figure may turn out to be equal to.
        facts=[
            (fact.label, float(fact.value)) for fact in logic.facts
            if fact.is_number and fact.sayable and fact.label
            and not same(float(fact.value), neg.opening)
        ],
    )
    began = next((value for value in (neg.opening, *state.spoken) if not neg.nothing_yet(value)), position)
    if kind in (HOLD, HOLD_FINAL) and offer is None and not same(began, position) and asks_the_start(player_text):
        # Asked "What did you start at?", the salesman at $15,000 said "I started at $15,000" twice in five.
        lines = (*lines, f"They ask where you started. You started at {_fmt(neg, began)}, and you are at {_fmt(neg, position)} now: say both.")
        if not question and not two_offers:
            fallback = _start_line(
                neg, began=began, price=position, variant=sum(1 for row in state.rows if row.get("ruling") == kind),
            )
    ends = "failure" if failed is not None and kind != ACCEPT else None
    if ends:
        lines = (*lines, _closing_instruction(ends))
    return Ruling(
        turn=turn,
        kind=kind,
        offer=offer,
        accepted_in_words=in_words,
        figure=figure,
        position_before=position,
        allowed=_dedupe([*allowed, *sums]),
        also_own=(plain,) if two_offers and plain is not None else (),
        theirs=_dedupe([
            *(row.get(key) for row in state.rows for key in ("offer", "named")),
            state.last_offer, state.best_offer,
            offer.value if offer is not None else None, named,
            # A yes to the character's figure makes it the player's too.
            figure if kind == ACCEPT else None,
        ]),
        said=_dedupe([*state.heard, *heard_now, *sums]),
        with_terms=with_terms,
        last_offered=state.final_offered or kind == FINAL,
        # "Done." closes a deal at the price; it does not put the tires in.
        wanted=_wanted(neg.final.withhold, player_text) if neg.final is not None and kind != ACCEPT else "",
        meets=meets is not None,
        named=named,
        named_text=named_text,
        named_total=named_total,
        attached=attached,
        asks=asks,
        question=question,
        asks_deal=asks_deal,
        asks_deal_after=asks_deal_after,
        answers_deal=answers_deal,
        moves=found,
        offer_is_new=offer_is_new,
        earned_by=earned_by,
        why=why,
        lines=lines,
        fallback=fallback,
        stands=stands,
        forbid_accept=kind != ACCEPT,
        put_to_it=puts,
        put_as_question=puts and asks_question(player_text),
        their_figure=(
            offer.value if offer is not None else named if named is not None else state.last_offer
        ),
        own_figures=_dedupe([neg.opening, *state.spoken, position, figure]),
        went=_last_way([*(row.get("offer") for row in state.rows), offer.value if offer is not None else None]),
        ends=ends,
        more_to_give=more,
    )


# What is wrong with a reply, as a word. The pipeline shows the sentence; the
# engine uses the word to decide how much of the reply can be kept.
P_WITHHELD = "withheld"            # grants what the stage holds back
P_UNTRUE = "not_so"                # says what the stage never says
P_INVENTED = "figure_not_given"    # refers to a figure nobody gave
P_OFFER = "wrong_offer"            # puts forward a figure that is not the character's
P_CHANGE = "wrong_change"          # moves the figure by an amount the ruling does not
P_DIFFERENCE = "false_difference"  # states a distance that is not one
P_SPLIT = "split"                  # proposes to split the difference
P_COMPARISON = "false_comparison"  # says a lower figure is higher, or the reverse
P_DEAL = "ungranted_deal"          # closes a deal the ruling does not grant
P_MISSING = "figure_missing"       # never states the figure, or asks the question, the ruling calls for
P_CLOSING = "says_closing"         # says what the scenario's own last line is about to say
P_LIMIT = "false_limit"            # says it can go no further, with more still to give
P_RANGE = "false_range"            # puts a figure inside a range it is outside, or past the wrong end
P_ATTRIBUTED = "wrong_attribution"  # says the player put forward a figure the player never said
P_FACT = "wrong_fact"              # calls a fact by its name and gives it a figure that is not its own
P_REFUSED = "refuses_ruling"       # turns down the figure the ruling has the character offer or accept
P_TERMS = "wrong_terms"            # says a last offer without its terms, or its terms of another figure
#: Rulings under which the character's figure is one it offers with no terms on it.
_BEFORE_THE_LAST = (HOLD, LOWBALL, COUNTER)
P_BILL = "wrong_bill"              # says of the customer's bill what is not so
P_SIDE = "wrong_side"              # speaks as the one who is paid of what it pays, or the reverse
P_STAYS = "says_nothing_moved"     # speaks of the figure it has just moved to as where it already stood
P_AGREED = "false_agreement"       # speaks of an agreement on its figure that nobody has made
P_WAY = "wrong_direction"          # says the player's figure went the way it did not


@dataclass(frozen=True)
class Problem:
    """Why a reply breaks its ruling: a code word and a sentence."""

    code: str
    text: str
    #: It is the sentence before the last one that is wrong, and it took this one to tell.
    earlier: bool = False


def _percent_gaps(values: Sequence[float], others: Sequence[float]) -> List[float]:
    """The distances between figures on the table, as percentages of either figure."""
    out: List[float] = []
    for a in values:
        for b in others:
            if a > 0 and b > 0 and not same(a, b):
                out.append(100.0 * abs(a - b) / a)
                out.append(100.0 * abs(a - b) / b)
    return out


def _gaps_from(
    neg: Negotiation, ruling: Ruling, measured: Tuple[str, bool], stands: Sequence[float]
) -> Optional[List[float]]:
    """The true distances from what a line measures from (``measured_from``), or None where it does not say."""
    base, of_listener = measured
    if base in ("low", "high") and neg.span is not None:
        starts = [neg.span[0] if base == "low" else neg.span[1]]
    elif base == "first":
        # Whoever opened with nothing also started at the first figure they gave: "$400 more than the $600 I started with".
        starts = [neg.opening, *[value for value in ruling.own_figures if neg.nothing_yet(neg.opening) and not neg.nothing_yet(value)][:1]]
    else:
        return None
    theirs = (ruling.their_figure,) if ruling.their_figure is not None else ()
    return [abs(start - value) for start in starts for value in (theirs if of_listener else (*stands, *theirs))]


def _names(guard: NumberGuard, amount: Amount, target: float) -> bool:
    """Whether ``amount`` is ``target``, a percentage to within a quarter of a percent."""
    if amount.percent is not None and guard.percent_of:
        return abs(amount.value - target) <= guard.percent_of * 0.0025 + 0.005
    return same(amount.value, target)


def _figure_problem(
    guard: NumberGuard, ruling: Ruling, text: str, negotiating: bool, own: Optional[float],
    record: Sequence[float] = (), span: Optional[Tuple[float, float]] = None, facts: Sequence[Tuple[str, float]] = (),
) -> Optional[Problem]:
    """A figure in ``text`` that is not the character's to say, or not in the way it says it.

    ``record``: the facts that are on record and out of the character's
    reach, which it may give as what a contract or an agreement says.
    ``span``: the range of what others go for. ``facts``: the facts it may
    give by their names ("your current rent for this unit is $1,450").
    """
    previous = None
    previous_mention = False
    # Said of the listener ("you came down to $2,100"), a figure is referred
    # to and not put forward. Whether it is the listener's is checked after.
    # Nor is one given as what others go for.
    of_listener = {(a.start, a.end) for a, _ in said_of_listener(text, guard)}
    of_others = {
        (a.start, a.end) for a in (
            *market_said(text, guard), *(past for past, _ in market_past(text, guard)),
            *(range_said(text, guard, span) if span is not None else ()),
            *(named.said for named in facts_named(text, guard, facts) if _names(guard, named.said, named.value)),
        )
    } if negotiating else set()
    offered = {(a.start, a.end) for a in range_offered(text, guard)} if negotiating else set()
    # "We're $2,300 apart" says how far, where a fee could be that much too.
    how_far = {(a.start, a.end) for a in between_us(text, guard)} if negotiating else set()
    for amount in npc_figures(text, guard):
        if (amount.start, amount.end) in how_far:
            continue
        unit = "percent" if amount.kind == "percent" else guard.unit
        shown = format_amount(amount.value, unit)
        if amount.percent is not None:
            shown = f"{format_amount(amount.percent, 'percent')} ({shown})"

        def is_figure(target: float, amount: Amount = amount) -> bool:
            # A percentage is a rounder way of saying a figure: "seven
            # percent" for a rent 7.03 percent up. It names the figure on the
            # table it comes to, to within a quarter of a percent.
            if amount.percent is not None and guard.percent_of:
                return abs(amount.value - target) <= guard.percent_of * 0.0025 + 0.005
            return same(amount.value, target)

        allowed = any(is_figure(ok) for ok in ruling.allowed)
        if not negotiating or own is None:
            if not allowed:
                return Problem(P_INVENTED, f"the reply states {shown}, a figure the simulator did not give")
            continue
        mine = is_figure(own) or (
            ruling.position_before is not None and is_figure(ruling.position_before)
        ) or any(is_figure(value) for value in ruling.also_own)
        if mine:
            if is_figure(own) and npc_goes_past(text, amount):
                return Problem(
                    P_OFFER, f"the reply says the character would go past {shown}; the only figure the ruling lets the character offer is {shown}",
                )
            previous, previous_mention = amount, False
            continue
        # Any figure on the table may be referred to; only the character's
        # own may be put forward. A figure with no words to say whose it is
        # counts as put forward: wrongly blocking a line costs a blander
        # one, wrongly passing one shows the player an offer the ledger does
        # not hold.
        earlier = any(is_figure(value) for value in ruling.own_figures)
        still = npc_on_earlier(text, amount) if earlier else None
        if not still and earlier and npc_tells_the_steps(text, amount, npc_figures(text, guard), ruling.own_figures, own):
            still = False
        if still is False or not still and (npc_tells_of(text, amount) or earlier and npc_asked_before(text, amount)):
            mention = True
        elif (
            still or npc_commits(text, amount) or (amount.start, amount.end) in offered
            or npc_floats(text, amount, asking=ruling.asks is not None and is_figure(ruling.asks))
        ):
            mention = False
        else:
            # The second figure of a range that was a mention, or the same
            # figure said again another way ("twelve percent, $1,624").
            joins = previous_mention and previous is not None and (
                joins_range(text, previous, amount)
                or (is_figure(previous.value) and restates(text, previous, amount))
            )
            mention = (
                npc_mentions(text, amount, joins_mention=joins)
                or (amount.start, amount.end) in of_listener
                or (amount.start, amount.end) in of_others
                or (any(is_figure(value) for value in record) and on_record(text, amount))
            )
        previous, previous_mention = amount, mention
        if not allowed:
            return Problem(
                P_INVENTED if mention else P_OFFER,
                f"the reply states {shown}, a figure the simulator did not give",
            )
        if not mention:
            return Problem(
                P_OFFER,
                f"the reply offers {shown}; the only figure the ruling lets the character "
                f"offer is {format_amount(own, guard.unit)}",
            )
    return None


def _times(value: float, price: float) -> bool:
    """Whether ``value`` is some number of times ``price``: twelve months at $1,575 are $18,900."""
    if price <= 0:
        return False  # a client who has offered nothing yet
    count = round(value / price)
    return 2 <= count <= 60 and abs(value - count * price) < 0.5


def _asks_about(text: str, guard: NumberGuard, value: float) -> bool:
    """Whether ``text`` asks about ``value``: says it in a question, or right before a question about it.

    "You're at $14,200. Is that your offer?" does, and "You mentioned $14,200.
    Are you paying cash?" does not: a yes to that says nothing of the figure.
    """
    sentences = split_sentences(straighten(text))
    for index, sentence in enumerate(sentences):
        if figure_said(sentence, guard, value):
            if sentence.rstrip().endswith("?"):
                return True
            after = sentences[index + 1] if index + 1 < len(sentences) else ""
            if after.rstrip().endswith("?") and asks_of_that(after):
                return True
    return False


def _settled(order: Order, ruling: Ruling) -> List[str]:
    """What is on the bill and nothing in the player's line is about."""
    about = {
        *(item for item, _ in (*ruling.ordered, *ruling.unclear, *ruling.placing)), *ruling.kept, *ruling.mentioned,
    }
    if ruling.choosing is not None:
        about.add(ruling.choosing[0])
    for family in families(order):
        if family.id in about:
            about.update(family.members)
    return [item for item, _ in ruling.on_bill or () if item not in about]


def find_problem(
    logic: ScenarioLogic, ruling: Ruling, text: str, *, complete: bool = False
) -> Optional[Problem]:
    """What in the character's ``text`` breaks the ruling, or None.

    ``complete`` is False while the line is still streaming: a figure the
    ruling calls for cannot be missed until the line is whole.
    """
    text = unstuck(straighten(text))
    if logic.order is not None:
        text = in_full(logic.order, text)
    if ruling.withheld:
        # To somebody who has only said hello, none of it can be known yet: the word alone says too much.
        granted = next((phrase for phrase in ruling.withheld if phrase_hit(text, (phrase,))), None) if ruling.waits == GREETS else (
            says_withheld(text, ruling.withheld, puts=True, asking=bool(ruling.missing), wanted=ruling.wanted)
        )
        if granted is not None:
            return Problem(
                P_WITHHELD,
                f'the reply grants "{granted}", which this stage of the conversation holds back',
            )
    untrue = says_outright(text, ruling.never) if ruling.never else None
    if untrue is not None:
        return Problem(P_UNTRUE, f'the reply says "{first_wording(untrue)}", and here that is not so')
    if ruling.pending and echoes(
        text, [line for closing in logic.closing_lines.values() for line in closing]
    ):
        # The scenario's own last line follows this reply. Said here as well,
        # the character would say it twice.
        return Problem(
            P_CLOSING,
            "the reply says what your closing words, which follow it, already say",
        )
    if ruling.stays and sends_off(text):
        return Problem(P_CLOSING, "the reply says goodbye, and the customer is not done yet")
    if logic.order is not None and (ruling.ends is not None or ruling.pending) and waits_for_answer(text):
        # "¡Gracias! ¿Te gustaría un té para después?", to somebody who is out of the door.
        return Problem(P_CLOSING, "the reply asks something, and this is the last line of the conversation")
    if logic.order is not None and ruling.on_bill is not None:
        sold = sells_absent(
            logic.order, text, [item.id for item in ruling.absent], alone=not (ruling.mentioned or ruling.ordered or ruling.bill),
            within=ruling.within, kinds=ruling.kinds,
        )
        if sold is not None:
            what = ", ".join(item.label for item in ruling.absent)
            return Problem(
                P_BILL, f"the reply {sold}, and that is not on the menu" if not what else
                f"the reply {sold}: {what} is not on the menu, and the reply has to say that there is none",
            )
        # "¡Marchando un café!" is no claim while the reply goes on to ask which.
        unclear = {item for item, _ in ruling.unclear}
        opened = [item for item, why in ruling.unclear if why not in (WHICH, WHICH_OFF)]
        opened += [family.id for family in families(logic.order) if not unclear.isdisjoint(family.members)]
        leaving = [item for item, why in ruling.unclear if why == WHICH_OFF]
        wrong = misstated(
            logic.order, text, dict(ruling.on_bill), [item for item, _ in ruling.cancelled], opened, leaving,
            ordered=dict(ruling.ordered), answers=ruling.pointed,
            acts=bool(ruling.ordered or ruling.cancelled or ruling.kept or ruling.unclear or ruling.so_many or ruling.bill is not None),
            giving=ruling.bill is not None, idle=ruling.idle,
            spoken=[item for item in ruling.mentioned if item not in dict(ruling.ordered) and item not in ruling.taken_back],
            asked=_said_as_well(ruling.unclear, dict(ruling.on_bill)), wonders=ruling.wonders,
        )
        if wrong is not None:
            return Problem(P_BILL, wrong.text, wrong.earlier)
        choice = [item for item, why in ruling.unclear if why == WHICH]
        twice = wrong_choice(logic.order, text, choice)
        if twice is not None:
            labels = " or ".join(item.label for item in logic.order.items if item.id in choice)
            return Problem(P_BILL, f"the reply asks which {twice} the customer wants, and what their line leaves open is: {labels}")
        picked = picks_one(logic.order, text, choice) if choice else None
        if picked is not None:
            return Problem(P_BILL, f"the reply settles on {picked}, and the customer has not said which they want")
        again = offered_again(logic.order, text, _settled(logic.order, ruling), leaving)
        if again is not None:
            return Problem(
                P_BILL, f"the reply offers {again} as if it were not ordered, and it is on the customer's bill already"
            )
    guard = logic.guard
    if guard is None:
        return None
    if logic.order is not None and ruling.on_bill is not None:
        # "¿Cuántos quieres? Dos son 3,60 €.": of what is not on the bill, and right.
        there = dict(ruling.on_bill)
        open_to = {item for item, _ in (*ruling.unclear, *ruling.inquires) if item not in there}
        ruling = replace(ruling, allowed=(*ruling.allowed, *rightly_added(logic.order, text, guard, open_to)))
    neg = logic.negotiation
    negotiating = ruling.kind != NONE and neg is not None
    own = ruling.figure if ruling.figure is not None else ruling.position_before

    # A fact that is what a document says, and out of the character's reach
    # (the fee of the contract already signed, which a client will never pay
    # again for the extra), is nothing it could be offering: said as what the
    # contract says, it is referred to.
    record = tuple(
        float(fact.value) for fact in logic.facts
        if negotiating and neg is not None and fact.is_number and fact.sayable
        and names_a_record(fact.label)
        and neg.better_for_player(float(fact.value), neg.best_available)
    )
    problem = _figure_problem(
        guard, ruling, text, negotiating, own, record, neg.span if neg is not None else None, _facts_by_name(logic, guard),
    )
    if problem is not None:
        return problem
    if negotiating and neg is not None:
        # "Twelve months at $1,575 is $19,500": no price, and no sum of one.
        ours = [value for value in (own, ruling.position_before, *ruling.also_own) if value]
        for amount in sums_past(text, guard):
            if not any(same(amount.value, value) for value in (*ruling.allowed, *ruling.said)) and not any(
                _times(amount.value, value) for value in ours
            ):
                return Problem(P_INVENTED, f"the reply states {_plain(neg, amount.value)}, a figure the simulator did not give")
    if logic.order is not None and ruling.on_bill is not None:
        # Each price is the menu's, and may still be said of the wrong thing.
        wrong = mispriced(
            logic.order, text, guard, dict(ruling.on_bill), giving=ruling.bill is not None, facts=_sayable_facts(logic),
            talk=ruling.talk, heard=ruling.said, quote=ruling.quote, asked_of=ruling.priced,
        )
        if wrong is not None:
            return Problem(P_BILL, wrong.text)
    if negotiating and neg is not None and (neg.pays or neg.paid):
        said = wrong_side(text, guard, pays=neg.pays, subject=neg.subject)
        if said is not None:
            payer, payee = (
                ("you pay", f"{neg.player_party}, who does what it pays for") if neg.pays
                else (f"{neg.player_party} pays", "you")
            )
            return Problem(
                P_SIDE,
                f'the reply says "{said}", which is for the other side to say: {payer} the {neg.label}, '
                f"and it is paid to {payee}",
            )
    # "Our current rent of $1,575", where the current rent is $1,450 and
    # $1,575 is what is proposed: a figure on the table, under the wrong name.
    for named in _wrongly_named(logic, guard, text):
        return Problem(
            P_FACT,
            f"the reply gives the {named.name} as {format_amount(named.said.value, guard.unit)}; "
            f"it is {format_amount(named.value, guard.unit)}",
        )
    # "I started at $15,000", from somebody who opened at $15,500 and has come down.
    began = next((value for value in ruling.own_figures if value), None)
    if negotiating and began is not None:
        for amount in npc_figures(text, guard):
            later = any(same(amount.value, value) for value in ruling.own_figures) and not same(amount.value, began)
            if later and npc_says_first(text, amount):
                return Problem(
                    P_FACT,
                    f"the reply says the character started at {format_amount(amount.value, guard.unit)}; "
                    f"it started at {format_amount(began, guard.unit)}",
                )
    if negotiating and neg is not None and ruling.theirs is not None:
        # "I see you're willing to drop to $1,500", of somebody who asked for
        # $2,100: a figure the character may say, put in the wrong mouth.
        for amount, offered in said_of_listener(text, guard):
            theirs = ruling.theirs if offered else (*ruling.theirs, *ruling.said)
            if not any(_names(guard, amount, value) for value in theirs):
                shown = format_amount(amount.value, guard.unit)
                return Problem(
                    P_ATTRIBUTED,
                    f"the reply says {neg.player_party} {'put forward' if offered else 'said'} {shown}, "
                    f"a figure {neg.player_party} never {'offered' if offered else 'said'}",
                )
    if complete and ruling.bill is not None and not figure_said(text, guard, ruling.bill):
        return Problem(
            P_MISSING,
            f"the reply does not state {format_amount(ruling.bill, guard.unit)}, the total of the bill",
        )
    owed = _owed_questions(logic, ruling, text) if complete else []
    if owed:
        none = ", ".join(item.label for item in ruling.absent) if any(why == NOT_ON_MENU and line == owed[0] for why, _, line in ruling.questions) else ""
        return Problem(
            P_MISSING,
            f"the reply does not say that there is none of what the customer's line asks for: {none}" if none else
            f'the reply does not ask about what the customer\'s line leaves open: "{owed[0]}"',
        )

    # A comparison the numbers contradict: the mistake the engine exists to
    # prevent. Once a deal is being made the character's own figure is the
    # player's, so only two figures written out are compared.
    if negotiating and own is not None and neg is not None:
        refs = [own] if ruling.kind == ACCEPT else list(_dedupe([ruling.position_before, ruling.figure]))
        claim = false_comparison(
            text, guard, own=refs, opening=neg.opening,
            # What the player put forward this turn, or the figure the line only named.
            # With neither, "more than you wanted" is of where the player stands.
            offer=next(
                (value for value in (ruling.offer.value if ruling.offer is not None else None, ruling.named, ruling.their_figure) if value is not None),
                None,
            ),
        )
    else:
        claim = false_comparison(text, guard, own=(), opening=None, offer=None)
    if claim is not None:
        left, word, right = claim
        return Problem(
            P_COMPARISON,
            f"the reply says {format_amount(left, guard.unit)} is {word} "
            f"{format_amount(right, guard.unit)}; it is not",
        )

    # The same mistake with no second figure in the sentence: "still within
    # the range", said of a figure above it.
    if negotiating and neg is not None and neg.span is not None:
        before = ruling.position_before
        placed = false_range_claim(
            text, guard, neg.span,
            own=None if own is None or neg.nothing_yet(own) else own,
            before=None if before is None or neg.nothing_yet(before) else before,
            opening=neg.opening,
            offer=ruling.offer.value if ruling.offer is not None else None,
        )
        if placed is not None:
            figure, where = placed
            low, high = neg.span
            # Put at one end of the range, it is told which end it is at.
            stands = stands_in_range if where.endswith(" of") else place_in_range
            return Problem(
                P_RANGE,
                f"the reply puts {format_amount(figure, guard.unit)} {where} the range of "
                f"{_plain(neg, low)} to {_plain(neg, high)}; "
                f"it is {stands(figure, neg.span)} it",
            )

    if negotiating and neg is not None and ruling.kind != ACCEPT:
        wrong = _wrong_standing(logic, guard, ruling, text, own)
        if wrong is not None:
            return wrong
        said = wrong_way(text, ruling.went, asked_from)
        if said:
            return Problem(
                P_WAY,
                f'the reply says "{said}", and {neg.player_party}\'s figure last went {"UP" if ruling.went > 0 else "DOWN"}',
            )
        said = own_way_wrong(text, _goes(neg), asked_from, f"{neg.opening:.0f}")
        if said:
            return Problem(P_WAY, f'the reply says "{said}", and your own figure only ever goes {"UP" if _goes(neg) > 0 else "DOWN"}')
        if own is not None and not same(own, neg.opening) and not neg.nothing_yet(neg.opening) and keeps_to_first(text):
            return Problem(
                P_FACT,
                f"the reply holds to the {neg.label} you opened at, {format_amount(neg.opening, guard.unit)}; "
                f"you have come to {format_amount(own, guard.unit)}",
            )

    if negotiating and neg is not None and neg.span is not None:
        for amount in market_said(text, guard):
            low, high = neg.span
            if not low - 0.005 <= amount.value <= high + 0.005:
                return Problem(
                    P_RANGE,
                    f"the reply says others go for {format_amount(amount.value, guard.unit)}; the range is "
                    f"{_plain(neg, low)} to {_plain(neg, high)}, and that is {place_in_range(amount.value, neg.span)} it",
                )
        for amount in average_said(text, guard):
            low, high = neg.span
            if same(amount.value, low) or same(amount.value, high):
                return Problem(
                    P_RANGE,
                    f"the reply gives {format_amount(amount.value, guard.unit)} as what most others go for; it is only "
                    f"the {'bottom' if same(amount.value, low) else 'top'} of the range of {_plain(neg, low)} to {_plain(neg, high)}",
                )
        for amount, more in market_past(text, guard):
            low, high = neg.span
            if (amount.value > high - 0.005) if more else (amount.value < low + 0.005):
                return Problem(
                    P_RANGE,
                    f"the reply says others go for {'more' if more else 'less'} than "
                    f"{format_amount(amount.value, guard.unit)}; the range is {_plain(neg, low)} to {_plain(neg, high)}",
                )

    if negotiating and own is not None and ruling.position_before is not None:
        # A change to the figure is a figure too: "I'll knock another 500 off"
        # puts a price on the table as surely as naming it. The character may
        # say the step the ruling gave it as a change, and may state the true
        # distance between two figures on the table; nothing else.
        position = ruling.position_before
        step = abs(own - position)
        gaps = [abs(a - b) for a in (position, own) for b in ruling.allowed]
        # The distances between figures the character has stood at.
        stood = ruling.own_figures or (position, own)
        moved = [abs(a - b) for a in stood for b in stood if not same(a, b)]
        unit = "usd" if guard.unit.startswith("usd") else guard.unit
        for amount in relative_figures(text, guard):
            if amount.value > neg.check_range[1] and (_times(amount.value, own) or _times(amount.value, position)):
                continue  # "$18,900 over the year", of twelve months at $1,575
            shown = format_amount(amount.value, unit)
            if holds_out(text, amount, after_figure=figure_said(text[:amount.start], guard, own)):
                return Problem(P_CHANGE, f"the reply holds out {shown} on top of your figure, a move the ruling does not make")
            doing = npc_change(text, amount)
            if doing == REFUSES:
                continue  # "I can't knock a thousand off" moves nothing
            if doing == MOVED:
                # "I've already come down $900 from the sticker": true or not.
                if any(same(amount.value, gap) for gap in moved):
                    continue
                return Problem(
                    P_CHANGE, f"the reply says the {neg.label} has already changed by {shown}; it has not"
                )
            if doing == MOVES:
                if step > 0 and same(amount.value, step):
                    continue
                return Problem(
                    P_CHANGE, f"the reply changes the figure by {shown}, a move the ruling does not make"
                )
            if amount.small and amount.kind == "bare" and amount.value < neg.min_raise:
                # A count, and no sum: "three more is fair", of three pages,
                # and "20 more horsepower". Too little to be a step here.
                continue
            measured = _gaps_from(neg, ruling, measured_from(text, amount), (position, own))
            if not any(gap > 0 and same(amount.value, gap) for gap in (gaps if measured is None else measured)):
                return Problem(
                    P_DIFFERENCE,
                    f"the reply states a difference of {shown} that is not the distance "
                    "between any two figures on the table",
                )
        # The same in percent: "ten percent off" names a price nobody has
        # worked out, least of all the model.
        for amount in percent_changes(text, guard):
            shown = format_amount(amount.value, "percent")
            if holds_out(text, amount, after_figure=figure_said(text[:amount.start], guard, own)):
                return Problem(P_CHANGE, f"the reply holds out {shown} on top of your figure, a move the ruling does not make")
            doing = npc_change(text, amount)
            if doing == REFUSES:
                continue
            if doing == MOVES:
                return Problem(
                    P_CHANGE, f"the reply changes the figure by {shown}, a move the ruling does not make"
                )
            if doing == MOVED:
                if any(abs(amount.value - gap) <= 1.0 for gap in _percent_gaps(stood, stood)):
                    continue
                return Problem(
                    P_CHANGE, f"the reply says the {neg.label} has already changed by {shown}; it has not"
                )
            if not any(abs(amount.value - gap) <= 1.0 for gap in _percent_gaps((position, own), ruling.allowed)):
                return Problem(
                    P_DIFFERENCE,
                    f"the reply states a difference of {shown} that is not the distance "
                    "between any two figures on the table",
                )
        # "We're only $500 apart", of two figures $1,500 apart.
        if neg is not None:
            theirs_at = ruling.their_figure
            apart = [abs(a - theirs_at) for a in (position, own)] if theirs_at is not None else []
            for amount in between_us(text, guard):
                if not any(same(amount.value, gap) for gap in apart):
                    return Problem(
                        P_DIFFERENCE,
                        f"the reply says you and {neg.player_party} are {format_amount(amount.value, unit)} apart; you are not",
                    )
        if npc_splits(text):
            return Problem(
                P_SPLIT, "the reply proposes to split the difference: a figure nobody has named"
            )
    if negotiating and neg is not None and limit_backwards(text, selling=neg.player_wants == "lower"):
        # "$1,540 a month. That's the highest I can go", from the one who has come down to it.
        end, mine_is = ("highest", "LOWEST") if neg.player_wants == "lower" else ("lowest", "HIGHEST")
        return Problem(
            P_COMPARISON,
            f"the reply gives your limit the wrong way round, as the {end} you can go; you "
            f"{'are paid' if neg.player_wants == 'lower' else 'pay'}, so any limit of yours is the {mine_is} {neg.label} you will {_terms_of(neg).take}",
        )
    if negotiating and ruling.more_to_give and claims_limit(text):
        # "That's my final number", two steps above the last offer: the
        # player who believes it stops, and the one who does not learns that
        # "final" means nothing here. Said of the last offer, it is true.
        return Problem(
            P_LIMIT,
            "the reply says how far you can or cannot go, which the ruling tells you to say "
            "nothing about",
        )
    if negotiating and ruling.forbid_accept and own is not None:
        # "Fifteen even and you've got a deal" proposes: the deal is said of the
        # character's own figure, in the same breath. "You've got a deal", in a
        # sentence that does not say that figure, takes whatever the player
        # last said, wherever else in the reply the figure turns up.
        mine = (own, *ruling.also_own)
        for sentence in accepting_sentences(text):
            if not any(figure_said(sentence, guard, value) for value in mine):
                return Problem(P_DEAL, "the reply agrees to a deal the ruling does not grant")
        for agreed in agreements(text, complete=complete):
            # "That works for me", after the character's own figure, is said of that.
            of_its_own = any(
                figure_said(agreed.sentence, guard, value)
                or (not agreed.closes and figure_said(agreed.before, guard, value))
                for value in mine
            )
            if (agreed.closes or ruling.put_to_it) and not of_its_own:
                return Problem(P_DEAL, "the reply agrees to a deal the ruling does not grant")
        if ruling.put_to_it and (
            (complete and only_a_yes(text)) or (ruling.put_as_question and opens_with_yes(text))
        ):
            return Problem(P_DEAL, "the reply says yes to a figure the ruling does not take")
        if ruling.put_to_it:
            # "You're asking for $2,000. I can only cover it if we adjust the timeline."
            for said, value in takes_it_if(text, guard):
                if value is None or (neg.better_for_player(value, own) and not any(same(value, once) for once in mine)):
                    return Problem(P_DEAL, f'the reply takes the other side\'s figure on a condition ("{said}"); the ruling does not')
        if says_agreed(text) or carries_out_deal(text, guard):
            return Problem(P_DEAL, "the reply speaks of an agreement as reached; the player has agreed to nothing yet")
    if negotiating and own is not None:
        # "That's the price we settled on last time". Of a fee already signed, or the rent in force, it may be so;
        # never of a figure the character has stood at, or of what others go for, or of one only the player has named.
        settled = [float(fact.value) for fact in logic.facts if fact.is_number and fact.sayable and names_an_agreement(fact.label)]
        stood = (own, ruling.position_before, *ruling.also_own, *ruling.own_figures)
        named = [value for value in ruling.allowed if not any(same(value, once) for once in settled)]
        agreed = called_agreed(
            text, guard, [value for value in _dedupe([*stood, *named]) if not (ruling.kind == ACCEPT and same(value, own))],
        )
        if agreed is not None:
            return Problem(P_AGREED, f"the reply speaks of {_plain(neg, agreed)} as agreed, and nobody has agreed to it")
    if negotiating and ruling.kind == ACCEPT and still_offers(text):
        return Problem(
            P_REFUSED,
            "the reply holds your offer out, or the deal, as if it were still open; it has just been "
            "taken, and the ruling has you confirm the deal",
        )
    if negotiating and ruling.kind == ACCEPT and says_no_deal(text):
        return Problem(
            P_REFUSED, "the reply speaks as if there were no deal; the player has just agreed to one",
        )
    if negotiating:
        mismatch = _terms_problem(logic, ruling, text, complete=complete) or _added_early(logic, ruling, text)
        if mismatch is not None:
            return mismatch
    if complete and ruling.asks is not None and not _asks_about(text, guard, ruling.asks):
        return Problem(
            P_MISSING,
            f"the reply does not ask whether {format_amount(ruling.asks, guard.unit)} is their offer",
        )
    if (
        complete and ruling.asks_deal is not None and neg is not None
        and not asks_for_deal(text, guard, ruling.asks_deal, nothing=neg.nothing_yet(ruling.asks_deal))
    ):
        return Problem(
            P_MISSING,
            "the reply does not end by asking whether that is a deal, as the ruling tells you to",
        )
    if complete and ruling.speaks_figure and ruling.figure is not None:
        if not figure_said(text, guard, ruling.figure):
            return Problem(
                P_MISSING,
                f"the reply does not state {format_amount(ruling.figure, guard.unit)}, "
                "the figure the ruling calls for",
            )
    if (
        negotiating and neg is not None and ruling.figure is not None
        and ruling.kind in (COUNTER, FINAL, ACCEPT) and not neg.nothing_yet(ruling.figure)
    ):
        # Saying the ruling's figure is not making the ruling's move. "I can't
        # go to $15,000" says it and refuses it; "$15,200 is too low. $15,500
        # is my price" turns down a deal the ledger is about to record. Read
        # of every sentence as it comes: once a refusal is on screen the
        # ledger has the character offering what the player saw it refuse.
        shown = format_amount(ruling.figure, guard.unit)
        doing = "accept" if ruling.kind == ACCEPT else "offer"
        said = figure_said(text, guard, ruling.figure)
        if (
            said
            and not figure_put_forward(text, guard, ruling.figure, pays=_side(neg))
            and not (ruling.kind == ACCEPT and npc_accepts(text))
        ):
            return Problem(
                P_REFUSED, f"the reply turns down {shown}, the figure the ruling has you {doing}"
            )
        before = ruling.position_before
        if (
            ruling.kind != ACCEPT and before is not None and not same(before, ruling.figure)
            and not neg.nothing_yet(before)
            and (stays_at(text, guard, ruling.figure, rising=neg.pays) or says_unchanged(text))
        ):
            return Problem(
                P_STAYS,
                f"the reply speaks of {shown} as where you already stood; you stood at "
                f"{format_amount(before, guard.unit)}, and the ruling has you move to {shown} now",
            )
        if (
            (said or complete) and before is not None
            and not same(before, ruling.figure) and not neg.nothing_yet(before)
        ):
            last = ends_on(text, guard, ruling.figure, before)
            if last is not None and same(last, before):
                return Problem(
                    P_OFFER,
                    f"the reply ends on {format_amount(before, guard.unit)}, where you stood before; "
                    f"the ruling has you {doing} {shown}",
                )
    if (
        complete and negotiating and ruling.kind == ACCEPT
        and not settles(text) and text.strip() != straighten(ruling.fallback).strip()
    ):
        # The scenario's own line for a deal closes it in whatever words it has.
        return Problem(
            P_REFUSED,
            "the reply never says the deal is done; the player has just agreed, and the ruling has you confirm it",
        )
    return None


def _facts_by_name(logic: ScenarioLogic, guard: NumberGuard) -> List[Tuple[str, float]]:
    """The facts the character may give, with what each is called."""
    return [(f.label, float(f.value)) for f in logic.facts if f.is_number and f.sayable and f.unit == guard.unit]


def _last_way(offers: Sequence[Optional[float]]) -> int:
    """Which way the last change among ``offers`` went: 1 up, -1 down, 0 for none."""
    made = [float(value) for value in offers if value is not None]
    for earlier, later in reversed(list(zip(made, made[1:]))):
        if not same(earlier, later):
            return 1 if later > earlier else -1
    return 0


def _wrong_standing(
    logic: ScenarioLogic, guard: NumberGuard, ruling: Ruling, text: str, own: Optional[float]
) -> Optional[Problem]:
    """A claim about the character's own figure, in words alone, that the facts contradict (``compared.py``).

    "$15,000. That's what they go for", of a range that tops out at $14,200;
    "$1,595, and that's lower than your current rent", of a rent of $1,450.
    """
    neg = logic.negotiation
    if neg is None or own is None or neg.nothing_yet(own):
        return None
    figures = price_figures(text, guard)
    before = ruling.position_before
    # While the new figure is still unsaid, a claim may be about the old one.
    mine = [own] if before is None or neg.nothing_yet(before) or any(same(a.value, own) for a in figures) else [own, before]
    paid = next(
        (float(fact.value) for fact in logic.facts if fact.is_number and fact.sayable and fact.unit == guard.unit and names_what_is_paid(fact.label)),
        None,
    )
    found = false_standing(text, figures, own=mine, span=neg.span, paid_now=paid, asked_from=asked_from)
    if found is not None:
        against, figure, said = found
        shown = format_amount(figure, guard.unit)
        if against == "others" and neg.span is not None:
            low, high = neg.span
            return Problem(
                P_RANGE,
                f"the reply puts {shown} {said}; others go for {_plain(neg, low)} to {_plain(neg, high)}, "
                f"and {shown} is {stands_in_range(figure, neg.span)} that range",
            )
        return Problem(
            P_COMPARISON,
            f"the reply says {shown} is {said} what is paid now, {format_amount(paid or 0.0, guard.unit)}; it is not",
        )
    unit = "usd" if guard.unit.startswith("usd") else guard.unit
    stood = ruling.own_figures or tuple(value for value in (before, own) if value is not None)
    rise = false_rise(
        text, [a for a in find_amounts(text, guard.scale) if a.kind in ("money", "bare") and not a.small], own=(*stood, own), paid_now=paid
    )
    if rise is None:
        return None
    return Problem(
        P_DIFFERENCE,
        f"the reply gives a rise of {format_amount(rise.value, unit)}; from the {format_amount(paid or 0.0, guard.unit)} "
        f"paid now to {format_amount(own, guard.unit)} is {format_amount(abs(own - (paid or 0.0)), unit)}",
    )


def _wrongly_named(logic: ScenarioLogic, guard: NumberGuard, text: str) -> List[FactNamed]:
    """The facts ``text`` calls by name and gives a figure that is not theirs."""
    named = facts_named(text, guard, _facts_by_name(logic, guard))
    return [fact for fact in named if not _names(guard, fact.said, fact.value)]


def _side(neg: Negotiation) -> Optional[bool]:
    """Whether the character pays the figure (True) or is paid it (False); None where the scenario does not say."""
    return True if neg.pays else False if neg.paid else None


def _on_terms_early(logic: ScenarioLogic, ruling: Ruling, text: str) -> Optional[Problem]:
    """The terms of a last offer that has not been made, put on the figure that stands: "for eighteen months, $1,552".

    The player would take that figure for what the longer lease gets them,
    and there is an offer still to come for that.
    """
    neg, guard = logic.negotiation, logic.guard
    own = ruling.figure if ruling.figure is not None else ruling.position_before
    words = _held_terms(logic)
    if (
        neg is None or guard is None or neg.final is None or not words or own is None or ruling.also_own
        or ruling.kind not in _BEFORE_THE_LAST or same(own, neg.final.value)
    ):
        return None
    others = _plain_words(neg)
    spoken_of = any(move in neg.final.on for move in ruling.moves if move != OFFER)
    for sentence in split_sentences(text):
        # "How does $1,552 sound for an 18-month lease?" puts it there as well. "Are you asking for...?" does not.
        asked = asks_question(sentence)
        if asks_back(sentence):
            pass
        elif (not asked and whatever_the_terms(sentence)) or puts_on_terms(sentence, words, guard, own, spoken_of, others):
            return Problem(
                P_TERMS, f"the reply puts {format_amount(own, guard.unit)} {neg.final.note}: there is no offer {neg.final.note} yet",
            )
        elif not asked and no_better_on_terms(sentence, words):
            return Problem(
                P_TERMS, f"the reply says that an offer {neg.final.note} would be no other: there is none yet, and you do not know",
            )
        elif not asked and rules_out(sentence, words):
            return Problem(
                P_TERMS, f"the reply rules out an offer {neg.final.note}: there is none yet, and there may be one later",
            )
        spoken_of = spoken_of or phrase_hit(sentence, words)
    return None


def _added_early(logic: ScenarioLogic, ruling: Ruling, text: str) -> Optional[Problem]:
    """What only the last offer adds, given with another figure: "$14,600, with four new tires included"."""
    neg = logic.negotiation
    own = ruling.figure if ruling.figure is not None else ruling.position_before
    if (
        neg is None or neg.final is None or not neg.final.withhold or own is None
        or ruling.last_offered or same(own, neg.final.value)
    ):
        return None
    granted = says_withheld(text, neg.final.withhold, proposed=True, wanted=ruling.wanted)
    if granted is None:
        return None
    # Nothing here says that they are ever to be had: the words go to the model.
    return Problem(P_TERMS, f'the reply gives "{granted}" along with the {neg.label}, and the ruling names no extras: leave it out')


def _terms_at_stake(logic: ScenarioLogic, ruling: Ruling) -> Tuple[Optional[float], Optional[float], bool]:
    """Which figures a last offer's terms are held to in this reply.

    The figure the terms come with, the figure that stands without them,
    and whether the reply has to say the terms whatever else it says: it
    makes the offer, or closes a deal that carries them. (None, None,
    False) where the terms are not in play: no such offer, or it has not
    been made yet.
    """
    if ruling.kind == FINAL and ruling.figure is not None:
        return ruling.figure, ruling.position_before, True
    if ruling.kind == ACCEPT and ruling.figure is not None:
        return (ruling.figure, None, True) if ruling.with_terms else (None, ruling.figure, False)
    if ruling.also_own and ruling.position_before is not None:
        return ruling.position_before, ruling.also_own[0], False
    return None, None, False


def _terms_said(text: str, words: Sequence[str], note: str) -> bool:
    """Whether the character's ``text`` says what a last offer comes with.

    Terms that have a number in them ("on an 18-month lease") are said by
    the number: "an 18-month lease", "for eighteen months", "$1,540 on
    eighteen". "A longer lease" does not say how long, and the player
    would be taking a deal they were told half of. Terms with no number
    are said by any of the scenario's words for them. Never after a
    "not": "but not on an 18-month lease" takes them away.
    """
    counted = counted_in(note)
    if counted:
        return any(count_said(text, numbers, counts) for numbers, counts in counted)
    return phrase_hit(text, words, unless_negated=True)


def _owes_terms(logic: ScenarioLogic, ruling: Ruling, text: str) -> bool:
    """Whether ``text``, as the whole reply, says a last offer's figure and never its terms."""
    words = _held_terms(logic)
    guard = logic.guard
    if not words or guard is None:
        return False
    with_terms, _, always = _terms_at_stake(logic, ruling)
    note = logic.negotiation.final.note if logic.negotiation and logic.negotiation.final else ""
    if with_terms is None or _terms_said(text, words, note):
        return False
    # Holding at two offers, the terms are owed once the figure is put
    # forward again: "my offer stands at $1,540" is half of it.
    return always or figure_offered(text, guard, with_terms)


def _terms_problem(
    logic: ScenarioLogic, ruling: Ruling, text: str, *, complete: bool
) -> Optional[Problem]:
    """A last offer that comes with terms, said without them or on others.

    The figure that only the terms buy ("$1,540 a month, on an 18-month
    lease") is held to them wherever the character says it. Said with the
    words for the other deal ("$1,540 on twelve months works"), or the
    terms said of the figure that stands without them ("on the 18-month
    lease it is $1,552"), the sentence is refused as it is written. A
    reply that makes the offer, repeats it or closes on it and never says
    the terms is refused once it is whole: the player would take a deal
    they were told half of.
    """
    neg, guard = logic.negotiation, logic.guard
    words = _held_terms(logic)
    if neg is None or guard is None or neg.final is None or not words:
        return None
    with_terms, plain, _ = _terms_at_stake(logic, ruling)
    if with_terms is None and plain is None:
        return _on_terms_early(logic, ruling, text)
    note = neg.final.note
    others = _plain_words(neg)
    for sentence in split_sentences(text):
        if asks_question(sentence):
            continue
        if plain is not None and not (with_terms is not None and figure_said(sentence, guard, with_terms)):
            taken_plain = ruling.kind == ACCEPT and ruling.why == WHY_ACCEPTED_PLAIN
            if phrase_with_figure(sentence, words, guard, plain) or (
                taken_plain and phrase_hit(sentence, words, unless_negated=True)
            ):
                return Problem(
                    P_TERMS,
                    f"the reply puts {format_amount(plain, guard.unit)} {note}: those terms "
                    "are not part of that figure",
                )
        if (
            with_terms is not None and others
            and phrase_with_figure(sentence, others, guard, with_terms)
            and not _terms_said(sentence, words, note)
            and not says_no(sentence)
        ):
            return Problem(
                P_TERMS,
                f"the reply offers {format_amount(with_terms, guard.unit)} on other terms than "
                f"it comes with ({note})",
            )
    if complete and with_terms is not None and _owes_terms(logic, ruling, text):
        shown = format_amount(with_terms, guard.unit)
        if figure_said(text, guard, with_terms):
            return Problem(
                P_TERMS, f"the reply says {shown} and never what it comes with ({note}): say the terms"
            )
        return Problem(
            P_TERMS, f"the reply never says {shown}, nor what it comes with ({note}): say both"
        )
    return None


def check_reply(
    logic: ScenarioLogic, ruling: Ruling, text: str, *, complete: bool = False
) -> Optional[str]:
    """Why the character's ``text`` breaks the ruling, in a sentence, or None if it does not."""
    problem = find_problem(logic, ruling, text, complete=complete)
    return problem.text if problem is not None else None


# A reply is written toward a conclusion, and its first sentences lead up to
# it: "You know what? ..." before a concession, "Okay, okay: ..." before giving
# in. When the conclusion is one the ruling does not allow, the lead-in goes
# with it: followed by the ruling's own line it would say two things at once.
_WRONG_WAY_HOLDING = frozenset({P_OFFER, P_CHANGE, P_SPLIT, P_DEAL, P_COMPARISON, P_WITHHELD})
_WRONG_WAY_MOVING = frozenset({P_DEAL, P_COMPARISON, P_WITHHELD})


def _go_on(line: str) -> str:
    """The scenario's ``line`` after a reply's first words: no "¡Muy bien!" follows "¡Perfecto!"."""
    first, *rest = split_sentences(line)
    return "".join(rest).strip() if rest and only_opens(first) else line


def asks_next(ruling: Ruling) -> str:
    """The stage's own question, for a reply that would ask one the player has just answered.

    "" where the turn has something else to say (a bill, what an order leaves
    open, an ending), or where the stage's line asks nothing.
    """
    if ruling.kind != NONE or ruling.stage is None or ruling.closes or ruling.ends is not None or ruling.pending:
        return ""
    if ruling.bill is not None or ruling.questions or not asks_question(ruling.fallback):
        return ""
    return _go_on(ruling.fallback)


def goes_on_with(ruling: Ruling) -> Optional[str]:
    """What a staged reply says in place of a sentence the player has just heard, or None.

    The stage's own question (``asks_next``); on the conversation's last
    turn, the scenario's last line. "" where that line follows the reply
    anyway. None where the turn has nothing to put in the sentence's place,
    so that it stays.
    """
    if ruling.kind != NONE or ruling.bill is not None or ruling.questions:
        return None
    if ruling.closes:
        return "" if ruling.pending else ruling.fallback or None
    return asks_next(ruling) or None


#: The most sentences of a reply that are kept when it is cut down. Only a model that goes round in circles writes more.
MOST_SENTENCES = 40


def _by_its_own_name(logic: ScenarioLogic, guard: NumberGuard, sentence: str) -> str:
    """``sentence`` with a fact's name taken off a figure that is not the fact's: "our current rent of $1,575" is "our rent".

    Only where the name is the bargained figure's own with a word before it
    ("current rent", "sticker price"), so that what is left is English.
    """
    own_name = logic.negotiation.label.lower() if logic.negotiation is not None else ""
    out = by_its_own_price(sentence)
    if out != sentence:
        return out  # "below my listed price", from one that has come down from it
    for named in reversed(_wrongly_named(logic, guard, sentence)):
        if own_name and named.name.endswith(" " + own_name):
            keep = named.end - len(own_name)
            out = out[: named.start] + said_like(out[keep: named.end], out[named.start: named.end]) + out[named.end:]
    return out


def put_right(logic: ScenarioLogic, ruling: Ruling, before: str, sentence: str) -> str:
    """``sentence``, which follows ``before`` in a reply, in words that are true; "" when a few do not make it so.

    What a small model says whatever it is told. With more to give, that it
    has reached its limit: "I can't go below $15,000 on this one" is true of
    the moment, "I can't go below $15,000 right now on this one". On the turn
    it moves, that it stays: "I'm holding firm at $15,000" is "I can do
    $15,000", and "I can't go below $15,000" is "I can come down to $15,000,
    but no lower right now". Its own figure under the name of another: "our current rent of
    $1,575", where the current rent is $1,450, is "our rent of $1,575". And
    an agreement on it that nobody made: "$600 is fair, just what we agreed
    on" is "$600 is fair". The player's figure going the wrong way: "you're
    willing to go a little lower" of a buyer who has gone up is "a little
    higher". And an extra that a refusal still promises: "no new tires unless
    you pay the full price" is "no new tires". Refused, each costs the player
    a second wait, or the character its own words, and the rest of the
    sentence was right. Nothing else is put right here, and what comes out is
    held to the ruling again.
    """
    guard, neg = logic.guard, logic.negotiation
    own = ruling.figure if ruling.figure is not None else ruling.position_before
    if guard is None or own is None or unstuck(sentence) != sentence:
        return ""
    goes, first = (_goes(neg), f"{neg.opening:.0f}") if neg is not None else (0, "")
    said, problem = sentence, find_problem(logic, ruling, before + sentence)
    while problem is not None and problem.code in (P_FACT, P_AGREED, P_WAY, P_TERMS):
        was, said = said, (
            _by_its_own_name(logic, guard, said) if problem.code == P_FACT
            else without_agreement(said) if problem.code == P_AGREED
            else the_right_way(said, ruling.went, goes, asked_from, first) if problem.code == P_WAY
            else without_unless(said)
        )
        problem = find_problem(logic, ruling, before + said)
        if problem is None or said == was:
            return "" if said == was else said
    if problem is None or problem.code not in (P_LIMIT, P_STAYS):
        return ""
    moving, head = ruling.kind in (COUNTER, FINAL), ""
    if moving and not figure_said(straighten(before), guard, own):
        head, said = moved_to(
            said, selling=logic.negotiation is None or logic.negotiation.player_wants == "lower",
            again="right now" in before.lower(),
        )
    if problem.code == P_LIMIT and claims_limit(said):
        now = limit_for_now(said, again="right now" in (before + head).lower())
        if now is None:
            return ""
        if now.points_back is not None:
            # "$13,500 is a solid number, but I can't go below that": of the
            # player's figure, "right now" would read as taking it.
            named = price_figures(straighten(before + head + now.text[: now.points_back]), guard)
            if named and not same(named[-1].value, own):
                return ""
        said = now.text
    said = head + said
    if said == sentence or (moving and not figure_said(straighten(before + said), guard, own)):
        return ""  # "I can't go any lower right now", and then the ruling's line comes down
    return said if find_problem(logic, ruling, before + said) is None else ""


def put_reply_right(
    logic: ScenarioLogic, ruling: Ruling, text: str, mend: Optional[Callable[[str, str], str]] = None
) -> str:
    """``text`` with each sentence ``put_right`` can mend mended, and the others as they are.

    ``mend`` stands in for ``put_right``: from what comes before a sentence and
    the sentence, the words to say for it, or "" to leave it.
    """
    done = ""
    for sentence in split_sentences(text):
        done += (put_right(logic, ruling, done, sentence) if mend is None else mend(done, sentence)) or sentence
    return done


def keep_obedient(logic: ScenarioLogic, ruling: Ruling, text: str) -> str:
    """The sentences of ``text``, from its start, that are worth keeping.

    Everything up to the first sentence that breaks the ruling: what follows
    a broken sentence leans on it ("I could do fourteen two. That's with the
    tires."), so it goes too. Nothing at all when the reply was written
    toward the wrong conclusion: a concession or a yes when the ruling holds,
    a yes when the ruling only moves a step, or a refusal to move when the
    ruling moves.
    """
    parts: List[str] = []
    problem: Optional[Problem] = None
    text = unstuck(text)  # what is kept of a reply that got stuck is its beginning
    for sentence in split_sentences(text)[:MOST_SENTENCES]:
        problem = find_problem(logic, ruling, "".join(parts) + sentence)
        if problem is not None:
            if problem.earlier:
                parts = parts[:-1]  # "¡Una napolitana! ¿Algo más?"
            break
        parts.append(sentence)
    kept = "".join(parts)
    moving = ruling.kind in (COUNTER, FINAL)
    if problem is None and ruling.kind == ACCEPT and ruling.figure is not None and logic.guard is not None:
        # The whole reply obeys, and closes at another figure: "Sold! $15,500
        # it is." when the deal is at $15,200. The ruling's line after it
        # would name a second price for the same deal.
        said = straighten(kept)
        before = ruling.position_before
        if (
            before is not None and not same(before, ruling.figure)
            and not figure_said(said, logic.guard, ruling.figure)
            and figure_said(said, logic.guard, before)
        ):
            return ""
    if problem is not None:
        if problem.code in (_WRONG_WAY_MOVING if moving else _WRONG_WAY_HOLDING):
            return ""
        if moving and problem.code == P_REFUSED and (stands_firm(kept) or says_no(kept)):
            return ""  # "That's more than I can do", before the figure it then refuses
        if moving and problem.code in (P_LIMIT, P_STAYS) and only_opens(kept) and says_no(kept):
            return ""  # "No. I'm not moving."
    elif moving and ruling.figure is not None and logic.guard is not None:
        # The whole reply obeys, and never makes the move: it restates the
        # old figure or digs in. The ruling's line after it would contradict it.
        guard = logic.guard
        if not figure_said(straighten(kept), guard, ruling.figure):
            restated = ruling.position_before is not None and figure_said(
                straighten(kept), guard, ruling.position_before
            )
            if restated or stands_firm(kept):
                return ""
    if problem is not None and ruling.kind == NONE and ruling.fallback and not ruling.pending and only_opens(kept):
        return ""  # "¡Perfecto!" and nothing after it answers nobody
    return kept.rstrip()


def closing_words(logic: ScenarioLogic, ruling: Ruling, kept: str, *, cut: bool = False) -> str:
    """What the engine adds after ``kept``, the part of a reply that obeyed (``_closing_words``)."""
    return not_again(kept, _closing_words(logic, ruling, kept, cut=cut))


def _closing_words(logic: ScenarioLogic, ruling: Ruling, kept: str, *, cut: bool = False) -> str:
    """What the engine adds after ``kept``, the part of a reply that obeyed.

    The ruling's own line when nothing is left of the reply; when the reply
    was to state a figure, or to ask what an order leaves open, and what is
    left does not; and, for a reply that was ``cut`` short while the
    character was holding, when what is left does not say where it stands. A
    staged reply cut short in a stage that holds something back gets the
    stage's line: what was cut was most likely the grant, and the line says
    what the character does instead. "" when ``kept`` does the ruling's work.
    """
    if not ruling.fallback:
        return ""
    kept = unstuck(straighten(kept))
    if not kept.strip():
        return ruling.fallback
    guard = logic.guard
    if ruling.kind == NONE:
        owed = _owed_questions(logic, ruling, kept)
        if ruling.bill is not None and guard is not None and not figure_said(kept, guard, ruling.bill):
            # The reply owes the total: the scenario's own line gives it.
            owed.insert(0, ruling.bill_line or ruling.fallback)
        if owed or ruling.bill is not None:
            return " ".join(owed)
        if cut and not ruling.pending and only_opens(kept):
            return _go_on(ruling.fallback)
        if cut and ruling.on_bill is not None and not asks_question(kept):
            # At a counter the reply goes on as the scenario does: "¿Algo más?"
            return asks_next(ruling)
        return ruling.fallback if cut and ruling.withheld else ""
    if guard is None:
        return ""
    neg = logic.negotiation
    if neg is not None and _owes_terms(logic, ruling, kept):
        # The figure is said, and what it comes with is not. The offer
        # just made is finished with both offers side by side; any other
        # reply with the ruling's own line, which says the terms.
        if (
            ruling.kind == FINAL and ruling.figure is not None and ruling.position_before is not None
            and figure_said(kept, guard, ruling.figure)
        ):
            return _choice_line(neg, price=ruling.figure, plain=ruling.position_before)
        return ruling.fallback
    if ruling.speaks_figure and ruling.figure is not None:
        if not figure_said(kept, guard, ruling.figure):
            return ruling.fallback
        # The deal is named, and nothing says it is done: the ruling's line
        # says so, without naming the figure a second time.
        return _after_figure(ruling.fallback, guard) if ruling.kind == ACCEPT and not settles(kept) else ""
    if ruling.kind == ACCEPT and not settles(kept):
        # A deal at nothing (the extra work folded in for free): there is no
        # figure to say, and the reply still owes the word that it is done.
        return ruling.fallback
    if ruling.asks is not None and not _asks_about(kept, guard, ruling.asks):
        # The reply owes the question. With where the character stands
        # already said, the question alone; otherwise the whole line.
        stands = ruling.position_before is not None and figure_said(kept, guard, ruling.position_before)
        return ruling.question if stands or not cut else ruling.fallback
    if ruling.asks_deal is not None and neg is not None and not asks_for_deal(
        kept, guard, ruling.asks_deal, nothing=neg.nothing_yet(ruling.asks_deal)
    ):
        # The reply owes the question, and the question says the figure.
        return ruling.question
    if not cut:
        return ""
    if ruling.position_before is not None and figure_said(kept, guard, ruling.position_before):
        return ""
    if ruling.stands and neg is not None and neg.span is not None and all(figure_said(kept, guard, end) for end in neg.span):
        return ruling.stands
    return ruling.fallback


def closing_note(logic: ScenarioLogic, ruling: Ruling, state: LogicState, ending: str) -> str:
    """How the model is told to close a conversation that ends in ``ending``, where the rules know better.

    A negotiation can end as a failure on a deal (the player paid too much),
    which is no failure of the character's: told only that it had not gone
    the player's way, it was sorry no deal was made. "" where how it ended
    says it all.
    """
    neg = logic.negotiation
    if neg is None or ruling.kind == NONE:
        return ""
    if state.agreed is not None:
        if neg.nothing_yet(state.agreed):
            return f"The two of you have agreed, for no {neg.label} at all: close on that as done, and name no figure."
        terms = f", {neg.final.note}" if ruling.with_terms and neg.final is not None and neg.final.note else ""
        return (
            f"The two of you have a deal at {_fmt(neg, state.agreed)}{terms}: close on that as done, "
            "and name no other figure."
        )
    how = "Time is up, and nothing is agreed" if ending == "timeout" else "It ends here, and nothing is agreed"
    stands = (
        f"you have offered no {neg.label}" if state.position is None or neg.nothing_yet(state.position)
        else f"your {neg.label} is still {_fmt(neg, state.position)}"
    )
    return (
        f"{how}: {stands}. Close it politely and in character. Agree to nothing, make no new offer, and do not "
        "speak as if they had taken yours."
    )


def keep_closing(logic: ScenarioLogic, ruling: Ruling, said: str, line: str) -> Tuple[str, str]:
    """The sentences of ``line``, which the character adds to ``said`` to close, that the ruling allows.

    And why the first that it does not allow is left out, or "". A closing
    line is written with the conversation over, and nothing in it can be
    taken up again: "Okay, deal. $13,200 it is" would leave the player with
    a deal the ledger does not have.
    """
    # A reply that is out of step itself is no measure of what follows it.
    before = straighten(said).rstrip()
    if before and find_problem(logic, ruling, before) is not None:
        before = ""
    negotiating = logic.negotiation is not None and ruling.kind != NONE
    kept, why = "", ""
    for sentence in split_sentences(line):
        text = f"{kept.rstrip()} {sentence.strip()}".strip()
        problem = find_problem(logic, ruling, f"{before} {text}".strip())
        if problem is None and negotiating and ruling.kind != ACCEPT and takes_deal_as_made(sentence):
            problem = Problem(P_DEAL, "the closing line speaks of a deal, and none was made")
        if problem is None:
            kept = text
        elif not why:
            why = problem.text
    return kept, why


def _after_figure(line: str, guard: NumberGuard) -> str:
    """The ruling's ``line`` past the sentences that open it with the figure, or all of it."""
    sentences = split_sentences(line)
    while len(sentences) > 1 and price_figures(sentences[0], guard):
        sentences = sentences[1:]
    return "".join(sentences).strip()


def _deal_asked_of_one(text: str, guard: NumberGuard, figures: Sequence[float]) -> Optional[float]:
    """The one of ``figures`` the reply's last sentence asks the player to take, if it is one.

    The question says that figure and no other. One that says none ("Do
    we have a deal?") is not counted from the sentence before it here:
    with two offers standing, the last one said is not the one asked for.
    """
    sentences = [part for part in split_sentences(straighten(text)) if part.strip()]
    if not sentences:
        return None
    asked = [value for value in figures if asks_for_deal(sentences[-1], guard, value)]
    return asked[0] if len(asked) == 1 else None


def has_own_answer(logic: ScenarioLogic, ruling: Ruling) -> bool:
    """Whether the ruling's line is the scenario's own answer to just this: an ask that is not earned yet (``unmet_line``).

    Where a reply gives in to it, a second try by the model costs the player
    a wait, and is as likely to give in again.
    """
    return bool(ruling.missing) and ruling.stage is not None and bool(logic.stages[ruling.stage].unmet_lines)


def repair_reply(logic: ScenarioLogic, ruling: Ruling, text: str) -> str:
    """``text`` made to obey the ruling, keeping as much of it as is worth keeping.

    The sentences that obey, then the ruling's own line where the reply still
    owes a figure or a question. The result always passes ``check_reply``: if
    what was kept somehow does not, the ruling's line stands alone. "" only
    when the ruling has no line of its own and nothing of the reply could be
    kept.
    """
    kept = keep_obedient(logic, ruling, text)
    tail = closing_words(logic, ruling, kept, cut=kept != text.strip())
    out = f"{kept} {tail}".strip() if tail else kept
    if out and find_problem(logic, ruling, out, complete=True) is None:
        return out
    return ruling.fallback


def lint_lines(logic: ScenarioLogic) -> List[str]:
    """Why the engine's own lines for this scenario would fail its own check, if any would.

    Each wording of each line is filled in with figures from the scenario
    and read back by the same check the model's replies get. A line that
    fails it could never be used: "{price} and it's yours" as the line for
    holding firm closes a deal the ruling forbids, and a stage's line that
    quotes a figure the scenario never states would be thrown away in turn.
    """
    problems: List[str] = []
    guard = logic.guard
    facts = _sayable_facts(logic)
    for stage in logic.stages:
        for key, own in (("line", stage.lines), ("unmet_line", stage.unmet_lines)):
            for index, text in enumerate(own):
                ruling = Ruling(turn=1, kind=NONE, allowed=_dedupe(facts), withheld=stage.withhold, never=stage.never_says)
                problem = check_reply(logic, ruling, text, complete=True)
                if problem is not None:
                    problems.append(f"stages.{stage.id}.{key}[{index}] ({text!r}): {problem}")
    for ending, closing in logic.closing_lines.items():
        for index, text in enumerate(closing):
            problem = check_reply(
                logic, Ruling(turn=1, kind=NONE, allowed=_dedupe(facts), ends=ending, closes=True),
                text, complete=True,
            )
            if problem is not None:
                problems.append(f"endings.{ending}.line[{index}] ({text!r}): {problem}")
    if logic.numbers is not None:
        for index, text in enumerate(logic.numbers.fallback):
            problem = check_reply(
                logic, Ruling(turn=1, kind=NONE, allowed=_dedupe(facts)), text, complete=True
            )
            if problem is not None:
                problems.append(f"numbers.fallback[{index}] ({text!r}): {problem}")
    problems.extend(_lint_questions(logic, facts))
    problems.extend(_lint_sums(logic, facts))
    neg = logic.negotiation
    if neg is None or guard is None:
        return problems
    step = neg.ladder[0] if neg.ladder else neg.opening
    # A character that opens at nothing says these lines once it has a
    # figure on the table: its first step stands in for the opening.
    opening = neg.opening if neg.opening != 0 else step
    if neg.opening == 0:
        for index, text in enumerate(nothing_variants(neg)):
            ruling = Ruling(
                turn=1, kind=HOLD, position_before=0.0, allowed=_dedupe(facts), forbid_accept=True,
            )
            # A character that offers nothing says there is nothing: that is
            # its position, and no claim about how far it can go.
            problem = check_reply(logic, ruling, text, complete=True)
            if problem is None and price_figures(text, guard):
                problem = "the line states a figure, and the character has offered none"
            if problem is not None:
                problems.append(f"lines.nothing[{index}] ({text!r}): {problem}")
    last = neg.final.value if neg.final is not None else (neg.ladder[-1] if neg.ladder else opening)
    # An offer the character would refuse: past its limit when it has one.
    refused = neg.lowball if neg.lowball is not None else (
        neg.limit if neg.limit is not None else last
    )
    cases = {
        HOLD: (opening, None, opening),
        LOWBALL: (opening, None, opening),
        COUNTER: (step, step, opening),
        FINAL: (last, last, step),
        HOLD_FINAL: (last, None, last),
        ACCEPT: (step, step, opening),
    }
    for kind, (price, figure, position) in cases.items():
        for index, template in enumerate(line_variants(neg, kind)):
            note = (
                f", {neg.final.note}"
                if kind in (FINAL, HOLD_FINAL) and neg.final and neg.final.note else ""
            )
            text = template.format(
                price=_fmt(neg, price), offer=_fmt(neg, refused), label=neg.label, note=note,
            )
            ruling = Ruling(
                turn=1, kind=kind, figure=figure, position_before=position,
                offer=Offer(value=refused, text=_fmt(neg, refused), how="offer"),
                allowed=_dedupe([price, position, refused, *facts]),
                forbid_accept=kind != ACCEPT,
                # A line used while there is more to give may not say there
                # is none: the first step is not the last unless it is the
                # only one.
                more_to_give=(
                    kind in (HOLD, LOWBALL) and (bool(neg.ladder) or neg.final is not None)
                ) or (kind == COUNTER and (len(neg.ladder) > 1 or neg.final is not None)),
            )
            problem = check_reply(logic, ruling, text, complete=True)
            if problem is None and kind not in _SPEAKS_FIGURE and not figure_said(text, guard, price):
                # Holding lines are also what the engine adds to a reply it had to cut.
                problem = f"the line does not state {_fmt(neg, price)}"
            if problem is not None:
                problems.append(f"lines.{kind}[{index}] ({text!r}): {problem}")
    if neg.span is not None:
        # The answer to a question about the market, from wherever the character may stand.
        for index in range(len(market_variants(neg))):
            for at in _dedupe([opening, *neg.ladder, last]):
                text = _market_line(neg, neg.span, price=at, variant=index)
                ruling = Ruling(
                    turn=1, kind=HOLD, position_before=at, allowed=_dedupe([at, *neg.span, *facts]),
                    forbid_accept=True, more_to_give=True,
                )
                problem = check_reply(logic, ruling, text, complete=True)
                if problem is None and not all(figure_said(text, guard, value) for value in (at, *neg.span)):
                    problem = "the line does not state the range and the character's figure"
                if problem is not None:
                    problems.append(f"lines.market[{index}] ({text!r}): {problem}")
                    break
    if neg.final is not None and neg.final.withhold and not phrase_hit(neg.final.note, neg.final.withhold):
        problems.append(
            f"final.withhold ({', '.join(neg.final.withhold)}): none of these is in the note ({neg.final.note!r}), "
            "which is how the offer's own lines say what it adds"
        )
    if neg.final is not None and neg.final.terms and not phrase_hit(
        neg.final.note, _held_terms(logic)
    ):
        # The note is how the scenario's own lines say the terms: listed
        # in other words, no line of its own could pass the check.
        problems.append(
            f"final.terms ({', '.join(neg.final.terms)}): none of these words is in the note "
            f"({neg.final.note!r}), which is how the offer's own lines say the terms"
        )
    elif neg.final is not None and _held_terms(logic):
        # A deal on the last offer carries its terms, and the line that
        # closes it has to say them: "{price}{note}".
        for index in range(len(line_variants(neg, ACCEPT))):
            text = _line(neg, ACCEPT, price=last, offer=None, variant=index, with_terms=True)
            ruling = Ruling(
                turn=1, kind=ACCEPT, figure=last, position_before=last, with_terms=True,
                allowed=_dedupe([last, step, *facts]),
            )
            problem = check_reply(logic, ruling, text, complete=True)
            if problem is not None:
                problems.append(f"lines.{ACCEPT}[{index}] ({text!r}): {problem}")
    if neg.final is not None and neg.final.conditional:
        # The line that states both standing offers, with and without the question.
        for index in range(len(choice_variants(neg))):
            for ask in (False, True):
                text = _choice_line(neg, price=last, plain=step, variant=index, ask=ask)
                ruling = Ruling(
                    turn=1, kind=HOLD_FINAL, position_before=last, also_own=(step,),
                    allowed=_dedupe([last, step, *facts]), forbid_accept=True,
                )
                problem = check_reply(logic, ruling, text, complete=True)
                if problem is None and not (
                    figure_said(text, guard, last) and figure_said(text, guard, step)
                ):
                    problem = "the line does not state both figures"
                if problem is not None:
                    problems.append(f"lines.choice[{index}] ({text!r}): {problem}")
                    break
    return problems


def _lint_questions(logic: ScenarioLogic, facts: Sequence[float]) -> List[str]:
    """Why the scenario's own questions about an order would not be known for what they ask, if any would not."""
    order = logic.order
    if order is None:
        return []
    problems: List[str] = []
    shared = [family.members for family in families(order)]
    several = [*shared, tuple(item.id for item in order.items[:2])]
    each = [*shared, *((item.id,) for item in order.items)]
    reasons = {why.replace(" ", "_"): why for why in (*_NOT_ADDED, NOT_ON_MENU)}
    for key, wordings in order.questions:
        why = reasons[key]
        if why == NOT_ON_MENU:
            problems.extend(_lint_absent(logic, facts, wordings))
            continue
        about = {WHICH: several, WHICH_OFF: shared}.get(why, each)
        for index in range(len(wordings)):
            for items in about:
                text = order.question(why, _called(order, items, why in (HOW_MANY, IN_PLACE)), index)
                ruling = Ruling(
                    turn=1, kind=NONE, allowed=_dedupe([*facts, *(item.price for item in order.items)]),
                    unclear=tuple((item_id, why) for item_id in items), questions=((why, items, text),),
                )
                problem = check_reply(logic, ruling, text, complete=True)
                if problem is not None:
                    problems.append(f"order.lines.{key}[{index}] ({text!r}): {problem}")
                    break
    return problems


def _lint_absent(logic: ScenarioLogic, facts: Sequence[float], wordings: Sequence[str]) -> List[str]:
    """Why the scenario's own way of saying that there is none of something would not be known for that, if it would not."""
    problems: List[str] = []
    if logic.order is None:
        return problems
    for index in range(len(wordings)):
        for item, _ in missing(logic.order)[:3]:
            text = logic.order.question(NOT_ON_MENU, [item.label], index)
            ruling = Ruling(
                turn=1, kind=NONE, allowed=_dedupe(facts), on_bill=(), absent=(item,), questions=((NOT_ON_MENU, (item.id,), text),),
            )
            problem = check_reply(logic, ruling, text, complete=True)
            if problem is not None:
                problems.append(f"order.lines.not_on_menu[{index}] ({text!r}): {problem}")
                break
    return problems


def _lint_sums(logic: ScenarioLogic, facts: Sequence[float]) -> List[str]:
    """Why the scenario's own lines for what an order comes to would not be used, if any would not."""
    order = logic.order
    if order is None:
        return []
    problems: List[str] = []
    prices = [item.price for item in order.items]
    # Two of each thing in turn, and one each of the first two.
    orders = [*(((item.id, 2),) for item in order.items), tuple((item.id, 1) for item in order.items[:2])]
    for key, wordings in (("bill", order.bill_lines), ("price", order.price_lines)):
        for index, wording in enumerate(wordings):
            for counts in orders:
                total = order.total(dict(counts))
                text = wording.replace("{total}", format_amount(total, order.unit))
                rows = tuple((item, count, order.total({item.id: count})) for item in order.items for id_, count in counts if id_ == item.id)
                ruling = Ruling(turn=1, kind=NONE, allowed=_dedupe([*facts, *prices, total]))
                ruling = replace(ruling, bill=total, on_bill=counts) if key == "bill" else replace(
                    ruling, on_bill=(), inquires=counts, talk=tuple(id_ for id_, _ in counts), quote=Quote(rows, total),
                )
                problem = check_reply(logic, ruling, text, complete=True)
                if problem is not None:
                    problems.append(f"order.lines.{key}[{index}] ({text!r}): {problem}")
                    break
    return problems


def states_figure(logic: ScenarioLogic, ruling: Ruling, text: str) -> bool:
    """Whether ``text`` says the figure the ruling calls for (True when it calls for none)."""
    guard = logic.guard
    if guard is None or not ruling.speaks_figure or ruling.figure is None:
        return True
    return figure_said(straighten(text), guard, ruling.figure)


def _tier_for(neg: Negotiation, agreed: float) -> Optional[Tier]:
    for tier in neg.tiers:
        if tier.at_or_better is None or neg.at_least_as_good_for_player(agreed, tier.at_or_better):
            return tier
    return None


def _clamp(value: float) -> int:
    return int(max(0, min(100, round(value))))


def derived_variables(logic: ScenarioLogic, state: LogicState) -> Dict[str, int]:
    """The values of the state variables the logic drives, from the ledger."""
    neg = logic.negotiation
    if neg is None:
        return _record_meters(logic, state)
    if state.position is None:
        return {}
    out: Dict[str, int] = {}
    for name, formula in neg.meters.items():
        if formula == "conceded":
            out[name] = _clamp(100.0 * _share_conceded(neg, state.position))
        elif formula == "gap_closed":
            if state.agreed is not None:
                out[name] = 100
            elif state.best_offer is None or not state.first_gap:
                out[name] = 0
            else:
                # What is still between them. An offer that has passed the
                # character's figure leaves nothing: the gap is closed.
                gap = max(0.0, -neg.sign * (state.position - state.best_offer))
                out[name] = min(95, _clamp(100.0 * (1.0 - gap / state.first_gap)))
    return out


def _share_conceded(neg: Negotiation, position: float) -> float:
    """The share of its steps the character has taken to stand at ``position``.

    Counted in steps, never in money. The player sees this meter and
    knows what the character has come down by, so a meter that read the
    share of the *distance* covered would hand over the last figure:
    $600 conceded at a reading of 30 is a limit of $2,000, to the dollar.
    A step is a step whatever its size, and says nothing of the sizes to
    come. A figure between two steps (the character met the player's
    own offer) counts as half of the next one.
    """
    rungs = [*neg.ladder, *([neg.final.value] if neg.final is not None else [])]
    if not rungs:
        return 0.0 if same(position, neg.opening) else 1.0
    reached = sum(1 for rung in rungs if neg.at_least_as_good_for_player(position, rung))
    if reached >= len(rungs):
        return 1.0
    stood = rungs[reached - 1] if reached else neg.opening
    part = 0.5 if neg.better_for_player(position, stood) else 0.0
    return (reached + part) / len(rungs)


def _record_meters(logic: ScenarioLogic, state: LogicState) -> Dict[str, int]:
    """The meters of a conversation with no negotiation: its stages and moves, counted."""
    out: Dict[str, int] = {}
    total = len(logic.stages)
    # The stages before the one being played are complete; all of them once
    # the last one is.
    done = total if state.stages_done else min(state.stage, total)
    for name, meter in logic.meters.items():
        if meter.kind == METER_STAGES:
            out[name] = _clamp(100.0 * done / total) if total else 0
        elif meter.kind == METER_SOME_STAGES:
            ids = [s.id for s in logic.stages]
            reached = sum(1 for stage_id in meter.stages if ids.index(stage_id) < done)
            out[name] = _clamp(100.0 * reached / len(meter.stages))
        elif meter.kind == METER_MOVE and meter.move is not None:
            out[name] = _clamp(100.0 * min(state.count(meter.move), meter.of) / meter.of)
        elif meter.kind == METER_COUNT and meter.move is not None:
            # A tally, not a share: "times the player asked Rosa to repeat".
            out[name] = state.count(meter.move)
        elif meter.kind == METER_REQUIRED:
            needs = logic.success_requires
            share = sum(min(state.count(r.move), r.at_least) / r.at_least for r in needs)
            out[name] = _clamp(100.0 * share / len(needs)) if needs else 0
    return out


def _bills_unasked(logic: ScenarioLogic, ruling: Ruling, state: LogicState, npc_text: str) -> bool:
    """Whether the character's reply gave the bill of its own accord, to a line that orders nothing and asks no price.

    "Nada más, gracias." "Son 5,40 €, por favor.": from there on the customer
    is paying, whichever words they asked for it with.
    """
    order, guard = logic.order, logic.guard
    if order is None or guard is None or order.bill_on is None or state.billed or not state.tab or ruling.ends is not None:
        return False
    if ruling.closes or ruling.pending or ruling.ordered or ruling.cancelled or ruling.unclear or ruling.absent or ruling.quote is not None:
        return False
    return not ruling.inquires and gives_total(order, npc_text, guard, state.tab)


def finish_turn(
    logic: ScenarioLogic,
    state: LogicState,
    ruling: Ruling,
    npc_text: str,
    model_moves: Optional[Sequence[Any]] = None,
    turn: Optional[int] = None,
) -> TurnLogic:
    """Commit a turn: the state it leaves, the moves made, the ending if any."""
    turn_number = ruling.turn if turn is None else turn
    npc_text = unstuck(straighten(npc_text))
    new = LogicState.from_dict(state.to_dict())
    stage_at_start = new.stage

    # Moves: what code found, then what the model reported of the moves it is
    # asked about. An id the scenario does not ask the model for is dropped:
    # the model cannot award a move code is responsible for.
    reportable = {m.id for m in logic.model_moves}
    made: List[str] = list(ruling.moves)
    # A line that only asked to hear it again answered nothing: no move the
    # model judges is taken from it. Nor from a hello or a moment to think.
    for move_id in (() if ruling.again or ruling.waits in (GREETS, THINKS) else model_moves or ()):
        if isinstance(move_id, str) and move_id in reportable and move_id not in made:
            made.append(move_id)
    for move_id in made:
        turns = new.moves.setdefault(move_id, [])
        if turn_number not in turns:
            turns.append(turn_number)

    ending: Optional[str] = None
    unasked = False  # whether the reply gave the bill without being asked for it
    row: Dict[str, Any] = {"turn": turn_number, "moves": list(made)}

    neg = logic.negotiation
    guard = logic.guard
    if logic.numbers is not None:
        # What the player has said may be said back for the rest of the
        # conversation: "so where does the $98,000 come from?", two turns on.
        for value in ruling.said:
            if not any(same(value, v) for v in new.heard):
                new.heard.append(value)
    if neg is not None and new.position is not None and guard is not None and ruling.kind != NONE:
        if ruling.offer is not None:
            offer_value = ruling.offer.value
            # A figure past the character's own is a slip, not an offer: it is
            # heard, and it counts for nothing in the ledger.
            if ruling.why != WHY_OVERBID:
                new.last_offer = offer_value
                if ruling.kind != LOWBALL:
                    if new.first_gap is None:
                        new.first_gap = abs(new.position - offer_value) or 1.0
                    if new.best_offer is None or neg.better_for_player(new.best_offer, offer_value):
                        new.best_offer = offer_value
            if not any(same(offer_value, v) for v in new.heard):
                new.heard.append(offer_value)
            row["offer"] = offer_value
            row["offer_how"] = ruling.offer.how
        if ruling.named is not None:
            # A figure that came up without being offered. It is on the table
            # to be talked about, and counts for nothing in the ledger: it is
            # no offer made, so one put forward after it is not "going
            # backwards", and it earned nothing.
            if not any(same(ruling.named, v) for v in new.heard):
                new.heard.append(ruling.named)
            row["named"] = ruling.named
            if ruling.named_total is not None:
                row["named_total"] = ruling.named_total
            if ruling.attached:
                row["attached"] = True
            if ruling.asks is not None and _asks_about(npc_text, guard, ruling.asks):
                # The question was put: a yes to it next turn is the offer.
                row["asked_offer"] = ruling.asks
        # Every figure the player said stays on the table to be talked about:
        # "you said your budget was $12,500", two turns on.
        for value in ruling.said:
            if not any(same(value, v) for v in new.heard):
                new.heard.append(value)
        # The ledger follows what was said, not what was ruled: a step the
        # character never voiced was never conceded.
        said_figure = ruling.figure is not None and figure_said(npc_text, guard, ruling.figure)
        if ruling.kind == ACCEPT and ruling.figure is not None:
            new.agreed = ruling.figure
            new.position = ruling.figure
        elif ruling.kind == COUNTER and ruling.figure is not None and said_figure:
            new.position = ruling.figure
            new.steps += 1
        elif ruling.kind == FINAL and ruling.figure is not None and said_figure:
            if neg.final is not None and neg.final.conditional:
                # The figure before it stays on offer without the terms.
                new.plain_position = new.position
            new.position = ruling.figure
            new.final_offered = True
        if ruling.kind in (COUNTER, FINAL) and said_figure:
            if ruling.earned_by and ruling.earned_by != OFFER and ruling.earned_by not in new.spent:
                new.spent.append(ruling.earned_by)
        unvoiced = ruling.kind in (COUNTER, FINAL) and ruling.earned_by == OFFER and not said_figure
        if ruling.offer is not None and ruling.offer_is_new and not unvoiced:
            # The offer has counted; the next one is measured from here.
            new.anchor_offer = ruling.offer.value
        if not any(same(new.position, v) for v in new.spoken):
            new.spoken.append(new.position)
        row["ruling"] = ruling.kind
        row["why"] = ruling.why
        row["earned_by"] = ruling.earned_by
        row["position"] = new.position
        if ruling.with_terms:
            row["with_terms"] = True
        if ruling.meets and ruling.kind in (COUNTER, FINAL):
            row["met"] = True
        if (
            ruling.kind == ACCEPT and ruling.offer is not None
            and ruling.position_before is not None
            and same(ruling.offer.value, ruling.position_before)
        ):
            # The character's own figure, said back: taken, not bid.
            row["took_standing"] = True
        if ruling.also_own:
            row["plain"] = ruling.also_own[0]
        row["said"] = bool(said_figure) if ruling.speaks_figure else None
        if ruling.answers_deal:
            row["answered_deal"] = True
        if ruling.kind != ACCEPT:
            # A question that asks for the deal at the character's figure,
            # put because the ruling called for it or of the character's own
            # accord: a plain yes to it next turn is the deal.
            deal_at = ruling.asks_deal
            if deal_at is None and ruling.asks is None and not ruling.also_own:
                deal_at = new.position
            if deal_at is not None and asks_for_deal(
                npc_text, guard, deal_at, nothing=neg.nothing_yet(deal_at)
            ):
                row["asked_deal"] = deal_at
            elif deal_at is None and ruling.asks is None and ruling.also_own:
                # Two offers stand, and the character asked for one of them
                # of its own accord. The question itself has to say which:
                # "Do we have a deal?" after both were said asks for neither.
                asked_of = _deal_asked_of_one(npc_text, guard, (new.position, *ruling.also_own))
                if asked_of is not None:
                    row["asked_deal"] = asked_of
            if ruling.asks_deal_after:
                row["deal_after"] = ruling.asks_deal_after
                if ruling.attached:
                    row["attached"] = True
        if new.agreed is not None:
            tier = _tier_for(neg, new.agreed)
            ending = tier.ending if tier is not None else "success"
            new.outcome = {
                "id": tier.id if tier else "deal",
                "label": tier.label if tier else "Deal agreed",
                "text": tier.text if tier else "",
                "ending": ending,
                "agreed": new.agreed,
            }
            if ruling.with_terms and neg.final is not None and neg.final.note:
                new.outcome["terms"] = neg.final.note

    if logic.order is not None:
        npc_text = in_full(logic.order, npc_text, [item for item in ruling.mentioned if not state.tab.get(item)], asked=ruling.kinds)
        for item_id, count in ruling.cancelled:
            left = new.tab.get(item_id, 0) - count
            if left > 0:
                new.tab[item_id] = left
            else:
                new.tab.pop(item_id, None)
        for item_id, count in ruling.ordered:
            new.tab[item_id] = new.tab.get(item_id, 0) + count
        new.sorts = {item_id: dict(by) for item_id, by in ruling.sorts if new.tab.get(item_id) == sum(dict(by).values())}
        # What the reply asks about, against the bill as it now stands: a
        # question about what is on it offers nothing new.
        asked = read_asked(
            logic.order, npc_text, new.tab, ruling.mentioned, ruling.choosing, ruling.unclear, ruling.placing,
            ruling.inquires,
        )
        new.offered, new.checked = asked.offered, asked.checked
        new.dropping, new.counting, new.placing = asked.dropping, asked.counting, asked.placing
        new.together, new.between, new.amounts = asked.together, asked.between, asked.so_many
        new.how = asked.how if asked.offered is not None else ()
        new.aside = asked.aside
        new.asks_for = asks_for(npc_text)
        new.about = (*_all_of(logic.order, ruling.mentioned), *items_in(logic.order, npc_text)) or state.about
        new.not_there = tuple(dict.fromkeys((*ruling.kinds, *(item.id for item in ruling.absent))))
        offers = {item for item in (asked.offered, *asked.together, *asked.between) if item is not None}
        new.at_hand = _left_at_hand(logic.order, new.tab, ruling, npc_text, state.at_hand, offers)
        # "¿Tienes cruasanes?" "Sí, y también napolitanas.": "uno" may be either.
        wondered = any(not new.tab.get(item) for item, _ in ruling.inquires)
        new.put_forward = put_forward(logic.order, npc_text, new.tab) if not (new.at_hand or wondered) else ()
        new.at_hand_asked = is_question((split_sentences(straighten(npc_text)) or [""])[-1])
        new.tried = ruling.ordered if ruling.tries else ()
        new.at_hand_ordered = bool(new.at_hand) and ruling.like_an_order
        new.at_hand_goes_on = bool(new.at_hand) and goes_on(npc_text)
        only = ruling.ordered[0][0] if len(ruling.ordered) == 1 and not (ruling.cancelled or ruling.unclear or ruling.absent) else None
        settled = not (asked.offered or asked.dropping or asked.counting or asked.placing or asked.together or asked.between or asked.choosing)
        new.latest = only if only is not None and settled and stays_with(logic.order, npc_text, only) else None
        # "Un café" waits for its answer. One from an earlier line is let go
        # once the character stops asking.
        waits = ruling.choosing is not None and (
            ruling.choosing != state.choosing or ruling.choosing[0] in ruling.mentioned
        )
        new.choosing = asked.choosing or (ruling.choosing if waits else None)
        if ruling.cancelled:
            row["cancelled"] = [[item_id, count] for item_id, count in ruling.cancelled]
        if ruling.ordered:
            row["ordered"] = [[item_id, count] for item_id, count in ruling.ordered]
        if ruling.bill is not None:
            new.billed = True
            row["bill"] = ruling.bill
            row["bill_said"] = bool(guard is not None and figure_said(npc_text, guard, ruling.bill))
        elif guard is not None and _bills_unasked(logic, ruling, new, npc_text):
            unasked = new.billed = True
            row["bill"], row["bill_said"] = logic.order.total(new.tab), True

    new.yes_makes, new.no_makes = moves_asked(logic, npc_text), moves_asked(logic, npc_text, no=True)
    if logic.stages and not new.stages_done:
        # What the player's line settled before the reply was written.
        index = ruling.stage if ruling.stage is not None else stage_at_start
        index = max(0, min(index, len(logic.stages) - 1))
        played = logic.stages[index]
        row["stage"] = played.id
        if ruling.stage_done_by is not None:
            row["stage_done_by"] = ruling.stage_done_by
        if ruling.asked is not None:
            row["asked"] = ruling.asked
            row["missing"] = list(ruling.missing)
        done: Optional[str] = None  # what ended the conversation's stages, if anything did
        if ruling.again or ruling.waits:
            # Not a reply: the stage stands exactly where it stood.
            row.update({"again": True} if ruling.again else {"waits": ruling.waits})
        elif ruling.closes:
            done = ruling.stage_done_by or ANY_REPLY
        else:
            heard_before = new.stage_replies >= 1 if index == stage_at_start else False
            if index != stage_at_start:
                new.stage, new.stage_replies = index, 0
            # A customer who is not done has been asked what else there is: the answer to that is no last word.
            new.stage_replies = 1 if ruling.stays else new.stage_replies + 1
            if unasked and logic.order is not None and logic.order.bill_on in played.advance_on and index + 1 < len(logic.stages) and not any(
                new.count(r.move) < r.at_least for r in played.needs
            ):
                # The reply has given the bill, which is what the next stage opens with.
                new.stage, new.stage_replies = index + 1, 1
            # A move only the model can judge is known once the reply is
            # written: it completes the stage for the turn after this one.
            elif ruling.stage_done_by is None and (heard_before or played.counts_earlier):
                by_model = next(
                    (m for m in made if m in played.advance_on and m not in ruling.moves), None
                )
                if by_model is not None:
                    missing = [
                        r.move for r in played.needs if new.count(r.move) < r.at_least
                    ]
                    if missing:
                        row["asked"], row["missing"] = by_model, missing
                    else:
                        row["stage_done_by"] = by_model
                        after = _past_done(logic, new, index + 1, ())
                        if after >= len(logic.stages):
                            done = by_model
                        else:
                            new.stage, new.stage_replies = after, 0
        if done is not None:
            # The last stage is complete: the conversation has run its course.
            last = logic.stages[-1]
            new.stage, new.stages_done = len(logic.stages) - 1, True
            if last.ends is not None and ending is None:
                ending = last.ends
                unearned: List[str] = []
                if ruling.closes and not ruling.pending:
                    # The reply was written as the ruling said it ends.
                    ending = ruling.ends or ending
                    unearned = list(ruling.unearned)
                elif ending == "success":
                    unearned = missing_requirements(logic, new)
                    if unearned:
                        ending = "failure"
                label, text = logic.endings.get(ending, ("", ""))
                new.outcome = {
                    "id": last.id if not unearned else "requirements",
                    "label": label or (last.label if not unearned else "Not earned"),
                    "text": text,
                    "ending": ending,
                }
                if unearned:
                    new.outcome["missing"] = [
                        (logic.move(m).label if logic.move(m) else m) for m in unearned
                    ]

    granted = _granted(state)
    failed = next(
        (
            r.move for r in logic.fail_on
            if r.move in made and r.move not in granted and new.count(r.move) >= r.at_least
        ),
        None,
    )
    if failed is not None and new.agreed is None:
        ending = "failure"
        row["failed_on"] = failed
        move = logic.move(failed)
        label, text = logic.endings.get("failure", ("", ""))
        new.outcome = {
            "id": failed,
            "label": label or (move.label if move else failed),
            "text": text,
            "ending": "failure",
            "failed_on": move.label if move else failed,
        }

    # An ending decided here, after the reply was written (the model judged
    # a move in the player's line): the reply could not say it, so the
    # scenario's own last line does.
    closing = ""
    if ending is not None and ruling.kind == NONE and ruling.ends is None:
        own = logic.closing_lines.get(ending) or ()
        if own:
            closing = own[turn_number % len(own)]

    new.rows.append(row)
    return TurnLogic(
        state=new,
        moves=made,
        ending=ending,
        variables=derived_variables(logic, new),
        row=row,
        closing=closing,
    )


def missing_requirements(logic: ScenarioLogic, state: LogicState) -> List[str]:
    """The ids of the moves a success still needs."""
    return [r.move for r in logic.success_requires if state.count(r.move) < r.at_least]


def decides_success(logic: ScenarioLogic) -> bool:
    """Whether the logic itself, not a meter, says when the conversation succeeds."""
    if logic.negotiation is not None:
        return True
    return bool(logic.stages) and logic.stages[-1].ends == "success"


def success_allowed(logic: ScenarioLogic, state: LogicState) -> bool:
    """Whether the conversation may end as a success on its meters.

    Never for a scenario whose own logic decides success (a negotiation ends
    on a deal, a staged conversation on its last stage): a meter does not make
    a deal. Otherwise not while a required move is missing.
    """
    if decides_success(logic):
        return False
    return not missing_requirements(logic, state)
