from collections import Counter
from contextlib import closing
from pathlib import Path
from subprocess import run

import pytest

from sim2.bridge.rts.competition import Competition
from sim2.platform.rts.engine import Game
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.rights import permit_detail
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command, RuleError
from sim2.platform.rts.views import snapshot
from sim2.world.rts.scenario import Scenario


@pytest.mark.parametrize("headless", [False, True], ids=["desktop", "headless"])
def test_desktop_launcher_keeps_engine_options_before_game_arguments(tmp_path, monkeypatch, headless):
    root = Path(__file__).resolve().parents[1]
    fake_godot = tmp_path / "godot"
    fake_godot.write_text("#!/usr/bin/env bash\nprintf '%s\\0' \"$@\"\n", encoding="utf-8")
    fake_godot.chmod(0o755)
    monkeypatch.setenv("THREE_BANNERS_GODOT", str(fake_godot))
    save = str(tmp_path / "save with spaces.sqlite3")
    play_options = ["--headless"] if headless else []

    result = run(
        ["bash", str(root / "scripts/three-banners"), "play", *play_options, "--db", save],
        check=True, capture_output=True, text=True, timeout=10,
    )

    project = str(root / "prototypes/three_banners")
    engine_options = ["--headless", "--audio-driver", "Dummy"] if headless else []
    assert result.stdout.split("\0")[:-1] == [
        "--path", project, "--headless", "--quiet", "--import",
        "--path", project, *engine_options, "--", "--db", save,
    ]


@pytest.fixture
def scenario():
    return Scenario.from_package(Path(__file__).parents[1] / "worlds" / "three_banners")


def make_command(game, faction, action, id_, *, name="", version=None, **parameters):
    unit = game.state.squads.get(id_)
    control = game.state.control[faction]
    current = unit.replacement or unit.job if unit else None
    return Command(
        command_id=name or f"test:{game.state.revision}",
        action=action,
        object_id=id_,
        controller_epoch=control.epoch,
        if_version=unit.version if unit else version,
        replaces=current.command_id if current else "",
        parameters=parameters,
    )


def issue(game, faction, action, id_, **parameters):
    command = make_command(game, faction, action, id_, **parameters)
    return game.enqueue(faction, game.state.control[faction].kind, command), command


def submit(session, faction, action, id_, **parameters):
    command = make_command(session.game, faction, action, id_, **parameters)
    return session.submit(faction, session.game.state.control[faction].kind, command)


def accepted(game, faction, command):
    receipt = game.state.receipts[game.key(faction, command.command_id)]
    assert receipt.status == "accepted", receipt


@pytest.mark.parametrize(("resource", "seconds"), [("wood", 30), ("grain", 60)])
def test_resource_transfer_timing_matches_the_reservation_and_receipts(scenario, resource, seconds):
    side, wagon = "lantern", "lantern:wagon:1"
    with closing(Session(scenario, None)) as session:
        start = session.view(side, timing=True)
        assert start["timing"]["transfer_by_resource"].get(resource, start["timing"]["transfer"]) == seconds
        session.set_clock(False)
        submit(session, side, "load", wagon, resource=resource, amount=1)
        session.advance(1)
        job = session.view(side)["units"][wagon]["job"]
        assert job["finish"] == 1 + seconds
        session.advance(seconds - 1)
        assert not session.view(side)["units"][wagon]["cargo"].get(resource)
        session.advance(1)
        assert session.view(side)["units"][wagon]["cargo"][resource] == 1
        submit(session, side, "unload", wagon, resource=resource, amount=1)
        session.advance(1 + seconds)
        events = [e for e in session.game.state.events if e.kind in ("cargo.load", "cargo.unload")]
        assert [(e.kind, e.second) for e in events] == [("cargo.load", 1 + seconds), ("cargo.unload", 2 + 2 * seconds)]
        assert session.view(side)["stocks"]["L"][resource] == start["stocks"]["L"][resource]


def test_rts_views_remain_at_the_read_revision_after_production_and_season_review(scenario):
    faction, home = "mabang", "M"
    with closing(Session(scenario, None)) as session:
        own = session.view(faction)
        observer = session.view(observer=True)
        starting = own["stocks"][home]["grain"]
        session.set_clock(False)
        submit(session, faction, "collect", "mabang:worker:1", target=home, resource="grain")
        session.advance(scenario.season_seconds)
        ended = session.view(faction)
        assert ended["stocks"][home]["grain"] == starting + scenario.grain_yield
        assert own["stocks"][home]["grain"] == observer["stocks"][home][faction]["grain"] == starting
        assert own["books"] == observer["books"] == [] and len(ended["books"]) == 1
        assert own["revision"] == observer["revision"] < ended["revision"]
        ended["stocks"][home]["grain"] = 0
        ended["books"][0]["standings"][faction].clear()
        fresh = session.view(faction)
        assert fresh["stocks"][home]["grain"] == starting + scenario.grain_yield
        assert fresh["books"][0]["standings"][faction]["delivered"] == 0


def test_playtest_report_measures_player_jobs_and_actual_deliveries_only(scenario, tmp_path):
    from scripts.three_banners_playtest import inspect_playtest

    path = tmp_path / "test-pilot.sqlite3"
    faction, wagon, crew = "mabang", "mabang:wagon:1", "mabang:worker:1"
    with closing(Session(scenario, path)) as session:
        session.take_control(faction, "rules")
        session.set_clock(False)
        unload = submit(session, faction, "unload", wagon, resource="grain", amount=1)
        collect = submit(session, faction, "collect", crew, target="M", resource="grain", repeat=True)
        session.advance(1)
        session.configure_opponents("rules")
        session.advance(1)
        session.take_control(faction, "rules")
        session.advance(scenario.transfer_seconds - 1)
        claim = submit(session, faction, "claim", wagon, order="order:1", return_node="")
        session.advance(scenario.season_seconds - session.clock()["world_second"])
        view = session.view(faction)
        delivered = view["orders"]["order:1"]
        assert delivered["state"] == "delivered" and view["intermission"]

    replay = Replay.read(path)
    report = inspect_playtest(replay, faction)
    assert (report["map_id"], report["scoring"], report["assurances"]) == ("three_banners", "freight", [])
    assert report["replay"]["verified"]
    assert report["first_delivery"]["receipt"] == delivered["receipt"]
    assert report["first_delivery"]["entrance"] == "F-C" and report["first_control"]["second"] == 0
    assert report["first_parallel_jobs"] == {
        "second": 1, "units": {wagon: view["receipts"][unload.command_id]["evidence"],
                               crew: view["receipts"][collect.command_id]["evidence"]},
    }
    assert [item["action"] for item in report["manual_cargo_actions"]] == ["unload"]
    assert not report["manual_return_actions"] and report["season_result"]["standing"]["delivered"] == 1
    assert view["receipts"][claim.command_id]["evidence"] in {c["receipt"] for c in report["player_orders"]}
    rival = inspect_playtest(replay, "lantern")
    assert rival["first_control"] is None and rival["first_delivery"] is None and not rival["player_orders"]


def test_delivery_at_inclusive_cutoff_is_atomic_and_durable(scenario, tmp_path):
    path = tmp_path / "match.sqlite3"
    scenario = scenario.model_copy(update={"market": scenario.market.model_copy(update={"order_seconds": 300})})
    with closing(Session(scenario, path)) as session:
        session.take_control("mabang", "rules")
        g = session.game
        wagon = g.state.squads["mabang:wagon:1"]
        command = Command(command_id="claim-01", action="claim", controller_epoch=g.state.control["mabang"].epoch,
                          object_id=wagon.id, if_version=wagon.version, parameters={"order": "order:1"})
        queued = session.submit("mabang", "player", command)
        assert session.submit("mabang", "player", command) == queued
        with pytest.raises(RuleError, match="command_id_conflict"):
            session.submit("mabang", "player", command.model_copy(update={"parameters": {"order": "order:2"}}))
        assert session.advance(5) == 0
        session.set_clock(False)
        session.advance(300)
        assert g.state.orders["order:1"].deadline == 301
        assert g.state.orders["order:1"].state == "claimed"
        assert g.state.squads[wagon.id].cargo == {"grain": 2}
    with closing(Session(scenario, path)) as session:
        session.advance(1)
        view = session.view("mabang")
        assert view["orders"]["order:1"]["state"] == "delivered"
        assert view["orders"]["order:1"]["route"] == ["M-F", "F-C"]
        assert view["market"]["grain"] == 3
        assert view["units"][wagon.id]["cargo"] == {"wood": 1}
        assert session.submit("mabang", "player", command).status == "accepted"
        session.advance(300)
        assert session.view("mabang")["stocks"]["M"] == {"grain": 4, "wood": 5}
        assert sum(event.kind == "order.delivered" for event in session.game.state.events) == 1


def test_arrival_on_cutoff_after_real_queue_cannot_skip_unloading(scenario):
    scenario = scenario.model_copy(update={"market": scenario.market.model_copy(update={"order_seconds": 300})})
    g = Game(scenario)
    g.set_clock(False)
    issue(g, "lantern", "move", "lantern:wagon:1", target="F")
    g.advance(181)
    _, command = issue(g, "mabang", "claim", "mabang:wagon:1", order="order:1")
    g.advance(60)
    accepted(g, "mabang", command)
    issue(g, "lantern", "move", "lantern:wagon:1", target="C")
    g.advance(241)
    order = g.state.orders["order:1"]
    wagon = g.state.squads["mabang:wagon:1"]
    assert order.deadline == order.closed_at == 482
    assert order.state == "expired" and order.receipt == 0
    assert wagon.node == "C" and wagon.cargo == {"grain": 2}
    passage = next(e for e in g.state.events if e.kind == "road.passed" and e.data["unit"] == wagon.id
                   and e.data["to"] == "C")
    assert passage.second == order.deadline
    assert not any(e.kind == "order.delivered" for e in g.state.events)


def test_takeover_invalidates_pending_and_rejected_replacement_preserves_reservation(scenario):
    g = Game(scenario)
    worker = "mabang:worker:1"
    _, old = issue(g, "mabang", "collect", worker, target="M")
    g.control("mabang", "player")
    _, train = issue(g, "mabang", "train", worker, kind="guard")
    g.set_clock(False)
    g.advance(1)
    assert g.state.receipts[g.key("mabang", old.command_id)].reason == "stale_controller_epoch"
    accepted(g, "mabang", train)
    assert g.state.stocks["M"]["mabang"] == {"grain": 4, "wood": 2}
    _, wrong = issue(g, "mabang", "move", worker, target="nonexistent")
    g.advance(1)
    assert g.state.receipts[g.key("mabang", wrong.command_id)].reason == "unknown_node"
    assert g.state.squads[worker].job.command_id == train.command_id
    assert g.state.squads[worker].job.reservation == {"grain": 2, "wood": 2}
    g.advance(179)
    assert g.state.squads["mabang:guard:2"].node == "M"


def test_same_tick_replacements_only_apply_one_version_and_one_reservation(scenario):
    g = Game(scenario)
    g.set_clock(False)
    worker = "mabang:worker:1"
    issue(g, "mabang", "collect", worker, target="M")
    g.advance(1)
    _, first = issue(g, "mabang", "train", worker, kind="guard")
    _, second = issue(g, "mabang", "train", worker, kind="wagon")
    assert first.if_version == second.if_version and first.replaces == second.replaces
    g.advance(1)
    accepted(g, "mabang", first)
    assert g.state.receipts[g.key("mabang", second.command_id)].reason == "stale_unit_version"
    assert g.state.squads[worker].job.command_id == first.command_id
    assert g.state.squads[worker].job.reservation == {"grain": 2, "wood": 2}
    assert g.state.stocks["M"]["mabang"] == {"grain": 4, "wood": 2}


def build_ridge(scenario, *, adopter="stone", maintain_gate=False):
    g = Game(scenario)
    g.set_clock(False)
    issue(g, "mabang", "guard", "mabang:guard:1", target="F")
    issue(g, "stone", "collect", "stone:worker:1", target="W", resource="wood")
    g.advance(180)
    _, stone = issue(g, "stone", "claim", "stone:wagon:1", order="order:1", route=["S-W", "W-F", "F-C"])
    _, lamp = issue(g, "lantern", "claim", "lantern:wagon:1", order="order:2", route=["L-F", "F-C"])
    g.advance(61)
    accepted(g, "stone", stone)
    accepted(g, "lantern", lamp)
    assert g.state.sites["F"].controller == "mabang"
    issue(g, "mabang", "set_gate", "F-C", mode="closed")
    if maintain_gate:
        g.advance(298)
        issue(g, "mabang", "haul", "mabang:wagon:1", source="M", target="F", recipient="mabang:guard:1",
              resource="grain", amount=2, already_loaded=True, repeat=True, return_node="M")
    g.advance(602 - g.state.second)
    project = g.state.projects["ridge"]
    assert project.state == "approved"
    assert {g.event(receipt).data["order"] for receipt in project.evidence} == {"order:1", "order:2"}
    assert all(g.event(receipt).data["edge"] == "F-C" for receipt in project.evidence)
    for viewer in ("stone", "lantern", "mabang"):
        exposed = snapshot(g, viewer)["projects"]["ridge"]
        assert exposed["issue_edge"] == "F-C" and exposed["issue_receipt"] == project.issue_receipt
    for faction in ("stone", "lantern"):
        wagon = g.state.squads[f"{faction}:wagon:1"]
        assert wagon.node == "F" and not wagon.leg and wagon.cargo == {"grain": 2}
    assert not g.navigation.physical("W-R")
    assert g.economy.stock("stone", "W", "wood") == 4
    issue(g, "stone", "cancel", "stone:wagon:1")
    issue(g, "lantern", "cancel", "lantern:wagon:1")
    issue(g, "stone", "survey", "stone:worker:1", project="ridge")
    g.advance(301)
    assert g.state.squads["stone:worker:1"].node == "W" and project.surveyed
    issue(g, "stone", "build", "stone:worker:1", project="ridge")
    g.advance(241)
    assert project.progress == 240 and project.state == "open"
    assert g.economy.stock("stone", "W", "wood") == 1
    assert g.navigation.physical("W-R") and g.navigation.physical("R-C")
    g.advance(60)
    new = g.market.open_orders()[0]
    _, command = issue(g, adopter, "claim", f"{adopter}:wagon:1", order=new.id, route=["W-F", "W-R", "R-C"])
    g.advance(500)
    accepted(g, adopter, command)
    assert new.state == "delivered"
    assert project.state == "adopted"
    proof = g.event(project.adopted_receipt).data
    assert proof["delivery"] == new.receipt
    assert [g.event(id_).data["edge"] for id_ in proof["passages"]] == ["W-R", "R-C"]
    return g


def test_two_loaded_cart_denials_trigger_survey_construction_and_route_adoption(scenario):
    build_ridge(scenario)


def test_two_loaded_orders_expiring_at_a_closed_gate_can_open_ridge_before_two_minutes(scenario):
    factions = dict(scenario.factions)
    for faction in ("stone", "lantern"):
        factions[faction] = factions[faction].model_copy(update={"loaded_grain": 2})
    scenario = scenario.model_copy(update={
        "factions": factions,
        "market": scenario.market.model_copy(update={"order_seconds": 180}),
    })
    g = Game(scenario)
    g.set_clock(False)
    issue(g, "mabang", "guard", "mabang:guard:1", target="F")
    for faction in factions:
        issue(g, faction, "move", f"{faction}:wagon:1", target="F")
    g.advance(241)
    assert g.state.sites["F"].controller == "mabang"
    assert all(g.state.squads[f"{faction}:wagon:1"].node == "F" for faction in factions)
    issue(g, "mabang", "move", "mabang:wagon:1", target="C", route=["F-C"])
    _, stone = issue(g, "stone", "claim", "stone:wagon:1", order="order:1", route=["F-C"])
    _, lantern = issue(g, "lantern", "claim", "lantern:wagon:1", order="order:2", route=["F-C"])
    g.advance(91)
    accepted(g, "stone", stone)
    accepted(g, "lantern", lantern)
    issue(g, "mabang", "set_gate", "F-C", mode="closed")
    g.advance(89)
    project = g.state.projects["ridge"]
    assert project.state == "candidate"
    assert not g.projects.candidates(project.id)
    g.advance(1)
    projects = snapshot(g, "stone")["projects"]
    observed = projects["ridge"]["pressure"]
    assert observed["required"] == 2 and observed["wait"] == 120 and observed["window"] == 720
    assert observed["groups"] == [{"edge": "F-C", "expired": True,
                                    "receipts": g.state.growth_samples["ridge"]}]
    assert "pressure" not in projects["passing_bay"]
    assert snapshot(g)["projects"]["ridge"]["pressure"]["groups"] == []
    assert snapshot(g, observer=True)["projects"]["ridge"]["pressure"] == observed
    g.advance(2)
    assert project.state == "approved"
    pressure = [g.event(receipt).data for receipt in project.evidence]
    assert {fact["order"] for fact in pressure} == {"order:1", "order:2"}
    for fact in pressure:
        assert fact["edge"] == "F-C" and 0 < fact["wait"] < 120
        assert g.event(fact["expired_receipt"]).kind == "order.expired"
        assert g.event(fact["expired_receipt"]).data["order"] == fact["order"]
        assert g.state.squads[fact["unit"]].cargo == {"grain": 2}


def test_public_route_serves_another_faction_while_the_original_gate_stays_closed(scenario):
    g = build_ridge(scenario, adopter="lantern", maintain_gate=True)
    project = g.state.projects["ridge"]
    wagon = g.state.squads["lantern:wagon:1"]
    assert project.investment == {"stone": 3}
    assert g.event(project.adopted_receipt).data["faction"] == wagon.faction
    assert g.state.sites["F"].controller == "mabang"
    assert not g.navigation.access(wagon, "F-C", "F", g.state.second).allowed


def until(game, condition, *, limit=900):
    for _ in range(limit):
        if condition():
            return
        game.advance(1)
    assert condition(), f"condition still unresolved at {game.state.second}"


def test_second_season_traffic_opens_and_adopts_a_passing_bay(scenario):
    g = build_ridge(scenario)
    stone_worker, lantern_worker = "stone:worker:1", "lantern:worker:1"
    stone_wagon, lantern_wagon = "stone:wagon:1", "lantern:wagon:1"
    guard = "stone:guard:1"
    issue(g, "stone", "haul", stone_worker, source="W", target="R", amount=1, resource="wood")
    issue(g, "lantern", "haul", lantern_worker, source="L", target="R", amount=1, resource="wood")
    issue(g, "lantern", "move", lantern_wagon, target="R")
    issue(g, "stone", "move", guard, target="R")
    until(g, lambda: g.state.squads[stone_wagon].node == "S" and g.state.squads[stone_wagon].job is None)
    issue(g, "stone", "move", stone_wagon, target="R", route=["S-W", "W-R"])
    g.advance(g.season_end - g.state.second)
    assert g.state.intermission and g.state.squads[stone_wagon].leg
    g.market.next_season()
    assert g.state.projects["ridge"].state == "adopted"
    handoff = snapshot(g, "stone")["handoff"]
    assert "ridge" in handoff["completed_projects"] and "passing_bay" not in handoff["completed_projects"]
    assert snapshot(g, "stone")["projects"]["ridge"]["road_effect"] == {"opens": ["W-R", "R-C"], "widens": []}
    g.set_clock(False)
    until(g, lambda: g.state.squads[stone_wagon].node == "R")
    assert g.state.squads[lantern_wagon].node == g.state.squads[guard].node == "R"
    assert g.economy.stock("stone", "R", "wood") == g.economy.stock("lantern", "R", "wood") == 1
    assert g.navigation.shared("R-C")
    first, second = g.market.open_orders()[:2]
    issue(g, "stone", "move", guard, target="C", route=["R-C"])
    issue(g, "stone", "claim", stone_wagon, order=first.id, route=["R-C"], return_node="")
    issue(g, "lantern", "claim", lantern_wagon, order=second.id, route=["R-C"], return_node="")
    until(g, lambda: g.state.projects["passing_bay"].state == "approved")
    project = g.state.projects["passing_bay"]
    assert {g.event(receipt).data["order"] for receipt in project.evidence} == {first.id, second.id}
    assert g.state.squads[stone_wagon].blocked_reason == g.state.squads[lantern_wagon].blocked_reason == "busy"
    issue(g, "stone", "offer_exchange", "R", partner="lantern", give={"wood": 1}, take={"wood": 1},
          project="passing_bay")
    g.advance(1)
    contract = g.state.exchanges["exchange:1"]
    issue(g, "lantern", "accept_exchange", contract.id, version=contract.version)
    g.advance(1)
    assert contract.state == "locked" and not project.investment
    until(g, lambda: contract.state == "settled")
    assert project.investment == {"stone": 1, "lantern": 1}
    issue(g, "stone", "build", stone_worker, project="passing_bay")
    until(g, lambda: first.state == "delivered")
    assert project.state == "open" and not g.navigation.shared("R-C")
    assert g.state.squads[lantern_wagon].leg.edge == "R-C"
    issue(g, "stone", "move", stone_wagon, target="R", route=["R-C"])
    until(g, lambda: second.state == "delivered")
    assert project.state == "adopted"
    assert project.investment == {"stone": 1, "lantern": 1}
    adoption = g.event(project.adopted_receipt)
    assert adoption.data["delivery"] == second.receipt
    assert g.event(adoption.data["passages"][0]).data["crossing_with"] == [stone_wagon]
    with closing(Session(scenario, None)) as session:
        session.game = g
        opening = session.evidence("mabang", project.built_receipt)
        assert opening["data"]["road_effect"] == {"opens": [], "widens": ["R-C"]}
        issue_receipt = project.issue_receipt
        issue_view = session.evidence("mabang", issue_receipt)["data"]
        assert issue_view["order_count"] == 2 and issue_view["evidence"] == []
        assert session.view("mabang")["projects"]["passing_bay"]["evidence"] == []
        assert session.evidence("stone", issue_receipt)["data"]["evidence"] == project.evidence
        summary = next(report for report in session.view("mabang")["reports"] if report["sources"] == [issue_receipt])
        assert summary["subject"]["evidence"] == []
        assert session.evidence("mabang", summary["id"])["data"]["subject"]["evidence"] == []
        assert session.evidence("stone", summary["id"])["data"]["subject"]["evidence"] == project.evidence
        public = session.evidence("mabang", adoption.id)
        assert public["data"]["path"] == ["R-C"] and public["data"]["passages"] == []
        assert session.evidence("mabang", public["data"]["delivery"])["kind"] == "order.delivered"
        for receipt in adoption.data["passages"]:
            with pytest.raises(RuleError, match="unknown_receipt"):
                session.evidence("mabang", receipt)
        assert session.evidence("lantern", adoption.id)["data"]["passages"] == adoption.data["passages"]


def test_model_can_run_a_shared_public_circuit_after_the_first_adoption(scenario):
    from concurrent.futures import Future

    from sim2.bridge.rts.models import ModelCommanders, Planning
    from sim2.bridge.rts.rules import RulesCommander

    game = build_ridge(scenario)
    game.advance(game.season_end - game.state.second)
    game.market.next_season()
    game.set_clock(False)
    wagon = "stone:wagon:1"
    until(game, lambda: game.state.squads[wagon].node == "S" and game.state.squads[wagon].job is None)
    with closing(Session(scenario, None)) as session:
        session.game = game
        session.configure_opponents("agent")
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        second = game.state.second
        view = session.view("stone")
        context = model._input(view)
        assert context["road_map"]["R-C"]["shared"]
        circuit = context["freight_choices"][wagon]["public_road_circuit"]
        assert circuit["edge"] == "R-C" and circuit["fee_wood"] == 0
        assert circuit["draft"]["parameters"]["route"] == ["S-W", "W-R", "R-C"]
        assert circuit["draft"]["parameters"]["return_route"] == ["R-C", "W-R", "S-W"]
        neighbour = model._input(session.view("lantern"))["freight_choices"]["lantern:wagon:1"]
        assert neighbour["public_road_circuit"]["edge"] == "R-C"
        assert neighbour["public_road_circuit"]["draft"]["parameters"]["source"] == "L"

        pending = Planning("commander", "stone", second, view["control"]["stone"]["epoch"], 0, context, Future())
        commands, screened = model._commands(pending, [circuit["draft"]])
        assert not screened
        session.submit_plan("stone", second, pending.epoch, {"goal": "固定脊地往返", "alternative": "留在营站"}, commands)
        until(game, lambda: game.state.squads[wagon].leg is not None
              and game.state.squads[wagon].leg.edge == "W-R")
        moving = model._input(session.view("stone"))["freight_choices"][wagon]
        commitment = moving["current_commitment"]
        assert commitment["locked"] and commitment["usable"]
        assert commitment["route"] == ["R-C"] and commitment["finish"] <= commitment["deadline"]
        assert "reroute" not in moving
        until(game, lambda: any(event.kind == "order.delivered" and event.season == 2
                                and event.data["unit"] == wagon for event in game.state.events))
        delivered = next(event for event in game.state.events if event.kind == "order.delivered" and event.season == 2)
        assert delivered.data["entrance"] == "R-C"
        assert game.state.squads[wagon].dispatch["return_route"] == ["R-C", "W-R", "S-W"]


