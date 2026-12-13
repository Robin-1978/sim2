from concurrent.futures import Future
from contextlib import closing

import pytest

from scripts.check_three_banners_civic_campaign import at, order
from scripts.check_three_banners_endurance import saved_report
from sim2.bridge.rts.models import ModelCommanders, Planning
from sim2.bridge.rts.rules import RulesCommander
from sim2.bridge.rts.strategy import assessment, commitment, recheck
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command, RuleError
from sim2.world.rts.scenario import Scenario
from worlds import world_path


@pytest.fixture
def valley():
    return Scenario.from_package(world_path("three_banners"), scoring="valley")


def offer(s, side, choice):
    return s.view(side)["valley"]["compacts"]["options"][choice + ":T-C:lantern:stone"]


def enact(s, side, draft):
    order(s, side, draft["action"], draft["object_id"], **draft["parameters"])


def beacon(s):
    s.set_clock(False)
    order(s, "lantern", "invest", "beacon", wood=1)
    order(s, "lantern", "haul", "lantern:worker:1", source="L", target="T", project="beacon",
          resource="wood", amount=1, build_after_funding=True)
    at(s, 700)
    enact(s, "lantern", offer(s, "lantern", "invite"))


def test_consent_physical_use_harvest_and_renewal(valley, tmp_path):
    db = tmp_path / "joint.sqlite"
    with closing(Session(valley, db)) as s:
        beacon(s)
        draft = offer(s, "stone", "sign")
        assert not s.view(observer=True)["valley"]["compacts"]["options"]
        with pytest.raises(RuleError, match="compact_changed"):
            s.game.compacts.respond("mabang", "T-C", draft["parameters"])
        enact(s, "stone", draft)
        with pytest.raises(RuleError, match="compact_changed"):
            s.game.compacts.respond("stone", "T-C", draft["parameters"])
        assert not s.view("stone")["valley"]["compacts"]["harvest_credits"]
        order(s, "stone", "claim", "stone:wagon:1", order="order:1", route=["S-T", "T-C"])
        at(s, 1500)
        pact, = s.game.compacts.records.values()
        assert pact["fulfilled"] == [1]
        for side in ("lantern", "stone"):
            assert s.view(side)["valley"]["compacts"]["harvest_credits"] == 1
        assert not s.view("mabang")["valley"]["compacts"]["harvest_credits"]
        order(s, "stone", "collect", "stone:worker:1", target="S", resource="wood")
        at(s, 2160)
        assert len([e for e in s.game.state.events if e.kind == "compact.harvest"]) == 1
        assert not s.view("stone")["valley"]["compacts"]["harvest_credits"]
        s.game.materials.validate()
        s.continue_unattended()
    with closing(Session(valley, db)) as s:
        pact, = s.game.compacts.records.values()
        assert pact["state"] == "signed" and pact["through"] == 2
        assert s.view("lantern")["valley"]["compacts"]["harvest_credits"] == 1
        at(s, 4320)
        s.continue_unattended()
        assert pact["state"] == "closed"
    assert Replay.read(db).verify()["verified"]


def test_withdrawal_and_loss_of_signature_cancel_rights(valley):
    with closing(Session(valley, None)) as s:
        beacon(s)
        old = offer(s, "stone", "sign")
        enact(s, "lantern", offer(s, "lantern", "withdraw"))
        assert not s.view("stone")["valley"]["compacts"]["options"]
        with pytest.raises(RuleError, match="compact_changed"):
            s.game.compacts.respond("stone", "T-C", old["parameters"])
    with closing(Session(valley, None)) as s:
        beacon(s)
        enact(s, "stone", offer(s, "stone", "sign"))
        facility = s.game.works.state["facilities"]["T-C"]
        s.game.works._sign(facility, {"mabang": 120}, {"mabang": 1}, 0)
        assert next(iter(s.game.compacts.records.values()))["state"] == "closed"


