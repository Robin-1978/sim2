from __future__ import annotations

import io
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
import yaml

from sim2.api.http import ControlHTTPServer
from sim2.api.v1.stream import StreamHub, _emit
from sim2.platform.behavior_recovery import failure_block_recovered
from sim2.platform.instances.service import create_instance
from sim2.infra.storage.repositories.events import EventsRepository
from sim2.platform.runtime import Platform


WORLD = Path(__file__).parents[1] / "worlds" / "starter_village"


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(StreamHub, "POLL_SECONDS", 3600)
    db = create_instance(WORLD, "original", tmp_path)
    server = ControlHTTPServer(("127.0.0.1", 0), db)
    try:
        yield server
    finally:
        server.close_after_serve_forever()


def test_failed_or_foreign_restore_preserves_active_save(server):
    other = create_instance(WORLD, "another", server.runtime_root)
    with closing(Platform(other)) as platform:
        platform.snapshot(server.snapshots_root() / "another.sqlite3")
    foreign = server.snapshots_root() / "foreign.sqlite3"
    with closing(sqlite3.connect(foreign)) as connection:
        connection.execute("CREATE TABLE example (value INT)")

    server.control.inject("review.preserved", {})
    original = server.control.platform.tick_snapshot()
    listed = server.snapshot_list()["snapshots"]
    assert [(item["snapshot_id"], item["instance_id"]) for item in listed] == [("another", "another")]
    for name in ("another", "foreign"):
        rejected = server.snapshot_restore({"snapshot_id": name})
        assert rejected["status"] == "rejected"
        assert server.control.status()["status"] == "running"
        assert server.control.platform.tick_snapshot() == original
    assert server.control.audit()["events"][-1]["event_type"] == "review.preserved"


def test_restore_validates_runtime_configuration_before_replacing_active_save(server):
    store = server.control.platform.store
    snapshot = server.snapshots_root() / "invalid-rules.sqlite3"
    server.control.snapshot(snapshot)
    with closing(sqlite3.connect(snapshot)) as connection, connection:
        connection.execute(
            "UPDATE instance_meta SET value=json_set(value, '$.condition_aliases', 42) WHERE key='rules'",
        )
    revision = store.repositories.metadata.world_revision()
    result = server.snapshot_restore({"snapshot_id": snapshot.stem})
    assert result["status"] == "rejected"
    assert "invalid runtime configuration" in result["message"]
    assert store.repositories.metadata.world_revision() == revision
    assert server.control.status()["status"] == "running"


def test_restore_rejects_retired_format_before_replacing_active_save(server):
    snapshot = server.snapshots_root() / "retired.sqlite3"
    server.control.snapshot(snapshot)
    with closing(sqlite3.connect(snapshot)) as connection:
        connection.execute("PRAGMA user_version = 0")
    original = server.control.platform.tick_snapshot()

    result = server.snapshot_restore({"snapshot_id": snapshot.stem})

    assert result["status"] == "rejected" and "Unsupported Sim2 save format 0" in result["message"]
    assert server.control.platform.tick_snapshot() == original


def test_restore_resets_live_and_reconnecting_event_streams(server):
    hub = server.stream
    saved = server.snapshot_create({"label": "opening"})["snapshot_id"]
    store = server.control.platform.store
    subscriber = hub.subscribe("observer", "", 0)
    subscriber.queue.get_nowait()
    for _ in range(4):
        server.control.inject("review.discarded", {})
    hub._poll_once()
    cursor = subscriber.queue.get_nowait()["cursor"]
    previous_event = hub._after_event
    previous_revision = store.repositories.metadata.world_revision()
    assert server.snapshot_restore({"snapshot_id": saved})["status"] == "ok"
    assert subscriber.queue.get_nowait()["type"] == "world.restored"
    assert store.repositories.metadata.world_revision() > previous_revision
    server.control.inject("review.restored", {})
    hub._poll_once()
    delivered = subscriber.queue.get_nowait()
    assert delivered["event_id"] < previous_event
    assert [item["event_type"] for item in delivered["data"]["events"]] == ["review.restored"]

    reconnect = hub.subscribe("observer", "", cursor)
    assert reconnect.queue.get_nowait()["type"] == "ready"
    assert reconnect.queue.get_nowait()["type"] == "stream.reset"


