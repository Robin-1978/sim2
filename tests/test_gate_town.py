from __future__ import annotations

from contextlib import closing
from pathlib import Path

import httpx
import pytest

from sim2.api.catalog import bundled_world_catalog
from sim2.api.runtime_supervisor import RuntimeSupervisor
from sim2.api.service import ControlService
from sim2.bootstrap.service import create_instance, validate_config
from sim2.intents.models import BehaviorIntent
from sim2.llm.config import ProviderConfig
from sim2.llm.gateway import OpenAICompatibleProvider
from sim2.llm.request_budget import ModelRequestBudgetExhausted, model_request, model_request_available
from sim2.simulation.runner import SimulationRunner
from sim2.world.market import market_quote
from sim2.world.navigation import route_minutes
from worlds import world_path


WORLD = world_path("gate_town")
PLAYER = "hero"


@pytest.fixture
def town(tmp_path: Path):
    database = create_instance(WORLD, "town-test", tmp_path)
    with closing(ControlService(database)) as service:
        assert service.enter_player(PLAYER, "entrepreneur", "旅人")["status"] == "accepted"
        yield service


def cash_total(service: ControlService) -> float:
    repositories = service.platform.store.repositories
    currency = repositories.metadata.get("rules")["currency"]
    accounts = set(currency["accounts"])
    item = currency["item"]
    world = repositories.metadata.get("world_properties")
    total = sum(world[key] for key in accounts)
    for person in repositories.entities.list_agents():
        total += person.get("inventory", {}).get(item, 0)
        for row in person["initial_state"].get("active_action_reservation", []):
            world_cash = row["scope"] == "world" and row["key"] in accounts
            wallet_cash = row["scope"] == "agent" and row["key"] == item
            if world_cash or wallet_cash:
                total += row["amount"]
    return total


def start(service: ControlService, behavior: str, actor: str = PLAYER) -> dict:
    if actor != PLAYER:
        intent = BehaviorIntent.from_json({"behavior_ref": behavior}, actor_id=actor)
        result = service.platform.submit_behavior(intent)
    else:
        result = service.player_act({"player_id": actor, "behavior_ref": f"behavior:{behavior}"})
    assert result["status"] == "accepted", result
    return result


def finish(service: ControlService, actor: str = PLAYER, *, maximum: int = 150) -> dict:
    entities = service.platform.store.repositories.entities
    for _ in range(maximum):
        person = entities.get_agent(actor)
        if not person["initial_state"].get("active_behavior_id"):
            assert person["initial_state"]["last_platform_result"]["status"] == "completed", person["initial_state"]
            return service.player_view(PLAYER)
        service.platform.step()
        assert cash_total(service) == 20000
    pytest.fail(f"{actor} is still working after {maximum} minutes")


def test_gate_town_is_a_bundled_world_with_all_starting_choices(town: ControlService) -> None:
    assert validate_config(WORLD)["valid"]
    assert any(row["id"] == "gate_town" for row in bundled_world_catalog())
    people = town.platform.store.repositories.entities.list_agents()
    assert len(people) == 27
    assert sum(person.get("controller") == "llm" for person in people) == 4
    view = town.player_view(PLAYER)
    assert len(view["map"]["nodes"]) == 11
    assert any(row["place"] == "水庭公仓" and row["count"] >= 1 for row in view["city_watch"]["districts"])
    assert view["goals"][0]["id"] == "choose_business"
    assert view["goals"][0]["ready_behavior_refs"] == [
        "behavior:start_food", "behavior:start_freight", "behavior:open_inn",
    ]
    assert cash_total(town) == 20000


