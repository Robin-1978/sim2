from __future__ import annotations

import hashlib
import json
import sys
from contextlib import closing
from pathlib import Path

import httpx
import pytest

from scripts import audit_gate_town
from sim2.bridge.director import run_director_turn
from sim2.bridge.tool_executor import AgentToolExecutor
from sim2.api.catalog import bundled_world_catalog
from sim2.api.runtime_supervisor import RuntimeSupervisor
from sim2.api.service import ControlService
from sim2.api.text import TextWorldSession
from sim2.platform.instances.package import compile_package
from sim2.platform.instances.service import create_instance, validate_config
from sim2.world.intents.models import BehaviorIntent
from sim2.infra.models.config import ProviderConfig
from sim2.infra.models.gateway import OpenAICompatibleProvider
from sim2.platform.model_quota import ModelRequestBudgetExhausted, model_request, model_request_available
from sim2.platform.resident_conversations import authored_reply
from sim2.bridge.prompts.renderer import render_context_with_metrics
from sim2.bridge.simulation.runner import SimulationRunner, run_simulation
from sim2.world.market import market_quote
from sim2.platform.navigation import route_minutes
from worlds import world_path


WORLD = world_path("gate_town")
PLAYER = "hero"


@pytest.fixture
def town(tmp_path: Path):
    database = create_instance(WORLD, "town-test", tmp_path)
    with closing(ControlService(database)) as service:
        assert service.enter_player(PLAYER, "entrepreneur", "旅人")["status"] == "accepted"
        # Planning tests use short clock intervals. Keep production at day-level
        # while exercising the same Director cadence path in a test-sized window.
        with service.platform.store.transaction():
            repositories = service.platform.store.repositories
            evolution = repositories.metadata.get("evolution")
            evolution["director"]["cadence_minutes"] = 60
            repositories.metadata.set("evolution", evolution)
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


def start(service: ControlService, behavior: str, actor: str = PLAYER, *, parameters: dict | None = None) -> dict:
    if actor != PLAYER:
        intent = BehaviorIntent.from_json({"behavior_ref": behavior, "parameters": parameters or {}}, actor_id=actor)
        result = service.platform.submit_behavior(intent)
    else:
        result = service.player_act({"player_id": actor, "behavior_ref": f"behavior:{behavior}", "parameters": parameters or {}})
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


def test_text_client_completes_the_first_stone_bay_order(town):
    session = TextWorldSession(town.platform, player_id=PLAYER)
    actions = town.player_view(PLAYER)["actions"]
    number = next(i for i, action in enumerate(actions, 1) if action["ref"] == "behavior:start_freight")
    assert session.execute(f"do {number}").startswith("status=accepted")
    session.execute("wait 46")
    status = session.execute("status")
    assert "石湾站" in status and "coin x700" in status
    receipt, = town.platform.store.repositories.events.recent_events_by_types(["town.ore_delivered"])
    assert receipt["paid"] == 260 and receipt["actor_id"] == PLAYER


def test_gate_town_is_a_bundled_world_with_all_starting_choices(town: ControlService) -> None:
    assert validate_config(WORLD)["valid"]
    assert any(row["id"] == "gate_town" for row in bundled_world_catalog())
    people = town.platform.store.repositories.entities.list_agents()
    assert len(people) == 27
    assert sum(person.get("controller") == "llm" for person in people) == 4
    view = town.player_view(PLAYER)
    assert len(view["map"]["nodes"]) == 12
    ui = view["ui"]
    slots = ui["portrait_slots"]
    assert set(slots) == {person["id"] for person in people if person["id"] != PLAYER}
    assert len(set(slots.values())) == len(slots)
    portraits = ui["portrait_art"]
    assert set(portraits) == set(slots)
    assert len(set(portraits.values())) == len(slots)
    defaults = ui["portrait_defaults"]
    assert len(set(defaults)) == len(defaults) == 4
    assert set(defaults).isdisjoint(portraits.values())
    for actor_id, url in portraits.items():
        authored = (WORLD / "assets" / f"portrait-{actor_id}.webp").read_bytes()
        assert url == f"/world-art/{hashlib.sha256(authored).hexdigest()}.webp"
    assert ui["scene_art"]["gate_square"] == ui["cover_art"]
    assert ui["scene_art"]["gate_shop_plot"] != ui["feature_art"]["communal_table"]
    assert view["street_scene"]["worksite"] is None
    assert any(row["ref"] == "behavior:gather_wild_herbs" for row in view["scene_opportunities"]["opening"])
    assert any(row["id"] == "gate_shop_plot" for row in view["map"]["nodes"])
    assert any(row["place"] == "水庭公仓" and row["count"] >= 1 for row in view["city_watch"]["districts"])
    assert view["goals"][0]["id"] == "choose_business"
    assert view["goals"][0]["ready_behavior_refs"] == [
        "behavior:start_food", "behavior:start_freight", "behavior:open_inn",
    ]
    assert cash_total(town) == 20000


@pytest.mark.parametrize(("opening", "goal", "holding"), [
    ("start_food", "farm_follow", "farm"),
    ("start_freight", "freight_follow", "freight"),
    ("open_inn", "inn_start", "inn"),
])
def test_opening_recommends_the_same_business_and_shows_its_progress(town, opening, goal, holding):
    start(town, opening)
    view = finish(town)
    assert view["goals"][0]["id"] == goal
    other_openings = {"food_start", "freight_start", "inn_start"} - {goal}
    assert not other_openings.intersection(row["id"] for row in view["goals"])
    steps = view["holding_reports"][holding]["milestones"]
    if holding == "inn":
        assert [step["label"] for step in steps] == [
            "首夜两位客人结账", "白天有一笔真实成交", "旧站保温工艺", "长租屋开门",
        ]
        assert all(not step["done"] for step in steps)
    else:
        assert [step["done"] for step in steps] == [True, False, False]
    if holding == "farm":
        assert "behavior:sell_inn_meals" in view["goals"][0]["ready_behavior_refs"]
        assert view["street_scene"]["highlights"][0]["label"] == "河边的灶已经开火"
        assert {row["id"] for row in view["nearby_entities"] if row["type"] == "resource"} == {
            "kitchen_meals", "kitchen_grain", "kitchen_fuel",
        }


@pytest.mark.parametrize("refund", [False, True])
def test_inn_buyer_gives_real_credit_after_delivery_and_settles_it_once(town, refund):
    start(town, "start_food")
    view = finish(town)
    before = view["world_properties"]
    assert "behavior:reserve_inn_meals" not in {row["ref"] for row in view["actions"]}
    start(town, "sell_inn_meals")
    view = finish(town)
    stock = view["world_properties"]
    assert (view["inventory"]["coin"], stock["inn_cash"], stock["inn_food"]) == (
        700, before["inn_cash"] - 80, before["inn_food"] + 2,
    )
    repo = town.platform.store.repositories
    assert repo.entities.relationship_strength("host_hefeng", PLAYER, "trust") == 0.25
    start(town, "reserve_inn_meals")
    view = finish(town)
    owed = view["world_properties"]
    assert (view["inventory"]["coin"], owed["farm_inn_remaining"], owed["farm_inn_order_slot"]) == (760, 100, 0)
    assert owed["farm_gross"] == stock["farm_gross"]
    assert "behavior:reserve_inn_meals" not in {row["ref"] for row in view["actions"]}
    with town.platform.store.transaction():
        repo.metadata.set("world_minute", 20159)
    town.platform.step()
    next_season = town.player_view(PLAYER)["world_properties"]
    assert (next_season["season_number"], next_season["farm_inn_remaining"], next_season["farm_inn_order_owner"]) == (2, 100, PLAYER)
    assert repo.entities.relationship_strength("host_hefeng", PLAYER, "trust") == 0.25
    if refund:
        start(town, "refund_inn_meals")
        view = finish(town)
        assert view["inventory"]["coin"] == 700
        assert view["world_properties"]["inn_cash"] == stock["inn_cash"]
        assert repo.entities.relationship_strength("host_hefeng", PLAYER, "trust") < 0.2
    else:
        start(town, "cook_own")
        finish(town)
        start(town, "deliver_inn_meals")
        view = finish(town)
        assert view["inventory"]["coin"] == 750
        receipt = view["holding_reports"]["farm"]["receipts"][0]
        assert (receipt["actor"], receipt["amount"]) == ("何风", 100)
        assert view["world_properties"]["farm_gross"] == stock["farm_gross"] + 160
        start(town, "sell_own_meals")
        view = finish(town)
        assert view["inventory"]["coin"] == 890
    assert view["world_properties"]["farm_inn_remaining"] == 0
    assert view["world_properties"]["farm_inn_order_slot"] == 1
    assert view["world_properties"]["farm_inn_order_owner"] == ""
    assert "behavior:deliver_inn_meals" not in {row["ref"] for row in view["actions"]}
    assert cash_total(town) == 20000


def test_xunlian_finishes_a_real_small_order_without_player_intervention(town):
    for behavior in ("start_food", "sell_inn_meals", "delegate_farm_small"):
        start(town, behavior)
        view = finish(town)
    assert view["world_properties"]["holding_farm_cash"] == 235
    assert not view["holding_reports"]["farm"]["milestones"][1]["done"]
    report = run_simulation(town.platform, 150, providers={})
    assert report.end_minute - report.start_minute == 150
    after = town.player_view(PLAYER)
    assert after["inventory"]["coin"] == 465
    assert after["world_properties"]["holding_farm_cash"] == 280
    assert after["world_properties"]["manager_cost"] == 25
    assert after["holding_reports"]["farm"]["milestones"][1]["done"]
    assert after["holding_reports"]["farm"]["receipts"][0]["amount"] == 45
    receipt, = town.platform.store.repositories.events.recent_events_by_types(["town.management_settled"])
    assert (receipt["actor_id"], receipt["units"], receipt["paid"]) == ("cook_xunlian", 8, 280)
    assert cash_total(town) == 20000


def test_unstarted_small_commission_refunds_the_owner_buyer_and_materials(town):
    for behavior in ("start_food", "delegate_farm_small"):
        start(town, behavior)
        view = finish(town)
    before = view["world_properties"]
    start(town, "manage_food_small", "cook_xunlian")
    reserved = finish(town, "cook_xunlian")["world_properties"]
    assert (reserved["commission_batches"], reserved["farm_buyer_escrow"]) == (1, 280)
    start(town, "cancel_commission_small")
    after = finish(town)["world_properties"]
    for key in ("holding_farm_cash", "public_cash", "coop_cash", "kitchen_grain", "kitchen_fuel", "kitchen_water",
                "work_escrow", "farm_buyer_escrow", "farm_manager_escrow", "commission_batches"):
        assert after[key] == before[key]
    assert after["farm_managed"] == 0
    assert cash_total(town) == 20000


