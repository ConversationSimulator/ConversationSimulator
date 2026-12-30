#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Hold every shipped pack to "content changed means version raised".

    python scripts/pack-versions.py           # check; exit 1 and say what to do
    python scripts/pack-versions.py --write   # record today's packs

An install keeps its own copy of each official pack, and replaces it only when
the pack the app ships carries a higher ``version`` than the copy has
(``convsim_core/packs/seeder.py``). So a scenario that is changed without its
pack's version being raised reaches new installs and nobody else: every player
who already has the app goes on playing the old file, with no error anywhere.

``packs/pack-versions.lock.json`` records, for each pack under
``packs/official`` and ``packs/sample``, the version and a fingerprint of
every file in it. The check fails when a pack's files no longer match its
fingerprint: raise ``version`` in its ``manifest.yaml``, then run this script
with ``--write``. ``--write`` refuses to record changed files under a version
that has not gone up, so the lock cannot be refreshed around the rule.

``tests/test_pack_versions.py`` in convsim-core runs the same check.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Dict, List, Tuple

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
PACK_ROOTS = ("packs/official", "packs/sample")
LOCK = REPO_ROOT / "packs" / "pack-versions.lock.json"


def pack_dirs() -> List[Path]:
    """Every pack that ships, in a stable order."""
    found = []
    for root in PACK_ROOTS:
        base = REPO_ROOT / root
        if not base.is_dir():
            continue
        found += [d for d in sorted(base.iterdir()) if (d / "manifest.yaml").is_file()]
    return found


def fingerprint(pack_dir: Path) -> str:
    """One hash of every file in the pack: its path and its content.

    A Windows checkout and a Linux one have to agree, so nothing here is left
    to the system. Line endings are folded to LF first; a pack holds text
    files only (YAML and Markdown). And the files are taken in the order of
    their paths as text, with ``/`` between the parts: sorting ``Path``
    objects would put ``README.md`` after ``manifest.yaml`` on Windows, which
    orders names without regard to case, and before it on Linux.
    """
    names = sorted(
        path.relative_to(pack_dir).as_posix() for path in pack_dir.rglob("*") if path.is_file()
    )
    digest = hashlib.sha256()
    for relative in names:
        content = (pack_dir / relative).read_bytes().replace(b"\r\n", b"\n")
        digest.update(relative.encode("utf-8") + b"\0")
        digest.update(hashlib.sha256(content).digest())
    return digest.hexdigest()


def version_key(version: str) -> Tuple[int, ...]:
    """A version as the seeder compares it."""
    try:
        return tuple(int(part) for part in str(version).split("."))
    except ValueError:
        return (0,)


def current() -> Dict[str, Dict[str, str]]:
    """What ships today: pack id → its folder, version and fingerprint."""
    packs: Dict[str, Dict[str, str]] = {}
    for pack_dir in pack_dirs():
        manifest = yaml.safe_load((pack_dir / "manifest.yaml").read_text(encoding="utf-8"))
        packs[str(manifest["pack_id"])] = {
            "path": pack_dir.relative_to(REPO_ROOT).as_posix(),
            "version": str(manifest["version"]),
            "fingerprint": fingerprint(pack_dir),
        }
    return packs


def recorded() -> Dict[str, Dict[str, str]]:
    if not LOCK.is_file():
        return {}
    return json.loads(LOCK.read_text(encoding="utf-8"))["packs"]


def problems() -> List[str]:
    """Why the lock and the packs disagree, one sentence per pack. Empty = fine."""
    now, then = current(), recorded()
    found: List[str] = []
    for pack_id, pack in now.items():
        was = then.get(pack_id)
        if was is None:
            found.append(
                f"{pack_id} ({pack['path']}) is not recorded: run "
                "`python scripts/pack-versions.py --write`."
            )
        elif pack["fingerprint"] == was["fingerprint"]:
            if pack["version"] != was["version"]:
                found.append(
                    f"{pack_id} is version {pack['version']} but is recorded as "
                    f"{was['version']}: run `python scripts/pack-versions.py --write`."
                )
        elif version_key(pack["version"]) <= version_key(was["version"]):
            found.append(
                f"{pack_id} ({pack['path']}) has changed but is still version "
                f"{pack['version']}. An install replaces its copy of a pack only "
                "when the version goes up, so players who already have the app "
                "would keep the old files. Raise `version` in its manifest.yaml, "
                "then run `python scripts/pack-versions.py --write`."
            )
        else:
            found.append(
                f"{pack_id} went from version {was['version']} to {pack['version']}: "
                "run `python scripts/pack-versions.py --write` to record it."
            )
    for pack_id in then:
        if pack_id not in now:
            found.append(
                f"{pack_id} is recorded but no longer ships: run "
                "`python scripts/pack-versions.py --write`."
            )
    return found


def render() -> str:
    packs = {
        pack_id: {"version": pack["version"], "fingerprint": pack["fingerprint"]}
        for pack_id, pack in sorted(current().items())
    }
    return json.dumps({"packs": packs}, indent=2) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--write", action="store_true", help="record today's packs")
    args = parser.parse_args()

    if not args.write:
        found = problems()
        for sentence in found:
            print(sentence, file=sys.stderr)
        if not found:
            print(f"{LOCK.relative_to(REPO_ROOT).as_posix()} matches the packs that ship")
        return 1 if found else 0

    unraised = [sentence for sentence in problems() if "Raise `version`" in sentence]
    if unraised:
        for sentence in unraised:
            print(sentence, file=sys.stderr)
        return 1
    LOCK.write_text(render(), encoding="utf-8", newline="\n")
    print(f"wrote {LOCK.relative_to(REPO_ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
