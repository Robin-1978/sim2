from __future__ import annotations

import pytest

from sim2.bridge.simulation.runner import run_simulation
from sim2.world.intents.models import BehaviorIntent
from test_gate_town import PLAYER, cash_total, finish, inn_choice, stage_inn_actor, start, town
from test_gate_town_market import go


def clock(town, minute):
    with town.platform.store.transaction():
        town.platform.store.repositories.metadata.set("world_minute", minute)


def routine(town, actor):
    intent = BehaviorIntent.from_json({"behavior_ref": "resident_routine"}, actor_id=actor)
    assert town.platform.submit_behavior(intent, configured_routine=True)["status"] == "accepted"
    return finish(town, actor)


def open_shop(town):
    stage_inn_actor(town, PLAYER, "gate_square", {"repair_kit": 1, "cloth": 2, "meal": 4})
    start(town, "claim_gate_plot")
    finish(town)
    start(town, "build_gate_meal_shop", parameters={"shop_name": "灯下饭铺"})
    finish(town)


def test_owner_returns_to_paid_supper_and_employee_obeys_budget(town):
    open_shop(town)
    for entry in ("set_table", "keep_supper", "budget_125"):
        view = inn_choice(town, "shop_book", entry)
    assert view["world_properties"]["plot_capacity"] == 4
    for ref in ("fund_plot", "hire_plot_manager", "stock_plot_meal", "stock_plot_meal"):
        start(town, ref)
        finish(town)
    away = go(town, "reed_fields")
    assert away["holding_reports"]["gate_plot"]["return_travel"]["parameters"]["location_id"] == "gate_shop_plot"
    cook = "cook_xunlian"
    stage_inn_actor(town, cook, "gate_shop_plot", rested=True)
    cooked = routine(town, cook)
    props = cooked["world_properties"]
    assert (props["plot_staff_spent"], props["plot_funds"], props["plot_meals"]) == (65, 60, 4)
    assert cooked["holding_reports"]["gate_plot"]["receipts"][0]["amount"] == -65
    clock(town, 665)
    actor = "orderly_fenghe"
    stage_inn_actor(town, actor, "gate_shop_plot")
    repo = town.platform.store.repositories
    wallet = repo.entities.get_agent(actor)["inventory"]["coin"]
    served = routine(town, actor)
    props = served["world_properties"]
    assert props["plot_meals"] == 3 and props["plot_evening_last"] >= 665
    receipt = served["holding_reports"]["gate_plot"]["receipts"][0]
    assert receipt["actor"] == "冯禾" and receipt["amount"] == wallet - repo.entities.get_agent(actor)["inventory"]["coin"]
    assert served["location"]["id"] == "reed_fields"
    supper_event, = repo.events.recent_events_by_types(["town.supper_served"])
    assert supper_event["seller_id"] == PLAYER
    returned = go(town, "gate_shop_plot")
    assert any(moment["event_id"] == supper_event["event_id"] and moment["actor"] == "冯禾"
               for moment in returned["street_scene"]["local_moments"])
    clock(town, 665 + 1440)
    stage_inn_actor(town, actor, "gate_shop_plot")
    assert routine(town, actor)["world_properties"]["plot_meals"] == 2
    stage_inn_actor(town, cook, "gate_shop_plot", rested=True)
    rejected = town.platform.submit_behavior(BehaviorIntent.from_json({"behavior_ref": "manage_table_pot"}, actor_id=cook))
    assert rejected["status"] == "rejected"
    assert cash_total(town) == 20000


