# SPDX-License-Identifier: Apache-2.0
"""What a line does to the bill.

``bill_spaced.py`` and ``bill_kana.py`` say what each sentence does with the
items it names. Here the sentences are put together: with one another ("un
cortado. No, mejor un té."), with the bill as it stands ("un café con leche"
said again orders no second one) and with what the character's last line
asked ("¿Te pongo un cruasán?" "Sí.").

Two rules decide every doubt. An item goes on the bill, or comes off it, only
where all the words that lead to it are understood: a line that is not
understood changes nothing, and the character asks. And a number says how
many there are to be, unless the line asks for one more.
"""
from __future__ import annotations

import functools
from dataclasses import dataclass, replace
from typing import Dict, List, Mapping, Optional, Sequence, Set, Tuple

from . import patterns as re
from .bill_asked import read_asked
from . import bill_corrected, bill_kana, bill_spaced
from .bill_families import Family, SoFar, families, says_which, takes_milk, with_families
from .bill_kana import KanaReader, is_japanese
from .bill_names import (
    BACK, CLEAR, DECLINE, DROP, HOW_MANY, IN_PLACE, INSTEAD_OF_IT, KEEP, LESS, MORE, NAME, NO, NOT_SOLD, SET, TAKE, WAIT,
    WANT, WHAT, WHICH, WHICH_OFF, YES, Heard, Loose, Said,
)
from .bill_spaced import SpacedReader, flat
from .model import Order
from .text import fold, is_question, split_sentences, straighten


@dataclass(frozen=True)
class BillRead:
    """What a line does to the bill."""

    #: What it puts on: (item id, how many), as said.
    ordered: Tuple[Tuple[str, int], ...] = ()
    #: What it takes off: (item id, how many). ``None`` is all of it.
    cancelled: Tuple[Tuple[str, Optional[int]], ...] = ()
    #: Items on the bill that it names again, or says yes to, and asks for no more of.
    kept: Tuple[str, ...] = ()
    #: Every item it names, whatever it does with them, and every word it says
    #: that several of them share (``Family.id``).
    named: Tuple[str, ...] = ()
    #: Items it leaves the bill as it is for, and why: ``WHICH``, ``HOW_MANY``,
    #: ``NOT_SOLD``, ``IN_PLACE`` or ``WHICH_OFF`` (``bill_names.py``).
    unclear: Tuple[Tuple[str, str], ...] = ()
    #: "Dos cafés", and which they are is still to be said: the word they
    #: share (``Family.id``), and how many. It may be from an earlier line.
    #: Never less than one.
    choosing: Optional[Tuple[str, int]] = None
    #: "Mejor dos tés": what is ``IN_PLACE`` in ``unclear``, and how many of it
    #: are wanted. A word that several items share is here as itself.
    placing: Tuple[Tuple[str, int], ...] = ()
    #: How many of each sort of an item there are then, of the items of which
    #: that is known: ("onigiri", (("鮭", 2), ("梅", 1))).
    sorts: Tuple[Tuple[str, Tuple[Tuple[str, int], ...]], ...] = ()
    #: "Solo quiero el café": what else there is on the bill, which it leaves there.
    besides: Tuple[str, ...] = ()
    #: What it wants none of, where there is none on the bill: "cancela el zumo", "no me gusta el té". A word
    #: that several items share is here as itself.
    refused: Tuple[str, ...] = ()
    #: What it asks for and, before it is over, no longer wants: the tea of "un té... no, un zumo".
    taken_back: Tuple[str, ...] = ()


@dataclass(eq=False)
class _Want:
    """An order the line makes."""

    item: str
    count: int
    #: On top of what is on the bill. Otherwise the count is how many there are to be.
    more: bool = False
    #: Asked for in an earlier line, by a word that several items share.
    earlier: bool = False
    #: Some of these have been said which: "dos cafés, uno solo..."
    begun: bool = False
    #: Which sort of it was asked for: "鮭" of "鮭のおにぎり".
    sort: str = ""


@dataclass(eq=False)
class _Entry:
    """An item as a sentence named it: what "quítalo" and "otro" go back to."""

    item: str
    does: str
    want: Optional[_Want] = None
    #: It is a product the menu does not have.
    other: bool = False
    #: Named without a number: "el té".
    bare: bool = False
    #: By a word that several items share: "el café".
    shared: bool = False


