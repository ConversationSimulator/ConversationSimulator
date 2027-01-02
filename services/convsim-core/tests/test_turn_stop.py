# SPDX-License-Identifier: Apache-2.0
"""Stopping a reply, and a reply nobody is waiting for (issue #540).

The composer was locked from the moment a message was sent until the turn
committed, and the only way out was End session. Worse, the model went on
writing: a player who closed the window, or who ended the session mid-turn,
left the engine generating a reply nobody would read, on the one slot the
next conversation needed.

A turn now runs as a task the core holds (``services/turns_in_flight``), so:

  * **Stop** (``POST /turn/cancel``, or ``turn.cancel`` on the session
    socket) cancels it. Nothing of it is committed; the request that sent it
    answers 409 ``TURN_STOPPED``; the socket hears ``turn.stopped``. By the
    time Stop answers, the engine's stream is closed and nothing more is
    generated.
  * **The attempt is recorded** as a timing record with ``stopped`` set and
    no turn number: it is not a turn of the transcript, the debrief or the
    turn count.
  * **End session cancels first**, and so does deleting the session.
  * **Leaving is stopping.** With no request waiting, no socket listening and
    nobody asking after the turn by id, it is cancelled after a grace period
    (``CONVSIM_TURN_ORPHAN_GRACE_S``). Tested against a real server, whose
    connections really close.
  * **The audio goes with it**: sentences spoken while the stopped reply
    streamed are not served afterwards.

The fake runtime's paced mode makes a reply last long enough to stop. What
"the engine's stream is closed" means for the two real engines is tested at
the end: cancelling the turn hangs up on llama-server, and on Ollama, and
both stop writing when their caller hangs up.
"""
from __future__ import annotations

import asyncio
import json
import re
import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, List, Optional

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from convsim_core.app import create_app
from convsim_core.runtime.fake import FAKE_PACE_ENV, FakeChatRuntime
from convsim_core.runtime.llama_cpp import LlamaCppConfig, LlamaCppRuntime
from convsim_core.runtime.ollama_adapter import OllamaChatRuntime
from convsim_core.runtime.types import ChatRequest, ChatToken
from convsim_core.services import turns_in_flight as tif
from convsim_core.services.model_manager_service import set_active_config
from convsim_core.services.turns_in_flight import ORPHAN_GRACE_ENV, TurnsInFlight, orphan_grace_s
from convsim_core.tts.types import TtsRequest, TtsResult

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

_TURN_ID = "5d2a9c1e-7b34-4e8f-a6c0-3f9e1b7d2c48"
_PLAYER = "I led the payments migration last year."
# What the fake runtime says on every turn.
_FAKE_LINE = "Hello there. I am a simulated NPC."


def _paced(pace_ms: float) -> FakeChatRuntime:
    runtime = FakeChatRuntime()
    runtime.pace_ms = pace_ms
    return runtime


def _session_on(app, client, runtime, **setup: Any) -> str:
    set_active_config(app.state.db.connection(), "llama_cpp", "some-model")
    app.state.runtime = runtime
    res = client.post("/api/sessions", json={**_SETUP, **setup})
    assert res.status_code == 201, res.text
    sid = res.json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/start").status_code == 200
    return sid


def _submit(client, sid: str, turn_id: Optional[str] = _TURN_ID, content: str = _PLAYER):
    body: dict = {"content": content}
    if turn_id is not None:
        body["turn_id"] = turn_id
    return client.post(f"/api/sessions/{sid}/turn", json=body)


def _in_thread(fn) -> tuple[threading.Thread, dict]:
    out: dict = {}

    def go():
        out["res"] = fn()

    thread = threading.Thread(target=go)
    thread.start()
    return thread, out


def _wait_for(predicate, timeout: float = 5.0, what: str = "timed out waiting") -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.005)
    raise AssertionError(what)


def _exchanges(client, sid: str) -> List[dict]:
    turns = client.get(f"/api/sessions/{sid}/transcript").json()["turns"]
    return [t for t in turns if t["role"] in ("player", "npc")]


def _timing_events(app, sid: str) -> List[tuple[Optional[int], dict]]:
    rows = app.state.db.connection().execute(
        "SELECT turn_number, payload_json FROM turn_session_events "
        "WHERE session_id = ? AND event_type = 'turn_timing' ORDER BY id",
        (sid,),
    ).fetchall()
    return [(r["turn_number"], json.loads(r["payload_json"])) for r in rows]