def test_counter_buyer_can_retry_after_same_day_restock(town):
    open_shop(town)
    host = "host_hefeng"
    clock(town, 140)
    stage_inn_actor(town, host, "gate_shop_plot", rested=True)
    missed = routine(town, host)["world_properties"]
    assert missed["hefeng_misses"] == 1
    for _ in range(3):
        start(town, "stock_plot_meal")
        finish(town)
    at_counter = town.player_view(PLAYER)
    assert "behavior:wait_for_plot_customer" in {row["ref"] for row in at_counter["actions"]}
    stage_inn_actor(town, host, "gate_shop_plot", rested=True)
    sold = routine(town, host)["world_properties"]
    assert sold["plot_funds"] == 80 and sold["plot_meals"] == 1 and sold["hefeng_misses"] == 0
    receipt, = town.platform.store.repositories.events.recent_events_by_types(["town.counter_order_paid"], actor_id=host)
    assert (receipt["units"], receipt["paid"], receipt["account_id"]) == (2, 80, "plot_funds")
    start(town, "stock_plot_meal")
    finish(town)
    with town.platform.store.transaction():
        town.platform._services["tick"].set_world_property("inn_food", 4)
    stage_inn_actor(town, host, "gate_shop_plot", rested=True)
    rejected = town.platform.submit_behavior(BehaviorIntent.from_json({"behavior_ref": "take_counter_meals"}, actor_id=host))
    assert rejected["status"] == "rejected"
    start(town, "draw_plot_funds")
    paid = finish(town)
    assert paid["world_properties"]["plot_funds"] == 0
    assert paid["inventory"]["coin"] == at_counter["inventory"]["coin"] + 80


@pytest.mark.parametrize("resolution", ["fill", "refund", "switch"])
def test_two_missed_visits_change_buyer_and_secure_real_money(town, resolution):
    open_shop(town)
    host = "host_hefeng"
    repo = town.platform.store.repositories
    for visit, minute in enumerate((140, 1580), start=1):
        clock(town, minute)
        stage_inn_actor(town, host, "gate_shop_plot", rested=True)
        assert routine(town, host)["world_properties"]["hefeng_misses"] == visit
        assert town.platform.submit_behavior(BehaviorIntent.from_json({"behavior_ref": "visit_empty_counter"}, actor_id=host))["status"] == "rejected"
    reviewed = routine(town, host)
    assert repo.entities.get_agent(host)["controller"] == "llm"
    assert reviewed["world_properties"]["hefeng_buyer"] == 1
    before = reviewed["world_properties"]
    if resolution == "switch":
        start(town, "change_supper_supplier", host)
        props = finish(town, host)["world_properties"]
        assert (props["inn_food"], props["inn_cash"], props["kitchen_cash"]) == (
            before["inn_food"] + 2, before["inn_cash"] - 70, before["kitchen_cash"] + 70)
    else:
        start(town, "pledge_counter_meals", host)
        paid = finish(town, host)["world_properties"]
        assert paid["hefeng_misses"] == 0
        assert (paid["hefeng_deposit"], paid["plot_funds"], paid["inn_cash"]) == (80, before["plot_funds"], before["inn_cash"] - 80)
        if resolution == "fill":
            for _ in range(2):
                start(town, "stock_plot_meal")
                finish(town)
            start(town, "fill_counter_pledge")
            delivered = finish(town)
            props = delivered["world_properties"]
            assert delivered["holding_reports"]["gate_plot"]["receipts"][0]["actor"] == "何风"
            assert props["hefeng_last_supplier"] == "plot"
            assert repo.entities.relationship_strength(host, PLAYER, "trust") > 0
            assert (props["plot_funds"], props["inn_food"], props["plot_meals"]) == (before["plot_funds"] + 80, before["inn_food"] + 2, 0)
        else:
            start(town, "return_counter_pledge")
            props = finish(town)["world_properties"]
            assert (props["inn_cash"], props["plot_funds"], props["inn_food"]) == (before["inn_cash"], before["plot_funds"], before["inn_food"])
        assert props["hefeng_deposit"] == 0
    assert cash_total(town) == 20000


