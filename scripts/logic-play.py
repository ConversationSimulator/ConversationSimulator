#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Play a scenario's ``logic`` block without a model.

    python scripts/logic-play.py SCENARIO.yaml                    # the rules, in words
    python scripts/logic-play.py SCENARIO.yaml "line" "line" ...  # play these player lines

With no lines, prints what the block says: the facts, the moves and how each
is found, the negotiation's ladder or the stages, and any line of the
scenario's own that would break its ruling.

With lines, plays them in order. For each it prints the engine's ruling (what
it read in the line, what it decided, the words the prompt would carry) and
the line the engine would say for it, which stands in for the model's reply.
Then the debrief's account of the whole conversation.

A move only the model can judge is never found here. Say that the model
reports it by ending the line with "##" and the move ids:

    "No. I can't lend it this time. ## said_no"

The character's reply can be given too, to see whether the engine would let it
through, with "=>":

    "I'll give you 13,000 => Tell you what, 13,500 and it's yours."

Needs PyYAML, and the engine from services/convsim-core (run it with that
project's interpreter, or from any Python that has PyYAML).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple

try:
    import yaml
except ImportError:  # pragma: no cover - only without PyYAML
    sys.stderr.write("logic-play needs PyYAML: pip install pyyaml\n")
    raise SystemExit(2)

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "services" / "convsim-core"))

from convsim_core.scenario_logic import (  # noqa: E402
    ANY_REPLY,
    LogicError,
    ScenarioLogic,
    begin_turn,
    brief_lines,
    check_reply,
    finish_turn,
    format_amount,
    initial_state,
    lint_lines,
    parse_logic,
    position_lines,
    public_view,
    repair_reply,
    report,
)


def _out(text: str = "") -> None:
    sys.stdout.write(text + "\n")


def _load(path: Path) -> Tuple[ScenarioLogic, dict, str]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise SystemExit(f"{path}: not a scenario file")
    raw = doc.get("logic")
    if raw is None:
        raise SystemExit(f"{path}: this scenario has no logic block")
    variables = list(((doc.get("state") or {}).get("variables") or {}).keys())
    try:
        logic = parse_logic(raw, variables=variables)
    except LogicError as error:
        raise SystemExit(f"{path}: {error}")
    assert logic is not None
    npc_name = ""
    ref = (doc.get("npc") or {}).get("ref")
    if isinstance(ref, str):
        npc_path = (path.parent / ref).resolve()
        if npc_path.is_file():
            npc = yaml.safe_load(npc_path.read_text(encoding="utf-8")) or {}
            npc_name = str(npc.get("display_name") or "")
    return logic, doc, npc_name


def _some(phrases: Sequence[str], count: int) -> str:
    """The first few of ``phrases``, a long one cut short: one that stands for many runs to a line of choices."""
    shown = ", ".join(f'"{p if len(p) <= 60 else p[:57] + "..."}"' for p in phrases[:count])
    return shown + (f" and {len(phrases) - count} more" if len(phrases) > count else "")


def _how_found(move: Any) -> str:
    parts: List[str] = []
    if move.cited_price:
        parts.append("code: gives a price as somebody else's, better for the player than the character's own")
    if move.phrases:
        guards = " (not after a 'not')" if move.unless_negated else ""
        if move.unless_asked:
            guards += " (not in a question)"
        if move.unless_fact_asked:
            guards += " (not in a question about the facts)"
        if move.unless_followed:
            guards += " (only as the last words of the line)"
        if move.unless_others:
            guards += " (not of somebody else)"
        if move.without:
            guards += f" (not with: {_some(move.without, 4)})"
        also = f" along with {_some(move.also, 4)}" if move.also else ""
        figure = " and a price" if move.cited_price else f" and a figure ({move.number})" if move.both else ""
        parts.append(f"code: says {_some(move.phrases, 6)}{also}{figure}{guards}")
    if move.number and not move.both:
        parts.append(f"code: names a figure ({move.number})")
    if move.by_order:
        parts.append("code: orders an item that counts as it")
    if move.question:
        parts.append("code: asks a question")
    if move.yes_to:
        parts.append(f"code: says yes to {_some(move.yes_to, 4)}")
    if move.no_to:
        parts.append(f"code: says no to {_some(move.no_to, 4)}")
    if move.by_model:
        parts.append(f"model: {move.description}")
    return "; ".join(parts)


