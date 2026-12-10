from pathlib import Path

import pytest

from scripts.check_three_banners_civic_campaign import run_branches
from sim2.platform.rts.engine import Game
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import MaterialLot, Match, RuleError
from sim2.world.rts.scenario import Scenario


@pytest.fixture
def valley():
    return Scenario.from_package(Path(__file__).parents[1] / "worlds/three_banners", scoring="valley")



def test_civic_campaign_branches(valley, tmp_path):
    assert run_branches(valley, tmp_path)["main"]["champions"] == ["lantern"]


def test_repair_reserves_one_wood_locks_one_crew_and_credits_actual_seconds(valley):
    game = Game(valley)
    edge = "F-C"
    works = game.works
    worksite = works.state["facilities"][edge]
    worksite["worn"] = True
    stone, lantern = (game.state.squads[f"{side}:worker:1"] for side in ("stone", "lantern"))
    stone.node = lantern.node = "F"
    game.economy.adjust("stone", "F", "wood", 1)
    game.economy.adjust("lantern", "F", "wood", 1)
    works.order(stone, "maintain", edge, "repair-one")
    assert game.economy.stock("stone", "F", "wood") == 0
    assert game.navigation.duration(edge) == valley.edges[edge].seconds + 60
    assert works.repair_eta(worksite, {lantern.id}) is None
    assert works.repair_eta(worksite, {stone.id}) == 120
    with pytest.raises(RuleError, match="worksite_occupied"):
        works.order(lantern, "maintain", edge, "racing-crew")
    assert game.economy.stock("lantern", "F", "wood") == 1
    game.state.sites["F"].contested = True
    for second in range(1, 11):
        game.state.second = second
        works.advance(stone, stone.job)
    assert worksite["repair"]["progress"] == 0
    assert works.repair_eta(worksite) is None
    with pytest.raises(RuleError, match="worksite_occupied"):
        works.order(lantern, "maintain", edge, "paused-crew")
    game.state.sites["F"].contested = False
    for second in range(11, 51):
        game.state.second = second
        works.advance(stone, stone.job)
    game.economy.clear_job(stone)
    game.materials.validate()
    # Save/restore the partly paid site and let another faction finish.
    restored = Game(valley, Match.model_validate_json(game.state.model_dump_json()))
    crew = restored.state.squads[lantern.id]
    restored.works.order(crew, "maintain", edge, "take-over")
    assert restored.economy.stock("lantern", "F", "wood") == 1
    restored.set_clock(False)
    restored.advance(79)
    assert restored.navigation.duration(edge) == valley.edges[edge].seconds + 60
    restored.advance(1)
    facility = restored.works.state["facilities"][edge]
    assert (facility["steward"], facility["worn"]) == ("lantern", False)
    assert facility["signatures"][-1]["labor"] == {"stone": 40, "lantern": 80}
    assert facility["signatures"][-1]["wood"] == {"stone": 1}
    assert restored.navigation.duration(edge) == valley.edges[edge].seconds
    restored.materials.validate()


def test_inspection_needs_continuous_presence_and_entries_freeze_signature(valley):
    game = Game(valley)
    works = game.works
    edge = "F-C"
    facility = works.state["facilities"][edge]
    owner = game.state.squads["lantern:worker:1"]
    owner.node = "F"
    works._sign(facility, {"stone": 60, "lantern": 60, "mabang": 59}, {"mabang": 2}, 0)
    assert not facility["steward"] and facility["signatures"][-1]["joint"] == ["lantern", "stone"]
    works._sign(facility, {"stone": 60, "lantern": 60}, {"lantern": 1}, 0)
    game.state.season += 1
    works.next_season()
    works.order(owner, "inspect", edge, "visit")
    game.set_clock(False)
    game.advance(59)
    assert facility["enabled"] == 1
    game.state.sites["F"].contested = True
    game.advance(1)
    game.advance(1)
    game.advance(59)
    assert facility["enabled"] == 1
    wagon = game.state.squads["stone:wagon:1"]
    works.entered(wagon, edge)
    game.advance(1)
    assert facility["enabled"] == 2 and works.passed(wagon)["facility_entry"]["steward"] == ""
    works.entered(wagon, edge)
    works._sign(facility, {"mabang": 120}, {"mabang": 1}, 0)
    snapshot = works.passed(wagon)["facility_entry"]
    assert (snapshot["steward"], snapshot["season"], snapshot["version"]) == ("lantern", 2, 2)
    assert facility["steward"] == "mabang"
    game.state.season += 1
    works.next_season()
    works.order(game.state.squads["mabang:worker:1"], "inspect", edge, "late-inspection")
    inspector = game.state.squads["mabang:worker:1"]
    inspector.node = "F"
    game.advance(50)
    game.state.season += 1
    works.next_season()
    game.advance(59)
    assert facility["enabled"] == 2
    game.advance(1)
    assert facility["enabled"] == 4


