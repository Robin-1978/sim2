from __future__ import annotations

import json
import sqlite3
from contextlib import closing

import pytest

from sim2.infra.storage.behavior_snapshots import ACTION_DEFINITION_REFERENCE, PLAN_REFERENCE
from sim2.infra.storage.compaction import compact_save
from sim2.infra.storage.store import WorldStore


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
        repo = store.repositories
        with store.transaction():
            repo.metadata.set("world_minute", 38)
            receipt_id = repo.events.append_event("town.sale", "resident", 33, {"amount": 35})
            for index in range(20):
                plan = {**PLAN, "behavior_snapshot": {"id": "routine_repeated", "version": index + 2}}
                repo.activity.put_bt_instance(str(index), "resident", "routine_repeated", "executing", 0, plan, index, index)
                event_id = repo.events.append_event("behavior.completed", "resident", index + 1, {
                    "execution_id": str(index), "outcome": {"result": index},
                })
                repo.activity.finish_bt_instance(
                    str(index), status="completed", current_node=48, updated_minute=index + 1,
                    data=plan, result_event_id=event_id,
                )
            repo.activity.put_bt_instance("active", "resident", "routine_repeated", "executing", 18, {
                **PLAN, "parameters": {"lot": 99},
            }, 34, 38)
        with pytest.raises(sqlite3.OperationalError):
            compact_save(path)
    report = compact_save(path)
    assert report["shared_plans"] == 1
    with closing(WorldStore(path)) as store:
        assert store.repositories.metadata.world_minute() == 38
        assert store.repositories.events.events_by_ids([receipt_id])[0]["amount"] == 35
        rows = store.connection.execute("SELECT status,current_node,data_json FROM bt_instance ORDER BY rowid").fetchall()
        data = [json.loads(row["data_json"]) for row in rows]
        completions = store.repositories.events.events_by_ids([item["result_event_id"] for item in data[:-1]])
        assert [item["outcome"]["result"] for item in completions] == list(range(20))
        assert (rows[-1]["status"], rows[-1]["current_node"], data[-1]["parameters"]) == ("executing", 18, {"lot": 99})
        assert store.repositories.activity.execution_plan(data[-1]) == PLAN
    assert compact_save(path)["freed_bytes"] == 0


def test_compact_save_reuses_action_definitions_and_keeps_result_links(tmp_path):
    path = tmp_path / "world.sqlite3"
    definition = {"id": "brew", "version": 2, "_recipe_snapshot": {"id": "tea", "outputs": [{"item": "tea", "quantity": 2}]}}
    with closing(WorldStore(path)) as store, store.transaction():
        activity = store.repositories.activity
        outcome = {"result": "brewed", "delta": {"inventory": {"tea": {"before": 0, "after": 2}}}}
        event_id = store.repositories.events.append_event(
            "behavior.completed", "resident", 33, {"execution_id": "brew", "outcome": outcome},
        )
        data = {**PLAN, "parameters": {"order": 4}}
        activity.put_bt_instance("brew", "resident", "routine", "executing", 2, data, 30, 32)
        activity.finish_bt_instance("brew", status="completed", current_node=2, updated_minute=33, data=data, result_event_id=event_id)
        for action_id, status in (("first", "succeeded"), ("second", "running"), ("third", "paused")):
            activity.put_action_instance(action_id, "brew", "resident", "brew", status, 1, 2, {
                "parameters": {"recipe_id": "tea"}, "definition_snapshot": definition,
            }, 31, 33)

    first = compact_save(path)
    assert first["actions_rewritten"] == 1
    with closing(WorldStore(path)) as store:
        conn = store.connection
        assert json.loads(conn.execute("SELECT data_json FROM bt_instance").fetchone()[0]) == {
            "parameters": {"order": 4}, "result_event_id": event_id,
        }
        assert store.repositories.events.events_by_ids([event_id])[0]["outcome"] == outcome
        rows = conn.execute("SELECT status,remaining_minutes,data_json FROM action_instance ORDER BY rowid").fetchall()
        finished, running, paused = [json.loads(row["data_json"]) for row in rows]
        assert finished == {"parameters": {"recipe_id": "tea"}}
        assert [tuple(row)[:2] for row in rows[1:]] == [("running", 2), ("paused", 2)]
        assert running[ACTION_DEFINITION_REFERENCE] == paused[ACTION_DEFINITION_REFERENCE]
        assert store.repositories.activity.action_execution_definition(paused) == definition
        assert conn.execute("SELECT COUNT(*) FROM action_definition_snapshot").fetchone()[0] == 1
    second = compact_save(path)
    assert second["actions_rewritten"] == second["freed_bytes"] == 0
