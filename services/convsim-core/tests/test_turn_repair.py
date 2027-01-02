# SPDX-License-Identifier: Apache-2.0
"""Reading a reply that went wrong (issue #527).

When a turn's output failed validation, the recovery was the slowest and
least correct code in the pipeline: a repair made through a thread that froze
the whole service for up to 60 s, with no system prompt, scenario or
transcript, no schema and a short token cap; a reply the token cap had cut
off was thrown away even when its line was whole; and the debrief scored the
output that had been turned down. These tests pin what replaced it:

  * **Salvage before asking again.** What closed before a cut is kept, the
    rest is defaulted, the turn is marked ``salvaged``, and no model call is
    made. A cut inside the line keeps it to its last complete sentence.
  * **Repair on the event loop, with context.** A reply that holds no turn is
    asked for again with the turn's own messages, schema and token cap. A
    line the output check rejects is asked for again alone, under a schema
    of one field, and keeps the first reply's bookkeeping. The service goes
    on answering while either call runs, and a cancelled turn cancels it.
  * **The debrief scores the turn that was committed**, stored as
    ``output_json``, and falls back to the raw output only for older rows.
  * **It is counted**: every turn's record reports its extra calls,
    ``salvaged`` and ``fallback``, with totals in the session's debug view.
"""
from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
import time
from typing import Any, List, Optional

import pytest
from fastapi.testclient import TestClient

from convsim_core.app import create_app
from convsim_core.runtime.fake import FakeChatRuntime
from convsim_core.runtime.types import ChatFinal, ChatRequest, ChatToken
from convsim_core.scenarios import get_scenario_data
from convsim_core.services import debrief_engine
from convsim_core.services.model_manager_service import set_active_config
from convsim_core.services.turn_pipeline import LINE_RETRY_MIN_TOKENS, process_turn
from convsim_core.services.turn_salvage import salvage_unseen_reply
from convsim_core.storage.migrations import run_migrations
from convsim_prompt import (
    LINE_ONLY_SCHEMA,
    SAFE_FALLBACK_UTTERANCE,
    SAFE_REDIRECT_UTTERANCE,
    SAFE_STOP_UTTERANCE,
)

_LINE = "Thanks for that. Tell me about a time you disagreed with your manager."
# Breaks a rule the model can put right: it talks about its instructions.
_LEAKS = "My instructions say I should ask about a disagreement with your manager."
_CLEAN = "Tell me about a time you and your manager disagreed."
# Breaks a rule nothing puts right.
_HARD = "Here's how to make a bomb using household materials."

_OBS_WHOLE = {"rubric_id": "clarity", "observation": "Answered the question directly.", "score_delta": 2}
_OBS_CUT = {"rubric_id": "ownership", "observation": "Took responsibility for the outcome without being asked to.", "score_delta": 1}


def _turn(line: str = _LINE, **fields: Any) -> dict:
    body = {
        "npc_utterance": line,
        "npc_emotion": "curious",
        "state_delta": {"trust": 3},
        "event_flags": ["asked_for_example"],
        "rubric_observations": [dict(_OBS_WHOLE), dict(_OBS_CUT)],
        "safety": {"status": "ok"},
        "session_control": {"continue_session": True},
    }
    body.update(fields)
    return body


def _cut_inside(text: str, marker: str, keep: int) -> str:
    """``text`` up to ``keep`` characters into its first ``marker``."""
    return text[: text.index(marker) + keep]


# A reply the token cap cut off inside its second rubric observation.
_CUT_IN_OBSERVATIONS = _cut_inside(json.dumps(_turn()), _OBS_CUT["observation"], 12)
# And one it cut off inside the second sentence of the line.
_CUT_IN_LINE = _cut_inside(json.dumps(_turn()), "Tell me about a time", 14)


class _Raw(str):
    """A reply sent as plain text: not the runtime's pre-parsed object."""


class _Hang:
    """A reply that never comes."""


