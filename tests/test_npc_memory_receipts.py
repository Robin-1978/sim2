from contextlib import closing
from pathlib import Path

import pytest

from sim2.platform.memory.reflection import daily_reflection_evidence
from sim2.platform.instances.service import create_instance
from sim2.platform.runtime import Platform

WORLDS = Path(__file__).parents[1] / "worlds"


def test_listening_cannot_reveal_private_or_unlocated_events(tmp_path):
    with closing(Platform(create_instance(WORLDS / "gate_town", "private-sound", tmp_path))) as platform:
        repo = platform.store.repositories
        actor = "pump_sutao"
        local = repo.entities.get_agent(actor)["initial_state"]["location_id"]
        kind = "town.cart_repaired"
        with platform.store.transaction():
            repo.events.append_event(kind, "workshop_master", 1, {"location_id": local, "summary": "车轴已交工"})
            repo.events.append_event(kind, "workshop_master", 2, {"summary": "不在现场"})
            repo.events.append_event(kind, "workshop_master", 3, {"location_id": local, "summary": "只给白砾", "audience": ["freight_broker"], "target_id": actor})
            repo.events.append_event(kind, "workshop_master", 4, {"location_id": local, "summary": "直接通知苏陶", "audience": [actor]})
            repo.events.append_event("trade.completed", "workshop_master", 5, {"location_id": local, "summary": "私人交易"})
        assert [row["summary"] for row in platform.perception.listen(actor)["events"]] == ["直接通知苏陶", "车轴已交工"]
        assert not platform.perception.listen("no_such_resident")["events"]


def test_recipient_reflects_and_dialogue_cannot_verify_a_payment(tmp_path):
    with closing(Platform(create_instance(WORLDS / "starter_village", "receipt-proof", tmp_path))) as platform:
        repo = platform.store.repositories
        resident = "fei_lan"
        with platform.store.transaction():
            old = repo.events.append_event("behavior.completed", resident, 0, {"result": "Inspected the gate."})
            repo.metadata.set(f"reflection_evidence:{resident}", old)
            event = repo.events.append_event("dialogue.completed", "yu_ge", 1, {"target_id": resident, "message": "It is raining."})
            private = repo.events.append_event("research.completed", "yu_ge", 1, {"summary": "Private research."})
            verified = repo.events.append_event("research.completed", "yu_ge", 1, {
                "audience": [resident], "summary": "Inspected a water sample.", "units": 1,
            })
        assert daily_reflection_evidence(platform.store, resident)[1:] == (verified, True)
        view = platform.decision_view(resident, role="agent_reflection")
        assert event in {item["event_id"] for item in view["recent_actions"]}
        wrong = platform.submit_experience(resident, f"event:{event}", "Received seven coins.", 0.99, "confirmed")
        assert wrong["failed_check"] == "claim_evidence"
        hidden = platform.submit_experience(resident, f"event:{private}", "Private research.", 0.99, "confirmed")
        assert hidden["failed_check"] == "claim_evidence"
        actual = platform.submit_experience(resident, f"event:{verified}", "Received seven coins.", 0.99, "confirmed")
        assert actual["status"] == "accepted"
        retained, = repo.memory.list_memories(resident)
        assert retained["summary"] == "Inspected a water sample."
        assert retained["receipt"]["units"] == 1
        with platform.store.transaction():
            repo.memory.put_memory(resident, "experience", {
                "summary": "Old claim of payment.", "claim_status": "confirmed", "source_event_id": event,
            })
        legacy = next(item for item in repo.memory.list_memories(resident) if item["summary"] == "Old claim of payment.")
        assert legacy["claim_status"] == "inferred"


