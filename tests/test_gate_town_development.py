"""Physical development of the town through orders, work and repeat use."""

import pytest

from sim2.agents.agenda import run_agenda_turn
from sim2.agents.context.compiler import AgentViewCompiler
from sim2.world.intents.models import BehaviorIntent
from sim2.agents.prompts.renderer import render_context
from test_gate_town import PLAYER, cash_total, finish, stage_inn_actor, start, town, use_legacy_director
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
    from sim2.platform.resident_conversations import authored_reply
    reply = authored_reply(town.platform.store, town.platform.conditions, repo.entities.get_agent(APPRENTICE),
                           "urn_order", speaker_id=PLAYER)
    assert ("三十五分" in reply) == (path == "apprentice")
    kitchen_receipt, inn_receipt = repo.events.recent_events_by_types(["town.urn_adopted"])
    assert repo.entities.get_agent(maker)["needs"]["standing"] >= 64
    if path == "apprentice":
        assert repo.entities.get_agent(maker)["needs"]["ambition"] >= 73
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
    use_legacy_director(town)
    repo = time_of_second_dawn(town)
    with town.platform.store.transaction():
        source_id = repo.events.append_event("town.thermal_knowledge", MASTER, 1350, {"location_id": "old_workshop"})

    class Director:
        def complete_json(self, *, system, context):
            assert "thermal_adoption" in context and "closes only on its listed receipts" in context
            assert "player_choice (one short STRING" in context
            return {"target_cell": "verb", "gap_id": "thermal_adoption", "source_event_id": source_id,
                    "objective": "观察南巷新茶桶的实际出茶", "reason": "保温工艺已有试烧回执",
                    "player_choice": {"option_a": "买一碗茶", "option_b": "照常办事", "tradeoff": "现金换茶水"}}

    director = town.platform._services["agenda"]
    config = director._config()
    assert not director._eligible_gaps(config, 1439, ["verb"])
    assert director._eligible_gaps(config, 1440, ["verb"])[0]["gap_id"] == "thermal_adoption"
    plan = run_agenda_turn(town.platform, Director(), 1440)
    assert plan["observe"]["count"] == 2
    assert town.platform.store.connection.execute(
        "SELECT count(*) FROM evolution_task WHERE task_type='god_structural'"
    ).fetchone()[0] == 0
    with town.platform.store.transaction():
        repo.events.append_event("town.tea_brewed", COOK, 1441, {"location_id": "river_kitchen", "units": 2})
        repo.events.append_event("town.public_tea_sale", PLAYER, 1442, {"location_id": "south_inn", "paid": 40})
        first = repo.events.append_event("town.tea_brewed", KEEPER, 1450, {"service": "public_urn", "units": 2})
    assert run_agenda_turn(town.platform, Director(), 1920)["first_use_event_id"] == first
    with town.platform.store.transaction():
        second = repo.events.append_event("town.tea_brewed", KEEPER, 1921, {"service": "public_urn", "units": 2})
    run_agenda_turn(town.platform, Director(), 2400)
    assert repo.metadata.get("season_plan")["status"] == "active"
    with town.platform.store.transaction():
        repo.events.append_event("town.public_tea_sale", PLAYER, 2401, {"location_id": "river_kitchen", "paid": 40})
        sale = repo.events.append_event("town.public_tea_sale", PLAYER, 2402, {"location_id": "south_inn", "paid": 40})
    town.platform.plan_structure(2880)
    finished = repo.metadata.get("last_completed_season_plan")
    assert finished["outcome_event_id"] == sale
    assert finished["use_event_ids"] == [first, second, sale]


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
    )
    for role, actor, guideline, allowed, excluded in checks:
        context = compiler.build_decision_view(actor, role=role)
        assert guideline in render_context(context, "Review the current task"), role
        tools = {row["name"] for row in context["tools"]}
        assert allowed in tools and excluded not in tools, (role, tools)