def test_model_continues_seasonal_freight_after_the_campaign_window(scenario):
    from sim2.bridge.rts.models import ModelCommanders
    from sim2.bridge.rts.rules import RulesCommander

    scenario = scenario.model_copy(update={"campaign_seasons": 1, "titles_to_win": 1})
    wagon = "mabang:wagon:1"
    with closing(Session(scenario, None)) as session:
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        opening = model._input(session.view("mabang"))
        assert opening["campaign"]["phase"] == "open" and opening["campaign"]["needs_entrance"]
        assert "F-C" in opening["freight_choices"][wagon]["unused_entrances"]
        session.set_clock(False)
        session.advance(scenario.season_seconds)
        session.next_season()
        later = model._input(session.view("mabang"))
        assert later["campaign"]["phase"] == "closed" and not later["campaign"]["needs_entrance"]
        assert later["freight_choices"][wagon]["claim"]["orders"]
        assert "unused_entrances" not in later["freight_choices"][wagon]


def test_model_uses_configured_edge_id_for_reversed_return_notation(scenario):
    from concurrent.futures import Future

    from sim2.bridge.rts.models import ModelCommanders, Planning
    from sim2.bridge.rts.rules import RulesCommander

    faction, wagon, worker = "lantern", "lantern:wagon:1", "lantern:worker:1"
    with closing(Session(scenario, None)) as session:
        session.configure_opponents("agent")
        session.set_clock(False)
        game = session.game
        submit(session, faction, "haul", worker, source="L", target="T", amount=1, resource="wood")
        until(game, lambda: game.state.squads[worker].node == "T" and game.state.squads[worker].job is None)
        submit(session, faction, "build", worker, project="beacon")
        until(game, lambda: game.state.projects["beacon"].state == "open")

        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        draft = {"action": "dispatch", "object_id": wagon, "parameters": {
            "source": "L", "return_node": "L", "route": ["L-T", "T-C"],
            "return_route": ["T-C", "T-L"], "preload": True, "min_grain": 2, "max_fee": 2,
        }}
        epoch = game.state.control[faction].epoch
        context = model._input(session.view(faction))
        pending = Planning("commander", faction, game.state.second, epoch, 0, context, Future())
        commands, screened = model._commands(pending, [draft])
        assert not screened and commands[0].parameters["return_route"] == ["T-C", "L-T"]
        assert draft["parameters"]["return_route"] == ["T-C", "T-L"]
        session.submit_plan(faction, pending.second, epoch, {"goal": "走烽台", "alternative": "河渡"}, commands)
        game.advance(1)
        accepted(game, faction, commands[0])
        assert game.state.squads[wagon].dispatch["return_route"] == ["T-C", "L-T"]
        refreshed = model._input(session.view(faction))
        same = Planning("commander", faction, game.state.second, epoch, 0, refreshed, Future())
        commands, screened = model._commands(same, [draft])
        assert not commands and screened[0]["reason"] == "dispatch_already_committed"


def test_model_stops_funding_completed_projects_and_reads_plan_receipts(scenario):
    from concurrent.futures import Future

    from sim2.bridge.rts.models import ModelCommanders, Planning
    from sim2.bridge.rts.rules import RulesCommander

    faction, wagon, worker = "lantern", "lantern:wagon:1", "lantern:worker:1"
    with closing(Session(scenario, None)) as session:
        session.configure_opponents("agent")
        session.set_clock(False)
        game = session.game
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        epoch = game.state.control[faction].epoch
        invest = {"action": "invest", "object_id": "beacon", "parameters": {"wood": 1}}
        opening = Planning("commander", faction, 0, epoch, 0, model._input(session.view(faction)), Future())
        assert model._commands(opening, [invest])[0][0].action == "invest"

        submit(session, faction, "haul", worker, source="L", target="T", amount=1, resource="wood")
        until(game, lambda: game.state.squads[worker].node == "T" and game.state.squads[worker].job is None)
        submit(session, faction, "build", worker, project="beacon")
        until(game, lambda: game.state.projects["beacon"].state == "open")
        pending = Planning("commander", faction, game.state.second, epoch, 0,
                           model._input(session.view(faction)), Future())
        wood = {"source": "L", "target": "T", "amount": 1, "resource": "wood"}
        commands, screened = model._commands(pending, [
            invest,
            {"action": "haul", "object_id": wagon, "parameters": {**wood, "project": "beacon"}},
            {"action": "offer_exchange", "object_id": "T", "parameters": {"project": "beacon"}},
            {"action": "haul", "object_id": wagon, "parameters": wood},
            {"action": "move", "object_id": worker, "parameters": {"target": "outside"}},
        ])
        assert [row["reason"] for row in screened] == ["project_not_accepting_investment"] * 3
        assert [command.action for command in commands] == ["haul", "move"]
        receipt = session.submit_plan(faction, pending.second, epoch, {"goal": "准备通行木料"}, commands)
        queued = model._input(session.view(faction))["prior_plan"]
        assert [outcome["status"] for outcome in queued["outcomes"]] == ["queued", "queued"]
        session.advance(1)
        settled = model._input(session.view(faction))["prior_plan"]
        assert settled["receipt"] == receipt
        assert [outcome["status"] for outcome in settled["outcomes"]] == ["accepted", "rejected"]
        assert settled["outcomes"][1]["reason"] == "unknown_node"
        assert session.evidence(faction, settled["outcomes"][0]["evidence"])["kind"] == "command.accepted"
        assert session.view("mabang")["plan"] == {}
        with pytest.raises(RuleError, match="unknown_receipt"):
            session.evidence("mabang", receipt)


def staffed_river_gate(scenario):
    g = Game(scenario)
    g.set_clock(False)
    issue(g, "mabang", "guard", "mabang:guard:1", target="F")
    issue(g, "mabang", "haul", "mabang:worker:1", target="F", resource="wood", amount=1)
    issue(g, "lantern", "haul", "lantern:worker:1", target="F", resource="wood", amount=1)
    issue(g, "lantern", "move", "lantern:wagon:1", target="F")
    issue(g, "stone", "move", "stone:wagon:1", target="F")
    g.advance(500)
    assert g.state.sites["F"].controller == "mabang"
    assert g.economy.stock("mabang", "F", "wood") == g.economy.stock("lantern", "F", "wood") == 1
    return g


@pytest.mark.parametrize(("order_seconds", "status"), [(449, "rejected"), (450, "accepted")])
def test_bound_buyer_offer_is_rechecked_at_signature_when_another_cart_enters(scenario, order_seconds, status):
    factions = dict(scenario.factions)
    factions["lantern"] = factions["lantern"].model_copy(update={"loaded_grain": 2})
    s = scenario.model_copy(update={"factions": factions, "ration_seconds": 480,
                                   "market": scenario.market.model_copy(update={"order_seconds": order_seconds})})
    g = Game(s)
    g.set_clock(False)
    buyer, seller = "lantern", "mabang"
    wagon, rival = "lantern:wagon:1", "mabang:wagon:1"
    issue(g, seller, "guard", "mabang:guard:1", target="F")
    issue(g, seller, "move", rival, target="F")
    for faction in (buyer, seller):
        issue(g, faction, "haul", f"{faction}:worker:1", target="F", resource="wood", amount=1)
    g.advance(500)
    _, claim = issue(g, buyer, "claim", wagon, order="order:1", route=["L-F", "F-C"])
    g.advance(1)
    accepted(g, buyer, claim)
    issue(g, seller, "set_gate", "F-C", mode="restricted")
    g.advance(10)
    order = g.state.orders["order:1"]
    from sim2.bridge.rts.commerce import road_service_orders

    request = road_service_orders(snapshot(g, buyer))["F-C"]["drafts"]["request"][wagon]
    assert request["parameters"]["delivery_order"] == order.id
    _, proposed = issue(g, buyer, "offer_permit", "F-C", **request["parameters"])
    g.advance(1)
    accepted(g, buyer, proposed)
    permit = g.state.permits["permit:1"]
    assert permit.units == [wagon] and permit.delivery_order == order.id
    assert permit_detail(g, seller, permit.id, "")["delivery_ready"]
    assert "quote" not in permit_detail(g, seller, permit.id, "")
    g.advance(138)
    issue(g, seller, "move", rival, target="C")
    g.advance(1)
    assert g.state.squads[rival].leg.arrives == 771
    assert permit_detail(g, seller, permit.id, "")["delivery_ready"] == (status == "accepted")
    _, signing = issue(g, seller, "accept_permit", permit.id, version=permit.version)
    before = g.state.squads[wagon].model_copy(deep=True)
    stocks = {faction: g.economy.stock(faction, "F", "wood") for faction in (buyer, seller)}
    g.advance(1)
    receipt = g.state.receipts[g.key(seller, signing.command_id)]
    assert receipt.status == status
    assert g.state.squads[wagon] == before
    if status == "accepted":
        g.advance(299)
        assert order.deadline == order.delivered == 951 and permit.paid
    else:
        assert receipt.reason == "permit_cannot_save_delivery" and permit.state == "offered"
        assert permit.fee_locked == permit.deposit_locked == 0
        assert {faction: g.economy.stock(faction, "F", "wood") for faction in (buyer, seller)} == stocks
        issue(g, buyer, "offer_permit", "F-C", partner=seller)
        g.advance(1)
        _, general = issue(g, seller, "accept_permit", "permit:2", version=1)
        g.advance(1)
        accepted(g, seller, general)
        g.advance(297)
        assert g.state.orders[order.id].state == "expired" and g.state.permits["permit:2"].paid
        assert g.state.squads[wagon].cargo == {"grain": 2}


def test_permit_scope_and_expiry_preserve_entered_leg_until_physical_payment(scenario):
    g = staffed_river_gate(scenario)
    issue(g, "mabang", "set_gate", "F-C", mode="restricted")
    issue(g, "lantern", "offer_permit", "F-C", partner="mabang", duration=10)
    g.advance(1)
    permit = next(iter(g.state.permits.values()))
    issue(g, "mabang", "accept_permit", permit.id, version=permit.version)
    issue(g, "lantern", "move", "lantern:wagon:1", target="C", route=["F-C"])
    issue(g, "stone", "move", "stone:wagon:1", target="C", route=["F-C"])
    g.advance(1)
    assert permit.state == "active"
    assert g.state.squads["lantern:wagon:1"].leg.permit == permit.id
    assert not g.state.squads["stone:wagon:1"].leg
    assert g.state.squads["stone:wagon:1"].blocked_reason == "permit_required"
    g.advance(10)
    assert permit.state == "expired"
    assert permit.fee_locked == 1 and permit.deposit_locked == 0
    assert not g.navigation.access(g.state.squads["lantern:wagon:1"], "F-C", "F", 512).allowed
    assert g.economy.stock("mabang", "F", "wood") == 1
    g.advance(110)
    assert g.state.squads["lantern:wagon:1"].node == "C" and permit.paid
    assert g.economy.stock("mabang", "F", "wood") == 2
    seen = snapshot(g, "stone")
    assert permit.id not in seen["permits"]
    assert all(e["kind"] != "agreement.paid" for e in seen["events"])
    buyer = permit_detail(g, "lantern", permit.id, "")
    assert buyer["status"] == "expired" and buyer["first_passage"]["receipt"]
    assert buyer["receipts"]["expired"] < buyer["receipts"]["paid"]
    seller = permit_detail(g, "mabang", permit.id, "")
    assert seller["first_passage"] == {
        "unit": "lantern:wagon:1", "from": "F", "to": "C", "entered": 502, "exited": 622,
    }
    assert "quote" not in seller
    with pytest.raises(RuleError, match="requires_permit_buyer"):
        permit_detail(g, "mabang", permit.id, "lantern:wagon:1")
    with pytest.raises(RuleError, match="unknown_permit"):
        permit_detail(g, "stone", permit.id, "lantern:wagon:1")


@pytest.mark.parametrize("decision", ["resume", "revoke_in_transit", "wait_past_deadline"])
def test_frontline_hold_spares_the_road_and_preserves_real_freight(scenario, tmp_path, decision):
    path = tmp_path / "held-convoy.sqlite3"
    faction, wagon, guard = "mabang", "mabang:wagon:1", "mabang:guard:1"
    with closing(Session(scenario, path)) as session:
        session.take_control(faction, "rules")
        session.set_clock(False)
        submit(session, faction, "escort", guard, wagon=wagon)
        dispatch = submit(session, faction, "dispatch", wagon, source="M", return_node="M",
                          route=["M-F", "F-C"], return_route=["F-C", "M-F"], preload=True)
        session.advance(31)
        en_route = session.view(faction)["units"]
        assert en_route[guard]["leg"]["group"] == wagon
        assert en_route[wagon]["leg"]["arrives"] == 121
        hold = submit(session, faction, "hold", wagon)
        submit(session, faction, "guard", guard, target="F")
        session.advance(1)
        accepted(session.game, faction, hold)
        pending = session.view(faction)["units"][wagon]
        assert pending["held_since"] is None and pending["replacement"]["action"] == "hold"
        if decision == "revoke_in_transit":
            revoke = submit(session, faction, "resume", wagon)
            session.advance(90)
            accepted(session.game, faction, revoke)
            resumed = session.view(faction)["units"][wagon]
            assert resumed["leg"]["edge"] == "F-C" and resumed["leg"]["entered"] == 121
            assert resumed["job"]["command_id"] == dispatch.command_id
            assert not any(e.kind == "freight.held" for e in session.game.state.events)
        else:
            session.advance(212)
            view = session.view(faction)
            parked = view["units"][wagon]
            assert view["nodes"]["F"]["controller"] == faction
            assert (parked["node"], parked["leg"], parked["held_since"]) == ("F", None, 121)
            assert (parked["order_id"], parked["cargo"]) == ("order:1", {"grain": 2})
            assert parked["job"]["command_id"] == dispatch.command_id
            assert parked["hold_action"] == "resume" and wagon not in view["edges"]["F-C"]["queue"]
            other = session.view("lantern")["units"][wagon]
            assert "held_since" not in other and "hold_action" not in other and "cargo" not in other
            if decision == "resume":
                resume = submit(session, faction, "resume", wagon)
                session.advance(181)
                accepted(session.game, faction, resume)
                order = session.game.state.orders["order:1"]
                assert order.state == "delivered" and order.delivered == 425
                assert session.game.event(order.manifest).data["paths"] == [["M-F", "F-C"]]
            else:
                session.advance(757)
                expired = session.view(faction)["units"][wagon]
                assert session.game.state.orders["order:1"].state == "expired"
                assert expired["job"] is None and expired["held_since"] == 121
                assert expired["dispatch"] == parked["dispatch"] and expired["cargo"] == {"grain": 2}
                resume = submit(session, faction, "resume", wagon)
                session.advance(1)
                accepted(session.game, faction, resume)
                assert session.view(faction)["units"][wagon]["leg"]["destination"] == "M"
        session.game.materials.validate()
    assert Replay.read(path).verify()["verified"]


def test_structure_halts_a_loaded_escort_group_and_resumes_the_original_paid_crossing(scenario, tmp_path):
    path = tmp_path / "river.sqlite3"
    wagon, guard, waiting = "lantern:wagon:1", "lantern:guard:1", "mabang:wagon:1"
    permit, edge = "permit:1", "F-C"
    with closing(Session(scenario, path)) as session:
        session.set_clock(False)
        submit(session, "mabang", "guard", "mabang:guard:1", target="F")
        submit(session, "mabang", "haul", "mabang:worker:1", target="F", resource="wood", amount=1)
        submit(session, "mabang", "move", waiting, target="F")
        submit(session, "lantern", "haul", "lantern:worker:1", target="F", resource="wood", amount=1)
        submit(session, "lantern", "move", guard, target="F")
        submit(session, "lantern", "load", wagon, resource="grain", amount=2)
        session.advance(61)
        submit(session, "lantern", "move", wagon, target="F")
        session.advance(400)
        submit(session, "lantern", "escort", guard, wagon=wagon)
        session.advance(39)
        submit(session, "mabang", "set_gate", edge, mode="restricted")
        submit(session, "lantern", "offer_permit", edge, partner="mabang", duration=32)
        session.advance(1)
        submit(session, "mabang", "accept_permit", permit, version=session.view("mabang")["permits"][permit]["version"])
        submit(session, "lantern", "claim", wagon, order="order:1", route=[edge], return_node="")
        session.advance(1)
        wagon_in = session.view("lantern")["units"][wagon]
        assert wagon_in["leg"]["entered"] == 502 and wagon_in["leg"]["permit"] == permit
        submit(session, "mabang", "move", waiting, target="C", route=[edge])
        session.advance(20)
        assert session.view("mabang")["edges"][edge]["queue"] == [waiting]
        closed = session.set_road_obstruction(edge, True)
        checkpoint = session.input_cursor
        assert session.set_road_obstruction(edge, True) == 0 and session.input_cursor == checkpoint
        with pytest.raises(RuleError, match="unknown_edge"):
            session.set_road_obstruction("unused", True)
        stopped = session.view("lantern")
        assert stopped["edges"][edge]["obstructed"] and stopped["edges"][edge]["obstruction_receipt"] == closed
        assert stopped["units"][wagon]["version"] > wagon_in["version"]
        assert stopped["units"][wagon]["leg"] == stopped["units"][guard]["leg"]
        assert stopped["units"][wagon]["leg"]["blocked_since"] == 522
        assert session.view("mabang")["edges"][edge]["queue"] == []
        assert session.view("mabang")["units"][waiting]["blocked_reason"] == "road_unbuilt_or_blocked"
        assert session.evidence("stone", closed)["kind"] == "road.obstructed"
        suspended, = [event for event in stopped["events"]
                      if event["kind"] == "road.travel_suspended" and event["data"]["unit"] == wagon]
        assert suspended["data"]["cause"] == closed and suspended["data"]["remaining"] == 100
        with pytest.raises(RuleError, match="unknown_receipt"):
            session.evidence("stone", suspended["id"])
        assert session.forecast("lantern", wagon, "L")["reason"] == "travel_suspended"
        quote = session.forecast("lantern", wagon, "C", dispatch=True)
        assert not quote["reachable"] and not quote["configurable"] and quote["reason"] == "travel_suspended"
        assert quote["arrives"] is None and quote["deadline"] is None
        assert session.road_right("lantern", permit, wagon)["quote"]["reason"] == "road_unbuilt_or_blocked"
        attempted = submit(session, "stone", "road_condition", edge, blocked=False)
        session.advance(18)
        assert session.view("stone")["receipts"][attempted.command_id]["reason"] == "unknown_action"
        assert session.view("stone")["edges"][edge]["obstructed"]
        session.set_clock(True)
        assert session.advance(180) == 540
    with closing(Session(scenario, path)) as session:
        halted = session.view("lantern")
        assert halted["paused"] and halted["units"][wagon]["leg"]["blocked_since"] == 522
        assert halted["units"][wagon]["cargo"] == {"grain": 2}
        assert halted["permits"][permit]["state"] == "expired" and halted["permits"][permit]["fee_locked"] == 1
        session.set_clock(False)
        session.advance(32)
        opened = session.set_road_obstruction(edge, False)
        resumed = session.view("lantern")["units"][wagon]["leg"]
        assert resumed["blocked_since"] is None and resumed["entered"] == 502 and resumed["arrives"] == 672
        session.advance(100)
        assert session.view("mabang")["units"][waiting]["leg"]["entered"] == 672
        session.advance(60)
        view = session.view("lantern")
        assert view["orders"]["order:1"]["delivered"] == 732
        assert view["units"][wagon]["cargo"] == {"wood": 1}
        assert not view["edges"][edge]["obstruction_receipt"]
        details = session.road_right("lantern", permit, wagon)
        assert details["first_passage"]["entered"] == 502 and details["first_passage"]["exited"] == 672
        assert details["receipts"]["expired"] < opened < details["receipts"]["paid"]
        events = session.game.state.events
        assert len([event for event in events if event.kind == "agreement.paid"]) == 1
        assert len([event for event in events if event.kind == "order.delivered"]) == 1
        session.game.materials.validate()
    replay = Replay.read(path)
    assert replay.verify()["verified"]
    assert [entry.arguments for entry in replay.inputs if entry.action == "road_condition"] == [
        {"edge": edge, "blocked": True}, {"edge": edge, "blocked": False},
    ]


def test_obstruction_past_order_deadline_cannot_pay_or_lose_the_load(scenario, tmp_path):
    market = scenario.market.model_copy(update={"order_seconds": 320})
    scenario = scenario.model_copy(update={"market": market})
    path = tmp_path / "stranded.sqlite3"
    wagon = "mabang:wagon:1"
    with closing(Session(scenario, path)) as session:
        session.set_clock(False)
        submit(session, "mabang", "claim", wagon, order="order:1", route=["M-F", "F-C"], return_node="")
        session.advance(151)
        game = session.game
        cargo = game.materials.lots(("cargo", wagon), "grain")
        session.set_road_obstruction("F-C", True)
        session.advance(170)
        view = session.view("mabang")
        assert view["orders"]["order:1"]["state"] == "expired"
        assert view["units"][wagon]["node"] == "F" and view["units"][wagon]["leg"]["blocked_since"] == 151
        assert game.materials.lots(("cargo", wagon), "grain") == cargo
        session.advance(79)
        session.set_road_obstruction("F-C", False)
        session.advance(90)
        view = session.view("mabang")
        assert view["units"][wagon]["node"] == "C" and view["units"][wagon]["cargo"] == {"grain": 2}
        assert not view["orders"]["order:1"]["manifest"]
        assert len([event for event in game.state.events if event.kind == "order.delivered"]) == 0
        assert not game.materials.lots(("cargo", wagon), "wood")
        game.materials.validate()
    assert Replay.read(path).verify()["verified"]


def test_road_right_quote_projects_both_directions_at_the_exclusive_endpoint(scenario):
    game = staffed_river_gate(scenario)
    wagon = "lantern:wagon:1"
    issue(game, "mabang", "set_gate", "F-C", mode="restricted")
    issue(game, "lantern", "offer_permit", "F-C", partner="mabang", starts=515, duration=227, units=[wagon])
    game.advance(1)
    permit = game.state.permits["permit:1"]
    issue(game, "mabang", "accept_permit", permit.id, version=permit.version)
    game.advance(1)
    assert snapshot(game, "lantern")["permits"][permit.id]["status"] == "scheduled"
    quoted = permit_detail(game, "lantern", permit.id, wagon)["quote"]
    assert quoted["starts"] == 515 and quoted["ends"] == 742
    assert quoted["outbound"]["enters"] == 562 and quoted["outbound"]["covered"]
    assert quoted["return"]["enters"] == quoted["ends"]
    assert not quoted["return"]["covered"] and quoted["return"]["reason"] == "permit_window_ends"
    assert not game.navigation.access(game.state.squads[wagon], "F-C", "C", 742).allowed
    with pytest.raises(RuleError, match="unknown_owned_wagon"):
        permit_detail(game, "lantern", permit.id, "mabang:wagon:1")
    game.advance(13)
    assert snapshot(game, "lantern")["permits"][permit.id]["status"] == "active"
    game.state.blocked_edges.add("F-C")
    blocked = snapshot(game, "lantern")["permits"][permit.id]
    assert blocked["status"] == "suspended" and blocked["suspension"] == "road_unbuilt_or_blocked"
    assert not permit_detail(game, "lantern", permit.id, wagon)["quote"]["outbound"]["covered"]


def test_explicit_revocation_pays_the_real_deposit_and_returns_unused_fee(scenario):
    g = staffed_river_gate(scenario)
    issue(g, "mabang", "set_gate", "F-C", mode="restricted")
    issue(g, "lantern", "offer_permit", "F-C", partner="mabang")
    g.advance(1)
    permit = g.state.permits["permit:1"]
    issue(g, "mabang", "accept_permit", permit.id, version=permit.version)
    g.advance(1)
    assert g.economy.stock("mabang", "F", "wood") == g.economy.stock("lantern", "F", "wood") == 0
    issue(g, "mabang", "terminate_permit", permit.id, version=permit.version)
    g.advance(1)
    assert permit.state == "breached"
    assert g.economy.stock("mabang", "F", "wood") == 0
    assert g.economy.stock("lantern", "F", "wood") == 2
    assert g.navigation.access(g.state.squads["lantern:wagon:1"], "F-C", "F", g.state.second).reason == "permit_required"


