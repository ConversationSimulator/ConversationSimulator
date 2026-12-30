# SPDX-License-Identifier: Apache-2.0
"""A scenario's ``logic`` block, read into checked, immutable data.

The block is where a scenario says, in terms code can enforce, what its
conversation turns on:

  ``facts``        the figures and fixed points both sides argue from. Public
                   ones go on the brief; private ones stay in the engine and
                   are never put in a prompt.
  ``moves``        the discrete things a player can do that count ("cited a
                   comparable listing", "named a number", "said por favor").
                   A move is found by code when it can be (``detect.phrases``,
                   ``detect.number``) and by the model, against the written
                   definition, when it cannot (``detect.model``).
  ``negotiation``  one figure being bargained over: where the character
                   starts, the steps it concedes in order, what earns a step,
                   its last offer and the limit it never crosses. The engine
                   reads the player's figure, compares, and rules.
  ``stages``       counted steps without a figure: Jamie pushes back three
                   times and then stands down. A stage is completed by one of
                   its ``advance_on`` moves, or lasts a set number of replies;
                   completing the last one ends the conversation if it says
                   how (``ends``). A stage may name what the character does
                   not grant while it lasts (``withhold``), which the engine
                   checks in every reply.
  ``success_requires``  moves without which the conversation cannot end as a
                   success, whatever the meters say. On stages that end in
                   success it is the verdict: the last stage ends the
                   conversation, as a success only if these were made.
  ``fail_on``      moves that end the conversation in failure.
  ``endings``      what an ending the logic decides is called, for the player.
  ``explain``      the rules in plain words, shown to the player once the
                   conversation is over.

``parse_logic`` turns the YAML mapping into ``ScenarioLogic`` or raises
``LogicError`` naming the first thing wrong. The pack validator calls it, so a
pack with a ladder that goes the wrong way, a step past the limit or a rule
that names a move nobody defined does not import.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from . import patterns as re
from .amounts import SCALE_HUNDREDS, SCALE_NONE, SCALE_THOUSANDS, find_amounts
from .text import CJK, phrase_pattern

#: The value a ``concede_on`` list uses for "the player named a figure".
OFFER = "offer"
#: The value a stage's ``advance_on`` uses for "whatever the player says next":
#: the stage lasts one reply (the character says its piece) and the player's
#: next line completes it.
ANY_REPLY = "any_reply"

UNITS = ("usd", "usd_per_month", "usd_per_hour", "eur", "jpy", "percent", "number")
ENDINGS = ("success", "failure")
METER_FORMULAS = ("gap_closed", "conceded")
#: Meters of a conversation with no negotiation, set from its own record.
METER_STAGES = "stage_progress"       # the share of the stages completed
METER_REQUIRED = "requirements_met"   # the share of success_requires done
METER_SOME_STAGES = "stages"          # the share of the named stages completed
METER_MOVE = "move"                   # how often a move has been made, out of a count
METER_COUNT = "count"                 # how often a move has been made, as a plain tally

_ID = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
# "You" in a label that both sides read. "Thank you" names nobody.
_SECOND_PERSON = re.compile(r"(?<!thank )\b(?:you|your|yours|yourself)\b", re.IGNORECASE)


def _neutral(label: str, path: str) -> str:
    """``label``, refused if it says "you": the player and the model each read it as themselves.

    A move's label is on the player's checklist and in the ruling the model
    is given ("the player cited the warranty"); a fact both sides know
    is on the brief and in the prompt. "Pointed to your payment record" is
    the player's record on one and the character's on the other.
    """
    if _SECOND_PERSON.search(label):
        raise LogicError(
            path,
            'says "you", and it is read by the player and by the character alike: '
            "say whose it is, or leave the owner out",
        )
    return label


class LogicError(ValueError):
    """A ``logic`` block that cannot be enforced as written."""

    def __init__(self, path: str, message: str) -> None:
        super().__init__(f"logic{path}: {message}")
        self.path = path
        self.message = message


@dataclass(frozen=True)
class Fact:
    id: str
    label: str
    value: Any  # a number, or text for a fixed point that is not a figure
    unit: str = "number"
    public: bool = True
    #: Whether the character may say it. Private figures default to unsayable:
    #: a floor the model was never told cannot be blurted out.
    sayable: bool = True

    @property
    def is_number(self) -> bool:
        return isinstance(self.value, (int, float)) and not isinstance(self.value, bool)


@dataclass(frozen=True)
class Move:
    id: str
    label: str
    description: str = ""
    phrases: Tuple[str, ...] = ()
    #: With ``phrases``: the same sentence must also say one of these. An
    #: invitation is a frame ("would you want to") and a plan ("coffee").
    also: Tuple[str, ...] = ()
    #: "money", "percent", "money_or_percent" or "any": the move is made by
    #: naming such a figure.
    number: Optional[str] = None
    #: The line must say one of ``phrases`` and name such a figure: citing
    #: comparable sales means citing a price.
    both: bool = False
    by_model: bool = False
    public: bool = True
    #: A phrase after "not" / "don't" in its clause does not count. For a
    #: phrase that announces an intention ("walk away"); never for one that is
    #: itself the act ("gracias": "no, gracias" still says it).
    unless_negated: bool = False
    #: A phrase inside a question does not count: "is the replacement the
    #: same model?" chooses nothing. For a move that is a decision.
    unless_asked: bool = False
    #: The same, only in a question that asks how things are: "do other cars
    #: have this problem?", and not "what if I went to another dealer?".
    unless_fact_asked: bool = False
    #: A phrase with anything after it in the line does not count: "Never
    #: mind." withdraws the ask, "never mind the title, it's the pay I care
    #: about" does not. For a phrase that ends the conversation.
    unless_followed: bool = False
    #: A phrase does not count where the line says it of somebody else: "my
    #: brother signed for three years" signs nothing.
    unless_others: bool = False
    #: A phrase does not count where its clause also says one of these:
    #: "receipt" proves a purchase, "I lost the receipt" does not.
    without: Tuple[str, ...] = ()
    #: What the character asks where a plain yes is the move as well: "sí, por
    #: favor" to "¿Te traigo la cuenta?" asks for the bill.
    yes_to: Tuple[str, ...] = ()
    #: ...and where a plain no is: "いいえ、大丈夫です。" to "ほかにございますか？"
    #: says that it was everything.
    no_to: Tuple[str, ...] = ()
    #: Made when an item that names it (``order.items[].counts_as``) is put
    #: on the bill.
    by_order: bool = False
    #: Made by a line that asks a question.
    question: bool = False
    #: Made by a price the line gives as somebody else's ("a dealer across
    #: town has one for 13,900"), where it argues for the player: better for
    #: them than the character's own figure. In a negotiation only.
    cited_price: bool = False

    @property
    def by_code(self) -> bool:
        return (
            bool(self.phrases or self.yes_to or self.no_to) or self.number is not None or self.by_order or self.question
            or self.cited_price
        )


@dataclass(frozen=True)
class Stage:
    id: str
    label: str
    instruction: str
    #: The moves that complete the stage. A move code can find completes it
    #: before the reply is written, so the character answers from the next
    #: stage; one the model reports completes it after, and the next turn is
    #: played in the next stage. ``ANY_REPLY``: the player's next line, once
    #: the character has spoken in this stage.
    advance_on: Tuple[str, ...] = ()
    #: On the last stage only, "success" or "failure": completing it ends the
    #: conversation that way. Without it the conversation carries on.
    ends: Optional[str] = None
    #: A move made before the stage began also completes it: the stage is
    #: skipped when it is reached. For a checklist ("name a number") as
    #: opposed to a count ("hold the line once more").
    counts_earlier: bool = False
    #: What the character does not grant in this stage, as phrases. A reply
    #: that says one of them, other than to refuse it or ask about it, is not
    #: shown.
    withhold: Tuple[str, ...] = ()
    #: What is not so in this stage, as phrases ("without a receipt", where a
    #: receipt would change nothing). A reply that says one is not shown.
    never_says: Tuple[str, ...] = ()
    #: Lines in the character's voice for this stage, used in turn when a
    #: reply had to be thrown away. Required with ``withhold`` and ``never_says``.
    lines: Tuple[str, ...] = ()
    #: Moves the player must have made, on any turn so far, for an
    #: ``advance_on`` move to complete the stage: asking counts only once it
    #: has been earned.
    needs: Tuple["Requirement", ...] = ()
    #: What the character does when the player makes an ``advance_on`` move
    #: without what the stage ``needs``.
    unmet: str = ""
    #: Lines in the character's voice for that moment, used in turn when a
    #: reply to it had to be thrown away.
    unmet_lines: Tuple[str, ...] = ()
    #: With ``ANY_REPLY``: how many replies the character gives in the stage
    #: before the player's next line completes it. 2 is "ask, then follow up".
    after_replies: int = 1
    #: What the character does in the stage's replies after its first, in
    #: place of ``instruction``: the engine knows the question has been asked,
    #: so the model is not left to work it out.
    follow_up: str = ""
    #: The character asks something here that wants an answer. A line that
    #: only asks something back ("Do you mean at work?") is answered, and the
    #: question put again: it is not counted as a reply.
    wants_answer: bool = False


@dataclass(frozen=True)
class Requirement:
    move: str
    at_least: int = 1


@dataclass(frozen=True)
class Meter:
    """A state variable set from the conversation's own record, in place of the model."""

    kind: str
    #: ``METER_SOME_STAGES``: the stages counted.
    stages: Tuple[str, ...] = ()
    #: ``METER_MOVE``: the move counted, and how many times fill the meter.
    move: Optional[str] = None
    of: int = 1


