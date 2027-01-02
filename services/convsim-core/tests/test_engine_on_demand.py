# SPDX-License-Identifier: Apache-2.0
"""The local AI engine when it is needed and not there, or has another model.

The engine starts when the app opens. One that could not start then, or that
died later, used to stay down: Home and the brief went by the model's file and
said "ready", every turn failed, and "Restart engine" did nothing for an
engine that had never run. And picking another model saved the choice but left
the running engine as it was, so the player went on talking to the old one.

What must hold:

* a conversation starts the engine it needs, and says why when it cannot;
* readiness tells "no model" from "the engine is down", and the app can start it;
* the model that was picked is the one that answers, or the one before it still
  does, and the saved choice says which.

All of it runs against a fake engine that is a real process
(``tests/fake_engine.py``), through the API the app uses.
"""
from __future__ import annotations

import hashlib
import http.server
import threading
import time
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from convsim_core.app import create_app
from convsim_core.routers import preflight, setup_install
from convsim_core.runtime.active import (
    bring_engine_up,
    engine_is_down,
    engine_trouble,
    ensure_llama_sidecar_running,
)
from convsim_core.runtime.engine_variant import RUNG_CRASH, load_gpu_failure
from convsim_core.runtime.sidecar import LlamaCppSidecar, SidecarState
from convsim_core.runtime.types import RuntimeHealth, RuntimeStatus
from tests.fake_engine import (
    DISCRETE_AND_INTEGRATED,
    free_port,
    run_python_scripts,  # noqa: F401 — fixture
    write_fake_build,
)

_SESSION = {
    "scenario_id": "behavioral_interview",
    "difficulty": "standard",
    "player_role_name": "Candidate",
    "language": "en",
}
_NOT_STARTED = (
    "The AI engine could not start. It may be short of memory: close other programs, "
    "then start it again."
)
_STOPPED = "The AI engine stopped. Start it again to go on."
_INCLUDED = b"GGUF the model that came with the app"
_INCLUDED_ID = "included-model"


class App:
    """The app on a fake engine, driven the way its screens drive it."""

    def __init__(self, client: TestClient, cpu, vulkan, port: int, folder: Path) -> None:
        self.client, self.cpu, self.vulkan, self.port, self.folder = client, cpu, vulkan, port, folder

    @property
    def sidecar(self) -> LlamaCppSidecar:
        return self.client.app.state.sidecar

    def run(self, function, *args, **kwargs):
        """Await *function* in the app's own event loop."""

        async def _call():
            return await function(*args, **kwargs)

        return self.client.portal.call(_call)

    def file(self, name: str) -> str:
        path = self.folder / name
        path.write_bytes(b"GGUF " + name.encode())
        return str(path)

    def register(self, name: str) -> str:
        path = self.file(name)
        res = self.client.post("/api/models/register-gguf", json={"path": path})
        assert res.status_code == 200, res.text
        return path

    def use(self, path: str):
        return self.client.post("/api/models/use", json={"runtime_id": "llama_cpp", "model_id": path})

    def running(self, name: str = "first.gguf") -> str:
        """The player's model, chosen and loaded."""
        path = self.register(name)
        assert self.use(path).status_code == 200
        assert self.loaded() == name
        return path

    def loaded(self):
        """The file name of the model the engine is running, or None."""
        state = self.sidecar.state
        return Path(self.sidecar.model_path).name if state == SidecarState.RUNNING else None

    def selected(self):
        return self.client.get("/api/models").json()["active"]["model_id"]

    def readiness(self) -> dict:
        body = self.client.get("/api/health").json()["runtime"]
        return {k: body[k] for k in ("llm_ready", "engine_failed", "llm_model_name", "last_error")}

    def die(self) -> None:
        """The engine's process ends by itself."""
        process = self.sidecar._process

        async def _kill() -> None:
            process.kill()
            await process.wait()

        self.run(_kill)
        assert self.sidecar.state == SidecarState.CRASHED

    def session(self) -> str:
        """A conversation that has begun, its opening line on the screen."""
        res = self.client.post("/api/sessions", json=_SESSION)
        assert res.status_code == 201, res.text
        session_id = res.json()["session_id"]
        assert self.client.post(f"/api/sessions/{session_id}/start").status_code == 200
        return session_id

    def turn(self, session_id: str):
        return self.client.post(f"/api/sessions/{session_id}/turn", json={"content": "Hello."})


