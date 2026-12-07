from __future__ import annotations

from sim2.agents.agenda import run_agenda_turn
import pytest

from test_gate_town import PLAYER, finish, inn_choice, stage_inn_actor, start, town, use_legacy_director
from test_gate_town_market_day import clock


def set_properties(town, **values):
    store = town.platform.store
    with store.transaction():
        for key, value in values.items():
            town.platform._services["tick"].set_world_property(key, value)


def move_cash(town, source, destination, amount):
    world = town.platform.store.repositories.metadata.world_properties()
    set_properties(town, **{source: world[source] - amount, destination: world[destination] + amount})


def test_regular_order_opens_freight_after_prepaid_offer_expires(town):
    clock(town, 1439)
    town.platform.step()
    repo = town.platform.store.repositories
    assert repo.metadata.world_properties()["opening_ore_funds"] == 0
    start(town, "ship_again")
    view = finish(town)
    assert view["inventory"]["coin"] == 700
    assert view["world_properties"]["first_freight"] == view["world_properties"]["freight_open"] == 1
    receipt, = repo.events.recent_events_by_types(["town.ore_delivered"])
    assert (receipt["actor_id"], receipt["units"], receipt["paid"]) == (PLAYER, 4, 260)


def test_buying_two_ore_preserves_first_forge_budget(town):
    start(town, "start_freight")
    finish(town)
    repo = town.platform.store.repositories
    move_cash(town, "bay_cash", "public_cash", repo.metadata.world_properties()["bay_cash"] - 229)
    stage_inn_actor(town, PLAYER, "stone_bay", {"ore": 2})
    payload = {"player_id": PLAYER, "behavior_ref": "behavior:town_market_trade", "parameters": {"entry_id": "ore_to_bay"}}
    assert town.player_act(payload)["status"] == "rejected"
    move_cash(town, "public_cash", "bay_cash", 1)
    world = inn_choice(town, "town_market_trade", "ore_to_bay")["world_properties"]
    assert (world["bay_ore"], world["bay_cash"]) == (6, 100)
    actor = "bay_broker_wenlu"
    stage_inn_actor(town, actor, "stone_bay", rested=True)
    start(town, "forge_bay_tools", actor)
    assert finish(town, actor)["world_properties"]["bay_tools"] == 4