def test_small_freight_budget_can_pay_for_real_autonomous_delivery(town):
    for behavior in ("start_freight", "delegate_freight_small"):
        start(town, behavior)
        view = finish(town)
    assert view["world_properties"]["holding_freight_cash"] == 115
    runner = SimulationRunner(town.platform, {})
    events = town.platform.store.repositories.events
    deliveries = []
    for _ in range(12):
        runner.run(12)
        deliveries = events.recent_events_by_types(["town.ore_delivered"], action_ids=[{"action": "freight_receive", "kind": "haul_small_receive"}])
        if deliveries:
            break
    receipt, = deliveries
    assert receipt["actor_id"] in {"freight_broker", "carrier_ruansheng"}
    assert (receipt["units"], receipt["paid"], receipt["wage"]) == (2, 130, 35)
    after = town.player_view(PLAYER)
    assert after["world_properties"]["holding_freight_cash"] == 130
    assert after["holding_reports"]["freight"]["milestones"][1]["done"]
    assert cash_total(town) == 20000


def test_resident_shifts_create_repeat_food_demand(town):
    store = town.platform.store
    court = ("water_yequ", "pump_sutao", "orderly_fenghe", "medic_qinyi")
    inn = ("wood_wuzhi", "loader_shiqi", "yard_yaoqi", "clerk_xuwen", "carpenter_songqiao", "accountant_zhengluo")
    with store.transaction():
        tick = town.platform._services.tick
        for key, value in {"farm_open": 1, "first_food": 1, "public_food": 16, "inn_food": 10}.items():
            tick.set_world_property(key, value)
        player = store.repositories.entities.get_agent(PLAYER)
        player["inventory"]["meal"] = 4
        store.repositories.entities.update_agent(PLAYER, player)
        for people, place in ((court, "water_court"), (inn, "south_inn")):
            for actor_id in people:
                actor = store.repositories.entities.get_agent(actor_id)
                actor["initial_state"]["location_id"] = place
                actor["inventory"]["meal"] = 0
                store.repositories.entities.update_agent(actor_id, actor)
    before = town.player_view(PLAYER)
    sales = {"behavior:sell_inn_meals", "behavior:sell_own_meals"}
    assert sales.isdisjoint(action["ref"] for action in before["actions"])
    SimulationRunner(town.platform, {}).run(15)
    events = store.repositories.events
    court_receipts = events.recent_events_by_types(["town.court_shift_meal_taken"])
    inn_receipts = events.recent_events_by_types(["town.inn_counter_meal_taken"])
    assert {row["actor_id"] for row in court_receipts} == set(court)
    assert {row["actor_id"] for row in inn_receipts} == set(inn)
    assert sum(row["paid"] for row in inn_receipts) == 300
    assert all(store.repositories.entities.get_agent(actor_id)["inventory"]["meal"] == 1 for actor_id in (*court, *inn))
    after = town.player_view(PLAYER)
    assert (after["world_properties"]["public_food"], after["world_properties"]["inn_food"]) == (12, 4)
    assert sales <= {action["ref"] for action in after["actions"]}
    assert cash_total(town) == 20000


def test_farm_top_up_moves_only_the_amount_the_hired_manager_lacks(town):
    for behavior in ("start_food", "delegate_farm_small"):
        start(town, behavior)
        finish(town)
    store = town.platform.store
    with store.transaction():
        player = store.repositories.entities.get_agent(PLAYER)
        player["inventory"]["coin"] += 30
        store.repositories.entities.update_agent(PLAYER, player)
        town.platform._services.tick.set_world_property("holding_farm_cash", 205)
    before = town.player_view(PLAYER)
    quote = next(row for row in before["actions"] if row["ref"] == "behavior:top_up_farm_shift")
    assert "Coin 30 (reserve)" in quote["cost"]
    start(town, "top_up_farm_shift")
    after = finish(town)
    assert after["world_properties"]["holding_farm_cash"] == 235
    assert before["inventory"]["coin"] - after["inventory"]["coin"] == 30
    assert all(row["ref"] != "behavior:top_up_farm_shift" for row in after["actions"])
    assert cash_total(town) == 20000


def prepare_fenghe_supper(town, *, meal_count=2, milestone="first_food"):
    store = town.platform.store
    with store.transaction():
        town.platform._services.tick.set_world_property(milestone, 1)
        player = store.repositories.entities.get_agent(PLAYER)
        player["initial_state"]["location_id"] = "south_clinic"
        player["inventory"]["meal"] = meal_count
        store.repositories.entities.update_agent(PLAYER, player)
    return store


@pytest.mark.parametrize(("behavior", "choice", "units", "meal_count", "milestone"), [
    ("give_fenghe_supper", "share", 1, 2, "first_food"),
    ("decline_fenghe_supper", "decline", 0, 0, "first_freight"),
])
def test_fenghe_remembers_the_players_choice_after_reload(town, behavior, choice, units, meal_count, milestone):
    store = prepare_fenghe_supper(town, meal_count=meal_count, milestone=milestone)
    resident = "orderly_fenghe"
    before = store.repositories.entities.get_agent(resident)["inventory"].get("meal", 0)
    available = {row["ref"] for row in town.player_view(PLAYER)["actions"]}
    assert ("behavior:give_fenghe_supper" in available) == bool(meal_count)
    assert "behavior:decline_fenghe_supper" in available
    start(town, behavior)
    view = finish(town)
    assert view["inventory"].get("meal", 0) == meal_count - units
    assert store.repositories.entities.get_agent(resident)["inventory"]["meal"] == before + units
    relationship = next((row for row in view["relationships"] if row["person"] == resident and row["relation"] == "trust"), None)
    if units:
        assert relationship["strength"] == pytest.approx(0.30)
        assert relationship["direction"] == "incoming"
    else:
        assert relationship is None
    receipt, = store.repositories.events.recent_events_by_types(["town.fenghe_supper_answered"])
    assert (receipt["actor_id"], receipt["target_id"], receipt["choice"]) == (PLAYER, resident, choice)
    assert receipt["location_id"] == "south_clinic"
    with closing(ControlService(store.db_path)) as reopened:
        view = reopened.player_view(PLAYER)
        person = next(row for row in view["nearby_participants"] if row["id"] == resident)
        reply = "记得这份人情" if units else "你直说就好"
        assert reply in person["personal_request"]["reply"]
        assert not {"behavior:give_fenghe_supper", "behavior:decline_fenghe_supper"} & {row["ref"] for row in view["actions"]}


def test_fenghe_leaving_mid_handover_returns_the_meal(town):
    store = prepare_fenghe_supper(town)
    start(town, "give_fenghe_supper")
    town.platform.step()
    with store.transaction():
        actor = store.repositories.entities.get_agent("orderly_fenghe")
        actor["initial_state"]["location_id"] = "water_court"
        store.repositories.entities.update_agent(actor["id"], actor)
    town.player_wait(PLAYER, minutes=4)
    view = town.player_view(PLAYER)
    assert view["inventory"]["meal"] == 2
    assert view["world_properties"]["fenghe_supper_choice"] == 0
    assert not store.repositories.events.recent_events_by_types(["town.fenghe_supper_answered"])


def test_gate_town_audit_defaults_to_one_short_probe_and_removes_its_save(monkeypatch, capsys):
    temporary_saves = []

    def audit(runner, minutes):
        temporary_saves.append(runner.platform.store.db_path)
        assert temporary_saves[-1].is_file()
        residents = runner.platform.store.connection.execute(
            "SELECT COUNT(DISTINCT actor_id) FROM event_log WHERE event_type='action.started' AND actor_id!='hero'"
        ).fetchone()[0]
        assert residents > 0
        assert runner.platform.store.repositories.metadata.world_properties()["first_food"] == 1
        return {"minute": minutes}

    monkeypatch.setattr(sys, "argv", ["audit_gate_town.py"])
    monkeypatch.setitem(audit_gate_town.ROUTES, "food", ("start_food",))
    monkeypatch.setattr(audit_gate_town, "audit_period", audit)
    audit_gate_town.main()
    assert json.loads(capsys.readouterr().out) == {"probe_minutes": 60, "minute": 60}
    assert len(temporary_saves) == 1 and not temporary_saves[0].exists()


def test_audit_counts_pending_parallel_payments():
    currency = {"accounts": ["till"], "item": "coin", "opening_total": 100}
    person = {"inventory": {"coin": 10}, "initial_state": {"active_parallel_actions": {
        "buy": {"remaining": 2, "reservation": [{"scope": "agent", "key": "coin", "amount": 20}]},
        "deliver": {"remaining": 1, "reservation": [{"scope": "world", "key": "till", "amount": 30}]},
        "done": {"remaining": 0, "reservation": [{"scope": "world", "key": "till", "amount": 50}]},
    }}}
    assert audit_gate_town.audit_cash({"till": 40}, [person], currency, 5) == 100


def test_audit_follows_story_sources_across_days_and_reports_live_first_use(town):
    store = town.platform.store
    events = store.repositories.events
    metadata = store.repositories.metadata
    with store.transaction():
        gap = events.append_event("town.charter_signed", PLAYER, 12, {})
        register = events.append_event("entity.created", "god", 20, {"entity_type": "location", "entity_id": "depot"})
        first = events.append_event("town.waystation_used", "cook_xunlian", 90, {"location_id": "depot"})
        metadata.set("world_minute", 100)
        evidence = [{"registered": [{"event": "entity.created", "key": ["entity_id"]}],
                     "used": [{"event": "town.waystation_used", "key": ["location_id"]}], "minimum_uses": 2}]
        plan = {"plan_id": "depot-plan", "target_cell": "place", "status": "active", "created_minute": 15,
                "expires_minute": 2880, "evidence": evidence,
                "mainline": {"gap_id": "unavailable_provisions", "source_event_id": gap}}
        metadata.set("season_plan_history", {plan["plan_id"]: plan})
        metadata.set("season_plan", {**plan, "first_use_event_id": first})
    before = audit_gate_town.plan_snapshots(store)
    live = audit_gate_town.growth_report(store, first, before)
    assert live["director_plans"][0]["first_use_event_id"] == first
    assert live["director_plans"][0]["observed"] == {"registration_event_id": register, "use_event_ids": [first]}
    assert {row["event_id"] for row in live["growth_receipts"]} == {gap, register, first}
    assert live["growth_receipts"][0]["actor_role"] == "player"
    with store.transaction():
        second = events.append_event("town.waystation_used", "freight_broker", 1440, {"location_id": "depot"})
        closed = events.append_event("director.plan.completed", "director", 1440,
                                     {"plan_id": plan["plan_id"], "outcome_event_id": second})
        finished = {**before[plan["plan_id"]], "status": "completed", "completed_minute": 1440,
                    "registration_event_id": register, "use_event_ids": [first, second], "outcome_event_id": second}
        metadata.set("season_plan_history", {plan["plan_id"]: finished})
        metadata.set("season_plan", finished)
    complete = audit_gate_town.growth_report(store, first, before)
    assert [row["event_id"] for row in complete["growth_receipts"]] == [gap, register, first, second, closed]
    before = audit_gate_town.plan_snapshots(store)
    with store.transaction():
        story = events.append_event("story.beat.activated", "story", 1441,
                                    {"beat_id": "depot_supplies", "source_event_id": closed, "title": "水庭开仓"})
    next_day = audit_gate_town.growth_report(store, closed, before)
    assert next_day["director_plans"] == []
    use, closure, chapter = next_day["growth_receipts"]
    assert (use["event_id"], use["actor_id"], use["location_id"]) == (second, "freight_broker", "depot")
    assert (closure["event_id"], closure["outcome_event_id"]) == (closed, second)
    assert (chapter["event_id"], chapter["source_event_id"], chapter["title"]) == (story, closed, "水庭开仓")
    with store.transaction():
        metadata.set("season_plan", {**plan, "status": "expired", "completed_minute": 200})
    expired, = audit_gate_town.growth_report(store, story, before)["director_plans"]
    assert expired["observed"]["use_event_ids"] == [first]


