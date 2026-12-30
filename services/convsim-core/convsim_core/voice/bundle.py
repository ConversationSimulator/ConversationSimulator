# SPDX-License-Identifier: Apache-2.0
"""Make the voice folder a store build ships, so voice needs no download.

    python -m convsim_core.voice.bundle --platform win-x64 DEST

DEST ends up laid out exactly as a player's voice install (``engine/``,
``stt/``, ``tts/``, each with its marker), made by the app's own installer, so
every file is checked against the pins in :mod:`convsim_core.voice.catalog`.
The desktop shell finds it as ``bundled-voice/`` beside the app and hands it to
the engine as ``CONVSIM_BUNDLED_VOICE_DIR`` (see ``voice.layout``).

The speech engine includes eSpeak NG, which is GPL-3.0-or-later, and so does
the pronunciation data. Shipping it in a store build means shipping, with it,
the licence texts and the complete corresponding source of the exact engine
release: ``SOURCES/`` holds the sherpa-onnx release's source and the eSpeak NG
and piper-phonemize sources that release builds from, each pinned by SHA-256
(the latter two by sherpa-onnx's own build files). ``LICENSES/`` and ``NOTICE``
say what is what. ``SHA256SUMS`` lists every file, for the depot audit.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

import httpx

from convsim_core.voice import catalog
from convsim_core.voice.installer import install_asset
from convsim_core.voice.layout import VoiceLayout


@dataclass(frozen=True)
class SourceArchive:
    name: str
    url: str
    sha256: str
    what: str


# The complete corresponding source of the engine build: sherpa-onnx at the
# release tag, and the two GPL-relevant dependencies at the commits its CMake
# files pin (cmake/espeak-ng-for-piper.cmake, cmake/piper-phonemize.cmake at
# tag v1.13.8), with the digests those files give.
SOURCES: tuple[SourceArchive, ...] = (
    SourceArchive(
        name=f"sherpa-onnx-v{catalog.ENGINE_VERSION}.tar.gz",
        url=f"https://github.com/k2-fsa/sherpa-onnx/archive/refs/tags/v{catalog.ENGINE_VERSION}.tar.gz",
        sha256="b0374cc56dbc186d442ae73d5de743bb092470b640c4c50ce7b029044c0c4fa8",
        what=f"sherpa-onnx {catalog.ENGINE_VERSION}, the speech engine (Apache-2.0)",
    ),
    SourceArchive(
        name="espeak-ng-ed530aa113046142eb5115cf2fc9157854d0ffe1.zip",
        url="https://github.com/csukuangfj/espeak-ng/archive/ed530aa113046142eb5115cf2fc9157854d0ffe1.zip",
        sha256="e4e262cbe34f7fe21f91f1ba3397f2728e1f30eafbae7853f2b753a9ed13f0dd",
        what="eSpeak NG as built into the engine, and the source of its pronunciation data (GPL-3.0-or-later)",
    ),
    SourceArchive(
        name="piper-phonemize-f3ff95afc03640bc1399e113e83361192a2fafb4.zip",
        url="https://github.com/csukuangfj/piper-phonemize/archive/f3ff95afc03640bc1399e113e83361192a2fafb4.zip",
        sha256="d9cca4e2bdc7d6dd8dffb96a4668283dbd3f77a9c194a3e530c1e8eba9406a5d",
        what="piper-phonemize as built into the engine (MIT)",
    ),
)

_MIT = """MIT License

{copyright}

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


def _notice(platform_key: str) -> str:
    lines = [
        "Voice for Conversation Simulator, shipped with the app so that speaking needs no download.",
        "",
        "It is the same set of files the app installs on request, checked against the same",
        "pinned SHA-256 digests. Everything here is a separate program and its data; the app",
        "runs the engine as its own process and does not link to it.",
        "",
        f"engine/   sherpa-onnx {catalog.ENGINE_VERSION} ({platform_key}): Apache-2.0 (LICENSES/Apache-2.0.txt).",
        "          It includes ONNX Runtime (MIT, LICENSES/MIT-onnxruntime.txt), piper-phonemize",
        "          (MIT) and eSpeak NG (GPL-3.0-or-later, LICENSES/GPL-3.0.txt). Because of",
        "          eSpeak NG the engine programs are distributed under the GPL-3.0-or-later.",
        "stt/      Whisper base, converted for sherpa-onnx: MIT (LICENSES/MIT-whisper.txt).",
        "tts/      Kokoro-82M v1.0, converted for sherpa-onnx: Apache-2.0 (tts/LICENSE).",
        "tts/espeak-ng-data/  eSpeak NG pronunciation data: GPL-3.0-or-later.",
        "",
        "Corresponding source (GPL-3.0 section 6a), in SOURCES/:",
    ]
    for source in SOURCES:
        lines.append(f"  {source.name}")
        lines.append(f"    {source.what}")
        lines.append(f"    from {source.url}")
        lines.append(f"    SHA-256 {source.sha256}")
    lines += [
        "",
        "The engine was built by the sherpa-onnx project from that source; its release is",
        f"https://github.com/k2-fsa/sherpa-onnx/releases/tag/v{catalog.ENGINE_VERSION}.",
        "",
    ]
    return "\n".join(lines)


