"""Boundaries of seasonal defense evidence and recurring valley rankings."""

from pathlib import Path

import pytest

from sim2.platform.rts.engine import Game
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command, RuleError
from sim2.world.rts.scenario import Scenario
from worlds import world_path


WORLD = world_path("three_banners")


def scenario() -> Scenario:
    return Scenario.from_package(WORLD, scoring="valley")


@pytest.mark.parametrize("cancel", [False, True])
def test_rally_recruits_at_home_from_a_marching_worker(tmp_path, cancel):
    path = tmp_path / "campaign.sqlite"
    session = Session(scenario(), path)
    session.set_clock(False)
    state = session.game.state
    worker_id = "mabang:worker:1"
    home_stock = state.stocks["M"]["mabang"]

    def order(unit_id, action, **parameters):
        unit = session.game.state.squads[unit_id]
        previous = unit.replacement or unit.job
        command = Command(command_id=f"{unit_id}-{action}-{session.game.state.second}",
                          controller_epoch=1, object_id=unit_id, if_version=unit.version,
                          replaces=previous.command_id if previous else "", action=action, parameters=parameters)
        session.submit(unit.faction, "rules", command)

    order(worker_id, "move", target="F")
    session.advance(1)
    order("mabang:guard:1", "guard", target="F")
    order("lantern:guard:1", "guard", target="F")
    session.advance(1)
    assert session.game.state.squads[worker_id].leg
    initial_wood = home_stock["wood"]
    order(worker_id, "train", kind="guard", rally="F")
    session.advance(1)
    worker = session.game.state.squads[worker_id]
    assert worker.replacement and worker.replacement.parameters["rally"] == "F"
    session.advance(worker.leg.arrives - session.game.state.second)
    worker = session.game.state.squads[worker_id]
    assert worker.job.reservation_node == "M" and worker.job.finish is None
    assert worker.job.reservation == {"grain": 2, "wood": 2}
    assert session.game.state.stocks["M"]["mabang"]["wood"] == initial_wood - 2
    session.advance(worker.leg.arrives - session.game.state.second)
    worker = session.game.state.squads[worker_id]
    assert worker.node == "M" and worker.job.finish == session.game.state.second + 180
    session.close()
    session = Session(scenario(), path)
    if cancel:
        order(worker_id, "cancel")
    session.advance(430)
    state = session.game.state
    if cancel:
        assert state.stocks["M"]["mabang"]["wood"] == initial_wood and "mabang:guard:2" not in state.squads
    else:
        second = state.squads["mabang:guard:2"]
        assert (second.node, second.stance) == ("F", "guard")
        assert any(e.kind == "site.pressured" and e.data == {"node": "F", "faction": "mabang"} for e in state.events)
    session.game.materials.validate()
    session.close()
    assert Replay.read(path).verify()["verified"]


@pytest.mark.parametrize("reason", ["insufficient_stock", "unit_limit"])
def test_rejected_rally_preserves_worker_and_camp_stock(reason):
    spec = scenario()
    if reason == "unit_limit":
        spec.units["guard"] = spec.units["guard"].model_copy(update={"limit": 1})
    session = Session(spec, None)
    game = session.game
    if reason == "insufficient_stock":
        game.economy.adjust("mabang", "M", "wood", -3)
    session.set_clock(False)
    worker = game.state.squads["mabang:worker:1"]
    worker.node = "F"
    game.economy.install(worker, "move", "return", target="M")
    stock = dict(game.state.stocks["M"]["mabang"])
    terms = session.view("mabang")["guard_recruitment"]
    assert terms["cost"] == {"grain": 2, "wood": 2} and terms["limit"] == spec.units["guard"].limit
    session.submit("mabang", "rules", Command(command_id="recruit", action="train", controller_epoch=1,
                   object_id=worker.id, if_version=worker.version, replaces="return",
                   parameters={"kind": "guard", "rally": "F"}))
    session.advance(1)
    assert game.state.receipts["mabang/recruit"].reason == reason
    assert game.state.squads[worker.id].job.command_id == "return"
    assert game.state.stocks["M"]["mabang"] == stock
    game.materials.validate()