def test_audit_attributes_model_calls_made_at_a_shared_minute_once(town, monkeypatch):
    runner = SimulationRunner(town.platform, {})
    run = runner.run
    llm = town.platform.store.repositories.llm
    llm.append_llm_call("god", "god", "setup", 1, "setup", {}, "response")

    def run_with_call(minutes):
        result = run(minutes)
        llm.append_llm_call("story", "story", "chapter", 1, "chapter", {}, "response")
        return result

    monkeypatch.setattr(runner, "run", run_with_call)
    for _ in range(2):
        day = audit_gate_town.audit_period(runner, 1)
        assert day["model_calls"] == [{"role": "story", "status": "response", "calls": 1}]
        assert day["model_usage_by_task"] == [{"role": "story", "task_type": "chapter", "status": "response",
                                              "calls": 1, "measured_calls": 0, "input_tokens": None, "output_tokens": None}]


def test_audit_weights_meals_drinks_and_empty_purses_by_resident():
    samples = audit_gate_town.ResidentSamples()
    samples.observe([
        {"id": "a", "needs": {"hydration": 24, "satiety": 25}},
        {"id": "b", "needs": {"hydration": 25, "satiety": 24}, "inventory": {"coin": 30}},
    ], 60, "coin", meal_price=35, water_price=10)
    samples.observe([{"id": "a", "inventory": {"coin": 1}}], 15, "coin", meal_price=35, water_price=10)
    assert samples.report() == {
        "sampled_resident_minutes": 135,
        "sampled_npc_food_coverage": 0.5556,
        "sampled_npc_water_coverage": 0.5556,
        "sampled_npc_food_water_coverage": 0.1111,
        "sampled_shortfall_minutes_by_resident": {
            "a": {"low_hydration": 60, "empty_purse": 60, "cannot_buy_needed_water": 60},
            "b": {"low_satiety": 60, "cannot_buy_needed_meal": 60},
        },
    }


def test_affordability_uses_the_current_quote_and_checks_supplies_already_carried():
    samples = audit_gate_town.ResidentSamples()
    person = {"id": "a", "needs": {"hydration": 20, "satiety": 20}, "inventory": {"coin": 10, "meal": 1}}
    samples.observe([person], 60, "coin", meal_price=35, water_price=10)
    person["inventory"].pop("meal")
    samples.observe([person], 15, "coin", meal_price=35, water_price=11)
    assert samples.shortfalls["a"] == {
        "low_satiety": 75, "low_hydration": 75, "cannot_buy_needed_meal": 15, "cannot_buy_needed_water": 15,
    }


def test_audit_keeps_player_exhaustion_separate_from_resident_needs(town):
    platform = town.platform
    store = platform.store
    with store.transaction():
        events = store.repositories.events
        events.append_event("agent.recovered", PLAYER, 0, {})
        agent = store.repositories.entities.get_agent(PLAYER)
        agent["needs"].update(hydration=0, satiety=0)
        agent["initial_state"]["integrity"] = 1
        store.repositories.entities.update_agent(PLAYER, agent)
    runner = SimulationRunner(platform, {})
    report = audit_gate_town.audit_period(runner, 120)
    assert report["sampled_resident_minutes"] == 26 * 120
    assert report["sampled_npc_food_water_coverage"] == 1
    assert PLAYER not in report["sampled_shortfall_minutes_by_resident"]
    assert [(row["event_type"], row["actor_id"]) for row in report["health_events"]] == [
        ("agent.incapacitated", PLAYER),
    ]


def test_daily_model_quota_tracks_uncapped_residents_and_limits_other_roles(town, monkeypatch):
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
    with pytest.raises(ModelRequestBudgetExhausted), model_request(store, "structure", "god_structural"):
        provider.complete_json(system="test", context="test")
    assert len(requests) == 3
    assert not model_request_available(store, "structure", "god_structural")
    for _ in range(15):
        with model_request(store, "agent_reflection", "daily_reflection"):
            pass
    assert model_request_available(store, "agent_decision", "agent_plan_selection")
    assert model_request_available(store, "agent_decision", "instant:player_dialogue.completed")
    for _ in range(6):
        with model_request(store, "narrative", "event:town.shortage"):
            pass
    assert not model_request_available(store, "narrative", "event:town.shortage")
    assert store.repositories.metadata.get("model_request_usage")["counts"] == {
        "structure": 3, "resident": 15, "narrative": 4, "emergency": 2,
    }
    with store.transaction():
        store.repositories.metadata.set("world_minute", 1440)
    assert model_request_available(store, "structure", "god_structural")
    assert model_request_available(store, "narrative", "event:town.shortage")


def test_gate_town_model_residents_wait_for_provider_and_choose_with_llm(town):
    platform = town.platform
    actors = {"town_steward", "innkeeper", "workshop_master", "freight_broker"}
    events = platform.store.repositories.events
    stage_inn_actor(town, PLAYER, "water_court")
    run_simulation(platform, 1, providers={})
    started = events.recent_events_by_types(["behavior.started"], limit=100)
    assert started and actors.isdisjoint(row["actor_id"] for row in started)
    steward = next(row for row in town.player_view(PLAYER)["nearby_participants"] if row["id"] == "town_steward")
    assert steward["active_behavior_label"] == "等待模型决策"

    class Provider:
        calls = 0

        def complete_json(self, **_):
            self.calls += 1
            return {"choice": platform.store.repositories.entities.behavior_definition("filter_water")["agent_label"]}

    provider = Provider()
    store = platform.store
    with store.transaction():
        rules = store.repositories.metadata.rules()
        rules["model_request_budget"]["limits"]["resident"] = 0
        store.repositories.metadata.set("rules", rules)
    run_simulation(platform, 1, providers={"agent_decision": provider})
    assert provider.calls == 0
    assert not events.recent_events_by_types(["behavior.started"], actor_id="town_steward")
    with store.transaction():
        rules["model_request_budget"]["limits"].pop("resident")
        store.repositories.metadata.set("rules", rules)
    run_simulation(platform, 1, providers={"agent_decision": provider})
    receipt, = events.recent_events_by_types(["behavior.started"], actor_id="town_steward", limit=1)
    assert receipt["behavior_id"] == "filter_water"
    assert receipt["decision"]["source"] == "llm"
    call = platform.store.connection.execute(
        "SELECT actor_id, status FROM llm_call WHERE call_id=?", (receipt["decision"]["model_call_id"],),
    ).fetchone()
    assert tuple(call) == ("town_steward", "response")
    assert any(row["source"] == "llm" for row in town.player_view(PLAYER)["city_watch"]["decisions"])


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
    proposal = {
        "change_type": "rule", "summary": "Reserve the opening advance.",
        "scope": "meal advance", "rule": {
            "id": "fake_money_rule", "condition": "world.first_food == 1",
            "effect": {"type": "signal", "event": "town_rule.unfunded"},
        },
    }
    for origin in ("god", None):
        result = town.platform.submit_world_change("god", proposal, origin_role=origin)
        assert result["status"] == "rejected"
        assert result["failed_check"] == "rule_effect_unenforced"
    balance = town.platform.submit_world_change("town_steward", {
        "change_type": "world_property", "summary": "Put money into the town ledger.",
        "scope": "town ledger", "property": "public_cash", "value": 10000,
    })
    assert balance["failed_check"] == "cash_account_settlement_required"
    assert cash_total(town) == 20000


def test_unknown_rule_behavior_offers_registered_names_without_changing_the_rule(town):
    platform = town.platform
    rule = {"id": "lease_when_beds_available", "condition": "world.migration_beds == 0",
            "effect": {"type": "behavior_constraint"}, "behavior_names": ["长租床占床"]}
    proposal = {"change_type": "rule", "summary": "余床用尽时不能再预订长租床。", "rule": rule}
    rejected = platform.submit_world_change("god", proposal, origin_role="god")
    assert rejected["status"] == "rejected" and rejected["failed_check"] == "rule_schema"
    assert "顾禾自付长租床钱" in rejected["message"]
    assert rule["id"] not in {item["id"] for item in platform.rule_compiler.all_rules()}
    rule["behavior_names"] = ["顾禾自付长租床钱"]
    accepted = platform.submit_world_change("god", proposal, origin_role="god")
    assert accepted["status"] == "accepted", accepted


def test_rule_planning_catalog_shows_behaviors_for_the_actual_objective(town):
    platform = town.platform
    metadata = platform.store.repositories.metadata
    for objective, expected in [("明确长租床的分配、登记与入住办法", "顾禾自付长租床钱"),
                                ("到石湾验收矿料、交付修具", "把已锁款的矿送到石湾")]:
        with platform.store.transaction():
            metadata.set("season_plan", {"target_cell": "rule", "status": "active", "mainline": {"objective": objective}})
        view = platform.view.build_decision_view("god", role="god")
        offered = [item["name"] for item in view["world_index"]["behaviors"][:6]]
        assert expected in offered, offered
        assert len(view["world_index"]["behaviors"]) <= view["world_index"]["limit"]


