# SPDX-License-Identifier: Apache-2.0
import os
import sqlite3
from dataclasses import dataclass
from typing import Any, Optional

from fastapi import APIRouter, Request
from pydantic import BaseModel

from convsim_core import __version__
from convsim_core.edition import DEMO_SCENARIO_IDS, demo_model_paths, edition_info, is_demo
from convsim_core.runtime.active import (
    EngineTrouble,
    engine_trouble,
    find_ready_model_path,
    unpinned_session_runtime_is_model_free,
)
from convsim_core.runtime.types import RuntimeHealth, RuntimeStatus
from convsim_core.services.bundled_model_service import bundled_model_id
from convsim_core.services.model_manager_service import get_active_config, get_most_recent_benchmark
from convsim_core.stt.types import SttHealth
from convsim_core.tts.types import TtsHealth

router = APIRouter()


# ---------------------------------------------------------------------------
# Sidecar diagnostics helpers
# ---------------------------------------------------------------------------


def _user_message_for_sidecar(state: str, error: Optional[str]) -> str:
    """Return an actionable one-sentence message for non-technical users."""
    if state == "running":
        return "Running."
    if state == "starting":
        return "Starting — this may take a minute while the model loads."
    if state == "stopped":
        return "Not started. Select a model in Settings to enable AI responses."
    if state == "crashed":
        hint = f": {error}" if error else "."
        return f"Crashed unexpectedly{hint} Try restarting from Settings."
    if state == "port_conflict":
        return (
            "Cannot start: another application is using the required port. "
            "Close competing applications and try again from Settings."
        )
    return f"Unknown state ({state})."


def _build_sidecar_diagnostics(
    supervisor: Any,
) -> "_SidecarDiagnostics":
    """Build a SidecarDiagnostics object from the ProcessSupervisor."""
    if supervisor is None:
        return _SidecarDiagnostics(all_ready=False, user_message="Supervisor not available.", sidecars=[])

    entries: list[_SidecarEntry] = []
    for item in supervisor.health_summary():
        state = item.get("state", "stopped")
        error = item.get("error")
        entries.append(
            _SidecarEntry(
                sidecar_id=item["sidecar_id"],
                display_name=item["display_name"],
                state=state,
                pid=item.get("pid"),
                error=error,
                user_message=_user_message_for_sidecar(state, error),
            )
        )

    all_ready = all(e.state == "running" for e in entries) if entries else True
    if all_ready:
        user_message = "All sidecars are running." if entries else "No sidecars registered."
    else:
        not_ready = [e for e in entries if e.state != "running"]
        if len(not_ready) == 1:
            user_message = not_ready[0].user_message
        else:
            user_message = f"{len(not_ready)} sidecars are not ready. Check Settings for details."

    return _SidecarDiagnostics(all_ready=all_ready, user_message=user_message, sidecars=entries)


class _SidecarEntry(BaseModel):
    sidecar_id: str
    display_name: str
    state: str
    pid: Optional[int] = None
    error: Optional[str] = None
    user_message: str


class _SidecarDiagnostics(BaseModel):
    """Aggregate health view of all registered sidecar processes.

    ``all_ready`` is True when every sidecar is in the ``running`` state (or
    when no sidecars are registered). ``user_message`` is a single sentence
    suitable for display in the non-technical health panel.
    """

    all_ready: bool
    user_message: str
    sidecars: list[_SidecarEntry]


class _DatabaseStatus(BaseModel):
    status: str
    path: Optional[str] = None
    migrations_applied: Optional[int] = None
    message: Optional[str] = None


class _PrivacyPosture(BaseModel):
    """Current privacy-relevant settings, safe to expose publicly."""

    telemetry_enabled: bool
    save_transcripts: bool
    save_raw_audio: bool
    crash_logging_enabled: bool


class _ActiveModelConfig(BaseModel):
    runtime_id: Optional[str] = None
    model_id: Optional[str] = None


class _BenchmarkSummary(BaseModel):
    model_id: str
    runtime_id: str
    tokens_per_sec: float
    context_length: Optional[int] = None
    warnings: list[str]
    output_tokens: int
    benchmarked_at: str


