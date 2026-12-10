from contextlib import closing
from pathlib import Path

import pytest

from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command, RuleError
from sim2.world.rts.scenario import Scenario


@pytest.fixture
def scenario():
    config = Scenario.from_package(Path(__file__).parents[1] / "worlds" / "three_banners").model_dump()
    config.update(assurance_enabled=True, occupation_seconds=2, ration_seconds=3600,
                  transfer_seconds=2, season_seconds=200, stable_route_seconds=10)
    for spec in config["edges"].values():
        spec["seconds"] //= 30
    config["projects"]["beacon"]["work_seconds"] = 3
    config["market"].update(order_seconds=80, demand_seconds=20)
    config["factions"]["mabang"]["stock"]["F"] = {"wood": 2}
    config["factions"]["lantern"]["stock"]["T"] = {"wood": 2}
    return Scenario.model_validate(config)


def submit(session, faction, action, object_id, *, if_version=None, parameters=None):
    state = session.game.state
    squad = state.squads.get(object_id)
    prior = (squad.replacement or squad.job) if squad else None
    command = Command(action=action, command_id=f"test:{faction}:{len(state.requests)}",
                      object_id=object_id, if_version=squad.version if squad else if_version,
                      controller_epoch=state.control[faction].epoch, replaces=prior.command_id if prior else "",
                      parameters=parameters or {})
    session.submit(faction, state.control[faction].kind, command)
    return command


def issue(session, faction, action, object_id, **parameters):
    command = submit(session, faction, action, object_id, parameters=parameters)
    session.advance(1)
    receipt = session.game.state.receipts[faction + "/" + command.command_id]
    assert receipt.status == "accepted", receipt
    return receipt


def apply_visible(session, faction, action):
    command, = (c for c in session.view(faction)["assurance"]["actions"] if c["action"] == action)
    submitted = submit(session, faction, **command)
    session.advance(1)
    outcome = session.game.state.receipts[faction + "/" + submitted.command_id]
    assert outcome.status == "accepted", outcome


def gate_opening(session):
    session.set_clock(False)
    submit(session, "mabang", "guard", "mabang:guard:1", parameters={"target": "F"})
    submit(session, "mabang", "claim", "mabang:wagon:1", parameters={"order": "order:1", "return_node": ""})
    submit(session, "lantern", "build", "lantern:worker:1", parameters={"project": "beacon"})
    session.advance(20)
    assert session.game.state.orders["order:1"].state == "delivered"
    assert session.game.state.projects["beacon"].state == "open"
    issue(session, "lantern", "claim", "lantern:wagon:1", order="order:2", route=["L-F", "F-C"], return_node="")
    issue(session, "mabang", "set_gate", "F-C", mode="restricted")
    view = session.view("mabang")["assurance"]
    quote, = view["quotes"]
    assert quote["carrier"] == "lantern" and quote["unit"] == "lantern:wagon:1" and quote["deposit"] == 1
    assert "stocks" not in quote and "route" not in quote
    assert quote["estimated_finish"] is None and quote["can_meet_deadline"] is None
    submit(session, "mabang", **quote["command"])
    session.advance(1)
    assert session.view("stone")["assurance"]["contracts"] == {}
    assert session.game.economy.stock("mabang", "F", "wood") == 2