@pytest.mark.parametrize("one_way", [False, True])
def test_original_opening_drafts_can_staff_trade_and_pay_by_physical_passage(scenario, tmp_path, one_way):
    from concurrent.futures import Future

    from sim2.bridge.rts.models import ModelCommanders, Planning
    from sim2.bridge.rts.rules import RulesCommander

    path = tmp_path / "commercial-crossing.sqlite3"
    seller, buyer, edge = "mabang", "lantern", "F-C"
    wagon, guard = "lantern:wagon:1", "mabang:guard:1"
    if one_way:
        stone = scenario.factions["stone"]
        ready_stone = stone.model_copy(update={"stock": {**stone.stock, "T": {"wood": 2}}})
        scenario = scenario.model_copy(update={"factions": {**scenario.factions, "stone": ready_stone}})
    with closing(Session(scenario, path)) as session:
        session.configure_opponents("agent")
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()

        def plan(faction):
            view = session.view(faction)
            return Planning("commander", faction, view["world_second"], view["control"][faction]["epoch"],
                            0, model._input(view), Future())

        def order(pending, drafts):
            commands, screened = model._commands(pending, drafts)
            assert not screened
            session.submit_plan(pending.faction, pending.second, pending.epoch,
                                {"goal": "河渡通商", "alternative": "退回营地"}, commands)
            return commands

        initial_sale, initial_purchase = plan(seller), plan(buyer)
        sale = initial_sale.context["road_service"][edge]["drafts"]
        purchase = initial_purchase.context["road_service"][edge]["drafts"]
        assert sale["stage_toll_wood"]["parameters"]["source"] == "M"
        assert purchase["stage_toll_wood"]["parameters"]["source"] == "L"
        order(initial_sale, [sale["garrison"], sale["stage_toll_wood"]])
        order(initial_purchase, [purchase["stage_toll_wood"]])
        if one_way:
            submit(session, "stone", "build", "stone:worker:1", project="beacon")
        session.set_clock(False)
        session.advance(310)

        fresh = plan(seller)
        opportunity = fresh.context["road_service"][edge]
        assert opportunity["owner"] == seller and opportunity["escrow_ready"] and opportunity["wood"] == 1
        assert {u["unit"] for u in opportunity["traffic"]} >= {wagon}
        gate_orders = opportunity["drafts"]
        offer = next(draft for draft in gate_orders["offer"] if draft["parameters"]["partner"] == buyer)
        if one_way:
            offer["parameters"]["direction_from"] = "F"
        offered = order(fresh, [gate_orders["require_permits"], offer])
        session.advance(1)
        for cmd in offered:
            accepted(session.game, seller, cmd)
        assert session.game.state.sites["F"].mode == "restricted"
        assert session.view(buyer)["stocks"]["F"] == {"wood": 1}
        unlicensed = session.forecast(buyer, wagon, "C", order_id="order:1", delivery=True, entrance=edge)
        assert not unlicensed["reachable"] and unlicensed["reason"] == "permit_required"

        counterpart = plan(buyer)
        quote = counterpart.context["road_offers"]["permit:1"]
        assert quote["own_escrow_ready"] and quote["trip"]["outbound"]["covered"]
        assert quote["trip"]["return"]["covered"] is not one_way
        licensed = quote["claim_after_accept"]
        assert licensed["parameters"]["route"] == ["L-F", "F-C"]
        assert licensed["parameters"]["return_route"] == (["T-C", "L-T"] if one_way else ["F-C", "L-F"])
        assert licensed["parameters"]["requires_permit"] == "permit:1"
        signatures = order(counterpart, [quote["accept"], licensed])
        session.advance(1)
        for cmd in signatures:
            accepted(session.game, buyer, cmd)
        permit = session.game.state.permits["permit:1"]
        assert permit.fee_locked == permit.deposit_locked == 1

        session.advance(430 - session.clock()["world_second"])
        fresh = plan(seller)
        relief = fresh.context["road_service"][edge]["drafts"]["relief"][guard]
        assert relief["arrives"] < relief["shortage_at"]
        order(fresh, [relief["draft"]])
        session.advance(590 - session.clock()["world_second"])
        travelling = session.game.state.squads[wagon].leg
        assert travelling.edge == edge and travelling.destination == "C"
        timing = session.road_right(buyer, "permit:1", wagon)["quote"]
        assert timing["return"]["earliest"] >= travelling.arrives + scenario.transfer_seconds
        session.advance(740 - session.clock()["world_second"])
        game = session.game
        past, = (e for e in game.state.events if e.kind == "agreement.paid")
        road = game.event(past.data["passage"])
        assert road.data["permit"] == "permit:1" and road.data["unit"] == wagon and road.data["order"] == "order:1"
        assert game.state.orders["order:1"].state == "delivered"
        assert game.territory.active_owner("F") == seller and not game.state.squads[guard].hungry
        if one_way:
            session.advance(1140 - session.clock()["world_second"])
            return_crossing, = (e for e in game.state.events if e.kind == "road.passed"
                                and e.data.get("unit") == wagon and e.data["from"] == "C")
            assert return_crossing.data["edge"] == "T-C" and not return_crossing.data["permit"]
            assert game.economy.stock(buyer, "L", "wood") == scenario.factions[buyer].stock["L"]["wood"]
        game.materials.validate()
    assert Replay.read(path).verify()["verified"]


def test_purchase_can_rescue_a_loaded_order_and_failed_signing_preserves_its_commitment(scenario, tmp_path):
    from concurrent.futures import Future

    from sim2.bridge.rts.models import ModelCommanders, Planning
    from sim2.bridge.rts.rules import RulesCommander

    seller, buyer, edge = "mabang", "lantern", "F-C"
    staff, wagon = "mabang:worker:1", "lantern:wagon:1"
    lantern, stone = scenario.factions[buyer], scenario.factions["stone"]
    factions = {**scenario.factions, buyer: lantern.model_copy(update={"loaded_grain": 0}),
                "stone": stone.model_copy(update={"stock": {**stone.stock, "T": {"wood": 2}}})}
    scenario = scenario.model_copy(update={"factions": factions, "ration_seconds": 1200})
    path = tmp_path / "purchase-and-detour.sqlite3"
    with closing(Session(scenario, path)) as session:
        session.configure_opponents("agent")
        session.set_clock(False)
        submit(session, seller, "guard", "mabang:guard:1", target="F")
        submit(session, seller, "haul", staff, target="F", resource="wood")
        submit(session, buyer, "haul", "lantern:worker:1", target="F", resource="wood")
        submit(session, "stone", "build", "stone:worker:1", project="beacon")
        session.advance(500)
        submit(session, seller, "set_gate", edge, mode="restricted")
        claim = submit(session, buyer, "claim", wagon, order="order:1", route=["L-T", "T-C"],
                       return_route=["T-C", "L-T"], max_fee=1)
        session.advance(2)
        assert session.game.state.orders["order:1"].state == "claimed"
        session.set_road_obstruction("L-T", True)
        session.advance(62)
        unit = session.game.state.squads[wagon]
        assert unit.node == "L" and unit.cargo == {"grain": 2} and unit.job.finish is None
        submit(session, seller, "offer_permit", edge, partner=buyer, units=[wagon], direction_from="F")
        session.advance(1)
        assert not session.forecast(buyer, wagon, "C", route=["L-F", edge], delivery=True)["reachable"]

        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        permit_id = "permit:1"

        def plan():
            view = session.view(buyer)
            pending = Planning("commander", buyer, view["world_second"], view["control"][buyer]["epoch"],
                               0, model._input(view), Future())
            option = pending.context["road_offers"][permit_id]
            assert option["freight"]["order"] == "order:1"
            assert option["reroute_after_accept"]["parameters"] == {"route": ["L-F", edge], "requires_permit": permit_id}
            commands, screened = model._commands(pending, [option["accept"], option["reroute_after_accept"]])
            commands = model._check_freight_reroutes(pending, commands, screened)
            assert not screened and [c.action for c in commands] == ["accept_permit", "reroute"]
            return pending, commands

        def submit_purchase(pending, commands):
            session.submit_plan(buyer, pending.second, pending.epoch,
                                {"goal": "救回实载粮车", "alternative": "等烽台来路复通"}, commands)
            session.advance(1)

        submit(session, seller, "load", staff, resource="wood", amount=1)
        session.advance(1)
        blocked_plan, blocked_commands = plan()
        submit_purchase(blocked_plan, blocked_commands)
        game = session.game
        assert [game.state.receipts[game.key(buyer, cmd.command_id)].reason for cmd in blocked_commands] == [
            "missing_escrow_wood", "required_permit_inactive"]
        unit = game.state.squads[wagon]
        assert unit.job.command_id == claim.command_id and unit.job.route == ["L-T", "T-C"] and unit.cargo == {"grain": 2}
        assert game.state.orders["order:1"].state == "claimed"

        submit(session, seller, "cancel", staff)
        session.advance(1)
        buyer_plan, accepted_commands = plan()
        submit_purchase(buyer_plan, accepted_commands)
        for command in accepted_commands:
            accepted(game, buyer, command)
        session.advance(405)
        paid, = (e for e in game.state.events if e.kind == "agreement.paid")
        crossing = game.event(paid.data["passage"])
        original = game.state.orders["order:1"]
        assert crossing.data["order"] == original.id and crossing.data["unit"] == wagon
        assert original.route == ["L-F", edge] and original.state == "delivered"
        assert game.state.squads[wagon].cargo == {"wood": 1}
        game.materials.validate()
    assert Replay.read(path).verify()["verified"]


def test_same_site_depot_and_permit_cannot_reserve_the_same_wood(scenario):
    g = staffed_river_gate(scenario)
    worker = "mabang:worker:1"
    issue(g, "lantern", "offer_permit", "F-C", partner="mabang", duration=10)
    g.advance(1)
    contract = g.state.permits["permit:1"]
    _, signed = issue(g, "mabang", "accept_permit", contract.id, version=contract.version)
    _, conflict = issue(g, "mabang", "depot", worker, target="F")
    g.advance(1)
    accepted(g, "mabang", signed)
    assert g.state.receipts[g.key("mabang", conflict.command_id)].reason == "insufficient_stock"
    assert g.economy.stock("mabang", "F", "wood") == 0
    assert g.state.permits[contract.id].deposit_locked == 1
    assert g.state.squads[worker].job is None
    g.advance(10)
    assert g.economy.stock("mabang", "F", "wood") == 1
    _, invalid = issue(g, "mabang", "depot", worker, target="F", extra="fail after reservation")
    g.advance(1)
    assert g.state.receipts[g.key("mabang", invalid.command_id)].reason == "unknown_parameters"
    assert g.economy.stock("mabang", "F", "wood") == 1
    issue(g, "mabang", "depot", worker, target="F")
    g.advance(1)
    assert g.state.squads[worker].job.reservation == {"wood": 1}
    issue(g, "mabang", "cancel", worker)
    g.advance(1)
    assert g.economy.stock("mabang", "F", "wood") == 1
    assert g.state.squads[worker].job is None and "F" not in g.state.outposts


@pytest.mark.parametrize("vehicle_first", [True, False])
def test_home_ledger_can_reserve_the_last_wood_for_a_wagon_or_a_trade(scenario, vehicle_first):
    home = scenario.nodes["M"].model_copy(update={"ledger": True})
    own, partner = "mabang", "stone"
    cost = dict(scenario.units["wagon"].cost)
    traders = dict(scenario.factions)
    traders[own] = traders[own].model_copy(update={"stock": {"M": {"grain": 6, "wood": cost["wood"]}}})
    traders[partner] = traders[partner].model_copy(update={"stock": {**traders[partner].stock, "M": {"grain": 1}}})
    g = Game(scenario.model_copy(update={"nodes": {**scenario.nodes, "M": home}, "factions": traders}))
    worker = "mabang:worker:1"
    g.set_clock(False)
    issue(g, partner, "offer_exchange", "M", partner=own, give={"grain": 1}, take={"wood": 1})
    g.advance(1)
    deal_id = "exchange:1"

    def train(**args):
        return issue(g, own, "train", worker, kind="wagon", **args)[1]

    def trade():
        return issue(g, own, "accept_exchange", deal_id, version=g.state.exchanges[deal_id].version)[1]

    first_wood = g.materials.lots(("stock", "M", own), "wood")
    invalid = train(extra="invalid after stock reservation")
    g.advance(1)
    assert g.state.receipts[g.key(own, invalid.command_id)].reason == "unknown_parameters"
    assert g.materials.lots(("stock", "M", own), "wood") == first_wood

    first_action, waiting_action = (train, trade) if vehicle_first else (trade, train)
    winner, rejected = first_action(), waiting_action()
    g.advance(1)
    accepted(g, own, winner)
    assert g.state.receipts[g.key(own, rejected.command_id)].reason == (
        "insufficient_exchange_stock" if vehicle_first else "insufficient_stock"
    )
    if vehicle_first:
        assert g.state.squads[worker].job.reservation == cost
        assert g.state.exchanges[deal_id].state == "offered"
        assert g.economy.stock(partner, "M", "grain") == 1
        issue(g, own, "cancel", worker)
    else:
        assert g.state.squads[worker].job is None and g.state.exchanges[deal_id].state == "locked"
        issue(g, own, "cancel_exchange", deal_id, version=g.state.exchanges[deal_id].version)
    g.advance(1)
    assert g.materials.lots(("stock", "M", own), "wood") == first_wood
    assert g.economy.stock(partner, "M", "grain") == 1

    if vehicle_first:
        retry = trade()
    else:
        retry = train()
    g.advance(1)
    accepted(g, own, retry)
    g.materials.validate()


@pytest.mark.parametrize("shortage", [False, True])
def test_funded_ridge_exposes_survey_then_construction_after_the_crew_returns(scenario, tmp_path, shortage):
    from concurrent.futures import Future

    from sim2.bridge.rts.models import ModelCommanders, Planning
    from sim2.bridge.rts.rules import RulesCommander

    key, faction, worker, wagon = "ridge", "stone", "stone:worker:1", "stone:wagon:1"
    ridge = scenario.projects[key].model_copy(update={"initially_approved": True})
    stone = scenario.factions[faction]
    stores = {**stone.stock, "W": {"wood": 3}}
    if shortage:
        stores["S"] = {**stores["S"], "grain": 0}
    funded = stone.model_copy(update={"stock": stores})
    scenario = scenario.model_copy(update={"projects": {**scenario.projects, key: ridge},
                                          "factions": {**scenario.factions, faction: funded}})
    path = tmp_path / "funded-survey.sqlite3"
    with closing(Session(scenario, path)) as session:
        session.configure_opponents("agent")
        session.set_clock(False)
        submit(session, faction, "invest", key, wood=3)
        session.advance(1)
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()

        def next_work(action):
            view = session.view(faction)
            context = model._input(view)
            options = context["project_orders"][key]
            assert options["unfunded_wood"] == 0
            assert options["work"][worker]["action"] == action
            assert options["drafts"] == [{"action": action, "object_id": worker, "parameters": {"project": key}}]
            pending = Planning("commander", faction, view["world_second"], view["control"][faction]["epoch"],
                               0, context, Future())
            commands, screened = model._commands(pending, options["drafts"])
            assert not screened
            session.submit_plan(faction, pending.second, pending.epoch,
                                {"goal": "开通脊地商路", "alternative": "保留已筹物料"}, commands)
            return options["work"][worker]

        survey = next_work("survey")
        assert survey["route"] == ["S-W", "W-R"] and survey["target"] == "R"
        assert set(session.view("lantern")["projects"][key]["funding"]["work"]).isdisjoint({worker})
        session.advance(survey["finish"] - session.clock()["world_second"])
        assert session.game.state.projects[key].surveyed
        assert worker not in session.view(faction)["projects"][key]["funding"]["work"]
        session.advance(survey["return_to_site"] - session.clock()["world_second"])
        crew = session.game.state.squads[worker]
        assert crew.node == "W" and crew.job is None
        actual = next(e for e in reversed(session.game.state.events)
                      if e.kind == "job.completed" and e.data.get("kind") == "survey")
        assert model._significant(actual.model_dump())
        build = next_work("build")
        assert build["route"] == [] and build["target"] == "W"
        session.advance(build["finish"] - session.clock()["world_second"])
        assert session.view(faction)["projects"][key]["state"] == "open"
        if shortage:
            haul = submit(session, faction, "haul", wagon, source="W", target="C", resource="grain", amount=2)
            session.advance(121)
            view = session.view(faction)
            assert view["units"][wagon]["blocked_reason"] == "awaiting_stock"
            context = model._input(view)
            supply = context["home_supply"]
            circuit = context["freight_choices"][wagon]["new_road_circuit"]
            assert supply["grain"] == 0 and supply["draft"]["object_id"] == worker
            assert circuit["stock_needed"] == 4 and circuit["draft"]["replaces"] == haul.command_id
            assert circuit["draft"]["parameters"]["route"] == ["S-W", "W-R", "R-C"]
            pending = Planning("commander", faction, view["world_second"], view["control"][faction]["epoch"],
                               0, context, Future())
            orders, screened = model._commands(pending, [supply["draft"], circuit["draft"]])
            assert not screened
            session.submit_plan(faction, pending.second, pending.epoch,
                                {"goal": "恢复营粮再发车", "alternative": "等待谷物供应"}, orders)
            session.advance(300)
            assert session.game.state.squads[wagon].node == "S"
            assert not session.game.state.squads[wagon].order_id
            assert session.game.state.orders["order:1"].state == "open"
            waiting = session.view(faction)
            waiting_plan = Planning("commander", faction, waiting["world_second"], pending.epoch,
                                    0, model._input(waiting), Future())
            duplicate, screened = model._commands(waiting_plan, [circuit["draft"]])
            assert not duplicate and screened[0]["reason"] == "dispatch_already_committed"
            session.advance(850)
        else:
            submit(session, faction, "claim", wagon, order="order:1", route=["S-W", "W-R", "R-C"])
            session.advance(600)
        assert session.game.state.projects[key].state == "adopted"
        assert session.game.state.orders["order:1"].route == ["S-W", "W-R", "R-C"]
        session.game.materials.validate()
    assert Replay.read(path).verify()["verified"]


def test_project_freight_from_the_standard_opening_persists_and_builds_on_actual_funding(scenario, tmp_path):
    from concurrent.futures import Future

    from sim2.bridge.rts.models import ModelCommanders, Planning
    from sim2.bridge.rts.rules import RulesCommander

    path = tmp_path / "beacon.sqlite3"
    faction, worker, wagon = "lantern", "lantern:worker:1", "lantern:wagon:1"
    with closing(Session(scenario, path)) as session:
        session.configure_opponents("agent")
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        own = session.view(faction)
        quote = own["projects"]["beacon"]["funding"]["deliveries"][worker]
        assert quote["source"] == "L" and quote["wood"] == 1 and quote["project_route"] == ["L-T"]
        contribution = scenario.edges["L-T"].seconds + 2 * scenario.transfer_time("wood")
        assert quote["seconds_to_contribute"] == contribution and quote["can_build"]
        assert "funding" not in session.view(observer=True)["projects"]["beacon"]
        rival = session.view("stone")["projects"]["beacon"]["funding"]
        assert rival["available_local_wood"] == 0 and worker not in rival["deliveries"]

        view = model._input(own)
        plan = Planning("commander", faction, 0, own["control"][faction]["epoch"], 0, view, Future())
        drafts = [draft for draft in view["project_orders"]["beacon"]["drafts"]
                  if draft["object_id"] in {"beacon", worker}]
        commands, rejected = model._commands(plan, drafts)
        assert not rejected and [command.action for command in commands] == ["invest", "haul"]
        session.submit_plan(faction, 0, plan.epoch, {"goal": "烽台通车", "alternative": "河渡"}, commands)
        session.set_clock(False)
        session.advance(22)
        job = session.game.state.squads[worker].job
        assert job.reservation == {"wood": 1} and job.reservation_node == "L"
        funding = session.view(faction)["projects"]["beacon"]["funding"]
        assert funding["shipments"] == [{"unit": worker, "wood": 1, "phase": "pickup", "will_build": True}]
        assert worker not in funding["deliveries"]
        assert session.view("stone")["projects"]["beacon"]["funding"]["shipments"] == []

        replacing = Planning("commander", faction, 22, plan.epoch, 0, model._input(session.view(faction)), Future())
        draft = {"action": "move", "object_id": worker, "parameters": {"target": "F"}}
        accepted_move, reasons = model._commands(replacing, [draft])
        assert not accepted_move and reasons[0]["reason"] == "active_project_requires_replaces"
        accepted_move, reasons = model._commands(replacing, [{**draft, "replaces": commands[1].command_id}])
        assert not reasons and accepted_move[0].replaces == commands[1].command_id

    with closing(Session(scenario, path)) as resumed:
        finishes = contribution + 2 + scenario.projects["beacon"].work_seconds
        resumed.advance(finishes - resumed.clock()["world_second"] - 2)
        assert not resumed.game.navigation.physical("T-C")
        resumed.advance(2)
        assert resumed.game.navigation.physical("T-C")
        events = resumed.game.state.events
        drop, = (event for event in events if event.kind == "cargo.unload" and event.data.get("project") == "beacon")
        work, = (event for event in events if event.kind == "project.started")
        investment = resumed.game.event(drop.data["investment"])
        assert investment.kind == "project.invested" and investment.data["wood"] == 1
        assert work.second == drop.second == investment.second == contribution + 2
        assert work.data["investors"] == {faction: 2}
        assert resumed.game.economy.stock(faction, "T", "wood") == 0
        assert not resumed.game.state.squads[worker].cargo
        model.session = resumed
        choices = model._input(resumed.view(faction))["freight_choices"][wagon]
        alternative = choices["unused_entrances"]["T-C"]["draft"]["parameters"]
        assert alternative["route"] == ["L-T", "T-C"] and alternative["return_route"][0] == "T-C"
        submit(resumed, faction, "claim", wagon, **alternative)
        resumed.advance(480)
        order = resumed.game.state.orders[alternative["order"]]
        assert order.state == "delivered" and order.route == ["L-T", "T-C"]
        assert resumed.view(faction)["campaign"]["used_entrances"] == ["T-C"]
        assert resumed.view("stone")["campaign"]["used_entrances"] == []
        campaign = resumed.view(faction)["campaign"]
        assert model._input(resumed.view(faction))["campaign"] == {
            **campaign, "phase": "open", "needs_entrance": True,
        }
        resumed.game.materials.validate()
    assert Replay.read(path).verify()["verified"]


@pytest.mark.parametrize("other_finishes", [False, True])
def test_project_freight_keeps_wood_beyond_the_unfunded_amount(scenario, other_finishes):
    g = Game(scenario)
    lantern, stone = "lantern", "stone"
    worker, wagon = "lantern:worker:1", "stone:wagon:1"
    g.set_clock(False)
    issue(g, lantern, "invest", "beacon", wood=1)
    if other_finishes:
        issue(g, lantern, "haul", worker, source="L", target="T", resource="wood", amount=1, project="beacon")
    issue(g, stone, "haul", wagon, source="S", target="T", resource="wood", amount=2, project="beacon")
    g.advance(330)
    expected = {lantern: 2} if other_finishes else {lantern: 1, stone: 1}
    assert g.state.projects["beacon"].investment == expected
    assert [event.data["amount"] for event in g.state.events
            if event.kind == "cargo.unload" and event.data.get("project")] == [1]
    assert g.state.squads[wagon].node == "T" and g.state.squads[wagon].cargo == {"wood": 2 if other_finishes else 1}
    assert g.economy.stock(stone, "T", "wood") == 0
    g.materials.validate()


def test_project_crew_waits_for_another_factions_physical_contribution(scenario):
    g = Game(scenario)
    worker = "stone:worker:1"
    g.set_clock(False)
    issue(g, "stone", "haul", worker, source="S", target="T", resource="wood", amount=1, project="beacon",
          build_after_funding=True)
    g.advance(309)
    crew = g.state.squads[worker]
    assert crew.job.kind == "build" and crew.job.finish is None and crew.blocked_reason == "awaiting_project_wood"
    assert g.state.projects["beacon"].investment == {"stone": 1}
    assert not g.navigation.physical("T-C") and g.economy.stock("lantern", "T", "wood") == 1
    issue(g, "lantern", "invest", "beacon", wood=1)
    g.advance(1)
    assert g.state.projects["beacon"].progress == 0 and crew.job.finish is None
    g.advance(1)
    assert crew.job.finish == 311 + scenario.projects["beacon"].work_seconds
    g.advance(scenario.projects["beacon"].work_seconds)
    assert g.navigation.physical("T-C") and g.state.projects["beacon"].investment == {"stone": 1, "lantern": 1}
    g.materials.validate()


