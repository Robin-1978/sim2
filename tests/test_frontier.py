from contextlib import closing
from pathlib import Path
from threading import Thread

import pytest

from sim2.api.http import ControlHTTPServer
from sim2.api.service import ControlService
from sim2.bootstrap.service import create_instance
from sim2.platform.frontier.economy import FrontierConflict
from sim2.platform.frontier.game import Frontier
from sim2.simulation.runner import SimulationRunner
from worlds import world_path


@pytest.fixture
def village(tmp_path):
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    with closing(ControlService(db)) as service:
        assert service.enter_player("hero", "hunter", "猎人")["status"] == "accepted"
        yield service


def cmd(service, action, target="", quantity=1):
    game = Frontier(service.platform, "hero")
    return game.command(action, target, game.revision, quantity)


def first_hunt(service):
    cmd(service, "travel", "reed")
    cmd(service, "hunt")
    for move in ["probe", "echo", "probe"]:
        view = cmd(service, "move", move)
    assert view["actor"]["fight"] is None
    assert view["actor"]["xp"] == 8
    assert view["actor"]["stock"]["meat"] == 2
    return cmd(service, "return")


def test_hunt_sell_real_money_and_reopen(village):
    first_hunt(village)
    before = village.frontier_view("hero")
    after = cmd(village, "sell", "cook/meat", 2)
    assert after["actor"]["cash"] == 14
    assert after["shops"]["cook"]["cash"] == before["shops"]["cook"]["cash"] - 6
    with pytest.raises(FrontierConflict, match="世界已经变化"):
        Frontier(village.platform, "hero").command("sell", "cook/meat", before["revision"], 2)
    with closing(ControlService(Path(village.platform.store.db_path))) as restored:
        assert restored.frontier_view("hero") == after
    cmd(village, "sell", "smith/hide")
    assert cmd(village, "buy", "cook/ration")["actor"]["cash"] == 14


def test_unattended_world_repeatedly_adds_live_regions_and_recipes(village):
    runner = SimulationRunner(village.platform, {})
    runner.run(360, require_running=False)
    game = Frontier(village.platform, "hero")
    assert game.data["turn"] == 18
    assert set(game.data["regions"]) >= {"wild-1", "wild-2", "wild-3"}
    gear = game.data["gear"]
    assert gear["gear-1"]["trait"] == "breaker"
    assert gear["gear-2"]["trait"] == "tracker"
    assert all(game.data["recipes"][key]["inputs"] for key in gear if key.startswith("gear-"))
    assert {r["role"] for r in game.data["history"]} >= {"agent_decision", "director", "god", "story"}
    assert game.data["towns"]["riverbank"]["canal"]
    assert game.data["actors"]["field_hunter"]["xp"] > 0
    assert sum(len(row["pattern"]) for row in game.data["regions"].values()) > 15
    assert "sample-3" in game.data["regions"]["wild-3"]["drops"]
    assert "sample-3" in game.data["recipes"]["gear-3"]["inputs"]
    assert "sample-3" in game.view()["supplies"]
    assert game.data["gear"]["gear-1"]["made"] >= 1
    assert all(len(row["source_event_ids"]) == 3 for row in game.data["history"] if row["kind"] == "chronicle")


def test_generated_region_is_playable_and_material_becomes_equipment(village):
    first_hunt(village)
    cmd(village, "sell", "cook/meat", 2)
    cmd(village, "sell", "smith/hide")
    for _ in range(5):
        view = cmd(village, "wait")
    assert view["regions"]["wild-1"]["beast"] == "背灯蜗"
    # Buy the local ration shelf if available and finish the resupply in禾浦.
    cmd(village, "forage")
    cmd(village, "town", "hearth")
    cmd(village, "buy", "hearth/ration", 4)
    cmd(village, "town", "riverbank")
    cmd(village, "travel", "wild-1")
    cmd(village, "hunt")
    for move in ["echo", "probe", "rest", "echo", "probe", "rest", "echo"]:
        view = cmd(village, "move", move)
        if view["actor"]["fight"] is None:
            break
    assert view["actor"]["stock"]["shell"] == 2
    cmd(village, "return")
    cmd(village, "buy", "smith/plank")
    view = cmd(village, "craft", "gear-1")
    assert view["actor"]["stock"]["gear-1"] == 1
    view = cmd(village, "equip", "gear-1")
    assert view["actor"]["gear"] == "gear-1"
    assert view["gear"]["gear-1"]["trait"] == "breaker"