def _stop_and_time(client, sid: str, body: Optional[dict] = None):
    started = time.perf_counter()
    res = client.post(f"/api/sessions/{sid}/turn/cancel", json=body)
    return res, time.perf_counter() - started


def _assert_nothing_more_is_written(runtime: FakeChatRuntime) -> None:
    written = (runtime.progress_written, runtime.tokens_written)
    time.sleep(0.3)
    assert (runtime.progress_written, runtime.tokens_written) == written, (
        "the engine went on generating after the stop"
    )


# ---------------------------------------------------------------------------
# Stop
# ---------------------------------------------------------------------------


class TestStop:
    def test_stop_while_the_reply_is_being_written(self, tmp_config):
        """The acceptance test, writing: within a second the engine's stream
        is closed, nothing more is generated, and nothing is committed."""
        app = create_app(tmp_config)
        runtime = _paced(60)
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            thread, sent = _in_thread(lambda: _submit(client, sid))
            _wait_for(lambda: runtime.tokens_written >= 3, what="the reply never started")
            assert runtime.streams_cut_short == 0

            stop, took = _stop_and_time(client, sid)
            # By the time Stop answers, the stream is closed.
            assert runtime.streams_cut_short == 1
            assert took < 1.0
            _assert_nothing_more_is_written(runtime)
            thread.join(10.0)

            detail = client.get(f"/api/sessions/{sid}").json()
            exchanges = _exchanges(client, sid)
            status = client.get(f"/api/sessions/{sid}/turn/{_TURN_ID}").json()

        assert stop.status_code == 200, stop.text
        assert stop.json() == {"session_id": sid, "cancelled": True, "state": "PlayerTurnListening"}
        # The request that sent the message is told its reply was stopped.
        assert sent["res"].status_code == 409
        assert sent["res"].json()["error"]["code"] == "TURN_STOPPED"
        assert sent["res"].json()["error"]["message"] == "The reply was stopped. Nothing was recorded."
        # Nothing is committed: the session is back at the player's turn.
        assert exchanges == []
        assert detail["turn_count"] == 0
        assert detail["state"] == "PlayerTurnListening"
        assert status["status"] == "unknown"
        assert runtime.streams_opened == 1

    def test_stop_while_the_prompt_is_being_read(self, tmp_config):
        """The acceptance test, reading: not a word has been written yet."""
        app = create_app(tmp_config)
        runtime = _paced(400)
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            thread, sent = _in_thread(lambda: _submit(client, sid))
            _wait_for(lambda: runtime.streams_opened == 1, what="the turn never reached the engine")
            assert runtime.tokens_written == 0

            stop, took = _stop_and_time(client, sid, {"turn_id": _TURN_ID})
            assert runtime.streams_cut_short == 1
            assert took < 1.0
            _assert_nothing_more_is_written(runtime)
            thread.join(10.0)
            exchanges = _exchanges(client, sid)

        assert stop.json()["cancelled"] is True
        assert runtime.tokens_written == 0
        assert sent["res"].status_code == 409
        assert exchanges == []

    def test_stop_over_the_session_socket(self, tmp_config):
        app = create_app(tmp_config)
        runtime = _paced(60)
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            with client.websocket_connect(f"/ws/session/{sid}") as ws:
                assert ws.receive_json()["type"] == "session.state"
                thread, sent = _in_thread(lambda: _submit(client, sid))
                _wait_for(lambda: runtime.tokens_written >= 3)
                ws.send_json({"type": "turn.cancel", "turn_id": _TURN_ID})
                events = []
                while True:
                    event = ws.receive_json()
                    events.append(event)
                    if event["type"] == "turn.stopped":
                        break
                thread.join(10.0)
            exchanges = _exchanges(client, sid)

        assert events[-1]["payload"] == {"turn_id": _TURN_ID, "reason": "player"}
        assert runtime.streams_cut_short == 1
        assert sent["res"].status_code == 409
        assert sent["res"].json()["error"]["code"] == "TURN_STOPPED"
        assert exchanges == []
        # No committed turn was announced for the stopped reply.
        assert "npc.final" not in [e["type"] for e in events]

    def test_a_rest_stop_is_heard_on_the_socket_too(self, tmp_config):
        app = create_app(tmp_config)
        runtime = _paced(60)
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            with client.websocket_connect(f"/ws/session/{sid}") as ws:
                assert ws.receive_json()["type"] == "session.state"
                thread, _ = _in_thread(lambda: _submit(client, sid, turn_id=None))
                _wait_for(lambda: runtime.tokens_written >= 3)
                assert client.post(f"/api/sessions/{sid}/turn/cancel").json()["cancelled"] is True
                while True:
                    event = ws.receive_json()
                    if event["type"] == "turn.stopped":
                        break
                thread.join(10.0)
        assert event["payload"] == {"turn_id": None, "reason": "player"}

    @pytest.mark.parametrize("message", [
        "not json", "[]", '{"type": "something.else"}', '{"type": "turn.cancel", "turn_id": 7}',
        '{"type": "turn.cancel", "turn_id": "another-turn-entirely"}',
    ])
    def test_a_socket_message_that_is_not_a_stop_for_this_turn_is_ignored(self, tmp_config, message):
        app = create_app(tmp_config)
        runtime = _paced(15)
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            with client.websocket_connect(f"/ws/session/{sid}") as ws:
                assert ws.receive_json()["type"] == "session.state"
                thread, sent = _in_thread(lambda: _submit(client, sid))
                _wait_for(lambda: runtime.tokens_written >= 1)
                ws.send_text(message)
                thread.join(10.0)
        assert sent["res"].status_code == 200, sent["res"].text
        assert runtime.streams_cut_short == 0

    def test_a_stop_for_another_turn_stops_nothing(self, tmp_config):
        app = create_app(tmp_config)
        runtime = _paced(15)
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            thread, sent = _in_thread(lambda: _submit(client, sid))
            _wait_for(lambda: runtime.tokens_written >= 1)
            stop = client.post(f"/api/sessions/{sid}/turn/cancel", json={"turn_id": "some-other-turn"})
            thread.join(10.0)
        assert stop.json()["cancelled"] is False
        assert sent["res"].status_code == 200
        assert sent["res"].json()["events"][1]["payload"]["content"] == _FAKE_LINE

    def test_with_nothing_to_stop(self, tmp_config):
        app = create_app(tmp_config)
        with TestClient(app) as client:
            sid = _session_on(app, client, FakeChatRuntime())
            idle = client.post(f"/api/sessions/{sid}/turn/cancel")
            assert idle.status_code == 200
            assert idle.json() == {"session_id": sid, "cancelled": False, "state": "PlayerTurnListening"}
            # A turn that has committed is a turn of the conversation.
            assert _submit(client, sid).status_code == 200
            late = client.post(f"/api/sessions/{sid}/turn/cancel", json={"turn_id": _TURN_ID})
            assert late.json()["cancelled"] is False
            assert len(_exchanges(client, sid)) == 2
            assert client.post("/api/sessions/sess-nope/turn/cancel").status_code == 404

    def test_the_same_message_can_be_sent_again_after_a_stop(self, tmp_config):
        """Stop keeps the player's words in the composer; sending them again,
        even under the same id, is a turn like any other."""
        app = create_app(tmp_config)
        runtime = _paced(60)
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            thread, _ = _in_thread(lambda: _submit(client, sid))
            _wait_for(lambda: runtime.tokens_written >= 3)
            client.post(f"/api/sessions/{sid}/turn/cancel")
            thread.join(10.0)

            runtime.pace_ms = 0
            again = _submit(client, sid)
            exchanges = _exchanges(client, sid)
            detail = client.get(f"/api/sessions/{sid}").json()

        assert again.status_code == 200, again.text
        assert again.json()["replayed"] is False
        assert [t["role"] for t in exchanges] == ["player", "npc"]
        assert exchanges[0]["content"] == _PLAYER
        assert detail["turn_count"] == 1


