"""Opt-in shared construction and recurring valley command decisions."""

from contextlib import closing

import pytest

from scripts.check_three_banners_civic_campaign import at, order
from scripts.check_three_banners_endurance import edition_report
from sim2.bridge.rts.competition import Competition
from sim2.bridge.rts.models import ModelCommanders
from sim2.bridge.rts.rules import RulesCommander
from sim2.bridge.rts.strategy import protect_mandate, recheck
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command
from sim2.world.rts.scenario import Scenario
from worlds import world_path


def scenario(world="three_banners_reed_delta"):
    return Scenario.from_package(world_path(world), scoring="valley")


def test_joint_assembly_reopens_with_actual_labor_and_no_duplicate_reward(tmp_path):
    db = tmp_path / "assembly.sqlite"
    with closing(Session(scenario(), db)) as session:
        session.set_clock(False)
        runner = Competition(session, local_innovation=True)
        runner.advance(250)
        project = session.view(observer=True)["projects"]["beacon"]
        assert set(project["joint"]["pledged"]) == set(session.scenario.factions)
        assert "worker" not in project["joint"]
        assert not project["progress"] and sum(project["investment"].values()) == 2
        assert not session.game.state.valley.get("harvest_credits")
    with closing(Session(scenario(), db)) as session:
        session.set_clock(False)
        at(session, 600)
        state = session.game.state
        opened, = [e for e in state.events if e.kind == "project.opened"]
        award, = [e for e in state.events if e.kind == "works.cooperation"]
        assert award.data["opening"] == opened.id
        assert award.data["labor"] == {"stone": 80, "mabang": 80, "lantern": 20}
        assert award.data["steward"] == "stone"
        assert state.projects["beacon"].progress == sum(award.data["labor"].values()) == 180
        assert not session.game.projects.crews("beacon")
        assert not any(t["credit"] for t in session.game.works.state["tasks"].values())
        assert all(state.valley["harvest_credits"][side] == [award.id] for side in session.scenario.factions)
        order(session, "stone", "collect", "stone:worker:1", target="S", resource="grain", repeat=True)
        at(session, 1500)
        assert sum(e.kind == "compact.harvest" and e.data["source"] == award.id for e in state.events) == 1
        session.game.materials.validate()
    assert Replay.read(db).verify()["verified"]


def test_withdrawn_crew_keeps_only_actual_seconds_and_cannot_hold_project():
    with closing(Session(scenario(), None)) as s:
        s.set_clock(False)
        Competition(s, local_innovation=True).advance(336)
        order(s, "lantern", "cancel", "lantern:worker:1")
        elapsed = s.game.works.state["joint_labor"]["beacon"]["lantern"]
        assert 0 < elapsed < 10
        at(s, 540)
        assert s.game.state.projects["beacon"].progress == 180
        assert s.game.works.state["joint_labor"]["beacon"]["lantern"] == elapsed
        assert not any(e.kind == "works.cooperation" for e in s.game.state.events)
        s.game.materials.validate()


def test_joint_crew_cannot_parallelize_an_exclusive_build():
    with closing(Session(scenario(), None)) as s:
        s.set_clock(False)
        order(s, "lantern", "invest", "beacon", wood=1)
        order(s, "stone", "haul", "stone:worker:1", project="beacon", build_after_funding=True,
              resource="wood", amount=1, source="S", target="T")
        order(s, "mabang", "build", "mabang:worker:1", project="beacon", joint=True)
        at(s, 320)
        assert s.game.state.squads["mabang:worker:1"].blocked_reason == "another_crew_building"
        at(s, 600)
        assert s.game.works.state["labor"]["beacon"] == {"stone": 180}


def test_joint_mandate_staggers_backup_only_when_lead_is_actually_sent():
    with closing(Session(scenario(), None)) as s:
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = s, RulesCommander()
        view = s.view("stone")
        context = model._input(view)
        lead, = context["joint_options"]["beacon"]
        backup = next(d for d in context["available_command_examples"] if d["object_id"] == "stone:wagon:1")
        cmds = [Command(command_id=str(i), controller_epoch=1, **d) for i, d in enumerate([lead, backup])]
        screened = []
        assert protect_mandate(cmds, view, "works", screened) == cmds[:1]
        assert screened[0]["reason"] == "stagger_joint_shipment"
        assert protect_mandate(cmds[1:], view, "works", []) == cmds[1:]