def test_ready_does_not_acknowledge_replay_and_live_delivery_stays_ordered(server):
    hub = server.stream
    for index in range(4):
        hub.publish("timeline", {"index": index})
    subscriber = hub.subscribe("observer", "", 1)
    hub.publish("timeline", {"index": 4})
    transport = SimpleNamespace(wfile=io.BytesIO())
    assert _emit(transport, subscriber.queue.get_nowait())
    assert b"id:" not in transport.wfile.getvalue()
    assert [subscriber.queue.get_nowait()["cursor"] for _ in range(4)] == [2, 3, 4, 5]


def test_switch_can_cancel_manual_wait_without_lock_inversion(server, monkeypatch):
    create_instance(WORLD, "another", server.runtime_root)
    chunk_ready, allow_chunk = Event(), Event()
    status = server.runtime_status
    chunk = server.advance_player_chunk

    def checked_status():
        # The old order entered the server while still holding the task lock.
        assert not server.tasks._lock._is_owned()
        return status()

    def delayed_chunk(*args, **kwargs):
        chunk_ready.set()
        assert allow_chunk.wait(5)
        return chunk(*args, **kwargs)

    monkeypatch.setattr(server, "runtime_status", checked_status)
    monkeypatch.setattr(server, "advance_player_chunk", delayed_chunk)
    with ThreadPoolExecutor(max_workers=1) as pool:
        task = server.tasks.submit("lin_bo", minutes=1, provider="offline", instance_id=server.instance_id)
        try:
            assert chunk_ready.wait(5)
            switch = pool.submit(server.activate_instance, {"instance_id": "another"})
            assert switch.result(timeout=5)["status"] == "accepted"
        finally:
            allow_chunk.set()
        server.tasks._tasks[task["task_id"]].thread.join(timeout=5)
    assert server.tasks.get("lin_bo", task["task_id"]) is None
    assert server.activate_instance({"instance_id": "original"})["status"] == "accepted"
    assert server.tasks.get("lin_bo", task["task_id"])["state"] == "cancelled"
    assert server.control.status()["world_minute"] == 0


def test_restore_and_switch_wait_for_in_flight_manual_chunk(server, monkeypatch):
    create_instance(WORLD, "another", server.runtime_root)
    saved = server.snapshot_create({"label": "opening"})["snapshot_id"]
    started, release = Event(), Event()
    advance = server.runtime.advance_manual

    def blocked_advance(*args, **kwargs):
        started.set()
        assert release.wait(5)
        return advance(*args, **kwargs)

    monkeypatch.setattr(server.runtime, "advance_manual", blocked_advance)
    with ThreadPoolExecutor(max_workers=1) as pool:
        chunk = pool.submit(server.advance_player_chunk, "lin_bo", provider_name="offline", instance_id=server.instance_id)
        try:
            assert started.wait(5)
            assert server.activate_instance({"instance_id": "another"})["failed_check"] == "runtime_busy"
            assert server.snapshot_restore({"snapshot_id": saved})["failed_check"] == "runtime_busy"
        finally:
            release.set()
        assert chunk.result(timeout=5)["status"] == "accepted"
    assert server.snapshot_restore({"snapshot_id": saved})["status"] == "ok"
    assert server.activate_instance({"instance_id": "another"})["status"] == "accepted"


def test_failed_bootstrap_preserves_existing_directory_and_allows_retry(tmp_path, monkeypatch):
    directory = tmp_path / "instances" / "resume"
    directory.mkdir(parents=True)
    notes = directory / "notes.txt"
    notes.write_text("keep", encoding="utf-8")

    def fail(*args):
        raise RuntimeError("injected opening event error")

    with monkeypatch.context() as patch:
        patch.setattr(EventsRepository, "append_event", fail)
        with pytest.raises(RuntimeError, match="opening event"):
            create_instance(WORLD, "resume", tmp_path)
    assert list(directory.iterdir()) == [notes]
    assert notes.read_text(encoding="utf-8") == "keep"
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(create_instance, WORLD, "resume", tmp_path) for _ in range(2)]
    assert sum(attempt.exception() is None for attempt in attempts) == 1
    assert sum(isinstance(attempt.exception(), FileExistsError) for attempt in attempts) == 1
    with closing(Platform(directory / "world.sqlite3")) as platform:
        assert platform.status()["instance_id"] == "resume"