class TestTheStoppedAttemptIsRecorded:
    def test_it_is_a_timing_record_and_not_a_turn(self, tmp_config):
        """The acceptance test: absent from the transcript, the debrief and
        the turn count; present as a ``stopped`` timing record."""
        app = create_app(tmp_config)
        runtime = _paced(60)
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            thread, _ = _in_thread(lambda: _submit(client, sid))
            _wait_for(lambda: runtime.tokens_written >= 3)
            client.post(f"/api/sessions/{sid}/turn/cancel")
            thread.join(10.0)
            stopped_only = _timing_events(app, sid)

            runtime.pace_ms = 0
            assert _submit(client, sid, turn_id=None, content="Let me put that differently.").status_code == 200
            debug = client.get(f"/api/sessions/{sid}/debug").json()
            timings = _timing_events(app, sid)
            assert client.post(f"/api/sessions/{sid}/end").status_code == 200
            debrief = client.post(f"/api/sessions/{sid}/debrief", json={})
            transcript = client.get(f"/api/sessions/{sid}/transcript").json()["turns"]

        # One record, with no turn number: it is not a turn.
        assert len(stopped_only) == 1
        number, record = stopped_only[0]
        assert number is None
        assert record["stopped"] is True
        assert record["total_ms"] >= 0
        # The turn after it is turn 1, with a record of its own.
        assert [n for n, _ in timings] == [None, 1]
        assert timings[1][1]["stopped"] is False

        assert debug["stopped_attempts"] == 1
        assert [t["turn_number"] for t in debug["turns"]] == [1]
        assert [t["role"] for t in transcript] == ["npc_opening", "player", "npc"]
        assert _PLAYER not in json.dumps(transcript)
        assert debrief.status_code in (200, 201), debrief.text
        assert _PLAYER not in debrief.text

    def test_everything_that_reads_the_session_takes_a_record_with_no_turn_number(self, tmp_config):
        """The stopped attempt is the first timing record with no turn to
        belong to. The export, the session list, the rolling speeds and the
        debug view all read the session's events."""
        app = create_app(tmp_config)
        runtime = _paced(60)
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            thread, _ = _in_thread(lambda: _submit(client, sid))
            _wait_for(lambda: runtime.tokens_written >= 3)
            client.post(f"/api/sessions/{sid}/turn/cancel")
            thread.join(10.0)
            runtime.pace_ms = 0
            assert _submit(client, sid, turn_id=None, content="A different answer.").status_code == 200

            export = client.get(f"/api/sessions/{sid}/export")
            listed = client.get("/api/sessions")
            rolling = client.get("/api/performance/rolling")
            debug = client.get(f"/api/sessions/{sid}/debug")
            detail = client.get(f"/api/sessions/{sid}")

        for res in (export, listed, rolling, debug, detail):
            assert res.status_code == 200, res.text
        # The words of the stopped attempt were never stored anywhere.
        assert _PLAYER not in export.text
        assert "A different answer." in export.text
        assert detail.json()["turn_count"] == 1

    def test_a_stopped_attempt_does_not_skew_the_turn_estimate(self, tmp_config):
        """The client's "about N seconds" comes from the session's records of
        whole turns. An attempt cut short after a moment is not one."""
        from convsim_core.services.turn_timing import load_turn_timings

        app = create_app(tmp_config)
        runtime = _paced(60)
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            thread, _ = _in_thread(lambda: _submit(client, sid))
            _wait_for(lambda: runtime.tokens_written >= 3)
            client.post(f"/api/sessions/{sid}/turn/cancel")
            thread.join(10.0)
            assert load_turn_timings(app.state.db.connection(), sid) == {}


