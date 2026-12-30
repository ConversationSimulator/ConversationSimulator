# SPDX-License-Identifier: Apache-2.0
"""Live runtime activation: keep ``app.state.runtime`` in sync with selection.

Historically ``app.state.runtime`` was built once at startup from
``config.runtime_id`` (default ``"fake"``) and never touched again, while
``POST /api/models/use`` and the one-click install pipeline only persisted the
selection to the DB via ``set_active_config`` — which nothing read back. The
result: sessions ran on the startup runtime (the fake one, in packaged builds)
forever, no matter what the user installed or selected.

This module is the single place that swaps the live runtime object, and the
startup path resolves the persisted selection so a restart keeps the user's
choice.
"""
from __future__ import annotations

import asyncio
import logging
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal, Optional

import httpx

from convsim_core.edition import demo_model_paths, is_demo, resolve_demo_model_id
from convsim_core.runtime.registry import build_runtime, list_runtime_ids

logger = logging.getLogger(__name__)

#: Runtimes that answer from authored/canned content with no model behind them.
#: A session must never land on one of these implicitly — only an explicit
#: request pin may select them (issues #473, #476).
MODEL_FREE_RUNTIME_IDS = ("scripted", "fake")


def unpinned_session_runtime_is_model_free(app: Any, conn: sqlite3.Connection) -> bool:
    """True when a session created without an explicit runtime pin would answer
    from a model-free runtime — the no-model-installed state.

    Resolution order matches what the session routers enforce at create time:
    the persisted active selection wins (tests may activate a selection without
    swapping the live runtime), else the live ``app.state.runtime`` — whose
    config default is ``fake`` on a profile that never installed a model.

    A persisted id the current build does not register cannot vouch for a
    session: startup ignores it the same way (``resolve_startup_runtime_id``)
    and boots the config default, so it falls through to the live runtime here
    too instead of silently approving a conversation the fake runtime would
    serve.
    """
    from convsim_core.services.model_manager_service import get_active_config

    effective = get_active_config(conn).get("runtime_id")
    if effective not in list_runtime_ids():
        effective = getattr(getattr(app.state, "runtime", None), "id", None)
    return effective in MODEL_FREE_RUNTIME_IDS


async def _close_runtime(runtime: Any) -> None:
    """Release a replaced runtime's resources (persistent HTTP clients)."""
    client = getattr(runtime, "_client", None)
    if isinstance(client, httpx.AsyncClient):
        try:
            await client.aclose()
        except Exception:  # pragma: no cover - best-effort cleanup
            pass


async def activate_runtime(app: Any, runtime_id: str) -> None:
    """Swap ``app.state.runtime`` to *runtime_id*, releasing the old runtime.

    No-op when the requested runtime is already active. Raises ``KeyError``
    for unknown runtime ids (same contract as ``build_runtime``).
    """
    old = getattr(app.state, "runtime", None)
    if old is not None and getattr(old, "id", None) == runtime_id:
        return
    new = build_runtime(runtime_id)
    app.state.runtime = new
    logger.info(
        "Active runtime switched: %s -> %s",
        getattr(old, "id", None),
        runtime_id,
    )
    if old is not None:
        await _close_runtime(old)


def resolve_startup_runtime_id(
    conn: sqlite3.Connection, config_runtime_id: str, config: Any = None
) -> str:
    """Return the runtime id the app should boot with.

    The persisted active selection (written by /api/models/use and the setup
    pipeline) wins over the static config default, so restarting the app keeps
    the user's model choice. Unknown/corrupt persisted ids fall back to the
    config default rather than failing startup.

    The demo edition (*config* says so) plays only its own model, on the
    managed llama.cpp engine; ``/api/models/use`` refuses any other runtime
    there. A saved selection is the full app's on the shared data root
    (D-06), so whatever runtime it names, Ollama included, the demo boots
    ``llama_cpp``, whose autostart loads the demo model's own install. With
    nothing saved, a model-free config default (``fake``) still applies, so a
    fresh profile keeps the no-model backstop (issue #473); any other default
    boots ``llama_cpp`` too.
    """
    try:
        from convsim_core.services.model_manager_service import get_active_config

        persisted = (get_active_config(conn) or {}).get("runtime_id")
    except Exception:  # pragma: no cover - a fresh DB has no config yet
        persisted = None
    if is_demo(config):
        if persisted or config_runtime_id not in MODEL_FREE_RUNTIME_IDS:
            return "llama_cpp"
        return config_runtime_id
    if persisted and persisted in list_runtime_ids():
        return str(persisted)
    return config_runtime_id


