"""Physical development of the town through orders, work and repeat use."""

import pytest

from sim2.agent_view.compiler import AgentViewCompiler
from sim2.intents.models import BehaviorIntent
from sim2.prompting.renderer import render_context
from test_gate_town import PLAYER, cash_total, finish, stage_inn_actor, start, town
from test_gate_town_market_day import routine

MASTER = "workshop_master"
APPRENTICE = "carpenter_songqiao"
KEEPER = "innkeeper"
COOK = "cook_xunlian"
CARRIER = "carrier_ruansheng"


def do(town, behavior, actor=PLAYER):
    start(town, behavior, actor)
    return finish(town, actor)["world_properties"]


def time_of_second_dawn(town):
    repo = town.platform.store.repositories
    with town.platform.store.transaction():
        repo.metadata.set("world_minute", 1440)
    return repo


def tea_customers(town, brew, servings):
    do(town, brew, KEEPER)
    for _ in range(servings):
        do(town, "buy_inn_public_tea")


def load_at_low_stamina(town, repaired):
    repo = town.platform.store.repositories
    tick = town.platform._services["tick"]
    with town.platform.store.transaction():
        tick.set_world_property("haul_managed", 1)
        tick.set_world_property("freight_cash", 1050)
        tick.set_world_property("holding_freight_cash", 150)
        carrier = repo.entities.get_agent(CARRIER)
        carrier["initial_state"].update(location_id="north_shed", stamina=32)
        repo.entities.update_agent(CARRIER, carrier)
    if repaired:
        do(town, "haul_small", CARRIER)
        dispatched, = repo.events.recent_events_by_types(["town.small_freight_dispatched"])
        assert dispatched["cart_repaired"] == 1
        do(town, "haul_small_resume", CARRIER)
    else:
        intent = BehaviorIntent.from_json({"behavior_ref": "haul_small"}, actor_id=CARRIER)
        blocked = town.platform.submit_behavior(intent)
        assert blocked["failed_check"] == "entry_condition"
        assert "stamina" in blocked["condition"]


@pytest.mark.parametrize("path", ["resident", "repair", "apprentice"])
def test_two_buyers_use_a_real_urn_after_independent_production(town, path):
    repo = time_of_second_dawn(town)
    if path == "repair":
        stage_inn_actor(town, PLAYER, "north_shed")
        do(town, "fund_cart_repair")
    stage_inn_actor(town, PLAYER, "south_inn")
    for _ in range(2):
        tea_customers(town, "brew_inn_public_tea", 1)
    assert do(town, "fund_thermal_trial", KEEPER)["thermal_trial_escrow"] == 35
    if path == "repair":
        attempt = BehaviorIntent.from_json({"behavior_ref": "run_thermal_trial"}, actor_id=MASTER)
        assert town.platform.submit_behavior(attempt)["status"] == "rejected"
        repair = do(town, "repair_shed_cart", MASTER)
        assert repair["shed_cart_repaired"] == 1 and not repair["thermal_cart_escrow"]
    if path != "apprentice":
        load_at_low_stamina(town, repaired=path == "repair")
    learned = do(town, "run_thermal_trial", MASTER)
    assert learned["thermal_master"] == MASTER and not learned["inn_public_urn"]

    ordered = do(town, "order_urn_inn", KEEPER)
    assert ordered["thermal_order_escrow"] == 200
    crafted = do(town, "craft_thermal_order", MASTER)
    assert crafted["thermal_order_escrow"] == 200
    assert not crafted["inn_public_urn"]
    delivered = do(town, "deliver_thermal_inn", MASTER)
    assert delivered["inn_public_urn"] == 1 and not delivered["thermal_order_escrow"]
    do(town, "forge_shift", MASTER)

    if path == "apprentice":
        do(town, "fund_urn_apprentice")
        assert do(town, "demonstrate_urn", MASTER)["thermal_apprentice"] == ""
        assert do(town, "practice_urn", APPRENTICE)["thermal_apprentice"] == APPRENTICE
        stage_inn_actor(town, PLAYER, "south_inn")
    do(town, "stock_inn_tea_fuel", KEEPER)
    tea_customers(town, "brew_inn_public_urn", 2)
    do(town, "stock_inn_tea_water", KEEPER)
    do(town, "brew_inn_public_urn", KEEPER)
    if path == "repair":
        receipts = repo.events.recent_events_by_types(["town.cart_repaired", "town.thermal_trial_funded", "town.thermal_knowledge"])
        completed, repair, funded = receipts
        assert repair["world_minute"] >= funded["world_minute"] + 70
        assert repair["world_minute"] < completed["world_minute"]
    ordered = do(town, "order_urn_kitchen", COOK)
    assert ordered["thermal_order_escrow"] == 230
    maker = APPRENTICE if path == "apprentice" else MASTER
    assert do(town, "craft_thermal_order", maker)["thermal_maker"] == maker
    assert do(town, "deliver_thermal_kitchen", maker)["kitchen_urn_installed"] == 1
    kitchen_receipt, inn_receipt = repo.events.recent_events_by_types(["town.urn_adopted"])
    assert (kitchen_receipt["actor_id"], kitchen_receipt["paid"], kitchen_receipt["wage"]) == (maker, 230, 35)
    assert (inn_receipt["actor_id"], inn_receipt["paid"]) == (MASTER, 200)
    uses = repo.events.recent_events_by_types(["town.tea_brewed"], payload_fields={"service": "public_urn"})
    assert len(uses) == 2 and all((event["units"], event["fuel"]) == (2, 1) for event in uses)
    stage_inn_actor(town, COOK, "river_kitchen", rested=True)
    brewed = routine(town, COOK)["world_properties"]
    assert brewed["kitchen_tea"] == 2
    kitchen_use, = repo.events.recent_events_by_types(["town.tea_brewed"], location_id="river_kitchen")
    assert (kitchen_use["units"], kitchen_use["fuel"]) == (2, 1)
    assert cash_total(town) == 20000


