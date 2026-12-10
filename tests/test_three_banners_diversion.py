from contextlib import closing
from pathlib import Path

import pytest

from sim2.bridge.rts.competition import Competition
from sim2.bridge.rts.models import ModelCommanders
from sim2.infra.storage.store import WorldStore
from sim2.platform.rts import diversion
from sim2.platform.rts.engine import Game
from sim2.platform.rts.materials import MARKET_REWARDS
from sim2.platform.rts.persistence import Replay, _start, new_identity
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command, Order
from sim2.world.rts.scenario import Scenario


def closing_world(scenario, *, complete=True, concentrated=True):
    game = Game(scenario)
    town = scenario.market.node
    if complete:
        for key in ("ridge", "passing_bay"):
            game.state.projects[key].state = "adopted"
    game.state.second = game.season_end
    game.market.expire()
    for index, faction in enumerate(("mabang", "mabang", "mabang", "stone")):
        edge = "F-C" if concentrated or index < 2 else "R-C"
        id_ = f"fixture:{index}"
        evidence = game.emit("order.delivered", {"order": id_, "node": town, "faction": faction,
                             "entrance": edge, "entrances": [edge], "grain": 2, "wood": 1})
        game.state.orders[id_] = Order(id=id_, season=1, issued=0, state="delivered", food=2, reward=1,
                                      faction=faction, receipt=evidence, delivered=600 + index, open_since=60,
                                      route=[edge])
    game.market.review_season()
    return game


def game_scenario():
    return Scenario.from_package(Path(__file__).parents[1] / "worlds" / "three_banners")


def test_bonus_uses_real_wood_and_first_delivery_only_after_all_projects(tmp_path):
    scenario = game_scenario()
    source = closing_world(scenario)
    db = tmp_path / "diversion.sqlite3"
    with closing(WorldStore(db)) as store, store.transaction():
        _start(store, new_identity(scenario), scenario, source.state)
    with closing(Session(scenario, db)) as session:
        session.next_season()
        game = session.game
        town = scenario.market.node
        bounty = game.state.diversion.copy()
        assert bounty["state"] == "open" and bounty["avoid"] == "F-C"
        assert game.event(bounty["book"]).kind == "season.closed"
        assert sum(lot.amount for lot in game.materials.lots(("diversion", "2"), "wood")) == 1
        assert all(session.view(faction)["market"]["diversion"]["offer"] == bounty["offer"] for faction in scenario.factions)
        order = game.market.open_orders()[0]
        assert order.exclusive_for == "mabang" and order.reward == scenario.market.wood_per_order
        wagon = game.state.squads["mabang:wagon:1"]
        alternate = session.forecast("mabang", wagon.id, town, delivery=True, entrance="R-C")
        main = session.forecast("mabang", wagon.id, town, delivery=True, entrance="F-C")
        assert alternate["diversion_wood_if_first"] == 1 and main["diversion_wood_if_first"] == 0
        with closing(ModelCommanders(session, Competition(session).use_rules, "remote")) as model:
            prompt = model._input(session.view("mabang"))
        assert "R-C" in prompt["freight_choices"][wagon.id]["diversion_quotes"]
        duration = alternate["finish"] - game.state.second
        session.set_clock(False)
        session.advance(game.season_end - game.state.second - duration)
        alternate = session.forecast("mabang", wagon.id, town, delivery=True, entrance="R-C")
        assert alternate["finish"] == game.season_end
        command = Command(command_id="earned_bonus", action="claim", object_id=wagon.id,
                          controller_epoch=game.state.control["mabang"].epoch, if_version=wagon.version,
                          parameters={"order": order.id, "route": alternate["route"], "return_node": ""})
        session.submit("mabang", "rules", command)
        session.advance(duration)
        assert game.state.intermission
        paid = game.state.diversion
        assert paid["state"] == "paid" and paid["order"] == order.id
        fact = game.event(paid["receipt"])
        assert fact.second == game.season_end
        assert fact.data["entrances"] == ["R-C"] and game.event(fact.data["delivery"]).kind == "order.delivered"
        assert game.economy.stock("mabang", town, "wood") == 1
        assert wagon.cargo == {"wood": order.reward}
        assert len(game.materials.lots(("diversion", "2"), "wood")) == 0
        diversion.settle(game, order, [{"amount": order.food, "entrance": "R-C"}])
        assert game.economy.stock("mabang", town, "wood") == 1
        session.advance(game.season_end - game.state.second)
        row = game.state.books[-1]["standings"]["mabang"]
        assert row["delivered"] == 1 and row.get("score", row["delivered"]) == 1
        game.materials.validate()
    with closing(Session(scenario, db)) as recovered:
        assert recovered.game.state.diversion["state"] == "paid"
    assert Replay.read(db).verify()["verified"]


@pytest.mark.parametrize(("complete", "concentrated", "spare"), [(False, True, True), (True, False, True), (True, True, False)])
def test_bonus_requires_adoption_concentration_and_uncommitted_market_wood(complete, concentrated, spare):
    scenario = game_scenario()
    game = closing_world(scenario, complete=complete, concentrated=concentrated)
    if not spare:
        game.materials.take(MARKET_REWARDS, "wood", game.state.market_reserve)
        game.state.market_reserve = 0
    game.market.next_season()
    assert not game.state.diversion
    game.materials.validate()


def test_mixed_and_unproven_batches_cannot_earn_bonus_and_expiry_returns_the_same_lot():
    game = closing_world(game_scenario())
    game.market.next_season()
    escrow = game.materials.lots(("diversion", "2"), "wood")[0]
    before = game.state.market_reserve
    order = next(row for row in game.state.orders.values() if row.state == "delivered")
    # These fabricated batches isolate the settlement predicate; the other test obtains its batches by driving a wagon.
    order = order.model_copy(update={"season": 2})
    for entrances in (["F-C", "R-C"], ["", "R-C"], ["R-C"]):
        diversion.settle(game, order, [{"amount": 1, "entrance": edge} for edge in entrances])
    assert game.state.diversion["state"] == "open"
    game.state.second = game.season_end
    game.market.review_season()
    assert game.state.diversion["state"] == "expired" and game.state.market_reserve == before + 1
    assert any(piece.number == escrow.number for piece in game.materials.lots(MARKET_REWARDS, "wood"))
    diversion.expire(game)
    assert game.state.market_reserve == before + 1
    game.materials.validate()
