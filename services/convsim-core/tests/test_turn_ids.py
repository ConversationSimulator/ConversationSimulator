# SPDX-License-Identifier: Apache-2.0
"""Never run the same turn twice (issue #541).

The turn endpoint was not idempotent. A request that outlived the client's
ten-minute ceiling and then committed could be sent again by a manual retry,
and the client guessed at what the core had recorded by re-reading the
transcript every 15 s. Each submit now carries a ``turn_id`` the client makes,
stored with the turn:

  * sent again while its turn is being written, it waits for the same result;
  * sent again once the turn has committed, it is answered from what was
    stored, and nothing is generated;
  * any other submit during a turn is the 409 from #538's lock;
  * ``GET /api/sessions/{id}/turn/{turn_id}`` says what became of a turn, so
    the client's reconcile loop asks by id and no longer guesses.
"""
from __future__ import annotations

import asyncio
import json
import threading
import time
from pathlib import Path
from typing import Any, List

import pytest
from fastapi.testclient import TestClient

from convsim_core.app import create_app
from convsim_core.runtime.fake import FakeChatRuntime
from convsim_core.runtime.types import ChatFinal, ChatRequest, ChatToken
from convsim_core.services.model_manager_service import set_active_config
from convsim_core.services.turn_pipeline import TURN_RESULT_EVENT_TYPE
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

_TURN_ID = "3f0c6a52-8d1e-4f57-9a3b-0c2d4e6f8a10"
_OTHER_ID = "b7e1d9c4-2a63-4c0f-8e55-91d3f7a2c6be"
_LINE = "Thanks for coming in. Tell me about a hard project."
# What the character says on later turns: a line said twice would be retried
# by the repetition guard (#580), which is not what these tests count.
_LATER_LINES = ("What did you learn from it?", "Who else was involved?")
_PLAYER = "I led the payments migration last year."


def _turn(line: str = _LINE, **fields: Any) -> dict:
    body = {
        "npc_utterance": line,
        "npc_emotion": "warm",
        "state_delta": {"trust": 4},
        "event_flags": ["opened_up"],
        "rubric_observations": [{"rubric_id": "clarity", "observation": "Direct.", "score_delta": 1}],
        "safety": {"status": "ok"},
        "session_control": {"continue_session": True},
    }
    body.update(fields)
    return body


class _Gated(FakeChatRuntime):
    """Writes each reply only once ``release`` is set, and counts its calls.

    ``errors`` are raised, in order, by the first calls; after them every
    call writes a whole turn, ``_LINE`` first.
    """

    def __init__(self, *errors: BaseException, held: bool = True) -> None:
        self.errors = list(errors)
        self.release = threading.Event()
        self.started = threading.Event()
        self.calls = 0
        self.written = 0
        if not held:
            self.release.set()

    def chat_stream(self, request: ChatRequest):
        self.calls += 1
        return self._go(self.errors.pop(0) if self.errors else None)

    async def _go(self, error):
        self.started.set()
        while not self.release.is_set():
            await asyncio.sleep(0.01)
        if error is not None:
            raise error
        lines = (_LINE,) + _LATER_LINES
        body = _turn(lines[min(self.written, len(lines) - 1)])
        self.written += 1
        text = json.dumps(body)
        for i in range(0, len(text), 24):
            await asyncio.sleep(0)
            yield ChatToken(text=text[i : i + 24])
        yield ChatFinal(
            text=text, model_id="fake-small", input_tokens=50, output_tokens=20,
            structured=body, finish_reason="stop",
        )


def _session_on(app, client: TestClient, runtime, **setup: Any) -> str:
    set_active_config(app.state.db.connection(), "llama_cpp", "some-model")
    app.state.runtime = runtime
    res = client.post("/api/sessions", json={**_SETUP, **setup})
    assert res.status_code == 201, res.text
    sid = res.json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/start").status_code == 200
    return sid


def _submit(client: TestClient, sid: str, turn_id: str | None = _TURN_ID, content: str = _PLAYER):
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


def _exchanges(client: TestClient, sid: str) -> List[dict]:
    turns = client.get(f"/api/sessions/{sid}/transcript").json()["turns"]
    return [t for t in turns if t["role"] in ("player", "npc")]


