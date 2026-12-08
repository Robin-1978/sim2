"""The same apprenticeship can follow a resident decision or a player's intervention."""

import json
from contextlib import closing
from pathlib import Path

import pytest

from sim2.bridge.director import run_director_turn
from sim2.bridge.agent import AgentBridge
from sim2.api.service import ControlService
from sim2.world.intents.models import BehaviorIntent
from test_gate_town import PLAYER, cash_total, finish, stage_inn_actor, start, town
from test_gate_town_development import MASTER, do

PUMP = "pump_sutao"


def events(town, kind):
    return town.platform.store.repositories.events.recent_events_by_types([kind], oldest_first=True)


def clock(town, minute):
    with town.platform.store.transaction():
        town.platform.store.repositories.metadata.set("world_minute", minute)


def begin_lesson(town):
    stage_inn_actor(town, PUMP, "water_court", rested=True)
    tick = town.platform._services["tick"]
    with town.platform.store.transaction():
        tick.set_world_property("water_stock", 40)
    assert do(town, "pump_first_filter", PUMP)["pump_first_shift"] == 1
    stage_inn_actor(town, PUMP, "old_workshop", rested=True)
    stage_inn_actor(town, MASTER, "old_workshop", rested=True)
    balance = town.platform.store.repositories.entities.get_agent(PUMP)["inventory"]["coin"]
    assert do(town, "book_pump_lesson", PUMP)["pump_lesson_escrow"] == 35
    booked, = events(town, "town.pump_lesson_booked")
    assert town.platform.store.repositories.entities.get_agent(PUMP)["inventory"]["coin"] == balance - 35
    return booked["world_minute"]