def test_housing_rule_prompt_links_a_paid_bed_to_its_eligibility_fields(town):
    platform = town.platform
    metadata = platform.store.repositories.metadata
    with platform.store.transaction():
        metadata.set("season_plan", {"target_cell": "rule", "status": "active",
                                     "mainline": {"objective": "明确长租床的分配、登记与入住办法",
                                                  "player_choice": "先补床或先登记", "source_event_id": 1}})
    view = platform.view.build_decision_view("god", role="god")
    options = {item["ref"]: item for item in view["world_index"]["behaviors"][:6]}
    current = metadata.world_properties()
    assert options["lie_down_after_shift"]["eligibility_fields"] == {"resident_moved": current["resident_moved"]}
    assert "migration_beds" in options["rent_long_bed"]["eligibility_fields"]
    prompt, _ = render_context_with_metrics(view, "god_structural")
    fields = prompt.split("<rule_condition_fields>", 1)[1].split("</rule_condition_fields>", 1)[0]
    assert 'world["resident_moved"]' in fields and 'world["migration_beds"]' in fields
    line = next(line for line in prompt.splitlines() if "BT: 晚班后回长租床歇脚" in line)
    assert f"resident_moved={current['resident_moved']}" in line
    assert "bay_guest_funds" not in line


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
            "location_id": "river_kitchen", "action_id": "settle_order", "parameters": {"kind": "serve_first"}, "summary": "另一笔饭款已经结清。",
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
    assert run_simulation(town.platform, 70, providers={}).end_minute == 710
    view = town.player_view(PLAYER)
    assert view["world_properties"]["guest_deposits"] == 2
    assert view["world_properties"]["holding_inn_cash"] == 190
    assert view["world_properties"]["reed_guest_funds"] == view["world_properties"]["bay_guest_funds"] == 0
    arrivals = store.repositories.events.recent_events_by_types(["town.guest_arrived"])
    assert sorted((row["guest"], row["paid"]) for row in arrivals) == [("bay", 95), ("reed", 95)]
    start(town, "close_first_stay")
    assert finish(town)["inventory"]["coin"] == 610
    assert cash_total(town) == 20000


def inn_choice(town: ControlService, behavior: str, entry: str) -> dict:
    start(town, behavior, parameters={"entry_id": entry})
    return finish(town)


def stage_inn_actor(
    town: ControlService, actor: str, location: str, supplies: dict | None = None, *, rested: bool = False,
) -> None:
    store = town.platform.store
    with store.transaction():
        person = store.repositories.entities.get_agent(actor)
        person["initial_state"].update(location_id=location, stamina=96 if rested else 72)
        person["needs"].update(hydration=96 if rested else 60, satiety=96 if rested else 78)
        person["inventory"].update(supplies or {})
        store.repositories.entities.update_agent(actor, person)


def test_day_counter_pays_for_a_real_bench_before_night(town: ControlService) -> None:
    start(town, "open_inn")
    finish(town)
    opened = inn_choice(town, "inn_operate", "open_day")
    assert opened["inventory"]["coin"] == 410
    assert opened["world_properties"]["inn_day_water"] == 1
    run_simulation(town.platform, 55, providers={})
    settled = town.player_view(PLAYER)
    props = settled["world_properties"]
    receipt, = town.platform.store.repositories.events.recent_events_by_types(["town.inn_day_service"])
    assert 0 < receipt["world_minute"] < 360 and receipt["paid"] == 35
    assert props["inn_day_water"] == 0 and props["inn_day_visits"] == 1
    assert props["holding_inn_cash"] == 35
    assert (props["inn_guest_water"], props["inn_guest_food"], props["guest_deposits"]) == (2, 2, 0)
    assert inn_choice(town, "inn_fittings", "buy_bench")["inventory"]["inn_bench"] == 1
    placed = inn_choice(town, "inn_fittings", "place_bench_hall")
    assert placed["world_properties"]["holding_inn_cash"] == 5
    assert (placed["world_properties"]["inn_bench_position"], placed["world_properties"]["inn_day_seats"]) == ("hall", 2)
    assert placed["inventory"].get("inn_bench", 0) == 0
    assert inn_choice(town, "inn_fittings", "move_bench_window")["world_properties"]["inn_bench_position"] == "window"
    removed = inn_choice(town, "inn_fittings", "remove_bench")
    assert removed["inventory"]["inn_bench"] == 1
    assert removed["world_properties"]["inn_day_seats"] == 1
    assert cash_total(town) == 20000


def test_inn_seats_and_locker_are_held_until_the_customer_finishes(town: ControlService) -> None:
    start(town, "open_inn")
    finish(town)
    stage_inn_actor(town, PLAYER, "south_inn", {"inn_locker": 1, "inn_bench": 1})
    inn_choice(town, "inn_operate", "open_day")
    inn_choice(town, "inn_operate", "buy_day_water")
    inn_choice(town, "inn_fittings", "place_bench_hall")
    blocked = town.player_act({"player_id": PLAYER, "behavior_ref": "behavior:inn_fittings",
                               "parameters": {"entry_id": "place_locker_hall"}})
    assert blocked["status"] == "rejected"
    inn_choice(town, "inn_fittings", "place_locker_door")
    customers = ("grocer_luxian", "wood_wuzhi")
    for actor in (*customers, "carrier_ruansheng"):
        stage_inn_actor(town, actor, "south_inn", {"water": 1})
        start(town, "visit_inn_day", actor)
        town.platform.step()
    props = town.platform.store.repositories.metadata.world_properties()
    assert props["inn_day_seats"] == props["inn_lockers"] == 0
    assert town.platform.store.repositories.entities.get_agent("carrier_ruansheng")["inventory"].get("water", 0) == 0
    for entry in ("remove_bench", "move_bench_window", "remove_locker", "move_locker_counter"):
        rejected = town.player_act({"player_id": PLAYER, "behavior_ref": "behavior:inn_fittings",
                                    "parameters": {"entry_id": entry}})
        assert rejected["status"] == "rejected"
    for actor in (*customers, "carrier_ruansheng"):
        result = finish(town, actor)
    props = result["world_properties"]
    assert props["inn_day_seats"] == 2 and props["inn_lockers"] == 1
    assert props["holding_inn_cash"] == 100
    assert town.platform.store.repositories.entities.get_agent("carrier_ruansheng")["inventory"]["water"] == 1


def test_inn_day_restock_pays_host_and_supplier_without_touching_night_stores(town: ControlService) -> None:
    start(town, "open_inn")
    finish(town)
    start(town, "hire_inn_host")
    finish(town)
    inn_choice(town, "inn_operate", "open_day")
    stage_inn_actor(town, "grocer_luxian", "south_inn")
    start(town, "visit_inn_day", "grocer_luxian")
    before = finish(town, "grocer_luxian")["world_properties"]
    staff = "host_hefeng"
    stage_inn_actor(town, staff, "water_court", rested=True)
    store = town.platform.store
    wage_before = store.repositories.entities.get_agent(staff)["inventory"]["coin"]
    intent = BehaviorIntent.from_json({"behavior_ref": "resident_routine"}, actor_id=staff)
    assert town.platform.submit_behavior(intent, configured_routine=True)["status"] == "accepted"
    after = finish(town, staff)["world_properties"]
    assert before["inn_day_water"] == 0 and after["inn_day_water"] == 1
    assert after["holding_inn_cash"] == before["holding_inn_cash"] - 15
    assert after["coop_cash"] == before["coop_cash"] + 10
    assert store.repositories.entities.get_agent(staff)["inventory"]["coin"] == wage_before + 5
    assert (after["inn_guest_water"], after["inn_guest_food"], after["first_stay"]) == (2, 2, 0)


def test_washstand_expands_night_offer_and_reserves_extra_water(town: ControlService) -> None:
    start(town, "open_inn")
    finish(town)
    stage_inn_actor(town, PLAYER, "south_inn", {"inn_washstand": 1})
    inn_choice(town, "inn_fittings", "place_wash_window")
    visitor = "grocer_luxian"
    stage_inn_actor(town, visitor, "south_inn")
    store = town.platform.store
    with store.transaction():
        person = store.repositories.entities.get_agent(visitor)
        person["needs"]["satiety"] = 40
        store.repositories.entities.update_agent(visitor, person)
        store.repositories.metadata.set("world_minute", 640)
        town.platform._services.tick.set_world_property("first_stay", 1)
        town.platform._services.tick.set_world_property("inn_beds", 2)
    before = store.repositories.metadata.world_properties()
    wallet = store.repositories.entities.get_agent(visitor)["inventory"]["coin"]
    start(town, "stay_at_player_inn", visitor)
    town.platform.step()
    reserved = store.repositories.metadata.world_properties()
    assert reserved["inn_wash_slot"] == 0 and reserved["inn_guest_water"] == before["inn_guest_water"] - 2
    blocked = town.player_act({"player_id": PLAYER, "behavior_ref": "behavior:inn_fittings",
                               "parameters": {"entry_id": "remove_wash"}})
    assert blocked["status"] == "rejected"
    after = finish(town, visitor)["world_properties"]
    assert after["inn_wash_slot"] == 1 and after["inn_beds"] == before["inn_beds"]
    assert store.repositories.entities.get_agent(visitor)["inventory"]["coin"] == wallet - 115
    assert after["holding_inn_cash"] == before["holding_inn_cash"] + 115


