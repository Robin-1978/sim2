from __future__ import annotations

import pytest

from sim2.world.intents.models import BehaviorIntent
from sim2.world.growth_evidence import match_growth_evidence
from sim2.world.navigation import active_route_stop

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
    batch, = town.platform.store.repositories.events.recent_events_by_types(["town.production_batch"], actor_id=smith)
    assert (batch["resource_id"], batch["units"], batch["inputs"]) == (
        "workshop_tools", 2, {"workshop_ore": 2, "workshop_fuel": 1}
    )
    assert batch["account_id"] == "workshop_cash" and batch["wages"] == 100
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


@pytest.mark.parametrize("choice", ["sell_wild_herbs", "brew_field_medicine", "plant_herb_bed"])
def test_two_wild_herbs_can_be_income_medicine_or_a_living_bed(town, choice):
    start(town, "gather_wild_herbs")
    picked = finish(town)
    stage = next(row for row in picked["pursuits"] if row["id"] == "herbs")
    assert stage["title"] == "两把野药，根上还带着泥"
    assert set(stage["refs"]) <= {row["ref"] for row in picked["actions"]}
    assert picked["inventory"]["herb"] == 2
    field = picked["street_scene"]["worksite"]
    assert field["metrics"][0]["property"] == "wild_herbs" and field["metrics"][1]["item"] == "herb"
    assert {row["ref"] for row in field["actions"]} == {
        "gather_wild_herbs", "sell_wild_herbs", "brew_field_medicine", "plant_herb_bed",
    }
    start(town, choice)
    result = finish(town)
    inventory = result["inventory"]
    props = result["world_properties"]
    assert inventory.get("herb", 0) == 0
    assert inventory["coin"] == picked["inventory"]["coin"] + (50 if choice == "sell_wild_herbs" else 0)
    assert inventory["water"] == picked["inventory"]["water"] - (choice != "sell_wild_herbs")
    assert inventory.get("medicine", 0) == int(choice == "brew_field_medicine")
    assert props["clinic_herbs"] == picked["world_properties"]["clinic_herbs"] + (2 if choice == "sell_wild_herbs" else 0)
    assert props["herb_bed_planted"] == int(choice == "plant_herb_bed")
    assert cash_total(town) == 20000
    if choice != "plant_herb_bed":
        assert result["street_scene"]["reaction"]["event_id"] > 0
        return
    assert any("母药畦" in row["label"] for row in result["street_scene"]["highlights"])
    repo = town.platform.store.repositories
    story_sources = {
        event["event_type"]
        for task in repo.evolution.ready_evolution_tasks() if task["role"] == "story"
        for event in task["source_events"]
    }
    assert "town.herb_bed_planted" in story_sources
    who = "grower_xujie"
    stage_inn_actor(town, who, "reed_fields", rested=True)
    coins = repo.entities.get_agent(who)["inventory"]["coin"]
    assert "tend_herb_bed" in repo.entities.get_agent(who)["initial_bt_ids"]
    # Immediately before maturity, even the named grower cannot take the shift.
    first_cut = props["herb_bed_last_tended"] + props["herb_bed_first_minutes"]
    with town.platform.store.transaction():
        repo.metadata.set("world_minute", first_cut - 1)
    intent = BehaviorIntent.from_json({"behavior_ref": "tend_herb_bed"}, actor_id=who)
    assert town.platform.submit_behavior(intent)["status"] == "rejected"
    for cut in range(1, 3):
        with town.platform.store.transaction():
            repo.metadata.set("world_minute", first_cut if cut == 1 else next_cut)
        routine = BehaviorIntent.from_json({"behavior_ref": "resident_routine"}, actor_id=who)
        assert town.platform.submit_behavior(routine, configured_routine=True)["status"] == "accepted"
        harvested = finish(town, who)
        world = harvested["world_properties"]
        assert world["herb_bed_harvests"] == cut
        assert world["herb_stock"] == props["herb_stock"] + 2 * cut
        assert world["irrigation"] == props["irrigation"] - cut
        assert world["coop_cash"] == props["coop_cash"] - 20 * cut
        assert repo.entities.get_agent(who)["inventory"]["coin"] == coins + 20 * cut
        assert town.platform.submit_behavior(intent)["status"] == "rejected"
        next_cut = world["herb_bed_last_tended"] + world["herb_bed_regrow_minutes"]
        assert harvested["street_scene"]["local_moments"][0]["actor"] == "许芥"
    assert cash_total(town) == 20000


