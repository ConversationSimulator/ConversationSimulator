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
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .amounts import format_amount, same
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
    ScenarioLogic,
    Stage,
    Tier,
)
from .reading import (
    MOVES,
    REFUSES,
    Offer,
    asks_again,
    claims_limit,
    confirms,
    echoes,
    facts_named,
    false_comparison,
    false_range_claim,
    figure_said,
    find_moves,
    item_offered,
    joins_range,
    names_a_record,
    restates,
    npc_accepts,
    npc_change,
    npc_commits,
    npc_figures,
    npc_mentions,
    on_record,
    npc_splits,
    percent_changes,
    place_in_range,
    player_accepts,
    player_agrees_loosely,
    price_figures,
    read_offer,
    read_order,
    relative_figures,
    said_of_listener,
    stands_in_range,
    says_withheld,
    split_sentences,
    stands_firm,
    straighten,
)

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
    billed: bool = False
    #: The one item the character's last line offered in a question: a plain
    #: yes orders it.
    offered: Optional[str] = None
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
            "billed": self.billed,
            "offered": self.offered,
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

        moves: Dict[str, List[int]] = {}
        raw_moves = data.get("moves")
        for key, turns in (raw_moves.items() if isinstance(raw_moves, dict) else ()):
            if isinstance(key, str) and isinstance(turns, list):
                moves[key] = [t for t in turns if isinstance(t, int) and not isinstance(t, bool)]
        spent = data.get("spent")
        rows = data.get("rows")
        raw_tab = data.get("tab")
        tab = {
            key: count for key, count in (raw_tab.items() if isinstance(raw_tab, dict) else ())
            if isinstance(key, str) and isinstance(count, int) and not isinstance(count, bool) and count > 0
        }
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
            tab=tab,
            billed=bool(data.get("billed")),
            offered=data.get("offered") if isinstance(data.get("offered"), str) else None,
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
    #: The step stops at the figure the player last asked for, short of the
    #: character's next authored one: nobody is offered more than they asked.
    meets: bool = False
    #: A figure the player's line names without plainly offering it. Nothing
    #: is ruled on it: it is not ``offer``. And the figure as the line gave
    #: it, where that was a percentage.
    named: Optional[float] = None
    named_text: str = ""
    #: That figure, when the reply is to ask whether it is the player's
    #: offer, and the question in the scenario's own words.
    asks: Optional[float] = None
    question: str = ""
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
    #: The reply must not close a deal.
    forbid_accept: bool = False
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
    #: The bill's total, when the reply has to state it.
    bill: Optional[float] = None
    #: The player's line only asks to hear the last line again
    #: (``asks_again``): it is not their reply. The stage does not count it,
    #: no move the model judges is taken from it, and the character says its
    #: last line again.
    again: bool = False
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
            "ordered": [[item, count] for item, count in self.ordered],
            "bill": self.bill,
            "pending": self.pending,
            "again": self.again,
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


def _compare(neg: Negotiation, offer: float, position: float) -> str:
    """The comparison spelled out, so no reader has to do it: "X is $N LOWER than ..."."""
    if neg.nothing_yet(position):
        return f"You have put no {neg.label} on the table, and {_fmt(neg, offer)} is that much more than nothing"
    if same(offer, position):
        return f"{_fmt(neg, offer)} is the same as your {neg.label}"
    word = "LOWER" if offer < position else "HIGHER"
    gap = abs(offer - position)
    return f"{_fmt(neg, offer)} is {_plain(neg, gap)} {word} than your {neg.label} of {_fmt(neg, position)}"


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
    ACCEPT: ("{price}. You have a deal.",),
}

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


def _question(neg: Negotiation, value: float) -> str:
    """What the character asks about a figure the player named without offering it."""
    doing = "offering" if neg.player_wants == "lower" else "asking for"
    return f"Are you {doing} {_fmt(neg, value)}?"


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
    return tuple(neg.lines.get(kind) or _DEFAULT_LINES[kind])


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
            template = _DEFAULT_LINES[HOLD][0]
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
    if offer.how == "confirmed":
        return f"{_fmt(neg, offer.value)}, in answer to your question"
    return _fmt(neg, offer.value)


def _sayable_facts(logic: ScenarioLogic) -> List[float]:
    return [float(f.value) for f in logic.facts if f.is_number and f.sayable]


