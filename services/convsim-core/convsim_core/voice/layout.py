# SPDX-License-Identifier: Apache-2.0
"""Where voice files live on disk, and whether an asset is installed.

Everything sits under one *voice root* (``ServiceConfig.voice_dir``)::

    <voice root>/
      engine/   bin/sherpa-onnx-offline[.exe] ...   the speech engine
      stt/      base-encoder.int8.onnx ...          Whisper
      tts/      model.onnx voices.bin ...           Kokoro
      tmp/                                          audio in flight
      .staging/                                     downloads in progress

The folder names are fixed ASCII on purpose. The engine is always started
with the voice root as its working directory and handed paths relative to it,
so a Windows user name with an accent in it (which is part of the root's
absolute path) never reaches the engine's command line.

A store build can ship the whole install beside the app
(``catalog.bundled_voice_root()``, the same ``engine/ stt/ tts/`` layout with
markers). An asset found there, complete and of the catalog's version, is used
in place and counts as installed: it is never written to, and a player's own
install still goes to the voice root. Its models are handed to the engine by
absolute path, so a shipped copy whose path is not plain ASCII is not used and
the player's own install applies instead.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from convsim_core.voice import catalog
from convsim_core.voice.catalog import INSTALL_MARKER, VoiceAsset, VoiceComponent


class VoiceLayout:
    """Paths under one voice root."""

    def __init__(self, voice_root: str | Path) -> None:
        self.root = Path(voice_root)

    def asset_dir(self, asset: VoiceAsset) -> Path:
        """Where *asset* is used from: the shipped copy when it is good, else the player's."""
        if asset.id == "engine":
            return self.engine_dir
        return self.bundled_asset_dir(asset) or self.user_asset_dir(asset)

    def user_asset_dir(self, asset: VoiceAsset) -> Path:
        """Where the player's own install of *asset* goes: always under the voice root."""
        return self.root / asset.install_dir

    def bundled_asset_dir(self, asset: Optional[VoiceAsset]) -> Optional[Path]:
        """The shipped copy of *asset*, when it is complete and the catalog's version."""
        root = catalog.bundled_voice_root()
        if root is None or asset is None:
            return None
        directory = root / asset.install_dir
        # Models reach the engine's command line by absolute path (model_arg).
        if asset.id != "engine" and not str(directory).isascii():
            return None
        return directory if self._complete_in(asset, directory) else None

    def model_arg(self, asset: VoiceAsset) -> str:
        """How the engine is told where a model's folder is, from its working directory."""
        bundled = self.bundled_asset_dir(asset)
        return bundled.as_posix() if bundled is not None else asset.install_dir

    @property
    def engine_dir(self) -> Path:
        """The engine the app shipped with, or else the downloaded one."""
        bundled = catalog.bundled_engine_dir()
        if bundled is not None:
            return bundled
        engine = catalog.engine_asset()
        shipped = self.bundled_asset_dir(engine)
        if shipped is not None:
            return shipped
        return self.root / (engine.install_dir if engine is not None else "engine")

    @property
    def staging_root(self) -> Path:
        return self.root / ".staging"

    def staging_dir(self, asset: VoiceAsset) -> Path:
        return self.staging_root / asset.id

    @property
    def tmp_dir(self) -> Path:
        return self.root / "tmp"

    # ── Install state ─────────────────────────────────────────────────────────

    def installed_version(self, asset: VoiceAsset) -> Optional[str]:
        """The version recorded by the asset's marker, or None without one."""
        return self._version_in(self.asset_dir(asset))

    @staticmethod
    def _version_in(directory: Path) -> Optional[str]:
        marker = directory / INSTALL_MARKER
        try:
            data = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        version = data.get("version") if isinstance(data, dict) else None
        return version if isinstance(version, str) else None

    def is_installed(self, asset: Optional[VoiceAsset]) -> bool:
        """True when the catalog's version of *asset* is fully on disk."""
        if asset is None:
            return False
        return self._complete_in(asset, self.asset_dir(asset))

    def _complete_in(self, asset: VoiceAsset, directory: Path) -> bool:
        if self._version_in(directory) != asset.version:
            return False
        return all((directory / rel).is_file() for rel in asset.required_files)

    def is_bundled(self, asset: Optional[VoiceAsset]) -> bool:
        """True when *asset* is used from the copy shipped with the app."""
        if asset is not None and asset.id == "engine":
            return catalog.bundled_engine_dir() is not None or self.bundled_asset_dir(asset) is not None
        return self.bundled_asset_dir(asset) is not None

    def write_marker(self, asset: VoiceAsset, directory: Path) -> None:
        payload = {
            "asset_id": asset.id,
            "version": asset.version,
            "installed_at": datetime.now(timezone.utc).isoformat(),
        }
        (directory / INSTALL_MARKER).write_text(json.dumps(payload), encoding="utf-8")

    # ── Components ────────────────────────────────────────────────────────────

    def engine_installed(self) -> bool:
        return self.is_installed(catalog.engine_asset())

    def component_assets(self, component: VoiceComponent) -> list[VoiceAsset]:
        """Every asset a component needs, engine first. Empty when unsupported."""
        engine = catalog.engine_asset()
        if engine is None:
            return []
        return [engine] + [catalog.MODEL_ASSETS[a] for a in component.asset_ids]

    def component_installed(self, component: VoiceComponent) -> bool:
        assets = self.component_assets(component)
        return bool(assets) and all(self.is_installed(a) for a in assets)

    def stt_installed(self) -> bool:
        return self.component_installed(catalog.STT_COMPONENT)

    def tts_installed(self) -> bool:
        return self.component_installed(catalog.TTS_COMPONENT)

    def installed_bytes(self) -> int:
        """Bytes on disk under the voice folder, staged downloads included."""
        total = 0
        if not self.root.is_dir():
            return 0
        for path in self.root.rglob("*"):
            try:
                if path.is_file():
                    total += path.stat().st_size
            except OSError:
                pass
        return total

    def engine_program(self, program: str) -> Path:
        """Absolute path of an engine program in the installed engine."""
        return self.engine_dir / "bin" / catalog.engine_program_filename(program)
