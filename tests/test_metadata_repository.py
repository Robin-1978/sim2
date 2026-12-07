from __future__ import annotations

from sim2.infra.storage.store import WorldStore


def test_metadata_repository_owns_instance_metadata(tmp_path):
    store = WorldStore(tmp_path / "world.sqlite3")
    try:
        assert not hasattr(store, "get_meta")
        assert not hasattr(store, "set_meta")
        assert store.repositories.metadata.world_id() == ""
        assert store.repositories.metadata.world_minute() == 0

        with store.transaction():
            store.repositories.metadata.set("world_id", "test-world")
            store.repositories.metadata.set("world_minute", "12")
            store.repositories.metadata.set("rules", {"needs": [{"id": "focus"}]})

        assert store.repositories.metadata.world_id() == "test-world"
        assert store.repositories.metadata.world_minute() == 12
        assert store.repositories.metadata.rules() == {"needs": [{"id": "focus"}]}
    finally:
        store.close()


def test_metadata_write_rolls_back_with_the_unit_of_work(tmp_path):
    store = WorldStore(tmp_path / "world.sqlite3")
    try:
        try:
            with store.transaction():
                store.repositories.metadata.set("world_minute", 99)
                raise RuntimeError("rollback")
        except RuntimeError:
            pass
        assert store.repositories.metadata.world_minute() == 0
    finally:
        store.close()



def test_selected_config_fields_follow_the_transaction_and_are_safe_to_mutate(tmp_path):
    import sqlite3

    import pytest

    store = WorldStore(tmp_path / "world.sqlite3")
    try:
        meta = store.repositories.metadata
        assert meta.config_fields("rules", "travel") == {}
        with store.transaction():
            meta.set("rules", {"travel": {"speed": 1}, "legacy": None})
        read = meta.config_fields("rules", "travel", "legacy", "missing")
        assert read == {"travel": {"speed": 1}, "legacy": None}
        read["travel"]["speed"] = 2
        assert meta.config_fields("rules", "travel") == {"travel": {"speed": 1}}
        with pytest.raises(RuntimeError):
            with store.transaction():
                meta.set("rules", {"travel": {"speed": 3}})
                assert meta.config_fields("rules", "travel") == {"travel": {"speed": 3}}
                raise RuntimeError("rollback")
        assert meta.config_fields("rules", "travel") == {"travel": {"speed": 1}}
        other = sqlite3.connect(store.db_path)
        try:
            with other:
                other.execute("UPDATE instance_meta SET value=? WHERE key='rules'", ('{"travel":{"speed":4}}',))
        finally:
            other.close()
        assert meta.config_fields("rules", "travel") == {"travel": {"speed": 4}}
    finally:
        store.close()