def test_planting_returns_the_cuttings_if_the_bed_is_taken_mid_shift(town):
    start(town, "gather_wild_herbs")
    before = finish(town)
    start(town, "plant_herb_bed")
    store = town.platform.store
    for _ in range(10):
        if store.repositories.entities.get_agent(PLAYER)["initial_state"].get("active_action") == "craft_goods":
            break
        town.platform.step()
    reserved = town.player_view(PLAYER)["inventory"]
    assert reserved.get("herb", 0) == 0 and reserved["water"] == before["inventory"]["water"] - 1
    with store.transaction():
        town.platform._services["tick"].set_world_property("herb_bed_planted", 1)
    for _ in range(15):
        town.platform.step()
    after = town.player_view(PLAYER)
    assert after["inventory"] == before["inventory"]
    assert not store.repositories.events.recent_events_by_types(["town.herb_bed_planted"])


def test_stocked_bay_keeps_forge_cash_before_accepting_new_ore(town):
    start(town, "start_freight")
    finish(town)
    stage_inn_actor(town, PLAYER, "stone_bay", {"ore": 4})
    store = town.platform.store
    tick = town.platform._services["tick"]
    with store.transaction():
        world = store.repositories.metadata.world_properties()
        tick.set_world_property("public_cash", world["public_cash"] + world["bay_cash"] - 229)
        tick.set_world_property("bay_cash", 229)
        tick.set_world_property("bay_ore", 8)
    view = town.player_view(PLAYER)
    assert quotes(view, "freight")["ore_to_bay"]["status"] == "busy"
    assert any("100 分开炉" in note for note in view["holding_reports"]["freight"]["notes"])
    rejected = town.player_act({"player_id": PLAYER, "behavior_ref": "behavior:town_market_trade",
                                "parameters": {"entry_id": "ore_to_bay"}})
    assert rejected["status"] == "rejected"
    with store.transaction():
        tick.set_world_property("bay_cash", 230)
        tick.set_world_property("public_cash", store.repositories.metadata.world_properties()["public_cash"] - 1)
    assert quotes(town.player_view(PLAYER), "freight")["ore_to_bay"]["status"] == "ready"
    after = inn_choice(town, "town_market_trade", "ore_to_bay")
    assert after["world_properties"]["bay_cash"] == 100
    assert after["world_properties"]["bay_ore"] == 10
    stage_inn_actor(town, "bay_broker_wenlu", "stone_bay", rested=True)
    start(town, "forge_bay_tools", "bay_broker_wenlu")
    forged = finish(town, "bay_broker_wenlu")["world_properties"]
    assert forged["bay_ore"] == 6 and forged["bay_cash"] == 0
    assert forged["bay_tools"] == after["world_properties"]["bay_tools"] + 4
    assert cash_total(town) == 20000


def test_haulers_choose_small_batch_when_full_load_would_spend_forge_cash(town):
    for behavior in ("start_freight", "fund_freight", "hire_hauler"):
        start(town, behavior)
        finish(town)
    store = town.platform.store
    tick = town.platform._services["tick"]
    carrier = "carrier_ruansheng"
    stage_inn_actor(town, carrier, "north_shed", rested=True)
    with store.transaction():
        world = store.repositories.metadata.world_properties()
        tick.set_world_property("public_cash", world["public_cash"] + world["bay_cash"] - 520)
        tick.set_world_property("bay_cash", 520)
        tick.set_world_property("bay_ore", 8)
        tick.set_world_property("shed_ore", 12)
    large = BehaviorIntent.from_json({"behavior_ref": "haul_wholesale"}, actor_id=carrier)
    assert town.platform.submit_behavior(large)["status"] == "rejected"
    start(town, "haul_small", carrier)
    loaded = finish(town, carrier)["world_properties"]
    assert loaded["bay_cash"] == 390 and loaded["haul_small_buyer"] == 130
    start(town, "haul_small_resume", carrier)
    delivered = finish(town, carrier)["world_properties"]
    assert delivered["bay_ore"] == 10 and delivered["haul_small_buyer"] == 0
    assert cash_total(town) == 20000