def test_desktop_command_times_follow_map_rules_and_current_gate_access():
    session = Session(scenario(), None)
    game = session.game
    faction, worker = "mabang", "mabang:worker:1"

    def route(unit, origin, target):
        hints = session.view(faction, timing=True)["timing"]
        return hints["profiles"][hints["units"][unit]]["travel"][origin].get(target)

    rules = session.view(faction, timing=True)["timing"]
    assert "lantern:worker:1" not in rules["units"]
    assert rules["train"]["guard"] == 180 and rules["transfer"] == 60
    assert route(worker, "F", "M") + rules["train"]["guard"] + route("new_guard", "M", "F") == 420
    assert route(worker, "F", "C") == 120
    game.state.sites["F"].contested = True
    assert route(worker, "F", "C") is None
    assert not session.view("", timing=True)["timing"]["units"]


@pytest.mark.parametrize("world,first", [("three_banners", "F"), ("three_banners_reed_delta", "W"),
                                         ("three_banners_red_pass", "T")])
def test_modes_and_map_tiebreak(world: str, first: str):
    path = world_path(world)
    game = Game(Scenario.from_package(path, scoring="valley"))
    assert game.state.rules_protocol == 3
    data = game.state.valley
    assert data["main_post"] == first
    posts = game.scenario.valley.defense_order
    data["contest_seconds"] = {posts[0]: 1, posts[1]: 3, posts[2]: 3}
    game.valley.next_season()
    assert data["main_post"] == posts[1] and data["main_reason"][posts[2]] == 3
    game.valley.next_season()
    assert data["main_post"] == posts[1]
    for mode in ("freight", "assurance"):
        old = Game(Scenario.from_package(path, scoring=mode))
        assert not old.scenario.valley and not old.state.valley and old.state.rules_protocol == 2
        assert old.scenario.fingerprint != game.scenario.fingerprint


def test_defense_is_contiguous_private_and_survives_a_later_interruption():
    session = Session(scenario(), None)
    game = session.game
    own = "mabang"
    guard = game.state.squads[own + ":guard:1"]
    guard.node, guard.stance = "F", "guard"
    for node in ("F", "T", "W"):
        site = game.state.sites[node]
        site.controller = site.secure_side = own
    rows = game.state.valley["defense"][own]
    rows["pairs"]["T"]["seconds"] = rows["pairs"]["W"]["seconds"] = 358
    start = len(game.state.events)
    delivery = game.emit("test.supply", {}, own)
    meal = game.emit("guard.ration", {"unit": guard.id, "node": guard.node, "supply_arrivals": [delivery]}, own)
    game.valley.tick(start)
    assert not rows["qualified"]
    assert sum(bool(p["meal"]) for p in rows["pairs"].values()) == 1
    game.valley.tick(len(game.state.events))
    assert rows["qualified"]
    public = rows["receipt"]
    mine = session.evidence(own, public)["data"]["evidence"]
    assert session.evidence(own, mine[0])["data"]["evidence"] == [meal, delivery]
    assert "evidence" not in session.evidence("stone", public)["data"]
    with pytest.raises(RuleError, match="unknown_receipt"):
        session.evidence("stone", mine[0])
    assert "pairs" not in game.valley.view("stone", False)["defense"][own]
    game.state.sites["F"].contested = True
    game.valley.tick(len(game.state.events))
    assert rows["qualified"] and not rows["holds_main"]
    assert rows["pairs"]["T"] == {"seconds": 0, "meal": 0}
    game.market.review_season()
    assert not game.state.books[-1]["honors"]["defense"]


