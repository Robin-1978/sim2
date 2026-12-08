from contextlib import closing

import pytest

from sim2.bridge.simulation.runner import run_simulation
from sim2.api.service import ControlService
from sim2.platform.behavior_intent import BehaviorIntent
from sim2.platform.instances.service import create_instance
from sim2.platform.navigation import route_minutes
from worlds import world_path


@pytest.fixture
def river(tmp_path):
    database = create_instance(world_path("diverted_river"), "river-test", tmp_path)
    with closing(ControlService(database)) as service:
        assert service.enter_player("hero", "carrier", "归乡人")["status"] == "accepted"
        yield service


def cash_in_world(service):
    repo = service.platform.store.repositories
    currency = repo.metadata.get("rules")["currency"]
    accounts = set(currency["accounts"])
    item = currency["item"]
    world = repo.metadata.world_properties()
    total = sum(world[key] for key in accounts)
    for actor in repo.entities.list_agents():
        total += actor.get("inventory", {}).get(item, 0)
        for row in actor["initial_state"].get("active_action_reservation", []):
            keys = accounts if row["scope"] == "world" else {item}
            if row["key"] in keys:
                total += row["amount"]
    return total


def test_city_watch_labels_receipts_with_configured_service_roles(river):
    repo = river.platform.store.repositories
    with river.platform.store.transaction():
        structural = repo.events.append_event(
            "entity.created", "river_buildout", 1, {"name": "北岸水闸", "visibility": "public"},
        )
        narrative = repo.events.append_event(
            "story.beat.activated", "river_chronicle", 2,
            {"title": "水闸重新开闸", "audience": ["hero"], "visibility": "public"},
        )

    receipts = river.player_view("hero")["city_watch"]["role_receipts"]
    labels = {receipt["id"]: receipt["role"] for receipt in receipts}
    assert labels[structural] == "river_buildout"
    assert labels[narrative] == "river_chronicle"


def submit(service, behavior, *, parameters=None):
    return service.player_act({
        "player_id": "hero",
        "behavior_ref": f"behavior:{behavior}",
        "parameters": parameters or {},
    })


def perform(service, behavior, *, parameters=None):
    result = submit(service, behavior, parameters=parameters)
    assert result["status"] == "accepted", result
    agents = service.platform.store.repositories.entities
    for minute in range(80):
        assert cash_in_world(service) == 950
        actor = agents.get_agent("hero")
        state = actor["initial_state"]
        if not state.get("active_behavior_id"):
            assert state["last_platform_result"]["status"] == "completed", state
            return minute, actor
        service.platform.step()
    pytest.fail(f"{behavior} did not finish")


def perform_as(service, actor_id, behavior, *, parameters=None):
    intent = BehaviorIntent.from_json({
        "behavior_ref": f"behavior:{behavior}",
        "actor_id": actor_id,
        "parameters": parameters or {},
    })
    result = service.platform.submit_behavior(intent)
    assert result["status"] == "accepted", result
    agents = service.platform.store.repositories.entities
    for minute in range(120):
        assert cash_in_world(service) == 950
        actor = agents.get_agent(actor_id)
        state = actor["initial_state"]
        if not state.get("active_behavior_id") and not state.get("active_bt_instance"):
            assert state["last_platform_result"]["status"] == "completed", state
            return minute, actor
        service.platform.step()
    pytest.fail(f"{behavior} did not finish for {actor_id}")


