from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from ..infra.storage.repositories.metadata import MetadataRepository
from ..infra.storage.store import WorldStore


def saved_snapshots(root: Path) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for path in sorted(root.glob("*.sqlite3"), key=lambda item: item.stat().st_mtime, reverse=True):
        if path.is_symlink():
            continue
        try:
            stat = path.stat()
            metadata = MetadataRepository.read_saved_fields(path, "instance_id", "world_id")
        except (OSError, ValueError, sqlite3.Error):
            continue
        items.append({"snapshot_id": path.stem, "path": str(path), "size": stat.st_size, "modified_at": stat.st_mtime,
                      "instance_id": str(metadata.get("instance_id") or ""), "world_id": str(metadata.get("world_id") or "")})
    return items


class SnapshotService:
    """Read-only metrics, audit export and SQLite snapshot operations."""

    def __init__(self, store: Any):
        self.store = store

    def metrics(self) -> dict[str, Any]:
        active = self.store.connection.execute(
            "SELECT COUNT(*) AS n FROM agent_state "
            "WHERE json_extract(data_json,'$.initial_state.status') IN ('executing','paused')"
        ).fetchone()["n"]
        events = self.store.connection.execute("SELECT COUNT(*) AS n FROM event_log").fetchone()["n"]
        intents = self.store.connection.execute("SELECT COUNT(*) AS n FROM intent").fetchone()["n"]
        llm_calls = self.store.connection.execute("SELECT COUNT(*) AS n FROM llm_call").fetchone()["n"]
        return {
            "world_minute": int(self.store.repositories.metadata.get("world_minute", 0)),
            "active_behaviors": int(active),
            "events": int(events),
            "intents": int(intents),
            "llm_calls": int(llm_calls),
            "llm_cache": self.store.repositories.llm.llm_cache_metrics(),
        }

    def export_audit(self) -> dict[str, Any]:
        def rows(query: str) -> list[dict[str, Any]]:
            result = []
            for row in self.store.connection.execute(query).fetchall():
                result.append(dict(row))
                if "data_json" in result[-1]:
                    result[-1]["data"] = json.loads(result[-1].pop("data_json"))
                if "result_json" in result[-1] and result[-1]["result_json"]:
                    result[-1]["result"] = json.loads(result[-1].pop("result_json"))
            return result

        events = rows("SELECT * FROM event_log ORDER BY event_id")
        metadata = self.store.repositories.metadata
        instance_id, world_id = metadata.instance_id(), metadata.world_id()
        if instance_id:
            for event in events:
                if event["data"].get("world_instance_id") in (None, "", world_id):
                    event["data"]["world_instance_id"] = instance_id
        return {
            "status": "ok",
            "world_minute": int(self.store.repositories.metadata.get("world_minute", 0)),
            "events": events,
            "intents": rows("SELECT * FROM intent ORDER BY created_minute,intent_id"),
            "llm_calls": rows("SELECT * FROM llm_call ORDER BY call_id"),
        }

    def snapshot(self, destination: Path) -> Path:
        destination = Path(destination)
        if destination.exists() and destination.samefile(self.store.db_path):
            raise ValueError("the snapshot destination is the active save")
        destination.parent.mkdir(parents=True, exist_ok=True)
        self.store.wait_for_checkpoint()
        with TemporaryDirectory(prefix=".snapshot-", dir=destination.parent) as directory:
            staged = Path(directory) / destination.name
            with closing(sqlite3.connect(staged)) as backup, self.store.read_transaction() as connection:
                if connection.in_transaction:
                    raise ValueError("cannot snapshot from inside a world transaction")
                connection.backup(backup)
                backup.execute("PRAGMA journal_mode=DELETE")
            staged.replace(destination)
        return destination

    def restore(self, source: Path) -> None:
        with self.prepare_restore(source) as staged:
            self.apply_restore(staged)

    @contextmanager
    def prepare_restore(self, source: Path) -> Iterator[WorldStore]:
        source = Path(source).resolve()
        if not source.is_file():
            raise FileNotFoundError(source)
        if source.samefile(self.store.db_path):
            raise ValueError("the snapshot source is the active save")
        metadata = self.store.repositories.metadata
        try:
            with TemporaryDirectory(prefix="sim2-restore-") as directory:
                staged_path = Path(directory) / "world.sqlite3"
                with closing(sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True)) as backup:
                    with closing(sqlite3.connect(staged_path)) as staged:
                        backup.backup(staged)
                        self._validate_snapshot(staged, metadata.instance_id(), metadata.world_id())
                with closing(WorldStore(staged_path)) as staged_store:
                    try:
                        staged_store.repositories.events.migrate_interaction_consumption()
                    except (AttributeError, TypeError, ValueError) as exc:
                        raise ValueError(f"invalid snapshot scheduler state: {exc}") from exc
                    yield staged_store
        except sqlite3.Error as exc:
            raise ValueError(str(exc)) from exc

    def apply_restore(self, staged: WorldStore) -> None:
        self.store.wait_for_checkpoint()
        with self.store.read_transaction() as connection:
            if connection.in_transaction:
                raise ValueError("cannot restore from inside a world transaction")
            with staged.transaction():
                staged_metadata = staged.repositories.metadata
                current_revision = self.store.repositories.metadata.world_revision()
                staged_metadata.set("world_revision", max(staged_metadata.world_revision(), current_revision + 1))
            staged.connection.backup(connection)

    @staticmethod
    def _validate_snapshot(connection: sqlite3.Connection, instance_id: str, world_id: str) -> None:
        if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("snapshot failed SQLite integrity check")
        required = {
            "instance_meta", "entity", "agent_state", "action_def", "bt_def",
            "bt_instance", "event_log", "intent", "memory_item", "llm_call",
        }
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not required.issubset(tables):
            raise ValueError("snapshot is missing Sim2 world tables")
        metadata = {key: json.loads(value) for key, value in connection.execute("SELECT key,value FROM instance_meta")}
        if not metadata.get("instance_id") or not metadata.get("world_id") or type(metadata.get("world_minute")) is not int:
            raise ValueError("snapshot is missing Sim2 world identity or clock")
        if metadata["instance_id"] != instance_id or metadata["world_id"] != world_id:
            raise ValueError("snapshot belongs to a different world instance")
        if not isinstance(metadata.get("rules", {}), dict) or not isinstance(metadata.get("attributes", []), list):
            raise ValueError("snapshot contains invalid world configuration")
        for table in ("entity", "agent_state", "action_def", "bt_def", "bt_instance", "event_log"):
            invalid = connection.execute(
                f"SELECT 1 FROM {table} WHERE CASE WHEN json_valid(data_json) "
                "THEN json_type(data_json) != 'object' ELSE 1 END LIMIT 1",
            ).fetchone()
            if invalid:
                raise ValueError(f"snapshot contains invalid data in {table}")