@dataclass(frozen=True)
class FinalOffer:
    value: float
    note: str = ""
    #: What brings it out once the ladder is spent: ``offer`` and/or move ids.
    on: Tuple[str, ...] = ()
    #: The last offer comes with terms (its ``note``): "on an 18-month lease".
    #: Its figure is then not one the character takes before making the
    #: offer, since the terms are what buy it.
    conditional: bool = False
    #: Words that say those terms ("18-month", "eighteen months"): a reply
    #: that makes the offer or closes on it has to say one of them, and the
    #: player can take the offer by them. Empty: the phrases of the moves
    #: in ``on`` stand in.
    terms: Tuple[str, ...] = ()
    #: Words that name the deal that stands without the terms ("twelve
    #: months", "12-month"): how the player takes that one by name, and
    #: what a reply may not say of the last offer's figure.
    without_terms: Tuple[str, ...] = ()
    #: What the last offer adds ("new tires"), which the character gives with
    #: no other figure.
    withhold: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Tier:
    """One way a negotiation can come out, best first."""

    id: str
    label: str
    text: str = ""
    ending: str = "success"
    #: The agreed figure is at least this good for the player. None: any deal.
    at_or_better: Optional[float] = None


@dataclass(frozen=True)
class Negotiation:
    label: str
    unit: str
    player_wants: str  # "lower" | "higher"
    opening: float
    ladder: Tuple[float, ...]
    check_range: Tuple[float, float]
    scale: str = SCALE_NONE
    #: The amount a percentage is counted from. With it, "7 percent" in a line
    #: is read as the figure that much above it, by the engine's arithmetic.
    percent_of: Optional[float] = None
    #: What both sides have agreed already, which the figure comes on top of:
    #: a fee under contract. With it, "6,300 in all" is read as what it adds.
    on_top_of: Optional[float] = None
    concede_on: Tuple[str, ...] = (OFFER,)
    lowball: Optional[float] = None
    final: Optional[FinalOffer] = None
    limit: Optional[float] = None
    target: Optional[float] = None
    round_to: float = 1.0
    #: How far an offer must improve on the player's best to count as a new
    #: one. Inching up a dollar at a time earns nothing.
    min_raise: float = 1.0
    player_party: str = "the player"
    #: The character's own side of it, said to the character: "You are the
    #: client. You want three extra pages." Repeated with its position every
    #: turn: a small model drifts into the part of the one who does the work.
    stance: str = ""
    #: What the deal is for, as the player may call it: with "car", "I'll take
    #: the car at that price" takes the deal as "I'll take it" does.
    subject: Tuple[str, ...] = ()
    #: Lines in the character's voice that obey each ruling: one or more
    #: wordings per ruling kind, used in turn so a line is not said twice
    #: running.
    lines: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)
    tiers: Tuple[Tier, ...] = ()
    meters: Mapping[str, str] = field(default_factory=dict)
    #: The range both sides argue from, as (low, high): what comparable cars
    #: sell for. Where a figure stands against it is the engine's to say, and
    #: a reply that puts one anywhere else is refused.
    span: Optional[Tuple[float, float]] = None

    @property
    def pays(self) -> bool:
        """Whether it is the character who pays: the player wants the money higher, and gets it."""
        return self.player_wants == "higher" and self.unit not in ("percent", "number")

    @property
    def paid(self) -> bool:
        """Whether it is the character who is paid, and the player who pays."""
        return self.player_wants == "lower" and self.unit not in ("percent", "number")

    @property
    def sign(self) -> int:
        """+1 when a higher figure is better for the player, -1 when lower is."""
        return 1 if self.player_wants == "higher" else -1

    def better_for_player(self, a: float, b: float) -> bool:
        """Whether figure ``a`` is strictly better for the player than ``b``."""
        return self.sign * (float(a) - float(b)) > 0.004

    def at_least_as_good_for_player(self, a: float, b: float) -> bool:
        return self.sign * (float(a) - float(b)) > -0.005

    def nothing_yet(self, value: Optional[float]) -> bool:
        """Whether ``value`` is the nothing a payer opens with (``opening: 0``).

        A client who asks for more work and mentions no money has put no
        figure on the table. The engine says so, and never "$0".
        """
        return value is not None and self.opening == 0 and abs(float(value)) < 0.005

    @property
    def best_available(self) -> float:
        """The best figure the character will ever put on the table."""
        if self.final is not None:
            return self.final.value
        return self.ladder[-1] if self.ladder else self.opening


@dataclass(frozen=True)
class OrderItem:
    id: str
    label: str
    price: float
    #: How the item is named in the player's line. A Latin name is also found in the plural.
    phrases: Tuple[str, ...]
    #: A move made when the item is put on the bill ("ordered a drink").
    counts_as: Optional[str] = None


#: What a line can leave open about an order (``bill_names.py`` has the
#: reasons), by the name of the scenario's line that asks about it.
ORDER_QUESTIONS = ("which", "how_many", "not_sold", "not_on_menu", "in_place", "which_off")


@dataclass(frozen=True)
class Order:
    """A bill the engine keeps: what the player has ordered, and what it comes to.

    The model takes the order in its own words; which items are on the bill,
    and the sum, are code's (``bill.py``). ``frames`` and ``asking`` are the
    scenario's own words for asking for an item and for asking about one, on
    top of the usual ones.
    """

    unit: str
    items: Tuple[OrderItem, ...]
    frames: Tuple[str, ...] = ()
    asking: Tuple[str, ...] = ()
    #: The move that asks for the total.
    bill_on: Optional[str] = None
    #: Lines in the character's voice that give the bill, with ``{total}``.
    bill_lines: Tuple[str, ...] = ()
    #: Lines in the character's voice that say what the things come to that
    #: the player asks the price of, with ``{total}``: "Eso son {total}."
    price_lines: Tuple[str, ...] = ()
    #: Lines in the character's voice that ask what the player's line left
    #: open, with ``{items}``: one of ``ORDER_QUESTIONS``, and its wordings.
    questions: Tuple[Tuple[str, Tuple[str, ...]], ...] = ()

    def item(self, item_id: str) -> Optional[OrderItem]:
        return next((i for i in self.items if i.id == item_id), None)

    def total(self, tab: Mapping[str, int]) -> float:
        return round(sum(item.price * tab.get(item.id, 0) for item in self.items), 2)

    def question(self, why: str, names: Sequence[str], turn: int = 0) -> str:
        """The scenario's own question about the items called ``names``, or "" where it has none for ``why``."""
        wordings = dict(self.questions).get(why.replace(" ", "_"), ())
        if not wordings:
            return ""
        listed = ("、" if any(CJK.search(name) for name in names) else ", ").join(names)
        return wordings[turn % len(wordings)].replace("{items}", listed)


