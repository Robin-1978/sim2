from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from sim2.infra.storage.compaction import compact_save
from sim2.infra.storage.store import WorldStore
from sim2.platform.instances.service import create_instance
from sim2.platform.runtime import Platform


WORLD = Path(__file__).parents[1] / "worlds" / "three_lanterns_town"


@pytest.mark.parametrize("operation", [WorldStore, compact_save])
def test_retired_save_format_is_rejected_before_mutation(tmp_path, operation):
    db = tmp_path / "old.sqlite3"
    with closing(sqlite3.connect(db)) as connection:
        connection.execute("CREATE TABLE instance_meta (key TEXT PRIMARY KEY, value TEXT)")
    original = db.read_bytes()

    with pytest.raises(ValueError, match="Unsupported Sim2 save format 0"):
        operation(db)

    assert db.read_bytes() == original


def test_event_and_evolution_repositories_share_platform_transaction(tmp_path: Path) -> None:
    platform = Platform(create_instance(WORLD, "uow-boundary", tmp_path / "runtime"))
    try:
        repo = platform.store.repositories
        with platform.store.transaction():
            event_id = repo.events.append_event("test.committed", "luo_shan", 0, {"value": 1})
            repo.evolution.put_evolution_task(
                "test-task",
                "story",
                "story",
                "test:event",
                0,
                0,
                status="ready",
                data={"source_event_id": event_id},
            )
        assert platform.store.repositories.events.events_by_ids([event_id])[0]["event_type"] == "test.committed"
        assert platform.store.repositories.evolution.ready_evolution_tasks()[0]["task_id"] == "test-task"

        with pytest.raises(RuntimeError):
            with platform.store.transaction():
                repo.events.append_event("test.rolled_back", "luo_shan", 0, {})
                repo.evolution.put_evolution_task("rolled-back-task", "story", "story", "test:event", 0, 0, status="ready")
                raise RuntimeError("rollback")
        assert repo.evolution.get_task("rolled-back-task") is None
        assert not any(item["event_type"] == "test.rolled_back" for item in platform.store.repositories.events.recent_events(limit=20))
    finally:
        platform.close()