async def _fetch_source(client: httpx.AsyncClient, source: SourceArchive, dest: Path) -> bytes:
    response = await client.get(source.url)
    response.raise_for_status()
    data = response.content
    digest = hashlib.sha256(data).hexdigest()
    if digest != source.sha256:
        raise SystemExit(f"SHA-256 mismatch for {source.name}: got {digest}, pinned {source.sha256}")
    dest.write_bytes(data)
    return data


def _gpl_text(espeak_zip: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(espeak_zip)) as archive:
        for name in archive.namelist():
            parts = name.split("/")
            if len(parts) == 2 and parts[1] == "COPYING":
                return archive.read(name).decode("utf-8")
    raise SystemExit("The eSpeak NG source has no COPYING file.")


def write_manifest(dest: Path) -> int:
    """List every file under *dest* with its SHA-256, for the depot audit."""
    rows = []
    for path in sorted(p for p in dest.rglob("*") if p.is_file() and p.name != "SHA256SUMS"):
        digest = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                digest.update(chunk)
        rows.append(f"{digest.hexdigest()}  {path.relative_to(dest).as_posix()}")
    # Always LF: the audit that reads it runs on Linux and macOS as well.
    with open(dest / "SHA256SUMS", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(rows) + "\n")
    return len(rows)


async def build(platform_key: str, dest: Path) -> None:
    engine = catalog._engine_asset_for(platform_key)
    if engine is None:
        raise SystemExit(f"No engine build is pinned for {platform_key}.")
    if dest.exists() and any(dest.iterdir()):
        raise SystemExit(f"{dest} is not empty.")
    dest.mkdir(parents=True, exist_ok=True)
    layout = VoiceLayout(dest)
    timeout = httpx.Timeout(60.0, read=300.0)
    async with httpx.AsyncClient(follow_redirects=True, timeout=timeout) as client:
        for asset in (engine, catalog.WHISPER_ASSET, catalog.KOKORO_ASSET):
            print(f"{asset.label}: {asset.download_bytes:,} bytes", flush=True)
            await install_asset(asset, layout, client=client)
        (dest / ".nosteamcloudpath").unlink(missing_ok=True)
        (dest / "SOURCES").mkdir()
        fetched = {}
        for source in SOURCES:
            print(f"Source: {source.name}", flush=True)
            fetched[source.name] = await _fetch_source(client, source, dest / "SOURCES" / source.name)
    licenses = dest / "LICENSES"
    licenses.mkdir()
    (licenses / "GPL-3.0.txt").write_text(_gpl_text(fetched[SOURCES[1].name]), encoding="utf-8")
    # Kokoro's LICENSE is the Apache License 2.0 text, pinned by digest.
    (licenses / "Apache-2.0.txt").write_bytes((dest / "tts" / "LICENSE").read_bytes())
    (licenses / "MIT-whisper.txt").write_text(_MIT.format(copyright="Copyright (c) 2022 OpenAI"), encoding="utf-8")
    (licenses / "MIT-onnxruntime.txt").write_text(_MIT.format(copyright="Copyright (c) Microsoft Corporation"), encoding="utf-8")
    (dest / "NOTICE").write_text(_notice(platform_key), encoding="utf-8")
    count = write_manifest(dest)
    print(f"Voice for {platform_key} in {dest}: {count} files", flush=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m convsim_core.voice.bundle", description=__doc__.split("\n\n")[0])
    parser.add_argument("--platform", required=True, choices=catalog.engine_platform_keys())
    parser.add_argument("dest", type=Path)
    args = parser.parse_args(argv)
    asyncio.run(build(args.platform, args.dest))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
