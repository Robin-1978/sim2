from contextlib import closing
from pathlib import Path
from threading import Event, Thread

import pytest

from sim2.api.http import ControlHTTPServer
from sim2.api.service import ControlService
from sim2.bootstrap.service import create_instance
from sim2.platform.frontier.economy import FrontierConflict
from sim2.platform.frontier.game import Frontier
from sim2.simulation.runner import SimulationRunner
from worlds import world_path


@pytest.fixture
def village(tmp_path):
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    with closing(ControlService(db)) as service:
        assert service.enter_player("hero", "hunter", "猎人")["status"] == "accepted"
        yield service


def cmd(service, action, target="", quantity=1):
    game = Frontier(service.platform, "hero")
    return game.command(action, target, game.revision, quantity)


def first_hunt(service):
    cmd(service, "travel", "reed")
    cmd(service, "hunt")
    for move in ["probe", "echo", "probe"]:
        view = cmd(service, "move", move)
    assert view["actor"]["fight"] is None
    assert view["actor"]["xp"] == 8
    assert view["actor"]["stock"]["meat"] == 2
    return cmd(service, "return")


def test_hunt_sell_real_money_and_reopen(village):
    first_hunt(village)
    before = village.frontier_view("hero")
    after = cmd(village, "sell", "cook/meat", 2)
    assert after["actor"]["cash"] == 14
    assert after["shops"]["cook"]["cash"] == before["shops"]["cook"]["cash"] - 6
    with pytest.raises(FrontierConflict, match="世界已经变化"):
        Frontier(village.platform, "hero").command("sell", "cook/meat", before["revision"], 2)
    with closing(ControlService(Path(village.platform.store.db_path))) as restored:
        assert restored.frontier_view("hero") == after
    cmd(village, "sell", "smith/hide")
    assert cmd(village, "buy", "cook/ration")["actor"]["cash"] == 14


def test_frontier_move_preview_matches_saved_combat_and_does_not_spend_focus(village):
    cmd(village, "travel", "mist")
    first = cmd(village, "hunt")["actor"]["fight"]
    assert first["stance"] == "exposed" and first["move_outcomes"]["echo"]["damage"] == 3
    veil = cmd(village, "move", "probe")["actor"]["fight"]
    assert veil["stance"] == "veil"
    assert veil["move_outcomes"]["echo"] == {"damage": 1, "injury": 1, "focus": -2, "result": ""}
    assert village.frontier_view("hero")["actor"]["fight"] == veil
    settled = cmd(village, "move", "echo")["actor"]["fight"]
    assert (settled["hp"], settled["health"], settled["focus"]) == (veil["hp"] - 1, veil["health"] - 1, veil["focus"] - 2)


def test_opening_sale_tracks_partial_delivery_and_retains_real_receipt(village):
    first_hunt(village)
    partial = cmd(village, "sell", "cook/meat")
    assert partial["opening_order"]["count"] == 1
    assert partial["opening_followup"] is None
    closed = cmd(village, "sell", "cook/meat")
    assert closed["opening_order"] is None
    assert closed["opening_followup"] == {
        "craft": "reed_blade", "buy": "bell", "destination": "mist", "source": "reed",
        "receipt": {"goods": {"meat": 2}, "amount": 6, "buyer": "阿禾"},
    }
    game = Frontier(village.platform, "hero")
    del game.actor["opening_receipt"]  # Existing saves have the delivered count only.
    assert game.view()["opening_followup"]["receipt"] is None
    game.actor["journal"]["mist/victory"] = 1
    assert game.view()["opening_followup"] is None


def test_generated_and_authored_inventory_reuses_resolved_art_families(village):
    for _ in range(3):
        view = cmd(village, "watch", quantity=6)
    art = view["presentation"]["art"]
    supplies = view["supplies"]
    first = view["issues"][0]
    herb = view["regions"][first["region"]]["aroma"]
    assert supplies[herb]["art_category"] == "harvest"
    assert supplies[first["dish"]]["art_category"] == "meal"
    assert supplies["sample-3"]["art_category"] == "trophy"
    assert supplies["tent"]["art_category"] == "camp"
    assert art["gear:staff"] != art["gear:blade"] and art["item:harvest"] != art["item:meal"]
    assert art["item:trophy"].startswith("/world-art/")


def test_unattended_world_repeatedly_adds_live_regions_and_recipes(village):
    runner = SimulationRunner(village.platform, {})
    runner.run(360, require_running=False)
    game = Frontier(village.platform, "hero")
    assert game.data["turn"] == 18
    assert set(game.data["regions"]) >= {"wild-1", "wild-2", "wild-3"}
    gear = game.data["gear"]
    assert gear["gear-1"]["trait"] == "breaker"
    assert gear["gear-2"]["trait"] == "tracker"
    assert all(game.data["recipes"][key]["inputs"] for key in gear if key.startswith("gear-"))
    assert {r["role"] for r in game.data["history"]} >= {"agent_decision", "director", "god", "story"}
    assert game.data["towns"]["riverbank"]["canal"]
    assert game.data["actors"]["field_hunter"]["xp"] > 0
    assert sum(len(row["pattern"]) for row in game.data["regions"].values()) > 15
    assert "sample-3" in game.data["regions"]["wild-3"]["drops"]
    assert "sample-3" in game.data["recipes"]["gear-3"]["inputs"]
    assert "sample-3" in game.view()["supplies"]
    assert game.data["gear"]["gear-1"]["made"] >= 1
    assert all(len(row["source_event_ids"]) == 3 for row in game.data["history"] if row["kind"] == "chronicle")


def test_world_discovery_chart_is_a_real_commission_and_changes_the_route(village):
    cmd(village, "watch", quantity=5)
    before = village.frontier_view("hero")
    initial_cash = frontier_cash(Frontier(village.platform, "hero").data)
    review = cmd(village, "wait")
    chart = next(row for row in review["commissions"] if row.get("chart"))
    site = chart["target"]
    assert site == review["frontier_review"]["latest"]["region"] == "wild-1"
    assert review["towns"]["riverbank"]["cash"] <= before["towns"]["riverbank"]["cash"] - chart["reward"]
    assert frontier_cash(Frontier(village.platform, "hero").data) == initial_cash
    assert review["regions"][site]["travel_turns"] == 3
    cmd(village, "commission_accept", chart["id"])
    with pytest.raises(FrontierConflict, match="实际回执"):
        cmd(village, "commission_claim", chart["id"])
    cmd(village, "travel", site)
    cmd(village, "field_survey")
    cmd(village, "return")
    result = cmd(village, "commission_claim", chart["id"])
    assert result["actor"]["cash"] == before["actor"]["cash"] + chart["reward"]
    assert frontier_cash(Frontier(village.platform, "hero").data) == initial_cash
    assert result["regions"][site]["travel_turns"] == 2
    assert result["regions"][site]["charted"]["author"] == "hero"
    story = next(event for event in result["history"] if event["kind"] == "chart_chronicle")
    assert {event["kind"] for event in result["history"] if event["id"] in story["source_event_ids"]} == {
        "region", "commission_complete", "charted_route",
    }
    with pytest.raises(FrontierConflict, match="没有由你承接"):
        cmd(village, "commission_claim", chart["id"])
    with closing(ControlService(Path(village.platform.store.db_path))) as restored:
        assert restored.frontier_view("hero")["regions"][site]["travel_turns"] == 2


def test_abandoning_a_chart_refunds_the_town_and_leaves_the_route_unchanged(village):
    opened = cmd(village, "watch", quantity=6)
    chart = next(row for row in opened["commissions"] if row.get("chart"))
    cmd(village, "commission_accept", chart["id"])
    left = cmd(village, "commission_release", chart["id"])
    assert left["towns"][chart["town"]]["cash"] == opened["towns"][chart["town"]]["cash"] + chart["reward"]
    assert left["regions"][chart["target"]]["travel_turns"] == 3
    assert not any(row["kind"] == "chart_chronicle" for row in left["history"])


def test_resident_can_chart_the_route_while_the_player_does_nothing(village):
    runner = SimulationRunner(village.platform, {})
    runner.run(160, require_running=False)
    view = village.frontier_view("hero")
    assert view["actor"]["cash"] == 8
    region = view["regions"]["wild-1"]
    assert region["charted"]["author"] == "field_hunter"
    assert region["travel_turns"] == 2
    assert any(event["kind"] == "chart_chronicle" for event in view["history"])


def first_expedition(service):
    review = cmd(service, "watch", quantity=6)
    chart = next(row for row in review["commissions"] if row.get("chart"))
    cmd(service, "commission_accept", chart["id"])
    cmd(service, "travel", chart["target"])
    cmd(service, "field_survey")
    cmd(service, "return")
    cmd(service, "commission_claim", chart["id"])
    opened = cmd(service, "wait")
    return next(row for row in opened["commissions"] if row["kind"] == "expedition")


def test_expedition_supply_moves_two_rations_and_one_payout(village):
    row = first_expedition(village)
    key = row["target"]
    start_cash = frontier_cash(Frontier(village.platform, "hero").data)
    with pytest.raises(FrontierConflict, match="边境远行面板"):
        cmd(village, "commission_accept", row["id"])
    cmd(village, "expedition_accept", row["id"] + "/supply")
    with pytest.raises(FrontierConflict, match="已有承接者"):
        cmd(village, "expedition_accept", row["id"] + "/sample")
    with pytest.raises(FrontierConflict, match="约定地点"):
        cmd(village, "expedition_deliver", row["id"])
    cmd(village, "buy", "cook/ration", 2)
    before = cmd(village, "expedition_buy", row["id"])
    dispatched = cmd(village, "travel", key)
    assert dispatched["actor"]["stock"]["ration"] == 2
    result = cmd(village, "expedition_deliver", row["id"])
    assert result["actor"]["stock"].get("ration", 0) == 0
    assert result["regions"][key]["depot"]["stock"]["ration"] == 2
    assert result["actor"]["cash"] == before["actor"]["cash"] + 7
    assert frontier_cash(Frontier(village.platform, "hero").data) == start_cash
    result = cmd(village, "expedition_resupply")
    assert result["regions"][key]["depot"]["stock"]["ration"] == result["actor"]["stock"]["ration"] == 1
    with pytest.raises(FrontierConflict, match="已取过"):
        cmd(village, "expedition_resupply")
    cmd(village, "return")
    town = cmd(village, "talk", "scout")
    assert town["actor"]["conversation"]["target"] == key and "还有 1 份" in town["actor"]["conversation"]["text"]
    with closing(ControlService(Path(village.platform.store.db_path))) as restored:
        assert restored.frontier_view("hero")["regions"][key]["depot"]["stock"]["ration"] == 1


def test_depleted_depot_changes_next_director_agenda_without_reopening_first_expedition(village):
    row = first_expedition(village)
    site = row["target"]
    cmd(village, "expedition_accept", row["id"] + "/supply")
    cmd(village, "buy", "cook/ration", 2)
    cmd(village, "expedition_buy", row["id"])
    cmd(village, "travel", site)
    cmd(village, "expedition_deliver", row["id"])
    cmd(village, "expedition_resupply")
    cmd(village, "return")
    cmd(village, "travel", site)
    cmd(village, "expedition_resupply")
    cmd(village, "return")
    reviewed = cmd(village, "wait")
    refill = next(job for job in reviewed["commissions"] if job.get("focus") == "restock")
    assert refill["id"] != row["id"] and refill["target"] == site and refill["previous_commission"] == row["id"]
    assert refill["allowed"] == ["supply"] and reviewed["regions"][site]["depot"]["draws"] == 2
    assert reviewed["towns"]["riverbank"]["frontier_plan"]["commission"] == refill["id"]
    with pytest.raises(FrontierConflict, match="本轮开放"):
        cmd(village, "expedition_accept", refill["id"] + "/sample")
    cmd(village, "expedition_accept", refill["id"] + "/supply")
    needed = refill["ration_count"] + reviewed["regions"][site]["cost"] - reviewed["actor"]["stock"].get("ration", 0)
    buy = min(needed, reviewed["shops"]["cook"]["offers"].get("ration", [0])[0])
    if buy:
        cmd(village, "buy", "cook/ration", buy)
    if needed > buy:
        cmd(village, "expedition_buy", refill["id"], needed - buy)
    cmd(village, "travel", site)
    filled = cmd(village, "expedition_deliver", refill["id"])
    assert filled["regions"][site]["depot"] == {"stock": {"ration": 2}, "draws": 2, "funded_draws": 2}


def test_expedition_sample_changes_workshop_inventory_and_waives_labor_once(village):
    row = first_expedition(village)
    key, item, material = row["target"], row["gear"], row["specimen"]
    cmd(village, "expedition_accept", row["id"] + "/sample")
    with pytest.raises(FrontierConflict, match="承接后在指定地点猎得"):
        cmd(village, "expedition_deliver", row["id"])
    cmd(village, "buy", "cook/ration")
    cmd(village, "travel", key)
    cmd(village, "hunt")
    for move in ("echo", "probe", "rest", "echo", "probe", "rest", "echo"):
        view = cmd(village, "move", move)
        if not view["actor"]["fight"]:
            break
    assert material == "shell" and view["actor"]["stock"][material] == 3
    cmd(village, "return")
    smith = Frontier(village.platform, "hero").data["shops"]["smith"]
    before_count = smith["stock"].get(material, 0)
    result = cmd(village, "expedition_deliver", row["id"])
    assert result["actor"]["workshop_credit"] == {item: 2}
    assert result["actor"]["stock"][material] == 2
    assert Frontier(village.platform, "hero").data["shops"]["smith"]["stock"][material] == before_count + 1
    story = next(event for event in result["history"] if event["kind"] == "expedition_chronicle")
    assert {event["kind"] for event in result["history"] if event["id"] in story["source_event_ids"]} == {
        "expedition_agenda", "expedition_accept", "expedition_result",
    }
    rapport = cmd(village, "talk", "smith")["actor"]["conversation"]
    assert rapport["target"] == item and "减 2 金" in rapport["text"]
    before_craft = cmd(village, "buy", "smith/plank")
    crafted = cmd(village, "craft", item)
    assert crafted["actor"]["cash"] == before_craft["actor"]["cash"]
    assert crafted["actor"]["stock"][item] == 1 and not crafted["actor"]["workshop_credit"]
    cmd(village, "equip", item)
    cmd(village, "buy", "cook/ration")
    cmd(village, "wait")
    review = cmd(village, "wait")
    trial = next(job for job in review["commissions"] if job.get("focus") == "trial")
    assert trial["previous_commission"] == row["id"] and trial["gear"] == item
    cmd(village, "expedition_accept", trial["id"] + "/trial")
    with pytest.raises(FrontierConflict, match="胜利回执"):
        cmd(village, "expedition_deliver", trial["id"])
    cmd(village, "travel", key)
    cmd(village, "hunt")
    cmd(village, "move", "rest")
    enclosing = cmd(village, "move", "rest")
    assert enclosing["actor"]["fight"]["stance"] == "shell" and enclosing["actor"]["fight"]["weapon_trait"] == "breaker"
    strike = cmd(village, "move", "echo")
    assert strike["actor"]["fight"]["hp"] == enclosing["actor"]["fight"]["hp"] - 3
    for move in ("probe", "echo", "rest", "probe", "echo"):
        strike = cmd(village, "move", move)
        if not strike["actor"]["fight"]:
            break
    pending = next(job for job in strike["commissions"] if job["id"] == trial["id"])
    assert pending["progress"] == 1 and pending["proof"]["stance"] == "shell"
    cmd(village, "return")
    verified = cmd(village, "expedition_deliver", trial["id"])
    assert verified["gear"][item]["tested"]["damage"] == 3
    story = [event for event in verified["history"] if event["kind"] == "expedition_chronicle"][-1]
    sources = [event for event in verified["history"] if event["id"] in story["source_event_ids"]]
    assert any(event.get("commission") == row["id"] and event["kind"] == "expedition_result" for event in sources)
    assert any(event["kind"] == "expedition_proof" for event in sources)


def test_resident_delivers_without_player_and_keeps_shared_budget_single(village):
    runner = SimulationRunner(village.platform, {})
    runner.run(200, require_running=False)
    transit = village.frontier_view("hero")
    route = next(row for row in transit["commissions"] if row["kind"] == "expedition")
    assert route["departed"] == 10 and route["eta"] == 12 and route["assignee"] == "field_hunter"
    assert "depot" not in transit["regions"][route["target"]]
    runner.run(40, require_running=False)
    view = village.frontier_view("hero")
    assert view["actor"]["cash"] == 8
    site = view["regions"]["wild-1"]
    assert site["expedition_result"]["actor"] == "field_hunter"
    assert site["expedition_result"]["option"] == "supply"
    assert site["depot"]["stock"]["ration"] == 2
    assert sum(row["kind"] == "expedition" and row["town"] == "riverbank" for row in view["commissions"]) == 1


def test_expedition_expires_without_inventory_or_credit_and_refunds_budget(village):
    row = first_expedition(village)
    cash = frontier_cash(Frontier(village.platform, "hero").data)
    cmd(village, "expedition_accept", row["id"] + "/sample")
    cmd(village, "watch", quantity=6)
    result = cmd(village, "watch", quantity=6)
    expired = next(brief for brief in result["commissions"] if brief["id"] == row["id"])
    assert expired["status"] == "expired" and result["actor"]["cash"] == 11
    assert "expedition_result" not in result["regions"][row["target"]]
    assert "workshop_credit" not in result["actor"]
    assert frontier_cash(Frontier(village.platform, "hero").data) == cash


def test_agent_expedition_topics_and_choices_receive_real_project_facts(village):
    import json

    seen = {}

    class Review:
        def complete_json(self, *, system, context):
            call = json.loads(context)
            facts = call["facts"]
            task = call["task"]
            seen[task] = facts
            if task == "first_expedition_result":
                return {"choice": "traveler"}
            if task == "hunting" and facts["expeditions"]:
                return {"choice": next(iter(facts["expeditions"]))}
            if task in {"publish_commission", "repair_commission"}:
                return {"opportunity": "wait"}
            return {"choice": facts["options"][0]}

    cmd(village, "watch", quantity=5)
    guide = Review()
    for _ in range(9):
        providers = {"director": guide, "story": guide}
        if "first_expedition" in seen:
            providers["agent_decision"] = guide
        game = Frontier(village.platform, "hero", providers)
        outcome = game.command("wait", "", game.revision)
        if "first_expedition_result" in seen:
            break
    opening = seen["first_expedition"]
    assert opening["public_budget"] == 7 and opening["specimen"] == "壳片" and opening["charted_by"] == "field_hunter"
    opportunity = next(iter(seen["hunting"]["expeditions"].values()))
    assert opportunity["pattern"] == ["lantern", "lantern", "shell"] and opportunity["provisions"] == 1
    assert seen["first_expedition_result"]["carrier"] == "何苇"
    assert seen["first_expedition_result"]["sample_or_supply"] == {"ration": 2}
    assert any(event["kind"] == "expedition_chronicle" and "何苇走完" in event["text"] for event in outcome["history"])


