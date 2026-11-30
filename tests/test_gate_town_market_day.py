from __future__ import annotations

import pytest

from sim2.intents.models import BehaviorIntent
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
    clock(town, 665 + 1440)
    stage_inn_actor(town, actor, "gate_shop_plot")
    assert routine(town, actor)["world_properties"]["plot_meals"] == 2
    stage_inn_actor(town, cook, "gate_shop_plot", rested=True)
    rejected = town.platform.submit_behavior(BehaviorIntent.from_json({"behavior_ref": "manage_table_pot"}, actor_id=cook))
    assert rejected["status"] == "rejected"
    assert cash_total(town) == 20000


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
    assert after["world_properties"]["shed_tools"] == 0
    assert after["street_scene"]["gathering"]["count"] == 2 and cash_total(town) == 20000