def test_mandate_replans_and_expires_at_handoff_and_deadline(valley):
    with closing(Session(valley, None)) as s:
        side = "lantern"
        epoch = s.set_controller(side, "agent")
        s.set_clock(False)
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = s, RulesCommander()
        policy = commitment(assessment(s.view(side), "defense"), None)
        plan = s.submit_plan(side, 0, epoch, {"strategy": policy, "mandate": {
            "issued": 1, "until": 121, "path": "defense"}}, [])
        at(s, 11)
        model.continue_plan(s.view(side))
        assert not s.game.state.pending
        at(s, 12)
        model.continue_plan(s.view(side))
        assert s.game.state.pending
        assert all(p.command.command_id.startswith(f"mandate:{plan}:") for p in s.game.state.pending)
        at(s, 180)
        model.continue_plan(s.view(side))
        assert not s.game.state.pending
        s.set_controller(side, "player")
        model.continue_plan(s.view(side))
        assert not s.game.state.pending


def test_process_charges_input_once_and_records_ordered_stages(valley, tmp_path):
    db = tmp_path / "mill.sqlite"
    with closing(Session(valley, db)) as s:
        s.configure_opponents("agent")
        s.set_clock(False)
        at(s, 720)
        work = s.role_work("inventor")
        recipe = dict(statute="百工令", industry="粮木业", building="风车栈", product="木板",
                      material="grain", admission="open", allocation="shortage", reserve=1, target=5,
                      form="hall", process=[dict(module="mill", name="风磨"), dict(module="press", name="合压")])
        for bad in (dict(admission="partner"), dict(process=recipe["process"] * 2),
                    dict(process=[dict(module="loft", name="错误")]),
                    dict(process=recipe["process"][:1] * 2)):
            with pytest.raises(RuleError, match="invalid_charter"):
                s.submit_role("inventor", 720, work, {**recipe, **bad})
        s.submit_role("inventor", 720, work, recipe)
        enact(s, "mabang", s.view("mabang")["industry"]["options"][0])
        at(s, 975)
        assert s.view("mabang")["stocks"]["M"] == {"grain": 4, "wood": 3}
    with closing(Session(valley, db)) as s:
        at(s, 1171)
        assert [(e.second, e.data["stage"]) for e in s.game.state.events if e.kind == "industry.processed"] == [
            (961, "风磨"), (991, "合压")]
        assert s.view("mabang")["stocks"]["M"] == {"grain": 4, "wood": 6}
        assert not any(e["kind"] == "industry.processed" for e in s.view("stone")["events"])
        s.game.materials.validate()
    assert Replay.read(db).verify()["verified"]


def test_unharvested_forest_does_not_block_a_stewards_inspection(valley):
    from sim2.bridge.rts.strategy import recheck
    from sim2.bridge.rts.valley import ValleyOrders

    with closing(Session(valley, None)) as s:
        beacon(s)
        at(s, 2160)
        s.continue_unattended()
        side = "lantern"
        view = s.view(side)
        worker = view["units"]["lantern:worker:1"]
        view["stocks"]["W"]["wood"] = 0
        view["nodes"]["W"]["timber"] = 24
        transfer = {"source": "W", "target": "T", "resource": "wood", "amount": 1}
        draft = Command(action="haul", object_id=worker["id"], command_id="empty", parameters=transfer,
                        if_version=worker["version"], controller_epoch=view["control"][side]["epoch"])
        rejected = []
        assert not recheck([draft], view, rejected)
        assert rejected[0]["reason"] == "no_stock_or_producer"
        worker.update(node="W", blocked_reason="awaiting_stock", job={
            "kind": "haul", "details": transfer, "command_id": "empty", "target": "T"})
        tactics = ValleyOrders({**view, "strategic_path": "works"})
        tactics.build_and_maintain()
        inspect = tactics.result[worker["id"]]
        assert inspect["action"] == "inspect" and inspect["replaces"] == "empty"
        view["stocks"]["W"]["wood"] = 1
        assert recheck([draft], view, []) == [draft]
        assert not ValleyOrders({**view, "strategic_path": "works"}).available_for_works(worker)


def test_delegation_uses_exact_remaining_project_cost(valley):
    from sim2.bridge.rts.valley import ValleyOrders

    with closing(Session(valley, None)) as s:
        tactics = ValleyOrders({**s.view("stone"), "strategic_path": "works"})
        tactics.build_and_maintain()
        loads = [d["parameters"] for d in tactics.result.values() if d["action"] == "haul"]
        assert sum(p["amount"] for p in loads if p.get("project") == "beacon") == 2
        assert sum(bool(p.get("build_after_funding")) for p in loads) == 1