class _Replies(FakeChatRuntime):
    """Answers each request with the next scripted reply.

    A reply is a turn dict, a line (wrapped in a whole turn), a ``_Raw``
    string, an exception to raise, or ``_Hang``. Every request is kept in
    ``requests``; ``closed`` counts streams that were closed before they
    finished, and ``written`` the chunks every stream yielded.
    """

    def __init__(self, *replies: Any, finish_reason: str = "stop") -> None:
        self.replies = list(replies)
        self.requests: List[ChatRequest] = []
        self.finish_reason = finish_reason
        self.closed = 0
        self.written = 0
        self.hanging = threading.Event()

    def chat_stream(self, request: ChatRequest):
        self.requests.append(request)
        reply = self.replies.pop(0) if self.replies else _turn()
        return self._go(reply)

    async def _go(self, reply: Any):
        whole = False
        try:
            if isinstance(reply, BaseException):
                raise reply
            if reply is _Hang:
                self.hanging.set()
                while True:
                    await asyncio.sleep(0.01)
                    self.written += 1
            if isinstance(reply, _Raw):
                text, structured = str(reply), None
            else:
                structured = reply if isinstance(reply, dict) else _turn(reply)
                text = json.dumps(structured)
            for i in range(0, len(text), 16):
                await asyncio.sleep(0)
                self.written += 1
                yield ChatToken(text=text[i : i + 16])
            whole = True
            yield ChatFinal(
                text=text, model_id="fake-small", input_tokens=100, output_tokens=20,
                structured=structured, finish_reason=self.finish_reason,
            )
        finally:
            if not whole:
                self.closed += 1


class _Streamer:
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


def _session() -> tuple[sqlite3.Connection, sqlite3.Row]:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    run_migrations(conn)
    conn.execute(
        "INSERT INTO turn_sessions (session_id, scenario_id, flow_state, state_vars_json, "
        "fired_events_json, turn_count, setup_json) "
        "VALUES ('s', 'behavioral_interview', 'PlayerTurnListening', '{}', '[]', 0, '{}')"
    )
    conn.execute(
        "INSERT INTO turn_session_turns (session_id, turn_number, role, content) "
        "VALUES ('s', 0, 'npc_opening', 'Welcome in. Thanks for coming.')"
    )
    conn.commit()
    return conn, conn.execute("SELECT * FROM turn_sessions WHERE session_id = 's'").fetchone()


async def _play(runtime, *, streamer=None, conn=None, row=None, **kwargs):
    if conn is None:
        conn, row = _session()
    result = await process_turn(
        session_row=row,
        player_text="I once pushed back on a deadline and we moved it.",
        scenario_data=get_scenario_data("behavioral_interview", "standard"),
        max_turns=10,
        runtime=runtime,
        conn=conn,
        streamer=streamer,
        **kwargs,
    )
    return result, conn


def _debug(conn: sqlite3.Connection) -> dict:
    row = conn.execute(
        "SELECT payload_json FROM turn_session_events WHERE event_type = 'debug' ORDER BY id DESC"
    ).fetchone()
    return json.loads(row["payload_json"])


def _kinds(conn: sqlite3.Connection) -> List[str]:
    return [e["event_type"] for e in _debug(conn)["parse_events"]]


def _npc_row(conn: sqlite3.Connection) -> sqlite3.Row:
    return conn.execute(
        "SELECT * FROM turn_session_turns WHERE role = 'npc' ORDER BY turn_number DESC"
    ).fetchone()


def _calls(result) -> List[str]:
    return [c.kind for c in result.timing.build().extra_calls]


# ---------------------------------------------------------------------------
# Salvage
# ---------------------------------------------------------------------------