@pytest.mark.parametrize("ending", ["fulfilled", "breached", "declined", "different_entrance", "expired", "cancelled"])
def test_gate_guarantee_uses_real_last_entrance_and_one_physical_deposit(scenario, tmp_path, ending):
    db = tmp_path / "match.sqlite"
    with closing(Session(scenario, db)) as session:
        gate_opening(session)
        if ending == "declined":
            apply_visible(session, "lantern", "decline_assurance")
        else:
            apply_visible(session, "lantern", "accept_assurance")
            assert session.game.economy.stock("mabang", "F", "wood") == 1
            if ending == "breached":
                apply_visible(session, "mabang", "withdraw_assurance")
            elif ending == "different_entrance":
                issue(session, "lantern", "reroute", "lantern:wagon:1", route=["W-F", "W-T", "T-C"])
            elif ending == "expired":
                issue(session, "lantern", "hold", "lantern:wagon:1")
            elif ending == "cancelled":
                issue(session, "lantern", "cancel", "lantern:wagon:1")
        session.advance(200)
        state = session.game.state
        record, = state.assurances.values()
        expected = "refunded" if ending in {"expired", "cancelled", "different_entrance"} else ending
        assert record.state == expected, record
        assert session.game.economy.stock("mabang", "F", "wood") == (1 if ending == "breached" else 2)
        assert session.game.economy.stock("lantern", "F", "wood") == int(ending == "breached")
        if ending == "fulfilled":
            assert record.entry and session.game.event(record.entry).kind == "road.entered"
            assert state.orders["order:2"].state == "delivered"
        if ending == "different_entrance":
            assert session.game.event(state.orders["order:2"].receipt).data["entrance"] == "T-C"
        if ending in {"expired", "cancelled"}:
            closure = session.evidence("mabang", record.receipt)["data"]["closure"]
            assert session.evidence("mabang", closure)["kind"] == "order." + ending
        board = state.books[0]["standings"]["mabang"]
        assert board["delivered"] == 1
        assert board["score"] == 1 + int(ending == "fulfilled")
        assert board["assisted_orders"] == (["order:2"] if ending == "fulfilled" else [])
        assert board["entrances"] == ["F-C"] and board["qualified"] == (ending == "fulfilled")
        session.game.materials.validate()
    assert Replay.read(db).verify()["verified"]
    with closing(Session(scenario, db)) as resumed:
        assert resumed.view("mabang")["assurance"]["contracts"][record.id]["state"] == expected
        if ending == "fulfilled":
            resumed.next_season()
            filters = {"season": 1, "object_id": record.id}
            for faction in ("mabang", "lantern"):
                rows = resumed.history(faction, **filters)["events"]
                assert record.receipt in {e["id"] for e in rows if e["kind"] == "assurance.fulfilled"}
            assert resumed.history("stone", **filters)["events"] == []


def test_valley_commerce_honor_links_fulfilled_guarantee_only_for_its_parties(scenario):
    package = Path(__file__).parents[1] / "worlds" / "three_banners"
    valley = Scenario.from_package(package, scoring="valley").valley
    with closing(Session(scenario.model_copy(update={"valley": valley}), None)) as session:
        gate_opening(session)
        apply_visible(session, "lantern", "accept_assurance")
        session.advance(200)
        game = session.game
        book = game.state.books[0]
        assert book["honors"]["commerce"] == "mabang"
        contract, = game.state.assurances.values()
        own = game.state.orders["order:1"].receipt
        honor = book["honor_receipts"]["commerce"]
        assert session.evidence("mabang", honor)["data"]["evidence"] == [own, contract.receipt]
        assert session.evidence("stone", honor)["data"]["evidence"] == [own]


@pytest.mark.parametrize("first_user", ["lantern", "stone"])
def test_first_public_trial_pays_carrier_only_when_bound_order_adopts_the_works(scenario, tmp_path, first_user):
    config = scenario.model_dump()
    config["factions"]["mabang"]["stock"]["R"] = {"wood": 1}
    config["factions"]["stone"]["stock"]["W"] = {"wood": 3}
    config["projects"]["ridge"].update(initially_approved=True, work_seconds=5, survey_node="")
    trial = Scenario.model_validate(config)
    db = tmp_path / "ridge.sqlite"
    with closing(Session(trial, db)) as session:
        session.set_clock(False)
        submit(session, "stone", "invest", "ridge", parameters={"wood": 3})
        submit(session, "mabang", "build", "mabang:worker:1", parameters={"project": "ridge"})
        submit(session, "mabang", "guard", "mabang:guard:1", parameters={"target": "F"})
        submit(session, "mabang", "claim", "mabang:wagon:1", parameters={"order": "order:1", "return_node": ""})
        session.advance(42)
        project = session.game.state.projects["ridge"]
        assert project.state == "open" and project.investment == {"stone": 3}
        assert project.work_factions == ["mabang"]
        issue(session, "lantern", "claim", "lantern:wagon:1", order="order:2",
              route=["L-T", "W-T", "W-R", "R-C"], return_node="")
        wanted, = (q for q in session.view("mabang")["assurance"]["quotes"] if q["kind"] == "trial")
        assert wanted["node"] == "R" and wanted["project"] == "ridge"
        submit(session, "mabang", **wanted["command"])
        submit(session, "lantern", "hold", "lantern:wagon:1")
        session.advance(1)
        apply_visible(session, "lantern", "accept_assurance")
        if first_user == "stone":
            market = session.game.market
            new_order = market.open_orders()[0].id
            issue(session, "stone", "claim", "stone:wagon:1", order=new_order,
                  route=["S-W", "W-R", "R-C"], return_node="")
            session.advance(25)
            assert project.state == "adopted"
        issue(session, "lantern", "resume", "lantern:wagon:1")
        session.advance(45)
        record, = session.game.state.assurances.values()
        assert project.state == "adopted"
        assert session.game.event(project.adopted_receipt).data["faction"] == first_user
        assert record.state == ("fulfilled" if first_user == "lantern" else "refunded")
        assert session.game.state.orders["order:2"].state == "delivered"
        assert session.game.economy.stock("lantern", "R", "wood") == int(first_user == "lantern")
        assert session.game.economy.stock("mabang", "R", "wood") == int(first_user == "stone")
        session.game.materials.validate()
    assert Replay.read(db).verify()["verified"]