class _Line:
    """The bill, as the sentences of a line change it."""

    def __init__(
        self, order: Order, tab: Optional[Mapping[str, int]], offered: Optional[str], checked: Sequence[str],
        dropping: Optional[str], counting: Optional[str], choosing: Optional[Tuple[str, int]],
        placing: Sequence[Tuple[str, int]], together: Sequence[str], between: Sequence[str],
        amounts: Sequence[Tuple[str, int]], aside: bool, sorts: Mapping[str, Mapping[str, int]], asks_for: str = "",
    ):
        self.order = order
        self.families: Dict[str, Family] = {family.id: family for family in families(order)}
        self.has_bill = tab is not None
        self.bill = {item: count for item, count in (tab or {}).items() if count > 0}
        #: How many of each sort are on the bill, where that is known of all there are.
        self.sorts = {item: dict(by) for item, by in sorts.items() if sum(by.values()) == self.bill.get(item, 0)}
        self.offered = offered
        self.checked = [item for item in checked if item in self.bill]
        self.dropping = dropping if dropping in self.bill else None
        self.counting = counting
        #: "¿Cuál quito, el solo o el café con leche?", "¿qué te quito?": what there is to take off.
        self.may_go: Tuple[str, ...] = ()
        #: "¿Te quito el cruasán y el café?": a yes takes it all off.
        self.all_go = False
        if choosing is not None and choosing[1] < 0:
            family = self.families.get(choosing[0])
            among = family.members if family is not None else (*together, *between) or tuple(self.bill)
            self.may_go = tuple(item for item in among if item in self.bill)
            self.all_go = family is None and bool(together)
            together = between = ()
        self.together = tuple(together)
        kinds = self.families[choosing[0]].members if choosing is not None and choosing[0] in self.families else ()
        #: "¿Solo o con leche?", of the word in ``choosing``.
        self.kinds = tuple(item for item in between if item in kinds)
        self.between = tuple(item for item in between if item not in kinds)
        #: The character's last line asked about something in particular.
        self.asked_something = bool(
            offered or checked or dropping or counting or choosing or placing or together or between or aside and asks_for != bill_corrected.NOTHING
        )
        #: How many of each the character's question says. ``0`` where a yes would not say how many.
        self.amounts = dict(amounts)
        #: Its last question is about something else: "¿Los quieres calientes?"
        self.aside = aside
        #: What a no would answer (``bill_corrected.py``).
        self.asks_for = asks_for
        #: "Me he equivocado.": what a sentence before the next item says of the order there is.
        self.corrects = ""
        #: All that the character offered: one thing, several together, or one of several.
        self.on_offer = {item for item in (offered, *self.together, *self.between) if item is not None}
        self.wants: List[_Want] = []
        self.gone: Dict[str, Optional[int]] = {}
        self.named: List[str] = []
        #: What it asks for by name, and not only as one thing more ("y un té").
        self.picked: List[str] = []
        self.again: List[str] = []
        self.unclear: Dict[str, str] = {}
        #: What it says it wants only, of what is on the bill.
        self.only: List[str] = []
        #: What it names, and whether it said that none is wanted.
        self.refused: Dict[str, bool] = {}
        #: The sentence says what gives way to what: "un té en vez del café".
        self.says_of_what = False
        #: "¿Dos tés en lugar del café, o además?": what the character asked that of, and how many.
        self.placing = {item: count for item, count in placing if item not in self.bill and count > 0}
        #: "Quita el café": the line says what makes way for it.
        self.makes_way = False
        #: How many the line asks for of what it leaves to be placed.
        self.so_many: Dict[str, int] = {}
        #: What the last sentence that named items said of them, and whether it was a question.
        self.last: List[_Entry] = []
        self.asks = False
        self.answer: Optional[Loose] = None
        #: "Sí, pero...": a yes to all but what follows.
        self.agrees_but = False
        #: "Sí, pero con un café solo.": a yes, and something else besides.
        self.agrees_with = False
        #: What was offered and is wanted in another kind: "Sí, pero el café solo."
        self.not_that: Set[str] = set()
        #: What the line goes on to say after the sentence that is being read.
        self.ahead = ""
        #: The line as it was before its last no, for "...bueno, sí".
        self.before_no: Optional[Tuple[List[_Want], Dict[str, Optional[int]], str]] = None
        #: The words shared by several items that the character asked about.
        self.asked_which = {
            word for word in (*self.on_offer, counting, choosing[0] if choosing else None) if word in self.families
        }
        if choosing is not None and choosing[0] in self.families and choosing[1] > 0:
            want = _Want(choosing[0], choosing[1], earlier=True)
            self.wants.append(want)
            if not (self.on_offer or counting or self.dropping or self.checked):
                self.last = [_Entry(choosing[0], WANT, want)]

    # -- words that several items share --------------------------------------

    def _of(self, item: str) -> Optional[Family]:
        """The family that ``item`` belongs to, or is the word of."""
        return next((of for of in self.families.values() if item == of.id or item in of.members), None)

    def _open(self, family: Family) -> List[_Want]:
        """What was asked for by the word alone: "un café"."""
        return [want for want in self.wants if want.item == family.id]

    def so_far(self) -> SoFar:
        """What the next sentence is read by. A word that several items share is on the bill where one of them is."""
        on_bill: Dict[str, int] = dict(self.bill)
        near: Dict[str, int] = {}
        last = {entry.item for entry in self.last if entry.does in (WANT, KEEP)}
        for family in self.families.values():
            only = family.only_one_on(self.bill)
            if only is not None:
                on_bill[family.id] = self.bill[only]
            about = last if self.last else {*self.on_offer, *self.checked, *(self.bill if len(self.bill) == 1 else ())}
            if about.intersection(family.members):
                near[family.id] = sum(self.left(item) + self.added(item) for item in family.members)
        opened = self.asked_which | {want.item for want in self.wants if want.item in self.families}
        # "Uno con leche y otro sin leche", with two teas there, is about those.
        several = {item for item, count in self.bill.items() if count > 1 and self._of(item) is None}
        asked = {*self.on_offer, *self.checked, *(item for item in (self.counting, self.dropping) if item is not None)}
        talked_of = asked.union(several, (entry.item for entry in self.last), (want.item for want in self.wants))
        return SoFar(
            on_bill, opened, near, afresh=not (self.last or asked or several), follows=bool(self.last) and not opened,
            checked=bool(self.checked), asked=bool(asked), what_else=self.asks_for not in ("", bill_corrected.ELSE),
            no_milk=not any(takes_milk(self.order, item) for item in talked_of), offered=self._one_offered(),
        )

    def _one_offered(self) -> Dict[str, str]:
        """"¿Te pongo un café con leche?", and nothing said of it yet: the word it goes by, and the item.

        "¿Un café con leche?", of the one that is on the bill, is answered in
        the same words.
        """
        if self.offered is None and len(self.checked) == 1 and not self.last and self.dropping is None:
            asked = self._of(self.checked[0])
            return {asked.id: self.checked[0]} if asked is not None and self.left(self.checked[0]) == 1 else {}
        item = self.offered
        family = self._of(item) if item is not None else None
        if item is None or family is None or item == family.id or self.last or self.dropping is not None:
            return {}
        return {} if self.left(item) or self.amounts.get(item, 1) != 1 else {family.id: item}

    def _meant(self, said: Said, follows: Sequence[Heard] = ()) -> Said:
        """``said``, with a word that several items share as the one of them it can only be.

        "Quite el café", with one there, and "sí, el café" to "¿Te pongo un
        café con leche?". "Un café" and no yes may be another than was
        offered, and what ``follows`` in the sentence may say which:
        "sí, dos cafés, uno solo y otro con leche".
        """
        family = self.families.get(said.item)
        if family is None or self._open(family):
            return said
        choice = {*self.between, *self.kinds}
        offer = [item for item in family.members if item in self.on_offer or item in choice]
        if len(offer) == 1 and said.does == NO:
            return replace(said, item=offer[0])  # "Sí, pero el café no."
        so_many = said.count in (None, self.amounts.get(offer[0]) or 1) if len(offer) == 1 else False
        told = any(isinstance(entry, Said) and entry.part and entry.item in family.members for entry in follows)
        told = told or bool(self.ahead) and says_which(family, self.ahead)  # "Sí, un café. Solo."
        if so_many and not told and said.does in (WANT, KEEP) and not (said.theirs and said.count is not None) and (
            said.affirmed or self.agrees_but and said.count is None or not said.more and (
                said.count is None or not said.joined and (said.only and len(self.on_offer) > 1 or offer[0] in choice)
            )
        ):
            return replace(said, item=offer[0])
        there = [item for item in family.members if self.left(item) or self.added(item)]
        if len(there) != 1:
            return said
        so_many = self.left(there[0]) + self.added(there[0])
        if said.does == WANT and (said.theirs or not said.more and (said.count or 1) > so_many):
            return said  # "un café para mi amiga" may be another
        return replace(said, item=there[0])

    def _which_one(self, said: Said, family: Family) -> Optional[_Want]:
        """"Un café" is open, and the line says which: "con leche". Returns the order that makes of it."""
        waiting = self._open(family)
        if not waiting:
            return None
        if said.fixes and not said.part:
            self.wants = [want for want in self.wants if want.item != family.id]
            return None  # "un café. No, mejor un cortado."
        if said.joined and not said.part and not any(want.earlier or want.begun for want in waiting):
            return None  # "un café y un cortado"
        so_many = sum(want.count for want in waiting)
        yes = self.answer.count or 1 if self.answer is not None and self.answer.does == YES else 0
        if said.rest and yes and self.offered is not None and self._of(self.offered) is family:
            so_many = max(1, so_many - yes)  # "¿Con leche?" "Uno sí. El otro solo."
        count = said.count or so_many
        left = count
        for want in waiting:
            step = min(left, want.count)
            want.count, want.begun = want.count - step, True
            left -= step
        order = next((want for want in self.wants if want.item == said.item and want.more), None)
        if order is None:
            order = _Want(said.item, 0, more=True)
            self.wants.append(order)
        order.count += count
        self.wants = [want for want in self.wants if want.count > 0]
        self.unclear.pop(family.id, None)
        self.again.append(said.item)
        return order

    # -- in place of another, or as well ------------------------------------

    def _place_open(self, item: str, count: int) -> None:
        """Leave an item off the bill until it is said whether it is in place of another."""
        self.unclear[item] = IN_PLACE
        self.so_many[item] = count

    def _settle_place(self, instead: bool) -> None:
        """"¿Un té en lugar del café, o además?" "En su lugar.": in place of the only thing there is, or as well."""
        others = [item for item in self.bill if self.left(item)] if instead else []
        for item, count in self.placing.items():
            family = self._of(item)
            alike = family.only_one_on(self.bill) if family is not None and len(self.placing) == 1 else None
            if len(others) > 1 and alike in others and alike != item:
                others = [alike]  # a black coffee, with a coffee with milk and a croissant there
            if len(others) > 1:
                self._place_open(item, count)  # in place of which of them?
                continue
            self.unclear.pop(item, None)
            self.wants.append(_Want(item, count, more=True))
        if len(others) == 1:
            self.take_off(others[0], None)
        self.placing = {}

    def _placed(self) -> None:
        """"¿Un té en lugar del café, o además?" "Quita el café.": and the tea goes on."""
        for item, count in self.placing.items() if self.makes_way else ():
            if not self.added(item) and (item not in self.named or self.unclear.get(item) == IN_PLACE):
                self.unclear.pop(item, None)
                self.wants.append(_Want(item, self.so_many.get(item, count), more=True))

    # -- figures ------------------------------------------------------------

    def left(self, item: str) -> int:
        """How many of the item the line leaves of those that were on the bill."""
        off = self.gone.get(item, 0)
        return 0 if off is None else max(0, self.bill.get(item, 0) - off)

    def added(self, item: str) -> int:
        """How many the line puts on."""
        more = sum(want.count for want in self.wants if want.item == item and want.more)
        in_all = sum(want.count for want in self.wants if want.item == item and not want.more)
        return more + max(0, in_all - self.left(item))

    def take_off(self, item: str, count: Optional[int]) -> None:
        """Take off ``count`` of the item, or all: first what the line put on itself, then what was on the bill."""
        if count is None:
            self.wants = [want for want in self.wants if want.item != item]
            self.gone[item] = None
            return
        for want in reversed([want for want in self.wants if want.item == item]):
            step = min(count, want.count, self.added(item))
            want.count -= step
            count -= step
        self.wants = [want for want in self.wants if want.count > 0]
        off = self.gone.get(item, 0)
        if count and off is not None:
            self.gone[item] = off + count

    # -- sentences ----------------------------------------------------------

    def hear(self, heard: Sequence[Heard], asks: bool = False) -> None:
        """Do what one sentence says. ``asks``: it is a question."""
        self.says_of_what = any(isinstance(entry, Said) and (entry.place or entry.does == DROP) for entry in heard)
        heard = self._one_each(self._asked_too(self._put_right(heard)))
        here: List[_Entry] = []
        items: List[Said] = []
        several = sum(isinstance(entry, Said) and entry.does == WANT for entry in heard) > 1
        nothing_goes = False
        for at, entry in enumerate(heard):
            if self._only_these(heard[at:], here or self.last):
                return
            if isinstance(entry, Loose):
                nothing_goes = entry.does == BACK and entry.swaps and not self._makes_way(here)
                if not nothing_goes:
                    self._loose(entry, here)
                continue
            shared, entry = entry.item in self.families, self._meant(entry, heard[at + 1:])
            if nothing_goes and entry.does == WANT:
                entry = replace(entry, does=NAME, unclear=IN_PLACE)  # "¿Me lo cambias por un té?", with two things there
            nothing_goes = False
            items.append(entry)
            if entry.item not in self.named:
                self.named.append(entry.item)
            self.refused[entry.item] = entry.unwanted or entry.does in (NO, DROP)
            want = self._said(entry, here, several)
            here.append(_Entry(entry.item, entry.does, want, entry.other, bare=entry.count is None, shared=shared))
        if here:
            self.last, self.asks = here, asks
        alone = [entry for entry in items if entry.only and entry.count is None and entry.item in self.bill]
        if alone and all(entry in alone for entry in items):
            # "¿Un café con leche y una tostada?" "Solo el café con leche."; "al final solo el té".
            others = self.checked if alone[0].item in self.checked else self.bill if alone[0].instead else ()
            self.only = [entry.item for entry in alone]
            for item in list(others):
                if all(entry.item != item for entry in alone):
                    self.take_off(item, None)

    def _only_these(self, heard: Sequence[Heard], before: Sequence[_Entry]) -> bool:
        """"Un té y un zumo. No, solo el té.": of what was listed just ``before``, only what ``heard`` says over is wanted.

        Returns whether that is all that ``heard`` says, and does it if so.
        """
        listed = [entry for entry in before if entry.want in self.wants or entry.item in self.unclear]
        said = [self._meant(entry, heard[at + 1:]) for at, entry in enumerate(heard) if isinstance(entry, Said)]
        if len({entry.item for entry in listed}) < 2 or len(said) != len(heard) or not any(entry.only for entry in said):
            return False
        wanted = {entry.item: entry.want for entry in listed if entry.want in self.wants}
        no = said[0].refuses or said[0].fixes or said[0].instead
        for entry in said:
            want = wanted.get(entry.item)
            if want is None or entry.does not in (WANT, KEEP) or entry.more or entry.theirs or entry.detailed or entry.unclear:
                return False
            if entry.count is not None and (not no or entry.count > want.count or entry.count < want.count and entry.single and len(said) == 1):
                # "Un té y un zumo. Solo un té.": one of each may be what it says. And "dos tés y dos cruasanes, no, un
                # cruasán solo" puts the number of those right.
                return False
        for entry in said:
            want = wanted[entry.item]
            if want is not None and entry.count:
                want.count = entry.count
        named = {entry.item for entry in said}
        self._back([entry for entry in listed if entry.item not in named], one=False)
        self.last = [entry for entry in listed if entry.item in named]
        return True

    def _put_right(self, heard: Sequence[Heard]) -> Sequence[Heard]:
        """"Perdona, me he equivocado. Un cortado.": the first thing it asks for next is said to put that right."""
        first = next((entry for entry in heard if isinstance(entry, Said) and entry.does == WANT), None)
        corrects = self.corrects
        if first is None or not corrects:
            return heard
        self.corrects = ""
        yes = any(isinstance(entry, Loose) and entry.does == YES for entry in heard)
        if first.joined or first.more or first.affirmed or first.theirs or yes:
            return heard  # "No, no. Y un té."
        put = replace(
            first, fixes=True, wrong=first.wrong or corrects == bill_corrected.WRONG, rather=first.rather or corrects == bill_corrected.CHANGED,
            refuses=first.refuses or corrects == bill_corrected.NO,
        )
        return [put if entry is first else entry for entry in heard]

    def _asked_too(self, heard: Sequence[Heard]) -> Sequence[Heard]:
        """"¿Cuánto cuesta el zumo? Y la tarta.": asked about as well, and not ordered."""
        first = next((entry for entry in heard if isinstance(entry, Said)), None)
        if first is None or not (first.listed and first.the and self.asks and all(entry.does == NAME for entry in self.last)):
            return heard
        return [
            replace(entry, does=NAME) if isinstance(entry, Said) and entry.the and entry.does == WANT else entry for entry in heard
        ]

    def _one_each(self, heard: Sequence[Heard]) -> Sequence[Heard]:
        """"Dos cafés." "Con leche y solo.": one of each, where "con leche" alone would be both."""
        opened = {entry.item for entry in heard if isinstance(entry, Said) and entry.does == WANT and entry.item in self.families}
        kinds = [
            entry for entry in heard if isinstance(entry, Said) and entry.does == WANT and entry.item not in self.families
            and any(self._open(family) or family.id in opened for family in [self._of(entry.item)] if family is not None)
        ]
        if len(kinds) < 2 or any(entry.fixes for entry in kinds):
            return heard
        return [
            replace(entry, count=1) if entry in kinds and entry.count is None and not entry.rest else entry
            for entry in heard
        ]

    def _said(self, said: Said, here: Sequence[_Entry], several: bool) -> Optional[_Want]:
        """Do what the sentence says of one item. Returns the order it makes of it."""
        item = said.item
        family = self._of(item)
        if item in self.may_go:
            # "¿Cuál quito?" "El solo."
            if said.does in (WANT, KEEP) and not said.more:
                said = replace(said, does=DROP)
            elif said.does == NO:
                return None  # "el solo no": the other one, or neither
        gives_way = said.place or said.does == DROP or said.does == NO and said.plain
        if self.placing and gives_way and item in self.bill and not said.refuses:
            # "¿Un té en lugar de algo, o además?" "En lugar del café.", "El café no."
            self.makes_way = True
            self.take_off(item, said.count or None)
            return None
        if said.place and self.offered is not None and item != self.offered and item in self.bill:
            # "¿Un té en lugar del café, o además?" "En lugar del café."
            self.take_off(item, said.count or None)
            self.answer, self.dropping = Loose(YES, firm=True), None
            return None
        if said.unclear == HOW_MANY and said.count is None and family is not None and self._open(family):
            said = replace(said, does=WANT, unclear="")  # "Dos cafés." "¿Solos?" "Cortados."
        if said.unclear == IN_PLACE:
            self._place_open(item, said.count or 1)
        elif said.unclear:
            self.unclear[item] = said.unclear
        mine = next((one for one in (self.offered, *self.together) if one == item or family and one in family.members), None)
        another = said.more and not (said.theirs and said.count is None)
        if self.agrees_but and said.does in (WANT, KEEP) and mine is not None and not (another or said.joined or here):
            # "¿Un café con leche y un cruasán?" "Sí, pero el café solo.", "Sí, pero el cruasán caliente."
            if said.only:
                self.picked.append(item)  # "Sí, pero solo el cruasán."
            else:
                self.not_that.add(mine)
                self.answer = Loose(YES, firm=True)
            return self._want(replace(said, does=WANT, more=False, count=said.count or self.amounts.get(mine)), here, several)
        goes_on = here[-1].want is not None and said.joined and self.agrees_with if here else True
        if self.agrees_but and mine is None and (self.offered or self.together) and goes_on and self._goes_with_it(said):
            # "¿Te pongo una magdalena?" "Sí, pero el café sin leche.", "Vale, pero también un té.", "Sí, pero sin café."
            self.answer = Loose(YES, firm=True)
            if said.does in (KEEP, NAME):
                said = replace(said, does=WANT)
        if said.does in (WANT, KEEP) and not (said.part or said.joined):
            self.picked.append(item)
        elif self.together and (said.affirmed and said.part or self.agrees_but and said.does == NO):
            self.answer = Loose(YES, firm=True)  # "¿Un café y un cruasán?" "Sí, con leche.", "Sí, pero el cruasán no."
        if said.does in (NO, DROP):
            self.before_no = (list(self.wants), dict(self.gone), item)
            self.unclear.pop(item, None)
            if said.sort and self._sort_goes(said):
                return None
        if said.does == DROP:
            self.take_off(item, said.count or None)
            if item in self.families:
                # "Quita el café", with two kinds on the bill.
                self.unclear.update({one: WHICH_OFF for one in self.families[item].members if self.left(one)})
        elif said.does == NO:
            adds = self.added(item)
            self.wants = [want for want in self.wants if want.item != item]
            if said.plain and not adds and item in self.bill and item not in self.on_offer:
                self.take_off(item, said.count or None)
        elif said.does == WANT and said.if_none and self._there_is(said, here or self.last):
            return None
        elif said.does == KEEP and said.refuses and item not in self.bill:
            return self._want(said, here, several)  # "¿Un cortado?" "No, pedí un té."
        elif said.does == KEEP:
            self.again.append(item)
            if said.only and said.count and said.count < self.left(item):
                self.take_off(item, self.left(item) - said.count)  # "deja solo un zumo"
        elif said.does == WANT:
            return self._want(said, here, several)
        return None

    def _goes_with_it(self, said: Said) -> bool:
        """Whether "sí, pero…" takes what was offered, and names something that goes with it or that is not to."""
        if said.does == NO:
            return True
        if said.item in self.bill or said.unclear or said.unwanted:
            return False
        return not said.goes_on and (said.also or said.does == KEEP and said.the or self.agrees_with and said.does in (WANT, NAME))

    def _there_is(self, said: Said, before: Sequence[_Entry]) -> bool:
        """"Un zumo, y si no hay, un té": the menu has juice, so there is no tea to order. Returns whether that is so."""
        among = [entry for entry in before if not entry.other and (entry.item != said.item or said.sort)]
        if said.if_none != INSTEAD_OF_IT:
            among = [entry for entry in among if entry.item == said.if_none]
        if any(entry.want is not None and entry.want in self.wants for entry in among):
            return True
        if any(self.left(entry.item) for entry in among):
            return True
        if not among or among[-1].does in (NO, DROP) or among[-1].item == said.item:
            return False
        # "¿Tienen zumo? Si no, un té.": they do, and it is still to be said which.
        self.unclear.update({among[-1].item: WHICH, said.item: WHICH})
        return True

    def _want(self, said: Said, here: Sequence[_Entry], several: bool) -> Optional[_Want]:
        """Order an item: one more, in place of another, or the same one said again."""
        said = self._of_a_sort(said)
        item, count = said.item, said.count or 1
        if said.count is None and item in self.on_offer and (said.affirmed or said.several):
            count = self.amounts.get(item) or 1  # "¿Te pongo dos cruasanes?" "Sí, los cruasanes."
        family = self._of(item)
        if family is not None and item != family.id:
            settled = self._which_one(said, family)
            if settled is not None:
                return settled
            led = here[-1] if here and said.part and here[-1].shared and here[-1].bare else None
            other = led.item if led is not None and led.does not in (NO, DROP) else None
            if other in family.members:
                # "El café lo quiero solo."
                if other == item:
                    self.again.append(item)
                    return None
                if self.left(other) + self.added(other) != 1:
                    self._place_open(item, count)
                    return None
                self.take_off(other, None)
            elif self._may_be_another(said, family):
                self._place_open(item, count)
                return None
        if item in self.placing and not (said.more or said.joined or self.makes_way):
            so_many = said.count or self.placing[item]
            if said.only or said.instead:
                self.placing = {item: so_many}
                self._settle_place(instead=True)  # "Solo el té."
                return next((want for want in self.wants if want.item == item), None)
            if item != self.offered:
                self._place_open(item, so_many)  # "¿En lugar del café, o además?" "Un té."
                return None
        if item == self.dropping and said.affirmed and not said.more:
            self.take_off(item, said.count or self.amounts.get(item))  # "¿Te quito el zumo?" "Sí, el zumo."
            return None
        taken_up = item == self.offered or item in self.together
        if taken_up and self.dropping is not None and not (said.refuses or said.joined or said.more):
            self.take_off(self.dropping, self.amounts.get(self.dropping))  # "¿Un té en lugar del zumo?" "Sí, un té."
        if said.fixes:
            before = [entry for entry in (here or self.last) if entry.want in self.wants]
            if here:
                before = before[-1:]
            same = next((entry.want for entry in before if entry.item == item), None)
            if same is not None:
                same.count, same.sort = count, said.sort  # "un cortado, perdón, dos cortados"
                return same
            if len(before) > 1 and not several:
                self._place_open(item, count)  # "un té y una tostada. No, un cortado.": in place of which?
                return None
            if said.part and said.count is None and before and before[0].want is not None:
                count = before[0].want.count  # "dos cafés solos... no, con leche"
            if len(before) == 1 and before[0].bare and not self.added(before[0].item):
                self.take_off(before[0].item, None)  # "El té... no, mejor un zumo", with the tea on the bill
            self.wants = [want for want in self.wants if all(want is not entry.want for entry in before)]
            alone = not before and not here and not self.last
            if alone and item not in self.bill:
                others = self._in_place(said)
                if others is None:
                    self._place_open(item, count)
                    return None
                if said.part and said.count is None:
                    count = others or 1  # "Dos cafés solos." "No, con leche."
        if self.unclear.pop(item, None) == WHICH:
            self.unclear = {other: why for other, why in self.unclear.items() if why != WHICH}
        if said.also and not (said.more or said.only or said.fixes or here or self.last or self.wants) and count <= self.left(item) and not (
            self.checked or self.on_offer or self.counting is not None or self.dropping is not None or self.asked_which or self.answer
        ):
            self.unclear[item] = HOW_MANY  # "Y también un cruasán.", with one there: that one, or one more?
            return None
        again = next((want for want in self.wants if want.item == item), None)
        if again is not None and not said.joined and not said.more:
            if said.count is not None and not (again.more and count <= again.count):
                again.count, again.more = count, False
            again.sort = again.sort or said.sort
            return again
        if said.several and not self.left(item) and not (item in self.on_offer and self.amounts.get(item)):
            self.unclear[item] = HOW_MANY  # "Quiero los cruasanes."
            return None
        opens = said.refuses or said.sorry
        if opens and self.asks_for == bill_corrected.ALL and said.count is not None and not said.more and count < self.left(item) and not (
            said.only or here or self.last or self.checked or self.on_offer
        ):
            self.unclear[item] = HOW_MANY  # two there, and "¿eso es todo?" "No, un cruasán.": one in all, or one more?
            return None
        fewer = said.wrong or said.rather or opens and self.asks_for in (bill_corrected.NOTHING, bill_corrected.MORE, bill_corrected.KIND)
        settles = said.only or said.fixes and (item in self.checked or fewer and item not in self.on_offer)
        if settles and said.count is not None and not said.more and count < self.left(item):
            # "Solo un café con leche"; "¿Dos cafés con leche?" "No, un café con leche."
            self.take_off(item, self.left(item) - count)
        # "¿Solo o con leche?" "Con leche.": asked for now, whatever is on the bill.
        asked = said.part and not said.fixes and family is not None and family.id in self.asked_which
        want = _Want(item, count, said.more or asked, sort=said.sort)
        self.wants.append(want)
        self.again.append(item)
        return want

    # -- sorts of one item --------------------------------------------------

    def _of_a_sort(self, said: Said) -> Said:
        """"鮭のおにぎりをください。" "梅のおにぎりをください。": one more, where it is known that the first is of another sort."""
        if not said.sort or said.more or said.fixes or said.only:
            return said
        wants = [want for want in self.wants if want.item == said.item]
        if wants:
            other = not said.joined and all(want.sort not in ("", said.sort) for want in wants)
            return replace(said, more=True) if other else said
        known = self.sorts.get(said.item, {}) if self.left(said.item) == self.bill.get(said.item, 0) else {}
        if known and said.sort not in known:
            return replace(said, more=True)
        if len(known) > 1 and (said.count or 0) > known[said.sort]:
            return replace(said, more=True, count=(said.count or 0) - known[said.sort])  # "鮭のおにぎりは三つください"
        return replace(said, count=None) if len(known) > 1 else said

    def _sort_goes(self, said: Said) -> bool:
        """"鮭のおにぎりはいりません": only those, where it is known that there are others. Returns whether it is done."""
        item, sort = said.item, said.sort
        wants = [want for want in self.wants if want.item == item]
        if any(want.sort == sort for want in wants) and any(want.sort not in ("", sort) for want in wants):
            self.wants = [want for want in self.wants if want.item != item or want.sort != sort]
            return True
        known = self.sorts.get(item, {})
        if wants or not known or known.keys() == {sort}:
            return False
        if sort in known:
            count = min(said.count or known[sort], known[sort])
            self.take_off(item, count)
            known[sort] -= count
        return True

    def sorts_now(self) -> Tuple[Tuple[str, Tuple[Tuple[str, int], ...]], ...]:
        """How many of each sort there are when the line is done, of the items of which that is known."""
        out = []
        for item in dict.fromkeys((*self.sorts, *(want.item for want in self.wants))):
            by = dict(self.sorts.get(item, {}))
            for want in self.wants:
                if want.item == item and want.sort:
                    has = by.get(want.sort, 0)
                    by[want.sort] = has + want.count if want.more else max(has, want.count)
            by = {sort: count for sort, count in by.items() if count}
            if by and sum(by.values()) == self.left(item) + self.added(item):
                out.append((item, tuple(by.items())))
        return tuple(out)

    def _may_be_another(self, said: Said, family: Family) -> bool:
        """"El café solo, por favor.", with a café con leche on the bill: one more, or the one there, as it should be?"""
        other = family.only_one_on(self.bill)
        if not said.the or said.part or said.more or said.fixes or other is None or other == said.item:
            return False
        asked = self._on_offer(family) or self.counting is not None or family.id in self.asked_which
        return not asked and self.left(other) > 0 and not self.added(said.item)

    def _on_offer(self, family: Family) -> bool:
        """Whether the character's question is about something of this family. "¿Quieres también una tostada?" is about no coffee."""
        return any(self._of(item) is family for item in self.on_offer)

    def _makes_way(self, here: Sequence[_Entry]) -> bool:
        """Whether it is known what "cámbiamelo por un té" is about. An empty bill has nothing to swap."""
        if here or self.last or self.dropping is not None or len(self.checked) == 1 or not self.bill:
            return True
        if len(self.bill) > 1 or self.checked or self.on_offer or self.counting is not None:
            return False
        self.checked = list(self.bill)
        return True

    def _in_place(self, said: Said) -> Optional[int]:
        """A line that puts something right: whether the item is in place of another, and how many of that one that takes off the bill.

        "Me he equivocado. Un té." is in place of the only thing there is; "no,
        un cortado" of the coffee there is, or of what the character asked
        about. ``None``: it may well be in place of something, and the line
        does not say of what.
        """
        if self.placing:
            return None  # "¿Un té en lugar del café, o además?" "No, mejor un zumo."
        family = self._of(said.item)
        alike = family.only_one_on(self.bill) if family is not None else None
        # The no answers what was asked: "¿Quieres también una tostada?", "¿algo más para comer?"
        elsewhere = self.on_offer or self.asks_for == bill_corrected.ELSE or self.asks_for == bill_corrected.KIND and said.refuses and not said.part
        if elsewhere and not self.checked and self.counting is None and alike not in (None, said.item) and not (
            self._on_offer(family) or said.more or said.joined or said.wrong or self.added(said.item)
        ):
            return None  # "Un café con leche." "No, el café solo.": that one black, or one more?
        if self.counting is not None or self.on_offer and not said.wrong:
            return 0  # "¿Te pongo un cruasán?" "No, un té."
        if self.says_of_what:
            return 0  # "Mejor un té en lugar de la magdalena.": that one goes, and no other
        if not (said.refuses or said.instead or said.rather or said.wrong or said.sorry):
            return 0
        others = self.checked or (list(self.bill) if said.instead or said.wrong else [])
        # "¿Algo más?" "No, solo un zumo." is one thing more, and the last.
        puts_right = said.refuses and not said.only and self.asks_for in (bill_corrected.NOTHING, bill_corrected.MORE)
        opens = puts_right or said.sorry and self.asks_for in (bill_corrected.NOTHING, bill_corrected.MORE, bill_corrected.ALL)
        if not self.checked and alike not in (None, said.item) and (puts_right or said.instead or said.wrong or said.rather):
            others = [alike]  # "No, el café solo.", with a coffee with milk there
        elif len(self.checked) > 1 and said.refuses and not (said.more or said.joined or said.only or said.item in self.checked):
            if alike not in self.checked:
                return None  # "¿Un té y un cruasán?" "No, un zumo.": in place of which?
            others = [alike]  # "¿Un café con leche y un cruasán?" "No, el café solo."
        if len(others) == 1:
            so_many = self.left(others[0])
            self.take_off(others[0], None)  # "¿Un café con leche?" "No, un cortado."
            return so_many
        if (said.rather or said.wrong or opens) and not said.more and self.bill and not self.asked_which:
            return None  # "Un café." "¿Algo más?" "Mejor un té.", "No, un té."
        return 0 if not others or not said.instead else None

    # -- what is said without a name ----------------------------------------

    def _loose(self, said: Loose, here: Sequence[_Entry]) -> None:
        entries = list(here or self.last)
        wanted = next((entry for entry in reversed(entries) if entry.want in self.wants), None)
        count = said.count or 1
        if said.does == YES:
            if said.after_all and self.before_no is not None:
                self.wants, self.gone, item = self.before_no
                self.again.append(item)
                self.before_no = None
            elif said.many and len(self.may_go) == 2:
                for item in self.may_go:
                    self.take_off(item, None)  # "¿Cuál quito, el solo o el café con leche?" "Los dos."
            elif self.placing and (said.swaps or said.also):
                self._settle_place(instead=said.swaps)
            elif said.swaps and self.bill and self.offered not in (None, *self.bill, *self.families) and not self.dropping:
                self.placing = {self.offered: said.count or 1}  # type: ignore[dict-item]
                self._settle_place(instead=True)  # "¿Quieres un té?" "Sí, en su lugar."
            elif not (said.swaps or said.also) or self.offered is not None and self.dropping is not None:
                self.answer = said
            elif said.many and self.dropping is not None and not self.on_offer and self.bill[self.dropping] == 2:
                if not said.refuses:
                    self.take_off(self.dropping, None)  # "¿Te quito uno?" "Los dos."
            elif said.many and (
                self.together or self.between or self.kinds or self.on_offer and self.checked
                or self.offered is not None and self.amounts.get(self.offered) == 2
            ):
                self.answer = said  # "¿Un cruasán o una napolitana?" "Los dos.", and so to "¿te pongo dos cruasanes?"
        elif said.does == DECLINE:
            if self.answer is None or self.answer.does != YES:
                self.answer = said
        elif said.does == CLEAR:
            but = said.but
            if said.rest:
                # "Déjame el té y quítame lo demás."
                but = tuple(entry.item for entry in entries if entry.does not in (NO, DROP))
                if not but:
                    return
            self.wants, self.last = [want for want in self.wants if want.item in but], []
            self.gone = {item: None for item in self.bill if item not in but}
        elif said.does == BACK:
            self._back(entries, said.one)
        elif said.does == WAIT and said.many and entries:
            for entry in entries:
                self.wants = [want for want in self.wants if want is not entry.want]
                self.unclear.pop(entry.item, None)  # "Un té y un zumo, pero mejor no."
        elif said.does == WAIT:
            if wanted is not None:
                self.wants = [want for want in self.wants if want is not wanted.want]
            else:
                self.answer = Loose(DECLINE)
        elif said.does == WHAT:
            if wanted is not None and wanted is entries[-1]:
                self.wants = [want for want in self.wants if want is not wanted.want]
        elif said.does in (SET, TAKE) and not entries and (self._answers_that(said) or self._in_all(said)):
            pass
        elif said.does == SET:
            self._set(count, wanted, entries, said.was)
        elif said.does == TAKE:
            self._take(said, entries)
        elif said.does == MORE:
            item = wanted.item if wanted is not None else self._subject(entries)
            if item is None and not entries and self.counting in self.bill and not self.on_offer:
                item = self.counting  # "¿Cuántos cruasanes quieres?" "Uno más."
            several = self.together or self.between
            if said.bare and (entries or several or self.checked or self.dropping or self.counting or self.asked_which):
                pass  # "¿Un té con leche?" "Lo mismo, sí."
            elif said.also and wanted is None:
                pass  # "¿Con azúcar?" "Sí, y para mi amiga también."
            elif said.bare and self.offered is not None:
                self.answer = Loose(YES) if self.offered in self.bill else self.answer  # "¿Otro cortado?" "Lo mismo."
            elif said.many and (wanted is not None or not entries):
                # "Lo mismo para mi amiga": as many again of all that was just ordered, or of the whole bill.
                same = [(want.item, want.count) for want in self.wants] if wanted is not None else [*self.bill.items()]
                self.wants.extend(_Want(again, said.count or so_many, more=True) for again, so_many in same)
                self.again.extend(again for again, _ in same)
            elif item is not None:
                self.wants.append(_Want(item, count, more=True))
                self.again.append(item)
            elif self.offered is not None and not entries:
                # "Sí, y otro para ella": the one that was offered, and one more.
                yes = self.answer is not None and self.answer.does == YES
                self.answer = Loose(YES, count + (self.answer.count or 1 if yes and self.answer else 0), firm=True)
        elif said.does == LESS:
            if wanted is not None and self.added(wanted.item):
                self.take_off(wanted.item, count)
            else:
                item = self._subject(entries)
                if item is not None and item in self.bill:
                    self.take_off(item, count)

    def _answers_that(self, said: Loose) -> bool:
        """"¿Los quieres calientes?" "Solo uno.": a number that answers a question about something else."""
        asked = self.on_offer or self.asked_which or self.placing or self.may_go
        if said.does == SET and self.asks_for in (bill_corrected.MORE, bill_corrected.KIND):
            return False  # "¿Qué más te pongo?" "Mejor uno."
        return self.aside and said.was is None and not (asked or self.counting or self.dropping)

    def _in_all(self, said: Loose) -> bool:
        """"¿Quieres otro?" "No, solo uno.": how many there are to be, and not how many more. Returns whether it is that."""
        item = self.offered
        if item is None or item not in self.bill or not said.count or said.affirmed:
            return False
        more = self.amounts.get(item, 1)
        limits = said.refuses or said.enough or (said.only or said.does == SET) and more != 0
        if not limits or more > 1:
            return False  # "¿Otros dos?" "No, uno.": one more
        if said.count == self.left(item):
            self.again.append(item)
            self.answer = Loose(DECLINE)
        else:
            self.unclear[item] = HOW_MANY  # two there, and "No, uno.": one more, or one in all?
        return True

    def _subject(self, entries: Sequence[_Entry]) -> Optional[str]:
        """The one item that "otro" or "quita uno" can be about, if there is one."""
        if entries:
            last = entries[-1]
            return last.item if last.does in (KEEP, NAME) and not last.other and last.item in self.bill else None
        if self.dropping is not None:
            return self.dropping
        if self.on_offer or self.counting is not None:
            return None
        if self.checked:
            return self.checked[0] if len(self.checked) == 1 else None
        return next(iter(self.bill)) if len(self.bill) == 1 else None

    def _back(self, entries: Sequence[_Entry], one: bool) -> None:
        """Take back what was said last, or the item the character asked about."""
        if not entries:
            item = self.dropping or (self.checked[0] if len(self.checked) == 1 else None)
            if item is not None and not self.on_offer:
                self.take_off(item, self.amounts.get(item) if item == self.dropping else None)
            return
        for entry in entries[-1:] if one else entries:
            if entry.does in (NO, DROP):
                continue
            adds = self.added(entry.item)
            self.wants = [want for want in self.wants if want is not entry.want]
            if not adds and entry.item in self.bill:
                self.take_off(entry.item, None)
            self.unclear.pop(entry.item, None)
        self.last = []

    def _take(self, said: Loose, entries: Sequence[_Entry]) -> None:
        """"¿Cuánto cuesta el cruasán? Vale, dame uno.": order what the line, or the character's question, is about."""
        if said.count == 0 and (entries or not (self.together or self.between)):
            about = entries[-1].item if entries else self.offered or self.counting
            if about is not None and not self.added(about):
                self.unclear[about] = HOW_MANY  # "¿Te pongo un cruasán?" "Sí, dos o tres."
            return
        if not entries and self.dropping is not None and said.asks:
            if not self.on_offer:
                # "¿Te quito el cruasán?" "No, lo quiero.", "Quiero dos."
                self._to_be(self.dropping, said.count or self.left(self.dropping))
                return
            if said.refuses or said.count is None and not said.affirmed:
                self.answer = Loose(DECLINE)  # "¿Te cambio el cruasán por un té?" "No, lo quiero."
                return
        if not entries:
            before = self.answer
            more = before.count if before is not None and before.does == YES and before.whose and said.whose else None
            # "Uno para mí. Uno para ella."
            self.answer = Loose(YES, (said.count or 1) + more if more else said.count, firm=True, whose=said.whose)
            return
        last = entries[-1]
        if last.want in self.wants and last.want is not None:
            if said.also:
                self.wants.append(_Want(last.item, said.count or 1, more=True))
            elif said.count is not None and not said.whose and not (said.how and said.count < last.want.count):
                last.want.count = said.count  # and "dos tés. Uno con leche." stays two
            return
        about = {entry.item: entry for entry in entries if entry.does in (NAME, KEEP) and entry.want is None}
        if len(about) > 1:
            self.unclear.update({item: WHICH for item in about if item not in self.bill})
        elif about and last.does in (NAME, KEEP):
            if last.other:
                self.unclear[last.item] = NOT_SOLD
                return
            self.unclear.pop(last.item, None)
            last.want = _Want(last.item, said.count or 1)
            self.wants.append(last.want)
            self.again.append(last.item)

    def _set(self, count: int, wanted: Optional[_Entry], entries: Sequence[_Entry], was: Optional[int]) -> None:
        """"No, mejor cuatro": how many there are to be of what the line, or the question, is about."""
        if wanted is not None and wanted.want is not None:
            wanted.want.count = count
            return
        if not entries and (self.on_offer or self.counting is not None):
            self.answer = Loose(YES, count, firm=True)
            return
        item = self._subject(entries)
        if item is None and was is None and entries:
            self._take(Loose(TAKE, count), entries)  # "¿Tienes cruasanes? Solo uno."
            return
        if item is None and was is not None:
            # "Son dos, no tres": the only one there are three of.
            so_many = [there for there in self.bill if self.left(there) == was]
            item = so_many[0] if len(so_many) == 1 else None
        if item is not None:
            self._to_be(item, count)

    def _to_be(self, item: str, count: int) -> None:
        """There are to be ``count`` of an item on the bill."""
        have = self.left(item)
        if count < have:
            self.take_off(item, have - count)
        else:
            self.wants.append(_Want(item, count))
        self.again.append(item)

    # -- the end of the line ------------------------------------------------

    def _answered(self) -> None:
        """Give the character's question the line's yes, or its number."""
        yes = self.answer
        if yes is None or yes.does != YES:
            return
        changes = bool(any(not want.earlier for want in self.wants) or self.gone or self.unclear)
        if not yes.firm and changes:
            return  # "Vale. Un cortado." orders the cortado
        if self.placing and self.placing.keys().isdisjoint((self.offered, *self.together)):
            counted = yes.count if self.counting is None else None
            for item, count in self.placing.items() if not changes else ():
                self._place_open(item, counted or count)  # "¿En lugar del café, o además?" "Sí."
            if self.counting is None:
                return
        if self.dropping is not None and self.dropping not in self.again and self.dropping not in self.gone and not yes.also:
            self.take_off(self.dropping, None if self.placing else yes.count or self.amounts.get(self.dropping))
        if self.offered is not None:
            self._take_up(self.offered, yes.count)
        elif self.together:
            if yes.count is not None and self.counting in self.together:
                self._take_up(self.counting, yes.count)  # "Unos cruasanes." "¿Dos cruasanes y un té?" "Dos."
            elif yes.count is not None:
                # "¿Un té y un cruasán?" "Dos.": of which?
                self.unclear.update({item: HOW_MANY for item in self.together if not changes})
            elif not set(self.picked).intersection(self.together):
                for item in reversed(self.together):
                    self._take_up(item)
        elif self.counting is not None:
            if yes.count and self.counting not in self.named:
                # "Quiero café." "¿Cuántos?" "Dos."
                self.wants = [want for want in self.wants if want.item != self.counting or not want.earlier]
                self.wants.insert(0, _Want(self.counting, yes.count))
            elif not changes:
                self.unclear[self.counting] = HOW_MANY  # "¿Cuántos quieres?" "Sí."
        elif self.dropping is None and not changes:
            if yes.count and len(self.checked) == 1:
                self._to_be(self.checked[0], yes.count)  # "¿Un café con leche?" "Dos, por favor."
                return
            self.again.extend(self.checked)
            self._chosen(both=yes.also and yes.many)
        for item in self.checked if yes.count is None else ():
            if item not in self.named and item not in self.gone and self.amounts.get(item, 0) > self.left(item):
                self._to_be(item, self.amounts[item])  # one on the bill, and "¿Dos cafés con leche?" "Sí."

    def _take_up(self, item: str, count: Optional[int] = None, more: bool = True) -> None:
        """Order what the character offered: as many as the line says, or as its question did."""
        family = self._of(item)
        if item in self.named or item in self.not_that or item in self.families and any(
            want.item in self.families[item].members for want in self.wants
        ):
            return  # "¿Un café?" "Sí, con leche."
        so_many = count or self.placing.get(item) or self.amounts.get(item)
        if family is not None and any(want.earlier or not want.more for want in self._open(family)):
            self._which_one(Said(item, WANT, so_many, part=True), family)  # "Dos cafés." "¿Con leche?" "Sí."
        elif so_many == 0:
            self.unclear[item] = HOW_MANY  # "¿Quieres cruasanes?" "Sí."
        else:
            self.wants.insert(0, _Want(item, so_many or 1, more))

    def _chosen(self, both: bool) -> None:
        """"¿Un cruasán o una napolitana?" "Los dos.": one of each. A plain yes does not say which."""
        waiting = sum(want.count for want in self.wants if want.item in self.families)
        chosen = self.between or (self.kinds if waiting in (0, len(self.kinds)) else ())
        if both and len(chosen) == 2:
            for item in reversed(chosen):
                self._take_up(item, 1 if item in self.kinds else None, more=item not in self.bill)
            return
        for item in self.may_go:
            if self.all_go:
                self.take_off(item, self.amounts.get(item))
            else:
                self.unclear[item] = WHICH_OFF  # "¿Cuál quito?" "Sí."
        if self.may_go:
            return
        self.unclear.update({item: WHICH for item in self.between})
        # "¿Un café con leche o un té?" is between those two, and not between all the coffees there are.
        self.unclear.update({item: WHICH for item in self.kinds or [word for word in self.asked_which if word not in self.between]})

    def result(self) -> BillRead:
        self._placed()
        self._answered()
        placing = tuple(
            (item, self.so_many.get(item, 1)) for item, why in self.unclear.items()
            if why == IN_PLACE and not self.added(item)
        )
        ordered: List[Tuple[str, int]] = []
        cancelled = {item: off for item, off in self.gone.items() if item in self.bill or not self.has_bill}
        for item in dict.fromkeys(want.item for want in self.wants if want.item not in self.families):
            count = self.added(item)
            if count:
                ordered.append((item, count))
        choosing: Optional[Tuple[str, int]] = None
        for family in self.families.values():
            waiting = self._open(family)
            if waiting:
                choosing = choosing or (family.id, sum(want.count for want in waiting))
            why = WHICH if any(want.begun or not want.earlier for want in waiting) else self.unclear.get(family.id, "")
            self.gone.pop(family.id, None)
            self.unclear.pop(family.id, None)
            if why:
                self.unclear.update({item: why for item in family.members})
        cancelled = {item: off for item, off in cancelled.items() if item not in self.families}
        kept = [
            item for item in dict.fromkeys(self.again)
            if self.left(item) and not self.added(item) and item not in cancelled
        ]
        unclear = [(item, why) for item, why in self.unclear.items() if not self.added(item)]
        besides = [item for item in self.bill if self.left(item) and item not in self.only and not self.added(item)] if self.only else []
        return BillRead(
            tuple(ordered), tuple(cancelled.items()), tuple(kept), tuple(self.named), tuple(unclear), choosing, placing,
            self.sorts_now(), tuple(besides) if not ordered else (),
            tuple(item for item, no in self.refused.items() if no and self._none_of(item)),
            tuple(
                item for item in dict.fromkeys(self.again)
                if item not in self.families and not (self.left(item) or self.added(item) or item in self.unclear)
            ),
        )

    def _none_of(self, item: str) -> bool:
        """Whether nothing called ``item`` is on the bill or asked for: with "café", none of the coffees."""
        kinds = self.families[item].members if item in self.families else (item,)
        asked = any(kind in self.named and not self.refused.get(kind) for kind in kinds if kind != item)
        return not asked and not any(kind in self.bill or self.added(kind) for kind in kinds) and not self.added(item)