def test_director_skips_resolved_orders_and_keeps_wait_across_reopen(town):
    use_legacy_director(town)
    from sim2.platform.runtime import Platform

    p = town.platform
    repo = p.store.repositories
    with p.store.transaction():
        repo.events.append_event("town.thermal_trial_funded", KEEPER, 400, {"target_id": MASTER})
        repo.events.append_event("town.thermal_knowledge", MASTER, 450, {})
        repo.events.append_event("town.cart_repair_funded", KEEPER, 460, {"target_id": MASTER})
    prompts = []

    class Director:
        def complete_json(self, *, system, context):
            assert "你是门下小镇的导演" in system
            prompts.append(context)
            return {"target_cell": "wait", "reason": "等待已托管的车轴完工"}

    director = Director()
    assert run_agenda_turn(p, director, 480)["status"] == "wait"
    assert '"gap_id": "thermal_trial"' not in prompts[0]
    assert all(name in prompts[0] for name in ("唐真", "梁照", "白砾"))
    reopened = Platform(p.store.db_path)
    try:
        assert run_agenda_turn(reopened, director, 480)["minute"] == 480
        assert len(prompts) == 1
        assert run_agenda_turn(reopened, director, 960)["review_at"] == 1440
        assert len(prompts) == 2
        with reopened.store.transaction():
            reopened.store.repositories.events.append_event("town.cart_repaired", MASTER, 961, {})
        run_agenda_turn(reopened, director, 961)
        assert '"gap_id": "cart_service"' not in prompts[-1]
        assert len(prompts) == 3
    finally:
        reopened.close()


def test_interleaved_commissions_require_the_selected_order_receipt(town):
    use_legacy_director(town)
    p = town.platform
    repo = p.store.repositories
    with p.store.transaction():
        config = repo.metadata.get("evolution")
        settings = config.get("evolution", config)["director"]
        spec = next(gap for gap in settings["gaps"] if gap["id"] == "thermal_trial")
        spec["observe"]["match_source"] = {"order_id": "order_id"}
        repo.metadata.set("evolution", config)
        a, b = [repo.events.append_event("town.thermal_trial_funded", KEEPER, 450, {"order_id": key}) for key in ("a", "b")]

    class Director:
        selected = a

        def complete_json(self, *, system, context):
            return {"target_cell": "verb", "gap_id": "thermal_trial", "source_event_id": self.selected,
                    "objective": "试烧", "reason": "已托管", "player_choice": "优先试烧或修车"}

    director = Director()
    run_agenda_turn(p, director, 480)
    with p.store.transaction():
        repo.events.append_event("town.thermal_knowledge", MASTER, 490, {"order_id": "b"})
    assert run_agenda_turn(p, director, 960)["status"] == "active"
    with p.store.transaction():
        done = repo.events.append_event("town.thermal_knowledge", MASTER, 970, {"order_id": "a"})
    p.plan_structure(1440)
    assert repo.metadata.get("last_completed_season_plan")["use_event_ids"] == [done]
    assert repo.events.events_by_ids([b])[0]["order_id"] == "b"


@pytest.mark.parametrize("first_consumed", [True, False])
def test_story_keeps_turning_point_inside_the_existing_budget(town, first_consumed):
    p = town.platform
    service = p._services["events"]
    def publish(kind, minute):
        with p.store.transaction():
            return service.publish(kind, APPRENTICE, minute, {}, wake="configured")

    publish("town.kitchen_tea_sale", 100)
    first, = [t for t in p.ready_evolution_tasks() if t["role"] == "story"]
    if first_consumed:
        p.complete_evolution_task(first["task_id"])
    publish("town.thermal_apprentice_qualified", 110)
    publish("town.kitchen_tea_sale", 150)
    if first_consumed:
        assert not [t for t in p.ready_evolution_tasks() if t["role"] == "story"]
        with p.store.transaction():
            p._services["evolution"].emit_due_evolution_tasks(460)
    task, = [t for t in p.ready_evolution_tasks() if t["role"] == "story"]
    receipt, = p.store.repositories.events.events_by_ids([task["source_event_id"]])
    assert receipt["event_type"] == "town.thermal_apprentice_qualified"