@pytest.mark.parametrize("inspect,expected", [(False, [1]), (True, [1, 2])])
def test_cross_season_compact_requires_another_inspection(valley, inspect, expected):
    with closing(Session(valley, None)) as s:
        beacon(s)
        enact(s, "stone", offer(s, "stone", "sign"))
        order(s, "stone", "claim", "stone:wagon:1", order="order:1", route=["S-T", "T-C"])
        at(s, 2160)
        s.continue_unattended()
        if inspect:
            order(s, "lantern", "inspect", "lantern:worker:1", edge="T-C")
        at(s, 2490)
        available = next(o.id for o in s.game.state.orders.values() if o.season == 2 and o.state == "open")
        order(s, "stone", "claim", "stone:wagon:1", order=available, route=["S-T", "T-C"])
        at(s, 3300)
        assert s.game.state.orders[available].state == "delivered"
        pact, = s.game.compacts.records.values()
        assert pact["fulfilled"] == expected
        assert s.view("stone")["valley"]["compacts"]["harvest_credits"] == len(expected)
        s.game.materials.validate()


def test_defense_sends_spare_worker_once_when_second_meal_at_risk(valley):
    from sim2.bridge.rts.valley import ValleyOrders

    with closing(Session(valley, None)) as s:
        s.set_clock(False)
        order(s, "lantern", "train", "lantern:worker:1", kind="guard")
        order(s, "lantern", "guard", "lantern:guard:1", target="F")
        order(s, "lantern", "haul", "lantern:wagon:1", source="L", target="F", amount=2,
              resource="grain", recipient="lantern:guard:1", repeat=True, return_node="L")
        at(s, 190)
        order(s, "lantern", "guard", "lantern:guard:2", target="T")
        at(s, 420)
        v = {**s.view("lantern"), "strategic_path": "defense"}
        v["stocks"]["L"]["grain"] = 3
        v["units"]["lantern:guard:2"]["supply"]["shortage_at"] = 650
        tactics = ValleyOrders(v)
        tactics.defend()
        draft = tactics.result["lantern:worker:1"]
        assert draft["action"] == "haul"
        assert draft["parameters"]["recipient"] == "lantern:guard:2"
        assert draft["parameters"]["amount"] == 1 and not draft["parameters"].get("repeat")
        v["stocks"]["L"]["grain"] = 1
        tactics = ValleyOrders(v)
        tactics.defend()
        assert tactics.result.get("lantern:worker:1", {}).get("action") != "haul"


def test_screen_bad_move_and_inaccessible_pickup_together(valley):
    from sim2.bridge.rts.strategy import recheck

    with closing(Session(valley, None)) as s:
        v = s.view("mabang")
        v["nodes"]["F"]["stock_available"] = False
        move = Command(action="move", object_id="mabang:wagon:1", command_id="bad",
                       parameters={"target": "C", "return_node": "M"}, controller_epoch=1, if_version=1)
        haul = Command(action="haul", object_id="mabang:worker:1", command_id="blocked",
                       parameters={"source": "M", "target": "F", "resource": "wood"},
                       controller_epoch=1, if_version=1)
        screened = []
        assert not recheck([move, haul], v, screened)
        assert [x["reason"] for x in screened] == ["use_target_and_route_only", "stock_unavailable"]


def test_compact_trip_is_private_single_use_and_requires_real_delivery(valley, tmp_path):
    db = tmp_path / "trip.sqlite"
    with closing(Session(valley, db)) as s:
        beacon(s)
        assert not s.view("stone")["valley"]["compacts"]["trips"]
        enact(s, "stone", offer(s, "stone", "sign"))
        trip, = s.view("stone")["valley"]["compacts"]["trips"]
        assert not s.view(observer=True)["valley"]["compacts"]["trips"]
        assert not s.view("mabang")["valley"]["compacts"]["trips"]
        assert trip["parameters"]["route"] == ["S-T", "T-C"]
        order(s, "stone", "dispatch", trip["unit"], **trip["parameters"])
        wagon = s.game.state.squads[trip["unit"]]
        assert wagon.order_id and not wagon.dispatch
        pact, = s.game.compacts.records.values()
        assert pact["fulfilled"] == []
        at(s, 2160)
        assert pact["fulfilled"] == [1]
        assert sum(e.kind == "order.claimed" for e in s.game.state.events) == 1
        assert not wagon.dispatch and wagon.node == "S"
        s.game.materials.validate()
    report = saved_report(db)
    assert report["verified"]["verified"]
    assert report["extra_seasons"] == 1 and not report["editions"]