@pytest.mark.parametrize("winners,expected", [
    ([("mabang", "stone", ""), ("stone", "mabang", ""), ("", "", "")], ["mabang", "stone"]),
    ([("mabang", "stone", "mabang"), ("mabang", "stone", ""), ("", "", "")], ["mabang"]),
    ([("mabang", "mabang", "mabang"), ("", "", ""), ("", "", "")], []),
])
def test_rank_by_seasons_then_honors_tie_or_vacancy(monkeypatch, winners, expected):
    game = Game(scenario())
    for season, (commerce, defense, works) in enumerate(winners, 1):
        game.state.season = season
        for side, row in game.state.valley["defense"].items():
            row.update(holds_main=side == defense, qualified=side == defense,
                       receipt=game.emit("defense.qualified", {"faction": side, "node": "F", "other": "T", "seconds": 360}))
        def finish(book):
            book["works_result"] = {"receipts": []}
            return works
        monkeypatch.setattr(game.works, "settle_season", finish)
        book = {"season": season, "winner": commerce, "standings": {}, "campaign": []}
        game.state.books.append(book)
        game.valley.settle_season(book)
        if season < 3:
            assert book["campaign"] == []
    assert sorted(book["campaign"]) == sorted(expected)
    game.state.season = 4
    game.valley.next_season()
    assert game.valley.edition == 2 and all(r["needed"] == 2 for r in game.valley.standings().values())
    assert len(game.state.books) == 3


def test_season_close_rejects_queued_order_and_resets_only_season_evidence():
    game = Game(scenario())
    epoch = game.control("mabang", "player")
    game.set_clock(False)
    game.state.second = game.season_end - 1
    game.enqueue("mabang", "player", Command(action="guard", object_id="mabang:guard:1",
                 command_id="last-second", controller_epoch=epoch, parameters={"target": "F"}))
    game.advance()
    assert game.state.receipts["mabang/last-second"].reason == "season_finished"
    assert game.state.books[-1]["honors"] == {"commerce": "", "defense": "", "works": ""}
    assert game.state.books[-1]["honor_receipts"].keys() == {"commerce", "defense", "works"}
    game.market.next_season()
    assert not game.state.open_market_invite and game.state.valley["main_post"] == "F"


def test_benefit_and_its_story_show_only_the_season_outside_the_beneficiary_view():
    session = Session(scenario(), None)
    game = session.game
    game.state.second = 700
    benefit = game.emit("works.benefit", {"season": 1, "edge": "T-C", "steward": "lantern",
                                          "beneficiary": "mabang", "category": "meal"})
    note = game.record_report("works.benefit", "", [benefit])
    for side in ("stone", "lantern"):
        summary = session.evidence(side, benefit)
        story = session.evidence(side, note)
        assert summary["time_scope"] == story["time_scope"] == "season"
        assert summary["second"] == story["second"] == story["data"]["second"] == 0
        assert session.view(side)["reports"][-1]["time_scope"] == "season"
    assert session.evidence("mabang", benefit)["second"] == 700
    assert session.evidence("", benefit, observer=True)["second"] == 700


def test_story_gets_valley_policy_and_an_award_before_a_later_vacancy():
    session = Session(scenario(), None)
    session.configure_opponents("agent")
    game = session.game
    defense = game.state.valley["defense"]["mabang"]
    qualified = game.emit("defense.qualified", {"faction": "mabang", "node": "F", "other": "T", "seconds": 360})
    defense.update(qualified=True, holds_main=True, receipt=qualified)
    game.market.review_season()
    game.record_settlement_reports()

    work = session.role_work("story")
    assert work["valley"] is True
    fact = work["fact"]
    assert fact["kind"] == "valley.honor" and fact["data"]["track"] == "defense"
    assert fact["data"]["faction"] == "mabang"
    assert [e["id"] for e in work["related"]] == [qualified]


def test_enemy_garrison_before_flag_raising_requires_sight():
    session = Session(scenario(), None)
    game = session.game
    distant = next(n for n in game.scenario.valley.defense_order if n not in game.visible_nodes("stone"))
    game.state.sites[distant].secure_side = "mabang"
    game.state.sites[distant].secure_since = 17
    assert session.view("stone")["nodes"][distant]["secure_side"] == ""
    assert session.view("", observer=True)["nodes"][distant]["secure_side"] == "mabang"
