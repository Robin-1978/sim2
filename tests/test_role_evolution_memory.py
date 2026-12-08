from __future__ import annotations

from contextlib import closing
from pathlib import Path

from sim2.platform.instances.service import create_instance
from sim2.platform.runtime import Platform


def _town(tmp_path: Path, instance: str) -> Platform:
    return Platform(create_instance(Path(__file__).parents[1] / "worlds" / "three_lanterns_town", instance, tmp_path / "runtime"))


def test_story_and_god_keep_bounded_role_memories(tmp_path: Path):
    platform = _town(tmp_path, "role-memory")
    try:
        source_event = platform.store.repositories.events.append_event(
            "research.completed", "luo_shan", 10,
            {"source_id": "boundary_stone", "fact": "The boundary inscription was verified.", "story_source": True},
        )
        story = platform.submit_story_beat("story", {
            "beat": "记录界碑研究结果并决定下一步核验",
            "summary": "界碑读数已核实，下一步核对北岗刻文。",
            "fact": "The boundary inscription was verified.",
            "goal_hint": "Continue the configured boundary research.",
            "audience": ["罗杉", "韩秋"],
        }, source_event_ids=[source_event])
        assert story["status"] == "accepted"
        god = platform.submit_entity_proposal("god", {
            "entity_type": "document",
            "entity_id": "role_memory_source",
            "name": "后续核验记录",
            "description": "A role-memory test source.",
            "location_id": "north_watch",
            "state": {
                "research_discoveries": [{"id": "role_memory_fact", "fact": "The later record confirms the same boundary."}],
                "research_assignees": ["罗杉"],
            },
        })
        assert god["status"] == "accepted"
        counts = {
            role: platform.store.connection.execute("SELECT COUNT(*) AS n FROM memory_item WHERE agent_id=?", (role,)).fetchone()["n"]
            for role in ("story", "god")
        }
        assert counts["story"] == 1
        assert counts["god"] == 1
        story_view = platform.view.build_decision_view("story", role="story", source_event_id=source_event)
        god_view = platform.view.build_decision_view("god", role="god")
        assert story_view["long_term_memories"]
        assert god_view["long_term_memories"]
        assert "world_signals" in god_view["world_trends"]
        assert set(god_view["world_trends"]["world_signals"]) >= {"uncertainty", "disorder", "coherence", "novelty"}
    finally:
        platform.close()


def test_role_memory_write_is_idempotent(tmp_path: Path):
    platform = _town(tmp_path, "role-memory-idempotent")
    try:
        memory = platform.store.repositories.memory
        first = memory.remember_role("god", "diagnosis", {"summary": "A bounded diagnosis."}, memory_key="god:test:1", source_event_id=1)
        second = memory.remember_role("god", "diagnosis", {"summary": "A different retry wording."}, memory_key="god:test:1", source_event_id=2)
        assert first == second
        assert platform.store.connection.execute("SELECT COUNT(*) AS n FROM memory_item WHERE agent_id='god'").fetchone()["n"] == 1
    finally:
        platform.close()


def test_configured_narrator_owns_its_story_and_retains_closed_history(tmp_path: Path):
    world = Path(__file__).parents[1] / "worlds" / "riverbend_market"
    with closing(Platform(create_instance(world, "market-chronicle", tmp_path))) as platform:
        repo = platform.store.repositories
        config = platform.evolution_config()
        roles = config["agent_roles"]
        role = "market_chronicle"
        roles[role] = roles.pop("story")
        roles[role]["task_tools"] = {"review_only": ["wait"]}
        with platform.store.transaction():
            repo.metadata.set("evolution", config)
        source = platform.inject_event("shop.ready", {"summary": "A shop reached its stocking target."})["event_id"]
        proposal = {"beat": "一家店备好了"}
        assert repo.entities.get_agent("ashi")
        for actor, kwargs in [
            ("ashi", {}),
            (role, {"origin_role": "god"}),
            (role, {"origin_role": role, "task_type": "review_only"}),
        ]:
            result = platform.submit_story_beat(actor, proposal, source_event_ids=[source], **kwargs)
            assert (result["status"], result["failed_check"]) == ("rejected", "story_authority")
        assert not repo.metadata.get("story_state", {})

        repo.memory.remember_role(role, "story_thread", {
            "beat_id": "shop_ready", "status": "completed", "summary": "The previous shop prepared its goods.",
        }, memory_key="previous_shop")
        result = platform.submit_story_beat(role, proposal, source_event_ids=[source], origin_role=role)
        assert result["status"] == "accepted", result
        assert repo.metadata.get("story_state")["shop_ready"]["actor_id"] == role
        assert {item["status"] for item in repo.memory.list_memories(role)} == {"completed", "active"}

        with platform.store.transaction():
            repo.metadata.set("world_minute", 719)
        platform.step()
        assert repo.metadata.get("story_state")["shop_ready"]["status"] == "expired"
        assert {item["status"] for item in repo.memory.list_memories(role)} == {"completed", "expired"}