def test_project_freight_releases_its_reservation_if_funding_completes_before_loading(scenario):
    lantern = scenario.factions["lantern"]
    lantern = lantern.model_copy(update={"stock": {**lantern.stock, "T": {"wood": 2}}})
    g = Game(scenario.model_copy(update={"factions": {**scenario.factions, "lantern": lantern}}))
    owner, worker = "lantern", "lantern:worker:1"
    home_wood = g.economy.stock(owner, "L", "wood")
    batches = g.materials.lots(("stock", "L", owner), "wood")
    g.set_clock(False)
    issue(g, owner, "haul", worker, source="L", target="T", resource="wood", amount=1, project="beacon",
          build_after_funding=True)
    g.advance(20)
    crew = g.state.squads[worker]
    assert crew.job.reservation == {"wood": 1}
    issue(g, owner, "invest", "beacon", wood=2)
    g.advance(42)
    assert crew.job.kind == "build" and crew.leg.edge == "L-T" and not crew.cargo
    assert g.economy.stock(owner, "L", "wood") == home_wood
    assert g.materials.lots(("stock", "L", owner), "wood") == batches
    assert not any(event.kind == "cargo.load" for event in g.state.events)
    until(g, lambda: g.navigation.physical("T-C"))
    assert g.state.projects["beacon"].investment == {owner: 2}
    g.materials.validate()


def test_losing_the_beacon_can_be_recovered_by_resupply_and_a_real_permit(scenario):
    from sim2.platform.rts.views import preview

    g = Game(scenario)
    g.set_clock(False)
    worker, guard, wagon = "lantern:worker:1", "lantern:guard:1", "lantern:wagon:1"
    engineer, rival = "stone:worker:1", "stone:guard:1"

    def at(second):
        g.advance(second - g.state.second)

    issue(g, "lantern", "guard", guard, target="T")
    issue(g, "lantern", "haul", worker, source="L", target="T", resource="wood", amount=1)
    issue(g, "stone", "haul", engineer, source="S", target="T", resource="wood", amount=1)
    at(301)
    assert g.state.sites["T"].controller == "lantern"
    issue(g, "lantern", "build", worker, project="beacon")
    at(310)
    _, first = issue(g, "lantern", "claim", wagon, order="order:1", route=["L-T", "T-C"])
    at(482)
    accepted(g, "lantern", first)
    issue(g, "lantern", "haul", worker, source="L", target="T", resource="wood", amount=1)
    at(601)
    issue(g, "stone", "guard", rival, target="T")
    issue(g, "mabang", "guard", "mabang:guard:1", target="F")
    at(650)
    issue(g, "stone", "haul", engineer, source="S", target="T", resource="grain", amount=1, recipient=rival)
    at(721)
    assert g.state.squads[guard].hungry and g.state.sites["T"].vacant_since == 721
    issue(g, "lantern", "retreat", guard)
    at(842)
    assert g.state.squads[guard].node == "L" and not g.state.squads[guard].cargo
    assert g.state.orders["order:1"].state == "delivered"
    issue(g, "mabang", "set_gate", "F-C", mode="closed")
    at(903)
    assert g.state.sites["T"].controller == "stone"
    issue(g, "stone", "set_gate", "T-C", mode="restricted")
    issue(g, "lantern", "collect", worker, target="L", resource="grain")
    at(1092)
    assert preview(g, "lantern", wagon, "C", delivery=True)["reason"] == "permit_required"
    issue(g, "lantern", "offer_permit", "T-C", partner="stone")
    at(1093)
    permit = g.state.permits["permit:1"]
    issue(g, "stone", "accept_permit", permit.id, version=permit.version)
    at(1094)
    assert preview(g, "lantern", wagon, "C", delivery=True)["permit_fees"] == {permit.id: 1}
    _, second = issue(g, "lantern", "claim", wagon, order="order:2", route=["L-T", "T-C"])
    at(1204)
    accepted(g, "lantern", second)
    issue(g, "lantern", "load", worker, resource="grain", amount=1)
    at(1265)
    issue(g, "lantern", "transfer", worker, recipient=guard, resource="grain", amount=1)
    at(1326)
    assert g.state.squads[guard].cargo == {"grain": 1}
    issue(g, "lantern", "guard", guard, target="T")
    at(1455)
    assert g.state.squads[guard].node == "T" and g.state.squads[guard].stance == "guard"
    delivery = g.state.orders["order:2"]
    assert g.event(delivery.receipt).data["entrance"] == "T-C"
    payments = [e for e in g.state.events if e.kind == "agreement.paid"]
    assert len(payments) == 1 and payments[0].data["permit"] == permit.id
    assert g.event(payments[0].data["passage"]).data["order"] == delivery.id


def test_two_factions_claiming_one_order_cannot_both_lock_the_same_reward(scenario):
    g = Game(scenario)
    _, first = issue(g, "mabang", "claim", "mabang:wagon:1", order="order:1")
    _, second = issue(g, "lantern", "claim", "lantern:wagon:1", order="order:1")
    g.set_clock(False)
    g.advance(1)
    accepted(g, "mabang", first)
    assert g.state.receipts[g.key("lantern", second.command_id)].reason == "order_not_open"
    assert g.economy.stock("lantern", "L", "grain") == 8
    assert g.state.orders["order:2"].state == "open"
    issue(g, "mabang", "cancel", "mabang:wagon:1")
    g.advance(239)
    assert g.state.orders["order:1"].state == "cancelled"
    assert g.state.orders["order:3"].state == "open"
    assert g.state.squads["mabang:wagon:1"].cargo == {"grain": 2}


def test_rule_commander_season_records_real_competition_and_building(scenario, tmp_path):
    with closing(Session(scenario, tmp_path / "rules.sqlite3")) as session:
        book = Competition(session).complete_season()
        counts = Counter(event.kind for event in session.game.state.events)
        assert book["winner"] in {"mabang", "stone", "lantern"}
        assert len([row for row in book["standings"].values() if row["delivered"]]) >= 2
        assert counts["site.occupied"] > 0
        assert counts["order.delivered"] == sum(row["delivered"] for row in book["standings"].values())
        before = session.view(observer=True)
        session.next_season()
        after = session.view(observer=True)
        assert after["season"] == 2 and after["paused"]
        assert after["stocks"] == before["stocks"]
        assert after["units"] == before["units"]
        first_order = next(o for o in after["orders"].values() if o["season"] == 2)
        assert first_order["exclusive_for"] == book["winner"]


def test_two_entrances_and_two_titles_complete_the_campaign_and_keep_the_world_playable(scenario):
    g = Game(scenario)
    g.set_clock(False)
    issue(g, "mabang", "collect", "mabang:worker:1", target="M", repeat=True, until_stock=12)
    issue(g, "mabang", "dispatch", "mabang:wagon:1", source="M", return_node="M")
    issue(g, "lantern", "haul", "lantern:worker:1", source="L", target="T", amount=1, resource="wood")
    g.advance(242)
    issue(g, "lantern", "build", "lantern:worker:1", project="beacon")
    g.advance(g.season_end - g.state.second)
    assert g.state.projects["beacon"].state == "open"
    first = g.state.books[0]
    assert first["winner"] == "mabang" and first["standings"]["mabang"]["entrances"] == ["F-C"]
    assert not first["campaign"]
    g.market.next_season()
    assert g.navigation.physical("T-C")
    with closing(Session(scenario, None)) as session:
        session.game = g
        faction_view = session.view("mabang")
        assert faction_view["handoff"]["completed_projects"] == ["beacon"]
        opened = session.evidence("mabang", faction_view["projects"]["beacon"]["built_receipt"])
        assert opened["data"]["road_effect"] == {"opens": ["T-C"], "widens": []}
    issue(g, "mabang", "dispatch", "mabang:wagon:1", source="M", return_node="M", route=["M-W", "W-T", "T-C"])
    g.set_clock(False)
    g.advance(scenario.season_seconds)
    second = g.state.books[-1]
    assert second["winner"] == "mabang"
    assert "T-C" in second["standings"]["mabang"]["entrances"]
    assert second["campaign"] == ["mabang"]
    assert sum(event.kind == "campaign.completed" for event in g.state.events) == 1
    g.market.next_season()
    assert g.navigation.physical("T-C") and g.state.paused
    g.set_clock(False)
    until(g, lambda: any(order.season == 3 and order.state == "delivered" for order in g.state.orders.values()))


def test_checkpoint_restores_inflight_works_rations_and_contract_escrow(scenario, tmp_path):
    source, backup = tmp_path / "live.sqlite3", tmp_path / "copy.sqlite3"

    def continue_via_beacon(session):
        submit(session, "lantern", "dispatch", "lantern:wagon:1", source="L", return_node="L",
               route=["L-T", "T-C"])
        clock = session.clock()
        session.advance(clock["season_end"] - clock["world_second"])
        session.next_season()
        session.set_clock(False)
        session.advance(960)
        assert any(event.season == 2 and event.kind == "order.delivered" and event.data["entrance"] == "T-C"
                   for event in session.game.state.events)

    with closing(Session(scenario, source)) as session:
        g = session.game
        session.set_clock(False)
        submit(session, "mabang", "guard", "mabang:guard:1", target="F")
        submit(session, "mabang", "haul", "mabang:worker:1", target="F", resource="wood", amount=1)
        submit(session, "stone", "haul", "stone:worker:1", source="W", target="F", resource="wood", amount=1)
        submit(session, "stone", "load", "stone:wagon:1", resource="grain", amount=2)
        submit(session, "lantern", "haul", "lantern:worker:1", source="L", target="T", resource="wood", amount=1)
        session.advance(61)
        submit(session, "stone", "move", "stone:wagon:1", target="F")
        session.advance(439)
        submit(session, "mabang", "set_gate", "F-C", mode="closed")
        submit(session, "stone", "offer_permit", "F-C", partner="mabang", duration=60)
        submit(session, "lantern", "build", "lantern:worker:1", project="beacon")
        session.advance(1)
        permit = g.state.permits["permit:1"]
        submit(session, "mabang", "accept_permit", permit.id, version=permit.version)
        submit(session, "stone", "claim", "stone:wagon:1", order="order:1", route=["F-C"])
        session.advance(8)
        assert permit.fee_locked == permit.deposit_locked == 1
        assert g.state.squads["stone:wagon:1"].leg.permit == permit.id
        assert g.state.projects["beacon"].state == "building"
        assert g.state.squads["mabang:guard:1"].next_ration == 721
        session.save_copy(backup)
        session.advance(440)
        expected = g.state.model_dump()
        before_dispatch = session.input_cursor
        assert g.state.projects["beacon"].state == "open"
        assert g.state.orders["order:1"].state == "delivered"
        continue_via_beacon(session)
        next_season = g.state.model_dump()
    with closing(Session(scenario, backup)) as restored:
        restored.advance(440)
        assert restored.game.state.model_dump() == expected
        continue_via_beacon(restored)
        assert restored.game.state.model_dump() == next_season
    assert Replay.read(source).verify() == Replay.read(backup).verify()
    archive = Replay.read(source)
    assert archive.reconstruct(949, after_input=before_dispatch).model_dump() == expected
    assert len(archive.reconstruct(949).pending) == 1
    with pytest.raises(RuleError, match="rts_replay_input_outside_second"):
        archive.reconstruct(949, after_input=before_dispatch - 1)


def test_managed_desktop_parks_and_resumes_the_saved_operator(scenario, tmp_path):
    from sim2.api.rts import DesktopServer

    path = tmp_path / "managed-desktop.sqlite"
    with closing(Session(scenario, path)) as session, DesktopServer(0, session, managed=True) as server:
        token = server.connect()["token"]
        server.switch(token, "mabang")
        session.set_clock(False)
        session.advance(120)
        epoch = session.view("mabang")["control"]["mabang"]["epoch"]
        server.disconnect(token)
        assert session.clock()["paused"]
        assert session.player_faction() == "mabang"
        saved = session.game.state.model_copy(deep=True)
        cursor = session.input_cursor
    with closing(Session(scenario, path)) as session, DesktopServer(0, session, managed=True) as server:
        session.configure_opponents("rules", preserve_player=True)
        hello = server.connect()
        assert hello["resume_faction"] == "mabang"
        restored = server.switch(hello["token"], hello["resume_faction"])
        assert restored["controller"]["mabang"]["epoch"] == epoch
        competing = server.connect()
        assert "resume_faction" not in competing
        with pytest.raises(RuleError, match="another_commander_connected"):
            server.switch(competing["token"], "stone")
        assert session.game.state == saved and session.input_cursor == cursor
        server.switch(hello["token"], "")
        assert session.player_faction() == ""
    assert Replay.read(path).verify()["through_second"] == 120


def test_verified_fork_keeps_origins_and_can_diverge_without_touching_source(scenario, tmp_path):
    source, alternate = tmp_path / "main.sqlite", tmp_path / "alternate.sqlite"
    wagon = "mabang:wagon:1"
    with closing(Session(scenario, source)) as session:
        session.take_control("mabang", "rules")
        original_identity = session.instance_id
        claim = make_command(session.game, "mabang", "claim", wagon, order="order:1")
        queued = session.submit("mabang", "player", claim)
        assert session.submit("mabang", "player", claim) == queued
        session.set_clock(False)
        session.advance(120)
        checkpoint = session.game.state.model_copy(deep=True)
        session.advance(181)
        delivered = session.game.state.orders["order:1"].receipt
        assert delivered > 0

    original_bytes = source.read_bytes()
    archive = Replay.read(source)
    assert archive.verify()["inputs"] == 3
    exported = archive.fork(120, alternate)
    assert exported["world_second"] == 120
    assert Replay.read(alternate).reconstruct(120) == checkpoint
    with pytest.raises(RuleError, match="snapshot_destination_exists"):
        archive.fork(120, alternate)
    changed_package = scenario.model_copy(update={"season_seconds": scenario.season_seconds + 100})
    with pytest.raises(RuleError, match="rts_scenario_changed"):
        Session(changed_package, alternate)
    with closing(Session(changed_package, alternate, use_saved_scenario=True)) as branch:
        assert branch.scenario == scenario
        assert branch.instance_id != original_identity and branch.game.state == checkpoint
        assert branch.submit("mabang", "player", claim).status == "accepted"
        attempted = submit(branch, "mabang", "cancel", wagon)
        branch.advance(1)
        assert branch.game.state.receipts[branch.game.key("mabang", attempted.command_id)].reason == "stale_unit_version"
        submit(branch, "mabang", "cancel", wagon)
        branch.advance(180)
        assert branch.game.state.orders["order:1"].state == "cancelled"
        assert branch.game.state.squads[wagon].cargo == {"grain": 2}
    assert Replay.read(alternate).verify()["inputs"] == 5
    assert Replay.read(source).saved.orders["order:1"].receipt == delivered
    assert source.read_bytes() == original_bytes


def test_fork_preserves_a_consumed_reroute_on_every_reconstruction(scenario, tmp_path):
    source, branch = tmp_path / "reroute.sqlite", tmp_path / "reroute-branch.sqlite"
    faction, wagon = "mabang", "mabang:wagon:1"
    route = ["M-F", "W-F"]
    with closing(Session(scenario, source)) as session:
        session.configure_opponents("agent")
        session.set_clock(False)
        session.set_road_obstruction("M-W", True)
        submit(session, faction, "move", wagon, target="W", route=["M-W"])
        session.advance(1)
        assert session.view(faction)["units"][wagon]["blocked_reason"] == "road_unbuilt_or_blocked"
        command = make_command(session.game, faction, "reroute", wagon, route=route)
        session.submit_plan(faction, 1, command.controller_epoch, {"goal": "经河渡继续到林场"}, [command])
        session.advance(241)
        assert session.view(faction)["units"][wagon]["node"] == "W"
        assert session.game.state.squads[wagon].job is None

    archive = Replay.read(source)
    archive.fork(archive.saved.second, branch)
    alternative = Replay.read(branch)
    assert alternative.saved == archive.saved
    assert archive.verify() == alternative.verify()
    entry, = [item for item in archive.inputs if item.action == "plan"]
    assert entry.arguments["commands"][0]["parameters"]["route"] == route


def test_format_one_migration_keeps_pending_units_and_preexisting_receipts(scenario, tmp_path):
    from sim2.infra.storage.store import WorldStore

    legacy = tmp_path / "legacy.sqlite"
    game = Game(scenario)
    game.set_clock(False)
    _, claim = issue(game, "mabang", "claim", "mabang:wagon:1", order="order:1")
    game.advance(125)
    issue(game, "lantern", "collect", "lantern:worker:1", resource="grain")
    with closing(WorldStore(legacy)) as store, store.transaction():
        meta = store.repositories.metadata
        meta.set("instance_id", "legacy-instance")
        meta.set("rts.identity", {"format": 1, "scenario": scenario.fingerprint,
                                  "instance": "legacy-instance", "epoch": "legacy-epoch"})
        meta.set("rts.state", game.state.model_dump(mode="json", exclude={"events"}))
        meta.set("rts.event_cursor", len(game.state.events))
        for event in game.state.events:
            store.repositories.events.append_event("rts." + event.kind, None, event.second // 60,
                                                   {"rts_event": event.model_dump(mode="json")})
    old_bytes = legacy.read_bytes()
    with pytest.raises(RuleError, match="rts_replay_requires_current_save"):
        Replay.read(legacy)
    assert legacy.read_bytes() == old_bytes

    with closing(Session(scenario, legacy)) as session:
        assert session.instance_id == "legacy-instance" and session.world_epoch == "legacy-epoch"
        assert session.game.state == game.state
        assert session.submit("mabang", "rules", claim).status == "accepted"
        assert session.game.state.pending == game.state.pending
        session.advance(237)
        assert session.game.state.orders["order:1"].state == "delivered"
        assert session.game.state.receipts[game.key("mabang", claim.command_id)].evidence == (
            game.state.receipts[game.key("mabang", claim.command_id)].evidence
        )

    replay = Replay.read(legacy)
    assert replay.verify()["from_second"] == 125
    assert replay.base == game.state
    with pytest.raises(RuleError, match="rts_replay_second_out_of_range"):
        replay.reconstruct(124)


def test_old_save_starts_material_tracking_once_at_a_logged_checkpoint(scenario, tmp_path):
    from sim2.infra.storage.store import WorldStore
    from sim2.platform.rts.persistence import _start, new_identity
    from sim2.platform.rts.state import initial_match

    path = tmp_path / "before-material-tracking.sqlite"
    old = Game(scenario, initial_match(scenario))
    old.market.publish()
    old.set_clock(False)
    unit = "stone:wagon:1"
    issue(old, "stone", "claim", unit, order="order:1", return_node="")
    old.advance(1)
    assert old.state.squads[unit].job.reservation == {"grain": 2}
    with closing(WorldStore(path)) as store, store.transaction():
        _start(store, new_identity(scenario), scenario, old.state)

    assert Replay.read(path).verify()["inputs"] == 0
    with closing(Session(scenario, path)) as active:
        lots = active.game.materials.lots(("reservation", unit), "grain")
        assert sum(lot.amount for lot in lots) == 2
        assert not any(lot.receipts for lot in lots)
        assert active.game.state.events[:-1] == old.state.events
        active.advance(600)
        order = active.game.state.orders["order:1"]
        assert order.state == "delivered" and order.route == ["S-W", "W-F", "F-C"]
    with closing(Session(scenario, path)) as restored:
        assert sum(event.kind == "materials.tracking_started" for event in restored.game.state.events) == 1
    archive = Replay.read(path)
    assert archive.verify()["inputs"] == 1
    assert archive.reconstruct(1, after_input=0) == old.state


def test_replay_rejects_missing_or_altered_committed_evidence(scenario, tmp_path):
    from sim2.infra.storage.store import WorldStore

    path = tmp_path / "inconsistent.sqlite"
    with closing(Session(scenario, path)) as session:
        submit(session, "mabang", "claim", "mabang:wagon:1", order="order:1")
        session.set_clock(False)
        session.advance(301)
    archive = Replay.read(path)
    receipt = next(e for e in archive.saved.events if e.kind == "order.delivered")
    receipt.data["wood"] = 2
    with pytest.raises(RuleError, match=f"rts_replay_event_mismatch:{receipt.id}"):
        archive.verify()
    with closing(WorldStore(path)) as store, store.transaction():
        head = store.repositories.metadata.get("rts.head")
        store.repositories.metadata.set("rts.head", {**head, "inputs": head["inputs"] + 1})
    with pytest.raises(RuleError, match="rts_save_head_mismatch"):
        Replay.read(path)


def test_balance_exports_the_actual_seed_config_and_a_replayable_result(scenario, tmp_path):
    from sim2.bridge.rts.balance import run_balance

    rows = run_balance(scenario, 1, 1, seeds=[43], lanes=True, assets=True, trace_dir=tmp_path)
    row = rows["gdd"]["runs"][0]
    assert row["seed"] == 43 and row["replay"]["verified"]
    replay = Replay.read(Path(row["trace"]))
    assert replay.scenario.seed == 43
    assert replay.saved.books[0]["winner"] == row["winner"]
    assert replay.saved.books[0]["standings"] == row["standings"]
    evidence = row["evidence"]
    season = evidence["seasons"][0]
    assert season["standings"] == replay.saved.books[0]["standings"]
    assert season["winner"] or season["no_title_reason"] in {"tied", "no_qualified_faction"}
    for faction, first in season["first_two_deliveries"].items():
        actual = [e.id for e in replay.saved.events if e.kind == "order.delivered" and e.data["faction"] == faction]
        assert [e["receipt"] for e in first] == actual[:2]
    for load in season["loading"]:
        if load["loaded"] is not None:
            events = replay.saved.events
            assert load["seconds"] == events[load["loaded"] - 1].second - events[load["reserved"] - 1].second
    assert sum(item["seconds"] for item in evidence["control_seconds"] if item["node"] == "F") == scenario.season_seconds
    assert evidence["final_stocks"] == replay.saved.stocks and evidence["initial_stocks"] == replay.base.stocks
    counterpart = rows["dual_lane"]["runs"][0]
    paired = rows["gdd"]["paired_dual_lane"][0]
    assert paired["shared_lane_winners"] == row["seasons"] and paired["dual_lane_winners"] == counterpart["seasons"]
    assert Replay.read(Path(counterpart["trace"])).verify()["verified"]
    assets = rows["gdd"]["paired_assets"][0]
    assert assets["seed"] == 43 and assets["baseline"]["seasons"] == row["seasons"]
    for variant, cart, forest, tower in (("assets_next", "lantern", "mabang", "stone"),
                                         ("assets_previous", "stone", "lantern", "mabang")):
        other = rows[variant]["runs"][0]
        alternative = Replay.read(Path(other["trace"]))
        assert alternative.verify()["verified"]
        assert alternative.scenario.edges == replay.scenario.edges and alternative.scenario.market == replay.scenario.market
        assert other["assignment"] == row["assignment"] and other["priority_offset"] == row["priority_offset"]
        assert other["opening_wagon_grain"][cart] == alternative.base.squads[cart + ":wagon:1"].cargo["grain"] == 2
        assert alternative.base.stocks["W"][forest]["wood"] == 2
        assert alternative.base.stocks["T"][tower]["wood"] == 1
        assert alternative.scenario.factions[cart].home == replay.scenario.factions[cart].home
        assert alternative.saved.books[0]["winner"] == other["winner"]
        assert assets["variants"][variant]["seasons"] == other["seasons"]