def test_inn_research_and_two_urns_change_actual_production_and_trade(town: ControlService) -> None:
    start(town, "open_inn")
    finish(town)
    stage_inn_actor(town, PLAYER, "south_inn", {"fuel": 3, "water": 4, "cloth": 2, "repair_kit": 2, "board": 2})
    before_study = town.player_act({"player_id": PLAYER, "behavior_ref": "behavior:study_inn_thermal"})
    assert before_study["status"] == "rejected"
    inn_choice(town, "inn_operate", "open_day")
    inn_choice(town, "inn_operate", "buy_day_water")
    for actor in ("grocer_luxian", "wood_wuzhi"):
        stage_inn_actor(town, actor, "south_inn")
        start(town, "visit_inn_day", actor)
        finish(town, actor)
    before = inn_choice(town, "inn_operate", "brew_one")
    assert before["world_properties"]["inn_day_tea"] == 1
    start(town, "study_inn_thermal")
    learned = finish(town)
    assert learned["world_properties"]["inn_thermal_tech"] == 1
    assert learned["inventory"]["fuel"] == before["inventory"]["fuel"] - 1
    assert learned["inventory"]["coin"] == before["inventory"]["coin"] - 35
    receipts = town.platform.store.repositories.events
    assert receipts.recent_events_by_types(["research.completed"], actor_id=PLAYER)
    for _ in range(2):
        built = inn_choice(town, "inn_workshop", "make_urn")
    assert built["inventory"]["thermal_urn"] == 2
    assert all(built["inventory"].get(item, 0) == 0 for item in ("board", "cloth", "repair_kit"))
    start(town, "travel", parameters={"location_id": "south_inn"})
    finish(town)
    inn_choice(town, "inn_fittings", "place_urn_counter")
    upgraded = inn_choice(town, "inn_operate", "brew_two")
    assert upgraded["world_properties"]["inn_day_tea"] == 3
    assert upgraded["inventory"]["fuel"] == 0 and upgraded["inventory"]["water"] == 1
    inn_choice(town, "inn_operate", "close_day")
    start(town, "travel", parameters={"location_id": "river_kitchen"})
    finish(town)
    sold = inn_choice(town, "inn_workshop", "sell_urn_kitchen")
    assert sold["world_properties"]["kitchen_urn_installed"] == 1
    assert sold["inventory"]["coin"] == upgraded["inventory"]["coin"] + 230
    assert "kitchen_tea" in {item["id"] for item in sold["nearby_entities"]}
    chef = "cook_xunlian"
    stage_inn_actor(town, chef, "river_kitchen", rested=True)
    intent = BehaviorIntent.from_json({"behavior_ref": "resident_routine"}, actor_id=chef)
    assert town.platform.submit_behavior(intent, configured_routine=True)["status"] == "accepted"
    restocked = finish(town, chef)["world_properties"]
    assert restocked["kitchen_tea"] == 2
    assert restocked["kitchen_water"] == sold["world_properties"]["kitchen_water"] - 2
    assert restocked["kitchen_fuel"] == sold["world_properties"]["kitchen_fuel"] - 1
    inn_closed = town.player_act({"player_id": PLAYER, "behavior_ref": "behavior:inn_operate",
                                  "parameters": {"entry_id": "close_day"}})
    assert inn_closed["status"] == "rejected"
    stage_inn_actor(town, "clerk_xuwen", "river_kitchen")
    start(town, "visit_inn_day", "clerk_xuwen")
    traded = finish(town, "clerk_xuwen")["world_properties"]
    assert traded["kitchen_tea"] == 1 and traded["kitchen_cash"] == restocked["kitchen_cash"] + 45
    assert cash_total(town) == 20000


@pytest.mark.parametrize("failed_at", [0, 100])
def test_failed_resident_schedule_reconsiders_its_branches_after_its_idle_interval(town, failed_at):
    platform = town.platform
    actor = "miner_guhe"
    repo = platform.store.repositories
    with platform.store.transaction():
        agent = repo.entities.get_agent(actor)
        agent["initial_state"]["status"] = "failed"
        failure = repo.events.append_event("behavior.failed", actor, failed_at, {})
        agent["initial_state"]["blocked_behaviors"] = {
            "resident_routine": {"result": "An earlier shift was denied.", "failed_at": failed_at, "failed_event_id": failure},
            "drink": {"result": "A drink was unavailable.", "failed_at": failed_at, "failed_event_id": failure},
        }
        repo.entities.update_agent(actor, agent)
        repo.metadata.set("world_minute", failed_at + 49)

    def attempt(behavior, *, schedule=False):
        intent = BehaviorIntent.from_json({"behavior_ref": f"behavior:{behavior}"}, actor_id=actor)
        return platform.submit_behavior(intent, configured_routine=schedule)

    assert attempt("resident_routine", schedule=True)["failed_check"] == "failed_behavior_blocked"
    with platform.store.transaction():
        repo.metadata.set("world_minute", failed_at + 50)
    assert attempt("drink")["failed_check"] == "failed_behavior_blocked"
    assert attempt("resident_routine", schedule=True)["status"] == "accepted"


def test_gate_town_shares_routines_and_bounds_model_action_context(town: ControlService) -> None:
    store = town.platform.store
    actors = {row["id"]: row for row in store.repositories.entities.list_agents() if row["id"] != PLAYER}
    assert len(actors) == 26
    assert {row["routine_bt_id"] for row in actors.values()} == {"resident_routine"}
    catalog = store.repositories.entities.behavior_catalog()
    package = compile_package(WORLD)
    assert set(catalog.templates) == {item["id"] for item in package.template["bt_templates"]}
    assert set(catalog.entries) == {item["id"] for item in package.runtime.behaviors if "bt" in item}
    assert all("nodes" not in entry for entry in catalog.entries.values())
    assert catalog.entries["buy_water"]["bt"] == "common.go_and_act"
    for agent in ("freight_broker", "town_steward", "workshop_master", PLAYER):
        context = town.platform.decision_view(agent)
        prompt, _ = render_context_with_metrics(context, "Choose your next action.", protect_required=True)
        section = prompt.split("<executable_behaviors>", 1)[1].split("</executable_behaviors>", 1)[0]
        assert context["behavior_prompt_limit"] == 8
        assert "resident_routine" not in section and "steps:" not in section
        shortlist = section.count("<behavior>") + section.count("\n      - ")
        if "<blocked_behaviors>" in prompt:
            blocked = prompt.split("<blocked_behaviors>", 1)[1].split("</blocked_behaviors>", 1)[0]
            shortlist += blocked.count("\n    - choice:")
        assert 0 < shortlist <= 8
        assert len(section) < 3200
    tools = AgentToolExecutor(town.platform, role="agent_decision", actor_id="freight_broker")
    first = tools.execute("query_behavior_catalog", {"limit": 12})
    second = tools.execute("query_behavior_catalog", {"offset": first["next_offset"]})
    assert len(first["behaviors"]) == len(second["behaviors"]) == 8
    assert first["behaviors"] != second["behaviors"]
    assert all("steps" not in row for row in first["behaviors"] + second["behaviors"])
    assert tools.execute("query_behavior_catalog", {"query": "居民日常排班"})["matched"] == 0
    intent = BehaviorIntent.from_json({"behavior_ref": "resident_routine"}, actor_id="grocer_luxian")
    assert town.platform.submit_behavior(intent)["status"] == "rejected"


def test_gate_town_wakes_god_after_one_unchanged_structural_window(town: ControlService) -> None:
    store = town.platform.store
    observe = town.platform._services.stagnation.emit_stagnation_signal
    with store.transaction():
        store.repositories.metadata.set("world_minute", 2880)
        assert observe(2880) is None
        store.repositories.metadata.set("world_minute", 5760)
        signal = observe(5760)
        assert signal is not None
        assert observe(5761) is None
    tasks = [row for row in town.platform.ready_evolution_tasks() if row["role"] == "god"]
    evidence = [event for row in tasks for event in row["source_events"] if event["event_id"] == signal]
    assert len(evidence) == 1
    assert evidence[0]["event_type"] == "world.stagnation"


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


def endorse(town, policy):
    actor = {"commons": "cook_xunlian", "trade": "freight_broker", "housing": "orderly_fenghe"}[policy]
    start(town, f"endorse_{policy}", actor)
    finish(town, actor)


def test_charters_can_change_in_a_new_season_with_settled_economy_intact(town):
    for key in ("start_food", "call_meeting", "charter_commons"):
        if key == "charter_commons":
            endorse(town, "commons")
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
        if key == "charter_housing":
            endorse(town, "housing")
        start(town, key)
        finish(town)
    state = town.player_view(PLAYER)["world_properties"]
    assert state["town_charter"] == 3
    assert state["public_cash"] == 2720
    assert state["mutual_cash"] == 0
    assert state["inn_cash"] == 1160
    assert state["migration_beds"] == 2
    assert cash_total(town) == 20000


def test_freight_gate_charges_both_directions_and_reports_the_actual_destination(town):
    store = town.platform.store
    repo = store.repositories
    before = town.player_view(PLAYER)
    guide = next(row for row in before["action_guide"]["entries"] if row["ref"] == "behavior:restore_gate")
    assert (guide["route"]["from"], guide["route"]["to"], guide["route"]["after"], guide["route"]["fee"]) == (
        "北棚货场", "石湾站", 9, "25 分",
    )
    stage_inn_actor(town, PLAYER, "north_shed")
    with store.transaction():
        town.platform._services.tick.set_world_property("gate_status", 1)
    for count, (behavior, destination) in enumerate([("use_gate", "stone_bay"), ("return_gate", "north_shed")], 1):
        start(town, behavior)
        view = finish(town)
        assert repo.entities.get_agent(PLAYER)["initial_state"]["location_id"] == destination
        assert view["world_properties"]["toll_cash"] == before["world_properties"]["toll_cash"] + count * 25
        assert view["world_properties"]["gate_crossings"] == count
        assert view["inventory"]["coin"] == before["inventory"]["coin"] - count * 25
        receipt = repo.events.recent_events_by_types(["town.gate_crossed"])[0]
        assert (receipt["action_id"], receipt["location_id"]) == ("cross_route", destination)


def test_paid_public_works_changes_the_actual_route(town):
    store = town.platform.store
    assert route_minutes(store, "reed_fields", "south_clinic") == 17
    road = next(row for row in town.player_view(PLAYER)["action_guide"]["entries"]
                if row["ref"] == "behavior:build_clinic_path")
    assert road["route"] == {"from": "芦田药圃", "to": "南巷诊所", "before": 17, "after": 8, "fee": ""}
    assert road["terms"] == [{"place": "", "give": "200 分、2 修具", "get": ""}]
    assert not road["done"] and any("修具还差 2" in reason for reason in road["reasons"])
    for key in ("start_food", "call_meeting", "charter_commons", "forge_shift", "buy_tool", "buy_tool", "build_clinic_path"):
        if key == "charter_commons":
            endorse(town, "commons")
        start(town, key)
        view = finish(town)
    assert view["world_properties"]["clinic_path"] == 1
    assert route_minutes(store, "reed_fields", "south_clinic") == 8
    road = next(row for row in view["action_guide"]["entries"] if row["ref"] == "behavior:build_clinic_path")
    assert road["done"] and road["route"]["before"] == road["route"]["after"] == 8
    assert view["street_scene"]["highlights"][0]["visual"] == "open-route"
    assert not store.repositories.events.recent_events_by_types(["route.used"])
    with store.transaction():
        town.platform._services.tick.set_world_property("clinic_herbs", 3)
    carrier = "orderly_fenghe"
    start(town, "carry_herbs", carrier)
    finish(town, carrier)
    start(town, "carry_herbs_resume", carrier)
    finish(town, carrier)
    receipt, = store.repositories.events.recent_events_by_types(["route.used"])
    assert (receipt["actor_id"], receipt["from"], receipt["location_id"], receipt["minutes"]) == (
        carrier, "reed_fields", "south_clinic", 8,
    )
    start(town, "travel", parameters={"location_id": "south_clinic"})
    clinic = finish(town)
    assert any(moment["actor"] == "冯禾" and "实走 8 分钟" in moment["text"]
               for moment in clinic["street_scene"]["local_moments"])


