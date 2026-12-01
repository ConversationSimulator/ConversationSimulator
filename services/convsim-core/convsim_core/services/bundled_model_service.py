# SPDX-License-Identifier: Apache-2.0
"""The AI model a demo build can ship inside its own install.

A store build of the demo may carry the demo's one model in a folder beside the
app. The desktop shell hands that folder over as ``CONVSIM_BUNDLED_MODEL_DIR``;
the file in it is named ``<registry id>.gguf``, like a downloaded one.

The file belongs to the store's client, not to this app: it is used where it
is, never copied, moved or deleted. Its install record carries
``source = 'bundled'``, and is made by the setup pipeline once the file has
passed the registry's SHA-256 check. The record lives in the data folder the
demo shares with the full app, so it can outlive the file when the demo is
uninstalled or moved to another drive; :func:`reconcile_bundled_records`
corrects that at every start, in both editions.
"""
from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Any, Optional

from convsim_core.edition import is_demo, resolve_demo_model_id

logger = logging.getLogger(__name__)

BUNDLED_SOURCE = "bundled"


def bundled_model_path(config: Any, registry_id: Optional[str]) -> Optional[Path]:
    """The shipped file for *registry_id*, or None when this build has none.

    Only the demo edition ships a model; the full app ignores the setting.
    """
    directory = getattr(config, "bundled_model_dir", None)
    if not directory or not registry_id or not is_demo(config):
        return None
    path = Path(directory) / f"{registry_id}.gguf"
    return path if path.is_file() else None


def demo_model_bundled(conn: sqlite3.Connection, config: Any) -> bool:
    """Whether the demo's model came with the install, so nothing is downloaded."""
    if not getattr(config, "bundled_model_dir", None) or not is_demo(config):
        return False
    return bundled_model_path(config, resolve_demo_model_id(conn, config)) is not None


def register_bundled_model(
    conn: sqlite3.Connection, registry_id: str, path: Path, sha256: str
) -> None:
    """Record a shipped file that has just passed its checksum as ready to use."""
    size = path.stat().st_size
    conn.execute(
        "INSERT INTO installed_models "
        "(registry_id, filename, file_path, size_bytes, install_status, "
        " progress_bytes, verified_sha256, source) "
        "VALUES (?, ?, ?, ?, 'ready', ?, ?, ?)",
        (registry_id, path.name, str(path), size, size, sha256.lower(), BUNDLED_SOURCE),
    )
    conn.commit()


def reconcile_bundled_records(conn: sqlite3.Connection, config: Any) -> None:
    """Make the bundled install records match the files that are really there.

    A record whose file still exists and still matches the registry's checksum
    stays. A record whose file moved with the demo (the player moved the Steam
    library) is pointed at the new place. Any other record is removed, along
    with a saved selection that named its file, so the app offers the install
    again instead of trying to load a file that is gone. No file is touched.
    """
    rows = conn.execute(
        "SELECT i.id, i.registry_id, i.file_path, i.size_bytes, i.verified_sha256, "
        "       r.sha256 AS registry_sha256 "
        "FROM installed_models i LEFT JOIN model_registry r ON r.id = i.registry_id "
        "WHERE i.source = ?",
        (BUNDLED_SOURCE,),
    ).fetchall()
    for row in rows:
        old_path = row["file_path"]
        verified = (row["verified_sha256"] or "").lower()
        current = bool(verified) and verified == (row["registry_sha256"] or "").lower()
        if current and Path(old_path).is_file():
            continue
        moved_to = bundled_model_path(config, row["registry_id"]) if current else None
        if moved_to is not None and moved_to.stat().st_size == row["size_bytes"]:
            conn.execute(
                "UPDATE installed_models SET file_path = ? WHERE id = ?",
                (str(moved_to), row["id"]),
            )
            conn.execute(
                "UPDATE user_settings SET value = ? "
                "WHERE key = 'active_model_id' AND value = ?",
                (str(moved_to), old_path),
            )
            logger.info("bundled model moved with the install; record updated")
            continue
        conn.execute("DELETE FROM installed_models WHERE id = ?", (row["id"],))
        conn.execute(
            "DELETE FROM user_settings WHERE key = 'active_model_id' AND value = ?",
            (old_path,),
        )
        logger.info("bundled model is no longer available; record removed")
    if rows:
        conn.commit()