@pytest.mark.parametrize("path", ["endorse", "cart", "leave"])
def test_pump_lesson_branches_and_water_court_reunion(town, path):
    opening, = town.player_view(PLAYER)["encounters"]
    assert opening["place_id"] == "old_workshop" and opening["history"] == []
    booked = begin_lesson(town)
    active, = town.player_view(PLAYER)["encounters"]
    assert [(row["ref"], row["location"]) for row in active["choices"]] == [
        ("behavior:ask_pump_lesson_first", "old_workshop"), ("behavior:fund_cart_repair", "north_shed"),
    ]
    assert active["deadline"] == booked + 120
    assert town.platform.submit_behavior(BehaviorIntent.from_json(
        {"behavior_ref": "inspect_pump_batch"}, actor_id=PUMP,
    ))["status"] == "rejected"
    if path == "endorse":
        stage_inn_actor(town, PLAYER, "old_workshop")
        assert any(item["ref"] == "behavior:ask_pump_lesson_first" for item in town.player_view(PLAYER)["actions"])
        assert do(town, "ask_pump_lesson_first")["pump_endorser"] == PLAYER
        stage_inn_actor(town, PLAYER, "north_shed")
        assert town.player_act({"player_id": PLAYER, "behavior_ref": "behavior:fund_cart_repair"})["status"] == "rejected"
    elif path == "cart":
        stage_inn_actor(town, PLAYER, "north_shed")
        do(town, "fund_cart_repair")
        funded, = town.player_view(PLAYER)["encounters"]
        assert funded["place_id"] == "north_shed"
        assert funded["choices"] == []
        assert sum(item["mine"] for item in funded["history"]) == 1
        stage_inn_actor(town, PLAYER, "old_workshop")
        assert town.player_act({"player_id": PLAYER, "behavior_ref": "behavior:ask_pump_lesson_first"})["status"] == "rejected"
        do(town, "defer_pump_for_cart", MASTER)
        deferred, = events(town, "town.pump_lesson_deferred")
        clock(town, 480)

        class Director:
            def complete_json(self, *, system, context):
                assert "pump_cart_priority" in context and "苏陶" in context
                return {"gap_id": "pump_cart_priority", "target_cell": "social",
                        "source_event_id": deferred["event_id"], "objective": "车轴交工后核对苏陶能否学成",
                        "reason": "先等回执证明修车完成，再看苏陶能否验水。",
                        "player_choice": "没学过也能独立验水"}

        plan = run_director_turn(town.platform, Director(), 480)
        assert plan["status"] == "active"
        assert plan["mainline"]["source_event_id"] == deferred["event_id"]
        assert "留在旧站" in plan["mainline"]["player_choice"]
        assert "没学过" not in plan["mainline"]["player_choice"]
        assert do(town, "repair_shed_cart", MASTER)["shed_cart_repaired"] == 1
    if path == "leave":
        clock(town, booked + 120)
        late, = town.player_view(PLAYER)["encounters"]
        assert late["choices"] == []
        assert late["deadline"] is None
        assert not any(item["mine"] for item in late["history"])
    assert do(town, "demonstrate_pump", MASTER)["pump_lesson_stage"] == 2
    start(town, "practice_pump", PUMP)
    town.platform.step()
    assert cash_total(town) == 20000
    assert town.platform.interrupt_behavior(PUMP, "test interruption")["status"] == "cancelled"
    view = town.player_view(PLAYER)["world_properties"]
    assert (view["pump_lesson_escrow"], view["thermal_bench"], view["pump_lesson_stage"]) == (35, 1, 2)
    assert do(town, "practice_pump", PUMP)["pump_lesson_stage"] == 3
    qualified, = events(town, "town.pump_lesson_qualified")
    assert qualified["endorser_id"] == (PLAYER if path == "endorse" else "")
    if path == "cart":
        deferred, = events(town, "town.pump_lesson_deferred")
        repaired, = events(town, "town.cart_repaired")
        assert deferred["event_id"] < repaired["event_id"] < qualified["event_id"]

    stage_inn_actor(town, PUMP, "water_court", rested=True)
    with town.platform.store.transaction():
        town.platform._services["tick"].set_world_property("water_stock", 40)
    assert do(town, "prepare_pump_batch", PUMP)["pump_pending_water"] == 24
    assert town.player_view(PLAYER)["world_properties"]["water_stock"] == 40
    # Reopen through the normal service while inspection is in progress.
    start(town, "inspect_pump_batch", PUMP)
    stage_inn_actor(town, PLAYER, "water_court")
    database = Path(town.platform.store.connection.execute("PRAGMA database_list").fetchone()[2])
    with closing(ControlService(database)) as reopened:
        props = finish(reopened, PUMP)["world_properties"]
        assert (props["pump_pending_water"], props["water_stock"], props["pump_checked_by"]) == (0, 64, PUMP)
        assert cash_total(reopened) == 20000
        assert reopened.dialogue(PLAYER, PUMP, "people", "你和唐真约了什么？", offline=True)["reply"]["status"] == "completed"
        assert "亲手检完" in reopened.player_dialogue_history(PLAYER, PUMP)["exchanges"][-1]["message"]
        cleared, = events(reopened, "town.pump_batch_cleared")
        assert cleared["actor_id"] == PUMP
        reunion, = reopened.player_view(PLAYER)["encounters"]
        assert reunion["finished"] and reunion["place_id"] == "water_court"
        assert reunion["history"][-1]["id"] == cleared["event_id"]
        assert any(item["mine"] for item in reunion["history"]) == (path != "leave")
        if path == "endorse":
            assert "那天是你替我开的口" in reopened.player_dialogue_history(PLAYER, PUMP)["exchanges"][-1]["message"]
        platform = reopened.platform
        repo = platform.store.repositories
        for resident in (PUMP, MASTER):
            personal = repo.memory.list_memories(resident, limit=20)
            assert qualified["event_id"] in {item.get("source_event_id") for item in personal}
        assert cleared["event_id"] not in {
            item.get("source_event_id") for item in repo.memory.list_memories(MASTER, limit=20)
        }
        if path in {"endorse", "leave"}:
            stage_inn_actor(reopened, PUMP, "water_court", {"water": 2})
            question = "能匀我一份随身的水吗？"
            reply = reopened.dialogue(PLAYER, PUMP, "general", question)["reply"]
            assert reply["status"] == "completed"
            repeated = reopened.dialogue(PLAYER, PUMP, "general", question)["reply"]
            assert repeated["offer_id"] == reply["offer_id"]
            offer, = reopened.trade_offers(PLAYER)
            assert offer["offer_id"] == reply["offer_id"]
            assert offer["want"] == {"coin": 5 if path == "endorse" else 10}
            assert platform.accept_trade_offer(PLAYER, offer["offer_id"])["status"] == "accepted"
            assert repo.entities.get_agent(PUMP)["inventory"]["water"] == 1
            assert "offer_id" not in reopened.dialogue(PLAYER, PUMP, "general", question)["reply"]
            assert cash_total(reopened) == 20000
            stage_inn_actor(reopened, PUMP, "water_court", {"water": 2})
            request = platform.submit_dialogue(PLAYER, PUMP, "旧站工台", "能匀我一份随身的水吗？")
            assert request["status"] == "accepted"

            class RememberingTrader:
                def complete_json(self, *, system, context, tools=None, messages=None):
                    transcript = json.dumps(messages or [], ensure_ascii=False)
                    if "Archived personal memories" not in transcript and "agent_memory" not in transcript:
                        return {"tool_call": {"name": "recall_memory", "arguments": {"question": "有人代苏陶开口，唐真答应先把空工台留给这堂课"}}}
                    has_support = "town.pump_lesson_endorsed" in transcript and PLAYER in transcript
                    assert has_support == (path == "endorse")
                    return {"intent_type": "create_trade_offer", "recipient": "旅人",
                            "give": {"water": 1}, "want": {"coin": 5 if has_support else 10}}

            turn = AgentBridge(platform, RememberingTrader(), max_iterations=3).run(role="agent_decision", actor_id=PUMP)
            assert turn.result["status"] == "accepted", turn.result
            offer, = repo.social.list_trade_offers(PUMP)
            assert offer["want"] == {"coin": 5 if path == "endorse" else 10}
            assert platform.accept_trade_offer(PLAYER, offer["offer_id"])["status"] == "accepted"
            assert repo.entities.get_agent(PUMP)["inventory"]["water"] == 1
            assert cash_total(reopened) == 20000
        if path == "cart":
            clock(reopened, 959)
            reopened.platform.step()
            plan = reopened.platform.store.repositories.metadata.get("last_completed_season_plan", {})
            assert plan["use_event_ids"] == [repaired["event_id"], qualified["event_id"], cleared["event_id"]]
        assert reopened.platform.submit_behavior(BehaviorIntent.from_json(
            {"behavior_ref": "inspect_pump_batch"}, actor_id=PUMP,
        ))["status"] == "rejected"
        clock(reopened, 1440)
        visits = reopened.player_view(PLAYER)["return_visits"]
        assert [visit["event_id"] for visit in visits] == ([qualified["event_id"]] if path == "endorse" else [])