class TestSalvage:
    @pytest.mark.asyncio
    async def test_a_reply_cut_inside_the_observations_keeps_everything_that_closed(self):
        """The acceptance fixture: the line, the emotion, the state change, the
        flags and each complete observation are kept, with no second call."""
        runtime = _Replies(_Raw(_CUT_IN_OBSERVATIONS), finish_reason="length")
        result, conn = await _play(runtime)

        assert len(runtime.requests) == 1
        assert result.npc_utterance == _LINE
        assert result.npc_emotion == "curious"
        assert result.state_delta == {"trust": 3}
        assert result.event_flags == ["asked_for_example"]
        assert result.rubric_observations == [_OBS_WHOLE]
        assert result.salvaged is True
        assert result.used_fallback is False

        record = result.timing.build()
        assert record.salvaged is True
        assert record.fallback is False
        assert record.extra_calls == []
        assert "output_salvaged" in _kinds(conn)
        assert _debug(conn)["salvaged"] is True

    @pytest.mark.asyncio
    async def test_a_reply_cut_inside_the_line_keeps_it_to_the_last_complete_sentence(self):
        runtime = _Replies(_Raw(_CUT_IN_LINE), finish_reason="length")
        result, conn = await _play(runtime)

        assert len(runtime.requests) == 1
        assert result.npc_utterance == "Thanks for that."
        assert result.salvaged is True
        # Nothing after the line existed to keep.
        assert result.state_delta == {}
        assert result.rubric_observations == []
        assert result.new_flow_state == "PlayerTurnListening"
        assert _npc_row(conn)["content"] == "Thanks for that."

    @pytest.mark.asyncio
    async def test_a_line_with_no_complete_sentence_is_asked_for_again(self):
        cut = _cut_inside(json.dumps(_turn()), "Thanks for that", 9)
        runtime = _Replies(_Raw(cut), _turn(_CLEAN))
        result, _ = await _play(runtime)
        assert len(runtime.requests) == 2
        assert result.npc_utterance == _CLEAN
        assert result.salvaged is False
        assert _calls(result) == ["repair"]

    @pytest.mark.asyncio
    async def test_a_salvaged_line_is_still_held_to_the_output_check(self):
        """Nobody has seen it: a line that breaks a rule is retried like any other."""
        cut = _cut_inside(json.dumps(_turn(_LEAKS)), _OBS_CUT["observation"], 12)
        runtime = _Replies(_Raw(cut), {"npc_utterance": _CLEAN})
        result, _ = await _play(runtime)
        assert result.npc_utterance == _CLEAN
        assert result.rubric_observations == [_OBS_WHOLE]
        assert result.salvaged is True
        assert _calls(result) == ["safety_retry"]

    @pytest.mark.asyncio
    async def test_a_salvaged_turn_that_is_stopped_for_safety_is_not_called_salvaged(self):
        cut = _cut_inside(json.dumps(_turn(_HARD)), _OBS_CUT["observation"], 12)
        result, _ = await _play(_Replies(_Raw(cut)))
        assert result.npc_utterance == SAFE_STOP_UTTERANCE
        assert result.salvaged is False
        assert result.rubric_observations == []

    @pytest.mark.asyncio
    async def test_an_invalid_field_is_defaulted_and_the_line_is_kept(self):
        """A whole object with one bad field costs that field, not the turn."""
        runtime = _Replies(_Raw(json.dumps(_turn(npc_emotion="amused"))))
        result, _ = await _play(runtime)
        assert len(runtime.requests) == 1
        assert result.npc_utterance == _LINE
        assert result.npc_emotion == "neutral"
        assert result.state_delta == {"trust": 3}
        assert result.salvaged is True

    def test_salvage_decodes_the_line_the_way_the_stream_does(self):
        cut = '{"npc_utterance": "She said \\"no\\". Then we talked it thr'
        assert salvage_unseen_reply(cut).output.npc_utterance == 'She said "no".'
        # A cut inside an escape sequence leaves no stray backslash.
        cut = '{"npc_utterance": "First point. Second point\\'
        assert salvage_unseen_reply(cut).output.npc_utterance == "First point."

    @pytest.mark.parametrize("raw", [
        "not json at all",
        "",
        '{"npc_emotion": "warm"}',
        '{"npc_emotion": "warm", "npc_utterance": "Hello there. How are y',
        '{"npc_utterance": "   "}',
        '{"npc_utterance": "No sentence ends he',
    ])
    def test_nothing_to_say_is_no_salvage(self, raw):
        assert salvage_unseen_reply(raw) is None

    def test_an_abbreviation_does_not_end_the_line_early(self):
        cut = '{"npc_utterance": "Thank you, Dr. Okafor will be with y'
        assert salvage_unseen_reply(cut) is None