def gate_lot(game, edge, owner, version, *, season=1, origin=None, serial=1):
    origin = origin or game.scenario.edges[edge].ends[0]
    dest = game.scenario.edges[edge].other(origin)
    entry = {"edge": edge, "season": season, "version": version, "steward": owner}
    number = game.emit("road.passed", {"edge": edge, "from": origin, "to": dest, "facility_entry": entry},
                       "mabang")
    return MaterialLot(number=serial, amount=1, receipts=(number,))


def test_distinct_terminal_uses_share_the_final_gate_and_one_signed_version(valley):
    game = Game(valley)
    works = game.works
    tc = gate_lot(game, "T-C", "lantern", 1)
    fc = gate_lot(game, "F-C", "", 0)
    works.terminal("order", "mixed", "mabang", [tc, fc], fc.receipts[0])
    assert not works.state["tasks"]
    tc_old = gate_lot(game, "T-C", "stone", 0)
    works.terminal("order", "two-versions", "mabang", [tc, tc_old], tc.receipts[0])
    assert not works.state["tasks"]["order:two-versions"]["credit"]
    for index, owner in enumerate(["stone", "stone", "stone", "mabang"]):
        for _ in range(2):
            works.terminal("order", f"single-{index}", owner, [tc, tc], tc.receipts[0])
    works.terminal("order", "prior-season", "stone", [gate_lot(game, "T-C", "lantern", 1, season=0)], 1)
    assert not works.state["tasks"]["order:prior-season"]["credit"]
    book = {}
    game.state.projects["beacon"].state = "open"
    assert works.settle_season(book) == "lantern"
    result = book["works_result"]
    assert result["usage"] == {"T-C": {"mabang": 2, "stone": 4}}
    assert result["scores"]["lantern"] == 3 and result["next_wear"] == "T-C"
    token = result["receipts"][0]
    assert works.benefit_detail(token, "stone", False)["passages"] == []
    assert not works.benefit_detail(token, "lantern", False)
    game.state.season += 1
    works.next_season()
    assert works.benefit_detail(token, "stone", False)["terminal"] == tc.receipts[0]
    assert works.state["facilities"]["T-C"]["worn"]


def test_civic_honor_links_the_winning_version_even_after_archival(valley):
    session = Session(valley, None)
    game = session.game
    projected = []
    uses = [("stone", 1, "mabang"), ("lantern", 2, "mabang"), ("lantern", 2, "stone"),
            ("lantern", 3, "stone")]
    for index, (owner, version, beneficiary) in enumerate(uses):
        lot = gate_lot(game, "T-C", owner, version)
        game.works.terminal("order", str(index), beneficiary, [lot], lot.receipts[0])
        if version == 2:
            projected.append(game.state.events[-1].id)
    game.market.review_season()
    book = game.state.books[-1]
    assert book["honors"]["works"] == "lantern"
    receipt = book["honor_receipts"]["works"]
    assert session.evidence("mabang", receipt)["data"]["evidence"] == projected
    session.next_season()
    assert session.evidence("stone", receipt)["data"]["evidence"] == projected


@pytest.mark.parametrize("repairer", ["", "lantern", "stone"], ids=["unrepaired", "steward", "successor"])
def test_same_worn_gate_three_operating_outcomes_and_locked_in_transit_time(valley, repairer):
    game = Game(valley)
    edge = "F-C"
    facility = game.works.state["facilities"][edge]
    game.works._sign(facility, {"lantern": 120}, {"lantern": 1}, 0)
    # The same four completed independent uses activate wear in all branches.
    for index, side in enumerate(["lantern", "mabang", "stone", "mabang"]):
        piece = gate_lot(game, edge, "lantern", 1)
        game.works.terminal("order", str(index), side, [piece], piece.receipts[0])
    game.works.settle_season({})
    game.state.season += 1
    game.works.next_season()
    for side in ["lantern", "stone"]:
        game.state.squads[f"{side}:worker:1"].node = "F"
        game.economy.adjust(side, "F", "wood", 1)
    wagon = game.state.squads["mabang:wagon:1"]
    wagon.node = "F"
    game.economy.install(wagon, "move", "before-opening", target="C", route=[edge])
    game.navigation.launch()
    assert wagon.leg.arrives == valley.edges[edge].seconds + 60
    if repairer:
        crew = game.state.squads[f"{repairer}:worker:1"]
        game.works.order(crew, "maintain", edge, "fix")
    game.set_clock(False)
    game.advance(120)
    assert wagon.leg.arrives == 180
    game.advance(60)
    assert wagon.leg is None and wagon.node == "C"
    game.economy.install(wagon, "move", "return-trip", target="F", route=[edge])
    game.navigation.launch()
    assert wagon.leg.arrives - wagon.leg.entered == (120 if repairer else 180)
    assert facility["worn"] is (not repairer)
    assert facility["steward"] == (repairer or "lantern")
    for side in ["lantern", "stone"]:
        assert game.economy.stock(side, "F", "wood") == int(side != repairer)
    game.materials.validate()