@pytest.mark.parametrize("leave", [False, True])
def test_compact_wait_is_bounded_and_revocable(valley, leave):
    with closing(Session(valley, None)) as s:
        beacon(s)
        enact(s, "stone", offer(s, "stone", "sign"))
        trip, = s.view("stone")["valley"]["compacts"]["trips"]
        args = dict(trip["parameters"], min_grain=100, until=710)
        order(s, "stone", "dispatch", trip["unit"], **args)
        wagon = s.game.state.squads[trip["unit"]]
        assert wagon.dispatch and not wagon.order_id
        if leave:
            enact(s, "lantern", offer(s, "lantern", "leave"))
        else:
            at(s, 710)
            assert wagon.dispatch
            at(s, 711)
        assert not wagon.dispatch and not wagon.order_id
        assert not next(iter(s.game.compacts.records.values()))["fulfilled"]
        assert sum(e.kind == "dispatch.released" for e in s.game.state.events) == 1


def test_batch_invites_are_distinct_revocable_offers(valley):
    with closing(Session(valley, None)) as s:
        s.set_clock(False)
        order(s, "lantern", "invest", "beacon", wood=1)
        order(s, "lantern", "haul", "lantern:worker:1", source="L", target="T", project="beacon",
              resource="wood", amount=1, build_after_funding=True)
        at(s, 700)
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = s, RulesCommander()
        view = s.view("lantern")
        context = model._input(view)
        pending = Planning("commander", "lantern", 700, view["control"]["lantern"]["epoch"], 0, context, Future())
        drafts = model._compact_choices(context["valley"]["compacts"]["options"])["invite_all:T-C"]
        commands, screened = model._commands(pending, [*drafts, drafts[0]])
        assert len(commands) == 2 and screened[0]["reason"] == "unavailable_or_duplicate_object"
        for draft in drafts:
            enact(s, "lantern", draft)
        assert all(p["state"] == "offered" for p in s.game.compacts.records.values())
        for guest in ("stone", "mabang"):
            enact(s, guest, s.view(guest)["valley"]["compacts"]["options"][f"sign:T-C:lantern:{guest}"])
        view = s.view("lantern")
        review = assessment(view, "works")
        road, = review["objectives"]["works"]["signed"]
        assert road["partners"] == ["mabang", "stone"] and not road["users"] and road["rivals_still_needed"] == 2
        view["plan"] = {"strategy": commitment(review, None), "season": 1,
                        "epoch": view["control"]["lantern"]["epoch"]}
        view["world_second"] += 720
        assert "stalled" not in assessment(view, "works")["alerts"]
        view["world_second"] = view["season_end"] - 600
        assert "stalled" in assessment(view, "works")["alerts"]
        trip, = s.view("stone")["valley"]["compacts"]["trips"]
        draft = Command(command_id="outdated", controller_epoch=1, action="dispatch", object_id=trip["unit"],
                        parameters=trip["parameters"])
        enact(s, "lantern", offer(s, "lantern", "leave"))
        reasons = []
        assert not recheck([draft], s.view("stone"), reasons)
        assert reasons[0]["reason"] == "compact_changed"


def test_sign_and_ship_use_the_same_window_only_for_delegated_claims(valley):
    with closing(Session(valley, None)) as s:
        beacon(s)
        model = ModelCommanders.__new__(ModelCommanders)
        model.session = s
        sign = Command(command_id="sign", controller_epoch=1, **offer(s, "stone", "sign"))
        wagon = "stone:wagon:1"
        claim = Command(command_id="ship", controller_epoch=1, action="claim", object_id=wagon,
                        if_version=s.game.state.squads[wagon].version,
                        parameters={"order": "order:1", "return_node": "S", "route": ["S-W", "W-F", "F-C"]})
        commands = [sign, claim]
        view = s.view("stone")
        assert model._route_new_compact(commands, view, {wagon}) == commands
        routed = model._route_new_compact(commands, view, set())
        assert routed[1].parameters["route"] == ["S-T", "T-C"]
        s.submit_many("stone", view["control"]["stone"]["kind"], routed)
        at(s, 1500)
        assert next(iter(s.game.compacts.records.values()))["fulfilled"] == [1]