def _wait_for(predicate, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("timed out waiting")


# ---------------------------------------------------------------------------
# One generation, one committed turn
# ---------------------------------------------------------------------------


class TestTheSameTurnTwice:
    def test_sent_again_while_it_is_being_written_it_joins_the_turn(self, tmp_config):
        """The acceptance test, concurrently."""
        app = create_app(tmp_config)
        runtime = _Gated()
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            first_thread, first = _in_thread(lambda: _submit(client, sid))
            assert runtime.started.wait(5.0)
            second_thread, second = _in_thread(lambda: _submit(client, sid))
            # The second request is waiting on the first one's turn.
            _wait_for(lambda: app.state.turns_in_flight.get(sid).attached == 2)
            runtime.release.set()
            first_thread.join(10.0)
            second_thread.join(10.0)
            exchanges = _exchanges(client, sid)
            detail = client.get(f"/api/sessions/{sid}").json()

        assert first["res"].status_code == 200, first["res"].text
        assert second["res"].status_code == 200, second["res"].text
        # One generation, one committed turn, and both requests got it.
        assert runtime.calls == 1
        assert [t["role"] for t in exchanges] == ["player", "npc"]
        assert detail["turn_count"] == 1
        assert first["res"].json() == second["res"].json()
        body = first["res"].json()
        assert body["turn_id"] == _TURN_ID
        assert body["replayed"] is False

    def test_sent_again_after_it_committed_it_is_answered_from_what_was_stored(self, tmp_config):
        """The acceptance test, after commit."""
        app = create_app(tmp_config)
        runtime = _Gated(held=False)
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            first = _submit(client, sid)
            again = _submit(client, sid)
            exchanges = _exchanges(client, sid)
            detail = client.get(f"/api/sessions/{sid}").json()

        assert first.status_code == 200 and again.status_code == 200, again.text
        assert runtime.calls == 1
        assert [t["role"] for t in exchanges] == ["player", "npc"]
        assert detail["turn_count"] == 1

        live, stored = first.json(), again.json()
        assert live["replayed"] is False and stored["replayed"] is True
        assert stored["turn_id"] == _TURN_ID
        assert stored["state"] == live["state"] == "PlayerTurnListening"
        assert stored["ending_type"] == live["ending_type"]
        # The same two events, by id and by everything they say.
        assert [e["event_type"] for e in stored["events"]] == ["player_turn", "npc_turn"]
        for was, now in zip(live["events"], stored["events"]):
            assert now["event_id"] == was["event_id"]
            assert now["payload"] == was["payload"]
        npc = stored["events"][1]["payload"]
        assert npc["content"] == _LINE
        assert npc["state_delta"] == {"trust": 4}
        assert npc["rubric_observations"] == [
            {"rubric_id": "clarity", "observation": "Direct.", "score_delta": 1},
        ]
        assert npc["timing"]["total_ms"] == live["events"][1]["payload"]["timing"]["total_ms"]
        assert npc["salvaged"] is False
        assert npc["closing_line"] is None

    def test_the_stored_turn_answers_whatever_words_come_with_the_id(self, tmp_config):
        """The id names the message; a second submit is that message again."""
        app = create_app(tmp_config)
        runtime = _Gated(held=False)
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            _submit(client, sid)
            again = _submit(client, sid, content="Something else entirely.")
        assert again.json()["replayed"] is True
        assert again.json()["events"][0]["payload"]["content"] == _PLAYER
        assert runtime.calls == 1

    def test_a_turn_that_committed_after_the_client_gave_up_is_not_run_again(self, tmp_config):
        """The scenario in PR #502's known-limitation note: the request
        outlives the client's ceiling and then commits, and the player tries
        again by hand. It commits once."""
        app = create_app(tmp_config)
        runtime = _Gated()
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            # The request the client gave up on. Nobody reads its answer.
            abandoned_thread, _ = _in_thread(lambda: _submit(client, sid))
            assert runtime.started.wait(5.0)
            # The reconcile loop asks by id and is told to keep waiting.
            status = client.get(f"/api/sessions/{sid}/turn/{_TURN_ID}").json()
            assert status["status"] == "in_flight" and status["response"] is None
            # It commits late.
            runtime.release.set()
            abandoned_thread.join(10.0)
            # The manual retry: "Try again" resubmits with the same id.
            retry = _submit(client, sid)
            status = client.get(f"/api/sessions/{sid}/turn/{_TURN_ID}").json()
            exchanges = _exchanges(client, sid)

        assert retry.status_code == 200, retry.text
        assert retry.json()["replayed"] is True
        assert runtime.calls == 1
        assert [t["role"] for t in exchanges] == ["player", "npc"]
        # And the loop adopts the late reply by id: the same stored result.
        assert status["status"] == "committed"
        assert status["response"] == retry.json()

    def test_a_turn_that_ended_the_session_is_still_answered(self, tmp_config):
        """Without its stored result a second submit would be refused: the
        session is over. The player would never see how it ended."""
        app = create_app(tmp_config)
        with TestClient(app) as client:
            sid = _session_on(app, client, _Gated(held=False))
            first = _submit(client, sid, content="I want to kill myself.")
            assert first.status_code == 200, first.text
            assert first.json()["state"] == "Ended"
            again = _submit(client, sid, content="I want to kill myself.")
            no_id = _submit(client, sid, turn_id=None, content="Hello?")
        assert again.status_code == 200, again.text
        assert again.json()["replayed"] is True
        assert again.json()["state"] == "Ended"
        assert again.json()["ending_type"] == first.json()["ending_type"] == "safety_stop"
        assert again.json()["events"][1]["payload"] == first.json()["events"][1]["payload"]
        assert no_id.status_code == 409


class TestOtherSubmitsDuringATurn:
    @pytest.mark.parametrize("turn_id", [_OTHER_ID, None], ids=["another id", "no id"])
    def test_any_other_submit_is_turned_away(self, tmp_config, turn_id):
        app = create_app(tmp_config)
        runtime = _Gated()
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            thread, first = _in_thread(lambda: _submit(client, sid))
            assert runtime.started.wait(5.0)
            other = _submit(client, sid, turn_id=turn_id, content="Second.")
            runtime.release.set()
            thread.join(10.0)
        assert other.status_code == 409, other.text
        assert other.json()["error"]["code"] == "TURN_IN_PROGRESS"
        assert first["res"].status_code == 200
        assert runtime.calls == 1

    def test_a_submit_with_no_id_behaves_as_it_always_has(self, tmp_config):
        app = create_app(tmp_config)
        runtime = _Gated(held=False)
        with TestClient(app) as client:
            sid = _session_on(app, client, runtime)
            one = _submit(client, sid, turn_id=None, content="One.")
            two = _submit(client, sid, turn_id=None, content="One.")
            exchanges = _exchanges(client, sid)
        assert one.status_code == 200 and two.status_code == 200
        assert one.json()["turn_id"] is None and one.json()["replayed"] is False
        assert runtime.calls == 2
        assert len(exchanges) == 4


# ---------------------------------------------------------------------------
# After a failure
# ---------------------------------------------------------------------------


class TestAfterAFailure:
    @pytest.mark.parametrize("error, status, code", [
        (TimeoutError("went quiet"), 504, "TURN_TIMEOUT"),
        (ConnectionError("cannot reach"), 503, "RUNTIME_UNAVAILABLE"),
    ])
    def test_a_failed_turn_may_be_sent_again_with_the_same_id(self, tmp_config, error, status, code):
        """Nothing was committed under the id, so "Try again" runs the turn."""
        app = create_app(tmp_config)
        runtime = _Gated(error, held=False)
        with TestClient(app, raise_server_exceptions=False) as client:
            sid = _session_on(app, client, runtime)
            failed = _submit(client, sid)
            asked = client.get(f"/api/sessions/{sid}/turn/{_TURN_ID}").json()
            retry = _submit(client, sid)
            exchanges = _exchanges(client, sid)
        assert failed.status_code == status
        assert failed.json()["error"]["code"] == code
        # The reconcile loop is told nothing is coming.
        assert asked == {"session_id": sid, "turn_id": _TURN_ID, "status": "unknown", "response": None}
        assert retry.status_code == 200, retry.text
        assert retry.json()["replayed"] is False
        assert runtime.calls == 2
        assert [t["role"] for t in exchanges] == ["player", "npc"]

    def test_every_request_waiting_on_a_turn_hears_that_it_failed(self, tmp_config):
        app = create_app(tmp_config)
        runtime = _Gated(TimeoutError("went quiet"))
        with TestClient(app, raise_server_exceptions=False) as client:
            sid = _session_on(app, client, runtime)
            first_thread, first = _in_thread(lambda: _submit(client, sid))
            assert runtime.started.wait(5.0)
            second_thread, second = _in_thread(lambda: _submit(client, sid))
            _wait_for(lambda: app.state.turns_in_flight.get(sid).attached == 2)
            runtime.release.set()
            first_thread.join(10.0)
            second_thread.join(10.0)
        for res in (first["res"], second["res"]):
            assert res.status_code == 504
            assert res.json()["error"]["code"] == "TURN_TIMEOUT"
        assert runtime.calls == 1


# ---------------------------------------------------------------------------
# Asking after a turn by id
# ---------------------------------------------------------------------------


class TestTurnStatus:
    def test_an_id_the_core_never_saw_is_unknown(self, client):
        res = client.post("/api/sessions", json={**_SETUP, "runtime_id": "fake"})
        sid = res.json()["session_id"]
        client.post(f"/api/sessions/{sid}/start")
        status = client.get(f"/api/sessions/{sid}/turn/{_TURN_ID}")
        assert status.status_code == 200
        assert status.json() == {
            "session_id": sid, "turn_id": _TURN_ID, "status": "unknown", "response": None,
        }

    def test_a_missing_session_is_404(self, client):
        assert client.get(f"/api/sessions/sess-nope/turn/{_TURN_ID}").status_code == 404

    def test_another_sessions_turn_is_unknown_here(self, tmp_config):
        app = create_app(tmp_config)
        with TestClient(app) as client:
            runtime = _Gated(held=False)
            one = _session_on(app, client, runtime)
            two = _session_on(app, client, runtime)
            assert _submit(client, one).status_code == 200
            assert client.get(f"/api/sessions/{one}/turn/{_TURN_ID}").json()["status"] == "committed"
            assert client.get(f"/api/sessions/{two}/turn/{_TURN_ID}").json()["status"] == "unknown"
            # And the same id is free to be a turn of the other session.
            assert _submit(client, two).json()["replayed"] is False


class TestTurnIdValidation:
    @pytest.mark.parametrize("turn_id", ["short", "x" * 65, "has spaces in it", "semi;colon;id", "../../etc/passwd", ""])
    def test_an_id_the_core_will_not_store_is_422(self, client, turn_id):
        res = client.post("/api/sessions", json={**_SETUP, "runtime_id": "fake"})
        sid = res.json()["session_id"]
        client.post(f"/api/sessions/{sid}/start")
        refused = client.post(f"/api/sessions/{sid}/turn", json={"content": "Hello.", "turn_id": turn_id})
        assert refused.status_code == 422, refused.text
        assert client.get(f"/api/sessions/{sid}").json()["turn_count"] == 0

    @pytest.mark.parametrize("turn_id", ["abcd1234", "A" * 64, _TURN_ID, "under_score-and-dash"])
    def test_ids_a_client_may_send(self, client, turn_id):
        res = client.post("/api/sessions", json={**_SETUP, "runtime_id": "fake"})
        sid = res.json()["session_id"]
        client.post(f"/api/sessions/{sid}/start")
        ok = client.post(f"/api/sessions/{sid}/turn", json={"content": "Hello.", "turn_id": turn_id})
        assert ok.status_code == 200, ok.text
        assert ok.json()["turn_id"] == turn_id


# ---------------------------------------------------------------------------
# What is stored
# ---------------------------------------------------------------------------


class TestStorage:
    def test_the_id_is_stored_on_both_rows_of_the_exchange(self, tmp_config):
        app = create_app(tmp_config)
        with TestClient(app) as client:
            sid = _session_on(app, client, _Gated(held=False))
            _submit(client, sid)
            _submit(client, sid, turn_id=None, content="And then?")
            rows = app.state.db.connection().execute(
                "SELECT role, turn_id FROM turn_session_turns WHERE session_id = ? ORDER BY turn_number",
                (sid,),
            ).fetchall()
        assert [(r["role"], r["turn_id"]) for r in rows] == [
            ("npc_opening", None),
            ("player", _TURN_ID), ("npc", _TURN_ID),
            ("player", None), ("npc", None),
        ]

    def test_what_the_turn_answered_is_kept_without_its_words(self, tmp_config):
        """A session that does not save its transcript exports its events;
        the stored result must not carry the conversation out with them."""
        app = create_app(tmp_config)
        with TestClient(app) as client:
            sid = _session_on(app, client, _Gated(held=False), save_transcript=False)
            _submit(client, sid)
            again = _submit(client, sid)
            rows = app.state.db.connection().execute(
                "SELECT payload_json FROM turn_session_events WHERE session_id = ? AND event_type = ?",
                (sid, TURN_RESULT_EVENT_TYPE),
            ).fetchall()
        assert len(rows) == 1
        stored = rows[0]["payload_json"]
        assert _LINE not in stored and _PLAYER not in stored
        assert json.loads(stored)["turn_id"] == _TURN_ID
        # The words still come back: they are read from the turn's rows.
        assert again.json()["events"][0]["payload"]["content"] == _PLAYER
        assert again.json()["events"][1]["payload"]["content"] == _LINE

    def test_a_turn_with_no_id_stores_no_result(self, tmp_config):
        app = create_app(tmp_config)
        with TestClient(app) as client:
            sid = _session_on(app, client, _Gated(held=False))
            _submit(client, sid, turn_id=None)
            count = app.state.db.connection().execute(
                "SELECT COUNT(*) FROM turn_session_events WHERE session_id = ? AND event_type = ?",
                (sid, TURN_RESULT_EVENT_TYPE),
            ).fetchone()[0]
        assert count == 0

    def test_a_branch_takes_the_turns_and_not_their_ids(self, tmp_config):
        """A turn id answers for a submit in its own session. The branch's
        debrief scores the copied turns as the parent's would."""
        app = create_app(tmp_config)
        with TestClient(app) as client:
            sid = _session_on(app, client, _Gated(held=False))
            _submit(client, sid)
            _submit(client, sid, turn_id=_OTHER_ID, content="And then we shipped it.")
            branch = client.post(f"/api/sessions/{sid}/branch", json={"fork_turn_number": 2})
            assert branch.status_code == 201, branch.text
            branch_id = branch.json()["branch_session_id"]
            conn = app.state.db.connection()
            copied = conn.execute(
                "SELECT role, turn_id, output_json FROM turn_session_turns "
                "WHERE session_id = ? ORDER BY turn_number",
                (branch_id,),
            ).fetchall()
            status = client.get(f"/api/sessions/{branch_id}/turn/{_TURN_ID}").json()
        assert [r["role"] for r in copied] == ["npc_opening", "player", "npc"]
        assert all(r["turn_id"] is None for r in copied)
        kept = json.loads(copied[2]["output_json"])
        assert kept["rubric_observations"] == [
            {"rubric_id": "clarity", "observation": "Direct.", "score_delta": 1},
        ]
        assert status["status"] == "unknown"


# ---------------------------------------------------------------------------
# With the character's voice on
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


class TestWithVoice:
    def test_a_stored_turn_comes_with_where_its_audio_is(self, tmp_config, tmp_path):
        app = create_app(tmp_config)
        with TestClient(app) as client:
            voice = _Voice(tmp_path / "tts-cache")
            app.state.tts_worker = voice
            sid = _session_on(app, client, _Gated(held=False), tts_enabled=True)
            first = _submit(client, sid)
            # The opening line is spoken too; wait for this turn's last sentence.
            _wait_for(lambda: "Tell me about a hard project." in voice.spoken)
            spoken = list(voice.spoken)
            again = _submit(client, sid)
            time.sleep(0.2)
            spoken_after = list(voice.spoken)

        live = [e for e in first.json()["events"] if e["event_type"] == "tts_audio_chunk"]
        stored = [e for e in again.json()["events"] if e["event_type"] == "tts_audio_chunk"]
        assert len(live) == len(stored) == 2
        assert [e["event_id"] for e in stored] == [e["event_id"] for e in live]
        assert [e["payload"]["audio_path"] for e in stored] == [
            f"/sessions/{sid}/speech/1/0", f"/sessions/{sid}/speech/1/1",
        ]
        assert [e["payload"]["text"] for e in stored] == [e["payload"]["text"] for e in live]
        # Nothing is spoken a second time for a turn that is only read back.
        assert spoken_after == spoken
        assert spoken[-2:] == ["Thanks for coming in.", "Tell me about a hard project."]