@pytest.mark.parametrize(
    ("behavior", "minutes", "player_cash", "destination", "settled"),
    [
        ("first_ferry", 32, 144, "west_market", {"ferry_stage": 6, "ferry_deposit": 0, "ferry_escrow": 0,
                                                 "west_grain": 18, "east_grain": 24, "grain_delivered": 12}),
        ("first_bridge", 52, 140, "bridge_site", {"bridge_stage": 8, "bridge_escrow": 0, "bridge_open": 1, "boards": 6}),
        ("first_warehouse", 42, 136, "east_warehouse", {"warehouse_stage": 5, "warehouse_received": 20,
                                                       "warehouse_a_escrow": 0, "warehouse_b_escrow": 0}),
    ],
)
def test_opening_offers_settle_in_the_player_world(river, behavior, minutes, player_cash, destination, settled):
    repo = river.platform.store.repositories
    actions = river.player_view("hero")["actions"]
    assert any(option["ref"] == f"behavior:{behavior}" for option in actions), actions
    elapsed, player = perform(river, behavior)
    assert elapsed == minutes
    assert player["inventory"]["coin"] == player_cash
    assert player["initial_state"]["location_id"] == destination
    world = repo.metadata.world_properties()
    assert {key: world[key] for key in settled} == settled

    if behavior == "first_ferry":
        receipt, = repo.events.recent_events_by_types(["river.delivery.settled"])
        task = repo.evolution.get_task(f"role:river_audit:review_delivery:{receipt['event_id']}")
        assert task["status"] == "ready"
    elif behavior == "first_bridge":
        assert route_minutes(river.platform.store, "bridge_site", "west_market") == 12
        assert route_minutes(river.platform.store, "west_market", "bridge_site") == 12
    else:
        receipts = repo.events.recent_events_by_types(["river.warehouse.received"])
        assert {receipt["owner_id"] for receipt in receipts} == {"cen_he", "ye_xing"}
        assert world["warehouse_a_stock"] == world["warehouse_b_stock"] == 10
        assert world["grower_goods"] == world["ropeworks_goods"] == 0


def test_trial_expiry_refunds_the_escrow_without_duplicating_money(river):
    perform(river, "ferry_buy")
    repo = river.platform.store.repositories
    assert repo.metadata.world_properties()["ferry_escrow"] == 84
    for _ in range(48):
        river.platform.step()
        assert cash_in_world(river) == 950
    assert repo.metadata.world_properties()["ferry_escrow"] == 0
    released, = repo.events.recent_events_by_types(["river.contract.released"])
    assert released["contract_id"] == "F1"


def test_land_freight_after_bridge_changes_route_receipts_and_keeps_trading(river):
    perform(river, "first_bridge")
    elapsed, player = perform(river, "land_freight")
    assert elapsed == 34
    assert player["inventory"]["coin"] == 152
    repo = river.platform.store.repositories
    route = repo.events.recent_events_by_types(["route.used"], payload_fields={"from": "east_farm"})
    delivery, = repo.events.recent_events_by_types(["river.delivery.settled"])
    assert route[0]["minutes"] == 19
    assert route[0]["world_minute"] < delivery["world_minute"]
    assert delivery["delivered"] == 4


def test_expired_trial_allows_deposit_recovery(river):
    perform(river, "ferry_buy")
    perform(river, "ferry_pledge")
    for _ in range(45):
        river.platform.step()
    _, player = perform(river, "ferry_recover_deposit")
    assert player["inventory"]["coin"] == 72
    assert player["inventory"]["grain"] == 12
    assert river.platform.store.repositories.metadata.world_properties()["ferry_deposit"] == 0


def advance_to(service, minute):
    while service.status()["world_minute"] < minute:
        service.platform.step()
        assert cash_in_world(service) == 950


@pytest.mark.parametrize("behavior", ["first_bridge", "first_warehouse", "first_ferry"])
def test_opening_quote_closes_before_it_would_make_the_player_travel_in_vain(river, behavior):
    latest = 19 if behavior == "first_ferry" else 18
    ref = f"behavior:{behavior}"
    advance_to(river, latest)
    assert any(option["ref"] == ref for option in river.player_view("hero")["actions"])
    advance_to(river, latest + 1)
    assert all(option["ref"] != ref for option in river.player_view("hero")["actions"])
    assert submit(river, behavior)["status"] == "rejected"
    player = river.platform.store.repositories.entities.get_agent("hero")
    assert player["initial_state"]["location_id"] == "east_pier"
    assert player["inventory"]["coin"] == 120


def test_bridge_can_still_settle_exactly_at_the_deadline(river):
    advance_to(river, 18)
    elapsed, player = perform(river, "first_bridge")
    assert elapsed == 52
    assert river.status()["world_minute"] == 70
    assert player["inventory"]["coin"] == 140


