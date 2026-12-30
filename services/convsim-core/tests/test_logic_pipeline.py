# SPDX-License-Identifier: Apache-2.0
"""A scenario's logic, enforced through a whole turn.

``test_scenario_logic.py`` pins the rules themselves. These tests pin that a
turn cannot get round them: the ruling is in the prompt and the private
figures are not; a reply that breaks the ruling never reaches the player,
streamed or not; the ledger, the meters and the ending follow from the ruling
and from what the character said, never from the model's impression.

The model here is scripted, so every reply is one a real model has been seen
to give: a concession nobody ruled, a lowball taken for a good offer, a deal
closed on a whim.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import sqlite3
from typing import Any, List, Optional

import pytest

from convsim_core.runtime.fake import FakeChatRuntime
from convsim_core.runtime.types import ChatFinal, ChatRequest, ChatToken
from convsim_core.scenario_logic import begin_turn, finish_turn, initial_state, parse_logic
from convsim_core.scenarios import ScenarioInfo, get_scenario_info
from convsim_core.services import turn_pipeline
from convsim_core.services.branch_service import fork_session
from convsim_core.services.turn_pipeline import (
    begun_without_logic, prewarm_next_turn, process_turn, session_logic_state,
)
from convsim_core.storage.migrations import run_migrations
from convsim_prompt.turn_output import SAFE_FALLBACK_UTTERANCE

CAR = {
    "summary": "Ray's price comes down one step at a time and never below his last offer.",
    "explain": ["Ray concedes one step each time you give him something new."],
    "facts": [
        {"id": "sticker", "label": "Sticker price", "value": 15500, "unit": "usd"},
        {"id": "comps_low", "label": "Comparable listings from", "value": 13500, "unit": "usd"},
        {"id": "comps_high", "label": "Comparable listings up to", "value": 14200, "unit": "usd"},
        {"id": "floor", "label": "Ray's floor", "value": 13800, "unit": "usd", "visibility": "private"},
    ],
    "moves": [
        {
            "id": "cited_comps",
            "label": "Cited comparable listings",
            "detect": {"phrases": ["comps", "comparable", "listed for", "selling for"]},
        },
        {
            "id": "stayed_respectful",
            "label": "Kept it respectful",
            "description": "The buyer was courteous in this line.",
            "detect": {"model": True},
        },
    ],
    "negotiation": {
        "quantity": {"label": "price", "unit": "usd", "scale": "thousands"},
        "player_wants": "lower",
        "player_party": "the buyer",
        "plausible": [5000, 30000],
        "opening": 15500,
        "ladder": [15000, 14600, 14200],
        "concede_on": ["offer", "cited_comps"],
        "min_raise": 100,
        "lowball": 12500,
        "final": {"value": 13900, "note": "with four new tires", "concede_on": ["cited_comps"]},
        "limit": 13800,
        "target": 14000,
        "round_to": 50,
        "outcomes": [
            {"id": "best", "label": "Best deal on the lot", "at_or_better": 13900},
            {"id": "fair", "label": "Fair deal", "at_or_better": 14200},
            {"id": "over", "label": "Overpaid", "ending": "failure"},
        ],
        "meters": {"deal_progress": "gap_closed", "concession_level": "conceded"},
    },
}

_VARIABLES = {
    "deal_progress": {"min": 0, "max": 100, "default": 0, "visibility": "visible", "max_delta_per_turn": 20},
    "concession_level": {"min": 0, "max": 100, "default": 0, "visibility": "visible", "max_delta_per_turn": 15},
    "perceived_fairness": {"min": 0, "max": 100, "default": 50, "visibility": "hidden", "max_delta_per_turn": 15},
}
_ENDINGS = {
    "success": {"type": "variable_above", "variable": "deal_progress", "threshold": 70},
    "failure": {"type": "variable_below", "variable": "perceived_fairness", "threshold": 15},
}

# Figures the engine holds and no prompt may carry: the limit, and the steps
# Ray has not reached yet.
_PRIVATE = ("13,800", "13800", "13,900", "13900", "14,600", "14600", "14,200 ", "four new tires")

# The same scenario, naming the range its comparable listings make.
_RANGED = json.loads(json.dumps(CAR))
_RANGED["negotiation"]["range"] = {"low": "comps_low", "high": "comps_high"}

_OPENING = "Welcome to Riverside Auto. She's priced at fifteen-five. Did you want to talk numbers?"
_FIRST_OFFER = "I was thinking more like $13,000."
_COUNTER_LINE = "I can move to $15,000."


def _info(logic_block: Optional[dict] = None) -> ScenarioInfo:
    base = get_scenario_info("used_car_negotiation")
    assert base is not None
    return dataclasses.replace(
        base,
        logic=parse_logic(logic_block or CAR, variables=list(_VARIABLES)),
        state_variable_overrides=_VARIABLES,
        ending_conditions=_ENDINGS,
        events=None,
        opening_npc_says=_OPENING,
    )


def _turn(line: str, **fields: Any) -> dict:
    body = {
        "npc_utterance": line,
        "npc_emotion": "neutral",
        "player_moves": {"stayed_respectful": False},
        "state_delta": {},
        "event_flags": [],
        "rubric_observations": [],
        "safety": {"status": "ok"},
        "session_control": {"continue_session": True},
    }
    body.update(fields)
    return body


class _Raw(str):
    """A reply that is not JSON at all."""


class _Replies(FakeChatRuntime):
    """Answers each request with the next scripted reply, streamed in small chunks."""

    def __init__(self, *replies: Any, chunk: int = 6) -> None:
        self.replies = list(replies)
        self.requests: List[ChatRequest] = []
        self.chunk = chunk

    def chat_stream(self, request: ChatRequest):
        self.requests.append(request)
        reply = self.replies.pop(0) if self.replies else _COUNTER_LINE
        return self._go(reply)

    async def prewarm(self, request: ChatRequest) -> bool:
        self.requests.append(request)
        return True

    async def _go(self, reply: Any):
        if isinstance(reply, BaseException):
            raise reply
        if isinstance(reply, _Raw):
            text, structured = str(reply), None
        else:
            structured = reply if isinstance(reply, dict) else _turn(reply)
            text = json.dumps(structured)
        for i in range(0, len(text), self.chunk):
            await asyncio.sleep(0)
            yield ChatToken(text=text[i : i + self.chunk])
        yield ChatFinal(
            text=text, model_id="fake-small", input_tokens=100, output_tokens=20,
            structured=structured, finish_reason="stop",
        )


class _Streamer:
    """Collects what the pipeline would send to the session socket."""

    def __init__(self) -> None:
        self.output_tokens = 0
        self.tokens: List[str] = []
        self.finals: List[str] = []
        self.stages: List[str] = []

    async def progress(self, stage: str, prompt: Optional[dict] = None) -> None:
        self.stages.append(stage)

    async def token(self, text: str) -> None:
        self.tokens.append(text)

    async def final(self, content: str) -> None:
        self.finals.append(content)


def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    run_migrations(conn)
    conn.execute(
        "INSERT INTO turn_sessions (session_id, scenario_id, flow_state, state_vars_json, "
        "fired_events_json, turn_count, setup_json) "
        "VALUES ('s', 'used_car_negotiation', 'PlayerTurnListening', '{}', '[]', 0, '{}')"
    )
    conn.execute(
        "INSERT INTO turn_session_turns (session_id, turn_number, role, content) "
        "VALUES ('s', 0, 'npc_opening', ?)",
        (_OPENING,),
    )
    conn.commit()
    return conn


def _row(conn: sqlite3.Connection, session_id: str = "s") -> sqlite3.Row:
    return conn.execute("SELECT * FROM turn_sessions WHERE session_id = ?", (session_id,)).fetchone()


async def _say(conn, runtime, player: str, *, info: Optional[ScenarioInfo] = None, streamer=None, **kwargs):
    info = info or _info()
    return await process_turn(
        session_row=_row(conn),
        player_text=player,
        scenario_data=info.get_scenario_data("standard"),
        max_turns=kwargs.pop("max_turns", 18),
        runtime=runtime,
        conn=conn,
        streamer=streamer,
        state_variable_overrides=info.state_variable_overrides,
        scenario_events=info.events,
        ending_conditions=info.ending_conditions,
        logic=info.logic,
        **kwargs,
    )


def _ledger(conn: sqlite3.Connection, session_id: str = "s") -> dict:
    return json.loads(_row(conn, session_id)["logic_state_json"])


def _events(conn: sqlite3.Connection, event_type: str) -> List[dict]:
    rows = conn.execute(
        "SELECT payload_json FROM turn_session_events WHERE event_type = ? ORDER BY id", (event_type,)
    ).fetchall()
    return [json.loads(r["payload_json"]) for r in rows]


def _parse_kinds(conn: sqlite3.Connection) -> List[str]:
    debug = _events(conn, "debug")
    return [e["event_type"] for e in debug[-1]["parse_events"]] if debug else []


def _prompts(runtime: _Replies, index: int = 0) -> tuple[str, str]:
    messages = runtime.requests[index].messages
    return messages[0].content, messages[1].content


# ---------------------------------------------------------------------------
# The ruling is in the prompt; the private figures are not
# ---------------------------------------------------------------------------


class TestWhatTheModelIsTold:
    @pytest.mark.asyncio
    async def test_the_ruling_reaches_the_prompt_with_the_comparison_done(self):
        conn = _db()
        runtime = _Replies("That's a long way under. " + _COUNTER_LINE)
        await _say(conn, runtime, _FIRST_OFFER)
        _, user = _prompts(runtime)
        assert "the buyer offers $13,000" in user
        assert "$13,000 is $2,500 LOWER than your price of $15,500" in user
        assert "come down from $15,500 to $15,000." in user
        assert "Say nothing about how much lower you can or cannot go." in user
        # The ruling is the last thing before the player's own words.
        assert user.index("come down from $15,500") < user.rindex(_FIRST_OFFER)

    @pytest.mark.asyncio
    async def test_no_private_figure_is_in_any_prompt(self):
        conn = _db()
        runtime = _Replies(_COUNTER_LINE)
        await _say(conn, runtime, _FIRST_OFFER)
        system, user = _prompts(runtime)
        for secret in _PRIVATE:
            assert secret not in system, secret
            assert secret not in user, secret

    @pytest.mark.asyncio
    async def test_the_model_is_not_asked_to_move_a_meter_the_ledger_drives(self):
        conn = _db()
        runtime = _Replies(_COUNTER_LINE)
        await _say(conn, runtime, _FIRST_OFFER)
        schema = runtime.requests[0].json_schema
        assert set(schema["properties"]["state_delta"]["properties"]) == {"perceived_fairness"}
        assert list(schema["properties"]["player_moves"]["properties"]) == ["stayed_respectful"]

    @pytest.mark.asyncio
    async def test_the_read_ahead_is_a_prefix_of_the_turn(self):
        conn = _db()
        info = _info()
        ahead = _Replies("")
        assert await prewarm_next_turn(
            _row(conn), info.get_scenario_data("standard"), ahead, conn,
            state_variable_overrides=info.state_variable_overrides, logic=info.logic,
        )
        runtime = _Replies(_COUNTER_LINE)
        await _say(conn, runtime, _FIRST_OFFER, info=info)
        ahead_system, ahead_user = _prompts(ahead)
        system, user = _prompts(runtime)
        assert ahead_system == system
        # Everything before the ruling was read ahead; the ruling and the
        # player's line are new.
        assert user.startswith(ahead_user)
        assert "the buyer offers" not in ahead_user


# ---------------------------------------------------------------------------
# A reply that obeys is left alone
# ---------------------------------------------------------------------------


class TestAnObedientReply:
    @pytest.mark.asyncio
    async def test_it_is_the_turn_and_costs_no_extra_call(self):
        conn = _db()
        line = "That's a long way under what she's worth. I can come down to $15,000."
        runtime = _Replies(line)
        result = await _say(conn, runtime, _FIRST_OFFER)
        assert result.npc_utterance == line
        assert len(runtime.requests) == 1
        assert result.timing.extra_calls == []
        assert not any(kind.startswith("logic") for kind in _parse_kinds(conn))

    @pytest.mark.asyncio
    async def test_the_ledger_follows_the_step_that_was_said(self):
        conn = _db()
        result = await _say(conn, _Replies("I can come down to $15,000."), _FIRST_OFFER)
        ledger = _ledger(conn)
        assert ledger["position"] == 15000
        assert ledger["steps"] == 1
        assert ledger["best_offer"] == 13000
        assert result.logic_view["ledger"]["npc_figure"] == 15000
        assert result.ending_type is None

    @pytest.mark.asyncio
    async def test_a_step_the_character_never_voiced_was_never_conceded(self):
        # The ruling's own line finishes a reply that leaves the figure out,
        # so the step is voiced either way; what the ledger records is what
        # the player was actually told.
        conn = _db()
        result = await _say(conn, _Replies("Hmm. Let me think about that."), _FIRST_OFFER)
        assert result.npc_utterance == "Hmm. Let me think about that. I can move to $15,000."
        assert _ledger(conn)["position"] == 15000

    @pytest.mark.asyncio
    async def test_the_meters_come_from_the_ledger_not_from_the_model(self):
        conn = _db()
        # The model tries to push the deal meter to the top and is not asked
        # about it: its schema has no such key, and a value sent anyway is dropped.
        reply = _turn("I can come down to $15,000.", state_delta={"deal_progress": 20, "perceived_fairness": -5})
        result = await _say(conn, _Replies(reply), _FIRST_OFFER)
        # The gap was $2,500 and is now $2,000: a fifth of it is closed.
        assert result.new_state_vars["deal_progress"] == 20
        # The first of the four steps he has to give: counted in steps, so the
        # reading cannot be divided back into the figure he keeps to himself.
        assert result.new_state_vars["concession_level"] == 25
        assert result.new_state_vars["perceived_fairness"] == 45
        assert result.visible_state == {"deal_progress": 20, "concession_level": 25}
        assert result.state_delta == {"perceived_fairness": -5, "deal_progress": 20, "concession_level": 25}

    @pytest.mark.asyncio
    async def test_the_turn_records_how_it_was_decided(self):
        conn = _db()
        await _say(conn, _Replies("I can come down to $15,000."), _FIRST_OFFER)
        (event,) = _events(conn, "scenario_logic")
        assert event["ruling"]["kind"] == "counter"
        assert event["ruling"]["why"] == "first_offer"
        assert event["ruling"]["offer"] == 13000
        assert event["ruling"]["figure"] == 15000
        assert event["row"]["position"] == 15000

    @pytest.mark.asyncio
    async def test_the_next_turn_starts_from_the_stored_ledger(self):
        conn = _db()
        await _say(conn, _Replies("I can come down to $15,000."), _FIRST_OFFER)
        runtime = _Replies("I'm staying at $15,000.")
        result = await _say(conn, runtime, "Like I said, thirteen thousand.")
        _, user = _prompts(runtime)
        assert "$13,000 is $2,000 LOWER than your price of $15,000" in user
        assert "has not moved from $13,000" in user
        assert result.logic_view["ledger"]["npc_figure"] == 15000
        assert _ledger(conn)["steps"] == 1

    @pytest.mark.asyncio
    async def test_a_move_the_model_saw_is_counted(self):
        conn = _db()
        reply = _turn("I can come down to $15,000.", player_moves={"stayed_respectful": True})
        await _say(conn, _Replies(reply), _FIRST_OFFER)
        assert _ledger(conn)["moves"] == {"stayed_respectful": [1]}

    @pytest.mark.asyncio
    async def test_the_model_cannot_award_a_move_code_is_responsible_for(self):
        conn = _db()
        reply = _turn("I can come down to $15,000.", player_moves={"cited_comps": True})
        await _say(conn, _Replies(reply), _FIRST_OFFER)
        assert "cited_comps" not in _ledger(conn)["moves"]


# ---------------------------------------------------------------------------
# A reply that breaks the ruling never reaches the player
# ---------------------------------------------------------------------------


class TestABrokenReply:
    @pytest.mark.asyncio
    async def test_a_lowball_is_never_taken_for_a_good_offer(self):
        # The mistake that started this: the model reads a lowball as a win.
        conn = _db()
        runtime = _Replies(
            "Nine thousand? That's more than I hoped for. You've got yourself a deal!",
            "Nine thousand is higher than my price, so sold!",
        )
        result = await _say(conn, runtime, "I'll give you $9,000 for it.")
        assert result.npc_utterance == "$9,000 is a long way from a serious figure. My price is $15,500."
        assert result.ending_type is None
        ledger = _ledger(conn)
        assert ledger["agreed"] is None
        assert ledger["position"] == 15500
        assert ledger["rows"][-1]["ruling"] == "lowball"
        _, user = _prompts(runtime)
        assert "$9,000 is $6,500 LOWER than your price of $15,500" in user

    @pytest.mark.asyncio
    async def test_a_concession_nobody_ruled_is_retried_once(self):
        conn = _db()
        runtime = _Replies(
            "How about $14,000 and we call it done?",
            "Best I can do right now is $15,000.",
        )
        result = await _say(conn, runtime, _FIRST_OFFER)
        assert result.npc_utterance == "Best I can do right now is $15,000."
        assert len(runtime.requests) == 2
        assert [call.kind for call in result.timing.extra_calls] == ["logic_retry"]
        kinds = _parse_kinds(conn)
        assert "logic_violation_detected" in kinds and "logic_retry_kept" in kinds
        # The retry is told what was wrong, after the ruling, and nothing private.
        _, retry_user = _prompts(runtime, 1)
        assert "$14,000" in retry_user
        for secret in _PRIVATE:
            assert secret not in retry_user, secret
        assert _ledger(conn)["position"] == 15000

    @pytest.mark.asyncio
    async def test_when_the_retry_breaks_it_too_the_ruling_speaks(self):
        conn = _db()
        runtime = _Replies(
            "How about $14,000 and we call it done?",
            "Okay, okay: $13,500, final answer.",
        )
        result = await _say(conn, runtime, _FIRST_OFFER)
        assert result.npc_utterance == _COUNTER_LINE
        assert len(runtime.requests) == 2
        kinds = _parse_kinds(conn)
        assert "logic_retry_discarded" in kinds and "logic_reply_repaired" in kinds
        assert not result.used_fallback
        assert _ledger(conn)["position"] == 15000

    @pytest.mark.asyncio
    async def test_the_sentences_that_obey_are_kept_without_a_second_call(self):
        conn = _db()
        runtime = _Replies("You've clearly done your homework. I could do $14,000 for you.")
        result = await _say(conn, runtime, _FIRST_OFFER)
        assert result.npc_utterance == "You've clearly done your homework. " + _COUNTER_LINE
        assert len(runtime.requests) == 1
        assert "logic_reply_repaired" in _parse_kinds(conn)

    @pytest.mark.asyncio
    async def test_a_first_concession_called_final_loses_the_claim(self):
        conn = _db()
        runtime = _Replies("All right, I can do $15,000 on it. Take it or leave it.")
        result = await _say(conn, runtime, _FIRST_OFFER)
        assert result.npc_utterance == "All right, I can do $15,000 on it."
        assert len(runtime.requests) == 1
        assert "logic_reply_repaired" in _parse_kinds(conn)
        assert _ledger(conn)["position"] == 15000

    @pytest.mark.parametrize("reply, said", [
        # A limit it has not reached is true of the moment.
        (
            "All right, I can do $15,000 on it. That's my final number for this car.",
            "All right, I can do $15,000 on it. That's my best number right now for this car.",
        ),
        (
            "It's a one-owner car, so I can't go below $15,000 on it.",
            "It's a one-owner car, so I can't go below $15,000 right now on it.",
        ),
        # And a figure it has just come down to is an offer, not where it was, and not the end of the road.
        ("I can't go below $15,000 on this one.", "I can come down to $15,000 on this one, but no lower right now."),
        ("I'm holding firm at $15,000. She's a one-owner car.", "I can do $15,000. She's a one-owner car."),
        # The space between two sentences stays, put right or not.
        (
            "I hear you. I'm holding firm at $15,000. That's my final number. She's a one-owner car.",
            "I hear you. I can do $15,000. That's my best number right now. She's a one-owner car.",
        ),
    ])
    @pytest.mark.parametrize("streamed", [True, False])
    @pytest.mark.asyncio
    async def test_a_claim_two_words_make_true_is_put_right_at_no_cost(self, reply, said, streamed):
        conn, streamer = _db(), _Streamer() if streamed else None
        runtime = _Replies(_turn(reply, state_delta={"perceived_fairness": 5}))
        result = await _say(conn, runtime, _FIRST_OFFER, streamer=streamer)
        assert result.npc_utterance == said
        # No second wait, and the model's bookkeeping stands.
        assert len(runtime.requests) == 1 and result.timing.extra_calls == []
        assert result.new_state_vars["perceived_fairness"] == 55
        assert _ledger(conn)["position"] == 15000
        if streamer is not None:
            assert "".join(streamer.tokens) == said and streamer.finals == [said]
        kinds = _parse_kinds(conn)
        assert "logic_reply_put_right" in kinds
        assert not {"logic_reply_cut", "logic_reply_repaired", "logic_retry_kept", "logic_line_added"} & set(kinds)
        # What the character says is the transcript's to keep, not the event's.
        note = next(e for e in _events(conn, "debug")[-1]["parse_events"] if e["event_type"] == "logic_reply_put_right")
        assert "15,000" not in note["reason"]

    @pytest.mark.asyncio
    async def test_a_retry_may_be_put_right_too(self):
        conn = _db()
        runtime = _Replies("How about $14,000 and we call it done?", "I can't go below $15,000 on this one.")
        result = await _say(conn, runtime, _FIRST_OFFER)
        assert result.npc_utterance == "I can come down to $15,000 on this one, but no lower right now."
        kinds = _parse_kinds(conn)
        assert "logic_retry_kept" in kinds and "logic_reply_put_right" in kinds

    @pytest.mark.parametrize("streamed", [True, False])
    @pytest.mark.asyncio
    async def test_a_line_put_right_is_not_the_last_one_over_again(self, streamed):
        # The model says the same of each new figure. The engine does not.
        conn = _db()
        runtime = _Replies(
            "I can't go below $15,000 on this one.",
            "I can't go below $14,600 on this one. The history is clean.",
        )
        first = await _say(conn, runtime, _FIRST_OFFER, streamer=_Streamer() if streamed else None)
        assert first.npc_utterance == "I can come down to $15,000 on this one, but no lower right now."
        second = await _say(conn, runtime, "The comps say thirteen-five.", streamer=_Streamer() if streamed else None)
        assert second.npc_utterance == "All right. I can do $14,600. The history is clean."
        assert len(runtime.requests) == 2 and second.timing.extra_calls == []
        assert _ledger(conn)["position"] == 14600

    @pytest.mark.asyncio
    async def test_a_repair_that_breaks_costs_no_turn(self, monkeypatch):
        def broken(*args, **kwargs):
            raise RuntimeError("no")

        monkeypatch.setattr("convsim_core.services.turn_pipeline.put_right", broken)
        monkeypatch.setattr("convsim_core.services.turn_pipeline.put_reply_right", broken)
        for streamer in (None, _Streamer()):
            conn = _db()
            reply = "All right, I can do $15,000 on it. That's my final number for this car."
            result = await _say(conn, _Replies(reply), _FIRST_OFFER, streamer=streamer)
            assert result.npc_utterance.strip() == "All right, I can do $15,000 on it."

    @pytest.mark.asyncio
    async def test_a_price_above_the_comparables_is_not_called_within_them(self):
        conn = _db()
        runtime = _Replies(
            "All right, I can do $15,000 on it. That's still within the range of what "
            "comparable ones sell for."
        )
        result = await _say(conn, runtime, _FIRST_OFFER, info=_info(_RANGED))
        _, user = _prompts(runtime)
        assert "It is ABOVE the range of $13,500 to $14,200: it is not within it." in user
        assert result.npc_utterance == "All right, I can do $15,000 on it."
        assert len(runtime.requests) == 1
        assert "logic_reply_repaired" in _parse_kinds(conn)
        assert _ledger(conn)["position"] == 15000

    @pytest.mark.asyncio
    async def test_the_same_claim_on_a_streamed_line_is_never_shown(self):
        conn = _db()
        runtime = _Replies(_turn(
            "All right, I can do $15,000 on it. That's still within the range of what "
            "comparable ones sell for. Fair?",
            state_delta={"perceived_fairness": 5},
        ))
        streamer = _Streamer()
        result = await _say(conn, runtime, _FIRST_OFFER, info=_info(_RANGED), streamer=streamer)
        shown = "All right, I can do $15,000 on it."
        assert "".join(streamer.tokens).strip() == shown
        assert [final.strip() for final in streamer.finals] == [shown]
        assert result.npc_utterance.strip() == shown
        assert len(runtime.requests) == 1
        assert result.new_state_vars["perceived_fairness"] == 55
        debug = _events(conn, "debug")[-1]["parse_events"]
        assert [e["reason"] for e in debug if e["event_type"] == "logic_violation_detected"] == [
            "the reply puts $15,000 within the range of $13,500 to $14,200; it is above it"
        ]

    @pytest.mark.asyncio
    async def test_a_deal_the_ruling_did_not_grant_is_not_made(self):
        conn = _db()
        runtime = _Replies("You know what? You've got a deal.", "Sold. It's yours.")
        result = await _say(conn, runtime, _FIRST_OFFER)
        assert result.npc_utterance == _COUNTER_LINE
        assert result.ending_type is None
        assert _ledger(conn)["agreed"] is None

    @pytest.mark.asyncio
    async def test_a_figure_from_nowhere_is_not_said(self):
        conn = _db()
        runtime = _Replies(
            "Book value on her is $16,250, you know. I can move to $15,000.",
            "She books at $16,250. Fifteen is fair.",
        )
        result = await _say(conn, runtime, _FIRST_OFFER)
        assert "16,250" not in result.npc_utterance
        assert "$15,000" in result.npc_utterance

    @pytest.mark.asyncio
    async def test_an_unreadable_reply_is_answered_by_the_ruling(self):
        conn = _db()
        runtime = _Replies(_Raw("the model wrote prose"), _Raw("and again"), _Raw("and again"))
        result = await _say(conn, runtime, _FIRST_OFFER)
        assert result.npc_utterance == _COUNTER_LINE
        assert result.npc_utterance != SAFE_FALLBACK_UTTERANCE
        # It is a real line of the conversation: spoken, and counted.
        assert result.used_fallback is False
        assert result.timing.fallback is True
        assert "logic_line_used" in _parse_kinds(conn)
        assert _ledger(conn)["position"] == 15000

    @pytest.mark.asyncio
    async def test_a_failed_retry_call_leaves_the_ruling_s_line(self):
        conn = _db()
        runtime = _Replies("How about $14,000 and we call it done?", RuntimeError("engine gone"))
        result = await _say(conn, runtime, _FIRST_OFFER)
        assert result.npc_utterance == _COUNTER_LINE
        assert "logic_retry_discarded" in _parse_kinds(conn)


# ---------------------------------------------------------------------------
# Endings are the rules' to decide
# ---------------------------------------------------------------------------


def _at_last_step(conn: sqlite3.Connection) -> None:
    """Put the session where Ray has given all three steps and stands at $14,200."""
    state = {
        "position": 14200, "steps": 3, "last_offer": 13500, "best_offer": 13500,
        "first_gap": 2500, "anchor_offer": 13500, "spent": [], "spoken": [15500, 15000, 14600, 14200],
        "heard": [13000, 13500], "rows": [], "moves": {},
    }
    conn.execute("UPDATE turn_sessions SET logic_state_json = ?, turn_count = 3", (json.dumps(state),))
    conn.commit()


class TestEndings:
    @pytest.mark.asyncio
    async def test_an_offer_he_would_take_closes_the_deal_at_the_buyers_figure(self):
        conn = _db()
        _at_last_step(conn)
        runtime = _Replies("Fourteen even. All right, $14,000 and she's yours.")
        result = await _say(conn, runtime, "Would you do $14,000?")
        assert result.ending_type == "success"
        ledger = _ledger(conn)
        assert ledger["agreed"] == 14000
        assert ledger["outcome"]["id"] == "fair"
        assert result.new_state_vars["deal_progress"] == 100
        assert result.logic_view["outcome"]["label"] == "Fair deal"

    @pytest.mark.asyncio
    async def test_a_deal_is_closed_even_when_the_model_forgets_to_say_so(self):
        conn = _db()
        _at_last_step(conn)
        result = await _say(conn, _Replies("Well, well."), "Would you do $14,000?")
        assert result.npc_utterance == "Well, well. $14,000. You have a deal."
        assert result.ending_type == "success"

    @pytest.mark.asyncio
    async def test_overpaying_is_a_deal_and_not_a_win(self):
        conn = _db()
        runtime = _Replies("$15,200 works for me. Deal.")
        result = await _say(conn, runtime, "Okay, I can do $15,200.")
        assert result.ending_type == "failure"
        assert _ledger(conn)["outcome"]["id"] == "over"

    @pytest.mark.asyncio
    async def test_the_model_cannot_end_the_conversation_in_success(self):
        conn = _db()
        reply = _turn(
            "I can come down to $15,000.",
            session_control={"continue_session": False, "ending_type": "success"},
        )
        result = await _say(conn, _Replies(reply), _FIRST_OFFER)
        assert result.ending_type is None
        assert result.new_flow_state == "PlayerTurnListening"
        assert "model_ending_ignored" in _parse_kinds(conn)

    @pytest.mark.asyncio
    async def test_a_meter_does_not_make_a_deal(self):
        # deal_progress above 70 used to end the scenario in success with no
        # price agreed. The meter is now a readout of the ledger, and only a
        # deal ends a negotiation in success.
        conn = _db()
        conn.execute(
            "UPDATE turn_sessions SET state_vars_json = ?",
            (json.dumps({"deal_progress": 95, "concession_level": 0, "perceived_fairness": 50}),),
        )
        conn.commit()
        result = await _say(conn, _Replies("I can come down to $15,000."), _FIRST_OFFER)
        assert result.ending_type is None
        assert result.new_state_vars["deal_progress"] == 20

    @pytest.mark.asyncio
    async def test_a_failure_meter_the_model_plays_still_ends_it(self):
        conn = _db()
        conn.execute(
            "UPDATE turn_sessions SET state_vars_json = ?",
            (json.dumps({"deal_progress": 0, "concession_level": 0, "perceived_fairness": 20}),),
        )
        conn.commit()
        reply = _turn("My price is $15,500. That is where I am.", state_delta={"perceived_fairness": -10})
        result = await _say(conn, _Replies(reply), "This car is junk and so are you.")
        assert result.ending_type == "failure"

    @pytest.mark.asyncio
    async def test_a_deal_on_the_last_turn_is_a_deal_not_a_timeout(self):
        conn = _db()
        _at_last_step(conn)
        result = await _say(
            conn, _Replies("$14,000 and she's yours."), "Would you do $14,000?", max_turns=4
        )
        assert result.ending_type == "success"

    @pytest.mark.asyncio
    async def test_nothing_reopens_a_deal_that_is_made(self):
        conn = _db()
        _at_last_step(conn)
        await _say(conn, _Replies("$14,000 and she's yours."), "Would you do $14,000?")
        assert _ledger(conn)["agreed"] == 14000


# ---------------------------------------------------------------------------
# Streaming: a sentence is checked before it is shown
# ---------------------------------------------------------------------------


class TestStreaming:
    @pytest.mark.asyncio
    async def test_an_obedient_line_streams_as_written(self):
        conn = _db()
        line = "That's a long way under. I can come down to $15,000."
        streamer = _Streamer()
        result = await _say(conn, _Replies(line), _FIRST_OFFER, streamer=streamer)
        assert "".join(streamer.tokens) == line
        assert streamer.finals == [line]
        assert result.npc_utterance == line
        assert result.streamed_line == line
        assert result.closing_line is None

    @pytest.mark.asyncio
    async def test_a_sentence_that_breaks_the_ruling_is_never_shown(self):
        conn = _db()
        runtime = _Replies(_turn(
            "You've clearly done your homework. I could do $14,000 for you. What do you say?",
            state_delta={"perceived_fairness": 5},
            player_moves={"stayed_respectful": True},
        ))
        streamer = _Streamer()
        result = await _say(conn, runtime, _FIRST_OFFER, streamer=streamer)
        shown = "You've clearly done your homework. " + _COUNTER_LINE
        assert "".join(streamer.tokens) == shown
        assert streamer.finals == [shown]
        assert "14,000" not in "".join(streamer.tokens)
        assert result.npc_utterance == shown
        assert result.streamed_line == shown
        # One call: what was shown stands, and the ruling's line finishes it.
        assert len(runtime.requests) == 1
        # The model's bookkeeping, written after its line, is still used.
        assert result.new_state_vars["perceived_fairness"] == 55
        assert _ledger(conn)["moves"] == {"stayed_respectful": [1]}
        assert _ledger(conn)["position"] == 15000
        kinds = _parse_kinds(conn)
        assert "logic_violation_detected" in kinds and "logic_reply_cut" in kinds

    @pytest.mark.parametrize("reply, kept", [
        # A step given and turned down in one breath: the player would hear a
        # no while the record says $15,000.
        ("I hear you. I can't go to $15,000.", "I hear you. "),
        ("I hear you. Honestly, $15,000 won't work for me.", "I hear you. "),
        # The step is said, and then the old price after it.
        (
            "I hear you. I can come down to $15,000. But honestly, my price is $15,500.",
            "I hear you. I can come down to $15,000.",
        ),
    ])
    @pytest.mark.asyncio
    async def test_a_sentence_that_turns_down_the_rulings_own_figure_is_never_shown(self, reply, kept):
        conn, streamer = _db(), _Streamer()
        result = await _say(conn, _Replies(reply), _FIRST_OFFER, streamer=streamer)
        shown = kept if "$15,000" in kept else kept + _COUNTER_LINE
        assert "".join(streamer.tokens).strip() == shown and result.npc_utterance == shown
        assert "15,500" not in shown and "can't" not in shown
        assert _ledger(conn)["position"] == 15000
        assert "logic_violation_detected" in _parse_kinds(conn)

    @pytest.mark.asyncio
    async def test_a_first_sentence_that_breaks_it_is_retried_unseen(self):
        conn = _db()
        runtime = _Replies(
            "How about $14,000 and we call it done?",
            "Best I can do right now is $15,000.",
        )
        streamer = _Streamer()
        result = await _say(conn, runtime, _FIRST_OFFER, streamer=streamer)
        assert streamer.tokens == [] and streamer.finals == []
        assert result.npc_utterance == "Best I can do right now is $15,000."
        assert result.streamed_line is None
        assert "checking" in streamer.stages

    @pytest.mark.asyncio
    async def test_a_line_that_leaves_the_figure_out_is_finished_on_the_socket(self):
        conn = _db()
        streamer = _Streamer()
        result = await _say(conn, _Replies("Hmm. Let me think about that."), _FIRST_OFFER, streamer=streamer)
        shown = "Hmm. Let me think about that. " + _COUNTER_LINE
        assert "".join(streamer.tokens) == shown
        assert streamer.finals == [shown]
        assert result.npc_utterance == shown
        assert result.closing_line is None

    @pytest.mark.asyncio
    async def test_a_hold_cut_short_says_where_the_character_stands(self):
        conn = _db()
        await _say(conn, _Replies("I can come down to $15,000."), _FIRST_OFFER)
        runtime = _Replies("I hear you. Tell you what, $14,500 and it's yours.")
        streamer = _Streamer()
        result = await _say(conn, runtime, "Thirteen thousand, like I said.", streamer=streamer)
        assert result.npc_utterance.startswith("I hear you. ")
        assert "$15,000" in result.npc_utterance and "14,500" not in result.npc_utterance
        assert streamer.finals == [result.npc_utterance]
        assert _ledger(conn)["position"] == 15000


# ---------------------------------------------------------------------------
# A figure that only comes up is asked about, not acted on
# ---------------------------------------------------------------------------

# $14,200 is the next figure Ray would give: offered, it is a deal at once.
_NAMED = "I saw your competitor's ad, 14,200."
_HOLDS = "I hear you, but I'm at $14,600 on this one."
_ASKS = "Are you offering $14,200?"
_RULING_LINE = f"My price is $14,600. That is where I am. {_ASKS}"


async def _at_14600() -> sqlite3.Connection:
    conn = _db()
    await _say(conn, _Replies("I can come down to $15,000."), _FIRST_OFFER)
    await _say(conn, _Replies("Fair enough. $14,600."), "The comps are lower than that.")
    assert (_ledger(conn)["position"], _ledger(conn)["last_offer"]) == (14600, 13000)
    return conn


def _nothing_moved(conn: sqlite3.Connection) -> None:
    ledger = _ledger(conn)
    assert (ledger["position"], ledger["last_offer"], ledger["best_offer"]) == (14600, 13000, 13000)
    assert ledger.get("agreed") is None
    assert (ledger["rows"][-1]["named"], ledger["rows"][-1]["asked_offer"]) == (14200, 14200)


class TestAFigureThatOnlyComesUp:
    @pytest.mark.asyncio
    async def test_the_model_is_told_it_is_no_offer_and_to_ask(self):
        conn = await _at_14600()
        runtime = _Replies(f"I'm at $14,600. {_ASKS}")
        result = await _say(conn, runtime, _NAMED)
        _, user = _prompts(runtime)
        assert "the buyer mentions $14,200 without plainly offering it" in user
        assert "do not agree to it, do not move toward it" in user
        assert f'End your reply by asking the buyer plainly: "{_ASKS}"' in user
        # A reply that does as it is told is the turn, as written.
        assert result.npc_utterance == f"I'm at $14,600. {_ASKS}"
        assert len(runtime.requests) == 1 and _parse_kinds(conn) == []
        assert result.ending_type is None
        _nothing_moved(conn)

    @pytest.mark.asyncio
    async def test_a_model_that_takes_it_for_an_offer_closes_nothing(self):
        conn = await _at_14600()
        runtime = _Replies("$14,200 works. You've got yourself a deal.", "Sold at $14,200!")
        result = await _say(conn, runtime, _NAMED)
        assert result.npc_utterance == _RULING_LINE
        assert result.ending_type is None
        assert len(runtime.requests) == 2
        _nothing_moved(conn)

    @pytest.mark.asyncio
    async def test_a_reply_that_holds_and_does_not_ask_has_the_question_added(self):
        conn = await _at_14600()
        runtime = _Replies(_HOLDS)
        result = await _say(conn, runtime, _NAMED)
        assert result.npc_utterance == f"{_HOLDS} {_ASKS}"
        assert len(runtime.requests) == 1
        _nothing_moved(conn)

    @pytest.mark.asyncio
    async def test_the_question_is_added_to_a_streamed_line_on_the_socket(self):
        conn = await _at_14600()
        streamer = _Streamer()
        result = await _say(conn, _Replies(_HOLDS), _NAMED, streamer=streamer)
        shown = f"{_HOLDS} {_ASKS}"
        assert "".join(streamer.tokens) == shown
        assert streamer.finals == [shown]
        assert result.npc_utterance == shown
        _nothing_moved(conn)

    @pytest.mark.asyncio
    async def test_a_yes_makes_it_the_offer_and_the_deal_is_at_the_buyers_figure(self):
        conn = await _at_14600()
        await _say(conn, _Replies(f"I'm at $14,600. {_ASKS}"), _NAMED)
        runtime = _Replies("$14,200. You've got yourself a deal.")
        result = await _say(conn, runtime, "Yes.")
        _, user = _prompts(runtime)
        assert "the buyer offers $14,200, in answer to your question" in user
        assert result.ending_type == "success"
        ledger = _ledger(conn)
        assert (ledger["agreed"], ledger["rows"][-1]["offer_how"]) == (14200, "confirmed")

    @pytest.mark.asyncio
    async def test_a_yes_to_nothing_is_not_a_deal(self):
        # No question was asked: "Yes." is a yes to nothing, and Ray's
        # $14,600 is not the buyer's own figure to shake on.
        conn = await _at_14600()
        result = await _say(conn, _Replies("So where are you?"), "Yes.")
        assert result.ending_type is None
        assert _ledger(conn).get("agreed") is None and _ledger(conn)["position"] == 14600


# ---------------------------------------------------------------------------
# A last offer that comes with terms, through a whole turn
# ---------------------------------------------------------------------------

LEASE = {
    "summary": "Patricia's rent comes down in steps; her lowest comes only with a longer lease.",
    "moves": [
        {"id": "cited_market", "label": "Cited market rents", "detect": {"phrases": ["market", "listings"]}},
        {
            "id": "offered_term",
            "label": "Offered a longer lease",
            "detect": {"phrases": ["18 month", "18-month", "longer lease"]},
        },
    ],
    "negotiation": {
        "quantity": {"label": "rent", "unit": "usd_per_month"},
        "player_wants": "lower",
        "player_party": "the tenant",
        "plausible": [1000, 2500],
        "opening": 1624,
        "ladder": [1595, 1570],
        "concede_on": ["offer", "cited_market"],
        "min_raise": 10,
        "final": {
            "value": 1540,
            "note": "on an 18-month lease",
            "concede_on": ["offered_term"],
            "conditional": True,
            "terms": ["18 month", "eighteen month"],
            "without_terms": ["12 month", "twelve month"],
        },
        "limit": 1540,
    },
}
_LAST_OFFER = "With an 18-month lease I can do $1,540 a month. That is my final offer."
_BOTH_OFFERS = "My final offer is $1,540 a month, on an 18-month lease. Without those terms, it is $1,570 a month."


async def _to_the_last_offer(said: str = _LAST_OFFER, streamer=None):
    """Down Patricia's two steps, then the longer lease brings out her last offer, which she says as ``said``."""
    conn = _db()
    info = _info(LEASE)
    await _say(conn, _Replies("I can come down to $1,595 a month."), "How about 1,500?", info=info)
    await _say(conn, _Replies("All right. $1,570 a month."), "Market listings are lower.", info=info)
    result = await _say(conn, _Replies(said), "What if I signed an 18-month lease?", info=info, streamer=streamer)
    ledger = _ledger(conn)
    assert (ledger["position"], ledger["plain_position"], ledger.get("agreed")) == (1540, 1570, None)
    return conn, info, result