def test_director_observes_adoption_without_commissioning_god(town):
    repo = time_of_second_dawn(town)
    with town.platform.store.transaction():
        source_id = repo.events.append_event("town.thermal_knowledge", MASTER, 1440, {"location_id": "old_workshop"})

    class Director:
        def complete_json(self, *, system, context):
            assert "thermal_adoption" in context and "closes only on its listed receipts" in context
            return {"target_cell": "verb", "gap_id": "thermal_adoption", "source_event_id": source_id,
                    "objective": "观察南巷新茶桶的实际出茶", "reason": "保温工艺已有试烧回执",
                    "player_choice": {"option_a": "买一碗茶", "option_b": "照常办事", "tradeoff": "现金换茶水"}}

    plan = town.platform.plan_structure_with_provider(Director(), 1440)
    assert plan["observe"]["count"] == 2
    assert town.platform.store.connection.execute(
        "SELECT count(*) FROM evolution_task WHERE task_type='god_structural'"
    ).fetchone()[0] == 0
    with town.platform.store.transaction():
        repo.events.append_event("town.tea_brewed", COOK, 1441, {"location_id": "river_kitchen", "units": 2})
        first = repo.events.append_event("town.tea_brewed", KEEPER, 1450, {"service": "public_urn", "units": 2})
    assert town.platform.plan_structure_with_provider(Director(), 1920)["first_use_event_id"] == first
    with town.platform.store.transaction():
        second = repo.events.append_event("town.tea_brewed", KEEPER, 1921, {"service": "public_urn", "units": 2})
    town.platform.plan_structure_with_provider(Director(), 2400)
    finished = repo.metadata.get("last_completed_season_plan")
    assert finished["outcome_event_id"] == second
    assert finished["use_event_ids"] == [first, second]


def test_old_workshop_can_fund_teaching_without_player_money(town):
    repo = time_of_second_dawn(town)
    tick = town.platform._services["tick"]
    with town.platform.store.transaction():
        # Start after the second buyer has reserved the purchase and the workshop
        # has accumulated enough from its earlier trading to choose training.
        for key, value in {
            "thermal_master": MASTER, "thermal_order": 2, "thermal_order_slot": 0,
            "thermal_order_escrow": 230, "kitchen_cash": 970,
            "workshop_cash": 1650, "freight_cash": 950,
        }.items():
            tick.set_world_property(key, value)
    sponsored = routine(town, MASTER)["world_properties"]
    assert (sponsored["thermal_training"], sponsored["thermal_training_escrow"], sponsored["workshop_cash"]) == (1, 75, 1575)
    receipt, = repo.events.recent_events_by_types(["town.thermal_training_funded"])
    assert (receipt["actor_id"], receipt["paid"]) == (MASTER, 75)
    assert repo.entities.get_agent(PLAYER)["inventory"]["coin"] == 600
    assert cash_total(town) == 20000


def test_world_prompts_keep_the_distinct_roles_and_tool_authority(town):
    compiler = AgentViewCompiler(town.platform.store)
    checks = (
        ("agent_decision", MASTER, "只有自己接受并经平台记录", "request_behavior", "propose_entity"),
        ("agent_reflection", MASTER, "引用本人的合格回执", "record_experience", "request_behavior"),
        ("story", "story", "托款仍是托款", "propose_story_beat", "propose_entity"),
        ("god", "god", "哪项知识、工位、可执行动作或授艺规则确实缺失", "propose_entity", "propose_story_beat"),
        ("world_builder", "world_builder", "Validate the complete template", "submit_world_template", "propose_entity"),
    )
    for role, actor, guideline, allowed, excluded in checks:
        context = compiler.build_decision_view(actor, role=role)
        assert guideline in render_context(context, "Review the current task"), role
        tools = {row["name"] for row in context["tools"]}
        assert allowed in tools and excluded not in tools, (role, tools)