def test_main_post_circuit_is_protected_only_while_guard_is_there():
    with closing(Session(scenario("three_banners"), None)) as s:
        s.set_clock(False)
        order(s, "lantern", "guard", "lantern:guard:1", target="F")
        order(s, "lantern", "haul", "lantern:wagon:1", source="L", target="F", amount=2, resource="grain",
              repeat=True, return_node="L", recipient="lantern:guard:1")
        at(s, 420)
        view = s.view("lantern")
        wagon = view["units"]["lantern:wagon:1"]
        move = Command(command_id="switch", controller_epoch=1, action="haul", object_id=wagon["id"],
                       parameters={"target": "T", "recipient": "lantern:guard:2"})
        assert not protect_mandate([move], view, "defense", [])
        assert protect_mandate([move], view, "commerce", []) == [move]
        view["units"]["lantern:guard:1"]["stance"] = "idle"
        assert protect_mandate([move], view, "defense", []) == [move]


def test_training_counts_current_and_pending_units_and_stock():
    with closing(Session(scenario(), None)) as s:
        s.set_clock(False)
        order(s, "lantern", "train", "lantern:worker:1", kind="worker")
        at(s, 130)
        view = s.view("lantern")
        commands = [Command(command_id=u["id"], controller_epoch=1, action="train", object_id=u["id"],
                            if_version=u["version"], parameters={"kind": "wagon"})
                    for u in view["units"].values() if u["faction"] == "lantern" and u["kind"] == "worker"]
        assert len(commands) == 2
        reasons = []
        assert not recheck(commands, view, reasons)
        assert reasons[0]["reason"] == "insufficient_stock"
        view["stocks"]["L"]["wood"] = 6
        reasons = []
        assert recheck(commands, view, reasons) == commands[:1]
        assert reasons[0]["reason"] == "unit_limit"


@pytest.mark.parametrize("world,side,path", [("three_banners", "lantern", "defense"),
                                            ("three_banners_reed_delta", "stone", "works"),
                                            ("three_banners_red_pass", "stone", "works"),
                                            ("three_banners_tea_pass", "stone", "works")])
def test_local_three_season_competition_earns_multiple_real_honors(world, side, path):
    with closing(Session(scenario(world), None)) as s:
        runner = Competition(s, local_innovation=True)
        books = [runner.complete_season() for _ in range(3)]
        assert sum(b["honors"][path] == side for b in books) >= 2
        assert books[-1]["edition_standings"][side]["needed"] == 0
        report = edition_report(books)
        assert "stone" in report["repeat_works_champions"]
        assert len(report["works_evidence"]) >= 2
        if world == "three_banners_reed_delta":
            assert any(e.kind == "works.cooperation" for e in s.game.state.events)
            assert any(e.kind == "works.inspected" for e in s.game.state.events)
        else:
            assert any(e.kind == "command.accepted" and e.data["action"] == "dispatch"
                       for e in s.game.state.events)
        assert side in books[-1]["campaign"]
        s.game.materials.validate()


def test_trade_crew_has_first_access_to_its_lane_under_delegation():
    with closing(Session(scenario(), None)) as s:
        view = s.view("mabang")
        assert view["projects"]["beacon"]["joint"]["route"][0] == "M-W"
        crew = Command(command_id="join", controller_epoch=1, object_id="mabang:worker:1", action="build",
                       parameters={"project": "beacon", "joint": True})
        guard = Command(command_id="post", controller_epoch=1, object_id="mabang:guard:1", action="guard",
                        parameters={"target": "W"})
        screened = []
        assert protect_mandate([guard, crew], view, "commerce", screened) == [crew]
        assert screened[0]["reason"] == "crew_needs_first_lane"
        assert protect_mandate([guard, crew], view, "defense", []) == [guard, crew]


def test_signed_entrance_wins_only_if_deliverable_and_still_owed():
    from sim2.bridge.rts.valley import valley_freight_plan

    with closing(Session(scenario(), None)) as s:
        v = s.view("mabang")
        v["edges"]["T-C"]["open"] = True
        v["valley"]["compacts"]["records"]["one"] = pact = {
            "state": "signed", "fulfilled": [], "guest": "mabang", "edge": "T-C"}
        next(f for f in v["valley"]["works"]["facilities"] if f["edge"] == "T-C")["eligible"] = True
        wagon = v["units"]["mabang:wagon:1"]
        deadline = 600

        def quote(unit, town, delivery, entrance, returning):
            arrival = 500 if entrance == "T-C" else 110
            return {"reachable": True, "route": [entrance], "finish": arrival, "deadline": deadline,
                    "return_arrives": arrival + 100, "fee_wood": 0}

        assert valley_freight_plan(v, wagon, "C", {}, quote, 1)["route"] == ["T-C"]
        deadline = 480
        assert valley_freight_plan(v, wagon, "C", {}, quote, 1)["route"] != ["T-C"]
        deadline = 600
        pact["fulfilled"].append(v["season"])
        assert valley_freight_plan(v, wagon, "C", {}, quote, 1)["route"] != ["T-C"]