@functools.lru_cache(maxsize=256)
def _rest_of_name(order: Order, item_id: str) -> Tuple[str, ...]:
    """What an item is told apart by, in its own name: "la de chocolate" is the napolitana that was offered."""
    item = order.item(item_id)
    words = flat(fold(item.label)).split() if item is not None else []
    return tuple(word for word in words[1:] if len(word) > 3) if words[1:2] and words[1] in ("de", "con", "of", "with") else ()


#: "Sí quiero un cruasán": the accent says that it is a yes, which has lost its comma. "Si quiero..." may be an if.
_YES_FIRST = re.compile(
    r"^[\s¡,.…]*(?:(?:pues|bueno|ay|ah|oh|hombre|claro|vale|venga|hola|no|que|y)[\s,]+)*sí(?=\s+(?!que\b|no\b|señor)\w)",
    re.IGNORECASE,
)


#: Of something named: "no me gusta el té", "soy alérgico al queso", "お茶は苦手です".
_DISLIKED = re.compile(
    r"(?<![a-z'])(?:no (?:me|nos) (?:gustan?|apetecen?|van?)|odio|detesto|no soporto|soy (?:alergic|intolerante)[a-z]*|(?:me|nos) (?:da|dan) asco"
    r"|(?<!por que )no (?:bebo|tomo|como|bebemos|tomamos|comemos|puedo (?:beber|tomar|comer)|podemos (?:beber|tomar|comer))"
    r"|no (?:quiero|queremos|quisiera|necesito|(?:me|nos) (?:pongas?|traigas?|des)) ning[a-z]+"
    r"|(?:i|we) (?:don't|do not|can't|cannot) (?:like|eat|drink|stand)|i hate|i'm allergic)(?![a-z'])"
)
#: "はい、でもお茶はいりません。": a yes to all but the tea.
_KANA_YES_BUT = re.compile(r"^[\s「]*(?:はい|ええ|うん)[、,\s]*(?:でも|ただ|けど|だけど|ですが|が)")
#: "おにぎりを一つ、いや、やっぱりやめます。": taken back in the breath it was said in.
_KANA_THEN_NOT = re.compile(
    r"(?:^|、|…|が|けど|けれど)(?:いや|いえ|いいえ|あ|すみません|ごめんなさい|、|…)*(?:やっぱり|やっぱ|やはり)、?(?:もう|今日は|今は)?、?"
    r"(?:いいです|いいや|大丈夫です|結構です|けっこうです|やめ(?:ます|ておきます|とく|ときます|る)|いりません|要りません|いらないです|なしで)"
    r"(?:お願いします|すみません|ごめんなさい|[、。！!…\s])*$"
)
#: The same, and what it goes on with: "...やっぱりやめます、ダイエット中なので。"
_KANA_NOT_AND = re.compile(
    r"(?P<no>(?:やっぱり|やっぱ|やはり)、?(?:もう|今日は|今は)?、?(?:いいです|いいや|大丈夫です|結構です|けっこうです|やめ(?:ます|ておきます|とく|ときます|る)"
    r"|いりません|要りません|いらないです))、(?P<why>.+)$"
)
_KANA_DISLIKED = re.compile(r"好きじゃ|好きでは|嫌い|きらい|苦手|にがて|アレルギー|(?:食べ|飲)(?:られ|め)(?:ま?せん|ない)")


