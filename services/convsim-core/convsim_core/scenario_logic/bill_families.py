# SPDX-License-Identifier: Apache-2.0
"""A word that several items share: "café", on a menu with café solo and café con leche.

"Un café, por favor." names neither. The word is read as an item of its own,
so all that can be said of an item can be said of it ("dos cafés, perdón,
tres"; "no, mejor un té"), until something says which is meant: the rest of
the name, in the line or in the answer to the character's question ("¿Solo o
con leche?" "Con leche."), or the bill, if only one of them is on it ("quite
el café").

The words are the menu's own. One that opens or ends the names of two items,
and is not a name by itself, is such a word: "té" and "café" are no kinds of
"negro", for all that both can be.
"""
from __future__ import annotations

import functools
import re
from dataclasses import dataclass, field
from typing import Callable, Collection, Dict, List, Mapping, Optional, Tuple

from .bill_names import NUMBER, ONE_PERSON, QUANTITIES, Named, items_named, name_pattern
from .model import Order, OrderItem
from .text import fold


@dataclass(frozen=True)
class Family:
    """The items that share a word, and what tells them apart."""

    #: The word as an item. No item on a menu has an id like it.
    item: OrderItem
    #: The word, folded, as the menu has it: "cafe", and "coffee".
    words: Tuple[str, ...]
    #: What tells an item apart, and its whole name: ("con leche", "cafe con leche").
    parts: Tuple[Tuple[str, str], ...]
    #: The ids of the items.
    members: Tuple[str, ...]
    #: Each whole name in ``parts``, and the item it is of.
    named: Tuple[Tuple[str, OrderItem], ...] = ()
    #: The names of its items that do without the word: "cortado".
    apart: Tuple[str, ...] = ()

    @property
    def id(self) -> str:
        return self.item.id

    def only_one_on(self, bill: Mapping[str, int]) -> Optional[str]:
        """The one of its items that is on ``bill``, if there is just one."""
        there = [item for item in self.members if bill.get(item)]
        return there[0] if len(there) == 1 else None


#: The last word of "tarta de queso" is what it is made of, and no name for it.
_MADE_OF = frozenset("de del con sin al a la en of with without au aux du des mit ohne von".split())
#: What a phrase can open with that names nothing.
_NO_NAME = frozenset({
    *QUANTITIES, "otro", "otra", "another", "the", "los", "las", "les", "der", "die", "das", "den",
})


@functools.lru_cache(maxsize=32)
def families(order: Order) -> Tuple[Family, ...]:
    """The words of the menu that name more than one item."""
    names = {item.id: list(dict.fromkeys(fold(phrase) for phrase in item.phrases)) for item in order.items}
    whole = {name for known in names.values() for name in known}
    longer = [
        (item_id, name, name.split()) for item_id, known in names.items() for name in known
        if " " in name and re.fullmatch(r"[a-z' ]+", name)
    ]
    opens: Dict[str, set] = {}
    for item_id, _, words in longer:
        opens.setdefault(words[0], set()).add(item_id)
    shared: Dict[str, Dict[str, List[Tuple[str, str]]]] = {}
    for item_id, name, words in longer:
        ways = [(words[0], words[1:])]
        rest = " ".join(words[:-1])
        if not _MADE_OF.intersection(words) and rest not in whole and len(opens.get(rest, ())) < 2:
            ways.append((words[-1], words[:-1]))  # "black coffee", and not "café negro"
        for word, part in ways:
            if len(word) > 2 and word not in _NO_NAME and word not in whole:
                shared.setdefault(word, {}).setdefault(item_id, []).append((" ".join(part), name))
    groups: List[Tuple[List[str], Dict[str, List[Tuple[str, str]]]]] = []
    for word, found in sorted(shared.items(), key=lambda entry: -len(entry[1])):
        if len(found) < 2:
            continue
        # "Coffee" is said of two of the three that "café" is: the same word.
        same = next((group for group in groups if set(found) <= set(group[1])), None)
        if same is None:
            groups.append(([word], {item_id: list(parts) for item_id, parts in found.items()}))
            continue
        same[0].append(word)
        for item_id, parts in found.items():
            same[1][item_id].extend(parts)
    return tuple(_family(order, words, found, whole) for words, found in groups)


