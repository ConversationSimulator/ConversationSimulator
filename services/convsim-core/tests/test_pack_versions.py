# SPDX-License-Identifier: Apache-2.0
"""A pack that changes carries a higher version, so installs pick it up.

An install keeps its own copy of every official pack. At each start the
seeder (``convsim_core/packs/seeder.py``) replaces that copy only when the
pack the app ships has a higher ``version``. A scenario edited under the same
version therefore reaches new installs and nobody else: every player who
already has the app keeps the old file, and nothing reports it.

``packs/pack-versions.lock.json`` records each shipped pack's version and a
fingerprint of its files, and ``scripts/pack-versions.py`` compares the two.
These tests run that comparison, and then play the upgrade itself: an install
seeded from the pack as it was is given the pack as it is.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
from pathlib import Path

import pytest
import yaml

from convsim_core.config import ServiceConfig
from convsim_core.packs.seeder import seed_official_packs
from convsim_core.storage.database import Database
from convsim_core.storage.repositories.pack_repo import get_pack_by_slug

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPT = _REPO_ROOT / "scripts" / "pack-versions.py"


def _load():
    spec = importlib.util.spec_from_file_location("pack_versions", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def versions():
    return _load()


def test_every_shipped_pack_matches_its_recorded_version(versions):
    assert versions.problems() == []


def test_every_pack_that_ships_is_recorded(versions):
    recorded = versions.recorded()
    shipped = versions.current()
    assert sorted(recorded) == sorted(shipped)
    assert len(shipped) >= 7
    for pack_id, pack in shipped.items():
        assert recorded[pack_id]["version"] == pack["version"], pack_id


def test_the_fingerprint_does_not_depend_on_line_endings(versions, tmp_path):
    source = _REPO_ROOT / "packs" / "official" / "first-words"
    unix, windows = tmp_path / "unix", tmp_path / "windows"
    for target, newline in ((unix, b"\n"), (windows, b"\r\n")):
        for path in source.rglob("*"):
            if not path.is_file():
                continue
            out = target / path.relative_to(source)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", newline))
    assert versions.fingerprint(unix) == versions.fingerprint(windows)
    assert versions.fingerprint(unix) == versions.fingerprint(source)


def _by_path_as_text(pack_dir: Path) -> str:
    """The fingerprint worked out here, with the order of the files spelled out."""
    names = sorted(
        path.relative_to(pack_dir).as_posix() for path in pack_dir.rglob("*") if path.is_file()
    )
    digest = hashlib.sha256()
    for name in names:
        content = (pack_dir / name).read_bytes().replace(b"\r\n", b"\n")
        digest.update(name.encode("utf-8") + b"\0")
        digest.update(hashlib.sha256(content).digest())
    return digest.hexdigest()


def test_the_fingerprint_does_not_depend_on_how_the_system_orders_names(versions, tmp_path):
    # Windows orders paths without regard to case and Linux with it, so
    # ``README.md`` falls after ``manifest.yaml`` on one and before it on the
    # other. A fingerprint that took the files in the system's own order was
    # recorded on one and refused on the other.
    pack = tmp_path / "pack"
    for name, text in (
        ("manifest.yaml", "pack_id: test.pack\n"),
        ("README.md", "# A pack\n"),
        ("assets/PLACEHOLDERS.md", "none\n"),
        ("assets/art.md", "none\n"),
        ("scenarios/b.yaml", "id: b\n"),
        ("scenarios/A.yaml", "id: a\n"),
        ("scenarios-extra/c.yaml", "id: c\n"),
    ):
        path = pack / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    assert versions.fingerprint(pack) == _by_path_as_text(pack)

    # And the packs that ship, every one of which has a README.
    with_capitals = 0
    for pack_dir in versions.pack_dirs():
        names = [p.name for p in pack_dir.rglob("*") if p.is_file()]
        with_capitals += any(name != name.lower() for name in names)
        assert versions.fingerprint(pack_dir) == _by_path_as_text(pack_dir), pack_dir.name
    assert with_capitals >= 6


def _copy_packs(versions, monkeypatch, tmp_path) -> Path:
    """A private copy of the repo's packs and lock for a test to edit."""
    root = tmp_path / "repo"
    shutil.copytree(_REPO_ROOT / "packs", root / "packs")
    monkeypatch.setattr(versions, "REPO_ROOT", root)
    monkeypatch.setattr(versions, "LOCK", root / "packs" / "pack-versions.lock.json")
    return root


def _edit_a_scenario(root: Path) -> Path:
    scenario = root / "packs" / "official" / "everyday-negotiation" / "scenarios" / "used_car_negotiation.yaml"
    scenario.write_text(
        scenario.read_text(encoding="utf-8") + "\n# an edit\n", encoding="utf-8"
    )
    return scenario


def _set_version(root: Path, version: str) -> None:
    manifest = root / "packs" / "official" / "everyday-negotiation" / "manifest.yaml"
    lines = manifest.read_text(encoding="utf-8").splitlines()
    lines = [f"version: {version}" if line.startswith("version:") else line for line in lines]
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_an_edit_under_the_same_version_is_refused(versions, monkeypatch, tmp_path):
    root = _copy_packs(versions, monkeypatch, tmp_path)
    assert versions.problems() == []

    _edit_a_scenario(root)

    found = versions.problems()
    assert len(found) == 1
    assert "official.everyday_negotiation" in found[0]
    assert "Raise `version`" in found[0]
    # The lock cannot be refreshed around the rule.
    before = versions.LOCK.read_text(encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["pack-versions.py", "--write"])
    assert versions.main() == 1
    assert versions.LOCK.read_text(encoding="utf-8") == before