@pytest.mark.parametrize(("bay_full", "self_collect"), [(False, False), (True, False), (False, True)])
def test_small_ore_changes_hands_only_at_the_built_route_stop(town, bay_full, self_collect):
    platform = town.platform
    repo = platform.store.repositories
    sender, receiver = "carrier_ruansheng", "bay_broker_wenlu"
    proposal = platform.submit_entity_proposal("god", {
        "entity_type": "location", "name": "旧路交接棚", "description": "北棚和石湾间的小车交接地。",
        "state": {"public": True, "safe": True, "routes": ["old_workshop", "north_shed", "stone_bay"],
                  "route_distances": {"old_workshop": 12, "north_shed": 18, "stone_bay": 25}},
    })
    assert proposal["status"] == "accepted"
    site = proposal["entity_id"]
    start(town, "start_freight")
    finish(town)
    start(town, "delegate_freight_small")
    finish(town)
    start(town, "haul_small", sender)
    loaded = finish(town, sender)["world_properties"]

    def attempt(behavior, actor):
        return platform.submit_behavior(BehaviorIntent.from_json({"behavior_ref": behavior}, actor_id=actor))

    assert attempt("haul_relay_drop", sender)["status"] == "rejected"
    go(town, site)
    with platform.store.transaction():
        player = repo.entities.get_agent(PLAYER)
        player["inventory"].update(repair_kit=1, cloth=2)
        repo.entities.put_agent(PLAYER, player, player["name"])
    start(town, "prepare_waystation")
    finish(town)
    schedule = BehaviorIntent.from_json({"behavior_ref": "resident_routine"}, actor_id=sender)
    assert platform.submit_behavior(schedule, configured_routine=True)["status"] == "accepted"
    deposited = finish(town, sender)["world_properties"]
    assert deposited["haul_relay_site"] == site and deposited["haul_relay_ore"] == 2
    assert (deposited["haul_small_buyer"], deposited["haul_small_cost"], deposited["freight_slots"]) == (130, 100, 0)
    assert deposited["bay_ore"] == loaded["bay_ore"]
    assert attempt("haul_relay_pickup", sender)["status"] == "rejected"

    if self_collect:
        receiver = sender
        with platform.store.transaction():
            repo.metadata.set("world_minute", deposited["haul_relay_at"] + 119)
        assert attempt("haul_relay_pickup", sender)["status"] == "rejected"
        with platform.store.transaction():
            repo.metadata.set("world_minute", deposited["haul_relay_at"] + 120)
    if bay_full:
        with platform.store.transaction():
            platform._services["tick"].set_world_property("bay_ore", 23)
    start(town, "haul_relay_pickup", receiver)
    picked = finish(town, receiver)["world_properties"]
    assert picked["haul_relay_ore"] == 0 and picked["haul_small_buyer"] == 130
    assert repo.entities.get_agent(receiver)["inventory"]["small_ore_parcel"] == 2
    assert attempt("haul_relay_pickup", "freight_broker")["status"] == "rejected"
    start(town, "haul_small_return" if bay_full else "haul_small_resume", receiver)
    settled = finish(town, receiver)["world_properties"]
    assert (settled["haul_small_buyer"], settled["haul_small_cost"], settled["freight_slots"]) == (0, 0, 1)
    assert settled["haul_relay_site"] == ""
    assert (settled["shed_ore"], settled["bay_ore"]) == (
        (loaded["shed_ore"] + 2, 23) if bay_full else (loaded["shed_ore"], loaded["bay_ore"] + 2)
    )
    events = ["town.small_freight_dispatched", "town.ore_deposited", "town.ore_collected",
              "town.freight_returned" if bay_full else "town.ore_delivered"]
    dispatch, drop, pickup, receipt = [repo.events.recent_events_by_types([event])[0] for event in events]
    assert dispatch["order_id"] == drop["order_id"] == pickup["order_id"] == receipt["order_id"] == 1
    assert (drop["actor_id"], pickup["actor_id"], receipt["actor_id"]) == (sender, receiver, receiver)
    assert drop["location_id"] == pickup["location_id"] == receipt["relay_site"] == site
    assert (drop["wage"], receipt["wage"], receipt.get("refunded", receipt.get("paid"))) == (15, 20, 130)
    evidence = match_growth_evidence(
        platform.store, {"created_minute": 0, "expires_minute": repo.metadata.world_minute()},
        repo.metadata.get("evolution")["director"]["evidence"]["place"],
    )
    assert evidence.first_use == drop["event_id"]
    assert evidence.outcome == (None if self_collect else pickup["event_id"])
    assert cash_total(town) == 20000