@dataclass(frozen=True)
class NumberGuard:
    """Which figures in the character's lines the engine checks."""

    unit: str = "usd"
    check_range: Optional[Tuple[float, float]] = None
    #: Check every amount written as money, whatever its size.
    strict_money: bool = False
    #: Check every percentage too ("a 12% raise"), where the unit is money.
    percent: bool = False
    scale: str = SCALE_NONE
    #: A negotiation's ``percent_of``: a percentage is read as the figure it
    #: names, rounded to ``percent_round``, and held to the same rules.
    percent_of: Optional[float] = None
    percent_round: float = 0.01
    #: Lines in the character's voice for a reply that had to be thrown away
    #: whole, used in turn. They state no figure.
    fallback: Tuple[str, ...] = ()


@dataclass(frozen=True)
class ScenarioLogic:
    summary: str = ""
    explain: Tuple[str, ...] = ()
    npc_rules: Tuple[str, ...] = ()
    facts: Tuple[Fact, ...] = ()
    moves: Tuple[Move, ...] = ()
    stages: Tuple[Stage, ...] = ()
    fail_on: Tuple[Requirement, ...] = ()
    success_requires: Tuple[Requirement, ...] = ()
    negotiation: Optional[Negotiation] = None
    numbers: Optional[NumberGuard] = None
    #: Show the player which stage the conversation is in while it is played
    #: ("Question 2 of 4"). Off by default: a character's pattern is usually
    #: for the player to find out, and the debrief shows it either way.
    show_stages: bool = False
    #: "success" / "failure" -> (label, text): what an ending decided by the
    #: stages or by ``fail_on`` is called. A negotiation names its own in
    #: ``outcomes``.
    endings: Mapping[str, Tuple[str, str]] = field(default_factory=dict)
    #: State variables set from the stages and moves on record. A negotiation
    #: names its own in ``negotiation.meters``.
    meters: Mapping[str, Meter] = field(default_factory=dict)
    #: "success" / "failure" -> the character's own last lines for that
    #: ending, used in turn when the model's closing line could not be.
    closing_lines: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)
    #: A bill the engine keeps (a café, a shop).
    order: Optional[Order] = None

    def move(self, move_id: str) -> Optional[Move]:
        return next((m for m in self.moves if m.id == move_id), None)

    @property
    def rules_each_turn(self) -> bool:
        """Whether every player line gets a ruling: a negotiation, stages, or a bill."""
        return self.negotiation is not None or bool(self.stages) or self.order is not None

    @property
    def model_moves(self) -> List[Move]:
        """The moves the model is asked to report, in authored order."""
        return [m for m in self.moves if m.by_model]

    @property
    def public_moves(self) -> List[Move]:
        return [m for m in self.moves if m.public]

    @property
    def derived_variables(self) -> List[str]:
        """State variables the engine computes, which the model must not move."""
        return list(self.negotiation.meters) if self.negotiation else list(self.meters)

    @property
    def guard(self) -> Optional[NumberGuard]:
        """The figure check that applies: the negotiation's, else ``numbers``."""
        if self.negotiation is not None:
            neg = self.negotiation
            return NumberGuard(
                unit=neg.unit, check_range=neg.check_range, scale=neg.scale,
                percent_of=neg.percent_of, percent_round=neg.round_to,
            )
        if self.numbers is None and self.order is not None:
            # Every price the character says is the menu's, or the bill's total.
            return NumberGuard(unit=self.order.unit, strict_money=True)
        return self.numbers


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def _mapping(value: Any, path: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise LogicError(path, "must be a mapping")
    return value


def _known(data: Mapping[str, Any], path: str, keys: Sequence[str]) -> None:
    """Refuse a key the engine does not read: a misspelt rule is a rule that never applies."""
    for key in data:
        if key not in keys:
            raise LogicError(
                f"{path}.{key}" if path else f".{key}",
                f"is not a key the engine reads here (expected one of: {', '.join(keys)})",
            )


def _text(value: Any, path: str, *, required: bool = True) -> str:
    if value is None and not required:
        return ""
    if not isinstance(value, str) or not value.strip():
        raise LogicError(path, "must be a non-empty string")
    return " ".join(value.split())


def _number(value: Any, path: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LogicError(path, "must be a number")
    return float(value)


def _id(value: Any, path: str) -> str:
    if not isinstance(value, str) or not _ID.match(value):
        raise LogicError(path, "must be a snake_case id (a-z, 0-9, _)")
    return value


def _strings(value: Any, path: str) -> Tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise LogicError(path, "must be a list of strings")
    return tuple(_text(item, f"{path}[{i}]") for i, item in enumerate(value))


def _unique(ids: Iterable[str], path: str) -> None:
    seen: set = set()
    for item in ids:
        if item in seen:
            raise LogicError(path, f"duplicate id {item!r}")
        seen.add(item)


def _range(value: Any, path: str) -> Tuple[float, float]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)) or len(value) != 2:
        raise LogicError(path, "must be [lowest, highest]")
    low, high = _number(value[0], f"{path}[0]"), _number(value[1], f"{path}[1]")
    if not low < high:
        raise LogicError(path, "the lowest figure must be below the highest")
    return low, high


def _scale(value: Any, path: str) -> str:
    if value is None:
        return SCALE_NONE
    if value not in (SCALE_NONE, SCALE_HUNDREDS, SCALE_THOUSANDS):
        raise LogicError(path, "must be none, hundreds or thousands")
    return value


def _unit(value: Any, path: str) -> str:
    if value is None:
        return "number"
    if value not in UNITS:
        raise LogicError(path, f"must be one of {', '.join(UNITS)}")
    return value