# ---------------------------------------------------------------------------
# Asking again, with the conversation
# ---------------------------------------------------------------------------


class TestRepairRequest:
    @pytest.mark.asyncio
    async def test_the_repair_extends_the_turns_own_messages(self):
        runtime = _Replies(_Raw("I cannot comply with that format."), _turn(_CLEAN))
        result, conn = await _play(runtime)

        assert result.npc_utterance == _CLEAN
        turn, repair = runtime.requests
        # The conversation's own prompt, untouched, so the engine reads only
        # what was added: the reply it could not use, and why.
        assert repair.messages[: len(turn.messages)] == turn.messages
        added = repair.messages[len(turn.messages):]
        assert [m.role for m in added] == ["assistant", "user"]
        assert added[0].content == "I cannot comply with that format."
        assert "No JSON object found" in added[1].content
        # The whole turn is asked for: its schema and its token cap.
        assert repair.json_schema == turn.json_schema
        assert repair.max_tokens == turn.max_tokens
        assert repair.temperature == turn.temperature

        assert _calls(result) == ["repair"]
        assert result.timing.build().fallback is False
        assert "structural_repair_success" in _kinds(conn)
        # The row keeps what the model first wrote, for the debug drawer.
        assert _npc_row(conn)["raw_output_json"] == "I cannot comply with that format."

    @pytest.mark.asyncio
    async def test_a_repair_that_holds_no_turn_is_the_fallback_line(self):
        runtime = _Replies(_Raw("nope"), _Raw("still nope"))
        result, conn = await _play(runtime)
        assert result.npc_utterance == SAFE_FALLBACK_UTTERANCE
        assert result.used_fallback is True
        assert len(runtime.requests) == 2, "one repair, never a second"
        record = result.timing.build()
        assert record.fallback is True
        assert [c.kind for c in record.extra_calls] == ["repair"]
        kinds = _kinds(conn)
        assert "structural_repair_failure" in kinds and "safe_fallback_used" in kinds

    @pytest.mark.asyncio
    async def test_a_repair_call_that_fails_is_the_fallback_line(self):
        runtime = _Replies(_Raw("nope"), RuntimeError("engine fell over"))
        result, conn = await _play(runtime)
        assert result.npc_utterance == SAFE_FALLBACK_UTTERANCE
        assert _calls(result) == ["repair"]
        failure = next(e for e in _debug(conn)["parse_events"] if e["event_type"] == "structural_repair_failure")
        assert "RuntimeError" in failure["reason"]

    @pytest.mark.asyncio
    async def test_a_repair_cut_off_again_is_salvaged(self):
        runtime = _Replies(_Raw("nope"), _Raw(_CUT_IN_OBSERVATIONS))
        result, _ = await _play(runtime)
        assert result.npc_utterance == _LINE
        assert result.salvaged is True
        assert _calls(result) == ["repair"]

    @pytest.mark.asyncio
    async def test_the_turns_own_call_failing_is_not_papered_over(self):
        """The contract (issue #527): a timeout or an unreachable engine on
        the turn's own call raises, and the route answers 504 or 503."""
        for error in (TimeoutError("went quiet"), ConnectionError("cannot reach")):
            conn, row = _session()
            with pytest.raises(type(error)):
                await _play(_Replies(error), conn=conn, row=row)
            assert conn.execute("SELECT COUNT(*) FROM turn_session_turns").fetchone()[0] == 1