# ---------------------------------------------------------------------------
# Ending the session
# ---------------------------------------------------------------------------


class TestEndingTheSessionDuringATurn:
    def test_end_session_cancels_the_turn_first(self, tmp_config):
        """The acceptance test."""
        app = create_app(tmp_config)
        runtime = _paced(60)
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            with client.websocket_connect(f"/ws/session/{sid}") as ws:
                assert ws.receive_json()["type"] == "session.state"
                thread, sent = _in_thread(lambda: _submit(client, sid))
                _wait_for(lambda: runtime.tokens_written >= 3)

                started = time.perf_counter()
                ended = client.post(f"/api/sessions/{sid}/end")
                took = time.perf_counter() - started
                assert runtime.streams_cut_short == 1
                _assert_nothing_more_is_written(runtime)
                thread.join(10.0)
                events = []
                while True:
                    event = ws.receive_json()
                    events.append(event)
                    if event["type"] == "turn.stopped":
                        break
            detail = client.get(f"/api/sessions/{sid}").json()
            exchanges = _exchanges(client, sid)
            timings = _timing_events(app, sid)

        assert ended.status_code == 200, ended.text
        assert took < 1.0
        assert sent["res"].status_code == 409
        assert sent["res"].json()["error"]["code"] == "TURN_STOPPED"
        assert events[-1]["payload"] == {"turn_id": _TURN_ID, "reason": "session_ended"}
        assert detail["state"] == "Ended"
        assert detail["turn_count"] == 0
        assert exchanges == []
        assert [(n, t["stopped"]) for n, t in timings] == [(None, True)]

    def test_deleting_the_session_cancels_the_turn_first(self, tmp_config):
        app = create_app(tmp_config)
        runtime = _paced(60)
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            thread, sent = _in_thread(lambda: _submit(client, sid))
            _wait_for(lambda: runtime.tokens_written >= 3)
            deleted = client.delete(f"/api/sessions/{sid}")
            assert runtime.streams_cut_short == 1
            _assert_nothing_more_is_written(runtime)
            thread.join(10.0)
            gone = client.get(f"/api/sessions/{sid}")
        assert deleted.status_code in (200, 204), deleted.text
        assert sent["res"].status_code == 409
        assert gone.status_code == 404