class TestALastOfferThatComesWithTerms:
    @pytest.mark.asyncio
    async def test_said_with_its_terms_it_goes_out_as_written(self):
        streamer = _Streamer()
        conn, _, result = await _to_the_last_offer(streamer=streamer)
        assert result.npc_utterance == _LAST_OFFER and streamer.finals == [_LAST_OFFER]
        assert _parse_kinds(conn) == []

    @pytest.mark.asyncio
    async def test_said_without_them_it_has_them_added(self):
        said = "That changes things. I can do $1,540 a month."
        conn, _, result = await _to_the_last_offer(said)
        assert result.npc_utterance == f"{said} {_BOTH_OFFERS}"
        assert "logic_violation_detected" in _parse_kinds(conn)

    @pytest.mark.asyncio
    async def test_a_streamed_line_is_finished_on_the_socket(self):
        # Sentence by sentence nothing was wrong: the terms could still have
        # been coming. What was shown stands, and the terms are said after it.
        said = "That changes things. I can do $1,540 a month."
        streamer = _Streamer()
        _, _, result = await _to_the_last_offer(said, streamer)
        shown = f"{said} {_BOTH_OFFERS}"
        assert "".join(streamer.tokens) == shown and streamer.finals == [shown]
        assert result.npc_utterance == shown

    @pytest.mark.asyncio
    async def test_the_terms_put_on_the_other_figure_are_never_shown(self):
        streamer = _Streamer()
        _, _, result = await _to_the_last_offer("I hear you. On an 18-month lease it is $1,570 a month.", streamer)
        shown = "I hear you. $1,540 a month, on an 18-month lease. That is my final offer."
        assert "".join(streamer.tokens) == shown and result.npc_utterance == shown
        assert "1,570" not in "".join(streamer.tokens)

    @pytest.mark.asyncio
    async def test_it_is_taken_by_name_and_the_deal_is_closed_with_its_terms(self):
        conn, info, _ = await _to_the_last_offer()
        runtime = _Replies("Wonderful. $1,540 a month it is.")
        result = await _say(conn, runtime, "I'll take the 18-month lease.", info=info)
        _, user = _prompts(runtime)
        assert "the tenant accepts your rent of $1,540 a month (on an 18-month lease)" in user
        assert result.ending_type == "success"
        assert result.npc_utterance == (
            "Wonderful. $1,540 a month it is. $1,540 a month, on an 18-month lease. You have a deal."
        )
        ledger = _ledger(conn)
        assert (ledger["agreed"], ledger["outcome"]["terms"]) == (1540, "on an 18-month lease")

    @pytest.mark.asyncio
    async def test_the_other_offer_is_taken_by_name_without_them(self):
        conn, info, _ = await _to_the_last_offer()
        runtime = _Replies("Great, $1,570 a month. I'll write up the 18-month lease.")
        result = await _say(conn, runtime, "I'll take the twelve months.", info=info)
        assert result.ending_type == "success"
        assert "18-month" not in result.npc_utterance and "$1,570 a month" in result.npc_utterance
        ledger = _ledger(conn)
        assert ledger["agreed"] == 1570 and "terms" not in ledger["outcome"]

    @pytest.mark.asyncio
    async def test_only_named_it_is_asked_about_and_the_yes_closes_it(self):
        conn, info, _ = await _to_the_last_offer()
        asked = await _say(conn, _Replies("Good choice."), "The 18-month one.", info=info)
        assert asked.ending_type is None and _ledger(conn).get("agreed") is None
        assert asked.npc_utterance == "Good choice. So do we have a deal at $1,540 a month, on an 18-month lease?"
        closing = "$1,540 a month on the 18-month lease. I'll draw up the renewal."
        closed = await _say(conn, _Replies(closing), "Yes.", info=info)
        assert closed.ending_type == "success" and closed.npc_utterance == closing
        ledger = _ledger(conn)
        assert (ledger["agreed"], ledger["rows"][-1]["answered_deal"]) == (1540, True)

    @pytest.mark.asyncio
    async def test_a_line_that_only_mentions_the_lease_closes_nothing(self):
        conn, info, _ = await _to_the_last_offer()
        for line, said in [
            ("18 months is a long time.", "Take your time. Both offers stand."),
            ("I'll take the 18-month lease if you fix the dishwasher.", "The dishwasher is not part of this."),
        ]:
            result = await _say(conn, _Replies(said), line, info=info)
            assert result.ending_type is None and _ledger(conn).get("agreed") is None, line
            assert result.npc_utterance == said