def test_countered_and_finished_trade_memories_follow_live_status(tmp_path):
    with closing(Platform(create_instance(WORLDS / "starter_village", "memory-orders", tmp_path))) as platform:
        repo = platform.store.repositories
        platform.memory.similarity.embedding_retrieval_threshold = 0.99
        platform.memory.similarity.retrieval_threshold = 0.99
        offerer, recipient = "fei_lan", "yu_ge"
        with platform.store.transaction():
            repo.social.put_trade_offer("old", offerer, recipient, {"grain": 1}, {"water": 1}, 0)
            for person in (offerer, recipient):
                repo.memory.put_memory(person, "trade_offer", {"offer_id": "old", "summary": "water for grain", "pending_decision": True})
        assert repo.memory.list_memories(recipient)[0]["pending_decision"]
        assert not repo.memory.list_memories(offerer)[0]["pending_decision"]
        assert platform.memory.retrieve(recipient, query="zebra zebra", limit=1)
        with platform.store.transaction():
            repo.social.finish_trade_offer("old", "countered", 1, {})
            repo.social.put_trade_offer("new", recipient, offerer, {"water": 2}, {"grain": 1}, 1, parent_offer_id="old")
            repo.memory.put_memory(offerer, "trade_offer", {"offer_id": "new", "summary": "two for one"})
        assert not platform.memory.retrieve(recipient, query="zebra zebra", limit=1)
        assert platform.memory.retrieve(offerer, query="zebra zebra", limit=1)[0]["offer_id"] == "new"
        with platform.store.transaction():
            repo.social.finish_trade_offer("new", "completed", 2, {})
        historical = {item["offer_id"]: item for item in repo.memory.list_memories(offerer)}
        assert all(not item["pending_decision"] for item in historical.values())
        assert historical["old"]["trade_status"] == "countered"
        assert historical["new"]["trade_status"] == "completed"
        assert not platform.memory.retrieve(offerer, query="zebra zebra", limit=1)


def test_overflow_keeps_original_low_rank_evidence_recallable(tmp_path):
    database = create_instance(WORLDS / "starter_village", "long-memory", tmp_path)
    actor = "fei_lan"
    with closing(Platform(database)) as platform:
        repo = platform.store.repositories
        with platform.store.transaction():
            rules = repo.metadata.rules()
            repo.metadata.set("rules", {**rules, "memory_quality": {**rules.get("memory_quality", {}), "active_limit": 0}})
            original = repo.memory.put_memory(actor, "testimony", {
                "message": "翡翠闸门的独有承诺", "importance": 0.1,
                "claim_status": "reported", "source_type": "testimony", "source_event_id": 17,
            })
            for index in range(1099):
                repo.memory.put_memory(actor, "experience", {"summary": f"Patrol {index}.", "importance": 0.9})
        result = platform.memory.forget(actor, maximum=64)
        assert result["archived"] == 1036
        assert len(repo.memory.list_memories(actor, limit=1000)) == 64
    with closing(Platform(database)) as platform:
        platform.memory.similarity.embedding_retrieval_threshold = 0.0
        platform.memory.similarity.retrieval_threshold = 0.0
        matches = platform.memory.recall(actor, "翡翠闸门", limit=1)["memories"]
        assert [(row["id"], row["claim_status"], row["source_event_id"]) for row in matches] == [(original, "reported", 17)]
        assert not platform.memory.recall("yu_ge", "翡翠闸门")["memories"]


def test_receipt_memory_is_atomic_and_uses_the_configured_active_limit(tmp_path):
    with closing(Platform(create_instance(WORLDS / "gate_town", "receipt-transaction", tmp_path))) as platform:
        store = platform.store
        repo = store.repositories
        source = platform._services["events"]
        actor, student, master = "freight_broker", "pump_sutao", "workshop_master"
        kind = "town.pump_lesson_endorsed"
        payload = {"student_id": student, "target_id": master, "summary": "白砾替苏陶说话"}
        with pytest.raises(RuntimeError, match="rollback"):
            with store.transaction():
                source.publish(kind, actor, 0, payload)
                raise RuntimeError("rollback")
        assert not repo.events.recent_events_by_types([kind])
        assert not repo.memory.list_memories(student)

        with store.transaction():
            rules = repo.metadata.rules()
            repo.metadata.set("rules", {**rules, "memory_quality": {**rules["memory_quality"], "active_limit": 2}})
            for minute in range(3):
                source.publish(kind, actor, minute, {**payload, "audience": [student]})
        assert len(repo.memory.list_memories(student)) == 2
        archived, = repo.memory.list_memories(student, archived=True)
        assert archived["source_event_type"] == kind
        assert not repo.memory.list_memories(master)
        assert not repo.events.recent_events_by_types([kind], participant_id=master)
        result = platform.submit_experience(master, f"event:{archived['source_event_id']}", "我已答应", 1, "confirmed")
        assert result["failed_check"] == "claim_evidence"