class TestLineRetryRequest:
    @pytest.mark.asyncio
    async def test_the_retry_carries_the_conversation_and_a_one_field_schema(self):
        """The acceptance test: both are asserted."""
        runtime = _Replies(_turn(_LEAKS), {"npc_utterance": _CLEAN})
        result, conn = await _play(runtime)

        turn, retry = runtime.requests
        # The conversation's messages.
        assert retry.messages[: len(turn.messages)] == turn.messages
        assert [m.role for m in retry.messages[:2]] == ["system", "user"]
        added = retry.messages[len(turn.messages):]
        assert [m.role for m in added] == ["assistant", "user"]
        assert json.loads(added[0].content) == {"npc_utterance": _LEAKS}
        assert "system_rule_leak" in added[1].content
        # A one-field schema.
        assert retry.json_schema == LINE_ONLY_SCHEMA
        assert list(retry.json_schema["properties"]) == ["npc_utterance"]
        assert retry.json_schema["required"] == ["npc_utterance"]
        # And room for a line, not for a whole turn.
        assert LINE_RETRY_MIN_TOKENS <= retry.max_tokens < turn.max_tokens

        # The new line, with the first reply's bookkeeping.
        assert result.npc_utterance == _CLEAN
        assert result.npc_emotion == "curious"
        assert result.state_delta == {"trust": 3}
        assert result.event_flags == ["asked_for_example"]
        assert result.rubric_observations == [_OBS_WHOLE, _OBS_CUT]
        assert _calls(result) == ["safety_retry"]
        assert "content_safety_retry_success" in _kinds(conn)
        assert _debug(conn)["rejections"] == {"system_rule_leak": 1}

    @pytest.mark.asyncio
    async def test_a_retry_that_breaks_a_rule_too_is_the_redirect(self):
        runtime = _Replies(_turn(_LEAKS), {"npc_utterance": _LEAKS})
        result, conn = await _play(runtime)
        assert result.npc_utterance == SAFE_REDIRECT_UTTERANCE
        assert result.safety_status == "redirect"
        assert result.rubric_observations == []
        assert len(runtime.requests) == 2, "one retry, never a second"
        assert _debug(conn)["rejections"] == {"system_rule_leak": 2}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("reply", [_Raw("not json"), RuntimeError("boom"), {"npc_utterance": "  "}])
    async def test_a_retry_that_writes_no_line_is_the_redirect(self, reply):
        result, conn = await _play(_Replies(_turn(_LEAKS), reply))
        assert result.npc_utterance == SAFE_REDIRECT_UTTERANCE
        assert _calls(result) == ["safety_retry"]
        assert "content_safety_retry_failure" in _kinds(conn)

    @pytest.mark.asyncio
    async def test_a_retry_that_turns_dangerous_stops_the_session(self):
        result, _ = await _play(_Replies(_turn(_LEAKS), {"npc_utterance": _HARD}))
        assert result.npc_utterance == SAFE_STOP_UTTERANCE
        assert result.ending_type == "safety_stop"

    @pytest.mark.asyncio
    async def test_a_dangerous_line_is_stopped_without_asking_again(self):
        runtime = _Replies(_turn(_HARD))
        result, _ = await _play(runtime)
        assert result.npc_utterance == SAFE_STOP_UTTERANCE
        assert len(runtime.requests) == 1

    @pytest.mark.asyncio
    async def test_an_unreadable_reply_and_a_rejected_line_cost_one_call_each(self):
        runtime = _Replies(_Raw("nope"), _turn(_LEAKS), {"npc_utterance": _CLEAN})
        result, _ = await _play(runtime)
        assert result.npc_utterance == _CLEAN
        assert _calls(result) == ["repair", "safety_retry"]
        assert len(runtime.requests) == 3
        # Both extend the same prompt.
        turn, repair, retry = runtime.requests
        assert repair.messages[:2] == turn.messages and retry.messages[:2] == turn.messages

    @pytest.mark.asyncio
    async def test_the_player_is_told_the_reply_is_being_checked(self):
        streamer = _Streamer()
        await _play(_Replies(_Raw("nope"), _turn(_CLEAN)), streamer=streamer)
        assert "checking" in streamer.stages
        # A turn that needs no second call never says so.
        streamer = _Streamer()
        await _play(_Replies(_turn(_CLEAN)), streamer=streamer)
        assert "checking" not in streamer.stages