def find_ready_model_path(conn: sqlite3.Connection, config: Any = None) -> Optional[str]:
    """Return the newest installed-and-ready GGUF path, or the active model id
    when it points at an existing file. None when no usable model exists.

    In the demo edition (*config* says so) only the demo model's own files
    count. The demo shares the full app's data root (D-06), so the saved
    selection and the newest install can be another model, such as the
    earlier starter a pre-v0.4 profile still has selected. Those are skipped,
    so with no demo model installed this returns None, as on a fresh profile.
    Without *config* the full edition's rule applies.
    """
    demo_id: Optional[str] = None
    demo_paths: set[str] = set()
    if is_demo(config):
        demo_id = resolve_demo_model_id(conn, config)
        if demo_id is None:
            return None
        demo_paths = demo_model_paths(conn, config)
    try:
        from convsim_core.services.model_manager_service import get_active_config

        active = (get_active_config(conn) or {}).get("model_id")
    except Exception:
        active = None
    candidates: list[str] = []
    if active and (demo_id is None or str(active) in demo_paths):
        candidates.append(str(active))
    query = (
        "SELECT file_path FROM installed_models "
        "WHERE install_status IN ('ready', 'complete') AND file_path != ''"
    )
    params: tuple[str, ...] = ()
    if demo_id is not None:
        query += " AND registry_id = ?"
        params = (demo_id,)
    try:
        row = conn.execute(query + " ORDER BY id DESC LIMIT 1", params).fetchone()
        if row and row["file_path"]:
            candidates.append(str(row["file_path"]))
    except sqlite3.Error:  # pragma: no cover - table missing pre-migration
        pass
    for cand in candidates:
        p = Path(cand).expanduser()
        if p.is_file() and p.suffix.lower() == ".gguf":
            return str(p)
    return None


async def ensure_llama_sidecar_running(
    app: Any,
    *,
    model_path: Optional[str] = None,
    startup_timeout: float = 120.0,
    port: Optional[int] = None,
) -> Optional[str]:
    """Start the managed llama-server if it is not already reachable.

    Best-effort: returns the model path used on success, None when starting was
    not possible (no sidecar, no executable, no model, or start failure). Never
    raises — callers decide how to surface unavailability.

    In the demo edition a *model_path* that is not one of the demo model's own
    install paths is ignored, as ``find_ready_model_path`` ignores the full
    app's other models: the benchmark passes the saved selection, which on a
    shared data root can name a model the demo does not play.

    Which build starts — the graphics card's or the processor's — and the
    fallback from one to the other are decided by
    ``engine_variant.start_engine`` (issue #531).
    """
    from convsim_core.runtime.engine_variant import (
        _stop_and_release,
        find_engine_builds,
        selection_state,
        start_engine,
    )
    from convsim_core.runtime.launch import resolve_launch_config
    from convsim_core.runtime.sidecar import SidecarState

    sidecar = getattr(app.state, "sidecar", None)
    if sidecar is None:
        return None
    if sidecar.state in (SidecarState.RUNNING, SidecarState.STARTING):
        return None

    conn = app.state.db.connection()
    config = getattr(app.state, "service_config", None)
    path = None
    if model_path and (not is_demo(config) or model_path in demo_model_paths(conn, config)):
        p = Path(model_path).expanduser()
        if p.is_file() and p.suffix.lower() == ".gguf":
            path = str(p)
    if path is None:
        path = find_ready_model_path(conn, config)
    if path is None:
        logger.info("llama-server autostart skipped: no ready model file found")
        return None

    builds = find_engine_builds()
    if builds.default is None and builds.vulkan is None:
        logger.info("llama-server autostart skipped: no engine executable found")
        selection_state(app).start_error = ENGINE_NOT_INSTALLED
        return None

    # Same launch configuration as the other start sites (issue #523): the
    # registry's context size for this model, one slot, small batches.
    launch = resolve_launch_config(path, conn)

    lock = getattr(sidecar, "start_lock", None) or asyncio.Lock()
    async with lock:
        # Another caller may have started it while this one waited for the lock.
        if sidecar.state in (SidecarState.RUNNING, SidecarState.STARTING):
            return None
        try:
            if sidecar.state == SidecarState.CRASHED:
                # Its process is gone, but Windows can hold its port a moment
                # longer, which would read as another program using it.
                await _stop_and_release(sidecar)
            variant = await start_engine(
                app,
                sidecar,
                model_path=path,
                launch=launch,
                conn=conn,
                startup_timeout=startup_timeout,
                gpu_layers=player_gpu_layers(conn),
                port=port,
                builds=builds,
            )
            logger.info("llama-server autostarted with model %s on the %s build", path, variant)
            return path
        except Exception as exc:
            logger.warning("llama-server autostart failed: %s", exc)
            return None


def engine_is_starting(app: Any) -> bool:
    """Whether the managed engine is being started right now, its model still loading."""
    lock = getattr(getattr(app.state, "sidecar", None), "start_lock", None)
    return lock is not None and bool(lock.locked())