def test_daily_model_quota_counts_http_retries_and_keeps_player_quota_separate(town, monkeypatch):
    store = town.platform.store
    provider = OpenAICompatibleProvider(ProviderConfig(
        "test", "openai_compatible", "https://example.invalid", "test-model",
        max_retries=5, retry_backoff_seconds=0,
    ))
    requests = []

    def unavailable(url, **kwargs):
        requests.append(url)
        return httpx.Response(503, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", unavailable)
    with pytest.raises(ModelRequestBudgetExhausted), model_request(store, "god", "god_structural"):
        provider.complete_json(system="test", context="test")
    assert len(requests) == 3
    assert not model_request_available(store, "god", "god_structural")
    for _ in range(12):
        with model_request(store, "agent_reflection", "daily_reflection"):
            pass
    assert not model_request_available(store, "agent_decision", "instant:dialogue.completed")
    assert model_request_available(store, "agent_decision", "instant:player_dialogue.completed")
    for _ in range(6):
        with model_request(store, "story", "event:town.shortage"):
            pass
    assert not model_request_available(store, "story", "event:town.shortage")
    assert store.repositories.metadata.get("model_request_usage")["counts"] == {
        "god": 3, "resident": 12, "story": 4, "emergency": 2,
    }
    with store.transaction():
        store.repositories.metadata.set("world_minute", 1440)
    assert model_request_available(store, "god", "god_structural")
    assert model_request_available(store, "story", "event:town.shortage")


def test_manual_world_runs_offline_until_a_provider_is_selected(town):
    selections = []

    def load(name):
        selections.append(name)
        raise ValueError("Test provider is unavailable")

    runtime = RuntimeSupervisor(town, provider_factory=load)
    assert runtime.status()["manual_model_opt_in"] is True
    assert runtime.advance_manual(1)["report"]["end_minute"] == 1
    assert selections == []
    assert runtime.advance_manual(1, provider_name="remote")["report"]["end_minute"] == 2
    assert selections == ["remote"]
    assert runtime.advance_manual(1, provider_name="offline")["report"]["end_minute"] == 3
    assert selections == ["remote"]


def test_signal_cannot_stand_in_for_a_generated_enforceable_rule(town):
    result = town.platform.submit_world_change("god", {
        "change_type": "rule", "summary": "Reserve the opening advance.",
        "scope": "meal advance", "rule": {
            "id": "fake_money_rule", "condition": "world.first_food == 1",
            "effect": {"type": "signal", "event": "town_rule.unfunded"},
        },
    }, origin_role="god")
    assert result["status"] == "rejected"
    assert result["failed_check"] == "rule_effect_unenforced"
    balance = town.platform.submit_world_change("town_steward", {
        "change_type": "world_property", "summary": "Put money into the town ledger.",
        "scope": "town ledger", "property": "public_cash", "value": 10000,
    })
    assert balance["failed_check"] == "cash_account_settlement_required"
    assert cash_total(town) == 20000


def test_generated_action_cannot_release_a_paid_cargo_slot(town):
    result = town.platform.submit_definition_proposal("god", {
        "definition_type": "action", "name": "装货时直接增加货位",
        "definition": {
            "verb": "trade", "duration": {"minutes": 4}, "preconditions": ["actor.alive"],
            "effects": [{"type": "world_property_delta", "property": "freight_slots", "delta": 1}],
            "success": {"condition": "actor.alive", "result": "released"},
            "failure": {"condition": "actor.incapacitated", "result": "failed"},
        },
    })
    assert result["status"] == "rejected", result
    assert any("protected" in issue and "freight_slots" in issue for issue in result["errors"])


@pytest.mark.parametrize(("behavior", "flag", "coin", "event"), [
    ("start_food", "first_food", 620, "food_delivered"),
    ("start_freight", "first_freight", 700, "ore_delivered"),
])
def test_opening_jobs_deliver_goods_and_conserve_funds(
    town: ControlService, behavior: str, flag: str, coin: int, event: str,
) -> None:
    start(town, behavior)
    view = finish(town)
    assert view["world_properties"][flag] == 1
    assert view["inventory"]["coin"] == coin
    assert len(town.platform.store.repositories.events.recent_events_by_types([f"town.{event}"], limit=10)) == 1
    assert town.player_act({"player_id": PLAYER, "behavior_ref": f"behavior:{behavior}"})["status"] == "rejected"


def test_kitchen_recognizes_the_players_own_receipt_on_a_return_visit(town):
    cook = "cook_xunlian"
    store = town.platform.store
    with store.transaction():
        store.repositories.events.append_event("town.food_delivered", cook, 0, {
            "location_id": "river_kitchen", "action_id": "serve_first", "summary": "另一笔饭款已经结清。",
        })

    def visit(location_id):
        assert town.player_act({"player_id": PLAYER, "behavior_ref": "behavior:travel",
                                "parameters": {"location_id": location_id}})["status"] == "accepted"
        return finish(town)

    def ask_about_the_basket():
        assert town.dialogue(PLAYER, cook, "first_basket", "那六份预订呢？")["reply"]["status"] == "completed"
        return town.player_dialogue_history(PLAYER, cook)["exchanges"][-1]["message"]

    assert not visit("river_kitchen")["street_scene"]["reaction"]
    assert "留给早班" in ask_about_the_basket()
    start(town, "start_food")
    paid = finish(town)["street_scene"]["reaction"]
    assert "结进了你的钱袋" in paid["text"]
    assert not visit("gate_square")["street_scene"]["reaction"]
    assert visit("river_kitchen")["street_scene"]["reaction"] == paid
    assert "首炉收条上写的是你的名字" in ask_about_the_basket()


def test_key_residents_answer_known_questions_offline_without_replaying_them(town):
    assert town.player_act({"player_id": PLAYER, "behavior_ref": "behavior:travel",
                            "parameters": {"location_id": "water_court"}})["status"] == "accepted"
    finish(town)
    questions = town.player_view(PLAYER)["nearby_participants"]
    steward = next(row for row in questions if row["id"] == "town_steward")
    assert steward["controller"] == "llm"
    assert any(item["id"] == "field_water" for item in steward["topics"])
    result = town.dialogue(PLAYER, steward["id"], "field_water", "药圃的水怎么安排？", offline=True)
    assert result["reply"]["status"] == "completed"
    assert "井水先留给喝水的人" in town.player_dialogue_history(PLAYER, steward["id"])["exchanges"][-1]["message"]

    class RecordingProvider:
        calls = 0

        def complete_json(self, **_):
            self.calls += 1
            return {"intent_type": "wait"}

    provider = RecordingProvider()
    runner = SimulationRunner(town.platform, {"agent_decision": provider})
    runner.resolve_pending_interactions()
    assert provider.calls == 0
    assert "reply" not in town.dialogue(PLAYER, steward["id"], "field_water", "药圃的水怎么安排？")
    runner.resolve_pending_interactions()
    assert provider.calls == 1


def test_inn_clears_only_when_both_customers_actually_arrive(town: ControlService) -> None:
    start(town, "open_inn")
    assert finish(town)["inventory"]["coin"] == 420
    assert town.player_act({"player_id": PLAYER, "behavior_ref": "behavior:close_first_stay"})["status"] == "rejected"
    store = town.platform.store
    with store.transaction():
        store.repositories.metadata.set("world_minute", 640)
    assert town.platform.run(70, providers={}).end_minute == 710
    view = town.player_view(PLAYER)
    assert view["world_properties"]["guest_deposits"] == 2
    assert view["world_properties"]["holding_inn_cash"] == 190
    start(town, "close_first_stay")
    assert finish(town)["inventory"]["coin"] == 610
    assert cash_total(town) == 20000


def test_expired_inn_reservations_refund_guests_and_release_beds(town: ControlService) -> None:
    start(town, "open_inn")
    finish(town)
    store = town.platform.store
    with store.transaction():
        store.repositories.metadata.set("world_minute", 1439)
    town.platform.step()
    start(town, "close_late_stay")
    view = finish(town)
    assert view["inventory"]["coin"] == 420
    assert view["world_properties"]["inn_beds"] == 2
    assert view["world_properties"]["reed_guest_funds"] == view["world_properties"]["bay_guest_funds"] == 0


def test_inn_operates_after_opening_and_keeps_a_guests_original_rate(town):
    store = town.platform.store
    with store.transaction():
        store.repositories.metadata.set("world_minute", 1439)
    town.platform.step()
    for key in ("lease_inn", "inn_offer_budget", "hire_inn_host", "stock_inn"):
        start(town, key)
        view = finish(town)
    assert view["world_properties"]["inn_beds"] == 2
    assert view["inventory"]["coin"] == 510
    assert not view["holding_reports"]["inn"]["receipts"]
    assert view["world_properties"]["inn_offer"] == 1
    resident = "grocer_luxian"
    with store.transaction():
        store.repositories.metadata.set("world_minute", 2090)
        person = store.repositories.entities.get_agent(resident)
        person["initial_state"]["stamina"] = 64
        store.repositories.entities.put_agent(resident, person, person["name"])
    visitor_cash = store.repositories.entities.get_agent(resident)["inventory"]["coin"]
    owner_cash = view["inventory"]["coin"]
    start(town, "stay_at_player_inn", resident)
    for _ in range(4):
        town.platform.step()
    assert town.player_view(PLAYER)["world_properties"]["inn_beds"] == 1
    start(town, "inn_offer_full")
    finish(town)
    view = finish(town, resident)
    assert view["world_properties"]["inn_beds"] == 2
    assert view["world_properties"]["inn_guest_food"] == 1
    assert view["world_properties"]["inn_guest_water"] == 0
    assert view["world_properties"]["inn_paid_stays"] == 1
    assert view["world_properties"]["holding_inn_cash"] == 55
    assert store.repositories.entities.get_agent(resident)["inventory"]["coin"] == visitor_cash - 55
    worker = "host_hefeng"
    worker_cash = store.repositories.entities.get_agent(worker)["inventory"]["coin"]
    start(town, "restock_inn", worker)
    view = finish(town, worker)
    assert view["world_properties"]["holding_inn_cash"] == 40
    assert view["world_properties"]["inn_guest_water"] == 1
    assert store.repositories.entities.get_agent(worker)["inventory"]["coin"] == worker_cash + 5
    assert view["inventory"]["coin"] == owner_cash and cash_total(town) == 20000
    assert [(row["actor"], row["amount"]) for row in view["holding_reports"]["inn"]["receipts"]] == [
        ("何风", -15), ("陆弦", 55),
    ]
    next_resident = "farmer_heting"
    with store.transaction():
        person = store.repositories.entities.get_agent(next_resident)
        person["initial_state"]["stamina"] = 50
        store.repositories.entities.put_agent(next_resident, person, person["name"])
    start(town, "stay_at_player_inn", next_resident)
    view = finish(town, next_resident)
    assert view["world_properties"]["inn_paid_stays"] == 2
    assert view["world_properties"]["holding_inn_cash"] == 135
    assert view["world_properties"]["inn_guest_food"] == view["world_properties"]["inn_guest_water"] == 0
    assert view["holding_reports"]["inn"]["receipts"][0]["amount"] == 95
    start(town, "stock_inn_water")
    view = finish(town)
    assert view["world_properties"]["inn_guest_water"] == 1
    assert view["world_properties"]["inn_guest_food"] == 0


def test_wildlife_hunts_change_population_and_supply_the_kitchen(town):
    assert town.player_act({"player_id": PLAYER, "behavior_ref": "behavior:hunt_ridge_beast"})["status"] == "rejected"
    for key in ("hunt_reed_beast", "hunt_reed_beast", "rest", "hunt_ridge_beast"):
        start(town, key)
        view = finish(town)
    assert view["inventory"]["game_meat"] == 5
    assert view["world_properties"]["reed_beasts"] == 3
    assert view["world_properties"]["ridge_beasts"] == 1
    stats = {row["id"]: row["value"] for row in view["player"]["attributes"]}
    assert stats["hunting"] == 4 and stats["integrity"] == 74
    start(town, "sell_game_meat")
    sold = finish(town)
    assert sold["inventory"]["coin"] == 655
    assert sold["world_properties"]["kitchen_game"] == 1
    evolution = town.platform.store.repositories.evolution
    assert any(task["role"] == "story" and any(
        source["event_type"] == "town.wild_goods_sold" for source in task["source_events"]
    ) for task in evolution.ready_evolution_tasks())
    start(town, "cook_game_meat", "cook_xunlian")
    cooked = finish(town, "cook_xunlian")
    assert cooked["world_properties"]["kitchen_meals"] == sold["world_properties"]["kitchen_meals"] + 3
    assert cooked["world_properties"]["kitchen_game"] == 0
    store = town.platform.store
    with store.transaction():
        store.repositories.metadata.set("world_minute", 1439)
    town.platform.step()
    view = town.player_view(PLAYER)
    assert view["world_properties"]["reed_beasts"] == 6 and view["world_properties"]["ridge_beasts"] == 2


def test_wild_herbs_have_personal_and_clinic_uses(town):
    for key in ("gather_wild_herbs", "gather_wild_herbs", "brew_field_medicine", "sell_wild_herbs"):
        start(town, key)
        view = finish(town)
    assert view["inventory"]["coin"] == 650
    assert view["inventory"]["medicine"] == 1
    assert view["world_properties"]["wild_herbs"] == 2
    assert view["world_properties"]["clinic_herbs"] == 4
    start(town, "brew_shift", "medic_qinyi")
    supplied = finish(town, "medic_qinyi")
    assert supplied["world_properties"]["clinic_herbs"] == 2
    assert supplied["world_properties"]["clinic_medicine"] == 8


def test_charters_can_change_in_a_new_season_with_settled_economy_intact(town):
    for key in ("start_food", "call_meeting", "charter_commons"):
        start(town, key)
        finish(town)
    store = town.platform.store
    with store.transaction():
        store.repositories.metadata.set("world_minute", 20159)
    town.platform.step()
    state = town.player_view(PLAYER)["world_properties"]
    assert state["season_number"] == 2
    assert state["first_food"] == 1
    assert state["charter_stage"] == 0
    for key in ("call_meeting", "charter_housing"):
        start(town, key)
        finish(town)
    state = town.player_view(PLAYER)["world_properties"]
    assert state["town_charter"] == 3
    assert state["public_cash"] == 2720
    assert state["mutual_cash"] == 160
    assert state["migration_beds"] == 2
    assert cash_total(town) == 20000


def test_paid_public_works_changes_the_actual_route(town):
    store = town.platform.store
    assert route_minutes(store, "reed_fields", "south_clinic") == 17
    road = next(row for row in town.player_view(PLAYER)["action_guide"]["entries"]
                if row["ref"] == "behavior:build_clinic_path")
    assert road["route"] == {"from": "芦田药圃", "to": "南巷诊所", "before": 17, "after": 8, "fee": ""}
    assert road["terms"] == [{"place": "", "give": "200 分、2 修具", "get": ""}]
    assert not road["done"] and any("修具还差 2" in reason for reason in road["reasons"])
    for key in ("start_food", "call_meeting", "charter_commons", "forge_shift", "buy_tool", "buy_tool", "build_clinic_path"):
        start(town, key)
        view = finish(town)
    assert view["world_properties"]["clinic_path"] == 1
    assert route_minutes(store, "reed_fields", "south_clinic") == 8
    road = next(row for row in view["action_guide"]["entries"] if row["ref"] == "behavior:build_clinic_path")
    assert road["done"] and road["route"]["before"] == road["route"]["after"] == 8


def test_trade_guide_quotes_real_prices_and_explains_when_the_buyer_stops(town):
    def guide(view, behavior):
        return next(row for row in view["action_guide"]["entries"] if row["ref"] == f"behavior:{behavior}")

    view = town.player_view(PLAYER)
    first_freight = guide(view, "start_freight")
    assert [term["place"] for term in first_freight["terms"]] == ["北棚货场", "石湾站"]
    assert first_freight["resale"]["margin"] == 100
    sale = guide(view, "supply_clinic_cloth")
    assert sale["resale"] == {"cost": 60, "revenue": 78, "margin": 18, "unit": "分"}
    assert sale["related"][0] == "behavior:buy_cloth"
    assert "布卷还差 2" in sale["reasons"][0]

    store = town.platform.store
    with store.transaction():
        world = store.repositories.metadata.get("world_properties")
        store.repositories.metadata.set("world_properties", {**world, "water_price": 17})
    assert guide(town.player_view(PLAYER), "buy_water")["terms"][0]["give"] == "17 分"
    start(town, "buy_water")
    water = finish(town)
    assert water["inventory"]["coin"] == 583
    assert water["inventory"]["water"] == view["inventory"]["water"] + 1

    for behavior in ("buy_cloth", "buy_cloth", "supply_clinic_cloth"):
        start(town, behavior)
        settled = finish(town)
    assert settled["inventory"]["coin"] == 601
    assert settled["world_properties"]["clinic_cloth"] == 5
    assert any("暂时不收新布" in reason for reason in guide(settled, "supply_clinic_cloth")["reasons"])
    assert "behavior:supply_clinic_cloth" not in {row["ref"] for row in settled["actions"]}


def test_commission_locks_buyer_funds_and_pays_each_worker(town: ControlService) -> None:
    for key in ("start_food", "fund_farm", "hire_manager"):
        start(town, key)
        finish(town)
    platform = town.platform
    with platform.store.transaction():
        tick = platform._services["tick"]
        for key, quantity in {"kitchen_grain":4, "kitchen_fuel":2, "kitchen_water":4}.items():
            tick.set_world_property(key, quantity)
    cook, helper = "cook_xunlian", "server_mizhao"
    start(town, "manage_food", cook)
    props = finish(town, cook)["world_properties"]
    assert props["farm_buyer_escrow"] == 560
    assert props["work_escrow"] == 200
    assert props["holding_farm_cash"] == 0
    for worker in (helper, cook):
        start(town, "cook_commission", worker)
        finish(town, worker)
    for paid in (280, 0):
        for behavior in ("carry_commission_food", "deliver_commission"):
            start(town, behavior, cook)
            view = finish(town, cook)
        assert view["world_properties"]["farm_buyer_escrow"] == paid
    start(town, "close_commission", cook)
    world = finish(town, cook)["world_properties"]
    assert world["holding_farm_cash"] == 560
    assert world["manager_cost"] == 50
    assert world["manager_shifts"] == 1
    assert world["work_escrow"] == 0
    assert cash_total(town) == 20000


def test_market_payment_keeps_the_quote_reserved_at_start(town: ControlService) -> None:
    assert market_quote(35, 35, 5, 10) == 38
    assert market_quote(35, 35, 5, 10, max_change_ratio=0.2) == 42
    store = town.platform.store
    with store.transaction():
        player = store.repositories.entities.get_agent(PLAYER)
        player["initial_state"]["location_id"] = "river_kitchen"
        store.repositories.entities.update_agent(PLAYER, player)
    start(town, "buy_meal")
    # The quote for newly started orders changes while this Action is active.
    town.platform.step()
    with store.transaction():
        town.platform._services["tick"].set_world_property("meal_price", 38)
    view = finish(town)
    assert view["inventory"]["coin"] == 565
    assert view["world_properties"]["kitchen_cash"] == 1235
    start(town, "buy_meal")
    assert finish(town)["inventory"]["coin"] == 527


def test_broker_guarantee_requires_real_deliveries_and_releases_deposit(town: ControlService) -> None:
    packet = {"player_id": PLAYER, "behavior_ref": "behavior:open_credit"}
    assert town.player_act(packet)["status"] == "rejected"
    start(town, "start_freight")
    finish(town)
    assert town.player_act(packet)["status"] == "rejected"
    start(town, "ship_again")
    view = finish(town)
    assert view["inventory"]["coin"] == 800
    repository = town.platform.store.repositories.entities
    assert repository.relationship_strength("freight_broker", PLAYER, "trust") == pytest.approx(2 / 3)
    start(town, "open_credit")
    view = finish(town)
    assert view["inventory"]["coin"] == 800
    assert view["world_properties"]["credit_buyer_escrow"] == 260
    start(town, "return_credit")
    view = finish(town)
    assert view["world_properties"]["credit_buyer_escrow"] == 0
    assert view["world_properties"]["credit_receipt"] == 1
    assert view["inventory"]["credit_ore"] == 0
    assert cash_total(town) == 20000


def test_cancel_commission_returns_cash_and_material_before_work(town: ControlService) -> None:
    for key in ("start_food", "fund_farm", "hire_manager"):
        start(town, key)
        finish(town)
    platform = town.platform
    with platform.store.transaction():
        for key, quantity in {"kitchen_grain":4, "kitchen_fuel":2, "kitchen_water":4}.items():
            platform._services["tick"].set_world_property(key, quantity)
    before = town.player_view(PLAYER)["world_properties"]
    start(town, "manage_food", "cook_xunlian")
    finish(town, "cook_xunlian")
    start(town, "cancel_commission")
    state = finish(town)["world_properties"]
    for key in ("holding_farm_cash", "public_cash", "coop_cash", "kitchen_grain", "kitchen_fuel", "kitchen_water"):
        assert state[key] == before[key]
    assert state["farm_buyer_escrow"] == state["work_escrow"] == state["farm_manager_escrow"] == 0
    assert cash_total(town) == 20000


def test_wholesale_return_restores_buyers_goods_and_funds(town: ControlService) -> None:
    for key in ("start_freight", "fund_freight", "hire_hauler"):
        start(town, key)
        finish(town)
    before = town.player_view(PLAYER)["world_properties"]
    broker = "freight_broker"
    start(town, "haul_wholesale", broker)
    held = finish(town, broker)["world_properties"]
    assert held["haul_buyer_escrow"] == 520
    assert held["haul_pay_escrow"] == 100
    assert held["haul_cost_escrow"] == 345
    assert held["toll_cash"] == before["toll_cash"]
    start(town, "pause_hauler")
    finish(town)
    start(town, "haul_wholesale_return", broker)
    after = finish(town, broker)["world_properties"]
    for key in ("holding_freight_cash", "bay_cash", "freight_cash", "shed_ore", "toll_cash", "freight_slots"):
        assert after[key] == before[key]
    assert after["haul_buyer_escrow"] == after["haul_pay_escrow"] == after["haul_cost_escrow"] == 0
    assert cash_total(town) == 20000


def test_a_rejected_loaded_truck_can_return_with_recorded_wages(town):
    for key in ("start_freight", "fund_freight", "hire_hauler"):
        start(town, key)
        finish(town)
    broker = "freight_broker"
    platform = town.platform
    store = platform.store
    before = town.player_view(PLAYER)["world_properties"]
    wallet = store.repositories.entities.get_agent(broker)["inventory"]["coin"]
    start(town, "haul_wholesale", broker)
    finish(town, broker)
    with store.transaction():
        platform._services["tick"].set_world_property("bay_ore", 20)
    start(town, "haul_report_delay", broker)
    assert finish(town, broker)["world_properties"]["wages_dispute"] == 1
    start(town, "approve_haul_refund")
    finish(town)
    start(town, "haul_wholesale_return", broker)
    state = finish(town, broker)["world_properties"]
    assert state["wages_dispute"] == 0
    assert state["holding_freight_cash"] == before["holding_freight_cash"] - 30
    assert state["bay_cash"] == before["bay_cash"]
    assert state["shed_ore"] == before["shed_ore"]
    assert store.repositories.entities.get_agent(broker)["inventory"]["coin"] == wallet + 30


def test_seed_and_tool_change_real_production(town: ControlService) -> None:
    start(town, "harvest_grain")
    initial = finish(town)
    assert initial["world_properties"]["grain_slots"] == 1
    start(town, "sow_grain")
    seeded = finish(town)
    assert seeded["world_properties"]["grain_sown"] == 1
    assert seeded["world_properties"]["grain_stock"] == initial["world_properties"]["grain_stock"] - 1
    store = town.platform.store
    with store.transaction():
        store.repositories.metadata.set("world_minute", 1439)
    town.platform.step()
    assert town.player_view(PLAYER)["world_properties"]["grain_slots"] == 2
    for key in ("buy_tool", "fit_gathering_tools", "mine_shift", "harvest_herbs", "rest", "chop_fuel"):
        start(town, key)
        view = finish(town)
    assert view["inventory"]["tool_charge"] == 1
    operations = store.repositories.events.recent_events_by_types(["action.completed"], limit=25)
    assert {event.get("action_id") for event in operations} >= {
        "mine_shift_with_tool", "harvest_herbs_with_tool", "chop_fuel_with_tool",
    }


def test_named_resident_can_arrive_only_with_real_bed_and_provisions(town):
    proposal = {
        "entity_type": "agent", "name": "从芦岸来的沈杉", "description": "来门前找运货的学徒位。",
        "location_id": "gate_square", "state": {
            "role": "见习装卸工", "ultimate_goal": "能独立交割一车货。", "initial_bt_ids": ["chop_fuel"],
        },
    }
    platform = town.platform
    rejected = platform.submit_entity_proposal("god", proposal)
    assert rejected["failed_check"] == "resident_admission"
    for key in ("start_freight", "call_meeting", "charter_housing"):
        start(town, key)
        finish(town)
    before = town.player_view(PLAYER)["world_properties"]
    created = platform.submit_entity_proposal("god", proposal)
    assert created["status"] == "accepted", created
    after = town.player_view(PLAYER)["world_properties"]
    resident = platform.store.repositories.entities.get_agent(created["entity_id"])
    assert resident["controller"] == "bt"
    assert resident["inventory"] == {"meal": 2, "water": 4}
    assert (after["migration_beds"], after["public_food"], after["water_stock"]) == (
        before["migration_beds"] - 1, before["public_food"] - 2, before["water_stock"] - 4,
    )


def test_story_needs_its_own_evidence_for_stock_at_a_new_place(town):
    platform = town.platform
    new_place = platform.submit_entity_proposal("god", {
        "entity_type": "location", "name": "南巷空院", "description": "院子和通路可查。",
        "state": {"routes": ["south_inn"], "route_distances": {"south_inn": 4}, "public": True, "safe": True},
    })
    assert new_place["status"] == "accepted", new_place
    sources = [new_place["event_id"]]
    proposal = {"beat": "南巷空院", "summary": "南巷空院的床位已就位，居民可以马上使用。"}
    invented = platform.submit_story_beat("story", proposal, source_event_ids=sources)
    assert invented["failed_check"] == "story_unverified_action_claim"
    proposal["summary"] = "南巷空院已连通，可以沿驿舍旁的路去察看房间。"
    assert platform.submit_story_beat("story", proposal, source_event_ids=sources)["status"] == "accepted"


def test_generated_place_can_be_fitted_and_used_as_a_waystation(town):
    platform = town.platform
    new_place = platform.submit_entity_proposal("god", {
        "entity_type": "location", "name": "旧站南侧空地", "description": "可以搭棚的空地。",
        "state": {"routes": ["old_workshop"], "route_distances": {"old_workshop": 4}, "public": True, "safe": True},
    })
    assert new_place["status"] == "accepted", new_place
    place_id = new_place["entity_id"]
    for key in ("buy_tool", "buy_cloth", "buy_cloth"):
        start(town, key)
        finish(town)
    travel = town.player_act({"player_id": PLAYER, "behavior_ref": "behavior:travel", "parameters": {"location_id": place_id}})
    assert travel["status"] == "accepted", travel
    finish(town)
    start(town, "prepare_waystation")
    view = finish(town)
    assert not view["inventory"].get("repair_kit")
    assert not view["inventory"].get("cloth")
    store = platform.store
    assert store.repositories.entities.get_entity(place_id)["initial_state"]["rest_shelter"] is True
    with store.transaction():
        player = store.repositories.entities.get_agent(PLAYER)
        player["initial_state"]["stamina"] = 45
        store.repositories.entities.put_agent(PLAYER, player, player["name"])
    start(town, "rest_at_waystation")
    finish(town)
    assert store.repositories.entities.get_agent(PLAYER)["initial_state"]["stamina"] == 80


def test_bound_resident_can_finish_an_assigned_new_behavior(town):
    platform = town.platform
    assignment = platform.submit_definition_proposal("god", {
        "definition_type": "behavior", "name": "为芦田收第一份可验的新谷",
        "definition": {
            "id": "new_grain_shift",
            "agent_label": "为芦田收第一份可验的新谷",
            "summary": "在芦田采收熟谷并按合作社资金领取工钱。",
            "nodes": [{"type": "action", "action_id": "harvest_grain"}],
        },
        "assign_to": ["何汀"],
    })
    assert assignment["status"] == "accepted", assignment
    farmer = "farmer_heting"
    platform.run(1, providers={})
    agent = platform.store.repositories.entities.get_agent(farmer)
    assert agent["initial_state"]["active_behavior_id"] == "new_grain_shift"
    finish(town, farmer)
    agent = platform.store.repositories.entities.get_agent(farmer)
    assert agent["behavior_assignments"][-1]["status"] == "completed"


def test_public_food_can_be_bought_again_when_the_relief_account_runs_low(town):
    store = town.platform.store
    tick = town.platform._services["tick"]
    with store.transaction():
        tick.set_world_property("public_cash", 4100)
        tick.set_world_property("relief_cash", 100)
        tick.set_world_property("public_food", 0)
    start(town, "refill_relief_fund")
    state = finish(town)["world_properties"]
    assert state["public_cash"] == 3960
    assert state["relief_cash"] == 240
    before = state["kitchen_cash"]
    start(town, "buy_relief", "town_steward")
    state = finish(town, "town_steward")["world_properties"]
    assert state["relief_cash"] == 100
    assert state["public_food"] == 4
    assert state["kitchen_cash"] == before + 140