def test_escrow_returns_cash_on_timeout_and_checks_capacity(village):
    view = cmd(village, "post", "stone", 2)
    assert view["actor"]["cash"] == 4
    assert view["orders"][0]["held"] == 4
    for _ in range(6):
        view = cmd(village, "wait")
    assert view["actor"]["cash"] == 8
    assert view["orders"][0]["status"] == "expired"
    with pytest.raises(FrontierConflict, match="数量"):
        cmd(village, "post", "stone", -4)


def test_web_play_hunt_sell_and_reload(tmp_path):
    from shutil import which

    playwright = pytest.importorskip("playwright.sync_api")
    db = create_instance(world_path("river_cities"), "river", tmp_path)
    server = ControlHTTPServer(("127.0.0.1", 0), db, runtime_root=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.control.enter_player("hero", "hunter", "河湾猎人")["status"] == "accepted"
        with playwright.sync_playwright() as browser_api:
            executable = which("chromium") or which("google-chrome") or browser_api.chromium.executable_path
            if not Path(executable).exists():
                pytest.skip("Chromium is required for frontier UI coverage")
            with closing(browser_api.chromium.launch(executable_path=executable)) as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/#owner={server.operator_token}")
                page.get_by_role("button", name="继续 河湾猎人").click()
                page.locator(".frontier-canvas canvas").wait_for()
                zone = page.locator("#frontier-game")
                zone.get_by_role("button", name="芦荡", exact=True).click()
                zone.get_by_role("button", name="循迹出发", exact=False).click()
                zone.get_by_role("button", name="追踪猎物").click()
                zone.get_by_role("button", name="试探", exact=False).click()
                zone.get_by_role("button", name="回响", exact=False).click()
                zone.get_by_role("button", name="试探", exact=False).click()
                zone.get_by_role("button", name="返回镇上").click()
                zone.get_by_role("button", name="商铺", exact=True).click()
                trade = zone.locator(".frontier-row").filter(has_text="收 鲜肉").first
                trade.get_by_role("spinbutton").fill("2")
                trade.get_by_role("button", name="出售").click()
                zone.get_by_text("金币 14", exact=True).wait_for()
                page.reload()
                zone.get_by_text("金币 14", exact=True).wait_for()
                assert not errors
    finally:
        server.close()
        thread.join(timeout=5)


def test_supply_contract_keeps_remaining_cash_reserved(village):
    first_hunt(village)
    cmd(village, "sell", "cook/meat", 2)
    cmd(village, "supply", "meat")
    for _ in range(1):
        view = cmd(village, "wait")
    row = view["orders"][0]
    assert (row["status"], row["held"], row["installments"], row["seller"]) == ("reserved", 6, 2, "field_hunter")
    assert view["actor"]["cash"] == 5
    assert view["actor"]["stock"]["meat"] == 1


def test_founding_transfers_real_households_and_opens_visitable_town(village):
    from sim2.platform.frontier.world import build, found

    game = Frontier(village.platform, "hero")
    town = game.data["towns"]["riverbank"]
    town["stock"].update(plank=10, stone=4, ration=2)
    build(game, town, town, "warehouse", "reed", "scout")
    found(game, town, town, "reed", "scout")
    view = game.view()
    assert view["towns"]["riverbank"]["households"] == 10
    assert view["towns"]["camp-reed"]["households"] == 2
    assert view["towns"]["riverbank"]["stock"]["grain"] == 30
    assert view["towns"]["camp-reed"]["stock"]["grain"] == 6
    assert view["regions"]["reed"]["town"] == "camp-reed"