def test_fair_has_two_real_lots_and_reopens_next_day(town):
    stage_inn_actor(town, PLAYER, "gate_square", {"herb": 2}, rested=True)
    assert town.player_view(PLAYER)["street_scene"]["gathering"]["status"] == "upcoming"
    clock(town, 159)
    town.platform.step()
    before = town.player_view(PLAYER)
    assert before["street_scene"]["gathering"]["status"] == "open"
    start(town, "trade_fair_herbs")
    town.platform.step()
    assert town.platform.decision_view(PLAYER)["active_task"]["action"] == "把随身两份药交给午集药摊"
    first = finish(town)
    assert first["inventory"]["coin"] == before["inventory"]["coin"] + 50
    assert first["world_properties"]["clinic_herbs"] == before["world_properties"]["clinic_herbs"] + 2
    assert first["street_scene"]["gathering"]["stalls"][0]["status"] == "settled"
    stage_inn_actor(town, "workshop_master", "gate_square", rested=True)
    second = routine(town, "workshop_master")
    props = second["world_properties"]
    assert props["workshop_tools"] == before["world_properties"]["workshop_tools"] - 1
    assert props["shed_ore"] == before["world_properties"]["shed_ore"] - 2
    assert props["shed_tools"] == 1
    fair = second["street_scene"]["gathering"]
    assert fair["count"] == 2 and len(fair["receipts"]) == 2
    events = town.platform.store.repositories.events
    opened, = events.recent_events_by_types(["town.fair_opened"])
    sales = events.recent_events_by_types(["town.fair_sale"])
    assert {row["session_id"] for row in sales} == {opened["session_id"]}
    assert {row["stall"] for row in sales} == {"herbs", "tools"}
    assert next(row for row in sales if row["stall"] == "herbs")["paid"] == 50
    assert {s["status"] for s in fair["stalls"]} == {"settled"}
    start(town, "buy_fair_tool")
    assert finish(town)["inventory"]["repair_kit"] == 1
    clock(town, 399)
    town.platform.step()
    assert town.player_view(PLAYER)["street_scene"]["gathering"]["status"] == "closed"
    clock(town, 1599)
    town.platform.step()
    fair = town.player_view(PLAYER)["street_scene"]["gathering"]
    assert fair["count"] == 0 and not fair["receipts"] and fair["stalls"][0]["status"] == "wanted"
    assert cash_total(town) == 20000


def test_closing_fair_restores_in_flight_goods_and_cash(town):
    clock(town, 397)
    stage_inn_actor(town, PLAYER, "gate_square", {"herb": 2})
    before = town.player_view(PLAYER)
    start(town, "trade_fair_herbs")
    for _ in range(9):
        town.platform.step()
    after = town.player_view(PLAYER)
    assert after["inventory"] == before["inventory"]
    for key in ("fair_counter", "clinic_cash", "clinic_herbs", "fair_today"):
        assert after["world_properties"][key] == before["world_properties"][key]
    assert after["street_scene"]["gathering"]["status"] == "closed"
    assert not after["street_scene"]["gathering"]["receipts"] and cash_total(town) == 20000


def test_grower_brings_harvest_and_player_keeps_the_exchanged_tool(town):
    store = town.platform.store
    with store.transaction():
        tick = town.platform._services["tick"]
        tick.set_world_property("herb_bed_harvests", 1)
        tick.set_world_property("herb_stock", 2)
    clock(town, 185)
    stage_inn_actor(town, PLAYER, "gate_square", {"ore": 2})
    stage_inn_actor(town, "grower_xujie", "reed_fields", rested=True)
    before = town.player_view(PLAYER)
    harvest = routine(town, "grower_xujie")
    assert harvest["world_properties"]["coop_cash"] == before["world_properties"]["coop_cash"] + 50
    assert harvest["world_properties"]["herb_stock"] == 0
    start(town, "trade_fair_tools")
    after = finish(town)
    assert after["inventory"].get("ore", 0) == 0
    assert after["inventory"]["repair_kit"] == before["inventory"].get("repair_kit", 0) + 1
    assert after["world_properties"]["workshop_ore"] == before["world_properties"]["workshop_ore"] + 2
    receipt = store.repositories.events.recent_events_by_types(["town.fair_sale"])[0]
    assert (receipt["principal_id"], receipt["parameters"]["kind"]) == ("workshop_master", "settle_fair_lot_carried_ore")
    assert store.repositories.entities.get_agent("workshop_master")["initial_state"]["location_id"] != "gate_square"
    assert after["world_properties"]["shed_tools"] == 0
    assert after["street_scene"]["gathering"]["count"] == 2 and cash_total(town) == 20000