def _family(
    order: Order, words: List[str], found: Mapping[str, List[Tuple[str, str]]], whole: Collection[str],
) -> Family:
    said_of: Dict[str, set] = {}
    for item_id, parts in found.items():
        for part, _ in parts:
            said_of.setdefault(part, set()).add(item_id)
    # A part that is a name itself ("cortado", of "café cortado") needs nothing put back.
    parts: Dict[str, str] = {}
    for known in found.values():
        for part, name in known:
            if len(said_of[part]) == 1 and part not in whole:
                parts.setdefault(part, name)
    label = next(
        (word for item in order.items for phrase in item.phrases for word in phrase.split() if fold(word) == words[0]),
        words[0],
    )
    members = tuple(item.id for item in order.items if item.id in found)
    return Family(
        item=OrderItem(id="*" + words[0], label=label, price=0.0, phrases=tuple(sorted(parts.values()))),
        words=tuple(words),
        parts=tuple(sorted(parts.items(), key=lambda entry: (-len(entry[0]), entry[0]))),
        members=members,
        named=tuple(
            (name, item) for item in order.items for known in [found.get(item.id, ())] for part, name in known
            if parts.get(part) == name
        ),
        apart=tuple(dict.fromkeys(
            name for item in order.items if item.id in found for name in map(fold, item.phrases)
            if not set(words).intersection(name.split()) and re.fullmatch(r"[a-z' ]+", name)
        )),
    )


def with_families(order: Order, text: str) -> List[Named]:
    """The items ``text`` (folded) names, and the words in it that several of them share."""
    named = items_named(order, text)
    shared = families(order)
    if not shared:
        return named
    covered = bytearray(len(text))
    for name in named:
        covered[name.start:name.end] = b"\1" * (name.end - name.start)
    for family in shared:
        for word in family.words:
            named.extend(
                Named(found.start(), found.end(), family.item, found.group(0))
                for found in name_pattern(word).finditer(text) if not any(covered[found.start():found.end()])
            )
    return sorted(named, key=lambda name: name.start)


# ---------------------------------------------------------------------------
# The rest of a name, without the word
# ---------------------------------------------------------------------------

#: Stands before a name that was put back whole: only the rest of it was said.
PUT_BACK = "§"
#: Stands for as many as are left of what was asked for: "y el otro solo".
WHAT_IS_LEFT = "¤"


@dataclass(frozen=True)
class SoFar:
    """What a sentence is read by: the bill, and what was said and asked before it."""

    #: The bill before the line.
    on_bill: Mapping[str, int] = field(default_factory=dict)
    #: The words that several items share and are still open: "un café", and not which.
    opened: Collection[str] = ()
    #: The words one of whose items was just named, or is the one thing on the bill, and how many of it there are.
    near: Mapping[str, int] = field(default_factory=dict)
    #: Nothing has been named or asked about before the sentence.
    afresh: bool = False
    #: An item was named earlier in the line itself.
    follows: bool = False
    #: The character asked whether what is on the bill is right.
    checked: bool = False