def test_frontier_resident_reflects_on_owned_receipt_and_next_decision_gets_it(village):
    import json

    calls = []

    class RoleProbe:
        def complete_json(self, *, system, context):
            call = json.loads(context)
            calls.append((system, call))
            facts = call["facts"]
            if call["role"] == "agent_reflection":
                return {"choice": "remember", "event_id": facts["outcome"]["id"], "lesson": "下次用这次实收实付来核对投入。"}
            if call["task"] in {"publish_commission", "repair_commission"}:
                return {"opportunity": "wait"}
            return {"choice": facts["options"][0]}

    cmd(village, "watch", quantity=5)
    agent = RoleProbe()
    game = Frontier(village.platform, "hero", {"agent_reflection": agent, "agent_decision": agent})
    game.command("wait", "", game.revision)
    system, review = next((system, call) for system, call in calls if call["role"] == "agent_reflection")
    assert "自己的已结算行动" in system
    assert "自己" in review["role_objective"] and "入库与实际出售是两回事" in review["completion_evidence"]
    identity = review["resident_profile"]
    assert identity["id"] in game.people and identity["occupation"] and review["goal"]
    receipt = review["facts"]["outcome"]["id"]
    if review["facts"]["outcome"]["kind"] == "production":
        outcome = review["facts"]["outcome"]
        assert outcome["inputs_used"] and outcome["wage_paid"] == -outcome["cash_delta"]
        assert outcome["inventory_after"]
    assert any(row["id"] == receipt and row["actor"] == identity["id"] for row in game.data["history"])
    talk = Frontier(village.platform, "hero", {"agent_decision": agent})
    talk.command("talk", identity["id"], talk.revision)
    decisions = [call for system, call in calls if call["role"] == "agent_decision" and call["resident_profile"] == identity]
    assert decisions and decisions[0]["learned_outcomes"][0]["source"] == receipt
    assert Frontier(village.platform, "hero").data["resident_reflections"][identity["id"]]["through"] == receipt


def test_frontier_director_can_deliberately_wait_even_with_more_than_one_survey(village):
    import json

    reviews = []

    class Observe:
        def complete_json(self, *, system, context):
            call = json.loads(context)
            facts = call["facts"]
            if call["task"] == "regional_agenda":
                reviews.append(facts["surveys"])
                assert "先核对上轮项目" in system and call["resident_profile"] is None and not call["goal"]
                assert call["actor"] == "director" and call["source_participant"]["id"] == "steward"
                assert "observe" in facts["options"]
                return {"choice": "observe"}
            return {"choice": facts["options"][0]}

    runner = SimulationRunner(village.platform, {"director": Observe()})
    runner.run(260, require_running=False)
    assert len(reviews) >= 2 and max(reviews) >= 2
    assert not village.frontier_view("hero")["issues"]


def test_new_hunts_avoid_duplicate_names_and_require_different_combat_counters(village):
    import json

    from sim2.platform.frontier import combat
    from sim2.platform.frontier.habitats import label_key
    from sim2.platform.frontier.world import develop

    class Director:
        def complete_json(self, *, system, context):
            return {"choice": "reed"}

    class God:
        def complete_json(self, *, system, context):
            request = json.loads(context)
            facts = request["facts"]
            if request["task"] == "form_new_region":
                challenge = next(key for key in ("mist", "charge", "shell") if key in facts["challenges"])
                return {"name": "芦 荡·99", "pattern": facts["base_pattern"], "challenge": challenge, "extra_hp": 0}
            if request["task"] == "design_equipment":
                shop = facts["workshop"]
                return {"choice": facts["options"][0], "missing_inputs": {
                    item: row["required"] - row["on_hand"] for item, row in shop["inputs"].items()
                    if row["on_hand"] < row["required"]}, "wage_shortfall": max(0, shop["wage"] - shop["cash"])}
            return {"choice": facts["options"][0]}

    game = Frontier(village.platform, "hero", {"director": Director(), "god": God()})
    for biome in ("salt", "high"):
        game.data["regions"][f"existing-{biome}"] = game.region({"biome": biome, "town": "riverbank", "cost": 2})
    game.data.update(growth=2, prospects=3)
    for turn in (18, 24, 30):
        game.data["turn"] = turn
        develop(game)
    region_names = [label_key(site["name"]) for site in game.data["regions"].values()]
    assert len(set(region_names)) == len(region_names)
    mist, charge, shell = (game.hunting_ground(f"wild-{number}") for number in (3, 4, 5))
    assert [site["challenge"]["id"] for site in (mist, charge, shell)] == ["mist", "charge", "shell"]
    assert game.hunting_ground("reed")["pattern"] == ["curl", "strike", "rest"]

    for site, weapon, phase in ((mist, "bell", "veil"), (shell, "shale_maul", "shell")):
        for item, expected_damage in (("staff", 1), (weapon, 3)):
            fight = combat.begin("new-hunt", site, game.actor)
            fight["beat"] = site["pattern"].index(phase)
            combat.step(site, game.data["gear"][item], 8, fight, "echo")
            assert site["hp"] - fight["hp"] == expected_damage
    fight = combat.begin("new-hunt", charge, game.actor)
    fight["beat"] = charge["pattern"].index("rush")
    assert "sidestep" in combat.moves(charge, fight)
    combat.step(charge, game.data["gear"]["staff"], 8, fight, "sidestep")
    assert fight["health"] == 6 and combat.phase(charge, fight) == "exposed"


@pytest.mark.parametrize("invalid_field", ["trait", "materials", "wage"])
def test_frontier_god_cannot_register_a_false_equipment_assessment(village, invalid_field):
    import json

    seen = []

    class God:
        def complete_json(self, *, system, context):
            call = json.loads(context)
            facts = call["facts"]
            if call["task"] == "form_new_region":
                return {"name": "回盐石台", "pattern": facts["base_pattern"], "extra_hp": 0}
            assert call["task"] == "design_equipment"
            assert "可操作、可验证" in system and facts["pattern"] == ["lantern", "lantern", "shell"]
            assert facts["offered_traits"]["breaker"]["counters_here"] == ["shell"]
            assert facts["offered_traits"]["steady"]["effect"]
            seen.extend(facts["options"])
            shop = facts["workshop"]
            missing = {item: row["required"] - row["on_hand"] for item, row in shop["inputs"].items() if row["on_hand"] < row["required"]}
            assert missing
            wage = max(0, shop["wage"] - shop["cash"])
            return {"choice": "reveal" if invalid_field == "trait" else "steady",
                    "missing_inputs": {} if invalid_field == "materials" else missing,
                    "wage_shortfall": wage + 1 if invalid_field == "wage" else wage}

    cmd(village, "watch", quantity=5)
    game = Frontier(village.platform, "hero", {"god": God()})
    view = game.command("wait", "", game.revision)
    assert seen == ["breaker", "steady"]
    assert view["regions"]["wild-1"]["name"].startswith("回盐石台") and view["gear"]["gear-1"]["trait"] == "breaker"
    assert any(row[2] == "design_equipment" and row[-2] == "invalid" for row in game.audit)


def test_frontier_loads_the_character_config_into_the_shared_decision_prompt(village):
    import json

    from sim2.platform.frontier.decisions import request_decision

    calls = []

    class Model:
        def complete_json(self, *, system, context):
            calls.append((system, json.loads(context)))
            return {"choice": "wait"}

    game = Frontier(village.platform, "hero", {"agent_decision": Model()})
    for actor in ("field_hunter", "cook"):
        request_decision(game, "agent_decision", actor, "test_choice", {"options": ["wait"]}, lambda answer: answer)
    (system, hunter), (same_system, cook) = calls
    assert system == same_system
    assert hunter["goal"] == game.people["field_hunter"]["ultimate_goal"]
    assert cook["goal"] == game.people["cook"]["ultimate_goal"]
    assert hunter["identity"]["traits"] == {"risk_tolerance": 0.45}
    assert cook["identity"]["traits"] == {"cooperative": 0.8, "risk_tolerance": 0.3}


def test_unattended_frontier_uses_a_real_workshop_demo_and_finishes_later_agendas(village):
    before = frontier_cash(Frontier(village.platform).data)
    runner = SimulationRunner(village.platform, {})
    runner.run(720, require_running=False)
    game = Frontier(village.platform)
    regions = game.data["regions"]
    smith = game.data["shops"]["smith"]
    example = game.data["gear"]["gear-1"]
    assert example["tested"]["actor"] == "field_hunter" and example["tested"]["stance"] == "shell"
    assert smith["trial_stock"]["gear-1"] == example["durability"] - 1
    assert game.data["actors"]["field_hunter"]["gear"] != "gear-1"
    assert sum(bool(row.get("tested")) for row in game.data["gear"].values()) >= 2
    assert any(site.get("expedition_result", {}).get("option") == "trial" for site in regions.values())
    assert frontier_cash(game.data) == before


def test_generated_region_is_playable_and_material_becomes_equipment(village):
    first_hunt(village)
    cmd(village, "sell", "cook/meat", 2)
    cmd(village, "sell", "smith/hide")
    for _ in range(5):
        view = cmd(village, "wait")
    assert view["regions"]["wild-1"]["beast"] == "背灯蜗"
    # Foot travel between towns does not consume expedition provisions.
    cmd(village, "town", "hearth")
    cmd(village, "buy", "hearth/ration", 4)
    cmd(village, "town", "riverbank")
    cmd(village, "travel", "wild-1")
    cmd(village, "hunt")
    for move in ["echo", "probe", "rest", "echo", "probe", "rest", "echo"]:
        view = cmd(village, "move", move)
        if view["actor"]["fight"] is None:
            break
    assert view["actor"]["stock"]["shell"] == 3
    assert view["actor"]["stock"]["honey"] >= 1
    cmd(village, "return")
    cmd(village, "buy", "smith/plank")
    view = cmd(village, "craft", "gear-1")
    assert view["actor"]["stock"]["gear-1"] == 1
    view = cmd(village, "equip", "gear-1")
    assert view["actor"]["gear"] == "gear-1"
    assert view["gear"]["gear-1"]["trait"] == "breaker"


def test_escrow_returns_cash_on_timeout_and_checks_capacity(village):
    view = cmd(village, "post", "stone", 2)
    assert view["actor"]["cash"] == 4
    assert view["orders"][0]["held"] == 4
    for _ in range(6):
        view = cmd(village, "wait")
    assert view["actor"]["cash"] == 8
    assert view["orders"][0]["status"] == "expired"
    with pytest.raises(FrontierConflict, match="数量"):
        cmd(village, "post", "stone", -4)


def test_web_play_hunt_sell_and_reload(tmp_path):
    from shutil import which

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    server = ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.control.enter_player("hero", "hunter", "河湾猎人")["status"] == "accepted"
        with playwright.sync_playwright() as browser_api:
            executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
            if not Path(executable).exists():
                pytest.skip("Chromium is required for frontier UI coverage")
            with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                page.get_by_role("button", name="继续 河湾猎人").click()
                page.locator(".frontier-canvas canvas").wait_for()
                zone = page.locator("#frontier-game")
                zone.get_by_role("button", name="Agent 自动").click()
                zone.get_by_text("行囊 1/24", exact=True).wait_for()
                zone.locator('.frontier-map[data-mode="town"]').wait_for()
                page.wait_for_function("document.querySelector('.frontier-illustration')?.naturalWidth > 0")
                zone.get_by_role("button", name="出镇循迹", exact=False).wait_for()
                zone.get_by_role("button", name="阿禾的食铺").click()
                zone.get_by_role("heading", name="阿禾的柜台").wait_for()
                people = zone.get_by_role("complementary", name="镇上的人")
                assert people.get_by_role("button").count() == 5
                people.get_by_role("button", name="柳岑").click()
                zone.get_by_role("button", name="交谈", exact=True).click()
                zone.get_by_role("button", name="在地图查看路线").click()
                zone.locator('.frontier-map[data-mode="atlas"]').wait_for()
                zone.get_by_role("button", name="芦荡", exact=True).click()
                zone.get_by_text("精良 · 染纹 · 20%", exact=True).wait_for()
                zone.get_by_text("从河湾往返 · 1 班 · 免口粮", exact=True).wait_for()
                zone.get_by_role("button", name="循迹出发", exact=False).click()
                zone.locator('.frontier-map[data-mode="field"]').wait_for()
                zone.get_by_role("button", name="追踪猎物").click()
                zone.locator('.frontier-map[data-mode="battle"]').wait_for()
                page.wait_for_function("document.querySelector('.frontier-creature')?.naturalWidth > 0")
                zone.locator(".frontier-stage-actions").get_by_role("button", name="试探", exact=False).wait_for()
                route = "**/api/v1/player/*/frontier"
                page.route(route, lambda req: req.fulfill(
                    status=409, json={"message": "这一拍无法使用该动作。"}
                ) if req.request.method == "POST" else req.continue_(), times=1)
                zone.get_by_role("button", name="试探", exact=False).click()
                zone.locator(".frontier-body").get_by_role("alert").get_by_text("这一拍无法使用该动作。").wait_for()
                zone.get_by_role("button", name="试探", exact=False).click()
                zone.get_by_role("button", name="回响", exact=False).click()
                zone.get_by_role("button", name="试探", exact=False).click()
                zone.locator(".frontier-hunt-receipt").get_by_text("经验 +8", exact=False).wait_for()
                zone.get_by_role("button", name="带收获回镇").click()
                people.get_by_role("button", name="阿禾").click()
                zone.get_by_role("button", name="交谈", exact=True).click()
                zone.get_by_text("我还收 6 件鲜肉，每件 3 金。", exact=True).wait_for()
                zone.get_by_role("button", name="打开柜台").click()
                trade = zone.locator(".frontier-row").filter(has_text="收 鲜肉").first
                trade.get_by_role("spinbutton").fill("2")
                trade.get_by_role("button", name="出售").click()
                zone.get_by_text("金币 14", exact=True).wait_for()
                page.reload()
                zone.get_by_role("button", name="Agent 自动").click()
                zone.get_by_text("金币 14", exact=True).wait_for()
                zone.get_by_role("button", name="世界动向", exact=True).click()
                zone.get_by_text("下次 Director 研判 · 第 6 班", exact=True).wait_for()
                zone.get_by_role("button", name="探索", exact=True).click()
                zone.get_by_role("button", name="交给居民 · 6 班", exact=True).click()
                zone.get_by_role("button", name="世界动向", exact=True).click()
                zone.get_by_text("God 已开放", exact=False).wait_for()
                zone.get_by_role("button", name="世界发展", exact=True).click()
                zone.locator('.frontier-journal-entry[data-role="god"]').first.wait_for()
                zone.locator('.frontier-journal-entry[data-role="story"] summary').first.wait_for()
                zone.get_by_role("button", name="在地图查看新猎场").click()
                zone.get_by_text("背灯蜗 · 等级", exact=False).wait_for()
                zone.get_by_role("button", name="市集委托", exact=True).click()
                zone.get_by_role("button", name="勘察与猎场", exact=True).click()
                brief = zone.locator(".frontier-commission").filter(has=page.get_by_role("button", name="承接", exact=True)).first
                brief.get_by_role("button", name="承接", exact=True).click()
                claim = zone.locator(".frontier-commission").get_by_role("button", name="验收领款", exact=True)
                claim.wait_for()
                assert claim.is_disabled()
                zone.get_by_role("button", name="探索", exact=True).click()
                zone.get_by_role("button", name="芦荡", exact=True).click()
                zone.get_by_role("button", name="循迹出发", exact=False).click()
                zone.get_by_role("button", name="倒伏芦苇", exact=True).click()
                zone.get_by_role("heading", name="芦脊老兽", exact=False).wait_for()
                zone.get_by_role("button", name="侧闪冲撞", exact=False).click()
                zone.get_by_text("你侧闪避开了冲撞。猎物下一拍露出空当。", exact=True).first.wait_for()
                assert not errors
    finally:
        server.close()
        thread.join(timeout=5)


def test_web_hud_rest_is_available_from_any_town_tab(tmp_path):
    from shutil import which

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    server = ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.control.enter_player("hero", "hunter", "河湾猎人")["status"] == "accepted"
        game = Frontier(server.control.platform, "hero")
        game.actor.update(health=3, cash=0)
        start = game.command("travel", "reed", game.revision)["turn"]
        with playwright.sync_playwright() as browser_api:
            executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
            if not Path(executable).exists():
                pytest.skip("Chromium is required for frontier UI coverage")
            with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                page.get_by_role("button", name="继续 河湾猎人").click()
                zone = page.locator("#frontier-game")
                hud = zone.locator(".frontier-hud")
                hud.get_by_role("button", name="Agent 自动").click()
                hud.get_by_text("生命 3/6", exact=True).wait_for()
                hud.get_by_role("button", name="回镇休整", exact=True).click()
                zone.get_by_role("button", name="装备与行囊", exact=True).click()
                hud.get_by_role("button", name="休整回血 · 3 班回满", exact=True).click()
                hud.get_by_text("生命 6/6", exact=True).wait_for()
                hud.get_by_text("金币 0", exact=True).wait_for()
                hud.get_by_text(f"第 {start + 3} 班", exact=True).wait_for()
                assert not hud.get_by_role("button", name="休整回血", exact=False).count()
    finally:
        server.close()
        thread.join(timeout=5)