def test_haul_stop_requires_two_shorter_legs_and_an_open_built_facility(town):
    store = town.platform.store
    repo = store.repositories.entities
    binding = "active_route_stop:rest_shelter:north_shed:stone_bay"

    def place(stop, distances, **state):
        with store.transaction():
            repo.put_entity(stop, "location", stop, {
                "public": True, "routes": list(distances), "route_distances": distances,
                "initial_state": {"rest_shelter": True, **state},
            })
            for name, distance in distances.items():
                neighbor = repo.get_entity(name)
                neighbor["routes"] = sorted(set(neighbor["routes"]) | {stop})
                neighbor["route_distances"][stop] = distance
                repo.put_entity(name, "location", neighbor["name"], neighbor)

    place("housing", {"north_shed": 1})
    place("distant", {"north_shed": 2, "stone_bay": 30})
    place("unfinished", {"north_shed": 4, "stone_bay": 3}, rest_shelter=False, closed=True)
    assert active_route_stop(store, "north_shed", binding) is None
    place("relay", {"north_shed": 16, "stone_bay": 25})
    assert active_route_stop(store, "north_shed", binding) == "relay"
    assert active_route_stop(store, "south_inn", binding) is None
    place("relay", {"north_shed": 16, "stone_bay": 25}, closed=True)
    assert active_route_stop(store, "north_shed", binding) is None


def test_small_freight_rechecks_stock_between_departure_and_loading(town):
    platform = town.platform
    repositories = platform.store.repositories
    carrier = "carrier_ruansheng"
    start(town, "start_freight")
    finish(town)
    start(town, "delegate_freight_small")
    finish(town)
    stage_inn_actor(town, carrier, "gate_square", rested=True)
    stock = repositories.metadata.world_properties()["shed_ore"]

    def set_shed_ore(amount):
        with platform.store.transaction():
            platform._services["tick"].set_world_property("shed_ore", amount)

    def offered():
        return any(row["ref"] == "behavior:haul_small"
                   for row in platform.decision_view(carrier)["executable_behaviors"])

    assert offered()
    set_shed_ore(1)
    assert not offered()
    blocked = platform.submit_behavior(BehaviorIntent.from_json({"behavior_ref": "haul_small"}, actor_id=carrier))
    assert blocked["status"] == "rejected"
    set_shed_ore(stock)
    start(town, "haul_small", carrier)
    platform.step()
    assert repositories.entities.get_agent(carrier)["initial_state"]["active_action"] == "travel_to"
    set_shed_ore(1)
    for _ in range(100):
        platform.step()
        person = repositories.entities.get_agent(carrier)
        if not person["initial_state"].get("active_behavior_id"):
            break
    assert person["initial_state"]["location_id"] == "north_shed"
    assert person["initial_state"]["last_platform_result"]["status"] != "completed"
    assert person["inventory"].get("small_ore_parcel", 0) == 0
    props = repositories.metadata.world_properties()
    assert (props["shed_ore"], props["freight_slots"], props["haul_small_buyer"], props["haul_small_cost"]) == (1, 1, 0, 0)
    assert not repositories.events.recent_events_by_types(["town.small_freight_dispatched"])
    assert cash_total(town) == 20000


def test_two_calls_to_a_proposed_subtree_visit_their_own_stops(town):
    from sim2.api.text import TextWorldSession

    platform = town.platform
    for name, nodes in [
        ("Visit route stop", [
            {"type": "condition", "expression": "context.stop in ['north_shed', 'stone_bay']"},
            {"type": "action", "action_id": "travel_to", "parameters": {"location_id": "context.stop"}},
        ]),
        ("Inspect both stops", [
            {"type": "behavior", "behavior_id": "Visit route stop", "parameters": {"stop": "north_shed"}},
            {"type": "behavior", "behavior_id": "Visit route stop", "parameters": {"stop": "stone_bay"}},
        ]),
    ]:
        proposal = {"definition_type": "behavior", "name": name, "assign_to": [PLAYER], "definition": {"nodes": nodes}}
        if name == "Visit route stop":
            proposal["definition"]["parameter_defaults"] = {"stop": "north_shed"}
        registered = platform.submit_definition_proposal("god", proposal)
        assert registered["status"] == "accepted", registered
    choices = town.player_view(PLAYER)["actions"]
    index = next(index for index, row in enumerate(choices, 1) if row["ref"] == "behavior:inspect_both_stops")
    cli = TextWorldSession(platform, player_id=PLAYER)
    assert cli.execute(f"do {index}").startswith("status=accepted")
    visited = []
    for _ in range(100):
        platform.step()
        state = platform.store.repositories.entities.get_agent(PLAYER)["initial_state"]
        if not visited or visited[-1] != state["location_id"]:
            visited.append(state["location_id"])
        if not state.get("active_behavior_id"):
            break
    assert state["last_platform_result"]["status"] == "completed", state
    assert visited[-2:] == ["north_shed", "stone_bay"]


