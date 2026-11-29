from __future__ import annotations

import pytest

from sim2.intents.models import BehaviorIntent

from test_gate_town import PLAYER, cash_total, finish, inn_choice, stage_inn_actor, start, town


def go(town, location):
    start(town, "travel", parameters={"location_id": location})
    return finish(town)


def quotes(view, holding):
    return {row["id"]: row for row in view["holding_reports"][holding]["market"]}


@pytest.mark.parametrize(("offer", "destination", "paid", "stock", "buyer"), [
    ("meals_to_court", "water_court", 70, "public_food", "town_steward"),
    ("meals_to_inn", "south_inn", 80, "inn_food", "host_hefeng"),
])
def test_new_cook_compares_and_fulfils_one_of_two_live_buyers(town, offer, destination, paid, stock, buyer):
    start(town, "start_food")
    opened = finish(town)
    market = quotes(opened, "farm")
    assert opened["inventory"]["meal"] == 3
    assert {row["status"] for row in market.values()} == {"travel"}
    assert {row["paid"] for row in market.values()} == {70, 80}
    assert all(row["travel_minutes"] > 0 for row in market.values())
    route = market[offer]["travel_action"]
    assert route["ref"] == "behavior:travel" and route["parameters"]["location_id"] == destination
    start(town, "travel", parameters=route["parameters"])
    before = finish(town)
    assert quotes(before, "farm")[offer]["status"] == "ready"
    sold = inn_choice(town, "town_market_trade", offer)
    assert sold["inventory"]["meal"] == 1
    assert sold["inventory"]["coin"] == before["inventory"]["coin"] + paid
    assert sold["world_properties"][stock] == before["world_properties"][stock] + 2
    other, = [row for row in quotes(sold, "farm").values() if row["id"] != offer]
    assert other["status"] == "need_goods"
    repo = town.platform.store.repositories
    receipt, = repo.events.recent_events_by_types(["town.market_delivery"])
    assert receipt["buyer_id"] == buyer and receipt["paid"] == paid
    assert repo.entities.relationship_strength(buyer, PLAYER, "trust") > 0
    choices = {row["ref"] for row in sold["actions"]}
    assert ("behavior:reserve_inn_meals" in choices) == (buyer == "host_hefeng")
    assert sold["holding_reports"]["farm"]["receipts"][0]["amount"] == paid
    assert cash_total(town) == 20000


def test_quote_expires_during_handover_without_spending_goods_or_cash(town):
    start(town, "start_food")
    finish(town)
    go(town, "water_court")
    store = town.platform.store
    with store.transaction():
        store.repositories.metadata.set("world_minute", 278)
    before = town.player_view(PLAYER)
    assert before["world_time"]["minute_of_day"] == 658
    assert quotes(before, "farm")["meals_to_court"]["status"] == "closed"
    intent = town.player_act({"player_id": PLAYER, "behavior_ref": "behavior:town_market_trade",
                              "parameters": {"entry_id": "meals_to_court"}})
    assert intent["status"] == "accepted"
    for _ in range(8):
        town.platform.step()
    after = town.player_view(PLAYER)
    assert after["inventory"] == before["inventory"]
    assert after["world_properties"]["public_food"] == before["world_properties"]["public_food"]
    assert after["world_properties"]["public_cash"] == before["world_properties"]["public_cash"]
    assert not store.repositories.events.recent_events_by_types(["town.market_delivery"])
    assert cash_total(town) == 20000


def test_freight_can_fund_the_workshops_next_forging_shift(town):
    start(town, "start_freight")
    finish(town)
    go(town, "north_shed")
    loaded = inn_choice(town, "town_market_trade", "buy_small_ore")
    market = quotes(loaded, "freight")
    assert loaded["inventory"]["ore"] == 2
    assert {row["paid"] for row in market.values()} == {100, 130}
    assert market["ore_to_workshop"]["travel_minutes"] < market["ore_to_bay"]["travel_minutes"]
    with town.platform.store.transaction():
        town.platform._services["tick"].set_world_property("workshop_ore", 0)
    before = go(town, "old_workshop")
    sold = inn_choice(town, "town_market_trade", "ore_to_workshop")
    assert sold["inventory"].get("ore", 0) == 0
    assert sold["inventory"]["coin"] == before["inventory"]["coin"] + 100
    assert sold["world_properties"]["workshop_ore"] == 2
    smith = "workshop_master"
    stage_inn_actor(town, smith, "old_workshop", rested=True)
    start(town, "forge_shift", smith)
    forged = finish(town, smith)["world_properties"]
    assert forged["workshop_ore"] == 0
    assert forged["workshop_tools"] == sold["world_properties"]["workshop_tools"] + 2
    assert cash_total(town) == 20000


def test_inn_packs_tea_and_a_real_hauler_uses_the_delivery(town):
    start(town, "open_inn")
    finish(town)
    inn_choice(town, "inn_operate", "open_day")
    start(town, "buy_reed_fuel")
    finish(town)
    go(town, "south_inn")
    for _ in range(2):
        brewed = inn_choice(town, "inn_operate", "brew_one")
    assert brewed["world_properties"]["inn_day_tea"] == 2
    packed = inn_choice(town, "inn_operate", "pack_market_tea")
    assert packed["inventory"]["hot_tea"] == 2
    assert packed["world_properties"]["inn_day_tea"] == 0
    returned = inn_choice(town, "inn_operate", "unpack_market_tea")
    assert returned["inventory"].get("hot_tea", 0) == 0
    assert returned["world_properties"]["inn_day_tea"] == 2
    inn_choice(town, "inn_operate", "pack_market_tea")
    before = go(town, "north_shed")
    sold = inn_choice(town, "town_market_trade", "tea_to_shed")
    props = sold["world_properties"]
    assert props["holding_inn_cash"] == before["world_properties"]["holding_inn_cash"] + 80
    assert props["freight_cash"] == before["world_properties"]["freight_cash"] - 80
    assert props["shed_staff_tea"] == 2
    assert sold["inventory"].get("hot_tea", 0) == 0
    actor = "carrier_ruansheng"
    stage_inn_actor(town, actor, "north_shed")
    intent = BehaviorIntent.from_json({"behavior_ref": "resident_routine"}, actor_id=actor)
    assert town.platform.submit_behavior(intent, configured_routine=True)["status"] == "accepted"
    drained = finish(town, actor)["world_properties"]
    assert drained["shed_staff_tea"] == 1
    receipt, = town.platform.store.repositories.events.recent_events_by_types(["town.market_supply_used"])
    assert receipt["actor_id"] == actor and receipt["units"] == 1
    assert quotes(town.player_view(PLAYER), "inn")["tea_to_shed"]["status"] == "stocked"
    coworker = "loader_shiqi"
    stage_inn_actor(town, coworker, "north_shed")
    intent = BehaviorIntent.from_json({"behavior_ref": "resident_routine"}, actor_id=coworker)
    assert town.platform.submit_behavior(intent, configured_routine=True)["status"] == "accepted"
    reopened = finish(town, coworker)
    assert reopened["world_properties"]["shed_staff_tea"] == 0
    assert quotes(reopened, "inn")["tea_to_shed"]["status"] == "need_goods"
    assert cash_total(town) == 20000