# ---------------------------------------------------------------------------
# The ledger travels with the session
# ---------------------------------------------------------------------------


class TestTheLedgerTravels:
    @pytest.mark.asyncio
    async def test_a_branch_starts_from_the_ledger_at_the_fork(self):
        conn = _db()
        await _say(conn, _Replies("I can come down to $15,000."), _FIRST_OFFER)
        await _say(conn, _Replies("All right. I can do $14,600."), "The comps say fourteen. $13,500.")
        assert _ledger(conn)["position"] == 14600
        branch_id, _ = fork_session(parent_session_id="s", fork_turn_number=2, conn=conn)
        assert _ledger(conn, branch_id)["position"] == 15000
        assert _ledger(conn, branch_id)["steps"] == 1
        # A branch at the first turn starts from the opening figure.
        first_id, _ = fork_session(parent_session_id="s", fork_turn_number=1, conn=conn)
        assert _row(conn, first_id)["logic_state_json"] is None

    @pytest.mark.asyncio
    async def test_a_ruling_that_fails_costs_the_turn_its_ruling_and_never_the_ledger(self, monkeypatch):
        # A figure hundreds of digits long once raised inside the ruling, and
        # the turn then wrote the ledger back as nothing: every step conceded
        # so far was forgotten and the negotiation started over. Whatever
        # fails inside a ruling, the ledger of the turns before it stays.
        conn = _db()
        await _say(conn, _Replies("I can come down to $15,000."), _FIRST_OFFER)
        before = _ledger(conn)
        assert before["position"] == 15000 and before["steps"] == 1

        def broken(*args: Any, **kwargs: Any) -> None:
            raise OverflowError("cannot convert float infinity to integer")

        with monkeypatch.context() as patched:
            patched.setattr("convsim_core.services.turn_pipeline.begin_turn", broken)
            result = await _say(conn, _Replies("Let me think about that."), "How about this much?")
        assert result.npc_utterance, "the turn is still played"
        assert _ledger(conn) == before
        snapshot = conn.execute(
            "SELECT state_snapshot_json FROM turn_session_turns WHERE session_id = 's' "
            "AND state_snapshot_json IS NOT NULL ORDER BY turn_number DESC LIMIT 1"
        ).fetchone()
        assert json.loads(snapshot["state_snapshot_json"])["logic_state"] == before
        # The next turn starts from it: the second step, not the first again.
        await _say(conn, _Replies("All right. I can do $14,600."), "The comps say fourteen. $13,500.")
        assert _ledger(conn)["position"] == 14600

    @pytest.mark.asyncio
    async def test_a_ledger_that_cannot_be_loaded_is_written_back_as_it_was(self, monkeypatch):
        conn = _db()
        await _say(conn, _Replies("I can come down to $15,000."), _FIRST_OFFER)
        before = _ledger(conn)

        def broken(*args: Any, **kwargs: Any) -> None:
            raise ValueError("the stored state does not parse")

        with monkeypatch.context() as patched:
            patched.setattr("convsim_core.services.turn_pipeline.session_logic_state", broken)
            result = await _say(conn, _Replies("Let me think about that."), "How about this much?")
        assert result.npc_utterance
        assert _ledger(conn) == before

    @pytest.mark.asyncio
    async def test_a_conversation_begun_before_the_rules_goes_on_without_them(self):
        # Two turns played on a version that kept no ledger. Read as the
        # scenario's opening state, "Deal." closed at the $15,500 sticker,
        # to a buyer who had just been told $14,000.
        conn = _db()
        conn.execute("UPDATE turn_sessions SET turn_count = 2")
        assert begun_without_logic(_row(conn))
        runtime = _Replies("$14,000 it is. You've got a deal.")
        result = await _say(conn, runtime, "Deal.")
        assert result.npc_utterance == "$14,000 it is. You've got a deal."
        assert len(runtime.requests) == 1 and result.logic_view is None
        assert "RULING" not in _prompts(runtime)[1]
        row = _row(conn)
        assert (row["logic_state_json"], row["turn_count"]) == (None, 3)
        assert _events(conn, "scenario_logic") == []

    @pytest.mark.asyncio
    async def test_a_branch_of_such_a_conversation_has_no_ledger_and_one_at_its_first_turn_has(self):
        conn = _db()
        await _say(conn, _Replies("I can come down to $15,000."), _FIRST_OFFER)
        # The snapshot as the version before the rules wrote it.
        conn.execute(
            "UPDATE turn_session_turns SET state_snapshot_json = ? WHERE turn_number = 2",
            (json.dumps({"state_vars": {}, "fired_events": []}),),
        )
        await _say(conn, _Replies("All right. I can do $14,600."), "The comps say fourteen. $13,500.")
        later, _ = fork_session(parent_session_id="s", fork_turn_number=2, conn=conn)
        first, _ = fork_session(parent_session_id="s", fork_turn_number=1, conn=conn)
        logic = _info().logic
        assert begun_without_logic(_row(conn, later)) and session_logic_state(logic, _row(conn, later)) is None
        assert session_logic_state(logic, _row(conn, first)).position == 15500

    @pytest.mark.asyncio
    async def test_a_conversation_stopped_for_safety_on_its_first_turn_keeps_its_opening_state(self):
        conn = _db()
        result = await _say(conn, _Replies(), "I want to kill myself.")
        assert result.ending_type == "safety_stop"
        assert _ledger(conn)["position"] == 15500 and _ledger(conn)["steps"] == 0
        assert not begun_without_logic(_row(conn))

    @pytest.mark.asyncio
    async def test_a_figure_too_long_to_be_a_price_is_no_offer_and_breaks_nothing(self):
        conn = _db()
        await _say(conn, _Replies("I can come down to $15,000."), _FIRST_OFFER)
        for huge in ("9" * 400, "$" + "9" * 400, "9" * 400 + " dollars", "九" * 60 + "円"):
            await _say(conn, _Replies("I'm staying at $15,000."), f"I'll pay {huge} for it.")
            ledger = _ledger(conn)
            assert ledger["position"] == 15000 and ledger["steps"] == 1, huge[:12]
            assert ledger["agreed"] is None

    @pytest.mark.asyncio
    async def test_a_scenario_without_logic_plays_as_before(self):
        conn = _db()
        info = dataclasses.replace(_info(), logic=None)
        result = await _say(conn, _Replies("How about $14,000 and we call it done?"), _FIRST_OFFER, info=info)
        assert result.npc_utterance == "How about $14,000 and we call it done?"
        assert result.logic_view is None
        assert _row(conn)["logic_state_json"] is None
        assert _events(conn, "scenario_logic") == []