@pytest.mark.parametrize(("actor", "behavior", "work_site", "stock", "other_stock"), [
    ("carrier_ruansheng", "drink_shed_tea", "north_shed", "shed_staff_tea", "workshop_staff_tea"),
    ("workshop_master", "drink_workshop_tea", "old_workshop", "workshop_staff_tea", "shed_staff_tea"),
])
def test_shift_tea_binds_the_same_site_and_stock_at_admission_and_execution(
    town, actor, behavior, work_site, stock, other_stock,
):
    platform = town.platform
    repo = platform.store.repositories

    def offered():
        return any(row["ref"] == f"behavior:{behavior}" for row in platform.decision_view(actor)["executable_behaviors"])

    stage_inn_actor(town, actor, "gate_square")
    with platform.store.transaction():
        platform._services["tick"].set_world_property(other_stock, 2)
    assert not offered()
    stage_inn_actor(town, actor, work_site)
    assert not offered()
    with platform.store.transaction():
        platform._services["tick"].set_world_property(stock, 1)
    assert offered()
    forged = BehaviorIntent.from_json({"behavior_ref": behavior, "parameters": {"tea_stock": other_stock}}, actor_id=actor)
    assert platform.submit_behavior(forged)["failed_check"] == "parameters"
    start(town, behavior, actor)
    settled = finish(town, actor)["world_properties"]
    assert (settled[stock], settled[other_stock]) == (0, 2)
    receipt, = repo.events.recent_events_by_types(["town.market_supply_used"])
    assert (receipt["actor_id"], receipt["location_id"], receipt["units"]) == (actor, work_site, 1)
    assert not offered()


@pytest.mark.parametrize(("kind", "stock", "price", "result"), [
    ("water", "inn_day_water", 35, "inn_day_drink"),
    ("tea", "inn_day_tea", 50, "inn_day_tea"),
    ("meal", "inn_day_meals", 55, "inn_day_meal"),
])
def test_day_guest_kind_holds_one_seat_and_settles_the_quoted_service(town, kind, stock, price, result):
    platform = town.platform
    actor = "grocer_luxian"
    repo = platform.store.repositories
    stage_inn_actor(town, actor, "south_inn")
    with platform.store.transaction():
        guest = repo.entities.get_agent(actor)
        guest["needs"]["satiety"] = 55
        repo.entities.update_agent(actor, guest)
        if kind == "tea":
            price = 43
            platform._services["tick"].set_world_property("inn_day_tea_price", price)
        for key, value in {"inn_day_open": 1, "inn_day_seats": 1, stock: 1}.items():
            platform._services["tick"].set_world_property(key, value)
    wallet = repo.entities.get_agent(actor)["inventory"]["coin"]
    start(town, "visit_inn_day", actor)
    for _ in range(3):
        platform.step()
        state = repo.entities.get_agent(actor)["initial_state"]
        if state.get("active_action") == "use_service":
            break
    assert state["active_action_parameters"]["kind"] == f"serve_inn_day_guest_{kind}"
    held = repo.metadata.world_properties()
    assert (held["inn_day_seats"], held[stock], held["holding_inn_cash"]) == (0, 0, 0)
    assert repo.entities.get_agent(actor)["inventory"]["coin"] == wallet - price
    with platform.store.transaction():
        platform._services["tick"].set_world_property(f"inn_day_{kind}_price", price + 12)
    settled = finish(town, actor)["world_properties"]
    assert (settled["inn_day_seats"], settled[stock], settled["holding_inn_cash"]) == (1, 0, price)
    assert settled["inn_day_gross"] == price
    receipt, = repo.events.recent_events_by_types(["town.inn_day_service"])
    assert (receipt["service"], receipt["paid"], receipt["actor_id"]) == (result, price, actor)
    assert cash_total(town) == 20000