@pytest.mark.parametrize("recovery", ["retry", "reload"])
def test_web_recovers_a_lost_turn_response_without_repeating_it(tmp_path, recovery):
    from shutil import which

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    with closing(ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            assert server.control.enter_player("hero", "hunter", "续行猎人")["status"] == "accepted"
            with playwright.sync_playwright() as browser_api:
                executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
                if not Path(executable).exists():
                    pytest.skip("Chromium is required for frontier UI coverage")
                with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                    page = browser.new_page()
                    sent = []

                    def drop_first_reply(route):
                        if route.request.method != "POST":
                            route.continue_()
                            return
                        sent.append(route.request.headers["idempotency-key"])
                        if len(sent) == 1:
                            assert route.fetch().ok  # The server commits, but the browser loses its response.
                        else:
                            route.continue_()

                    page.route("**/api/v1/player/**/frontier*", drop_first_reply)
                    if recovery == "reload":
                        page.add_init_script("""const normalTimer = window.setTimeout;
                            window.setTimeout = (fn, delay, ...args) => normalTimer(fn, delay === 45000 ? 800 : delay, ...args);""")
                    page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                    page.get_by_role("button", name="继续 续行猎人", exact=True).click()
                    zone = page.locator("#frontier-game")
                    zone.get_by_role("button", name="Agent 自动", exact=True).click()
                    turn = zone.get_by_role("button", name="休整一班", exact=True)
                    turn.click()
                    if recovery == "retry":
                        zone.get_by_role("button", name="结束等待", exact=True).click()
                    zone.get_by_text("暂未确认结算。", exact=False).wait_for()
                    assert turn.is_disabled()
                    assert not zone.get_by_role("button", name="装备与行囊", exact=True).is_disabled()
                    label = "重试原操作" if recovery == "retry" else "读取存档继续"
                    zone.get_by_role("button", name=label, exact=True).click()
                    zone.get_by_text("第 1 班", exact=True).wait_for()
                    assert server.control.frontier_view("hero")["turn"] == 1
                    assert sent == ([sent[0], sent[0]] if recovery == "retry" else [sent[0]])
                    turn.click()
                    zone.get_by_text("第 2 班", exact=True).wait_for()
        finally:
            server.close()
            thread.join(timeout=5)


def test_web_remote_frontier_uses_same_receipt_while_provider_is_still_running(tmp_path):
    import json
    from shutil import which

    playwright = pytest.importorskip("playwright.sync_api")
    entered, release = Event(), Event()

    class SlowProvider:
        def complete_json(self, *, system, context):
            entered.set()
            assert release.wait(20)
            return {"choice": json.loads(context)["facts"]["options"][0]}

    db = create_instance(world_path("river_cities"), "river", tmp_path)
    with closing(ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path,
                                   runtime_provider_factory=lambda _: {"agent_decision": SlowProvider()})) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            assert server.control.enter_player("hero", "hunter", "续行猎人")["status"] == "accepted"
            origin = f"http://127.0.0.1:{server.server_port}"
            with playwright.sync_playwright() as api:
                executable = which("chromium") or which("google-chrome") or api.chromium.executable_path
                if not Path(executable).exists():
                    pytest.skip("Chromium is required for Frontier UI coverage")
                with closing(api.chromium.launch(executable_path=executable)) as browser:
                    page = browser.new_page()
                    page.add_init_script("""const timer = setTimeout;
                        window.setTimeout = (fn, delay, ...args) => timer(fn, delay === 45000 ? 100 : delay, ...args);""")
                    page.goto(f"{origin}/#owner={server.operator_token}")
                    page.get_by_role("button", name="继续 续行猎人").click()
                    zone = page.locator("#frontier-game")

                    def submitted(response):
                        return response.request.method == "POST" and "/frontier/operations/" in response.url

                    watch = zone.get_by_role("button", name="交给居民 · 6 班", exact=True)
                    with page.expect_response(submitted) as started:
                        watch.click()
                    response = started.value
                    assert response.status == 202 and response.json()["state"] == "running"
                    assert entered.wait(3)
                    outsider = server.issue_session("player", player_id="other")
                    assert page.request.get(response.url, headers={"x-sim2-session": outsider}, timeout=2000).status == 403
                    owner = server.issue_session("player", player_id="hero")
                    headers = {"x-sim2-session": owner}
                    assert page.request.get(response.url, headers=headers, timeout=2000).json()["state"] == "running"
                    assert page.request.post(response.url + "-another", headers=headers,
                                             data={"action": "wait", "revision": 0}, timeout=2000).status == 409
                    zone.get_by_role("button", name="暂停查看").click()
                    assert watch.is_disabled()
                    zone.get_by_role("button", name="装备与行囊").click()
                    equipped = zone.locator(".frontier-kit img")
                    equipped.wait_for()
                    assert equipped.get_attribute("src") == server.control.frontier_view("hero")["presentation"]["art"]["gear:staff"]
                    zone.locator(".frontier-item-label").filter(has_text="干粮").locator("img").wait_for()
                    with page.expect_response(submitted) as resumed:
                        zone.get_by_role("button", name="继续查看结算").click()
                    assert resumed.value.url == response.url and resumed.value.status == 202
                    release.set()
                    zone.get_by_text("第 6 班", exact=True).wait_for()
                    result = page.request.get(response.url, headers=headers).json()
                    assert result["state"] == "completed" and result["view"]["turn"] == 6
                    assert server.control.frontier_view("hero")["revision"] == result["view"]["revision"]
        finally:
            release.set()
            server.close()
            thread.join(timeout=5)


