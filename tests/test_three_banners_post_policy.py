from contextlib import closing

import pytest
from worlds import world_path

from sim2.api.authoring import AuthoringService
from sim2.bridge.rts.competition import Competition
from sim2.bridge.rts.valley import valley_goal
from sim2.platform.instances.service import describe_config
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command
from sim2.world.rts.scenario import Scenario


PACKAGE = world_path("three_banners_tea_pass")
SIDE = "lantern"


@pytest.mark.parametrize(("priorities", "target", "march"), [(None, "W", 80), (["map_order"], "T", 220)])
def test_exported_map_changes_actual_guard_deployment(tmp_path, priorities, target, march):
    editor = AuthoringService()
    template = editor.open_package(PACKAGE, trusted=True)["template"]
    if priorities:
        template["scenario"]["valley"]["post_policy"]["priorities"] = priorities
    export = editor.export(template)
    assert export["status"] == "passed"
    for name, content in export["files"].items():
        (tmp_path / name).write_text(content, encoding="utf-8")
    assert describe_config(tmp_path)["counts"]["post_priorities"] == (1 if priorities else 5)
    scenario = Scenario.from_package(tmp_path, scoring="valley")
    save = tmp_path / "campaign.sqlite"
    with closing(Session(scenario, save)) as session:
        view = session.view(SIDE)
        plan = view["valley"]["post_plan"]
        assert (plan["secondary"], plan["march_seconds"], plan["main_from_home_seconds"]) == (target, march, 200)
        assert "draft" not in plan  # Previewing a future recruit cannot order a nonexistent unit.
        assert plan["reason"] == ("map_order" if priorities else "short_march")
        assert (plan["max_home_march_seconds"], plan["budget_reason"]) == (210, "one_order")
        assert valley_goal(view) == "defense"
        assert "post_plan" not in session.view(observer=True)["valley"]
        assert view["valley"]["defense"]["mabang"].keys() == {"qualified", "receipt"}
        session.set_clock(False)
        Competition(session).advance(480)
        units = session.view(SIDE)["units"]
        assert session.view(SIDE)["valley"]["post_plan"]["draft"] == {
            "object_id": "lantern:guard:2", "action": "guard", "parameters": {"target": target}}
        assert [(units[key]["node"], units[key]["stance"]) for key in ("lantern:guard:1", "lantern:guard:2")] == [
            ("F", "guard"), (target, "guard")]
        orders = [e.data for e in session.game.state.events if e.kind == "command.accepted" and e.data["faction"] == SIDE]
        assert sum(o["action"] == "camp_order" and o["parameters"]["order"] == "guards" for o in orders) == 1
        assert any(o["object"] == "lantern:guard:2" and o["action"] == "guard"
                   and o["parameters"]["target"] == target for o in orders)
    assert Replay.read(save).verify()["verified"]


def test_cut_roads_remove_unreachable_posts_and_reopening_restores_defense():
    scenario = Scenario.from_package(PACKAGE, scoring="valley")
    with closing(Session(scenario, None)) as session:
        def plan():
            return session.view(SIDE)["valley"]["post_plan"]
        # Isolate both secondary posts, while leaving L-M-F open to the main post.
        for road, spec in scenario.edges.items():
            if {"W", "T"}.intersection(spec.ends):
                session.set_road_obstruction(road, True)
        assert plan()["secondary"] == "" and plan()["march_seconds"] is None
        assert valley_goal(session.view(SIDE)) == "commerce"
        session.set_road_obstruction("L-W", False)
        assert (plan()["secondary"], plan()["march_seconds"], plan()["reason"]) == ("W", 80, "only_reachable")
        assert valley_goal(session.view(SIDE)) == "defense"


def test_recruitment_and_march_budget_follow_edited_map_costs():
    data = Scenario.from_package(PACKAGE, scoring="valley").model_dump()
    data["units"]["guard"]["cost"]["wood"] = 15
    data["valley"]["post_policy"]["one_order_home_march_seconds"] = 199
    with closing(Session(Scenario.model_validate(data), None)) as session:
        view = session.view(SIDE)
        assert valley_goal(view) == "commerce"
        assert view["units"]["lantern:worker:1"]["camp_orders"]["recommendations"]["staff_defense"] == ""


