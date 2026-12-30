# SPDX-License-Identifier: Apache-2.0
"""The parts CI runs side by side are, together, the whole suite (see parts.py)."""
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from tests import parts

SERVICE_DIR = parts.TESTS_DIR.parent
CI_WORKFLOW = SERVICE_DIR.parents[1] / ".github" / "workflows" / "ci.yml"


def _names():
    return parts.test_files(parts.TESTS_DIR, ["test_*.py", "*_test.py"])


@pytest.mark.parametrize("total", [1, 2, 3, 4, 7])
def test_every_file_is_in_one_part_and_no_part_is_empty(total):
    chosen = parts.split(_names(), total)
    assert sorted(chosen) == sorted(_names())
    assert set(chosen.values()) == set(range(1, total + 1))


def test_a_new_file_gets_a_part_without_being_listed():
    assert "test_brand_new.py" not in parts.SECONDS
    assert parts.split([*_names(), "test_brand_new.py"], 4)["test_brand_new.py"] in {1, 2, 3, 4}


def test_the_order_files_are_found_in_does_not_matter():
    assert parts.split(_names(), 4) == parts.split(reversed(_names()), 4)


@pytest.mark.parametrize("value", ["", "2", "0/4", "5/4", "1/0", "a/4", "1/4/2", "-1/4"])
def test_a_part_that_does_not_exist_is_refused(value):
    with pytest.raises(pytest.UsageError):
        parts.parse_part(value)


def test_pytest_collects_each_test_in_exactly_one_part(tmp_path):
    """The real option, in a small suite with one file the split cannot see."""
    tests = tmp_path / "tests"
    (tests / "deeper").mkdir(parents=True)
    (tests / "__init__.py").touch()
    (tests / "deeper" / "__init__.py").touch()
    (tests / "parts.py").write_text(Path(parts.__file__).read_text("utf-8"), "utf-8")
    (tests / "conftest.py").write_text(
        "from tests.parts import (  # noqa: F401\n"
        "    pytest_addoption, pytest_configure, pytest_ignore_collect, pytest_report_header,\n"
        ")\n",
        "utf-8",
    )
    for name in ("test_a", "test_b", "test_c", "deeper/test_d"):
        (tests / f"{name}.py").write_text("def test_one(): pass\ndef test_two(): pass\n", "utf-8")
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "test_unseen.py").write_text("def test_it(): pass\n", "utf-8")
    (tmp_path / "pytest.ini").write_text("[pytest]\ntestpaths = tests elsewhere\n", "utf-8")

    def collect(*args):
        run = subprocess.run(
            [sys.executable, "-m", "pytest", "--collect-only", "-q", *args],
            cwd=tmp_path, capture_output=True, text=True, timeout=120,
        )
        assert run.returncode == 0, run.stdout + run.stderr
        return [line for line in run.stdout.splitlines() if "::" in line]

    whole = collect()
    halves = [collect("--part=1/2"), collect("--part=2/2")]
    unseen = "elsewhere/test_unseen.py::test_it"
    assert len(whole) == 9
    assert all(unseen in half for half in halves)
    assert sorted([*halves[0], *halves[1]]) == sorted([*whole, unseen])


def test_ci_runs_every_part():
    job = yaml.safe_load(CI_WORKFLOW.read_text("utf-8"))["jobs"]["backend"]
    numbers = job["strategy"]["matrix"]["part"]
    assert numbers == list(range(1, len(numbers) + 1))
    commands = "\n".join(step.get("run", "") for step in job["steps"])
    assert re.search(r'^python -m pytest "--part=\$PART"$', commands, re.M)
    assert job["env"]["PART"] == "${{ matrix.part }}/${{ strategy.job-total }}"
