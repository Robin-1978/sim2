from contextlib import closing
from types import SimpleNamespace

import pytest

from sim2.bridge.rts.competition import Competition
from sim2.bridge.rts.industry import propose_charter
from sim2.bridge.rts.models import ModelCommanders
from sim2.bridge.rts.strategy import assessment, commitment, recheck
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command, RuleError
from sim2.world.rts.scenario import Scenario
from worlds import world_path


def valley():
    return Scenario.from_package(world_path("three_banners"), scoring="valley")


def send(session, side="mabang", **draft):
    v = session.view(side)
    ticket = f"player-{v['world_second']}"
    epoch = v["control"][side]["epoch"]
    session.submit(side, "agent", Command(command_id=ticket, controller_epoch=epoch, **draft))
    session.advance(1)
    return session.game.state.receipts[session.game.key(side, ticket)]


def opportunity(session):
    session.configure_opponents("agent")
    session.set_clock(False)
    assert not session.role_work("inventor")
    session.advance(720)
    work = session.role_work("inventor")
    assert work["market_short"] and len(set(work["evidence"])) == 2
    return work


def test_public_invention_rejects_private_facts_and_invalid_effects(tmp_path):
    db = tmp_path / "city.sqlite"
    with closing(Session(valley(), db)) as s:
        work = opportunity(s)
        law = propose_charter(work)
        for bad_work, proposal, code in [
            ({**work, "evidence": [999]}, law, "stale_invention_evidence"),
            (work, {**law, "reserve": -1}, "invalid_charter"),
            (work, {**law, "effect": "grant"}, "invalid_charter"),
            (work, {**law, "statute": "[伪造]"}, "invalid_charter"),
        ]:
            with pytest.raises(RuleError, match=code):
                s.submit_role("inventor", 720, bad_work, proposal)
        assert "industry" not in s.view(observer=True)
        s.submit_role("inventor", 720, work, law)
        assert not s.role_work("inventor")
        assert not s.view(observer=True)["industry"]["options"]
        with pytest.raises(RuleError, match="stale_invention_evidence"):
            s.submit_role("inventor", 720, work, law)
        assert len(s.game.state.charters) == 1
        s.advance(1440)
        s.continue_unattended()
        s.advance(720)
        another = s.role_work("inventor")
        assert another["predecessors"][0]["product"] == law["product"]
        with pytest.raises(RuleError, match="duplicate_charter"):
            s.submit_role("inventor", 2880, another, {**law, "statute": "换名令", "product": "伪新物"})
    assert Replay.read(db).verify()["verified"]


def test_statute_controls_construction_conversion_and_reentry(tmp_path):
    db = tmp_path / "branch.sqlite"
    with closing(Session(valley(), db)) as s:
        work = opportunity(s)
        law = {**propose_charter(work), "material": "grain", "reserve": 4, "target": 5}
        s.submit_role("inventor", 720, work, law)
        offer, = s.view("mabang")["industry"]["options"]
        assert send(s, **{**offer, "object_id": "S"}).reason == "invalid_workshop"
        assert send(s, **{**offer, "parameters": {**offer["parameters"], "bogus": True}}).status == "rejected"
        assert s.view("mabang")["stocks"]["M"]["wood"] == 4 and not s.game.state.workshops
        assert send(s, **offer).status == "accepted"
        assert send(s, **offer).reason == "workshop_changed"
        s.advance(118)
        assert s.view("mabang")["stocks"]["M"] == {"wood": 3, "grain": 6}
        s.advance(1)
        assert s.view("mabang")["stocks"]["M"] == {"wood": 3, "grain": 5}
        assert "finish" not in s.view("stone")["industry"]["branches"]["mabang"]
        assert "version" not in s.view("stone")["industry"]["branches"]["mabang"]
        assert s.view("mabang")["industry"]["branches"]["mabang"]["finish"] == 1023
        assert send(s, action="regulate", object_id="M",
                    parameters={"charter": "1", "version": 1, "enabled": False}).status == "accepted"
    with closing(Session(valley(), db)) as s:
        s.advance(178)
        assert s.view("mabang")["stocks"]["M"]["wood"] == 3
        s.advance(1)
        assert s.view("mabang")["stocks"]["M"] == {"wood": 4, "grain": 5}
        assert send(s, action="regulate", object_id="M",
                    parameters={"charter": "1", "version": 1, "enabled": True}).reason == "workshop_changed"
        s.advance(2000)
        s.continue_unattended()
        branch = s.view("mabang")["industry"]["branches"]["mabang"]
        assert branch["uses"] == 1 and not branch["enabled"]
        assert sum(e.kind == "industry.adopted" for e in s.game.state.events) == 1
    assert Replay.read(db).verify()["verified"]