def engine_is_down(app: Any) -> bool:
    """Whether the managed engine is not there to take a request: starting, stopped or dead."""
    from convsim_core.runtime.sidecar import SidecarState

    sidecar = getattr(app.state, "sidecar", None)
    if sidecar is None:
        return False
    return engine_is_starting(app) or sidecar.state != SidecarState.RUNNING


#: What a start that found no engine to start leaves behind.
ENGINE_NOT_INSTALLED = "engine-not-installed"


@dataclass(frozen=True)
class EngineTrouble:
    """Why the managed engine is not there to answer, after it was needed."""

    kind: Literal["not_installed", "port_in_use", "did_not_start", "stopped"]
    detail: str


def engine_trouble(app: Any) -> Optional[EngineTrouble]:
    """What went wrong with the managed engine the last time, if anything did.

    None for an engine that runs, that is being started, or that nobody has
    needed yet: a conversation starts that one (:func:`bring_engine_up`). It
    looks at the managed process alone, so a server the player runs themselves
    may be answering all the same; the caller asks the runtime about that.
    """
    from convsim_core.runtime.engine_variant import selection_state
    from convsim_core.runtime.sidecar import SidecarState

    sidecar = getattr(app.state, "sidecar", None)
    if sidecar is None or engine_is_starting(app):
        return None
    state = sidecar.state
    if state in (SidecarState.RUNNING, SidecarState.STARTING):
        return None
    start_error = selection_state(app).start_error
    if state == SidecarState.PORT_CONFLICT:
        return EngineTrouble("port_in_use", str(sidecar.get_status().get("error") or start_error or ""))
    if start_error == ENGINE_NOT_INSTALLED:
        return EngineTrouble("not_installed", start_error)
    if start_error:
        return EngineTrouble("did_not_start", start_error)
    if state == SidecarState.CRASHED:
        return EngineTrouble("stopped", str(sidecar.get_status().get("error") or ""))
    return None


async def bring_engine_up(app: Any, runtime: Any = None) -> bool:
    """Have the llama.cpp engine answering, for a conversation that needs it now.

    The app starts the engine when it opens. An engine that could not start
    then (the computer was short of memory, another program had its port), or
    that has died since, used to stay down: the model's file was there, so the
    brief said "Ready to start", and every turn failed. So whoever needs the
    engine starts it: a conversation as it begins, and each turn before it is
    written. A start that is already going on is waited for.

    *runtime* is the adapter the conversation talks to, the live one by
    default. When something answers it, nothing is started: that is a server
    the player runs themselves. Returns whether there is an engine to talk to.
    """
    from convsim_core.runtime.engine_variant import record_crash_and_fall_back
    from convsim_core.runtime.sidecar import SidecarState

    sidecar = getattr(app.state, "sidecar", None)
    if sidecar is None:
        return True
    await wait_for_engine_start(app)
    if sidecar.state == SidecarState.RUNNING:
        return True
    if await runtime_answers(runtime if runtime is not None else getattr(app.state, "runtime", None)):
        return True
    # A graphics-card engine that died between two turns is remembered like
    # one that died during a turn (issue #531), and the processor takes over.
    if sidecar.state == SidecarState.CRASHED and await record_crash_and_fall_back(app):
        return True
    await ensure_llama_sidecar_running(app)
    await wait_for_engine_start(app)
    return sidecar.state == SidecarState.RUNNING


async def runtime_answers(runtime: Any) -> bool:
    """Whether *runtime* says it can take a turn now.

    Only one that is well: another program on the engine's port, which answers
    its health check with an error, is not an engine.
    """
    from convsim_core.runtime.types import RuntimeStatus

    if runtime is None:
        return False
    try:
        health = await runtime.health()
    except Exception:  # noqa: BLE001 - an adapter that cannot even say so does not answer
        return False
    return health.status == RuntimeStatus.READY


def _same_file(a: str, b: str) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return Path(a) == Path(b)


def engine_has_model(sidecar: Any, model_path: str) -> bool:
    """Whether the managed engine is running with *model_path* loaded."""
    from convsim_core.runtime.sidecar import SidecarState

    if sidecar.state != SidecarState.RUNNING:
        return False
    loaded = sidecar.model_path
    return not isinstance(loaded, str) or _same_file(loaded, model_path)