def test_buyer_wake_runs_before_fallback_and_survives_reopen(town):
    from contextlib import closing
    from sim2.api.service import ControlService
    from sim2.bridge.simulation.runner import SimulationRunner

    host = "host_hefeng"
    store = town.platform.store
    with store.transaction():
        tick = town.platform._services["tick"]
        for key, value in (("plot_stage", 3), ("plot_owner", PLAYER), ("hefeng_misses", 2)):
            tick.set_world_property(key, value)
    stage_inn_actor(town, host, "gate_shop_plot", rested=True)
    start(town, "review_supper_supply", host)
    finish(town, host)
    event, = store.repositories.events.recent_events_by_types(["town.supply_review"])
    tasks = [t for t in town.platform.ready_evolution_tasks() if t["role"] == "agent_decision"]
    assert [(t["actor_id"], t["source_event_id"]) for t in tasks] == [(host, event["event_id"])]

    host_name = store.repositories.entities.get_agent(host)["name"]

    class Buyer:
        calls = 0

        def complete_json(self, *, system, context):
            if self.calls or f"<self>\n  name: {host_name}\n" not in context:
                return {"intent_type": "wait", "reason": "等待下一次供货。"}
            self.calls += 1
            return {"intent_type": "select_behavior", "behavior_ref": "behavior:change_supper_supplier",
                    "reason": "两次没买到饭，到河滩拿现货。"}

    buyer = Buyer()
    with closing(ControlService(store.db_path)) as reopened:
        runner = SimulationRunner(reopened.platform, {"agent_decision": buyer}, resolve_interactions=False)
        runner.run(18)
        calls = reopened.platform.store.connection.execute(
            "SELECT COUNT(*) FROM llm_call WHERE actor_id=? AND task_type=? AND status='response'",
            (host, "event:town.supply_review"),
        ).fetchone()[0]
        assert calls == 1
        events = reopened.platform.store.repositories.events
        sale, = events.recent_events_by_types(["town.supplier_changed"])
        assert sale["actor_id"] == host and sale["paid"] == 70
        assert not events.recent_events_by_types(["town.counter_pledged"])
        assert cash_total(reopened) == 20000


def test_resident_endorsement_requires_need_and_rechecks_before_signing(town):
    start(town, "start_food")
    finish(town)
    start(town, "call_meeting")
    finish(town)
    assert town.player_act({"player_id": PLAYER, "behavior_ref": "charter_housing"})["status"] == "rejected"
    actor = "orderly_fenghe"
    stage_inn_actor(town, actor, "gate_square", rested=True)
    store = town.platform.store
    before = store.repositories.metadata.world_properties()["public_cash"]
    start(town, "endorse_housing", actor)
    town.platform.step()
    with store.transaction():
        town.platform._services["tick"].set_world_property("migration_beds", 2)
    for _ in range(6):
        town.platform.step()
    assert not store.repositories.events.recent_events_by_types(["town.charter_endorsed"])
    assert store.repositories.metadata.world_properties()["public_cash"] == before
    assert town.player_act({"player_id": PLAYER, "behavior_ref": "charter_housing"})["status"] == "rejected"


