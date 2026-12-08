"""Reclaim execution storage in a closed world save."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from .store import ensure_save_format


def _disk_bytes(path: Path) -> int:
    return sum(file.stat().st_size for file in (path, path.with_name(path.name + "-wal")) if file.exists())


def _compact_actions(db: sqlite3.Connection) -> int:
    parameters = "json_object('parameters', json_extract(data_json,'$.parameters'))"
    rewritten = db.execute(
        f"UPDATE action_instance SET data_json={parameters} WHERE status NOT IN ('running','paused') "
        f"AND data_json != {parameters}"
    ).rowcount
    db.execute(
        """DELETE FROM action_definition_snapshot WHERE digest NOT IN
           (SELECT json_extract(data_json,'$.definition_snapshot_digest') FROM action_instance
            WHERE json_type(data_json,'$.definition_snapshot_digest')='text')"""
    )
    return rewritten


def compact_save(db_path: Path) -> dict[str, int]:
    """Shrink execution data while keeping execution rows, events and live progress."""
    path = Path(db_path).resolve(strict=True)
    before = _disk_bytes(path)
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=0)) as db:
        ensure_save_format(db)
        previous_mode = db.execute("PRAGMA journal_mode").fetchone()[0]
        db.execute("PRAGMA locking_mode=EXCLUSIVE")
        # Leaving WAL needs the database's exclusive lock. An open game keeps
        # this command from rewriting its save until it has closed.
        if db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
            raise sqlite3.OperationalError("could not lock the save for offline compaction")
        try:
            with db:
                db.execute("BEGIN EXCLUSIVE")
                actions_rewritten = _compact_actions(db)
                db.execute(
                    """DELETE FROM bt_plan_snapshot WHERE digest NOT IN
                       (SELECT json_extract(data_json,'$.plan_snapshot_digest') FROM bt_instance
                        WHERE json_type(data_json,'$.plan_snapshot_digest')='text')"""
                )
            if actions_rewritten or db.execute("PRAGMA freelist_count").fetchone()[0]:
                db.execute("VACUUM")
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("SQLite quick_check failed after compaction")
            snapshots = db.execute("SELECT count(*) FROM bt_plan_snapshot").fetchone()[0]
        finally:
            if previous_mode == "wal":
                db.execute("PRAGMA journal_mode=WAL")
    after = _disk_bytes(path)
    return {
        "shared_plans": snapshots,
        "actions_rewritten": actions_rewritten,
        "before_bytes": before, "after_bytes": after, "freed_bytes": before - after,
    }