async def load_model(
    app: Any,
    sidecar: Any,
    model_path: str,
    start: Callable[[], Awaitable[Any]],
) -> bool:
    """Have the managed engine run *model_path*, in place of whatever it has.

    *start* starts the stopped engine on that file. It runs under the start
    lock, so an engine that is being started is waited for and not cut off:
    cutting off a graphics-card start would be remembered as the card failing.
    Returns False when the engine turns out to have the file already.

    Raises what *start* raises. The model that was answering before is then
    loaded again, so that one that does not fit leaves the player where they
    were and not without any.
    """
    from convsim_core.runtime.engine_variant import _stop_and_release
    from convsim_core.runtime.sidecar import SidecarState

    before: Optional[str] = None
    try:
        async with sidecar.start_lock:
            if engine_has_model(sidecar, model_path):
                return False
            if sidecar.state == SidecarState.RUNNING:
                before = sidecar.model_path
            if sidecar.state != SidecarState.STOPPED:
                await _stop_and_release(sidecar)
            await start()
            return True
    except Exception:
        if before is not None and app is not None:
            logger.warning("%s could not be loaded; going back to %s", model_path, before)
            await ensure_llama_sidecar_running(app, model_path=before)
        raise


async def switch_llama_model(app: Any, model_path: Optional[str]) -> bool:
    """Load *model_path* if the managed engine is running another model.

    True when conversations will be played on it: it is loaded now, it was
    already, or the engine is not running and loads the saved selection when it
    starts. False when it could not be loaded; the engine then has the model it
    had before.
    """
    from convsim_core.runtime.engine_variant import find_engine_builds, start_engine
    from convsim_core.runtime.launch import resolve_launch_config
    from convsim_core.runtime.sidecar import SidecarState

    sidecar = getattr(app.state, "sidecar", None)
    if sidecar is None or not model_path or not Path(model_path).expanduser().is_file():
        return True
    path = str(Path(model_path).expanduser())
    await wait_for_engine_start(app)
    if sidecar.state != SidecarState.RUNNING or engine_has_model(sidecar, path):
        return True
    conn = app.state.db.connection()

    async def _start() -> None:
        await start_engine(
            app,
            sidecar,
            model_path=path,
            launch=resolve_launch_config(path, conn),
            conn=conn,
            gpu_layers=player_gpu_layers(conn),
            builds=find_engine_builds(),
        )

    try:
        await load_model(app, sidecar, path, _start)
    except Exception as exc:  # noqa: BLE001 - the caller says it in its own words
        logger.warning("could not switch the engine to %s: %s", path, exc)
        return False
    return True


async def wait_for_engine_start(app: Any) -> None:
    """Hold until an engine that is being started is up, or its start has failed.

    Home offers a conversation as soon as the model's file is there, and the
    engine reads that file in the background: a few seconds, or a good many
    from a slow disk. Somebody quick to answer the opening line gets there
    first, and an engine that is still loading refuses the turn. That needs no
    error and no second try, only the wait. Every start site holds the start
    lock until the engine answers or its start is given up, so the lock is
    what is waited for.
    """
    if engine_is_starting(app):
        async with app.state.sidecar.start_lock:
            pass


def player_gpu_layers(conn: sqlite3.Connection) -> Optional[int]:
    """The layer count the player set in Settings, or None to let the engine fit.

    An explicit ``--n-gpu-layers`` turns off the engine's own fit, so it is
    only passed when the player asked for one (issue #531).
    """
    try:
        row = conn.execute(
            "SELECT value FROM user_settings WHERE key = 'runtime_setting.gpu_layers'"
        ).fetchone()
    except sqlite3.Error:
        return None
    if row is None:
        return None
    try:
        return int(row["value"])
    except (TypeError, ValueError):
        return None


async def restart_llama_sidecar(app: Any) -> Optional[str]:
    """Stop the managed engine and start it again, so a new choice takes effect.

    Only an engine that is running (or crashed) is restarted: one that is not
    running picks the choice up when it next starts. Returns the model path the
    engine was restarted with, or None.
    """
    from convsim_core.runtime.sidecar import SidecarState, wait_for_port_release

    sidecar = getattr(app.state, "sidecar", None)
    if sidecar is None or sidecar.state not in (SidecarState.RUNNING, SidecarState.CRASHED):
        return None
    model_path = sidecar.model_path
    host, port = sidecar.host, sidecar.port
    await sidecar.stop()
    await wait_for_port_release(host, port)
    return await ensure_llama_sidecar_running(app, model_path=model_path, port=port)


def schedule_startup_autostart(app: Any) -> None:
    """If the persisted runtime is llama_cpp, start its engine in the background.

    Called from app startup so a restarted app comes back with a working local
    engine instead of surfacing "runtime unavailable" on the first turn. Runs
    as a fire-and-forget task; failures are logged and the health endpoints
    report the true state.
    """
    runtime = getattr(app.state, "runtime", None)
    if getattr(runtime, "id", None) != "llama_cpp":
        return

    async def _run() -> None:
        await ensure_llama_sidecar_running(app)

    task = asyncio.create_task(_run())
    # Keep a strong reference on app.state so the task is not GC'd mid-start.
    tasks = getattr(app.state, "_autostart_tasks", None)
    if tasks is None:
        tasks = set()
        app.state._autostart_tasks = tasks
    tasks.add(task)
    task.add_done_callback(tasks.discard)