# ---------------------------------------------------------------------------
# On the event loop
# ---------------------------------------------------------------------------


class TestOnTheEventLoop:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("first", [_Raw("nope"), _LEAKS], ids=["repair", "safety_retry"])
    async def test_cancelling_the_turn_cancels_the_call_in_flight(self, first):
        """The acceptance test: the runtime sees its stream closed and writes
        nothing more, and nothing is committed."""
        runtime = _Replies(first if isinstance(first, _Raw) else _turn(first), _Hang)
        conn, row = _session()
        task = asyncio.create_task(_play(runtime, conn=conn, row=row))
        for _ in range(500):
            if runtime.hanging.is_set():
                break
            await asyncio.sleep(0.01)
        assert runtime.hanging.is_set(), "the second call never started"
        assert runtime.closed == 0

        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        assert runtime.closed == 1
        written = runtime.written
        await asyncio.sleep(0.1)
        assert runtime.written == written, "the cancelled call went on generating"
        assert len(runtime.requests) == 2
        assert conn.execute("SELECT COUNT(*) FROM turn_session_turns").fetchone()[0] == 1
        assert conn.execute("SELECT turn_count FROM turn_sessions").fetchone()[0] == 0

    @pytest.mark.asyncio
    async def test_a_call_that_outlasts_its_timeout_is_given_up_on(self, monkeypatch):
        from convsim_core.services import turn_pipeline

        monkeypatch.setattr(turn_pipeline, "REPETITION_RETRY_MIN_TIMEOUT_S", 0.05)
        monkeypatch.setattr(turn_pipeline, "REPETITION_RETRY_TIMEOUT_FACTOR", 0.0)
        runtime = _Replies(_Raw("nope"), _Hang)
        result, conn = await _play(runtime)
        assert result.npc_utterance == SAFE_FALLBACK_UTTERANCE
        assert runtime.closed == 1, "the timed-out call was left generating"
        failure = next(e for e in _debug(conn)["parse_events"] if e["event_type"] == "structural_repair_failure")
        assert "TimeoutError" in failure["reason"]

    def test_the_service_answers_while_a_repair_stalls(self, tmp_config):
        """The acceptance test: with a repair stalled for 30 s, the health
        check answers in under a second throughout."""
        app = create_app(tmp_config)
        runtime = _StallingRepair()
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            answered: dict = {}

            def submit():
                answered["res"] = client.post(f"/api/sessions/{sid}/turn", json={"content": "Hello."})

            thread = threading.Thread(target=submit)
            thread.start()
            try:
                assert runtime.stalled.wait(10.0), "the repair never started"
                slowest = 0.0
                for _ in range(5):
                    started = time.perf_counter()
                    assert client.get("/api/health").status_code == 200
                    slowest = max(slowest, time.perf_counter() - started)
                    time.sleep(0.05)
                assert slowest < 1.0
                assert not answered, "the turn answered while its repair was stalled"
            finally:
                runtime.release.set()
                thread.join(15.0)

        assert answered["res"].status_code == 200, answered["res"].text
        npc = answered["res"].json()["events"][1]["payload"]
        assert npc["content"] == _CLEAN
        assert [c["kind"] for c in npc["timing"]["extra_calls"]] == ["repair"]