def test_broker_cosigns_only_after_trust_and_settles_the_dispute(town):
    repo = time_of_second_dawn(town)
    stage_inn_actor(town, PLAYER, "north_shed")
    cash = cash_total(town)
    intent = BehaviorIntent.from_json({"behavior_ref": "cosign_cart_repair"}, actor_id=PLAYER)
    assert town.platform.submit_behavior(intent)["status"] == "rejected"
    stage_inn_actor(town, PLAYER, "gate_square", rested=True)
    do(town, "start_freight")
    assert repo.entities.relationship_strength("freight_broker", PLAYER, "trust") >= 0.33
    stage_inn_actor(town, PLAYER, "north_shed", rested=True)
    before = repo.metadata.world_properties()["freight_cash"]
    wallet = repo.entities.get_agent(PLAYER)["inventory"]["coin"]
    funded = do(town, "cosign_cart_repair")
    assert funded["freight_cash"] == before - 35 and funded["thermal_cart_escrow"] == 70
    assert repo.entities.get_agent(PLAYER)["inventory"]["coin"] == wallet - 35
    assert repo.entities.relationship_strength(MASTER, "freight_broker", "rivalry") > 0
    do(town, "repair_shed_cart", MASTER)
    assert repo.entities.relationship_strength(MASTER, "freight_broker", "rivalry") == pytest.approx(0)
    assert repo.entities.relationship_strength(MASTER, "freight_broker", "trust") > 0
    assert town.platform.submit_behavior(intent)["status"] == "rejected"
    assert cash_total(town) == cash


def test_daily_lesson_reaches_next_decision_and_identical_evidence_costs_no_call(town):
    from sim2.agents.engine import AgentEngine
    from test_agent_runtime_boundaries import Provider

    p = town.platform
    repo = p.store.repositories
    with p.store.transaction():
        source = repo.events.append_event("behavior.failed", MASTER, 0, {"result": "The clamp slipped on the bench."})
    lesson = "夹具松开后要先复查，不再贸然开工。"
    model = Provider({"intent_type": "record_experience", "event_ref": f"event:{source}", "claim_status": "inferred",
                      "summary": lesson, "confidence": 0.9})
    engine = AgentEngine(p, model)
    turn = engine.run(role="agent_reflection", actor_id=MASTER, task_type="daily_reflection")
    assert turn.result["status"] == "accepted", turn.result
    assert "their own settled outcome" in turn.initial_context["task_objective"]["objective"]
    assert "propose_behavior" not in {tool["name"] for tool in turn.initial_context["tools"]}
    assert engine.run(role="agent_reflection", actor_id=MASTER, task_type="daily_reflection").iterations == 0
    assert len(model.calls) == 1
    with p.store.transaction():
        repo.events.append_event("behavior.completed", MASTER, 1, {"behavior_id": "inspect", "result": "Checked the clamp."})
    retry = Provider({"intent_type": "wait", "reason": "The existing lesson still holds."})
    assert AgentEngine(p, retry).run(role="agent_reflection", actor_id=MASTER, task_type="daily_reflection").iterations == 1
    with p.store.transaction():
        repo.events.append_event("behavior.completed", MASTER, 2, {"behavior_id": "inspect", "result": "Checked the clamp."})
    assert AgentEngine(p, retry).run(role="agent_reflection", actor_id=MASTER, task_type="daily_reflection").iterations == 0
    assert len(retry.calls) == 1

    class Resident:
        def complete_json(self, *, system, context, **kwargs):
            assert lesson in context
            return {"intent_type": "wait", "reason": lesson}

    decision = AgentEngine(p, Resident()).run(role="agent_decision", actor_id=MASTER)
    assert decision.result["status"] == "wait"


def test_resident_attributes_match_material_state_and_directed_relationships(town):
    p = town.platform
    repo = p.store.repositories
    people = [person for person in repo.entities.list_agents() if person["id"] != PLAYER]
    assert all(repo.entities.get_related_relationships(person["id"]) for person in people)
    assert len({tuple(sorted(person["traits"].items())) for person in people}) > 5
    with p.store.transaction():
        master = repo.entities.get_agent(MASTER)
        master["initial_state"].update(stamina=31, integrity=73)
        master["inventory"]["coin"] = 35
        repo.entities.update_agent(MASTER, master)
    view = p.decision_view(MASTER)
    observer = next(row for row in p.observer_view()["agents"] if row["id"] == MASTER)
    for rows in (observer["attributes"], view["self"]["attributes"]):
        attrs = {row["id"]: row["value"] for row in rows}
        assert attrs["rest"] == attrs["stamina"] == 31
        assert attrs["health"] == attrs["integrity"] == 73
        assert attrs["livelihood"] == 7 and "safety" not in attrs
        assert isinstance(attrs["profession"], str) and isinstance(attrs["home_location"], str)
    prompt = render_context(view, "选择工作")
    rivalry = next(line for line in prompt.splitlines() if "rivalry" in line)
    assert "strength=" in rivalry and "车轴修理费" in rivalry and "trust=" not in rivalry


