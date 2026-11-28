"""Rewrite historical inline plans and reclaim their pages in an offline save."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .behavior_snapshots import PLAN_FIELDS, PLAN_REFERENCE, is_pinned_plan, pack_execution, resolve_execution_plan
from .store import BT_PLAN_SCHEMA


def _disk_bytes(path: Path) -> int:
    return sum(file.stat().st_size for file in (path, path.with_name(path.name + "-wal")) if file.exists())


def compact_save(db_path: Path) -> dict[str, int]:
    """Deduplicate plans without removing executions, events, or world state."""
    path = Path(db_path).resolve(strict=True)
    before = _disk_bytes(path)
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=0)) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='bt_instance'").fetchone() is None:
            raise ValueError("This SQLite file is not a Sim2 world save")
        previous_mode = db.execute("PRAGMA journal_mode").fetchone()[0]
        db.execute("PRAGMA locking_mode=EXCLUSIVE")
        # Leaving WAL needs the database's exclusive lock. An open game keeps
        # this command from rewriting its save until it has closed.
        if db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
            raise sqlite3.OperationalError("could not lock the save for offline compaction")
        rewritten = 0
        try:
            with db:
                db.execute("BEGIN EXCLUSIVE")
                db.execute(BT_PLAN_SCHEMA)
                last_row = 0
                while True:
                    rows = db.execute(
                        """SELECT rowid,status,data_json FROM bt_instance
                           WHERE rowid>? ORDER BY rowid LIMIT 128""",
                        (last_row,),
                    ).fetchall()
                    if not rows:
                        break
                    for rowid, status, raw in rows:
                        data = json.loads(raw)
                        if data.get(PLAN_REFERENCE):
                            resolve_execution_plan(db, data)
                            continue
                        if not any(key in data for key in PLAN_FIELDS):
                            continue
                        if status in ("executing", "paused") and not is_pinned_plan(data):
                            continue  # An older runtime still has to pin the missing definitions.
                        db.execute("UPDATE bt_instance SET data_json=? WHERE rowid=?", (pack_execution(db, data), rowid))
                        rewritten += 1
                    last_row = rows[-1][0]
            if db.execute("PRAGMA freelist_count").fetchone()[0]:
                db.execute("VACUUM")
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("SQLite quick_check failed after compaction")
            snapshots = db.execute("SELECT count(*) FROM bt_plan_snapshot").fetchone()[0]
        finally:
            if previous_mode == "wal":
                db.execute("PRAGMA journal_mode=WAL")
    after = _disk_bytes(path)
    return {
        "executions_rewritten": rewritten, "shared_plans": snapshots,
        "before_bytes": before, "after_bytes": after, "freed_bytes": before - after,
    }