def test_bridge_receipt_wakes_chronicle_and_grounds_the_next_director_review(river):
    perform(river, "first_bridge")
    platform = river.platform
    repo = platform.store.repositories
    bridge, = repo.events.recent_events_by_types(["river.bridge.commissioned"])
    source_id = bridge["event_id"]

    class Chronicle:
        def complete_json(self, **kwargs):
            return {"intent_type": "propose_story_beat", "beat": "便桥通过验收", "summary": "便桥经过验收，通路已经开放。",
                    "audience": ["归乡人"]}

    class Director:
        def complete_json(self, **kwargs):
            return {"target_cell": "place", "gap_id": "light_bridge_traffic", "source_event_id": source_id,
                    "reason": "便桥验收已经完成，观察陆运是否实际使用便桥。", "objective": "核对便桥通行与陆运收粮",
                    "player_choice": "走便桥查看路线，或等待西市陆运收粮"}

    first = run_simulation(platform, 1, providers={"river_chronicle": Chronicle(), "river_director": Director()})
    assert first.story_sessions == 1
    assert first.director_plans == 0
    beat, = repo.events.recent_events_by_types(["story.beat.activated"])
    assert (beat["actor_id"], beat["source_event_id"]) == ("river_chronicle", source_id)

    with platform.store.transaction():
        evolution = repo.metadata.get("evolution")
        evolution["director"]["cadence_minutes"] = repo.metadata.world_minute() + 1
        repo.metadata.set("evolution", evolution)
    second = run_simulation(platform, 1, providers={"river_director": Director()})
    assert second.director_plans == 1
    plan = repo.metadata.get("season_plan")
    assert (plan["role"], plan["mainline"]["source_event_id"]) == ("river_director", source_id)
    assert plan["observe"] and not any(task["role"] == "river_buildout" for task in platform.ready_evolution_tasks())


@pytest.mark.parametrize(
    ("sign", "buy", "deadline", "cash", "escrow"),
    [
        ("bridge_sign", "bridge_buy_boards", 70, 120, "bridge_escrow"),
        ("warehouse_lease", "warehouse_boards", 64, 108, "warehouse_a_escrow"),
    ],
)
def test_expired_contract_cannot_start_or_settle_an_old_charge(river, sign, buy, deadline, cash, escrow):
    perform(river, "travel", parameters={"location_id": "east_warehouse"})
    perform(river, sign)
    advance_to(river, deadline - 1)
    assert submit(river, buy)["status"] == "accepted"
    advance_to(river, deadline + 8)
    assert submit(river, buy)["status"] == "rejected"
    repo = river.platform.store.repositories
    player = repo.entities.get_agent("hero")
    assert player["inventory"]["coin"] == cash
    assert repo.metadata.world_properties()["boards"] == 8
    assert repo.metadata.world_properties()[escrow] == 0
    assert player["initial_state"]["last_platform_result"]["status"] == "failed"


def test_ferry_pledge_crossing_expiry_returns_the_held_player_money(river):
    perform(river, "ferry_buy")
    advance_to(river, 53)
    assert submit(river, "ferry_pledge")["status"] == "accepted"
    advance_to(river, 58)
    repo = river.platform.store.repositories
    world = repo.metadata.world_properties()
    assert world["ferry_stage"] == 9
    assert world["ferry_escrow"] == world["ferry_deposit"] == 0
    assert repo.entities.get_agent("hero")["inventory"]["coin"] == 72


def test_purchasing_power_failure_has_receipt_and_funded_relief_restores_retail(river):
    perform(river, "first_ferry")
    repo = river.platform.store.repositories
    advance_to(river, 150)
    evidence, = repo.events.recent_events_by_types(["river.market.unfunded"])
    assert (evidence["world_minute"], evidence["stock"], evidence["available"], evidence["price"]) == (150, 6, 16, 10)
    assert repo.metadata.world_properties()["missed_sales"] == 0
    assert repo.metadata.world_properties()["unfunded_sales"] == 1

    intent = BehaviorIntent.from_json({"behavior_ref": "fund_relief"}, actor_id="peng_qu")
    assert river.platform.submit_behavior(intent)["status"] == "accepted"
    advance_to(river, 180)
    world = repo.metadata.world_properties()
    recovery, = repo.events.recent_events_by_types(["river.retail.settled"], since_minute=180)
    assert recovery["units"] == 4
    assert world["west_grain"] == 2
    assert world["river_public_cash"] == 160
    assert world["household_cash"] == 16
    assert world["public_relief_batches"] == 1