def test_refunded_buyer_prefers_available_spot_goods_without_reviving_old_wake(town):
    from sim2.bridge.simulation.runner import SimulationRunner

    host = "host_hefeng"
    store = town.platform.store
    stage_inn_actor(town, host, "gate_shop_plot", rested=True)
    with store.transaction():
        tick = town.platform._services["tick"]
        for key, value in (("plot_stage", 3), ("plot_owner", PLAYER), ("hefeng_misses", 2)):
            tick.set_world_property(key, value)
    start(town, "review_supper_supply", host)
    finish(town, host)
    start(town, "pledge_counter_meals", host)
    finish(town, host)
    start(town, "return_counter_pledge")
    finish(town)
    runner = SimulationRunner(town.platform, {}, resolve_interactions=False)
    runner.run(1)
    assert not [t for t in town.platform.ready_evolution_tasks() if t["role"] == "agent_decision"]
    if store.repositories.entities.get_agent(host)["initial_state"].get("active_behavior_id"):
        finish(town, host)
    # The next pair of missed visits is a new purchase. Both sources still quote.
    clock(town, 1580)
    with store.transaction():
        tick.set_world_property("hefeng_misses", 2)
        tick.set_world_property("hefeng_visit_last", 1580)
    stage_inn_actor(town, host, "gate_shop_plot", rested=True)
    choices = {row["ref"] for row in town.platform.decision_view(host)["executable_behaviors"]}
    assert {"behavior:pledge_counter_meals", "behavior:change_supper_supplier"} <= choices
    view = routine(town, host)
    assert view["world_properties"]["hefeng_last_supplier"] == "river"
    assert view["world_properties"]["hefeng_deposit"] == 0
    sale, = store.repositories.events.recent_events_by_types(["town.supplier_changed"])
    assert sale["paid"] == 70 and cash_total(town) == 20000


def test_fixed_freight_kind_quotes_return_and_payment_from_the_same_manifest(town):
    store = town.platform.store
    with store.transaction():
        tick = town.platform._services["tick"]
        tick.set_world_property("kitchen_fuel", 1)
    initial = town.player_view(PLAYER)
    def guide(view):
        return next(row for row in view["action_guide"]["entries"] if row["ref"] == "behavior:carry_kitchen_fuel_resume")
    assert guide(initial)["terms"][0]["get"] == "20 分"
    start(town, "carry_kitchen_fuel")
    loaded = finish(town)
    assert loaded["world_properties"]["carry_kitchen_fuel_escrow"] == 80
    assert loaded["inventory"]["parcel_kitchen_fuel"] == 3
    start(town, "carry_kitchen_fuel_return")
    returned = finish(town)
    for key in ("kitchen_cash", "fuel_stock", "carry_kitchen_fuel_escrow"):
        assert returned["world_properties"][key] == initial["world_properties"][key]
    clock(town, 120)
    start(town, "carry_kitchen_fuel")
    finish(town)
    start(town, "carry_kitchen_fuel_resume")
    paid = finish(town)
    assert paid["world_properties"]["coop_cash"] == initial["world_properties"]["coop_cash"] + 60
    assert paid["inventory"]["coin"] == initial["inventory"]["coin"] + 20
    assert paid["world_properties"]["carry_kitchen_fuel_escrow"] == 0
    assert cash_total(town) == 20000


def test_steward_can_finish_an_abandoned_player_civic_assembly_after_a_day(town):
    from test_gate_town import endorse

    for ref in ("start_food", "call_meeting"):
        start(town, ref)
        finish(town)
    opened = town.player_view(PLAYER)["world_properties"]["charter_opened_at"]
    assembly, = town.platform.store.repositories.events.recent_events_by_types(["town.civic_assembly_opened"])
    assert "江遥召集的议事可在联署后拨款" in assembly["summary"]
    endorse(town, "housing")
    actor = "town_steward"
    stage_inn_actor(town, actor, "gate_square", rested=True)
    clock(town, opened + 1439)
    intent = BehaviorIntent.from_json({"behavior_ref": "charter_housing"}, actor_id=actor)
    assert town.platform.submit_behavior(intent)["status"] == "rejected"
    clock(town, opened + 1440)
    start(town, "charter_housing", actor)
    view = finish(town, actor)
    assert view["world_properties"]["migration_beds"] == 2
    receipt, = town.platform.store.repositories.events.recent_events_by_types(["town.charter_signed"])
    assert receipt["actor_id"] == actor and receipt["paid"] == 160


