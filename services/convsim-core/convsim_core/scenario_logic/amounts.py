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
  - words: ``thirteen thousand five hundred``, ``sixteen hundred``,
    ``fifteen grand``, ``a grand``, ``thirteen and a half``
  - the short forms of a price talk, when the scenario says how big its
    figures are (``scale``): ``thirteen five`` and ``thirteen-five`` for
    13,500, ``fourteen even`` for 14,000, ``13.5`` for 13,500 (thousands);
    ``fifteen forty`` for 1,540 (hundreds)
  - a figure that is not a price at all: ``62,000 miles``, ``2019``,
    ``six months``, ``four new tires``. Those are returned as ``other`` so a
    caller can leave them out.

Nothing here decides what a figure *means* (an offer, a quote of the other
side's price, a comparable listing). That is ``offers.py``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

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
_MAGNITUDES: Dict[str, int] = {
    "hundred": 100, "thousand": 1000, "grand": 1000, "k": 1000,
    "million": 1_000_000, "mil": 1_000_000,
}
_ROUND_MARKERS = frozenset({"even", "flat"})

# A figure followed by one of these is a quantity of that thing, not a price.
_NON_PRICE_UNITS = (
    r"miles?|mi|km|kms|kilometers?|kilometres?|years?|yrs?|year-old|months?|"
    r"weeks?|days?|hours?|hrs?|minutes?|mins?|seconds?|people|persons?|"
    r"pages?|tires?|tyres?|doors?|owners?|seats?|cylinders?|times?|"
    r"engineers?|customers?|clients?|projects?|items?|units?|blenders?|"
    r"cars?|civics?|listings?|dealers?|rooms?|bedrooms?|nights?|cups?|"
    r"coffees?|points?|steps?|things?|reasons?|questions?|examples?|"
    r"o'clock|am|pm|st|nd|rd|th|x"
)
_AFTER_NON_PRICE = re.compile(rf"\s*-?\s*(?:{_NON_PRICE_UNITS})\b", re.IGNORECASE)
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
    r")(?:\s+(?:another|an\s+extra|a\s+further))?\s*$",
    re.IGNORECASE,
)
_BEFORE_UP = re.compile(
    r"\b(?:"
    r"(?:add|bump|raise)" + _THING + r"(?:\s+up)?(?:\s+by)?"
    r"|(?:come|go|bring" + _THING + r")\s+up(?:\s+by)?"
    r"|increase\s+(?:it|that|this|the\s+\w+|my\s+\w+)(?:\s+by)?"
    r")(?:\s+(?:another|an\s+extra|a\s+further))?\s*$",
    re.IGNORECASE,
)
_BEFORE_EITHER = re.compile(r"\b(?:another|an\s+extra|a\s+further|extra)\s*$", re.IGNORECASE)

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
_WORD = re.compile(r"[A-Za-z]+")
_NUMBER_WORDS = (
    frozenset(_UNITS) | frozenset(_TENS) | frozenset(_MAGNITUDES) | _ROUND_MARKERS
    | frozenset({"and", "a", "an", "half", "point"})
)


def _classify(text: str, start: int, end: int, has_currency: bool, value: float) -> Tuple[str, int]:
    """The kind of the figure at ``text[start:end]``, and how it is relative (``_relative``)."""
    after = text[end:end + 24]
    before = text[max(0, start - 28):start]
    if not has_currency and _AFTER_COUNT.match(after):
        return OTHER, _NOT_RELATIVE
    percent = _AFTER_PERCENT.match(after)
    if percent is not None:
        # "10% off", "ten percent more": the change words follow the unit.
        return PERCENT, _relative(before, after[percent.end():])
    relative = _relative(before, after)
    if has_currency or _AFTER_MONEY.match(after):
        return MONEY, relative
    if _AFTER_NON_PRICE.match(after) and not relative:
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
    for match in _DIGITS.finditer(text):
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
        magnitude = (match.group("mag") or "").strip().lower()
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
    while run and run[0].word in fillers | _ROUND_MARKERS | {"half"} and not (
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
    half_pending = False
    decimal_digits: Optional[List[int]] = None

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
        if word == "half":
            # "thirteen and a half": half of whatever unit follows, or 0.5.
            if has_value:
                half_pending = True
                piece_end = tok.end
            index += 1
            continue
        if word in ("and", "a", "an"):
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
            if half_pending:
                current += 0.5
                half_pending = False
            if magnitude == 100:
                current = (current or 1.0) * 100
            else:
                total += (current or 1.0) * magnitude
                current = 0.0
            used_magnitude = True
            last_small = None
            piece_end = tok.end
            index += 1
            continue
        # A small number word.
        if word in _TENS:
            value, cls = float(_TENS[word]), "tens"
        else:
            value = float(_UNITS[word])
            cls = "teen" if value >= 10 else "unit"
        addable = last_small is None or (last_small == "tens" and cls == "unit")
        if has_value and not addable:
            close()
        if piece_start is None:
            piece_start = tok.start
        current += value
        has_value = True
        last_small = cls
        piece_end = tok.end
        index += 1
    if half_pending and has_value:
        current += 0.5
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
    ]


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
    amounts = _digit_amounts(normalised)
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
    return amounts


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
