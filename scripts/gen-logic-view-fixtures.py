#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Write the rules reports the web tests draw, from the engine itself.

    python scripts/gen-logic-view-fixtures.py           # rewrite the file
    python scripts/gen-logic-view-fixtures.py --check   # exit 1 if it is out of date

The screens that show a scenario's rules (the brief, the conversation, the
debrief) draw two reports the engine writes: ``public_view`` while the
conversation runs and ``report`` after it. A test that made those reports up
by hand would keep passing after the engine changed what it sends.

So the reports the web tests use are not written by hand. This script plays a
few real scenarios through the engine with scripted lines, the same way
``scripts/logic-play.py`` does, and writes what the engine reported into
``apps/web/src/__tests__/fixtures/logicViews.ts`` as typed constants. Two
things then hold the two sides together:

  * ``tests/test_logic_view_fixtures.py`` in convsim-core fails when the file
    is not what this script writes today, so an engine change cannot leave the
    web tests drawing yesterday's report;
  * the file declares each constant as ``LogicView`` or ``LogicReport``, so the
    web type check fails when the engine sends a shape the screens' types do
    not describe.

No model runs: the reply to each line is the scenario's own fallback line, or
a placeholder, and a move only the model can judge is named after ``##`` as
in logic-play.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "services" / "convsim-core"))

from convsim_core.scenario_logic import (  # noqa: E402
    ScenarioLogic,
    begin_turn,
    finish_turn,
    initial_state,
    parse_logic,
    public_view,
    report,
)

OUTPUT = REPO_ROOT / "apps" / "web" / "src" / "__tests__" / "fixtures" / "logicViews.ts"

_NEGOTIATION = "packs/official/everyday-negotiation/scenarios"
_DIFFICULT = "packs/official/difficult-conversations/scenarios"
_INTERVIEW = "packs/official/job-interview-basic/scenarios"
_CAFE = "packs/official/language-cafe/scenarios"

#: name -> (scenario file, the character's name, the player's lines in order).
#: ``line ## move`` has the model report a move, as in scripts/logic-play.py.
PLAYS: Dict[str, Tuple[str, str, List[str]]] = {
    # A negotiation before anything is said: what the brief shows.
    "carStart": (f"{_NEGOTIATION}/used_car_negotiation.yaml", "Ray", []),
    # Three turns in: two reasons used, both figures on the table.
    "carMid": (
        f"{_NEGOTIATION}/used_car_negotiation.yaml",
        "Ray",
        [
            "I can do 12,000.",
            "How about 13,500? Two comparable Civics are listed at 13,900.",
            "I can pay cash today at 13,700.",
        ],
    ),
    # A deal that left money on the table.
    "carDeal": (
        f"{_NEGOTIATION}/used_car_negotiation.yaml",
        "Ray",
        [
            "I can do 12,000.",
            "How about 13,500? Two comparable Civics are listed at 13,900.",
            "I can pay cash today at 13,700.",
            "OK, 14,200. Deal.",
        ],
    ),
    # A payer who has offered nothing yet (the client, for extra work).
    "freelanceStart": (f"{_NEGOTIATION}/freelance_scope_negotiation.yaml", "Morgan", []),
    # A menu and a bill.
    "cafeMid": (
        f"{_CAFE}/spanish_coffee.yaml",
        "Rosa",
        ["Hola, buenos días.", "Un café con leche y una magdalena, por favor.", "¿Cuánto es?"],
    ),
    # A conversation that shows its steps, part-way through.
    "interviewMid": (
        f"{_INTERVIEW}/behavioral_interview.yaml",
        "Dana",
        [
            "Last spring our launch slipped and I rebuilt the plan in two days; we shipped on time."
            " ## gave_example",
            "I once shipped a bug because I skipped review. I owned it and fixed the process."
            " ## owned_mistake gave_example",
        ],
    ),
    # One move that ended it, and everything still missing.
    "raiseWithdrawn": (
        f"{_DIFFICULT}/ask_for_raise.yaml",
        "Diane",
        ["I think I deserve more.", "Actually, never mind. Forget I asked. ## backed_down"],
    ),
}


def _load(path: Path) -> ScenarioLogic:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    state = doc.get("state") if isinstance(doc.get("state"), dict) else {}
    variables = state.get("variables") or doc.get("state_variables") or {}
    return parse_logic(doc["logic"], variables=list(variables) if isinstance(variables, dict) else [])


def _split(raw: str) -> Tuple[str, List[str]]:
    line, _, tail = raw.partition("##")
    return line.strip(), [m for m in tail.replace(",", " ").split() if m]


def play(name: str) -> Dict[str, Any]:
    """What the engine reports for one scripted conversation: the view and the report."""
    rel_path, npc_name, lines = PLAYS[name]
    logic = _load(REPO_ROOT / rel_path)
    known = {move.id for move in logic.model_moves}
    state = initial_state(logic)
    for number, raw in enumerate(lines, 1):
        line, moves = _split(raw)
        unknown = [m for m in moves if m not in known]
        if unknown:
            raise SystemExit(f"{name}, turn {number}: the model does not report {', '.join(unknown)}")
        ruling = begin_turn(logic, state, line, number)
        result = finish_turn(logic, state, ruling, ruling.fallback or "", moves)
        state = result.state
        if result.ending:
            break
    return {"view": public_view(logic, state), "report": report(logic, state, npc_name)}


_HEADER = """\
// SPDX-License-Identifier: Apache-2.0
//
// GENERATED by scripts/gen-logic-view-fixtures.py. Do not edit by hand.
//
// What the rules engine really reports for a few scripted conversations: the
// view the brief and the conversation screen draw, and the report the debrief
// draws. They are produced by playing the official scenarios through
// convsim-core's scenario_logic, not written for the tests, and
// services/convsim-core/tests/test_logic_view_fixtures.py fails when this
// file is not what the engine writes today. The type annotations are the
// other half of the check: a shape the engine sends that `LogicView` or
// `LogicReport` does not describe fails the web type check.
//
// To refresh after changing a scenario's rules or the engine's reports:
//
//     python scripts/gen-logic-view-fixtures.py
import type { LogicReport, LogicView } from '@convsim/shared'
"""


def render() -> str:
    """The whole fixture file as text."""
    parts = [_HEADER]
    for name in PLAYS:
        played = play(name)
        for kind, type_name in (("view", "LogicView"), ("report", "LogicReport")):
            body = json.dumps(played[kind], indent=2, ensure_ascii=False)
            const = f"{name}{kind[:1].upper()}{kind[1:]}"
            parts.append(f"\nexport const {const}: {type_name} = {body}\n")
    return "".join(parts)


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if the file is out of date")
    args = parser.parse_args(argv)
    text = render()
    if args.check:
        current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
        if current.replace("\r\n", "\n") != text:
            print(f"{OUTPUT.relative_to(REPO_ROOT)} is out of date: run scripts/gen-logic-view-fixtures.py")
            return 1
        print(f"{OUTPUT.relative_to(REPO_ROOT)} is up to date")
        return 0
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUTPUT.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