@pytest.mark.parametrize(("policy", "stock", "needed", "sufficient", "account", "amount"), [
    ("commons", "public_food", 16, 17, "relief_cash", 120),
    ("trade", "gate_status", 1, 2, "toll_cash", 100),
    ("housing", "migration_beds", 1, 2, "inn_cash", 160),
])
def test_signed_appropriation_rechecks_need_and_refunds(town, policy, stock, needed, sufficient, account, amount):
    from test_gate_town import endorse

    for ref in ("start_food", "call_meeting"):
        start(town, ref)
        finish(town)
    platform = town.platform
    repo = platform.store.repositories

    def set_stock(value):
        with platform.store.transaction():
            platform._services["tick"].set_world_property(stock, value)

    set_stock(needed)
    endorse(town, policy)
    ref = f"charter_{policy}"
    before = repo.metadata.world_properties()
    set_stock(sufficient)
    assert town.player_act({"player_id": PLAYER, "behavior_ref": ref})["status"] == "rejected"
    set_stock(needed)
    start(town, ref)
    for _ in range(4):
        if repo.metadata.world_properties()["public_cash"] == before["public_cash"] - amount:
            break
        platform.step()
    assert repo.metadata.world_properties()["public_cash"] == before["public_cash"] - amount
    set_stock(sufficient)
    for _ in range(9):
        platform.step()
    after = repo.metadata.world_properties()
    assert (after["public_cash"], after[account]) == (before["public_cash"], before[account])
    assert after[stock] == sufficient and after["charter_stage"] == 1
    assert not repo.events.recent_events_by_types(["town.charter_signed"])
    assert cash_total(town) == 20000
    assert repo.entities.get_agent(PLAYER)["initial_state"]["last_platform_result"]["result"] == "charter_unpaid"

    # A new need must arise through play, including its persisted resource events.
    if policy == "commons":
        resident = "bank_broker_qiaosui"
        stage_inn_actor(town, resident, "water_court", {"meal": 0})
        with platform.store.transaction():
            person = repo.entities.get_agent(resident)
            person["needs"]["satiety"] = 20
            repo.entities.update_agent(resident, person)
        start(town, "ration_meal", resident)
        finish(town, resident)
    else:
        start(town, "start_freight" if policy == "trade" else "sponsor_resident")
        finish(town)
    start(town, ref)
    finish(town)
    receipt, = repo.events.recent_events_by_types(["town.charter_signed"])
    assert receipt["paid"] == amount


def test_freight_work_shows_cargo_and_stage_after_reopen(town):
    from contextlib import closing
    from sim2.api.service import ControlService

    actor = "freight_broker"
    platform = town.platform
    for person in (actor, PLAYER):
        stage_inn_actor(town, person, "reed_fields", rested=True)
    with platform.store.transaction():
        platform._services["tick"].set_world_property("kitchen_grain", 2)
    start(town, "carry_grain", actor)
    for _ in range(4):
        if platform.store.repositories.entities.get_agent(actor)["initial_state"]["active_action"] == "freight_load":
            break
        platform.step()
    expected = "给炊坊运谷 · 预留一笔运单"
    with closing(ControlService(platform.store.db_path)) as reopened:
        view = reopened.player_view(PLAYER)
        neighbor = next(p for p in view["nearby_participants"] if p["id"] == actor)
        assert neighbor["active_behavior_label"] == expected
        assert any(row["activity"] == f"{neighbor['name']} · {expected}" for row in view["city_watch"]["districts"])
        assert reopened.platform.decision_view(actor)["active_task"]["action"] == expected


