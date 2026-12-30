# SPDX-License-Identifier: Apache-2.0
"""The recommended model shipped inside a store install (bundled_model_service)."""
from __future__ import annotations

import asyncio
import hashlib
import types
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from convsim_core.app import create_app
from convsim_core.routers import setup_install
from convsim_core.runtime.active import find_ready_model_path
from convsim_core.runtime.sidecar import SidecarState
from convsim_core.services.bundled_model_service import (
    bundled_model_path,
    reconcile_bundled_records,
    register_bundled_model,
)
from convsim_core.services.model_manager_service import get_active_config, set_active_config
from convsim_core.services.setup_install_service import create_job, get_job
from convsim_core.storage.database import Database
from tests.test_edition import _STARTER_MODEL_ID, _config

_MODEL_ID = "cm"
_CONTENT = b"GGUF pretend model"
_SHA = hashlib.sha256(_CONTENT).hexdigest()


@pytest.fixture()
def db(tmp_path):
    database = Database.open(str(tmp_path / "db"))
    conn = database.connection()
    conn.execute(
        "INSERT INTO model_registry (id, name, provider, role, sha256, download_url, "
        "source_type, license_spdx, size_gb) "
        "VALUES (?, 'Bundled Model', 'test', 'starter', ?, "
        "'http://example.test/m.gguf', 'huggingface', 'Apache-2.0', 0.0)",
        (_MODEL_ID, _SHA),
    )
    conn.commit()
    yield database
    database.close()


def _demo(tmp_path: Path, folder: Path, edition: str = "demo") -> types.SimpleNamespace:
    return types.SimpleNamespace(
        edition=edition, demo_model_id=None, bundled_model_dir=str(folder),
        models_dir=str(tmp_path / "models"),
    )


def _ship(folder: Path, content: bytes = _CONTENT) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{_MODEL_ID}.gguf"
    path.write_bytes(content)
    return path


async def _run(db, config, download=None):
    conn = db.connection()
    label = setup_install._model_stage_label(config, _MODEL_ID, "Bundled Model")
    job_id = create_job(conn, registry_id=_MODEL_ID, model_label=label)
    sidecar = MagicMock()
    sidecar.state = SidecarState.RUNNING
    execute = AsyncMock(side_effect=download)
    with patch.object(setup_install, "find_executable", return_value="/fake/llama-server"), \
         patch.object(setup_install, "seed_official_packs", return_value=0), \
         patch.object(setup_install, "execute_download", new=execute):
        await setup_install._run_pipeline(
            job_id=job_id, registry_id=_MODEL_ID, model_label=label, conn=conn,
            config=config, sidecar=sidecar, model_cancel_events={},
            cancel_event=asyncio.Event(),
        )
    job = get_job(conn, job_id)
    return job, {s["id"]: s for s in job["stages"]}, execute


def _records(db):
    return [dict(r) for r in db.connection().execute("SELECT * FROM installed_models").fetchall()]


@pytest.mark.asyncio
@pytest.mark.parametrize("edition", ["demo", "full"])
async def test_setup_uses_the_shipped_file_in_place_and_downloads_nothing(tmp_path, db, edition):
    path = _ship(tmp_path / "bundled-model")
    config = _demo(tmp_path, path.parent, edition)

    job, stages, execute = await _run(db, config)

    assert job["status"] == "complete"
    execute.assert_not_called()
    assert stages["model"]["label"] == "Bundled Model (included)"
    assert stages["model"]["state"] == "skipped"
    assert stages["verify"]["state"] == "complete"
    (row,) = _records(db)
    assert row["file_path"] == str(path)
    assert (row["source"], row["install_status"], row["verified_sha256"]) == (
        "bundled", "ready", _SHA,
    )
    assert path.read_bytes() == _CONTENT
    assert not (tmp_path / "models").exists()
    assert get_active_config(db.connection())["model_id"] == str(path)
    assert find_ready_model_path(db.connection(), config) == str(path)

    # Running setup again changes nothing and adds no second record.
    await _run(db, config)
    assert len(_records(db)) == 1


@pytest.mark.asyncio
async def test_a_shipped_file_that_fails_its_checksum_falls_back_to_the_download(tmp_path, db):
    path = _ship(tmp_path / "bundled-model", b"not the model")

    async def _dl(conn, install_id, url, sha, models_dir, filename, *, cancel_event=None):
        conn.execute(
            "UPDATE installed_models SET install_status='ready', file_path=?, size_bytes=1 "
            "WHERE id=?",
            (str(models_dir / filename), install_id),
        )
        conn.commit()

    job, stages, execute = await _run(db, _demo(tmp_path, path.parent), _dl)

    assert job["status"] == "complete"
    execute.assert_called_once()
    assert stages["model"]["label"] == "Downloading Bundled Model"
    (row,) = _records(db)
    assert row["source"] == "registry"
    assert path.read_bytes() == b"not the model", "the store's file is never touched"


@pytest.mark.asyncio
async def test_a_downloaded_model_is_kept_when_a_shipped_one_appears(tmp_path, db):
    downloaded = tmp_path / "models" / f"{_MODEL_ID}.gguf"
    downloaded.parent.mkdir()
    downloaded.write_bytes(_CONTENT)
    db.connection().execute(
        "INSERT INTO installed_models (registry_id, filename, file_path, install_status) "
        "VALUES (?, ?, ?, 'ready')",
        (_MODEL_ID, downloaded.name, str(downloaded)),
    )
    path = _ship(tmp_path / "bundled-model")

    await _run(db, _demo(tmp_path, path.parent))

    (row,) = _records(db)
    assert row["file_path"] == str(downloaded)


