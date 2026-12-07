"""Reclaim execution storage in a closed world save."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .behavior_snapshots import (
    ACTION_DEFINITION_REFERENCE,
    PLAN_FIELDS,
    PLAN_REFERENCE,
    finished_behavior_data,
    is_pinned_plan,
    pack_action_execution,
    pack_execution,
    resolve_action_definition,
    resolve_execution_plan,
)
from .store import ACTION_DEFINITION_SCHEMA, BT_PLAN_SCHEMA, json_dumps


def _disk_bytes(path: Path) -> int:
    return sum(file.stat().st_size for file in (path, path.with_name(path.name + "-wal")) if file.exists())


def _compact_behaviors(db: sqlite3.Connection) -> int:
    db.execute(BT_PLAN_SCHEMA)
    db.execute(
        """CREATE TEMP TABLE terminal_receipt AS
           SELECT event_id,actor_id,world_minute,json_extract(data_json,'$.execution_id') AS execution_id,
                  CASE event_type WHEN 'behavior.completed' THEN 'completed'
                                  WHEN 'behavior.failed' THEN 'failed' ELSE 'cancelled' END AS status
           FROM event_log
           WHERE event_type IN ('behavior.completed','behavior.failed')
              OR (event_type='behavior.interrupted' AND json_extract(data_json,'$.hard')=1)"""
    )
    db.execute("CREATE INDEX terminal_receipt_execution ON terminal_receipt(execution_id)")
    rewritten = 0
    last_row = 0
    while rows := db.execute(
        """SELECT b.rowid,b.status,b.data_json,
                  (SELECT max(r.event_id) FROM terminal_receipt r
                   WHERE r.execution_id=b.execution_id AND r.actor_id=b.actor_id
                     AND r.world_minute=b.updated_minute AND r.status=b.status) AS result_event_id
           FROM bt_instance b WHERE b.rowid>? ORDER BY b.rowid LIMIT 128""",
        (last_row,),
    ).fetchall():
        for rowid, status, raw, event_id in rows:
            data = json.loads(raw)
            if event_id is not None:
                serialized = json_dumps(finished_behavior_data(data, event_id))
            elif data.get(PLAN_REFERENCE):
                resolve_execution_plan(db, data)
                continue
            elif not any(key in data for key in PLAN_FIELDS):
                continue
            elif status in ("executing", "paused") and not is_pinned_plan(data):
                continue  # The runtime still has to pin any missing definitions.
            else:
                serialized = pack_execution(db, data)
            if serialized != raw:
                db.execute("UPDATE bt_instance SET data_json=? WHERE rowid=?", (serialized, rowid))
                rewritten += 1
        last_row = rows[-1][0]
    return rewritten


def _compact_actions(db: sqlite3.Connection) -> int:
    db.execute(ACTION_DEFINITION_SCHEMA)
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='action_instance'").fetchone() is None:
        return 0
    rewritten = 0
    last_row = 0
    while rows := db.execute(
        "SELECT rowid,status,data_json FROM action_instance WHERE rowid>? ORDER BY rowid LIMIT 128",
        (last_row,),
    ).fetchall():
        for rowid, status, raw in rows:
            data = json.loads(raw)
            if status in ("running", "paused"):
                if data.get(ACTION_DEFINITION_REFERENCE):
                    resolve_action_definition(db, data)
                serialized = pack_action_execution(db, data)
            else:
                serialized = json_dumps({"parameters": data.get("parameters")})
            if serialized != raw:
                db.execute("UPDATE action_instance SET data_json=? WHERE rowid=?", (serialized, rowid))
                rewritten += 1
        last_row = rows[-1][0]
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
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='bt_instance'").fetchone() is None:
            raise ValueError("This SQLite file is not a Sim2 world save")
        previous_mode = db.execute("PRAGMA journal_mode").fetchone()[0]
        db.execute("PRAGMA locking_mode=EXCLUSIVE")
        # Leaving WAL needs the database's exclusive lock. An open game keeps
        # this command from rewriting its save until it has closed.
        if db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
            raise sqlite3.OperationalError("could not lock the save for offline compaction")
        try:
            with db:
                db.execute("BEGIN EXCLUSIVE")
                rewritten = _compact_behaviors(db)
                actions_rewritten = _compact_actions(db)
                db.execute(
                    """DELETE FROM bt_plan_snapshot WHERE digest NOT IN
                       (SELECT json_extract(data_json,'$.plan_snapshot_digest') FROM bt_instance
                        WHERE json_type(data_json,'$.plan_snapshot_digest')='text')"""
                )
            if rewritten or actions_rewritten or db.execute("PRAGMA freelist_count").fetchone()[0]:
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
        "actions_rewritten": actions_rewritten,
        "before_bytes": before, "after_bytes": after, "freed_bytes": before - after,
    }
