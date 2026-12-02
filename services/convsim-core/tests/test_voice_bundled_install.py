# SPDX-License-Identifier: Apache-2.0
"""The whole voice install shipped with a store build (CONVSIM_BUNDLED_VOICE_DIR).

A store build carries engine/, stt/ and tts/ beside the app, made by
``python -m convsim_core.voice.bundle``. Used in place when complete and of the
catalog's version, never written to, and ignored otherwise.
"""
from __future__ import annotations

import asyncio
import io
import json
import zipfile
from pathlib import Path

import pytest

from convsim_core.voice import bundle, catalog, installer
from convsim_core.voice.layout import VoiceLayout


def _ship_asset(root: Path, asset, *, version=None) -> Path:
    directory = root / asset.install_dir
    for rel in asset.required_files:
        (directory / rel).parent.mkdir(parents=True, exist_ok=True)
        (directory / rel).write_bytes(b"x")
    (directory / catalog.INSTALL_MARKER).write_text(
        json.dumps({"asset_id": asset.id, "version": version or asset.version}), encoding="utf-8"
    )
    return directory


def _ship_voice(root: Path) -> Path:
    for asset in (catalog._engine_asset_for(), catalog.WHISPER_ASSET, catalog.KOKORO_ASSET):
        _ship_asset(root, asset)
    return root


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("APP_SANDBOX_CONTAINER_ID", raising=False)
    monkeypatch.delenv("CONVSIM_BUNDLED_RUNTIME_DIR", raising=False)
    monkeypatch.delenv(catalog.BUNDLED_VOICE_ENV, raising=False)


def test_shipped_voice_is_installed_and_used_in_place(tmp_path, monkeypatch):
    shipped = _ship_voice(tmp_path / "app" / "bundled-voice")
    monkeypatch.setenv(catalog.BUNDLED_VOICE_ENV, str(shipped))
    layout = VoiceLayout(tmp_path / "voice")

    assert layout.stt_installed() and layout.tts_installed()
    assert layout.engine_dir == shipped / "engine"
    assert layout.asset_dir(catalog.KOKORO_ASSET) == shipped / "tts"
    assert layout.model_arg(catalog.WHISPER_ASSET) == (shipped / "stt").as_posix()
    assert layout.is_bundled(catalog.KOKORO_ASSET)
    # Nothing is in the player's own folder, so there is nothing to remove or download.
    assert layout.installed_bytes() == 0
    assert layout.user_asset_dir(catalog.KOKORO_ASSET) == tmp_path / "voice" / "tts"


def test_without_shipped_voice_nothing_changes(tmp_path):
    layout = VoiceLayout(tmp_path / "voice")
    assert not layout.stt_installed()
    assert layout.asset_dir(catalog.WHISPER_ASSET) == tmp_path / "voice" / "stt"
    assert layout.model_arg(catalog.WHISPER_ASSET) == "stt"
    assert not layout.is_bundled(catalog.WHISPER_ASSET)


@pytest.mark.parametrize("damage", ["old version", "missing file"])
def test_a_damaged_or_older_shipped_model_is_not_used(tmp_path, monkeypatch, damage):
    shipped = _ship_voice(tmp_path / "bundled-voice")
    if damage == "old version":
        _ship_asset(shipped, catalog.KOKORO_ASSET, version="v0-old")
    else:
        (shipped / "tts" / "model.onnx").unlink()
    monkeypatch.setenv(catalog.BUNDLED_VOICE_ENV, str(shipped))
    layout = VoiceLayout(tmp_path / "voice")

    assert not layout.tts_installed()
    assert layout.stt_installed()
    assert layout.asset_dir(catalog.KOKORO_ASSET) == tmp_path / "voice" / "tts"
    assert layout.model_arg(catalog.KOKORO_ASSET) == "tts"