def test_every_edition_uses_the_shipped_file_and_only_for_its_model(tmp_path):
    path = _ship(tmp_path / "bundled-model")
    for edition in ("demo", "full"):
        assert bundled_model_path(_demo(tmp_path, path.parent, edition), _MODEL_ID) == path
        assert bundled_model_path(_demo(tmp_path, path.parent, edition), "another-model") is None
    assert bundled_model_path(_demo(tmp_path, tmp_path / "no-such-folder"), _MODEL_ID) is None


@pytest.mark.asyncio
async def test_choosing_another_tier_in_the_full_app_still_downloads_it(tmp_path, db):
    db.connection().execute(
        "INSERT INTO model_registry (id, name, provider, role, sha256, download_url, "
        "source_type, license_spdx, size_gb) VALUES ('bigger', 'Bigger', 'test', 'standard', "
        "?, 'http://example.test/b.gguf', 'huggingface', 'Apache-2.0', 0.0)",
        ("c" * 64,),
    )
    path = _ship(tmp_path / "bundled-model")
    assert bundled_model_path(_demo(tmp_path, path.parent, "full"), "bigger") is None


# ── The record follows the file ───────────────────────────────────────────────


def _registered(db, path: Path) -> None:
    register_bundled_model(db.connection(), _MODEL_ID, path, _SHA)
    set_active_config(db.connection(), "llama_cpp", str(path))


def test_the_full_app_keeps_using_the_file_while_the_demo_is_installed(tmp_path, db):
    path = _ship(tmp_path / "bundled-model")
    _registered(db, path)
    reconcile_bundled_records(db.connection(), _demo(tmp_path, path.parent, "full"))
    assert len(_records(db)) == 1
    assert get_active_config(db.connection())["model_id"] == str(path)


@pytest.mark.parametrize("edition", ["full", "demo"])
def test_uninstalling_the_demo_clears_its_record_and_selection(tmp_path, db, edition):
    path = _ship(tmp_path / "bundled-model")
    _registered(db, path)
    path.unlink()
    reconcile_bundled_records(db.connection(), _demo(tmp_path, path.parent, edition))
    assert _records(db) == []
    assert get_active_config(db.connection())["model_id"] is None


def test_another_selection_and_a_downloaded_copy_survive_the_uninstall(tmp_path, db):
    path = _ship(tmp_path / "bundled-model")
    _registered(db, path)
    other = tmp_path / "other.gguf"
    other.write_bytes(b"x")
    db.connection().execute(
        "INSERT INTO installed_models (registry_id, filename, file_path, install_status) "
        "VALUES (?, 'other.gguf', ?, 'ready')",
        (_MODEL_ID, str(other)),
    )
    set_active_config(db.connection(), "llama_cpp", str(other))
    path.unlink()
    reconcile_bundled_records(db.connection(), _demo(tmp_path, path.parent, "full"))
    (row,) = _records(db)
    assert row["file_path"] == str(other)
    assert get_active_config(db.connection())["model_id"] == str(other)


def test_moving_the_install_moves_the_record_and_selection(tmp_path, db):
    old = _ship(tmp_path / "library-a" / "bundled-model")
    _registered(db, old)
    old.unlink()
    new = _ship(tmp_path / "library-b" / "bundled-model")
    reconcile_bundled_records(db.connection(), _demo(tmp_path, new.parent))
    (row,) = _records(db)
    assert row["file_path"] == str(new)
    assert get_active_config(db.connection())["model_id"] == str(new)


def test_the_full_app_switches_to_its_own_copy_when_the_demo_is_uninstalled(tmp_path, db):
    demo_copy = _ship(tmp_path / "demo" / "bundled-model")
    _registered(db, demo_copy)
    own_copy = _ship(tmp_path / "full" / "bundled-model")
    demo_copy.unlink()
    reconcile_bundled_records(db.connection(), _demo(tmp_path, own_copy.parent, "full"))
    (row,) = _records(db)
    assert row["file_path"] == str(own_copy)
    assert get_active_config(db.connection())["model_id"] == str(own_copy)


def test_a_new_registry_checksum_asks_for_verification_again(tmp_path, db):
    path = _ship(tmp_path / "bundled-model")
    _registered(db, path)
    db.connection().execute("UPDATE model_registry SET sha256 = ?", ("b" * 64,))
    reconcile_bundled_records(db.connection(), _demo(tmp_path, path.parent))
    assert _records(db) == []
    assert path.is_file()


# ── What the app reports ──────────────────────────────────────────────────────


@pytest.mark.parametrize("edition,shipped", [
    ("demo", True), ("demo", False), ("full", True), ("full", False),
])
def test_health_says_whether_the_model_came_with_the_install(
    tmp_path, monkeypatch, edition, shipped
):
    monkeypatch.setenv("CONVSIM_WHISPER_CPP_BINARY_PATH", str(tmp_path / "no-whisper-cli"))
    folder = tmp_path / "bundled-model"
    folder.mkdir()
    if shipped:
        (folder / f"{_STARTER_MODEL_ID}.gguf").write_bytes(b"x")
    config = _config(tmp_path, edition=edition, bundled_model_dir=str(folder))
    with TestClient(create_app(config)) as client:
        health = client.get("/api/health").json()
        assert health["bundled_model_id"] == (_STARTER_MODEL_ID if shipped else None)
        if edition == "demo":
            assert health["demo"]["model_bundled"] is shipped
        if shipped:
            checks = {c["id"]: c for c in client.get("/api/preflight").json()["checks"]}
            assert checks["disk-space"]["status"] == "pass"