def test_last_funded_sale_only_counts_as_a_sale_for_that_window(river):
    repo = river.platform.store.repositories
    advance_to(river, 60)
    assert repo.metadata.world_properties()["west_grain"] == 2
    assert repo.metadata.world_properties()["missed_sales"] == 0
    advance_to(river, 90)
    shortage, = repo.events.recent_events_by_types(["river.market.shortage"])
    assert shortage["world_minute"] == 90


def test_warehouse_intake_terms_settle_independently_and_only_once(river):
    perform(river, "travel", parameters={"location_id": "east_warehouse"})
    for behavior in ("warehouse_lease", "warehouse_boards", "warehouse_prepare"):
        perform(river, behavior)

    repo = river.platform.store.repositories
    _, player = perform(river, "warehouse_receive_b")
    world = repo.metadata.world_properties()
    assert player["inventory"]["coin"] == 106
    assert (world["warehouse_a_escrow"], world["warehouse_b_escrow"]) == (30, 0)
    assert (world["warehouse_a_stock"], world["warehouse_b_stock"]) == (0, 10)
    assert submit(river, "warehouse_receive_b")["status"] == "rejected"

    _, player = perform(river, "warehouse_receive_a")
    assert player["inventory"]["coin"] == 136
    receipts = repo.events.recent_events_by_types(["river.warehouse.received"], oldest_first=True)
    assert [(row["contract_id"], row["owner_id"], row["paid"]) for row in receipts] == [
        ("W2", "ye_xing", 30), ("W1", "cen_he", 30),
    ]
    assert submit(river, "warehouse_receive_a")["status"] == "rejected"


def test_residents_get_scheduled_turns(river):
    rows = river.platform.store.connection.execute(
        "SELECT actor_id,due_minute,cadence_minutes FROM evolution_task WHERE task_type='resident_turn'"
    ).fetchall()
    assert {str(row[0]) for row in rows} == {
        "lin_xi", "cen_he", "song_hui", "pei_shi", "ye_xing", "ruan_chuan", "peng_qu",
    }
    assert all(int(row[1]) == 120 and int(row[2]) == 120 for row in rows)


def test_bridge_opens_a_sixteen_bag_cart_order(river):
    perform(river, "first_bridge")
    perform(river, "travel", parameters={"location_id": "east_farm"})
    perform(river, "cart_load")
    perform(river, "travel", parameters={"location_id": "west_market"})
    _, player = perform(river, "cart_deliver")
    assert player["inventory"]["coin"] == 188
    delivery, = river.platform.store.repositories.events.recent_events_by_types(["river.delivery.settled"])
    assert (delivery["delivered"], delivery["paid"]) == (16, 112)


def test_ferry_charter_repeats_after_the_trial(river):
    perform(river, "first_ferry")
    perform(river, "travel", parameters={"location_id": "east_pier"})
    _, player = perform(river, "charter_cross")
    assert player["inventory"]["coin"] == 126
    assert player["initial_state"]["location_id"] == "west_market"


def test_warehouse_goods_can_be_dispatched_downstream(river):
    perform(river, "travel", parameters={"location_id": "east_warehouse"})
    for behavior in ("warehouse_lease", "warehouse_boards", "warehouse_prepare",
                     "warehouse_receive_a", "warehouse_receive_b"):
        perform(river, behavior)
    _, player = perform(river, "dispatch_grower")
    assert player["inventory"]["coin"] == 146
    _, player = perform(river, "dispatch_rope")
    assert player["inventory"]["coin"] == 156
    world = river.platform.store.repositories.metadata.world_properties()
    assert (world["warehouse_a_stock"], world["warehouse_b_stock"]) == (0, 0)


def test_three_player_absent_days_keep_the_ledger_and_market_alive(river):
    repo = river.platform.store.repositories
    report = run_simulation(river.platform, 360, providers={})
    world = repo.metadata.world_properties()
    assert report.stop_reason is None
    assert repo.events.recent_events_by_types(["river.delivery.settled"])
    assert repo.events.recent_events_by_types(["river.grain.harvested"])
    assert any(repo.events.recent_events_by_types([event]) for event in (
        "river.boards.cut", "river.rope.twisted", "river.retail.settled", "river.market.wages",
    ))
    assert river.platform.store.connection.execute("SELECT COUNT(*) FROM llm_call").fetchone()[0] == 0
    assert world["grain_price"] in (8, 9, 10)
    assert world["retail_units"] > 0
    assert repo.events.recent_events_by_types(["market.quote_changed"])
    assert cash_in_world(river) == 950