def test_an_edit_with_a_raised_version_is_recorded(versions, monkeypatch, tmp_path):
    root = _copy_packs(versions, monkeypatch, tmp_path)
    _edit_a_scenario(root)
    was = versions.recorded()["official.everyday_negotiation"]["version"]
    major, minor, patch = (int(part) for part in was.split("."))
    raised = f"{major}.{minor}.{patch + 1}"
    _set_version(root, raised)

    found = versions.problems()
    assert len(found) == 1 and "--write" in found[0] and "Raise" not in found[0]

    monkeypatch.setattr("sys.argv", ["pack-versions.py", "--write"])
    assert versions.main() == 0
    assert versions.problems() == []
    assert versions.recorded()["official.everyday_negotiation"]["version"] == raised


def test_a_lower_version_does_not_count_as_raised(versions, monkeypatch, tmp_path):
    root = _copy_packs(versions, monkeypatch, tmp_path)
    _edit_a_scenario(root)
    _set_version(root, "0.0.1")

    found = versions.problems()
    assert len(found) == 1 and "Raise `version`" in found[0]


# ── The upgrade itself ───────────────────────────────────────────────────────


def _installed_scenario(conn, packs_dir: Path, slug: str, scenario_id: str) -> dict:
    pack = get_pack_by_slug(conn, slug)
    assert pack is not None
    installed = Path(pack.source_path)
    assert packs_dir.resolve() in installed.resolve().parents
    return yaml.safe_load(
        (installed / "scenarios" / f"{scenario_id}.yaml").read_text(encoding="utf-8")
    )


def test_an_install_seeded_from_the_old_pack_gets_the_new_one(tmp_path):
    """The whole point: a player who already has the app gets today's scenarios.

    The "old pack" is today's pack with its rules taken out and the version an
    earlier release shipped, which is what an install that predates the rules
    holds. Seeding again from the pack as it ships must replace it.
    """
    official = tmp_path / "official"
    shutil.copytree(_REPO_ROOT / "packs" / "official" / "everyday-negotiation", official / "everyday-negotiation")
    manifest = official / "everyday-negotiation" / "manifest.yaml"
    scenario = official / "everyday-negotiation" / "scenarios" / "used_car_negotiation.yaml"
    shipped_manifest = manifest.read_text(encoding="utf-8")
    shipped_scenario = scenario.read_text(encoding="utf-8")
    shipped_version = yaml.safe_load(shipped_manifest)["version"]

    old = yaml.safe_load(shipped_scenario)
    assert old.pop("logic"), "the shipped scenario has rules"
    scenario.write_text(yaml.safe_dump(old, sort_keys=False, allow_unicode=True), encoding="utf-8")
    manifest.write_text(
        shipped_manifest.replace(f"version: {shipped_version}", "version: 0.1.2"), encoding="utf-8"
    )

    config = ServiceConfig(
        data_dir=str(tmp_path / "data"),
        log_dir=str(tmp_path / "logs"),
        db_dir=str(tmp_path / "db"),
        packs_dir=str(tmp_path / "packs"),
        official_packs_dir=str(official),
    )
    db = Database.open(str(tmp_path / "db"))
    try:
        conn = db.connection()
        assert seed_official_packs(config, conn) == 1
        before = _installed_scenario(conn, Path(config.packs_dir), "official.everyday_negotiation", "used_car_negotiation")
        assert "logic" not in before
        assert get_pack_by_slug(conn, "official.everyday_negotiation").version == "0.1.2"

        # The app is updated: the folder it ships now holds today's pack.
        manifest.write_text(shipped_manifest, encoding="utf-8")
        scenario.write_text(shipped_scenario, encoding="utf-8")

        assert seed_official_packs(config, conn) == 1
        after = _installed_scenario(conn, Path(config.packs_dir), "official.everyday_negotiation", "used_car_negotiation")
        assert after["logic"]["negotiation"], "the installed copy has the rules"
        assert get_pack_by_slug(conn, "official.everyday_negotiation").version == shipped_version

        # And a start after that changes nothing.
        assert seed_official_packs(config, conn) == 0
    finally:
        db.close()


def test_every_changed_pack_outranks_the_version_already_installed():
    """The versions the last release shipped, which installs hold today."""
    released = {
        "official.dating_confidence_boundaries": "0.1.2",
        "official.difficult_conversations": "0.1.2",
        "official.everyday_negotiation": "0.1.2",
        "official.job_interview_basic": "0.2.2",
        "official.language_cafe": "0.1.3",
    }
    lock = json.loads((_REPO_ROOT / "packs" / "pack-versions.lock.json").read_text(encoding="utf-8"))["packs"]
    for pack_id, old in released.items():
        new = lock[pack_id]["version"]
        assert tuple(int(p) for p in new.split(".")) > tuple(int(p) for p in old.split(".")), pack_id
