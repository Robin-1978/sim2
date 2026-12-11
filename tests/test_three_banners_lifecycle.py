from contextlib import closing
from unittest.mock import patch

import pytest
from worlds import world_path

from sim2.api.rts import DesktopServer
from sim2.bridge.rts.rules import RulesCommander
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command, RuleError, initial_match
from sim2.world.rts.scenario import Scenario


def issue(session, faction, action, unit, **parameters):
    state = session.game.state
    squad = state.squads.get(unit)
    old = (squad.replacement or squad.job) if squad else None
    command = Command(command_id=f"{action}-{len(state.requests)}", action=action, object_id=unit,
                      controller_epoch=state.control[faction].epoch, if_version=squad.version if squad else None,
                      replaces=old.command_id if old else "", parameters=parameters)
    session.submit(faction, state.control[faction].kind, command)
    session.advance(1)
    return session.game.state.receipts[f"{faction}/{command.command_id}"]


@pytest.mark.parametrize(("map_id", "duration"), [("three_banners", 300), ("three_banners_reed_delta", 480),
                                                   ("three_banners_red_pass", 510), ("three_banners_tea_pass", 335)])
@pytest.mark.parametrize("slack", [0, 1])
def test_claim_quote_matches_last_possible_departure(map_id, duration, slack):
    scenario = Scenario.from_package(world_path(map_id))
    with closing(Session(scenario, None)) as session:
        session.set_clock(False)
        session.advance(scenario.season_seconds - duration - slack)
        request = session.forecast("mabang", "mabang:wagon:1", "C", delivery=True, entrance="F-C", order_id="order:1")
        response = issue(session, "mabang", "claim", "mabang:wagon:1", order="order:1", route=request["route"])
        if slack:
            assert request["finish"] == request["deadline"] == scenario.season_seconds
            assert response.status == "accepted"
            session.advance(duration)
            assert session.view("mabang")["orders"]["order:1"]["delivered"] == request["finish"]
        else:
            assert request["finish"] == request["deadline"] + 1
            if map_id == "three_banners_reed_delta":
                assert response.reason == "selected_route_misses_deadline"
                alternate = session.forecast("mabang", "mabang:wagon:1", "C", delivery=True, order_id="order:1")
                assert alternate["route"][-1] == "L-C" and alternate["finish"] <= alternate["deadline"]
                assert issue(session, "mabang", "claim", "mabang:wagon:1", order="order:1",
                             route=alternate["route"]).status == "accepted"
            else:
                assert response.reason == "no_route_within_deadline"


def test_scout_must_reach_destination_before_observing_its_neighbours(tmp_path):
    scenario = Scenario.from_package(world_path("three_banners"))
    db = tmp_path / "scout.sqlite"
    guard = "mabang:guard:1"
    with closing(Session(scenario, db)) as session:
        session.set_clock(False)
        assert issue(session, "mabang", "move", guard, target="F").status == "accepted"
        session.advance(119)
        former = session.view("mabang")
        assert "L" not in former["visible_nodes"] and not former["sightings"]
        assert "lantern:wagon:1" not in former["units"]
        session.advance(1)
        seen = session.view("mabang")
        assert seen["units"]["lantern:wagon:1"]["observed"] == 121
        assert issue(session, "mabang", "move", guard, target="M").status == "accepted"
        session.advance(180)
        past = session.view("mabang")
        assert "lantern:wagon:1" not in past["units"] and past["sightings"]["lantern:wagon:1"]["observed"] == 241
        from sim2.bridge.rts.models import ModelCommanders
        commander = ModelCommanders.__new__(ModelCommanders)
        commander.session, commander.options = session, RulesCommander()
        context = commander._input(past)
        dated = {u["id"]: u for u in context["last_seen_enemies"]}
        assert dated["lantern:wagon:1"]["observed"] == 241
        assert "lantern:wagon:1" not in {u["id"] for u in context["enemy_sightings"]}
        assert not ({"job", "cargo", "dispatch"} & dated["lantern:wagon:1"].keys())
    assert Replay.read(db).verify()["verified"]