# ---------------------------------------------------------------------------
# The audio
# ---------------------------------------------------------------------------

_WAV = b"RIFF" + (36).to_bytes(4, "little") + b"WAVEfmt " + b"\0" * 24 + b"data" + b"\0" * 4


class _Voice:
    id = "test-voice"
    display_name = "Test voice"

    def __init__(self, cache_dir: Path) -> None:
        self._cache_dir = cache_dir
        cache_dir.mkdir(parents=True, exist_ok=True)
        self.spoken: list[str] = []

    async def synthesize(self, request: TtsRequest) -> TtsResult:
        self.spoken.append(request.text)
        path = self._cache_dir / f"{len(self.spoken):032x}.wav"
        path.write_bytes(_WAV)
        return TtsResult(audio_path=str(path), voice_id=request.voice_id)

    async def clear_cache(self) -> int:
        return 0

    async def cache_size(self) -> dict:
        return {"files": 0, "size_bytes": 0}


class TestTheAudioGoesWithIt:
    def test_a_stopped_replys_audio_is_not_served(self, tmp_config, tmp_path):
        app = create_app(tmp_config)
        runtime = _paced(40)
        with TestClient(app) as client:
            voice = _Voice(tmp_path / "tts-cache")
            app.state.tts_worker = voice
            sid = _session_on(app, client, runtime, tts_enabled=True)
            with client.websocket_connect(f"/ws/session/{sid}") as ws:
                assert ws.receive_json()["type"] == "session.state"
                thread, _ = _in_thread(lambda: _submit(client, sid))
                # The first sentence is spoken as it streams (#544).
                _wait_for(lambda: "Hello there." in voice.spoken, what="the first sentence was never spoken")
                assert client.get(f"/api/sessions/{sid}/speech/1/0").status_code == 200

                client.post(f"/api/sessions/{sid}/turn/cancel")
                thread.join(10.0)
            # The words were not kept, so neither is their audio.
            assert client.get(f"/api/sessions/{sid}/speech/1/0").status_code == 404
            assert app.state.speech.sentence(sid, 1, 0) is None

            # The next turn is turn 1 too, and speaks its own words from
            # the same address, so that address must never be cached.
            runtime.pace_ms = 0
            sent = _submit(client, sid)
            assert sent.status_code == 200, sent.text
            audio = client.get(f"/api/sessions/{sid}/speech/1/0")
        assert audio.status_code == 200
        assert audio.headers["cache-control"] == "no-store"


# ---------------------------------------------------------------------------
# Leaving is stopping
# ---------------------------------------------------------------------------


class TestGracePeriod:
    def test_the_default_and_the_override(self, monkeypatch):
        monkeypatch.delenv(ORPHAN_GRACE_ENV, raising=False)
        assert orphan_grace_s() == tif.DEFAULT_ORPHAN_GRACE_S == 10.0
        monkeypatch.setenv(ORPHAN_GRACE_ENV, "2.5")
        assert orphan_grace_s() == 2.5
        monkeypatch.setenv(ORPHAN_GRACE_ENV, "-3")
        assert orphan_grace_s() == 0.0
        monkeypatch.setenv(ORPHAN_GRACE_ENV, "soon")
        assert orphan_grace_s() == 10.0
        monkeypatch.setenv(ORPHAN_GRACE_ENV, "  ")
        assert orphan_grace_s() == 10.0


async def _forever(turn) -> None:
    await asyncio.sleep(3600)