def test_runner_and_player_bind_the_same_freight_actions_to_different_accounts(river):
    repo = river.platform.store.repositories
    variants = {row["id"]: row for row in repo.entities.get_definitions("action_def")}
    for action in ("buy_goods", "sell_goods"):
        assert {"runner_freight", "walk_freight"} <= variants[action]["variants"].keys()
    intent = BehaviorIntent.from_json({"behavior_ref": "runner_freight"}, actor_id="ruan_chuan")
    assert river.platform.submit_behavior(intent)["status"] == "accepted"
    advance_to(river, 44)
    world = repo.metadata.world_properties()
    receipt, = repo.events.recent_events_by_types(["river.delivery.settled"])
    assert (receipt["actor_id"], receipt["delivered"], receipt["paid"]) == ("ruan_chuan", 4, 28)
    assert (world["last_delivery_units"], world["last_delivery_paid"]) == (4, 28)
    assert world["runner_cash"] == 40
    assert repo.entities.get_agent("ruan_chuan").get("inventory", {}).get("coin", 0) == 0


def test_river_factions_and_commercial_relationships_are_loaded(river):
    repo = river.platform.store.repositories
    factions = {item["id"]: item for item in repo.entities.entities_of_type("faction")}
    assert factions["river_haulers"]["name"] == "河运同业"
    assert factions["river_market"]["name"] == "粮市联营"
    relationships = repo.entities.list_relationships()
    assert any(
        item["from"] == "lin_xi" and item["to"] == "ruan_chuan"
        and item["type"] == "route_rival" and item["relation_strength"] < 0
        for item in relationships
    )
    assert any(
        item["from"] == "cen_he" and item["to"] == "song_hui"
        and item["type"] == "supplier" and item["relation_strength"] > 0
        for item in relationships
    )


def test_supply_claim_wakes_both_couriers_and_resolves_with_a_delivery(river):
    repo = river.platform.store.repositories
    run_simulation(river.platform, 90, providers={})
    assert repo.metadata.world_properties()["supply_claim_open"] == 1
    opened, = repo.events.recent_events_by_types(["river.supply.claim_opened"])
    assert (opened["world_minute"], opened["deadline_minutes"], opened["units"]) == (90, 60, 4)
    assert opened["claimants"] == opened["audience"] == ["lin_xi", "ruan_chuan"]
    for actor_id in opened["audience"]:
        brief, = river.platform.decision_view(actor_id)["decision_briefs"]
        assert brief["event_id"] == opened["event_id"]
        assert brief["claimants"] == ["林汐", "阮川"]
        assert brief["remaining_minutes"] == 60
    run_simulation(river.platform, 36, providers={})
    world = repo.metadata.world_properties()
    delivery, = repo.events.recent_events_by_types(["river.delivery.settled"], since_minute=90)
    resolved, = repo.events.recent_events_by_types(["river.supply.claim_resolved"])
    assert delivery["actor_id"] == "ruan_chuan"
    assert delivery["world_minute"] < resolved["world_minute"]
    assert (world["supply_claim_open"], world["supply_claim_resolved"]) == (0, 1)
    assert world["market_confidence"] == pytest.approx(0.7)