def test_gate_declines_stale_simultaneous_signature_and_tracks_ordinary_lane_priority(scenario, tmp_path):
    with closing(Session(scenario, tmp_path / "queue.sqlite")) as session:
        gate_opening(session)
        state = session.game.state
        offer, = state.assurances.values()
        # The sponsor occupies the shared lane before the carrier signs. The
        # guarantee neither evicts the existing vehicle nor grants a return pass.
        submit(session, "mabang", "move", "mabang:wagon:1", parameters={"target": "F", "route": ["F-C"]})
        session.advance(1)
        claim = next(c for c in session.view("lantern")["assurance"]["actions"] if c["action"] == "accept_assurance")
        first = submit(session, "lantern", **claim)
        second = submit(session, "lantern", **claim)
        session.advance(1)
        state = session.game.state
        assert state.receipts["lantern/" + first.command_id].status == "accepted"
        assert state.receipts["lantern/" + second.command_id].reason == "stale_assurance"
        wagon = state.squads["lantern:wagon:1"]
        assert session.game.navigation.access(wagon, "F-C", "F", state.second).allowed
        assert not session.game.navigation.access(wagon, "F-C", "C", state.second).allowed
        assert not session.game.market.route_operates(wagon, "L", ["L-F", "F-C"], at=state.second)
        session.advance(30)
        record = session.game.state.assurances[offer.id]
        passage = next(e for e in session.game.state.events if e.kind == "road.passed"
                       and e.data["unit"] == "mabang:wagon:1" and e.data["from"] == "C")
        assert record.state == "fulfilled" and session.game.event(record.entry).second >= passage.second
        assert sum(e.kind == "assurance.signed" for e in state.events) == 1


def test_public_rules_suppress_assurance_commands_and_preserve_legacy_scoreboard(scenario, tmp_path):
    classic = scenario.model_copy(update={"assurance_enabled": False})
    db = tmp_path / "classic.sqlite"
    with closing(Session(classic, db)) as session:
        assert session.view("mabang")["assurance"] == {"enabled": False, "contracts": {}, "quotes": [], "actions": []}
        session.set_clock(False)
        attempt = submit(session, "mabang", "offer_assurance", "order:1", parameters={"edge": "F-C"})
        session.advance(classic.season_seconds)
        assert session.game.state.receipts["mabang/" + attempt.command_id].reason == "assurance_disabled"
        assert "score" not in session.game.state.books[0]["standings"]["mabang"]
    assert Replay.read(db).verify()["verified"]


