from contextlib import closing

from sim2.bridge.rts.balance import trial_scenario
from sim2.bridge.rts.competition import Competition
from sim2.bridge.rts.models import ModelCommanders
from sim2.bridge.rts.rules import RulesCommander
from sim2.bridge.rts.valley import valley_freight_plan, valley_goal
from sim2.platform.rts.service import Session
from sim2.world.rts.scenario import Scenario
from worlds import world_path


def scenario(world="three_banners", scoring="valley"):
    return Scenario.from_package(world_path(world), scoring=scoring)


def test_valley_opening_orders_use_real_training_and_two_load_relief():
    with closing(Session(scenario(), None)) as session:
        runner = Competition(session)
        book = runner.complete_season()
        events = session.game.state.events
        assert book["honors"]["defense"] == "lantern"
        orders = [e.data for e in events if e.kind == "command.accepted" and e.data["faction"] == "lantern"]
        assert any(o["action"] == "train" and o["parameters"]["kind"] == "guard" for o in orders)
        assert len({o["parameters"]["recipient"] for o in orders if o["action"] == "haul"
                    and o["parameters"].get("recipient")}) == 2
        assert not any(e.kind == "order.delivered" and e.data["faction"] == "lantern" for e in events)


def test_remote_goal_uses_the_same_scoped_progress_and_legal_orders():
    with closing(Session(scenario(), None)) as session:
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        view = session.view("lantern")
        work = model._input(view)
        assert work["season_goal"]["suggested_path"] == "defense"
        assert work["campaign"]["standings"] == view["valley"]["standings"]
        assert work["valley"]["defense"]["mabang"].keys() == {"qualified", "receipt"}
        assert {"train", "guard", "haul"} <= {d["action"] for d in work["available_command_examples"]}


def test_works_chooses_funded_beacon_and_rechecks_public_rival_demand():
    with closing(Session(scenario("three_banners_reed_delta"), None)) as session:
        runner = Competition(session)
        assert valley_goal(session.view("stone")) == "works"
        first = runner.complete_season()
        assert first["honors"]["works"] == "stone"
        assert {e.data["beneficiary"] for e in session.game.state.events if e.kind == "works.benefit"} == {"lantern", "mabang"}
        session.next_season()
        view = session.view("stone")
        drafts = runner.rules.propose(view, lambda *args: {})
        assert any(d["action"] == "inspect" and d["parameters"]["edge"] == "T-C" for d in drafts)
        view["books"][-1]["works_result"]["usage"] = {"T-C": {"lantern": 1}}
        for facility in view["valley"]["works"]["facilities"]:
            facility["worn"] = False
        assert valley_goal(view) == "commerce"


def test_canyon_convoy_quotes_preserve_an_independent_works_win():
    canyon = trial_scenario(scenario("three_banners_red_pass"), 3, "base")
    with closing(Session(canyon, None)) as session:
        assert session.view("stone")["convoy_quotes"]
        runner = Competition(session)
        books = [runner.complete_season() for _ in range(3)]
        assert [book["honors"]["works"] for book in books] == ["mabang"] * 3
        assert books[-1]["campaign"] == ["mabang"]
        assert not any(e.kind == "order.delivered" and e.data["faction"] == "mabang"
                       for e in session.game.state.events)


def test_loaded_wagon_at_market_can_quote_delivery_without_another_entrance():
    quote = {"route": [], "reachable": True, "finish": 17, "deadline": 60, "return_arrives": 300, "fee_wood": 0}
    view = {"edges": {"F-C": {"ends": ["F", "C"], "open": True}}, "orders": {}, "books": [], "season": 1}
    assert valley_freight_plan(view, {"id": "wagon"}, "C", {}, lambda *_: quote, 2) == quote


def test_freight_uses_a_reliable_entrance_then_diversifies_its_own_current_routes():
    ferry, beacon = "F-C", "T-C"
    view = {
        "edges": {ferry: {"ends": ["F", "C"], "open": True}, beacon: {"ends": ["T", "C"], "open": True}},
        "orders": {}, "books": [{"works_result": {"usage": {ferry: {"stone": 2, "lantern": 2}}}}],
        "season": 2,
    }

    def preview(_wagon, _town, _delivery, entrance, _return_exit):
        return {"route": [entrance], "reachable": True, "finish": 150, "deadline": 540,
                "return_arrives": 300 if entrance == ferry else 430, "fee_wood": 0}

    wagon = {"id": "mabang:wagon:1"}
    assert valley_freight_plan(view, wagon, "C", {}, preview, 2)["route"] == [ferry]
    view["orders"]["order:4"] = {"season": 2, "state": "delivered", "operating_routes": [{"edges": [ferry]}]}
    assert valley_freight_plan(view, wagon, "C", {}, preview, 2)["route"] == [beacon]