def _taken_back(heard: Sequence[Heard]) -> List[Heard]:
    """``heard`` of a sentence that ends on a no to itself: "quería un zumo, pero mejor no"."""
    items = [entry for entry in heard if isinstance(entry, Said)]
    if items and all(entry.does != WANT and not entry.unclear for entry in items):
        return list(heard)  # "El zumo, mejor no.": read as the no to it that it is
    if any(isinstance(entry, Loose) and entry.does == BACK for entry in heard):
        return list(heard)  # 「やっぱりやめます。」
    return [*(replace(entry, unwanted=True) for entry in items), Loose(WAIT, many=True)]


@functools.lru_cache(maxsize=32)
def _readers(order: Order) -> Tuple[SpacedReader, KanaReader]:
    return SpacedReader(order), KanaReader(order)


def _sentences(order: Order, text: str) -> List[Tuple[str, bool]]:
    """The sentences of a line, folded, and whether each is Japanese.

    Speech-to-text puts a full stop where the player takes a breath. A
    sentence that only turns to the next one ("Tres cortados. Perdón. Dos.")
    opens that one, as it would after a comma.
    """
    out: List[Tuple[str, bool]] = []
    turn = ""
    for sentence in split_sentences(straighten(text)):
        folded = fold(turn + _YES_FIRST.sub(r"\g<0>,", sentence))
        if not folded:
            continue
        japanese = is_japanese(order, folded)
        turns = bill_kana.only_turns(order, folded) if japanese else bill_spaced.only_turns(flat(folded))
        if turns and not is_question(folded):
            turn = folded.rstrip(" .!…。！、,") + ("、" if japanese else ", ")
            continue
        turn = ""
        if japanese:
            found = _KANA_NOT_AND.search(folded)
            first, rest = (folded, "") if found is None else (folded[: found.end("no")] + "。", found.group("why"))
        else:
            first, rest = bill_spaced.second_thought(folded)
        out.append((first, japanese))
        if rest:
            out.append((rest, is_japanese(order, rest)))
    if turn:
        out.append((turn.rstrip("、, "), is_japanese(order, turn)))
    return out


