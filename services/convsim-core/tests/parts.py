# SPDX-License-Identifier: Apache-2.0
"""Run one part of this suite: ``python -m pytest --part=2/4``.

CI runs the parts side by side, each on its own machine. Which file runs in
which part is worked out from the folder every time, so a new test file lands in
a part by itself. A file this module does not know about runs in every part
rather than in none.
"""
from __future__ import annotations

from collections.abc import Iterable
from fnmatch import fnmatch
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent

# How long the slow files take, in seconds, on the slowest CI machine seen
# (2026-12-29). These only even out the parts: a missing, outdated or deleted
# name never changes whether a file runs. Refresh them from
# `python -m pytest --durations=0` when one part takes much longer than the rest.
SECONDS = {
    "test_edition.py": 196,
    "test_model_manager.py": 160,
    "test_voice_smoke.py": 102,
    "test_shipped_scenario_content.py": 75,
    "test_voice_setup.py": 52,
    "test_branch_session.py": 47,
    "test_model_download.py": 35,
    "test_engine_on_demand.py": 33,
    "test_scenario_logic.py": 29,
    "test_turn_stop.py": 27,
    "test_rubric_scoring.py": 24,
    "test_scenario_state_wiring.py": 22,
    "test_character_voices.py": 21,
    "test_scenarios_api.py": 20,
    "test_bill_reading.py": 19,
    "test_negotiation_deals.py": 19,
    "test_pack_scenario_logic.py": 19,
    "test_engine_variant.py": 16,
    "test_download_runtime_scripts.py": 14,
    "test_scenario_contract.py": 14,
    "test_bundled_model.py": 13,
    "test_heard_order.py": 13,
    "test_sidecar.py": 13,
    "test_heard_figures.py": 10,
    "test_pack_scenario_sessions.py": 10,
}
# The average of every file not listed above.
OTHER_SECONDS = 2


def parse_part(value: str) -> tuple[int, int]:
    """Read ``2/4`` as part 2 of 4."""
    number, slash, total = value.partition("/")
    if not (slash and number.isdecimal() and total.isdecimal()):
        raise pytest.UsageError(f"--part={value}: expected N/TOTAL, such as --part=2/4")
    part, parts = int(number), int(total)
    if not 1 <= part <= parts:
        raise pytest.UsageError(f"--part={value}: N must be between 1 and TOTAL")
    return part, parts


def split(names: Iterable[str], parts: int) -> dict[str, int]:
    """Give every name a part from 1 to *parts*, evening out the seconds.

    Longest first, each to the part with the least so far. The same names always
    give the same answer, so machines that never talk to each other agree.
    """

    def seconds(name: str) -> int:
        return SECONDS.get(name, OTHER_SECONDS)

    totals = [0] * parts
    chosen = {}
    for name in sorted(set(names), key=lambda name: (-seconds(name), name)):
        lightest = totals.index(min(totals))
        totals[lightest] += seconds(name)
        chosen[name] = lightest + 1
    return chosen


def test_files(folder: Path, patterns: Iterable[str]) -> list[str]:
    """Every test file under *folder*, named relative to it."""
    patterns = list(patterns)
    return [
        path.relative_to(folder).as_posix()
        for path in folder.rglob("*.py")
        if any(fnmatch(path.name, pattern) for pattern in patterns)
    ]


# Imported by test_parts.py, where pytest would otherwise collect it as a test.
test_files.__test__ = False


# ── pytest hooks, imported by conftest.py ─────────────────────────────────────

_CHOSEN = pytest.StashKey[tuple[int, dict[str, int]]]()


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--part",
        metavar="N/TOTAL",
        help="run only part N of TOTAL; the parts together are the whole suite",
    )


def pytest_configure(config: pytest.Config) -> None:
    value = config.getoption("--part")
    if value is not None:
        part, parts = parse_part(value)
        names = test_files(TESTS_DIR, config.getini("python_files"))
        config.stash[_CHOSEN] = part, split(names, parts)


def pytest_report_header(config: pytest.Config) -> str | None:
    if _CHOSEN not in config.stash:
        return None
    part, chosen = config.stash[_CHOSEN]
    mine = sum(1 for other in chosen.values() if other == part)
    return f"part: {config.getoption('--part')} ({mine} of {len(chosen)} test files)"


def pytest_ignore_collect(collection_path: Path, config: pytest.Config) -> bool | None:
    if _CHOSEN not in config.stash:
        return None
    part, chosen = config.stash[_CHOSEN]
    try:
        name = collection_path.resolve().relative_to(TESTS_DIR).as_posix()
    except ValueError:
        return None
    # None leaves the choice to pytest, so a file with no part is never skipped.
    return True if chosen.get(name, part) != part else None