def _shared_facts(logic: ScenarioLogic) -> List[float]:
    """The figures both sides know: on the brief, and in the character's prompt."""
    return [float(f.value) for f in logic.facts if f.is_number and f.public and f.sayable]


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
) -> Tuple[str, ...]:
    party = neg.player_party
    named_text = named_text or (_fmt(neg, named) if named is not None else "")
    if ", " in named_text:
        # "8% over $1,450 a month, which comes to $1,566 a month, without...".
        named_text += ","
    Party = party[:1].upper() + party[1:]
    label = neg.label
    lines: List[str] = []
    # What the final offer comes with, once it has been made.
    terms = f" ({neg.final.note})" if final_offered and neg.final is not None and neg.final.note else ""
    if plain is not None and kind in (HOLD, HOLD_FINAL):
        # Two offers stand: the last one, with its terms, and the figure
        # before it, without them.
        if why == WHY_WHICH:
            lines.append(
                f"In the line below, {party} says yes, but does not say to which of your two offers."
            )
        elif offer is not None:
            lines.append(f"In the line below, {party} offers {_offered(neg, offer)}.")
        elif named is not None:
            lines.append(
                f"In the line below, {party} mentions {named_text} without plainly offering it. "
                f"A figure that only comes up is not an offer: do not agree to it, and do not say "
                f"{party} offered it."
            )
        else:
            lines.append(f"In the line below, {party} names no new {label}.")
        lines.append(
            f"You have two offers on the table and nothing better to give: {_fmt(neg, position)}{terms}, "
            f"which is your final offer, or {_fmt(neg, plain)} without those terms."
            + (f" {_fmt(neg, offer.value)} is neither, so you do NOT accept it." if offer is not None else "")
        )
        if why == WHY_WHICH:
            lines.append(
                f"State both offers and ask which of the two {party} is taking. No deal is made yet."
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
            f"In the line below, {party} takes your {label} of {_fmt(neg, plain)}, without the terms "
            f"of your final offer. ACCEPT: the deal is made at {_fmt(neg, plain)}. Confirm it plainly "
            f"and close. Say the figure {_fmt(neg, plain)}."
        )
    elif kind == ACCEPT and why == WHY_ACCEPTED_WORDS:
        lines.append(
            f"In the line below, {party} accepts your {label} of {_fmt(neg, position)}{terms}. ACCEPT: the "
            f"deal is made at {_fmt(neg, position)}. Confirm it plainly and close. Say the figure "
            f"{_fmt(neg, position)}."
        )
    elif why == WHY_OVERBID and offer is not None:
        past = "MORE" if neg.player_wants == "lower" else "LESS"
        lines.append(
            f"In the line below, {party} names {_fmt(neg, offer.value)}, which is {past} than your "
            f"own {label} of {_fmt(neg, position)}. You deal straight: you do not take them up on a "
            f"slip. Tell them your {label} is {_fmt(neg, position)} and ask if they will take it. "
            "No deal is made yet."
        )
    elif kind == ACCEPT and offer is not None:
        lines.append(
            f"In the line below, {party} offers {_offered(neg, offer)}. Your {label} was "
            f"{_fmt(neg, position)}. {_fmt(neg, offer.value)} is a figure you will take. ACCEPT: "
            f"agree to {_fmt(neg, offer.value)} in plain words and close. Say the figure "
            f"{_fmt(neg, offer.value)}. Do not ask for more."
        )
    else:
        if named is not None and offer is None and why in (WHY_NAMED, WHY_NOTHING):
            lines.append(
                f"In the line below, {party} mentions {named_text} without plainly offering it, "
                "and gives you no new reason to move. A figure that only comes up is not an offer: "
                f"do not agree to it, do not move toward it, and do not say {party} offered it."
            )
        elif named is not None and offer is None:
            lines.append(
                f"In the line below, {party} mentions {named_text} without plainly offering it. "
                "A figure that only comes up is not an offer: do not agree to it, and do not say "
                f"{party} offered it."
            )
        elif offer is not None:
            first = (
                f"In the line below, {party} offers {_offered(neg, offer)}. "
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
                + ("You still offer nothing." if nothing else f"Your {label} stays {_fmt(neg, position)}.")
                + (_no_limit_talk(neg) if more else "")
            )
        elif kind == COUNTER and figure is not None:
            # From where to where, in figures: told only to "come down one
            # step", a small model says "one step down from my original
            # price" of a second concession.
            start = "" if nothing else f" from {_fmt(neg, position)}"
            lines.append(
                f"Your move: {_step_verb(neg)}{start} to {_fmt(neg, figure)}. Say the figure "
                f"{_fmt(neg, figure)} in your reply, as a concession you would rather not make."
                + (_no_limit_talk(neg) if more else "")
            )
        elif kind == FINAL and figure is not None:
            note = f" ({neg.final.note})" if neg.final and neg.final.note else ""
            lines.append(
                f"Your move: make your final offer, {_fmt(neg, figure)}{note}. Say the figure "
                f"{_fmt(neg, figure)} and that it is your last offer."
            )
            if neg.final is not None and neg.final.conditional:
                lines.append(
                    f"It comes only with those terms: say them. Without them your {label} stays "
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
                f"Your {label} stays {_fmt(neg, position)}. Do not change it, and do not agree "
                "to any other figure."
                + (_no_limit_talk(neg) if more else "")
            )
        if asks is not None:
            lines.append(f"End your reply by asking {party} plainly: \"{_question(neg, asks)}\"")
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
    others = [value for value in allowed if not same(value, own) and not neg.nothing_yet(value)]
    if neg.nothing_yet(own):
        last = f"You may not offer or agree to any {label} in this reply."
    else:
        last = f"The only {label} you may offer or agree to in this reply: {_fmt(neg, own)}."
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