#: How a yes opens, and what makes it none: "Sí, con tarjeta", "sí, pero todavía no". An unaccented "si" may be an if.
_OPENS_YES = re.compile(
    r"^\W*(?:(?:ah|oh|pues|bueno|well|a ver|gracias|thanks|thank you|じゃあ|では|それでは|あ)[\s,、.!]+)*"
    r"(?:(?:claro|vale|venga|ok|okay|de acuerdo|por supuesto|por favor|desde luego|adelante|perfecto|genial|yes|yeah|yep|sure|please"
    r"|of course|go ahead|that'd be great|oui|d'accord|ja|gerne)(?![a-z'])"
    r"|si(?=\W*$|\s*[,.!…]| (?:por favor|porfa|gracias|muchas gracias|claro|vale|perfecto|genial|adelante|ya|eso|es todo|nada mas|quiero"
    r"|quisiera)(?![a-z']))"
    r"|はい|ええ|うん|お願い|おねがい|hai(?![a-z])|onegai)"
)
_ACCENTED_YES = re.compile(r"(?<!\w)s(?:í|i\u0301)(?!\w)", re.IGNORECASE)
_NOT_QUITE = re.compile(
    r"(?<![a-z'])(?:no|not|pero|todavia|aun|antes|primero|luego|despues|espera|espere|un momento|un minuto|un segundo|but|yet|first"
    r"|later|wait|before|a (?:moment|minute|second|sec)|mais|aber)(?![a-z'])"
    r"|けど|でも|まだ|待って|待った|お待ち|その前|あとで|後で|ちょっと|いいえ|いえ"
)