def test_long_bed_keeps_travel_money_and_allows_an_early_rest(town):
    resident = "miner_guhe"
    platform = town.platform
    store = platform.store
    repo = store.repositories
    stage_inn_actor(town, resident, "south_inn")
    stage_inn_actor(town, PLAYER, "south_inn")
    clock(town, 2080)  # Day two at 17:00.
    with store.transaction():
        platform._services["tick"].set_world_property("migration_beds", 2)
        platform._services["tick"].set_world_property("town_charter", 3)
    scene = town.player_view(PLAYER)["street_scene"]
    assert scene["highlights"][0]["label"] == "镇里添的长租床"
    start_renting = BehaviorIntent.from_json({"behavior_ref": "rent_long_bed"}, actor_id=resident)
    assert platform.submit_behavior(start_renting)["status"] == "rejected"
    with store.transaction():
        # Transfer the 60 additional coins from a real account, keeping the town solvent.
        person = repo.entities.get_agent(resident)
        person["inventory"]["coin"] += 60
        person["initial_state"]["stamina"] = 55
        repo.entities.update_agent(resident, person)
        owner = repo.entities.get_agent(PLAYER)
        owner["inventory"]["coin"] -= 60
        repo.entities.update_agent(PLAYER, owner)
    inn_before = repo.metadata.world_properties()["inn_cash"]
    routine(town, resident)
    receipt, = repo.events.recent_events_by_types(["town.housing_reserved"])
    assert (receipt["actor_id"], receipt["paid"]) == (resident, 120)
    assert repo.entities.get_agent(resident)["inventory"]["coin"] == 120
    assert repo.metadata.world_properties()["migration_beds"] == 1
    assert repo.metadata.world_properties()["inn_cash"] == inn_before + 120
    assert platform.submit_behavior(start_renting)["status"] == "rejected"
    routine(town, resident)
    use, = repo.events.recent_events_by_types(["town.tenant_rested"])
    assert use["actor_id"] == resident and use["world_minute"] >= receipt["world_minute"] + 90
    scene = town.player_view(PLAYER)["street_scene"]
    assert scene["highlights"][0]["label"] == "顾禾的固定铺位"
    assert any(moment["actor"] == "顾禾" for moment in scene["local_moments"])
    assert repo.entities.get_agent(resident)["initial_state"]["stamina"] > 80
    assert repo.metadata.world_properties()["inn_cash"] == inn_before + 120
    assert cash_total(town) == 20000


def test_competing_long_bed_payments_charge_only_one_payer(town):
    resident = "miner_guhe"
    platform = town.platform
    store = platform.store
    repo = store.repositories
    clock(town, 2080)
    for person in (resident, PLAYER):
        stage_inn_actor(town, person, "south_inn")
    with store.transaction():
        platform._services["tick"].set_world_property("town_charter", 3)
        platform._services["tick"].set_world_property("migration_beds", 2)
        for actor, change in ((PLAYER, -60), (resident, 60)):
            person = repo.entities.get_agent(actor)
            person["inventory"]["coin"] += change
            repo.entities.update_agent(actor, person)
    before = {actor: repo.entities.get_agent(actor)["inventory"]["coin"] for actor in (PLAYER, resident)}
    till = repo.metadata.world_properties()["inn_cash"]
    start(town, "sponsor_resident")
    start(town, "rent_long_bed", resident)
    run_simulation(platform, 12, providers={})
    receipt, = repo.events.recent_events_by_types(["town.housing_reserved"])
    for actor, original in before.items():
        assert repo.entities.get_agent(actor)["inventory"]["coin"] == original - (120 if actor == receipt["actor_id"] else 0)
    assert repo.metadata.world_properties()["migration_beds"] == 1
    assert repo.metadata.world_properties()["inn_cash"] == till + 120
    assert cash_total(town) == 20000