def describe(logic: ScenarioLogic, doc: dict, npc_name: str) -> None:
    who = npc_name or "The character"
    _out(f"{doc.get('title') or doc.get('scenario_id')}")
    _out(f"  {logic.summary}")
    if logic.facts:
        _out("\nFacts")
        for fact in logic.facts:
            text = format_amount(float(fact.value), fact.unit) if fact.is_number else str(fact.value)
            tag = "" if fact.public else ("  [private, character may say it]" if fact.sayable else "  [private]")
            _out(f"  {fact.label}: {text}{tag}")
    if logic.moves:
        _out("\nMoves that count")
        for move in logic.moves:
            hidden = "" if move.public else "  [hidden until the debrief]"
            _out(f"  {move.label} ({move.id}){hidden}")
            _out(f"      {_how_found(move)}")
    neg = logic.negotiation
    if neg is not None:
        def fmt(value: float) -> str:
            return format_amount(value, neg.unit)

        _out(f"\nNegotiation over the {neg.label} (the player wants it {neg.player_wants})")
        _out(f"  {who} opens at {fmt(neg.opening)}")
        if neg.ladder:
            _out("  concedes, one step per earned push: " + ", then ".join(fmt(v) for v in neg.ladder))
        _out("  a step is earned by: " + ", ".join(neg.concede_on))
        _out(f"  an offer must improve by at least {format_amount(neg.min_raise, 'usd' if neg.unit.startswith('usd') else neg.unit)} to count as new")
        if neg.lowball is not None:
            _out(f"  lowball: an offer past {fmt(neg.lowball)} earns nothing")
        if neg.final is not None:
            note = f", {neg.final.note}" if neg.final.note else ""
            terms = " (the terms are what buy it)" if neg.final.conditional else ""
            _out(f"  last offer: {fmt(neg.final.value)}{note}{terms}; brought out by: " + ", ".join(neg.final.on))
        if neg.limit is not None:
            _out(f"  limit, never crossed and never said: {fmt(neg.limit)}")
        if neg.target is not None:
            _out(f"  the player's target: {fmt(neg.target)}")
        if neg.span is not None:
            _out(
                f"  the range both sides argue from: {fmt(neg.span[0])} to {fmt(neg.span[1])}"
                " (a reply that puts a figure on the wrong side of it is refused)"
            )
        for tier in neg.tiers:
            bound = f"at {fmt(tier.at_or_better)} or better" if tier.at_or_better is not None else "any other deal"
            _out(f"  outcome, {bound}: {tier.label} ({tier.ending})")
        for name, formula in neg.meters.items():
            _out(f"  the engine sets the meter {name} ({formula})")
    if logic.stages:
        _out("\nStages" + ("  (shown to the player)" if logic.show_stages else "  (found out by the player; shown in the debrief)"))
        for index, stage in enumerate(logic.stages, 1):
            _out(f"  {index}. {stage.label} ({stage.id})")
            _out(f"      does: {stage.instruction}")
            if stage.follow_up:
                _out(f"      then: {stage.follow_up}")
            ways = [m for m in stage.advance_on if m != ANY_REPLY]
            if ANY_REPLY in stage.advance_on:
                ways.append(
                    "the player's next line" if stage.after_replies == 1
                    else f"the player's line after {stage.after_replies} replies"
                )
            _out("      completed by: " + ", or ".join(ways) + (" (also if made earlier)" if stage.counts_earlier else ""))
            if stage.needs:
                _out("      only after: " + ", ".join(
                    r.move + (f" x{r.at_least}" if r.at_least > 1 else "") for r in stage.needs
                ))
                if stage.unmet:
                    _out(f"      until then: {stage.unmet}")
            if stage.withhold:
                _out("      does not grant: " + ", ".join(f'"{p}"' for p in stage.withhold))
            if stage.never_says:
                _out("      never says: " + ", ".join(f'"{p}"' for p in stage.never_says))
            if stage.ends:
                _out(f"      completing it ends the conversation: {stage.ends}")
    if logic.success_requires:
        _out("\nA success needs: " + ", ".join(
            r.move + (f" x{r.at_least}" if r.at_least > 1 else "") for r in logic.success_requires
        ))
    if logic.fail_on:
        _out("Ends in failure on: " + ", ".join(
            r.move + (f" x{r.at_least}" if r.at_least > 1 else "") for r in logic.fail_on
        ))
    if logic.numbers is not None:
        guard = logic.numbers
        what = []
        if guard.strict_money:
            what.append("every amount of money")
        if guard.percent:
            what.append("every percentage")
        if guard.check_range is not None:
            what.append(f"figures from {guard.check_range[0]:g} to {guard.check_range[1]:g}")
        _out("\nFigures checked in the character's lines: " + ", ".join(what))
    if logic.explain:
        _out("\nThe rules, as the debrief gives them")
        for line in logic.explain:
            _out(f"  - {line}")
    told = brief_lines(logic)
    if told:
        _out("\nWhat the model is told, once")
        for line in told:
            _out(f"  {line}")
    problems = lint_lines(logic)
    _out("")
    if problems:
        _out("Lines of the scenario's own that break their ruling:")
        for problem in problems:
            _out(f"  ! {problem}")
    else:
        _out("Every line of the scenario's own obeys its ruling.")


