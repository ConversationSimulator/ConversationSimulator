# SPDX-License-Identifier: Apache-2.0
"""``yaml_reader`` gives what PyYAML's own reader gives, only sooner."""
from __future__ import annotations

import io
import re
from pathlib import Path

import pytest
import yaml

import convsim_core
from convsim_core import yaml_reader

_REPO_ROOT = Path(__file__).resolve().parents[3]
_FILES = sorted(
    path for root in ("packs", "model-registry") for path in (_REPO_ROOT / root).rglob("*.y*ml")
)


def _same(a: object, b: object) -> bool:
    """Equal in types and in the order of keys as well: 1 is not True, and not 1.0."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return list(a) == list(b) and all(_same(a[key], b[key]) for key in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(map(_same, a, b))
    return a == b


def test_the_c_parser_is_there():
    # Without it everything still works, and a first launch takes a second longer.
    assert yaml_reader._C_LOADER is not None


def test_every_file_the_app_ships_is_read_the_same():
    assert len(_FILES) > 100
    for path in _FILES:
        text = path.read_text(encoding="utf-8")
        assert _same(yaml_reader.safe_load(text), yaml.safe_load(text)), path


@pytest.mark.parametrize("text", [
    "", "a", "- 1\n- 1.0\n- '1'\n- true\n- yes\n- null\n- 2026-12-29\n- 0o17\n- 1_000\n- .inf",
    "x: &x {a: 1}\ny:\n  <<: *x\n  b: 2", "a: 1\na: 2", "a: |\n  two\n  lines\nb: >\n  one\n  line", "a: ¿Qué tal? 水 🙂",
    # Only the Python parser takes this one.
    'a: "\\ud800"',
])
def test_it_is_read_the_same(text):
    assert _same(yaml_reader.safe_load(text), yaml.safe_load(text))


@pytest.mark.parametrize("text", [
    "a: 1\n  b: 2", "a: [1, 2", "a:\n\tb: 1", "a: 1\n---\nb: 2", "a: \x07", "a: *nobody", "a: \ud800",
    '!!python/object/apply:os.system ["echo no"]',
])
def test_what_is_wrong_is_said_in_the_same_words(text):
    # They show the line, which the C parser's own do not.
    with pytest.raises(yaml.YAMLError) as theirs:
        yaml.safe_load(text)
    with pytest.raises(yaml.YAMLError) as ours:
        yaml_reader.safe_load(text)
    assert type(ours.value) is type(theirs.value)
    assert str(ours.value) == str(theirs.value)


def test_an_open_file_is_read_as_its_text():
    assert yaml_reader.safe_load(io.StringIO("a: [1, 2]")) == {"a": [1, 2]}


def test_it_reads_without_the_c_parser(monkeypatch):
    monkeypatch.setattr(yaml_reader, "_C_LOADER", None)
    assert yaml_reader.safe_load("a: [1, 2]") == {"a": [1, 2]}


def test_the_engine_reads_yaml_nowhere_else():
    # The scan of a pack and the conversation played from it have to see the same thing.
    package = Path(convsim_core.__file__).parent
    elsewhere = [
        path.relative_to(package).as_posix() for path in sorted(package.rglob("*.py"))
        if path.name != "yaml_reader.py" and re.search(r"yaml\.(?:safe_|full_|unsafe_)?load(?:_all)?\(", path.read_text(encoding="utf-8"))
    ]
    assert elsewhere == []