#: How one is wanted, between the word and the rest: "un café grande, con leche".
_BETWEEN = (
    r"(?:grandes?|pequen[oa]s?|median[oa]s?|cort[oa]s?|larg[oa]s?|dobles?|calientes?|templad[oa]s?|descafeinad[oa]s?"
    r"|large|small|medium|hot|decaf|strong|bien|muy|pero|but|mejor|eso si|tambien|por favor|porfa|please|[,…])"
)
#: What a part of one word has to stand before: "solo" is also "only".
_SHORT_ENDS = (
    r"(?= (?:[,.;:!?…]|(?:y|e|o|u|and|or|pero|but|mejor|entonces|then|gracias|thanks|por favor|porfa|please|tambien"
    r"|also|sin|largos?|cortos?|dobles?|calientes?|ones?|con (?:hielo|azucar|sacarina)|with (?:ice|sugar))(?![a-z']))"
    r"| $)"
)
_VERBS = (
    r"(?:quiero|queremos|quieres?|quereis|quisiera|querria|prefiero|preferimos|prefieres?|preferiria|tomo|tomare|tomas?"
    r"|(?:pon|ponga|da|de|trae|traiga|sirve|sirva|prepara)(?:me|nos)(?:l[oa]s?)?"
    r"|(?:me|nos|te|le|os) (?:l[oa]s? )?(?:pones?|pongo|ponga|das?|traes?|traigo|sirves?|sirvo|preparas?|preparo)"
    r"|gusta|gustaria|es|era|sea|seria|(?:like|want|prefer|take|drink)s?|have|has)"
)
#: What can stand before the rest of a name, where the word is still open.
_LEADS_IN = re.compile(
    rf"(?:^| (?:[,.;:!?¿¡…—]|y|e|o|u|and|or|si|yes|no|mejor|better|pues|vale|ok|okay|bueno|entonces|then|solo|solamente"
    rf"|just|only|{NUMBER}|{WHAT_IS_LEFT}|el|la|los|las|the|a|an|otr[oa]s?|another|eso|creo que|claro"
    rf"|perfecto|por favor|please|para mi|for me|it|that|tambien|also|igual|{_VERBS})) $"
)
#: "Dos con leche": with nothing else being talked about, that many of what the menu has with milk.
_BY_NUMBER = re.compile(rf" {NUMBER} $")
#: And where one of its items has been named: a second one.
_GOES_ON = re.compile(
    rf" (?:(?:y|e|and|mas|por|for) (?:(?:el|los|the) )?(?:{NUMBER}|otr[oa]s?(?: {NUMBER})?|another)|otr[oa]s?(?: {NUMBER})?"
    r"|another) $"
)
#: Or what puts it right: "perdón, uno con leche".
_PUTS_RIGHT = re.compile(
    r" (?:(?P<fix>(?:perdon|perdona|perdone|digo|mejor|mejor dicho|quiero decir|sorry|i mean|actually|wait|espera|sino)(?: ,)?)"
    rf"|(?:no|not) ,)(?: (?P<n>{NUMBER}))? $"
)
#: "Quiero uno con leche.", with a café solo on the bill: a sentence that starts on another kind.
_OF_ANOTHER_KIND = re.compile(
    rf"(?: (?:[,.…¡]|si|yes|vale|ok|okay|pues|bueno|entonces|tambien|also|por favor|please|perdone|{_VERBS}))* {NUMBER} $"
)
#: "Another one with milk", whatever else is on the bill.
_ANOTHER = re.compile(rf" (?:otr[oa]s?(?: {NUMBER})?|another(?: one)?) $")
#: What says how it was wanted: "lo quería solo", "no era con leche".
_WANTED_IT = (
    r"(?:l[oa]s? (?:quiero|queremos|queria|queriamos|quisiera|prefiero|preferimos|preferiria|pedi|pedimos|he pedido"
    r"|habia pedido)|i (?:want|wanted|ordered|asked for) (?:it|mine))"
)
_WAS = rf"(?:era|es|it was|it's|{_WANTED_IT})"
_HAD_IT = rf"(?:era|eran|it was|{_WANTED_IT})"
#: "Lo quiero con leche", "ponmelo con leche": the pronoun is the word that was left out.
_PRONOUN = re.compile(rf"(?<= )(?:(?P<who>me|nos|te|le|os) )?l[oa]s? (?=(?P<verb>[a-z]+) $)")
_JOINED_PRONOUN = re.compile(r"(?<= )(?P<verb>(?:pon|ponga|da|de|trae|traiga|sirve|sirva|prepara)(?:me|nos))l[oa]s? $")
#: How far back what leads in is looked for, in characters.
_FAR_ENOUGH = 48

# Whose is which: "dos cafés, el mío con leche y el otro solo".
#: One person's, and so one of them.
_FOR_ONE = rf"(?:(?:para|a) (?:{ONE_PERSON}|mi|ella|el)|for (?:{ONE_PERSON}|me|him|her))"
_ONES_OWN = (
    rf"(?:(?:el|la) (?:mi[oa]|tuy[oa]|suy[oa]|primer[oa]|segund[oa]|de (?:{ONE_PERSON}|[a-z]+))|mine|his|hers"
    rf"|{ONE_PERSON}'s|the (?:first|second)(?: one)?)"
)
#: The one that is left, and all that are.
_THE_OTHER = r"(?:(?:el|la) otr[oa]|the other(?: one)?)"
_THE_REST = r"(?:l[oa]s otr[oa]s|l[oa]s demas|el resto|the (?:others|other ones|rest)|amb[oa]s|both(?: of them)?|tod[oa]s|all(?: of them)?)"
_HOW_MANY_OF_THEM = rf"(?:(?P<n>{NUMBER}|otr[oa]s?|another) )?"
#: "El mío lo quiero...", "para mi amiga también...".
_AND_SO = (
    rf"(?P<so>(?:(?:,|tambien|also|too|que|(?P<them>l[oa]s (?={_VERBS}))|(?:me|nos|le|te|l[oa]) (?={_VERBS})|{_VERBS}) )*)"
)
#: How a second one is added to what was ordered: "y para mi amiga...".
_AND = re.compile(r" (?:y|e|and|pero|but)(?: ,)? $")