def _split(line: str) -> Tuple[str, List[str], Optional[str]]:
    """A command-line turn as (player line, moves the model reports, the reply to test)."""
    reply: Optional[str] = None
    if "=>" in line:
        line, reply = (part.strip() for part in line.split("=>", 1))
    moves: List[str] = []
    if "##" in line:
        line, tail = line.split("##", 1)
        moves = [m for m in tail.replace(",", " ").split() if m]
    return line.strip(), moves, reply


def play(logic: ScenarioLogic, npc_name: str, turns: List[str]) -> int:
    who = npc_name or "Character"
    state = initial_state(logic)
    known = {m.id for m in logic.model_moves}
    for number, raw in enumerate(turns, 1):
        line, moves, given = _split(raw)
        unknown = [m for m in moves if m not in known]
        if unknown:
            raise SystemExit(
                f"turn {number}: {', '.join(unknown)} is not a move the model reports in this scenario"
                + (f" (it reports: {', '.join(sorted(known))})" if known else "")
            )
        _out(f"--- Turn {number}")
        for standing in position_lines(logic, state):
            _out(f"  [state]  {standing}")
        _out(f"  You: {line}")
        ruling = begin_turn(logic, state, line, number)
        if ruling.moves:
            _out("  [found]  " + ", ".join(ruling.moves))
        for text in ruling.lines:
            _out(f"  [ruling] {text}")
        reply = ruling.fallback
        if given is not None:
            problem = check_reply(logic, ruling, given, complete=True)
            if problem is None:
                reply = given
                _out("  [check]  the reply obeys the ruling")
            else:
                reply = repair_reply(logic, ruling, given) or ruling.fallback
                _out(f"  [check]  REFUSED: {problem}")
                _out(f"  [check]  written: {given}")
        _out(f"  {who}: {reply or '(the model writes this reply; the ruling gives it no line of its own)'}")
        result = finish_turn(logic, state, ruling, reply or "", moves)
        state = result.state
        if moves:
            _out("  [model]  reports " + ", ".join(moves))
        for name, value in result.variables.items():
            _out(f"  [meter]  {name} = {value}")
        if result.ending:
            outcome = state.outcome or {}
            _out(f"  [ends]   {result.ending}: {outcome.get('label') or ''}".rstrip())
            break
    _out("")
    _out("=== How this was decided")
    summary = report(logic, state, npc_name)
    for item in summary["explain"]:
        _out(f"  - {item}")
    for stage in summary["stages"]:
        mark = "done" if stage["completed"] else ("reached" if stage["reached"] else "not reached")
        _out(f"  stage: {stage['label']} [{mark}]  {stage['how']}")
    for row in summary.get("stage_rows") or []:
        if row["text"]:
            _out(f"  turn {row['turn']}: {row['text']}")
    ledger = summary["ledger"]
    if ledger:
        for row in ledger["rows"]:
            _out(f"  turn {row['turn']}: {row['text']}")
        _out(f"  {ledger['verdict']}")
    done = [m["label"] for m in summary["moves"] if m["done"]]
    if done:
        _out("  done: " + "; ".join(done))
    if summary["missing"]:
        _out("  still missing for a success: " + "; ".join(summary["missing"]))
    outcome = summary["outcome"]
    if outcome:
        extra = f" Missing: {'; '.join(outcome['missing'])}." if outcome.get("missing") else ""
        _out(f"  outcome: {outcome.get('label')} ({outcome.get('ending')}).{extra}")
    else:
        view = public_view(logic, state)
        if view["stage"]:
            _out(f"  the conversation is in stage {view['stage']['index']} of {view['stage']['total']}: {view['stage']['label']}")
        _out("  no ending yet")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Play a scenario's logic block without a model.",
        epilog='End a line with "## move_id" for a move the model would report, '
               'and add "=> text" to test a reply of the character\'s.',
    )
    parser.add_argument("scenario", type=Path, help="a scenario YAML file with a logic block")
    parser.add_argument("lines", nargs="*", help="the player's lines, in order")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    logic, doc, npc_name = _load(args.scenario)
    if not args.lines:
        describe(logic, doc, npc_name)
        return 0
    return play(logic, npc_name, list(args.lines))


if __name__ == "__main__":
    raise SystemExit(main())