def test_food_offer_uses_the_current_kiln_yield_for_material_costs(town):
    def quotes():
        return {row["ref"].removeprefix("behavior:"): row for row in town.player_view(PLAYER)["action_guide"]["entries"]}

    before = quotes()
    assert before["sell_inn_meals"]["resale"] == {
        "cost": 27.5, "revenue": 80, "margin": 52.5, "unit": "分", "allocated": True,
    }
    assert before["sell_own_meals"]["resale"]["margin"] == 85
    with town.platform.store.transaction():
        town.platform._services.tick.set_world_property("kiln_upgrade", 1)
    after = quotes()
    assert after["cook_own"]["terms"][0]["get"] == "10 温饭"
    assert after["sell_inn_meals"]["resale"]["margin"] == 58
    assert after["sell_own_meals"]["resale"]["margin"] == 96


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
        tick = platform._services.tick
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
        town.platform._services.tick.set_world_property("meal_price", 38)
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
            platform._services.tick.set_world_property(key, quantity)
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
        platform._services.tick.set_world_property("bay_ore", 20)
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
    assert {event["parameters"]["kind"] for event in operations if event["action_id"] == "work_shift"} >= {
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
        if key == "charter_housing":
            endorse(town, "housing")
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
            "nodes": [{"type": "action", "action_id": "work_shift", "parameters": {"kind": "harvest_grain"}}],
        },
        "assign_to": ["何汀"],
    })
    assert assignment["status"] == "accepted", assignment
    farmer = "farmer_heting"
    run_simulation(platform, 1, providers={})
    agent = platform.store.repositories.entities.get_agent(farmer)
    assert agent["initial_state"]["active_behavior_id"] == "new_grain_shift"
    finish(town, farmer)
    agent = platform.store.repositories.entities.get_agent(farmer)
    assert agent["behavior_assignments"][-1]["status"] == "completed"


def test_public_food_can_be_bought_again_when_the_relief_account_runs_low(town):
    store = town.platform.store
    tick = town.platform._services.tick
    with store.transaction():
        tick.set_world_property("public_cash", 800)
        tick.set_world_property("relief_cash", 40)
        tick.set_world_property("inn_cash", 4360)
        tick.set_world_property("kitchen_meals", 16)
        tick.set_world_property("public_food", 0)
    start(town, "refill_relief_fund")
    state = finish(town)["world_properties"]
    assert state["public_cash"] == 700
    assert state["relief_cash"] == 140
    before = state["kitchen_cash"]
    start(town, "buy_relief", "town_steward")
    state = finish(town, "town_steward")["world_properties"]
    assert state["relief_cash"] == 0
    assert state["public_food"] == 4
    assert state["kitchen_meals"] == 12
    assert state["kitchen_cash"] == before + 140
    assert state["relief_slot"] == 1


def test_relief_buys_affordable_stock_and_keeps_the_locked_price(town):
    store = town.platform.store
    tick = town.platform._services.tick
    with store.transaction():
        tick.set_world_property("relief_cash", 40)
        tick.set_world_property("inn_cash", 2160)
        tick.set_world_property("kitchen_meals", 1)
        tick.set_world_property("public_food", 0)
    start(town, "buy_relief", "town_steward")
    town.platform.step()
    view = town.player_view(PLAYER)["world_properties"]
    assert (view["relief_cash"], view["kitchen_meals"], view["relief_slot"]) == (5, 0, 0)
    with store.transaction():
        tick.set_world_property("meal_price", 42)
    view = finish(town, "town_steward")["world_properties"]
    assert view["public_food"] == 1
    assert view["kitchen_cash"] == 1235
    assert view["relief_slot"] == 1
    receipt, *_ = store.repositories.events.recent_events_by_types(["town.relief_fulfilled"])
    assert (receipt["units"], receipt["paid"]) == (1, 35)


def test_charter_feeds_a_poor_resident_from_the_actual_available_counter(town):
    store = town.platform.store
    repo = store.repositories
    tick = town.platform._services.tick
    actor = "miner_guhe"
    with store.transaction():
        person = repo.entities.get_agent(actor)
        person["initial_state"]["location_id"] = "water_court"
        funds = person["inventory"].pop("coin")
        person["inventory"]["meal"] = 0
        person["needs"]["satiety"] = 22
        repo.entities.update_agent(actor, person)
        world = repo.metadata.world_properties()
        tick.set_world_property("inn_cash", world["inn_cash"] + funds + world["relief_cash"])
        for key, value in {"town_charter": 1, "public_food": 0, "kitchen_meals": 9, "relief_cash": 0}.items():
            tick.set_world_property(key, value)
    intent = BehaviorIntent.from_json({"behavior_ref": "ration_meal"}, actor_id=actor)
    for key, blocked, restored in [
        ("town_charter", 2, 1), ("kitchen_meals", 8, 9),
        ("kitchen_cash", 329, world["kitchen_cash"]), ("relief_cash", world["meal_price"], 0),
    ]:
        with store.transaction():
            tick.set_world_property(key, blocked)
        assert town.platform.submit_behavior(intent)["status"] == "rejected", key
        with store.transaction():
            tick.set_world_property(key, restored)
    start(town, "ration_meal", actor)
    state = finish(town, actor)["world_properties"]
    person = repo.entities.get_agent(actor)
    assert person["initial_state"]["location_id"] == "river_kitchen"
    assert person["inventory"]["meal"] == 1
    assert (state["public_food"], state["kitchen_meals"]) == (0, 8)
    assert state["kitchen_cash"] == world["kitchen_cash"]
    receipt, = repo.events.recent_events_by_types(["town.charter_meal_claimed"])
    assert (receipt["actor_id"], receipt["location_id"], receipt["units"]) == (actor, "river_kitchen", 1)
    start(town, "eat", actor)
    finish(town, actor)
    person = repo.entities.get_agent(actor)
    assert person["inventory"].get("meal", 0) == 0 and person["needs"]["satiety"] >= 90
    with store.transaction():
        person["needs"]["satiety"] = 22
        repo.entities.update_agent(actor, person)
        tick.set_world_property("public_food", 1)
        tick.set_world_property("kitchen_meals", 9)
    start(town, "ration_meal", actor)
    state = finish(town, actor)["world_properties"]
    assert repo.entities.get_agent(actor)["initial_state"]["location_id"] == "water_court"
    assert (state["public_food"], state["kitchen_meals"]) == (0, 9)
    assert len(repo.events.recent_events_by_types(["town.charter_meal_claimed"])) == 1


@pytest.mark.parametrize("public_at_arrival", [0, 21])
def test_chef_can_deliver_her_own_surplus_or_bring_the_real_basket_back(town, public_at_arrival):
    store = town.platform.store
    repo = store.repositories
    tick = town.platform._services.tick
    actor = "cook_xunlian"
    with store.transaction():
        world = repo.metadata.world_properties()
        balances = {"public_cash": 160, "relief_cash": 0, "coop_cash": 400}
        freed = sum(world[key] - value for key, value in balances.items())
        for key, value in {**balances, "inn_cash": world["inn_cash"] + freed,
                           "public_food": 0, "town_charter": 2, "kitchen_meals": 12}.items():
            tick.set_world_property(key, value)
    intent = BehaviorIntent.from_json({"behavior_ref": "deliver_kitchen_relief"}, actor_id=actor)
    for key, value, original in [
        ("kitchen_meals", 11, 12), ("kitchen_cash", 329, world["kitchen_cash"]),
        ("public_cash", 160 + world["meal_price"], 160), ("coop_cash", 400 + world["meal_price"], 400),
        ("town_charter", 1, 2),
    ]:
        with store.transaction():
            tick.set_world_property(key, value)
        assert town.platform.submit_behavior(intent)["status"] == "rejected"
        with store.transaction():
            tick.set_world_property(key, original)
    start(town, "deliver_kitchen_relief", actor)
    packed = finish(town, actor)["world_properties"]
    assert (packed["kitchen_meals"], packed["public_food"]) == (8, 0)
    assert repo.entities.get_agent(actor)["inventory"]["parcel_relief_meals"] == 4
    with store.transaction():
        tick.set_world_property("public_food", public_at_arrival)
    start(town, "deliver_kitchen_relief", actor)
    after = finish(town, actor)["world_properties"]
    person = repo.entities.get_agent(actor)
    assert not person["inventory"].get("parcel_relief_meals")
    if public_at_arrival == 0:
        assert (after["public_food"], after["kitchen_meals"]) == (4, 8)
        destination, event = "water_court", "town.kitchen_relief_delivered"
    else:
        assert (after["public_food"], after["kitchen_meals"]) == (21, 12)
        destination, event = "river_kitchen", "town.kitchen_relief_returned"
    assert person["initial_state"]["location_id"] == destination
    receipt, = repo.events.recent_events_by_types([event])
    assert (receipt["units"], receipt["actor_id"], receipt["location_id"]) == (4, actor, destination)
    start(town, "travel", parameters={"location_id": destination})
    scene = finish(town)["street_scene"]
    assert any(moment["actor"] == "荀莲" and moment["event_id"] == receipt["event_id"]
               for moment in scene["local_moments"])
    assert after["town_charter"] == 2 and cash_total(town) == 20000


def test_small_market_prices_can_move_inside_the_configured_band():
    assert market_quote(10, 9, available=0, target=50) == 10
    assert market_quote(10, 9, available=100, target=50) == 8
    assert market_quote(10, 6, available=100, target=50) == 6
    assert market_quote(10, 15, available=0, target=50) == 15


def test_bay_tools_replenish_the_real_ore_budget(town):
    trader = "bay_broker_wenlu"
    store = town.platform.store
    tick = town.platform._services.tick
    with store.transaction():
        tick.set_world_property("bay_cash", 185)
        tick.set_world_property("reed_cash", 1765)
        tick.set_world_property("bay_ore", 8)
    start(town, "forge_bay_tools", trader)
    before = finish(town, trader)["world_properties"]
    assert (before["bay_cash"], before["bay_ore"], before["bay_tools"], before["coop_cash"]) == (85, 4, 4, 2440)
    start(town, "ship_bay_tools", trader)
    loaded = finish(town, trader)["world_properties"]
    assert (loaded["bay_tool_escrow"], loaded["bay_tool_lot"], loaded["bay_tools"]) == (270, 0, 2)
    start(town, "deliver_bay_tools", trader)
    after = finish(town, trader)["world_properties"]
    assert (after["bay_cash"], after["bay_tool_escrow"], after["reed_tools"], after["reed_cash"]) == (355, 0, 2, 1495)
    assert store.repositories.entities.get_agent(trader)["initial_state"]["location_id"] == "reed_bank"
    assert store.repositories.events.recent_events_by_types(["town.bay_tools_settled"])[0]["paid"] == 270