class TestTheWatcher:
    """The registry's rule for "nobody is waiting", on its own."""

    @pytest.fixture(autouse=True)
    def _short_grace(self, monkeypatch):
        monkeypatch.setenv(ORPHAN_GRACE_ENV, "0.2")
        monkeypatch.setattr(tif, "_WATCH_INTERVAL_S", 0.02)

    @pytest.mark.asyncio
    async def test_a_turn_nobody_waits_for_is_stopped_after_the_grace_period(self):
        turns = TurnsInFlight()
        started = time.monotonic()
        turn = turns.start("s", "turn-0001", _forever, has_listeners=lambda: False)
        await asyncio.wait({turn.task}, timeout=3.0)
        took = time.monotonic() - started
        assert turn.task.cancelled()
        assert turn.stop_reason == "left"
        assert 0.2 <= took < 1.5
        assert turns.get("s") is None
        await turns.shutdown()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("who", ["a request", "a socket", "somebody asking by id"])
    async def test_it_goes_on_while_anybody_is_there(self, who):
        turns = TurnsInFlight()
        turn = turns.start("s", "turn-0001", _forever, has_listeners=lambda: who == "a socket")
        if who == "a request":
            turn.attached = 1
        if who == "somebody asking by id":
            assert turns.asked_after("s", "turn-0001") is turn
        await asyncio.sleep(0.6)
        assert turn.running and turn.stop_reason is None
        await turns.shutdown()

    @pytest.mark.asyncio
    async def test_coming_back_within_the_grace_period_starts_it_over(self):
        """A page reload: the socket drops and is back a moment later."""
        listening = {"now": False}
        turns = TurnsInFlight()
        turn = turns.start("s", None, _forever, has_listeners=lambda: listening["now"])
        await asyncio.sleep(0.12)
        listening["now"] = True
        await asyncio.sleep(0.1)
        listening["now"] = False
        await asyncio.sleep(0.12)
        assert turn.running, "the time away before the reload was counted"
        await asyncio.wait({turn.task}, timeout=3.0)
        assert turn.stop_reason == "left"
        await turns.shutdown()

    @pytest.mark.asyncio
    async def test_asking_after_another_turn_is_not_being_there(self):
        turns = TurnsInFlight()
        turn = turns.start("s", "turn-0001", _forever, has_listeners=lambda: False)
        assert turns.asked_after("s", "turn-0002") is None
        assert turns.asked_after("other-session", "turn-0001") is None
        await asyncio.wait({turn.task}, timeout=3.0)
        assert turn.stop_reason == "left"
        await turns.shutdown()

    @pytest.mark.asyncio
    async def test_a_committed_turn_is_never_stopped(self):
        release = asyncio.Event()

        async def commits(turn) -> str:
            turn.committed = True
            await release.wait()
            return "done"

        turns = TurnsInFlight()
        turn = turns.start("s", "turn-0001", commits, has_listeners=lambda: False)
        await asyncio.sleep(0.5)
        assert turn.running
        assert await turns.stop("s", "player") is False
        release.set()
        assert await turn.task == "done"
        await turns.shutdown()

    @pytest.mark.asyncio
    async def test_the_first_reason_to_stop_is_the_one_recorded(self):
        turns = TurnsInFlight()
        turn = turns.start("s", "turn-0001", _forever, has_listeners=lambda: True)
        await asyncio.sleep(0)
        assert await turns.stop("s", "player") is True
        assert turn.stop_reason == "player"
        assert await turns.stop("s", "session_ended") is False
        assert turn.stop_reason == "player"
        await turns.shutdown()

    @pytest.mark.asyncio
    async def test_closing_the_app_cancels_what_is_in_flight(self):
        turns = TurnsInFlight()
        turn = turns.start("s", "turn-0001", _forever, has_listeners=lambda: True)
        await asyncio.sleep(0)
        await turns.shutdown()
        assert turn.task.cancelled()