def test_shipped_models_on_a_path_the_engine_cannot_take_are_not_used(tmp_path, monkeypatch):
    shipped = _ship_voice(tmp_path / "Bibliothèque" / "bundled-voice")
    monkeypatch.setenv(catalog.BUNDLED_VOICE_ENV, str(shipped))
    layout = VoiceLayout(tmp_path / "voice")
    # The engine program is started by path, which is fine; the models are
    # handed over on its command line, which needs plain ASCII.
    assert layout.engine_installed()
    assert not layout.stt_installed()
    assert layout.model_arg(catalog.WHISPER_ASSET) == "stt"


def test_a_players_install_never_writes_into_the_shipped_copy(tmp_path, monkeypatch):
    shipped = _ship_voice(tmp_path / "bundled-voice")
    _ship_asset(shipped, catalog.WHISPER_ASSET, version="v0-old")  # so it is installable
    monkeypatch.setenv(catalog.BUNDLED_VOICE_ENV, str(shipped))
    layout = VoiceLayout(tmp_path / "voice")
    before = sorted(p.relative_to(shipped) for p in shipped.rglob("*"))

    async def fake_fetch(client, download, path, *, cancel_event=None, on_bytes=None):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"model")

    monkeypatch.setattr(installer, "_fetch", fake_fetch)
    asyncio.run(installer.install_asset(catalog.WHISPER_ASSET, layout, client=None))

    assert sorted(p.relative_to(shipped) for p in shipped.rglob("*")) == before
    assert (tmp_path / "voice" / "stt" / "base-encoder.int8.onnx").is_file()
    assert layout.stt_installed()
    assert layout.asset_dir(catalog.WHISPER_ASSET) == tmp_path / "voice" / "stt"


# ── The bundling tool ─────────────────────────────────────────────────────────


def test_the_tool_builds_the_folder_a_store_build_ships(tmp_path, monkeypatch):
    installed = []

    async def fake_install(asset, layout, *, client, **_):
        installed.append(asset.id)
        _ship_asset(layout.root, asset)
        if asset.id == "kokoro-v1":
            (layout.root / "tts" / "LICENSE").write_text("Apache License 2.0", encoding="utf-8")
        (layout.root / ".nosteamcloudpath").touch()

    espeak = io.BytesIO()
    with zipfile.ZipFile(espeak, "w") as archive:
        archive.writestr("espeak-ng-x/COPYING", "GNU GENERAL PUBLIC LICENSE Version 3")

    async def fake_source(client, source, dest):
        data = espeak.getvalue() if source.name.startswith("espeak") else b"src"
        dest.write_bytes(data)
        return data

    monkeypatch.setattr(bundle, "install_asset", fake_install)
    monkeypatch.setattr(bundle, "_fetch_source", fake_source)
    dest = tmp_path / "bundled-voice"
    asyncio.run(bundle.build("win-x64", dest))

    assert installed == ["engine", "whisper-base", "kokoro-v1"]
    assert (dest / "engine" / "bin" / "sherpa-onnx-offline.exe").is_file()
    assert not (dest / ".nosteamcloudpath").exists()
    assert "GENERAL PUBLIC LICENSE" in (dest / "LICENSES" / "GPL-3.0.txt").read_text(encoding="utf-8")
    notice = (dest / "NOTICE").read_text(encoding="utf-8")
    assert "GPL-3.0-or-later" in notice and "SOURCES/" in notice
    for source in bundle.SOURCES:
        assert (dest / "SOURCES" / source.name).is_file()
        assert source.sha256 in notice
    listed = {line.split("  ", 1)[1] for line in (dest / "SHA256SUMS").read_text().splitlines()}
    assert listed == {p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()} - {"SHA256SUMS"}


def test_the_tool_refuses_a_platform_without_an_engine_and_a_used_folder(tmp_path):
    with pytest.raises(SystemExit):
        asyncio.run(bundle.build("plan9-x64", tmp_path / "a"))
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "file").write_text("x")
    with pytest.raises(SystemExit):
        asyncio.run(bundle.build("linux-x64", tmp_path / "b"))