@contextmanager
def _open(config, folder: Path, monkeypatch, vulkan=None):
    port = free_port()
    cpu = write_fake_build(folder / "runtimes")
    monkeypatch.setenv("CONVSIM_LLAMA_CPP_EXECUTABLE", str(cpu.script))
    if vulkan is not None:
        monkeypatch.setenv("CONVSIM_LLAMA_CPP_VULKAN_EXECUTABLE", str(vulkan.script))
    # A free port for this test alone, where the app has its fixed one.
    monkeypatch.setenv("CONVSIM_LLAMA_CPP_BASE_URL", f"http://127.0.0.1:{port}")
    monkeypatch.setitem(LlamaCppSidecar.start.__kwdefaults__, "port", port)
    monkeypatch.setattr(setup_install, "_WARMUP_PORT", port)
    with TestClient(create_app(config), raise_server_exceptions=False) as client:
        yield App(client, cpu, vulkan, port, folder)


@pytest.fixture
def app(tmp_config, tmp_path, monkeypatch, run_python_scripts):  # noqa: F811 — fixture
    with _open(tmp_config, tmp_path, monkeypatch) as opened:
        yield opened


@contextmanager
def _another_program(port: int, status: int):
    """Something else that listens on the engine's port and answers *status* to everything."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 — the base class's name
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_POST = do_GET

        def log_message(self, *args) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _until(predicate, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("timed out waiting")


# ── A conversation starts the engine ──────────────────────────────────────────


def test_a_conversation_that_begins_starts_it(app):
    app.register("first.gguf")
    # Nobody has needed it yet: that is no fault, and the brief may start.
    assert app.sidecar.state == SidecarState.STOPPED
    assert app.readiness() == {
        "llm_ready": True, "engine_failed": False, "llm_model_name": "first.gguf", "last_error": None,
    }
    app.session()
    # While the player reads the opening line, not when they have answered it.
    _until(lambda: app.loaded() == "first.gguf")


def test_a_turn_starts_one_that_died(app):
    app.running()
    session = app.session()
    assert app.turn(session).status_code == 200

    app.die()
    assert app.readiness() == {
        "llm_ready": False, "engine_failed": True, "llm_model_name": "first.gguf", "last_error": _STOPPED,
    }
    assert app.turn(session).status_code == 200
    assert app.loaded() == "first.gguf"
    assert app.readiness()["llm_ready"] is True


def test_a_turn_says_why_it_cannot_and_the_next_one_tries_again(app):
    app.register("first.gguf")
    app.cpu.configure(load="fail")
    session = app.session()
    for _ in range(2):
        res = app.turn(session)
        assert res.status_code == 503
        error = res.json()["error"]
        assert error["code"] == "RUNTIME_UNAVAILABLE"
        assert "could not start" in error["message"] and "short of memory" in error["message"]
        assert "not recorded" in error["message"]
    assert app.readiness() == {
        "llm_ready": False, "engine_failed": True, "llm_model_name": "first.gguf", "last_error": _NOT_STARTED,
    }
    app.cpu.configure(load="ok")
    assert app.turn(session).status_code == 200
    assert app.readiness()["llm_ready"] is True


def test_a_debrief_starts_it(app):
    app.running()
    session = app.session()
    assert app.turn(session).status_code == 200
    assert app.client.post(f"/api/sessions/{session}/end").status_code == 200
    app.die()
    assert app.client.post(f"/api/sessions/{session}/debrief").status_code == 200
    assert app.loaded() == "first.gguf"


def test_a_graphics_card_engine_that_dies_between_turns_hands_over(
    tmp_config, tmp_path, monkeypatch, run_python_scripts  # noqa: F811 — fixture
):
    vulkan = write_fake_build(tmp_path / "runtimes" / "vulkan", list_output=DISCRETE_AND_INTEGRATED)
    with _open(tmp_config, tmp_path, monkeypatch, vulkan) as app:
        app.running()
        assert app.sidecar.variant == "vulkan"
        session = app.session()
        app.die()
        assert app.turn(session).status_code == 200
        # The processor, on the same model, and the card is remembered.
        assert (app.sidecar.variant, app.loaded()) == ("cpu", "first.gguf")
        assert load_gpu_failure(app.client.app.state.db.connection()).rung == RUNG_CRASH


def test_a_start_that_is_going_on_is_waited_for(app):
    path = app.register("first.gguf")
    app.cpu.configure(load_seconds=1.0)
    start = app.client.portal.start_task_soon(ensure_llama_sidecar_running, app.client.app)
    _until(app.sidecar.start_lock.locked)
    # Being started is not a fault either.
    assert engine_is_down(app.client.app) and engine_trouble(app.client.app) is None
    assert app.run(bring_engine_up, app.client.app) is True
    assert start.result(timeout=15) == path
    assert app.cpu.models() == ["first.gguf"]


# ── Somebody else on its port ─────────────────────────────────────────────────


def test_a_server_the_player_runs_is_left_alone(app):
    app.register("first.gguf")
    with _another_program(app.port, 200):
        assert app.run(bring_engine_up, app.client.app) is True
        assert app.cpu.serves() == []
        assert app.readiness()["llm_ready"] is True
        # Also after the app has tried to start its own: that one is not needed.
        assert app.run(ensure_llama_sidecar_running, app.client.app) is None
        assert app.sidecar.state == SidecarState.PORT_CONFLICT
        assert app.readiness() == {
            "llm_ready": True, "engine_failed": False, "llm_model_name": "first.gguf", "last_error": None,
        }


def test_another_program_on_the_port_is_named_as_such(app):
    app.register("first.gguf")
    session = app.session()
    with _another_program(app.port, 404):
        res = app.turn(session)
        assert res.status_code == 503
        assert "another program is using its port" in res.json()["error"]["message"]
        told = app.readiness()
        assert (told["llm_ready"], told["engine_failed"]) == (False, True)
        # Home knows a port conflict by these words, and the port is in them.
        assert f"Port {app.port} on 127.0.0.1 is already in use" in told["last_error"]
    # Gone again: nothing has to be restarted by hand.
    assert app.turn(session).status_code == 200


# ── The button ────────────────────────────────────────────────────────────────


def test_the_app_can_start_it_again(app):
    app.register("first.gguf")
    app.cpu.configure(load="fail")
    # Failed, and says so. (An engine that is not running has no build.)
    res = app.client.post("/api/runtime/engine/start")
    assert (res.status_code, res.json()["running"]) == (200, None)
    assert app.readiness()["engine_failed"] is True

    app.cpu.configure(load="ok")
    res = app.client.post("/api/runtime/engine/start")
    assert (res.status_code, res.json()["running"]) == (200, "cpu")
    assert app.readiness()["llm_ready"] is True

    # Running already: nothing happens to it.
    starts = len(app.cpu.serves())
    assert app.client.post("/api/runtime/engine/start").json()["running"] == "cpu"
    assert len(app.cpu.serves()) == starts


def test_there_is_nothing_to_start_for_another_runtime(app):
    app.register("first.gguf")
    app.client.app.state.runtime = SimpleNamespace(id="ollama", health=None)
    assert app.client.post("/api/runtime/engine/start").status_code == 200
    assert app.cpu.serves() == []


def test_an_engine_that_is_not_installed_asks_for_setup(app, monkeypatch, tmp_path):
    """Setting up a model gets the engine too, so Home offers that and not a start."""
    monkeypatch.delenv("CONVSIM_LLAMA_CPP_EXECUTABLE")
    for name in ("find_executable", "find_vulkan_executable"):
        monkeypatch.setattr(f"convsim_core.runtime.sidecar.{name}", lambda: None)
        monkeypatch.setattr(f"convsim_core.runtime.engine_variant.{name}", lambda: None, raising=False)
    app.register("first.gguf")
    assert app.run(bring_engine_up, app.client.app) is False
    assert engine_trouble(app.client.app).kind == "not_installed"
    assert app.readiness() == {
        "llm_ready": False, "engine_failed": False, "llm_model_name": None, "last_error": None,
    }


def test_another_runtime_is_ready_whatever_the_engine_did(app):
    app.register("first.gguf")
    app.cpu.configure(load="fail")
    assert app.run(bring_engine_up, app.client.app) is False
    assert app.readiness()["engine_failed"] is True

    class _Ollama:
        id, display_name = "ollama", "Ollama"

        async def health(self) -> RuntimeHealth:
            return RuntimeHealth(
                runtime_id="ollama", runtime_name="Ollama", status=RuntimeStatus.UNAVAILABLE, checked_at="",
            )

    app.client.app.state.runtime = _Ollama()
    assert app.readiness()["engine_failed"] is False


# ── The model that was picked ─────────────────────────────────────────────────


def test_picking_another_model_loads_it(app):
    first = app.running()
    second = app.file("second.gguf")
    assert app.use(second).status_code == 200
    assert (app.loaded(), app.selected()) == ("second.gguf", second)
    # The one that is loaded already is not loaded again.
    assert app.use(second).status_code == 200
    assert app.cpu.models() == ["first.gguf", "second.gguf"]
    assert app.use(first).status_code == 200
    assert app.loaded() == "first.gguf"


@pytest.mark.parametrize("registered", [False, True], ids=["picked", "registered as the choice first"])
def test_a_model_that_cannot_be_loaded_leaves_the_one_before(app, registered):
    first = app.running()
    app.cpu.configure(fail_models=["broken.gguf"])
    broken = app.register("broken.gguf") if registered else app.file("broken.gguf")
    res = app.use(broken)
    assert res.status_code == 503
    assert "couldn't start with this model" in res.json()["error"]["message"]
    assert (app.loaded(), app.selected()) == ("first.gguf", first)
    assert app.readiness() == {
        "llm_ready": True, "engine_failed": False, "llm_model_name": "first.gguf", "last_error": None,
    }


# ── Setup, over an engine that is up ──────────────────────────────────────────


@pytest.fixture
def included(tmp_config, tmp_path, monkeypatch, run_python_scripts):  # noqa: F811 — fixture
    """An install that ships its model, on a computer where nothing is set up yet."""
    shipped = tmp_path / "bundled-model" / f"{_INCLUDED_ID}.gguf"
    shipped.parent.mkdir()
    shipped.write_bytes(_INCLUDED)
    tmp_config.bundled_model_dir = str(shipped.parent)
    with _open(tmp_config, tmp_path, monkeypatch) as app:
        conn = app.client.app.state.db.connection()
        conn.execute("UPDATE model_registry SET role = 'other' WHERE role = 'starter'")
        conn.execute(
            "INSERT INTO model_registry (id, name, provider, role, sha256, download_url, "
            "source_type, license_spdx, size_gb) VALUES (?, 'Included Model', 'test', 'starter', "
            "?, 'http://example.test/m.gguf', 'huggingface', 'Apache-2.0', 2.6)",
            (_INCLUDED_ID, hashlib.sha256(_INCLUDED).hexdigest()),
        )
        conn.commit()
        yield app


def _press(app) -> int:
    res = app.client.post("/api/setup/install", json={"registry_id": _INCLUDED_ID})
    assert res.status_code == 200, res.text
    return res.json()["id"]


def _job(app, job_id: int) -> dict:
    return app.client.get(f"/api/setup/install/{job_id}").json()


def _finished(app, job_id: int) -> dict:
    _until(lambda: _job(app, job_id)["status"] not in ("pending", "running"))
    return _job(app, job_id)


def _stage(job: dict, name: str) -> str:
    return next(s["state"] for s in job["stages"] if s["id"] == name)


def _ready_model(app):
    return app.client.get("/api/models").json()["ready_model_id"]


def test_setup_switches_back_to_the_included_model(included):
    app = included
    own = app.running("own.gguf")
    assert _ready_model(app) is None  # a model, and not one the app knows by name

    job = _finished(app, _press(app))
    assert (job["status"], _stage(job, "warmup")) == ("complete", "complete")
    # Not only the choice: the engine that answers has it.
    assert app.loaded() == f"{_INCLUDED_ID}.gguf"
    assert app.selected().endswith(f"{_INCLUDED_ID}.gguf")
    assert _ready_model(app) == _INCLUDED_ID

    # Loaded already, so it is not loaded again.
    starts = len(app.cpu.serves())
    job = _finished(app, _press(app))
    assert (job["status"], _stage(job, "warmup")) == ("complete", "skipped")
    assert len(app.cpu.serves()) == starts

    assert app.use(own).status_code == 200
    assert _ready_model(app) is None


def test_an_included_model_that_does_not_fit_leaves_the_players_own(included):
    app = included
    own = app.running("own.gguf")
    app.cpu.configure(fail_models=[f"{_INCLUDED_ID}.gguf"])
    job = _finished(app, _press(app))
    assert (job["status"], _stage(job, "warmup")) == ("failed", "failed")
    assert (app.loaded(), app.selected()) == ("own.gguf", own)
    assert _ready_model(app) is None
    assert app.readiness()["llm_ready"] is True


def test_the_included_model_is_not_ready_when_it_could_not_be_launched(included):
    """The file is there and nothing can run it: the model page has to offer it again."""
    app = included
    app.cpu.configure(load="fail")
    job = _finished(app, _press(app))
    assert job["status"] == "failed"
    assert _ready_model(app) is None
    assert app.readiness()["llm_ready"] is False

    app.cpu.configure(load="ok")
    assert _finished(app, _press(app))["status"] == "complete"
    assert _ready_model(app) == _INCLUDED_ID
    # The engine dies: it is not the one that answers any more, until it is back.
    app.die()
    assert _ready_model(app) is None
    assert app.client.post("/api/runtime/engine/start").json()["running"] == "cpu"
    assert _ready_model(app) == _INCLUDED_ID


def test_setup_waits_for_a_start_that_is_going_on(included):
    """It used to stop the engine that was still loading, which could be
    remembered as the graphics card failing."""
    app = included
    app.register("own.gguf")
    app.cpu.configure(load_seconds=1.0)
    start = app.client.portal.start_task_soon(ensure_llama_sidecar_running, app.client.app)
    _until(app.sidecar.start_lock.locked)
    job = _finished(app, _press(app))
    assert start.result(timeout=15) is not None  # it did come up, before it was replaced
    assert job["status"] == "complete"
    assert app.cpu.models() == ["own.gguf", f"{_INCLUDED_ID}.gguf"]
    assert app.loaded() == f"{_INCLUDED_ID}.gguf"


def test_asked_for_again_while_the_cancelled_one_winds_down(included, monkeypatch):
    """A checksum cannot be cut short. The second press used to be given the
    cancelled job, which then ended with "Cancelled by user."."""
    app = included
    checking, go_on = threading.Event(), threading.Event()
    real = setup_install.verify_sha256

    def _slow(*args, **kwargs):
        checking.set()
        go_on.wait(15)
        return real(*args, **kwargs)

    monkeypatch.setattr(setup_install, "verify_sha256", _slow)
    try:
        first = _press(app)
        assert checking.wait(15)
        assert app.client.delete(f"/api/setup/install/{first}").status_code == 204
        second = _press(app)
        assert second != first
        # Pressed twice, it is the same new one.
        assert _press(app) == second
    finally:
        go_on.set()
    assert _finished(app, second)["status"] == "complete"
    assert _job(app, first)["status"] == "cancelled"
    assert app.loaded() == f"{_INCLUDED_ID}.gguf"


def test_a_full_disk_does_not_hold_back_the_included_model(included, monkeypatch):
    """Nothing is written for it, whichever model is in use now."""
    usage = namedtuple("usage", "total used free")(100 * 1024**3, 99 * 1024**3, 1 * 1024**3)
    monkeypatch.setattr(preflight.shutil, "disk_usage", lambda _path: usage)

    def disk():
        checks = included.client.get("/api/preflight").json()["checks"]
        return next(c for c in checks if c["id"] == "disk-space")

    assert disk()["status"] == "pass"
    included.register("own.gguf")
    check = disk()
    assert check["status"] == "pass"
    assert "came with the app" in check["message"]


# ── Several at once ───────────────────────────────────────────────────────────


def test_turns_that_all_find_it_down_start_one(app):
    app.running()
    sessions = [app.session() for _ in range(3)]
    before = len(app.cpu.serves())
    app.die()
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(app.turn, sessions))
    assert [r.status_code for r in results] == [200, 200, 200]
    assert len(app.cpu.serves()) == before + 1


# ── Whoever was starting it is cancelled ─────────────────────────────────────


def test_a_turn_stopped_while_it_starts_the_engine_leaves_it_startable(app):
    """Stop, pressed while the turn is the one starting the engine (issue
    #540). The engine was left "starting" for good: readiness said ready,
    every later turn failed once that process died, and the button to start
    the engine did nothing."""
    app.running()
    session = app.session()
    assert app.turn(session).status_code == 200
    time.sleep(0.5)  # the read-ahead for the next turn, out of the way
    app.die()
    app.cpu.configure(load_seconds=2.0)

    sent: dict = {}
    sending = threading.Thread(target=lambda: sent.update(res=app.turn(session)))
    sending.start()
    _until(lambda: app.sidecar._state == SidecarState.STARTING and app.sidecar._process is not None)
    process = app.sidecar._process
    stop = app.client.post(f"/api/sessions/{session}/turn/cancel")
    sending.join(15)

    assert stop.status_code == 200 and stop.json()["cancelled"] is True
    assert sent["res"].status_code == 409
    assert sent["res"].json()["error"]["code"] == "TURN_STOPPED"
    # The start was given up with the turn, and the process it had begun is gone.
    assert app.sidecar.state == SidecarState.STOPPED
    assert not app.sidecar.start_lock.locked()
    _until(lambda: process.returncode is not None)
    # The next message starts the engine and is answered.
    assert app.turn(session).status_code == 200
    assert app.loaded() == "first.gguf"
    assert app.readiness()["llm_ready"] is True


def test_a_session_ended_while_its_read_ahead_starts_the_engine_leaves_it_startable(app):
    """The same fault by the older road: End session cancels the read-ahead,
    and the read-ahead may be what is starting the engine."""
    app.register("first.gguf")
    app.cpu.configure(load_seconds=2.0)
    session = app.session()
    _until(lambda: app.sidecar._state == SidecarState.STARTING and app.sidecar._process is not None)

    assert app.client.post(f"/api/sessions/{session}/end").status_code == 200
    _until(lambda: app.sidecar.state == SidecarState.STOPPED)
    assert not app.sidecar.start_lock.locked()

    assert app.run(bring_engine_up, app.client.app) is True
    assert app.loaded() == "first.gguf"


@pytest.mark.asyncio
async def test_without_a_managed_engine_there_is_nothing_to_bring_up():
    bare = SimpleNamespace(state=SimpleNamespace())
    assert await bring_engine_up(bare) is True
    assert engine_is_down(bare) is False and engine_trouble(bare) is None
