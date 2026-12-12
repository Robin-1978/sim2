from contextlib import closing

import pytest

from worlds import world_path
from sim2.bridge.rts.competition import Competition
from sim2.platform.rts.engine import Game
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Order
from sim2.world.rts.scenario import Scenario


@pytest.mark.parametrize(("trips", "eligible"), [
    ([("mabang", ["F-C"])] * 4, False),
    ([("mabang", ["F-C"])] * 3 + [("stone", ["F-C", "T-C"])], False),
    ([("mabang", ["F-C"])] * 2 + [("stone", ["F-C"])] * 2 + [("lantern", ["T-C"])] * 2, False),
    ([("mabang", ["F-C"])] * 3 + [("stone", ["F-C"])] * 3 + [("lantern", ["T-C"])] * 2, True),
])
def test_trade_petition_counts_actual_arrivals_including_late_or_relayed_orders(trips, eligible):
    game = Game(Scenario.from_package(world_path("three_banners")))
    standings = {}
    for index, (supplier, entrances) in enumerate(trips):
        key = f"test-shipment:{index}"
        receipt = game.emit("order.delivered", {"order": key, "entrance": entrances[-1], "entrances": entrances})
        game.state.orders[key] = Order(id=key, season=1, issued=0, food=2, reward=1, state="delivered",
                                       faction=supplier, receipt=receipt)
        standings.setdefault(supplier, {"orders": [], "routes": []})["orders"].append(key)
    book = game.event(game.emit("season.closed", {"standings": standings}))
    game.projects.review_season(book)
    assert ("ridge" in game.state.review_evidence) == eligible
    if eligible:
        game.projects.open_issue("ridge", [book.id])
        project = game.state.projects["ridge"]
        data = game.event(project.issue_receipt).data
        assert data["concentration"] == {"edge": "F-C", "orders": 6, "total": 8,
                                         "suppliers": ["mabang", "stone"], "season": 1, "book": book.id}
        assert data["evidence"] == [book.id] and project.state == "issue" and not project.investment


@pytest.mark.parametrize(("faster_timber", "petition_season"), [(False, 4), (True, 3)])
def test_unattended_delta_builds_and_uses_a_route_when_suppliers_concentrate(faster_timber, petition_season):
    scenario = Scenario.from_package(world_path("three_banners_reed_delta"))
    if not faster_timber:
        scenario = scenario.model_copy(update={"transfer_seconds_by_resource": {}, "production_seconds_by_resource": {}})
    with closing(Session(scenario, None)) as session:
        play = Competition(session)
        for _ in range(petition_season - 1):
            play.complete_season()
            assert not session.game.state.review_evidence
        assert any(e.kind == "order.delivered" and e.data["entrance"] == "L-C" for e in session.game.state.events)
        play.complete_season()
        game = session.game
        book, = game.state.review_evidence["ridge"]
        assert game.event(book).kind == "season.closed"
        play.complete_season()
        ridge = game.state.projects["ridge"]
        assert ridge.state == "adopted"
        issue = game.event(ridge.issue_receipt)
        arrivals = [e for e in game.state.events if e.kind == "order.delivered" and e.season == petition_season]
        assert len({e.data["order"] for e in arrivals}) == 5
        concentrated = [e for e in arrivals if e.data["entrance"] == "T-C"]
        assert len(concentrated) == 4
        suppliers = sorted({e.data["faction"] for e in concentrated})
        assert len(suppliers) >= 2
        assert issue.data["concentration"] == {"book": book, "edge": "T-C", "orders": 4, "total": 5,
                                               "suppliers": suppliers, "season": petition_season}
        assert issue.data["evidence"] == [book]
        works = game.event(ridge.built_receipt)
        delivery = game.event(game.event(ridge.adopted_receipt).data["delivery"])
        assert book < issue.id < works.id < delivery.id < ridge.adopted_receipt
        assert sum(works.data["investors"].values()) == 3 and works.data["work"] == 240
        assert delivery.kind == "order.delivered"
        assert (delivery.data["entrance"], delivery.data["faction"], delivery.data["grain"]) == ("R-C", "stone", 2)
        assert all(e.data["source"] == "rules" for e in game.state.events if e.kind == "command.accepted")