@contextmanager
def _served(app):
    """The app on a real local port, so a client can really hang up."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="on"))
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    thread.start()
    try:
        _wait_for(lambda: server.started, timeout=15.0, what="the server never started")
        yield f"http://127.0.0.1:{port}", port
    finally:
        server.should_exit = True
        thread.join(15.0)
        sock.close()


def _send_and_hang_up(port: int, sid: str, turn_id: str) -> None:
    """Submit a turn over a raw connection and close it without reading."""
    body = json.dumps({"content": _PLAYER, "turn_id": turn_id}).encode()
    head = (
        f"POST /api/sessions/{sid}/turn HTTP/1.1\r\n"
        f"Host: 127.0.0.1:{port}\r\n"
        "Content-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\n"
        "\r\n"
    ).encode()
    conn = socket.create_connection(("127.0.0.1", port), timeout=5.0)
    try:
        conn.sendall(head + body)
        # Long enough for the server to have the request, then gone.
        time.sleep(0.3)
    finally:
        conn.close()


class TestLeavingIsStopping:
    """Against a real server: the player's window really closes."""

    def test_a_turn_whose_player_has_gone_is_cancelled_after_the_grace_period(self, tmp_config, monkeypatch):
        """The acceptance test: no request, no socket; the engine's stream is
        closed once the grace period is up, and nothing is committed."""
        monkeypatch.setenv(ORPHAN_GRACE_ENV, "0.5")
        app = create_app(tmp_config)
        runtime = _paced(150)
        with _served(app) as (base, port), httpx.Client(base_url=base, timeout=10.0) as client:
            sid = _session_on(app, client, runtime)
            _send_and_hang_up(port, sid, _TURN_ID)
            left_at = time.monotonic()
            assert runtime.streams_opened == 1
            assert runtime.streams_cut_short == 0, "a dropped connection stopped the turn at once"

            _wait_for(lambda: runtime.streams_cut_short == 1, timeout=5.0,
                      what="the abandoned turn was never stopped")
            took = time.monotonic() - left_at
            _assert_nothing_more_is_written(runtime)

            detail = client.get(f"/api/sessions/{sid}").json()
            exchanges = _exchanges(client, sid)
            status = client.get(f"/api/sessions/{sid}/turn/{_TURN_ID}").json()
            timings = _timing_events(app, sid)

        # Not before the grace period, and within a second of it.
        assert 0.5 <= took < 2.0
        assert detail["turn_count"] == 0
        assert detail["state"] == "PlayerTurnListening"
        assert exchanges == []
        assert status["status"] == "unknown"
        assert [(n, t["stopped"]) for n, t in timings] == [(None, True)]

    def test_a_player_who_asks_after_the_turn_is_still_there(self, tmp_config, monkeypatch):
        """The client that gave up on its request asks after the turn by id
        (issue #541). That is somebody waiting: the turn runs to its end."""
        monkeypatch.setenv(ORPHAN_GRACE_ENV, "0.3")
        app = create_app(tmp_config)
        runtime = _paced(60)
        with _served(app) as (base, port), httpx.Client(base_url=base, timeout=10.0) as client:
            sid = _session_on(app, client, runtime)
            _send_and_hang_up(port, sid, _TURN_ID)
            deadline = time.monotonic() + 15.0
            status = {}
            while time.monotonic() < deadline:
                status = client.get(f"/api/sessions/{sid}/turn/{_TURN_ID}").json()
                if status["status"] != "in_flight":
                    break
                time.sleep(0.1)
            exchanges = _exchanges(client, sid)

        assert status["status"] == "committed", status
        assert status["response"]["events"][1]["payload"]["content"] == _FAKE_LINE
        assert runtime.streams_cut_short == 0
        assert [t["role"] for t in exchanges] == ["player", "npc"]

    def test_a_player_who_stays_is_answered(self, tmp_config, monkeypatch):
        """A request that is still connected keeps its turn, however long the
        grace period says a turn may be left alone."""
        monkeypatch.setenv(ORPHAN_GRACE_ENV, "0.2")
        app = create_app(tmp_config)
        runtime = _paced(50)
        with _served(app) as (base, _), httpx.Client(base_url=base, timeout=20.0) as client:
            sid = _session_on(app, client, runtime)
            sent = _submit(client, sid)
        assert sent.status_code == 200, sent.text
        assert sent.json()["events"][1]["payload"]["content"] == _FAKE_LINE
        assert runtime.streams_cut_short == 0


# ---------------------------------------------------------------------------
# The fake runtime's paced mode
# ---------------------------------------------------------------------------


class TestPacedFake:
    @pytest.mark.asyncio
    async def test_unpaced_it_is_as_fast_as_ever_and_counts_what_it_wrote(self, monkeypatch):
        monkeypatch.delenv(FAKE_PACE_ENV, raising=False)
        runtime = FakeChatRuntime()
        started = time.perf_counter()
        chunks = [c async for c in runtime.chat_stream(_request())]
        assert time.perf_counter() - started < 0.5
        assert runtime.streams_opened == 1 and runtime.streams_cut_short == 0
        assert runtime.progress_written == 2
        assert runtime.tokens_written == len(chunks) - 3

    @pytest.mark.asyncio
    async def test_paced_by_the_instance_or_by_the_environment(self, monkeypatch):
        runtime = FakeChatRuntime()
        runtime.pace_ms = 20
        started = time.perf_counter()
        chunks = [c async for c in runtime.chat_stream(_request())]
        paced = time.perf_counter() - started
        assert paced >= 0.02 * (len(chunks) - 1) * 0.8

        monkeypatch.setenv(FAKE_PACE_ENV, "20")
        from_env = FakeChatRuntime()
        started = time.perf_counter()
        _ = [c async for c in from_env.chat_stream(_request())]
        assert time.perf_counter() - started >= 0.02 * (len(chunks) - 1) * 0.8

        monkeypatch.setenv(FAKE_PACE_ENV, "not a number")
        assert FakeChatRuntime()._pace_s() == 0.0

    @pytest.mark.asyncio
    async def test_a_stream_closed_early_is_counted_and_writes_no_more(self):
        runtime = FakeChatRuntime()
        runtime.pace_ms = 5
        stream = runtime.chat_stream(_request())
        async for _ in stream:
            if runtime.tokens_written == 2:
                break
        await stream.aclose()
        assert runtime.streams_cut_short == 1
        written = runtime.tokens_written
        await asyncio.sleep(0.05)
        assert runtime.tokens_written == written == 2

    @pytest.mark.asyncio
    async def test_a_cancelled_reader_closes_the_stream(self):
        runtime = FakeChatRuntime()
        runtime.pace_ms = 20

        async def read():
            async for _ in runtime.chat_stream(_request()):
                pass

        task = asyncio.create_task(read())
        while runtime.tokens_written < 2:
            await asyncio.sleep(0.005)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert runtime.streams_cut_short == 1