class _RuntimeReadiness(BaseModel):
    """Matches ``RuntimeReadiness`` in packages/shared/src/types/runtime.ts.

    This is the contract the web UI's Home screen, scenario setup, and voice
    settings read from ``HealthResponse.runtime``. It must stay a superset-
    compatible shape with the shared TypeScript type.
    """

    llm_ready: bool
    llm_model_name: Optional[str] = None
    # The model is there and the engine that runs it is not: it could not start,
    # or it stopped. ``last_error`` says which; what helps is starting it again
    # (POST /api/runtime/engine/start), not setting up a model.
    engine_failed: bool = False
    stt_ready: bool
    tts_ready: bool
    tts_voice_name: Optional[str] = None
    network_required: bool
    last_error: Optional[str] = None


class _DemoInfo(BaseModel):
    """What the demo edition exposes (issue #495). Absent in the full app."""

    # Registry id of the single model the demo installs.
    model_id: Optional[str] = None
    # True when that model shipped in the install, so nothing is downloaded.
    model_bundled: bool = False
    # The five curated conversations, in display order.
    scenario_ids: list[str]
    # The packs those conversations come from.
    pack_ids: list[str]


class HealthResponse(BaseModel):
    status: str
    version: str
    # Product edition: "full" or "demo". The web UI trims its surface on
    # "demo"; the API enforces the same limits server-side regardless.
    edition: str = "full"
    demo: Optional[_DemoInfo] = None
    # The conversations Home opens on, in display order. The same in both
    # editions: in the demo they are all there is.
    featured_scenario_ids: list[str] = []
    # The recommended model's registry id when it came with the install (every
    # store build), so "Set me up" downloads nothing; None otherwise.
    bundled_model_id: Optional[str] = None
    pid: int
    config_path: str
    database: _DatabaseStatus
    # User-facing readiness summary consumed by the web UI (shared contract).
    runtime: _RuntimeReadiness
    # Detailed diagnostic health of the configured chat runtime.
    llm_runtime: RuntimeHealth
    active_model: _ActiveModelConfig
    privacy: _PrivacyPosture
    stt: SttHealth
    tts: TtsHealth
    sidecar_diagnostics: _SidecarDiagnostics
    last_benchmark: Optional[_BenchmarkSummary] = None


def _find_installed_model(
    conn: sqlite3.Connection, model_id: str
) -> Optional[dict[str, Any]]:
    """Look up an installed model by file path or registry id.

    Only rows in a usable terminal state count as installed.
    """
    row = conn.execute(
        """
        SELECT id, registry_id, filename, file_path, install_status, display_name
        FROM installed_models
        WHERE (file_path = ? OR registry_id = ?)
          AND install_status IN ('complete', 'ready')
        ORDER BY id DESC
        LIMIT 1
        """,
        (model_id, model_id),
    ).fetchone()
    return dict(row) if row is not None else None


def _readiness_selection(
    conn: sqlite3.Connection, config: Any, active_cfg: dict[str, Optional[str]]
) -> dict[str, Optional[str]]:
    """The selection the readiness summary judges, for this edition.

    The full edition judges the saved selection. The demo edition counts only
    the demo model's own files, because it shares the full app's data root
    (D-06): a saved selection that names another model, such as the earlier
    starter a pre-v0.4 profile has selected, is replaced by the demo model's
    ready file (the one the engine autostart loads), or by no selection when
    the demo model is not installed, so Home offers the demo's one download.

    A llama.cpp selection that names no model plays the newest install, in
    either edition, so that is the one judged.
    """
    model_id = active_cfg.get("model_id")
    if model_id:
        if not is_demo(config) or model_id in demo_model_paths(conn, config):
            return active_cfg
    elif active_cfg.get("runtime_id") != "llama_cpp":
        return active_cfg
    return {**active_cfg, "model_id": find_ready_model_path(conn, config)}


#: What is said of an engine that did not come up or did not stay up. The
#: engine's own words name a log file by its full path and an exit code; they
#: are in that log and in the support bundle.
_ENGINE_TROUBLE_TEXT = {
    "did_not_start": (
        "The AI engine could not start. It may be short of memory: close other "
        "programs, then start it again."
    ),
    "stopped": "The AI engine stopped. Start it again to go on.",
}


@dataclass(frozen=True)
class _LlmReadiness:
    ready: bool = False
    model_name: Optional[str] = None
    engine_failed: bool = False
    error: Optional[str] = None