@pytest.mark.parametrize("extra_self_delivery", [False, True])
def test_season_uses_last_scoring_delivery_and_only_actual_entrances(scenario, tmp_path, extra_self_delivery):
    db = tmp_path / "season.sqlite"
    with closing(Session(scenario, db)) as session:
        session.set_clock(False)
        submit(session, "mabang", "guard", "mabang:guard:1", parameters={"target": "F"})
        for i, faction in enumerate(("mabang", "lantern"), 1):
            submit(session, faction, "claim", f"{faction}:wagon:1",
                   parameters={"order": f"order:{i}"})
        session.advance(42)
        state = session.game.state
        assert all(state.orders[f"order:{i}"].state == "delivered" for i in (1, 2))
        order = session.game.market.open_orders()[0]
        issue(session, "lantern", "claim", "lantern:wagon:1", order=order.id, route=["L-F", "F-C"])
        issue(session, "mabang", "set_gate", "F-C", mode="restricted")
        quote, = session.view("mabang")["assurance"]["quotes"]
        submit(session, "mabang", **quote["command"])
        session.advance(1)
        apply_visible(session, "lantern", "accept_assurance")
        signed_second = state.second
        session.advance(18)
        assert order.state == "delivered" and order.delivered > signed_second
        issue(session, "mabang", "set_gate", "F-C", mode="open")
        if extra_self_delivery:
            while not session.game.market.open_orders() and not state.intermission:
                session.advance(1)
            extra = session.game.market.open_orders()[0]
            issue(session, "mabang", "claim", "mabang:wagon:1", order=extra.id)
        session.advance(200)
        book, = state.books
        a, b = book["standings"]["mabang"], book["standings"]["lantern"]
        assert a["qualified"] and b["qualified"]
        assert b["score"] == b["delivered"] == 2 and a["score"] == (3 if extra_self_delivery else 2)
        assert a["assisted_orders"] == [order.id] and a["entrances"] == ["F-C"]
        assert book["winner"] == ("mabang" if extra_self_delivery else "")
        if not extra_self_delivery:
            assert a["last_score"] == b["last_score"] == order.delivered
            assert a["last_delivery"] < order.delivered
    replay = Replay.read(db)
    assert replay.verify()["verified"]
    branch = tmp_path / "signed.sqlite"
    replay.fork(signed_second, branch)
    with closing(Session(scenario, branch)) as forked:
        assert forked.view("mabang")["assurance"]["contracts"]["assurance:1"]["state"] == "active"
        apply_visible(forked, "mabang", "withdraw_assurance")
        assert forked.game.economy.stock("lantern", "F", "wood") == 1
    assert Replay.read(branch).verify()["verified"]


def test_third_party_contest_temporarily_suspends_only_admission(scenario, tmp_path):
    db = tmp_path / "contest.sqlite"
    with closing(Session(scenario, db)) as session:
        gate_opening(session)
        submit(session, "lantern", "hold", "lantern:wagon:1")
        submit(session, "stone", "guard", "stone:guard:1", parameters={"target": "F"})
        apply_visible(session, "lantern", "accept_assurance")
        session.advance(14)
        state = session.game.state
        assert state.sites["F"].contested
        record, = session.view("lantern")["assurance"]["contracts"].values()
        assert record["status"] == "suspended" and record["suspension"] == "gate_contested"
        issue(session, "lantern", "resume", "lantern:wagon:1")
        assert not state.squads["lantern:wagon:1"].leg
        issue(session, "stone", "retreat", "stone:guard:1")
        session.advance(18)
        assert state.assurances[record["id"]].state == "fulfilled"
        assert session.game.economy.stock("mabang", "F", "wood") == 2
    assert Replay.read(db).verify()["verified"]


def test_assurance_forecast_uses_visible_approach_and_contract_receipts_stay_scoped(scenario):
    with closing(Session(scenario, None)) as session:
        gate_opening(session)
        record, = session.view("mabang")["assurance"]["contracts"].values()
        assert record["estimated_finish"] and record["can_meet_deadline"]
        assert session.view()["assurance"]["contracts"] == {}
        with pytest.raises(RuleError, match="unknown_receipt"):
            session.evidence("stone", record["receipt"])
        foreign = submit(session, "stone", "accept_assurance", record["id"], if_version=record["version"])
        session.advance(1)
        assert session.game.state.receipts["stone/" + foreign.command_id].reason == "unknown_assurance"
        session.advance(3)
        terms, = session.view("mabang")["assurance"]["contracts"].values()
        assert terms["arrival_at_gate"] is not None and terms["queue_seconds"] == 0
        assert terms["estimated_finish"] == terms["arrival_at_gate"] + scenario.edges["F-C"].seconds + scenario.transfer_seconds
        assert terms["can_meet_deadline"]