def test_rules_resume_a_funded_worksite_without_sending_new_wood():
    with closing(Session(scenario(), None)) as session:
        game = session.game
        crew = game.state.squads["stone:worker:1"]
        crew.node = "F"
        game.works.state["facilities"]["F-C"]["worn"] = True
        game.economy.adjust("stone", "F", "wood", 1)
        game.works.order(crew, "maintain", "F-C", "first-crew")
        game.economy.clear_job(crew)

        view = session.view("stone")
        site = next(f for f in view["valley"]["works"]["facilities"] if f["edge"] == "F-C")
        public_site = next(f for f in session.view()["valley"]["works"]["facilities"] if f["edge"] == "F-C")
        assert view["stocks"]["F"].get("wood", 0) == site["remaining_wood"] == 0
        assert public_site["remaining_wood"] == site["repair_wood"]
        def preview(unit, target, delivery, entrance, return_exit):
            return session.forecast("stone", unit, target, delivery=delivery, entrance=entrance, return_exit=return_exit)

        drafts = RulesCommander().propose(view, preview)
        assert any(d["action"] == "maintain" and d["object_id"] == crew.id for d in drafts)
        assert not any(d["action"] == "haul" and d["parameters"]["target"] == "F" for d in drafts)


def test_rules_contest_deciding_post_when_their_trade_title_has_another_route():
    with closing(Session(scenario(), None)) as session:
        view = session.view("mabang")
        view["season"] = view["campaign_seasons"]
        view["world_second"] = view["season_end"] - view["edges"]["M-F"]["seconds"] - 45
        valley = view["valley"]
        valley["season_in_edition"] = view["season"]
        for side in ("mabang", "lantern"):
            valley["standings"][side] = {"seasons": 2, "honors": 2, "needed": 0}
        view["nodes"]["F"]["controller"] = "lantern"
        valley["defense"]["lantern"]["qualified"] = True
        view["orders"] = {str(i): {"season": view["season"], "state": "delivered", "faction": "mabang",
                                   "delivered": 800, "operating_routes": [{"edges": ["T-C"], "open_since": 800}]}
                          for i in range(2)}

        def guard_drafts():
            return [draft for draft in RulesCommander().propose(view, lambda *_: {})
                    if draft["action"] == "guard"]

        assert [d["parameters"]["target"] for d in guard_drafts()] == ["F"]
        for i in (2, 3):
            view["orders"][str(i)] = dict(view["orders"]["0"], faction="stone", delivered=790)
        assert not guard_drafts()
        view["orders"]["3"]["delivered"] = 810
        assert guard_drafts()
        for order in view["orders"].values():
            order["operating_routes"][0]["edges"] = ["F-C"]
        assert not guard_drafts()


def test_world_roles_only_register_the_live_project_and_publish_public_evidence():
    import pytest

    from sim2.platform.rts.state import Command, RuleError

    with closing(Session(scenario(), None)) as session:
        session.configure_opponents("agent")
        session.set_clock(False)

        def submit(side, action, subject, **params):
            view = session.view(side)
            session.submit(side, "agent", Command(
                command_id=f"test:{action}:{subject}", controller_epoch=view["control"][side]["epoch"],
                action=action, object_id=subject, parameters=params,
                if_version=view["units"].get(subject, {}).get("version"),
            ))

        assert not session.role_work("god")
        submit("mabang", "guard", "mabang:guard:1", target="F")
        session.advance(180)
        submit("stone", "claim", "stone:wagon:1", order="order:1", route=["S-W", "W-F", "F-C"])
        submit("lantern", "claim", "lantern:wagon:1", order="order:2", route=["L-F", "F-C"])
        session.advance(61)
        submit("mabang", "set_gate", "F-C", mode="closed")
        session.advance(361)
        work = session.role_work("director")
        assert work["valley"] == {"main_post": "F", "worn_entrances": []}
        facts = [e["id"] for e in work["facts"]]
        with pytest.raises(RuleError):
            session.submit_role("director", 602, work, {"project": "beacon", "evidence": facts})
        issue = session.submit_role("director", 602, work, {"project": "ridge", "evidence": facts})
        review = session.role_work("god")
        assert review["issue"] == issue
        session.submit_role("god", 602, review, {"project": "ridge", "issue": issue})
        game = session.game
        private = next(e.id for e in game.state.events if e.audience)
        story = session.role_work("story")
        assert not game.event(story["fact"]["id"]).audience
        with pytest.raises(RuleError):
            session.submit_role("story", 602, story,
                                {"title": "烽台", "body": "粮车受阻。", "evidence": [private, story["fact"]["id"]]})