def _order_lines(
    order: Order, tab: Mapping[str, int], ordered: Sequence[Tuple[str, int]], *, asked: bool, due: bool,
    again: bool = False,
) -> List[str]:
    """What the ruling says about the bill: what is on it, and what it comes to.

    ``again``: the line only asks to hear the last line again, so there is no
    order in it to be mistaken about.
    """
    lines: List[str] = []
    if ordered:
        said = ", ".join(
            f"{count} × {order.item(item_id).label}"  # type: ignore[union-attr]
            for item_id, count in ordered
        )
        lines.append(f"The customer's line below orders: {said}. Confirm it by name, in a few words.")
    total = format_amount(order.total(tab), order.unit)
    if tab:
        lines.append(f"On the customer's bill now: {tab_text(order, tab)}. It comes to {total}.")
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
    elif not ordered and not again:
        lines.append(
            "The line below adds nothing to the bill. If it tries to order something, that has "
            "not been taken: ask which item on the menu they mean, by name. If it orders "
            "nothing, just answer it."
        )
    lines.append("The only prices you may say are the menu's" + (", and that total." if tab else "."))
    return lines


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
    failed: Optional[str] = None, pending: bool = False, heard_again: bool = False,
) -> Tuple[str, ...]:
    """The ruling for a staged conversation, in the words the prompt carries.

    ``replies`` is how often the character has already replied in the stage
    it is in: from the second reply on, the stage's ``follow_up`` is what it
    does. ``unearned`` is what a verdict that went against the player was
    missing. ``failed`` is the move that ends the conversation here.
    ``heard_again``: the line only asks to hear the last line again, and
    saying it again is all the character does.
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
        lines.append(stage.instruction)
    else:
        lines.append(f"You are in stage {flow.index + 1} of {total}, {stage.label}.")
        if heard_again:
            lines.append(_AGAIN_INSTRUCTION)
        elif flow.asked is not None and flow.missing:
            if flow.asked != ANY_REPLY:
                still = "; ".join(_need_said(logic, stage, m) for m in flow.missing)
                lines.append(
                    f"In the line below, the player {_did(logic, flow.asked)}. It does not "
                    f"count yet. What had to come first, and has not: {still}."
                )
            lines.append(stage.unmet or again)
        else:
            lines.append(again)
    if stage.withhold and not ends:
        lines.append(
            "Not in this reply, whatever the player says: do not grant, offer or promise "
            + ", ".join(f'"{phrase}"' for phrase in stage.withhold)
            + ". You may refuse it or ask about it."
        )
    if ends:
        lines.append(_closing(logic, ends))
    return tuple(lines)


def begin_turn(logic: ScenarioLogic, state: LogicState, player_text: str, turn: int) -> Ruling:
    """Read the player's line and rule on it. Changes nothing."""
    player_text = straighten(player_text)
    found = tuple(find_moves(logic, player_text, state.offered))
    guard = logic.guard
    heard_now: List[float] = []
    if guard is not None:
        heard_now = [a.value for a in price_figures(player_text, guard, scale_small=True)]
    facts = _sayable_facts(logic)
    failed = _failing(logic, state, found)

    neg = logic.negotiation
    if neg is None or state.position is None:
        # A line that only asks to hear the last line again is not a reply.
        heard_again = (
            failed is None and bool(logic.stages) and not state.stages_done
            and asks_again(player_text)
        )
        flow = _stage_flow(logic, state, found, again=heard_again)
        # Unless it did something after all: a move in it moved the stage on,
        # or asked for what the stage holds back until it is earned.
        heard_again = heard_again and flow.done_by is None and flow.asked is None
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
        bill: Optional[float] = None
        order_lines: List[str] = []
        prices: List[float] = []
        if order is not None:
            ordered = tuple(read_order(order, player_text, state.offered))
            tab = dict(state.tab)
            for item_id, count in ordered:
                tab[item_id] = tab.get(item_id, 0) + count
            asked_bill = order.bill_on is not None and order.bill_on in found
            due = (
                bool(tab) and ends is None and not pending
                and (asked_bill or (state.billed and bool(ordered)))
            )
            total = order.total(tab)
            bill = total if due else None
            prices = [item.price for item in order.items]
            prices += [item.price * tab[item.id] for item in order.items if tab.get(item.id)]
            if tab:
                prices.append(total)
            if ends is None:
                order_lines = _order_lines(
                    order, tab, ordered, asked=asked_bill, due=due, again=heard_again,
                )
        own = ""
        if bill is not None and order is not None and order.bill_lines:
            # The scenario's own way of giving the bill.
            own = order.bill_lines[turn % len(order.bill_lines)].replace(
                "{total}", format_amount(bill, order.unit)
            )
        elif playing and stage is not None and flow.missing and stage.unmet_lines:
            # The scenario's own answer to an ask that has not been earned.
            asked_before = (
                state.count(flow.asked) if flow.asked not in (None, ANY_REPLY) else state.stage_replies
            )
            own = stage.unmet_lines[asked_before % len(stage.unmet_lines)]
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
        return Ruling(
            turn=turn, kind=NONE, moves=found,
            allowed=_dedupe([*facts, *state.heard, *heard_now, *prices]),
            fallback=own,
            ordered=ordered,
            bill=bill,
            pending=pending,
            lines=(
                *_stage_lines(
                    logic, flow, ends,
                    replies=0 if flow.done_by is not None else state.stage_replies,
                    unearned=_unearned_text(logic, state, found, unearned),
                    failed=failed, pending=pending, heard_again=heard_again,
                ),
                *(order_lines if not pending else ()),
            ),
            stage=flow.index,
            stage_done_by=flow.done_by,
            closes=flow.closes,
            ends=ends,
            asked=flow.asked if flow.missing else None,
            missing=flow.missing,
            withheld=stage.withhold if playing and stage is not None else (),
            unearned=unearned,
            again=heard_again,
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
    # the handshake, and it is read more readily.
    met = plain is None and state.last_offer is not None and same(state.last_offer, position)
    offer = read_offer(
        neg, player_text, position, state.last_offer,
        also=position if met else plain, known=_shared_facts(logic),
    )
    # A figure the line only names is no offer. Nothing is ruled on it, and no
    # yes is read into a line that leaves that open: the character asks.
    named: Optional[float] = None
    named_text = ""
    if offer is not None and not offer.clear:
        named, named_text, offer = offer.value, _offered(neg, offer), None
    # The figure the character asked about in its last reply: a yes to that
    # question makes it the offer. Never a yes to the figure on the table.
    asked = state.rows[-1].get("asked_offer") if state.rows else None
    if (
        offer is None and named is None and isinstance(asked, (int, float))
        and (confirms(player_text) or player_accepts(player_text))
    ):
        offer = Offer(value=float(asked), text=_fmt(neg, float(asked)), how="confirmed")
    in_words = offer is None and named is None and (
        player_accepts(player_text) or (met and player_agrees_loosely(player_text))
    )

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

    kind = HOLD
    why = WHY_NOTHING
    figure: Optional[float] = None
    earned_by: Optional[str] = None
    offer_is_new = False
    with_terms = False

    if in_words and plain is not None:
        # Two offers stand. A yes with no figure the reading took as an offer
        # goes to the one the line points at, and asks when it points at neither.
        says_plain = any(same(value, plain) for value in heard_now)
        says_final = any(same(value, position) for value in heard_now)
        just_offered = bool(state.rows) and state.rows[-1].get("ruling") == FINAL
        if says_plain and not says_final:
            kind, why, figure = ACCEPT, WHY_ACCEPTED_PLAIN, plain
        elif (says_final and not says_plain) or terms_now or just_offered:
            kind, why, figure, with_terms = ACCEPT, WHY_ACCEPTED_WORDS, position, True
        else:
            kind, why = HOLD_FINAL, WHY_WHICH
    elif in_words:
        kind, why, figure = ACCEPT, WHY_ACCEPTED_WORDS, position
        with_terms = state.final_offered and conditional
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
            best = state.best_offer
            anchor = state.anchor_offer if state.anchor_offer is not None else best
            if best is None or anchor is None:
                offer_is_new, why = True, WHY_FIRST_OFFER
            elif neg.better_for_player(offer.value, best):
                why = WHY_BACKWARD
            elif (
                neg.better_for_player(anchor, offer.value)
                and abs(offer.value - anchor) >= neg.min_raise - 0.005
            ):
                offer_is_new, why = True, WHY_BETTER_OFFER
            else:
                why = WHY_REPEAT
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
            if earned_by is None and terms_ever:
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
    asks: Optional[float] = None
    if (
        named is not None and kind == HOLD and why == WHY_NOTHING
        and neg.better_for_player(named, position)
        and not (neg.lowball is not None and neg.better_for_player(named, neg.lowball))
    ):
        why, asks = WHY_NAMED, named
    allowed = _dedupe([
        figure, position, plain, *state.spoken, *facts, *state.heard, *heard_now,
        offer.value if offer is not None else None, named,
    ])
    fallback = _line(
        neg, kind, price=figure if figure is not None else position,
        offer=offer.value if offer is not None else None,
        # A different wording each time the same ruling comes round.
        variant=sum(1 for row in state.rows if row.get("ruling") == kind),
        with_terms=with_terms,
    )
    question = _question(neg, asks) if asks is not None else ""
    if question:
        fallback = f"{fallback} {question}"
    two_offers = plain is not None and kind in (HOLD, HOLD_FINAL)
    if two_offers and plain is not None:
        fallback = _choice_line(
            neg, price=position, plain=plain, ask=why == WHY_WHICH,
            variant=sum(1 for row in state.rows if row.get("ruling") == kind),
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
        # The facts the character may say, by name, apart from its own
        # opening figure: what its figure may turn out to be equal to.
        facts=[
            (fact.label, float(fact.value)) for fact in logic.facts
            if fact.is_number and fact.sayable and fact.label
            and not same(float(fact.value), neg.opening)
        ],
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
        allowed=allowed,
        also_own=(plain,) if two_offers and plain is not None else (),
        theirs=_dedupe([
            *(row.get(key) for row in state.rows for key in ("offer", "named")),
            state.last_offer, state.best_offer,
            offer.value if offer is not None else None, named,
            # A yes to the character's figure makes it the player's too.
            figure if kind == ACCEPT else None,
        ]),
        said=_dedupe([*state.heard, *heard_now]),
        with_terms=with_terms,
        meets=meets is not None,
        named=named,
        named_text=named_text,
        asks=asks,
        question=question,
        moves=found,
        offer_is_new=offer_is_new,
        earned_by=earned_by,
        why=why,
        lines=lines,
        fallback=fallback,
        forbid_accept=kind != ACCEPT,
        ends=ends,
        more_to_give=more,
    )


# What is wrong with a reply, as a word. The pipeline shows the sentence; the
# engine uses the word to decide how much of the reply can be kept.
P_WITHHELD = "withheld"            # grants what the stage holds back
P_INVENTED = "figure_not_given"    # refers to a figure nobody gave
P_OFFER = "wrong_offer"            # puts forward a figure that is not the character's
P_CHANGE = "wrong_change"          # moves the figure by an amount the ruling does not
P_DIFFERENCE = "false_difference"  # states a distance that is not one
P_SPLIT = "split"                  # proposes to split the difference
P_COMPARISON = "false_comparison"  # says a lower figure is higher, or the reverse
P_DEAL = "ungranted_deal"          # closes a deal the ruling does not grant
P_MISSING = "figure_missing"       # never states the figure the ruling calls for
P_CLOSING = "says_closing"         # says what the scenario's own last line is about to say
P_LIMIT = "false_limit"            # says it can go no further, with more still to give
P_RANGE = "false_range"            # puts a figure inside a range it is outside, or past the wrong end
P_ATTRIBUTED = "wrong_attribution"  # says the player put forward a figure the player never said
P_FACT = "wrong_fact"              # calls a fact by its name and gives it a figure that is not its own


@dataclass(frozen=True)
class Problem:
    """Why a reply breaks its ruling: a code word and a sentence."""

    code: str
    text: str


def _percent_gaps(values: Sequence[float], others: Sequence[float]) -> List[float]:
    """The distances between figures on the table, as percentages of either figure."""
    out: List[float] = []
    for a in values:
        for b in others:
            if a > 0 and b > 0 and not same(a, b):
                out.append(100.0 * abs(a - b) / a)
                out.append(100.0 * abs(a - b) / b)
    return out


def _names(guard: NumberGuard, amount: Amount, target: float) -> bool:
    """Whether ``amount`` is ``target``, a percentage to within a quarter of a percent."""
    if amount.percent is not None and guard.percent_of:
        return abs(amount.value - target) <= guard.percent_of * 0.0025 + 0.005
    return same(amount.value, target)


def _figure_problem(
    guard: NumberGuard, ruling: Ruling, text: str, negotiating: bool, own: Optional[float],
    record: Sequence[float] = (),
) -> Optional[Problem]:
    """A figure in ``text`` that is not the character's to say, or not in the way it says it.

    ``record``: the facts that are on record and out of the character's
    reach, which it may give as what a contract or an agreement says.
    """
    previous = None
    previous_mention = False
    # Said of the listener ("you came down to $2,100"), a figure is referred
    # to and not put forward. Whether it is the listener's is checked after.
    of_listener = {(a.start, a.end) for a, _ in said_of_listener(text, guard)}
    for amount in npc_figures(text, guard):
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
            previous, previous_mention = amount, False
            continue
        # Any figure on the table may be referred to; only the character's
        # own may be put forward. A figure with no words to say whose it is
        # counts as put forward: wrongly blocking a line costs a blander
        # one, wrongly passing one shows the player an offer the ledger does
        # not hold.
        if npc_commits(text, amount):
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


def _asks_about(text: str, guard: NumberGuard, value: float) -> bool:
    """Whether ``text`` asks about ``value``: says it in a question, or just before one."""
    sentences = split_sentences(straighten(text))
    for index, sentence in enumerate(sentences):
        if figure_said(sentence, guard, value):
            if any(s.rstrip().endswith("?") for s in sentences[index:index + 2]):
                return True
    return False


def find_problem(
    logic: ScenarioLogic, ruling: Ruling, text: str, *, complete: bool = False
) -> Optional[Problem]:
    """What in the character's ``text`` breaks the ruling, or None.

    ``complete`` is False while the line is still streaming: a figure the
    ruling calls for cannot be missed until the line is whole.
    """
    text = straighten(text)
    if ruling.withheld:
        granted = says_withheld(text, ruling.withheld)
        if granted is not None:
            return Problem(
                P_WITHHELD,
                f'the reply grants "{granted}", which this stage of the conversation holds back',
            )
    if ruling.pending and echoes(
        text, [line for closing in logic.closing_lines.values() for line in closing]
    ):
        # The scenario's own last line follows this reply. Said here as well,
        # the character would say it twice.
        return Problem(
            P_CLOSING,
            "the reply says what your closing words, which follow it, already say",
        )
    guard = logic.guard
    if guard is None:
        return None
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
    problem = _figure_problem(guard, ruling, text, negotiating, own, record)
    if problem is not None:
        return problem
    # "Our current rent of $1,575", where the current rent is $1,450 and
    # $1,575 is what is proposed: a figure on the table, under the wrong name.
    for name, amount, value in facts_named(
        text, guard,
        [(f.label, float(f.value)) for f in logic.facts if f.is_number and f.sayable and f.unit == guard.unit],
    ):
        if not _names(guard, amount, value):
            return Problem(
                P_FACT,
                f"the reply gives the {name} as {format_amount(amount.value, guard.unit)}; "
                f"it is {format_amount(value, guard.unit)}",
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

    # A comparison the numbers contradict: the mistake the engine exists to
    # prevent. Once a deal is being made the character's own figure is the
    # player's, so only two figures written out are compared.
    if negotiating and own is not None and neg is not None:
        refs = [own] if ruling.kind == ACCEPT else list(_dedupe([ruling.position_before, ruling.figure]))
        claim = false_comparison(
            text, guard, own=refs, opening=neg.opening,
            offer=ruling.offer.value if ruling.offer is not None else None,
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
            stands = stands_in_range if where.startswith("at ") else place_in_range
            return Problem(
                P_RANGE,
                f"the reply puts {format_amount(figure, guard.unit)} {where} the range of "
                f"{_plain(neg, low)} to {_plain(neg, high)}; "
                f"it is {stands(figure, neg.span)} it",
            )

    if negotiating and own is not None and ruling.position_before is not None:
        # A change to the figure is a figure too: "I'll knock another 500 off"
        # puts a price on the table as surely as naming it. The character may
        # say the step the ruling gave it as a change, and may state the true
        # distance between two figures on the table; nothing else.
        position = ruling.position_before
        step = abs(own - position)
        gaps = [abs(a - b) for a in (position, own) for b in ruling.allowed]
        unit = "usd" if guard.unit.startswith("usd") else guard.unit
        for amount in relative_figures(text, guard):
            shown = format_amount(amount.value, unit)
            doing = npc_change(text, amount)
            if doing == REFUSES:
                continue  # "I can't knock a thousand off" moves nothing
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
            if not any(gap > 0 and same(amount.value, gap) for gap in gaps):
                return Problem(
                    P_DIFFERENCE,
                    f"the reply states a difference of {shown} that is not the distance "
                    "between any two figures on the table",
                )
        # The same in percent: "ten percent off" names a price nobody has
        # worked out, least of all the model.
        for amount in percent_changes(text, guard):
            shown = format_amount(amount.value, "percent")
            doing = npc_change(text, amount)
            if doing == REFUSES:
                continue
            if doing == MOVES:
                return Problem(
                    P_CHANGE, f"the reply changes the figure by {shown}, a move the ruling does not make"
                )
            if not any(abs(amount.value - gap) <= 1.0 for gap in _percent_gaps((position, own), ruling.allowed)):
                return Problem(
                    P_DIFFERENCE,
                    f"the reply states a difference of {shown} that is not the distance "
                    "between any two figures on the table",
                )
        if npc_splits(text):
            return Problem(
                P_SPLIT, "the reply proposes to split the difference: a figure nobody has named"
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
    if negotiating and ruling.forbid_accept and own is not None and npc_accepts(text):
        # "Fifteen even and you've got a deal" proposes; "You've got a deal",
        # with the character's own figure nowhere in the reply, accepts.
        if not figure_said(text, guard, own):
            return Problem(P_DEAL, "the reply agrees to a deal the ruling does not grant")
    if complete and ruling.asks is not None and not _asks_about(text, guard, ruling.asks):
        return Problem(
            P_MISSING,
            f"the reply does not ask whether {format_amount(ruling.asks, guard.unit)} is their offer",
        )
    if complete and ruling.speaks_figure and ruling.figure is not None:
        if not figure_said(text, guard, ruling.figure):
            return Problem(
                P_MISSING,
                f"the reply does not state {format_amount(ruling.figure, guard.unit)}, "
                "the figure the ruling calls for",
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


def keep_obedient(logic: ScenarioLogic, ruling: Ruling, text: str) -> str:
    """The sentences of ``text``, from its start, that are worth keeping.

    Everything up to the first sentence that breaks the ruling: what follows
    a broken sentence leans on it ("I could do fourteen two. That's with the
    tires."), so it goes too. Nothing at all when the reply was written
    toward the wrong conclusion: a concession or a yes when the ruling holds,
    a yes when the ruling only moves a step, or a refusal to move when the
    ruling moves.
    """
    kept = ""
    problem: Optional[Problem] = None
    for sentence in split_sentences(text):
        problem = find_problem(logic, ruling, kept + sentence)
        if problem is not None:
            break
        kept += sentence
    moving = ruling.kind in (COUNTER, FINAL)
    if problem is not None:
        if problem.code in (_WRONG_WAY_MOVING if moving else _WRONG_WAY_HOLDING):
            return ""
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
    return kept.rstrip()


def closing_words(logic: ScenarioLogic, ruling: Ruling, kept: str, *, cut: bool = False) -> str:
    """What the engine adds after ``kept``, the part of a reply that obeyed.

    The ruling's own line when nothing is left of the reply; when the reply
    was to state a figure and what is left does not; and, for a reply that
    was ``cut`` short while the character was holding, when what is left
    does not say where it stands. A staged reply cut short in a stage that
    holds something back gets the stage's line: what was cut was most likely
    the grant, and the line says what the character does instead. "" when
    ``kept`` does the ruling's work.
    """
    if not ruling.fallback:
        return ""
    kept = straighten(kept)
    if not kept.strip():
        return ruling.fallback
    guard = logic.guard
    if ruling.kind == NONE:
        if ruling.bill is not None and guard is not None:
            # The reply owes the total: the scenario's own line gives it.
            return "" if figure_said(kept, guard, ruling.bill) else ruling.fallback
        return ruling.fallback if cut and ruling.withheld else ""
    if guard is None:
        return ""
    if ruling.speaks_figure and ruling.figure is not None:
        return "" if figure_said(kept, guard, ruling.figure) else ruling.fallback
    if ruling.asks is not None and not _asks_about(kept, guard, ruling.asks):
        # The reply owes the question. With where the character stands
        # already said, the question alone; otherwise the whole line.
        stands = ruling.position_before is not None and figure_said(kept, guard, ruling.position_before)
        return ruling.question if stands or not cut else ruling.fallback
    if not cut:
        return ""
    if ruling.position_before is not None and figure_said(kept, guard, ruling.position_before):
        return ""
    return ruling.fallback


def repair_reply(logic: ScenarioLogic, ruling: Ruling, text: str) -> str:
    """``text`` made to obey the ruling, keeping as much of it as is worth keeping.

    The sentences that obey, then the ruling's own line where the reply still
    owes a figure. The result always passes ``check_reply``: if what was
    kept somehow does not, the ruling's line stands alone. "" only when the
    ruling has no line of its own and nothing of the reply could be kept.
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
                ruling = Ruling(turn=1, kind=NONE, allowed=_dedupe(facts), withheld=stage.withhold)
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
    span = abs(neg.best_available - neg.opening) or 1.0
    for name, formula in neg.meters.items():
        if formula == "conceded":
            moved = abs(state.position - neg.opening)
            out[name] = _clamp(100.0 * min(moved, span) / span)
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
    npc_text = straighten(npc_text)
    new = LogicState.from_dict(state.to_dict())
    stage_at_start = new.stage

    # Moves: what code found, then what the model reported of the moves it is
    # asked about. An id the scenario does not ask the model for is dropped:
    # the model cannot award a move code is responsible for.
    reportable = {m.id for m in logic.model_moves}
    made: List[str] = list(ruling.moves)
    # A line that only asked to hear it again answered nothing: no move the
    # model judges is taken from it.
    for move_id in (() if ruling.again else model_moves or ()):
        if isinstance(move_id, str) and move_id in reportable and move_id not in made:
            made.append(move_id)
    for move_id in made:
        turns = new.moves.setdefault(move_id, [])
        if turn_number not in turns:
            turns.append(turn_number)

    ending: Optional[str] = None
    row: Dict[str, Any] = {"turn": turn_number, "moves": list(made)}

    neg = logic.negotiation
    guard = logic.guard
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
        new.offered = item_offered(logic.order, npc_text)
        for item_id, count in ruling.ordered:
            new.tab[item_id] = new.tab.get(item_id, 0) + count
        if ruling.ordered:
            row["ordered"] = [[item_id, count] for item_id, count in ruling.ordered]
        if ruling.bill is not None:
            new.billed = True
            row["bill"] = ruling.bill
            row["bill_said"] = bool(guard is not None and figure_said(npc_text, guard, ruling.bill))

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
        if ruling.again:
            # Not a reply: the stage stands exactly where it stood.
            row["again"] = True
        elif ruling.closes:
            done = ruling.stage_done_by or ANY_REPLY
        else:
            heard_before = new.stage_replies >= 1 if index == stage_at_start else False
            if index != stage_at_start:
                new.stage, new.stage_replies = index, 0
            new.stage_replies += 1
            # A move only the model can judge is known once the reply is
            # written: it completes the stage for the turn after this one.
            if ruling.stage_done_by is None and (heard_before or played.counts_earlier):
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
