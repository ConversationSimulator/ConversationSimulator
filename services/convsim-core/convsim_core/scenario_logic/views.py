# SPDX-License-Identifier: Apache-2.0
"""What the logic says to each audience.

Three readers, three amounts of truth:

  the model    ``brief_lines`` (once, in the system prompt) and
               ``position_lines`` (each turn, before the player's line). The
               public facts, the rules of procedure, the figure on the table,
               what the player has done so far. Never a private figure, never
               a step or a stage still to come. The stage being played comes
               with the turn's ruling, which the engine writes once it has
               read the player's line.
  the player,  ``public_view``: the facts on the brief, the objectives ticked
  during       off as they are met, the two figures on the table. Nothing
               hidden: no private fact, no hidden move, and the stage only
               where the scenario chooses to show it.
  the player,  ``report``: everything. The rules in plain words, each turn's
  afterwards   ruling and why, the moves found and when, the private figures,
               and what was there to be had. This is the debrief's "How this
               was decided".

Lines for the model are plain strings, one instruction each. A line that
starts with "- " is an item under the line before it. The prompt composer
frames them and collapses each to one line, so nothing authored in a scenario
can break out of its layer.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .amounts import format_amount, same
from .engine import (
    ACCEPT,
    COUNTER,
    FINAL,
    HOLD_FINAL,
    LOWBALL,
    WHY_ACCEPTED_PLAIN,
    WHY_ASK_DEAL,
    WHY_ACCEPTED_WORDS,
    WHY_BACKWARD,
    WHY_BETWEEN,
    WHY_FIRST_OFFER,
    WHY_MET,
    WHY_NAMED,
    WHY_NEW_REASON,
    WHY_NO_TERMS,
    WHY_NO_ROOM,
    WHY_OVERBID,
    WHY_REPEAT,
    WHY_TERMS,
    WHY_WHICH,
    LogicState,
    initial_state,
    missing_requirements,
)
from .model import ANY_REPLY, OFFER, Fact, ScenarioLogic
from .no_answer import ASKS_BACK, BREAKS_OFF, GREETS, THINKS


def _fact_text(fact: Fact) -> str:
    if fact.is_number:
        return format_amount(float(fact.value), fact.unit)
    return str(fact.value)


# ---------------------------------------------------------------------------
# For the model
# ---------------------------------------------------------------------------


def brief_lines(logic: ScenarioLogic) -> List[str]:
    """The constant part: how the conversation is decided, for the system prompt.

    [] when there is nothing the model needs to be told (a scenario whose
    logic is only moves that code finds).
    """
    lines: List[str] = []
    # A public fact the character may not say is the player's own (a budget,
    # a target): it is on the brief and stays out of the prompt.
    public = [f for f in logic.facts if f.public and f.sayable]
    told = [f for f in logic.facts if not f.public and f.sayable]
    neg = logic.negotiation
    if public or told:
        lines.append("Facts of this conversation. They are fixed: never contradict or change them.")
        for fact in public:
            lines.append(f"- {fact.label}: {_fact_text(fact)}")
        for fact in told:
            lines.append(f"- {fact.label} (you know this; the player does not): {_fact_text(fact)}")
    if neg is not None:
        lines.append(
            f"The {neg.label} is being negotiated, and the simulator keeps the numbers, not you."
        )
        if neg.pays:
            # The one who is paid needs no telling. The one who pays, told of
            # "your fee", soon speaks as if it were the one earning it.
            lines.append(
                f"- You are the one who pays it, and {neg.player_party} is the one who is paid. Offer to "
                f"pay a figure; never speak as if you were charging it, or doing the work it pays for."
            )
        lines.append(
            f"- Just before the player's line each turn comes a RULING. It states what {neg.player_party} "
            + (
                "asks for in that line, how it compares with your offer, and the one move you make."
                if neg.pays else
                f"offers in that line, how it compares with your {neg.label}, and the one move you make."
            )
        )
        lines.append(
            f"- Offer or agree to a {neg.label} only if the RULING gives it to you. Never work one "
            "out yourself, and never round, split or average figures."
        )
        lines.append("- Agree to a deal only when the RULING says ACCEPT.")
        lines.append("- Follow the RULING in character. Never mention it or the simulator.")
    elif logic.numbers is not None:
        if public or told:
            lines.append(
                "Amounts: state only the figures listed above, or one the player has said. "
                "Never invent an amount."
            )
        else:
            # Nothing is listed above for "the figures listed above" to mean.
            lines.append(
                "Amounts: you have no figure of your own to give. State one only if the "
                "player has said it. Never invent an amount."
            )
    if logic.stages:
        lines.append(
            "This conversation moves through set stages, and the simulator keeps track of them, not you."
        )
        lines.append(
            "- Just before the player's line each turn comes a RULING. It names the stage you are "
            "in and what you do in it."
        )
        lines.append(
            "- Play that stage and no other. Do not skip ahead, do not go back, and do not end "
            "the conversation unless the RULING says it is the last line."
        )
        lines.append("- Follow the RULING in character. Never mention it, the stages or the simulator.")
    if logic.npc_rules:
        lines.append("Rules you hold to:")
        lines.extend(f"- {rule}" for rule in logic.npc_rules)
    reported = logic.model_moves
    if reported:
        lines.append(
            "In player_moves, mark each of these true only if the player's LATEST line does it, "
            "judged by its definition here. Most lines do none of them: then mark every one false."
        )
        lines.extend(f"- {move.id}: {move.description}" for move in reported)
    return lines


def position_lines(logic: ScenarioLogic, state: LogicState) -> List[str]:
    """Where things stand before the player speaks, for the user turn.

    Everything here is known as soon as the previous turn commits, so it sits
    ahead of the player's line and the engine can read it early.
    """
    lines: List[str] = []
    neg = logic.negotiation
    if neg is not None and state.position is not None:
        if neg.stance and state.agreed is None:
            lines.append(neg.stance)
        standing = format_amount(state.position, neg.unit)
        on_table = "What you have offered to pay" if neg.pays else f"Your {neg.label} on the table"
        if state.agreed is not None:
            lines.append(f"The deal is made at {format_amount(state.agreed, neg.unit)}. Do not reopen it.")
        elif state.final_offered:
            terms = f", {neg.final.note}" if neg.final is not None and neg.final.note else ""
            lines.append(f"{on_table}: {standing}{terms}. It is your final offer.")
            if state.plain_position is not None and neg.final is not None and neg.final.conditional:
                lines.append(
                    f"Without those terms your {'offer' if neg.pays else neg.label} is "
                    f"{format_amount(state.plain_position, neg.unit)}. That offer stands too."
                )
        elif neg.nothing_yet(state.position):
            lines.append(f"You have put no {neg.label} on the table yet.")
        else:
            lines.append(f"{on_table}: {standing}.")
        if state.last_offer is not None and state.agreed is None:
            party = neg.player_party
            lines.append(
                f"{party[:1].upper() + party[1:]}'s last {'ask' if neg.pays else 'offer'}: "
                f"{format_amount(state.last_offer, neg.unit)}."
                + (
                    " You have come to it: all that is left is their yes."
                    if abs(state.last_offer - state.position) < 0.005 and not state.final_offered else ""
                )
            )
    # The stage is not named here: the player's next line may complete it,
    # and the ruling, written once that line is read, says which one to play.
    done = [m.label for m in logic.moves if state.count(m.id) > 0]
    if done:
        lines.append("Done by the player so far: " + "; ".join(done) + ".")
    return lines


def _lower_first(text: str) -> str:
    """``text`` with a lower-case first letter, unless it opens with an acronym."""
    first = text.split(" ", 1)[0]
    if len(first) > 1 and first.isupper():
        return text
    return text[:1].lower() + text[1:]


# ---------------------------------------------------------------------------
# For the player
# ---------------------------------------------------------------------------


def public_facts(logic: ScenarioLogic) -> List[Dict[str, Any]]:
    """The facts the brief shows before the conversation starts."""
    return [
        {"id": f.id, "label": f.label, "text": _fact_text(f)}
        for f in logic.facts if f.public
    ]


def times_needed(logic: ScenarioLogic, move_id: str) -> int:
    """How often the scenario asks for a move: 0 when nothing depends on it."""
    counts = [r.at_least for r in logic.success_requires if r.move == move_id]
    for stage in logic.stages:
        counts.extend(r.at_least for r in stage.needs if r.move == move_id)
    return max(counts, default=0)


def public_view(logic: ScenarioLogic, state: Optional[LogicState] = None) -> Dict[str, Any]:
    """What the brief and the conversation screen may show.

    No private figure and no hidden move. The stage only when the scenario
    shows its stages (``show_stages``): otherwise a character's pattern is
    for the player to find out. With no ``state``, the view of a conversation
    that has not started.
    """
    state = state if state is not None else initial_state(logic)
    view: Dict[str, Any] = {
        "summary": logic.summary,
        "facts": public_facts(logic),
        "objectives": [
            {
                "id": m.id,
                "label": m.label,
                # Done once it has been made as often as the scenario asks.
                "done": state.count(m.id) >= max(1, times_needed(logic, m.id)),
                "count": state.count(m.id),
                "needed": max(1, times_needed(logic, m.id)),
                "required": times_needed(logic, m.id) > 0,
            }
            for m in logic.public_moves
        ],
        "ledger": None,
        "stage": None,
        "outcome": None,
    }
    if logic.stages and logic.show_stages:
        index = max(0, min(state.stage, len(logic.stages) - 1))
        view["stage"] = {
            "index": index + 1,
            "total": len(logic.stages),
            "label": logic.stages[index].label,
            "done": state.stages_done,
            "steps": [stage.label for stage in logic.stages],
        }
    neg = logic.negotiation
    if neg is not None:
        position = state.position if state.position is not None else neg.opening
        view["ledger"] = {
            "label": neg.label,
            "unit": neg.unit,
            "player_wants": neg.player_wants,
            "npc_figure": position,
            "npc_text": "Nothing yet" if neg.nothing_yet(position) else format_amount(position, neg.unit),
            "npc_final": state.final_offered,
            "player_figure": state.last_offer,
            "player_text": (
                format_amount(state.last_offer, neg.unit) if state.last_offer is not None else None
            ),
            "target_figure": neg.target,
            "target_text": format_amount(neg.target, neg.unit) if neg.target is not None else None,
            "agreed_figure": state.agreed,
            "agreed_text": (
                format_amount(state.agreed, neg.unit) if state.agreed is not None else None
            ),
        }
    if logic.order is not None:
        view["tab"] = tab_view(logic, state)
    if state.outcome is not None:
        view["outcome"] = {
            "id": state.outcome.get("id"),
            "label": state.outcome.get("label"),
            "text": state.outcome.get("text") or "",
            "ending": state.outcome.get("ending"),
            # Why a verdict went against the player, once it has: the moves
            # still missing, or the one that ended it.
            "missing": list(state.outcome.get("missing") or []),
            "failed_on": state.outcome.get("failed_on"),
        }
    return view


def tab_view(logic: ScenarioLogic, state: LogicState) -> Dict[str, Any]:
    """The bill the engine keeps: the menu, what is on the bill, what it comes to."""
    order = logic.order
    assert order is not None
    unit = order.unit
    return {
        "unit": unit,
        "menu": [
            {"id": item.id, "label": item.label, "price_text": format_amount(item.price, unit)}
            for item in order.items
        ],
        "items": [
            {
                "id": item.id,
                "label": item.label,
                "count": state.tab[item.id],
                "amount_text": format_amount(item.price * state.tab[item.id], unit),
            }
            for item in order.items if state.tab.get(item.id)
        ],
        "total_text": format_amount(order.total(state.tab), unit) if state.tab else None,
        # Whether the character has been asked for the total, and given it.
        "billed": state.billed,
    }


def _row_text(logic: ScenarioLogic, row: Dict[str, Any], who: str) -> str:
    """One turn of a negotiation in a sentence: what was offered, what it earned, and why."""
    neg = logic.negotiation
    assert neg is not None
    kind, why = row.get("ruling"), row.get("why")
    offer, position = row.get("offer"), row.get("position")
    said = format_amount(float(offer), neg.unit) if isinstance(offer, (int, float)) else None
    stands = format_amount(float(position), neg.unit) if isinstance(position, (int, float)) else ""
    named = row.get("named")
    if isinstance(named, (int, float)):
        # A figure that came up without being offered: said first, then what
        # the turn was ruled on without it.
        mentioned = format_amount(float(named), neg.unit)
        doing = "offering" if neg.player_wants == "lower" else "asking for"
        total = row.get("named_total")
        if isinstance(total, (int, float)) and neg.on_top_of is not None and not row.get("attached"):
            # "6,300 for all eight pages", on a contract for 4,800.
            came_to = (
                f"You named {format_amount(float(total), neg.unit)} in all, which is {mentioned} on top of the "
                f"{format_amount(neg.on_top_of, neg.unit)} already agreed."
            )
            if why != WHY_NAMED:
                return f"{came_to} {_row_text(logic, {k: v for k, v in row.items() if k != 'named'}, who)}"
            return f"{came_to} " + (
                f"{who} asked whether you were {doing} that, and nothing else changed."
                if row.get("asked_offer") is not None else "Nothing changed."
            )
        if row.get("attached"):
            asked = (
                f"{who} asked whether that was the {neg.label} on its own, and nothing else changed."
                if row.get("asked_offer") is not None else "Nothing changed."
            )
            return f"You named {mentioned} with something more attached to it, and no deal is closed on that. {asked}"
        if why == WHY_NAMED:
            asked = (
                f"{who} asked whether you were {doing} it, and nothing else changed."
                if row.get("asked_offer") is not None else "Nothing changed."
            )
            return f"You mentioned {mentioned} without plainly {doing} it, which is not an offer. {asked}"
        rest = _row_text(logic, {k: v for k, v in row.items() if k != "named"}, who)
        return f"You mentioned {mentioned} without plainly {doing} it, which is not an offer. {rest}"
    if row.get("offer_how") == "confirmed" and said:
        rest = _row_text(logic, {k: v for k, v in row.items() if k != "offer_how"}, who)
        return f"{who} had asked whether {said} was your offer, and you said yes. {rest}"
    moved = "came down" if neg.player_wants == "lower" else "came up"
    # A payer who opens at nothing has no figure to stay at.
    nothing = isinstance(position, (int, float)) and neg.nothing_yet(float(position))
    stayed = f"{who} still offered nothing" if nothing else f"{who} stayed at {stands}"
    reason = ""
    earned_by = row.get("earned_by")
    if isinstance(earned_by, str) and earned_by != OFFER:
        move = logic.move(earned_by)
        reason = _lower_first(move.label) if move else earned_by
    note = f", {neg.final.note}" if neg.final is not None and neg.final.note else ""
    terms = note if row.get("with_terms") else ""
    if kind == ACCEPT:
        if row.get("answered_deal"):
            if nothing:
                return f"{who} had asked whether that was a yes at no extra cost, and you said yes."
            close = "," if terms else ""
            return f"{who} had asked whether {stands}{terms}{close} was a deal, and you said yes."
        if why == WHY_ACCEPTED_PLAIN:
            return f"You took {stands}, without the terms of {who}'s last offer."
        if nothing:
            return "You agreed to it for nothing more."
        if why == WHY_ACCEPTED_WORDS or row.get("took_standing"):
            return f"You accepted {stands}{terms}."
        return f"You offered {said}{terms}. {who} would have gone at least that far, and took it."
    if kind == LOWBALL:
        standing = row.get("plain")
        if isinstance(standing, (int, float)):
            # Both offers stood, and the last one is not said without its terms.
            stayed = (
                f"{who}'s two offers stood: {stands}{note}, or "
                f"{format_amount(float(standing), neg.unit)} without those terms"
            )
        return (
            f"You offered {said}: too far out for {who} to treat as serious. "
            f"Nothing said that turn earned a step; {stayed}."
        )
    if kind in (COUNTER, FINAL):
        if row.get("said") is False:
            return f"A step to {stands} was earned but never said out loud, so it did not count."
        last = "the last offer, " if kind == FINAL else ""
        if kind == FINAL:
            stands = f"{stands}{note}"
        # A step that would have passed the player's own figure stops at it.
        asked = f" That was the {neg.label} you had asked for, and the step stopped there." if row.get("met") else ""
        if why == WHY_TERMS:
            return f"You had put its terms forward ({reason}), so {who} made the last offer: {stands}."
        if why == WHY_NEW_REASON:
            lead = f"You offered {said} and gave" if said else "You gave"
            return f"{lead} a new reason ({reason}). {who} {moved} to {last}{stands}.{asked}"
        if why == WHY_FIRST_OFFER:
            return f"Your first offer, {said}. {who} {moved} to {last}{stands}."
        return f"You improved your offer to {said}. {who} {moved} to {last}{stands}."
    # HOLD and HOLD_FINAL.
    plain = row.get("plain")
    if why == WHY_WHICH:
        return f"You said yes, but not to which of {who}'s two offers. {who} asked. No deal yet."
    if why == WHY_ASK_DEAL:
        asked = (
            f"{who} asked whether it was a deal" if row.get("asked_deal") is not None
            else f"{who} did not take it for a deal"
        )
        after = row.get("deal_after")
        own = row.get("asked_deal")
        named_own = format_amount(float(own), neg.unit) if isinstance(own, (int, float)) else stands
        if row.get("attached"):
            on_its_own = " on its own" if row.get("asked_deal") is not None else ""
            return (
                f"You said yes to {named_own} with something more attached to it, and no deal is closed on that. "
                f"{asked}{on_its_own}. No deal yet."
            )
        if after == "terms":
            return (
                f"You named {named_own}, and said something else of it than what it comes with "
                f"({note.lstrip(', ')}). {asked} on those terms. No deal yet."
            )
        if after == "picked":
            # One of the two offers, called by its terms: the last offer has them.
            with_its_terms = note if isinstance(own, (int, float)) and isinstance(
                position, (int, float)
            ) and same(float(own), float(position)) else ""
            return (
                f"You named one of {who}'s two offers, {named_own}{with_its_terms}, without plainly "
                f"taking it. {asked}. No deal yet."
            )
        if after == "named":
            return f"You named {named_own} without plainly taking it. {asked}. No deal yet."
        what = "doing it for nothing" if nothing else stands
        return f"You said yes, but not in words that plainly took {what}. {asked}. No deal yet."
    if why == WHY_NO_TERMS:
        return (
            f"You asked for {said} without its terms ({note.lstrip(', ')}). {who} had offered it only "
            "with them, so no deal."
        )
    if why == WHY_BETWEEN and isinstance(plain, (int, float)):
        return (
            f"You offered {said}, between {who}'s two offers: {stands}{note}, or "
            f"{format_amount(float(plain), neg.unit)} without those terms. It was neither, so no deal."
        )
    if why == WHY_OVERBID:
        past = "more" if neg.player_wants == "lower" else "less"
        return (
            f"You named {said}, {past} than {who}'s own figure. It was not held against you: "
            f"{who} said {stands} again."
        )
    if why == WHY_MET:
        return (
            f"{who} was already at {stands}, the {neg.label} you had asked for, and went no "
            "further. It took a yes, or a new figure from you."
        )
    if why == WHY_REPEAT:
        return f"You offered {said} again. Nothing new, so {stayed}."
    if why == WHY_BACKWARD:
        return f"You offered {said}, less than you had already put up. {stayed}."
    if why == WHY_NO_ROOM:
        if kind == HOLD_FINAL:
            return f"You offered {said}. {who}'s last offer was already on the table: {stands}."
        return (
            f"You offered {said}. An offer alone could not move {who} any further from {stands}; "
            "a reason could."
        )
    if kind == HOLD_FINAL:
        return f"{who}'s last offer was on the table and stayed there: {stands}."
    if said:
        return f"You offered {said}. {stayed}."
    return f"No new offer and no new reason. {stayed}."


def _stage_how(logic: ScenarioLogic, stage: Any) -> str:
    """What completes a stage, in a sentence for the debrief."""
    moves = [m for m in stage.advance_on if m != ANY_REPLY]
    labels = [(logic.move(m).label if logic.move(m) else m) for m in moves]
    parts: List[str] = []
    if labels:
        parts.append("Completed when you: " + "; or ".join(_lower_first(label) for label in labels) + ".")
    if ANY_REPLY in stage.advance_on:
        count = "one reply" if stage.after_replies == 1 else f"{stage.after_replies} replies"
        if labels:
            parts.append(f"Otherwise it lasts {count}.")
        elif stage.after_replies == 1:
            parts.append("Lasts one reply: your next line moves the conversation on.")
        else:
            # More than one reply: the conversation moves on after the last
            # of them, not after the next line.
            parts.append(f"Lasts {count} of yours, then the conversation moves on.")
    if stage.needs:
        parts.append(
            ("It moves on only after you: " if not labels else "It counts only after you: ")
            + "; ".join(_need_text(logic, r) for r in stage.needs) + "."
        )
    if stage.counts_earlier:
        parts.append("Doing it earlier in the conversation counts too.")
    if logic.order is not None and stage is logic.stages[-1]:
        parts.append("A line that orders more, takes something off or asks something is answered first.")
    return " ".join(parts)


def _need_text(logic: ScenarioLogic, need: Any) -> str:
    """A requirement as the end of a sentence: "held the line (3 times)"."""
    move = logic.move(need.move)
    label = _lower_first(move.label) if move is not None else need.move
    return label if need.at_least == 1 else f"{label} ({need.at_least} times)"


def _ordinal(n: int) -> str:
    return {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth"}.get(n, f"{n}th")


#: Why a line did not count as a reply, in the debrief's words.
_WAITED = {
    GREETS: "You said hello.", THINKS: "You took a moment to think.", BREAKS_OFF: "You had not finished your sentence.",
    ASKS_BACK: "You asked something back, and the question to you still stood.",
}


def _stage_row(logic: ScenarioLogic, row: Dict[str, Any]) -> Dict[str, Any]:
    """One turn of a staged conversation: the stage it was played in and what moved it on."""
    stage = next((s for s in logic.stages if s.id == row.get("stage")), None)
    done_by = row.get("stage_done_by")
    asked = row.get("asked")

    def label(move_id: Any) -> str:
        if move_id == ANY_REPLY:
            return "your reply"
        move = logic.move(move_id) if isinstance(move_id, str) else None
        return _lower_first(move.label) if move is not None else str(move_id)

    text = ""
    order = logic.order
    bought = ""
    if order is not None and isinstance(row.get("cancelled"), list):
        bought = "You took off the bill: " + ", ".join(
            f"{count} × {order.item(item_id).label if order.item(item_id) else item_id}"
            for item_id, count in row["cancelled"]
        ) + "."
    if order is not None and isinstance(row.get("ordered"), list):
        bought = (bought + " " if bought else "") + "You ordered: " + ", ".join(
            f"{count} × {order.item(item_id).label if order.item(item_id) else item_id}"
            for item_id, count in row["ordered"]
        ) + "."
    if order is not None and isinstance(row.get("bill"), (int, float)):
        bought = (bought + " " if bought else "") + (
            f"The bill came to {format_amount(float(row['bill']), order.unit)}."
        )
    failed = row.get("failed_on")
    if isinstance(failed, str):
        times = next((r.at_least for r in logic.fail_on if r.move == failed), 1)
        text = f"You did this: {label(failed)}" + (
            ". That ended the conversation." if times == 1
            else f", for the {_ordinal(times)} time. That ended the conversation."
        )
    elif isinstance(done_by, str):
        text = f"Moved on by: {label(done_by)}."
    elif isinstance(asked, str):
        needs = {r.move: r for r in (stage.needs if stage is not None else ())}
        missing = [
            _need_text(logic, needs[m]) if m in needs else label(m) for m in row.get("missing") or []
        ]
        if asked != ANY_REPLY:
            text = (
                f"You did this: {label(asked)}. It did not count yet, because you had not: "
                + "; ".join(missing) + "."
            )
        else:
            text = "The conversation stayed here, because you had not yet: " + "; ".join(missing) + "."
    elif row.get("again"):
        text = "You asked to hear it again. That was not counted as a reply."
    elif row.get("waits") in _WAITED:
        text = f"{_WAITED[row['waits']]} That was not counted as a reply."
    return {
        "turn": row.get("turn"),
        "stage": stage.label if stage is not None else row.get("stage"),
        "moves": [label(m) for m in row.get("moves") or []],
        "text": " ".join(part for part in (text, bought) if part),
    }


def report(logic: ScenarioLogic, state: LogicState, npc_name: str = "") -> Dict[str, Any]:
    """Everything, for the debrief: the rules, each ruling, and what was there to be had."""
    who = npc_name or "The character"
    out: Dict[str, Any] = {
        "summary": logic.summary,
        "explain": list(logic.explain),
        "facts": [
            {"id": f.id, "label": f.label, "text": _fact_text(f), "private": not f.public}
            for f in logic.facts
        ],
        "moves": [
            {
                "id": m.id,
                "label": m.label,
                "hidden": not m.public,
                "done": state.count(m.id) > 0,
                "turns": list(state.moves.get(m.id, [])),
                "needed": max(1, times_needed(logic, m.id)),
                "required": any(r.move == m.id for r in logic.success_requires),
                "found_by": "code" if not m.by_model else ("model" if not m.by_code else "code or model"),
            }
            for m in logic.moves
        ],
        "missing": [
            (logic.move(move_id).label if logic.move(move_id) else move_id)
            for move_id in missing_requirements(logic, state)
        ],
        "stages": [],
        "ledger": None,
        "outcome": None,
    }
    if logic.order is not None:
        out["tab"] = tab_view(logic, state)
    if logic.stages:
        reached: Dict[str, int] = {}
        for row in state.rows:
            stage_id, turn = row.get("stage"), row.get("turn")
            if isinstance(stage_id, str) and isinstance(turn, int) and stage_id not in reached:
                reached[stage_id] = turn
        if logic.stages[0].id not in reached:
            reached[logic.stages[0].id] = 0  # the opening line plays the first stage
        for index, stage in enumerate(logic.stages):
            completed = index < state.stage or state.stages_done
            entry: Dict[str, Any] = {
                "id": stage.id,
                "label": stage.label,
                "reached": index <= state.stage,
                "completed": completed,
                "turn": reached.get(stage.id),
                "skipped": completed and stage.id not in reached,
                "how": _stage_how(logic, stage),
                "withheld": list(stage.withhold),
            }
            out["stages"].append(entry)
        out["stage_rows"] = [_stage_row(logic, row) for row in state.rows if row.get("stage")]
    neg = logic.negotiation
    if neg is not None and state.position is not None:
        rows: List[Dict[str, Any]] = []
        for row in state.rows:
            kind = row.get("ruling")
            if not isinstance(kind, str):
                continue
            offer, position = row.get("offer"), row.get("position")
            rows.append({
                "turn": row.get("turn"),
                "offer_text": (
                    format_amount(float(offer), neg.unit) if isinstance(offer, (int, float)) else None
                ),
                "ruling": kind,
                "why": row.get("why"),
                "position_text": (
                    format_amount(float(position), neg.unit)
                    if isinstance(position, (int, float)) else None
                ),
                "text": _row_text(logic, row, who),
            })
        best = neg.best_available
        final_text = None
        if neg.final is not None:
            final_text = format_amount(neg.final.value, neg.unit) + (
                f", {neg.final.note}" if neg.final.note else ""
            )
        best_text = final_text or format_amount(best, neg.unit)
        plain_unit = "usd" if neg.unit.startswith("usd") else neg.unit
        ledger: Dict[str, Any] = {
            "label": neg.label,
            # A payer who opened at nothing put no figure on the table: the
            # report says so, as the view does, and never "$0".
            "opening_text": "Nothing" if neg.nothing_yet(neg.opening) else format_amount(neg.opening, neg.unit),
            "steps_text": [format_amount(v, neg.unit) for v in neg.ladder],
            "final_text": final_text,
            "limit_text": format_amount(neg.limit, neg.unit) if neg.limit is not None else None,
            "best_text": best_text,
            "target_text": format_amount(neg.target, neg.unit) if neg.target is not None else None,
            "position_text": (
                "Nothing yet" if neg.nothing_yet(state.position)
                else format_amount(state.position, neg.unit)
            ),
            "last_offer_text": (
                format_amount(state.last_offer, neg.unit) if state.last_offer is not None else None
            ),
            "agreed_text": (
                format_amount(state.agreed, neg.unit) if state.agreed is not None else None
            ),
            "rows": rows,
            "left_on_table_text": None,
            "verdict": "",
        }
        if state.agreed is not None:
            deal_terms = (state.outcome or {}).get("terms")
            agreed_text = format_amount(state.agreed, neg.unit) + (
                f", {deal_terms}" if isinstance(deal_terms, str) and deal_terms else ""
            )
            if neg.nothing_yet(state.agreed):
                agreed_text = "to it for nothing"
            if neg.better_for_player(best, state.agreed):
                gap = format_amount(abs(state.agreed - best), plain_unit)
                ledger["left_on_table_text"] = gap
                ledger["verdict"] = (
                    f"You agreed {agreed_text}. {who} would have gone to "
                    f"{best_text}: {gap} was still there."
                )
            else:
                ledger["verdict"] = (
                    f"You agreed {agreed_text}, the best figure "
                    f"{who} had to give."
                )
        else:
            yours = (
                f" and you at {format_amount(state.last_offer, neg.unit)}"
                if state.last_offer is not None else " and you named no figure"
            )
            stood = (
                f"{who} had offered nothing" if neg.nothing_yet(state.position)
                else f"{who} stood at {format_amount(state.position, neg.unit)}"
            )
            ledger["verdict"] = f"No deal. {stood}{yours}. {who} would have gone to {best_text}."
        out["ledger"] = ledger
    if state.outcome is not None:
        out["outcome"] = dict(state.outcome)
        if neg is not None and isinstance(state.outcome.get("agreed"), (int, float)):
            out["outcome"]["agreed_text"] = format_amount(float(state.outcome["agreed"]), neg.unit)
    return out