@dataclass(frozen=True)
class _Patterns:
    """What the rest of a family's names is looked for with."""

    #: The rest of a name.
    part: re.Pattern[str]
    #: The word and the rest, apart: "un café, con leche".
    apart: re.Pattern[str]
    #: A question that is a choice of them: "¿solo o con leche?"
    choice: re.Pattern[str]
    #: One and not the other: "no con leche, solo", "era solo, no con leche".
    not_that: Tuple[re.Pattern[str], ...]
    #: "Lo quería solo."
    wanted: re.Pattern[str]
    #: "El café lo quería solo."
    its_word: re.Pattern[str]
    #: Whose one is, before what it is: "para mi amiga, solo", "el otro lo quiero con leche".
    whose: re.Pattern[str]
    #: And after it: "con leche para mí".
    for_whom: re.Pattern[str]
    #: A name, or the rest of one, that has just been said: what follows may still be about it.
    just_said: re.Pattern[str]


@functools.lru_cache(maxsize=64)
def _patterns(family: Family) -> Optional[_Patterns]:
    if not family.parts:
        return None
    long = "|".join(re.escape(part) for part, _ in family.parts if " " in part) or r"(?!)"
    short = "|".join(re.escape(part) + "(?:e?s)?" for part, _ in family.parts if " " not in part) or r"(?!)"
    part = rf"(?P<part>(?:{long})(?![a-z0-9'])|(?:{short}){_SHORT_ENDS})"
    words = "|".join(family.words)
    any_part = rf"(?:{long}|{short})"
    refused = rf"(?P<not>{any_part})(?![a-z0-9'])"
    apart = "|".join(re.escape(name) + ("" if " " in name else "(?:e?s)?") for name in family.apart) or r"(?!)"
    not_of_a_name = "".join(rf"(?<!{word} )(?<!{word}s )" for word in family.words)
    return _Patterns(
        part=re.compile(rf"(?<= ){part}"),
        apart=re.compile(rf"(?<= )(?P<word>(?:{words})s?) (?:{_BETWEEN} )+{part}"),
        choice=re.compile(rf" (?:{any_part}|[a-z]+)(?: ,(?: (?:{any_part}|[a-z]+))?)* (?:o|u|or) {any_part} \? "),
        not_that=(
            re.compile(rf"(?<= )(?:no|not) (?:{_WAS} )?{refused}(?: (?:[,.]|sino|pero|but|mejor|y|and|{_WAS}))* {part}"),
            re.compile(rf"(?<= )(?:{_WAS} )?{part}(?: (?:[,.]|y|and|pero|but))* (?:no|not) (?:{_WAS} )?{refused}"),
        ),
        wanted=re.compile(rf"(?<= ){_HAD_IT} {part}"),
        its_word=re.compile(rf"(?<= )(?P<word>(?:{words})s?)(?: ,)? {_HAD_IT} {part}"),
        whose=re.compile(
            rf"(?<= )(?:(?P<rest>{_THE_REST})|(?P<other>{_THE_OTHER})|{_FOR_ONE}|{_ONES_OWN}|{ONE_PERSON}|yo|ella)"
            rf" {_AND_SO}{_HOW_MANY_OF_THEM}(?=(?P<what>{part}|(?:{apart})(?![a-z0-9'])))"
        ),
        for_whom=re.compile(
            rf"(?<= ){_HOW_MANY_OF_THEM}{not_of_a_name}(?P<what>{any_part}|(?P<whole>{apart}))(?: ,)?"
            rf" (?:(?P<rest>{_THE_REST})|(?P<other>{_THE_OTHER})|{_FOR_ONE}|{_ONES_OWN})(?![a-z0-9'])"
        ),
        just_said=re.compile(rf" (?:{any_part}|{apart}|(?:{words})s?)(?P<paused> ,)? $"),
    )


def _whole(family: Family, part: str) -> Tuple[str, str]:
    """What tells an item apart, and its whole name, for a ``part`` that may be in the plural."""
    names = dict(family.parts)
    single = next(one for one in (part, part[:-1], part[:-2]) if one in names)
    return single, names[single]