@pytest.mark.parametrize(("actor", "produce", "route", "origin", "source", "stock", "receiving", "payer", "seller", "credit"), [
    ("bank_broker_qiaosui", "harvest_reed_grain", "reed_grain", "reed_bank", "reed_harvest", "reed_grain", "kitchen_grain", "kitchen_cash", "reed_cash", 140),
    ("bank_broker_qiaosui", "cut_reed_fuel", "reed_fuel", "reed_bank", "reed_coppice", "reed_fuel", "court_fuel", "coop_cash", "reed_cash", 80),
    ("bay_broker_wenlu", "weave_bay_cloth", "bay_cloth", "stone_bay", "bay_flax", "bay_cloth", "clinic_cloth", "clinic_cash", "bay_cash", 60),
])
def test_outlying_supply_can_be_made_again_and_paid_on_delivery(
    town, actor, produce, route, origin, source, stock, receiving, payer, seller, credit,
):
    clock(town, 1440)
    set_properties(town, **{stock: 0, receiving: 0, "grain_stock": 3, "fuel_stock": 2})
    repo = town.platform.store.repositories
    for _ in range(2):
        stage_inn_actor(town, actor, origin, rested=True)
        before = repo.metadata.world_properties()
        if before[source] < 4:
            minute = repo.metadata.world_minute()
            clock(town, (minute // 1440 + 1) * 1440 - 1)
            town.platform.step()
            before = repo.metadata.world_properties()
        start(town, produce, actor)
        made = finish(town, actor)["world_properties"]
        assert made[stock] >= 4 and made[source] == before[source] - 4
        start(town, f"carry_{route}", actor)
        loaded = finish(town, actor)["world_properties"]
        assert loaded[seller] == made[seller] and loaded[payer] == made[payer] - credit - 20
        start(town, f"carry_{route}_resume", actor)
        delivered = finish(town, actor)["world_properties"]
        assert delivered[seller] == made[seller] + credit
        assert delivered[receiving] > made[receiving]
        if produce == "weave_bay_cloth":
            # Leave the rest at the retail shelf for a real retail buyer.
            stage_inn_actor(town, PLAYER, "stone_bay")
            start(town, "buy_cloth", parameters={"quantity": 2})
            finish(town)
        set_properties(town, **{receiving: 0})


def test_gate_fund_pays_materials_and_labour(town):
    stage_inn_actor(town, PLAYER, "north_shed")
    move_cash(town, "public_cash", "toll_cash", 250)
    set_properties(town, gate_status=6)
    before = town.player_view(PLAYER)
    start(town, "repair_gate")
    after = finish(town)
    a, b = after["world_properties"], before["world_properties"]
    assert (a["gate_status"], a["toll_cash"]) == (9, 5)
    assert a["workshop_tools"] == b["workshop_tools"] - 1
    assert a["workshop_cash"] == b["workshop_cash"] + 145
    assert after["inventory"]["coin"] == before["inventory"]["coin"] + 100
    receipt, = town.platform.store.repositories.events.recent_events_by_types(["town.gate_maintained"])
    assert (receipt["project_id"], receipt["account_id"], receipt["paid"]) == ("freight_gate", "toll_cash", 245)


def test_road_freight_settles_dispatch_fee_without_a_gate_charge(town):
    for ref in ("start_freight", "fund_freight", "hire_hauler"):
        start(town, ref)
        finish(town)
    actor = "carrier_ruansheng"
    stage_inn_actor(town, actor, "north_shed", rested=True)
    start(town, "haul_wholesale", actor)
    before = finish(town, actor)["world_properties"]
    start(town, "haul_wholesale_resume", actor)
    after = finish(town, actor)["world_properties"]
    assert (after["gate_status"], after["gate_crossings"]) == (0, 0)
    assert after["toll_cash"] == before["toll_cash"]
    assert after["freight_cash"] == before["freight_cash"] + 345


def test_wash_room_twice_replenishes_night_water_and_serves_a_guest(town):
    move_cash(town, "inn_cash", "holding_inn_cash", 40)
    set_properties(town, inn_open=1, inn_managed=1, first_stay=2, inn_wash_position="wall", inn_wash_slot=1,
                   inn_guest_water=0, inn_guest_food=1)
    actor = "host_hefeng"
    for expected in (1, 2):
        stage_inn_actor(town, actor, "water_court", rested=True)
        start(town, "restock_inn", actor)
        assert finish(town, actor)["world_properties"]["inn_guest_water"] == expected
    clock(town, 700)
    guest = "loader_shiqi"
    stage_inn_actor(town, guest, "south_inn", rested=True)
    store = town.platform.store
    with store.transaction():
        person = store.repositories.entities.get_agent(guest)
        person["needs"]["satiety"] = 45
        store.repositories.entities.update_agent(guest, person)
    start(town, "stay_at_player_inn", guest)
    assert finish(town, guest)["world_properties"]["inn_guest_water"] == 0
    receipt, = store.repositories.events.recent_events_by_types(["town.guest_arrived"])
    assert (receipt["service"], receipt["resident"], receipt["paid"]) == ("wash", guest, 115)


def test_previous_housing_appropriation_reaches_the_inn_once(town):
    move_cash(town, "public_cash", "mutual_cash", 160)
    repo = town.platform.store.repositories
    before = repo.metadata.world_properties()["inn_cash"]
    town.platform.step()
    town.platform.step()
    world = repo.metadata.world_properties()
    assert world["mutual_cash"] == 0 and world["inn_cash"] == before + 160
    receipt, = repo.events.recent_events_by_types(["town.housing_funds_paid"])
    assert receipt["paid"] == 160


def test_persistent_shortage_survives_season_and_refreshes_director_evidence(town):
    set_properties(town, public_food=0, supply_alert_streak=3, hall_notice=1)
    clock(town, 20159)
    town.platform.step()
    repo = town.platform.store.repositories
    assert repo.metadata.world_properties()["hall_notice"] == 1
    receipt, = repo.events.recent_events_by_types(["town.shortage"])
    assert receipt["world_minute"] == 20160
    set_properties(town, public_food=8, water_stock=48)
    clock(town, 20219)
    town.platform.step()
    assert repo.metadata.world_properties()["hall_notice"] == 0


def test_kitchen_cook_can_run_an_emergency_night_shift(town):
    clock(town, 1000)
    set_properties(town, kitchen_meals=3)
    actor = "cook_xunlian"
    stage_inn_actor(town, actor, "river_kitchen", rested=True)
    start(town, "cook_urgent", actor)
    world = finish(town, actor)["world_properties"]
    assert world["kitchen_meals"] == 11


def test_director_counts_distinct_people_who_paid_for_a_bed(town):
    use_legacy_director(town)
    set_properties(town, inn_open=1, first_stay=2, inn_offer=1, inn_guest_water=3)
    clock(town, 700)
    repo = town.platform.store.repositories

    class Director:
        def complete_json(self, *, system, context):
            assert "unmet_lodging" in context
            receipt = repo.events.recent_events_by_types(["town.guest_arrived"])[0]
            return {
                "target_cell": "place", "gap_id": "unmet_lodging", "source_event_id": receipt["event_id"],
                "reason": "两位住客已付款。", "objective": "核对南巷床位供给。",
                "player_choice": "留作旅床，或拨出一张长租床。",
            }

    for i, guest in enumerate(("loader_shiqi", "loader_shiqi", "yard_yaoqi")):
        stage_inn_actor(town, guest, "south_inn")
        with town.platform.store.transaction():
            person = repo.entities.get_agent(guest)
            person["initial_state"]["stamina"] = 65
            repo.entities.update_agent(guest, person)
        start(town, "stay_at_player_inn", guest)
        finish(town, guest)
        provider = Director()
        plan = run_agenda_turn(town.platform, provider, 960)
        if i < 2:
            assert plan is None
        else:
            assert plan["mainline"]["gap_id"] == "unmet_lodging"


@pytest.mark.parametrize("return_cargo", [False, True])
def test_reed_can_purchase_one_repair_kit_with_less_than_270(town, return_cargo):
    repo = town.platform.store.repositories
    move_cash(town, "reed_cash", "public_cash", repo.metadata.world_properties()["reed_cash"] - 260)
    set_properties(town, bay_ore=4)
    actor = "bay_broker_wenlu"
    stage_inn_actor(town, actor, "stone_bay", rested=True)
    start(town, "forge_bay_tools", actor)
    produced = finish(town, actor)["world_properties"]
    start(town, "ship_bay_tool_single", actor)
    loaded = finish(town, actor)["world_properties"]
    assert (loaded["bay_tools"], loaded["reed_cash"], loaded["bay_tool_escrow"]) == (3, 115, 145)
    if return_cargo:
        set_properties(town, reed_tools=8)
        start(town, "return_bay_tool_single", actor)
        returned = finish(town, actor)["world_properties"]
        assert (returned["bay_tools"], returned["reed_cash"], returned["bay_tool_escrow"]) == (4, 260, 0)
    else:
        start(town, "deliver_bay_tool_single", actor)
        delivered = finish(town, actor)["world_properties"]
        assert delivered["bay_cash"] == produced["bay_cash"] + 145
        assert (delivered["reed_tools"], delivered["bay_tool_escrow"]) == (1, 0)
    assert repo.metadata.world_properties()["bay_tool_lot"] == 1