def _llm_readiness(
    conn: sqlite3.Connection,
    active_cfg: dict[str, Optional[str]],
    runtime_health: RuntimeHealth,
    *,
    model_free: bool,
    trouble: Optional[EngineTrouble] = None,
) -> _LlmReadiness:
    """Whether a conversation started now would have a model to answer it.

    The LLM counts as installed/ready when the user has an active model
    selection backed by a usable install record (an existing GGUF file, or an
    Ollama tag validated at selection time). For a selected model the live
    sidecar process state is deliberately NOT required: a conversation starts
    the engine (``bring_engine_up``), and "installed but not currently loaded"
    must still read as installed on the Home screen.

    *trouble* is why the managed engine is down after it was asked for: it
    could not start, or it died. Then the model does not read as ready, since
    the conversation offered would most likely fail on its first turn, and
    ``engine_failed`` tells the app to offer the engine's start instead of a
    model. A server that answers in its place (the player's own, on the same
    port) counts as the engine.

    *model_free* says that a conversation started now would answer from a
    model-free runtime: the canned one the app boots on until a model is set
    up. ``create_session`` refuses to start one there (issue #473), so it is
    not a ready model and nothing has gone wrong either: Home offers the setup
    step, and the brief says why Start is greyed out. Reporting it as ready put
    a Start button in front of a player who had backed out of setup, and its
    only answer was "request failed".

    When no local model file is involved — an external server — we fall back
    to the live runtime health, so a llama.cpp runtime selected without a model
    loaded does not falsely read as ready.
    """
    if model_free:
        return _LlmReadiness()
    runtime_id = active_cfg.get("runtime_id")
    model_id = active_cfg.get("model_id")
    answering = runtime_health.status in (RuntimeStatus.READY, RuntimeStatus.DEGRADED)
    if runtime_health.status == RuntimeStatus.READY or runtime_health.runtime_id != "llama_cpp":
        trouble = None
    if trouble is not None and trouble.kind == "not_installed":
        # Setting up a model gets the engine too, so that is what is offered.
        return _LlmReadiness()

    name: Optional[str] = None
    if model_id:
        installed = _find_installed_model(conn, model_id)
        if installed is not None and os.path.isfile(installed["file_path"]):
            name = installed.get("display_name") or installed.get("filename")
        elif os.path.isfile(model_id):
            # A user-supplied GGUF path that exists but has no DB row.
            name = os.path.basename(model_id)
        elif runtime_id == "ollama":
            # Ollama model tags are not files; availability was validated at
            # selection time by /api/models/use.
            name = model_id
        else:
            return _LlmReadiness(
                model_name=os.path.basename(model_id) or model_id,
                error=(
                    f"Selected model file not found: {model_id}. "
                    "Re-select a model in the model manager."
                ),
            )
    if trouble is not None:
        # The port conflict keeps the engine's own words: they name the port,
        # and Home knows it by them.
        return _LlmReadiness(
            model_name=name,
            engine_failed=True,
            error=_ENGINE_TROUBLE_TEXT.get(trouble.kind) or trouble.detail,
        )
    if name is not None:
        return _LlmReadiness(ready=True, model_name=name)
    if answering:
        # No local model file is involved (an external server), or nothing was
        # explicitly selected and the default runtime is usable. With nothing
        # to stat, the live runtime health is the only real signal — a
        # llama.cpp runtime selected without a model loaded is not ready here
        # and correctly reports so.
        return _LlmReadiness(
            ready=True,
            model_name=runtime_health.model_id or runtime_health.runtime_name or runtime_id,
        )
    return _LlmReadiness(error=runtime_health.message)


