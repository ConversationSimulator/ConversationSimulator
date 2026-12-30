# SPDX-License-Identifier: Apache-2.0
"""What the engine leaves for later, so that the app's window does not wait for it.

Nothing here is timed, which would fail on a slow machine: the tests look at
what the engine does, and does not do, before it answers.
"""
from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from convsim_core.app import create_app
from convsim_core.config import ServiceConfig
from convsim_core.errors import ConvsimError
from convsim_core.packs.importer import import_from_folder
from convsim_core.packs.seeder import seed_official_packs
from convsim_core.packs.validator import validate_pack_dir
from convsim_core.scenario_logic import patterns
from convsim_core.scenario_logic.text import phrase_pattern
from convsim_core.storage.database import Database
from convsim_core.storage.repositories.pack_repo import list_packs

_OFFICIAL_PACKS = Path(__file__).resolve().parents[3] / "packs" / "official"


def _is_compiled(pattern: patterns.WaitingPattern) -> bool:
    try:
        object.__getattribute__(pattern, "search")
    except AttributeError:
        return False
    return True


# ---------------------------------------------------------------------------
# The patterns the rules read a line with
# ---------------------------------------------------------------------------

_AS_THE_ENGINE_LOADS = """
import json
import convsim_core.main
from convsim_core.scenario_logic import patterns

def is_compiled(pattern):
    try:
        object.__getattribute__(pattern, "search")
    except AttributeError:
        return False
    return True

made = list(patterns._waiting)
on_loading = [p.pattern[:80] for p in made if is_compiled(p)]
later = patterns.compile_waiting()
print(json.dumps({
    "made": len(made), "on_loading": on_loading, "later": later,
    "not_compiled": sum(not is_compiled(p) for p in made), "left": len(patterns._waiting),
}))
"""


