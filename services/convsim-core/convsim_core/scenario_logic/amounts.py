# SPDX-License-Identifier: Apache-2.0
"""Read the figures out of a line of conversation, in code.

A negotiation turns on numbers, and a language model is the wrong thing to
trust with them: it will call a lowball offer "higher", accept a figure below
its own floor, or invent a price nobody named. So the engine reads every
figure itself. This module is that reader. It has no model in it and no
randomness: the same text always yields the same amounts.

What it understands, because these are the forms people type and the forms
speech-to-text produces:

  - digits: ``13500``, ``13,500``, ``$13,500``, ``13.5k``, ``15 grand``,
    ``89.99``, ``7%``, ``7 percent``
  - a figure said in two parts, the way a transcript writes speech: ``13
    thousand 9 hundred``, ``14 thousand and 50``, ``15 hundred and 60``,
    ``13 and a half``, ``14 and a quarter``, ``13 500``
  - words: ``thirteen thousand five hundred``, ``sixteen hundred``,
    ``fifteen grand``, ``a grand``, ``thirteen and a half``, ``a grand and a
    half``, ``fourteen point two k``
  - the hundreds left unsaid after a thousand, as people do with a price:
    ``fourteen thousand two`` is 14,200 and ``a thousand five fifty`` 1,550.
    ``Fourteen thousand and two`` is 14,002.
  - the short forms of a price talk, when the scenario says how big its
    figures are (``scale``): ``thirteen five`` and ``thirteen-five`` for
    13,500, ``fourteen even`` for 14,000, ``13.5`` for 13,500 (thousands);
    ``fifteen forty`` for 1,540 (hundreds); and the same in digits, ``13-5``,
    ``13 5``, ``13,5``, ``13k5``, ``14 five hundred``, ``15 40``
  - a figure that is not a price at all: ``62,000 miles``, ``2019``,
    ``six months``, ``four new tires``. Those are returned as ``other`` so a
    caller can leave them out.

Nothing here decides what a figure *means* (an offer, a quote of the other
side's price, a comparable listing). That is ``reading.py``.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, Iterable, List, Optional, Tuple

from . import patterns as re

#: ``kind`` values.
MONEY = "money"
PERCENT = "percent"
BARE = "bare"
OTHER = "other"

#: ``scale`` values: how big the scenario's figures are, which decides what a
#: short spoken form stands for.
SCALE_NONE = "none"
SCALE_HUNDREDS = "hundreds"
SCALE_THOUSANDS = "thousands"


@dataclass(frozen=True)
class Amount:
    """One figure found in a line.

    ``value`` is the number as written, or as its short form means under the
    scenario's ``scale``. ``short`` is True when a short form was read that
    way ("thirteen five", "14 even"); ``small`` is True for a bare number
    under 100 that *could* be a short form ("14", "13.5") and has not been
    scaled: the caller decides from the words around it. ``relative`` marks
    "500 off": a change, not a price. ``direction`` is which way it changes
    the figure: -1 down ("500 off", "knock 500"), +1 up ("500 more", "add
    500"), 0 when the words do not say ("another 500").
    """

    value: float
    start: int
    end: int
    kind: str
    text: str
    short: bool = False
    small: bool = False
    relative: bool = False
    direction: int = 0
    #: The percentage as it was said, when ``value`` is the figure worked out
    #: from it ("7 percent" of a 1,450 rent, over it: 1,552).
    percent: Optional[float] = None
    #: The total as it was said, when ``value`` is what it adds to a figure
    #: agreed before ("6,300 in all", on a 4,800 contract: 1,500).
    total: Optional[float] = None

    def scaled(self, scale: str) -> "Amount":
        """This small bare number read as a short form under ``scale``."""
        if not self.small or self.kind != BARE:
            return self
        if scale == SCALE_THOUSANDS:
            return Amount(
                value=round(self.value * 1000, 2), start=self.start, end=self.end,
                kind=self.kind, text=self.text, short=True, small=False,
                relative=self.relative, direction=self.direction,
            )
        if scale == SCALE_HUNDREDS and self.value < 10 and not float(self.value).is_integer():
            # "One point five", of a figure in the hundreds: 1,500.
            return Amount(
                value=round(self.value * 1000, 2), start=self.start, end=self.end,
                kind=self.kind, text=self.text, short=True, small=False,
                relative=self.relative, direction=self.direction,
            )
        return self


_UNITS: Dict[str, int] = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_TENS: Dict[str, int] = {
    "twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
def counted_in(text: str) -> List[Tuple[Tuple[str, ...], str]]:
    """Each whole number from 10 to 99 in ``text``: how it is written, and what it counts.

    "on an 18-month lease" gives (("18", "eighteen"), "month"): the ways
    a line can say the number, and the word that follows it. Smaller
    numbers are left out: "one" and "two" are too often not numbers at all.
    """
    units = {value: word for word, value in _UNITS.items()}
    tens = {value: word for word, value in _TENS.items() if word != "fourty"}
    out: List[Tuple[Tuple[str, ...], str]] = []
    tokens = re.findall(r"[a-z]+|\d+", text.lower())
    for index, token in enumerate(tokens):
        used = 1
        if token.isdigit():
            value = int(token)
        elif token in _TENS:
            # "twenty-four months": the unit after the ten belongs to it.
            after = tokens[index + 1] if index + 1 < len(tokens) else ""
            more = _UNITS[after] if 0 < _UNITS.get(after, 0) < 10 else 0
            value, used = _TENS[token] + more, 2 if more else 1
        elif token in _UNITS:
            value = _UNITS[token]
        else:
            continue
        if not 10 <= value <= 99:
            continue
        if value in units:
            spelled = [units[value]]
        elif value in tens:
            spelled = [tens[value]]
        else:
            ten, unit = divmod(value, 10)
            spelled = [f"{tens[ten * 10]}-{units[unit]}", f"{tens[ten * 10]} {units[unit]}"]
        counts = tokens[index + used] if index + used < len(tokens) else ""
        entry = ((str(value), *spelled), counts if counts.isalpha() else "")
        if entry not in out:
            out.append(entry)
    return out


_MAGNITUDES: Dict[str, int] = {
    "hundred": 100, "thousand": 1000, "grand": 1000, "k": 1000,
    "million": 1_000_000, "mil": 1_000_000,
}
_ROUND_MARKERS = frozenset({"even", "flat"})
#: No figure in a conversation is this big. Past it a run of digits is noise.
_TOO_BIG = 1e15

# A figure followed by one of these is a quantity of that thing, not a price.
_NON_PRICE_UNITS = (
    r"miles?|mi|km|kms|kilometers?|kilometres?|years?|yrs?|year-old|months?|"
    r"weeks?|days?|hours?|hrs?|minutes?|mins?|seconds?|people|persons?|"
    r"pages?|tires?|tyres?|doors?|owners?|seats?|cylinders?|times?|"
    r"engineers?|customers?|clients?|projects?|items?|units?|blenders?|"
    r"cars?|civics?|listings?|dealers?|rooms?|bedrooms?|nights?|cups?|"
    r"coffees?|points?|steps?|things?|reasons?|questions?|examples?|"
    r"words?|characters?|images?|photos?|pictures?|sections?|revisions?|rounds?|drafts?|articles?|posts?|emails?|"
    r"videos?|icons?|slides?|screens?|templates?|copies|users?|visitors?|views?|downloads?|products?|orders?|"
    r"dings?|dents?|scratches|keys|recalls|accidents|issues|problems|options|speakers|airbags|friends|kids|neighbou?rs|"
    r"subscribers?|followers?|members?|employees?|guests?|tenants?|buildings?|floors?|visits?|clicks?|"
    r"sign-?ups?|leads?|(?:lines?|rows?)(?:\s+of\s+(?:code|copy|text|data))|"
    r"feet|foot|sq\.?\s*ft|sqft|square\s+feet|baths?|bathrooms?|beds?|stars?|out\s+of\s+(?:\d+|five|ten|a\s+hundred)|"
    r"bus|train|flight|street|avenue|o'clock|am|pm|st|nd|rd|th|x"
)
_AFTER_NON_PRICE = re.compile(rf"\s*-?\s*(?:{_NON_PRICE_UNITS})\b", re.IGNORECASE)
# "Another twelve months", "add three pages": a count, though the word before it goes with a change to a price as well.
_AFTER_SURE_COUNT = re.compile(
    r"\s*-?\s*(?:miles?|kilomet(?:er|re)s?|years?|yrs?|months?|weeks?|days?|hours?|hrs?|minutes?|mins?|people|pages?|tires?|tyres?"
    r"|engineers?|customers?|clients?|projects?|rooms?|bedrooms?|nights?|words?|images?|photos?|pictures?|sections?|revisions?|rounds?|drafts?"
    r"|articles?|posts?|emails?|videos?|icons?|slides?|screens?|templates?|users?|visitors?|products?)\b",
    re.IGNORECASE,
)
# "three more pages", "two extra days": still a count, with a word in between.
_AFTER_COUNT = re.compile(
    rf"\s*(?:more|extra|other|additional|fewer|less|full|whole|new|different|separate)\s+"
    rf"(?:{_NON_PRICE_UNITS})\b",
    re.IGNORECASE,
)
_AFTER_PERCENT = re.compile(r"\s*(?:%|percent\b|per\s+cent\b|pct\b)", re.IGNORECASE)
_AFTER_MONEY = re.compile(
    r"\s*(?:(?:dollars?|bucks?|usd|euros?|eur|yen)\b|€|円|えん)", re.IGNORECASE
)
# A figure with one of these around it is a change to the price, not a price:
# "500 off", "knock another 500 off", "come down 500"; "500 more", "add 200".
# "I'll take 14,000" and "drop to 14,000" name a price and are not here.
_THING = r"(?:\s+(?:it|that|this|the\s+\w+|my\s+\w+|me|you))?"
# "14,000, more or less" is no change, and "500 more off" is one down.
_AFTER_DOWN = re.compile(
    r"\s*(?:dollars?\s+|bucks?\s+)?"
    r"(?:(?:more|extra|further)\s+(?:off|down)|off|less(?!\s+or\s+more\b)|lower|cheaper|under|below)\b",
    re.IGNORECASE,
)
_AFTER_UP = re.compile(
    r"\s*(?:dollars?\s+|bucks?\s+)?(?:more(?!\s+or\s+less\b)|higher|extra|on\s+top|above|over)\b", re.IGNORECASE
)
_BEFORE_DOWN = re.compile(
    r"\b(?:"
    r"(?:knock|shave|take|cut)" + _THING + r"\s+(?:off|down)(?:\s+by)?"
    r"|(?:knock|shave|cut)" + _THING + r"(?:\s+by)?"
    r"|(?:come|go|bring" + _THING + r")\s+down(?:\s+by)?"
    r"|drop" + _THING + r"(?:\s+by)?"
    r"|(?:lower|reduce)\s+(?:it|that|this|the\s+\w+|my\s+\w+)(?:\s+by)?"
    r")(?:\s+(?:another|an\s+(?:extra|additional)|a\s+further))?\s*$",
    re.IGNORECASE,
)
_BEFORE_UP = re.compile(
    r"\b(?:"
    r"(?:add|bump|raise)" + _THING + r"(?:\s+up)?(?:\s+by)?"
    r"|(?:come|go|bring" + _THING + r")\s+up(?:\s+by)?"
    r"|increase\s+(?:it|that|this|the\s+\w+|my\s+\w+)(?:\s+by)?"
    r")(?:\s+(?:another|an\s+(?:extra|additional)|a\s+further))?\s*$",
    re.IGNORECASE,
)
_BEFORE_EITHER = re.compile(r"\b(?:another|a\s+further|(?:an\s+)?(?:extra|additional))\s*$", re.IGNORECASE)

#: ``_relative`` results: not a change, a change down, a change up, a change
#: whose direction the words do not give.
_NOT_RELATIVE, _DOWN, _UP, _EITHER = 0, -1, 1, 2


def _relative(before: str, after: str) -> int:
    if _BEFORE_DOWN.search(before) or _AFTER_DOWN.match(after):
        return _DOWN
    if _BEFORE_UP.search(before) or _AFTER_UP.match(after):
        return _UP
    if _BEFORE_EITHER.search(before):
        return _EITHER
    return _NOT_RELATIVE
# A bare four-digit number after one of these is a year.
_BEFORE_YEAR = re.compile(
    r"\b(?:in|since|from|until|till|by|of|during|before|after|year|late|early|mid|a|the|my|this)\s*$",
    re.IGNORECASE,
)

# "3,60": a comma and exactly two digits is a decimal the way most of Europe
# writes one, never a group of thousands.
_DECIMAL_COMMA = re.compile(r"\d+,\d{2}")
_DIGITS = re.compile(
    r"(?P<cur>[$€£¥￥])?\s?"
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+,\d{2}(?!\d)|\d+(?:\.\d+)?)"
    r"(?P<mag>\s?(?:k|grand|thousand|hundred|million|mil)\b)?",
    re.IGNORECASE,
)
# "13 and a half", "14 and a quarter", "13 and three quarters", "13 1/2" and
# "13½", with the unit they are parts of when it is said: "13 and a half thousand".
_AND_A_PART = re.compile(
    r"(?:\s+and\s+(?:an?\s+)?(?P<part>half|quarter|three\s+quarters?)\b|\s?(?P<sign>[½¼¾])|\s+(?P<written>1/2|1/4|3/4)(?![\w/]|[.,]\d))"
    r"(?![\s-]*(?:an?\s+)?(?:hours?|days?|weeks?|months?|years?|miles?)\b)"
    r"(?P<mag>\s+(?:k|grand|thousand|hundred|million|mil)\b)?",
    re.IGNORECASE,
)
_PARTS = {"half": 0.5, "½": 0.5, "1/2": 0.5, "quarter": 0.25, "¼": 0.25, "1/4": 0.25}
# "14 point 2 k", "14 point 2": a decimal said out loud and written down that way.
_POINT = re.compile(
    r"(?<![\w.,$])(?P<cur>[$€£¥￥]\s?)?(?P<whole>\d{1,3})\s+point\s+(?P<part>\d{1,2})"
    r"(?P<mag>\s?(?:k|grand|thousand|hundred|million|mil)\b)?(?![\w,]*\d)",
    re.IGNORECASE,
)
# "13k5": thirteen thousand five hundred.
_K_SHORT = re.compile(r"(?<![\w.,$])(?P<cur>[$€£¥￥]\s?)?(?P<thousands>\d{1,3})\s?k\s?(?P<hundreds>\d)(?![\w.,]*\d)", re.IGNORECASE)
_WORD = re.compile(r"[A-Za-z]+")
_NUMBER_WORDS = (
    frozenset(_UNITS) | frozenset(_TENS) | frozenset(_MAGNITUDES) | _ROUND_MARKERS
    | frozenset({"and", "a", "an", "half", "quarter", "quarters", "point"})
)


# "Unit 1520", "flight 1450", "my credit score is 720": a name with a number in it.
_NAMED_BEFORE = re.compile(
    r"(?:\b(?:unit|apartment|apt\.?|suite|room|spot|stall|route|highway|interstate|exit|gate|flight|bus|form|channel|zip(?:\s+code)?"
    r"|(?:score|id|zip\s+code)\s+(?:is|was|of))|#)\s*$",
    re.IGNORECASE,
)
# "Page 12", "floor 14", "size 12". Not "the pricing page 500".
_PLACED_BEFORE = re.compile(
    r"\b(?:page|version|model|(?<!bottom )line|chapter|floor|(?<!a )lot|row|aisle|clause|paragraph|section|article|item|size)\s*$",
    re.IGNORECASE,
)
# "1520 Main Street", "at 1520 Main": where somebody lives. "1500 square foot place": how big it is.
_ADDRESS_AFTER = re.compile(
    r"\s+(?:(?:(?!(?:on|in|at|for|the|a|an|and|or|to|of|down|up|per|is|was|by|with|from)\b)[a-z]+\s+){0,2}"
    r"(?:street|avenue|ave|road|boulevard|blvd|lane|parkway)\b|(?-i:(?:Main|Broadway)\b))"
    r"|\s*-?\s*(?:square\s+(?:foot|feet|meters?|metres?)|sq\b|watts?|cc|gallons?|inch(?:es)?|horsepower|hp|mpg)\b",
    re.IGNORECASE,
)
_PER_AFTER = re.compile(r"\s*(?:/|(?:a|an|per|each|every)\s+)(?:month|mo|week|day|hour|year)\b|\s+monthly\b", re.IGNORECASE)


def _classify(text: str, start: int, end: int, has_currency: bool, value: float) -> Tuple[str, int]:
    """The kind of the figure at ``text[start:end]``, and how it is relative (``_relative``)."""
    after = text[end:end + 24]
    before = text[max(0, start - 28):start]
    if not has_currency and _AFTER_COUNT.match(after):
        return OTHER, _NOT_RELATIVE
    if not has_currency and (
        _ADDRESS_AFTER.match(text[end:end + 48])
        or (value < 100 and _PLACED_BEFORE.search(before))
        # "The same unit 1,450 a month" names a price; "unit 1450" does not.
        or ("," not in text[start:end] and _NAMED_BEFORE.search(before) and not _PER_AFTER.match(after))
    ):
        return OTHER, _NOT_RELATIVE
    percent = _AFTER_PERCENT.match(after)
    if percent is not None:
        # "10% off", "ten percent more": the change words follow the unit.
        return PERCENT, _relative(before, after[percent.end():])
    relative = _relative(before, after)
    if has_currency or _AFTER_MONEY.match(after):
        return MONEY, relative
    if _AFTER_NON_PRICE.match(after) and (not relative or _AFTER_SURE_COUNT.match(after)):
        return OTHER, _NOT_RELATIVE
    if (
        1900 <= value <= 2099
        and float(value).is_integer()
        and _BEFORE_YEAR.search(before)
        and not relative
    ):
        return OTHER, _NOT_RELATIVE
    return BARE, relative


def _digit_amounts(text: str) -> List[Amount]:
    out: List[Amount] = []
    read_to = 0
    for match in _DIGITS.finditer(text):
        if match.start("num") < read_to:
            continue  # the "1/2" of "13 1/2"
        raw = match.group("num")
        # A digit run inside a word or an identifier ("mp3", "v2") is not a figure.
        start = match.start("cur") if match.group("cur") else match.start("num")
        # Scripts written without spaces put a figure straight after a word.
        if start > 0 and (
            (text[start - 1].isalpha() and ord(text[start - 1]) < 0x2E80) or text[start - 1] == "_"
        ):
            continue
        end = match.end()
        decimal_comma = _DECIMAL_COMMA.fullmatch(raw) is not None
        try:
            value = float(raw.replace(",", ".") if decimal_comma else raw.replace(",", ""))
        except ValueError:
            continue
        if not value < _TOO_BIG:
            # Three hundred nines in a row are no price, and no number a
            # float can hold: arithmetic on it would raise.
            continue
        magnitude = (match.group("mag") or "").strip().lower()
        part = None if "." in raw or decimal_comma else _AND_A_PART.match(text, end)
        if part is not None and magnitude and part.group("mag"):
            part = None
        if part is not None:
            # "13 and a half", "14 and a quarter (thousand)", "1 grand and a half".
            value += _PARTS.get((part.group("part") or part.group("sign") or part.group("written")).lower(), 0.75)
            end = read_to = part.end()
            magnitude = magnitude or (part.group("mag") or "").strip().lower()
        if magnitude:
            value *= _MAGNITUDES[magnitude]
        elif end < len(text) and text[end].isalpha():
            # "13th", "5x": the unit check below sees the letters.
            pass
        # A figure with two decimals after a comma is written as a price.
        has_currency = bool(match.group("cur")) or decimal_comma
        kind, relative = _classify(text, start, end, has_currency or magnitude in ("grand",), value)
        # A bare number under 100 with at most one decimal ("14", "13.5") may
        # be a short form; the caller decides from the words around it.
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        small = (
            not magnitude and kind == BARE and 0 < value < 100
            and "," not in raw and decimals <= 1
        )
        out.append(Amount(
            value=round(value, 2), start=start, end=end, kind=kind,
            text=text[start:end], small=bool(small), relative=bool(relative),
            direction=relative if relative in (_DOWN, _UP) else 0,
        ))
    return out


@dataclass
class _Tok:
    word: str
    start: int
    end: int


def _word_runs(text: str) -> List[List[_Tok]]:
    """Runs of consecutive number words, joined only by spaces or hyphens."""
    runs: List[List[_Tok]] = []
    current: List[_Tok] = []
    last_end = -1
    for match in _WORD.finditer(text):
        word = match.group(0).lower()
        gap = text[last_end:match.start()] if last_end >= 0 else ""
        joined = last_end >= 0 and current and re.fullmatch(r"[\s\-‐-―]*", gap) is not None
        if word in _NUMBER_WORDS:
            if current and not joined:
                runs.append(current)
                current = []
            current.append(_Tok(word, match.start(), match.end()))
        else:
            if current:
                runs.append(current)
                current = []
        last_end = match.end()
    if current:
        runs.append(current)
    return runs


def _trim_run(run: List[_Tok]) -> List[_Tok]:
    """Drop the filler a run cannot start or end with ("and", "a", "point")."""
    fillers = {"and", "a", "an", "point"}
    while run and run[0].word in fillers | _ROUND_MARKERS | {"half", "quarter", "quarters"} and not (
        run[0].word in ("a", "an") and len(run) > 1 and run[1].word in _MAGNITUDES
    ):
        run = run[1:]
    while run and run[-1].word in fillers:
        run = run[:-1]
    return run


def _run_amounts(run: List[_Tok], text: str, scale: str) -> List[Amount]:
    """The figures one run of number words spells.

    Small numbers that English cannot add ("thirteen five", "fifteen forty")
    are the short forms of a price talk: joined under ``scale`` when the
    scenario has one, kept apart otherwise.
    """
    run = _trim_run(run)
    if not run or not any(t.word in _UNITS or t.word in _TENS or t.word in _MAGNITUDES for t in run):
        return []

    # Pieces: each a number under 100 or one with magnitudes applied.
    pieces: List[Tuple[float, int, int, bool]] = []  # value, start, end, used_magnitude
    total = 0.0
    current = 0.0
    piece_start: Optional[int] = None
    piece_end = 0
    used_magnitude = False
    last_small: Optional[str] = None  # "unit" | "teen" | "tens"
    has_value = False
    round_marker = False
    part_pending = 0.0
    decimal_digits: Optional[List[int]] = None
    last_magnitude = 0
    # The word before was "thousand" or "grand": a digit now is so many hundred.
    after_thousand = False

    def close() -> None:
        nonlocal total, current, piece_start, used_magnitude, last_small, has_value, decimal_digits
        if has_value and piece_start is not None:
            value = total + current
            if decimal_digits:
                value += float("0." + "".join(str(d) for d in decimal_digits))
            pieces.append((value, piece_start, piece_end, used_magnitude))
        total = 0.0
        current = 0.0
        piece_start = None
        used_magnitude = False
        last_small = None
        has_value = False
        decimal_digits = None

    index = 0
    while index < len(run):
        tok = run[index]
        word = tok.word
        hundreds_next, after_thousand = after_thousand, False
        if word in _ROUND_MARKERS:
            round_marker = True
            piece_end = tok.end
            index += 1
            continue
        if word == "point":
            # "thirteen point five": the digits after it are decimals.
            if has_value and index + 1 < len(run) and run[index + 1].word in _UNITS:
                decimal_digits = []
                index += 1
                while index < len(run) and run[index].word in _UNITS and _UNITS[run[index].word] < 10:
                    decimal_digits.append(_UNITS[run[index].word])
                    piece_end = run[index].end
                    index += 1
                continue
            index += 1
            continue
        if word in ("half", "quarter", "quarters"):
            # "thirteen and a half", "fourteen and a quarter": that part of
            # whatever unit follows, or of one. "A grand and a half": of the
            # unit just said.
            if has_value and word != "quarters":
                part = 0.5 if word == "half" else 0.25
                if used_magnitude and last_small is None and last_magnitude:
                    if last_magnitude == 100:
                        current += part * 100
                    else:
                        total += part * last_magnitude
                else:
                    part_pending = part
                piece_end = tok.end
            index += 1
            continue
        if word in _UNITS and _UNITS[word] in (1, 2, 3) and has_value and (
            index + 1 < len(run) and run[index + 1].word == "quarters"
        ):
            # "thirteen and three quarters", "a grand and three quarters".
            if used_magnitude and last_small is None and last_magnitude:
                total += 0.25 * _UNITS[word] * last_magnitude
            else:
                part_pending = 0.25 * _UNITS[word]
            piece_end = run[index + 1].end
            index += 2
            continue
        if word in ("and", "a", "an"):
            if word in ("a", "an") and index + 1 < len(run) and run[index + 1].word in _MAGNITUDES and has_value and current > 0:
                # "a hundred and ten and | a hundred and twenty thousand", "five hundred and | a grand"
                close()
            if word in ("a", "an") and index + 1 < len(run) and run[index + 1].word in _MAGNITUDES and not has_value:
                # "a hundred", "a grand"
                if piece_start is None:
                    piece_start = tok.start
                current = 1.0
                has_value = True
                last_small = None
            index += 1
            continue
        if word in _MAGNITUDES:
            magnitude = _MAGNITUDES[word]
            if not has_value:
                index += 1
                continue
            if part_pending:
                current += part_pending
                part_pending = 0.0
            if decimal_digits:
                # "fourteen point two k".
                current += float("0." + "".join(str(d) for d in decimal_digits))
                decimal_digits = None
            if magnitude == 100:
                current = (current or 1.0) * 100
            else:
                total += (current or 1.0) * magnitude
                current = 0.0
            used_magnitude = True
            last_small = None
            last_magnitude = magnitude
            after_thousand = magnitude == 1000
            piece_end = tok.end
            index += 1
            continue
        # A small number word.
        if word in _TENS:
            value, cls = float(_TENS[word]), "tens"
        else:
            value = float(_UNITS[word])
            cls = "teen" if value >= 10 else "unit"
        if (
            hundreds_next and cls == "unit" and value >= 1
            and not (index + 1 < len(run) and run[index + 1].word in _MAGNITUDES)
            and not (total == 2000 and _BEFORE_YEAR.search(text[max(0, (piece_start or 0) - 28):piece_start or 0]))
        ):
            if _COUNTED_AFTER.match(text, tok.end) or (value == 1 and _NO_FIGURE.match(text, tok.end)):
                # "fourteen thousand, two tires" with the comma lost.
                close()
                hundreds_next = False
            else:
                # "fourteen thousand two": the hundreds, unsaid.
                current += value * 100
                last_small = "hundreds"
                piece_end = tok.end
                index += 1
                continue
        if has_value and used_magnitude and last_small is None and total + current >= 1000:
            # "thirteen thousand and four new tires", "fifteen hundred eighteen months".
            last = index
            if cls == "tens" and index + 1 < len(run) and 0 < _UNITS.get(run[index + 1].word, 0) < 10:
                last += 1
            if last == len(run) - 1 and _COUNTED_AFTER.match(text, run[last].end):
                close()
        addable = last_small is None or (last_small == "tens" and cls == "unit") or (
            last_small == "hundreds" and cls in ("tens", "teen")
        )
        if has_value and not addable:
            close()
        if piece_start is None:
            piece_start = tok.start
        current += value
        has_value = True
        last_small = cls
        piece_end = tok.end
        index += 1
    if part_pending and has_value:
        current += part_pending
    close()
    if not pieces:
        return []

    says_money = any(t.word == "grand" for t in run)

    def make(value: float, start: int, end: int, short: bool, small: bool) -> Amount:
        kind, relative = _classify(text, start, end, says_money, value)
        return Amount(
            value=round(value, 2), start=start, end=end, kind=kind,
            text=text[start:end], short=short, small=small and kind == BARE,
            relative=bool(relative), direction=relative if relative in (_DOWN, _UP) else 0,
        )

    out: List[Amount] = []
    if (
        not pieces[0][3] and 1 <= pieces[0][0] <= 9 and float(pieces[0][0]).is_integer()
        and _THOUSANDS_BEFORE.search(text[max(0, pieces[0][1] - 14):pieces[0][1]])
        and not _COUNTED_AFTER.match(text, pieces[0][2])
        and not (pieces[0][0] == 1 and _NO_FIGURE.match(text, pieces[0][2]))
    ):
        # "13 thousand five", "13 thousand five fifty": the hundreds again,
        # after a thousand written in figures. ``_join`` adds the two.
        if len(pieces) == 1:
            return [make(pieces[0][0] * 100, pieces[0][1], pieces[0][2], False, False)]
        if len(pieces) == 2 and not pieces[1][3] and 10 <= pieces[1][0] < 100:
            return [make(pieces[0][0] * 100 + pieces[1][0], pieces[0][1], pieces[1][2], False, False)]
    plain = [p for p in pieces if not p[3]]
    if len(plain) == len(pieces) and len(pieces) >= 2:
        values = [p[0] for p in pieces]
        start, end = pieces[0][1], max(p[2] for p in pieces)
        if scale == SCALE_THOUSANDS and 10 <= values[0] < 100 and 1 <= values[1] <= 9:
            joined = values[0] * 1000 + values[1] * 100
            used = 2
            if len(values) >= 3 and 10 <= values[2] < 100:
                joined += values[2]
                used = 3
            end = max(p[2] for p in pieces[:used])
            out.append(make(joined, start, end, True, False))
            for value, s, e, _ in pieces[used:]:
                out.append(make(value, s, e, False, value < 100))
            return out
        if scale == SCALE_HUNDREDS and 10 <= values[0] < 100 and 10 <= values[1] < 100:
            end = max(p[2] for p in pieces[:2])
            out.append(make(values[0] * 100 + values[1], start, end, True, False))
            for value, s, e, _ in pieces[2:]:
                out.append(make(value, s, e, False, value < 100))
            return out
    if (
        scale == SCALE_THOUSANDS and len(pieces) == 2 and not pieces[0][3] and pieces[1][3]
        and 10 <= pieces[0][0] < 100 and float(pieces[0][0]).is_integer()
        and 100 <= pieces[1][0] <= 900 and pieces[1][0] % 100 == 0
    ):
        # "fourteen five hundred": the thousands, then the hundreds in full.
        return [make(pieces[0][0] * 1000 + pieces[1][0], pieces[0][1], pieces[1][2], True, False)]
    for position, (value, start, end, magnitude) in enumerate(pieces):
        is_last = position == len(pieces) - 1
        if (
            round_marker and is_last and not magnitude and scale == SCALE_THOUSANDS
            and 1 <= value < 100
        ):
            # "fourteen even": the round thousand.
            out.append(make(value * 1000, start, piece_end if piece_end > end else end, True, False))
            continue
        out.append(make(value, start, end, False, not magnitude and 0 < value < 100))
    return out


#: Things there are a few of, never thousands: said after a price they make the
#: last number a count of its own ("fourteen thousand two tires", "fifteen
#: hundred eighteen months"). Not miles, words or people.
_COUNTED_AFTER = re.compile(
    r"\s*-?\s*(?:(?:more|extra|other|additional|full|whole|new|different|separate)\s+)?(?:"
    r"tires?|tyres?|years?|yrs?|months?|weeks?|days?|nights?|hours?|hrs?|pages?|doors?|owners?|seats?|cylinders?|times?|"
    r"projects?|items?|cars?|rooms?|bedrooms?|bathrooms?|baths?|beds?|points?|steps?|things?|reasons?|questions?|examples?|"
    r"sections?|revisions?|rounds?|drafts?|templates?|payments?|keys?|mats?"
    r")\b",
    re.IGNORECASE,
)
#: "Fourteen thousand one last time", "one more thing": a "one" that is no number.
_NO_FIGURE = re.compile(
    r"\s+(?:last|more|final|of|way|time|thing|day|or|off|that|who|single|other|to|at|by|guy|person)\b", re.IGNORECASE
)
#: "14 thousand 2": the hundreds unsaid, which a "fifty" may still follow.
_ENDS_IN_A_DIGIT = re.compile(r"(?:k|grand|thousand)\s+[1-9]$", re.IGNORECASE)
#: Right before a run of number words: "13 thousand" in figures.
_THOUSANDS_BEFORE = re.compile(r"\d\s?(?:k|grand|thousand)\s+$", re.IGNORECASE)

_KANJI_DIGITS = {"〇": 0, "零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_KANJI_UNITS = {"十": 10, "百": 100, "千": 1000}
# A number written in kanji is read only where 円 follows it: 一つ and 二人
# are counts, not prices.
_KANJI_PRICE = re.compile(r"([〇零一二三四五六七八九十百千万]+)\s*円")


def _kanji_number(text: str) -> int:
    """"四百六十" as 460, "千二百" as 1200, "一万" as 10000; "四六〇" digit by digit."""
    total = section = 0
    digit: Optional[int] = None
    for ch in text:
        if ch in _KANJI_DIGITS:
            digit = _KANJI_DIGITS[ch] if digit is None else digit * 10 + _KANJI_DIGITS[ch]
        elif ch in _KANJI_UNITS:
            section += (1 if digit is None else digit) * _KANJI_UNITS[ch]
            digit = None
        else:  # 万
            section += digit or 0
            total += (section or 1) * 10000
            section, digit = 0, None
    return total + section + (digit or 0)


def _kanji_amounts(text: str) -> List[Amount]:
    """Prices written in kanji numerals ("四百六十円")."""
    return [
        Amount(
            value=float(_kanji_number(match.group(1))), start=match.start(1), end=match.end(1),
            kind=MONEY, text=match.group(1),
        )
        for match in _KANJI_PRICE.finditer(text)
        # Digits written one by one can run to any length; a price cannot.
        if _kanji_number(match.group(1)) < _TOO_BIG
    ]


_ES_NUMBERS = {
    word: value for value, word in enumerate((
        "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis diecisiete dieciocho"
        " diecinueve veinte veintiuno veintidos veintitres veinticuatro veinticinco veintiseis veintisiete veintiocho veintinueve"
    ).split())
}
_ES_NUMBERS.update({"un": 1, "una": 1, "veintiun": 21, "cien": 100})
_ES_TENS = {"treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90}
_ES_ACCENTS = str.maketrans("áéíóú", "aeiou")


def _any_of(words: Iterable[str]) -> str:
    """A pattern of ``words``, longest first, with or without their accents."""
    either = "|".join(sorted(words, key=len, reverse=True))
    return re.sub("[aeiou]", lambda vowel: f"[{vowel.group(0)}{'áéíóú'['aeiou'.index(vowel.group(0))]}]", either)


_ES_NUMBER = rf"(?:(?:{_any_of(_ES_TENS)})(?:\s+y\s+(?:{_any_of(list(_ES_NUMBERS)[1:10])}|una?))?|{_any_of(_ES_NUMBERS)})"
#: "Cinco euros", "tres euros con sesenta", "un euro ochenta", "3 euros y 60 céntimos", "dos euros y medio".
_ES_EUROS = re.compile(
    rf"(?<![\w.,])(?P<euros>\d{{1,4}}|{_ES_NUMBER})\s+euros?(?!\w)(?:"
    rf"\s+(?:con|y)\s+(?P<cents>\d{{1,2}}|{_ES_NUMBER})\s+c[eé]ntimos?(?!\w)|\s+y\s+(?P<half>medio)(?!\w)"
    rf"|\s+(?:con\s+)?(?P<more>\d{{2}}|{_ES_NUMBER})(?!\s*[\w€]))?",
    re.IGNORECASE,
)


_ES_UNITS = _any_of(["un", "una", *list(_ES_NUMBERS)[1:10]])
#: The cents of a price: "diez", "veinticinco", "cuarenta y cinco".
_ES_CENTS = (
    rf"(?:(?:{_any_of(_ES_TENS)})(?:\s+y\s+(?:{_ES_UNITS}))?"
    rf"|{_any_of([word for word, value in _ES_NUMBERS.items() if 10 <= value < 100])})"
)
#: The same without the word: "cuesta uno cincuenta", "son 3 con 60", "uno ochenta cada uno". "A las dos treinta" is a time.
_ES_PRICE_SAID = re.compile(
    r"(?<![\w.,:/-])(?<!\blas )(?<!\bla )"
    rf"(?P<euros>\d{{1,3}}(?=\s+con\s)|(?:{_any_of(_ES_TENS)})(?:\s+y\s+(?:{_ES_UNITS}))?"
    rf"|{_any_of([word for word in _ES_NUMBERS if word not in ('un', 'una')])})"
    rf"\s+(?:con\s+)?(?P<cents>\d{{2}}(?!\d)|{_ES_CENTS})(?=\s*(?:[.,;:!?…)]+(?:\s|$)|$"
    rf"|(?:cada|la|el|los|las|un|una|por|en|todo|y(?!\s+(?:{_ES_UNITS})\b))\b))",
    re.IGNORECASE,
)


def _spanish_number(text: str) -> int:
    """"Cuarenta y cinco" as 45."""
    if text.isdigit():
        return int(text)
    words = text.lower().translate(_ES_ACCENTS).split()
    return sum(_ES_TENS.get(word) or _ES_NUMBERS.get(word, 0) for word in words)


def _euro_amounts(text: str) -> List[Amount]:
    """Prices in euros that Spanish writes out, or says in two parts: "cinco euros", "3 euros con 60"."""
    out: List[Amount] = []
    for match in _ES_EUROS.finditer(text):
        said = match.group("cents") or match.group("more")
        cents = 50 if match.group("half") else _spanish_number(said) if said else None
        if match.group("euros").isdigit() and cents is None:
            continue  # "3 euros" is read as any other figure in digits
        end = match.end() if cents is not None else match.end("euros")
        out.append(Amount(
            value=round(_spanish_number(match.group("euros")) + (cents or 0) / 100, 2),
            start=match.start(), end=end, kind=MONEY, text=text[match.start():end],
        ))
    for match in _ES_PRICE_SAID.finditer(text):
        start, end = match.start("euros"), match.end("cents")
        if all(end <= amount.start or start >= amount.end for amount in out):
            out.append(Amount(
                value=round(_spanish_number(match.group("euros")) + _spanish_number(match.group("cents")) / 100, 2),
                start=start, end=end, kind=MONEY, text=text[start:end],
            ))
    return sorted(out, key=lambda amount: amount.start)


# ---------------------------------------------------------------------------
# Numbers that say when, or whom to call
# ---------------------------------------------------------------------------

_HOUR = r"(?:1[0-2]|0?[1-9]|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
_QUARTERS = r"(?:15|30|45|fifteen|thirty|forty[\s-]five)"
_DAY = r"(?:(?:mon|tues|wednes|thurs|fri|satur|sun)days?)"
_MONTH = (
    r"(?:january|february|april|june|july|august|september|october|november|december"
    r"|jan\.?|feb\.?|mar\.?|apr\.?|jun\.?|jul\.?|aug\.?|sept?\.?|oct\.?|nov\.?|dec\.?)"
)
_ALONE = r"(?<![\w.,:/$€£-])"
#: "10:30", "3:15".
_CLOCK = re.compile(rf"{_ALONE}(?P<hour>[01]?\d|2[0-3]):(?P<minute>[0-5]\d)(?![\d:])")
#: "4 p.m.", "10 o'clock", "10 tomorrow", "10:30 on Friday", "10 in the morning", "from 10 to 12 tomorrow".
_HOUR_THEN_DAY = re.compile(
    rf"{_ALONE}(?:{_HOUR}\s*(?:-|to|or|and)\s*)?{_HOUR}(?:[\s:.-]?{_QUARTERS})?(?:"
    r"\s*(?:a\.?\s?m\b|p\.?\s?m\b|o'?\s?clock\b|sharp\b)"
    rf"|\s*,?\s+(?:tomorrow|(?:on\s+|this\s+|next\s+)?{_DAY}|in\s+the\s+(?:morning|afternoon|evening)|at\s+night)\b)",
    re.IGNORECASE,
)
_CLOCK_WORD = re.compile(r":|[ap]\.?\s?m\b|clock|sharp", re.IGNORECASE)
#: "Tomorrow at 10", "Saturday around 11".
_DAY_THEN_HOUR = re.compile(
    rf"\b(?:tomorrow|tonight|{_DAY}|morning|afternoon|evening|weekend)\s*,?\s+(?:at|around|about|by|after|before)\s+"
    rf"(?P<at>{_HOUR}(?:[\s:.-]?{_QUARTERS})?)(?![\w$€£]|[.,:/-]\d|\s*(?:k|grand|thousand|hundred)\b)",
    re.IGNORECASE,
)
#: "Can we meet at ten thirty?": no fee and no rent is said like that.
_HOUR_AND_QUARTER = re.compile(
    rf"{_ALONE}(?:(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)[\s-]+(?:fifteen|thirty|forty[\s-]five)"
    r"|(?:1[0-2]|[1-9])[\s.](?:30|45))(?![\w$€£]|[.,:/-]\d|\s+(?:k|grand|thousand|hundred|a\s+month|per\s+month|monthly|dollars?|bucks)\b)",
    re.IGNORECASE,
)
#: "How about 10-30?", where the figures are in the hundreds. Under thousands "12-15" is a range.
_HOUR_DASH_QUARTER = re.compile(rf"{_ALONE}(?:1[0-2]|[1-9])-(?:15|30|45)(?![\w$€£-]|[.,:/]\d|\s+(?:a\s+month|per\s+month|monthly)\b)", re.IGNORECASE)
#: "Can we talk at 230?": half past two, as speech-to-text writes it.
_TALK_AT = re.compile(
    r"\b(?:(?:can|could|shall|should|let's|let\s+us)\s+(?:we\s+|i\s+)?(?:talk|speak|chat|call|meet|catch\s+up|come\s+(?:by|in|over|back)|stop\s+by|swing\s+by)"
    r"|(?:i'll|i\s+can|i\s+could|i\s+will)\s+(?:call|phone|ring|come\s+(?:by|in|over|back)|stop\s+by|swing\s+by|be\s+(?:there|here|over|back|free))"
    r"|call\s+(?:me|you)|(?:off|done|out)(?:\s+(?:of\s+)?(?:work|school))?|available|free|open|close[sd]?|closing)"
    r"\s+(?:(?:again|back|then|you|me|tomorrow|today|later|tonight)\s+)*(?:at|around|about|by|until|till|after)\s+"
    r"(?P<at>(?:1[0-2]|[1-9])(?:15|30|45))(?![\w$€£]|[.,:/-]\d|\s*(?:k|grand|thousand|hundred|dollars?|bucks|a\s+month|per\s+month|monthly)\b)",
    re.IGNORECASE,
)
#: Right before a number, these make it money whatever else it could be.
_PAYS_BEFORE = re.compile(
    r"(?:\b(?:pay(?:ing)?|give|offer(?:ing)?|charg(?:e|ing)|spend(?:ing)?|cost(?:s|ing)?|need|want|quote|price|fee|rent|rate|budget)\b"
    r"(?:\s+(?:you|him|her|them|me|is|of|at|to|up\s+to|about|around|maybe|like|only|just|it|would\s+be|was|for)){0,3}|\bfor)\s*[$€£]?$",
    re.IGNORECASE,
)
#: "December 14", "Dec. 15th", "the 14 of June", "24/7".
_CALENDAR = re.compile(
    rf"\b(?:{_MONTH}|may|march)\s+\d{{1,2}}(?:st|nd|rd|th)?(?![\w]|[.,:/-]\d|\s*(?:k|grand|thousand|hundred)\b)"
    rf"|{_ALONE}\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTH}|of\s+(?:{_MONTH}|may|march))(?!\w)"
    rf"|{_ALONE}24\s?/\s?7(?!\w)|\btake\s+(?:5|five)(?=\s*(?:$|[.!,]|if\b|minutes))",
    re.IGNORECASE,
)
#: "Ten-four": understood.
_COPY_THAT = re.compile(r"(?:^|[.,!;:])\s*(?P<at>10-4)(?=\s*(?:$|[.,!]))")
#: "12/5", "13/8", "205/55": no typed price has a slash in it.
_SLASHED = re.compile(r"(?<![\w.,:/-])\d{1,3}\s?/\s?\d{1,3}(?:\s?/\s?\d{2,4})?(?![\w/])")
_MONTH_AND_DAY = re.compile(rf"{_ALONE}(?P<month>1[0-2]|0?[1-9])\s?[/-]\s?(?P<day>3[01]|[12]\d|0?[1-9])(?![\w/-]|[.,]\d)")
#: "On 12/5", "by 12-5": a date. "Settle on 12-5" is a price.
_DATE_BEFORE = re.compile(
    rf"(?:\b(?P<verb>[a-z']+)\s+)?\b(?P<word>on|by|until|till|before|after|since|from|due|dated|{_DAY},?)\s*$", re.IGNORECASE
)
_SIGN_OFF_ON = re.compile(r"\bsign(?:s|ed|ing)?\s+off\s+on\s*$", re.IGNORECASE)
_ON_A_PRICE = frozenset(
    "settle settled settling agree agreed agreeing land landed landing shake shook meet close closed decide decided firm"
    " set stuck stand standing hold holding".split()
)
#: "They sell from 12/5 to 13/8", "listed from 12-5".
_PRICED_FROM = re.compile(
    r"\b(?:sell|sells|selling|sold|go|goes|going|list|lists|listed|listings?|priced|prices?|range|ranges|ranging|run|runs|running"
    r"|anywhere|comps?|offers?)\b[^.!?]{0,30}$",
    re.IGNORECASE,
)
_TO_A_PRICE = re.compile(r"\s*(?:to|and|-|–)\s*[$€£]?(?:1[3-9]|[2-9]\d)\b", re.IGNORECASE)
#: "I need 10 to think it over", "give me 15 and I'll be back": minutes.
_TO_THINK = re.compile(
    r"(?<![\w$.,-])\d{1,2}(?=\s+(?:to\s+(?:think|decide|talk|check|breathe|look)|and\s+(?:i'll|we'll|i\s+will)\s+be\s+(?:right\s+)?back|before\s+(?:i|we)\s+(?:have|need|got)\s+to\s+(?:go|leave|run)"
    r"|(?:on|in)\s+(?:the|your|my)\s+(?:waiting\s+)?(?:list|line|queue))\b)",
    re.IGNORECASE,
)
#: "(312) 555-4321", and "555-4321" where the line is about calling.
_PHONE = re.compile(
    r"(?<![\w$.,-])(?:\+?1[\s.-])?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?![\w-]|[.,]\d)"
    r"|\b(?:number|call|text|phone|cell|mobile|reach|ring)\b[^.!?\d]{0,30}(?P<at>\d{3}[\s.-]\d{4})(?![\w-]|[.,]\d)",
    re.IGNORECASE,
)


def _is_date(text: str, start: int, end: int) -> bool:
    """Whether the pair at ``text[start:end]``, a month and a day, is said as a date: "by 12-5"."""
    found = _DATE_BEFORE.search(text[:start])
    if found is None:
        return False
    word, verb = found.group("word").lower(), (found.group("verb") or "").lower()
    if word == "on":
        return verb not in _ON_A_PRICE and _SIGN_OFF_ON.search(text[:start]) is None
    if word == "from":
        return not (_TO_A_PRICE.match(text[end:]) or _PRICED_FROM.search(text[:found.start("word")]))
    return True


def no_money(text: str, scale: str, spoken: bool = False) -> List[Tuple[int, int]]:
    """Where ``text`` says a time, a date or a phone number, which no price is read from.

    "Can we meet at 10:30?", "how about 10 tomorrow?", "I need it by 12-5",
    "December 14", "my number is 555-4321", "I'm here 24/7". ``spoken`` is a
    transcript of speech, in which "13/8" and "15:20" can be prices.
    """
    spans = [match.span() for match in _CALENDAR.finditer(text)]
    # "How about 12 tomorrow?" is a time, "I'd pay 12 tomorrow" is money.
    spans += [
        match.span() for match in _HOUR_THEN_DAY.finditer(text)
        if _CLOCK_WORD.search(match.group(0)) or not _PAYS_BEFORE.search(text[:match.start()])
    ]
    spans += [match.span("at") for pattern in (_DAY_THEN_HOUR, _TALK_AT, _COPY_THAT) for match in pattern.finditer(text)]
    spans += [match.span() for match in _TO_THINK.finditer(text)]
    for match in _CLOCK.finditer(text):
        # "15:20" is how speech-to-text can write a rent of 1,520.
        if not spoken or (int(match.group("hour")) <= 12 and int(match.group("minute")) % 15 == 0):
            spans.append(match.span())
    for pattern in (_HOUR_AND_QUARTER, _HOUR_DASH_QUARTER) if scale == SCALE_HUNDREDS else (_HOUR_AND_QUARTER,):
        spans += [match.span() for match in pattern.finditer(text) if not _PAYS_BEFORE.search(text[:match.start()])]
    spans += [match.span() for match in _MONTH_AND_DAY.finditer(text) if _is_date(text, *match.span())]
    if not spoken:
        spans += [match.span() for match in _SLASHED.finditer(text) if not _AND_A_PART.match(text, match.start() - 1)]
    for match in _PHONE.finditer(text):
        start, end = match.span("at") if match.group("at") else match.span()
        # "My number is 500-1000" is a range of prices.
        low, high = int(text[start:start + 3]) if match.group("at") else 1, int(text[end - 4:end])
        if low % 50 or high % 50:
            spans.append((start, end))
    return spans


def find_amounts(text: str, scale: str = SCALE_NONE) -> List[Amount]:
    """Every figure in ``text``, in the order written.

    ``scale`` is the size of the scenario's figures (``SCALE_THOUSANDS`` for a
    car price, ``SCALE_HUNDREDS`` for a monthly rent): it decides what a short
    spoken form means. A bare number under 100 is returned unscaled, with
    ``small`` set, for the caller to scale when the words around it say it is
    a price (``Amount.scaled``).
    """
    if not text:
        return []
    normalised = text.replace("’", "'")
    amounts = []
    for match in _K_SHORT.finditer(normalised):
        value = float(match.group("thousands")) * 1000 + float(match.group("hundreds")) * 100
        kind, relative = _classify(normalised, match.start(), match.end(), bool(match.group("cur")), value)
        amounts.append(Amount(
            value=value, start=match.start(), end=match.end(), kind=kind, text=match.group(0),
            short=True, relative=bool(relative), direction=relative if relative in (_DOWN, _UP) else 0,
        ))
    for match in _POINT.finditer(normalised):
        value = float(f"{match.group('whole')}.{match.group('part')}")
        magnitude = (match.group("mag") or "").strip().lower()
        value *= _MAGNITUDES.get(magnitude, 1)
        kind, relative = _classify(
            normalised, match.start(), match.end(), bool(match.group("cur")) or magnitude == "grand", value
        )
        amounts.append(Amount(
            value=round(value, 2), start=match.start(), end=match.end(), kind=kind, text=match.group(0),
            small=not magnitude and kind == BARE and len(match.group("part")) == 1, relative=bool(relative),
            direction=relative if relative in (_DOWN, _UP) else 0,
        ))
    amounts += [a for a in _euro_amounts(normalised) if not any(a.start < b.end and b.start < a.end for b in amounts)]
    spoken_for = [(a.start, a.end) for a in amounts]
    amounts.extend(
        a for a in _digit_amounts(normalised)
        if not any(a.start < e and s < a.end for s, e in spoken_for)
    )
    amounts.extend(_kanji_amounts(normalised))
    taken = [(a.start, a.end) for a in amounts]
    for run in _word_runs(normalised):
        for amount in _run_amounts(run, normalised, scale):
            if any(amount.start < e and s < amount.end for s, e in taken):
                continue
            amounts.append(amount)
    # "14 even", "13.5 flat": digits with a round marker are short forms too.
    if scale == SCALE_THOUSANDS:
        marked: List[Amount] = []
        for amount in amounts:
            tail = normalised[amount.end:amount.end + 8].lower()
            if amount.small and re.match(r"\s*-?\s*(?:even|flat)\b", tail):
                marked.append(amount.scaled(scale))
            else:
                marked.append(amount)
        amounts = marked
    amounts.sort(key=lambda a: a.start)
    if scale != SCALE_NONE:
        elsewhere = no_money(normalised, scale)
        amounts = [
            replace(a, kind=OTHER, small=False, short=False, relative=False, direction=0)
            if any(a.start < end and start < a.end for start, end in elsewhere) else a
            for a in amounts
        ]
    return _joined(amounts, normalised, scale)


_ENDS_IN_THOUSANDS = re.compile(r"(?:k|grand|thousand)\s*$", re.IGNORECASE)
_ENDS_IN_HUNDREDS = re.compile(r"hundred\s*$", re.IGNORECASE)
_JOIN_SPACE = re.compile(r"\s+")
_JOIN_AND = re.compile(r"\s+(?:and\s+)?")
_JOIN_SHORT = re.compile(r"\s+|\s?-\s?")
_JOIN_COMMA = re.compile(r"\s?,\s+")


def _joined(amounts: List[Amount], text: str, scale: str) -> List[Amount]:
    """``amounts`` with a figure said in two parts made one.

    A transcript writes "thirteen thousand nine hundred" as "13 thousand 9
    hundred", and a keyboard writes "13 500" and "13,5". Read apart, the
    first part alone would be taken for the figure: an offer of $13,900
    heard as $13,000. Two figures are joined only where nothing but a
    space, a hyphen or an "and" stands between them and the second is
    smaller than the unit the first was counted in.
    """
    out: List[Amount] = []
    for amount in amounts:
        merged = _join(out[-1], amount, text, scale) if out else None
        if merged is not None:
            out[-1] = merged
        else:
            out.append(amount)
    return out


def _whole(amount: Amount, low: float, high: float) -> bool:
    return low <= amount.value <= high and float(amount.value).is_integer()


def _join(first: Amount, second: Amount, text: str, scale: str) -> Optional[Amount]:
    """The one figure ``first`` and ``second`` spell together, or None."""
    if first.end > second.start or first.percent is not None or second.percent is not None:
        return None
    if first.kind in (PERCENT, OTHER) or second.kind == PERCENT or second.relative:
        return None
    gap = text[first.end:second.start]
    digits = second.text.strip().lstrip("$€£¥￥").strip()
    value: Optional[float] = None
    short = small = False
    if _ENDS_IN_THOUSANDS.search(first.text) and second.value < 1000 and not second.short:
        # "13 thousand 9 hundred", "14 thousand and 50". A count with an
        # "and" before it is another thing: "13 thousand and 4 new tires".
        one_digit = len(digits) == 1 and digits.isdigit() and digits != "0"
        if second.kind == OTHER and second.value < 100 and _COUNTED_AFTER.match(text, second.end):
            return None
        if second.value == 1 and _NO_FIGURE.match(text, second.end):
            return None
        if one_digit and _JOIN_SPACE.fullmatch(gap):
            # "14 thousand 2": two hundred, unsaid.
            value = first.value + second.value * 100
        elif _JOIN_SPACE.fullmatch(gap) or (second.kind != OTHER and _JOIN_AND.fullmatch(gap)):
            value = first.value + second.value
    elif (
        _ENDS_IN_A_DIGIT.search(first.text) and second.kind == BARE and _whole(second, 10, 99)
        and _JOIN_SPACE.fullmatch(gap)
    ):
        # "14 thousand 2 fifty".
        value = first.value + second.value
    elif _ENDS_IN_HUNDREDS.search(first.text) and second.value < 100 and not second.short:
        # "15 hundred and 60".
        if second.kind == OTHER and _COUNTED_AFTER.match(text, second.end):
            return None
        if _JOIN_SPACE.fullmatch(gap) or (second.kind != OTHER and _JOIN_AND.fullmatch(gap)):
            value = first.value + second.value
    elif first.kind == OTHER or second.kind == OTHER or first.relative:
        return None
    elif (
        gap == " " and first.text.strip().lstrip("$€£¥￥").strip().isdigit() and _whole(first, 1, 999)
        and len(digits) == 3 and digits.isdigit() and scale != SCALE_NONE
    ):
        # "13 500": thousands grouped with a space.
        value = first.value * 1000 + second.value
    elif (
        _JOIN_COMMA.fullmatch(gap) and first.text.strip().lstrip("$€£¥￥").strip().isdigit()
        and len(digits) == 3 and digits.isdigit()
        and _whole(first, *((10, 99) if scale == SCALE_THOUSANDS else (1, 9) if scale == SCALE_HUNDREDS else (1, 0)))
    ):
        # "14, 200": the same, with the comma and a space.
        value = first.value * 1000 + second.value
    elif scale == SCALE_THOUSANDS and first.small and _whole(first, 10, 99):
        if gap == "," and len(digits) == 1 and digits.isdigit():
            # "13,5": thirteen and a half, with a decimal comma.
            value, small = first.value + second.value / 10.0, True
        elif _JOIN_SHORT.fullmatch(gap) and second.small and _whole(second, 1, 9):
            # "13-5", "13 5": thirteen five.
            value, short = first.value * 1000 + second.value * 100, True
        elif (
            _JOIN_SPACE.fullmatch(gap) and _ENDS_IN_HUNDREDS.search(second.text)
            and _whole(second, 100, 900) and second.value % 100 == 0
        ):
            # "14 five hundred".
            value, short = first.value * 1000 + second.value, True
    elif (
        scale == SCALE_HUNDREDS and first.small and _whole(first, 10, 99)
        and second.small and _whole(second, 10, 99) and _JOIN_SHORT.fullmatch(gap)
        and len(digits) == 2 and digits.isdigit()
    ):
        # "15 40": fifteen forty.
        value, short = first.value * 100 + second.value, True
    if value is None:
        return None
    money = MONEY in (first.kind, second.kind)
    kind, relative = _classify(text, first.start, second.end, money, value)
    return Amount(
        value=round(value, 2), start=first.start, end=second.end, kind=kind,
        text=text[first.start:second.end], short=short, small=small and kind == BARE,
        relative=bool(relative), direction=relative if relative in (_DOWN, _UP) else 0,
    )


def same(a: float, b: float) -> bool:
    """Whether two figures are the same amount, to the cent."""
    return abs(float(a) - float(b)) < 0.005


def format_amount(value: float, unit: str = "usd") -> str:
    """``value`` the way the app writes it everywhere: prompt, ledger, debrief."""
    number = float(value)
    if unit == "percent":
        text = f"{number:.1f}".rstrip("0").rstrip(".")
        return f"{text}%"
    if unit == "eur":
        # The way a Spanish or French menu writes it: "3,60 €".
        body = f"{abs(number):,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")
        return f"{'-' if number < 0 else ''}{body} €"
    if unit == "jpy":
        return f"{int(round(number)):,}円"
    whole = float(number).is_integer()
    body = f"{int(round(number)):,}" if whole else f"{number:,.2f}"
    if unit in ("usd", "usd_per_month", "usd_per_hour"):
        prefix = "-$" if number < 0 else "$"
        body = body.lstrip("-")
        suffix = {"usd_per_month": " a month", "usd_per_hour": " an hour"}.get(unit, "")
        return f"{prefix}{body}{suffix}"
    return body