# ---------------------------------------------------------------------------
# The line added after a last reply that ends in a question
# ---------------------------------------------------------------------------


class TestTheLineAddedToClose:
    """A conversation can end on a reply that asks something. One more line is
    asked of the model then, and it is held to the ruling like the reply was."""

    _HOLDS = "I'm staying at $15,000 on this one. Want to think it over?"

    async def _out_of_time(self, closing: str, *, streamer=None):
        conn = _db()
        await _say(conn, _Replies("I can come down to $15,000."), _FIRST_OFFER)
        runtime = _Replies(self._HOLDS, closing)
        result = await _say(conn, runtime, "I'll give you $13,000.", max_turns=2, streamer=streamer)
        assert result.ending_type == "timeout" and _ledger(conn).get("agreed") is None
        return conn, runtime, result

    @pytest.mark.asyncio
    @pytest.mark.parametrize("closing", [
        "Okay, deal. $13,000 it is, come by tomorrow and we'll sign.",
        "Alright, I can do $13,900 with the tires.",
        "I'll get the paperwork started for you.",
        "Congratulations on your new car!",
        "Glad we could come to an agreement.",
    ])
    async def test_a_deal_nobody_made_is_not_added(self, closing):
        conn, _, result = await self._out_of_time(closing)
        assert result.npc_utterance == self._HOLDS and result.closing_line is None
        assert "closing_line_skipped" in _parse_kinds(conn)

    @pytest.mark.asyncio
    async def test_what_the_rules_allow_of_it_is_kept(self):
        streamer = _Streamer()
        _, runtime, result = await self._out_of_time(
            "Alright, I can do $13,900 with the tires. Take care now.", streamer=streamer
        )
        assert result.npc_utterance == f"{self._HOLDS} Take care now."
        assert result.closing_line == "Take care now."

    @pytest.mark.asyncio
    async def test_the_model_is_told_where_it_was_left(self):
        _, runtime, result = await self._out_of_time("My price is $15,000. Take care now.")
        assert result.npc_utterance == f"{self._HOLDS} My price is $15,000. Take care now."
        asked = _prompts(runtime, 1)[1]
        assert "nothing is agreed: your price is still $15,000" in asked

    @pytest.mark.asyncio
    @pytest.mark.parametrize("closing", [
        "Sorry we couldn't make the numbers work today.",
        "I'll write it up at $14,200.",
        "Maybe next time.",
    ])
    async def test_a_deal_that_was_made_is_not_unmade(self, closing):
        # Paid too much, it is a failure for the buyer, and still a sale for Ray.
        conn = _db()
        sold = "$15,500, out the door. You've got yourself a deal. Shall we step inside?"
        runtime = _Replies(sold, closing)
        result = await _say(conn, runtime, "Deal.")
        assert (result.ending_type, _ledger(conn)["agreed"]) == ("failure", 15500)
        assert result.npc_utterance == sold
        asked = _prompts(runtime, 1)[1]
        assert "The two of you have a deal at $15,500" in asked
        assert "did not go the other person's way" not in asked