def test_two_sponsors_cannot_cover_the_same_order_or_reopen_a_used_slot(scenario, tmp_path):
    config = scenario.model_dump()
    config["factions"]["stone"]["stock"]["T"] = {"wood": 1}
    with closing(Session(Scenario.model_validate(config), tmp_path / "competing.sqlite")) as session:
        session.set_clock(False)
        submit(session, "mabang", "guard", "mabang:guard:1", parameters={"target": "F"})
        submit(session, "stone", "guard", "stone:guard:1", parameters={"target": "T"})
        submit(session, "lantern", "build", "lantern:worker:1", parameters={"project": "beacon"})
        submit(session, "mabang", "claim", "mabang:wagon:1", parameters={"order": "order:1"})
        submit(session, "stone", "claim", "stone:wagon:1", parameters={"order": "order:2"})
        session.advance(45)
        state = session.game.state
        assert state.orders["order:1"].state == state.orders["order:2"].state == "delivered"
        order = session.game.market.open_orders()[0]
        issue(session, "lantern", "claim", "lantern:wagon:1", order=order.id, route=["L-F", "F-C"])
        for sponsor in ("mabang", "stone"):
            quote, = session.view(sponsor)["assurance"]["quotes"]
            submit(session, sponsor, **quote["command"])
        session.advance(1)
        actions = [a for a in session.view("lantern")["assurance"]["actions"] if a["action"] == "accept_assurance"]
        assert len(actions) == 2
        submitted = [submit(session, "lantern", **action) for action in actions]
        session.advance(1)
        state = session.game.state
        assert [state.receipts["lantern/" + c.command_id].status for c in submitted] == ["accepted", "rejected"]
        signed, = (a for a in state.assurances.values() if a.signed is not None)
        other, = (a for a in state.assurances.values() if a.id != signed.id)
        assert other.state == "withdrawn" and other.reason == "assurance_slot_used"
        apply_visible(session, signed.sponsor, "withdraw_assurance")
        attempted = submit(session, other.sponsor, "offer_assurance", order.id, parameters={"edge": other.edge})
        session.advance(1)
        assert session.game.state.receipts[other.sponsor + "/" + attempted.command_id].reason == "assurance_slot_used"
        session.game.materials.validate()


def test_auto_route_guarantee_accounts_for_loading_without_sharing_private_cargo(tmp_path):
    from sim2.bridge.rts.rules import RulesCommander

    scenario = Scenario.from_package(Path(__file__).parents[1] / "worlds" / "three_banners", scoring="assurance")
    path = tmp_path / "loading-at-gate.sqlite"
    wagon = "lantern:wagon:1"
    with closing(Session(scenario, path)) as session:
        session.set_clock(False)
        submit(session, "mabang", "guard", "mabang:guard:1", parameters={"target": "F"})
        submit(session, "mabang", "claim", "mabang:wagon:1", parameters={"order": "order:1", "return_node": ""})
        submit(session, "mabang", "haul", "mabang:worker:1",
               parameters={"source": "M", "target": "F", "resource": "wood", "amount": 1})
        submit(session, "lantern", "haul", wagon,
               parameters={"source": "L", "target": "F", "resource": "grain", "amount": 2})
        session.advance(530)
        issue(session, "lantern", "claim", wagon, order="order:2", return_node="")
        offer, = session.view("mabang")["assurance"]["quotes"]
        assert offer["estimated_finish"] is None
        submit(session, "mabang", **offer["command"])
        submit(session, "mabang", "set_gate", "F-C", parameters={"mode": "restricted"})
        session.advance(1)
        buyer = session.view("lantern")
        terms, = buyer["assurance"]["contracts"].values()
        assert not buyer["units"][wagon]["job"]["route_locked"]
        assert terms["arrival_at_gate"] == buyer["units"][wagon]["job"]["finish"] == 591
        assert terms["estimated_finish"] == 771
        accept, = RulesCommander.assurance_choices(buyer)
        assert accept["action"] == "accept_assurance"
        submit(session, "lantern", **accept)
        session.advance(250)
        assert session.view("lantern")["orders"]["order:2"]["delivered"] == terms["estimated_finish"]
        assert session.view("mabang")["assurance"]["contracts"][terms["id"]]["state"] == "fulfilled"
    assert Replay.read(path).verify()["verified"]