def test_abandoned_forestry_waits_in_a_real_reservation_until_the_same_crew_returns(scenario):
    scenario = scenario.model_copy(update={"nodes": {**scenario.nodes, "W": scenario.nodes["W"].model_copy(update={"timber": 2})}})
    g = Game(scenario)
    g.set_clock(False)
    stone, lamp = "stone:worker:1", "lantern:worker:1"
    issue(g, "stone", "collect", stone, target="W", resource="wood")
    issue(g, "lantern", "collect", lamp, target="W", resource="wood")
    g.advance(200)
    assert g.state.sites["W"].timber == 0
    issue(g, "stone", "move", stone, target="S")
    g.advance(121)
    pending_work = scenario.production_time("wood") - 80
    assert g.state.squads[stone].work_memory["W:wood"] == pending_work
    assert g.economy.stock("stone", "W", "wood") == 2
    assert any(event.kind == "job.failed" and event.data["unit"] == lamp
               and event.data["reason"] == "forest_depleted" for event in g.state.events)
    issue(g, "stone", "collect", stone, target="W", resource="wood")
    expected = g.state.second + 1 + scenario.edges["S-W"].seconds + pending_work
    until(g, lambda: g.economy.stock("stone", "W", "wood") == 4)
    assert g.state.second == expected
    assert g.state.sites["W"].timber == 0
    assert sum(e.kind == "stock.produced" and e.data["node"] == "W" for e in g.state.events) == 1


def test_convoy_takes_one_lane_and_detaches_only_after_reaching_a_node(scenario):
    g = Game(scenario)
    g.set_clock(False)
    guard, wagon, worker = ("mabang:guard:1", "mabang:wagon:1", "mabang:worker:1")
    issue(g, "mabang", "escort", guard, wagon=wagon)
    issue(g, "mabang", "move", wagon, target="F")
    issue(g, "mabang", "move", worker, target="F")
    g.advance(1)
    assert g.state.squads[guard].leg.group == g.state.squads[wagon].leg.group == wagon
    assert g.state.squads[worker].blocked_reason == "busy"
    g.advance(20)
    _, detach = issue(g, "mabang", "detach", guard)
    g.advance(1)
    accepted(g, "mabang", detach)
    assert g.state.squads[guard].escort == wagon
    g.advance(99)
    assert g.state.squads[guard].node == g.state.squads[wagon].node == "F"
    assert not g.state.squads[guard].escort
    assert g.state.squads[worker].leg.entered == 121


def test_simultaneous_crews_wait_for_the_same_last_forest_batch(scenario):
    forest = scenario.nodes["W"].model_copy(update={"timber": scenario.forest_wood_yield})
    g = Game(scenario.model_copy(update={"nodes": {**scenario.nodes, "W": forest}}))
    crews = ("stone:worker:1", "stone:worker:2")
    g.set_clock(False)
    issue(g, "stone", "train", crews[0], kind="worker")
    until(g, lambda: crews[1] in g.state.squads)
    for crew in crews:
        issue(g, "stone", "move", crew, target="W", route=["S-W"])
    until(g, lambda: all(g.state.squads[crew].node == "W" for crew in crews))
    starting_wood = g.economy.stock("stone", "W", "wood")
    for crew in crews:
        issue(g, "stone", "collect", crew, resource="wood", target="W")
    g.advance(1)
    cutting = [crew for crew in crews if g.state.squads[crew].job]
    assert len(cutting) == 1 and g.state.sites["W"].timber == 0
    winner = cutting[0]
    waiting = next(crew for crew in crews if crew != winner)
    assert any(e.kind == "job.failed" and e.data["unit"] == waiting and e.data["reason"] == "forest_depleted"
               for e in g.state.events)

    g.advance(40)
    expected_remaining = g.state.squads[winner].job.finish - g.state.second - 1
    starting_grain = g.economy.stock("stone", "S", "grain")
    issue(g, "stone", "collect", winner, resource="grain", target="S")
    issue(g, "stone", "collect", waiting, resource="wood", target="W")
    until(g, lambda: g.economy.stock("stone", "S", "grain") == starting_grain + scenario.grain_yield)
    assert g.economy.stock("stone", "W", "wood") == starting_wood
    assert g.state.squads[winner].work_memory == {"W:wood": expected_remaining}
    assert g.state.squads[waiting].work_memory == {}
    issue(g, "stone", "collect", winner, resource="wood", target="W")
    until(g, lambda: g.state.squads[winner].node == "W")
    finish = g.state.squads[winner].job.finish
    assert finish == g.state.second + expected_remaining
    g.advance(expected_remaining - 1)
    assert g.economy.stock("stone", "W", "wood") == starting_wood
    g.advance(1)
    assert g.economy.stock("stone", "W", "wood") == starting_wood + scenario.forest_wood_yield
    assert g.state.sites["W"].timber == 0
    assert sum(e.kind == "stock.produced" and e.data["node"] == "W" for e in g.state.events) == 1


def test_opposite_carts_share_the_bridge_while_ordinary_directions_can_run_together(scenario):
    g = Game(scenario)
    g.set_clock(False)
    guard, wagon, worker = "mabang:guard:1", "mabang:wagon:1", "mabang:worker:1"
    other, returning = "stone:guard:1", "stone:wagon:1"
    issue(g, "stone", "move", other, target="F", route=["S-W", "W-F"])
    issue(g, "stone", "move", returning, target="C", route=["S-W", "W-F", "F-C"])
    until(g, lambda: g.state.squads[other].node == "F" and g.state.squads[returning].node == "C")
    issue(g, "mabang", "escort", guard, wagon=wagon)
    issue(g, "mabang", "move", wagon, target="F", route=["M-F"])
    issue(g, "mabang", "move", worker, target="F", route=["M-F"])
    issue(g, "stone", "move", other, target="M", route=["M-F"])
    g.advance(1)
    units = g.state.squads
    assert units[guard].leg.group == units[wagon].leg.group == wagon
    assert units[other].leg.origin == "F" and units[wagon].leg.origin == "M"
    assert units[other].leg.entered == units[wagon].leg.entered == g.state.second
    assert units[worker].queued_edge == "M-F"
    until(g, lambda: units[worker].leg is not None)
    assert units[worker].leg.entered == g.state.second and units[wagon].node == "F"

    issue(g, "mabang", "move", wagon, target="C", route=["F-C"])
    issue(g, "stone", "move", returning, target="F", route=["F-C"])
    g.advance(1)
    entered = [units[unit] for unit in (wagon, returning) if units[unit].leg]
    queued = [units[unit] for unit in (wagon, returning) if units[unit].queued_edge == "F-C"]
    assert len(entered) == len(queued) == 1
    assert entered[0].node != queued[0].node and queued[0].blocked_reason == "busy"
    crossing = entered[0].leg
    g.advance(crossing.arrives - g.state.second)
    assert queued[0].leg.entered == crossing.arrives
    assert queued[0].leg.origin == crossing.destination and queued[0].leg.destination == crossing.origin


def test_reinforcements_break_a_tie_then_need_separate_time_to_raise_a_flag(scenario):
    g = Game(scenario)
    g.set_clock(False)
    issue(g, "mabang", "train", "mabang:worker:1", kind="guard")
    issue(g, "mabang", "guard", "mabang:guard:1", target="W")
    issue(g, "stone", "guard", "stone:guard:1", target="W")
    g.advance(181)
    point = g.state.sites["W"]
    assert point.contested and not point.controller and not point.advantage_side
    issue(g, "mabang", "guard", "mabang:guard:2", target="W")
    g.advance(181)
    assert point.contested and point.advantage_side == "mabang"
    g.advance(59)
    assert point.contested and not point.controller
    g.advance(1)
    assert not point.contested and not point.controller
    assert g.state.squads["stone:guard:1"].stance == "retreat"
    g.advance(119)
    assert not point.controller
    g.advance(1)
    assert point.controller == "mabang"


@pytest.mark.parametrize("defense", ["ruined", "staffed", "vacant"])
def test_beacon_bonus_requires_both_repair_and_a_staffed_flag(scenario, defense):
    g = Game(scenario)
    local, stone, mabang = "lantern:guard:1", "stone:guard:1", "mabang:guard:1"
    work = "lantern:worker:1"
    g.set_clock(False)
    issue(g, "lantern", "guard", local, target="T")
    issue(g, "lantern", "haul", work, source="L", target="T", resource="wood", amount=1)
    issue(g, "stone", "move", stone, target="T")
    issue(g, "mabang", "move", mabang, target="T", route=["M-W", "W-T"])
    g.advance(301)
    site = g.state.sites["T"]
    assert site.controller == "lantern" and not site.contested
    assert all(g.state.squads[unit].node == "T" for unit in (local, stone, mabang, work))
    if defense != "ruined":
        issue(g, "lantern", "build", work, project="beacon")
    g.advance(181)
    assert g.navigation.physical("T-C") == (defense != "ruined")

    issue(g, "stone", "guard", stone, target="T")
    if defense == "vacant":
        issue(g, "lantern", "cancel", local)
        issue(g, "mabang", "guard", mabang, target="T")
    g.advance(2)
    assert site.contested and site.controller == "lantern"
    assert bool(site.vacant_since) == (defense == "vacant")
    assert site.advantage_side == ("lantern" if defense == "staffed" else "")
    g.advance(scenario.pressure_seconds - 1)
    assert site.contested and g.state.squads[stone].stance == "guard"
    g.advance(1)
    assert site.contested == (defense != "staffed")
    if defense == "staffed":
        assert g.state.squads[stone].stance == "retreat"
    elif defense == "vacant":
        assert not site.controller


@pytest.mark.parametrize("delay", [0, 1])
def test_ration_consumes_only_grain_physically_delivered_at_its_boundary(scenario, delay):
    g = Game(scenario)
    g.set_clock(False)
    guard_id = "mabang:guard:1"
    issue(g, "mabang", "guard", guard_id, target="F")
    g.advance(479 + delay)
    issue(g, "mabang", "haul", "mabang:worker:1", source="M", target="F", recipient=guard_id,
          resource="grain", amount=1)
    g.advance(720 - g.state.second)
    guard = g.state.squads[guard_id]
    assert guard.next_ration == 721 and guard.cargo == {}
    g.advance(1)
    assert guard.hungry == bool(delay)
    assert bool(g.state.sites["F"].vacant_since) == bool(delay)
    g.advance(1)
    assert not guard.hungry and guard.cargo == {}
    meals = [event for event in g.state.events if event.kind == "guard.ration"]
    assert len(meals) == 3
    assert meals[-1].second == 721 + delay


def test_guard_forecast_allocates_shared_grain_once_at_staggered_meals(scenario):
    from sim2.platform.rts.views import snapshot

    mabang = scenario.factions["mabang"].model_copy(update={
        "stock": {"M": {"grain": 4, "wood": 4}, "F": {"grain": 1, "wood": 1}},
    })
    game = Game(scenario.model_copy(update={"factions": {**scenario.factions, "mabang": mabang}}))
    first, second, worker = "mabang:guard:1", "mabang:guard:2", "mabang:worker:1"
    game.set_clock(False)
    issue(game, "mabang", "guard", first, target="F")
    issue(game, "mabang", "train", worker, kind="guard")
    game.advance(181)
    issue(game, "mabang", "move", worker, target="F")
    issue(game, "lantern", "move", "lantern:worker:1", target="F")
    game.advance(119)
    issue(game, "mabang", "guard", second, target="F")
    game.advance(10)
    issue(game, "mabang", "depot", worker, target="F")
    game.advance(121)
    guards = snapshot(game, "mabang")["units"]
    next_meal = guards[second]["next_ration"]
    assert guards[first]["supply"]["shortage_at"] == 721
    assert guards[second]["supply"]["shortage_at"] == next_meal + scenario.ration_seconds
    assert guards[first]["supply"]["local_grain"] == 1
    assert guards[second]["supply"]["refuge"] == "F"
    assert guards[second]["supply"]["refuge_seconds"] == 0
    rival_view = snapshot(game, "lantern")["units"]
    assert all(id_ in rival_view and "supply" not in rival_view[id_] for id_ in (first, second))
    game.advance(next_meal - game.state.second)
    meals = [event for event in game.state.events if event.kind == "guard.ration" and event.second == next_meal]
    assert len(meals) == 1 and meals[0].data["unit"] == second and meals[0].data["source"] == "outpost"
    assert game.economy.stock("mabang", "F", "grain") == 0
    assert snapshot(game, "mabang")["units"][first]["supply"]["refuge"] == ""
    game.advance(721 - game.state.second)
    assert game.state.squads[first].hungry and not game.state.squads[second].hungry


def test_producing_crew_can_relieve_a_forestry_post_and_resume_the_saved_batch(scenario):
    game = Game(scenario)
    game.set_clock(False)
    faction, guard, worker = "mabang", "mabang:guard:1", "mabang:worker:1"
    issue(game, faction, "guard", guard, target="W")
    issue(game, faction, "collect", worker, target="M", repeat=True)
    game.advance(250)

    own = snapshot(game, faction)
    quote = own["guard_relief"][guard][worker]
    assert quote == {"source": "M", "amount": 1, "already_loaded": False, "seconds": 300,
                     "pickup_route": [], "delivery_route": ["M-W"]}
    assert own["world_second"] + quote["seconds"] < own["units"][guard]["supply"]["shortage_at"]
    other = snapshot(game, "stone")
    assert guard in other["units"] and "supply" not in other["units"][guard] and guard not in other["guard_relief"]

    _, relief = issue(game, faction, "haul", worker, source="M", target="W", return_node="M",
                      recipient=guard, resource="grain", amount=quote["amount"])
    game.advance(1)
    accepted(game, faction, relief)
    crew = game.state.squads[worker]
    remaining_work = crew.work_memory["M:grain"]
    assert 0 < remaining_work < scenario.production_seconds
    assert guard not in snapshot(game, faction)["guard_relief"]
    until(game, lambda: any(event.kind == "cargo.unload" and event.data.get("recipient") == guard
                            for event in game.state.events))
    assert game.state.squads[guard].cargo == {"grain": 1}
    until(game, lambda: crew.node == "M" and crew.job is None)
    before = game.economy.stock(faction, "M", "grain")
    issue(game, faction, "collect", worker, target="M")
    game.advance(1)
    assert crew.job.finish - game.state.second == remaining_work
    game.advance(remaining_work)
    assert game.economy.stock(faction, "M", "grain") == before + scenario.grain_yield


def test_agent_plan_and_evidence_require_current_authority_and_fresh_world_time(scenario, tmp_path):
    path = tmp_path / "roles.sqlite3"
    with closing(Session(scenario, path)) as session:
        session.configure_opponents("agent")
        game = session.game
        unit = game.state.squads["mabang:worker:1"]
        prior = game.state.control["mabang"].epoch
        command = Command(command_id="old-agent", action="collect", controller_epoch=prior, object_id=unit.id,
                          if_version=unit.version, parameters={"target": "M"})
        session.take_control("mabang", "agent")
        with pytest.raises(RuleError, match="stale_controller_epoch"):
            session.submit_plan("mabang", 0, prior, {"goal": "old"}, [command])
        session.take_control("", "agent")
        current = game.state.control["mabang"].epoch
        session.set_clock(False)
        session.advance(scenario.plan_lifetime)
        with pytest.raises(RuleError, match="planning_window_elapsed"):
            session.submit_plan("mabang", 0, current, {"goal": "late"}, [])
        assert not game.state.pending
        actual = session.submit_plan("mabang", scenario.plan_lifetime, current, {"goal": "grain"},
                                     [command.model_copy(update={"controller_epoch": current})])
        assert session.evidence("mabang", actual)["kind"] == "model.plan"
        with pytest.raises(RuleError, match="unknown_receipt"):
            session.evidence("stone", actual)
        session.audit_plan("commander", scenario.plan_lifetime, "accepted", faction="mabang", iterations=1)
        session.advance(1)
        origin = session.view("mabang")["units"][unit.id]["job_origin"]
        assert origin == {"source": "agent", "evidence": game.state.receipts[game.key("mabang", "old-agent")].evidence}
        assert session.evidence("mabang", origin["evidence"])["data"]["source"] == "agent"
        with pytest.raises(RuleError, match="unknown_receipt"):
            session.evidence("stone", origin["evidence"])
    assert Replay.read(path).verify()["inputs"] == 6


def test_old_season_response_does_not_replan_or_trigger_fallback_in_the_new_season(scenario, tmp_path):
    from concurrent.futures import Future
    from types import SimpleNamespace

    from sim2.bridge.rts.models import ModelCommanders, Planning
    from sim2.bridge.rts.rules import RulesCommander

    faction, worker = "mabang", "mabang:worker:1"
    path = tmp_path / "season-authority.sqlite"
    with closing(Session(scenario, path)) as session:
        session.configure_opponents("agent")
        session.set_clock(False)
        boundary = session.clock()["season_end"]
        began = boundary - 6
        session.advance(began)
        epoch = session.view(faction)["control"][faction]["epoch"]
        session.submit_plan(faction, began, epoch, {"goal": "当前粮单"}, [])
        model = ModelCommanders.__new__(ModelCommanders)
        model.session = session
        model.options = RulesCommander()
        model.failures = {faction: 1}
        model.fallback = lambda *_: pytest.fail("A prior-season result must not trigger fallback")
        future = Future()
        future.set_result(SimpleNamespace(iterations=1, result={"status": "accepted", "output": {
            "goal": "赶走旧季任务", "alternative": "另派人", "commands": [
                {"action": "collect", "object_id": worker, "parameters": {"target": "M"}},
            ],
        }}))
        pending = Planning("commander", faction, began, epoch, 0, model._input(session.view(faction)), future)
        session.advance(boundary - began)
        review = session.role_work("story")
        session.next_season()
        assert session.view(faction)["plan"]["season"] == 1
        assert session.view(faction)["control"][faction]["epoch"] == epoch
        model._complete(faction, pending)
        assert model.failures == {faction: 1}
        events = session.game.state.events
        assert events[-1].kind == "model.audit" and events[-1].data["result"] == "stale_season"
        assert not session.game.state.pending
        for role in ("director", "god"):
            with pytest.raises(RuleError, match="stale_season"):
                session.submit_role(role, began, {}, {})
        assert not review
        season_note, = [note for note in session.game.state.notes.values() if note["event"] == "season.closed"]
        assert season_note["second"] == boundary and "无人获授经营牌" in season_note["body"]
        accepted_receipt = session.submit_plan(faction, boundary, epoch, {"goal": "新季计划"}, [])
        assert session.evidence(faction, accepted_receipt)["season"] == 2
        assert session.view(faction)["plan"]["season"] == 2
    assert Replay.read(path).verify()["season"] == 2


@pytest.mark.parametrize("finished", [7.9, 8.1, None])
def test_model_wall_deadline_uses_completion_time_even_while_paused(scenario, monkeypatch, finished):
    from concurrent.futures import Future
    from types import SimpleNamespace

    from sim2.bridge.rts import models
    from sim2.bridge.rts.rules import RulesCommander

    with closing(Session(scenario, None)) as session:
        faction = "mabang"
        worker = "mabang:worker:1"
        epoch = session.set_controller(faction, "agent")
        model = models.ModelCommanders.__new__(models.ModelCommanders)
        model.session = session
        model.options = RulesCommander()
        model.last_second = -1
        model.failures = {}
        view = session.view(faction)
        turn = SimpleNamespace(result={"status": "accepted", "output": {
            "goal": "产粮", "alternative": "保留营仓粮",
            "commands": [{"action": "collect", "object_id": worker, "parameters": {"target": "M"}}],
        }}, iterations=1)
        future = Future()
        if finished is not None:
            future.set_result(turn)
        else:
            assert future.set_running_or_notify_cancel()
        pending = models.Planning("commander", faction, 0, epoch, 0, model._input(view), future,
                                  finished_wall=finished)
        model.tasks = {faction: pending}
        model.draining = {}
        monkeypatch.setattr(models, "monotonic", lambda: 9.0)
        model.poll()
        if finished is None:
            assert not model.tasks and model.draining[faction] == {future}
            future.set_result(turn)
            model.poll()
        timely = finished == 7.9
        game = session.game
        assert [event.data["result"] for event in game.state.events if event.kind == "model.audit"] == [
            "accepted" if timely else "wall_timeout"
        ]
        assert not model.tasks and not model.draining
        assert game.state.second == 0 and game.state.squads[worker].job is None
        assert len(game.state.pending) == int(timely)
        assert session.advance(1) == 0
        session.set_clock(False)
        session.advance(1)
        assert bool(game.state.squads[worker].job) == timely


def test_commander_retries_while_an_expired_transport_is_still_running(scenario, monkeypatch):
    from concurrent.futures import Future
    from types import SimpleNamespace

    from sim2.bridge.rts import models
    from sim2.bridge.rts.rules import RulesCommander

    faction, wagon, worker = "mabang", "mabang:wagon:1", "mabang:worker:1"
    with closing(Session(scenario, None)) as session:
        session.set_controller(faction, "agent")
        session.set_clock(False)
        claim = submit(session, faction, "claim", wagon, order="order:1")
        session.advance(1)
        model = models.ModelCommanders.__new__(models.ModelCommanders)
        model.session, model.options = session, RulesCommander()
        model.tasks, model.last, model.last_epoch, model.failures, model.draining = {}, {}, {}, {}, {}
        model.last_second = -1
        fallback = []
        model.fallback = lambda side, view: fallback.append((side, view["units"][wagon]["job"]["command_id"]))
        clock = [0.0]
        monkeypatch.setattr(models, "monotonic", lambda: clock[0])
        monkeypatch.setattr(session, "role_work", lambda _: {})
        launched = []

        def send(_run, task):
            assert task.role == "commander"
            future = Future()
            assert future.set_running_or_notify_cancel()
            launched.append(future)
            return future

        model.pool = SimpleNamespace(submit=send)
        model._engine = lambda _: SimpleNamespace(run=None)
        model.poll()
        first, = launched
        clock[0] += scenario.model_timeout + 0.1
        model.poll()
        assert not fallback and session.view(faction)["units"][wagon]["job"]["command_id"] == claim.command_id

        session.advance(scenario.planning_seconds)
        model.poll()
        assert len(launched) == 2 and model.tasks[faction].future is launched[1]
        assert first.running()
        clock[0] += scenario.model_timeout + 0.1
        model.poll()
        assert fallback == [(faction, claim.command_id)] and not model.tasks

        session.advance(scenario.planning_seconds)
        model.poll()
        assert len(launched) == 2
        assert session.view(faction)["orders"]["order:1"]["state"] == "delivered"
        turn = SimpleNamespace(iterations=1, result={"status": "accepted", "output": {
            "goal": "补粮", "alternative": "保持卸货",
            "commands": [{"action": "collect", "object_id": worker, "parameters": {"target": "M"}}],
        }})
        first.set_result(turn)
        session.advance(1)
        model.poll()
        assert len(launched) == 3 and launched[1].running()
        assert not session.game.state.pending
        launched[1].set_result(turn)
        launched[2].set_result(turn)
        model.poll()
        assert not model.tasks and not model.draining
        assert [event.data["result"] for event in session.game.state.events if event.kind == "model.audit"] == [
            "wall_timeout", "wall_timeout", "accepted",
        ]
        session.advance(1)
        assert session.game.state.squads[worker].job.kind == "collect"
        assert len([fact for fact in session.game.state.events if fact.kind == "model.plan"]) == 1


def test_player_handoff_keeps_freight_and_starts_a_fresh_failure_budget(scenario, monkeypatch):
    from concurrent.futures import Future
    from types import SimpleNamespace

    from sim2.bridge.rts import models
    from sim2.bridge.rts.rules import RulesCommander

    with closing(Session(scenario, None)) as session:
        faction, wagon = "mabang", "mabang:wagon:1"
        game = session.game
        old = session.set_controller(faction, "agent")
        session.set_clock(False)
        claim = submit(session, faction, "claim", wagon, order="order:1")
        session.advance(1)
        initial = session.view(faction)["units"][wagon]
        model = models.ModelCommanders.__new__(models.ModelCommanders)
        model.session = session
        model.options = RulesCommander()
        model.last = {faction: (1, game.state.events[-1].id)}
        model.last_epoch = {faction: old}
        model.last_second = -1
        model.tasks = {}
        model.draining = {}
        model.failures = {faction: 1}
        fallback = []
        model.fallback = lambda *args: fallback.append(args)
        pending = models.Planning("commander", faction, 1, old, 0, model._input(session.view(faction)), Future())
        session.take_control(faction, "agent")
        session.set_clock(True)
        model._failure(faction, pending, "wall_timeout")
        session.take_control("", "agent")
        model._failure(faction, pending, "provider_failure")
        assert model.failures[faction] == 1 and not fallback
        player_view = session.view(faction)["units"][wagon]
        assert (player_view["leg"], player_view["job"], player_view["cargo"]) == (
            initial["leg"], initial["job"], initial["cargo"])
        session.set_clock(False)
        session.advance(scenario.replanning_seconds - 1)
        model.last[faction] = (1, game.state.events[-1].id)
        model._engine = lambda _role: SimpleNamespace(run=None)
        pool_call = Future()
        model.pool = SimpleNamespace(submit=lambda *_args: pool_call)
        monkeypatch.setattr(models, "monotonic", lambda: 0.0)
        model.poll()
        assert not model.tasks
        session.advance(1)
        model.poll()
        fresh = model.tasks[faction]
        assert fresh.epoch == old + 2 and fresh.second == 1 + scenario.replanning_seconds
        observed = next(unit for unit in fresh.context["units"] if unit["id"] == wagon)
        assert observed["job"]["command_id"] == claim.command_id and observed["cargo"] == {"grain": 2}
        assert faction not in model.failures
        model._failure(faction, fresh, "wall_timeout")
        assert model.failures[faction] == 1 and not fallback