def test_expired_lesson_refunds_once_and_empty_wallet_cannot_book(town):
    booked = begin_lesson(town)
    clock(town, booked + 1440)
    overdue, = town.player_view(PLAYER)["encounters"]
    assert overdue["headline"] == "约定的时间过了" and not overdue["finished"]
    assert do(town, "reclaim_pump_fee", PUMP)["pump_lesson_stage"] == 5
    assert town.platform.submit_behavior(BehaviorIntent.from_json(
        {"behavior_ref": "reclaim_pump_fee"}, actor_id=PUMP,
    ))["status"] == "rejected"
    refunded, = events(town, "town.pump_lesson_refunded")
    closed, = town.player_view(PLAYER)["encounters"]
    assert closed["finished"] and closed["history"][-1]["id"] == refunded["event_id"]
    assert refunded["refunded"] == 35
    assert cash_total(town) == 20000
    with town.platform.store.transaction():
        tick = town.platform._services["tick"]
        tick.set_world_property("pump_lesson_stage", 0)
    stage_inn_actor(town, PUMP, "old_workshop", {"coin": 134})
    assert town.platform.submit_behavior(BehaviorIntent.from_json(
        {"behavior_ref": "book_pump_lesson"}, actor_id=PUMP,
    ))["status"] == "rejected"
    assert len(events(town, "town.pump_lesson_booked")) == 1


def test_encounter_connects_only_roles_with_bound_public_evidence(town):
    begin_lesson(town)
    booked, = events(town, "town.pump_lesson_booked")
    platform = town.platform
    repo = platform.store.repositories
    clock(town, 60)
    with platform.store.transaction():
        repo.events.append_event("town.thermal_knowledge", "workshop_master", 60, {
            "location_id": "old_workshop", "summary": "新桶的试烧记录",
        })
        repo.events.append_event("town.pump_batch_cleared", PUMP, 60, {
            "target_id": PUMP, "location_id": "water_court", "summary": "内部试读", "audience": [PUMP],
        })
        plan = {
            "plan_id": "plan:60:place", "target_cell": "place", "baseline": 0,
            "created_minute": 60, "expires_minute": 1500, "status": "active",
            "reason": "旧站缺少公开候工地点。", "event_cursor": booked["event_id"],
            "mainline": {
                "source_event_id": booked["event_id"], "gap_id": "pump_cart_priority",
                "objective": "苏陶会等到唐真示范吗？", "player_choice": "留在旧站等待，或先去办自己的事",
            },
        }
        repo.metadata.set("season_plan", plan)
        repo.metadata.set("season_plan_history", {plan["plan_id"]: plan})
        god_event = repo.events.append_event("entity.created", "god", 60, {
            "entity_id": "old_station_waiting_eave", "entity_type": "location",
            "location_id": "old_workshop", "source_event_id": booked["event_id"],
            "summary": "旧站候工檐", "routes": ["old_workshop"], "public": True,
        })
        story_event = repo.events.append_event("story.beat.activated", "story", 60, {
            "beat_id": "emergent:old-station-wait", "direction_id": plan["plan_id"],
            "source_event_id": booked["event_id"], "title": "旧站仍在等工台",
            "summary": "苏陶托了学费，等唐真示范。", "audience": [], "visibility": "public",
        })

    encounter, = town.player_view(PLAYER)["encounters"]
    assert not encounter["finished"]
    assert [row["id"] for row in encounter["directions"]] == [plan["plan_id"]]
    assert {row["role"]: row["id"] for row in encounter["changes"]} == {
        "god": god_event, "story": story_event,
    }
    assert [row["id"] for row in encounter["history"]] == [booked["event_id"]]
