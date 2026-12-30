# SPDX-License-Identifier: Apache-2.0
"""The rules reports the web tests draw are the ones the engine writes.

The brief, the conversation screen and the debrief draw what
``scenario_logic.public_view`` and ``scenario_logic.report`` send. Their
tests do not make those reports up: ``scripts/gen-logic-view-fixtures.py``
plays real scenarios through the engine and writes what it reported into
``apps/web/src/__tests__/fixtures/logicViews.ts``.

This test is what keeps that file honest. It plays the same conversations
again and fails when the file differs, so a change to a scenario's rules or to
what the engine reports cannot leave the web tests passing against a report
that is no longer sent. The other half is on the web side: the file types
every report as ``LogicView`` or ``LogicReport``, so a shape the screens'
types do not describe fails the type check there.
"""
from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPT = _REPO_ROOT / "scripts" / "gen-logic-view-fixtures.py"


def _generator():
    spec = importlib.util.spec_from_file_location("gen_logic_view_fixtures", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def generator():
    return _generator()


def test_the_fixture_file_is_what_the_engine_writes_today(generator):
    on_disk = generator.OUTPUT.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert on_disk == generator.render(), (
        "apps/web/src/__tests__/fixtures/logicViews.ts is out of date: "
        "run `python scripts/gen-logic-view-fixtures.py` and commit the result"
    )


def test_every_fixture_is_a_typed_constant(generator):
    text = generator.OUTPUT.read_text(encoding="utf-8")
    declared = re.findall(r"^export const (\w+): (LogicView|LogicReport) = ", text, re.M)
    expected = []
    for name in generator.PLAYS:
        expected += [(f"{name}View", "LogicView"), (f"{name}Report", "LogicReport")]
    assert declared == expected


@pytest.mark.parametrize("name", [
    "carStart", "carMid", "carDeal", "freelanceStart", "cafeMid", "interviewMid", "raiseWithdrawn",
])
def test_a_fixture_plays_and_reports_json(generator, name):
    played = generator.play(name)
    # What the screens are sent is plain JSON: nothing in it needs a custom encoder.
    assert json.loads(json.dumps(played)) == played
    assert played["view"]["summary"] == played["report"]["summary"]


def test_the_fixtures_cover_what_the_screens_draw(generator):
    """Each kind of thing a screen draws is in at least one fixture."""
    views = {name: generator.play(name) for name in generator.PLAYS}

    # A negotiation: both figures, and the one a deal was made at.
    mid = views["carMid"]["view"]["ledger"]
    assert (mid["npc_text"], mid["player_text"], mid["agreed_text"]) == ("$14,200", "$13,700", None)
    deal = views["carDeal"]
    assert deal["view"]["ledger"]["agreed_text"] == "$14,200"
    assert deal["view"]["outcome"]["ending"] == "success"
    assert deal["report"]["ledger"]["left_on_table_text"] == "$300"
    # A figure the scenario keeps back is in the report and never in the view.
    assert deal["report"]["ledger"]["limit_text"] == "$13,800"
    assert "13,800" not in json.dumps(deal["view"])
    assert "13,800" not in json.dumps(views["carStart"]["view"])

    # A payer who has put nothing up yet: said in words, never as "$0".
    nothing = views["freelanceStart"]
    assert nothing["view"]["ledger"]["npc_text"] == "Nothing yet"
    assert nothing["report"]["ledger"]["opening_text"] == "Nothing"
    assert nothing["report"]["ledger"]["position_text"] == "Nothing yet"
    assert "$0" not in json.dumps(nothing)

    # A bill.
    tab = views["cafeMid"]["view"]["tab"]
    assert [(item["label"], item["count"]) for item in tab["items"]] == [
        ("café con leche", 1), ("magdalena", 1),
    ]
    assert (tab["total_text"], tab["billed"]) == ("3,00 €", True)

    # Steps that are shown, and something that has to be done more than once.
    stage = views["interviewMid"]["view"]["stage"]
    assert (stage["index"], stage["total"], stage["label"]) == (2, 4, "A mistake")
    counted = [o for o in views["interviewMid"]["view"]["objectives"] if o["needed"] > 1]
    assert [(o["id"], o["count"], o["needed"], o["done"]) for o in counted] == [("gave_example", 2, 2, True)]

    # One move that ended it. It was hidden while the conversation ran.
    lost = views["raiseWithdrawn"]
    assert lost["view"]["outcome"]["ending"] == "failure"
    assert lost["view"]["outcome"]["failed_on"] == "Withdrew the ask"
    assert "backed_down" not in [o["id"] for o in lost["view"]["objectives"]]
    hidden = {m["id"]: m for m in lost["report"]["moves"] if m["hidden"]}
    assert hidden["backed_down"]["done"] is True
    assert len(lost["report"]["missing"]) == 3