#: A no, with nothing said beside it but a thank-you: "No, gracias.", "Nada más.", "No, that's all."
_ONLY_NO = re.compile(
    r"^(?=.*(?<![a-z'])(?:no|nope|nah|nada|nothing|non|rien|nein|nichts|(?:eso )?es todo|that's (?:all|it|everything)|c'est tout|das ist alles|ie|iie"
    r"|daijou?bu|kekk?ou?)(?![a-z']))"
    r"(?:\W|(?<![a-z'])(?:no|nope|nah|nada(?: mas)?|nothing(?: else| more)?|non|rien(?: d'autre)?|nein|nichts(?: mehr)?|(?:eso )?es todo|ya esta(?: bien)?"
    r"|(?:asi )?esta bien(?: asi)?|(?:asi )?estoy bien|por ahora|de momento|por hoy|(?:muchas |mil )?gracias|por favor|that's (?:all|it|everything|fine)|i'm (?:good|fine|all set)"
    r"|all good|for (?:now|today)|(?:many )?thanks|thank you(?: very much)?|please|c'est tout|(?:non )?merci|das ist alles|danke|bitte|ie|iie|daijou?bu|kekk?ou?|desu"
    r"|mou?|arigatou?(?: gozaimasu)?|um+|uh+|uhm+|erm*|hm+|eh+|ah+|oh+|ehm+|pues|bueno|well)(?![a-z']))+$"
)
_KANA_ONLY_NO = re.compile(
    r"^(?:すみません|すいません|あの|えっと|ええと|あ|はい|いや|いえ|いいえ|ううん|もう|特に|とくに|ほかに?は?|他に?は?|今日は|これで|それで|今は|何も|なにも|[、。！!…\s]){0,24}"
    r"(?:いいえ|いえ|いや|ううん|大丈夫|だいじょうぶ|結構|けっこう|いいです|ないです|ありません|ございません|要りません|いりません|十分|じゅうぶん|以上)"
    r"(?:です|だ|よ|ね|ので|から|ありがとう(?:ございます|ございました)?|どうも|すみません|お願いします|[、。！!…\s])*$"
)


