from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from typing import Any, Literal

from ..store import json_dumps, read_instance_identity


class MetadataRepository:
    """Own the instance metadata table and its typed runtime projections.

    Metadata is configuration and runtime bookkeeping, not a general-purpose
    service API.  Callers that need a known projection should use the typed
    accessors below; ``get``/``set`` remain available for declarative keys that
    are introduced by a world package or a registered runtime definition.
    The caller owns the surrounding transaction for writes.
    """

    def __init__(self, store: Any) -> None:
        self.store = store
        self._config_documents: dict[str, tuple[bytes, dict]] = {}

    @staticmethod
    def read_saved_identity(db_path: Path) -> dict[str, Any]:
        try:
            with closing(sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)) as connection:
                return read_instance_identity(connection)
        except sqlite3.DatabaseError as exc:
            raise ValueError(f"Cannot read Sim2 world identity: {db_path}") from exc

    @staticmethod
    def read_saved_fields(db_path: Path, *fields: str) -> dict[str, Any]:
        """Read a saved identity without opening the writable runtime store."""

        if not fields:
            return {}
        placeholders = ",".join("?" for _ in fields)
        with closing(sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)) as connection:
            rows = connection.execute(f"SELECT key, value FROM instance_meta WHERE key IN ({placeholders})", fields)
            return {key: json.loads(value) for key, value in rows}

    @staticmethod
    def read_saved_metadata(db_path: Path) -> dict[str, Any]:
        """Read the JSON metadata of a saved instance."""
        with closing(sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)) as connection:
            read_instance_identity(connection)
            return {key: json.loads(value) for key, value in connection.execute("SELECT key,value FROM instance_meta")}

    def config_fields(self, key: Literal["rules", "setting"], *names: str) -> dict[str, Any]:
        """Read selected configuration fields from the current SQLite snapshot."""
        with self.store._write_lock:
            row = self.store.connection.execute(
                "SELECT CAST(value AS BLOB) FROM instance_meta WHERE key=?", (key,)
            ).fetchone()
            if row is None:
                return {}
            raw = row[0]
            cached = self._config_documents.get(key)
            # Compare the persisted bytes on every read, including inside a transaction.
            # A rollback or an edit through another connection then needs no invalidation.
            if cached is None or cached[0] != raw:
                value = json.loads(raw)
                cached = self._config_documents[key] = (raw, value if isinstance(value, dict) else {})
            document = cached[1]
            return {name: deepcopy(document[name]) for name in names if name in document}

    def get(self, key: str, default: Any = None) -> Any:
        with self.store._write_lock:
            row = self.store.connection.execute(
                "SELECT value FROM instance_meta WHERE key=?", (str(key),)
            ).fetchone()
            return default if row is None else json.loads(row["value"])

    def set(self, key: str, value: Any) -> None:
        self.store.connection.execute(
            "INSERT INTO instance_meta(key,value) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (str(key), json_dumps(value)),
        )

    def delete(self, key: str) -> None:
        self.store.connection.execute("DELETE FROM instance_meta WHERE key=?", (str(key),))

    def world_id(self, default: str = "") -> str:
        return str(self.get("world_id", self.get("instance_id", default)) or default)

    def instance_id(self, default: str = "") -> str:
        return str(self.get("instance_id", default) or default)

    def world_minute(self, default: int = 0) -> int:
        return int(self.get("world_minute", default) or default)

    def world_revision(self, default: int = 0) -> int:
        return int(self.get("world_revision", default) or default)

    def world_properties(self) -> dict[str, Any]:
        value = self.get("world_properties", {})
        return dict(value) if isinstance(value, dict) else {}

    def rules(self) -> dict[str, Any]:
        value = self.get("rules", {})
        return dict(value) if isinstance(value, dict) else {}

    def setting(self) -> dict[str, Any]:
        value = self.get("setting", {})
        return dict(value) if isinstance(value, dict) else {}

    def attributes(self) -> list[dict[str, Any]]:
        value = self.get("attributes", [])
        return [dict(item) for item in value if isinstance(item, dict)] if isinstance(value, list) else []

