import json
from pathlib import Path

import pytest

from sim2.bridge.rts.balance import balance_trial
from sim2.platform.rts.engine import Game
from sim2.platform.rts.state import Command
from sim2.platform.rts.views import preview
from sim2.world.rts.scenario import Scenario
from worlds import world_path


MAPS = Path(__file__).resolve().parents[1] / "prototypes/three_banners/assets/map"


@pytest.mark.parametrize(("package", "drawing"), [
    ("three_banners", "frontier"),
    ("three_banners_reed_delta", "reed_delta"),
    ("three_banners_red_pass", "red_pass"),
    ("three_banners_tea_pass", "tea_pass"),
])
def test_region_graph_names_and_loaded_first_order(package, drawing):
    scenario = Scenario.from_package(world_path(package))
    layout = json.loads((MAPS / f"{drawing}.json").read_text())
    assert {key: data["name"] for key, data in layout["nodes"].items()} == {
        key: node.name for key, node in scenario.nodes.items()
    }
    assert {key: tuple(data["ends"]) for key, data in layout["edges"].items()} == {
        key: edge.ends for key, edge in scenario.edges.items()
    }
    game = Game(scenario)
    quote = preview(game, "mabang", "mabang:wagon:1", "C", delivery=True, entrance="F-C", order_id="order:1")
    assert quote["reachable"] and quote["route"][-1] == "F-C"
    assert quote["finish"] <= quote["deadline"]


def test_regions_change_which_camp_reaches_the_crossing_and_the_available_roads():
    valley, delta, canyon = [
        Scenario.from_package(world_path(name)) for name in
        ("three_banners", "three_banners_reed_delta", "three_banners_red_pass")
    ]
    assert delta.edges["L-F"].seconds < valley.edges["L-F"].seconds < delta.edges["M-F"].seconds
    assert delta.edges["S-L"].shared and "S-L" not in canyon.edges
    assert canyon.edges["M-T"].seconds < canyon.edges["M-W"].seconds + canyon.edges["W-F"].seconds and "M-T" not in delta.edges
    assert delta.edges["T-C"].seconds < delta.edges["F-C"].seconds
    assert canyon.edges["R-C"].seconds < canyon.edges["F-C"].seconds
    assert canyon.edges["S-W"].seconds + canyon.edges["W-F"].seconds == 240
    wagon = preview(Game(canyon), "mabang", "mabang:wagon:1", "C", delivery=True, entrance="F-C", order_id="order:1")
    assert wagon["route"] == ["M-W", "W-F", "F-C"]
    assert wagon["finish"] == 511


@pytest.mark.parametrize("scoring", ["freight", "assurance"])
def test_stone_can_win_in_the_canyon_with_both_layouts(scoring):
    scenario = Scenario.from_package(world_path("three_banners_red_pass"), scoring=scoring)
    # Retain the pre-convoy layout as a regression for existing campaigns.
    previous = scenario.model_copy(update={
        "edges": {k: v for k, v in scenario.edges.items() if k != "S-C"},
        "transfer_seconds_by_resource": {},
        "production_seconds_by_resource": {},
    })
    legacy = balance_trial(previous, 74 - previous.seed, "gdd")
    assert legacy["winner"] == "stone"
    assert set(legacy["standings"]["stone"]["entrances"]) == {"F-C", "T-C"}
    season = balance_trial(scenario, 77 - scenario.seed, "gdd")
    assert season["winner"] == "stone"
    assert "S-C" in season["standings"]["stone"]["entrances"]



def test_delta_ferry_wood_can_back_a_rival_delivery_without_changing_first_route():
    scenario = Scenario.from_package(world_path("three_banners_reed_delta"), scoring="assurance")
    assert scenario.factions["mabang"].stock == {"M": {"grain": 6, "wood": 3}, "F": {"wood": 1}}
    quote = preview(Game(scenario), "mabang", "mabang:wagon:1", "C", delivery=True, entrance="F-C", order_id="order:1")
    assert (quote["route"], quote["finish"]) == (["M-F", "F-C"], 481)
    season = balance_trial(scenario, 80 - scenario.seed, "gdd")
    assert season["winner"] == "mabang"
    standings = season["standings"]["mabang"]
    assert standings["score"] == 3 and standings["delivered"] == 2


def test_tea_pass_western_contest_leaves_a_buildable_eastern_delivery():
    scenario = Scenario.from_package(world_path("three_banners_tea_pass"))
    game = Game(scenario)
    game.set_clock(False)

    def order(faction, action, object_id, **parameters):
        unit = game.state.squads.get(object_id)
        command = Command(command_id=f"{object_id}-{action}", action=action, object_id=object_id,
                          controller_epoch=game.state.control[faction].epoch,
                          if_version=unit.version if unit else None, parameters=parameters)
        game.enqueue(faction, game.state.control[faction].kind, command)

    order("mabang", "guard", "mabang:guard:1", target="F")
    order("lantern", "guard", "lantern:guard:1", target="F")
    order("lantern", "invest", "beacon", wood=1)
    order("stone", "haul", "stone:worker:1", source="S", target="T", resource="wood", amount=1,
          project="beacon", build_after_funding=True)
    game.advance(201)
    assert game.state.sites["F"].contested and not game.navigation.physical("T-C")
    game.advance(196)
    assert game.navigation.physical("T-C") and game.state.sites["F"].contested
    wagon = "stone:wagon:1"
    route = preview(game, "stone", wagon, "C", delivery=True, entrance="T-C", order_id="order:1")
    assert route["reachable"] and route["route"] == ["S-T", "T-C"]
    order("stone", "claim", wagon, order="order:1", route=route["route"])
    game.advance(route["finish"] - game.state.second)
    receipt = next(e for e in game.state.events if e.kind == "order.delivered")
    assert (receipt.second, receipt.data["entrance"], receipt.data["grain"]) == (route["finish"], "T-C", 2)
