from __future__ import annotations

import json
import sqlite3
from contextlib import closing

import pytest

from sim2.persistence.behavior_snapshots import PLAN_REFERENCE
from sim2.persistence.compaction import compact_save
from sim2.persistence.store import WorldStore
from sim2.platform.snapshot_service import SnapshotService


PLAN = {
    "actions": [{"action_id": f"work_{index}", "definition_snapshot": {"description": "采集、运输和交割" * 45}}
                for index in range(48)],
    "behavior_snapshot": {"id": "routine_repeated", "version": 1},
    "recipe_snapshots": {},
}


def test_repeated_behavior_admissions_share_one_snapshot(tmp_path):
    with closing(WorldStore(tmp_path / "world.sqlite3")) as store:
        activity = store.repositories.activity
        with store.transaction():
            for index in range(20):
                activity.put_bt_instance(
                    str(index), "resident", "routine_repeated", "executing", 0,
                    {**PLAN, "parameters": {"lot": index}}, index, index,
                )
            activity.put_bt_instance(
                "new-version", "resident", "routine_repeated", "executing", 0,
                {**PLAN, "behavior_snapshot": {"id": "routine_repeated", "version": 2}}, 20, 20,
            )
        data = [json.loads(row[0]) for row in store.connection.execute("SELECT data_json FROM bt_instance ORDER BY rowid")]
        assert len({item[PLAN_REFERENCE] for item in data[:20]}) == 1
        assert all("actions" not in item for item in data)
        assert store.connection.execute("SELECT count(*) FROM bt_plan_snapshot").fetchone()[0] == 2
        assert activity.execution_plan(data[0]) == PLAN
        assert activity.execution_plan(data[-1])["behavior_snapshot"]["version"] == 2
        assert [item["parameters"]["lot"] for item in data[:20]] == list(range(20))


def test_compact_save_keeps_historic_receipts_and_active_progress(tmp_path):
    path = tmp_path / "world.sqlite3"
    with closing(WorldStore(path)) as store:
        with store.transaction() as conn:
            store.repositories.metadata.set("world_minute", 38)
            receipt_id = store.repositories.events.append_event("town.sale", "resident", 33, {"amount": 35})
            for index in range(20):
                conn.execute(
                    "INSERT INTO bt_instance VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (str(index), "resident", "routine_repeated", "completed", 48,
                     json.dumps({**PLAN, "outcome": {"result": index}}), index, index + 1),
                )
            conn.execute(
                "INSERT INTO bt_instance VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("active", "resident", "routine_repeated", "executing", 18,
                 json.dumps({**PLAN, "parameters": {"lot": 99}}), 34, 38),
            )
        with pytest.raises(sqlite3.OperationalError):
            compact_save(path)
    report = compact_save(path)
    assert report["executions_rewritten"] == 21
    assert report["shared_plans"] == 1
    assert report["after_bytes"] < report["before_bytes"] // 4
    with closing(WorldStore(path)) as store:
        assert store.repositories.metadata.world_minute() == 38
        assert store.repositories.events.events_by_ids([receipt_id])[0]["amount"] == 35
        rows = store.connection.execute("SELECT status,current_node,data_json FROM bt_instance ORDER BY rowid").fetchall()
        data = [json.loads(row["data_json"]) for row in rows]
        assert [item["outcome"]["result"] for item in data[:20]] == list(range(20))
        assert (rows[-1]["status"], rows[-1]["current_node"], data[-1]["parameters"]) == ("executing", 18, {"lot": 99})
        assert store.repositories.activity.execution_plan(data[-1]) == PLAN
    assert compact_save(path)["executions_rewritten"] == 0


def test_restoring_a_legacy_snapshot_keeps_shared_plans_available_for_new_runs(tmp_path):
    source = tmp_path / "legacy.sqlite3"
    with closing(WorldStore(source)) as old:
        with old.transaction() as connection:
            connection.execute("DROP TABLE bt_plan_snapshot")
            connection.execute("DROP TABLE interaction_claim")
            old.repositories.metadata.set("instance_id", "village")
            old.repositories.metadata.set("world_id", "starter_village")
            old.repositories.metadata.set("world_minute", 24)
            delivered = old.repositories.events.append_event("dialogue.completed", "resident", 24, {})
            pending = old.repositories.events.append_event("dialogue.completed", "resident", 24, {})
            old.repositories.metadata.set("runtime_scheduler_state", {"interaction_events_seen": [delivered]})

    with closing(WorldStore(tmp_path / "world.sqlite3")) as store:
        with store.transaction():
            store.repositories.metadata.set("instance_id", "village")
            store.repositories.metadata.set("world_id", "starter_village")
        SnapshotService(store).restore(source)
        assert store.repositories.metadata.world_minute() == 24
        assert [item["event_id"] for item in store.repositories.events.pending_interactions()] == [pending]
        activity = store.repositories.activity
        with store.transaction():
            activity.put_bt_instance("next", "resident", "routine_repeated", "executing", 0, PLAN, 24, 24)
        data = json.loads(store.connection.execute("SELECT data_json FROM bt_instance").fetchone()[0])
        assert PLAN_REFERENCE in data
        assert activity.execution_plan(data) == PLAN