def test_cadence_and_event_identity_use_configured_instance_start(tmp_path):
    package = tmp_path / WORLD.name
    shutil.copytree(WORLD, package)
    manifest = package / "manifest.yaml"
    data = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    data["start_world_minute"] = 20160
    manifest.write_text(yaml.safe_dump(data), encoding="utf-8")
    with closing(Platform(create_instance(package, "later-start", tmp_path))) as platform:
        store = platform.store
        tasks = store.repositories.evolution.due_evolution_tasks(80000)
        assert {"daily_reflection", "weekly_innovation", "god_local", "god_structural"}.issubset(
            {task["task_type"] for task in tasks},
        )
        assert all(task["due_minute"] == 20160 + task["cadence_minutes"] for task in tasks)
        assert store.repositories.events.recent_events(limit=1)[0]["world_instance_id"] == "later-start"
        assert {event["data"]["world_instance_id"] for event in platform.export_audit()["events"]} == {"later-start"}


def test_recovery_uses_the_committed_failure_event_order(tmp_path):
    with closing(Platform(create_instance(WORLD, "recovery", tmp_path))) as platform:
        store = platform.store
        events = platform._services.events
        with store.transaction():
            events.append("resource.changed", "lin_bo", 5, {})
            failure = events.append("behavior.failed", "lin_bo", 5, {})
        block = {"failed_at": 5, "failed_event_id": failure}
        assert not failure_block_recovered(store, block)
        with store.transaction():
            events.append("resource.changed", "lin_bo", 5, {})
        assert failure_block_recovered(store, block)


@contextmanager
def reopened_server(db):
    server = ControlHTTPServer(("127.0.0.1", 0), db)
    try:
        yield server
    finally:
        server.close_after_serve_forever()


def test_browser_creation_retries_after_lost_response_and_restart(tmp_path):
    db = create_instance(WORLD, "browser-claim", tmp_path)
    with reopened_server(db) as first:
        body = {"name": "小雨", "origin_id": first.player_entry()["origins"][0]["id"], "resume_token": "ab" * 32}
        created = first.enter_player(body)
    with reopened_server(db) as reopened:
        retried = reopened.enter_player(body)
        assert retried["resumed"] and retried["player_id"] == created["player_id"]
        assert reopened.enter_player({**body, "resume_token": "cd" * 32})["failed_check"] == "player_limit"
        assert reopened.enter_player({"player_id": created["player_id"], "resume_token": body["resume_token"]})["resumed"]


def test_reopened_manual_wait_counts_committed_minutes_once(server, tmp_path):
    from sim2.api.v1.tasks import TaskRecord

    # Save the exact crash window between a tick commit and its progress receipt.
    snapshot = tmp_path / "restart.sqlite3"
    task = TaskRecord("task_crash", "lin_bo", server.instance_id, "offline", 4, server.world_generation)
    server.tasks._publish("task.progress", task)
    server.control.platform.step()
    server.control.snapshot(snapshot)
    with reopened_server(snapshot) as reopened:
        record = reopened.tasks.get("lin_bo", task.task_id)
        assert (record["stop_reason"], record["completed_minutes"]) == ("interrupted", 1)
        assert reopened.tasks.get("other", task.task_id) is None
        remaining = record["requested_minutes"] - record["completed_minutes"]
        follow = reopened.tasks.submit("lin_bo", minutes=remaining, provider="offline", instance_id=reopened.instance_id)
        reopened.tasks._tasks[follow["task_id"]].thread.join(timeout=10)
        assert reopened.tasks.get("lin_bo", follow["task_id"])["world_minute"] == 4


def test_lost_wait_reply_replays_completed_task_after_restart(tmp_path):
    db = create_instance(WORLD, "lost-wait", tmp_path)
    with reopened_server(db) as server:
        args = dict(minutes=2, provider="offline", instance_id=server.instance_id, request_key="same click")
        original = server.tasks.submit("lin_bo", **args)
        server.tasks._tasks[original["task_id"]].thread.join(timeout=10)
    with reopened_server(db) as server:
        replay = server.tasks.submit("lin_bo", **args)
        assert replay["task_id"] == original["task_id"]
        assert replay["state"] == "completed"
        assert server.player_state("lin_bo")["world_minute"] == 2