def asks_which(order: Order, text: str) -> List[str]:
    """The families that the question ``text`` (``flat``) offers a choice of, by the rest of their names: "¿Solo o con leche?"."""
    out: List[str] = []
    for family in families(order):
        patterns = _patterns(family)
        if patterns is not None and patterns.choice.search(text):
            out.append(family.id)
    return out


def _whose_is_which(patterns: _Patterns, text: str, start: int, end: int, among: bool, so_far: SoFar) -> str:
    """``text`` from ``start`` to ``end``, with how many in place of whose it is.

    ``among`` those that were asked for ("dos cafés"), "el mío con leche y el
    otro solo" is one with milk, and what is left without. After "un café con
    leche para mí", "para mi amiga uno solo" is another one. "Solo para mí" is
    also "just for me", so there it takes more to be a coffee.
    """
    head, window = text[:start], text[start:end]
    several = len(re.findall(rf" (?:{_FOR_ONE}|{_ONES_OWN})(?![a-z0-9'])", window)) > 1
    only_one = len(patterns.part.findall(window)) < 1

    def another(number: Optional[str]) -> str:
        if number is None or number in ("another", "1") or QUANTITIES.get(number) == 1:
            return "otro "
        return f"{number} " if number.startswith("otr") else f"otros {number} "

    def before(found: re.Match[str]) -> str:
        whose, number, what, so = found.group(0), found.group("n"), found.group("what"), found.group("so")
        led = head + window[:found.start()]
        said = patterns.just_said.search(led)
        if said is not None and (said.group("paused") is None or "," in so):
            return whose  # "un café con leche para mí, solo"
        if among:
            if number:
                return f"{number} "
            left = found.group("rest") or found.group("other")
            return f"{WHAT_IS_LEFT} " if left else "" if found.group("them") else "uno "
        joined = _AND.search(led) is not None
        surely = number is not None or " " in what
        if found.group("rest") or not surely and not joined and "," not in so:
            return whose  # "para mí solo" is just for me
        if whose.startswith("a ") and number is None:
            return whose  # "a mi amiga (le gusta) con leche"
        if head.strip() or so_far.follows:
            return another(number)
        opens = joined and _AND.fullmatch(led) is not None or number is not None and " " in what
        return another(number) if opens and not found.group("other") else whose

    def after(found: re.Match[str]) -> str:
        number, what = found.group("n"), found.group("what")
        joined = _AND.search(head + window[:found.start()]) is not None
        surely = number is not None or " " in what
        if among:
            if not surely and not several and not only_one:
                return found.group(0)  # "con leche, solo para mí"
            how_many = number or (WHAT_IS_LEFT if found.group("rest") or found.group("other") else "uno")
            return f"{how_many} {what}"
        if found.group("whole") or found.group("rest") or found.group("other") or not surely and not (joined and several):
            return found.group(0)
        if head.strip() or so_far.follows or joined or number is not None and " " in what:
            return another(number) + what
        return found.group(0)

    return patterns.for_whom.sub(after, patterns.whose.sub(before, window))


def put_back(order: Order, text: str, so_far: SoFar) -> str:
    """``text`` (``flat``) with every name whole of which it only says the rest.

    "Un café, con leche" is "un café con leche". Where the word is still open
    ("un café" in the line before), or stands earlier in the text, "con leche"
    by itself is one too. Where one of its items has just been named, there or
    in the text, it is only as a second one ("y uno solo") or as what puts it
    right ("no, con leche"). Nothing is put back past the name of something
    else: "un té con leche" is a tea.

    Where nothing has been named or asked about before the text, "dos con
    leche" can only be two of what the menu has with milk, and "no con leche,
    solo" is about the one on the bill.
    """
    opened, near = so_far.opened, so_far.near
    for family in families(order):
        patterns = _patterns(family)
        if patterns is None or patterns.part.search(text) is None:
            continue
        text = patterns.apart.sub(lambda found, of=family: _together(of, found), text)
        text = patterns.its_word.sub(
            lambda found, of=family: f"{found.group('word')} , {PUT_BACK} {_whole(of, found.group('part'))[1]}", text,
        )
        named = with_families(order, text)
        if family.id not in opened and not named and (so_far.afresh or family.id in near):
            right = _put_right(family, patterns, text, so_far.on_bill, family.id in near)
            if right != text:
                text = right
                continue
        bare = [name for name in named if name.item.id == family.id]
        own = [name for name in named if name.item.id in family.members]
        if family.id in opened:
            start, alone = 0, True
        elif bare:
            start, alone = bare[0].end, True
        elif own:
            start, alone = own[0].end, False
        elif family.id in near:
            start, alone = 0, False
        elif so_far.afresh and not named and _numbered(family, patterns.part, text, so_far.on_bill):
            start, alone = 0, True
        else:
            continue
        end = min(
            (name.start for name in named if name.start >= start and name not in bare and name not in own),
            default=len(text),
        )
        window = _whose_is_which(patterns, text, start, end, alone, so_far)
        text, end = text[:start] + window + text[end:], start + len(window)
        if alone:
            fits = _leads_in
        else:
            number = _BY_NUMBER.search(text[:own[-1].start]) if own else None
            just_one = near.get(family.id) == 1 if not own else number is None or _is_one(number.group(0).strip())
            fits = functools.partial(_goes_on, just_one=just_one, here=bool(own) or so_far.follows, checked=so_far.checked)
        text = _put_back(family, patterns.part, text, start, end, fits)
    return text