def test_supply_claims_repeat_and_reserve_growth_capacity(river):
    repo = river.platform.store.repositories
    config = repo.metadata.get("evolution")["director"]
    assert config["cadence_minutes"] == 1440
    assert config["window_minutes"] == 1440
    assert config["role"] == "river_director"
    assert set(config) <= {
        "role", "cadence_minutes", "window_minutes", "targets", "max_cell_units", "saturation",
        "kickoff", "context_properties", "context_relations", "context_residents",
        "context_events", "evidence", "gaps", "followups", "replan_on", "behavior_action",
        "growth_task", "narrative_direction",
    }
    assert set(repo.metadata.get("evolution")["contracts"]) == {"god_structural"}
    groups = repo.metadata.get("evolution")["event_wake_policy"]["consumers"]["river_buildout"]["event_groups"]
    assert any(
        item.get("task_type") == "god_structural"
        and item.get("minimum_events") == 2
        and not item.get("distinct_by")
        and "river.supply.claim_resolved" in item.get("event_types", [])
        for item in groups
    )
    structural_contract = repo.metadata.get("evolution")["contracts"]["god_structural"]
    assert structural_contract["max_tool_calls"] == 16
    assert "public_event" in structural_contract["result"]
    assert "不得使用 resource_transfer" in structural_contract["result"]

    run_simulation(river.platform, 210, providers={})
    opened = repo.events.recent_events_by_types(["river.supply.claim_opened"], oldest_first=True)
    resolved = repo.events.recent_events_by_types(["river.supply.claim_resolved"], oldest_first=True)
    assert [row["world_minute"] for row in opened[:2]] == [90, 180]
    assert len(resolved) >= 2
    assert opened[1]["event_id"] > resolved[0]["event_id"]
    structural = [
        task for task in repo.evolution.ready_evolution_tasks()
        if task["role"] == "river_buildout" and task["task_type"] == "god_structural"
    ]
    assert structural, repo.evolution.ready_evolution_tasks()
    assert max(row["event_id"] for row in structural[0]["source_events"]) == resolved[1]["event_id"]
    assert cash_in_world(river) == 950


def test_warehouse_customer_batches_regenerate_and_dispatch_twice(river):
    repo = river.platform.store.repositories
    perform(river, "travel", parameters={"location_id": "east_warehouse"})
    for behavior in (
        "warehouse_lease", "warehouse_boards", "warehouse_prepare",
        "warehouse_receive_a", "warehouse_receive_b", "dispatch_grower", "dispatch_rope",
    ):
        perform(river, behavior)
    first_dispatch_cash = repo.entities.get_agent("hero")["inventory"]["coin"]
    assert (first_dispatch_cash, cash_in_world(river)) == (156, 950)

    perform_as(river, "cen_he", "warehouse_restock_grower")
    for _ in range(3):
        perform_as(river, "ye_xing", "twist_rope")
    perform_as(river, "ye_xing", "warehouse_restock_rope")
    assert (repo.metadata.world_properties()["grower_goods"],
            repo.metadata.world_properties()["ropeworks_goods"]) == (10, 10)

    perform(river, "warehouse_receive_a")
    perform(river, "dispatch_grower")
    run_simulation(river.platform, 30, providers={})
    perform(river, "warehouse_receive_b")
    perform(river, "dispatch_rope")

    world = repo.metadata.world_properties()
    assert repo.entities.get_agent("hero")["inventory"]["coin"] == 236
    # The waiting period lets Cen He independently stage the following batch.
    assert world["ropeworks_goods"] == 0
    assert world["grower_goods"] in (0, 10)
    assert (world["warehouse_a_stock"], world["warehouse_b_stock"]) == (0, 0)
    assert (world["warehouse_a_escrow"], world["warehouse_b_escrow"]) == (30, 30)
    assert len(repo.events.recent_events_by_types(["river.warehouse.restocked"])) >= 2
    assert len(repo.events.recent_events_by_types(["river.warehouse.dispatched"])) == 4
    assert cash_in_world(river) == 950


def test_runner_relief_cycle_repeats_from_west_market_with_its_own_account(river):
    repo = river.platform.store.repositories
    ruan = repo.entities.get_agent("ruan_chuan")
    assert {"runner_freight", "runner_relief_cycle"} <= set(ruan["initial_bt_ids"])
    assert {"runner_load", "runner_deliver"}.isdisjoint(ruan["initial_bt_ids"])
    perform_as(river, "ruan_chuan", "runner_freight")
    assert repo.entities.get_agent("ruan_chuan")["initial_state"]["location_id"] == "west_market"
    perform_as(river, "ruan_chuan", "runner_relief_cycle")
    deliveries = repo.events.recent_events_by_types(["river.delivery.settled"], oldest_first=True)
    assert [(row["actor_id"], row["delivered"]) for row in deliveries] == [
        ("ruan_chuan", 4), ("ruan_chuan", 4),
    ]
    assert repo.entities.get_agent("ruan_chuan")["initial_state"]["location_id"] == "west_market"
    assert repo.metadata.world_properties()["runner_cash"] == 52
    assert cash_in_world(river) == 950