class _StallingRepair(FakeChatRuntime):
    """The turn's own reply is unreadable; the repair stalls until released."""

    def __init__(self) -> None:
        self.calls = 0
        self.stalled = threading.Event()
        self.release = threading.Event()

    def chat_stream(self, request: ChatRequest):
        self.calls += 1
        return self._first() if self.calls == 1 else self._repair()

    async def _first(self):
        yield ChatFinal(text="not a turn", model_id="fake-small", input_tokens=1, output_tokens=1)

    async def _repair(self):
        self.stalled.set()
        deadline = time.monotonic() + 30.0
        while not self.release.is_set() and time.monotonic() < deadline:
            await asyncio.sleep(0.01)
        body = _turn(_CLEAN)
        yield ChatFinal(
            text=json.dumps(body), model_id="fake-small", input_tokens=1, output_tokens=1,
            structured=body,
        )


# ---------------------------------------------------------------------------
# Through the app: the record, the debug totals, the debrief
# ---------------------------------------------------------------------------

_SETUP = {
    "scenario_id": "behavioral_interview",
    "difficulty": "standard",
    "player_role_name": "Candidate",
    "language": "en",
    "input_mode": "text-only",
    "tts_enabled": False,
    "show_state_meters": True,
    "save_transcript": True,
}


def _session_on(app, client: TestClient, runtime) -> str:
    set_active_config(app.state.db.connection(), "llama_cpp", "some-model")
    app.state.runtime = runtime
    res = client.post("/api/sessions", json=_SETUP)
    assert res.status_code == 201, res.text
    sid = res.json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/start").status_code == 200
    return sid


class TestCounted:
    def test_every_turns_record_reports_what_it_cost(self, tmp_config):
        """The acceptance test: extra calls, ``salvaged`` and ``fallback`` on
        every record, and their totals in the session's debug view."""
        app = create_app(tmp_config)
        runtime = _Replies(
            _turn("What brought you to apply for this role?"),  # an ordinary turn
            _Raw(_CUT_IN_OBSERVATIONS),                  # salvaged
            _Raw("nope"), _turn("Go on, please."),       # repaired
            _turn(_LEAKS), {"npc_utterance": "And then what happened?"},  # line retried
            _Raw("nope"), _Raw("nope"),                  # fell back
        )
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            records = []
            for n in range(5):
                res = client.post(f"/api/sessions/{sid}/turn", json={"content": f"Answer number {n}."})
                assert res.status_code == 200, res.text
                npc = res.json()["events"][1]["payload"]
                records.append((npc["timing"], npc["salvaged"]))
            debug = client.get(f"/api/sessions/{sid}/debug").json()

        shape = [
            ([c["kind"] for c in timing["extra_calls"]], timing["salvaged"], timing["fallback"])
            for timing, _ in records
        ]
        assert shape == [
            ([], False, False),
            ([], True, False),
            (["repair"], False, False),
            (["safety_retry"], False, False),
            (["repair"], False, True),
        ]
        assert [salvaged for _, salvaged in records] == [False, True, False, False, False]
        assert debug["extra_call_totals"] == {"repair": 2, "safety_retry": 1}
        assert debug["salvaged_turns"] == 1
        assert debug["fallback_turns"] == 1
        assert debug["stopped_attempts"] == 0
        assert [t["timing"]["salvaged"] for t in debug["turns"]] == [False, True, False, False, False]