def _parse_facts(raw: Any) -> Tuple[Fact, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise LogicError(".facts", "must be a list")
    facts: List[Fact] = []
    for i, item in enumerate(raw):
        path = f".facts[{i}]"
        data = _mapping(item, path)
        _known(data, path, ("id", "label", "value", "unit", "visibility", "sayable"))
        value = data.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise LogicError(f"{path}.value", "must be a number or a string")
        visibility = data.get("visibility", "public")
        if visibility not in ("public", "private"):
            raise LogicError(f"{path}.visibility", "must be public or private")
        public = visibility == "public"
        sayable = data.get("sayable", public)
        if not isinstance(sayable, bool):
            raise LogicError(f"{path}.sayable", "must be true or false")
        label = _text(data.get("label"), f"{path}.label")
        if public and sayable:
            _neutral(label, f"{path}.label")
        facts.append(Fact(
            id=_id(data.get("id"), f"{path}.id"),
            label=label,
            value=float(value) if isinstance(value, (int, float)) else " ".join(value.split()),
            unit=_unit(data.get("unit"), f"{path}.unit") if isinstance(value, (int, float)) else "text",
            public=public,
            sayable=sayable,
        ))
    _unique((f.id for f in facts), ".facts")
    return tuple(facts)


def _phrases(raw: Any, path: str) -> Tuple[str, ...]:
    """Phrases as written, each checked to say something."""
    phrases = tuple(p.lower() for p in _strings(raw, path))
    for phrase in phrases:
        try:
            phrase_pattern(phrase)
        except ValueError as problem:
            raise LogicError(path, f"{phrase!r} {problem}") from None
    return phrases


def _parse_moves(raw: Any) -> Tuple[Move, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise LogicError(".moves", "must be a list")
    moves: List[Move] = []
    for i, item in enumerate(raw):
        path = f".moves[{i}]"
        data = _mapping(item, path)
        _known(data, path, ("id", "label", "description", "detect", "visibility"))
        detect = _mapping(data.get("detect") or {}, f"{path}.detect")
        _known(detect, f"{path}.detect", (
            "phrases", "with", "without", "yes_to", "no_to", "number", "both", "model", "unless_negated", "unless_asked",
            "unless_followed", "unless_others", "order", "question", "cited_price",
        ))
        cited_price = detect.get("cited_price", False)
        if not isinstance(cited_price, bool):
            raise LogicError(f"{path}.detect.cited_price", "must be true or false")
        by_order = detect.get("order", False)
        if not isinstance(by_order, bool):
            raise LogicError(f"{path}.detect.order", "must be true or false")
        question = detect.get("question", False)
        if not isinstance(question, bool):
            raise LogicError(f"{path}.detect.question", "must be true or false")
        phrases = _phrases(detect.get("phrases"), f"{path}.detect.phrases")
        also = _phrases(detect.get("with"), f"{path}.detect.with")
        if also and not phrases:
            raise LogicError(
                f"{path}.detect.with",
                "has no effect without phrases: it says what else the sentence must say",
            )
        number = detect.get("number")
        if number is not None and number not in ("money", "percent", "money_or_percent", "any"):
            raise LogicError(f"{path}.detect.number", "must be money, percent, money_or_percent or any")
        by_model = detect.get("model", False)
        if not isinstance(by_model, bool):
            raise LogicError(f"{path}.detect.model", "must be true or false")
        unless_negated = detect.get("unless_negated", False)
        if not isinstance(unless_negated, bool):
            raise LogicError(f"{path}.detect.unless_negated", "must be true or false")
        unless_asked = detect.get("unless_asked", False)
        if not isinstance(unless_asked, bool) and unless_asked != "facts":
            raise LogicError(f"{path}.detect.unless_asked", "must be true, false or facts")
        unless_followed = detect.get("unless_followed", False)
        if not isinstance(unless_followed, bool):
            raise LogicError(f"{path}.detect.unless_followed", "must be true or false")
        unless_others = detect.get("unless_others", False)
        if not isinstance(unless_others, bool):
            raise LogicError(f"{path}.detect.unless_others", "must be true or false")
        without = _phrases(detect.get("without"), f"{path}.detect.without")
        yes_to = _phrases(detect.get("yes_to"), f"{path}.detect.yes_to")
        no_to = _phrases(detect.get("no_to"), f"{path}.detect.no_to")
        if cited_price and (number is not None or also):
            raise LogicError(
                f"{path}.detect.cited_price",
                "cannot be used with `number` or `with`: it finds the figure, and whose it is, by itself",
            )
        for name, used in (
            ("unless_asked", bool(unless_asked)), ("unless_negated", unless_negated),
            ("unless_followed", unless_followed), ("unless_others", unless_others), ("without", bool(without)),
        ):
            if used and not phrases and not (cited_price and name in ("unless_asked", "without")):
                raise LogicError(
                    f"{path}.detect.{name}",
                    "has no effect without phrases: it says which phrases do not count",
                )
        if unless_followed and also:
            raise LogicError(
                f"{path}.detect.unless_followed",
                "cannot be used with `with`: one reads the whole line, the other a sentence of it",
            )
        both = detect.get("both", False)
        if not isinstance(both, bool):
            raise LogicError(f"{path}.detect.both", "must be true or false")
        if both and not (phrases and number is not None):
            raise LogicError(
                f"{path}.detect.both", "needs phrases and number: it asks for one of each in the same line"
            )
        if (
            not (phrases or yes_to or no_to) and number is None and not by_model and not by_order and not question
            and not cited_price
        ):
            raise LogicError(
                f"{path}.detect",
                "needs phrases, yes_to, no_to, number, cited_price, question, order or model: nothing would ever find this move",
            )
        description = _text(data.get("description"), f"{path}.description", required=False)
        if by_model and not description:
            raise LogicError(
                f"{path}.description",
                "is required when the model finds the move: it is the definition the model judges by",
            )
        visibility = data.get("visibility", "public")
        if visibility not in ("public", "hidden"):
            raise LogicError(f"{path}.visibility", "must be public or hidden")
        moves.append(Move(
            id=_id(data.get("id"), f"{path}.id"),
            label=_neutral(_text(data.get("label"), f"{path}.label"), f"{path}.label"),
            description=description,
            phrases=phrases,
            also=also,
            number=number,
            both=both,
            by_model=by_model,
            public=visibility == "public",
            unless_negated=unless_negated,
            unless_asked=unless_asked is True,
            unless_fact_asked=unless_asked == "facts",
            unless_followed=unless_followed,
            unless_others=unless_others,
            without=without,
            yes_to=yes_to,
            no_to=no_to,
            by_order=by_order,
            question=question,
            cited_price=cited_price,
        ))
    _unique((m.id for m in moves), ".moves")
    if any(m.id == OFFER for m in moves):
        raise LogicError(".moves", f"{OFFER!r} is reserved for the figure the player names")
    return tuple(moves)


def _move_refs(raw: Any, path: str, moves: Tuple[Move, ...], *, allow_offer: bool = False,
               code_only: bool = False, allow_any: bool = False) -> Tuple[str, ...]:
    refs = _strings(raw, path)
    by_id = {m.id: m for m in moves}
    for ref in refs:
        if allow_offer and ref == OFFER:
            continue
        if allow_any and ref == ANY_REPLY:
            continue
        move = by_id.get(ref)
        if move is None:
            raise LogicError(path, f"names the move {ref!r}, which logic.moves does not define")
        if code_only and not move.by_code:
            raise LogicError(
                path,
                f"the move {ref!r} is found only by the model, a turn late; a rule that changes "
                "this turn's ruling needs a move code can find (detect.phrases or detect.number)",
            )
    return refs


def _parse_stages(raw: Any, moves: Tuple[Move, ...]) -> Tuple[Stage, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise LogicError(".stages", "must be a list")
    stages: List[Stage] = []
    for i, item in enumerate(raw):
        path = f".stages[{i}]"
        data = _mapping(item, path)
        _known(data, path, (
            "id", "label", "instruction", "follow_up", "advance_on", "after_replies", "ends",
            "counts_earlier", "withhold", "never_says", "line", "needs", "unmet", "unmet_line", "wants_answer",
        ))
        ends = data.get("ends")
        if ends is not None and ends not in ENDINGS:
            raise LogicError(f"{path}.ends", "must be success or failure")
        advance_on = _move_refs(
            data.get("advance_on"), f"{path}.advance_on", moves, allow_any=True
        )
        if not advance_on:
            raise LogicError(
                f"{path}.advance_on", "is required: without a move that completes it, a stage never ends"
            )
        counts_earlier = data.get("counts_earlier", False)
        if not isinstance(counts_earlier, bool):
            raise LogicError(f"{path}.counts_earlier", "must be true or false")
        if counts_earlier and all(m == ANY_REPLY for m in advance_on):
            raise LogicError(
                f"{path}.counts_earlier",
                f"has no meaning with {ANY_REPLY} alone: that stage is completed by the line after "
                "it is played, and there is no move to have made earlier",
            )
        wants_answer = data.get("wants_answer", False)
        if not isinstance(wants_answer, bool):
            raise LogicError(f"{path}.wants_answer", "must be true or false")
        if wants_answer and ANY_REPLY not in advance_on:
            raise LogicError(
                f"{path}.wants_answer",
                f"has no effect without {ANY_REPLY} in advance_on: a stage that only a move "
                "completes waits for that move whatever else is said",
            )
        withhold = tuple(p.lower() for p in _strings(data.get("withhold"), f"{path}.withhold"))
        lines = _line_variants(data["line"], f"{path}.line") if data.get("line") is not None else ()
        if withhold and not lines:
            raise LogicError(
                f"{path}.line",
                "is required with withhold: it is what the character says when a reply that "
                "granted too much had to be thrown away",
            )
        never_says = tuple(p.lower() for p in _strings(data.get("never_says"), f"{path}.never_says"))
        if never_says and not lines:
            raise LogicError(
                f"{path}.line",
                "is required with never_says: it is what the character says when a reply that "
                "said what is not so had to be thrown away",
            )
        needs = _parse_requirements(data.get("needs"), moves, f"stages[{i}].needs")
        unmet = _text(data.get("unmet"), f"{path}.unmet", required=False)
        if unmet and not needs:
            raise LogicError(f"{path}.unmet", "has no effect without needs")
        unmet_lines = (
            _line_variants(data["unmet_line"], f"{path}.unmet_line")
            if data.get("unmet_line") is not None else ()
        )
        if unmet_lines and not needs:
            raise LogicError(f"{path}.unmet_line", "has no effect without needs")
        after_replies = data.get("after_replies", 1)
        if isinstance(after_replies, bool) or not isinstance(after_replies, int) or after_replies < 1:
            raise LogicError(f"{path}.after_replies", "must be a whole number of 1 or more")
        if after_replies > 1 and ANY_REPLY not in advance_on:
            raise LogicError(
                f"{path}.after_replies",
                f"has no effect without {ANY_REPLY} in advance_on: it says how many replies "
                "the stage lasts before the player's next line completes it",
            )
        stages.append(Stage(
            id=_id(data.get("id"), f"{path}.id"),
            label=_text(data.get("label"), f"{path}.label"),
            instruction=_text(data.get("instruction"), f"{path}.instruction"),
            advance_on=advance_on,
            ends=ends,
            counts_earlier=counts_earlier,
            withhold=withhold,
            never_says=never_says,
            lines=lines,
            needs=needs,
            unmet=unmet,
            unmet_lines=unmet_lines,
            after_replies=after_replies,
            follow_up=_text(data.get("follow_up"), f"{path}.follow_up", required=False),
            wants_answer=wants_answer,
        ))
    _unique((s.id for s in stages), ".stages")
    for i, stage in enumerate(stages[:-1]):
        if stage.ends is not None:
            raise LogicError(f".stages[{i}].ends", "only the last stage may end the conversation")
    for i, stage in enumerate(stages):
        # A stage's own line is held to what the stage withholds and never says, like any reply.
        from .withheld import says_outright, says_withheld  # local, like the engine's other reading

        for key, own in (("line", stage.lines), ("unmet_line", stage.unmet_lines)):
            for j, line in enumerate(own):
                granted = says_withheld(line, stage.withhold, puts=True) if stage.withhold else None
                if granted is not None:
                    raise LogicError(
                        f".stages[{i}].{key}" + (f"[{j}]" if len(own) > 1 else ""),
                        f"grants {granted!r}, which this stage withholds",
                    )
                untrue = says_outright(line, stage.never_says) if stage.never_says else None
                if untrue is not None:
                    raise LogicError(
                        f".stages[{i}].{key}" + (f"[{j}]" if len(own) > 1 else ""),
                        f"says {untrue!r}, which this stage never says",
                    )
    return tuple(stages)


def _parse_requirements(
    raw: Any, moves: Tuple[Move, ...], key: str = "success_requires"
) -> Tuple[Requirement, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise LogicError(f".{key}", "must be a list")
    known = {m.id for m in moves}
    out: List[Requirement] = []
    for i, item in enumerate(raw):
        path = f".{key}[{i}]"
        if isinstance(item, str):
            move, at_least = item, 1
        else:
            data = _mapping(item, path)
            _known(data, path, ("move", "at_least"))
            move = data.get("move")
            at_least = data.get("at_least", 1)
        if move not in known:
            raise LogicError(path, f"names the move {move!r}, which logic.moves does not define")
        if isinstance(at_least, bool) or not isinstance(at_least, int) or at_least < 1:
            raise LogicError(f"{path}.at_least", "must be a whole number of 1 or more")
        out.append(Requirement(move=move, at_least=at_least))
    return tuple(out)


def _parse_negotiation(
    raw: Any,
    moves: Tuple[Move, ...],
    variables: Optional[Iterable[str]],
    facts: Sequence[Fact] = (),
) -> Optional[Negotiation]:
    if raw is None:
        return None
    path = ".negotiation"
    data = _mapping(raw, path)
    _known(data, path, (
        "quantity", "player_wants", "player_party", "stance", "subject", "plausible", "opening", "ladder",
        "concede_on", "min_raise", "lowball", "final", "limit", "target", "round_to",
        "lines", "outcomes", "meters", "range",
    ))
    quantity = _mapping(data.get("quantity") or {}, f"{path}.quantity")
    _known(quantity, f"{path}.quantity", ("label", "unit", "scale", "percent_of", "on_top_of"))
    percent_of: Optional[float] = None
    if quantity.get("percent_of") is not None:
        percent_of = _number(quantity["percent_of"], f"{path}.quantity.percent_of")
        if percent_of <= 0:
            raise LogicError(f"{path}.quantity.percent_of", "must be above 0")
        if quantity.get("unit") == "percent":
            raise LogicError(
                f"{path}.quantity.percent_of",
                "has no effect here: the quantity is itself a percentage",
            )
    on_top_of: Optional[float] = None
    if quantity.get("on_top_of") is not None:
        qpath = f"{path}.quantity.on_top_of"
        base = {fact.id: fact for fact in facts}.get(_id(quantity["on_top_of"], qpath))
        if base is None:
            raise LogicError(qpath, "is not the id of a fact in facts")
        if base.unit != _unit(quantity.get("unit", "usd"), f"{path}.quantity.unit"):
            raise LogicError(qpath, "must be a fact with a figure in the unit being negotiated")
        if not (base.public and base.sayable):
            raise LogicError(qpath, "must be a fact both sides know: a total is taken apart by it out loud")
        on_top_of = float(base.value)
    wants = data.get("player_wants")
    if wants not in ("lower", "higher"):
        raise LogicError(f"{path}.player_wants", "must be lower or higher")
    sign = 1 if wants == "higher" else -1

    def better(a: float, b: float) -> bool:
        return sign * (a - b) > 0.004

    opening = _number(data.get("opening"), f"{path}.opening")
    raw_ladder = data.get("ladder") or []
    if not isinstance(raw_ladder, Sequence) or isinstance(raw_ladder, (str, bytes)):
        raise LogicError(f"{path}.ladder", "must be a list of figures")
    ladder = tuple(_number(v, f"{path}.ladder[{i}]") for i, v in enumerate(raw_ladder))
    previous = opening
    for i, step in enumerate(ladder):
        if not better(step, previous):
            raise LogicError(
                f"{path}.ladder[{i}]",
                f"{step:g} is not a concession from {previous:g}: every step must be better "
                f"for the player ({wants}) than the one before",
            )
        previous = step

    final: Optional[FinalOffer] = None
    if data.get("final") is not None:
        fdata = _mapping(data["final"], f"{path}.final")
        if True in fdata or "on" in fdata:
            # YAML reads a bare ``on:`` key as the boolean true.
            raise LogicError(
                f"{path}.final.on", "is written concede_on, as on the ladder: YAML reads a bare 'on' as true"
            )
        _known(
            fdata, f"{path}.final",
            ("value", "note", "concede_on", "conditional", "terms", "without_terms", "withhold"),
        )
        value = _number(fdata.get("value"), f"{path}.final.value")
        if not better(value, previous):
            raise LogicError(
                f"{path}.final.value",
                f"{value:g} is not better for the player than the last step ({previous:g})",
            )
        on = _move_refs(
            fdata.get("concede_on"), f"{path}.final.concede_on", moves, allow_offer=True, code_only=True
        ) or (OFFER,)
        if fdata.get("conditional") is True and (OFFER in on):
            # Terms are put forward in words, and a figure is not one of them.
            raise LogicError(
                f"{path}.final.concede_on",
                "with conditional, lists the moves by which the player puts the terms forward "
                "(and not offer): they are what buys the last offer",
            )
        conditional = fdata.get("conditional", False)
        if not isinstance(conditional, bool):
            raise LogicError(f"{path}.final.conditional", "must be true or false")
        note = _text(fdata.get("note"), f"{path}.final.note", required=False)
        if conditional and not note:
            raise LogicError(
                f"{path}.final.note", "is required with conditional: it states the terms the offer comes with"
            )
        said_as = {
            key: _strings(fdata.get(key), f"{path}.final.{key}") for key in ("terms", "without_terms")
        }
        for key, words in said_as.items():
            if words and not conditional:
                raise LogicError(
                    f"{path}.final.{key}",
                    "has no effect here: only a last offer with terms (conditional) has words for them",
                )
        withhold = tuple(p.lower() for p in _strings(fdata.get("withhold"), f"{path}.final.withhold"))
        if withhold and not note:
            raise LogicError(
                f"{path}.final.withhold", "needs a note that says it: the last offer's own line is where the player hears of it"
            )
        final = FinalOffer(
            value=value, note=note, on=on, conditional=conditional,
            terms=said_as["terms"], without_terms=said_as["without_terms"], withhold=withhold,
        )
        if not conditional:
            # A last offer that comes with terms may go past the limit: the
            # limit is for the deal as it stands, and the terms buy the rest.
            previous = value

    limit: Optional[float] = None
    if data.get("limit") is not None:
        limit = _number(data["limit"], f"{path}.limit")
        if better(previous, limit):
            raise LogicError(
                f"{path}.limit",
                f"the last figure on the table ({previous:g}) goes past the limit ({limit:g})",
            )

    check_range = _range(data.get("plausible"), f"{path}.plausible")
    if opening == 0 and wants != "higher":
        raise LogicError(
            f"{path}.opening",
            "0 means nothing has been offered yet, which only a payer can open with (player_wants: higher)",
        )
    # An opening of 0 is no figure at all, so it has no place in the range.
    for name, figure in [("opening", opening if opening != 0 else None), ("limit", limit), *[
        (f"ladder[{i}]", v) for i, v in enumerate(ladder)
    ], ("final.value", final.value if final else None)]:
        if figure is not None and not (check_range[0] <= figure <= check_range[1]):
            raise LogicError(
                f"{path}.{name}",
                f"{figure:g} is outside plausible {list(check_range)}: the engine would not "
                "recognise its own figure",
            )

    lowball: Optional[float] = None
    if data.get("lowball") is not None:
        lowball = _number(data["lowball"], f"{path}.lowball")
        if not better(lowball, previous if limit is None else limit):
            raise LogicError(
                f"{path}.lowball",
                "must be further from the character's price than its limit, or fair offers "
                "would be treated as lowballs",
            )

    target = None
    if data.get("target") is not None:
        target = _number(data["target"], f"{path}.target")

    # The range both sides argue from: two of the scenario's facts.
    span: Optional[Tuple[float, float]] = None
    if data.get("range") is not None:
        rpath = f"{path}.range"
        rdata = _mapping(data["range"], rpath)
        _known(rdata, rpath, ("low", "high"))
        unit = _unit(quantity.get("unit", "usd"), f"{path}.quantity.unit")
        by_id = {fact.id: fact for fact in facts}
        ends: List[float] = []
        for end in ("low", "high"):
            fact = by_id.get(_id(rdata.get(end), f"{rpath}.{end}"))
            if fact is None:
                raise LogicError(f"{rpath}.{end}", "is not the id of a fact in facts")
            if fact.unit != unit:  # a fact that is not a figure has the unit "text"
                raise LogicError(
                    f"{rpath}.{end}",
                    f"must be a fact with a figure in {unit}, the unit being negotiated",
                )
            if not fact.sayable:
                raise LogicError(
                    f"{rpath}.{end}",
                    "must be a fact the character may say: the range is told to the model, "
                    "and its replies are held to it",
                )
            ends.append(float(fact.value))
        if not ends[1] - ends[0] > 0.005:
            raise LogicError(rpath, "low must be below high")
        span = (ends[0], ends[1])

    concede_on = _move_refs(
        data.get("concede_on"), f"{path}.concede_on", moves, allow_offer=True, code_only=True
    ) or (OFFER,)

    round_to = _number(data.get("round_to", 1), f"{path}.round_to")
    if round_to <= 0:
        raise LogicError(f"{path}.round_to", "must be above 0")
    min_raise = _number(data.get("min_raise", round_to), f"{path}.min_raise")
    if min_raise <= 0:
        raise LogicError(f"{path}.min_raise", "must be above 0")

    lines_raw = _mapping(data.get("lines") or {}, f"{path}.lines")
    lines: Dict[str, Tuple[str, ...]] = {}
    for key, value in lines_raw.items():
        if key not in ("hold", "counter", "final", "hold_final", "accept", "lowball", "choice", "market", "nothing"):
            raise LogicError(f"{path}.lines.{key}", "is not a line the engine uses")
        variants = _line_variants(value, f"{path}.lines.{key}")
        if key == "nothing":
            # What the character says while it has offered nothing.
            if opening != 0:
                raise LogicError(
                    f"{path}.lines.nothing",
                    "has no effect here: the character opens with a figure (opening is not 0)",
                )
            for i, line in enumerate(variants):
                if "{" in line or "}" in line:
                    raise LogicError(
                        f"{path}.lines.nothing" + (f"[{i}]" if len(variants) > 1 else ""),
                        "takes nothing in braces: there is no figure to state",
                    )
            lines[key] = variants
            continue
        if key == "choice" and (final is None or not final.conditional):
            raise LogicError(
                f"{path}.lines.choice",
                "has no effect here: only a last offer with terms (final.conditional) leaves two offers standing",
            )
        if key == "market" and span is None:
            raise LogicError(f"{path}.lines.market", "has no effect here: it says what the range is, and there is none (range)")
        for i, line in enumerate(variants):
            where = f"{path}.lines.{key}" + (f"[{i}]" if len(variants) > 1 else "")
            if key == "market":
                # What others go for, and where the character stands.
                try:
                    line.format(low="", high="", price="", label="")
                except (KeyError, IndexError, ValueError):
                    raise LogicError(where, "may use only {low}, {high}, {price} and {label} in braces") from None
                if "{low}" not in line or "{high}" not in line:
                    raise LogicError(where, "must say {low} and {high}: it is the line that answers what others go for")
            elif key == "choice":
                # The line that states both standing offers.
                try:
                    line.format(price="", plain="", label="", note="")
                except (KeyError, IndexError, ValueError):
                    raise LogicError(
                        where, "may use only {price}, {plain}, {label} and {note} in braces",
                    ) from None
                if "{plain}" not in line:
                    raise LogicError(
                        where, "must say {plain}: the figure that stands without the last offer's terms",
                    )
            else:
                try:
                    line.format(price="", offer="", label="", note="")
                except (KeyError, IndexError, ValueError):
                    raise LogicError(
                        where, "may use only {price}, {offer}, {label} and {note} in braces",
                    ) from None
            if "{price}" not in line:
                raise LogicError(
                    where,
                    "must say {price}: it is the line that puts the character's figure on record",
                )
        lines[key] = variants

    tiers: List[Tier] = []
    raw_tiers = data.get("outcomes") or []
    if not isinstance(raw_tiers, Sequence) or isinstance(raw_tiers, (str, bytes)):
        raise LogicError(f"{path}.outcomes", "must be a list")
    last_threshold: Optional[float] = None
    for i, item in enumerate(raw_tiers):
        tpath = f"{path}.outcomes[{i}]"
        tdata = _mapping(item, tpath)
        _known(tdata, tpath, ("id", "label", "text", "ending", "at_or_better"))
        ending = tdata.get("ending", "success")
        if ending not in ENDINGS:
            raise LogicError(f"{tpath}.ending", "must be success or failure")
        threshold = tdata.get("at_or_better")
        if threshold is not None:
            threshold = _number(threshold, f"{tpath}.at_or_better")
            if last_threshold is not None and not better(last_threshold, threshold):
                raise LogicError(tpath, "outcomes must be listed best first")
            last_threshold = threshold
        elif i != len(raw_tiers) - 1:
            raise LogicError(tpath, "only the last outcome may leave out at_or_better")
        tiers.append(Tier(
            id=_id(tdata.get("id"), f"{tpath}.id"),
            label=_text(tdata.get("label"), f"{tpath}.label"),
            text=_text(tdata.get("text"), f"{tpath}.text", required=False),
            ending=ending,
            at_or_better=threshold,
        ))
    _unique((t.id for t in tiers), f"{path}.outcomes")

    stance = _text(data.get("stance"), f"{path}.stance", required=False)
    kept_back = {*ladder, limit, final.value if final is not None else None} - {opening}
    for amount in find_amounts(stance, _scale(quantity.get("scale"), f"{path}.quantity.scale")):
        if amount.value in kept_back:
            raise LogicError(f"{path}.stance", f"names {amount.value:g}, which the character is not to know yet")

    meters_raw = _mapping(data.get("meters") or {}, f"{path}.meters")
    meters: Dict[str, str] = {}
    known_variables = set(variables) if variables is not None else None
    for name, formula in meters_raw.items():
        if formula not in METER_FORMULAS:
            raise LogicError(
                f"{path}.meters.{name}", f"must be one of {', '.join(METER_FORMULAS)}"
            )
        if known_variables is not None and name not in known_variables:
            raise LogicError(
                f"{path}.meters.{name}", "is not a variable in state.variables"
            )
        meters[str(name)] = formula

    return Negotiation(
        label=_text(quantity.get("label", "price"), f"{path}.quantity.label"),
        unit=_unit(quantity.get("unit", "usd"), f"{path}.quantity.unit"),
        player_wants=wants,
        opening=opening,
        ladder=ladder,
        check_range=check_range,
        scale=_scale(quantity.get("scale"), f"{path}.quantity.scale"),
        percent_of=percent_of,
        on_top_of=on_top_of,
        concede_on=concede_on,
        lowball=lowball,
        final=final,
        limit=limit,
        target=target,
        round_to=round_to,
        min_raise=min_raise,
        player_party=_text(data.get("player_party", "the player"), f"{path}.player_party"),
        stance=stance,
        subject=_strings(data.get("subject"), f"{path}.subject"),
        lines=lines,
        tiers=tuple(tiers),
        meters=meters,
        span=span,
    )


def _line_variants(value: Any, path: str) -> Tuple[str, ...]:
    """One line, or a list of wordings of it."""
    if isinstance(value, str):
        return (_text(value, path),)
    variants = _strings(value, path)
    if not variants:
        raise LogicError(path, "must be a line, or a list of lines")
    return variants


def _parse_numbers(raw: Any) -> Optional[NumberGuard]:
    if raw is None:
        return None
    data = _mapping(raw, ".numbers")
    _known(data, ".numbers", ("unit", "check", "strict_money", "percent", "scale", "fallback"))
    strict = data.get("strict_money", False)
    if not isinstance(strict, bool):
        raise LogicError(".numbers.strict_money", "must be true or false")
    percent = data.get("percent", False)
    if not isinstance(percent, bool):
        raise LogicError(".numbers.percent", "must be true or false")
    check = data.get("check")
    check_range = _range(check, ".numbers.check") if check is not None else None
    if check_range is None and not strict:
        raise LogicError(".numbers", "needs check: [lowest, highest] or strict_money: true")
    return NumberGuard(
        unit=_unit(data.get("unit", "usd"), ".numbers.unit"),
        check_range=check_range,
        strict_money=strict,
        percent=percent,
        scale=_scale(data.get("scale"), ".numbers.scale"),
        fallback=(
            _line_variants(data["fallback"], ".numbers.fallback")
            if data.get("fallback") is not None else ()
        ),
    )


def _parse_order(raw: Any, moves: Tuple[Move, ...]) -> Optional[Order]:
    if raw is None:
        if any(m.by_order for m in moves):
            raise LogicError(".order", "is required by a move with detect.order: true")
        return None
    data = _mapping(raw, ".order")
    _known(data, ".order", ("unit", "items", "frames", "asking", "bill_on", "lines"))
    unit = _unit(data.get("unit", "usd"), ".order.unit")
    if unit in ("percent", "number"):
        raise LogicError(".order.unit", "must be a currency: a bill is money")
    raw_items = data.get("items")
    if not isinstance(raw_items, Sequence) or isinstance(raw_items, (str, bytes)) or not raw_items:
        raise LogicError(".order.items", "must be a list with at least one item")
    by_id = {m.id: m for m in moves}
    items: List[OrderItem] = []
    for i, entry in enumerate(raw_items):
        path = f".order.items[{i}]"
        item = _mapping(entry, path)
        _known(item, path, ("id", "label", "price", "phrases", "counts_as"))
        price = item.get("price")
        if isinstance(price, bool) or not isinstance(price, (int, float)) or price <= 0:
            raise LogicError(f"{path}.price", "must be a number above 0")
        phrases = tuple(p.lower() for p in _strings(item.get("phrases"), f"{path}.phrases"))
        if not phrases:
            raise LogicError(
                f"{path}.phrases", "is required: it is how the item is found in the player's line"
            )
        counts_as = item.get("counts_as")
        if counts_as is not None:
            move = by_id.get(counts_as) if isinstance(counts_as, str) else None
            if move is None or not move.by_order:
                raise LogicError(
                    f"{path}.counts_as", "must name a move declared with detect.order: true"
                )
        items.append(OrderItem(
            id=_id(item.get("id"), f"{path}.id"),
            label=_text(item.get("label"), f"{path}.label"),
            price=float(price),
            phrases=phrases,
            counts_as=counts_as,
        ))
    _unique((i.id for i in items), ".order.items")
    used = {i.counts_as for i in items}
    for i, move in enumerate(moves):
        if move.by_order and move.id not in used:
            raise LogicError(
                f".moves[{i}].detect.order", "is made by no item: name the move in an item's counts_as"
            )
    bill_on = data.get("bill_on")
    if bill_on is not None:
        move = by_id.get(bill_on) if isinstance(bill_on, str) else None
        if move is None or not move.by_code:
            raise LogicError(".order.bill_on", "must name a move that code can find")
    lines = _mapping(data.get("lines") or {}, ".order.lines")
    _known(lines, ".order.lines", ("bill", "price", *ORDER_QUESTIONS))
    given: Dict[str, Tuple[str, ...]] = {}
    for key, gives in (("bill", "the bill"), ("price", "what the player asks the price of")):
        given[key] = _line_variants(lines[key], f".order.lines.{key}") if lines.get(key) is not None else ()
        for j, line in enumerate(given[key]):
            if re.findall(r"\{(\w*)\}", line) != ["total"]:
                raise LogicError(
                    f".order.lines.{key}[{j}]",
                    f"must say {{total}} once and no other placeholder: it is the line that gives {gives}",
                )
    bill_lines = given["bill"]
    if bill_on is not None and not bill_lines:
        raise LogicError(
            ".order.lines.bill",
            "is required with bill_on: it is what the character says when a reply that got "
            "the bill wrong had to be thrown away",
        )
    questions: List[Tuple[str, Tuple[str, ...]]] = []
    for key in ORDER_QUESTIONS:
        if lines.get(key) is None:
            continue
        wordings = _line_variants(lines[key], f".order.lines.{key}")
        for j, line in enumerate(wordings):
            if re.findall(r"\{(\w*)\}", line) != ["items"]:
                raise LogicError(
                    f".order.lines.{key}[{j}]",
                    "must say {items} once and no other placeholder: it asks about what the player "
                    "ordered, and has to name it",
                )
        questions.append((key, wordings))
    return Order(
        unit=unit,
        items=tuple(items),
        frames=tuple(p.lower() for p in _strings(data.get("frames"), ".order.frames")),
        asking=tuple(p.lower() for p in _strings(data.get("asking"), ".order.asking")),
        bill_on=bill_on,
        bill_lines=bill_lines,
        price_lines=given["price"],
        questions=tuple(questions),
    )


def _parse_meters(
    raw: Any,
    moves: Tuple[Move, ...],
    stages: Tuple[Stage, ...],
    requires: Tuple[Requirement, ...],
    variables: Optional[Iterable[str]],
) -> Dict[str, Meter]:
    """``logic.meters``: the state variables a staged or scored conversation sets itself."""
    meters: Dict[str, Meter] = {}
    known_variables = set(variables) if variables is not None else None
    stage_ids = {s.id for s in stages}
    move_ids = {m.id for m in moves}
    for name, formula in _mapping(raw or {}, ".meters").items():
        path = f".meters.{name}"
        if known_variables is not None and name not in known_variables:
            raise LogicError(path, "is not a variable in state.variables")
        if formula == METER_STAGES:
            if not stages:
                raise LogicError(path, "counts stages, and this block has none")
            meter = Meter(kind=METER_STAGES)
        elif formula == METER_REQUIRED:
            if not requires:
                raise LogicError(path, "counts what success_requires lists, and this block lists nothing")
            meter = Meter(kind=METER_REQUIRED)
        elif isinstance(formula, Mapping) and "stages" in formula:
            _known(formula, path, ("stages",))
            named = _strings(formula.get("stages"), f"{path}.stages")
            if not named:
                raise LogicError(f"{path}.stages", "must name at least one stage")
            for stage_id in named:
                if stage_id not in stage_ids:
                    raise LogicError(f"{path}.stages", f"names the stage {stage_id!r}, which logic.stages does not define")
            meter = Meter(kind=METER_SOME_STAGES, stages=named)
        elif isinstance(formula, Mapping) and "move" in formula:
            _known(formula, path, ("move", "of"))
            move = formula.get("move")
            if move not in move_ids:
                raise LogicError(f"{path}.move", f"names the move {move!r}, which logic.moves does not define")
            of = formula.get("of", 1)
            if isinstance(of, bool) or not isinstance(of, int) or of < 1:
                raise LogicError(f"{path}.of", "must be a whole number of 1 or more")
            meter = Meter(kind=METER_MOVE, move=move, of=of)
        elif isinstance(formula, Mapping) and "count" in formula:
            _known(formula, path, ("count",))
            move = formula.get("count")
            if move not in move_ids:
                raise LogicError(f"{path}.count", f"names the move {move!r}, which logic.moves does not define")
            meter = Meter(kind=METER_COUNT, move=move)
        else:
            raise LogicError(
                path,
                f"must be {METER_STAGES}, {METER_REQUIRED}, {{stages: [...]}}, "
                "{move: ..., of: ...} or {count: ...}",
            )
        meters[str(name)] = meter
    return meters


def parse_logic(raw: Any, variables: Optional[Iterable[str]] = None) -> Optional[ScenarioLogic]:
    """``raw`` (a scenario's ``logic`` mapping) as ``ScenarioLogic``; None for no block.

    ``variables`` are the names in the scenario's ``state.variables``; with
    them, a meter the block claims to drive must be one the scenario declares.
    Raises ``LogicError`` for a block that could not be enforced as written.
    """
    if raw is None:
        return None
    data = _mapping(raw, "")
    _known(data, "", (
        "summary", "explain", "npc_rules", "facts", "moves", "stages", "show_stages", "fail_on",
        "success_requires", "endings", "negotiation", "numbers", "meters", "order",
    ))
    variables = list(variables) if variables is not None else None
    moves = _parse_moves(data.get("moves"))
    stages = _parse_stages(data.get("stages"), moves)
    facts = _parse_facts(data.get("facts"))
    negotiation = _parse_negotiation(data.get("negotiation"), moves, variables, facts)
    if negotiation is None:
        for i, move in enumerate(moves):
            if move.cited_price:
                raise LogicError(
                    f".moves[{i}].detect.cited_price",
                    "needs negotiation: a price argues for the player against the character's own figure",
                )
    if negotiation is not None and data.get("meters") is not None:
        raise LogicError(".meters", "belongs in negotiation.meters here: a negotiation sets its meters from its ledger")
    numbers = _parse_numbers(data.get("numbers"))
    if negotiation is not None and numbers is not None:
        raise LogicError(".numbers", "is implied by negotiation.plausible; leave it out")
    order = _parse_order(data.get("order"), moves)
    if order is not None and negotiation is not None:
        raise LogicError(
            ".order", "cannot be combined with negotiation: one figure check applies to a reply"
        )
    if order is not None and numbers is not None and numbers.unit != order.unit:
        raise LogicError(".numbers.unit", "must be the order's unit: both check the same figures")
    if negotiation is not None and stages:
        raise LogicError(
            ".stages",
            "cannot be combined with negotiation: a conversation is decided by its figure or by "
            "its stages, and each turn has one ruling",
        )
    show_stages = data.get("show_stages", False)
    if not isinstance(show_stages, bool):
        raise LogicError(".show_stages", "must be true or false")
    if show_stages and not stages:
        raise LogicError(".show_stages", "has no effect without stages")
    endings: Dict[str, Tuple[str, str]] = {}
    closing_lines: Dict[str, Tuple[str, ...]] = {}
    for kind, item in _mapping(data.get("endings") or {}, ".endings").items():
        if kind not in ENDINGS:
            raise LogicError(f".endings.{kind}", "must be success or failure")
        entry = _mapping(item, f".endings.{kind}")
        _known(entry, f".endings.{kind}", ("label", "text", "line"))
        endings[kind] = (
            _text(entry.get("label"), f".endings.{kind}.label"),
            _text(entry.get("text"), f".endings.{kind}.text", required=False),
        )
        if entry.get("line") is not None:
            closing_lines[kind] = _line_variants(entry["line"], f".endings.{kind}.line")
    if endings and negotiation is not None:
        raise LogicError(".endings", "has no effect here: a negotiation names its outcomes in negotiation.outcomes")
    success_requires = _parse_requirements(data.get("success_requires"), moves)
    logic = ScenarioLogic(
        summary=_text(data.get("summary"), ".summary"),
        explain=_strings(data.get("explain"), ".explain"),
        npc_rules=_strings(data.get("npc_rules"), ".npc_rules"),
        facts=facts,
        moves=moves,
        stages=stages,
        fail_on=_parse_requirements(data.get("fail_on"), moves, "fail_on"),
        success_requires=success_requires,
        negotiation=negotiation,
        numbers=numbers,
        show_stages=show_stages,
        endings=endings,
        closing_lines=closing_lines,
        order=order,
        meters=(
            _parse_meters(data.get("meters"), moves, stages, success_requires, variables)
            if negotiation is None else {}
        ),
    )
    if not (logic.moves or logic.stages or logic.negotiation or logic.facts or logic.order):
        raise LogicError("", "states no facts, moves, stages or negotiation: nothing to enforce")
    if negotiation is not None and logic.success_requires:
        raise LogicError(
            ".success_requires",
            "has no effect here: a negotiation succeeds on a deal, not on its meters",
        )
    if logic.success_requires and stages and stages[-1].ends == "failure":
        raise LogicError(
            ".success_requires",
            "has no effect here: the last stage ends the conversation in failure whatever was done",
        )
    return logic