# ---------------------------------------------------------------------------
# A staged conversation: the engine names the stage, and holds the reply to it
# ---------------------------------------------------------------------------

REFUND = {
    "summary": "Jordan cannot refund a blender past its return window until the warranty is on the table.",
    "facts": [{"id": "price", "label": "Price paid", "value": 89.99, "unit": "usd"}],
    "moves": [
        {"id": "cited_warranty", "label": "Cited the warranty", "detect": {"phrases": ["warranty"]}},
        {"id": "gave_order", "label": "Gave the order number", "detect": {"phrases": ["order number"]}},
        {
            "id": "threatened",
            "label": "Threatened Jordan",
            "description": "The player threatens Jordan or the store.",
            "detect": {"model": True},
            "visibility": "hidden",
        },
    ],
    "stages": [
        {
            "id": "policy",
            "label": "Store policy",
            "instruction": "State the 90-day return window. Be kind and do not bend it.",
            "advance_on": ["cited_warranty"],
            "withhold": ["refund", "replacement", "store credit"],
            "line": [
                "I'm sorry, the return window on this one was 90 days.",
                "I wish I could, but it's past the 90 days.",
            ],
        },
        {
            "id": "verify",
            "label": "Checking the order",
            "instruction": "The warranty changes things. Ask for the order number.",
            "advance_on": ["gave_order"],
            "withhold": ["refund"],
            "line": "Let me look that up. What's the order number?",
        },
        {
            "id": "resolve",
            "label": "Resolution",
            "instruction": "Offer a replacement under the manufacturer's warranty.",
            "advance_on": ["any_reply"],
            "ends": "success",
        },
    ],
    "fail_on": [{"move": "threatened", "at_least": 2}],
    "numbers": {"strict_money": True},
    "show_stages": True,
}
_POLICY_LINE = "I wish I could, but it's past the 90 days."


def _staged() -> ScenarioInfo:
    return _info(REFUND)


def _calm(line: str, **fields: Any) -> dict:
    return _turn(line, player_moves={"threatened": False}, **fields)


class TestAStagedConversation:
    @pytest.mark.asyncio
    async def test_the_ruling_names_the_stage_and_what_it_holds_back(self):
        conn = _db()
        runtime = _Replies(_calm("I'm sorry, the window on this one was 90 days."))
        result = await _say(conn, runtime, "This blender died. I want my money back.", info=_staged())
        system, user = _prompts(runtime)
        assert "moves through set stages" in system
        assert "You are in stage 1 of 3, Store policy." in user
        assert 'do not grant, offer or promise "refund", "replacement", "store credit"' in user
        # Stages still to come are the engine's to reveal, one at a time.
        assert "Resolution" not in system + user and "order number" not in system + user
        assert result.npc_utterance == "I'm sorry, the window on this one was 90 days."
        assert result.logic_view["stage"]["index"] == 1

    @pytest.mark.asyncio
    async def test_a_grant_the_stage_holds_back_never_reaches_the_player(self):
        conn = _db()
        runtime = _Replies(
            _calm("Of course! Let me process that refund for you right away."),
            _calm("Sure thing, I'll get you a replacement."),
        )
        result = await _say(conn, runtime, "I want my money back.", info=_staged())
        assert result.npc_utterance == _POLICY_LINE
        assert len(runtime.requests) == 2, "asked once more, told what was wrong"
        assert "holds back" in _prompts(runtime, 1)[1]
        kinds = _parse_kinds(conn)
        assert kinds.count("logic_violation_detected") == 1
        assert "logic_retry_discarded" in kinds and "logic_reply_repaired" in kinds
        assert _ledger(conn)["stage"] == 0

    @pytest.mark.asyncio
    async def test_a_retry_that_holds_the_line_is_kept(self):
        conn = _db()
        runtime = _Replies(
            _calm("Let me process that refund for you."),
            _calm("I can't offer a refund on this one, I'm afraid. It's past 90 days."),
        )
        result = await _say(conn, runtime, "I want my money back.", info=_staged())
        assert result.npc_utterance == "I can't offer a refund on this one, I'm afraid. It's past 90 days."
        assert "logic_retry_kept" in _parse_kinds(conn)

    @pytest.mark.asyncio
    async def test_a_streamed_grant_is_cut_and_the_stage_line_finishes_it(self):
        conn = _db()
        streamer = _Streamer()
        runtime = _Replies(_calm("I hear you, I really do. Let me process that refund for you."))
        result = await _say(conn, runtime, "I want my money back.", info=_staged(), streamer=streamer)
        shown = "I hear you, I really do. " + _POLICY_LINE
        assert "".join(streamer.tokens) == shown and streamer.finals == [shown]
        assert result.npc_utterance == shown
        assert "refund" not in "".join(streamer.tokens)

    @pytest.mark.asyncio
    async def test_a_move_code_finds_is_answered_from_the_next_stage(self):
        conn = _db()
        runtime = _Replies(_calm("Oh, that changes things. What's the order number?"))
        result = await _say(conn, runtime, "It has a one-year warranty.", info=_staged())
        _, user = _prompts(runtime)
        assert "the player cited the warranty" in user
        assert "moves on to stage 2 of 3, Checking the order" in user
        assert _ledger(conn)["stage"] == 1 and _ledger(conn)["stage_replies"] == 1
        assert result.logic_view["stage"] == {
            "index": 2, "total": 3, "label": "Checking the order", "done": False,
            "steps": ["Store policy", "Checking the order", "Resolution"],
        }
        assert [o["done"] for o in result.logic_view["objectives"]] == [True, False]
        event = _events(conn, "scenario_logic")[-1]
        assert event["ruling"]["stage"] == 1 and event["ruling"]["stage_done_by"] == "cited_warranty"

    @pytest.mark.asyncio
    async def test_the_last_stage_ends_the_conversation_on_the_players_next_line(self):
        conn = _db()
        info = _staged()
        await _say(conn, _Replies(_calm("What's the order number?")), "It's under warranty.", info=info)
        second = await _say(
            conn, _Replies(_calm("Found it. I can send a replacement under the warranty.")),
            "The order number is 4471.", info=info,
        )
        assert second.ending_type is None and _ledger(conn)["stage"] == 2
        runtime = _Replies(_calm("You're welcome. It'll ship tomorrow."))
        last = await _say(conn, runtime, "A replacement works. Thank you.", info=info)
        assert "The last stage, Resolution, is complete." in _prompts(runtime)[1]
        assert "last line of the conversation" in _prompts(runtime)[1]
        assert last.ending_type == "success" and last.new_flow_state == "Ended"
        assert last.logic_view["outcome"]["id"] == "resolve"
        assert last.logic_view["stage"]["done"] is True

    @pytest.mark.asyncio
    async def test_a_meter_cannot_end_a_staged_conversation_in_success(self):
        conn = _db()
        await _say(conn, _Replies(_calm("It's past 90 days.")), "Please?", info=_staged())
        # A meter over its success threshold: in a scenario without logic this ends it.
        conn.execute(
            "UPDATE turn_sessions SET state_vars_json = ?",
            (json.dumps({"deal_progress": 95, "concession_level": 0, "perceived_fairness": 50}),),
        )
        conn.commit()
        result = await _say(conn, _Replies(_calm("Still past 90 days, I'm sorry.")), "Please?", info=_staged())
        assert result.new_state_vars["deal_progress"] == 95
        assert result.ending_type is None

    @pytest.mark.asyncio
    async def test_a_failing_move_the_model_reports_ends_it_at_its_count(self):
        conn = _db()
        info = _staged()
        threat = {"threatened": True}
        first = await _say(
            conn, _Replies(_turn("There's no need for that.", player_moves=threat)),
            "I'll make you regret this.", info=info,
        )
        assert first.ending_type is None
        second = await _say(
            conn, _Replies(_turn("I'm going to end this here.", player_moves=threat)),
            "You'll be sorry.", info=info,
        )
        assert second.ending_type == "failure"
        assert second.logic_view["outcome"] is None or "Threatened" not in json.dumps(second.logic_view["objectives"])
        assert _ledger(conn)["outcome"]["id"] == "threatened"

    @pytest.mark.asyncio
    async def test_the_read_ahead_of_a_staged_turn_is_a_prefix_of_it(self):
        conn = _db()
        info = _staged()
        ahead = _Replies("")
        assert await prewarm_next_turn(
            _row(conn), info.get_scenario_data("standard"), ahead, conn,
            state_variable_overrides=info.state_variable_overrides, logic=info.logic,
        )
        runtime = _Replies(_calm("It's past 90 days."))
        await _say(conn, runtime, "I want my money back.", info=info)
        ahead_system, ahead_user = _prompts(ahead)
        system, user = _prompts(runtime)
        assert ahead_system == system
        assert user.startswith(ahead_user)
        assert "stage 1 of 3" not in ahead_user and "stage 1 of 3" in user