def test_model_drafts_bind_only_objects_and_versions_seen_in_their_snapshot():
    from concurrent.futures import Future

    from sim2.bridge.rts.models import ModelCommanders, Planning

    unit = "mabang:wagon:1"
    context = {
        "units": [{"id": unit, "version": 9, "job": {"command_id": "loaded-before-plan"}, "replacement": None}],
        "permits": [], "exchanges": [], "projects": {}, "road_map": {}, "nodes": {},
    }
    plan = Planning("commander", "mabang", 480, 4, 0, context, Future())
    proposals = [
        {"action": "claim", "object_id": "order:1", "parameters": {}},
        {"action": "claim", "object_id": unit, "parameters": {"order": "order:1"}},
        {"action": "move", "object_id": unit, "parameters": {"target": "F"}},
    ]
    commands, screened = ModelCommanders._commands(plan, proposals)
    assert len(commands) == 1
    assert commands[0].if_version == 9 and commands[0].controller_epoch == 4
    assert commands[0].replaces == "loaded-before-plan"
    assert [item["object"] for item in screened] == ["order:1", unit]


@pytest.mark.parametrize("source", ["M", "C"], ids=["camp", "town"])
def test_commander_recovers_production_from_an_unfunded_grain_pickup(scenario, tmp_path, source):
    from concurrent.futures import Future

    from sim2.bridge.rts.models import ModelCommanders, Planning
    from sim2.bridge.rts.rules import RulesCommander

    faction, crew, wagon = "mabang", "mabang:worker:1", "mabang:wagon:1"
    camp = scenario.factions[faction].model_copy(update={"stock": {"M": {"wood": 4}}, "loaded_grain": 0})
    scenario = scenario.model_copy(update={"factions": {**scenario.factions, faction: camp}})
    path = tmp_path / "waiting-for-grain.sqlite3"
    with closing(Session(scenario, path)) as session:
        session.configure_opponents("agent")
        session.set_clock(False)
        waiting = submit(session, faction, "haul", crew, source=source, target="F", resource="grain", amount=1,
                         recipient="mabang:guard:1", return_node="M")
        submit(session, faction, "dispatch", wagon, source="M", return_node="M", min_grain=2, preload=True)
        session.advance(2 if source == "M" else 242)
        view = session.view(faction)
        assert view["units"][crew]["blocked_reason"] == "awaiting_stock"
        assert view["units"][wagon]["blocked_reason"] == "insufficient_local_grain"
        assert view["nodes"][source]["stock_available"]
        if source == "C":
            assert view["market"]["grain"] > 0 and not view["stocks"]["C"].get("grain")

        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        context = model._input(view)
        supply = context["home_supply"]
        assert supply["stalled_haul"]["source"] == source and supply["stalled_haul"]["grain"] == 0
        assert supply["draft"]["object_id"] == crew and supply["draft"]["replaces"] == waiting.command_id
        loading = supply["waiting_dispatches"][wagon]
        assert loading == {"load_grain": 2, "reserve_grain": 2, "warehouse_required": 4, "shortfall": 4,
                           "stock_ready_if_production_continues":
                               supply["first_grain_estimate"] + scenario.production_seconds + 1}
        pending = Planning("commander", faction, view["world_second"], view["control"][faction]["epoch"],
                           0, context, Future())
        commands, screened = model._commands(pending, [supply["draft"]])
        assert not screened and model._check_supply_recovery(pending, commands, screened) == commands
        session.submit_plan(faction, pending.second, pending.epoch,
                            {"goal": "恢复营粮供应", "alternative": "继续等候补给"}, commands)
        session.advance(supply["first_grain_estimate"] - pending.second)
        accepted(session.game, faction, commands[0])
        grain = next(event for event in session.game.state.events
                     if event.kind == "stock.produced" and event.data["unit"] == crew)
        assert grain.second == supply["first_grain_estimate"] and grain.data["node"] == "M"
        session.advance(1)
        after = model._input(session.view(faction))["home_supply"]
        assert after["producer"] == crew and after["waiting_dispatches"][wagon]["shortfall"] == 2
        assert after["waiting_dispatches"][wagon]["stock_ready_if_production_continues"] == loading[
            "stock_ready_if_production_continues"]
        session.advance(850)
        order = session.game.state.orders["order:1"]
        assert order.unit == wagon and order.state == "delivered"
        assert session.game.event(order.manifest).data["paths"] == [["M-F", "F-C"]]
    assert Replay.read(path).verify()["verified"]


def test_new_funded_grain_shipment_preserves_the_original_haul_during_planning(scenario):
    from concurrent.futures import Future

    from sim2.bridge.rts.models import ModelCommanders, Planning
    from sim2.bridge.rts.rules import RulesCommander

    faction, crew, wagon = "mabang", "mabang:worker:1", "mabang:wagon:1"
    camp = scenario.factions[faction].model_copy(update={"stock": {"M": {"wood": 4}}})
    scenario = scenario.model_copy(update={"factions": {**scenario.factions, faction: camp}})
    with closing(Session(scenario, None)) as session:
        session.configure_opponents("agent")
        session.set_clock(False)
        waiting = submit(session, faction, "haul", crew, source="F", target="M", resource="grain", amount=1)
        session.advance(122)
        view = session.view(faction)
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        context = model._input(view)
        pending = Planning("commander", faction, view["world_second"], view["control"][faction]["epoch"],
                           0, context, Future())
        commands, screened = model._commands(pending, [context["home_supply"]["draft"]])
        assert commands and not screened

        submit(session, faction, "haul", wagon, source="M", target="F", resource="grain", amount=2,
               already_loaded=True)
        session.advance(1)
        current = session.view(faction)
        assert current["units"][crew]["blocked_reason"] == "awaiting_stock"
        assert "draft" not in model._input(current)["home_supply"]
        assert not model._check_supply_recovery(pending, commands, screened)
        assert screened == [{"object": crew, "action": "collect", "reason": "supply_recovery_changed"}]
        assert current["units"][crew]["job"]["command_id"] == waiting.command_id
        session.advance(500)
        assert session.view(faction)["stocks"]["M"].get("grain") == 1


@pytest.mark.parametrize("guard_returns", [False, True], ids=["returns_grain", "preserves_handoff"])
def test_missed_guard_relief_offers_a_physical_return_to_stock(scenario, tmp_path, guard_returns):
    from concurrent.futures import Future

    from sim2.bridge.rts.models import ModelCommanders, Planning
    from sim2.bridge.rts.rules import RulesCommander

    faction, worker, guard = "mabang", "mabang:worker:1", "mabang:guard:1"
    path = tmp_path / "missed-relief.sqlite3"
    with closing(Session(scenario, path)) as session:
        session.configure_opponents("agent")
        session.set_clock(False)
        submit(session, faction, "guard", guard, target="F")
        original = submit(session, faction, "haul", worker, source="M", target="F", return_node="M",
                          resource="grain", amount=1, recipient=guard)
        submit(session, "stone", "collect", "stone:worker:1", target="W", resource="wood", repeat=True)
        session.advance(122)
        submit(session, faction, "retreat", guard)
        session.advance(121)

        view = session.view(faction)
        assert view["units"][worker]["blocked_reason"] == "awaiting_recipient"
        quote = view["units"][worker]["missed_relief_return"]
        assert (quote["recipient"], quote["return_node"], quote["grain"], quote["route"]) == (guard, "M", 1, ["M-F"])
        assert quote["draft"]["replaces"] == original.command_id
        assert "missed_relief_return" not in session.view("stone")["units"][worker]

        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        pending = Planning("commander", faction, view["world_second"], view["control"][faction]["epoch"],
                           0, model._input(view), Future())
        model_worker = next(unit for unit in pending.context["units"] if unit["id"] == worker)
        assert model_worker["missed_relief_return"] == quote
        commands, screened = model._commands(pending, [quote["draft"]])
        assert len(commands) == 1 and not screened
        if guard_returns:
            submit(session, faction, "guard", guard, target="F")
            session.advance(1)
            assert not model._check_missed_relief_returns(pending, commands, screened)
            assert screened == [{"object": worker, "action": "haul", "reason": "relief_return_changed"}]
        else:
            assert model._check_missed_relief_returns(pending, commands, screened) == commands
            session.submit_plan(faction, pending.second, pending.epoch,
                                {"goal": "错过接济后回仓", "alternative": "等待原接济"}, commands)
        session.advance(scenario.ration_seconds + scenario.transfer_seconds + 1 if guard_returns else 182)
        unload = [e for e in session.game.state.events if e.kind == "cargo.unload" and e.data["unit"] == worker]
        assert len(unload) == 1 and unload[0].data["amount"] == 1
        expected_node, expected_recipient = ("F", guard) if guard_returns else ("M", "")
        assert (unload[0].data["node"], unload[0].data["recipient"]) == (expected_node, expected_recipient)
        unit = session.view(faction)["units"][worker]
        assert not unit["cargo"] and "missed_relief_return" not in unit
        session.game.materials.validate()
    assert Replay.read(path).verify()["verified"]


def test_a_lost_order_wakes_the_commander_when_a_second_order_can_be_served(scenario):
    from concurrent.futures import Future
    from types import SimpleNamespace

    from sim2.bridge.rts.models import ModelCommanders, Planning
    from sim2.bridge.rts.rules import RulesCommander

    with closing(Session(scenario, None)) as session:
        faction, wagon = "mabang", "mabang:wagon:1"
        game = session.game
        game.control(faction, "agent")
        session.set_clock(False)
        submit(session, "lantern", "claim", "lantern:wagon:1", order="order:1")
        session.advance(1)
        lost = submit(session, faction, "claim", wagon, order="order:1")
        session.advance(1)
        assert game.state.receipts[game.key(faction, lost.command_id)].reason == "order_not_open"

        model = ModelCommanders.__new__(ModelCommanders)
        model.session = session
        model.options = RulesCommander()
        model.tasks, model.last, model.failures = {}, {faction: (0, 2)}, {faction: 0}
        model.draining = {}
        model.last_epoch = {faction: game.state.control[faction].epoch}
        model.last_second = -1
        requested = []
        model._request = lambda *args, **kwargs: requested.append((args, kwargs))
        session.advance(scenario.replanning_seconds - 3)
        model.poll()
        assert not requested
        session.advance(1)
        model.poll()
        assert len(requested) == 1
        (key, role, second, context), scope = requested[0]
        assert key == faction and second == scenario.replanning_seconds
        assert context["freight_choices"][wagon]["claim"]["orders"] == ["order:2"]
        turn = Future()
        turn.set_result(SimpleNamespace(result={"status": "accepted", "output": {
            "goal": "发车", "alternative": "等下一张粮单",
            "commands": [{"action": "claim", "object_id": wagon, "parameters": {"order": "order:2"}}],
        }}, iterations=1))
        model._complete(key, Planning(role, faction, second, scope["epoch"], 0, context, turn))
        session.advance(1)
        assert game.state.orders["order:2"].state == "claimed"
        assert game.state.orders["order:2"].unit == wagon


def test_loaded_wagon_wakes_after_its_cooldown_and_can_ship_from_the_waypoint(scenario):
    from concurrent.futures import Future

    from sim2.bridge.rts.models import ModelCommanders, Planning
    from sim2.bridge.rts.rules import RulesCommander

    faction, wagon = "mabang", "mabang:wagon:1"
    with closing(Session(scenario, None)) as session:
        epoch = session.set_controller(faction, "agent")
        session.set_clock(False)
        submit(session, faction, "claim", wagon, order="order:1")
        session.advance(1)
        submit(session, faction, "cancel", wagon)
        game = session.game
        until(game, lambda: game.state.orders["order:1"].state == "cancelled")
        assert game.state.squads[wagon].node == "F" and game.state.squads[wagon].cargo == {"grain": 2}
        opens = game.state.control[faction].order_cooldown
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        waiting_context = model._input(session.view(faction))
        waiting = waiting_context["freight_choices"][wagon]
        assert "claim" not in waiting and waiting["loaded_at_waypoint"]["claim_not_before"] == opens
        assert not waiting["loaded_at_waypoint"]["open_orders"] and waiting["loaded_at_waypoint"]["grain"] == 2
        waiting_plan = Planning("commander", faction, game.state.second, epoch, 0, waiting_context, Future())
        claim = {"action": "claim", "object_id": wagon, "parameters": {"order": "order:2"}}
        early, screened = model._commands(waiting_plan, [claim], settles_at=opens - 1)
        assert not early and [row["reason"] for row in screened] == ["order_cooldown"]
        allowed, screened = model._commands(waiting_plan, [claim], settles_at=opens)
        assert len(allowed) == 1 and not screened

        session.advance(opens - game.state.second - 1)
        model.tasks, model.draining = {}, {}
        model.last = {faction: (opens - scenario.replanning_seconds, game.state.events[-1].id)}
        model.last_epoch, model.last_second = {faction: epoch}, -1
        requested = []
        model._request = lambda *args, **kwargs: requested.append((args, kwargs))
        model.poll()
        assert not requested
        session.advance(1)
        model.poll()
        ((key, role, second, context), _), = [request for request in requested if request[0][0] == faction]
        assert key == faction and second == opens
        draft = context["freight_choices"][wagon]["claim"]["draft"]
        assert draft["parameters"] == {"order": "order:2", "route": ["F-C"], "return_node": "M",
                                       "return_route": ["F-C", "M-F"], "max_fee": 2}
        pending = Planning(role, faction, second, epoch, 0, context, Future())
        commands, screened = model._commands(pending, [
            {"action": "dispatch", "object_id": wagon, "parameters": {"source": "F", "return_node": "M"}},
            draft,
        ])
        assert [row["reason"] for row in screened] == ["requires_wagon_and_return_to_source"]
        assert len(commands) == 1 and commands[0].action == "claim"
        session.submit_plan(faction, second, epoch, {"goal": "河渡原货继续交付"}, commands)
        until(game, lambda: game.state.orders["order:2"].state == "delivered")
        delivered = game.event(game.state.orders["order:2"].receipt)
        assert delivered.data["unit"] == wagon and delivered.data["grain"] == 2


def test_suspension_and_resumption_wake_the_freight_owner_after_the_cooldown(scenario, monkeypatch):
    from sim2.bridge.rts.models import ModelCommanders
    from sim2.bridge.rts.rules import RulesCommander

    owner, rival, wagon, edge = "mabang", "lantern", "mabang:wagon:1", "F-C"
    with closing(Session(scenario, None)) as session:
        epochs = {faction: session.set_controller(faction, "agent") for faction in (owner, rival)}
        session.set_clock(False)
        submit(session, owner, "claim", wagon, order="order:1", route=["M-F", edge], return_node="")
        session.advance(151)
        assert session.view(owner)["units"][wagon]["leg"]["edge"] == edge
        cursor = session.game.state.events[-1].id
        closed = session.set_road_obstruction(edge, True)
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        model.tasks, model.draining = {}, {}
        model.last_epoch, model.last_second = epochs, -1
        model.last = {faction: (120, cursor) for faction in epochs}
        monkeypatch.setattr(session, "role_work", lambda _: {})
        requested = []

        def request(key, _role, second, context, **scope):
            requested.append((key, second, context))
            model.last[key] = second, scope["cursor"]

        model._request = request
        session.advance(28)
        model.poll()
        assert not requested
        session.advance(1)
        model.poll()
        (faction, second, context), = requested
        assert (faction, second) == (owner, 180)
        assert context["road_map"][edge]["obstruction_receipt"] == closed
        assert context["road_map"][edge]["obstructed"]
        assert context["forecasts"][wagon]["reason"] == "travel_suspended"
        assert any(e["kind"] == "road.travel_suspended" for e in context["important_events"])

        session.advance(59)
        session.set_road_obstruction(edge, False)
        model.poll()
        assert len(requested) == 1
        session.advance(1)
        model.poll()
        (_, _, _), (faction, second, context) = requested
        assert (faction, second) == (owner, 240)
        assert not context["road_map"][edge]["obstructed"]
        assert any(e["kind"] == "road.travel_resumed" for e in context["important_events"])
        assert context["forecasts"][wagon]["reachable"]


def test_permit_negotiation_wakes_only_the_recipient_with_its_authorized_trade_view(scenario, monkeypatch):
    from sim2.bridge.rts.models import ModelCommanders
    from sim2.bridge.rts.rules import RulesCommander

    seller, buyer, wagon, edge = "mabang", "lantern", "lantern:wagon:1", "F-C"
    with closing(Session(scenario, None)) as session:
        session.configure_opponents("agent")
        session.set_clock(False)
        submit(session, seller, "guard", seller + ":guard:1", target="F")
        for faction in (seller, buyer):
            submit(session, faction, "haul", faction + ":worker:1", target="F", resource="wood", amount=1)
        submit(session, buyer, "load", wagon, resource="grain", amount=2)
        session.advance(61)
        submit(session, buyer, "move", wagon, target="F")
        session.advance(424)
        submit(session, seller, "set_gate", edge, mode="restricted")
        session.advance(1)
        now = session.clock()["world_second"]
        cursor = session.game.state.events[-1].id
        submit(session, seller, "offer_permit", edge, partner=buyer, fee=1, units=[wagon])
        session.advance(1)

        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        model.tasks, model.draining = {}, {}
        model.last_second = -1
        model.last = {faction: (now, cursor) for faction in scenario.factions}
        model.last_epoch = {faction: record.epoch for faction, record in session.game.state.control.items()}
        monkeypatch.setattr(session, "role_work", lambda _: {})
        requested = []

        def request(key, _role, second, context, **scope):
            requested.append((key, second, context))
            model.last[key] = second, scope["cursor"]

        model._request = request
        session.advance(scenario.replanning_seconds - 2)
        model.poll()
        assert not requested
        session.advance(1)
        model.poll()
        (side, offered_at, view), = requested
        assert (side, offered_at) == (buyer, now + scenario.replanning_seconds)
        permit, = session.view(buyer)["permits"].values()
        key = permit["id"]
        draft = view["road_offers"][key]
        assert draft["own_escrow_ready"] and draft["own_wood_on_site"] == draft["own_escrow_required"] == 1
        assert draft["trip"]["unit"] == wagon and draft["trip"]["outbound"]["covered"]
        assert draft["trip"]["return"]["covered"]
        assert view["permit_terms"] == {"max_duration_seconds": scenario.permit_seconds, "maximum_fee": 4,
                                         "default_fee": scenario.permit_fee, "seller_deposit": scenario.surety}
        assert any(example["action"] == "accept_permit" and example["object_id"] == key
                   for example in view["available_command_examples"])
        rival = model._input(session.view("stone"))
        assert not rival["permits"] and not rival["road_offers"]
        assert all(event["kind"] != "agreement.offered" for event in rival["important_events"])

        submit(session, buyer, "counter_permit", key, version=permit["version"], fee=1,
               direction_from="F")
        session.advance(1)
        model.poll()
        (_, _, _), (side, countered_at, view) = requested
        assert (side, countered_at) == (seller, offered_at + 1)
        assert view["permits"][0]["direction_from"] == "F"
        assert view["road_offers"][key] == {
            "own_wood_on_site": 1, "own_escrow_required": 1, "own_escrow_ready": True,
            "accept": {"action": "accept_permit", "object_id": key, "parameters": {}},
        }
        assert any(event["kind"] == "agreement.countered" for event in view["important_events"])
        version = view["permits"][0]["version"]
        proposal = submit(session, seller, "counter_permit", key, version=version, fee=1,
                          duration=scenario.permit_seconds + 1)
        session.advance(scenario.replanning_seconds)
        model.poll()
        side, retry_at, view = requested[-1]
        assert len(requested) == 3 and (side, retry_at) == (seller, countered_at + scenario.replanning_seconds)
        assert view["permits"][0]["version"] == version
        assert any(event["data"].get("command") == proposal.command_id
                   and event["data"]["reason"] == "invalid_permit_terms" for event in view["important_events"])


def test_failed_agent_turns_only_assign_rule_work_to_idle_units(scenario):
    from concurrent.futures import Future
    from functools import partial
    from types import SimpleNamespace

    from sim2.bridge.rts.models import ModelCommanders, Planning

    with closing(Session(scenario, None)) as session:
        faction = "mabang"
        game = session.game
        game.control(faction, "agent")
        session.set_clock(False)
        wagon, worker = "mabang:wagon:1", "mabang:worker:1"
        claim = submit(session, faction, "claim", wagon, order="order:1")
        session.advance(1)
        competition = Competition(session)
        competition.rules = SimpleNamespace(propose=lambda view, preview: [
            {"action": "cancel", "object_id": wagon, "if_version": game.state.squads[wagon].version,
             "replaces": claim.command_id},
            {"action": "collect", "object_id": worker, "if_version": game.state.squads[worker].version,
             "parameters": {"target": "M"}},
        ])
        model = ModelCommanders.__new__(ModelCommanders)
        model.session = session
        model.failures = {}
        model.fallback = partial(competition.use_rules, idle_only=True)
        plan = Planning("commander", faction, game.state.second, game.state.control[faction].epoch, 0, {}, Future())
        model._failure(faction, plan, "wall_timeout")
        assert not game.state.pending
        model._failure(faction, plan, "wall_timeout")
        assert [request.command.object_id for request in game.state.pending] == [worker]
        session.advance(1)
        assert game.state.orders["order:1"].unit == wagon
        assert game.state.squads[wagon].cargo == {"grain": 2}
        assert game.state.squads[worker].job.kind == "collect"


def test_commander_can_recover_an_empty_wagon_from_the_town_without_using_public_grain(scenario):
    from concurrent.futures import Future
    from types import SimpleNamespace

    from sim2.bridge.rts.models import ModelCommanders, Planning
    from sim2.bridge.rts.rules import RulesCommander

    with closing(Session(scenario, None)) as session:
        faction, wagon = "lantern", "lantern:wagon:1"
        game = session.game
        session.set_clock(False)
        submit(session, faction, "move", wagon, target="C")
        session.advance(301)
        unit = game.state.squads[wagon]
        assert unit.node == "C" and not unit.cargo
        assert game.economy.stock("market", "C", "grain") > 0
        assert game.economy.stock(faction, "C", "grain") == 0
        epoch = game.control(faction, "agent")
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options, model.failures = session, RulesCommander(), {}
        context = model._input(session.view(faction))
        choices = context["freight_choices"][wagon]
        assert "claim" not in choices and choices["home_circuit"]["source"] == "L"
        turn = Future()
        turn.set_result(SimpleNamespace(result={"status": "accepted", "output": {
            "goal": "回营装粮并循环交付", "alternative": "保留库存等待合法路权",
            "commands": [{"action": "dispatch", "object_id": wagon, "parameters": choices["home_circuit"]}],
        }}, iterations=1))
        model._complete(faction, Planning("commander", faction, game.state.second, epoch, 0, context, turn))
        until(game, lambda: game.state.orders["order:1"].state == "delivered")
        order = game.state.orders["order:1"]
        assert order.unit == wagon and order.route == ["L-F", "F-C"]
        assert unit.job.kind == "reship" and unit.job.target == "L"


def test_story_prioritizes_a_public_engineering_receipt_and_binds_its_source(scenario):
    from concurrent.futures import Future
    from types import SimpleNamespace

    from sim2.bridge.rts.models import ModelCommanders, Planning

    with closing(Session(scenario, None)) as session:
        session.configure_opponents("agent")
        game = session.game
        pressure = game.emit("world.transport_pressure", {"project": "passing_bay", "node": "R"}, "stone")
        issue_event = game.emit("project.issue", {"project": "passing_bay", "node": "R", "evidence": [pressure],
                                                 "order_count": 1})
        for number in range(55):
            game.emit("order.delivered", {"order": f"completed:{number}", "node": "C"})
        private_event = game.emit("project.opened", {"project": "beacon", "node": "T"}, "stone")
        work = session.role_work("story")
        assert work["fact"]["id"] == issue_event
        assert "audience" not in work["fact"]
        assert work["fact"]["data"]["evidence"] == [] and work["fact"]["data"]["order_count"] == 1

        text = {"title": "会车台提议", "body": "脊地已有扩容议题。"}
        with pytest.raises(RuleError, match="story_evidence_outside_work_item"):
            session.submit_role("story", 0, work, {**text, "evidence": [private_event]})
        future = Future()
        future.set_result(SimpleNamespace(result={"status": "accepted", "output": text}, iterations=1))
        model = ModelCommanders.__new__(ModelCommanders)
        model.session = session
        model.failures = {}
        model._complete("story", Planning("story", "", 0, 0, 0, work, future))
        report = session.view(observer=True)["reports"][-1]
        assert report["sources"] == [issue_event] and report["title"] == "脊地会车台立题"
        assert session.role_work("story")["fact"]["kind"] == "order.delivered"