def _request(model_id: Optional[str] = None) -> ChatRequest:
    from convsim_core.runtime.types import ChatMessage

    return ChatRequest(
        messages=[ChatMessage(role="user", content="Hello there, how are you today?")],
        model_id=model_id,
    )


# ---------------------------------------------------------------------------
# The real engines
# ---------------------------------------------------------------------------


class _SlowEngine:
    """A stand-in for an engine's HTTP server: it writes a word every 20 ms
    for as long as its caller stays connected, and notes when the caller
    hangs up. ``line`` turns a word into one line of the engine's stream."""

    def __init__(self, line) -> None:
        self._line = line
        self.sent = 0
        self.hung_up = asyncio.Event()
        self._server: Optional[asyncio.AbstractServer] = None
        self.port = 0

    async def __aenter__(self) -> "_SlowEngine":
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *exc: Any) -> None:
        assert self._server is not None
        self._server.close()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = await reader.readuntil(b"\r\n\r\n")
            length = re.search(rb"content-length: (\d+)", head, re.IGNORECASE)
            await reader.readexactly(int(length.group(1)) if length else 0)
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n"
                b"Transfer-Encoding: chunked\r\n\r\n"
            )
            while True:
                line = self._line(f"word{self.sent} ").encode() + b"\n"
                writer.write(b"%x\r\n%s\r\n" % (len(line), line))
                await writer.drain()
                self.sent += 1
                try:
                    # Nothing more is ever sent to us: a read that returns
                    # is the caller closing the connection.
                    if await asyncio.wait_for(reader.read(1), timeout=0.02) == b"":
                        break
                except asyncio.TimeoutError:
                    continue
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            self.hung_up.set()
            writer.close()


def _llama_line(word: str) -> str:
    return "data: " + json.dumps({"choices": [{"delta": {"content": word}, "finish_reason": None}]})


def _ollama_line(word: str) -> str:
    return json.dumps({"message": {"content": word}, "done": False})


class TestTheRealEnginesCloseTheirStream:
    """Stopping a turn cancels the task that reads the engine's stream. For
    the engine to stop writing, that has to close the connection to it."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("engine", ["llama.cpp", "ollama"])
    async def test_cancelling_the_reader_hangs_up_on_the_engine(self, engine):
        line = _llama_line if engine == "llama.cpp" else _ollama_line
        async with _SlowEngine(line) as server:
            base_url = f"http://127.0.0.1:{server.port}"
            if engine == "llama.cpp":
                runtime: Any = LlamaCppRuntime(LlamaCppConfig(base_url=base_url, model_id="some-model"))
            else:
                runtime = OllamaChatRuntime(base_url=base_url)
            tokens: List[str] = []

            async def read() -> None:
                async for chunk in runtime.chat_stream(_request("some-model")):
                    if isinstance(chunk, ChatToken):
                        tokens.append(chunk.text)

            task = asyncio.create_task(read())
            deadline = time.monotonic() + 5.0
            while len(tokens) < 3 and time.monotonic() < deadline:
                await asyncio.sleep(0.005)
            assert tokens[:3] == ["word0 ", "word1 ", "word2 "], "the engine's stream was never read"
            assert not server.hung_up.is_set()

            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            # Within a second; in practice, at once.
            await asyncio.wait_for(server.hung_up.wait(), timeout=1.0)
            sent = server.sent
            await asyncio.sleep(0.1)
            assert server.sent == sent, "the engine went on writing after the stop"
            if engine == "ollama":
                await runtime._client.aclose()