def test_dual_post_supply_does_not_shrink_to_one_grain_for_all_future_trips():
    from sim2.bridge.rts.valley import ValleyOrders

    with closing(Session(scenario("three_banners"), None)) as s:
        s.set_clock(False)
        order(s, "lantern", "train", "lantern:worker:1", kind="guard")
        at(s, 200)
        order(s, "lantern", "collect", "lantern:worker:1", target="L", resource="wood",
              repeat=True, until_stock=3)
        at(s, 470)
        order(s, "lantern", "train", "lantern:worker:1", kind="wagon")
        at(s, 680)
        view = s.view("lantern")
        view["stocks"]["L"]["grain"] = 1
        tactics = ValleyOrders({**view, "strategic_path": "defense"})
        tactics.defend()
        load = tactics.result["lantern:wagon:1"]["parameters"]
        assert load["repeat"] and load["amount"] == 2


def test_endurance_cannot_pool_different_versions_or_count_a_gap_as_consecutive():
    book = {"season": 1, "honors": {"works": "stone"}, "campaign": ["stone", "lantern"],
            "standings": {"stone": {}, "lantern": {}, "mabang": {}}, "works_result": {"versions": [
                {"steward": "stone", "edge": "T-C", "version": 1, "beneficiaries": {"mabang": 2}},
                {"steward": "stone", "edge": "T-C", "version": 2, "beneficiaries": {"lantern": 1}},
            ]}}
    with pytest.raises(ValueError, match="two independent beneficiaries"):
        edition_report([book])
    book["works_result"]["versions"][0]["beneficiaries"]["lantern"] = 1
    result = edition_report([book, dict(book, season=2, honors={"works": ""}), dict(book, season=3)])
    assert result["repeat_works_champions"] == ["stone"]
    assert not result["consecutive_works"]


def test_continuous_trade_and_works_keep_unowned_main_open_until_deciding_season():
    with closing(Session(scenario(), None)) as s:
        view = s.view("mabang")
        main = view["valley"]["main_post"]
        guard = Command(command_id="risk", controller_epoch=1, object_id="mabang:guard:1",
                        action="guard", parameters={"target": main})
        for path in ("commerce", "works"):
            screened = []
            assert protect_mandate([guard], view, path, screened) == []
            assert screened[0]["reason"] == "keep_main_trade_lane_open"
        assert protect_mandate([guard], view, "defense", []) == [guard]
        view["valley"]["season_in_edition"] = view["campaign_seasons"]
        assert protect_mandate([guard], view, "commerce", []) == [guard]


def test_lost_season_recovery_never_diverts_the_main_route_or_breaks_an_active_pair():
    from copy import deepcopy

    from sim2.bridge.rts.valley import ValleyOrders

    with closing(Session(scenario("three_banners"), None)) as s:
        view = s.view("lantern")
        view.update(strategic_path="defense", books=[{"honors": {"commerce": "mabang", "works": "stone"}}])
        main = view["valley"]["main_post"]
        view["stocks"]["L"]["grain"] = 6
        first = view["units"]["lantern:wagon:1"]
        spare = dict(deepcopy(first), id="lantern:wagon:2")
        view["units"][spare["id"]] = spare
        guard = view["units"]["lantern:guard:1"]
        view["units"]["lantern:guard:2"] = dict(deepcopy(guard), id="lantern:guard:2")
        for i, wagon in enumerate([first, spare], 1):
            wagon["job"] = {"kind": "haul", "target": main if i == 1 else "T", "command_id": f"c{i}",
                            "details": {"recipient": f"lantern:guard:{i}", "repeat": True}}
        view["valley"]["compacts"]["trips"] = [
            {"unit": w["id"], "return_arrives": 700, "shortfall": 0, "parameters": {"compact": "offer"}}
            for w in (first, spare)]
        defense = view["valley"]["defense"]["lantern"]
        defense["holds_main"] = True

        def decisions():
            tactics = ValleyOrders(view)
            tactics.compact_trip()
            return tactics.result

        assert list(decisions()) == [spare["id"]]
        pair = next(iter(defense["pairs"].values()))
        pair["seconds"] = 1
        assert not decisions()
        pair["seconds"] = 0
        view["stocks"]["L"]["grain"] = 5
        assert not decisions()
        defense["qualified"] = True
        assert list(decisions()) == [spare["id"]]
        defense["holds_main"] = False
        first["cargo"] = {}
        assert not decisions()