def test_admission_and_harvest_require_actual_production():
    with closing(Session(valley(), None)) as s:
        work = opportunity(s)
        s.submit_role("inventor", 720, work, {**propose_charter(work), "admission": "carrier"})
        assert not s.view("mabang")["industry"]["options"]
        assert send(s, action="establish", object_id="M",
                    parameters={"charter": "1", "prior": ""}).reason == "charter_ineligible"
    with closing(Session(valley(), None)) as s:
        work = opportunity(s)
        s.submit_role("inventor", 720, work, {**propose_charter(work), "material": "grain",
                                            "allocation": "harvest", "target": 6})
        send(s, **s.view("mabang")["industry"]["options"][0])
        s.advance(365)
        assert s.game.state.workshops["mabang"].product
        assert not s.game.state.industry_uses
        assert send(s, action="collect", object_id="mabang:worker:1", if_version=1,
                    parameters={"resource": "wood", "target": "M"}).status == "accepted"
        assert not s.game.state.industry_uses
        s.advance(400)
        assert s.game.state.industry_uses == {"1": 1}
        assert s.view("mabang")["stocks"]["M"]["wood"] == 5 + s.scenario.camp_wood_yield
        s.game.materials.validate()


def test_scope_memory_pivot_and_recheck(tmp_path):
    db = tmp_path / "mandate.sqlite"
    with closing(Session(valley(), db)) as s:
        side = "mabang"
        epoch = s.set_controller(side, "agent")
        initial = assessment(s.view(side), "commerce")
        plan = commitment(initial, {"path": "defense", "fallback": "commerce", "switch_if": "season_lost",
                                    "milestone": "守双岗", "next_season": "留粮转运"})
        s.submit_plan(side, 0, epoch, {"strategy": plan}, [])
        assert not s.view("stone")["plan"]
        s.set_clock(False)
        s.advance(2160)
        s.continue_unattended()
    with closing(Session(valley(), db)) as s:
        later = assessment(s.view(side), "defense")
        assert later["previous"]["next_season"] == "留粮转运"
        assert "season_lost" in later["alerts"] and later["active"] == "commerce"
        assert commitment(later, None)["pivots"] == 1
        stale = Command(command_id="test", action="collect", object_id="mabang:worker:1",
                        controller_epoch=epoch, if_version=300)
        screened = []
        assert not recheck([stale], s.view(side), screened)
        assert screened[0]["reason"] == "unit_changed_during_planning"
        s.set_controller(side, "player")
        assert not assessment(s.view(side), "commerce")["previous"]


def test_rules_campaign_can_adopt_an_earned_charter(tmp_path):
    db = tmp_path / "offline.sqlite"
    with closing(Session(valley(), db)) as s:
        runner = Competition(s, local_innovation=True)
        runner.complete_season()
        assert s.game.state.charters and s.game.state.workshops
        assert any(e.kind == "industry.adopted" for e in s.game.state.events)
    assert Replay.read(db).verify()["verified"]


def test_two_reviews_and_stalled_construction_trigger():
    with closing(Session(valley(), None)) as s:
        side = "stone"
        epoch = s.set_controller(side, "agent")
        start = assessment(s.view(side), "works")
        policy = {"path": "works", "fallback": "commerce", "switch_if": "stalled",
                  "milestone": "给烽台投两木", "next_season": "接续工程"}
        old = commitment(start, policy)
        s.submit_plan(side, 0, epoch, {"strategy": old}, [])
        s.set_clock(False)
        s.advance(240)
        first = assessment(s.view(side), "works")
        challenger = dict(policy, path="defense")
        pending = commitment(first, challenger)
        assert pending["path"] == "works" and pending["candidate"] == "defense"
        s.submit_plan(side, 240, epoch, {"strategy": pending}, [])
        s.advance(240)
        second = assessment(s.view(side), "works")
        assert commitment(second, challenger)["path"] == "defense"
        assert commitment(second, policy)["candidate"] == ""
        s.advance(240)
        stuck = assessment(s.view(side), "works")
        assert "stalled" in stuck["alerts"] and stuck["active"] == "commerce"
        assert commitment(stuck, None)["progress_since"] == 720
        funded = s.view(side)
        funded["projects"]["beacon"]["investment"][side] = 1
        assert "stalled" not in assessment(funded, "works")["alerts"]