def _build_readiness(
    conn: sqlite3.Connection,
    active_cfg: dict[str, Optional[str]],
    runtime_health: RuntimeHealth,
    stt_health: SttHealth,
    tts_health: TtsHealth,
    *,
    model_free: bool,
    trouble: Optional[EngineTrouble] = None,
) -> _RuntimeReadiness:
    """Derive the user-facing readiness summary; see ``_llm_readiness`` for the model's part.

    ``last_error`` reports only a *blocking* problem: why the LLM (which gates
    play) is unavailable. Optional voice (STT/TTS) being uninstalled is
    surfaced through ``stt_ready``/``tts_ready`` and must not populate
    ``last_error``, or the Home screen shows an error card for a text-ready app.
    """
    llm = _llm_readiness(conn, active_cfg, runtime_health, model_free=model_free, trouble=trouble)

    # Optional voice: readiness is conveyed via the booleans below. Their
    # "not installed" messages must NOT feed last_error — that field reports
    # only blocking (LLM) problems, so a text-ready app doesn't surface a
    # voice-unavailable message as a blocking error card on Home.
    stt_ready = stt_health.status in (RuntimeStatus.READY, RuntimeStatus.DEGRADED)
    tts_ready = tts_health.status in (RuntimeStatus.READY, RuntimeStatus.DEGRADED)

    return _RuntimeReadiness(
        llm_ready=llm.ready,
        llm_model_name=llm.model_name,
        engine_failed=llm.engine_failed,
        stt_ready=stt_ready,
        tts_ready=tts_ready,
        tts_voice_name=None,
        # All supported runtimes (llama.cpp sidecar, Ollama, fake, scripted)
        # run locally; nothing requires network to play.
        network_required=False,
        last_error=llm.error,
    )


def ready_model_id(
    app: Any, conn: sqlite3.Connection, config: Any, runtime_health: RuntimeHealth
) -> Optional[str]:
    """The registry id of the model a conversation would be played on now, if one is ready.

    None when none is, when it is not a registry model (the player's own file,
    Ollama), or when the engine that runs it is down. The model manager offers
    the recommended model unless this is it.
    """
    if runtime_health.runtime_id != "llama_cpp":
        return None
    selection = _readiness_selection(conn, config, get_active_config(conn))
    path = selection.get("model_id")
    llm = _llm_readiness(
        conn,
        selection,
        runtime_health,
        model_free=unpinned_session_runtime_is_model_free(app, conn),
        trouble=engine_trouble(app),
    )
    if not llm.ready:
        return None
    installed = _find_installed_model(conn, path) if path else None
    return installed["registry_id"] if installed is not None else None


@router.get("/api/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    config = request.app.state.service_config
    db = request.app.state.db
    app_settings = request.app.state.app_settings
    conn = db.connection()
    active_cfg = get_active_config(conn)

    bm_row = get_most_recent_benchmark(conn)
    last_benchmark: _BenchmarkSummary | None = None
    if bm_row is not None:
        last_benchmark = _BenchmarkSummary(
            model_id=bm_row["model_id"],
            runtime_id=bm_row["runtime_id"],
            tokens_per_sec=bm_row["tokens_per_sec"],
            context_length=bm_row.get("context_length"),
            warnings=bm_row.get("warnings", []),
            output_tokens=bm_row.get("output_tokens") or 0,
            benchmarked_at=bm_row["benchmarked_at"],
        )

    supervisor = getattr(request.app.state, "supervisor", None)

    runtime_health = await request.app.state.runtime.health()
    stt_health = await request.app.state.stt_worker.health()
    tts_health = await request.app.state.tts_worker.health()
    edition = edition_info(conn, config)

    return HealthResponse(
        status="ok",
        version=__version__,
        edition=edition["edition"],
        featured_scenario_ids=list(DEMO_SCENARIO_IDS),
        bundled_model_id=bundled_model_id(conn, config),
        demo=_DemoInfo(**edition["demo"]) if edition["demo"] else None,
        pid=os.getpid(),
        config_path=config.config_path,
        database=_DatabaseStatus(
            status="ok",
            path=db.path,
            migrations_applied=db.migrations_applied,
        ),
        runtime=_build_readiness(
            conn,
            _readiness_selection(conn, config, active_cfg),
            runtime_health,
            stt_health,
            tts_health,
            model_free=unpinned_session_runtime_is_model_free(request.app, conn),
            trouble=engine_trouble(request.app),
        ),
        llm_runtime=runtime_health,
        active_model=_ActiveModelConfig(**active_cfg),
        privacy=_PrivacyPosture(
            telemetry_enabled=app_settings.telemetry_enabled,
            save_transcripts=app_settings.save_transcripts,
            save_raw_audio=app_settings.save_raw_audio,
            crash_logging_enabled=app_settings.crash_logging_enabled,
        ),
        stt=stt_health,
        tts=tts_health,
        sidecar_diagnostics=_build_sidecar_diagnostics(supervisor),
        last_benchmark=last_benchmark,
    )