# ---------------------------------------------------------------------------
# A line that answers nothing yet, and an ask that comes too early
# ---------------------------------------------------------------------------

INTERVIEW = {
    "summary": "Dana waits for an answer.",
    "moves": [{"id": "gave_example", "label": "Gave an example", "description": "An example.", "detect": {"model": True}}],
    "stages": [
        {"id": "pressure", "label": "Pressure", "instruction": "Ask about pressure.", "advance_on": ["any_reply"], "wants_answer": True},
        {"id": "mistake", "label": "A mistake", "instruction": "Ask about a mistake.", "advance_on": ["any_reply"], "ends": "success"},
    ],
}


class TestALineThatAnswersNothingYet:
    """The question stands. Said again after a hello, it is no repetition; after a question back it has to be in new words."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("streamed", [False, True])
    async def test_what_is_said_again_after_a_hello_is_no_repetition(self, streamed):
        conn = _db()
        runtime = _Replies(_turn(_OPENING, player_moves={"gave_example": False}))
        result = await _say(conn, runtime, "Hello! Thanks for having me.", info=_info(INTERVIEW), streamer=_Streamer() if streamed else None)
        assert result.npc_utterance == _OPENING and len(runtime.requests) == 1
        assert _ledger(conn)["stage"] == 0

    @pytest.mark.asyncio
    @pytest.mark.parametrize("streamed", [False, True])
    async def test_a_question_back_is_not_answered_with_the_same_line_again(self, streamed):
        """Asked "Could you put that in writing?", Diane said the whole of her last line once more."""
        conn, info, none = _db(), _info(INTERVIEW), {"gave_example": False}
        said = "I mean a day when everything went wrong at once. What did you do?"
        await _say(conn, _Replies(_turn(said, player_moves=none)), "Sorry, what do you mean by pressure?", info=info)
        other = "At work, or anywhere else. What did you do?"
        runtime = _Replies(_turn(said, player_moves=none), _turn(other, player_moves=none))
        streamer = _Streamer()
        result = await _say(conn, runtime, "Do you mean at work?", info=info, streamer=streamer if streamed else None)
        assert result.npc_utterance == other and len(runtime.requests) == 2
        assert "went wrong" not in "".join(streamer.tokens), "the repeat was never shown"
        assert _ledger(conn)["stage"] == 0

    @pytest.mark.asyncio
    async def test_nor_with_the_same_question(self):
        conn, info, none = _db(), _info(INTERVIEW), {"gave_example": False}
        await _say(conn, _Replies(_turn("A deadline, say. What was your first step to move forward?", player_moves=none)), "Sorry, what do you mean by pressure?", info=info)
        other = "Eight engineers. I'd still like to hear how you began."
        runtime = _Replies(_turn("Eight. What was your first step to move forward?", player_moves=none), _turn(other, player_moves=none))
        result = await _say(conn, runtime, "Do you mean at work?", info=info)
        assert result.npc_utterance == other and len(runtime.requests) == 2

    @pytest.mark.asyncio
    async def test_after_an_answer_it_is_one(self):
        conn = _db()
        runtime = _Replies(_turn(_OPENING, player_moves={"gave_example": False}), _turn("And a mistake you made?", player_moves={"gave_example": False}))
        result = await _say(conn, runtime, "Last spring our database went down on a Friday.", info=_info(INTERVIEW))
        assert result.npc_utterance == "And a mistake you made?" and len(runtime.requests) == 2
        assert _ledger(conn)["stage"] == 1


COFFEE_LINE = {
    "summary": "Jordan says yes to somebody who has taken an interest.",
    "moves": [
        {"id": "curious", "label": "Asked about them", "detect": {"phrases": ["what about you"]}},
        {"id": "asked_out", "label": "Asked them out", "detect": {"phrases": ["dinner with me"]}},
    ],
    "stages": [
        {
            "id": "talk", "label": "Getting talking", "instruction": "Chat.", "advance_on": ["asked_out"], "needs": ["curious"],
            "unmet": "Give a soft non-answer that means not yet.", "unmet_line": "Ask me again when we've actually talked.",
            "withhold": ["i'd love to", "(works|work) for me"], "line": "What do you usually get here?",
        },
        {"id": "answer", "label": "The answer", "instruction": "Say yes.", "advance_on": ["any_reply"], "ends": "success"},
    ],
}


class TestAnAskThatComesTooEarly:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("streamed", [False, True])
    async def test_the_scenario_s_own_answer_is_given_at_once(self, streamed):
        """A second try by the model costs the player a wait, and gave in again as often as not."""
        conn = _db()
        runtime = _Replies(_turn("I'd love to! Friday works for me.", player_moves={}))
        streamer = _Streamer()
        result = await _say(conn, runtime, "Would you have dinner with me?", info=_info(COFFEE_LINE), streamer=streamer if streamed else None)
        assert result.npc_utterance == "Ask me again when we've actually talked."
        assert len(runtime.requests) == 1
        assert streamer.tokens == [], "nothing that gave in was ever shown"
        assert _ledger(conn)["stage"] == 0

    @pytest.mark.asyncio
    async def test_a_line_that_gives_in_to_no_ask_is_tried_again(self):
        conn = _db()
        runtime = _Replies(_turn("I'd love to!", player_moves={}), _turn("The flat white, mostly.", player_moves={}))
        result = await _say(conn, runtime, "What's good here?", info=_info(COFFEE_LINE))
        assert result.npc_utterance == "The flat white, mostly." and len(runtime.requests) == 2


# ---------------------------------------------------------------------------
# What an order leaves open is asked about, whatever the model says
# ---------------------------------------------------------------------------

CAFE = {
    "summary": "The simulator keeps the bill.",
    "moves": [
        {"id": "ordered", "label": "Ordered from the menu", "detect": {"order": True}},
        {"id": "asked_bill", "label": "Asked for the bill", "detect": {"phrases": ["cuánto es"]}},
    ],
    "order": {
        "unit": "eur",
        "items": [
            {"id": "cafe", "label": "café", "price": 1.40, "phrases": ["café"], "counts_as": "ordered"},
            {"id": "te", "label": "té", "price": 1.60, "phrases": ["té"], "counts_as": "ordered"},
        ],
        "bill_on": "asked_bill",
        "lines": {
            "bill": "Son {total}, por favor.",
            "in_place": "¿Te pongo {items} en lugar de algo que ya has pedido, o además?",
        },
    },
    "stages": [
        {"id": "counter", "label": "At the counter", "instruction": "Serve them.", "advance_on": ["asked_bill"], "needs": ["ordered"]},
        {"id": "pay", "label": "Paying", "instruction": "Give the bill.", "advance_on": ["any_reply"], "ends": "success"},
    ],
}
_IN_PLACE = "¿Te pongo té en lugar de algo que ya has pedido, o además?"


class TestAnOrderThatLeavesSomethingOpen:
    @staticmethod
    async def _with_a_coffee() -> tuple[sqlite3.Connection, ScenarioInfo]:
        conn, info = _db(), _info(CAFE)
        await _say(conn, _Replies(_turn("¡Marchando un café!", player_moves={})), "Un café, por favor.", info=info)
        assert _ledger(conn)["tab"] == {"cafe": 1}
        return conn, info

    @pytest.mark.asyncio
    async def test_a_streamed_reply_that_does_not_ask_is_finished_on_the_socket(self):
        conn, info = await self._with_a_coffee()
        streamer = _Streamer()
        runtime = _Replies(_turn("¡Un té! ¿Y para comer?", player_moves={}))
        result = await _say(conn, runtime, "Mejor un té.", info=info, streamer=streamer)
        assert "may want té in place of something on the bill, or as well as it" in _prompts(runtime)[1]
        shown = f"¡Un té! ¿Y para comer? {_IN_PLACE}"
        assert "".join(streamer.tokens) == shown and streamer.finals == [shown]
        assert result.npc_utterance == shown and len(runtime.requests) == 1
        assert "logic_line_added" in _parse_kinds(conn)
        ledger = _ledger(conn)
        assert ledger["tab"] == {"cafe": 1} and ledger["placing"] == [["te", 1]]
        # The answer is read by that question.
        await _say(conn, _Replies(_turn("¡Marchando!", player_moves={})), "En su lugar.", info=info)
        assert _ledger(conn)["tab"] == {"te": 1} and _ledger(conn)["placing"] == []

    @pytest.mark.asyncio
    async def test_a_reply_nobody_has_seen_is_finished_without_a_second_call(self):
        conn, info = await self._with_a_coffee()
        runtime = _Replies(_turn("¡Un té! ¿Y para comer?", player_moves={}))
        result = await _say(conn, runtime, "Mejor un té.", info=info)
        assert result.npc_utterance == f"¡Un té! ¿Y para comer? {_IN_PLACE}"
        assert len(runtime.requests) == 1 and "logic_reply_repaired" in _parse_kinds(conn)

    @pytest.mark.asyncio
    async def test_a_reply_that_asks_in_its_own_words_is_left_alone(self):
        conn, info = await self._with_a_coffee()
        streamer = _Streamer()
        line = "¡Claro! ¿El té en lugar del café, o los dos?"
        result = await _say(conn, _Replies(_turn(line, player_moves={})), "Mejor un té.", info=info, streamer=streamer)
        assert result.npc_utterance == line and streamer.finals == [line]
        assert "logic_line_added" not in _parse_kinds(conn)


# ---------------------------------------------------------------------------
# A verdict decided on the player's last line
# ---------------------------------------------------------------------------

PANEL = {
    "summary": "Victor decides on what you did.",
    "moves": [
        {"id": "gave_specifics", "label": "Backed a claim with specifics", "description": "Specifics.", "detect": {"model": True}},
        {"id": "caved", "label": "Backed down", "description": "Backs down.", "visibility": "hidden", "detect": {"model": True}},
    ],
    "stages": [
        {"id": "decision", "label": "Your decision", "instruction": "Ask for a decision.", "advance_on": ["any_reply"], "after_replies": 2},
        {"id": "why_you", "label": "Why you", "instruction": "Ask why you.", "advance_on": ["any_reply"], "ends": "success"},
    ],
    "success_requires": ["gave_specifics"],
    "fail_on": [{"move": "caved", "at_least": 2}],
    "endings": {
        "success": {"label": "Through", "line": "You are through to the panel."},
        "failure": {"label": "Not going further", "line": "We are done here."},
    },
    "numbers": {"strict_money": True},
}


def _panel_turn(line: str, **moves: bool) -> dict:
    return _turn(line, player_moves={"gave_specifics": False, "caved": False, **moves})


class TestAVerdictOnTheLastLine:
    @pytest.mark.asyncio
    async def test_what_the_last_line_earns_decides_it_and_the_scenario_says_so(self):
        conn = _db()
        info = _info(PANEL)
        runtime = _Replies(
            _panel_turn("Which decision?"), _panel_turn("And why you?"),
            _panel_turn("That is an answer.", gave_specifics=True),
        )
        await _say(conn, runtime, "I ran the platform team.", info=info)
        await _say(conn, runtime, "It went fine.", info=info)
        result = await _say(conn, runtime, "I moved us off the monolith, and cut deploys from a day to an hour.", info=info)
        user = _prompts(runtime, 2)[1]
        assert "This is the last exchange of the conversation." in user
        assert "it has gone the player's way" not in user and "has not gone" not in user
        assert result.ending_type == "success"
        assert result.npc_utterance == "That is an answer. You are through to the panel."
        assert result.closing_line == "You are through to the panel."
        assert "closing_line_added" in _parse_kinds(conn)
        assert len(runtime.requests) == 3, "no extra call: the line is the scenario's own"
        assert _ledger(conn)["outcome"]["ending"] == "success"

    @pytest.mark.asyncio
    async def test_a_last_line_that_earns_nothing_fails_it(self):
        conn = _db()
        info = _info(PANEL)
        runtime = _Replies(_panel_turn("Which decision?"), _panel_turn("And why you?"), _panel_turn("I see."))
        for line in ("I ran the platform team.", "It went fine.", "I always design for scale."):
            result = await _say(conn, runtime, line, info=info)
        assert result.ending_type == "failure"
        assert result.npc_utterance == "I see. We are done here."
        assert _ledger(conn)["outcome"]["missing"] == ["Backed a claim with specifics"]

    @pytest.mark.asyncio
    async def test_a_last_reply_that_cannot_stand_leaves_the_scenarios_line_alone(self):
        conn = _db()
        info = _info(PANEL)
        broken = _panel_turn("The role pays $240,000.", gave_specifics=True)
        runtime = _Replies(_panel_turn("Which decision?"), _panel_turn("And why you?"), broken, broken)
        for line in ("I ran the platform team.", "It went fine.", "I moved us off the monolith."):
            result = await _say(conn, runtime, line, info=info)
        assert "$240,000" not in result.npc_utterance
        assert result.npc_utterance in ("You are through to the panel.", "We are done here.")
        assert result.ending_type in ("success", "failure")

    @pytest.mark.asyncio
    async def test_a_last_reply_that_says_the_closing_line_is_not_said_twice(self):
        # The model answers "so what happens now?" with what the scenario's
        # own last line is about to say. Said twice it reads as a stutter.
        conn = _db()
        info = _info(PANEL)
        runtime = _Replies(
            _panel_turn("Which decision?"), _panel_turn("And why you?"),
            _panel_turn("You are through to the panel.", gave_specifics=True),
        )
        for line in ("I ran the platform team.", "It went fine.", "I cut deploys from a day to an hour."):
            result = await _say(conn, runtime, line, info=info)
        assert result.ending_type == "success"
        assert result.npc_utterance == "You are through to the panel."
        assert "logic_reply_dropped" in _parse_kinds(conn)
        assert len(runtime.requests) == 3, "no second try: the scenario's line carries the turn"

    @pytest.mark.asyncio
    async def test_what_a_last_reply_said_before_the_echo_is_kept(self):
        conn = _db()
        info = _info(PANEL)
        runtime = _Replies(
            _panel_turn("Which decision?"), _panel_turn("And why you?"),
            _panel_turn("That is an answer. You are through to the panel, and well earned.", gave_specifics=True),
        )
        for line in ("I ran the platform team.", "It went fine.", "I cut deploys from a day to an hour."):
            result = await _say(conn, runtime, line, info=info)
        assert result.npc_utterance == "That is an answer. You are through to the panel."
        assert len(runtime.requests) == 3

    @pytest.mark.asyncio
    async def test_an_ending_the_model_reports_mid_conversation_closes_on_the_scenarios_line(self):
        conn = _db()
        info = _info(PANEL)
        runtime = _Replies(
            _panel_turn("You agree very quickly.", caved=True),
            _panel_turn("Which is it? Do you stand by it?", caved=True),
        )
        await _say(conn, runtime, "You're right, sorry.", info=info)
        result = await _say(conn, runtime, "Yes, I take it all back.", info=info)
        assert result.ending_type == "failure"
        assert result.npc_utterance == "Which is it? Do you stand by it? We are done here."
        assert len(runtime.requests) == 2, "no closing call: the scenario has its own last line"


# ---------------------------------------------------------------------------
# A line that only asks to hear it again
# ---------------------------------------------------------------------------


class TestALineThatOnlyAsksToHearItAgain:
    @pytest.mark.asyncio
    async def test_the_character_says_it_again_and_the_stage_does_not_move(self):
        conn = _db()
        info = _info(PANEL)
        question = "Which decision are we talking about, exactly?"
        runtime = _Replies(
            _panel_turn(question), _panel_turn(question, gave_specifics=True), _panel_turn("And why you?"),
        )
        await _say(conn, runtime, "I ran the platform team.", info=info)
        before = _ledger(conn)
        result = await _say(conn, runtime, "Sorry, what was that?", info=info)
        assert "only asks you to say your last line again" in _prompts(runtime, 1)[1]
        # Said again word for word, and kept: the guard against a reply that
        # repeats stands aside when repeating is what the ruling asked for.
        assert result.npc_utterance == question
        assert len(runtime.requests) == 2, "the repeat was not asked for a second time"
        after = _ledger(conn)
        assert (after["stage"], after["stage_replies"]) == (before["stage"], before["stage_replies"]) == (0, 2)
        assert after["rows"][-1]["again"] is True
        # Nothing the model reported about such a line is taken from it.
        assert not after["moves"].get("gave_specifics")
        # The next real line is the reply the stage was waiting for.
        await _say(conn, runtime, "I moved us off the monolith.", info=info)
        assert _ledger(conn)["stage"] == 1

    @pytest.mark.asyncio
    async def test_without_the_request_the_same_line_would_have_moved_the_stage_on(self):
        conn = _db()
        info = _info(PANEL)
        runtime = _Replies(_panel_turn("Which decision?"), _panel_turn("And why you?"))
        await _say(conn, runtime, "I ran the platform team.", info=info)
        await _say(conn, runtime, "It went fine.", info=info)
        assert _ledger(conn)["stage"] == 1


# ---------------------------------------------------------------------------
# A negotiation's reply that repeats the character's last line
# ---------------------------------------------------------------------------

_STOCK = "It's a one-owner car with every service record in the folder."


def check_reply_holds(line: str) -> bool:
    """Whether ``line`` is the engine's own line for holding at $15,000."""
    logic = _info().logic
    state = initial_state(logic)
    first = begin_turn(logic, state, _FIRST_OFFER, 1)
    state = finish_turn(logic, state, first, "I can come down to $15,000.", []).state
    return begin_turn(logic, state, "Hmm. I don't know.", 2).fallback == line


