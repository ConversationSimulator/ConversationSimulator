# SPDX-License-Identifier: Apache-2.0
"""``re`` for the rules, with patterns that are compiled when they are first used.

The rules read what people say with well over a thousand patterns, and it takes
a second or more to compile them all. When that was done as the package loaded,
the app's window waited for it at every launch, for patterns nobody needed
before the first line of a conversation. So a pattern made while the package
loads only keeps what it was given, and is compiled the first time it is used.
Once the engine answers, ``compile_in_background`` compiles the ones still
waiting, so that the first line does not wait for them either.

The modules of this package import it under the name they know:

    from . import patterns as re

A pattern made after the package has loaded is compiled on the spot as ever: if
it cannot be, that has to show where it is made. ``compile_later`` is for text
that is certain to compile, such as a scenario's phrases with every word escaped.
"""
from __future__ import annotations

import re as _re
import threading
import time
from re import (  # noqa: F401 - the rest of ``re`` that the rules use, as it is
    DOTALL, IGNORECASE, Match, Pattern, escape, findall, finditer, fullmatch, match, search, split, sub,
)
from typing import Any, List, Optional, Union

#: What a compiled pattern offers. All of it is copied over once there is one,
#: after which a call goes straight to the compiled pattern.
_OFFERS = ("findall", "finditer", "flags", "fullmatch", "groupindex", "groups", "match", "scanner", "search", "split", "sub", "subn")


class WaitingPattern:
    """A pattern that is compiled the first time anything but its text is asked of it."""

    __slots__ = ("pattern", "_given", "_made", *_OFFERS)

    def __init__(self, pattern: str, flags: int = 0) -> None:
        self.pattern = pattern
        self._given = flags
        self._made: Optional[Pattern[str]] = None

    def compiled(self) -> Pattern[str]:
        """The compiled pattern, made now if it is not yet. Two threads making it at the same time do no harm."""
        made = self._made
        if made is None:
            made = self._made = _re.compile(self.pattern, self._given)
            for name in _OFFERS:
                setattr(self, name, getattr(made, name))
        return made

    def __getattr__(self, name: str) -> Any:
        # Reached only for what is not set yet, so once per pattern.
        return getattr(self.compiled(), name)

    def __repr__(self) -> str:
        return f"WaitingPattern({self.pattern!r}, {self._given!r})"


#: Made while the package loaded, and not known to be compiled.
_waiting: List[WaitingPattern] = []
_loading = True


def compile(pattern: str, flags: int = 0) -> Union[Pattern[str], WaitingPattern]:  # noqa: A001 - named after the one it stands in for
    """``re.compile``, put off until first use for a pattern made while the package loads."""
    if not _loading:
        return _re.compile(pattern, flags)
    made = WaitingPattern(pattern, flags)
    _waiting.append(made)
    return made


def compile_later(pattern: str, flags: int = 0) -> WaitingPattern:
    """A pattern compiled on first use, whenever it is made. Only for text that is certain to compile."""
    return WaitingPattern(pattern, flags)


def found_by(found: Match[str], pattern: Union[Pattern[str], WaitingPattern]) -> bool:
    """Whether it was ``pattern`` that found ``found``.

    To ask ``found.re is pattern`` would be wrong without a word said: ``re``
    names the compiled pattern, and never the one that waited to be compiled.
    """
    return found.re == (pattern.compiled() if isinstance(pattern, WaitingPattern) else pattern)


def loaded() -> None:
    """The package has loaded: from here on ``compile`` is ``re.compile``."""
    global _loading
    _loading = False


def compile_waiting(rest: float = 0.0) -> int:
    """Compile every pattern still waiting, and say how many there were.

    ``rest`` is how long to pause after each, in seconds, so that whatever else
    the engine is doing gets its turn in between.
    """
    done = 0
    while _waiting:
        try:
            made = _waiting.pop()
        except IndexError:  # another thread had the last one
            break
        made.compiled()
        done += 1
        if rest:
            time.sleep(rest)
    return done


def compile_in_background() -> Optional[threading.Thread]:
    """Compile what is waiting without holding anything up. None when nothing is."""
    if not _waiting:
        return None
    thread = threading.Thread(target=compile_waiting, args=(0.001,), name="rule-patterns", daemon=True)
    thread.start()
    return thread