@pytest.fixture(scope="module")
def as_the_engine_loads() -> dict:
    """What became of the patterns in a process of its own: in this one, a test may have used any of them."""
    run = subprocess.run([sys.executable, "-c", _AS_THE_ENGINE_LOADS], capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr[-2000:]
    return json.loads(run.stdout.strip().splitlines()[-1])


def test_no_pattern_of_the_rules_is_compiled_while_the_engine_loads(as_the_engine_loads):
    # Compiling them all took longer than the rest of the engine's code did to load.
    assert as_the_engine_loads["made"] > 1000
    assert as_the_engine_loads["on_loading"] == []


def test_every_pattern_of_the_rules_compiles(as_the_engine_loads):
    # One that does not would otherwise show only when somebody says the words for it.
    assert as_the_engine_loads["later"] == as_the_engine_loads["made"]
    assert as_the_engine_loads["not_compiled"] == 0
    assert as_the_engine_loads["left"] == 0


def test_a_waiting_pattern_does_what_the_compiled_one_does():
    text, flags = r"(?P<sum>\d+)\s*(dollars|euros)", re.IGNORECASE
    said = "12 Dollars, no: 15 dollars"
    real = re.compile(text, flags)

    def waiting() -> patterns.WaitingPattern:
        return patterns.WaitingPattern(text, flags)

    assert waiting().pattern == real.pattern
    assert waiting().flags == real.flags
    assert waiting().groups == real.groups
    assert dict(waiting().groupindex) == dict(real.groupindex)
    assert waiting().search(said).group("sum") == real.search(said).group("sum") == "12"
    assert waiting().match(said).span() == real.match(said).span()
    assert waiting().match("no") is None and waiting().fullmatch(said) is None
    assert waiting().findall(said) == real.findall(said)
    assert [m.span() for m in waiting().finditer(said)] == [m.span() for m in real.finditer(said)]
    assert waiting().split(said) == real.split(said)
    assert waiting().sub("<sum>", said) == real.sub("<sum>", said)
    assert waiting().subn("<sum>", said) == real.subn("<sum>", said)


def test_a_waiting_pattern_is_compiled_once():
    pattern = patterns.WaitingPattern("a+")
    assert pattern.pattern == "a+" and not _is_compiled(pattern)
    assert pattern.search("caat").group() == "aa"
    first = pattern.search
    assert _is_compiled(pattern) and pattern.search is first
    with pytest.raises(AttributeError):
        pattern.nothing_a_pattern_has


def test_a_pattern_made_once_the_rules_are_loaded_is_compiled_at_once():
    assert isinstance(patterns.compile("a+"), re.Pattern)
    with pytest.raises(re.error):
        patterns.compile("(")


def test_a_match_says_which_pattern_found_it():
    one, other = patterns.WaitingPattern("a+"), patterns.WaitingPattern("a+", re.IGNORECASE)
    real = re.compile("b")
    assert patterns.found_by(one.search("caat"), one)
    assert not patterns.found_by(one.search("caat"), other)
    assert patterns.found_by(real.search("b"), real) and not patterns.found_by(real.search("b"), one)


def test_no_rule_asks_for_the_compiled_pattern_where_it_may_get_one_that_waits():
    """``match.re is _PATTERN`` and ``isinstance(x, re.Pattern)`` raise nothing and are false: the rule reads wrong."""
    package = Path(patterns.__file__).parent
    asked = []
    for path in sorted(package.glob("*.py")):
        if path.name == "patterns.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            of_a_match = isinstance(node, ast.Attribute) and node.attr == "re"
            of_a_type = (
                isinstance(node, ast.Call) and getattr(node.func, "id", "") == "isinstance"
                and any(isinstance(part, ast.Attribute) and part.attr == "Pattern" for part in ast.walk(node))
            )
            if of_a_match or of_a_type:
                asked.append(f"{path.name}:{node.lineno}")
    assert asked == [], "use patterns.found_by"


@pytest.mark.parametrize("phrase", [
    "a (b", "a) b", "[a", "a]", "a*", "+a", "a?", "a{2", "a\\", "^a$", ".", "$5", "(?:a|b)", "a (b|c) ...  d", "<number> hours", "お水(を|)",
])
def test_a_phrase_compiles_or_is_refused_whatever_is_written_in_it(phrase):
    # A phrase is compiled when it is first looked for, so nothing written in it may fail then.
    try:
        pattern = phrase_pattern(phrase)
    except ValueError as refused:
        assert not isinstance(refused, re.error)
    else:
        pattern.search("a b")


def test_the_app_gets_the_patterns_ready_once_it_is_up(tmp_config, monkeypatch):
    made = [patterns.WaitingPattern(f"a{{{n}}}") for n in range(1, 6)]
    monkeypatch.setattr(patterns, "_waiting", list(made))
    with TestClient(create_app(tmp_config)) as client:
        assert client.get("/api/health").status_code == 200
        for thread in threading.enumerate():
            if thread.name == "rule-patterns":
                thread.join(timeout=30)
        assert all(map(_is_compiled, made))
        assert patterns._waiting == []
        assert patterns.compile_in_background() is None


# ---------------------------------------------------------------------------
# The packs the app ships, installed on a first launch
# ---------------------------------------------------------------------------


def _shipped_pack(root: Path, change) -> Path:
    """The negotiation pack as the app ships it, with ``change`` made to the lease's negotiation."""
    pack_dir = root / "everyday-negotiation"
    shutil.copytree(_OFFICIAL_PACKS / "everyday-negotiation", pack_dir)
    path = pack_dir / "scenarios" / "apartment_lease_renewal.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(doc["logic"]["negotiation"])
    path.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return pack_dir


def _config(tmp_path: Path, official: Path) -> ServiceConfig:
    return ServiceConfig(
        db_dir=str(tmp_path / "db"), packs_dir=str(tmp_path / "installed"), official_packs_dir=str(official),
    )


def _terms_not_in_the_note(negotiation: dict) -> None:
    negotiation["final"].update(terms=["two year"])


def _a_price_that_goes_up(negotiation: dict) -> None:
    negotiation["ladder"] = [negotiation["ladder"][-1], negotiation["ladder"][0]]


def test_the_lines_of_a_shipped_pack_are_not_checked_again_on_a_first_launch(tmp_path):
    # CI checks them (test_pack_scenario_logic.py). It is the longest check, and nothing a player could act on.
    official = tmp_path / "official"
    pack_dir = _shipped_pack(official, _terms_not_in_the_note)
    assert {issue.rule_id for issue in validate_pack_dir(pack_dir).errors} == {"LOGIC_LINE_BREAKS_RULING"}
    assert validate_pack_dir(pack_dir, check_lines=False).errors == []

    config = _config(tmp_path, official)
    db = Database.open(config.db_dir)
    try:
        assert seed_official_packs(config, db.connection()) == 1
        assert len(list_packs(db.connection())) == 1
    finally:
        db.close()


def test_a_pack_somebody_imports_is_still_checked_line_by_line(tmp_path):
    pack_dir = _shipped_pack(tmp_path / "theirs", _terms_not_in_the_note)
    db = Database.open(str(tmp_path / "db"))
    try:
        with pytest.raises(ConvsimError) as refused:
            import_from_folder(pack_dir, tmp_path / "installed", db.connection())
        assert refused.value.code == "PACK_INVALID"
        assert list_packs(db.connection()) == []
    finally:
        db.close()


def test_rules_that_cannot_be_enforced_keep_a_shipped_pack_out(tmp_path):
    official = tmp_path / "official"
    pack_dir = _shipped_pack(official, _a_price_that_goes_up)
    assert {issue.rule_id for issue in validate_pack_dir(pack_dir, check_lines=False).errors} == {"LOGIC_NOT_ENFORCEABLE"}

    config = _config(tmp_path, official)
    db = Database.open(config.db_dir)
    try:
        assert seed_official_packs(config, db.connection()) == 0
    finally:
        db.close()