@pytest.mark.parametrize("returned", [False, True])
def test_legacy_scout_replays_old_radius_until_logged_upgrade(tmp_path, returned):
    scenario = Scenario.from_package(world_path("three_banners"))
    db = tmp_path / "old-scout.sqlite"
    start = initial_match(scenario).model_copy(update={"rules_protocol": 1})
    with patch("sim2.platform.rts.engine.initial_match", return_value=start), closing(Session(scenario, db)) as old:
        old.set_clock(False)
        assert issue(old, "mabang", "move", "mabang:guard:1", target="F").status == "accepted"
        assert "lantern:wagon:1" in old.view("mabang")["units"]
        if returned:
            old.advance(120)
            issue(old, "mabang", "move", "mabang:guard:1", target="M")
            old.advance(120)
    assert Replay.read(db).verify()["verified"]
    with closing(Session(scenario, db)) as live:
        view = live.view("mabang")
        assert "lantern:wagon:1" not in view["units"]
        if returned:
            assert view["sightings"]["lantern:wagon:1"]["observed"] == 241
        else:
            assert "lantern:wagon:1" not in view["sightings"]
            live.advance(120)
            assert "lantern:wagon:1" in live.view("mabang")["units"]
    replay = Replay.read(db)
    assert replay.verify()["verified"]
    assert [entry.action for entry in replay.inputs].count("upgrade_rules_protocol") == 1


def test_project_quotes_and_rules_resume_only_when_active_crew_leaves():
    scenario = Scenario.from_package(world_path("three_banners"))
    config = scenario.model_dump()
    config["factions"]["lantern"]["stock"]["T"] = {"wood": 2}
    with closing(Session(Scenario.model_validate(config), None)) as session:
        session.set_clock(False)
        assert issue(session, "lantern", "build", "lantern:worker:1", project="beacon").status == "accepted"
        session.advance(120)

        def preview(unit, target, delivery, entrance, return_exit):
            return session.forecast("stone", unit, target, delivery=delivery, entrance=entrance, return_exit=return_exit)

        view = session.view("stone")
        project = view["projects"]["beacon"]
        assert project["construction_active"] and not project["funding"]["work"]
        drafts = RulesCommander().propose(view, preview)
        assert not any(draft["action"] == "build" and draft["parameters"]["project"] == "beacon" for draft in drafts)
        assert issue(session, "lantern", "cancel", "lantern:worker:1").status == "accepted"
        project = session.view("stone")["projects"]["beacon"]
        assert project["state"] == "building" and not project["construction_active"] and project["funding"]["work"]


@pytest.mark.parametrize("managed", [False, True])
def test_abandoned_commander_expires_but_polling_observer_does_not_pause(managed, monkeypatch):
    scenario = Scenario.from_package(world_path("three_banners"))
    now = 1.0
    monkeypatch.setattr("sim2.api.rts.monotonic", lambda: now)
    with closing(Session(scenario, None)) as session, DesktopServer(0, session, managed=managed) as server:
        commander = server.connect()["token"]
        server.switch(commander, "mabang")
        observer = server.connect()["token"]
        session.set_clock(False)
        now += server.lease_seconds - 1
        assert server.authenticate(commander) == "mabang" and server.authenticate(observer) == ""
        server.disconnect(observer)
        assert not session.clock()["paused"]
        observer = server.connect()["token"]
        now += server.lease_seconds - 1
        assert server.authenticate(observer) == ""
        now += 2
        server.service_actions()
        assert server.authenticate(commander) is None and server.authenticate(observer) == ""
        assert session.clock()["paused"] == managed
        assert session.player_faction() == ("mabang" if managed else "")
        with pytest.raises(RuleError, match="session_required"):
            server.switch(commander, "stone")
        server.switch(observer, "stone")
        assert session.player_faction() == "stone"