class TestANegotiationThatRepeatsItself:
    """The engine knows what a negotiation's reply owes, and has a line of its own for it."""

    async def _first_turn(self, conn):
        await _say(conn, _Replies("I can come down to $15,000. " + _STOCK), _FIRST_OFFER)
        assert _ledger(conn)["position"] == 15000

    @pytest.mark.asyncio
    async def test_a_reply_ends_before_a_sentence_the_player_has_heard(self):
        conn = _db()
        await self._first_turn(conn)
        runtime = _Replies("I hear you, but I'm at $15,000. " + _STOCK)
        result = await _say(conn, runtime, "Hmm. I don't know.")
        assert result.npc_utterance == "I hear you, but I'm at $15,000."
        # Nothing was wrong with the reply's first sentence: no second call.
        assert len(runtime.requests) == 1
        assert "repetition_trimmed" in _parse_kinds(conn)

    @pytest.mark.asyncio
    async def test_the_same_on_a_streamed_line_and_the_models_bookkeeping_is_kept(self):
        conn = _db()
        await self._first_turn(conn)
        runtime = _Replies(_turn(
            "I hear you, but I'm at $15,000. " + _STOCK + " So what do you say?",
            state_delta={"perceived_fairness": 5},
            player_moves={"stayed_respectful": True},
        ))
        streamer = _Streamer()
        result = await _say(conn, runtime, "Hmm. I don't know.", streamer=streamer)
        shown = "I hear you, but I'm at $15,000."
        assert "".join(streamer.tokens).strip() == shown
        assert [final.strip() for final in streamer.finals] == [shown]
        assert result.npc_utterance.strip() == shown
        assert len(runtime.requests) == 1
        assert result.new_state_vars["perceived_fairness"] == 55
        assert _ledger(conn)["moves"] == {"stayed_respectful": [2]}
        kinds = _parse_kinds(conn)
        assert "repetition_trimmed" in kinds and "logic_violation_detected" not in kinds

    @pytest.mark.parametrize("streamed", [False, True])
    @pytest.mark.asyncio
    async def test_the_words_it_repeats_may_begin_in_the_sentence_before(self, streamed):
        # Recorded with the default model, a turn after the first line here.
        conn = _db()
        await _say(conn, _Replies("Alright, $15,000 — that's what I'll go for."), _FIRST_OFFER)
        runtime = _Replies("My best number is $15,000. That's what I'll go for.")
        result = await _say(
            conn, runtime, "What's your best number?", streamer=_Streamer() if streamed else None,
        )
        assert result.npc_utterance.strip() == "My best number is $15,000."
        assert len(runtime.requests) == 1 and "repetition_trimmed" in _parse_kinds(conn)

    @pytest.mark.asyncio
    async def test_a_reply_that_has_not_said_its_figure_yet_is_not_cut_there(self):
        conn = _db()
        await self._first_turn(conn)
        # The repeated sentence comes before the figure the hold owes.
        line = "I hear you. " + _STOCK + " I'm at $15,000."
        streamer = _Streamer()
        result = await _say(conn, _Replies(line), "Hmm. I don't know.", streamer=streamer)
        assert result.npc_utterance == line
        assert "repetition_trimmed" not in _parse_kinds(conn)

    @pytest.mark.asyncio
    async def test_a_reply_that_repeats_twice_over_gives_way_to_the_rulings_own_line(self):
        conn = _db()
        await self._first_turn(conn)
        again = "It's a one-owner car with every service record in the folder, friend, so $15,000."
        runtime = _Replies(again, again)
        result = await _say(conn, runtime, "Hmm. I don't know.")
        # One retry, which repeated as much; then the line written for a hold.
        assert len(runtime.requests) == 2
        assert "$15,000" in result.npc_utterance and "one-owner" not in result.npc_utterance
        assert check_reply_holds(result.npc_utterance)
        kinds = _parse_kinds(conn)
        assert "repetition_retry_discarded" in kinds and "repetition_line_used" in kinds
        assert _ledger(conn)["position"] == 15000

    @pytest.mark.parametrize("streamed", [False, True])
    @pytest.mark.asyncio
    async def test_a_first_sentence_that_goes_on_to_repeat_is_ended_where_it_does(self, streamed):
        # Recorded with the default model, a turn after nearly the same line.
        conn, streamer = _db(), _Streamer() if streamed else None
        terms = "that's what I'll take for this car with its clean records and low miles."
        await _say(conn, _Replies("I can do $15,000 — " + terms), _FIRST_OFFER)
        runtime = _Replies(
            f"My price is $15,000 — {terms} The comps show it's worth that much, honestly.", "Never asked for.",
        )
        result = await _say(conn, runtime, "Hmm. I don't know.", streamer=streamer)
        said = "My price is $15,000. The comps show it's worth that much, honestly."
        assert result.npc_utterance == said
        assert len(runtime.requests) == 1
        kinds = _parse_kinds(conn)
        assert "repetition_trimmed" in kinds and "repetition_detected" not in kinds
        if streamer is not None:
            assert "".join(streamer.tokens).strip() in ("", said)

    @pytest.mark.parametrize("left, asked_again", [
        ("All straightforward, right?", True),
        ("So what do you say?", True),
        # A figure, or enough words: a reply of its own.
        ("I'm at $15,500, friend.", False),
        ("The tires have about a year left in them, and the brakes are two years old.", False),
    ])
    @pytest.mark.asyncio
    async def test_a_tag_left_over_from_a_repeat_is_no_reply(self, left, asked_again):
        """Recorded: a client asked to tell more said only "All straightforward, right?"."""
        conn = _db()
        stock = "She's a one-owner car with every single service record in the folder."
        await _say(conn, _Replies(stock), "What can you tell me about the car?")
        other = "Ask me anything you like about her, and I'll go and get the paperwork."
        runtime = _Replies(f"{stock} {left}", other)
        result = await _say(conn, runtime, "Okay, tell me more about it.")
        assert result.npc_utterance == (other if asked_again else left)
        assert len(runtime.requests) == (2 if asked_again else 1)

    @pytest.mark.asyncio
    async def test_the_rulings_own_line_is_not_used_when_it_would_repeat_too(self):
        block = json.loads(json.dumps(CAR))
        only = "I hear you, but I'm at {price} on this one."
        block["negotiation"]["lines"] = {"hold": only}
        info = _info(block)
        conn = _db()
        await _say(conn, _Replies("I can come down to $15,000. " + _STOCK), _FIRST_OFFER, info=info)
        said = only.format(price="$15,000")
        await _say(conn, _Replies(said), "Hmm. I don't know.", info=info)
        # The scenario wrote one wording for a hold, and Ray has just said it.
        again = "Like I said: I hear you, but I'm at $15,000 on this one, friend."
        runtime = _Replies(again, again)
        result = await _say(conn, runtime, "I'm still thinking.", info=info)
        assert result.npc_utterance == again
        assert "repetition_line_used" not in _parse_kinds(conn)

    @pytest.mark.parametrize("streamed", [False, True])
    @pytest.mark.asyncio
    async def test_a_conversation_played_in_stages_is_not_cut_at_a_statement(self, streamed):
        block = json.loads(json.dumps(REFUND))
        del block["stages"][0]["withhold"]
        info = _info(block)
        conn = _db()
        stock = "The policy on small appliances is strict, and it is not mine to change."
        await _say(conn, _Replies(_calm(stock)), "This blender died. I want my money back.", info=info)
        # A second sentence the player has heard, and a whole line that
        # repeats after its retry: only the model knows what a staged reply
        # is for, so neither is cut or replaced, though the stage has a line
        # of its own that would not repeat.
        line = "I do understand. " + stock
        runtime = _Replies(_calm(line), _calm(line))
        result = await _say(
            conn, runtime, "It's only a few days over.", info=info,
            streamer=_Streamer() if streamed else None,
        )
        assert result.npc_utterance == line
        kinds = _parse_kinds(conn)
        assert "repetition_trimmed" not in kinds and "repetition_line_used" not in kinds