def test_bulk_cloth_order_locks_quote_and_refunds_on_cancel(town):
    from sim2.api.text import TextWorldSession

    platform = town.platform
    repo = platform.store.repositories
    session = TextWorldSession(platform, player_id=PLAYER)
    with platform.store.transaction():
        actor = repo.entities.get_agent(PLAYER)
        actor["initial_state"]["location_id"] = "stone_bay"
        repo.entities.update_agent(PLAYER, actor)
        platform._services["tick"].set_world_property("bay_cloth_price", 13)
    before = repo.metadata.world_properties()
    inventory = dict(repo.entities.get_agent(PLAYER)["inventory"])
    for invalid in (0, -1, 25, "three"):
        rejected = town.player_act({"player_id": PLAYER, "behavior_ref": "behavior:buy_cloth",
                                    "parameters": {"quantity": invalid}})
        assert rejected["status"] == "rejected", rejected
    for cancel in (True, False):
        assert session.execute("do behavior:buy_cloth quantity=3").startswith("status=accepted")
        platform.step()
        held = repo.entities.get_agent(PLAYER)
        assert held["inventory"]["coin"] == inventory["coin"] - 39
        assert repo.metadata.world_properties()["bay_cloth"] == before["bay_cloth"] - 3
        with platform.store.transaction():
            platform._services["tick"].set_world_property("bay_cloth_price", 90)
        if cancel:
            platform.interrupt_behavior(PLAYER, "cancel order")
            assert repo.entities.get_agent(PLAYER)["inventory"] == inventory
            assert repo.metadata.world_properties()["bay_cloth"] == before["bay_cloth"]
            assert repo.metadata.world_properties()["bay_cash"] == before["bay_cash"]
            assert not repo.events.recent_events_by_types(["town.cloth_purchased"])
            with platform.store.transaction():
                platform._services["tick"].set_world_property("bay_cloth_price", 13)
        else:
            session.execute("wait 5")
            assert repo.entities.get_agent(PLAYER)["inventory"]["cloth"] == inventory.get("cloth", 0) + 3
            assert repo.metadata.world_properties()["bay_cash"] == before["bay_cash"] + 39
            receipt, = repo.events.recent_events_by_types(["town.cloth_purchased"])
            assert (receipt["units"], receipt["paid"]) == (3, 39)
        assert cash_total(town) == 20000


def test_bay_broker_works_the_paid_cloth_order_from_her_schedule(town):
    from scripts.audit_gate_town import audit_period
    from sim2.platform.simulation.runner import SimulationRunner

    store = town.platform.store
    with store.transaction():
        town.platform._services["tick"].set_world_property("bay_cloth", 4)
        store.repositories.metadata.set("world_minute", 480)
    report = audit_period(SimulationRunner(town.platform, {}), 100)
    assert report["resident_wallets"]["bay_broker_wenlu"]["receipts_by_result"]["weave_bay_cloth"] == 40
    work = store.repositories.events.recent_events_by_types(["behavior.completed"], actor_id="bay_broker_wenlu")
    receipt, = [event for event in work if event.get("result") == "weave_bay_cloth"]
    assert receipt["outcome"]["delta"]["inventory"]["coin"] == {"before": 0, "after": 40}


def test_retail_water_receipt_binds_goods_and_real_payment_to_one_execution(town):
    stage_inn_actor(town, PLAYER, "water_court", rested=True)
    before = town.player_view(PLAYER)
    start(town, "buy_water")
    after = finish(town)
    repo = town.platform.store.repositories
    sale, = repo.events.recent_events_by_types(["town.retail_water"], actor_id=PLAYER)
    assert sale["resource_id"] == "water_stock" and sale["account_id"] == "coop_cash"
    assert sale["buyer_id"] == PLAYER and sale["location_id"] == "water_court"
    assert sale["units"] == before["world_properties"]["water_stock"] - after["world_properties"]["water_stock"] == 1
    assert sale["paid"] == before["inventory"]["coin"] - after["inventory"]["coin"]
    assert sale["paid"] == after["world_properties"]["coop_cash"] - before["world_properties"]["coop_cash"]
    completed, changes = repo.events.behavior_outcome_evidence(PLAYER, sale["execution_id"])
    assert completed["event_type"] == "behavior.completed"
    assert any(row["resource_id"] == sale["resource_id"] and row["after"] < row["before"] for row in changes)