def test_delivery_report_names_the_authoritative_unload_and_reward(scenario, tmp_path):
    save = tmp_path / "story-delivery.sqlite"
    faction = "mabang"
    with closing(Session(scenario, save)) as session:
        session.configure_opponents("agent")
        session.set_clock(False)
        submit(session, faction, "claim", faction + ":wagon:1", order="order:1", return_node="")
        session.advance(301)
        work = session.role_work("story")
        fact = work["fact"]
        assert fact["kind"] == "order.delivered"
        wrong = "这支粮车向集镇交了两粮和一木。"
        receipt = session.submit_role("story", 301, work,
                                      {"title": "抵达集镇", "body": wrong, "evidence": [fact["id"]]})
        report, = session.view(observer=True)["reports"]
        assert report["body"] == "粮单 1 · 卸下 2 粮，领取 1 木报酬。"
        assert report["sources"] == [fact["id"]]
        assert session.evidence(faction, receipt)["data"]["body"] == report["body"]
    assert Replay.read(save).verify()["verified"]


def test_switching_back_to_rules_retains_model_stories_and_backfills_only_unreported_receipts(scenario, tmp_path):
    path = tmp_path / "story-controller-handoff.sqlite"
    with closing(Session(scenario, path)) as session:
        session.configure_opponents("agent")
        submit(session, "mabang", "claim", "mabang:wagon:1", order="order:1")
        submit(session, "stone", "claim", "stone:wagon:1", order="order:2")
        session.set_clock(False)
        session.advance(650)
        order_1, order_2 = (session.game.state.orders[f"order:{index}"].receipt for index in (1, 2))
        work = session.role_work("story")
        assert order_1 and order_2 and work["fact"]["id"] == order_2
        session.submit_role("story", session.clock()["world_second"], work,
                            {"title": "石工社卸粮", "body": "粮车已在集镇完成卸货。", "evidence": [order_2]})

    with closing(Session(scenario, path)) as resumed:
        resumed.configure_opponents("rules")
        assert resumed.advance(2) == 652
        reports = resumed.game.state.notes
        assert reports[str(order_2)]["title"] == "石工社交付粮单 2"
        assert reports[str(order_1)]["title"] == "马帮交付粮单 1"
        assert sum(order_2 in report["sources"] for report in reports.values()) == 1
    assert Replay.read(path).verify()["through_second"] == 652


@pytest.mark.parametrize(("last_gap", "route_gap", "winner"), [
    (0, 0, ""),
    (1, 0, "mabang"),
    (0, 1, "mabang"),
])
def test_season_uses_operating_route_then_delivery_time_and_does_not_break_exact_ties(
    scenario, last_gap, route_gap, winner,
):
    from sim2.platform.rts.state import Order

    game = Game(scenario)
    season_end = game.season_end
    game.state.second = season_end
    for faction, edges in (("mabang", ["M-F", "F-C"]), ("lantern", ["L-F", "F-C"])):
        hold_from = season_end - scenario.stable_route_seconds + (route_gap if faction == "lantern" else 0)
        for index, delivered in enumerate((400, 1200 + (last_gap if faction == "lantern" else 0)), 1):
            order_id = f"settled:{faction}:{index}"
            evidence = game.emit("order.delivered", {"order": order_id, "faction": faction, "entrance": "F-C"})
            game.state.orders[order_id] = Order(
                id=order_id, season=1, issued=0, food=2, reward=1, state="delivered", faction=faction,
                delivered=delivered, receipt=evidence, route=edges, open_since=hold_from,
            )
    game.market.review_season()
    result = game.state.books[-1]
    assert result["winner"] == winner
    assert result["standings"]["mabang"]["qualified"]
    assert result["standings"]["lantern"]["qualified"] == (route_gap == 0)


def test_unattended_competition_finances_the_beacon_and_each_faction_can_hold_a_title(scenario):
    from sim2.bridge.rts.balance import trial_scenario

    with closing(Session(scenario, None)) as session:
        runner = Competition(session)
        books = [runner.complete_season() for _ in range(3)]
        assert all(sum(row["delivered"] for row in book["standings"].values()) >= 3 for book in books)
        beacon = session.game.state.projects["beacon"]
        assert beacon.investment == {"lantern": 1, "stone": 1}
        assert beacon.built_at < 600
        report = session.history("mabang", season=2, node="C")
        assert any(event["kind"] == "order.delivered" for event in report["events"])
        assert all(event["season"] == 2 for event in report["events"])
    winners = {book["winner"] for book in books}
    alternate = trial_scenario(scenario, 73 - scenario.seed, "gdd")
    with closing(Session(alternate, None)) as session:
        runner = Competition(session)
        winners.update(runner.complete_season()["winner"] for _ in range(3))
    assert winners == set(scenario.factions)


def test_unattended_rule_campaign_can_win_and_continue_the_same_world(scenario):
    from sim2.bridge.rts.balance import trial_scenario

    # The historical clock puts the two queues outside the evidence window.
    legacy = scenario.model_copy(update={"transfer_seconds_by_resource": {}, "production_seconds_by_resource": {}})
    trial = trial_scenario(legacy, 73 - legacy.seed, "gdd")
    with closing(Session(trial, None)) as session:
        runner = Competition(session)
        books = [runner.complete_season() for _ in range(trial.campaign_seasons)]
        wins = [(index, faction) for index, book in enumerate(books) for faction in book["campaign"]]
        assert wins
        for index, faction in wins:
            eligible = books[:index + 1]
            assert sum(book["winner"] == faction for book in eligible) >= trial.titles_to_win
            entrances = {edge for book in eligible for edge in book["standings"][faction]["entrances"]}
            assert len(entrances) >= trial.distinct_exits_to_win
        continued = runner.complete_season()
        assert continued["season"] == books[-1]["season"] + 1
        assert sum(row["delivered"] for row in continued["standings"].values()) > 0

        # These two loaded orders really queue, but too far apart to authorize widening.
        game = session.game
        for _ in range(3):
            samples = game.state.growth_samples.get("passing_bay", [])
            if len(samples) >= trial.projects["passing_bay"].required_evidence:
                break
            runner.complete_season()
        ridge = game.state.projects["ridge"]
        gate = [game.event(receipt) for receipt in ridge.evidence]
        assert ridge.state == "adopted" and len({fact.data["order"] for fact in gate}) == 2
        assert all(fact.kind == "world.transport_pressure" and fact.data["edge"] == "F-C" for fact in gate)
        waits = [game.event(receipt) for receipt in game.state.growth_samples["passing_bay"]]
        assert len({fact.data["order"] for fact in waits}) >= 2
        assert all(fact.data["edge"] == "R-C" and fact.data["wait"] >= trial.projects["passing_bay"].wait_seconds
                   for fact in waits)
        assert all(later.second - earlier.second > trial.projects["passing_bay"].evidence_window
                   for earlier, later in zip(waits, waits[1:]))
        assert game.state.projects["passing_bay"].state == "candidate"


@pytest.mark.parametrize(("legacy", "seed"), [(True, 72), (False, 73)])
def test_unattended_public_freight_opens_and_uses_both_growth_projects(scenario, legacy, seed):
    from sim2.bridge.rts.balance import trial_scenario

    if legacy:
        scenario = scenario.model_copy(update={"transfer_seconds_by_resource": {}, "production_seconds_by_resource": {}})
    trial = trial_scenario(scenario, seed - scenario.seed, "gdd")
    with closing(Session(trial, None)) as session:
        runner = Competition(session)
        for _ in range(2 * trial.campaign_seasons + 1):
            runner.complete_season()
            if session.game.state.projects["passing_bay"].state == "adopted":
                break
        game = session.game
        ridge, bay = (game.state.projects[name] for name in ("ridge", "passing_bay"))
        assert ridge.state == bay.state == "adopted"
        first_use = game.event(ridge.adopted_receipt)
        issue_event = game.event(bay.issue_receipt)
        approval_window = trial.projects["passing_bay"].evidence_window
        pressure = [game.event(receipt) for receipt in issue_event.data["evidence"]]
        assert len({event.data["order"] for event in pressure}) == 2
        assert all(event.kind == "world.transport_pressure" and event.data["edge"] == "R-C"
                   and event.data["reason"] == "busy" and event.data["wait"] >= 120
                   and first_use.second < event.second for event in pressure)
        spacing = pressure[-1].second - pressure[0].second
        assert 0 < spacing <= approval_window
        if legacy:
            assert spacing > trial.projects["ridge"].evidence_window

        opening = game.event(bay.built_receipt)
        adoption = game.event(bay.adopted_receipt)
        delivery = game.event(adoption.data["delivery"])
        assert opening.kind == "project.opened" and opening.data["work"] == trial.projects["passing_bay"].work_seconds
        assert sum(opening.data["investors"].values()) == trial.projects["passing_bay"].wood
        assert first_use.id < issue_event.id < opening.id < delivery.id < adoption.id
        ridge_opening = game.event(ridge.built_receipt)
        if legacy:
            assert first_use.season > ridge_opening.season or adoption.season > opening.season
        assert delivery.kind == "order.delivered" and delivery.data["order"] == adoption.data["order"]
        passage = game.event(adoption.data["passages"][0])
        assert passage.kind == "road.passed" and passage.data["edge"] == "R-C"
        assert passage.data["order"] == delivery.data["order"]
        assert any(at >= opening.second for at in passage.data["crossing_from"].values())


def test_only_an_unattended_realtime_match_starts_its_next_season_automatically(scenario):
    with closing(Session(scenario, None)) as session:
        simulation = Competition(session)
        session.set_clock(False)
        session.advance(scenario.season_seconds)
        session.take_control("mabang", "rules")
        simulation.continue_unattended(session.clock(), 1.0)
        simulation.continue_unattended(session.clock(), 6.0)
        assert session.clock()["season"] == 1 and session.clock()["paused"]
        session.take_control("", "rules")
        simulation.continue_unattended(session.clock(), 7.0)
        simulation.continue_unattended(session.clock(), 10.0)
        assert session.clock()["season"] == 1
        simulation.continue_unattended(session.clock(), 11.0)
        assert session.clock()["season"] == 2 and not session.clock()["paused"]


def test_delivery_preview_reports_real_local_load_and_exact_named_entrance(scenario):
    from sim2.platform.rts.views import preview

    g = Game(scenario)
    planned = preview(g, "mabang", "mabang:wagon:1", "C", delivery=True, entrance="F-C")
    assert planned["reachable"] and planned["route"] == ["M-F", "F-C"]
    assert planned["arrives"] == 241 and planned["finish"] == 301
    assert planned["return_route"] == ["F-C", "M-F"]
    assert planned["round_trip_seconds"] == 541 and planned["reward_node"] == "M"
    wagon = "stone:wagon:1"
    g.set_clock(False)
    issue(g, "stone", "load", wagon, resource="wood", amount=2)
    issue(g, "lantern", "move", "lantern:wagon:1", target="F")
    g.advance(61)
    denied = preview(g, "stone", wagon, "C", delivery=True, entrance="F-C")
    assert denied["reason"] == "requires_empty_or_grain_cargo"
    assert not denied["reachable"]
    g.advance(120)
    no_grain = preview(g, "lantern", "lantern:wagon:1", "C", delivery=True)
    assert not no_grain["reachable"] and no_grain["reason"] == "insufficient_local_grain"


def test_named_freight_preview_follows_invitation_and_live_claim_without_reserving_stock(scenario):
    from sim2.platform.rts.views import preview

    g = Game(scenario)
    invitation, public_order = g.state.orders["order:1"], g.state.orders["order:2"]
    invitation.exclusive_for = "stone"
    invitation.exclusive_until = 30
    wagon = "mabang:wagon:1"

    def quote(order):
        return preview(g, "mabang", wagon, "C", delivery=True, order_id=order.id)

    before = g.state.model_copy(deep=True)
    assert snapshot(g, "mabang")["orders"][invitation.id]["claim_blocker"] == "invitation_only"
    assert snapshot(g, "stone")["orders"][invitation.id]["claim_blocker"] == ""
    assert "claim_blocker" not in snapshot(g, observer=True)["orders"][invitation.id]
    with pytest.raises(RuleError, match="invitation_only"):
        quote(invitation)
    estimate = quote(public_order)
    assert estimate["order"] == public_order.id and estimate["finish"] < estimate["deadline"]
    assert g.state == before

    g.set_clock(False)
    issue(g, "mabang", "train", "mabang:worker:1", kind="wagon")
    g.advance(29)
    with pytest.raises(RuleError, match="invitation_only"):
        quote(invitation)
    g.advance(1)
    assert snapshot(g, "mabang")["orders"][invitation.id]["claim_blocker"] == ""
    assert quote(invitation)["reachable"]

    second_wagon = "mabang:wagon:2"
    until(g, lambda: second_wagon in g.state.squads)
    _, claim = issue(g, "mabang", "claim", wagon, order=invitation.id)
    g.advance(1)
    accepted(g, "mabang", claim)
    with pytest.raises(RuleError, match="order_not_open"):
        preview(g, "mabang", second_wagon, "C", delivery=True, order_id=invitation.id)
    assert snapshot(g, "mabang")["orders"][public_order.id]["claim_blocker"] == "faction_already_has_order"
    with pytest.raises(RuleError, match="faction_already_has_order"):
        preview(g, "mabang", second_wagon, "C", delivery=True, order_id=public_order.id)


def test_standing_dispatch_reuses_a_pinned_return_route_without_losing_cargo(scenario):
    g = Game(scenario)
    wagon = "mabang:wagon:1"
    inbound = ["M-F", "F-C"]
    returning = ["F-C", "W-F", "M-W"]
    _, dispatch = issue(g, "mabang", "dispatch", wagon, source="M", return_node="M", route=inbound,
                        return_route=returning, min_grain=1)
    g.set_clock(False)
    g.advance(1)
    accepted(g, "mabang", dispatch)
    unit = g.state.squads[wagon]
    assert unit.dispatch["return_route"] == returning
    until(g, lambda: unit.job and unit.job.kind == "reship")
    assert unit.leg.origin == "C" and unit.leg.edge == "F-C" and unit.cargo == {"wood": 1}
    assert unit.job.route == returning
    until(g, lambda: any(e.kind == "cargo.turnaround" and e.data["unit"] == wagon for e in g.state.events))
    assert g.economy.stock("mabang", "M", "wood") == 5
    assert unit.cargo == {"grain": 2} and unit.dispatch["return_route"] == returning
    until(g, lambda: sum(e.kind == "order.delivered" for e in g.state.events) == 2)
    assert unit.job.route == returning and unit.cargo == {"wood": 1}


def test_forward_dispatch_keeps_home_cargo_then_swaps_at_a_full_depot(scenario, tmp_path):
    from sim2.bridge.rts.models import ModelCommanders
    from sim2.bridge.rts.rules import RulesCommander

    mabang = scenario.factions["mabang"]
    mabang = mabang.model_copy(update={"stock": {**mabang.stock, "F": {"grain": 4, "wood": 1}}})
    scenario = scenario.model_copy(update={
        "factions": {**scenario.factions, "mabang": mabang}, "ration_seconds": 1200,
    })
    path = tmp_path / "depot.sqlite"
    wagon = "mabang:wagon:1"
    worker = "mabang:worker:1"
    with closing(Session(scenario, path)) as session:
        session.set_clock(False)
        submit(session, "mabang", "guard", "mabang:guard:1", target="F")
        submit(session, "mabang", "move", worker, target="F")
        session.advance(270)
        submit(session, "mabang", "depot", worker, target="F")
        session.advance(121)
        g = session.game
        assert g.state.outposts == {"F": "mabang"}
        assert g.economy.storage_room("mabang", "F") == 0
        quote = session.forecast("mabang", wagon, "C", dispatch=True, return_node="F",
                                 entrance="F-C", return_exit="F-C", min_grain=2)
        assert quote["configurable"] and quote["reason"] == ""
        assert quote["setup_route"] == ["M-F"] and quote["load_grain"] == 0
        assert quote["route"] == quote["return_route"] == ["F-C"]
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        offer = model._input(session.view("mabang"))["freight_choices"][wagon]["forward_circuit"]
        rival = model._input(session.view("stone"))["freight_choices"]
        assert all("forward_circuit" not in choices for choices in rival.values())
        plan = offer["draft"]
        assert offer["source_grain"] == 4 and offer["kept_grain"] == 2
        assert offer["setup_route"] == ["M-F"] and offer["return_arrives"] == quote["return_arrives"]
        assert plan["parameters"]["source"] == plan["parameters"]["return_node"] == "F"
        receipt = submit(session, "mabang", plan["action"], plan["object_id"], **plan["parameters"])
        session.advance(482)
        assert g.state.receipts[g.key("mabang", receipt.command_id)].status == "accepted"
        assert g.state.orders["order:1"].state == "delivered"
        assert g.state.orders["order:1"].route == ["M-F", "F-C"]
        assert g.state.orders["order:2"].state == "claimed"
        unit = g.state.squads[wagon]
        assert unit.cargo == {"grain": 2} and g.state.stocks["F"]["mabang"] == {"grain": 2, "wood": 1}
        transfers = [event for event in g.state.events if event.kind == "cargo.turnaround"]
        assert len(transfers) == 1
        assert transfers[0].data == {"unit": wagon, "node": "F", "stored": {"wood": 1}, "loaded_grain": 2}
        session.advance(180)
        assert g.state.orders["order:2"].state == "delivered" and unit.cargo == {"wood": 1}
        assert not g.state.orders["order:2"].route
    assert Replay.read(path).verify()["through_second"] == 1053


def test_two_wagon_relay_keeps_its_batches_through_reload_and_earns_the_title(scenario, tmp_path):
    path = tmp_path / "relay.sqlite"
    faction = "mabang"
    carrier, seller = "mabang:wagon:1", "mabang:wagon:2"
    with closing(Session(scenario, path)) as session:
        session.take_control(faction, "rules")
        session.set_clock(False)
        original, = session.game.materials.lots(("cargo", carrier), "grain")
        submit(session, faction, "train", "mabang:worker:1", kind="wagon")
        submit(session, faction, "haul", carrier, source="M", target="F", resource="grain", amount=2,
               already_loaded=True)
        session.advance(182)
        stored, = session.game.materials.lots(("stock", "F", faction), "grain")
        assert stored.number == original.number and stored.amount == 2
        submit(session, faction, "dispatch", seller, preload=True, source="F", return_node="F")
        submit(session, faction, "haul", carrier, source="M", target="F", resource="grain", amount=2)
        session.advance(122)
        assert session.game.materials.lots(("reservation", seller), "grain") == (stored,)
        assert not session.game.materials.lots(("stock", "F", faction), "grain")
    assert Replay.read(path).verify()["through_second"] == 304
    with closing(Session(scenario, path)) as session:
        assert session.game.materials.lots(("reservation", seller), "grain") == (stored,)
        session.advance(scenario.season_seconds - 304)
        game = session.game
        assert game.state.books[0]["winner"] == faction
        assert game.state.books[0]["standings"][faction]["delivered"] == 2
        order = game.state.orders["order:1"]
        assert order.route == ["M-F", "F-C"] and order.unit == seller
        manifest = session.evidence(faction, order.manifest)["data"]
        batch, = manifest["batches"]
        assert (batch["number"], batch["amount"]) == (original.number, 2)
        assert [(game.event(id_).data["unit"], game.event(id_).data["edge"]) for id_ in batch["passages"]] == [
            (carrier, "M-F"), (seller, "F-C"),
        ]
        assert [game.event(id_).kind for id_ in batch["receipts"]] == [
            "road.passed", "cargo.unload", "cargo.turnaround", "road.passed",
        ]
        assert "manifest" not in session.view("stone")["orders"][order.id]
        with pytest.raises(RuleError, match="unknown_receipt"):
            session.evidence("stone", order.manifest)
        game.materials.validate()
    assert Replay.read(path).verify()["through_second"] == scenario.season_seconds


def test_direct_handoff_preserves_both_portions_of_a_split_batch(scenario):
    g = Game(scenario)
    faction = "mabang"
    carrier, seller = "mabang:wagon:1", "mabang:wagon:2"
    start, = g.materials.lots(("cargo", carrier), "grain")
    g.set_clock(False)
    issue(g, faction, "move", carrier, target="F")
    issue(g, faction, "train", "mabang:worker:1", kind="wagon")
    g.advance(scenario.units["wagon"].training_seconds + 1)
    issue(g, faction, "move", seller, target="F")
    g.advance(121)
    for _ in range(2):
        issue(g, faction, "transfer", carrier, recipient=seller, resource="grain", amount=1)
        g.advance(61)
    assert not g.state.squads[carrier].cargo
    received = g.materials.lots(("cargo", seller), "grain")
    assert [(lot.number, lot.amount) for lot in received] == [(start.number, 1), (start.number, 1)]
    assert received[0].receipts[-1] != received[1].receipts[-1]
    issue(g, faction, "claim", seller, order="order:1", return_node="")
    g.advance(181)
    order = g.state.orders["order:1"]
    assert order.route == ["M-F", "F-C"]
    batches = g.event(order.manifest).data["batches"]
    assert [batch["receipts"][-2] for batch in batches] == [lot.receipts[-1] for lot in received]
    g.materials.validate()


def test_local_grain_does_not_inherit_the_other_portion_or_the_empty_wagons_path(scenario):
    mabang = scenario.factions["mabang"]
    mabang = mabang.model_copy(update={"stock": {**mabang.stock, "F": {"grain": 1}}})
    scenario = scenario.model_copy(update={"factions": {**scenario.factions, "mabang": mabang}})
    g = Game(scenario)
    g.set_clock(False)
    carrier, seller = "mabang:wagon:1", "mabang:wagon:2"
    issue(g, "mabang", "haul", carrier, target="F", resource="grain", amount=1, already_loaded=True)
    issue(g, "mabang", "train", "mabang:worker:1", kind="wagon")
    g.advance(182)
    issue(g, "mabang", "move", seller, target="F")
    g.advance(121)
    issue(g, "mabang", "claim", seller, order="order:1", return_node="")
    g.advance(241)
    order = g.state.orders["order:1"]
    assert order.state == "delivered" and not order.route
    manifest = g.event(order.manifest).data
    assert manifest["paths"] == []
    assert [(batch["amount"], batch["path"]) for batch in manifest["batches"]] == [
        (1, []), (1, ["M-F", "F-C"]),
    ]
    g.materials.validate()


def test_two_proven_routes_from_one_delivery_keep_independent_operating_windows(scenario):
    g = Game(scenario)
    faction = "mabang"
    carrier, seller = "mabang:wagon:1", "mabang:wagon:2"
    g.set_clock(False)
    issue(g, faction, "haul", carrier, target="F", resource="grain", amount=1, already_loaded=True)
    issue(g, faction, "train", "mabang:worker:1", kind="wagon")
    g.advance(182)
    issue(g, faction, "load", seller, resource="grain", amount=1)
    g.advance(61)
    issue(g, faction, "move", seller, target="F", route=["M-W", "W-F"])
    g.advance(301)
    issue(g, faction, "claim", seller, order="order:1", return_node="")
    g.advance(241)
    order = g.state.orders["order:1"]
    paths = {tuple(route.edges): route for route in order.operating_routes}
    assert set(paths) == {("M-F", "F-C"), ("M-W", "W-F", "F-C")}
    assert all(route.open_since == order.delivered for route in paths.values())
    g.state.blocked_edges.add("M-F")
    g.advance(1)
    assert paths["M-F", "F-C"].open_since is None
    assert paths["M-W", "W-F", "F-C"].open_since == order.delivered