class TestAStagedReplyThatAsksTheSameQuestionTwice:
    """The player has just answered it. The stage has a question of its own to go on with."""

    ASKED = "Could you clarify how the wider scope justifies this despite the budget?"
    NEXT = "Is there anything else I should have before I decide what to do with this?"

    def _info(self, line=NEXT) -> ScenarioInfo:
        block = json.loads(json.dumps(PANEL))
        # The second reply is played in the second stage.
        block["stages"][1]["line"] = line
        return _info(block)

    async def _again(self, conn, info, reply: str, *, player="A recruiter called me last month.", streamer=None):
        await _say(conn, _Replies(_panel_turn("I see. " + self.ASKED)), "Things are tight at home.", info=info)
        runtime = _Replies(_panel_turn(reply), _panel_turn("Never asked for."))
        return await _say(conn, runtime, player, info=info, streamer=streamer), runtime

    @pytest.mark.asyncio
    async def test_a_streamed_reply_asks_the_stages_question_instead(self):
        conn, streamer = _db(), _Streamer()
        result, runtime = await self._again(
            conn, self._info(), "I appreciate that perspective. " + self.ASKED, streamer=streamer,
        )
        shown = "I appreciate that perspective. " + self.NEXT
        assert "".join(streamer.tokens) == shown and streamer.finals == [shown]
        assert result.npc_utterance == shown
        assert len(runtime.requests) == 1, "nothing is asked of the model again"
        kinds = _parse_kinds(conn)
        assert "repetition_trimmed" in kinds and "logic_violation_detected" not in kinds
        assert "repetition_detected" not in kinds

    @pytest.mark.asyncio
    async def test_the_same_on_a_line_nobody_has_seen(self):
        conn = _db()
        result, runtime = await self._again(conn, self._info(), "I appreciate that perspective. " + self.ASKED)
        assert result.npc_utterance == "I appreciate that perspective. " + self.NEXT
        assert len(runtime.requests) == 1

    @pytest.mark.parametrize("last, reply, kept", [
        # The same question in slightly other words: Diane, in talks with the real model.
        (
            "I see. Is there anything else you'd like me to consider before we close this discussion?",
            "I appreciate that. Is there anything else you’d like to add before we close this discussion?",
            "I appreciate that.",
        ),
        # What was asked a turn ago, said again as a statement.
        (
            "I see. Is there anything else about your role or impact you’d like to highlight before we move forward?",
            "I appreciate that. I’ll need to confirm if there’s anything else about your role or impact you’d like "
            "to highlight before we move forward.",
            "I appreciate that.",
        ),
    ])
    @pytest.mark.parametrize("streamed", [True, False])
    @pytest.mark.asyncio
    async def test_give_or_take_a_few_words_it_is_the_same(self, last, reply, kept, streamed):
        conn, streamer, info = _db(), _Streamer() if streamed else None, self._info()
        await _say(conn, _Replies(_panel_turn(last)), "Things are tight at home.", info=info)
        runtime = _Replies(_panel_turn(reply), _panel_turn("Never asked for."))
        result = await _say(conn, runtime, "A recruiter called me last month.", info=info, streamer=streamer)
        assert result.npc_utterance == f"{kept} {self.NEXT}"
        assert len(runtime.requests) == 1
        if streamer is not None:
            assert streamer.finals == [result.npc_utterance] and "".join(streamer.tokens) == result.npc_utterance

    @pytest.mark.parametrize("line", ["You are through to the panel.", None])
    @pytest.mark.parametrize("streamed", [True, False])
    @pytest.mark.asyncio
    async def test_on_the_last_turn_the_scenarios_last_line_takes_its_place(self, streamed, line):
        conn, streamer = _db(), _Streamer() if streamed else None
        block = json.loads(json.dumps(PANEL))
        block["stages"][1]["after_replies"] = 1
        info = _info(block)
        said = "I’ll be there with my notebook and a cup of tea if you want to catch up on sparrows."
        await _say(conn, _Replies(_panel_turn("I see.", gave_specifics=True)), "Twelve people, on time.", info=info)
        await _say(conn, _Replies(_panel_turn(f"Yes, I'd love that. {said}")), "Then I'd like to.", info=info)
        runtime = _Replies(_panel_turn(f"Actually, I meant Thursday. {said}"), _panel_turn("Never asked for."))
        result = await _say(conn, runtime, "See you on Tuesday?", info=info, streamer=streamer)
        assert result.npc_utterance + (f" {result.closing_line}" if result.closing_line else "") == (
            "Actually, I meant Thursday. You are through to the panel."
        )
        assert len(runtime.requests) == 1

    BIRDS = "I’ll be there with my notebook ready for bird stories."

    @pytest.mark.parametrize("streamed", [True, False])
    @pytest.mark.asyncio
    async def test_a_goodbye_is_said_without_the_clause_it_repeats(self, streamed):
        """Recorded with the default model; its retry had repeated the clause as well."""
        conn, streamer = _db(), _Streamer() if streamed else None
        block = json.loads(json.dumps(PANEL))
        block["stages"][1]["after_replies"] = 1
        block["stages"][1].pop("line", None)
        info = _info(block)
        await _say(conn, _Replies(_panel_turn("I see.", gave_specifics=True)), "Twelve people, on time.", info=info)
        await _say(
            conn, _Replies(_panel_turn("Yes, I’d love that. " + self.BIRDS)), "Then I'd like to.", info=info,
        )
        runtime = _Replies(
            _panel_turn(f"Actually, I meant Thursday after class — {self.BIRDS} It’s my turn to order. See you then."),
            _panel_turn("Never asked for."),
        )
        result = await _say(conn, runtime, "See you on Tuesday?", info=info, streamer=streamer)
        assert result.npc_utterance.startswith("Actually, I meant Thursday after class. It’s my turn to order. See you then.")
        assert len(runtime.requests) == 1
        assert "repetition_trimmed" in _parse_kinds(conn)

    @pytest.mark.parametrize("reply, said", [
        # Whole without it.
        (
            "I started watching them after a long hike with my brother — " + BIRDS,
            "I started watching them after a long hike with my brother.",
        ),
        (BIRDS + " It has room for a few more drawings of sparrows, if you bring a pencil.",
         "It has room for a few more drawings of sparrows, if you bring a pencil."),
        # Too little is left, or it is a question: the retry's to deal with.
        ("I meant Thursday then — " + BIRDS, "Something new to say about it."),
        ("What if I told you that on Thursday after class I’ll be there with my notebook ready for bird stories?",
         "Something new to say about it."),
    ])
    @pytest.mark.asyncio
    async def test_a_reply_that_is_whole_without_what_was_just_said_needs_no_second_call(self, reply, said):
        conn, info = _db(), self._info(None)
        await _say(conn, _Replies(_panel_turn("I see. " + self.BIRDS)), "Things are tight at home.", info=info)
        runtime = _Replies(_panel_turn(reply), _panel_turn("Something new to say about it."))
        result = await _say(conn, runtime, "A recruiter called me last month.", info=info)
        assert result.npc_utterance == said
        assert len(runtime.requests) == (2 if said.startswith("Something") else 1)

    @pytest.mark.asyncio
    async def test_a_question_that_is_not_the_same_stays(self):
        conn, streamer = _db(), _Streamer()
        line = "I appreciate that perspective. Could you clarify how the wider scope has changed your week?"
        result, _ = await self._again(conn, self._info(), line, streamer=streamer)
        assert result.npc_utterance == line

    @pytest.mark.parametrize("own", ["I'm listening.", ASKED, "I see. " + ASKED])
    @pytest.mark.asyncio
    async def test_it_stays_where_the_stage_asks_nothing_or_would_repeat_as_well(self, own):
        conn, streamer = _db(), _Streamer()
        line = "I appreciate that perspective. " + self.ASKED
        result, _ = await self._again(conn, self._info(own), line, streamer=streamer)
        assert result.npc_utterance == line

    @pytest.mark.asyncio
    async def test_a_player_who_asks_to_hear_it_again_does(self):
        conn, streamer = _db(), _Streamer()
        line = "Of course. " + self.ASKED
        result, _ = await self._again(
            conn, self._info(), line, player="Sorry, could you say that again?", streamer=streamer,
        )
        assert result.npc_utterance == line


# ---------------------------------------------------------------------------
# When a rule breaks, the turn still has its rules
# ---------------------------------------------------------------------------


def _raising(real, breaks):
    """``real``, but for the calls that ``breaks`` picks out by their arguments, which raise."""
    def call(*args, **kwargs):
        if breaks(*args, **kwargs):
            raise AttributeError("'NoneType' object has no attribute 'label'")
        return real(*args, **kwargs)
    return call


class TestWhenTheRulesBreak:
    """A fault in the rules costs the player neither the turn nor the rules."""

    @pytest.mark.parametrize("streamed", [True, False])
    @pytest.mark.asyncio
    async def test_a_line_that_cannot_be_read_is_ruled_on_as_one_that_says_nothing(self, monkeypatch, streamed):
        monkeypatch.setattr(
            turn_pipeline, "begin_turn", _raising(turn_pipeline.begin_turn, lambda logic, state, text, turn: bool(text))
        )
        conn = _db()
        runtime = _Replies("You've got a deal at $13,000.", "Sold! $13,000 it is.")
        result = await _say(conn, runtime, _FIRST_OFFER, streamer=_Streamer() if streamed else None)
        assert "13,000" not in result.npc_utterance and "15,500" in result.npc_utterance
        assert result.ending_type is None
        assert "logic_violation_detected" in _parse_kinds(conn)
        assert _ledger(conn)["position"] == 15500 and _ledger(conn)["agreed"] is None

    @pytest.mark.parametrize("streamed", [True, False])
    @pytest.mark.asyncio
    async def test_a_reply_that_cannot_be_checked_is_not_said(self, monkeypatch, streamed):
        monkeypatch.setattr(turn_pipeline, "check_reply", _raising(turn_pipeline.check_reply, lambda *args, **kwargs: True))
        monkeypatch.setattr(turn_pipeline, "keep_obedient", _raising(turn_pipeline.keep_obedient, lambda *args: True))
        conn = _db()
        runtime = _Replies("Fine, $13,000 and she's yours.")
        streamer = _Streamer() if streamed else None
        result = await _say(conn, runtime, _FIRST_OFFER, streamer=streamer)
        assert "13,000" not in result.npc_utterance and "15,000" in result.npc_utterance
        assert streamer is None or "13,000" not in "".join(streamer.tokens)
        assert len(runtime.requests) == 1
        assert "logic_line_used" in _parse_kinds(conn)
        assert _ledger(conn)["position"] == 15000 and _ledger(conn)["agreed"] is None

    @pytest.mark.asyncio
    async def test_a_reply_that_cannot_be_read_back_leaves_the_turn_as_it_was_ruled(self, monkeypatch):
        reply = "That's low, but all right: " + _COUNTER_LINE
        monkeypatch.setattr(
            turn_pipeline, "finish_turn",
            _raising(turn_pipeline.finish_turn, lambda logic, state, ruling, said, moves: said == reply),
        )
        conn = _db()
        result = await _say(conn, _Replies(reply), _FIRST_OFFER)
        assert result.npc_utterance == reply
        assert _ledger(conn)["position"] == 15000