#: Of these, the ones that say there is enough, whichever way it was asked: "大丈夫です。", "Nada más."
_ENOUGH_SAID = re.compile(
    r"(?<![a-z'])(?:nada|nothing|es todo|ya esta|esta bien|estoy bien|all|everything|fine|good|rien|tout|nichts|alles|daijou?bu|kekk?ou?)(?![a-z'])"
    r"|大丈夫|だいじょうぶ|結構|けっこう|いいです|ないです|ありません|ございません|要りません|いりません|十分|じゅうぶん|以上"
)


def is_no(text: str) -> bool:
    """Whether a line says no to what was asked, and nothing more: "No, gracias.", "Nada más.", "いいえ、大丈夫です。"."""
    folded = fold(straighten(text))
    return not is_question(folded) and (_ONLY_NO.match(folded) or _KANA_ONLY_NO.match(folded)) is not None


def says_enough(text: str) -> bool:
    """Whether a line says that there is nothing more to it, whatever was asked.

    "いいえ。" does not: to "ほかにはよろしいですか？" it says that there is more.
    """
    return is_no(text) and _ENOUGH_SAID.search(fold(straighten(text))) is not None


def is_yes(text: str) -> bool:
    """Whether a line says yes to what was asked, whatever it adds: "Sí, por favor.", "Yes, and hurry.", "はい、お願いします。"."""
    folded = fold(_ACCENTED_YES.sub("yes", straighten(text)))
    return _OPENS_YES.match(folded) is not None and _NOT_QUITE.search(folded) is None and not is_question(folded)