def test_exchanging_a_lot_preserves_its_number_and_private_receipts(scenario):
    stone = scenario.factions["stone"]
    stone = stone.model_copy(update={"stock": {**stone.stock, "F": {"grain": 1, "wood": 1}}})
    scenario = scenario.model_copy(update={"factions": {**scenario.factions, "stone": stone}})
    with closing(Session(scenario, None)) as session:
        session.set_clock(False)
        game = session.game
        carrier, seller = "mabang:wagon:1", "stone:wagon:1"
        submit(session, "mabang", "haul", carrier, target="F", resource="grain", amount=1, already_loaded=True)
        submit(session, "stone", "move", seller, target="F")
        session.advance(241)
        traded, = game.materials.lots(("stock", "F", "mabang"), "grain")
        submit(session, "mabang", "offer_exchange", "F", partner="stone", give={"grain": 1}, take={"wood": 1})
        session.advance(1)
        deal = game.state.exchanges["exchange:1"]
        submit(session, "stone", "accept_exchange", deal.id, version=deal.version)
        session.advance(1)
        assert game.materials.lots(("exchange", deal.id, "mabang"), "grain") == (traded,)
        game.materials.validate()
        session.advance(60)
        assert deal.state == "settled"
        submit(session, "stone", "claim", seller, order="order:1", return_node="")
        session.advance(241)
        order = game.state.orders["order:1"]
        manifest = session.evidence("stone", order.manifest)["data"]
        batch = next(batch for batch in manifest["batches"] if batch["number"] == traded.number)
        assert batch["amount"] == 1 and batch["path"] == [] and deal.receipt in batch["receipts"]
        assert set(traded.receipts).isdisjoint(batch["receipts"])
        game.materials.validate()


def test_standing_dispatch_preloads_before_market_opens_when_reserve_allows(scenario):
    from sim2.platform.rts.views import preview

    mabang = scenario.factions["mabang"].model_copy(update={"loaded_grain": 0})
    scenario = scenario.model_copy(update={
        "factions": {**scenario.factions, "mabang": mabang},
        "market": scenario.market.model_copy(update={"initial_food": 5, "demand_seconds": 360}),
    })
    g = Game(scenario)
    wagon = "mabang:wagon:1"
    unit = g.state.squads[wagon]
    g.set_clock(False)
    _, dispatch = issue(g, "mabang", "dispatch", wagon, source="M", return_node="M", min_grain=5, preload=True)
    issue(g, "stone", "move", "stone:worker:1", target="W")
    g.advance(90)
    accepted(g, "mabang", dispatch)
    assert not g.state.orders and not unit.cargo and unit.blocked_reason == "insufficient_local_grain"
    loading = snapshot(g, "mabang")["units"][wagon]["dispatch_loading"]
    assert loading == {"source": "M", "source_available": True, "source_grain": 6, "load_grain": 2,
                       "reserve_grain": 5, "warehouse_required": 7, "shortfall": 1}
    quote = preview(g, "mabang", wagon, "C", return_node="M", dispatch=True, min_grain=5)
    assert quote["reason"] == "insufficient_local_grain"
    fields = loading.keys() - {"source", "source_available"}
    assert {key: quote[key] for key in fields} == {key: loading[key] for key in fields}
    assert wagon not in snapshot(g, "stone")["units"]
    issue(g, "mabang", "collect", "mabang:worker:1", target="M")
    until(g, lambda: g.state.squads["stone:worker:1"].node == "W")
    visible = snapshot(g, "stone")["units"][wagon]
    assert "dispatch_loading" not in visible and "dispatch" not in visible
    until(g, lambda: unit.cargo == {"grain": 2})
    assert not g.state.orders and unit.job is None and unit.blocked_reason == "dispatch_waiting_order"
    assert g.economy.stock("mabang", "M", "grain") == 6
    ready = snapshot(g, "mabang")["units"][wagon]["dispatch_loading"]
    assert ready["load_grain"] == ready["warehouse_required"] == ready["shortfall"] == 0
    until(g, lambda: g.state.orders.get("order:1") and g.state.orders["order:1"].state == "claimed")
    assert g.state.second == 360 and unit.leg is not None and unit.job.details["phase"] == "outbound"
    assert not unit.blocked_reason


def test_forward_turnaround_preserves_cargo_and_retries_after_the_depot_is_resecured(scenario):
    mabang = scenario.factions["mabang"]
    mabang = mabang.model_copy(update={"stock": {**mabang.stock, "F": {"grain": 4}}})
    scenario = scenario.model_copy(update={
        "factions": {**scenario.factions, "mabang": mabang}, "ration_seconds": 1200,
    })
    g = staffed_river_gate(scenario)
    worker, guard, wagon = ("mabang:" + kind + ":1" for kind in ("worker", "guard", "wagon"))
    issue(g, "mabang", "depot", worker, target="F")
    g.advance(121)
    unit = g.state.squads[wagon]
    issue(g, "mabang", "dispatch", wagon, preload=True, source="F", return_node="F")
    until(g, lambda: unit.job and unit.job.kind == "reship" and unit.job.reservation == {"grain": 2})
    issue(g, "mabang", "move", guard, target="M")
    until(g, lambda: unit.blocked_reason == "return_storage_unavailable")
    assert unit.cargo == {"wood": 1} and unit.job.kind == "reship" and unit.job.finish is None
    assert not unit.job.reservation and g.economy.stock("mabang", "F", "grain") == 4
    until(g, lambda: g.state.squads[guard].node == "M")
    issue(g, "mabang", "guard", guard, target="F")
    until(g, lambda: unit.cargo == {"grain": 2})
    assert unit.order_id == "order:2" and unit.leg.edge == "F-C"
    assert g.state.stocks["F"]["mabang"] == {"grain": 2, "wood": 1}


def test_standing_dispatch_waits_at_the_source_when_its_permit_only_allows_outbound(scenario):
    lantern = scenario.factions["lantern"].model_copy(update={"loaded_grain": 2})
    scenario = scenario.model_copy(update={
        "factions": {**scenario.factions, "lantern": lantern}, "ration_seconds": 1200,
    })
    g = staffed_river_gate(scenario)
    wagon = "lantern:wagon:1"
    issue(g, "mabang", "set_gate", "F-C", mode="restricted")
    issue(g, "lantern", "offer_permit", "F-C", partner="mabang", direction_from="F")
    g.advance(1)
    permit = g.state.permits["permit:1"]
    issue(g, "mabang", "accept_permit", permit.id, version=permit.version)
    _, dispatch = issue(g, "lantern", "dispatch", wagon, preload=True, source="F", return_node="F",
                        route=["F-C"], return_route=["F-C"])
    g.advance(2)
    accepted(g, "lantern", dispatch)
    unit = g.state.squads[wagon]
    assert unit.cargo == {"grain": 2} and unit.leg is None and unit.blocked_reason == "no_legal_return"
    assert all(order.state == "open" for order in g.state.orders.values())
    wait = [event for event in g.state.events if event.kind == "dispatch.waiting"]
    assert len(wait) == 1 and wait[0].audience == ("lantern",)


def test_return_preview_quotes_one_way_permit_and_job_preserves_reward_at_gate(scenario):
    from concurrent.futures import Future
    from types import SimpleNamespace

    from sim2.bridge.rts.models import ModelCommanders, Planning
    from sim2.bridge.rts.rules import RulesCommander
    from sim2.platform.rts.views import preview

    lantern = scenario.factions["lantern"].model_copy(update={"loaded_grain": 2})
    stone = scenario.factions["stone"]
    stone = stone.model_copy(update={"stock": {**stone.stock, "T": {"wood": 2}}})
    scenario = scenario.model_copy(update={
        "factions": {**scenario.factions, "lantern": lantern, "stone": stone}, "ration_seconds": 360,
    })
    g = staffed_river_gate(scenario)
    wagon = "lantern:wagon:1"
    issue(g, "mabang", "set_gate", "F-C", mode="restricted")
    issue(g, "lantern", "offer_permit", "F-C", partner="mabang", direction_from="F")
    issue(g, "stone", "build", "stone:worker:1", project="beacon")
    g.advance(1)
    permit = g.state.permits["permit:1"]
    issue(g, "mabang", "accept_permit", permit.id, version=permit.version)
    g.advance(1)
    quote = preview(g, "lantern", wagon, "C", delivery=True, entrance="F-C", return_exit="F-C")
    assert quote["route"] == ["F-C"] and quote["return_arrives"] is None
    assert quote["permit_fees"] == {permit.id: 1} and quote["fee_wood"] == 1
    _, invalid = issue(g, "lantern", "claim", wagon, order="order:1", return_route=["M-F"])
    g.advance(1)
    assert g.state.receipts[g.key("lantern", invalid.command_id)].reason == "invalid_return_route"
    assert g.state.orders["order:1"].state == "open"
    _, claim = issue(g, "lantern", "claim", wagon, order="order:1", route=["F-C"], return_route=["F-C", "L-F"],
                     max_fee=1)
    g.advance(1)
    accepted(g, "lantern", claim)
    unit = g.state.squads[wagon]
    until(g, lambda: g.state.orders["order:1"].state == "delivered")
    assert unit.node == "C" and unit.leg is None and unit.blocked_reason == "permit_required"
    assert unit.job.route == ["F-C", "L-F"] and unit.cargo == {"wood": 1}
    assert sum(e.kind == "agreement.paid" for e in g.state.events) == 1

    until(g, lambda: g.state.projects["beacon"].state == "open")
    assert unit.leg is None and unit.blocked_reason == "permit_required"
    alternate = preview(g, "lantern", wagon, "L")
    assert alternate["reachable"] and alternate["command_action"] == "reroute"
    assert alternate["route"] == ["T-C", "L-T"] and alternate["fee_wood"] == 0
    assert alternate["version"] == unit.version and alternate["replaces"] == claim.command_id

    with closing(Session(scenario, None)) as session:
        session.game = g
        epoch = g.control("lantern", "agent")
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options, model.failures = session, RulesCommander(), {}
        context = model._input(session.view("lantern"))
        reroute = context["freight_choices"][wagon]["reroute"]
        assert reroute["route"] == alternate["route"] and reroute["target"] == "L"
        assert reroute["draft"] == {"action": "reroute", "object_id": wagon,
                                    "parameters": {"route": alternate["route"]}}
        future = Future()
        plan = Planning("commander", "lantern", g.state.second, epoch, 0, context, future)
        wrong, screened = model._commands(plan, [
            {"action": "reroute", "object_id": wagon, "parameters": {"route": ["W-T", "L-T"]}},
        ])
        assert not model._check_freight_reroutes(plan, wrong, screened)
        assert screened[-1]["reason"] == "reroute_no_longer_feasible"
        g.navigation._wait(unit, "F-C", "gate_contested")
        if_version = unit.version
        assert if_version != alternate["version"]
        future.set_result(SimpleNamespace(result={"status": "accepted", "output": {
            "goal": "绕过河渡把报酬送回营地", "alternative": "保留报酬等待路权",
            "commands": [
                {"action": "unload", "object_id": wagon, "parameters": {"resource": "wood", "amount": 1}},
                reroute["draft"],
            ],
        }}, iterations=1))
        model._complete("lantern", plan)
        assert g.state.plans["lantern"]["screened"] == [
            {"object": wagon, "action": "unload", "reason": "active_freight_requires_replaces"},
        ]
        reroute_command = g.state.pending[-1].command
        assert reroute_command.action == "reroute" and reroute_command.if_version == if_version
        assert reroute_command.replaces == claim.command_id
        g.advance(1)
        screened = []
        assert not model._check_freight_reroutes(plan, [reroute_command], screened)
        assert screened[-1]["reason"] == "freight_commitment_changed"
    accepted(g, "lantern", reroute_command)
    assert unit.job.kind == "reship" and unit.leg.edge == "T-C" and unit.cargo == {"wood": 1}
    until(g, lambda: unit.node == "L" and unit.job is not None and unit.job.finish is not None)
    assert preview(g, "lantern", wagon, "L")["command_action"] == "wait"
    until(g, lambda: unit.job is None)
    assert g.economy.stock("lantern", "L", "wood") == 3 and unit.cargo == {"grain": 2}
    assert g.state.orders["order:1"].state == "delivered"


def test_concurrent_saves_to_one_snapshot_publish_one_complete_game(scenario, tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from sim2.infra.storage.snapshots import SnapshotRepository

    destination = tmp_path / "shared.sqlite3"
    writers = Barrier(2)
    original = SnapshotRepository.snapshot

    def simultaneous_snapshot(repo, path, **options):
        writers.wait(timeout=10)
        return original(repo, path, **options)

    monkeypatch.setattr(SnapshotRepository, "snapshot", simultaneous_snapshot)

    def save(session):
        try:
            session.save_copy(destination)
        except RuleError as error:
            assert str(error) == "snapshot_destination_exists"
            return None
        return session.instance_id

    with (closing(Session(scenario, tmp_path / "one.sqlite3")) as one,
          closing(Session(scenario, tmp_path / "two.sqlite3")) as two,
          ThreadPoolExecutor(max_workers=2) as pool):
        winners = [winner for winner in pool.map(save, (one, two)) if winner is not None]
        assert len(winners) == 1 and one.instance_id != two.instance_id
    with closing(Session(scenario, destination)) as restored:
        assert restored.instance_id == winners[0]
    assert not list(tmp_path.glob(".snapshot-*"))


def test_world_reviews_retain_the_whole_pressure_pair_through_deferral_and_resume(scenario, tmp_path):
    path = tmp_path / "reviews.sqlite3"
    with closing(Session(scenario, path)) as session:
        session.configure_opponents("agent")
        session.set_clock(False)
        submit(session, "mabang", "guard", "mabang:guard:1", target="F")
        session.advance(180)
        submit(session, "stone", "claim", "stone:wagon:1", order="order:1", route=["S-W", "W-F", "F-C"])
        submit(session, "lantern", "claim", "lantern:wagon:1", order="order:2", route=["L-F", "F-C"])
        session.advance(61)
        submit(session, "mabang", "set_gate", "F-C", mode="closed")
        session.advance(361)
        work = session.role_work("director")
        ids = [fact["id"] for fact in work["facts"]]
        assert len(set(ids)) == 2 and set(work["opens"]) == {"W-R", "R-C"}
        session.audit_plan("director", 602, "wall_timeout", project="ridge")
        assert session.game.state.events[-1].data["project"] == "ridge"
        deferred = session.submit_role("director", 602, work, {"decision": "defer", "project": "ridge",
                                      "evidence": ids, "reason": work["defer_reasons"][0]})
        assert session.game.event(deferred).data["revisit"] == 662
        assert not session.role_work("director")
        session.advance(1000)
    with closing(Session(scenario, path)) as session:
        work = session.role_work("director")
        assert [fact["id"] for fact in work["facts"]] == ids
        assert not work["defer_reasons"] and not session.game.projects.candidates("ridge")
        issue = session.submit_role("director", 1602, work, {"project": "ridge", "evidence": ids})
        work = session.role_work("god")
        assert work["issue"] == issue and [fact["id"] for fact in work["facts"]] == ids
        result = {"decision": "defer", "reason": work["defer_reasons"][0], "project": "ridge", "issue": issue}
        session.submit_role("god", 1602, work, result)
        session.advance(60)
        work = session.role_work("god")
        with pytest.raises(RuleError, match="review_condition_changed"):
            session.submit_role("god", 1662, work, result)
        approved = session.submit_role("god", 1662, work, {"project": "ridge", "issue": issue})
        assert session.game.event(approved).data["issue"] == issue
        assert not session.game.navigation.physical("W-R")
    assert Replay.read(path).verify()["verified"]


def test_public_project_chronicle_preserves_linked_facts_and_filters_private_sources(scenario):
    with closing(Session(scenario, None)) as session:
        session.configure_opponents("agent")
        game = session.game
        investment = game.emit("project.invested", {"project": "beacon", "node": "T", "wood": 1, "faction": "stone"})
        secret = game.emit("project.invested", {"project": "beacon", "node": "T", "wood": 1, "faction": "stone"}, "stone")
        opened = game.emit("project.opened", {"project": "beacon", "node": "T", "edges": []})
        work = session.role_work("story")
        assert work["fact"]["id"] == opened and [fact["id"] for fact in work["related"]] == [investment]
        draft = {"title": "无人能通过", "body": "当前无关联边。"}
        with pytest.raises(RuleError, match="story_evidence_outside_work_item"):
            session.submit_role("story", 0, work, {**draft, "evidence": [secret, opened]})
        session.submit_role("story", 0, work, {**draft, "evidence": [investment, opened]})
        with pytest.raises(RuleError, match="story_already_recorded"):
            session.submit_role("story", 0, work, {**draft, "evidence": [opened]})
        for faction in scenario.factions:
            report, = session.view(faction)["reports"]
            assert "通车" in report["body"] and "当前无关联边" not in report["body"]
            assert report["sources"] == [investment, opened] and f"#{investment}" in report["body"]
        game.state.intermission = True
        game.emit("campaign.completed", {"faction": "stone", "titles": 2, "entrances": ["F-C", "T-C"]})
        game.emit("season.closed", {"season": 1, "winner": "", "standings": {}})
        game.record_settlement_reports()
        game.record_settlement_reports()
        for kind in ("campaign.completed", "season.closed"):
            assert sum(note["event"] == kind for note in game.state.notes.values()) == 1
        settlement = [note for note in game.state.notes.values() if note["event"] == "season.closed"][0]
        assert "无人获授" in settlement["body"]


@pytest.mark.parametrize("mode", ["assurance", "freight"])
def test_commander_plans_the_actual_score_and_rules_fallback_has_its_own_source(scenario, mode):
    from sim2.bridge.rts.models import ModelCommanders

    configured = scenario.model_copy(update={"assurance_enabled": mode == "assurance", "min_deliveries": 3})
    with closing(Session(configured, None)) as session:
        session.configure_opponents("agent")
        runner = Competition(session)
        with closing(ModelCommanders(session, runner.use_rules, "remote")) as model:
            goal = model._input(session.view("lantern"))["season_goal"]
        assert goal["minimum_points"] == 3 and goal["guaranteed_rival_delivery_points"] == int(mode == "assurance")
        runner.use_rules("lantern", session.view("lantern"), idle_only=True)
        session.set_clock(False)
        session.advance(1)
        accepted = [event for event in session.game.state.events if event.kind == "command.accepted"]
        assert accepted and all(e.data["source"] == "rules_fallback" for e in accepted)
        assert session.view("lantern")["control"]["lantern"]["kind"] == "agent"


def test_failed_review_yields_to_another_qualified_project(scenario):
    second = scenario.projects["ridge"].model_copy(update={"site": "R", "name": "候选货栈"})
    expanded = scenario.model_copy(update={"projects": {**scenario.projects, "warehouse": second}})
    with closing(Session(expanded, None)) as session:
        session.configure_opponents("agent")
        game = session.game
        for key in ("ridge", "warehouse"):
            facts = [game.emit("world.transport_pressure", {"project": key, "edge": "F-C",
                               "order": order, "node": "F", "wait": 120}) for order in ("order:1", "order:2")]
            game.state.growth_samples[key] = facts
            game.projects.retain_candidate(key)
        work = session.role_work("director")
        rejected = work["project"]
        session.audit_plan("director", 0, "wall_timeout", project=rejected)
        work = session.role_work("director")
        assert work["project"] != rejected
        session.submit_role("director", 0, work, {"project": work["project"], "evidence": [x["id"] for x in work["facts"]]})
        assert session.role_work("director")["project"] == rejected


def test_suspended_legacy_campaign_gets_final_factual_reports_once(scenario, tmp_path):
    from sim2.infra.storage.store import WorldStore
    from sim2.platform.rts.persistence import _start, new_identity

    save = tmp_path / "legacy-reports.sqlite"
    game = Game(scenario)
    game.state.rules_protocol = 1
    game.state.growth_mode = "agent"
    opened = game.emit("project.opened", {"project": "beacon", "node": "T", "edges": []})
    false_note = game.record_report("道路未通", "当前无关联边。", [opened])
    game.emit("campaign.completed", {"faction": "stone", "titles": 2, "entrances": ["F-C", "T-C"]})
    game.emit("season.closed", {"season": 1, "winner": "", "standings": {}})
    game.state.intermission = True
    with closing(WorldStore(save)) as store, store.transaction():
        _start(store, new_identity(scenario), scenario, game.state)
    assert Replay.read(save).saved.rules_protocol == 1
    for _ in range(2):
        with closing(Session(scenario, save)) as session:
            assert session.game.state.rules_protocol == 2 and session.clock()["paused"]
            for faction in scenario.factions:
                projected = session.evidence(faction, false_note)["data"]["body"]
                assert "通车" in projected and "当前无关联边" not in projected
            assert [note["event"] for note in session.game.state.notes.values()].count("season.closed") == 1
            assert [note["event"] for note in session.game.state.notes.values()].count("campaign.completed") == 1
    replay = Replay.read(save)
    assert [entry.action for entry in replay.inputs] == ["upgrade_rules_protocol"]
    assert replay.verify()["verified"]


def test_cli_head_snapshot_refuses_missing_empty_and_other_worlds(tmp_path):
    import sys
    from sim2.platform.instances.service import create_instance
    from sim2.platform.rts.persistence import snapshot_head
    from worlds import world_path

    blank = tmp_path / "empty.sqlite"
    blank.touch()
    malformed = tmp_path / "malformed.sqlite"
    malformed.write_bytes(b"incomplete file")
    with pytest.raises(RuleError, match="Cannot snapshot strategy save"):
        snapshot_head(malformed, tmp_path / "malformed.copy")
    other = create_instance(world_path("starter_village"), "other", tmp_path)
    missing = tmp_path / "missing.sqlite"
    for src in (blank, malformed, other, missing):
        original = src.read_bytes() if src.is_file() else None
        target = tmp_path / (src.parent.name + src.name + ".copy")
        result = run([sys.executable, "-m", "sim2.api.cli", "rts", "--db", str(src), "--snapshot", str(target)],
                     capture_output=True, text=True, timeout=15)
        assert result.returncode != 0 and "Traceback" not in result.stderr
        assert not target.exists()
        assert (src.read_bytes() if src.is_file() else None) == original


def test_legacy_head_snapshot_keeps_source_and_copy_at_original_format(scenario, tmp_path):
    from hashlib import sha256
    from sim2.infra.storage.store import WorldStore
    from sim2.platform.rts.persistence import snapshot_head

    source, copy = tmp_path / "legacy.sqlite", tmp_path / "copy.sqlite"
    state = Game(scenario).state
    with closing(WorldStore(source)) as store, store.transaction():
        meta = store.repositories.metadata
        meta.set("instance_id", "legacy")
        meta.set("rts.identity", {"format": 1, "scenario": scenario.fingerprint, "instance": "legacy", "epoch": "old"})
        meta.set("rts.state", state.model_dump(mode="json", exclude={"events"}))
        for event in state.events:
            store.repositories.events.append_event("rts." + event.kind, None, 0, {"rts_event": event.model_dump(mode="json")})
        meta.set("rts.event_cursor", len(state.events))
    digest = sha256(source.read_bytes()).digest()
    snapshot_head(source, copy, expected=scenario)
    assert sha256(source.read_bytes()).digest() == digest
    for path in (source, copy):
        with closing(WorldStore(path, read_only=True)) as saved:
            meta = saved.repositories.metadata
            assert meta.get("rts.identity")["format"] == 1 and meta.get("rts.head") is None
    with closing(Session(scenario, copy)) as reopened:
        assert reopened.instance_id == "legacy"
    assert Replay.read(copy).verify()["verified"]


def test_online_head_snapshot_pins_a_committed_head_and_preserves_first_publisher(scenario, tmp_path):
    import sys
    from concurrent.futures import ThreadPoolExecutor
    from sim2.infra.storage.store import WorldStore
    from sim2.api.play_session import rts_save_slot

    source, copy = tmp_path / "live.sqlite", tmp_path / "copy.sqlite"
    command = [sys.executable, "-m", "sim2.api.cli", "rts", "--db", str(source), "--snapshot", str(copy)]
    def export(_):
        return run(command, capture_output=True, text=True, timeout=20)
    with rts_save_slot(source), closing(Session(scenario, source)) as live:
        live.set_clock(False)
        live.advance(10)
        with live.store.transaction(), ThreadPoolExecutor(max_workers=2) as writers:
            live.store.repositories.metadata.set("in_progress", True)
            results = list(writers.map(export, range(2)))
        assert sorted(r.returncode for r in results) == [0, 1]
        assert next(r for r in results if r.returncode).stderr.strip() == "snapshot_destination_exists"
        live.advance(3)
        assert live.clock()["world_second"] == 13
    with closing(WorldStore(copy, read_only=True)) as saved:
        assert saved.repositories.metadata.get("in_progress") is None
    assert Replay.read(copy).verify()["through_second"] == 10