def test_live_claim_recheck_preserves_independent_orders():
    with closing(Session(valley(), None)) as s:
        v = s.view("mabang")
        claim = Command(command_id="claim", action="claim", object_id="mabang:wagon:1",
                        controller_epoch=1, if_version=1, parameters={"order": "order:1"})
        work = Command(command_id="labor", action="collect", object_id="mabang:worker:1",
                       controller_epoch=1, if_version=1, parameters={"resource": "grain", "target": "M"})
        rejected = []
        assert recheck([claim, work], v, rejected, s) == [claim, work]
        claim.parameters["order"] = "unknown"
        assert recheck([claim, work], v, rejected, s) == [work]
        assert rejected[-1]["reason"] == "order_not_open"
        claim.parameters.update(order="order:1", route=[{}])
        assert recheck([claim, work], v, rejected, s) == [work]
        assert rejected[-1]["reason"] == "invalid_route"
        v["units"][claim.object_id]["leg"] = {"arrives": 1}
        assert recheck([claim, work], v, rejected, s) == [work]
        assert rejected[-1]["reason"] == "unit_changed_during_planning"


def test_repeated_invalid_laws_end_review_and_offline_avoids_previous_signature():
    with closing(Session(valley(), None)) as s:
        work = opportunity(s)
        law = propose_charter(work)
        another = propose_charter({**work, "predecessors": [law]})
        assert another["reserve"] != law["reserve"]
        for attempt in range(3):
            assert s.role_work("inventor")["rejected_attempts"] == attempt
            s.audit_plan("inventor", 720, "duplicate_charter")
        assert not s.role_work("inventor")
        with pytest.raises(RuleError, match="stale_invention_evidence"):
            s.submit_role("inventor", 720, work, law)


def test_remote_cargo_aliases_keep_target_and_budget():
    with closing(Session(valley(), None)) as s:
        view = s.view("stone")
        wagon = "stone:wagon:1"
        turn = SimpleNamespace(second=0, epoch=1, context={
            "units": [view["units"][wagon]], "permits": [], "exchanges": [],
            "projects": view["projects"], "road_map": view["edges"], "nodes": view["nodes"],
        })
        params = {"cargo": "wood", "destination": "T", "source": "S", "amount": 2}
        draft = {"action": "haul", "object_id": wagon, "parameters": params}
        orders, screened = ModelCommanders._commands(turn, [draft])
        assert orders[0].parameters == {"resource": "wood", "target": "T", "source": "S", "amount": 2}
        assert recheck(orders, view, screened) and not screened
        params["amount"] = 200
        orders, screened = ModelCommanders._commands(turn, [draft])
        assert not recheck(orders, view, screened)
        assert screened[0]["reason"] == "cargo_capacity"


def test_live_investment_and_permit_rechecked_before_submission():
    with closing(Session(valley(), None)) as s:
        work = opportunity(s)
        s.submit_role("inventor", 720, work, propose_charter(work))
        offer, = s.view("mabang")["industry"]["options"]
        establish = Command(command_id="build", controller_epoch=1, **offer)
        assert recheck([establish], s.view("mabang"), []) == [establish]
        assert send(s, **offer).status == "accepted"
        screened = []
        assert not recheck([establish], s.view("mabang"), screened)
        assert screened[-1]["reason"] == "charter_unavailable"

        view = s.view("lantern")
        view["permits"]["permit:1"] = {"state": "offered", "until": 900, "starts": 0, "version": 1,
                                       "node": "F", "seller": "mabang", "proposed_by": "mabang"}
        permit = Command(command_id="accept", object_id="permit:1", action="accept_permit",
                         controller_epoch=1, if_version=1)
        paired = Command(command_id="move", object_id="lantern:wagon:1", action="claim",
                         controller_epoch=1, if_version=1, parameters={"requires_permit": "permit:1"})
        view["visible_nodes"] = ["F"]
        assert not recheck([paired, permit], view, screened)
        assert [r["reason"] for r in screened[-2:]] == ["required_permit_inactive", "requires_staffed_gate"]
        view["visible_nodes"] = []
        assert recheck([permit], view, []) == [permit]