def test_gate_plot_trial_sales_and_expiry_preserve_property_and_receipts(town):
    store = town.platform.store
    start(town, "trial_gate_plot")
    view = finish(town)
    assert view["world_properties"]["plot_owner"] == PLAYER
    assert view["world_properties"]["plot_key"] == 0
    assert view["world_properties"]["public_cash"] == 3020
    assert view["world_properties"]["plot_capacity"] == 3
    start(town, "stock_plot_meal")
    finish(town)
    buyer = "cook_xunlian"
    with store.transaction():
        agent = store.repositories.entities.get_agent(buyer)
        agent["needs"]["satiety"] = 30
        store.repositories.entities.put_agent(buyer, agent, agent["name"])
    start(town, "buy_plot_meal", buyer)
    view = finish(town, buyer)
    assert view["world_properties"]["plot_funds"] == 35
    assert view["world_properties"]["plot_meals"] == 0
    assert view["holding_reports"]["gate_plot"]["receipts"][0]["actor"] == "荀莲"
    start(town, "eat", buyer)
    finish(town, buyer)
    assert store.repositories.entities.get_agent(buyer)["needs"]["satiety"] > 60
    for _ in range(122):
        town.platform.step()
    expired = town.player_view(PLAYER)
    assert next(p for p in expired["pursuits"] if p["id"] == "shop")["title"] == "两小时的试摆结束了"
    start(town, "draw_plot_funds")
    view = finish(town)
    assert view["inventory"]["coin"] == 615
    start(town, "release_trial_plot")
    assert finish(town)["world_properties"]["plot_key"] == 1


def test_trial_customer_remembers_the_seller_at_the_clinic(town):
    runner = SimulationRunner(town.platform, {})
    store = town.platform.store
    repo = store.repositories
    buyer = "orderly_fenghe"
    for action in ("trial_gate_plot", "stock_plot_meal", "wait_for_plot_customer"):
        start(town, action)
        runner.run(60, require_running=False, until_actor_idle=PLAYER)
    receipt, = repo.events.recent_events_by_types(["town.plot_sale"])
    assert (receipt["actor_id"], receipt["seller_id"], receipt["paid"]) == (buyer, PLAYER, 35)
    assert receipt["world_minute"] < repo.metadata.world_properties()["plot_trial_since"] + 120
    assert cash_total(town) == 20000

    start(town, "travel", parameters={"location_id": "south_clinic"})
    runner.run(20, require_running=False, until_actor_idle=PLAYER)
    assert town.player_view(PLAYER)["location"]["id"] == "south_clinic"
    reply = town.dialogue(PLAYER, buyer, "window_table", "晚班有地方吃饭了吗？", offline=True)
    assert reply["reply"]["status"] == "completed"
    assert "我从你柜上买了份温饭" in town.player_dialogue_history(PLAYER, buyer)["exchanges"][-1]["message"]

    resident = repo.entities.get_agent(buyer)
    unrelated = authored_reply(store, town.platform.conditions, resident, "window_table", speaker_id="innkeeper")
    assert unrelated == "值晚班时我倒希望有人留张桌。"


@pytest.mark.parametrize(("goods", "stage", "materials", "output"), [
    ("meal", 3, {"grain": 2, "fuel": 1, "water": 1}, 6),
    ("medicine", 4, {"herb": 2, "cloth": 1, "water": 1}, 3),
])
def test_named_store_layout_changes_its_actual_production(town, goods, stage, materials, output):
    store = town.platform.store
    with store.transaction():
        agent = store.repositories.entities.get_agent(PLAYER)
        agent["inventory"].update(materials)
        agent["inventory"]["repair_kit"] = 1
        agent["inventory"]["cloth"] = 2 + materials.get("cloth", 0)
        store.repositories.entities.put_agent(PLAYER, agent, agent["name"])
    start(town, "claim_gate_plot")
    finish(town)
    start(town, f"build_gate_{goods}_shop", parameters={"shop_name": "听雨小铺"})
    view = finish(town)
    assert view["world_properties"]["plot_name"] == "听雨小铺"
    assert view["world_properties"]["plot_stage"] == stage
    assert view["inventory"].get("repair_kit", 0) == 0
    assert view["inventory"]["coin"] == 360
    assert view["world_properties"]["workshop_cash"] == 1460
    start(town, f"make_plot_{goods}")
    view = finish(town)
    assert view["world_properties"]["plot_meals" if goods == "meal" else "plot_medicine"] == output
    start(town, "fit_plot_shelves")
    view = finish(town)
    assert view["world_properties"]["plot_capacity"] == 12
    assert view["world_properties"]["plot_has_workbench"] == 0
    assert not any(row["ref"] == f"behavior:make_plot_{goods}" for row in view["actions"])


def test_director_uses_live_commitment_and_waits_for_two_residents_to_use_a_new_place(town):
    platform = town.platform
    store = platform.store
    events = store.repositories.events
    metadata = store.repositories.metadata

    class Director:
        calls = 0

        def complete_json(self, *, system, context):
            self.calls += 1
            assert "你是门下小镇的导演" in system
            if self.calls == 2:
                assert "adopted_place" in context
                receipt = events.recent_events_by_types(["director.plan.completed"])[0]
                return {
                    "target_cell": "social", "gap_id": "adopted_place", "source_event_id": receipt["event_id"],
                    "reason": "工人已经用过，接着讨论谁维护。",
                    "objective": "让附近两个班组轮流维护。",
                    "player_choice": {"option_a": "共同出资", "option_b": "轮值班", "tradeoff": "现金换班次"},
                }
            assert "public_commitment" in context
            return {
                "target_cell": "place",
                "source_event_id": events.recent_events_by_types(["town.charter_signed"])[0]["event_id"],
                "reason": "为工人就近留一处可用的棚。",
                "objective": "在已有路边建成一处可用的歇脚棚。",
                "player_choice": {"option_a": "靠近公仓", "option_b": "靠近工坊", "tradeoff": "照顾供给或维修工班"},
            }

    provider = Director()
    assert run_director_turn(platform, provider, 480) is None
    assert provider.calls == 0
    for key in ("start_food", "call_meeting", "charter_commons"):
        if key == "charter_commons":
            endorse(town, "commons")
        start(town, key)
        finish(town)
    with store.transaction():
        metadata.set("world_minute", 480)
    plan = run_director_turn(platform, provider, 480)
    assert plan["mainline"]["gap_id"] == "public_commitment"
    displayed = town.player_view(PLAYER)["city_watch"]["direction"]
    assert displayed["stage"] == "镇上的新议题"
    assert displayed["objective"] == plan["mainline"]["objective"]
    assert "实" in displayed["evidence"] or "拨" in displayed["evidence"]
    assert any(task.get("season_plan", {}).get("plan_id") == plan["plan_id"] for task in platform.ready_evolution_tasks())
    created = platform.submit_entity_proposal("god", {
        "entity_type": "location", "name": "早班的歇脚地", "description": "沿水庭旧路可达。",
        "state": {"routes": ["water_court"], "route_distances": {"water_court": 3}, "public": True, "safe": True},
    })
    assert created["status"] == "accepted", created
    assert platform.plan_structure(960)["status"] == "active"
    assert events.recent_events_by_types(["director.plan.completed"]) == []
    place = created["entity_id"]
    with store.transaction():
        entities = store.repositories.entities
        player = entities.get_agent(PLAYER)
        player["inventory"].update(repair_kit=1, cloth=2)
        player["initial_state"]["stamina"] = 30
        entities.put_agent(PLAYER, player, player["name"])
    start(town, "travel", parameters={"location_id": place})
    finish(town)
    start(town, "prepare_waystation")
    finish(town)
    start(town, "rest_at_waystation")
    finish(town)
    assert platform.plan_structure(960)["status"] == "active"
    buyer = "cook_xunlian"
    with store.transaction():
        entities = store.repositories.entities
        agent = entities.get_agent(buyer)
        agent["initial_state"]["stamina"] = 45
        entities.put_agent(buyer, agent, agent["name"])
    assignment = platform.submit_definition_proposal("god", {
        "definition_type": "behavior", "name": "进早班歇脚棚补体力",
        "definition": {
            "id": "use_early_shift_shelter", "agent_label": "进早班歇脚棚补体力",
            "summary": "体力不足时去已落成的棚休息。",
            "entry_conditions": ["actor.state.stamina < 80"],
            "nodes": [
                {"type": "action", "action_id": "travel_to", "parameters": {"location_id": place}},
                {"type": "action", "action_id": "use_service", "parameters": {"kind": "rest_at_waystation", "location_id": place}},
            ],
        },
        "assign_to": ["荀莲"],
    })
    assert assignment["status"] == "accepted", assignment
    start(town, "use_early_shift_shelter", buyer)
    finish(town, buyer)
    next_plan = run_director_turn(platform, provider, 960)
    assert provider.calls == 2
    assert next_plan["mainline"]["gap_id"] == "adopted_place"
    assert next_plan["plan_id"] != plan["plan_id"]
    completed = metadata.get("last_completed_season_plan")
    assert completed["plan_id"] == plan["plan_id"]
    rest_event = events.recent_events_by_types(["town.waystation_used"])[0]
    assert completed["outcome_event_id"] == rest_event["event_id"]
    assert rest_event["actor_id"] == buyer
    assert completed["registration_event_id"] == created["event_id"]
    uses = events.events_by_ids(completed["use_event_ids"])
    assert [(use["actor_id"], use["location_id"]) for use in uses] == [(PLAYER, place), (buyer, place)]
    adoption = events.recent_events_by_types(["director.plan.completed"])[0]
    assert adoption["outcome_event_id"] == rest_event["event_id"]
    assert next_plan["mainline"]["source_event_id"] == adoption["event_id"]