def read_bill(
    order: Order, text: str, offered: Optional[str] = None, tab: Optional[Mapping[str, int]] = None,
    checked: Sequence[str] = (), dropping: Optional[str] = None, counting: Optional[str] = None,
    choosing: Optional[Tuple[str, int]] = None, placing: Sequence[Tuple[str, int]] = (),
    together: Sequence[str] = (), between: Sequence[str] = (), amounts: Sequence[Tuple[str, int]] = (),
    how: Sequence[str] = (), aside: bool = False, sorts: Mapping[str, Mapping[str, int]] = {}, asks_for: str = "",
) -> BillRead:
    """What the player's line does to the bill.

    ``tab`` is the bill as it stands. The rest is what the character's last
    line asked (``bill_asked.py``): ``offered`` is the one item it offered, ``checked``
    the items on the bill it asked about as they stand, ``dropping`` the one
    it asked whether to take off, ``counting`` the one it asked how many are
    wanted of, and ``choosing`` a word that several items share ("café") and
    how many were asked for by it, for the line to say which ("con leche").
    ``-1`` of them is one to take off, and ``ANY`` is one of all there are on
    the bill, or of those in ``together`` or ``between``. ``placing`` is what it asked whether
    it is wanted in place of something on the bill, or as well, and how many:
    where that is all it asked, a plain yes says neither. ``together`` is what
    one question offered at once ("¿un té y un cruasán?"), and ``between``
    what there was to choose from ("¿un té o un zumo?"): a yes takes all of
    the one, and does not say which of the other. ``amounts`` is how many of
    an item the question says ("¿dos cruasanes?"), and ``0`` where a yes does
    not say how many ("¿quieres cruasanes?"). ``how`` is how what it offered
    could come ("¿con chocolate o de vainilla?"): an answer that says one of
    them takes it, as a yes does. ``aside`` is whether the last thing it asked
    is something else ("¿los quieres calientes?"): a number answers that.
    ``sorts`` is how many of each sort of an item are on the bill, where they
    were asked for by sort ("鮭のおにぎり"): one of another sort is one more.
    ``asks_for`` is what a no would answer (``bill_corrected.asks_for``): to
    "¿algo más?", "No, un cortado." puts something right.

    An item is ordered where the line says how many ("un cortado", "two
    croissants", "おにぎりを二つ"), asks for it in the usual words or the
    scenario's own ``frames`` ("quisiera la tarta"), or says little else
    ("Vale, el cruasán entonces, por favor."). It is not where the line asks
    about it ("¿tienen tarta?"), tells of another time ("ayer tomé un
    cortado"), or uses words that are not known ("mi madre hace una tarta").

    Words that take an item back do it wherever they are said ("quita el
    zumo", "un té en vez del cortado", "お茶はやめます"). A plain no ("el zumo
    no", "sin el zumo", "お茶はいりません") takes off what is on the bill, but
    not when it answers an offer of that item, and not when it is a no to one
    more ("no quiero otro zumo").

    Naming what is already on the bill does not order it again: the line says
    how many there are to be. One more is asked for as one more ("otro café",
    "おにぎりをもう一つ"), as one for somebody else ("un café para mi amiga"), or
    as what takes another's place ("un café en vez de la napolitana").
    """
    line = _Line(
        order, tab, offered, checked, dropping, counting, choosing, placing, together, between, amounts, aside, sorts, asks_for,
    )
    spaced, kana = _readers(order)
    paused = False
    sentences = _sentences(order, text)
    for at, (sentence, japanese) in enumerate(sentences):
        line.ahead = " ".join(flat(later) for later, kana_too in sentences[at + 1:] if not kana_too)
        if japanese:
            line.agrees_but = _KANA_YES_BUT.search(sentence) is not None
            parts = kana.read(sentence, is_question(sentence))
            if _KANA_DISLIKED.search(sentence) is not None:
                parts = [
                    [replace(entry, unwanted=True) if isinstance(entry, Said) and entry.does == NAME else entry for entry in heard]
                    for heard in parts
                ]
            if _KANA_THEN_NOT.search(sentence) is not None:
                parts = [_taken_back([entry for heard in parts for entry in heard])]
            for heard in parts:
                line.hear(heard)
            names = any(isinstance(entry, Said) for heard in parts for entry in heard)
        else:
            said = bill_spaced.without_sorry(bill_spaced.shared_out(order, flat(sentence)))
            if bill_spaced.takes_back(said, paused) or line.picked and not line.asked_something and bill_spaced.says_why_not(said):
                line.hear([Loose(WAIT)])  # "Un cortado... no, que luego no duermo."
            said = bill_spaced.without_a_yes_between(said)
            line.agrees_but, line.agrees_with = bill_spaced.agrees_but(said), bill_spaced.agrees_with(said)
            heard = spaced.read(said, is_question(sentence), line.so_far())
            if not heard and offered is not None and not is_question(sentence):
                count = bill_spaced.says_how(said, {*how, *_rest_of_name(order, offered)})
                heard = [Loose(YES, count or None, firm=True)] if count is not None else heard
            if _DISLIKED.search(said) is not None:
                heard = [replace(entry, unwanted=True) if isinstance(entry, Said) and entry.does == NAME else entry for entry in heard]
            if bill_spaced.asks_how_to_say(said):
                heard = [replace(entry, does=NAME, unclear="") for entry in heard if isinstance(entry, Said)]
            elif bill_spaced.takes_itself_back(said) or bill_spaced.ends_in_doubt(said) and any(isinstance(entry, Said) for entry in heard):
                heard = _taken_back(heard)
            line.hear(heard, is_question(sentence))
            names = any(isinstance(entry, Said) for entry in heard)
        line.corrects = bill_corrected.says_of_the_order(sentence) or line.corrects if not names else ""
        paused = sentence.endswith(("..", "…"))
    return line.result()


def read_order(
    order: Order, text: str, offered: Optional[str] = None,
    tab: Optional[Mapping[str, int]] = None, checked: Sequence[str] = (), dropping: Optional[str] = None,
) -> List[Tuple[str, int]]:
    """What the player's line puts on the bill: (item id, how many), as said. See ``read_bill``."""
    return list(read_bill(order, text, offered, tab, checked, dropping).ordered)


def read_cancelled(
    order: Order, text: str, offered: Optional[str] = None,
    tab: Optional[Mapping[str, int]] = None, checked: Sequence[str] = (), dropping: Optional[str] = None,
) -> List[Tuple[str, Optional[int]]]:
    """What the player's line takes off the bill: (item id, how many), ``None`` for all of it.

    Without the bill in hand (``tab``) only words that take an item back are
    known to; a plain no takes nothing off.
    """
    return list(read_bill(order, text, offered, tab, checked, dropping).cancelled)


def read_kept(
    order: Order, text: str, offered: Optional[str] = None,
    tab: Optional[Mapping[str, int]] = None, checked: Sequence[str] = (), dropping: Optional[str] = None,
) -> List[str]:
    """The items on the bill that the player's line names again, or says yes to, and asks for no more of."""
    return list(read_bill(order, text, offered, tab, checked, dropping).kept)


_HOW_MUCH = re.compile(
    r"(?<![a-z'])(?:cuanto (?:es|son|eran?|serian?|seran?|fue|fueron|cuestan?|costarian?|valen?|salen?|saldrian?)"
    r"|how much (?:is|are|does|do|for|would)|combien|wie viel)"
    r"(?![a-z'])"
)
#: What makes such a question one about the whole bill.
_IN_ALL = re.compile(
    r"(?<![a-z'])(?:todo|total|la cuenta|debo|debemos|everything|altogether|the bill|(?:i|we) owe)(?![a-z'])"
)
_ANSWERED = re.compile(r"(?<![a-z'])(?:no|nada|gracias|nothing|thanks|thank you)(?![a-z'])")


#: "¿El zumo cuánto es?": the one item the question is about.
_TOPIC = re.compile(r"(?:^|[ ¿])(?:el|la|los|las|the) $")


def without_prices(
    order: Order, text: str, read: BillRead, offered: Optional[str] = None, tab: Optional[Mapping[str, int]] = None,
) -> str:
    """The player's line without the sentences that ask what one item costs.

    "¿Cuánto es el zumo?" asks a price, and not for the bill. So does
    "¿Cuánto es?" after a question of the player's about something that is not
    on the bill (``tab``): "¿Tienen tarta?" After the character's offer of
    something (``offered``) it asks for the bill, unless there is nothing on
    it: a character offers one thing more at the end of nearly every line, and
    a player who has to ask twice has been left waiting.
    """
    taken = {item for item, _ in read.ordered} | {item for item, _ in read.cancelled} | set(read.kept) | set(tab or ())
    about = offered is not None and not taken
    out: List[str] = []
    for sentence in split_sentences(straighten(text)):
        words = flat(fold(sentence))
        if bill_spaced.asks_how_to_say(words):
            continue  # "¿Cómo pido la cuenta?"
        found = _HOW_MUCH.search(words)
        named = with_families(order, words)
        before = [name for name in named if found is None or name.start < found.start()]
        if before:
            about = before[-1].item.id not in taken or (
                found is not None and len(before) == 1 and not words[before[0].end:found.start()].strip(" ,¿")
                and _TOPIC.search(words[: before[0].start]) is not None
            )
        elif _ANSWERED.search(words[: found.start()] if found is not None else words):
            about = False
        # "Un té y un zumo, ¿cuánto cuesta todo?", with neither of them on the bill, is of those two.
        in_all = _IN_ALL.search(words) is not None and not (before and all(name.item.id not in taken for name in named))
        if found is not None and not in_all and (about or len(named) > len(before)):
            continue
        out.append(sentence)
    return " ".join(out)


def item_offered(
    order: Order, text: str, tab: Optional[Mapping[str, int]] = None, about: Sequence[str] = (),
) -> Optional[str]:
    """The one item the character's ``text`` offers in a question, if it offers exactly one.

    "¿Te pongo un cruasán?" offers the croissant, and a plain yes takes it.
    "¿El cruasán o la tarta?" offers two: the player has to say which.
    ``tab`` is the bill as it stands: a question about what is already on it
    offers nothing (``items_checked``), unless it is about one more.
    ``about``: the items the player's line named, which "¿Quieres otro?" or
    "¿Te gustaría probarlo?" then asks about.
    """
    return read_asked(order, text, tab, about).offered


def items_checked(
    order: Order, text: str, tab: Optional[Mapping[str, int]], about: Sequence[str] = (),
) -> List[str]:
    """The items on the bill that the character's ``text`` asks about as they stand.

    The player's answer to such a question says what the order is. It orders
    nothing again: "¿Un café con leche?" "Sí, un café con leche."
    """
    return list(read_asked(order, text, tab, about).checked)


def item_counting(
    order: Order, text: str, tab: Optional[Mapping[str, int]] = None, about: Sequence[str] = (),
) -> Optional[str]:
    """The one item that the character's ``text`` asks how many are wanted of: "¿Cuántos cruasanes?"."""
    return read_asked(order, text, tab, about).counting


def item_dropping(
    order: Order, text: str, tab: Optional[Mapping[str, int]], about: Sequence[str] = (),
) -> Optional[str]:
    """The one item on the bill that the character's ``text`` asks whether to take off: "¿Te quito el zumo?"."""
    return read_asked(order, text, tab, about).dropping