def _is_one(number: str) -> bool:
    return number == "1" or QUANTITIES.get(number) == 1


def _leads_in(before: str, part: str) -> bool:
    """Whether ``part`` says which one is meant, after the words ``before``."""
    return _LEADS_IN.search(before) is not None


def _goes_on(before: str, part: str, just_one: bool, here: bool, checked: bool) -> bool:
    """Whether ``part``, after the words ``before``, goes on from an item that has been named: one more, or one in its place.

    ``just_one``: of that item there is one. "No, uno solo" is then no "just
    one", but another kind. ``here``: it was named in this line.
    """
    if _GOES_ON.search(before) is not None:
        return True
    surely = " " in part
    found = _PUTS_RIGHT.search(before)
    if found is None:
        return surely and not here and not checked and _OF_ANOTHER_KIND.fullmatch(before) is not None
    if found.group("n") is None or surely or part.endswith("s"):
        return True
    return just_one and _is_one(found.group("n")) and (here or found.group("fix") is not None)


def _numbered(family: Family, pattern: re.Pattern[str], text: str, on_bill: Collection[str]) -> bool:
    """Whether the first rest of a name in ``text`` has a number before it, and is more than a word: "dos con leche".

    "Otro con leche" goes back to one that is ``on_bill``.
    """
    found = pattern.search(text)
    if found is None:
        return False
    before = text[max(0, found.start() - _FAR_ENOUGH):found.start()]
    another = _ANOTHER.search(before) is not None and any(item in on_bill for item in family.members)
    return " " in found.group("part") and (another or _BY_NUMBER.search(before) is not None)


def _put_right(family: Family, patterns: _Patterns, text: str, on_bill: Collection[str], near: bool) -> str:
    """``text`` as "no, café solo" where it says that of the one on the bill in other words: "lo quería solo"."""
    ids = {name: item.id for name, item in family.named}
    for pattern in patterns.not_that:
        found = pattern.search(text)
        if found is None:
            continue
        name = _whole(family, found.group("part"))[1]
        refused = ids[_whole(family, found.group("not"))[1]]
        if refused in on_bill and refused != ids[name]:
            return f"{text[:found.start()]}no , {PUT_BACK} {name}{text[found.end():]}"
    found = patterns.wanted.search(text) if near else None
    if found is None or re.search(r" (?:no|not) $", text[:found.start()]):
        return text  # "no lo quiero solo"
    return f"{text[:found.start()]}no , {PUT_BACK} {_whole(family, found.group('part'))[1]}{text[found.end():]}"


def _together(family: Family, found: re.Match[str]) -> str:
    part, name = _whole(family, found.group("part"))
    # "Dos cafés, con leche" are "cafés con leche".
    return " ".join(found.group("word") if word in family.words else word for word in name.split())


def _put_back(
    family: Family, pattern: re.Pattern[str], text: str, start: int, end: int, fits: Callable[[str, str], bool],
) -> str:
    out: List[str] = []
    at = 0
    for found in pattern.finditer(text, start):
        if found.start() >= end:
            break
        before = text[max(0, found.start() - _FAR_ENOUGH):found.start()]
        if not fits(before, found.group("part")):
            continue
        said = text[at:found.start()]
        said = _JOINED_PRONOUN.sub(r"\g<verb> ", said)
        said = _PRONOUN.sub(lambda pronoun: f"{pronoun.group('who')} " if pronoun.group("who") else "", said)
        out.append(f"{said}{PUT_BACK} {_whole(family, found.group('part'))[1]}")
        at = found.end()
    return "".join([*out, text[at:]])