@pytest.mark.parametrize("plan", ["blade", "bell"])
def test_web_first_sale_leads_to_two_different_second_hunts(tmp_path, plan):
    from shutil import which

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    with closing(ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            assert server.control.enter_player("hero", "hunter", "试猎人")["status"] == "accepted"
            if plan == "bell":
                game = Frontier(server.control.platform, "hero")
                game.actor["stock"]["ration"] = 0
                with game.store.transaction():
                    game.repo.metadata.set(game.key, game.data)
            with playwright.sync_playwright() as browser_api:
                executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
                if not Path(executable).exists():
                    pytest.skip("Chromium is required for frontier UI coverage")
                with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                    page = browser.new_page(viewport={"width": 1280, "height": 800})
                    page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                    page.get_by_role("button", name="继续 试猎人").click()
                    zone = page.locator("#frontier-game")
                    zone.get_by_role("button", name="Agent 自动").click()
                    zone.get_by_role("button", name="出镇循迹", exact=False).click()
                    zone.get_by_role("button", name="倒伏芦苇", exact=True).click()
                    stage = zone.locator(".frontier-stage-actions")
                    for move in ("sidestep", "echo", "probe", "rest", "echo", "probe", "probe"):
                        stage.locator(f'button[data-move="{move}"]').click()
                    stage.get_by_text("本次入袋可回收", exact=False).wait_for()
                    stage.get_by_role("button", name="带收获回镇").click()
                    stage.get_by_role("button", name="收 6 金", exact=False).click()
                    prep = zone.get_by_role("region", name="下一趟的准备")
                    prep.get_by_text("阿禾收下鲜肉 × 2 · 实收 6 金", exact=True).wait_for()
                    prep.get_by_text("还差 4 金", exact=False).wait_for()
                    if plan == "blade":
                        prep.get_by_role("button", name="买石料 × 1 · 2 金").click()
                        prep.get_by_role("button", name="做苇牙短刃 · 工钱 2 金").click()
                        prep.get_by_role("button", name="装备苇牙短刃").click()
                        prep.get_by_role("button", name="前往芦荡", exact=False).click()
                        zone.get_by_role("button", name="追踪猎物", exact=True).click()
                        probe = stage.locator('button[data-move="probe"]')
                        probe.get_by_text("无法造成伤害").wait_for()
                        probe.click()
                        probe.get_by_text("2 伤 · 受伤 1").wait_for()
                        after = server.control.frontier_view("hero")["actor"]
                        assert after["gear"] == "reed_blade" and after["cash"] == 10
                        assert after["stock"]["hide"] == 1 and after["stock"]["reed_tusk"] == 1
                    else:
                        prep.get_by_role("button", name="卖软皮 × 2 · 收 4 金（锻造材料）").click()
                        prep.get_by_text("还缺 软皮 × 1", exact=False).wait_for()
                        prep.get_by_role("button", name="买雾铃杖 · 18 金").click()
                        prep.get_by_role("button", name="装备雾铃杖").click()
                        prep.get_by_text("这趟还差 1 份口粮。", exact=True).wait_for()
                        prep.get_by_role("button", name="找一份应急口粮", exact=True).click()
                        prep.get_by_role("button", name="前往雾井 · 2 班 · 1 份口粮").click()
                        zone.get_by_text("必掉物回收价 12 金", exact=True).wait_for()
                        zone.get_by_role("button", name="追踪猎物", exact=True).click()
                        zone.locator(".frontier-scene-intent").get_by_text("显形", exact=True).wait_for()
                        stage.locator('button[data-move="echo"]').click()
                        zone.get_by_text("命中 −3", exact=True).wait_for()
                        after = server.control.frontier_view("hero")["actor"]
                        assert after["gear"] == "bell" and after["cash"] == 0
                        assert not after["stock"].get("ration") and after["fight"]["stance"] == "exposed"
                        for move in ("rest", "echo"):
                            stage.locator(f'button[data-move="{move}"]').click()
                        stage.get_by_text("经验 +14", exact=False).wait_for()
                        stage.get_by_role("button", name="带收获回镇").click()
                        zone.locator('.frontier-map[data-mode="town"]').wait_for()
                        assert not prep.count()
        finally:
            server.close()
            thread.join(timeout=5)


def test_web_opening_continues_with_recycling_when_the_food_stall_is_full(tmp_path):
    from shutil import which

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    with closing(ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            assert server.control.enter_player("hero", "hunter", "学徒猎人")["status"] == "accepted"
            game = Frontier(server.control.platform, "hero")
            cook = game.data["shops"]["cook"]
            cook["stock"]["meat"] = 20
            cook["cash"] = 0
            with game.store.transaction():
                game.repo.metadata.set(game.key, game.data)
            with playwright.sync_playwright() as browser_api:
                executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
                if not Path(executable).exists():
                    pytest.skip("Chromium is required for frontier UI coverage")
                with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                    page.get_by_role("button", name="继续 学徒猎人", exact=True).click()
                    zone = page.locator("#frontier-game")
                    zone.get_by_role("button", name="Agent 自动", exact=True).click()
                    zone.get_by_role("button", name="到芦荡找猎物", exact=True).click()
                    zone.get_by_role("button", name="追踪猎物", exact=True).click()
                    stage = zone.locator(".frontier-stage-actions")
                    for move in ("probe", "echo", "probe"):
                        stage.locator(f'button[data-move="{move}"]').click()
                    stage.get_by_role("button", name="带收获回镇").click()
                    stage.get_by_role("button", name="交给河湾回收站 · 收 2 金").click()
                    prep = zone.get_by_role("region", name="下一趟的准备")
                    prep.get_by_text("河湾回收站收下鲜肉 × 2 · 实收 2 金", exact=True).wait_for()
                    prep.get_by_role("button", name="买石料 × 1 · 2 金").click()
                    prep.get_by_role("button", name="做苇牙短刃 · 工钱 2 金").click()
                    prep.get_by_role("button", name="装备苇牙短刃").click()
                    prep.get_by_role("button", name="前往芦荡", exact=False).click()
                    zone.get_by_role("button", name="追踪猎物", exact=True).click()
                    for move in ("probe", "probe", "echo"):
                        stage.locator(f'button[data-move="{move}"]').click()
                    stage.get_by_role("button", name="带收获回镇").click()
                    zone.locator('.frontier-map[data-mode="town"]').wait_for()
                    assert server.control.frontier_view("hero")["opening_followup"] is None
                    stage.get_by_role("button", name="去芦荡勘察").click()
                    zone.get_by_role("button", name="循迹出发", exact=False).click()
                    zone.locator(".frontier-markers").get_by_role("button", name="勘察并记下脚印").click()
                    zone.get_by_role("status").get_by_text("你在芦荡记录了新足迹。").wait_for()
                    zone.get_by_role("button", name="返回镇上", exact=True).click()
                    lead = zone.get_by_role("region", name="下一趟的线索")
                    lead.get_by_text("足迹已记入路图").wait_for()
                    lead.get_by_role("button", name="整备至第 6 班").click()
                    stage.get_by_role("button", name="边境路图").click()
                    zone.get_by_role("region", name="边境路图").get_by_role("button", name="接下绘图委托").wait_for()
        finally:
            server.close()
            thread.join(timeout=5)


def test_web_world_discovery_can_be_charted_from_the_town_scene(tmp_path):
    from shutil import which

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    with closing(ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            assert server.control.enter_player("hero", "hunter", "绘图人")["status"] == "accepted"
            with playwright.sync_playwright() as browser_api:
                executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
                if not Path(executable).exists():
                    pytest.skip("Chromium is required for frontier UI coverage")
                with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                    page = browser.new_page(viewport={"width": 1440, "height": 900})
                    page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                    page.get_by_role("button", name="继续 绘图人").click()
                    zone = page.locator("#frontier-game")
                    zone.get_by_role("button", name="Agent 自动").click()
                    zone.get_by_role("button", name="交给居民 · 6 班").click()
                    chart = zone.get_by_role("region", name="边境路图")
                    chart.get_by_text("托管 3 金 · 第 16 班截止", exact=False).wait_for()
                    chart.get_by_role("button", name="接下绘图委托").click()
                    chart.get_by_role("button", name="去盐阶", exact=False).click()
                    zone.get_by_role("button", name="循迹出发 · 3 班 · 1 份口粮").click()
                    zone.get_by_role("button", name="勘察并记下脚印").click()
                    zone.get_by_role("button", name="返回镇上", exact=True).click()
                    chart.get_by_role("button", name="交路图 · 领 3 金").click()
                    chart.get_by_text("现在往返 2 班 · 1 份口粮").wait_for()
                    chart.get_by_role("button", name="地图上看已开近路").click()
                    zone.get_by_text("已登记近路，当前行程已计入节省的时间。", exact=True).wait_for()
                    zone.get_by_role("button", name="世界动向", exact=True).click()
                    zone.get_by_role("button", name="世界发展", exact=True).click()
                    chapter = zone.locator('.frontier-journal-entry[data-role="story"]').filter(has_text="绘图人带回路图")
                    chapter.get_by_text("由 3 条记录串起", exact=True).click()
                    chapter.get_by_text("近路已登记", exact=False).last.wait_for()
        finally:
            server.close()
            thread.join(timeout=5)


def test_web_generated_highland_uses_its_packaged_terrain_illustration(tmp_path):
    import hashlib
    import json
    from shutil import which

    class Director:
        def complete_json(self, *, system, context):
            request = json.loads(context)
            options = request["facts"]["options"]
            return {"choice": "high" if request["task"] == "regional_agenda" else options[0]}

    playwright = pytest.importorskip("playwright.sync_api")
    package = world_path("river_cities")
    artwork = (package / "assets" / "wind-carved-highlands.webp").read_bytes()
    path = f"/world-art/{hashlib.sha256(artwork).hexdigest()}.webp"
    db = create_instance(package, "river", tmp_path)
    with closing(ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            assert server.control.enter_player("hero", "hunter", "山地向导")["status"] == "accepted"
            game = Frontier(server.control.platform, "hero", {"director": Director()})
            generated = game.command("watch", "", game.revision, 6)
            site = generated["frontier_review"]["latest"]["region"]
            assert generated["regions"][site]["biome"] == "high"
            presentation = generated["presentation"]
            terrain_art = {presentation["art"][f'field:{family["terrain"]}'] for family in presentation["art_families"].values()}
            assert len(terrain_art) == 4 and presentation["art"]["field:highland"] == path
            cmd(server.control, "travel", site)
            with playwright.sync_playwright() as browser_api:
                executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
                if not Path(executable).exists():
                    pytest.skip("Chromium is required for frontier UI coverage")
                with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                    page = browser.new_page(viewport={"width": 1440, "height": 900})
                    page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                    page.get_by_role("button", name="继续 山地向导", exact=True).click()
                    landscape = page.locator('.frontier-map[data-mode="field"] .frontier-illustration')
                    landscape.wait_for()
                    assert landscape.get_attribute("src") == path
                    page.wait_for_function("document.querySelector('.frontier-illustration')?.naturalWidth === 1536")
        finally:
            server.close()
            thread.join(timeout=5)


@pytest.mark.parametrize("branch", ["supply", "sample", "resident"])
def test_web_expedition_shows_inventory_and_personal_followthrough(tmp_path, branch):
    from shutil import which

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    with closing(ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            assert server.control.enter_player("hero", "hunter", "盐阶旅人")["status"] == "accepted"
            first_expedition(server.control)
            if branch == "supply":
                # Exercise the town reserve when the food stall can only fill part of the order.
                store = server.control.platform.store
                with store.transaction():
                    state = store.repositories.metadata.get(Frontier.key)
                    state["shops"]["cook"]["stock"]["ration"] = 2
                    store.repositories.metadata.set(Frontier.key, state)
            with playwright.sync_playwright() as browser_api:
                executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
                if not Path(executable).exists():
                    pytest.skip("Chromium is required for frontier UI coverage")
                with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                    page = browser.new_page(viewport={"width": 1440, "height": 900})
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                    page.get_by_role("button", name="继续 盐阶旅人").click()
                    zone = page.locator("#frontier-game")
                    zone.get_by_role("button", name="Agent 自动").click()
                    notice = zone.locator(".frontier-gate-notice")
                    notice.get_by_text("送粮 / 取样", exact=False).wait_for()
                    zone.get_by_role("button", name="柳岑 · 招募远征", exact=True).click()
                    card = zone.get_by_role("region", name="边境远行")
                    card.get_by_text("两项共用这笔预算", exact=False).wait_for()
                    if branch == "resident":
                        zone.get_by_role("button", name="休整一班", exact=True).click()
                        card.get_by_text("预计第 14 班走完行程", exact=False).wait_for()
                        zone.get_by_role("button", name="打开河谷地图", exact=True).click()
                        zone.locator(".frontier-expedition-marker").filter(has_text="何苇 · 送粮").wait_for()
                        zone.get_by_role("button", name="返回在地", exact=True).click()
                        for _ in range(2):
                            zone.get_by_role("button", name="休整一班", exact=True).click()
                        zone.locator(".frontier-expedition").get_by_text("何苇已交付", exact=False).wait_for()
                        assert not errors
                        return
                    if branch == "supply":
                        card.get_by_role("button", name="接下送补给").click()
                        card.get_by_role("button", name="向阿禾买 2 份干粮 · 4 金").click()
                        card.get_by_role("button", name="向镇库买 1 份干粮 · 2 金").click()
                        card.get_by_role("button", name="去盐阶", exact=False).click()
                    else:
                        card.get_by_role("button", name="接下取样").click()
                        card.get_by_role("button", name="向阿禾买 1 份出行干粮 · 2 金").click()
                        card.get_by_role("button", name="找猎物", exact=False).click()
                    zone.get_by_role("button", name="循迹出发 · 2 班 · 1 份口粮").click()
                    if branch == "supply":
                        page.wait_for_function("document.querySelector('.frontier-illustration')?.naturalWidth > 0")
                        assert not zone.locator(".frontier-depot-marker").count()
                        card.get_by_role("button", name="把粮留在路棚 · 领 7 金").click()
                        card.get_by_text("路棚还有 2 份干粮", exact=False).wait_for()
                        zone.locator('.frontier-depot-marker[data-supplied="true"]').filter(has_text="2 份粮").wait_for()
                        card.get_by_role("button", name="取一份干粮").click()
                        card.get_by_text("路棚还有 1 份干粮", exact=False).wait_for()
                        zone.get_by_role("button", name="返回镇上", exact=True).click()
                        zone.get_by_role("complementary", name="镇上的人").get_by_role("button", name="柳岑").click()
                        zone.get_by_role("button", name="交谈", exact=True).click()
                        zone.get_by_text("你送过第一批粮", exact=False).wait_for()
                    else:
                        zone.get_by_role("button", name="追踪猎物", exact=True).click()
                        stage = zone.locator(".frontier-stage-actions")
                        for move in ("echo", "probe", "rest", "echo", "probe", "rest", "echo"):
                            stage.locator(f'button[data-move="{move}"]').click()
                            if stage.get_by_role("button", name="带收获回镇").count():
                                break
                        stage.get_by_role("button", name="带收获回镇").click()
                        card.get_by_role("button", name="把样本交给石槐 · 领 7 金").click()
                        zone.get_by_role("complementary", name="镇上的人").get_by_role("button", name="石槐").click()
                        zone.get_by_role("button", name="交谈", exact=True).click()
                        zone.get_by_text("你的工钱还能减 2 金", exact=False).wait_for()
                        zone.get_by_role("button", name="打开这张图样").click()
                        zone.get_by_text("样本减免 2 金", exact=False).wait_for()
                        zone.get_by_role("button", name="买木板 × 1 · 3 金").click()
                        zone.get_by_role("button", name="委托制作", exact=True).click()
                        zone.get_by_text("你的委托完工", exact=False).wait_for()
                        zone.get_by_role("button", name="探索", exact=True).click()
                        for _ in range(2):
                            zone.get_by_role("button", name="休整一班", exact=True).click()
                        card.get_by_role("button", name="接下实战验收").click()
                        card.get_by_role("button", name="装备破壳杖", exact=False).click()
                        card.get_by_role("button", name="去盐阶", exact=False).wait_for()
                    assert not errors
        finally:
            server.close()
            thread.join(timeout=5)


def test_supply_contract_keeps_remaining_cash_reserved(village):
    first_hunt(village)
    cmd(village, "sell", "cook/meat", 2)
    cmd(village, "supply", "meat")
    for _ in range(1):
        view = cmd(village, "wait")
    row = view["orders"][0]
    assert (row["status"], row["held"], row["installments"], row["seller"]) == ("reserved", 6, 2, "field_hunter")
    assert view["actor"]["cash"] == 5
    assert view["actor"]["stock"]["meat"] == 1


def test_founding_transfers_real_households_and_opens_visitable_town(village):
    from sim2.platform.frontier.world import build, found

    game = Frontier(village.platform, "hero")
    town = game.data["towns"]["riverbank"]
    town["stock"].update(plank=10, stone=4, ration=2)
    build(game, town, town, "warehouse", "reed", "scout")
    found(game, town, town, "reed", "scout")
    view = game.view()
    assert view["towns"]["riverbank"]["households"] == 10
    assert view["towns"]["camp-reed"]["households"] == 2
    assert view["towns"]["riverbank"]["stock"]["grain"] == 30
    assert view["towns"]["camp-reed"]["stock"]["grain"] == 6
    assert view["regions"]["reed"]["town"] == "camp-reed"


def test_pack_upgrade_keeps_inventory_and_bonuses_for_existing_save(village):
    cmd(village, "wait")
    store = village.platform.store
    with store.transaction():
        data = store.repositories.metadata.get(Frontier.key)
        data["actors"]["hero"].update(capacity=10, bag=True, perks=["pack"], stock={"ration": 6, "plank": 4})
        store.repositories.metadata.set(Frontier.key, data)
    view = village.frontier_view("hero")
    assert view["actor"]["stock"] == {"ration": 6, "plank": 4}
    assert view["actor"]["capacity"] == 34
    cmd(village, "wait")
    persisted = store.repositories.metadata.get(Frontier.key)
    assert persisted["actors"]["hero"]["capacity"] == 34
    assert persisted["actors"]["field_hunter"]["capacity"] == 6


def test_travel_charges_time_and_only_long_expeditions_use_food(village):
    short = cmd(village, "travel", "reed")
    assert short["turn"] == 1
    assert short["actor"]["stock"]["ration"] == 1
    cmd(village, "return")
    other_town = cmd(village, "town", "hearth")
    assert other_town["turn"] == 2
    assert other_town["actor"]["stock"]["ration"] == 1
    cmd(village, "town", "riverbank")
    far = cmd(village, "travel", "mist")
    assert far["turn"] == 5
    assert far["actor"]["stock"]["ration"] == 0
    cmd(village, "return")
    with pytest.raises(FrontierConflict, match="库存不足"):
        cmd(village, "travel", "mist")
    assert village.frontier_view("hero")["turn"] == 5


def test_resident_availability_and_business_are_projected_from_world(village):
    view = village.frontier_view("hero")
    assert {key for key, npc in view["residents"].items() if npc["town"] == "riverbank"} == {
        "cook", "smith", "scout", "steward", "field_hunter"}
    with pytest.raises(FrontierConflict, match="不在这座镇"):
        cmd(village, "talk", "hearth_leader")
    talk = cmd(village, "talk", "cook")["actor"]["conversation"]
    assert talk["action"] == "shop" and "每件 3 金" in talk["text"]
    cmd(village, "town", "hearth")
    assert cmd(village, "talk", "hearth_leader")["actor"]["conversation"]["action"] == "town"


def test_monster_grade_rewards_and_advanced_meals(village):
    from sim2.platform.frontier.combat import loot
    from sim2.platform.frontier.progression import configure_region

    cmd(village, "wait")
    game = Frontier(village.platform, "hero")
    assert game.data["regions"]["mist"]["level"] > game.data["regions"]["reed"]["level"]
    region = game.data["regions"]["mist"]
    outcomes = [loot(region, str(seed)) for seed in range(100)]
    assert any("mirror" in row for row in outcomes)
    assert any("pearl" in row for row in outcomes)
    assert any("mirror" not in row and "pearl" not in row for row in outcomes)
    assert all(row["powder"] == 3 and row["film"] == 2 for row in outcomes)
    assert loot(region, "same encounter") == loot(region, "same encounter")
    high = {"biome": "high"}
    configure_region(game.cfg, high, 4)
    assert next(drop["percent"] for drop in high["bonus_loot"] if drop["item"] == "essence") == 12
    configure_region(game.cfg, high, 10)
    assert next(drop["percent"] for drop in high["bonus_loot"] if drop["item"] == "essence") == 24

    store = village.platform.store
    with store.transaction():
        saved = store.repositories.metadata.get(Frontier.key)
        saved["actors"]["hero"]["stock"].update(plume=1, meat=2, salt=1, mirror=1, pearl=1, plank=2)
        saved["actors"]["hero"]["cash"] = 16
        saved["actors"]["hero"]["health"] = 1
        store.repositories.metadata.set(Frontier.key, saved)
    view = cmd(village, "craft", "mirror_staff")
    assert view["actor"]["stock"]["mirror"] == 0 and view["gear"]["mirror_staff"]["grade"] == 3
    cmd(village, "equip", "mirror_staff")
    view = cmd(village, "craft", "roast")
    assert view["actor"]["stock"]["roast"] == 2
    view = cmd(village, "eat", "roast")
    assert view["actor"]["health"] == 6
    assert view["actor"]["meal"] == {"ward": 1, "echo_bonus": 2}
    cmd(village, "travel", "mist")
    cmd(village, "hunt")
    result = cmd(village, "move", "echo")
    assert result["actor"]["fight"] is None
    assert "造成 6 点伤害" in result["actor"]["last_move"]
    assert "meal" not in result["actor"]


def test_equipment_changes_actual_action_budget_and_guard(village):
    from sim2.platform.frontier.combat import begin, moves, step

    game = Frontier(village.platform, "hero")
    region = game.data["regions"]["mist"]
    gear = game.data["gear"]
    fight = begin("mist", region, game.actor)
    fight["focus"] = 1
    assert "echo" not in moves(region, fight)
    assert "echo" in moves(region, fight, gear["tide_bow"]["echo_cost"])
    step(region, gear["tide_bow"], 10, fight, "echo")
    assert (fight["focus"], fight["hp"]) == (0, 4)

    fight = begin("mist", region, game.actor)
    step(region, gear["reed_blade"], 9, fight, "probe")
    assert fight["hp"] == 4

    fight = begin("mist", region, game.actor)
    step(region, gear["lantern_pole"], 14, fight, "rest")
    step(region, gear["lantern_pole"], 14, fight, "rest")
    assert fight["ward"] == 2
    step(region, gear["lantern_pole"], 14, fight, "probe")
    assert (fight["ward"], fight["health"]) == (1, 6)


def test_review_projects_real_agenda_region_and_craft(village):
    opening = village.frontier_view("hero")["frontier_review"]
    assert (opening["next_review"], opening["surveys"], opening["latest"]) == (6, 0, None)
    view = cmd(village, "watch", quantity=6)
    review = view["frontier_review"]
    assert review["next_review"] == 12
    assert review["latest"]["gear"] in view["recipes"]
    assert review["latest"]["region"] in view["regions"]
    assert review["agenda"]["role"] == "director"


@pytest.mark.parametrize("move", ["probe", "echo", "rest", "flee"])
def test_third_region_defeat_rescues_hunter_with_unequipped_weapon(village, move):
    cmd(village, "watch", quantity=6)
    store = village.platform.store
    with store.transaction():
        state = store.repositories.metadata.get(Frontier.key)
        player = state["actors"]["hero"]
        player.update(region="wild-1", health=1, gear="bell", durability=10,
                      fight={"region": "wild-1", "hp": 5, "focus": 3, "beat": 3,
                             "seen": 0, "revealed": 1, "shadow": True, "observed": False, "health": 1},
                      stock={"staff": 1, "film": 1, "ration": 2})
        store.repositories.metadata.set(Frontier.key, state)

    result = cmd(village, "move", move)
    player = result["actor"]
    assert (player["region"], player["fight"], player["health"], player["gear"]) == ("", None, 3, "bell")
    assert player["stock"]["staff"] == 1 and player["stock"]["ration"] == 2 and player["stock"]["film"] == 0
    assert "守林人把你送回河湾" in player["last_move"]
    assert result["ground"]["items"] == {"film": 1}
    assert result["history"][-1]["kind"] == "rescue"

    returned = cmd(village, "travel", "wild-1")
    assert returned["turn"] < returned["ground"]["until"]
    recovered = cmd(village, "recover")
    assert recovered["actor"]["stock"]["film"] == 1
    assert recovered["ground"] is None


def test_first_hunt_offers_distinct_trails_and_pays_for_the_actual_catch(village):
    view = village.frontier_view("hero")
    assert view["opening_order"]["count"] * view["opening_order"]["price"] == 6
    assert view["regions"]["reed"]["recycling_value"] == 4
    assert view["regions"]["reed"]["trails"]["heavy"]["recycling_value"] == 9
    cmd(village, "travel", "reed")
    with pytest.raises(FrontierConflict, match="没有这条足迹"):
        cmd(village, "hunt", "missing")
    view = cmd(village, "hunt", "heavy")
    assert view["actor"]["fight"]["hp"] == 7
    assert view["actor"]["fight"]["stance"] == "rush"
    view = cmd(village, "move", "sidestep")
    assert view["actor"]["health"] == 6
    assert view["actor"]["fight"]["focus"] == 2
    assert view["actor"]["fight"]["stance"] == "exposed"
    for action in ("echo", "probe", "rest", "echo", "probe", "probe"):
        view = cmd(village, "move", action)
    assert view["actor"]["fight"] is None
    assert view["actor"]["health"] == 5
    assert view["actor"]["stock"]["meat"] == 3
    assert view["actor"]["stock"]["reed_tusk"] == 1
    assert view["actor"]["xp"] == 14
    with pytest.raises(FrontierConflict, match="足迹"):
        cmd(village, "hunt")
    cmd(village, "return")
    view = cmd(village, "sell", "cook/meat", 2)
    assert view["actor"]["cash"] == 14
    assert view["opening_order"] is None
    assert cmd(village, "sell", "smith/reed_tusk")["actor"]["cash"] == 19


def test_mist_hunt_pays_for_the_trip_even_when_shops_are_out_of_gold(village):
    game = Frontier(village.platform, "hero")
    game.actor.update(gear="bell", durability=10)
    for shop in game.data["shops"].values():
        shop["cash"] = 0
    arrived = game.command("travel", "mist", game.revision)
    assert arrived["regions"]["mist"]["recycling_value"] == 12
    assert arrived["actor"]["stock"]["ration"] == 0
    cmd(village, "hunt")
    for move in ("echo", "rest", "echo"):
        victory = cmd(village, "move", move)
    assert victory["actor"]["fight"] is None
    assert victory["actor"]["stock"]["powder"] == 3 and victory["actor"]["stock"]["film"] == 2
    receipt = victory["history"][-1]
    assert receipt["kind"] == "victory" and receipt["recycling_value"] >= 12
    before = cmd(village, "return")
    cmd(village, "recycle", "powder", 3)
    after = cmd(village, "recycle", "film", 2)
    assert after["actor"]["cash"] - before["actor"]["cash"] == 12
    assert after["shops"]["smith"]["cash"] == before["shops"]["smith"]["cash"] == 0


def test_old_hunting_grounds_keep_samples_and_pack_deep_trophies_first(village):
    game = Frontier(village.platform, "hero")
    state = game.data
    state.setdefault("materials", {})["sample-36"] = {"name": "旧标本", "price": 6}
    state["regions"]["wild-36"] = game.region({"biome": "high", "town": "riverbank", "cost": 4})
    state["regions"]["wild-36"]["drops"] = {"fiber": 2, "sample-36": 1}
    with game.store.transaction():
        game.repo.metadata.set(game.key, state)
    reopened = Frontier(village.platform, "hero")
    region = reopened.view()["regions"]["wild-36"]
    assert region["drops"] == {"fiber": 3, "crown": 1, "sample-36": 1, "essence": 3}
    assert region["recycling_value"] == 51
    assert reopened.data["regions"]["wild-36"]["drops"] == {"fiber": 3, "crown": 1, "sample-36": 1}
    actor = reopened.actor
    actor["stock"] = {"ration": actor["capacity"] - 1}
    reopened.reward("hero", actor, "wild-36", "victory")
    assert actor["stock"]["essence"] == 1
    assert reopened.data["ground"]["hero"]["items"]["essence"] >= 2
    assert reopened.events[-1]["recycling_value"] == 10


def test_resident_commission_reserves_pays_and_refunds(village):
    from sim2.platform.frontier.game import Frontier

    town_cash = Frontier(village.platform).data["towns"]["riverbank"]["cash"]
    view = cmd(village, "commission_ask", "exploration")
    brief = view["commissions"][-1]
    assert brief["kind"] == "survey" and brief["reward"] == 2
    assert view["towns"]["riverbank"]["cash"] == town_cash - 2
    cmd(village, "commission_accept", brief["id"])
    with pytest.raises(FrontierConflict, match="实际回执"):
        cmd(village, "commission_claim", brief["id"])
    cmd(village, "travel", brief["target"])
    cmd(village, "field_survey")
    cmd(village, "return")
    result = cmd(village, "commission_claim", brief["id"])
    assert result["actor"]["cash"] == 10
    assert result["actor"]["reputation"] == {"riverbank": 1}
    assert result["commissions"][-1]["status"] == "completed"
    with pytest.raises(FrontierConflict):
        cmd(village, "commission_claim", brief["id"])
    treasury_before_second = result["towns"]["riverbank"]["cash"]
    result = cmd(village, "commission_ask", "exploration")
    second = result["commissions"][-1]
    cmd(village, "commission_accept", second["id"])
    result = cmd(village, "commission_release", second["id"])
    assert result["commissions"][-1]["status"] == "released"
    assert result["actor"]["cash"] == 10
    assert result["towns"]["riverbank"]["cash"] == treasury_before_second


def prepare_actor_stock(village, goods: dict, *, cash: int | None = None):
    store = village.platform.store
    with store.transaction():
        state = store.repositories.metadata.get(Frontier.key)
        actor = state["actors"]["hero"]
        actor["stock"].update(goods)
        if cash is not None:
            actor["cash"] = cash
        store.repositories.metadata.set(Frontier.key, state)


def test_craftsman_contract_requires_a_real_craft_and_transfer(village):
    view = cmd(village, "commission_ask", "craft")
    brief = view["commissions"][-1]
    recipe = view["recipes"][brief["target"]]
    prepare_actor_stock(village, recipe["inputs"], cash=20)
    cmd(village, "commission_accept", brief["id"])
    with pytest.raises(FrontierConflict, match="实际回执"):
        cmd(village, "commission_claim", brief["id"])
    result = cmd(village, "craft", brief["target"])
    assert result["actor"]["stock"][brief["target"]] == recipe["yield"]
    result = cmd(village, "commission_claim", brief["id"])
    assert result["actor"]["stock"][brief["target"]] == recipe["yield"] - 1
    assert result["actor"]["cash"] == 20 - recipe["wage"] + brief["reward"]
    assert result["commissions"][-1]["status"] == "completed"


def test_agent_town_contract_converts_actual_supplies_to_a_building(village):
    view = cmd(village, "commission_ask", "civic")
    brief = view["commissions"][-1]
    prepare_actor_stock(village, brief["extra"])
    cmd(village, "commission_accept", brief["id"])
    result = cmd(village, "commission_claim", brief["id"])
    assert result["towns"]["riverbank"]["canal"]
    assert result["actor"]["stock"]["log"] == 0
    assert result["actor"]["cash"] == 8 + brief["reward"]
    assert result["commissions"][-1]["status"] == "completed"


def test_caravan_escrow_and_delivery_move_goods_and_money(village):
    opening = cmd(village, "town", "hearth")
    route = next(row for row in opening["routes"] if row["id"] == "hearth/ridge/grain")
    departure = cmd(village, "freight_dispatch", route["id"], 3)
    shipment = departure["shipments"][-1]
    assert shipment["status"] == "transit" and shipment["stock"] == {"grain": 3}
    assert shipment["cash"] == route["bid"] * 3
    assert departure["shops"]["ridge"]["cash"] == opening["shops"]["ridge"]["cash"] - shipment["cash"]
    assert departure["actor"]["cash"] == 8 - 3 * route["cost"] - route["fee"]
    with pytest.raises(FrontierConflict, match="路上"):
        cmd(village, "freight_dispatch", route["id"], 1)
    result = cmd(village, "watch", quantity=route["turns"])
    assert result["shipments"][-1]["status"] == "delivered"
    assert result["shops"]["ridge"]["offers"]["grain"][0] == 3
    assert result["actor"]["cash"] == 8 + 3 * (route["bid"] - route["cost"]) - route["fee"]
    assert result["shipments"][-1]["cash"] == 0


def test_guard_treaty_changes_routes_and_tracks_its_use(village):
    cmd(village, "town", "hearth")
    prepare_actor_stock(village, {"grain": 5})
    signed = cmd(village, "treaty_offer", "joint_guard/ridge")
    assert signed["agreements"][-1]["status"] == "active"
    assert signed["actor"]["cash"] == 6 and signed["actor"]["stock"]["grain"] == 3
    quote = next(row for row in signed["routes"] if row["id"] == "hearth/ridge/grain")
    assert quote["guarded"] and quote["turns"] == 2
    cmd(village, "freight_dispatch", quote["id"], 2)
    result = cmd(village, "watch", quantity=quote["turns"])
    assert result["agreements"][-1]["shipments"] == 1
    result = cmd(village, "watch", quantity=5)
    assert result["agreements"][-1]["status"] == "fulfilled"


def test_new_ground_yields_a_real_cooking_ingredient_and_meal(village):
    cmd(village, "watch", quantity=6)
    view = cmd(village, "travel", "wild-1")
    ingredient = view["regions"]["wild-1"]["aroma"]
    view = cmd(village, "gather_aroma")
    assert view["actor"]["stock"][ingredient] == 1
    with pytest.raises(FrontierConflict, match="没长出来"):
        cmd(village, "gather_aroma")
    cmd(village, "return")
    prepare_actor_stock(village, {"meat": 1})
    result = cmd(village, "craft", "dish-1")
    assert result["actor"]["stock"]["dish-1"] == 2
    assert result["actor"]["stock"][ingredient] == 0
    food = result["supplies"]["dish-1"]
    consumed = cmd(village, "eat", "dish-1")["actor"]
    assert consumed["stock"]["dish-1"] == 1
    assert consumed["meal"] == {key: food[key] for key in ("ward", "echo_bonus") if key in food}


def test_frontier_http_uses_agents_without_a_manual_opt_in(tmp_path):
    import json
    from urllib.request import Request, urlopen

    calls = []
    class Provider:
        def complete_json(self, *, system, context):
            turn = json.loads(context)
            assert "recent_public_actions" in turn
            facts = turn["facts"]
            key = next(iter(facts["opportunities"]))
            return {"opportunity": key, "reward": facts["opportunities"][key]["high"],
                    "lead_time": 7, "title": "盐风足迹", "reason": "我要确认镇外的路况。"}

    def providers(mode):
        calls.append(mode)
        return {"agent_decision": Provider()}

    db = create_instance(world_path("river_cities"), "river", tmp_path)
    server = ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path, runtime_provider_factory=providers)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.control.enter_player("hero", "hunter", "旅人")["status"] == "accepted"
        token = server.issue_session("player", player_id="hero")
        request = Request(f"http://127.0.0.1:{server.server_port}/api/v1/player/hero/frontier",
                          data=json.dumps({"action": "commission_ask", "target": "exploration", "revision": 0}).encode(),
                          headers={"Content-Type": "application/json", "X-Sim2-Session": token}, method="POST")
        with urlopen(request, timeout=5) as response:
            result = json.load(response)
        assert calls == ["remote"]
        assert result["commissions"][0]["source"] == "agent"
        assert result["commissions"][0]["title"] == "盐风足迹"
        assert result["commissions"][0]["reward"] == 4
    finally:
        server.close()
        thread.join(timeout=5)


def test_agent_hunter_can_choose_and_fulfill_real_commission(village):
    import json
    from sim2.platform.frontier.world import run_hunter

    view = cmd(village, "commission_ask", "exploration")
    brief_id = view["commissions"][-1]["id"]
    class Planner:
        def complete_json(self, *, system, context):
            facts = json.loads(context)["facts"]
            choice = f"commission/{brief_id}"
            assert choice in facts["options"] and facts["commissions"][choice]["reward"] == 2
            return {"choice": choice}

    game = Frontier(village.platform, providers={"agent_decision": Planner()})
    run_hunter(game)
    brief = game.data["commissions"][-1]
    assert brief["assignee"] == "field_hunter"
    assert brief["status"] == "completed"
    assert game.data["actors"]["field_hunter"]["reputation"] == {"riverbank": 1}
    supplies, *outcomes = game.events
    assert supplies["kind"] == "market_sale" and supplies["vendor"] == "cook" and supplies["goods"] == {"ration": 2}
    assert [row["kind"] for row in outcomes] == ["commission_accept", "npc_survey", "commission_complete"]
    assert game.events[-1]["amount"] == 2


def test_spoiled_freight_refunds_buyer_without_minting_coins(village):
    from sim2.platform.frontier.economy import give

    opening = cmd(village, "talk", "cook")
    store = village.platform.store
    with store.transaction():
        state = store.repositories.metadata.get(Frontier.key)
        give(state["shops"]["cook"], {"meat": 2},
             Frontier(village.platform).cfg["supplies"], state["turn"])
        store.repositories.metadata.set(Frontier.key, state)
    before = opening["shops"]["hearth"]["cash"]
    departed = cmd(village, "freight_dispatch", "cook/hearth/meat", 2)
    assert departed["actor"]["cash"] == 0
    assert departed["shops"]["hearth"]["cash"] == before - 10
    result = cmd(village, "watch", quantity=3)
    assert result["actor"]["cash"] == 0
    assert result["shops"]["hearth"]["cash"] == before
    assert result["shipments"][-1]["status"] == "spoiled"
    assert result["shipments"][-1]["net"] == -8


def road(view, key="hearth-ridge"):
    return next(row for row in view["road_charters"] if row["id"] == key)


def frontier_cash(data):
    accounts = [account for key in ("actors", "shops", "towns") for account in data[key].values()]
    for trip in data.get("shipments", []):
        accounts.extend([trip, trip.get("guard_escrow", {"cash": 0})])
    for term in data.get("charters", []):
        accounts.append(term["holder"])
        if term["challenger"]:
            accounts.append(term["challenger"])
    for order in data.get("roadwork_orders", {}).values():
        accounts.extend([order, order["wages"]])
    accounts.extend({"cash": row["reward"] + row["reserve"]} for row in data.get("commissions", [])
                    if row["status"] in {"open", "accepted"})
    return sum(account["cash"] for account in accounts)


def test_road_stewardship_pays_for_delivered_cargo_and_renews_in_place(village):
    from sim2.platform.frontier import freight

    view = cmd(village, "town", "hearth")
    with pytest.raises(FrontierConflict, match="完成一趟货运"):
        cmd(village, "charter_claim", "hearth-ridge")
    start_cash = frontier_cash(Frontier(village.platform, "hero").data)
    cmd(village, "freight_dispatch", "hearth/ridge/grain", 2)
    qualified = cmd(village, "watch", quantity=3)
    assert road(qualified)["road_traffic"] == 1
    claimed = cmd(village, "charter_claim", "hearth-ridge")
    term = road(claimed)["term"]
    assert term["holder"]["cash"] == 4
    assert claimed["actor"]["cash"] == qualified["actor"]["cash"] - 4
    cmd(village, "buy", "hearth/grain")
    patrolled = cmd(village, "charter_patrol", "hearth-ridge")
    assert patrolled["actor"]["stock"]["grain"] == 0
    assert road(patrolled)["status"] == "guarded"
    with pytest.raises(FrontierConflict, match="换防"):
        cmd(village, "charter_patrol", "hearth-ridge")
    own = next(row for row in patrolled["routes"] if row["id"] == "hearth/ridge/grain")
    assert (own["turns"], own["fee"], own["guard_fee"]) == (2, 1, 0)
    cmd(village, "freight_dispatch", own["id"], 2)

    game = Frontier(village.platform, "hero")
    freight.dispatch(game, "ridge", "town", "ridge/hearth/stone", 2)
    trip = game.data["shipments"][-1]
    assert trip["guard_escrow"]["cash"] == 1
    assert trip["fee"] == 2 and trip["due"] == 6
    still_in_transit = game.command("wait", "", game.revision)
    assert road(still_in_transit)["player_service"]["income"] == 0
    delivered = cmd(village, "wait")
    assert road(delivered)["player_service"]["income"] == 1
    assert road(delivered)["term"]["holder"]["trips"] == 1
    assert delivered["actor"]["cash"] == still_in_transit["actor"]["cash"] + 7
    assert [trip["guard_escrow"]["cash"] for trip in delivered["shipments"]] == [0, 0, 0]
    assert road(delivered)["road_traffic"] == 3
    with pytest.raises(FrontierConflict, match="第 13 班"):
        cmd(village, "charter_renew", "hearth-ridge")
    cmd(village, "watch", quantity=6)
    cmd(village, "wait")
    cmd(village, "charter_renew", "hearth-ridge")
    renewed = cmd(village, "watch", quantity=3)
    assert road(renewed)["latest"]["status"] == "fulfilled"
    assert road(renewed)["term"]["id"] != term["id"]
    assert road(renewed)["term"]["holder"]["cash"] == 4
    assert road(renewed)["term"]["holder"]["trips"] == 0
    assert road(renewed)["player_service"] == {"fulfilled": 1, "income": 1}
    assert frontier_cash(Frontier(village.platform, "hero").data) == start_cash


def test_rival_agent_challenges_patrols_and_wins_with_an_actual_delivery(village):
    import json

    from sim2.platform.frontier import charters, freight

    class Rival:
        def complete_json(self, *, system, context):
            decision = json.loads(context)
            facts = decision["facts"]
            options = facts.get("options", [])
            if decision["task"] == "manage_road_charter" and decision["actor"] == "岑岳":
                for action in ("challenge/hearth-ridge", "patrol/hearth-ridge"):
                    if action in options:
                        return {"choice": action, "text": "我要用石料车证明石岭能稳住关道。"}
            if decision["task"] == "dispatch_freight" and "ridge/hearth/stone" in options:
                assert "hearth-ridge" in facts["charter_delivery_deadlines"]
                return {"choice": "ridge/hearth/stone"}
            return {"choice": next((option for option in ("wait", "rest", "observe") if option in options), options[0])}

    cmd(village, "town", "hearth")
    cmd(village, "freight_dispatch", "hearth/ridge/grain", 2)
    first = Frontier(village.platform, "hero")
    freight.dispatch(first, "ridge", "town", "ridge/hearth/stone", 2)
    first.command("watch", "", first.revision, 3)
    funded = cmd(village, "charter_claim", "hearth-ridge")
    assert funded["turn"] == 4
    with pytest.raises(FrontierConflict, match="第 6 班"):
        charters.enact(Frontier(village.platform, "hero"), "challenge", "hearth-ridge", "town:ridge", "ridge")
    start_cash = frontier_cash(Frontier(village.platform, "hero").data)
    game = Frontier(village.platform, "hero", {"agent_decision": Rival()})
    contested = game.command("watch", "", game.revision, 2)
    assert road(contested)["status"] == "contested"
    assert road(contested)["challenger_name"] == "石岭镇库"
    assert road(contested)["term"]["evidence"]["due"] == 10
    assert next(row for row in contested["shipments"] if row["status"] == "transit")["charter"] == road(funded)["term"]["id"]
    game = Frontier(village.platform, "hero", {"agent_decision": Rival()})
    resolved = game.command("watch", "", game.revision, 4)
    assert road(resolved)["holder_name"] == "石岭镇库"
    assert road(resolved)["latest"]["verdict"]["scores"] == {"holder": 0, "challenger": 3}
    assert road(resolved)["latest"]["holder"]["cash"] == 0
    assert road(resolved)["term"]["holder"]["cash"] == 4
    assert resolved["actor"]["cash"] == funded["actor"]["cash"] + 4
    verdict = next(row for row in resolved["history"] if row["kind"] == "charter_verdict")
    story = next(row for row in resolved["history"] if row["kind"] == "road_chronicle")
    assert verdict["road"] == "hearth-ridge" and verdict["id"] in story["source_event_ids"]
    assert frontier_cash(game.data) == start_cash


def test_road_charter_forfeits_bond_when_no_service_is_delivered(village):
    from sim2.platform.frontier import charters

    cmd(village, "town", "hearth")
    cmd(village, "freight_dispatch", "hearth/ridge/grain", 2)
    cmd(village, "watch", quantity=3)
    view = cmd(village, "charter_claim", "hearth-ridge")
    game = Frontier(village.platform, "hero")
    game.data["turn"] = road(view)["term"]["until"]
    before = {town: game.data["towns"][town]["cash"] for town in ("hearth", "ridge")}
    start_cash = frontier_cash(game.data)
    charters.advance(game)
    closed = road(game.view())
    assert closed["status"] == "open" and closed["latest"]["status"] == "defaulted"
    assert closed["latest"]["holder"]["cash"] == 0
    assert {town: game.data["towns"][town]["cash"] for town in before} == {town: cash + 2 for town, cash in before.items()}
    assert frontier_cash(game.data) == start_cash


def test_web_road_claim_starts_with_a_delivered_shipment(tmp_path):
    from shutil import which

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    server = ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.control.enter_player("hero", "hunter", "巡路人")["status"] == "accepted"
        with playwright.sync_playwright() as browser_api:
            executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
            if not Path(executable).exists():
                pytest.skip("Chromium is required for frontier UI coverage")
            with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                page.get_by_role("button", name="继续 巡路人").click()
                zone = page.locator("#frontier-game")
                zone.get_by_role("button", name="Agent 自动").click()
                zone.get_by_role("button", name="打开河谷地图").click()
                marker = zone.locator(".frontier-road-marker").filter(has_text="粮岭关道")
                marker.click()
                card = zone.locator(".frontier-road-card")
                card.get_by_role("button", name="前往禾浦 · 1 班").click()
                claim = card.get_by_role("button", name="申请商路旗印", exact=False)
                claim.wait_for()
                assert claim.is_disabled()
                freight = card.locator(".frontier-row").filter(has_text="粮袋 → 石岭")
                freight.get_by_role("spinbutton").fill("2")
                freight.get_by_text("先付 4 金 · 足额签收后净得 2 金", exact=True).wait_for()
                freight.get_by_role("button", name="安排货车").click()
                card.get_by_text("你的货车在途", exact=False).wait_for()
                for _ in range(3):
                    card.get_by_role("button", name="推进一班").click()
                card.get_by_text("禾浦 ↔ 石岭 · 累计交割 1 趟", exact=True).wait_for()
                claim.click()
                card.get_by_text("巡路人持旗", exact=False).wait_for()
                card.get_by_role("button", name="袋驻守粮", exact=False).click()
                card.get_by_role("button", name="派驻 3 班 · 用 1 粮").click()
                card.get_by_text("有驻守", exact=True).wait_for()
                assert marker.get_attribute("data-status") == "guarded"
                assert "2 班" in freight.inner_text()
                assert not errors
    finally:
        server.close()
        thread.join(timeout=5)


def test_hearing_excludes_old_wagons_and_uses_neutral_agent_only_on_a_tie(village):
    import json

    from sim2.platform.frontier import charters, freight

    votes = []

    class Council:
        def complete_json(self, *, system, context):
            decision = json.loads(context)
            facts = decision["facts"]
            if decision["task"] == "arbitrate_road_charter":
                votes.append((decision["actor"], facts["scores"], facts["evidence"]))
                return {"choice": "challenger", "text": "石岭接续驻守，已有车队可继续承运。"}
            options = facts.get("options", [])
            return {"choice": next((value for value in ("wait", "rest", "observe") if value in options), options[0])} if options else {}

    cmd(village, "town", "hearth")
    cmd(village, "buy", "hearth/grain")
    cmd(village, "freight_dispatch", "hearth/ridge/grain", 2)
    first = Frontier(village.platform, "hero")
    freight.dispatch(first, "ridge", "town", "ridge/hearth/stone", 1)
    first.command("watch", "", first.revision, 3)
    claimed = cmd(village, "charter_claim", "hearth-ridge")
    cmd(village, "freight_dispatch", "hearth/ridge/grain", 1)
    old = Frontier(village.platform, "hero")
    freight.dispatch(old, "ridge", "town", "ridge/hearth/stone", 1)
    old.command("watch", "", old.revision, 2)
    appeal = Frontier(village.platform, "hero")
    charters.enact(appeal, "challenge", "hearth-ridge", "town:ridge", "ridge")
    charters.enact(appeal, "patrol", "hearth-ridge", "town:ridge", "ridge")
    settled = appeal.command("charter_patrol", "hearth-ridge", appeal.revision)
    assert settled["turn"] == 6
    view = cmd(village, "wait")
    state = road(view)["term"]
    assert state["holder"]["trips"] == state["challenger"]["trips"] == 1
    assert state["evidence"]["holder"]["trips"] == state["evidence"]["challenger"]["trips"] == 0
    cmd(village, "freight_dispatch", "hearth/ridge/grain", 2)
    hearing = Frontier(village.platform, "hero", {"agent_decision": Council()})
    freight.dispatch(hearing, "ridge", "town", "ridge/hearth/stone", 2)
    result = hearing.command("watch", "", hearing.revision, 3)
    assert votes == [("徐垣", {"holder": 3, "challenger": 3},
                      {"holder": {"patrols": 1, "trips": 1}, "challenger": {"patrols": 1, "trips": 1}})]
    assert road(result)["latest"]["id"] == road(claimed)["term"]["id"]
    assert road(result)["holder_name"] == "石岭镇库"
    assert road(result)["latest"]["verdict"]["reason"] == "石岭接续驻守，已有车队可继续承运。"


def test_seasonal_town_orders_move_real_stock_and_reopen_road_quotes(village):
    from sim2.platform.frontier import freight

    cmd(village, "town", "ridge")
    start = Frontier(village.platform, "hero")
    cash = frontier_cash(start.data)
    freight.dispatch(start, "ridge", "town", "ridge/hearth/stone", 4)
    initial = start.command("watch", "", start.revision, 6)
    assert initial["turn"] == 7 and initial["shops"]["hearth"]["offers"]["stone"][0] == 4
    assert not any(row["id"] == "ridge/hearth/stone" for row in initial["routes"])
    purchased = cmd(village, "watch", quantity=2)
    order = next(row for row in purchased["history"] if row["kind"] == "public_order" and row.get("town") == "hearth")
    assert order["paid"] == 6 and order["goods"] == {"stone": 3}
    assert purchased["towns"]["hearth"]["stock"]["stone"] == 5
    assert purchased["shops"]["hearth"]["offers"]["stone"][0] == 1
    assert any(row["id"] == "ridge/hearth/stone" for row in purchased["routes"])
    assert frontier_cash(Frontier(village.platform, "hero").data) == cash


def test_guard_fee_returns_to_carrier_for_a_spoiled_shipment(village):
    from sim2.platform.frontier import freight
    from sim2.platform.frontier.economy import give

    game = Frontier(village.platform, "hero")
    game.actor["reputation"] = {"riverbank": 2}
    give(game.actor, {"grain": 1}, game.cfg["supplies"], 0)
    give(game.data["shops"]["cook"], {"meat": 2}, game.cfg["supplies"], 0)
    game.command("charter_claim", "riverbank-hearth", game.revision)
    cmd(village, "charter_patrol", "riverbank-hearth")
    onward = Frontier(village.platform, "hero")
    cash = frontier_cash(onward.data)
    town_payment = onward.data["towns"]["riverbank"]["cash"]
    freight.dispatch(onward, "riverbank", "town", "cook/hearth/meat", 2)
    assert onward.data["shipments"][-1]["guard_escrow"]["cash"] == 1
    assert onward.data["towns"]["riverbank"]["cash"] == town_payment - 8
    onward.data["turn"] = onward.data["shipments"][-1]["due"]
    freight.advance(onward)
    view = onward.view()
    assert view["shipments"][-1]["status"] == "spoiled"
    assert view["shipments"][-1]["fee_refund"] == 1
    assert view["shipments"][-1]["net"] == -7
    assert view["towns"]["riverbank"]["cash"] == town_payment - 7
    assert road(view, "riverbank-hearth")["player_service"]["income"] == 0
    assert frontier_cash(onward.data) == cash


def test_frontier_settlement_buys_exports_and_attracts_households(village):
    cmd(village, "wait")
    prepare_actor_stock(village, {"plank": 14, "stone": 6, "ration": 2}, cash=36)
    cash = frontier_cash(Frontier(village.platform, "hero").data)
    cmd(village, "project", "warehouse/reed")
    opened = cmd(village, "project", "outpost/reed")
    district = opened["settlements"]["camp-reed"]
    market = district["market"]
    assert district["buyer_budget"] == 8
    assert opened["towns"]["camp-reed"]["cash"] == 6
    assert district["leader"] != opened["residents"]["scout"]["name"]
    assert opened["residents"][market]["town"] == "camp-reed"
    assert district["imports"] == district["exports"] == 0
    assert road(opened, district["road"])["towns"] == ["riverbank", "camp-reed"]
    assert not any(row["destination"] == "camp-reed" and row["origin"] != "riverbank" for row in opened["routes"])

    sent = cmd(village, "freight_dispatch", f"cook/{market}/grain", 2)
    assert sent["settlements"]["camp-reed"]["imports"] == 0
    issued = cmd(village, "watch", quantity=6)
    assert issued["turn"] == 9
    assert issued["settlements"]["camp-reed"]["imports"] == 1
    assert issued["settlements"]["camp-reed"]["produced"] == 3
    assert issued["shops"][market]["offers"]["log"][0] == 3
    cmd(village, "town", "camp-reed")
    cmd(village, "talk", market)
    cmd(village, "freight_dispatch", f"{market}/smith/log", 2)
    cmd(village, "project", "homes")
    linked = cmd(village, "watch", quantity=3)
    linked_district = linked["settlements"]["camp-reed"]
    assert linked_district["exports"] == 1 and linked_district["linked"] == 13
    shipment = next(row for row in linked["shipments"] if row["route"] == f"{market}/smith/log")
    assert shipment["status"] == "delivered" and shipment["delivered"] == 2
    assert linked["shops"]["smith"]["offers"]["plank"][0] >= 6
    story = next(event for event in linked["history"] if event["kind"] == "settlement_chronicle")
    sources = [event for event in linked["history"] if event["id"] in story["source_event_ids"]]
    assert {event["kind"] for event in sources} >= {"settlement_linked", "freight_arrived", "settlement_market"}

    grown = cmd(village, "watch", quantity=4)
    assert grown["turn"] == 18
    assert grown["towns"]["camp-reed"]["households"] == 3
    assert grown["towns"]["riverbank"]["households"] == 9
    assert grown["settlements"]["camp-reed"]["leader"] == district["leader"]
    assert frontier_cash(Frontier(village.platform, "hero").data) == cash


def test_legacy_settlement_gets_a_real_market_once(village):
    from sim2.platform.frontier.world import build, found

    old = Frontier(village.platform, "hero")
    assert old.actor["cash"] == 8
    old.cfg["regional"].pop("settlements")
    old.cfg["projects"]["outpost"]["cost"] = 6
    town = old.data["towns"]["riverbank"]
    town["stock"].update(plank=10, stone=4, ration=2)
    build(old, town, town, "warehouse", "reed", "scout")
    found(old, town, town, "reed", "scout")
    assert old.data["towns"]["camp-reed"]["cash"] == 6
    with old.store.transaction():
        old.store.repositories.metadata.set(Frontier.key, old.data)
    cash = frontier_cash(old.data)
    linked = cmd(village, "wait")
    view = linked["settlements"]["camp-reed"]
    assert view["buyer_budget"] == 3
    assert linked["towns"]["camp-reed"]["households"] == 2
    assert linked["towns"]["camp-reed"]["cash"] == 3
    assert road(linked, view["road"])["towns"] == ["riverbank", "camp-reed"]
    second = cmd(village, "wait")
    assert second["settlements"]["camp-reed"] == view
    assert frontier_cash(Frontier(village.platform, "hero").data) == cash


def test_director_delegates_and_god_repairs_the_charter_market_proposal(village):
    import json

    from sim2.platform.frontier.world import build, improve_frontier

    calls = []

    class Authors:
        def complete_json(self, *, system, context):
            decision = json.loads(context)
            facts = decision["facts"]
            task = decision["task"]
            calls.append(task)
            if task == "settlement_agenda":
                assert facts["opportunities"]["outpost/reed"]["available_cash"] >= 14
                return {"choice": "outpost/reed"}
            if task == "settlement_investment":
                assert facts["town"] == "河湾"
                return {"choice": "approve"}
            if task == "settlement_market":
                return {"item": "unsupported", "name": "阮桃"}
            assert task == "settlement_market_repair"
            assert list(facts["specialties"]) == ["log"]
            return {"item": "log", "resident": "阮桃", "road": "白苇驿道"}

    provider = Authors()
    game = Frontier(village.platform, "hero", {role: provider for role in ("director", "god", "agent_decision")})
    town = game.data["towns"]["riverbank"]
    town["stock"].update(plank=10, stone=4, ration=2)
    build(game, town, town, "warehouse", "reed", "scout")
    improve_frontier(game)
    view = game.view()
    assert calls == ["settlement_agenda", "settlement_investment", "settlement_market", "settlement_market_repair"]
    assert [row[-2] for row in game.audit] == ["ok", "ok", "invalid", "ok"]
    assert view["settlements"]["camp-reed"]["leader"] == "阮桃"
    assert road(view, "road-camp-reed")["name"] == "白苇驿道"
    assert any(event["kind"] == "settlement_agenda" and event["role"] == "director" for event in game.events)


def test_road_steward_can_renew_from_client_escorts_without_selling(village):
    from sim2.platform.frontier import freight

    cmd(village, "town", "hearth")
    prepare_actor_stock(village, {"grain": 1})
    first = Frontier(village.platform, "hero")
    first.actor["reputation"] = {"hearth": 2}
    view = first.command("charter_claim", "hearth-ridge", first.revision)
    cmd(village, "charter_patrol", "hearth-ridge")
    game = Frontier(village.platform, "hero")
    cash = frontier_cash(game.data)
    freight.dispatch(game, "hearth", "town", "hearth/ridge/grain", 2)
    freight.dispatch(game, "ridge", "town", "ridge/hearth/stone", 2)
    delivered = game.command("watch", "", game.revision, 2)
    assert road(delivered)["term"]["holder"]["trips"] == 0
    assert road(delivered)["term"]["holder"]["escorted"] == 2
    assert road(delivered)["player_service"]["income"] == 2
    cmd(village, "watch", quantity=6)
    cmd(village, "wait")
    renewed = cmd(village, "charter_renew", "hearth-ridge")
    assert road(renewed)["term"]["id"] == road(view)["term"]["id"]
    assert road(renewed)["term"]["renew"]
    assert frontier_cash(Frontier(village.platform, "hero").data) == cash


def test_web_settlement_enters_map_and_shows_its_first_real_delivery(tmp_path):
    from shutil import which

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    server = ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.control.enter_player("hero", "hunter", "营地出资人")["status"] == "accepted"
        staged = Frontier(server.control.platform, "hero")
        staged.actor["cash"] = 30
        staged.actor["stock"].update(plank=10, stone=4, ration=2)
        staged.command("project", "warehouse/reed", staged.revision)
        with playwright.sync_playwright() as browser_api:
            executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
            if not Path(executable).exists():
                pytest.skip("Chromium is required for frontier UI coverage")
            with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                page.get_by_role("button", name="继续 营地出资人").click()
                zone = page.locator("#frontier-game")
                zone.get_by_role("button", name="Agent 自动").click()
                zone.get_by_role("button", name="营地与城镇").click()
                project = zone.locator(".frontier-card").filter(
                    has=page.get_by_role("heading", name="发起独立聚落", exact=True))
                project.get_by_role("button", name="芦荡", exact=True).click()
                zone.locator(".frontier-road-marker").filter(has_text="芦荡商路").click()
                card = zone.locator(".frontier-road-card")
                offer = card.locator(".frontier-row").filter(has_text="粮袋 → 芦荡营")
                offer.get_by_role("spinbutton").fill("2")
                offer.get_by_role("button", name="安排货车").click()
                card.get_by_text("你的货车在途", exact=False).wait_for()
                for _ in range(3):
                    card.get_by_role("button", name="推进一班").click()
                card.get_by_text("河湾 ↔ 芦荡营 · 累计交割 1 趟", exact=True).wait_for()
                card.get_by_role("button", name="前往芦荡营 · 1 班").click()
                zone.get_by_role("button", name="芦荡营", exact=True).click()
                district = zone.locator(".frontier-settlement")
                district.get_by_text("进口 1 趟", exact=True).wait_for()
                district.get_by_text("出口 0 趟", exact=True).wait_for()
                district.get_by_role("button", name="到市集买卖").click()
                zone.get_by_text("芦荡营执事的柜台", exact=True).wait_for()
                assert not errors
    finally:
        server.close()
        thread.join(timeout=5)


def test_new_town_keeps_food_before_spending_grain_on_a_treaty(village):
    from sim2.platform.frontier import diplomacy
    from sim2.platform.frontier.world import build, found, settle_towns

    game = Frontier(village.platform, "hero")
    parent = game.data["towns"]["riverbank"]
    parent["stock"].update(plank=10, stone=4, ration=2)
    build(game, parent, parent, "warehouse", "reed", "scout")
    found(game, parent, parent, "reed", "scout")
    town = game.data["towns"]["camp-reed"]
    assert {row["other"] for row in diplomacy.options(game, "camp-reed")} == {"riverbank"}
    with pytest.raises(FrontierConflict, match="本季口粮"):
        diplomacy.negotiate(game, "camp-reed", town["leader"], town, "joint_guard/riverbank")
    assert town["stock"]["grain"] == 6 and town["cash"] == 6
    town["stock"]["grain"] = 10
    diplomacy.negotiate(game, "camp-reed", town["leader"], town, "joint_guard/riverbank")
    assert town["stock"]["grain"] == 8
    assert town["labor"] == ["guard"]
    settle_towns(game)
    assert town["stock"]["grain"] == 7
    assert game.data["shops"][town["settlement"]["market"]]["stock"]["log"] == 3


def prepare_route_procurement(service):
    from sim2.platform.frontier.world import build, found

    game = Frontier(service.platform, "hero")
    player = game.actor
    player["cash"] = 24
    town = game.data["towns"]["riverbank"]
    town["cash"] = 50
    town["stock"].update(plank=10, stone=4, ration=2)
    build(game, town, town, "warehouse", "reed", "scout")
    found(game, town, town, "reed", "scout")
    town["stock"]["log"] = 0
    district = game.data["towns"]["camp-reed"]["settlement"]
    game.data["shops"][district["market"]]["stock"]["log"] = 4
    game.data["road_receipts"] = {district["road"]: {"actor:hero": 3}}
    return game, district


def test_funded_roadwork_order_is_a_real_freight_job(village):
    from sim2.platform.frontier import roadworks

    game, district = prepare_route_procurement(village)
    road_id = district["road"]
    cash = frontier_cash(game.data)
    roadworks.season(game)
    order = game.data["roadwork_orders"][road_id]
    assert order["cash"] == 15 and order["wages"]["cash"] == 2 and order["status"] == "open"
    paid = game.command("town", "camp-reed", game.revision)
    assert paid["roadworks"][road_id]["active"] is False
    quote, = [row for row in paid["routes"] if row.get("work_order")]
    assert quote["origin"] == "camp-reed" and quote["bid"] == 5 and quote["min_units"] == 3
    with pytest.raises(FrontierConflict, match="货量"):
        cmd(village, "freight_dispatch", quote["id"], 2)
    with pytest.raises(FrontierConflict, match="已.*修路运单"):
        cmd(village, "repair_road", road_id)
    sent = cmd(village, "freight_dispatch", quote["id"], 3)
    assert sent["roadworks"][road_id]["order"]["status"] == "transit"
    assert sent["roadworks"][road_id]["active"] is False
    assert sent["shops"][district["market"]]["cash"] == paid["shops"][district["market"]]["cash"] + 9
    assert not any(row.get("work_order") for row in sent["routes"])
    finished = cmd(village, "watch", quantity=quote["turns"])
    assert finished["roadworks"][road_id]["order"] is None
    assert finished["roadworks"][road_id]["active"]
    assert finished["roadworks"][road_id]["remaining"] == 3
    assert finished["shipments"][-1]["net"] == 4
    assert finished["actor"]["cash"] == paid["actor"]["cash"] + 4
    assert any(row["kind"] == "road_repaired" and row["goods"] == {"log": 3} for row in finished["history"])
    assert all(row["maintained"] and row["turns"] == 2 for row in finished["routes"] if row["road"] == road_id)
    assert frontier_cash(Frontier(village.platform, "hero").data) == cash


def test_expired_roadwork_order_refunds_both_escrows(village):
    from sim2.platform.frontier import roadworks

    game, district = prepare_route_procurement(village)
    road_id = district["road"]
    town = game.data["towns"]["riverbank"]
    absent = town["cash"]
    cash = frontier_cash(game.data)
    roadworks.season(game)
    assert town["cash"] == absent - 17
    game.data["turn"] = roadworks.orders(game)[road_id]["due"]
    assert not any(row.get("work_order") for row in game.view()["routes"])
    roadworks.expire(game)
    assert not roadworks.orders(game)
    assert not roadworks.active(game, road_id)
    assert town["cash"] == absent
    assert game.events[-1]["kind"] == "roadwork_expired"
    assert frontier_cash(game.data) == cash


def test_cargo_forecast_scores_mixed_batches_and_counter_reservations(village):
    from sim2.platform.frontier.economy import give

    game = Frontier(village.platform, "hero")
    game.actor["cash"] = 20
    meat = game.data["shops"]["cook"]
    give(meat, {"meat": 1}, game.cfg["supplies"], 0)
    give(meat, {"meat": 2}, game.cfg["supplies"], 3)
    route_id = "cook/hearth/meat"
    selection = next(row for row in game.view()["routes"] if row["id"] == route_id)
    assert selection["forecast"] == [0, 0, 1, 2]
    game.command("freight_dispatch", route_id, game.revision, 3)
    at_counter = cmd(village, "town", "hearth")
    assert at_counter["shops"]["hearth"]["quotes"]["meat"] == (3, 1)
    prepare_actor_stock(village, {"meat": 2})
    with pytest.raises(FrontierConflict, match="余额或需求"):
        cmd(village, "sell", "hearth/meat", 2)
    arrived = cmd(village, "watch", quantity=2)
    trip = arrived["shipments"][-1]
    assert trip["delivered"] == 2 and trip["net"] == -1
    assert arrived["shops"]["hearth"]["quotes"]["meat"] == (3, 2)


def test_web_public_works_show_whole_load_deadline_and_wait_action(tmp_path):
    from shutil import which

    from sim2.platform.frontier import roadworks

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    server = ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.control.enter_player("hero", "hunter", "承运人")["status"] == "accepted"
        game, _ = prepare_route_procurement(server.control)
        roadworks.season(game)
        game.command("town", "camp-reed", game.revision)
        with playwright.sync_playwright() as browser_api:
            executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
            if not Path(executable).exists():
                pytest.skip("Chromium is required for frontier UI coverage")
            with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                page.get_by_role("button", name="继续 承运人").click()
                zone = page.locator("#frontier-game")
                zone.get_by_role("button", name="Agent 自动").click()
                zone.locator(".frontier-road-marker").filter(has_text="芦荡商路").click()
                card = zone.locator(".frontier-road-card")
                offer = card.locator(".frontier-row").filter(has_text="修路采购")
                assert offer.get_by_role("spinbutton").input_value() == "3"
                offer.get_by_text("整车交付 3 件 · 第 9 班截止", exact=True).wait_for()
                offer.get_by_text("先付 11 金 · 足额签收后净得 4 金", exact=True).wait_for()
                offer.get_by_role("button", name="安排货车").click()
                card.get_by_role("button", name="等候货车 · 推进 3 班").click()
                card.get_by_text("道路已修整 · 第 13 班到期 · 货车快一班", exact=True).wait_for()
                assert not errors
    finally:
        server.close()
        thread.join(timeout=5)


def test_construction_job_pays_for_actual_planks_and_reserves_them(village):
    import json

    from sim2.platform.frontier import construction

    class Resident:
        def complete_json(self, *, system, context):
            request = json.loads(context)
            facts = request["facts"]
            assert request["task"] == "construction_job"
            assert request["resident_profile"]["occupation"] == "工匠"
            assert request["current_needs"]["business_cash"] == 22
            assert "食物、健康和安全" in system
            assert facts["payment_secured"]
            assert facts["jobs"]["make/plank"] == {
                "item": "plank", "kind": "make", "worker": "smith", "inputs": {"log": 2}, "units": 6, "net_pay": 4,
            }
            return {"choice": "make/plank"}

    game = Frontier(village.platform, providers={"agent_decision": Resident()})
    town = game.data["towns"]["riverbank"]
    smith = game.data["shops"]["smith"]
    town["stock"].update(plank=0, ration=2, stone=2)
    cash = frontier_cash(game.data)
    construction.start(game, "riverbank", "warehouse", "reed")
    game.data["turn"] = 3
    construction.advance(game)
    plan = town["construction"]
    assert plan["stock"] == {"plank": 6, "stone": 2, "ration": 2}
    assert town["stock"]["plank"] == 0 and town["stock"]["log"] == 6
    assert smith["cash"] == 26 and town["cash"] == 34
    assert not game.data["regions"]["reed"]["camp"]
    assert frontier_cash(game.data) == cash
    construction.advance(game)
    assert game.data["regions"]["reed"]["camp"] and "construction" not in town
    assert any(event["kind"] == "construction_work" and event["paid"] == 4 for event in game.events)
    assert frontier_cash(game.data) == cash


def test_hunter_with_no_cash_can_ship_durable_loot_and_collect_net(village):
    from sim2.platform.frontier import freight

    game = Frontier(village.platform, "hero")
    player = game.actor
    player.update(cash=0, stock={"hide": 3, "meat": 1})
    cash = frontier_cash(game.data)
    routes = game.view()["consignments"]
    assert routes and all(route["item"] != "meat" for route in routes)
    route = next(row for row in routes if row["dest"] == "ridge" and row["item"] == "hide")
    buyer = game.data["shops"]["ridge"]
    available = buyer["cash"]
    result = game.command("freight_consignment", route["id"], game.revision, 3)
    assert result["actor"]["cash"] == 0 and result["actor"]["stock"]["hide"] == 0
    assert not result["consignments"]
    game = Frontier(village.platform, "hero")
    assert game.data["shops"]["ridge"]["cash"] == available - 3 * route["bid"]
    assert frontier_cash(game.data) == cash
    game.data["turn"] += route["turns"] - 1
    freight.advance(game)
    assert game.actor["cash"] == 0
    game.data["turn"] += 1
    freight.advance(game)
    assert game.actor["cash"] == 3 * route["bid"] - route["fee"]
    assert game.data["shops"]["ridge"]["stock"]["hide"] == 3
    assert frontier_cash(game.data) == cash


def test_late_hunt_ranks_change_fight_telegraphs_and_equipment(village):
    from sim2.platform.frontier import combat
    from sim2.platform.frontier.progression import improve_gear

    game = Frontier(village.platform, "hero")
    raw = {"name": "旧盐阶", "biome": "salt", "town": "riverbank", "cost": 3}
    for key in ("wild-36", "wild-84"):
        game.data["regions"][key] = game.region(raw)
    early = game.hunting_ground("wild-36")
    late = game.hunting_ground("wild-84")
    assert late["hp"] > early["hp"] > game.data["regions"]["wild-36"]["hp"]
    assert late["pattern"] != early["pattern"]
    assert game.hunting_ground("wild-84", fight={})["hp"] == game.data["regions"]["wild-84"]["hp"]
    actor = game.actor
    fight = combat.begin("wild-84", late, actor)
    fight["beat"] = late["pattern"].index("rush")
    gear = {"grade": 5, "damage": 6, "durability": 16, "trait": "breaker"}
    standing = fight.copy()
    combat.step(late, gear, 16, standing, "probe")
    assert standing["health"] == 1
    combat.step(late, gear, 16, fight, "sidestep")
    assert fight["focus"] == 2 and fight["health"] == 6 and combat.phase(late, fight) == "exposed"
    assert "5 点伤害" in combat.hint(late, "rush")
    improve_gear(game.cfg, gear, 84)
    upgraded = gear.copy()
    improve_gear(game.cfg, gear, 84)
    assert gear == upgraded and gear["damage"] > 6


def test_worker_driven_construction_founds_a_town_without_a_player(village):
    game = Frontier(village.platform)
    opening_cash = frontier_cash(game.data)
    observations = []
    for turn in range(1, 181):
        game = Frontier(village.platform)
        game.now = turn * game.cfg["cadence"]
        game.command("", "", game.revision, scheduled=True)
        observations.extend(game.events)
        if len(game.data["towns"]) > 3:
            break
    founded = [town for town in game.data["towns"].values() if town.get("settlement")]
    assert len(founded) == 1 and founded[0]["households"] == 2
    assert founded[0]["settlement"]["road"] in game.data["local_roads"]
    assert any(row["kind"] == "construction_work" and row["goods"] == {"plank": 6} for row in observations)
    assert any(row["kind"] == "construction_delivery" and row["goods"].get("stone") for row in observations)
    assert {"director", "god", "agent_decision", "story"} <= {
        row["role"] for row in observations if row.get("project") or row["kind"] == "construction_work"}
    issued = sum(row.get("issued", 0) for row in observations
                 if row["kind"] in {"recycling_sale", "workshop_clearance", "merchant_surplus"})
    assert frontier_cash(game.data) - opening_cash == issued
    assert sum(room["issued"] for room in game.data.get("recycling", {}).values()) == issued


def test_hunter_gear_quote_uses_cash_after_provisions(village):
    import json

    from sim2.platform.frontier.world import run_hunter

    class Hunter:
        def complete_json(self, *, system, context):
            facts = json.loads(context)["facts"]
            assert not any(option.startswith("buy/") for option in facts["options"])
            return {"choice": "rest"}

    game = Frontier(village.platform, providers={"agent_decision": Hunter()})
    actor = game.data["actors"]["field_hunter"]
    actor["cash"] = game.data["gear"]["bell"]["price"] + 4
    actor["stock"]["ration"] = 0
    before = frontier_cash(game.data)
    run_hunter(game)
    assert actor["stock"]["ration"] == 3
    assert actor["cash"] < game.data["gear"]["bell"]["price"]
    assert frontier_cash(game.data) == before


def test_expiring_survey_cannot_be_accepted_if_travel_takes_until_deadline(village):
    from sim2.platform.frontier import commissions

    game = Frontier(village.platform, "hero")
    assert commissions.publish(game, "riverbank", "exploration")
    row = commissions.work_board(game)[0]
    row.update(target="reed", kind="survey", due=game.data["turn"] + 1)
    player_row = game.view()["commissions"][0]
    assert player_row["acceptance"]["earliest_turn"] == row["due"] + 1
    assert "届时委托已截止" in player_row["acceptance"]["blocked"]
    before = frontier_cash(game.data)
    with pytest.raises(FrontierConflict, match="届时委托已截止"):
        game.command("commission_accept", row["id"], game.revision)
    assert row["status"] == "open" and frontier_cash(game.data) == before
    row["due"] += 2
    taken = game.command("commission_accept", row["id"], game.revision)
    assert taken["commissions"][0]["status"] == "accepted"
    cmd(village, "travel", "reed")
    cmd(village, "field_survey")
    cmd(village, "return")
    paid = cmd(village, "commission_claim", row["id"])
    assert paid["commissions"][0]["status"] == "completed"


def test_director_sees_proven_hunt_and_survey_after_two_deferrals(village):
    import json

    from sim2.platform.frontier.world import develop

    class Director:
        def complete_json(self, *, system, context):
            request = json.loads(context)
            facts = request["facts"]
            review = facts["discovery_review"]
            assert review["sites"]["mist"]["player_survey"] == 1
            assert review["sites"]["mist"]["victory"] == 1
            assert review["consecutive_deferrals"] == 2
            assert review["must_open"] and "observe" not in facts["options"]
            assert set(facts["candidates"]) == set(facts["options"])
            assert facts["candidates"]["high"]["hazard_hp"] > facts["candidates"]["salt"]["hazard_hp"]
            assert "使用" in request["objective"] and "实际采用" in request["completion_evidence"]
            return {"choice": "high", "text": "雾井已完成勘察和猎获，沿高地拓展。"}

    game = Frontier(village.platform, "hero", {"director": Director()})
    game.data.update(turn=18, prospects=3)
    game.data["history"].extend([
        {"id": 1, "kind": "player_survey", "role": "", "actor": "hero", "region": "mist", "turn": 5, "text": "勘察"},
        {"id": 2, "kind": "victory", "role": "", "actor": "hero", "region": "mist", "turn": 5, "text": "猎获"},
        {"id": 3, "kind": "agenda", "role": "director", "actor": "steward", "turn": 6, "text": "延后"},
        {"id": 4, "kind": "agenda", "role": "director", "actor": "steward", "turn": 12, "text": "延后"},
    ])
    develop(game)
    assert game.data["regions"]["wild-1"]["biome"] == "high"
    assert game.data["prospects"] == 2
    assert {"director", "god", "story"} <= {event["role"] for event in game.events}


def test_independent_shop_decisions_overlap_then_apply_in_stable_order(village):
    import json
    from threading import Barrier

    from sim2.platform.frontier.world import run_market

    class Resident:
        def __init__(self):
            self.both = Barrier(2, timeout=2)

        def complete_json(self, *, system, context):
            resident = json.loads(context)
            assert resident["task"] == "production"
            self.both.wait()
            return {"choice": {"cook": "ration", "smith": "plank"}[resident["resident_profile"]["id"]]}

    game = Frontier(village.platform, providers={"agent_decision": Resident()})
    cook, smith = game.data["shops"]["cook"], game.data["shops"]["smith"]
    cook["stock"]["ration"] = 0
    smith["stock"].update(log=2, plank=0)
    cash = frontier_cash(game.data)
    run_market(game)
    assert [row[0] for row in game.audit] == ["cook", "smith"]
    assert [row[-2] for row in game.audit] == ["ok", "ok"]
    assert cook["stock"]["ration"] == 2 and smith["stock"]["plank"] == 6
    assert frontier_cash(game.data) == cash


@pytest.mark.parametrize(("soup_price", "selected"), [(2, "ration"), (9, "soup")])
def test_production_decision_has_configured_goal_and_reacts_to_batch_margin(village, soup_price, selected):
    import json

    from sim2.platform.frontier.world import run_market

    class Resident:
        def complete_json(self, *, system, context):
            turn = json.loads(context)
            assert "紧缺品" in turn["objective"] and "实际收入" in turn["completion_evidence"]
            market = turn["facts"]["market"]
            assert market["soup"]["retail_price_each"] == soup_price
            assert market["soup"]["recent_units_sold"] == 1 and market["soup"]["recent_revenue"] == 3
            return {"choice": max(market, key=lambda item: market[item]["margin_if_entire_batch_sells"])}

    game = Frontier(village.platform, "hero", {"agent_decision": Resident()})
    game.cfg["supplies"]["soup"]["price"] = soup_price
    game.data["recipes"] = {key: game.data["recipes"][key] for key in ("soup", "ration")}
    shop = game.data["shops"]["cook"]
    shop["stock"].update(soup=0, ration=0, grain=4, meat=4)
    game.data["history"].append({"id": 1, "turn": 0, "actor": "hero", "kind": "trade", "text": "实付三金",
                                 "vendor": "cook", "direction": "buy", "goods": {"soup": 1}, "amount": 3})
    run_market(game, {"smith"})
    assert game.audit[0][-2] == "ok"
    receipt, = [row for row in game.events if row["kind"] == "production"]
    assert receipt["goods"] == {selected: game.data["recipes"][selected]["yield"]}
    assert receipt["inventory_after"][selected] == shop["stock"][selected]


def test_frontier_story_cites_real_events_and_carries_a_playable_followup(village):
    import json

    class Story:
        def __init__(self):
            self.chapters = []

        def complete_json(self, *, system, context):
            turn = json.loads(context)
            self.chapters.append(turn)
            return {"choice": "naturalist", "followup": "recipe", "source_refs": ["region", "research"],
                    "note": "沿风走，别惊动岩影。"}

    story = Story()
    for _ in range(2):
        game = Frontier(village.platform, "hero", {"story": story})
        result = game.command("watch", "", game.revision, 6)
    discovery = [turn for turn in story.chapters if turn["task"] == "chronicle"]
    first, second = [row for row in result["history"] if row["kind"] == "chronicle"]
    assert discovery[0]["facts"]["previous_chapter"] is None
    assert discovery[1]["facts"]["previous_chapter"]["id"] == first["id"] == second["previous_chapter_id"]
    assert {"region", "research"} <= set(discovery[1]["facts"]["source_refs"])
    assert second["note"] == "沿风走，别惊动岩影。" and second["followup_item"] in result["recipes"]
    assert {row["kind"] for row in result["history"] if row["id"] in second["source_event_ids"]} == {"region", "research", "agenda"}


def test_story_cannot_link_a_followup_without_its_receipt(village):
    class Story:
        def complete_json(self, *, system, context):
            return {"choice": "naturalist", "followup": "recipe", "source_refs": ["region"], "note": "看这里。"}

    game = Frontier(village.platform, "hero", {"story": Story()})
    result = game.command("watch", "", game.revision, 6)
    chapter, = [row for row in result["history"] if row["kind"] == "chronicle"]
    assert not chapter["note"] and chapter["followup_item"] is None
    assert any(call.task == "chronicle" and call.status == "invalid" for call in game.audit)


def test_frontier_agent_resource_projection_comes_from_the_package(village):
    from sim2.platform.frontier.agent_context import resident_needs
    from sim2.world.frontier_config import frontier_errors

    game = Frontier(village.platform, "hero")
    hunter = game.cfg["roles"]["hunter"]
    game.data["actors"][hunter]["stock"].update(ration=3, meat=2)
    assert resident_needs(game, hunter)["provisions"] == {"ration": 3, "jerky": 0}
    game.agent_observation["personal_supply"] = ["meat"]
    assert resident_needs(game, hunter)["provisions"] == {"meat": 2}
    game.agent_observation["personal_supply"] = ["missing_item"]
    errors = frontier_errors(game.cfg, set(game.data["towns"]), set(game.people))
    assert "frontier agent_observation.personal_supply must list known supplies" in errors


def test_reflection_does_not_read_sales_from_before_the_production_receipt(village):
    from sim2.platform.frontier.agent_context import recent_retail

    game = Frontier(village.platform, "hero")
    game.data["history"] = [{"id": event, "turn": 0, "vendor": "cook", "direction": "buy", "goods": {"soup": 1}, "amount": 3}
                            for event in (3, 5)]
    sale, = recent_retail(game, "cook", {"soup"}, since=0, after_receipt=4)
    assert sale["id"] == 5


def test_web_wood_recipe_and_navigation_during_settlement(tmp_path):
    from shutil import which

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    server = ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.control.enter_player("hero", "hunter", "河湾猎人")["status"] == "accepted"
        game = Frontier(server.control.platform, "hero")
        game.actor["stock"]["log"] = 2
        game.command("talk", "smith", game.revision)
        with playwright.sync_playwright() as browser_api:
            executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
            if not Path(executable).exists():
                pytest.skip("Chromium is required for frontier UI coverage")
            with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                waiting = []
                page.route("**/api/v1/player/*/frontier",
                           lambda route: waiting.append(route) if route.request.method == "POST" else route.continue_())
                page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                page.get_by_role("button", name="继续 河湾猎人").click()
                zone = page.locator("#frontier-game")
                zone.get_by_role("button", name="Agent 自动").click()
                zone.get_by_role("button", name="商铺", exact=True).click()
                zone.get_by_role("combobox", name="查找制作图样").select_option("plank")
                zone.get_by_text("木板 × 6 · 原木 × 2 · 工钱 4 金", exact=True).wait_for()
                craft = zone.get_by_role("button", name="委托制作", exact=True)
                craft.click()
                assert craft.is_disabled()
                zone.get_by_role("button", name="装备与行囊", exact=True).click()
                zone.get_by_text("原木 × 2", exact=True).wait_for()
                zone.get_by_text("正在结算，可先查看行囊或世界动向。", exact=True).wait_for()
                assert len(waiting) == 1
                waiting.pop().continue_()
                zone.get_by_text("木板 × 6", exact=True).wait_for()
                zone.get_by_text("金币 4", exact=True).wait_for()
                assert zone.get_by_text("原木 × 2", exact=True).count() == 0
    finally:
        server.close()
        thread.join(timeout=5)


def test_web_town_recipe_picker_stays_after_selection_and_craft(tmp_path):
    from shutil import which

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    server = ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.control.enter_player("hero", "hunter", "河湾猎人")["status"] == "accepted"
        game = Frontier(server.control.platform, "hero")
        game.actor["stock"]["log"] = 4
        game.command("talk", "smith", game.revision)
        with playwright.sync_playwright() as browser_api:
            executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
            if not Path(executable).exists():
                pytest.skip("Chromium is required for frontier UI coverage")
            with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                page.get_by_role("button", name="继续 河湾猎人").click()
                zone = page.locator("#frontier-game")
                zone.get_by_role("button", name="Agent 自动").click()
                zone.get_by_role("button", name="营地与城镇", exact=True).click()
                picker = zone.get_by_role("combobox", name="查找制作图样")
                picker.select_option("plank")
                assert picker.input_value(timeout=1500) == "plank"
                craft = zone.get_by_role("button", name="委托制作", exact=True)
                for cash in (4, 0):
                    craft.click()
                    zone.get_by_text(f"金币 {cash}", exact=True).wait_for()
                    assert picker.input_value() == "plank"
                picker.select_option("ration")
                assert picker.input_value() == "ration"
                zone.get_by_text("干粮 × 2 · 粮袋 × 2 · 工钱 1 金", exact=True).wait_for()
                picker.select_option("")
                assert picker.input_value() == ""
                assert craft.count() > 1
    finally:
        server.close()
        thread.join(timeout=5)


def test_tent_recovers_health_in_the_field_and_keeps_the_item(village):
    game = Frontier(village.platform, "hero")
    player = game.actor
    player.update(health=3, stock={"film": 2, "plank": 2, "ration": 1})
    made = game.command("craft", "tent", game.revision)
    assert made["actor"]["stock"]["tent"] == 1 and made["actor"]["cash"] == 4

    with pytest.raises(FrontierConflict, match="在镇上"):
        cmd(village, "camp_rest", "tent")
    field = cmd(village, "travel", "reed")
    with pytest.raises(FrontierConflict, match="露营装备"):
        cmd(village, "camp_rest", "ration")
    waited = cmd(village, "wait")
    assert waited["actor"]["health"] == 3
    first = cmd(village, "camp_rest", "tent")
    assert first["turn"] == field["turn"] + 2 and first["actor"]["health"] == 5
    assert first["actor"]["stock"]["tent"] == first["actor"]["stock"]["ration"] == 1
    assert first["actor"]["region"] == "reed" and not first["regions"]["reed"]["camp"]
    second = cmd(village, "camp_rest", "tent")
    assert second["actor"]["health"] == 6 and second["actor"]["stock"]["tent"] == 1
    assert second["history"][-1]["recovery"] == 1
    with pytest.raises(FrontierConflict, match="生命已满"):
        cmd(village, "camp_rest", "tent")
    battle = cmd(village, "hunt")
    with pytest.raises(FrontierConflict, match="先完成遭遇"):
        cmd(village, "camp_rest", "tent")
    assert Frontier(village.platform, "hero").revision == battle["revision"]


def test_web_tent_has_consistent_item_details_and_can_be_used(tmp_path):
    from shutil import which

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    server = ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.control.enter_player("hero", "hunter", "河湾猎人")["status"] == "accepted"
        game = Frontier(server.control.platform, "hero")
        game.actor.update(health=2, stock={"film": 2, "plank": 2, "ration": 1})
        game.data["shops"]["smith"]["stock"]["tent"] = 1
        game.command("talk", "smith", game.revision)
        with playwright.sync_playwright() as browser_api:
            executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
            if not Path(executable).exists():
                pytest.skip("Chromium is required for frontier UI coverage")
            with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                page.get_by_role("button", name="继续 河湾猎人").click()
                zone = page.locator("#frontier-game")
                zone.get_by_role("button", name="Agent 自动").click()
                zone.get_by_role("button", name="商铺", exact=True).click()
                usage = "野外脱战后可扎营，花 1 班回复 2 点生命，装备可重复使用"
                shop_row = zone.locator(".frontier-row").filter(has_text="售 防潮营帐")
                shop_row.get_by_text(usage, exact=True).wait_for()
                zone.get_by_role("combobox", name="查找制作图样").select_option("tent")
                zone.get_by_text(usage, exact=True).wait_for()
                zone.get_by_role("button", name="委托制作", exact=True).click()
                zone.get_by_text("金币 4", exact=True).wait_for()
                zone.get_by_role("button", name="装备与行囊", exact=True).click()
                tent = zone.locator(".frontier-row").filter(has_text="防潮营帐 × 1")
                tent.get_by_text(usage, exact=True).wait_for()
                zone.get_by_role("button", name="出镇循迹", exact=False).click()
                hud = zone.locator(".frontier-hud")
                hud.get_by_role("button", name="扎营休整 · 回 2 生命", exact=True).click()
                hud.get_by_text("生命 4/6", exact=True).wait_for()
                zone.get_by_role("button", name="装备与行囊", exact=True).click()
                tent.get_by_text("防潮营帐 × 1", exact=True).wait_for()
    finally:
        server.close()
        thread.join(timeout=5)


def test_essential_stocks_recover_using_real_grain_logs_and_work(village):
    from sim2.platform.frontier import basic_stock

    game = Frontier(village.platform, "hero")
    player_cash = game.actor["cash"]
    d = game.data
    d["turn"] = game.cfg["basic_stock"]["from_turn"]
    town = d["towns"]["riverbank"]
    cook, smith, ridge = (d["shops"][vendor] for vendor in ("cook", "smith", "ridge"))
    town["stock"].update(grain=34, log=8, plank=1)
    cook["stock"].update(grain=0, ration=0)
    cook["cash"] = 3
    smith["stock"].update(log=0, plank=0)
    smith["cash"] = 2
    ridge["stock"].update(grain=8, stone=1, log=6)
    cash = frontier_cash(d)
    assert {"cook", "smith", "ridge"} <= basic_stock.refill(game)
    assert cook["stock"]["ration"] == 2 and town["stock"]["grain"] == 34
    assert basic_stock.retail_available(game, "cook", "ration") == 0
    assert smith["stock"]["plank"] == 3 and town["stock"]["plank"] == 4 and town["stock"]["log"] == 6
    assert ridge["stock"]["stone"] == 4 and ridge["stock"]["grain"] == 7
    assert frontier_cash(d) == cash
    game.command("buy", "cook/ration", game.revision, 2)
    reopened = Frontier(village.platform, "hero")
    assert reopened.actor["stock"]["ration"] == 3
    assert reopened.actor["cash"] == player_cash - 4
    assert reopened.data["shops"]["cook"]["cash"] == 5
    assert frontier_cash(reopened.data) == cash


def test_woodworking_replenishes_the_first_seasons_before_public_construction(village):
    opening = Frontier(village.platform)
    initial_cash = frontier_cash(opening.data)
    for shift in range(1, 43):
        game = Frontier(village.platform)
        game.now = shift * game.cfg["cadence"]
        game.command("", "", game.revision, scheduled=True)
        assert game.data["shops"]["smith"]["stock"]["plank"] > 0, shift
    assert any(row["kind"] == "basic_restock" and row.get("goods", {}).get("plank") and row["turn"] <= 14
               for row in game.data["history"])
    assert frontier_cash(game.data) - initial_cash == sum(
        room["issued"] for room in game.data.get("recycling", {}).values())


def test_gathering_can_repeat_after_an_explicit_wait_and_updates_the_receipt(village):
    view = cmd(village, "travel", "reed")
    initial = view["turn"]
    first = cmd(village, "forage")
    assert first["gathering"]["forage"] == {"item": "log", "wait": 1}
    assert first["actor"]["stock"]["log"] == 1 and first["turn"] == initial
    second = cmd(village, "forage", "wait")
    assert second["actor"]["stock"]["log"] == 2 and second["turn"] == initial + 1
    assert "行囊现有 2 件" in second["actor"]["last_move"]
    assert second["gathering"]["forage"]["wait"] == 1

    cmd(village, "return")
    cmd(village, "watch", quantity=6)
    site = cmd(village, "travel", "wild-1")
    assert site["gathering"]["gather_aroma"]["wait"] == 0
    ingredient = site["gathering"]["gather_aroma"]["item"]
    picked = cmd(village, "gather_aroma")
    assert picked["gathering"]["gather_aroma"]["wait"] == 3
    repeated = cmd(village, "gather_aroma", "wait")
    assert repeated["turn"] == picked["turn"] + 3
    assert repeated["actor"]["stock"][ingredient] == 2
    assert repeated["history"][-1]["goods"] == {ingredient: 1}
    assert "行囊现有 2 件" in repeated["actor"]["last_move"]


def test_web_gather_shows_stock_and_next_harvest(tmp_path):
    from shutil import which

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    server = ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.control.enter_player("hero", "hunter", "野地采集人")["status"] == "accepted"
        game = Frontier(server.control.platform, "hero")
        game.command("watch", "", game.revision, 6)
        game = Frontier(server.control.platform, "hero")
        view = game.command("travel", "wild-1", game.revision)
        material = view["gathering"]["gather_aroma"]["item"]
        label = view["supplies"][material]["name"]
        dish = view["supplies"]["dish-1"]["name"]
        with playwright.sync_playwright() as browser_api:
            executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
            if not Path(executable).exists():
                pytest.skip("Chromium is required for frontier UI coverage")
            with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                page.get_by_role("button", name="继续 野地采集人").click()
                zone = page.locator("#frontier-game")
                zone.get_by_role("button", name="Agent 自动").click()
                card = zone.locator(".frontier-card").filter(has=page.get_by_role("heading", name=label, exact=True))
                card.get_by_text(f"可制{dish}", exact=False).wait_for()
                card.get_by_role("button", name=f"采集{label}", exact=True).click()
                card.get_by_text("行囊现有 1 件", exact=True).wait_for()
                card.get_by_role("button", name=f"等 3 班再采{label}", exact=True).click()
                card.get_by_text("行囊现有 2 件", exact=True).wait_for()
                zone.locator(".frontier-report").get_by_text("行囊现有 2 件", exact=False).wait_for()
    finally:
        server.close()
        thread.join(timeout=5)


def test_field_grain_and_salt_have_separate_renewal_and_fund_cooking(village):
    game = Frontier(village.platform, "hero")
    for site in game.data["regions"].values():
        site.pop("harvest", None)  # Simulate a save created before these resources were configured.
    game.command("wait", "", game.revision)
    view = cmd(village, "travel", "reed")
    assert view["gathering"]["forage/grain"] == {"item": "grain", "wait": 0}
    first = cmd(village, "forage", "grain")
    assert first["actor"]["stock"]["grain"] == 1
    assert first["gathering"]["forage"]["wait"] == 0
    assert first["gathering"]["forage/grain"]["wait"] == 2
    second = cmd(village, "forage", "grain/wait")
    assert second["actor"]["stock"]["grain"] == 2 and second["turn"] == first["turn"] + 2
    cmd(village, "return")
    ration = cmd(village, "craft", "ration")
    assert ration["actor"]["stock"]["ration"] == 3
    mist = cmd(village, "travel", "mist")
    assert mist["gathering"]["forage/salt"] == {"item": "salt", "wait": 0}
    assert cmd(village, "forage", "salt")["actor"]["stock"]["salt"] == 1


def test_smith_buys_unequipped_weapon_with_real_gold_and_salvages_material(village):
    game = Frontier(village.platform, "hero")
    game.actor["stock"]["reed_blade"] = 1
    before = frontier_cash(game.data)
    assert "staff" not in game.view()["shops"]["smith"]["buyback"]
    with pytest.raises(FrontierConflict, match="先卸下"):
        game.command("sell", "smith/staff", game.revision)

    view = game.command("equip", "reed_blade", game.revision)
    assert view["shops"]["smith"]["buyback"]["staff"] == {"price": 1, "available": True, "salvage": "log"}
    with pytest.raises(FrontierConflict, match="先卸下"):
        cmd(village, "sell", "cook/staff")
    sold = cmd(village, "sell", "smith/staff")
    assert sold["actor"]["stock"]["staff"] == 0
    assert sold["actor"]["cash"] == 9 and sold["shops"]["smith"]["cash"] == 21
    assert sold["shops"]["smith"]["offers"]["log"][0] == 1
    assert "staff" not in sold["shops"]["smith"]["offers"]
    assert "staff" not in sold["actor"]["conditions"]
    assert frontier_cash(Frontier(village.platform, "hero").data) == before


def test_npc_hunter_upgrades_for_a_real_target_and_recycles_old_gear(village):
    import json

    from sim2.platform.frontier.world import run_hunter

    class Hunter:
        def complete_json(self, *, system, context):
            facts = json.loads(context)["facts"]
            if facts["equipment_review"]:
                assert facts["upgrades"]["buy/bell"]["new_hunts"] == ["雾井"]
                assert "hunt/reed" not in facts["options"]
                return {"choice": "buy/bell"}
            assert "hunt/mist" in facts["options"]
            return {"choice": "hunt/mist"}

    game = Frontier(village.platform, providers={"agent_decision": Hunter()})
    game.data["turn"] = 48
    hunter = game.data["actors"]["field_hunter"]
    hunter.update(cash=30, xp=64, stock={"ration": 3})
    game.data["towns"]["riverbank"]["cash"] -= 2
    game.data["commissions"] = [{
        "id": "local-survey", "kind": "survey", "lane": "exploration", "target": "reed", "town": "riverbank",
        "status": "open", "due": 60, "reward": 2, "reserve": 0, "account": "town", "sponsor": "scout",
    }]
    cash = frontier_cash(game.data)
    run_hunter(game)
    assert hunter["gear"] == "bell" and hunter["cash"] == 13
    assert hunter["stock"]["staff"] == 0
    assert game.data["shops"]["smith"]["stock"]["log"] == 1
    assert any(row["kind"] == "weapon_buyback" and row["actor"] == "field_hunter" for row in game.events)
    game.data["turn"] += 2
    run_hunter(game)
    assert hunter["journal"]["mist/victory"] == 1 and hunter["durability"] == 9
    assert hunter["cash"] > 13
    assert frontier_cash(game.data) == cash


def test_recycling_always_pays_for_stock_even_when_other_accounts_are_empty(village):
    game = Frontier(village.platform, "hero")
    game.actor.update(cash=0, stock={"reed_blade": 1, "hide": 3})
    game.data["shops"]["smith"]["cash"] = 0
    game.data["towns"]["riverbank"]["cash"] = 0
    game.command("equip", "reed_blade", game.revision)
    start = Frontier(village.platform, "hero")
    cash = frontier_cash(start.data)
    assert "recycling" not in start.data
    assert start.view()["recycling"]["quotes"]["staff"]["price"] == 1
    assert "reed_blade" not in start.view()["recycling"]["quotes"]

    sold = cmd(village, "recycle", "staff")
    assert sold["actor"]["cash"] == 1 and sold["actor"]["stock"]["staff"] == 0
    assert sold["recycling"]["offers"]["log"]["units"] == 1
    assert sold["towns"]["riverbank"]["cash"] == sold["shops"]["smith"]["cash"] == 0
    with pytest.raises(FrontierConflict, match="行囊"):
        cmd(village, "recycle", "staff")
    sold = cmd(village, "recycle", "hide", 3)
    assert sold["actor"]["cash"] == 4 and sold["actor"]["stock"]["hide"] == 0
    current = Frontier(village.platform, "hero")
    assert current.data["recycling"]["riverbank"]["issued"] == 4
    assert frontier_cash(current.data) - cash == 4
    bought = cmd(village, "buy_reclaimed", "log")
    assert bought["actor"]["cash"] == 1 and bought["actor"]["stock"]["log"] == 1
    assert bought["towns"]["riverbank"]["cash"] == 3
    assert frontier_cash(Frontier(village.platform, "hero").data) - cash == 4


def test_recycling_supplies_go_back_to_workshop_against_a_real_bid(village):
    from sim2.platform.frontier import recycling

    game = Frontier(village.platform, "hero")
    game.actor["stock"]["log"] = 4
    cash = frontier_cash(game.data)
    recycling.accept(game, game.actor, "log", 4)
    room = game.data["recycling"]["riverbank"]
    assert room["stock"]["log"] == 4
    game.data["turn"] = game.cfg["recycling"]["market_every"]
    recycling.circulate(game)
    assert game.data["shops"]["smith"]["stock"]["log"] == 3 and room["stock"]["log"] == 1
    assert game.data["shops"]["smith"]["cash"] == 13
    assert game.data["towns"]["riverbank"]["cash"] == 47
    assert frontier_cash(game.data) - cash == room["issued"] == 4


def test_regrown_resources_pay_at_the_recycling_station_on_each_trip(village):
    for trips in range(1, 3):
        cmd(village, "travel", "reed")
        gathered = cmd(village, "forage")
        repeated = cmd(village, "forage", "wait")
        assert repeated["turn"] == gathered["turn"] + 1
        assert repeated["actor"]["stock"]["log"] == 2
        before_sale = cmd(village, "return")["actor"]["cash"]
        sold = cmd(village, "recycle", "log", 2)
        assert sold["actor"]["stock"]["log"] == 0
        assert sold["actor"]["cash"] == before_sale + 2
        assert Frontier(village.platform, "hero").data["recycling"]["riverbank"]["issued"] == trips * 2


def test_hunted_population_recovers_after_selling_the_harvest(village):
    first_hunt(village)
    before_sale = Frontier(village.platform, "hero").view()
    sold = cmd(village, "recycle", "meat", 2)
    assert sold["actor"]["cash"] == before_sale["actor"]["cash"] + 2
    assert sold["actor"]["stock"]["meat"] == 0
    depleted = Frontier(village.platform, "hero").data["regions"]["reed"]
    assert depleted["capacity"] - depleted["population"] == 1
    cmd(village, "watch", quantity=2)
    recovered = Frontier(village.platform, "hero").data["regions"]["reed"]
    assert recovered["population"] == recovered["capacity"]


def test_workshop_exchanges_surplus_gear_for_cash_and_players_buy_it(village):
    from sim2.platform.frontier import recycling

    game = Frontier(village.platform, "hero")
    game.data["turn"] = 48
    game.actor["cash"] = 12
    smith = game.data["shops"]["smith"]
    smith.update(cash=0, stock={"bell": 1, "tide_bow": 2})
    town = game.data["towns"]["riverbank"]
    town["cash"] = 0
    cash = frontier_cash(game.data)
    recycling.clear_workshops(game)
    offer = game.view()["recycling"]["clearance"]["tide_bow"]
    assert offer == {"units": 1, "price": 11}
    assert smith["stock"] == {"bell": 1, "tide_bow": 1}
    assert smith["cash"] == 6 and town["cash"] == 0
    recycling.clear_workshops(game)
    assert game.data["recycling"]["riverbank"]["issued"] == 6
    bought = game.command("buy_clearance", "tide_bow", game.revision)
    assert bought["actor"]["cash"] == 1 and bought["actor"]["stock"]["tide_bow"] == 1
    assert bought["recycling"]["clearance"] == {} and bought["towns"]["riverbank"]["cash"] == 11
    assert frontier_cash(Frontier(village.platform, "hero").data) - cash == 6
    assert cmd(village, "equip", "tide_bow")["actor"]["durability"] == 10


def test_unsold_clearance_equipment_becomes_material(village):
    from sim2.platform.frontier import recycling

    game = Frontier(village.platform, "hero")
    game.data["turn"] = 48
    smith = game.data["shops"]["smith"]
    smith.update(cash=0, stock={"tide_bow": 2})
    recycling.clear_workshops(game)
    game.data["turn"] += game.cfg["recycling"]["workshops"]["salvage_after"]
    recycling.clear_workshops(game)
    station = game.view()["recycling"]
    assert station["clearance"] == {} and station["offers"]["plank"]["units"] == 1
    assert smith["stock"]["tide_bow"] == 1 and smith["cash"] == 6
    assert game.events[-1]["kind"] == "clearance_salvage"


def test_npc_can_choose_discounted_gear_with_its_actual_price(village):
    import json

    from sim2.platform.frontier import recycling
    from sim2.platform.frontier.world import run_hunter

    class Hunter:
        def complete_json(self, *, system, context):
            request = json.loads(context)
            upgrade = request["facts"]["upgrades"]["buy/tide_bow"]
            assert upgrade["counter"] == "recycling" and upgrade["price"] == 11
            return {"choice": "buy/tide_bow"}

    game = Frontier(village.platform, providers={"agent_decision": Hunter()})
    game.data["turn"] = 48
    game.data["shops"]["smith"].update(cash=0, stock={"tide_bow": 2})
    hunter = game.data["actors"]["field_hunter"]
    hunter.update(cash=15, stock={"ration": 3})
    recycling.clear_workshops(game)
    cash = frontier_cash(game.data)
    run_hunter(game)
    assert hunter["gear"] == "tide_bow" and hunter["cash"] == 5
    assert game.data["shops"]["smith"]["stock"]["tide_bow"] == 1
    assert recycling.workshop_offers(game, hunter["town"]) == {}
    assert any(row["kind"] == "clearance_purchase" and row["paid"] == 11 for row in game.events)
    assert frontier_cash(game.data) == cash


def test_cashless_food_and_raw_material_merchants_recover_with_real_goods(village):
    from sim2.platform.frontier import basic_stock, recycling

    game = Frontier(village.platform, "hero")
    game.data["turn"] = 48
    cook, hearth, ridge = (game.data["shops"][key] for key in ("cook", "hearth", "ridge"))
    cook.update(cash=0, stock={"ration": 6})
    hearth.update(cash=0, stock={"grain": 10})
    ridge.update(cash=0, stock={"log": 6})
    cash = frontier_cash(game.data)
    recycling.buy_merchant_surplus(game)
    assert (cook["cash"], hearth["cash"], ridge["cash"]) == (3, 2, 2)
    assert (cook["stock"]["ration"], hearth["stock"]["grain"], ridge["stock"]["log"]) == (3, 8, 4)
    assert frontier_cash(game.data) - cash == 7
    assert recycling.household_food(game, "riverbank", 2) == 2
    assert game.data["recycling"]["riverbank"]["stock"]["ration"] == 1
    assert "cook" in basic_stock.refill(game)
    assert cook["cash"] == 1 and cook["stock"]["ration"] == 5
    assert frontier_cash(game.data) - cash == 7


def test_cashless_field_crew_works_for_a_real_share_of_grain(village):
    from sim2.platform.frontier import basic_stock

    game = Frontier(village.platform, "hero")
    game.data["turn"] = 48
    town, ridge = game.data["towns"]["ridge"], game.data["shops"]["ridge"]
    ridge.update(cash=0, stock={"stone": 0, "log": 6})
    town["stock"]["grain"] = town["households"] * 3 + 1
    old_stone = town["stock"]["stone"]
    cash = frontier_cash(game.data)
    assert "ridge" in basic_stock.refill(game)
    assert town["stock"]["grain"] == town["households"] * 3
    assert town["stock"]["stone"] == old_stone + 1 and ridge["stock"]["stone"] == 2
    assert ridge["cash"] == 0 and frontier_cash(game.data) == cash


def test_web_recycling_station_pays_even_with_empty_workshop_purse(tmp_path):
    from shutil import which

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    server = ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.control.enter_player("hero", "hunter", "回收猎人")["status"] == "accepted"
        game = Frontier(server.control.platform, "hero")
        game.actor.update(cash=0)
        game.actor["stock"].update(reed_blade=1, hide=2)
        game.data["shops"]["smith"]["cash"] = 0
        game.command("equip", "reed_blade", game.revision)
        with playwright.sync_playwright() as browser_api:
            executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
            if not Path(executable).exists():
                pytest.skip("Chromium is required for frontier UI coverage")
            with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                page.get_by_role("button", name="继续 回收猎人").click()
                zone = page.locator("#frontier-game")
                zone.get_by_role("button", name="Agent 自动").click()
                zone.get_by_role("button", name="商铺", exact=True).click()
                zone.get_by_role("button", name="去本镇回收站", exact=True).click()
                zone.get_by_role("heading", name="河湾回收站", exact=True).wait_for()
                zone.get_by_role("button", name="回收旧响杖 · 收 1 金", exact=True).click()
                zone.get_by_text("金币 1", exact=True).wait_for()
                zone.get_by_role("button", name="回收 2 件 · 收 2 金", exact=True).click()
                zone.get_by_text("金币 3", exact=True).wait_for()
                zone.get_by_role("heading", name="回收站现货", exact=True).wait_for()
                row = zone.locator(".frontier-row").filter(has_text="原木 × 1 · 3 金/件")
                row.get_by_role("button", name="购买", exact=True).click()
                zone.get_by_text("金币 0", exact=True).wait_for()
                zone.get_by_role("button", name="装备与行囊", exact=True).click()
                zone.get_by_text("原木 × 1", exact=True).wait_for()
    finally:
        server.close()
        thread.join(timeout=5)


def test_web_clearance_equipment_can_be_bought_and_equipped(tmp_path):
    from shutil import which

    from sim2.platform.frontier import recycling

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    server = ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.control.enter_player("hero", "hunter", "折价猎人")["status"] == "accepted"
        game = Frontier(server.control.platform, "hero")
        game.actor["cash"] = 12
        game.data["turn"] = 48
        game.data["shops"]["smith"].update(cash=0, stock={"tide_bow": 2})
        recycling.clear_workshops(game)
        game.command("watch", "", game.revision)
        with playwright.sync_playwright() as browser_api:
            executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
            if not Path(executable).exists():
                pytest.skip("Chromium is required for frontier UI coverage")
            with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                page.get_by_role("button", name="继续 折价猎人").click()
                zone = page.locator("#frontier-game")
                zone.get_by_role("button", name="Agent 自动").click()
                zone.get_by_role("button", name="商铺", exact=True).click()
                zone.get_by_role("button", name="去本镇回收站").click()
                zone.get_by_role("button", name="买入潮线弓 · 11 金").click()
                zone.get_by_text("金币 1", exact=True).wait_for()
                zone.get_by_role("heading", name="工坊折价装备").wait_for(state="detached")
                zone.get_by_role("button", name="装备与行囊", exact=True).click()
                zone.get_by_role("button", name="穿戴", exact=True).click()
                zone.get_by_text("旧响杖 × 1", exact=True).wait_for()
                assert server.control.frontier_view("hero")["actor"]["gear"] == "tide_bow"
    finally:
        server.close()
        thread.join(timeout=5)