@pytest.mark.parametrize("priorities", [[], ["short_march", "short_march"], ["unseen_guard_count"]])
def test_editor_rejects_invalid_ranking(priorities):
    editor = AuthoringService()
    template = editor.open_package(PACKAGE, trusted=True)["template"]
    template["scenario"]["valley"]["post_policy"]["priorities"] = priorities
    assert editor.export(template)["status"] != "passed"


def test_ranking_uses_only_currently_visible_rival_guards():
    data = Scenario.from_package(PACKAGE, scoring="valley").model_dump()
    data["valley"]["post_policy"]["priorities"] = ["avoid_rivals", "map_order"]
    with closing(Session(Scenario.model_validate(data), None)) as session:
        # T is the first secondary in map order. A stone guard can reach it outside lantern's sight.
        session.set_clock(False)
        def deploy(side, unit_id, target, action):
            view = session.view(side)
            session.submit(side, "rules", Command(command_id=unit_id, controller_epoch=view["control"][side]["epoch"],
                action=action, object_id=unit_id, if_version=view["units"][unit_id]["version"], parameters={"target": target}))
        deploy("stone", "stone:guard:1", "T", "guard")
        session.advance(100)
        assert session.view("stone")["units"]["stone:guard:1"]["stance"] == "guard"
        hidden = session.view(SIDE)
        assert "T" not in hidden["visible_nodes"] and "stone:guard:1" not in hidden["units"]
        assert hidden["valley"]["post_plan"]["secondary"] == "T"
        deploy(SIDE, "lantern:worker:1", "W", "move")
        session.advance(85)
        seen = session.view(SIDE)
        assert "T" in seen["visible_nodes"] and seen["units"]["stone:guard:1"]["node"] == "T"
        assert seen["valley"]["post_plan"]["secondary"] == "W"
        assert seen["valley"]["post_plan"]["reason"] == "avoid_rivals"


def test_season_opening_shortage_keeps_distant_camp_in_trade_until_next_review(tmp_path):
    data = Scenario.from_package(PACKAGE, scoring="valley").model_dump()
    data["market"]["initial_food"] = 1
    data["valley"]["post_policy"]["renew_supply_after_deliveries"] = 1
    scenario = Scenario.model_validate(data)
    save = tmp_path / "shortage.sqlite"
    with closing(Session(scenario, save)) as session:
        opening = session.view(SIDE)
        assert opening["valley"]["post_plan"]["max_home_march_seconds"] == 180
        assert valley_goal(opening) == "commerce"
        runner = Competition(session)
        session.set_clock(False)
        runner.advance(960)
        assert session.view(SIDE)["valley"]["post_plan"]["opening_market_grain"] == 1
        book = runner.complete_season()
        at_close = session.view(SIDE)["market"]["grain"]
        session.next_season()
        second = session.view(SIDE)["valley"]["post_plan"]
        assert second["opening_market_grain"] == at_close
        assert book["standings"][SIDE]["delivered"] >= 1 and at_close >= scenario.market.food_per_order
        assert (second["max_home_march_seconds"], second["budget_reason"]) == (180, "renew_supply")
        assert valley_goal(session.view(SIDE)) == "commerce"
    assert Replay.read(save).verify()["verified"]


def test_market_budgets_reserve_long_marches_for_a_surplus():
    policy = Scenario.from_package(PACKAGE, scoring="valley").valley.post_policy
    assert policy.home_budget(1, 2, 0) == (180, "short_supply")
    assert policy.home_budget(2, 2, 0) == (210, "one_order")
    assert policy.home_budget(3, 2, 0) == (240, "normal")
    assert policy.home_budget(3, 2, 1) == (180, "renew_supply")


def test_single_order_tier_can_be_authored_without_a_short_supply_tier():
    data = Scenario.from_package(PACKAGE, scoring="valley").model_dump()
    policy = data["valley"]["post_policy"]
    del policy["short_supply_home_march_seconds"], policy["renew_supply_after_deliveries"]
    with closing(Session(Scenario.model_validate(data), None)) as session:
        plan = session.view(SIDE)["valley"]["post_plan"]
        assert plan["opening_market_grain"] == 2
        assert (plan["budget_reason"], plan["max_home_march_seconds"]) == ("one_order", 210)