def test_widening_and_maintenance_lock_the_entrance_across_work_sites(valley):
    game = Game(valley)
    edge = "R-C"
    game.state.projects["ridge"].state = "adopted"
    expansion = game.state.projects["passing_bay"]
    expansion.state = "approved"
    old = game.works.state["facilities"][edge]
    old["worn"] = True
    repair = game.state.squads["stone:worker:1"]
    build = game.state.squads["lantern:worker:1"]
    repair.node, build.node = "W", "R"
    game.economy.adjust("lantern", "R", "wood", 2)
    game.works.order(repair, "maintain", edge, "fix-before-widening")
    job = game.economy.install(build, "build", "widen", target="R", project="passing_bay")
    with pytest.raises(RuleError, match="worksite_occupied"):
        game.projects.start(build, job)
    game.economy.clear_job(repair)
    with pytest.raises(RuleError, match="worksite_occupied"):
        game.projects.start(build, job)
    game.works.order(repair, "maintain", edge, "finish")
    game.set_clock(False)
    game.advance(120)
    # The original site is released only when its version is fully repaired.
    if job.finish is None:
        game.projects.start(build, job)
    game.economy.clear_job(build)
    old["worn"] = True
    with pytest.raises(RuleError, match="worksite_occupied"):
        game.works.order(repair, "maintain", edge, "not-yet")
    job = game.economy.install(build, "build", "finish-widen", target="R", project="passing_bay")
    game.projects.start(build, job)
    game.advance(180)
    assert old["site"] == "R" and old["worn"] and old["steward"] == "lantern"
    game.works.order(repair, "maintain", edge, "visit-new-site")
    assert repair.job.target == "R" and repair.job.finish is None


def test_director_registers_real_nonmarket_contention_and_god_can_defer_for_contested_site(valley):
    game = Game(valley)
    game.state.growth_mode = "agent"
    m = game.state.squads["mabang:wagon:1"]
    s = game.state.squads["stone:worker:1"]
    m.node = s.node = "F"
    game.state.sites["F"].contested = True
    for unit in [m, s]:
        game.economy.install(unit, "move", "supply", target="C", route=["F-C"])
    game.navigation.launch()
    assert m.blocked_reason == s.blocked_reason == "gate_contested"
    game.state.second = 120
    game.projects.observe()
    assert game.projects.review_work("director") == {}
    # Empty vehicles and splitting one batch do not create independent pressure.
    original = game.economy.cargo(m, "grain", -1)
    game.economy.cargo(s, "grain", 1, pieces=original)
    game.projects.observe()
    assert game.projects.review_work("director") == {}
    game.economy.cargo(s, "grain", -1)
    game.economy.cargo(s, "wood", 1)
    game.state.second = 119
    game.projects.observe()
    assert not game.projects.review_work("director")
    game.state.second = 120
    game.projects.observe()
    review = game.projects.review_work("director")
    fact, = review["facts"]
    assert review["project"] == "ridge" and fact["kind"] == "world.contested_freight"
    assert fact["data"] == {"project": "ridge", "edge": "F-C", "loads": 2, "wait": 120}
    game.projects.open_issue("ridge", [fact["id"]])
    game.state.sites["W"].contested = True
    proposal = game.projects.review_work("god")
    assert "site_contested" in proposal["defer_reasons"] and "await_site_wood" in proposal["defer_reasons"]
    game.projects.defer_review("god", proposal, "site_contested")
    assert not game.projects.review_work("god")
    game.state.second += valley.replanning_seconds
    game.state.sites["W"].contested = False
    proposal = game.projects.review_work("god")
    game.projects.approve("ridge", proposal["issue"])
    assert game.state.projects["ridge"].state == "approved"
    assert not game.navigation.physical("R-C")


def test_season_wear_can_petition_for_a_real_alternative_without_market_orders(valley):
    game = Game(valley)
    game.state.growth_mode = "agent"
    for i, side in enumerate(["stone", "mabang", "lantern", "mabang"]):
        wood = gate_lot(game, "F-C", "", 0)
        game.works.terminal("depot", str(i), side, [wood], wood.receipts[0])
    game.market.review_season()
    petition = game.projects.review_work("director")
    assert petition["project"] == "ridge"
    ledger, = petition["facts"]
    assert ledger["kind"] == "season.closed" and ledger["data"]["uses"] == 4
    assert ledger["data"]["beneficiaries"] == ["lantern", "mabang", "stone"]
    assert all(not item["orders"] for item in game.state.books[-1]["standings"].values())
    game.market.next_season()
    issue = game.projects.open_issue("ridge", [ledger["id"]])
    assert game.event(issue).data["wear"]["edge"] == "F-C"
    game.projects.approve("ridge", issue)
    assert game.works.state["facilities"]["F-C"]["worn"]
    assert not game.navigation.physical("R-C")