def test_waystation_construction_has_to_be_funded(town):
    platform = town.platform
    proposal = {
        "entity_type": "location", "name": "山脚的歇脚地", "description": "在水庭和工人之间预留的地。",
        "state": {"routes": ["water_court"], "route_distances": {"water_court": 2}, "public": True, "safe": True},
    }
    invalid = platform.submit_entity_proposal("god", {**proposal, "state": {**proposal["state"], "rest_shelter": True}})
    assert invalid["status"] == "rejected"
    assert any("funded construction" in error for error in invalid["errors"])
    start(town, "start_food")
    finish(town)
    start(town, "call_meeting")
    finish(town)
    endorse(town, "housing")
    start(town, "charter_housing")
    view = finish(town)
    before = view["world_properties"]
    registered = platform.submit_entity_proposal("god", proposal)
    assert registered["status"] == "accepted", registered
    place = registered["entity_id"]
    built = platform.submit_definition_proposal("god", {
        "definition_type": "behavior", "name": "用议约经费建山脚歇脚棚",
        "definition": {
            "id": "build_hill_foot_shelter",
            "nodes": [
                {"type": "action", "action_id": "travel_to", "parameters": {"location_id": place}},
                {"type": "action", "action_id": "build_facility", "parameters": {"kind": "build_funded_waystation", "location_id": place}},
            ],
        },
        "assign_to": ["宋桥"],
    })
    assert built["status"] == "accepted", built
    worker = "carpenter_songqiao"
    start(town, "build_hill_foot_shelter", worker)
    after = finish(town, worker)["world_properties"]
    store = platform.store
    assert store.repositories.entities.get_entity(place)["initial_state"]["rest_shelter"] is True
    assert after["public_cash"] == before["public_cash"] - 265
    assert after["workshop_tools"] == before["workshop_tools"] - 1
    assert after["clinic_cloth"] == before["clinic_cloth"] - 2
    assert store.repositories.entities.get_agent(worker)["inventory"]["coin"] == 240
    nearby = ("town_steward", "water_yequ")
    with store.transaction():
        for resident in nearby:
            visitor = store.repositories.entities.get_agent(resident)
            visitor["initial_state"]["stamina"] = 50
            store.repositories.entities.put_agent(resident, visitor, visitor["name"])

    class ShelterDecision:
        def complete_json(self, **_):
            return {"choice": platform.store.repositories.entities.behavior_definition("rest_at_public_shelter")["agent_label"]}

    run_simulation(platform, 55, providers={"agent_decision": ShelterDecision()})
    visits = store.repositories.events.recent_events_by_types(["town.waystation_used"], location_id=place)
    assert set(nearby) <= {row["actor_id"] for row in visits}


def test_cistern_stores_and_releases_real_raw_water(town):
    platform = town.platform
    store = platform.store
    tick = platform._services.tick
    with store.transaction():
        agent = store.repositories.entities.get_agent(PLAYER)
        agent["inventory"].update(repair_kit=1, cloth=2)
        store.repositories.entities.put_agent(PLAYER, agent, agent["name"])
    start(town, "build_cistern")
    assert finish(town)["world_properties"]["cistern_built"] == 1
    start(town, "store_cistern_water", "water_yequ")
    state = finish(town, "water_yequ")["world_properties"]
    assert (state["cistern_raw"], state["raw_water"], state["water_stock"]) == (24, 48, 48)
    with store.transaction():
        tick.set_world_property("raw_water", 0)
    start(town, "release_cistern_water", "water_yequ")
    state = finish(town, "water_yequ")["world_properties"]
    assert (state["cistern_raw"], state["raw_water"]) == (0, 24)
    start(town, "filter_water", "water_yequ")
    assert finish(town, "water_yequ")["world_properties"]["water_stock"] == 72


def test_hired_shop_worker_uses_the_players_store_account(town):
    platform = town.platform
    store = platform.store
    with store.transaction():
        agent = store.repositories.entities.get_agent(PLAYER)
        agent["inventory"].update(repair_kit=1, cloth=2)
        store.repositories.entities.put_agent(PLAYER, agent, agent["name"])
    start(town, "claim_gate_plot")
    finish(town)
    start(town, "build_gate_meal_shop", parameters={"shop_name": "门口的火炉"})
    finish(town)
    start(town, "stock_plot_meal")
    finish(town)
    buyer, worker = "cook_xunlian", "server_mizhao"
    with store.transaction():
        person = store.repositories.entities.get_agent(buyer)
        person["needs"]["satiety"] = 32
        store.repositories.entities.put_agent(buyer, person, person["name"])
    start(town, "buy_plot_meal", buyer)
    finish(town, buyer)
    for action in ("fund_plot", "hire_plot_manager"):
        start(town, action)
        finish(town)
    before = town.player_view(PLAYER)
    start(town, "manage_plot_meal", worker)
    after = finish(town, worker)
    assert after["inventory"]["coin"] == before["inventory"]["coin"] == 235
    assert after["world_properties"]["plot_funds"] == 35
    assert after["world_properties"]["plot_meals"] == 4
    assert after["world_properties"]["plot_shift_slot"] == 1
    assert after["world_properties"]["kitchen_cash"] == before["world_properties"]["kitchen_cash"] + 100
    reported = after["holding_reports"]["gate_plot"]["receipts"]
    assert reported[0]["actor"] == "米照" and reported[0]["amount"] == -125


@pytest.mark.parametrize("return_cargo", [False, True])
def test_becoming_too_poor_for_a_whole_truck_still_allows_two_ore(town, return_cargo):
    for action in ("start_freight", "fund_freight", "hire_hauler"):
        start(town, action)
        finish(town)
    platform = town.platform
    store = platform.store
    tick = platform._services.tick
    carrier = "carrier_ruansheng"
    with store.transaction():
        world = store.repositories.metadata.world_properties()
        tick.set_world_property("reed_cash", world["reed_cash"] + world["bay_cash"] - 230)
        tick.set_world_property("bay_cash", 230)
        tick.set_world_property("shed_ore", 4)
    before = store.repositories.metadata.world_properties()
    wallet = store.repositories.entities.get_agent(carrier)["inventory"]["coin"]
    start(town, "haul_small", carrier)
    loaded = finish(town, carrier)["world_properties"]
    assert loaded["haul_small_buyer"] == 130
    assert loaded["haul_small_cost"] == 115
    assert loaded["freight_slots"] == 0
    if return_cargo:
        with store.transaction():
            tick.set_world_property("bay_ore", 23)
    intent = BehaviorIntent.from_json({"behavior_ref": "resident_routine"}, actor_id=carrier)
    assert platform.submit_behavior(intent, configured_routine=True)["status"] == "accepted"
    after = finish(town, carrier)["world_properties"]
    assert after["haul_small_buyer"] == after["haul_small_cost"] == 0
    assert after["freight_slots"] == 1
    assert store.repositories.entities.get_agent(carrier)["inventory"]["coin"] == wallet + 35
    if return_cargo:
        assert after["bay_cash"] == before["bay_cash"]
        assert after["holding_freight_cash"] == before["holding_freight_cash"] - 35
        assert after["shed_ore"] == before["shed_ore"]
    else:
        assert after["bay_cash"] == before["bay_cash"] - 130
        assert after["bay_ore"] == before["bay_ore"] + 2
        assert after["holding_freight_cash"] == before["holding_freight_cash"] + 15
        assert after["freight_cash"] == before["freight_cash"] + 80


def test_shared_account_actions_keep_owner_balances_and_inn_unlock(town):
    platform = town.platform
    repo = platform.store.repositories
    definitions = {item["id"] for item in repo.entities.get_definitions("action_def")}
    assert {"deposit_account", "withdraw_account"} <= definitions
    for name, amount in [("farm", 470), ("inn", 100), ("freight", 445)]:
        with platform.store.transaction():
            platform._services.tick.set_world_property(f"{name}_open", 1)
        # Carry out each transfer from its original menu entry.
        account = f"holding_{name}_cash"
        initial = repo.metadata.world_properties()[account]
        before = repo.entities.get_agent(PLAYER)["inventory"]["coin"]
        start(town, f"fund_{name}")
        platform.step()
        active = repo.entities.get_agent(PLAYER)
        assert active["initial_state"]["active_action"] == "deposit_account"
        assert active["inventory"]["coin"] == before - amount
        assert repo.metadata.world_properties()[account] == initial
        finish(town)
        assert repo.metadata.world_properties()[account] == initial + amount
        if name == "inn":
            assert "behavior:draw_inn" not in {x["ref"] for x in town.player_view(PLAYER)["actions"]}
            with platform.store.transaction():
                platform._services.tick.set_world_property("first_stay", 1)
        start(town, f"draw_{name}")
        platform.step()
        assert repo.entities.get_agent(PLAYER)["initial_state"]["active_action"] == "withdraw_account"
        finish(town)
        assert repo.metadata.world_properties()[account] == initial + amount - 100
        assert repo.entities.get_agent(PLAYER)["inventory"]["coin"] == before - amount + 100
        # Return the fixture wallet to its starting level through real withdrawals where possible.
        if name == "farm":
            for _ in range(3):
                start(town, "draw_farm")
                finish(town)


def test_consumables_share_one_action_and_keep_item_specific_effects_and_time(town):
    platform = town.platform
    repo = platform.store.repositories
    with platform.store.transaction():
        player = repo.entities.get_agent(PLAYER)
        player["inventory"]["medicine"] = 1
        player["needs"].update(hydration=30, satiety=30)
        player["initial_state"]["integrity"] = 55
        repo.entities.update_agent(PLAYER, player)
    ids = {row["id"] for row in repo.entities.get_definitions("action_def")}
    assert "use_item" in ids and ids.isdisjoint({"drink", "eat", "medicine"})
    for behavior, item, minutes, section, stat, gain in (
        ("drink", "water", 2, "needs", "hydration", 50),
        ("eat", "meal", 3, "needs", "satiety", 75),
        ("medicine", "medicine", 4, "initial_state", "integrity", 18),
    ):
        before = repo.entities.get_agent(PLAYER)
        start(town, behavior)
        platform.step()
        actor = repo.entities.get_agent(PLAYER)
        state = actor["initial_state"]
        assert state["active_action"] == "use_item"
        assert state["active_action_parameters"]["kind"] == item
        assert state["active_action_definition"]["duration"] == {"minutes": minutes}
        assert actor["inventory"].get(item, 0) == before["inventory"][item] - 1
        if item == "water":
            platform.interrupt_behavior(PLAYER, "cancel use")
            assert repo.entities.get_agent(PLAYER)["inventory"][item] == before["inventory"][item]
            start(town, behavior)
        finish(town)
        after = repo.entities.get_agent(PLAYER)
        assert after["inventory"].get(item, 0) == before["inventory"][item] - 1
        # Minute effects can drain a need slightly during the action.
        assert after[section][stat] >= min(100, before[section][stat] + gain) - 2


def test_world_watch_shows_local_behavior_and_respects_story_audience(town):
    store = town.platform.store
    events = store.repositories.events
    actor = "accountant_zhengluo"
    with store.transaction():
        decision = events.append_event("behavior.started", actor, 0, {"behavior_id": "start_freight"})
        public = events.append_event("story.beat.activated", "story", 0, {"title": "集市开张", "audience": [PLAYER]})
        for _ in range(4):
            events.append_event("story.beat.activated", "story", 0, {"title": "仅居民可见", "audience": [actor]})
    watch = town.player_view(PLAYER)["city_watch"]
    assert any(row["id"] == decision and row["actor"] == "郑洛" and row["title"] for row in watch["decisions"])
    assert [row["id"] for row in watch["role_receipts"] if row["role"] == "story"] == [public]