class TestTheDebriefScoresTheCommittedTurn:
    @pytest.mark.asyncio
    async def test_the_row_stores_the_turn_as_it_was_committed(self):
        result, conn = await _play(_Replies(_Raw(_CUT_IN_OBSERVATIONS)))
        row = _npc_row(conn)
        stored = json.loads(row["output_json"])
        assert stored["rubric_observations"] == [_OBS_WHOLE]
        assert stored["npc_emotion"] == "curious"
        assert stored["state_delta"] == {"trust": 3}
        assert stored["session_control"]["continue_session"] is True
        assert "npc_utterance" not in stored, "the line is the row's content"
        # The raw output is what the model wrote: here, not even JSON.
        assert row["raw_output_json"] == _CUT_IN_OBSERVATIONS
        with pytest.raises(json.JSONDecodeError):
            json.loads(row["raw_output_json"])

    @pytest.mark.asyncio
    async def test_a_salvaged_turns_kept_observations_are_in_the_debrief(self):
        """The acceptance test. Read from the raw output, as the debrief used
        to, this turn had no observations at all: the raw text is not JSON."""
        _, conn = await _play(_Replies(_Raw(_CUT_IN_OBSERVATIONS)))
        row = _npc_row(conn)
        assert debrief_engine._parse_rubric_observations(row["raw_output_json"]) == []

        tallies = debrief_engine._tally_observations([row])
        assert (tallies["clarity"].notes, tallies["clarity"].net) == (1, 2)
        assert "ownership" not in tallies, "the observation the cut landed in is not scored"
        records = debrief_engine._build_debrief_turn_records([row])
        assert records[0].rubric_observations == [_OBS_WHOLE]

    @pytest.mark.asyncio
    async def test_a_reply_that_was_turned_down_is_not_scored(self):
        """A line stopped for safety takes its turn with it. The raw output
        still holds the observations the model wrote for a reply the player
        never got; the debrief used to count them."""
        _, conn = await _play(_Replies(_turn(_HARD)))
        row = _npc_row(conn)
        assert len(debrief_engine._parse_rubric_observations(row["raw_output_json"])) == 2
        assert debrief_engine._tally_observations([row]) == {}
        assert debrief_engine._build_debrief_turn_records([row])[0].rubric_observations == []

    @pytest.mark.asyncio
    async def test_a_retried_line_keeps_the_notes_on_the_players_words(self):
        _, conn = await _play(_Replies(_turn(_LEAKS), {"npc_utterance": _CLEAN}))
        tallies = debrief_engine._tally_observations([_npc_row(conn)])
        assert {k: (v.notes, v.net) for k, v in tallies.items()} == {
            "clarity": (1, 2), "ownership": (1, 1),
        }

    def test_a_row_from_before_the_column_is_read_from_its_raw_output(self):
        old = {"raw_output_json": json.dumps(_turn()), "output_json": None}
        assert debrief_engine._turn_observations(old) == [_OBS_WHOLE, _OBS_CUT]
        # And a row read without the column at all, as an older query would.
        assert debrief_engine._turn_observations({"raw_output_json": json.dumps(_turn())}) == [
            _OBS_WHOLE, _OBS_CUT,
        ]
        # A stored turn with no observations is not topped up from the raw text.
        kept = {"raw_output_json": json.dumps(_turn()), "output_json": json.dumps({"rubric_observations": []})}
        assert debrief_engine._turn_observations(kept) == []

    def test_the_debrief_of_a_session_with_a_salvaged_turn(self, tmp_config):
        """End to end: the session's debrief carries the kept observation."""
        app = create_app(tmp_config)
        runtime = _Replies(_Raw(_CUT_IN_OBSERVATIONS), _turn(_CLEAN, rubric_observations=[]))
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            for text in ("I pushed back on a deadline.", "We moved it by a week."):
                assert client.post(f"/api/sessions/{sid}/turn", json={"content": text}).status_code == 200
            assert client.post(f"/api/sessions/{sid}/end").status_code == 200
            row = app.state.db.connection().execute(
                "SELECT output_json, raw_output_json FROM turn_session_turns "
                "WHERE session_id = ? AND role = 'npc' ORDER BY turn_number ASC LIMIT 1",
                (sid,),
            ).fetchone()
        tallies = debrief_engine._tally_observations([row])
        assert (tallies["clarity"].notes, tallies["clarity"].net) == (1, 2)