def test_director_separates_no_candidate_wait_invalid_and_provider_failure(town):
    use_legacy_director(town)
    from test_agent_runtime_boundaries import Provider

    p = town.platform
    repo = p.store.repositories
    model = Provider(
        {"target_cell": "unknown", "reason": "Try an undisclosed target."},
        RuntimeError("offline"),
        {"target_cell": "wait", "reason": "Wait for the repair to settle."},
    )
    with p.store.transaction():
        repo.events.append_event("town.cart_repair_funded", PLAYER, 479, {"target_id": MASTER, "visibility": "private"})
    run_agenda_turn(p, model, 480)
    assert repo.metadata.get("director_review")["status"] == "no_candidates"
    assert not model.calls
    with p.store.transaction():
        repo.events.append_event("town.cart_repair_funded", PLAYER, 481, {"target_id": MASTER})
    run_agenda_turn(p, model, 960)
    assert repo.metadata.get("director_review")["status"] == "invalid_response"
    with pytest.raises(RuntimeError, match="offline"):
        run_agenda_turn(p, model, 960)
    assert repo.metadata.get("director_review")["status"] == "provider_error"
    assert run_agenda_turn(p, model, 960)["status"] == "wait"
    assert len(model.calls) == 3


@pytest.mark.parametrize(("strength", "bad", "delta"), [
    (0.6, {"type": "public_event", "event": "checked_quote"}, 0.2),
    (1.0, {"type": "relationship_delta", "target_id": "river_kitchen", "relation": "supply_broker", "delta": 0.2}, -0.2),
    (0.6, {"type": "relationship_delta", "target_id": "south_inn", "relation": "supply_broker", "delta": 0.2}, 0.2),
])
def test_social_followup_binds_the_registered_participants_and_produces_a_receipt(town, strength, bad, delta):
    from sim2.agents.engine import AgentEngine

    platform = town.platform
    source, target = "bay_broker_wenlu", "river_kitchen"
    registered = platform.submit_world_change("god", {
        "change_type": "relationship", "summary": "闻鹭试着替炊坊牵线。",
        "relationship": {"from": source, "to": target, "type": "supply_broker", "relation_strength": strength},
        "evaluation_window_minutes": 60,
    })
    assert registered["status"] == "accepted"
    event, = platform.store.repositories.events.recent_events_by_types(["world.change.relationship"], limit=1)
    name = "核验炊坊委托"
    effects = iter([
        bad,
        {"type": "relationship_delta", "target_id": target, "relation": "supply_broker", "delta": delta},
    ])

    class Provider:
        def complete_json(self, *, system, context):
            assert "registered relationship: from=闻鹭; to=河滩炊坊; type=supply_broker" in context
            return {"tool": "propose_definition", "name": name, "definition_type": "action",
                    "definition": {"duration": {"minutes": 1}, "effects": [next(effects)],
                                   "failure": {"result": "unverified"},
                                   "success": {"condition": "actor.alive", "result": "verified"}},
                    "followup_behavior": {"name": "闻鹭核验炊坊委托", "assign_to": ["闻鹭"],
                                          "definition": {"nodes": [{"type": "action", "action_id": name}]}}}

    turn = AgentEngine(platform, Provider(), max_iterations=2).run(
        role="god", actor_id="god", task_type="gate_town_social_use", source_event_id=event["event_id"])
    assert turn.result["status"] == "accepted", turn.result
    assert any(s.get("result", {}).get("failed_check") == "evolution_contract" for s in turn.transcript)
    start(town, turn.result["bound_behavior_id"], source)
    finish(town, source)
    receipt, = platform.store.repositories.events.recent_events_by_types(["relationship.changed"], actor_id=source, limit=1)
    assert receipt["target_id"] == target and receipt["relation"] == "supply_broker"
    assert receipt["actual_delta"] == pytest.approx(delta)
